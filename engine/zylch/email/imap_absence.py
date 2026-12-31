"""Recognize the complete, read-only exchange that can certify source absence."""

from bisect import bisect_left
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from email import policy
from email.parser import BytesParser
import re

from zylch.utils.msgid import imap_or, imap_thread_terms
from .mailbox_errors import IncompleteProviderObservation


_recording = ContextVar("record_source_absence", default=False)


@contextmanager
def observe_absence(enabled):
    token = _recording.set(enabled)
    try:
        yield
    finally:
        _recording.reset(token)


def recording_factory(base):
    if not _recording.get():
        return base

    class RecordedIMAP(base):
        def __init__(self, *args, **kwargs):
            self.absence_record = ProviderRecord()
            super().__init__(*args, **kwargs)

        def send(self, data):
            if self.absence_record is not None:
                self.absence_record.command(data)
            return super().send(data)

        def readline(self):
            data = super().readline()
            if self.absence_record is not None:
                self.absence_record.receive(False, data)
            return data

        def read(self, size):
            data = super().read(size)
            if self.absence_record is not None:
                self.absence_record.receive(True, data)
            return data

    return RecordedIMAP


@dataclass
class Exchange:
    verb: bytes
    tag: bytes = b""
    arguments: bytes = b""
    received: list[tuple[bool, bytes]] = field(default_factory=list)

    def complete(self, verb):
        require(self.verb == verb, "sequence")
        received = self.received
        if verb == b"LOGOUT":
            require(received[-1:] == [(False, b"")], "logout")
            received = received[:-1]
        require(received and not received[-1][0], "completion")
        lines = []
        for index, (literal, data) in enumerate(received):
            require(literal or data.endswith(b"\r\n") and re.fullmatch(rb"[\x20-\x7e]*", data[:-2]),
                    "line")
            line = data if literal else data[:-2]
            # Plain untagged OK is an informational status. Recognize it only
            # between complete responses, never inside a literal or at logout.
            if (verb not in {b"GREETING", b"LOGOUT"} and not literal and line.startswith(b"* OK ")
                    and (not index or not received[index - 1][0])
                    and index + 1 < len(received) and not received[index + 1][0]
                    and status_code(line[5:]) == (None, None)):
                continue
            lines.append((literal, line))
        prefix = (self.tag if self.tag else b"*") + b" OK "
        require(lines[-1][1].startswith(prefix), "completion")
        return lines[:-1], status_code(lines[-1][1][len(prefix):])


def require(condition, kind):
    if not condition:
        raise IncompleteProviderObservation(kind)


def status_code(text):
    require(bool(text.strip()), "status")
    if not text.lstrip().startswith(b"["):
        return None, None
    match = re.fullmatch(rb"\[([A-Za-z0-9-]+)(?: ([^\]]+))?\] .+", text)
    require(match is not None, "response_code")
    return match[1].upper(), match[2]


def plain(code):
    require(code == (None, None), "response_code")


def number(value, maximum=4294967295, minimum=1):
    require(value is not None and re.fullmatch(rb"(?:0|[1-9][0-9]{0,19})", value), "number")
    result = int(value)
    require(minimum <= result <= maximum, "number")
    return result


_ATOM = rb'[^ (){%*"\\\]\x00-\x1f\x7f-\xff]+'
_QUOTED = rb'"(?:[^"\\\x00-\x1f\x7f-\xff]|\\["\\])*"'
_ASTRING = rb'[^ (){%*"\\\x00-\x1f\x7f-\xff]+'
_FLAG = rb'\\?' + _ATOM
_SYSTEM_FLAGS = {b"\\answered", b"\\flagged", b"\\deleted", b"\\seen", b"\\draft", b"\\recent"}


def flags(value, *, permanent=False):
    atom = rb"(?:\\\*|" + _FLAG + rb")" if permanent else _FLAG
    require(value is not None and re.fullmatch(rb"\((?:" + atom + rb"(?: " + atom + rb")*)?\)", value), "flags")
    items = value[1:-1].lower().split()
    require(len(set(items)) == len(items) and all(not item.startswith(b"\\") or
            item in _SYSTEM_FLAGS or permanent and item == b"\\*" for item in items), "flags")
    return frozenset(items)


def capabilities(value):
    require(value is not None and re.fullmatch(_ATOM + rb"(?: " + _ATOM + rb")*", value), "capability")
    items = value.upper().split()
    require(len(items) == len(set(items)) and b"AUTH=" not in items
            and {b"IMAP4REV1", b"IMAP4REV2"}.intersection(items), "capability")
    return frozenset(items)


def capability_status(code):
    require(code[0] in (None, b"CAPABILITY"), "response_code")
    return capabilities(code[1]) if code[0] else None


def capability_exchange(exchange, verb):
    lines, code = exchange.complete(verb)
    advertised = capability_status(code)
    require(len(lines) <= 1 and (lines or verb == b"LOGIN"), "capability")
    if lines:
        literal, line = lines[0]
        require(not literal and line.startswith(b"* CAPABILITY "), "capability")
        observed = capabilities(line[len(b"* CAPABILITY "):])
        require(advertised is None or advertised == observed, "capability")
        return observed
    return advertised


_ROLES = {b"\\all", b"\\archive", b"\\drafts", b"\\flagged", b"\\junk", b"\\sent", b"\\trash", b"\\important"}
_LIST_ATTRIBUTES = _ROLES | {b"\\noselect", b"\\noinferiors", b"\\haschildren", b"\\hasnochildren",
                            b"\\marked", b"\\unmarked"}


def listed(exchange):
    lines, code = exchange.complete(b"LIST")
    plain(code)
    folders, selected = {}, []
    responses = iter(lines)
    for literal, line in responses:
        match = re.fullmatch(rb"\* LIST \(([^)]*)\) (NIL|" + _QUOTED +
                             rb") (" + _QUOTED + rb"|" + _ASTRING + rb"|\{[0-9]+\})", line)
        require(not literal and match is not None, "list")
        attributes = match[1].lower().split(b" ") if match[1] else []
        roles = set(attributes) & _ROLES
        require(set(attributes) <= _LIST_ATTRIBUTES and len(set(attributes)) == len(attributes)
                and len(roles) <= 1 and not {b"\\marked", b"\\unmarked"} <= set(attributes)
                and not (b"\\haschildren" in attributes and {b"\\hasnochildren", b"\\noinferiors"} & set(attributes)),
                "list")
        delimiter = unquote(match[2]) if match[2] != b"NIL" else None
        name = match[3]
        if name.startswith(b"{"):
            literal, name_data = next(responses, (False, b""))
            require(literal and number(name[1:-1], minimum=0) == len(name_data)
                    and next(responses, None) == (False, b"") and re.fullmatch(rb"[\x20-\x7e]+", name_data), "list")
            name = name_data
        else:
            name = unquote(name)
        require(name and (delimiter is None or len(delimiter) == 1)
                and (delimiter is not None or b"\\haschildren" not in attributes)
                and (not roles or b"\\noselect" not in attributes), "list")
        name = b"INBOX" if name.upper() == b"INBOX" else name
        require(name not in folders, "list")
        folders[name] = (frozenset(attributes), delimiter)
        if b"\\all" in roles:
            selected.append(name)
    names = sorted((delimiter or b"", name) for name, (_, delimiter) in folders.items())
    for name, (attributes, delimiter) in folders.items():
        if delimiter is not None and {b"\\hasnochildren", b"\\noinferiors"} & attributes:
            prefix = name + delimiter
            index = bisect_left(names, (delimiter, prefix))
            require(index == len(names) or names[index][0] != delimiter or not names[index][1].startswith(prefix), "list")
    require(len(selected) == 1, "list")
    return folders, selected[0]


def unquote(value):
    return re.sub(rb'\\(["\\])', rb'\1', value[1:-1]) if value.startswith(b'"') else value


def examined(exchange, folder, *, reselect=False):
    lines, completion = exchange.complete(b"EXAMINE")
    require(unquote(exchange.arguments) == folder, "selection")
    # Dovecot closes the selected mailbox before opening it again, even
    # without ENABLE QRESYNC. CLOSED is meaningful only at this transition.
    if reselect and lines and not lines[0][0] and lines[0][1].startswith(b"* OK "):
        key, value = status_code(lines[0][1][5:])
        if key == b"CLOSED":
            require(value is None, "selection")
            lines = lines[1:]
    metadata = {}
    for literal, line in lines:
        require(not literal, "selection")
        if line.startswith(b"* OK "):
            key, value = status_code(line[5:])
            require(key in {b"UIDVALIDITY", b"UIDNEXT", b"UNSEEN", b"HIGHESTMODSEQ", b"NOMODSEQ",
                            b"PERMANENTFLAGS", b"READ-ONLY"}, "response_code")
        elif line.startswith(b"* FLAGS "):
            key, value = b"FLAGS", line[8:]
        else:
            match = re.fullmatch(rb"\* ([0-9]+) (EXISTS|RECENT)", line)
            require(match is not None, "selection")
            key, value = match[2], match[1]
        require(key not in metadata, "selection")
        if key in {b"FLAGS", b"PERMANENTFLAGS"}:
            value = flags(value, permanent=key == b"PERMANENTFLAGS")
        elif key in {b"NOMODSEQ", b"READ-ONLY"}:
            require(value is None, "selection")
        else:
            value = number(value, 2**63 - 1 if key == b"HIGHESTMODSEQ" else 4294967295,
                           0 if key in {b"EXISTS", b"RECENT"} else 1)
        metadata[key] = value
    require(completion == (b"READ-ONLY", None) and
            {b"FLAGS", b"EXISTS", b"RECENT", b"UIDVALIDITY", b"UIDNEXT", b"PERMANENTFLAGS"} <= metadata.keys(), "selection")
    count = metadata[b"EXISTS"]
    permanent = metadata[b"PERMANENTFLAGS"]
    require(metadata[b"RECENT"] <= count and metadata.get(b"UNSEEN", 0) <= count
            and metadata[b"UIDNEXT"] > count
            and not {b"HIGHESTMODSEQ", b"NOMODSEQ"} <= metadata.keys()
            and b"\\recent" not in permanent and permanent - {b"\\*"} <= metadata[b"FLAGS"], "selection")
    return metadata


def searched(exchange, selection):
    lines, code = exchange.complete(b"UID SEARCH")
    plain(code)
    require(len(lines) == 1 and not lines[0][0] and re.fullmatch(rb"\* SEARCH(?: [1-9][0-9]{0,9})*", lines[0][1]),
            "search")
    uids = sorted(number(uid) for uid in lines[0][1].split()[2:])
    require(len(set(uids)) == len(uids) <= selection[b"EXISTS"]
            and all(uid < selection[b"UIDNEXT"] for uid in uids), "search")
    return uids


def matching_search(arguments, wanted, gmail, rows):
    from .imap_mailbox_protocol import _quote

    expected = f"HEADER Message-ID {_quote(wanted)}" if gmail else imap_or(imap_thread_terms(wanted))
    require(arguments == expected.encode("ascii"), "search")
    # These generated criteria are a disjunction of HEADER substring searches.
    terms = [(name.decode().lower(), unquote(value).decode().lower())
             for name, value in re.findall(rb"HEADER ([A-Za-z-]+) (" + _QUOTED + rb")", arguments)]
    for row in rows:
        message = BytesParser(policy=policy.default).parsebytes(row["raw"], headersonly=True)
        headers = {name.lower(): re.sub(r"\r?\n(?=[ \t])", "", value).lower() for name, value in message.raw_items()}
        require(any(value in headers.get(name, "") for name, value in terms), "search")


def fetched(exchange, uid, selection, gmail, row):
    from .imap_mailbox_protocol import _fetch_attributes
    from .mailbox_errors import MailboxProviderError

    lines, code = exchange.complete(b"UID FETCH")
    plain(code)
    require(exchange.arguments.split(b" ", 1)[0] == str(uid).encode(), "fetch")
    # One response, alternating exact line fragments and their literals.
    # Joining without inserted spaces preserves the actual wire grammar.
    require(len(lines) % 2 == 1 and all(literal == bool(index % 2) for index, (literal, _) in enumerate(lines)), "fetch")
    fragments, literals, offset = [], [], 0
    for literal, data in lines:
        if literal:
            require(re.search(rb"\{[0-9]+\}$", fragments[-1]), "fetch")
            literals.append((offset, data))
        else:
            fragments.append(data)
            offset += len(data)
    metadata = b"".join(fragments)
    sequence = re.match(rb"\* ([1-9][0-9]{0,9}) FETCH \(", metadata)
    require(sequence is not None and metadata.endswith(b")"), "fetch")
    syntax = {}
    try:
        attributes = _fetch_attributes(metadata, literals, syntax=syntax)
    except MailboxProviderError:
        raise IncompleteProviderObservation("fetch") from None
    expected = {b"UID", b"FLAGS", b"RFC822.SIZE", b"BODY[]"}
    if gmail:
        expected |= {b"X-GM-MSGID", b"X-GM-THRID", b"X-GM-LABELS"}
    require(attributes.keys() == expected, "fetch")
    seq = number(sequence[1], selection[b"EXISTS"])
    # The shared FETCH parser verifies the literal length; Gmail's RFC822.SIZE
    # is allowed to differ, as in the ordinary full-message read.
    size = number(syntax[b"RFC822.SIZE"], minimum=0)
    require(number(syntax[b"UID"]) == uid == int(row["identity"]["uid"]) and re.fullmatch(rb"\{[0-9]+\}", syntax[b"BODY[]"])
            and isinstance(attributes[b"BODY[]"], bytes) and attributes[b"BODY[]"] == row["raw"]
            and size == row["size"] and (gmail or size == len(row["raw"])), "fetch")
    observed = flags(syntax[b"FLAGS"])
    recent = {b"\\recent"} if selection[b"RECENT"] else set()
    unseen = selection.get(b"UNSEEN")
    require(observed <= selection[b"FLAGS"] | recent and (b"\\recent" not in observed or recent)
            and (unseen is None or seq > unseen or (b"\\seen" in observed) == (seq < unseen)), "flags")
    if gmail:
        gm = number(syntax[b"X-GM-MSGID"], 2**64 - 1)
        number(syntax[b"X-GM-THRID"], 2**64 - 1)
        labels = attributes[b"X-GM-LABELS"]
        label = rb"(?:\\?" + _ASTRING + rb"|" + _QUOTED + rb"|\{[0-9]+\})"
        require(re.fullmatch(rb"\((?:" + label + rb"(?: " + label + rb")*)?\)", syntax[b"X-GM-LABELS"])
                and isinstance(labels, list) and all(isinstance(item, bytes) and item and
                    re.fullmatch(rb"[\x20-\x7e]+", item) for item in labels), "fetch")
        normalized = {item.lower() for item in labels}
        drafts = {b"\\draft", b"\\drafts"}
        require(len(normalized) == len(labels) and not drafts <= normalized
                and not (b"\\sent" in normalized and drafts & normalized)
                and all(not item.startswith(b"\\") or item in drafts | {
                    b"\\inbox", b"\\sent", b"\\important", b"\\starred", b"\\all"}
                    for item in normalized), "fetch")
        return seq, gm, b"\\recent" in observed
    return seq, None, b"\\recent" in observed


class ProviderRecord:
    """Retained only for a potential absence, without copying or logging literals."""

    def __init__(self):
        self.exchanges = [Exchange(b"GREETING")]
        self.bytes = self.events = 0
        self.overflow = False

    def command(self, data):
        if self.overflow:
            return
        fields = data.rstrip(b"\r\n").split(b" ", 2)
        if len(fields) < 2:
            self.overflow = True
            return
        tag, verb = fields[:2]
        arguments = fields[2] if len(fields) == 3 else b""
        if verb == b"UID":
            subcommand, _, arguments = arguments.partition(b" ")
            verb += b" " + subcommand
        # The LOGIN arguments contain the password. Only inventory arguments matter.
        self.exchanges.append(Exchange(verb, tag, arguments if verb in {b"EXAMINE", b"UID SEARCH", b"UID FETCH"} else b""))

    def receive(self, literal, data):
        self.bytes += len(data)
        self.events += 1
        if self.bytes > 160 * 1024 * 1024 or self.events > 120000:
            self.overflow = True
        if not self.overflow:
            self.exchanges[-1].received.append((literal, data))

    def validate(self, gmail, wanted, rows):
        require(not self.overflow, "bound")
        exchanges = iter(self.exchanges)

        def take():
            exchange = next(exchanges, None)
            require(exchange is not None, "sequence")
            return exchange

        lines, code = take().complete(b"GREETING")
        require(not lines, "sequence")
        greeting = capability_status(code)
        initial = capability_exchange(take(), b"CAPABILITY")
        login = capability_exchange(take(), b"LOGIN")
        authenticated = capability_exchange(take(), b"CAPABILITY")
        require((greeting is None or greeting == initial) and b"LOGINDISABLED" not in initial
                and (login is None or login == authenticated)
                and (b"X-GM-EXT-1" in authenticated) == gmail, "capability")
        folders, folder = listed(take())
        selection = examined(take(), folder)
        search = take()
        uids = searched(search, selection)
        require(len(uids) == len(rows), "search")
        identities = [fetched(take(), uid, selection, gmail, row) for uid, row in zip(uids, rows)]
        sequences = [seq for seq, _, _ in identities]
        gaps = [uid - seq for uid, seq in zip(uids, sequences)]
        recent_count = sum(recent for _, _, recent in identities)
        require(sequences == sorted(set(sequences)) and gaps == sorted(gaps)
                and all(0 <= gap < selection[b"UIDNEXT"] - selection[b"EXISTS"] for gap in gaps)
                and recent_count <= selection[b"RECENT"] <= recent_count + selection[b"EXISTS"] - len(uids)
                and (not gmail or len({gm for _, gm, _ in identities}) == len(uids)), "fetch")
        require(listed(take()) == (folders, folder) and examined(take(), folder, reselect=True) == selection, "selection")
        final = take()
        require(final.arguments == search.arguments and searched(final, selection) == uids, "search")
        matching_search(search.arguments, wanted, gmail, rows)
        lines, code = take().complete(b"LOGOUT")
        plain(code)
        require(len(lines) == 1 and not lines[0][0] and lines[0][1].startswith(b"* BYE "), "logout")
        plain(status_code(lines[0][1][6:]))
        require(next(exchanges, None) is None, "sequence")
