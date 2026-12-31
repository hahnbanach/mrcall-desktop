"""Translate the stateful test mailbox into a real imaplib server conversation."""
import imaplib
from io import BytesIO
import re

from zylch.email.imap_client import IMAPClient
from tests.email.test_imap_mailbox import IMAPMailbox


def _data_lines(kind, values):
    """Emit literal continuations in the same response, including malformed fixtures."""
    if kind == "FETCH":
        prefix = True
        result = b""
        for value in values:
            if value is None:
                continue
            head, literal = value if isinstance(value, tuple) else (value, None)
            if prefix:
                sequence, _, rest = head.partition(b" ")
                head = b"* " + sequence + b" FETCH " + rest
            result += head + b"\r\n"
            if literal is not None:
                result += literal
            prefix = literal is None
        return result
    result = b""
    for value in values:
        if value is None:
            continue
        if isinstance(value, tuple):
            head, literal = value
            result += b"* " + kind.encode() + b" " + head + b"\r\n" + literal
        elif kind == "LIST" and value == b"" and result:
            result += b"\r\n"
        else:
            result += b"* " + kind.encode() + (b" " + value if value else b"") + b"\r\n"
    return result


def _metadata_lines(changed):
    result = b""
    reported_codes = {}
    for value in changed.get("OK", []):
        if isinstance(value, bytes):
            match = re.match(rb"\[([A-Z-]+)(?: ([^\]]+))?\]", value)
            if match:
                reported_codes[match[1].decode()] = [match[2] or b""]
    for key, values in changed.items():
        if key in {"EXISTS", "RECENT", "EXPUNGE"}:
            result += b"".join(b"* " + value + b" " + key.encode() + b"\r\n"
                               for value in values if isinstance(value, bytes))
        elif key in {"FLAGS", "OK", "NO", "BAD", "BYE", "LIST", "SEARCH", "FETCH", "VANISHED", "CAPABILITY", "UNKNOWN"}:
            result += _data_lines(key, values)
        elif reported_codes.get(key) != values:
            result += b"".join(b"* OK [" + key.encode() + (b" " + value if value else b"") + b"] Fixture\r\n"
                               for value in values if isinstance(value, bytes))
    return result


def parser_provider(wire, owner, host, port, mailbox_id, monkeypatch, *, transform=None, configure=None):
    """Use actual IMAPClient and imaplib, with the backend's rows in memory.

    The test backend's response buffer exposes unsolicited and stale data;
    emit changes where they happened, never as fresh responses to later commands.
    """
    class ProtocolWire(imaplib.IMAP4):
        def open(self, host, port, timeout=None):
            self.input = BytesIO(b"* OK Fixture ready\r\n")
            self.first_capability = True

        def readline(self):
            return self.input.readline()

        def read(self, size):
            return self.input.read(size)

        def shutdown(self):
            try:
                self.input.close()
            finally:
                wire.untagged_responses.clear()

        def send(self, raw):
            tag, command = raw.rstrip(b"\r\n").split(b" ", 1)
            verb, _, arguments = command.partition(b" ")
            before = {key: (value, list(value)) for key, value in wire.untagged_responses.items()}
            completion = b"Fixture completed"
            responses = b""
            status, data = "OK", []
            returned = None
            if verb == b"CAPABILITY":
                status, data = wire.capability()
                returned = "CAPABILITY"
                if self.first_capability:
                    responses = _metadata_lines({key: value for key, (value, _) in before.items()})
                    self.first_capability = False
            elif verb == b"LOGIN":
                pass
            elif verb == b"LIST":
                status, data = wire.list()
                returned = "LIST"
            elif verb == b"EXAMINE":
                status, data = wire.select(arguments.decode(), readonly=True)
                completion = b"[READ-ONLY] Fixture examined"
            elif verb == b"UID":
                command, _, arguments = arguments.partition(b" ")
                if command == b"SEARCH":
                    decoded = arguments.decode()
                    criteria = [decoded] if decoded.startswith("(OR") else decoded.split(" ", 2)
                    status, data = wire.uid("SEARCH", None, *criteria)
                    returned = "SEARCH"
                else:
                    assert command == b"FETCH"
                    status, data = wire.uid("FETCH", *arguments.decode().split(" ", 1))
                    returned = "FETCH"
                verb += b" " + command
            else:
                assert verb == b"LOGOUT"
                if hasattr(wire, "logout"):
                    status, data = wire.logout()
                    responses = _data_lines("BYE", data) if status == "BYE" else b""
                    status = "OK" if status == "BYE" else status
                else:
                    responses = b"* BYE Fixture logout completed\r\n"
            changed = {key: value for key, value in wire.untagged_responses.items()
                       if key not in before or value is not before[key][0] or value != before[key][1]}
            if verb == b"EXAMINE":
                if "FLAGS" not in changed and "PERMANENTFLAGS" not in changed:
                    changed["FLAGS"] = [b"(\\Answered \\Flagged \\Deleted \\Seen \\Draft)"]
                for key, default in (("RECENT", b"0"), ("UIDNEXT", str(wire.next_uid).encode()),
                                     ("PERMANENTFLAGS", b"()")):
                    if key not in before and key not in changed:
                        changed[key] = [default]
            responses += _metadata_lines(changed)
            if returned and (returned not in before or data is not before[returned][0]):
                responses += _data_lines(returned, data)
            output = responses + tag + b" " + status.encode() + b" " + completion + b"\r\n"
            if transform is not None:
                output = transform(verb, tag, output)
            self.input = BytesIO(output)

    monkeypatch.setattr(imaplib, "IMAP4_SSL", ProtocolWire)
    client = IMAPClient(owner, "fixture-only", imap_host=host, imap_port=port,
                        smtp_host="smtp.example.test", smtp_port=587)
    if configure is not None:
        configure(client, ProtocolWire)
    return IMAPMailbox(owner, client=client, mailbox_id=mailbox_id)
