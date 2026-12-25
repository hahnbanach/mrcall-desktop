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
    monkeypatch.setattr("zylch.email.imap_mailbox.IMAPMailbox", lambda owner: provider(wire, owner))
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
    refused(person.ask(source_email_id=person.source, body="Mine."), "drafts_unreadable", "imap_inventory_incomplete")
    drafts.missing, drafts.refused = 0, "1"
    refused(person.ask(source_email_id=person.source, body="Mine."), "drafts_unreadable", "imap_inventory_incomplete")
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
