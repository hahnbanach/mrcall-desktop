"""What the other drafts of the mailbox may not do to a person's reply.

The real IMAP adapter reads a synthetic Drafts folder here, so these tests see
what is transferred and what Gmail reports about it.
"""

import pytest

from mail_fixture import ROOT
from native_mailbox import OWNER, parsed
from person_reply_fixture import CUSTOMER, journey, person, scheduled, text_of  # noqa: F401 (fixtures)
from test_person_reply_causes import OTHER, malformed, refused, saved
from tests.email.test_imap_mailbox import Wire, provider

MEGABYTE = 1 << 20
SMALL = 100_000


@pytest.fixture
def drafts(person, monkeypatch):  # noqa: F811
    """The wire behind the Drafts folder of the person's mailbox."""
    wire = Wire()
    monkeypatch.setattr("zylch.email.imap_mailbox.IMAPMailbox", lambda owner, **kwargs: provider(wire, owner))
    return wire


def heavy(raw, megabytes=25):
    """The same draft with a body of this size."""
    line = b"x" * 76 + b"\r\n"
    return raw.replace(b"Already here\r\n", b"Already here\r\n" + line * (megabytes * MEGABYTE // len(line)))


def attached(raw, megabytes=25):
    message = parsed(raw)
    message.add_attachment(b"\0" * (megabytes * MEGABYTE * 3 // 4), maintype="application", subtype="pdf",
                           filename="offer.pdf")
    return message.as_bytes(policy=message.policy.clone(linesep="\r\n"))


def handle_of(wire, uid, owner=OWNER):
    from zylch.services.mailbox_draft_mime import handle
    with provider(wire, owner) as mailbox:
        validity = mailbox._select("Drafts")
        return handle(owner, mailbox._token({"k": "d", "f": mailbox.folder, "v": validity, "u": uid}))


def texts(wire):
    return [text_of(parsed(row["raw"])) for row in wire.rows["Drafts"].values()]


@pytest.mark.parametrize("gap", [138, -138], ids=["reported-smaller", "reported-larger"])
def test_a_size_gmail_reports_wrongly_does_not_stop_a_reply(person, drafts, gap):  # noqa: F811
    drafts.size_gap = gap
    drafts.add(saved(OTHER))
    result = person.ask(source_email_id=person.source, body="Mine.")
    assert result["ok"] and texts(drafts) == ["Already here", "Mine."], result
    replaced = person.ask(source_email_id=person.source, body="Again.", replace_draft_id=result["draft_id"])
    assert replaced["ok"] and texts(drafts) == ["Already here", "Again."], replaced


def test_a_transfer_that_breaks_is_a_folder_nobody_read(person, drafts):  # noqa: F811
    drafts.missing = 1
    drafts.add(saved(OTHER))
    for missing, refused_uid in ((1, None), (0, "1")):
        drafts.missing, drafts.refused = missing, refused_uid
        result = person.ask(source_email_id=person.source, check=True)
        assert result["ok"] and any("may contain a draft" in w["code"] for w in result["warnings"])
        refused(person.ask(source_email_id=person.source, body="Mine.", replace_draft_id=handle_of(drafts, "1")),
                "drafts_unreadable", "imap_inventory_incomplete")
    assert drafts.appends == 0


@pytest.mark.parametrize("make", [heavy, attached])
def test_a_draft_of_25_megabytes_is_never_transferred_for_another_mail(person, drafts, make):  # noqa: F811
    large = make(saved(OTHER))
    assert len(large) > 25 * MEGABYTE
    uid = drafts.add(large)
    params = {"source_email_id": person.source, "body": "Mine.", "request_key": "a-reply-beside-a-large-draft"}
    assert person.ask(source_email_id=person.source, check=True)["ok"]
    first = person.ask(**params)
    assert first["ok"] and person.ask(**params) == first
    refused(person.ask(source_email_id=person.source), "draft_exists")
    assert person.ask(source_email_id=person.source, body="Again.", replace_draft_id=first["draft_id"])["ok"]
    refused(person.ask(source_email_id=person.source, body="No.", replace_draft_id=handle_of(drafts, uid)),
            "named_draft_answers_another_mail")
    assert drafts.transferred < SMALL and drafts.rows["Drafts"][uid]["raw"] == large


def test_an_interrupted_write_is_recovered_beside_a_large_draft(person, drafts, monkeypatch):  # noqa: F811
    drafts.add(heavy(saved(OTHER)))
    append, params = drafts.append, {"source_email_id": person.source, "body": "Mine.", "request_key": "an-append-nobody-heard"}

    def lost(*args):
        append(*args)
        raise TimeoutError("saved, but nobody heard")
    with monkeypatch.context() as patch:
        patch.setattr(drafts, "append", lost)
        patch.setattr("zylch.services.mailbox_drafts.MailboxDrafts.recover", lambda self, key: {"ok": False})
        refused(person.ask(**params), "effect_unconfirmed")
    assert person.ask(**params)["ok"] and drafts.appends == 1 and drafts.transferred < SMALL


def test_the_draft_of_this_mail_is_found_among_two_hundred(person, drafts):  # noqa: F811
    for number in range(200):
        drafts.add(saved(f"<other-{number}@example.test>"))
    assert person.ask(source_email_id=person.source, check=True)["ok"] and len(drafts.fetches) == 1
    uid = drafts.add(saved())
    result = refused(person.ask(source_email_id=person.source, body="Mine."), "draft_exists")
    assert result["existing_draft"]["id"] == handle_of(drafts, uid) and drafts.appends == 0
    assert all("BODY.PEEK[HEADER]" in items for _, items in drafts.fetches)


@pytest.mark.parametrize("raw,warned", [
    (malformed(None), True), (malformed(OTHER), False),
    (b"From: a@example.test\r\nMessage-ID: <[0a1b]@example.test>\r\nTo: half-typed@\r\n\r\nx\r\n", True),
    (b"Subject: =?utf-8?b?a?=\r\nDate: never\r\nMessage-ID: <>\r\n\r\n\xff\xfe", False),
    (b"From: a@example.test\r\nContent-Type: multipart/mixed; boundary=never\r\n\r\nno parts\r\n", False),
    (b"\r\n", False),
], ids=["no-target", "other-target", "addresses", "encoded-words", "body-only", "empty"])
def test_an_odd_draft_of_another_mail_is_skipped(person, drafts, raw, warned):  # noqa: F811
    uid = drafts.add(raw)
    result = person.ask(source_email_id=person.source, body="Mine.")
    assert result["ok"], result
    assert result["warnings"] == ([{"code": "draft_unreadable", "value": handle_of(drafts, uid)}] if warned else [])
    assert drafts.rows["Drafts"][uid]["raw"] == raw


def test_an_odd_draft_of_this_mail_is_named(person, drafts):  # noqa: F811
    uid = drafts.add(f"In-Reply-To: {ROOT}\r\nSubject: =?utf-8?b?a?=\r\nMessage-ID: <[0a1b]@example.test>\r\n"
                     "Date: Mon, 1 Jan 2024 00:00:00 +99999999999999999999\r\nTo: half@\r\n\r\nx\r\n".encode())
    result = refused(person.ask(source_email_id=person.source), "draft_exists")
    assert result["existing_draft"]["id"] == handle_of(drafts, uid)
    assert result["existing_draft"]["subject"] == "=?utf-8?b?a?=" and not person.model.calls


def test_a_large_draft_is_replaced_and_transferred_once_per_session(person, drafts):  # noqa: F811
    """One session looks at it and one replaces it. Each may last two minutes, and such a draft takes 40 seconds."""
    large = heavy(saved(bcc=["boss@example.test"]))
    uid = drafts.add(large)
    result = person.ask(source_email_id=person.source, body="A new text.", replace_draft_id=handle_of(drafts, uid))
    assert result["ok"] and texts(drafts) == ["A new text."] and result["bcc"] == ["boss@example.test"], result
    assert result["to"] == [CUSTOMER] and [row["raw"] for row in drafts.rows["Trash"].values()] == [large]
    assert drafts.transferred < 2 * len(large) + SMALL


def test_a_large_draft_with_attachments_is_not_replaced(person, drafts):  # noqa: F811
    uid = drafts.add(attached(saved()))
    refused(person.ask(source_email_id=person.source, body="A new text.", replace_draft_id=handle_of(drafts, uid)),
            "named_draft_has_attachments")
    assert drafts.moves == drafts.appends == 0


def test_one_missing_header_warns_but_other_drafts_can_be_read(person, drafts):
    drafts.add(saved(OTHER))
    drafts.withheld = drafts.add(saved("<unreadable@example.test>"))
    result = person.ask(source_email_id=person.source, body="Mine.")
    assert result["ok"], result
    assert any("may answer" in warning["code"] and warning["value"] == "1"
               for warning in result["warnings"])


@pytest.mark.parametrize("other_readable", [True, False])
def test_unreadable_draft_does_not_settle_interrupted_write(person, drafts, other_readable):
    from zylch.storage.mailbox_operations import MailboxOperations
    from zylch.storage import database as db
    operations = MailboxOperations()
    receipt, token = operations.reserve(owner=OWNER, request_key="interrupted-header-key", kind="create",
                                        target=ROOT, source=ROOT, payload_digest="0" * 64,
                                        message_id="<unknown-draft@example.test>")
    operations.advance(receipt, token, "dispatch_possible")
    with db.get_engine().begin() as conn:
        conn.exec_driver_sql("UPDATE mailbox_operation_receipts SET updated_at=updated_at-400")
    if other_readable:
        drafts.add(saved(OTHER))
    drafts.withheld = drafts.add(saved())
    result = person.ask(source_email_id=person.source, body="Mine.")
    assert result["cause"] == "effect_unconfirmed" and result["state"] == "uncertain", result
    assert drafts.appends == 0


@pytest.mark.parametrize("other_readable", [True, False])
def test_missing_headers_of_named_replacement_refuse(person, drafts, other_readable):
    if other_readable:
        drafts.add(saved(OTHER))
    drafts.withheld = drafts.add(saved())
    result = person.ask(source_email_id=person.source, body="Mine.", replace_draft_id=handle_of(drafts, drafts.withheld))
    assert result["cause"] == "drafts_unreadable" and drafts.appends == 0, result


@pytest.mark.parametrize("count,explicit_nil", [(1, False), (1, True), (2, True)])
def test_missing_headers_in_successful_folder_inventory_are_warned(person, drafts, monkeypatch, count, explicit_nil):
    missing = {drafts.add(saved(f"<unreadable-{index}@example.test>")) for index in range(count)}
    if explicit_nil:
        original = drafts.fetched

        def without_header(uid, value, items):
            if uid in missing and "BODY.PEEK[HEADER]" in items:
                return [f"{uid} (UID {uid} FLAGS () X-GM-LABELS () BODY[HEADER] NIL)".encode()]
            return original(uid, value, items)

        monkeypatch.setattr(drafts, "fetched", without_header)
    else:
        drafts.withheld = next(iter(missing))
    checked = person.ask(source_email_id=person.source, check=True)
    assert checked["ok"], checked
    assert len(drafts.fetches) == 1 + count
    result = person.ask(source_email_id=person.source, body="Mine.")
    assert result["ok"] and drafts.appends == 1 and not drafts.moves, result
    assert any("may answer" in warning["code"] and warning["value"] == str(count)
               for warning in result["warnings"])
    assert missing <= drafts.rows["Drafts"].keys()


def test_installed_kernel_warns_for_single_unreadable_draft(person, drafts, monkeypatch, tmp_path, capsys):
    import asyncio
    import json
    from types import SimpleNamespace
    kernel = pytest.importorskip("cs.interactive_draft")
    from zylch.rpc.dispatch import dispatch_raw

    missing = drafts.add(saved(OTHER))
    original = drafts.fetched

    def nil(uid, value, items):
        if uid == missing and "BODY.PEEK[HEADER]" in items:
            return [f"{uid} (UID {uid} FLAGS () X-GM-LABELS () BODY[HEADER] NIL)".encode()]
        return original(uid, value, items)

    def call(settings, method, params, timeout=None):
        response = asyncio.run(dispatch_raw(json.dumps({"jsonrpc": "2.0", "id": 1, "method": method,
                                                       "params": params}), lambda *a: None))
        assert "error" not in response, response
        return response["result"]

    monkeypatch.setattr(drafts, "fetched", nil)
    monkeypatch.setattr(kernel.rpc, "call_sync", call)
    monkeypatch.setattr(kernel.observability_operations, "record", lambda *a, **k: None)
    monkeypatch.setattr(kernel.observability_operations, "person_reply", lambda *a, **k: None)
    monkeypatch.setattr(kernel, "_prepared", lambda *a, **k: None)
    for key in ("CS_OPERATOR_HEADLESS", "CS_HEADLESS_SEND", "CS_OPERATOR_HEALTH_CONTEXT"):
        monkeypatch.delenv(key, raising=False)

    settings = SimpleNamespace(email_address=OWNER, self_email_set={OWNER}, db_path=tmp_path / "kernel.db")
    body = tmp_path / "reply.txt"
    body.write_text("Answer.")
    args = SimpleNamespace(thread_id=ROOT, source_id=person.source, operation_id="singleton-draft-cli-0001",
                           timeout=150, body_file=str(body), message=None)
    assert kernel._person_reply(settings, args) == 0
    printed = capsys.readouterr()
    assert "may answer this same mail" in printed.err
    result = json.loads(printed.out)
    assert result["ok"] and result["to"] == [CUSTOMER] and drafts.appends == 1
    assert missing in drafts.rows["Drafts"]


@pytest.mark.parametrize("faults,expected_reads", [((1,), 3), ((1, 2, 3), 3), ((2, 3, 4), 4)])
def test_drafts_faults_reconnect_and_new_reply_can_be_written(person, drafts, monkeypatch, faults, expected_reads):
    from zylch.email.mailbox_errors import MailboxProviderError
    from zylch.email import imap_mailbox
    connections, reads = [], []

    def open_provider(owner, *, deadline=None):
        mailbox = provider(drafts, owner)
        connections.append((mailbox, deadline))
        original = mailbox.draft_headers

        def read_headers(**kwargs):
            reads.append(mailbox)
            if len(reads) in faults:
                raise MailboxProviderError("imap_provider_unavailable")
            return original(**kwargs)

        mailbox.draft_headers = read_headers
        return mailbox

    monkeypatch.setattr(imap_mailbox, "IMAPMailbox", open_provider)
    result = person.ask(source_email_id=person.source, body="Answer.")
    assert result["ok"] and drafts.appends == 1, result
    assert len(reads) == expected_reads
    assert len(set(reads)) == expected_reads
    assert all(deadline is not None for mailbox, deadline in connections if mailbox in reads)
    assert all(m._closed for m, _ in connections)
    assert any("may contain a draft" in w["code"] for w in result["warnings"]) == (len(faults) == 3)


def test_failed_inventory_preserves_interrupted_operation(person, drafts, monkeypatch):
    from zylch.email.mailbox_errors import MailboxProviderError
    from zylch.storage.mailbox_operations import MailboxOperations
    operations = MailboxOperations()
    receipt, token = operations.reserve(owner=OWNER, request_key="interrupted-folder-key", kind="create",
                                        target=ROOT, source=ROOT, payload_digest="0" * 64,
                                        message_id="<unknown-draft@example.test>")
    operations.advance(receipt, token, "dispatch_possible")
    def failed(*args, **kwargs):
        raise MailboxProviderError("imap_provider_unavailable")
    monkeypatch.setattr(drafts, "list", failed)
    result = person.ask(source_email_id=person.source, body="Answer.")
    assert result["cause"] == "drafts_unreadable" and drafts.appends == 0
    assert operations.pending_source(OWNER, ROOT)["stage"] == "dispatch_possible"


@pytest.mark.parametrize("legacy", [False, True])
def test_rejected_login_is_not_repeated(person, monkeypatch, legacy):
    import imaplib
    from zylch.email import mailboxes
    from zylch.email.imap_client import IMAPClient
    from tests.email.test_imap_mailbox import IMAPMailbox

    person.change(reply_to=None if legacy else "")
    opens = []
    class RefusedLogin:
        def __init__(self, *args, **kwargs):
            opens.append(self)
        def login(self, *_):
            raise imaplib.IMAP4.error("AUTHENTICATIONFAILED")
        def shutdown(self):
            pass
    monkeypatch.setattr(imaplib, "IMAP4_SSL", RefusedLogin)
    monkeypatch.setattr("zylch.email.imap_mailbox.IMAPMailbox", IMAPMailbox)
    monkeypatch.setattr(mailboxes, "build_imap_client", lambda box: IMAPClient(
        email_addr=box.address, password="fixture-only", imap_host="imap.example.test"))
    result = person.ask(source_email_id=person.source, body="Answer.")
    assert result["cause"] == "draft_not_saved" and result["detail"] == "imap_login_refused"
    assert len(opens) == 1


@pytest.mark.parametrize("check", [True, False])
@pytest.mark.parametrize("expires,draft_fault", [(False, False), (True, False), (True, True)])
def test_installed_kernel_survives_slow_legacy_lookup(person, monkeypatch, tmp_path, capsys, check, expires, draft_fault):
    import asyncio
    import imaplib
    import json
    import threading
    from types import SimpleNamespace
    from zylch.email import mailboxes, imap_mailbox
    from zylch.email.imap_client import IMAPClient
    from zylch.rpc.dispatch import dispatch_raw
    from tests.email.test_imap_mailbox import IMAPMailbox

    kernel = pytest.importorskip("cs.interactive_draft")
    person.change(reply_to=None)
    wire = Wire()
    wire.rows["INBOX"] = {}
    wire.validity["INBOX"] = "33"
    opened = []

    class Socket:
        def __init__(self):
            self.closed = threading.Event()
        def settimeout(self, seconds):
            self.timeout = seconds
        def shutdown(self, *_):
            self.closed.set()

    class Server(Wire):
        def __init__(self, *args, **kwargs):
            super().__init__()
            self.rows, self.validity = wire.rows, wire.validity
            self.sock = Socket()
            self.legacy_read = False
            opened.append(self)
        def list(self):
            if self.legacy_read and self.sock.timeout <= 5:
                raise TimeoutError("Drafts LIST needs the outer timeout")
            return super().list()
        def login(self, *_):
            return "OK", [b"logged in"]
        def noop(self):
            return "OK", [b"ok"]
        def logout(self):
            self.shutdown()
            return "BYE", [b"logout"]
        def shutdown(self):
            self.sock.closed.set()
        def response(self, name):
            return name, self.untagged_responses.get(name, [b"1"])
        def uid(self, command, *args):
            if draft_fault and command == "SEARCH" and args[-1] == "ALL" and self.folder == "Drafts":
                raise TimeoutError("Drafts inventory unavailable")
            if command == "SEARCH" and str(args[-1]).startswith("(HEADER"):
                self.legacy_read = True
                if expires:
                    assert self.sock.closed.wait(6), "legacy deadline did not close the socket"
                    raise TimeoutError("slow server")
                return "OK", [b""]
            return super().uid(command, *args)

    monkeypatch.setattr(imaplib, "IMAP4_SSL", Server)
    monkeypatch.setattr(imap_mailbox, "IMAPMailbox", IMAPMailbox)
    monkeypatch.setattr(mailboxes, "build_imap_client", lambda box: IMAPClient(
        email_addr=box.address, password="fixture-only", imap_host="imap.example.test"))
    def call(settings, method, params, timeout=None):
        response = asyncio.run(dispatch_raw(json.dumps({"jsonrpc": "2.0", "id": 1, "method": method,
                                                       "params": params}), lambda *a: None))
        assert "error" not in response, response
        return response["result"]
    monkeypatch.setattr(kernel.rpc, "call_sync", call)
    monkeypatch.setattr(kernel.observability_operations, "record", lambda *a, **k: None)
    monkeypatch.setattr(kernel.observability_operations, "person_reply", lambda *a, **k: None)
    monkeypatch.setattr(kernel, "_prepared", lambda *a, **k: None)
    for key in ("CS_OPERATOR_HEADLESS", "CS_HEADLESS_SEND", "CS_OPERATOR_HEALTH_CONTEXT"):
        monkeypatch.delenv(key, raising=False)
    settings = SimpleNamespace(email_address=OWNER, self_email_set={OWNER}, db_path=tmp_path / "kernel.db")
    body = tmp_path / "reply.txt"
    body.write_text("Answer.")
    args = SimpleNamespace(thread_id=ROOT, source_id=person.source, operation_id="slow-legacy-cli-0001",
                           timeout=150, body_file=None if check else str(body), check=check, message=None)
    assert kernel._person_reply(settings, args) == 0
    printed = capsys.readouterr()
    result = json.loads(printed.out)
    assert result["ok"] and result["to"] == [CUSTOMER]
    assert "Check the recipient" in printed.err
    assert ("may contain a draft" in printed.err) == draft_fault
    assert len(opened) >= 2 and opened[0].sock.closed.is_set()
    assert len(wire.rows["Drafts"]) == (0 if check else 1)


@pytest.mark.parametrize("failure,detail", [("append", "imap_append_refused"), ("list", "imap_provider_unavailable")])
def test_unreadable_inventory_and_refused_append_names_the_write(person, drafts, monkeypatch, failure, detail):
    from zylch.email.mailbox_errors import MailboxProviderError
    from tests.email.test_imap_mailbox import IMAPMailbox

    def failed(*args, **kwargs):
        raise MailboxProviderError("imap_provider_unavailable")
    monkeypatch.setattr(IMAPMailbox, "draft_headers", failed)
    if failure == "list":
        def unavailable(*args, **kwargs):
            raise TimeoutError("folder unavailable")
        monkeypatch.setattr(drafts, "list", unavailable)
    else:
        drafts.reject_append = True
    result = person.ask(source_email_id=person.source, body="Answer.")
    assert result["cause"] == "draft_not_saved" and result["detail"] == detail, result
    assert not drafts.rows["Drafts"]


@pytest.mark.parametrize("scenario,check", [("login", True), ("login", False), ("write_login", False),
                                              ("list", False), ("late_nil", False), ("append_lost", False),
                                              ("retry_late", False), ("append_transient", False),
                                              ("append_exhausted", False), ("append_permanent", False),
                                              ("append_bad", False)])
def test_installed_kernel_recovers_passing_faults_and_warns_about_late_draft(
        person, monkeypatch, tmp_path, capsys, scenario, check):
    import asyncio
    import imaplib
    import json
    from types import SimpleNamespace
    from zylch.email import mailboxes, imap_mailbox
    from zylch.email.imap_client import IMAPClient
    from zylch.rpc.dispatch import dispatch_raw
    from zylch.storage.mailbox_operations import MailboxOperations
    from tests.email.test_imap_mailbox import IMAPMailbox

    kernel = pytest.importorskip("cs.interactive_draft")
    person.change(reply_to="")
    wire = Wire()
    opened, attempts, appended, append_attempts, warnings_before_append = [], [], [], [], []

    class Socket:
        closed = False
        def settimeout(self, seconds):
            self.timeout = seconds
        def shutdown(self, *_):
            self.closed = True
        def close(self):
            self.closed = True

    class Server(Wire):
        def __init__(self, *args, **kwargs):
            super().__init__()
            self.rows, self.validity = wire.rows, wire.validity
            self.sock = Socket()
            self.number = len(opened) + 1
            self.interrupted = False
            self.logouts = 0
            opened.append(self)
            if scenario == "late_nil" and self.number == 2:
                self.withheld = self.add(saved())
            if scenario == "retry_late" and self.number == 4:
                self.add(saved())

        def login(self, *_):
            if (scenario == "login" and self.number == 1) or (scenario == "write_login" and self.number == 3):
                raise imaplib.IMAP4.error(b"[UNAVAILABLE] Try again later")
            return "OK", [b"logged in"]

        def list(self):
            if scenario in {"list", "retry_late"} and self.number == 3:
                self.interrupted = True
                attempts.append(self)
                raise TimeoutError("LIST did not arrive")
            return super().list()

        def logout(self):
            self.logouts += 1
            if self.interrupted:
                raise TimeoutError("interrupted stream")
            self.shutdown()
            return "BYE", [b"logout"]

        def shutdown(self):
            self.sock.close()

        def append(self, folder, flags, date, raw):
            self.next_uid = max((int(uid) for rows in self.rows.values() for uid in rows), default=0) + 1
            assert self.sock.timeout > 100, "APPEND must retain its normal deadline"
            append_attempts.append(raw)
            if scenario == "append_exhausted" or (scenario == "append_transient" and len(append_attempts) == 1):
                return "NO", [b"[UNAVAILABLE] Try again later"]
            if scenario == "append_permanent":
                return "NO", [b"[OVERQUOTA] Storage exceeded"]
            if scenario == "append_bad":
                return "BAD", [b"[UNAVAILABLE] Invalid command"]
            if scenario == "retry_late" or (scenario == "append_transient" and len(append_attempts) == 2):
                from zylch.storage import database
                with database.get_engine().connect() as conn:
                    payload = conn.exec_driver_sql(
                        "SELECT payload FROM operator_reply_operations WHERE request_key = ?",
                        ("passing-fault-cli-0001",)).scalar_one()
                warnings_before_append.extend(json.loads(payload)["notes"]["warnings"])
            appended.append(raw)
            result = super().append(folder, flags, date, raw)
            if scenario == "append_lost":
                self.interrupted = True
                raise TimeoutError("APPEND acknowledgement lost")
            return result

    monkeypatch.setattr(imaplib, "IMAP4_SSL", Server)
    monkeypatch.setattr(imap_mailbox, "IMAPMailbox", IMAPMailbox)
    monkeypatch.setattr(mailboxes, "build_imap_client", lambda box: IMAPClient(
        email_addr=box.address, password="fixture-only", imap_host="imap.example.test"))
    def call(settings, method, params, timeout=None):
        response = asyncio.run(dispatch_raw(json.dumps({"jsonrpc": "2.0", "id": 1, "method": method,
                                                       "params": params}), lambda *a: None))
        assert "error" not in response, response
        return response["result"]
    monkeypatch.setattr(kernel.rpc, "call_sync", call)
    monkeypatch.setattr(kernel.observability_operations, "record", lambda *a, **k: None)
    monkeypatch.setattr(kernel.observability_operations, "person_reply", lambda *a, **k: None)
    monkeypatch.setattr(kernel, "_prepared", lambda *a, **k: None)
    for key in ("CS_OPERATOR_HEADLESS", "CS_HEADLESS_SEND", "CS_OPERATOR_HEALTH_CONTEXT"):
        monkeypatch.delenv(key, raising=False)

    settings = SimpleNamespace(email_address=OWNER, self_email_set={OWNER}, db_path=tmp_path / "kernel.db")
    body = tmp_path / "reply.txt"
    body.write_text("Answer.")
    args = SimpleNamespace(thread_id=ROOT, source_id=person.source, operation_id="passing-fault-cli-0001",
                           timeout=150, body_file=None if check else str(body), check=check, message=None)
    expected_refusal = scenario in {"append_exhausted", "append_permanent", "append_bad"}
    code = kernel._person_reply(settings, args)
    printed = capsys.readouterr()
    result = json.loads(printed.out)
    if expected_refusal:
        assert code == 3 and result["cause"] == "draft_not_saved", result
        assert len(append_attempts) == (3 if scenario == "append_exhausted" else 1)
        assert not appended and not wire.rows["Drafts"]
        receipt = MailboxOperations().read(OWNER, "prepare:" + result["operation_id"])
        assert receipt["stage"] == "not_dispatched"
        assert len({str(parsed(raw)["Message-ID"]) for raw in append_attempts}) == 1
        return
    assert code == 0 and result["ok"] and result["to"] == [CUSTOMER], result
    assert len(appended) == (0 if check else 1)
    if scenario == "login":
        assert len(opened) == (2 if check else 4)
        assert not result["warnings"]
    if scenario == "write_login":
        assert len(opened) == 4
    if scenario == "list":
        assert len(attempts) == 1 and attempts[0].sock.closed and attempts[0].logouts == 0
    if not check:
        receipt = MailboxOperations().read(OWNER, "prepare:" + result["operation_id"])
        assert receipt["stage"] == "completed" and receipt["message_id"] == str(parsed(appended[0])["Message-ID"])
    if scenario in {"late_nil", "retry_late", "append_transient"}:
        assert len(wire.rows["Drafts"]) == (1 if scenario == "append_transient" else 2)
        if scenario in {"retry_late", "append_transient"}:
            assert any("may answer this same mail" in w["code"] for w in warnings_before_append)
        if scenario == "append_transient":
            assert len(append_attempts) == 2
            assert len({str(parsed(raw)["Message-ID"]) for raw in append_attempts}) == 1
        assert "may answer this same mail" in printed.err
        # The warning is stored with the result as well as printed on the first reply.
        assert any("may answer this same mail" in w["code"] for w in result["warnings"])
        assert kernel._person_reply(settings, args) == 0
        assert "may answer this same mail" in capsys.readouterr().err
        assert len(appended) == 1
