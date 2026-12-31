"""Exercise the real adapter against complete stateful IMAP responses."""

from email import policy
import html
from email.message import EmailMessage
from email.parser import BytesParser
import re
from types import SimpleNamespace

import pytest

from zylch.email.imap_mailbox import IMAPMailbox
from zylch.email.mailbox_errors import MailboxProviderError

OWNER = "owner@example.test"


def mime(mid="<one@example.test>", *, to="peer@example.test", body="Current body", multipart=False):
    message = EmailMessage()
    message["From"], message["To"], message["Subject"], message["Message-ID"] = OWNER, to, "Fixture", mid
    message.set_content(body)
    if multipart:
        message.add_alternative("<p>Current body</p>", subtype="html")
    return message.as_bytes(policy=policy.SMTP)


class Wire:
    capabilities = (b"UIDPLUS", b"MOVE", b"X-GM-EXT-1")

    def __init__(self):
        self.rows = {name: {} for name in ("Drafts", "Sent", "Trash", "All")}
        self.validity = {name: str(index + 7) for index, name in enumerate(self.rows)}
        self.next_uid = 1
        self.untagged_responses = {}
        self.moves = self.appends = 0
        self.fetches = []
        self.wrong_uid = self.bad_copyuid = self.drop_move = self.no_copyuid = self.reject_append = False

    def add(self, raw, folder="Drafts", *, labels=(), thread="77"):
        uid = str(self.next_uid)
        self.next_uid += 1
        self.rows[folder][uid] = {"raw": raw, "gid": str(int(uid) + 1000), "labels": labels, "thread": thread}
        return uid

    def list(self):
        return "OK", [f'(\\{name}) "/" "{name}"'.encode() for name in self.rows]

    def capability(self):
        return "OK", [b"IMAP4rev1 " + b" ".join(
            token.encode() if isinstance(token, str) else token for token in self.capabilities)]

    def select(self, folder, readonly=False):
        self.folder = folder.strip('"')
        self.untagged_responses["UIDVALIDITY"] = [self.validity[self.folder].encode()]
        self.untagged_responses["EXISTS"] = [str(len(self.rows[self.folder])).encode()]
        return "OK", self.untagged_responses["EXISTS"]

    def uid(self, command, *args):
        rows = self.rows[self.folder]
        if command == "SEARCH":
            criteria = args[1:]
            selected = list(rows)
            if criteria[0] == "UID":
                selected = [uid for uid in selected if uid == criteria[1]]
            elif criteria[0] == "HEADER":
                wanted = criteria[2].strip('"')
                selected = [uid for uid in selected if str(BytesParser().parsebytes(rows[uid]["raw"]).get(criteria[1]) or "") == wanted]
            elif criteria[0] == "X-GM-MSGID":
                selected = [uid for uid in selected if rows[uid]["gid"] == criteria[1]]
            elif criteria[0] == "X-GM-THRID":
                selected = [uid for uid in selected if rows[uid]["thread"] == criteria[1]]
            elif str(criteria[0]).startswith("(OR"):
                pass
            else:
                assert criteria == ("ALL",)
            return "OK", [" ".join(selected).encode()]
        if command == "FETCH":
            first, _, last = str(args[0]).partition(":")
            self.fetches.append(args)
            chosen = [uid for uid in rows if int(first) <= int(uid) <= int(last or first)]
            if self.refused in chosen:
                return "NO", [b"Some messages could not be fetched"]
            return "OK", [part for uid in chosen if uid != self.withheld for part in self.fetched(uid, rows[uid], args[1])] or [None]
        assert command == "MOVE"
        self.moves += 1
        uid = str(args[0])
        value = rows.pop(uid, None)
        if value is None or self.drop_move:
            return "OK", [b"No matching message"]
        destination = args[1].strip('"')
        new_uid = self.add(value["raw"], destination)
        self.rows[destination][new_uid]["gid"] = value["gid"]
        if self.no_copyuid:
            return "OK", [b"Moved"]
        mapped = "99999" if self.bad_copyuid else new_uid
        return "OK", [f'[COPYUID {self.validity[destination]} {uid} {mapped}] moved'.encode()]

    # What Gmail gets wrong or a connection loses, and how many bytes of messages crossed the wire.
    size_gap = missing = transferred = 0
    withheld = refused = None

    def fetched(self, uid, value, items):
        raw = value["raw"]
        section, sent = "[]", raw
        if "BODY.PEEK[HEADER]" in items:
            # Gmail folds long header lines differently here than in BODY[].
            section, sent = "[HEADER]", raw[:("\r\n" + raw.decode("latin-1")).index("\r\n\r\n") + 2]
            sent = re.sub(rb"(?m)^([^ :\r\n]+:) ", rb"\1\r\n ", sent)
        self.transferred += len(sent)
        values = {"UID": "99999" if self.wrong_uid else uid, "FLAGS": "()", "RFC822.SIZE": len(raw) - self.size_gap,
                  "X-GM-MSGID": value["gid"], "X-GM-THRID": value["thread"],
                  "X-GM-LABELS": "(" + " ".join("\\" + label for label in value["labels"]) + ")"}
        text = " ".join(f"{name} {shown}" for name, shown in values.items() if name in items)
        sequence = sorted(self.rows[self.folder], key=int).index(uid) + 1
        return [(f"{sequence} ({text} BODY{section} {{{len(sent) + self.missing}}}".encode(), sent), b")"]

    def append(self, folder, flags, date, raw):
        self.appends += 1
        if self.reject_append:
            return "NO", [b"Rejected"]
        name = folder.strip('"')
        uid = self.add(raw, name)
        return "OK", [f'[APPENDUID {self.validity[name]} {uid}] appended'.encode()]


def provider(wire, owner=OWNER, host="imap.example.test", *, port=993, mailbox_id="primary"):
    client = SimpleNamespace(email_addr=owner, imap_host=host, imap_port=port,
        smtp_host="smtp.example.test", smtp_port=587, password="fixture-only",
        _ensure_connected=lambda: wire, disconnect=lambda: None)
    return IMAPMailbox(owner, client=client, mailbox_id=mailbox_id)


def test_unflagged_multipart_draft_is_current_and_trashes_recoverably():
    wire = Wire()
    raw = mime(multipart=True)
    wire.add(raw)
    mailbox = provider(wire)
    draft, = mailbox.list_drafts()
    assert draft["raw"] == raw and "DRAFT" in draft["labels"]
    assert not draft["flags"]
    proof = mailbox.trash_draft(draft["id"], expected_identity=draft["identity"])
    assert proof["ok"] and wire.moves == 1
    assert mailbox.get_draft(draft["id"]) is None
    assert mailbox.get_message(draft["message_id"])["raw"] == raw
    assert mailbox.recover_trash(draft["identity"])["ok"]
    assert mailbox.retire_sent_draft(draft["id"], expected_identity=draft["identity"])["state"] == "absent"
    assert wire.moves == 1


@pytest.mark.parametrize("change", ["owner", "server", "uidvalidity"])
def test_handle_never_rebinds_another_owner_server_or_namespace(change):
    wire = Wire()
    wire.add(mime())
    draft, = provider(wire).list_drafts()
    mailbox = provider(wire, owner="other@example.test" if change == "owner" else OWNER,
                       host="other.example.test" if change == "server" else "imap.example.test")
    if change == "uidvalidity":
        wire.validity["Drafts"] = "999"
    with pytest.raises(MailboxProviderError):
        mailbox.trash_draft(draft["id"])
    assert wire.moves == 0 and len(wire.rows["Drafts"]) == 1


def test_external_replacement_requires_fresh_handle_and_never_reattaches():
    wire = Wire()
    old_uid = wire.add(mime())
    mailbox = provider(wire)
    original, = mailbox.list_drafts()
    del wire.rows["Drafts"][old_uid]
    wire.add(mime("<external@example.test>", to="edited@example.test", body="Saved externally"))
    assert mailbox.get_draft(original["id"]) is None
    fresh, = mailbox.list_drafts()
    assert fresh["id"] != original["id"]
    assert b"Saved externally" in fresh["raw"]
    with pytest.raises(MailboxProviderError, match="named_draft_not_found"):
        mailbox.send_draft(original["id"], mime("<send@example.test>"))


def test_replacement_moves_first_and_returns_new_exact_handle():
    wire = Wire()
    wire.add(mime())
    mailbox = provider(wire)
    original, = mailbox.list_drafts()
    result = mailbox.update_draft(original["id"], mime("<update@example.test>", body="Updated"), expected_identity=original["identity"])
    assert result["id"] != original["id"]
    assert wire.moves == wire.appends == 1
    assert len(wire.rows["Drafts"]) == len(wire.rows["Trash"]) == 1
    assert mailbox.get_draft(original["id"]) is None
    assert b"Updated" in result["raw"]


def test_reused_message_id_refuses_before_move_or_append():
    wire = Wire()
    wire.add(mime())
    mailbox = provider(wire)
    original, = mailbox.list_drafts()
    with pytest.raises(MailboxProviderError, match="message_id_reused") as failure:
        mailbox.update_draft(original["id"], mime(body="Changed"))
    assert failure.value.non_dispatch
    assert wire.moves == wire.appends == 0


def test_append_refusal_after_move_is_uncertain_partial_replacement():
    wire = Wire()
    wire.add(mime())
    mailbox = provider(wire)
    original, = mailbox.list_drafts()
    wire.reject_append = True
    with pytest.raises(MailboxProviderError, match="append_refused") as failure:
        mailbox.update_draft(original["id"], mime("<update@example.test>"))
    assert not failure.value.non_dispatch
    assert failure.value.progress["old_draft_retired"]
    assert len(wire.rows["Drafts"]) == 0 and len(wire.rows["Trash"]) == 1
    assert wire.appends == 1


@pytest.mark.parametrize("mode", ["lost_without_effect", "wrong_copyuid", "no_copyuid_but_proven"])
def test_move_acknowledgement_requires_positive_exact_outcome(mode):
    wire = Wire()
    wire.add(mime())
    mailbox = provider(wire)
    draft, = mailbox.list_drafts()
    wire.drop_move = mode == "lost_without_effect"
    wire.bad_copyuid = mode == "wrong_copyuid"
    wire.no_copyuid = mode == "no_copyuid_but_proven"
    if mode == "no_copyuid_but_proven":
        assert mailbox.trash_draft(draft["id"])["ok"]
    else:
        with pytest.raises(MailboxProviderError):
            mailbox.trash_draft(draft["id"])
    assert wire.moves == 1


def test_partial_inventory_is_failure_not_empty():
    wire = Wire()
    wire.add(mime())
    wire.wrong_uid = True
    with pytest.raises(MailboxProviderError, match="inventory_incomplete"):
        provider(wire).list_drafts()


def test_send_rechecks_snapshot_and_never_retires_before_sent(monkeypatch):
    from zylch.email import imap_mailbox_smtp
    wire = Wire()
    wire.add(mime())
    mailbox = provider(wire)
    draft, = mailbox.list_drafts()
    calls = []
    monkeypatch.setattr(imap_mailbox_smtp, "send_raw", lambda client, raw: calls.append(raw) or {"acknowledged": True})
    mailbox.send_draft(draft["id"], mime("<sending@example.test>"), expected_identity=draft["identity"])
    assert len(calls) == 1 and wire.moves == 0 and len(wire.rows["Drafts"]) == 1
    with pytest.raises(MailboxProviderError, match="changed_before_send"):
        mailbox.send_draft(draft["id"], mime("<sending2@example.test>", body="Private stale body"))
    assert len(calls) == 1


def test_sent_exact_id_and_conversation_complete_header_matching():
    wire = Wire()
    source = mime("<source@example.test>")
    reply = EmailMessage()
    reply["From"], reply["To"], reply["Subject"] = OWNER, "peer@example.test", "Re: Fixture"
    reply["Message-ID"], reply["In-Reply-To"] = "<reply@example.test>", "<source@example.test>"
    reply.set_content("Answer")
    wire.add(source, "All")
    wire.add(reply.as_bytes(policy=policy.SMTP), "All", labels=("Sent",))
    wire.add(mime("<unrelated@example.test>"), "All", thread="88")
    # A newer customer message can belong to Gmail's current thread without
    # repeating the selected source in References. It must not be omitted.
    wire.add(mime("<newer@example.test>"), "All")
    wire.add(reply.as_bytes(policy=policy.SMTP), "Sent")
    mailbox = provider(wire)
    assert len(mailbox.sent("<reply@example.test>")) == 1
    rows = mailbox.conversation("<source@example.test>")
    assert len(rows) == 3 and any("SENT" in row["labels"] for row in rows)


@pytest.mark.parametrize("escaped", [False, True])
def test_non_gmail_conversation_matches_exact_ancestry(escaped):
    class SearchWire(Wire):
        capabilities = (b"UIDPLUS", b"MOVE")

        def uid(self, command, *args):
            if command == "SEARCH" and str(args[-1]).startswith("(OR"):
                terms = re.findall(r'HEADER ([\w-]+) "((?:\\.|[^"\\])*)"', args[-1])
                selected = []
                for uid, value in self.rows[self.folder].items():
                    msg = BytesParser().parsebytes(value["raw"])
                    if any(term.lower() in str(msg.get(field, "")).lower() for field, term in terms):
                        selected.append(uid)
                return "OK", [" ".join(selected).encode()]
            return super().uid(command, *args)

    wire = SearchWire()
    root = "<source@example.test>"
    wire.add(mime(root), "All")
    target = html.escape(root) if escaped else root
    other = html.escape(root.upper()) if escaped else root.upper()
    for mid, ref in [("<reply@example.test>", target),
                     ("<other@example.test>", other),
                     ("<comment@example.test>", "(gateway " + target + ")")]:
        msg = BytesParser(policy=policy.default).parsebytes(mime(mid))
        msg["In-Reply-To"] = msg["References"] = ref
        wire.add(msg.as_bytes(policy=policy.SMTP), "All")
    rows = provider(wire).conversation(root)
    assert {row["identity"]["rfc_message_id"] for row in rows} == {root, "<reply@example.test>"}


@pytest.mark.parametrize("gmail", [False, True])
def test_conversation_proven_missing_source_only_after_stable_inventory(gmail, monkeypatch):
    class CandidateWire(Wire):
        def uid(self, command, *args):
            if command == "SEARCH" and (args[1] == "HEADER" or str(args[1]).startswith("(OR")):
                return "OK", [" ".join(self.rows[self.folder]).encode()]
            return super().uid(command, *args)

    def observe():
        return provider(wire).conversation(root)

    def refused(cause):
        with pytest.raises(MailboxProviderError, match=cause) as failure:
            observe()
        assert not hasattr(failure.value, "source_message_id")

    root = "<selected@example.test>"
    wire = CandidateWire()
    if not gmail:
        wire.capabilities = (b"UIDPLUS", b"MOVE")
    uid = wire.add(mime(root), "All")
    other = wire.add(mime("<not-selected@example.test>"), "All")
    assert len(observe()) >= 1
    del wire.rows["All"][uid]
    with pytest.raises(MailboxProviderError, match="imap_source_inventory_incomplete") as missing:
        observe()
    assert missing.value.source_message_id == root and missing.value.exact_count == 0
    assert not missing.value.non_dispatch

    first = wire.add(mime(root), "All")
    second = wire.add(mime(root), "All")
    refused("imap_source_inventory_incomplete")
    del wire.rows["All"][first]
    del wire.rows["All"][second]
    original = wire.rows["All"][other]["raw"]
    for malformed in (original.replace(b"<not-selected@example.test>", b"<>"),
                      original.replace(b"<not-selected@example.test>", b"<[id]@example.test>"),
                      b"Message-ID: <another@example.test>\r\n" + original):
        wire.rows["All"][other]["raw"] = malformed
        refused("imap_source_inventory_incomplete")
    wire.rows["All"][other]["raw"] = original
    wire.withheld = other
    refused("imap_inventory_incomplete")
    wire.withheld = None

    select = wire.select
    count = 0

    def changed_validity(*args, **kwargs):
        nonlocal count
        count += 1
        if count == 2:
            wire.validity["All"] = "999"
        return select(*args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(wire, "select", changed_validity)
        refused("imap_inventory_changed")

    search = wire.uid
    count = 0

    def changed_search(command, *args):
        nonlocal count
        if command == "SEARCH":
            count += 1
            if count == 2:
                wire.add(mime("<new@example.test>"), "All")
        return search(command, *args)

    with monkeypatch.context() as patch:
        patch.setattr(wire, "uid", changed_search)
        refused("imap_inventory_changed")

    with monkeypatch.context() as patch:
        patch.setattr(wire, "list", lambda: ("OK", []))
        refused("imap_all_folder_unavailable")
    expired = provider(wire)
    expired._deadline = 0
    with pytest.raises(MailboxProviderError, match="imap_observation_timeout") as failure:
        expired.conversation(root)
    assert not hasattr(failure.value, "source_message_id")
    for target in ("<invalid@id@example.test>", "<invalid\x07@example.test>"):
        with pytest.raises(MailboxProviderError, match="imap_source_inventory_incomplete") as failure:
            provider(wire).conversation(target)
        assert not hasattr(failure.value, "source_message_id")

    if gmail:
        uid = wire.add(mime(root), "All")

        def source_disappears(command, *args):
            if command == "SEARCH" and args[1] == "X-GM-THRID":
                wire.rows["All"].pop(uid, None)
            return search(command, *args)

        with monkeypatch.context() as patch:
            patch.setattr(wire, "uid", source_disappears)
            refused("imap_source_inventory_incomplete")
    assert wire.moves == wire.appends == 0


def test_default_factory_uses_existing_password_and_dedicated_locked_clients(monkeypatch):
    import socket
    from zylch.email import mailboxes
    from zylch.email.imap_client import IMAPClient
    mailbox = SimpleNamespace(id="primary", address=OWNER, is_primary=True,
        imap_host="imap.example.test", imap_port=993, smtp_host="smtp.example.test", smtp_port=587)
    monkeypatch.setenv("EMAIL_PASSWORD", "fixture-only")
    monkeypatch.setattr(mailboxes, "primary", lambda owner: mailbox)
    class SocketWire(Wire):
        # imaplib's constructor stores pre-login capabilities as strings.
        capabilities = ("IMAP4REV1", "AUTH=XOAUTH2")

        def __init__(self):
            super().__init__()
            self.sock = socket.socket()
            self.capability_calls = 0
            self.untagged_responses["CAPABILITY"] = [b"IMAP4rev1 AUTH=XOAUTH2"]

        def capability(self):
            self.capability_calls += 1
            buffered = self.untagged_responses.pop("CAPABILITY", [])
            return "OK", buffered + [b"IMAP4rev1 UIDPLUS MOVE X-GM-EXT-1"]

        def logout(self):
            self.sock.close()
            return "OK", []

    def connection(client):
        if client._conn is None:
            client._conn = SocketWire()
            client._deadline_connection = client._conn
        return client._conn
    monkeypatch.setattr(IMAPClient, "_ensure_connected", connection)
    first, second = IMAPMailbox(OWNER), IMAPMailbox(OWNER)
    try:
        assert first.client is not second.client and first.conn is not second.conn
        assert first.client.password == "fixture-only"
        assert first.conn.capability_calls == second.conn.capability_calls == 1
        assert "MOVE" not in first.conn.capabilities
        assert first.can_move and first.gmail_extensions
        assert first.capabilities == frozenset({"IMAP4REV1", "UIDPLUS", "MOVE", "X-GM-EXT-1"})
        assert first.client._imap_lock._is_owned() and second.client._imap_lock._is_owned()
        first.conn.add(mime())
        assert len(first.list_drafts()) == 1 and second.list_drafts() == []
        draft, = first.list_drafts()
        assert first.trash_draft(draft["id"])["ok"] and first.conn.moves == 1
        first.close()
        assert first.client._conn is None and second.client._conn is second.conn
        assert first.conn.sock.fileno() == -1 and second.conn.sock.fileno() >= 0
        assert not first.client._imap_lock._is_owned() and second.client._imap_lock._is_owned()
        first.close()
        assert second.list_drafts() == []
    finally:
        first.close()
        second.close()


@pytest.mark.parametrize("response", [
    None, (), ("OK",), ("OK", [], "unexpected"),
    ("NO", [b"IMAP4rev1 MOVE"]), ("BAD", [b"IMAP4rev1 MOVE"]),
    ("OK", None), ("OK", []), ("OK", [None]), ("OK", ["IMAP4rev1 MOVE"]),
    ("OK", [b"IMAP4rev1", b"MOVE"]), ("OK", [b""]),
    ("OK", [b"IMAP4rev1 MOVE\r\n"]), ("OK", [b"IMAP4rev1  MOVE"]),
    ("OK", [b'IMAP4rev1 "MOVE"']), ("OK", [b"MOVE"]),
    ("OK", [b"IMAP4rev1 \xff"]), ("OK", [b"IMAP4rev1 MOVE\t"]),
    ("OK", [b"IMAP4rev1 " + b"a" * 65536]),
])
def test_fresh_capability_refusal_never_falls_back_to_cached_extensions(response):
    wire = Wire()
    wire.capability = lambda: response
    with pytest.raises(MailboxProviderError, match="imap_capability_") as failure:
        provider(wire)
    assert failure.value.non_dispatch is True
    assert wire.moves == wire.appends == 0


def test_authenticated_capability_failure_is_neutral_and_known_before_effect():
    wire = Wire()
    def failed():
        raise OSError("Synthetic private provider exception")
    wire.capability = failed
    with pytest.raises(MailboxProviderError, match="imap_capability_unavailable") as failure:
        provider(wire)
    assert failure.value.non_dispatch and "private" not in str(failure.value)
    assert wire.moves == wire.appends == 0


def test_authenticated_capabilities_can_remove_stale_cached_extensions():
    wire = Wire()
    wire.capability = lambda: ("OK", [b"IMAP4rev1 UIDPLUS"])
    mailbox = provider(wire)
    assert mailbox.capabilities == frozenset({"IMAP4REV1", "UIDPLUS"})
    assert not mailbox.can_move and not mailbox.gmail_extensions


def test_close_disconnects_even_when_deadline_scope_failure_is_surfaced():
    from contextlib import contextmanager
    wire = Wire()
    disconnected = []

    @contextmanager
    def failed_scope(_deadline):
        yield
        raise OSError(9, "Synthetic closed descriptor")

    client = SimpleNamespace(email_addr=OWNER, imap_host="imap.example.test", imap_port=993,
        _ensure_connected=lambda: wire, disconnect=lambda: disconnected.append(True),
        provider_deadline=failed_scope)
    mailbox = IMAPMailbox(OWNER, client=client, mailbox_id="primary")
    with pytest.raises(MailboxProviderError, match="imap_observation_unavailable"):
        mailbox.close()
    mailbox.close()
    assert disconnected == [True]


def test_alternate_token_encoding_cannot_admit_an_alias_of_a_uid():
    import base64
    import json
    wire = Wire()
    wire.add(mime())
    mailbox = provider(wire)
    draft, = mailbox.list_drafts()
    raw = base64.urlsafe_b64decode(draft["id"] + "=" * (-len(draft["id"]) % 4))
    alias = base64.urlsafe_b64encode(json.dumps(json.loads(raw), indent=2).encode()).rstrip(b"=").decode()
    with pytest.raises(MailboxProviderError, match="identity_invalid"):
        mailbox.trash_draft(alias)
    assert wire.moves == 0


def test_snapshot_mismatch_prevents_retiring_a_changed_named_message():
    wire = Wire()
    uid = wire.add(mime())
    mailbox = provider(wire)
    draft, = mailbox.list_drafts()
    wire.rows["Drafts"][uid]["raw"] = mime(body="Unexpected replacement under same UID")
    with pytest.raises(MailboxProviderError, match="identity_changed"):
        mailbox.retire_sent_draft(draft["id"], expected_identity=draft["identity"])
    assert wire.moves == 0


class LabelsWire(Wire):
    """Keep the complete FETCH exchange and vary only the label-list grammar."""

    def __init__(self, label_list):
        super().__init__()
        self.label_list = label_list

    def uid(self, command, *args):
        status, data = super().uid(command, *args)
        if command == "FETCH" and data and isinstance(data[0], tuple):
            metadata, raw = data[0]
            metadata = metadata.replace(b"X-GM-LABELS ()", b"X-GM-LABELS " + self.label_list)
            data = [(metadata, raw), *data[1:]]
        return status, data


@pytest.mark.parametrize("label,normalized", [
    (b"Sent", "SENT"), (b"Draft", "DRAFT"), (b"Drafts", "DRAFT"),
    (b"Trash", "TRASH"), (b"Spam", "SPAM"),
])
@pytest.mark.parametrize("quoted", [False, True])
def test_reserved_gmail_labels_accept_astring_atoms_and_quoted_strings(label, normalized, quoted):
    encoded = b'"\\\\' + label + b'"' if quoted else b"\\" + label
    wire = LabelsWire(b"(" + encoded + b")")
    wire.add(mime(), "All")
    row, = provider(wire).conversation("<one@example.test>")
    assert row["labels"] == ["ALL", normalized]


def test_label_parser_preserves_quoted_escapes_and_ignores_custom_label_text():
    wire = LabelsWire(br'("Sent" "team (\\Sent)" "quote\" and slash\\" "X-GM-LABELS (\\Sent)" "{5}")')
    wire.add(mime(), "All")
    row, = provider(wire).conversation("<one@example.test>")
    assert row["labels"] == ["ALL"]


@pytest.mark.parametrize("label_list", [
    b"NIL", b'("unterminated)', br'("bad\escape")', b"((\\Sent))",
    b'("\\\\Sent""other")', b"(\\Sent", b"(\\Sent))", b"({5})",
    b'(\\Sent) X-GM-LABELS (\\Trash)', b'("line\rbreak")', b"(unquoted*label)",
    b"(" + b"a" * 65536 + b")", b"(" * 10 + b"\\Sent" + b")" * 10,
])
def test_incomplete_or_malformed_label_inventory_refuses_eligibility(label_list):
    wire = LabelsWire(label_list)
    wire.add(mime(), "All")
    with pytest.raises(MailboxProviderError, match="imap_inventory_incomplete"):
        provider(wire).conversation("<one@example.test>")


def test_label_field_after_body_literal_is_observed_and_other_fields_are_not_labels():
    class SuffixLabelsWire(Wire):
        def uid(self, command, *args):
            status, data = super().uid(command, *args)
            if command == "FETCH" and data and isinstance(data[0], tuple):
                metadata, raw = data[0]
                metadata = metadata.replace(b" X-GM-LABELS ()", b"")
                return status, [(metadata, raw), br' X-CUSTOM "X-GM-LABELS (\\Trash)" X-GM-LABELS ("\\Sent"))']
            return status, data
    wire = SuffixLabelsWire()
    wire.add(mime(), "All")
    row, = provider(wire).conversation("<one@example.test>")
    assert row["labels"] == ["ALL", "SENT"]


@pytest.mark.parametrize("gap", [138, -138], ids=["reported-smaller", "reported-larger"])
def test_a_message_whose_reported_size_differs_from_the_transfer_is_read(gap):
    wire = Wire()
    wire.size_gap = gap
    wire.add(mime())
    mailbox = provider(wire)
    draft, = mailbox.list_drafts()
    assert draft["raw"] == mime() and mailbox.get_draft(draft["id"])["identity"] == draft["identity"]
    assert mailbox.trash_draft(draft["id"], expected_identity=draft["identity"])["ok"]


@pytest.mark.parametrize("read", ["list_drafts", "draft_headers"])
def test_a_transfer_shorter_than_announced_is_refused(read):
    wire = Wire()
    wire.missing = 1
    wire.add(mime())
    with pytest.raises(MailboxProviderError, match="imap_inventory_incomplete"):
        getattr(provider(wire), read)()


def test_headers_of_two_hundred_drafts_cross_in_one_request_and_no_body_does():
    wire = Wire()
    for number in range(200):
        wire.add(mime(f"<draft-{number}@example.test>", body="x" * 5000))
    rows = provider(wire).draft_headers()
    assert [row["id"] for row in rows] == [row["id"] for row in provider(wire).list_drafts()]
    assert b"<draft-199@example.test>" in rows[-1]["headers"] and b"xxx" not in rows[-1]["headers"]
    assert wire.fetches[0] == ("1:200", "(UID FLAGS X-GM-LABELS BODY.PEEK[HEADER])") and len(wire.fetches) == 201


def test_a_draft_saved_while_the_headers_are_read_is_read_too():
    wire = Wire()
    wire.add(mime())
    fetched = wire.fetched

    def saved_meanwhile(*args):
        if len(wire.rows["Drafts"]) == 1:
            wire.add(mime("<meanwhile@example.test>"))
        return fetched(*args)
    wire.fetched = saved_meanwhile
    assert len(provider(wire).draft_headers()) == 2 and [uids for uids, _ in wire.fetches] == ["1", "2"]


def test_a_listed_draft_whose_headers_never_arrive_is_a_failure_to_read_the_folder():
    wire = Wire()
    for number in range(3):
        wire.add(mime(f"<draft-{number}@example.test>"))
    for kind in ("withheld", "refused"):
        setattr(wire, kind, "2")
        with pytest.raises(MailboxProviderError, match="imap_inventory_incomplete"):
            provider(wire).draft_headers()
        setattr(wire, kind, None)
    assert len(provider(wire).draft_headers()) == 3


def test_a_draft_the_server_refuses_once_does_not_hide_the_others():
    wire = Wire()
    for number in range(5):
        wire.add(mime(f"<draft-{number}@example.test>"))
    wire.refused = "2"
    fetched = wire.fetched

    def recovered(*args):
        wire.refused = None
        return fetched(*args)
    wire.fetched = recovered
    assert len(provider(wire).draft_headers()) == 5


@pytest.mark.parametrize("labels", [b"NIL", b"(unquoted*label)", b"((\\Sent))", b"(" + b"a" * 65536 + b")"])
def test_labels_nobody_can_read_do_not_hide_a_draft(labels):
    wire = LabelsWire(labels)
    wire.add(mime())
    wire.add(mime("<two@example.test>"))
    assert len(provider(wire).draft_headers()) == 2


@pytest.mark.parametrize("always", [False, True], ids=["once", "always"])
def test_headers_answered_with_nil_are_not_delivered(always):
    class Absent(Wire):
        def fetched(self, uid, value, items):
            if uid == "2" and (always or len(self.fetches) == 1):
                return [b"2 (UID 2 FLAGS () X-GM-LABELS () BODY[HEADER] NIL)"]
            return super().fetched(uid, value, items)
    wire = Absent()
    wire.add(mime())
    wire.add(mime("<two@example.test>"))
    if always:
        with pytest.raises(MailboxProviderError, match="imap_inventory_incomplete"):
            provider(wire).draft_headers()
    else:
        assert b"<two@example.test>" in provider(wire).draft_headers()[1]["headers"]


def test_a_deleted_draft_asked_for_alone_is_not_current():
    class Deleted(LabelsWire):
        def fetched(self, uid, value, items):
            (text, sent), end = super().fetched(uid, value, items)
            return [(text.replace(b"FLAGS ()", b"FLAGS (\\Deleted)"), sent), end]
    wire = Deleted(b"(unquoted*label)")
    wire.add(mime())
    assert provider(wire).draft_headers() == [] and len(wire.fetches) == 2


def test_labels_sent_as_literals_and_responses_nobody_asked_for_are_read():
    class Chatty(Wire):
        def fetched(self, uid, value, items):
            (text, sent), end = super().fetched(uid, value, items)
            before, after = text.split(b"X-GM-LABELS ()")
            return [b"9 (FLAGS (\\Seen))", (before + b"X-GM-LABELS ({4}", b'a"b)'), (b" \\Sent)" + after, sent), end]
    wire = Chatty()
    wire.add(mime(), "All")
    row, = provider(wire).conversation("<one@example.test>")
    assert row["labels"] == ["ALL", "SENT"] and row["raw"] == mime()


@pytest.mark.parametrize("identity", ["<[0a1b]@example.test>", "<>"])
def test_a_message_id_the_parser_fails_on_does_not_stop_the_reading(identity):
    wire = Wire()
    wire.add(b"From: a@example.test\r\nMessage-ID: " + identity.encode() + b"\r\nSubject: Odd\r\n\r\nBody\r\n")
    wire.add(mime())
    mailbox = provider(wire)
    odd, plain = mailbox.list_drafts()
    assert odd["identity"]["rfc_message_id"] == "" and plain["identity"]["rfc_message_id"] == "<one@example.test>"
    assert len(mailbox.draft_headers()) == 2


def test_a_folder_name_sent_as_a_literal_does_not_hide_the_drafts_folder():
    class Quoted(Wire):
        def list(self):
            status, folders = super().list()
            return status, [(b'(\\HasNoChildren) "/" {5}', b'a"b"c'), b"", *folders]
    wire = Quoted()
    wire.add(mime())
    assert len(provider(wire).list_drafts()) == 1


def test_a_session_transfers_the_body_of_a_large_draft_once():
    wire = Wire()
    large = mime(body=("x" * 70 + "\n") * 40000)
    wire.add(large)
    mailbox = provider(wire)
    draft = mailbox.get_draft(provider(wire).draft_headers()[0]["id"])
    assert draft["raw"] == large
    result = mailbox.update_draft(draft["id"], mime("<new@example.test>", body="Short"), expected_identity=draft["identity"])
    assert b"Short" in result["raw"] and wire.moves == wire.appends == 1
    assert len(large) < wire.transferred < len(large) + 10000


def test_a_body_that_is_not_the_one_already_read_is_transferred_again():
    wire = Wire()
    uid = wire.add(mime())
    mailbox = provider(wire)
    draft = mailbox.get_draft(mailbox.draft_headers()[0]["id"])
    wire.rows["Drafts"][uid]["raw"] = mime(body="A longer body than before")
    with pytest.raises(MailboxProviderError, match="imap_draft_identity_changed"):
        mailbox.trash_draft(draft["id"], expected_identity=draft["identity"])
    assert wire.moves == 0


@pytest.mark.parametrize("method,step", [("list", "LIST"), ("select", "EXAMINE"), ("uid", "UID SEARCH")])
def test_provider_failure_logs_step_and_class_without_mail_content(monkeypatch, caplog, method, step):
    wire = Wire()
    mailbox = provider(wire)
    def failed(*args, **kwargs):
        raise TimeoutError("private@example.test secret-subject fixture-password")
    monkeypatch.setattr(wire, method, failed)
    with pytest.raises(MailboxProviderError, match="imap_provider_unavailable"):
        mailbox.draft_headers()
    assert step in caplog.text and "TimeoutError" in caplog.text
    for private in ("private@example.test", "secret-subject", "fixture-password"):
        assert private not in caplog.text


def test_interrupted_transport_aborts_before_logout(monkeypatch):
    from zylch.email.imap_client import IMAPClient

    wire = Wire()
    client = IMAPClient(email_addr=OWNER, password="fixture-only", imap_host="imap.example.test")
    client._conn = wire
    class Socket:
        closed = False
        def settimeout(self, seconds):
            pass
        def shutdown(self, *_):
            self.closed = True
        def close(self):
            self.closed = True
    wire.sock = Socket()
    logouts = []
    wire.noop = lambda: ("OK", [])
    wire.shutdown = wire.sock.close
    def logout():
        logouts.append(True)
        raise TimeoutError("interrupted stream")
    wire.logout = logout
    mailbox = IMAPMailbox(OWNER, client=client, mailbox_id="primary")
    def timeout(*args, **kwargs):
        raise TimeoutError("LIST did not arrive")
    monkeypatch.setattr(wire, "list", timeout)
    with pytest.raises(MailboxProviderError, match="imap_provider_unavailable"):
        mailbox.draft_headers()
    assert client._conn is None and wire.sock.closed
    mailbox.close()
    assert not logouts
