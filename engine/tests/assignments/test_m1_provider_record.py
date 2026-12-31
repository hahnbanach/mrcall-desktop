"""Absence proof exercised through compose and imaplib's actual response parser."""
import imaplib
import socket
import time
from io import BytesIO

import pytest

from test_mailbox_caller_journey import (
    ROOT, journey as journey, publish_instructions, scheduled_rpc, source_wire,
)
from zylch.email.imap_client import IMAPClient
from zylch.email.imap_mailbox import IMAPMailbox as RealMailbox


@pytest.mark.parametrize("gmail,case", [
    *[(gmail, case) for gmail in (False, True) for case in (
        "unknown_fetch_attribute", "duplicate_flags", "quoted_flag", "impossible_message_flags",
        "contradictory_list_flags", "duplicate_list_flags",
    )],
    *[(True, case) for case in (
        "greeting_code", "initial_capability_code", "login_code", "authenticated_capability_code",
        "logout_no", "logout_missing", "logout_code",
    )],
    *[(gmail, case) for gmail in (False, True) for case in (
        "missing_recent", "missing_uidnext", "missing_permanentflags", "login_disabled",
        "clean_empty", "clean_literal_list", "clean_informational", "clean",
        "unrelated_search_candidate", "wrong_search_source", "logout_trailing", "logout_partial", "logout_no_eof",
    )],
    (True, "contradictory_recent"), (True, "contradictory_labels"),
    *[(False, case) for case in ("closed_first", "closed_value", "closed_twice", "closed_after_metadata")],
    (False, "clean_in_reply_to"),
    (True, "clean_literal_labels"), (True, "clean_size_larger"), (True, "clean_size_smaller"),
])
def test_complete_provider_record(env, journey, monkeypatch, gmail, case):
    from zylch.email import mailboxes
    from zylch.email.imap_absence import ProviderRecord

    publish_instructions(env)
    mailbox = source_wire(journey, monkeypatch)
    mailbox.remove()
    clean = case.startswith("clean")
    if not clean:
        mailbox.wire.add(mailbox.original, "All")
    candidate = (b"Message-ID: " + ROOT.upper().encode() + b"\r\n" if gmail else
                 b"Message-ID: <candidate@example.test>\r\nReferences: <prior@example.test>\r\n " + ROOT.encode() + b"\r\n")
    if case == "clean_in_reply_to":
        candidate = b"Message-ID: <candidate@example.test>\r\nIn-Reply-To: " + ROOT.encode() + b"\r\n"
    if case in {"unrelated_search_candidate", "wrong_search_source"}:
        candidate = b"Message-ID: <unrelated@example.test>\r\n"
    candidate += b"\r\nFixture\r\n"
    empty_search = case in {"clean_empty", "logout_trailing", "logout_partial", "logout_no_eof"}
    uid = None if empty_search else mailbox.wire.add(candidate, "All").encode()
    if case == "wrong_search_source":
        original_search = RealMailbox._search

        def wrong_search(self, *criteria):
            return original_search(self, *(term.replace(ROOT, "<unrelated@example.test>") for term in criteria))

        monkeypatch.setattr(RealMailbox, "_search", wrong_search)
    reached, logout_bytes = [], []
    receive = ProviderRecord.receive

    def capture(record, literal, data):
        if record.exchanges[-1].verb == b"LOGOUT":
            logout_bytes.append(data)
        receive(record, literal, data)

    monkeypatch.setattr(ProviderRecord, "receive", capture)
    trailing = {"logout_trailing": b"* UNKNOWN2 Fixture\r\n", "logout_partial": b"* UNKNOWN2"}.get(case, b"")

    # Representative Gimap and Dovecot conversations, including capability
    # changes after login and ordinary special-use and selection metadata.
    initial = (b"IMAP4rev1 UNSELECT IDLE NAMESPACE QUOTA ID XLIST CHILDREN X-GM-EXT-1 "
               b"SASL-IR AUTH=XOAUTH2 AUTH=PLAIN" if gmail else
               b"IMAP4rev1 SASL-IR LOGIN-REFERRALS ID ENABLE IDLE AUTH=PLAIN")
    authenticated = (b"IMAP4rev1 UNSELECT IDLE NAMESPACE QUOTA ID XLIST CHILDREN X-GM-EXT-1 "
                     b"UIDPLUS COMPRESS=DEFLATE CONDSTORE ENABLE MOVE" if gmail else
                     b"IMAP4rev1 SASL-IR LOGIN-REFERRALS ID ENABLE IDLE SORT THREAD=REFERENCES "
                     b"MULTIAPPEND UIDPLUS LIST-EXTENDED SPECIAL-USE CONDSTORE QRESYNC MOVE")
    if case == "login_disabled":
        initial += b" LOGINDISABLED"
    folder = b"[Gmail]/All Mail" if gmail else b"Archive"
    flags = b"\\Answered \\Flagged \\Deleted \\Seen \\Draft" + (b" $NotPhishing $Phishing" if gmail else b" $Forwarded")
    unknown = b"[UNKNOWN2] Fixture unrecognized status"

    class ProtocolWire(imaplib.IMAP4):
        def open(self, host, port, timeout=None):
            self.capability_count = self.selection_count = 0
            greeting = (b"Gimap ready for requests" if gmail else
                        b"[CAPABILITY " + initial + b"] Dovecot ready.")
            if case == "greeting_code":
                reached.append(case)
                greeting = unknown
            self.input = BytesIO(b"* OK " + greeting + b"\r\n")
            if case == "logout_no_eof":
                self.sock, self.peer = socket.socketpair()

        def readline(self):
            line = self.input.readline()
            if not line and case == "logout_no_eof":
                reached.append("await_peer_close")
                return self.sock.recv(1)
            return line

        def read(self, size):
            return self.input.read(size)

        def shutdown(self):
            self.input.close()
            if case == "logout_no_eof":
                self.sock.close()
                self.peer.close()

        def send(self, raw):
            tag, command = raw.rstrip(b"\r\n").split(b" ", 1)
            verb = b" ".join(command.split()[:2]) if command.startswith(b"UID ") else command.split()[0]
            completion = b"Success"
            if verb == b"CAPABILITY":
                self.capability_count += 1
                first = self.capability_count == 1
                responses = b"* CAPABILITY " + (initial if first else authenticated) + b"\r\n"
                boundary = "initial_capability_code" if first else "authenticated_capability_code"
                if case == boundary:
                    reached.append(case)
                    completion = unknown
            elif verb == b"LOGIN":
                responses = b""
                completion = b"[CAPABILITY " + authenticated + b"] Logged in"
                if gmail:
                    responses = b"* CAPABILITY " + authenticated + b"\r\n"
                    completion = b"Fixture authenticated (Success)"
                if case == "login_disabled":
                    reached.append(case)
                if case == "login_code":
                    reached.append(case)
                    completion = unknown
            elif verb == b"LIST":
                role = b"\\HasNoChildren \\All"
                if case == "contradictory_list_flags":
                    role += b" \\HasChildren"
                    reached.append(case)
                elif case == "duplicate_list_flags":
                    role += b" \\All"
                    reached.append(case)
                responses = (b'* LIST (\\HasNoChildren) "/" "INBOX"\r\n' +
                             (b'* LIST (\\Noselect \\HasChildren) "/" "[Gmail]"\r\n' if gmail else b"") +
                             b'* LIST (' + role + b') "/" "' + folder + b'"\r\n' +
                             b'* LIST (\\HasNoChildren \\Sent) "/" "' +
                             (b"[Gmail]/Sent Mail" if gmail else b"Sent") + b'"\r\n')
                if gmail:
                    responses += (b'* LIST (\\HasNoChildren \\Drafts) "/" "[Gmail]/Drafts"\r\n'
                                  b'* LIST (\\HasNoChildren \\Important) "/" "[Gmail]/Important"\r\n'
                                  b'* LIST (\\HasNoChildren \\Flagged) "/" "[Gmail]/Starred"\r\n'
                                  b'* LIST (\\HasNoChildren \\Junk) "/" "[Gmail]/Spam"\r\n'
                                  b'* LIST (\\HasNoChildren \\Trash) "/" "[Gmail]/Trash"\r\n')
                if case == "clean_literal_list":
                    responses += b'* LIST (\\HasNoChildren) "/" {11}\r\nTeam Folder\r\n'
            elif verb == b"EXAMINE":
                assert command == b'EXAMINE "' + folder + b'"'
                self.selection_count += 1
                count = str(len(mailbox.wire.rows["All"])).encode()
                selected_flags = b"\\Seen" if case == "impossible_message_flags" else flags
                responses = (b"* FLAGS (" + selected_flags + b")\r\n* " + count + b" EXISTS\r\n"
                             b"* 0 RECENT\r\n* OK [UNSEEN 1] First unseen.\r\n"
                             b"* OK [UIDVALIDITY 10] UIDs valid.\r\n"
                             b"* OK [UIDNEXT 100] Predicted next UID.\r\n"
                             b"* OK [PERMANENTFLAGS ()] Flags permitted.\r\n"
                             b"* OK [HIGHESTMODSEQ 500] Highest modseq.\r\n")
                # Dovecot closes the selected mailbox before the second
                # EXAMINE, including when QRESYNC was never enabled.
                closed = b"* OK [CLOSED] Previous mailbox closed.\r\n"
                if not gmail and self.selection_count == 2:
                    if case == "closed_value":
                        reached.append(case)
                        responses = closed.replace(b"[CLOSED]", b"[CLOSED 1]") + responses
                    elif case == "closed_twice":
                        reached.append(case)
                        responses = closed + closed + responses
                    elif case == "closed_after_metadata":
                        reached.append(case)
                        responses += closed
                    else:
                        responses = closed + responses
                elif case == "closed_first":
                    reached.append(case)
                    responses = closed + responses
                if case == "clean_empty":
                    responses = responses.replace(b"* OK [UNSEEN 1] First unseen.\r\n", b"")
                missing_lines = {
                    "missing_recent": b"* 0 RECENT\r\n",
                    "missing_uidnext": b"* OK [UIDNEXT 100] Predicted next UID.\r\n",
                    "missing_permanentflags": b"* OK [PERMANENTFLAGS ()] Flags permitted.\r\n",
                }
                if case in missing_lines:
                    reached.append(case)
                    responses = responses.replace(missing_lines[case], b"")
                if case == "contradictory_recent":
                    # Both selected messages are recent, but the returned candidate is not.
                    reached.append(case)
                    responses = responses.replace(b"* 0 RECENT", b"* 2 RECENT")
                completion = b"[READ-ONLY] Examine completed"
            elif verb == b"UID SEARCH":
                if case in {"unrelated_search_candidate", "wrong_search_source"}:
                    reached.append(case)
                responses = b"* SEARCH" + (b" " + uid if uid else b"") + b"\r\n"
            elif verb == b"UID FETCH":
                message_flags = {
                    "unknown_fetch_attribute": b"FLAGS () UNRECOGNIZED 1",
                    "duplicate_flags": b"FLAGS (\\Seen \\seen)",
                    "quoted_flag": b'FLAGS ("Seen")',
                    "impossible_message_flags": b"FLAGS (\\Deleted)",
                }.get(case, b"FLAGS (\\Flagged $NotPhishing)" if gmail else b"FLAGS (\\Flagged $Forwarded)")
                if case in {"unknown_fetch_attribute", "duplicate_flags", "quoted_flag", "impossible_message_flags"}:
                    reached.append(case)
                extra = (b' X-GM-MSGID 100 X-GM-THRID 200 X-GM-LABELS (\\Inbox \\Important "Project One")'
                         if gmail else b"")
                if case == "contradictory_labels":
                    reached.append(case)
                    extra = b" X-GM-MSGID 100 X-GM-THRID 200 X-GM-LABELS (\\Sent \\Drafts)"
                elif case == "clean_literal_labels":
                    extra = b' X-GM-MSGID 100 X-GM-THRID 200 X-GM-LABELS (\\Inbox "Project One" {12}\r\nTeam Project)'
                responses = (b"* " + str(len(mailbox.wire.rows["All"])).encode() + b" FETCH (UID " + uid +
                             b" " + message_flags + b" RFC822.SIZE " + str(len(candidate) + {"clean_size_larger": 20, "clean_size_smaller": -20}.get(case, 0)).encode() + extra +
                             b" BODY[] {" + str(len(candidate)).encode() + b"}\r\n" + candidate + b")\r\n")
            else:
                assert verb == b"LOGOUT", command
                responses = b"* BYE " + (b"LOGOUT Requested" if gmail else b"Logging out") + b"\r\n"
                if case.startswith("logout_"):
                    reached.append(case)
                if case == "logout_missing":
                    self.input = BytesIO(responses)
                    return
                if case == "logout_no":
                    self.input = BytesIO(responses + tag + b" NO Logout failed\r\n")
                    return
                if case == "logout_code":
                    completion = unknown
            if case == "clean_informational" and verb in {b"LIST", b"EXAMINE", b"UID SEARCH", b"UID FETCH"}:
                responses = b"* OK Still here\r\n" + responses
            self.input = BytesIO(responses + tag + b" OK " + completion + b"\r\n" + (trailing if verb == b"LOGOUT" else b""))

    def open_provider(owner, *, deadline=None):
        box = mailboxes.primary(owner)
        hosts = mailboxes.env_hosts()
        client = IMAPClient(owner, "fixture-only", imap_host=hosts["imap_host"] or box.imap_host,
                            imap_port=hosts["imap_port"] or box.imap_port,
                            smtp_host="smtp.example.test", smtp_port=587)
        monkeypatch.setattr(imaplib, "IMAP4_SSL", ProtocolWire)
        if case == "logout_no_eof":
            deadline = time.monotonic() + 1
        return RealMailbox(owner, client=client, mailbox_id=box.id, deadline=deadline)

    monkeypatch.setattr("zylch.email.imap_mailbox.IMAPMailbox", open_provider)
    response = scheduled_rpc(journey, missing_source_hold_version=1)
    if clean:
        assert response.get("result", {}).get("state") == "mailbox_source_missing", response
        assert logout_bytes[-1] == b""
    elif case == "logout_no_eof":
        assert "await_peer_close" in reached and len(mailbox.wire.rows["All"]) == 1
        assert response.get("error") == {"code": -32030, "message": "MailboxProviderError: imap_observation_unavailable"}, response
    else:
        assert reached and len(mailbox.wire.rows["All"]) == (2 if uid else 1)
        reason = {
            "unknown_fetch_attribute": "fetch", "duplicate_flags": "flags", "quoted_flag": "flags",
            "impossible_message_flags": "flags", "contradictory_list_flags": "list", "duplicate_list_flags": "list",
            "greeting_code": "response_code", "initial_capability_code": "response_code",
            "login_code": "response_code", "authenticated_capability_code": "response_code",
            "logout_no": "completion", "logout_missing": "logout", "logout_code": "response_code",
            "logout_trailing": "completion", "logout_partial": "line",
            "unrelated_search_candidate": "search", "wrong_search_source": "search",
            "missing_recent": "selection", "missing_uidnext": "selection", "missing_permanentflags": "selection",
            "login_disabled": "capability", "contradictory_recent": "fetch", "contradictory_labels": "fetch",
            "closed_first": "response_code", "closed_value": "selection", "closed_twice": "response_code",
            "closed_after_metadata": "response_code",
        }[case]
        assert response.get("error") == {
            "code": -32030, "message": f"IncompleteProviderObservation: imap_observation_{reason}",
        }, response
        if trailing:
            assert logout_bytes[-2:] == [trailing, b""]
    assert not journey.calls and not mailbox.wire.appends


@pytest.mark.parametrize("gmail", [False, True])
def test_search_refuses_one_unrelated_candidate_among_matches(env, journey, monkeypatch, gmail):
    publish_instructions(env)
    mailbox = source_wire(journey, monkeypatch)
    wire = mailbox.wire
    if not gmail:
        wire.capabilities = (b"UIDPLUS", b"MOVE")
    matching = wire.add(f"Message-ID: {ROOT.upper()}\r\n\r\nFixture\r\n".encode(), "All")
    unrelated = wire.add(b"Message-ID: <unrelated@example.test>\r\n\r\nFixture\r\n", "All")
    original_uid = wire.uid

    def search(command, *args):
        if command == "SEARCH":
            return "OK", [f"{matching} {unrelated}".encode()]
        return original_uid(command, *args)

    monkeypatch.setattr(wire, "uid", search)
    response = scheduled_rpc(journey, missing_source_hold_version=1)
    assert response.get("error") == {
        "code": -32030, "message": "IncompleteProviderObservation: imap_observation_search",
    }, response
    assert len(wire.rows["All"]) == 3 and not journey.calls and not wire.appends
