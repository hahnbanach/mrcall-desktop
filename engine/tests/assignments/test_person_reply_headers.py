"""Reply headers from IMAP sync through an explicit draft, send and task closure."""

import asyncio
import base64
import json
from datetime import datetime, timedelta, timezone

import pytest

from mail_fixture import ROOT
from native_mailbox import OWNER, NativeMailbox, parsed
from person_reply_fixture import CUSTOMER, journey, person, scheduled, the_draft, people
from test_scheduled_reply_generation import invoke
from tests.email.fake_imap import FakeFolder, build_raw_message, make_client
from zylch.email import mailboxes
from zylch.services.sync_service import SyncService
from zylch.storage import database as db
from zylch.storage.models import Email, TaskItem
from zylch.storage.storage import Storage


@pytest.fixture
def incoming(person, monkeypatch):
    folder = FakeFolder()
    monkeypatch.setattr(mailboxes, "build_imap_client", lambda box: make_client({"INBOX": folder}, email_addr=box.address))
    monkeypatch.setattr("zylch.storage.storage._generate_email_embedding", lambda email: None)
    with db.get_session() as session:
        session.query(Email).delete()

    def sync():
        result = asyncio.run(SyncService(owner_id=OWNER, supabase_storage=Storage()).sync_emails(days_back=30))
        assert not result["errors"], result

    def add(raw, uid=1):
        folder.add(uid, raw)
        sync()
        with db.get_session() as session:
            return session.query(Email).order_by(Email.date_timestamp).first().to_dict()

    return folder, sync, add


def message(mid=ROOT, sender=CUSTOMER, reply_to="", headers="", *, hours_ago=3):
    raw = build_raw_message(mid, from_addr=sender, to_addr=OWNER,
                            date=datetime.now(timezone.utc) - timedelta(hours=hours_ago))
    return raw.replace(b"Subject:", (f"Reply-To: {reply_to}\r\n" + headers + "Subject:").encode(), 1)


def send_and_close(person, incoming, row, draft):
    from zylch.rpc.dispatch import dispatch_raw

    store = Storage()
    assert store.store_task_item(OWNER, {"event_type": "email", "event_id": row["id"], "title": "Answer",
        "action_required": True, "sources": {"emails": [row["id"]]}})
    with db.get_session() as session:
        session.query(TaskItem).update({"created_at": datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=2)})
    sent = asyncio.run(dispatch_raw(json.dumps({"jsonrpc": "2.0", "id": 2, "method": "drafts.send",
        "params": {"draft_id": draft["draft_id"], "request_key": "header-test-send-key-0001"}}), lambda *a: None))["result"]
    assert sent["ok"], sent
    assert people(parsed(NativeMailbox.delivered[0]), "To") == draft["to"]
    incoming[0].add(max(incoming[0].messages) + 1, NativeMailbox.delivered[0])
    incoming[1]()
    with db.get_session() as session:
        assert session.query(TaskItem).one().close_actor == "sync.email.user_replied"


@pytest.mark.parametrize("sender,reply_to,expected", [
    (CUSTOMER, "answer@example.test", ["answer@example.test"]),
    (CUSTOMER, OWNER, [CUSTOMER]),
    (CUSTOMER, "answer@example.test, second@example.test", ["answer@example.test", "second@example.test"]),
    (CUSTOMER, "broken@", [CUSTOMER]),
    (OWNER, "answer@example.test", ["answer@example.test"]),
    (OWNER, "Rossi S.r.l. <answer@example.test>", ["answer@example.test"]),
    (OWNER, 'Dott. Rossi <"answer"@example.test>', ["answer@example.test"]),
])
def test_reply_to_journey(person, incoming, sender, reply_to, expected):
    row = incoming[2](message(sender=sender, reply_to=reply_to))
    result = person.ask(thread_key=row["thread_id"], body="Answer.")
    assert result["ok"] and result["to"] == expected, result
    assert people(the_draft(), "To") == expected
    send_and_close(person, incoming, row, result)


@pytest.mark.parametrize("header,expected,unusable", [
    ("Rossi S.r.l. <info@rossi.it>", ["info@rossi.it"], False),
    ("Dott. Mario Rossi <info@rossi.it>", ["info@rossi.it"], False),
    ("info@rossi.it <info@rossi.it>", ["info@rossi.it"], False),
    ("Rossi, Mario <info@rossi.it>", ["info@rossi.it"], False),
    ("Rossi & C. <info@rossi.it>", ["info@rossi.it"], False),
    ("Mario [Acme] <info@rossi.it>", ["info@rossi.it"], False),
    ("mario@acme.it, Rossi S.p.A. <info@rossi.it>", ["mario@acme.it", "info@rossi.it"], False),
    ("info@rossi.it;", ["info@rossi.it"], False),
    ("a@x.it <b@x.it>", ["b@x.it"], False),
    ('"a@x.it" <b@x.it> (c@x.it)', ["b@x.it"], False),
    ("Rossi (a@x.it (b@x.it)) <info@rossi.it>", ["info@rossi.it"], False),
    ('"Rossi, Mario" <info@rossi.it>', ["info@rossi.it"], False),
    ("=?utf-8?b?Um9zc2kgUy5yLmwu?= <info@rossi.it>", ["info@rossi.it"], False),
    ("Müller <info@rossi.it>", ["info@rossi.it"], False),
    ("broken@, info@rossi.it", ["info@rossi.it"], True),
    ('"hidden@x.it", info@rossi.it', ["info@rossi.it"], True),
    ("broken@", ["noreply@form.example"], True),
    pytest.param('Dott. Rossi <"support"@example.test>', ["support@example.test"], False, id="quoted_local_angle"),
    pytest.param('"support"@example.test;', ["support@example.test"], False, id="quoted_local_bare"),
    pytest.param('"support"@example.test', ["support@example.test"], False, id="quoted_local_control"),
    pytest.param('"hidden@x.it" <"support"@example.test>;', ["support@example.test"], False, id="quoted_local_name"),
    pytest.param('"a,b@evil.test"@example.test, info@rossi.it;', ["info@rossi.it"], True, id="quoted_local_unusable"),
    pytest.param('Dott. Rossi <"support"@example.test>, "second"@example.test;',
                 ["support@example.test", "second@example.test"], False, id="quoted_local_multiple"),
    (OWNER, ["noreply@form.example"], False),
])
def test_web_form_reply_to(person, incoming, header, expected, unusable):
    row = incoming[2](message(sender="noreply@form.example", reply_to=header))
    result = person.ask(thread_key=row["thread_id"], body="Answer.")
    assert result["ok"] and result["to"] == expected, result
    assert any("unusable Reply-To" in warning["code"] for warning in result["warnings"]) == unusable
    assert people(the_draft(), "To") == expected
    send_and_close(person, incoming, row, result)


def test_identifier_without_at_keeps_conversation_root(person, incoming):
    from zylch.services.person_request import conversation
    root = "<20261224.ABC>"
    first = incoming[2](message(mid=root, hours_ago=4))
    incoming[2](message(mid="<new@client.test>", headers=f"References: {root} <ours@cafe124.it>\r\n"), uid=2)
    rows = conversation(OWNER, root)
    assert len(rows) == 2 and {row["thread_id"] for row in rows} == {root}
    refused = person.ask(thread_key=root, source_email_id=first["id"], body="Answer.")
    assert refused["cause"] == "source_unknown"
    result = person.ask(thread_key=root, body="Answer.")
    assert result["ok"] and str(the_draft()["In-Reply-To"]) == "<new@client.test>", result
    assert root not in str(the_draft()["References"])
    send_and_close(person, incoming, first, result)


def test_identifiers_ignore_comments_but_keep_token_parentheses():
    from zylch.utils.msgid import read_identifiers
    assert read_identifiers("(gateway <fake@example.test> (nested)) <20261224.ABC> <a(b)@x.it>") == [
        "<20261224.ABC>", "<a(b)@x.it>"]


@pytest.mark.parametrize("header", [
    ROOT + ",", ROOT + ",<parent@example.test>,<newest@example.test>",
    ROOT + "\r\n <newest@example.test>", ROOT.replace("<", "&lt;").replace(">", "&gt;"),
    "=?utf-8?b?" + base64.b64encode(ROOT.encode()).decode() + "?=",
    "(gateway) " + ROOT, ROOT + " (gateway)",
])
def test_header_identifiers_journey(person, incoming, header):
    mid = "<customer-msg@example.test> (mail gateway)"
    row = incoming[2](message(mid=mid, headers="References: " + header + "\r\n"))
    result = person.ask(thread_key=row["thread_id"], source_email_id=row["id"], body="Answer.")
    assert result["ok"], result
    assert str(the_draft()["In-Reply-To"]) == "<customer-msg@example.test>"
    assert str(the_draft()["References"]).split()[0] == ROOT
    assert row["message_id_header"] == mid
    send_and_close(person, incoming, row, result)


def test_reference_length_includes_source_and_root(person, incoming):
    refs = [f"<{number:03d}{'x'*170}@example.test>" for number in range(100)]
    row = incoming[2](message(mid="<customer-msg@example.test>", headers="References: " + "\r\n ".join(refs) + "\r\n"))
    result = person.ask(thread_key=row["thread_id"], source_email_id=row["id"], body="Answer.")
    assert result["ok"], result
    found = str(the_draft()["References"]).split()
    assert len(found) <= 100 and len(" ".join(found)) <= 16384
    assert found[0] == refs[0] and found[-2:] == [refs[-1], "<customer-msg@example.test>"]


@pytest.mark.parametrize("header,held", [("", False), ("other@example.test", True),
                                        ("Rossi S.r.l. <info@rossi.it>", True),
                                        ('Dott. Rossi <"support"@example.test>', True)])
def test_scheduled_keeps_guards_and_holds_changed_recipient(person, header, held):
    if hasattr(Email, "reply_to"):
        person.change(reply_to=header)
    result = asyncio.run(invoke(person.model, mode="draft"))
    if held:
        assert result["ok"] and result["state"] == "needs_review" and result["cause"] == "reply_to_requires_review"
        assert not NativeMailbox.drafts and not person.model.calls
    else:
        assert result["ok"] and result["state"] == "completed" and people(the_draft(), "To") == [CUSTOMER]


@pytest.mark.parametrize("available", [True, False])
def test_legacy_reply_to_lookup(person, incoming, available):
    row = incoming[2](message(reply_to="answer@example.test"))
    # Simulate the row of a database created before the column was added.
    if hasattr(Email, "reply_to"):
        person.change(row["id"], reply_to=None)
    if not available:
        incoming[0].messages.clear()
    result = person.ask(thread_key=row["thread_id"], source_email_id=row["id"], body="Answer.")
    assert result["ok"] and result["to"] == (["answer@example.test"] if available else [CUSTOMER]), result
    assert any("Reply-To" in warning["code"] for warning in result["warnings"])
    if hasattr(Email, "reply_to"):
        with db.get_session() as session:
            assert session.query(Email).filter_by(id=row["id"]).one().reply_to is None


def test_a_non_identifier_key_shared_by_customers_requires_source(person, incoming):
    first = incoming[2](message(mid="<first@example.test>", headers="References: (gateway) <first-parent@example.test>\r\n"))
    incoming[2](message(mid="<second@example.test>", sender="second@example.test",
                        headers="References: (gateway) <second-parent@example.test>\r\n"), uid=2)
    with db.get_session() as session:
        session.query(Email).update({"thread_id": "(gateway)"})
    refused = person.ask(thread_key="(gateway)", body="Answer.")
    assert refused["cause"] == "source_unknown" and len(refused["answerable"]) == 2, refused
    result = person.ask(thread_key="(gateway)", source_email_id=first["id"], body="Answer.")
    assert result["ok"] and result["to"] == [CUSTOMER], result


def test_mcp_send_uses_the_drafts_reply_to(person, journey, incoming):
    row = incoming[2](message(reply_to="answer@example.test"))
    draft = person.ask(thread_key=row["thread_id"], body="Answer.")
    assert draft["ok"] and draft["to"] == ["answer@example.test"], draft
    outcome = asyncio.run(journey.effects.send("token", "header-mcp-send-key-0001", draft["draft_id"]))
    assert outcome["ok"] and people(parsed(NativeMailbox.delivered[0]), "To") == ["answer@example.test"]


def test_certified_reply_to_is_the_original_header(person, incoming):
    from tests.email.test_pec_envelope import _envelope, _inner
    from email.utils import format_datetime
    now = format_datetime(datetime.now(timezone.utc) - timedelta(hours=3)).encode()
    raw = _envelope(_inner(extra_headers="Reply-To: answer@example.test\r\n"),
                    extra_headers="Reply-To: provider@example.test\r\n")
    raw = raw.replace(b"Tue, 29 Jul 2026 19:33:00 +0200", now).replace(b"Tue, 29 Jul 2026 19:34:00 +0200", now)
    row = incoming[2](raw)
    result = person.ask(thread_key=row["thread_id"], source_email_id=row["id"], body="Answer.")
    assert result["ok"] and result["to"] == ["answer@example.test"], result
    assert str(the_draft()["In-Reply-To"]) == row["original_message_id"]
    send_and_close(person, incoming, row, result)


def scheduled_header(person, monkeypatch, header, legacy):
    if hasattr(Email, "reply_to"):
        person.change(reply_to=None if legacy else header)
    if legacy:
        for folder in person.mail.messages.values():
            for uid, raw in folder.items():
                if str(parsed(raw)["Message-ID"]) == ROOT:
                    raw = raw.replace(b"From:", f"Reply-To: {header}\nFrom:".encode(), 1)
                    folder[uid] = raw
                    monkeypatch.setattr(NativeMailbox, "conversation", lambda self, target, raw=raw: [
                        {"message_id": "native-source", "raw": raw, "labels": ["INBOX"]}])


@pytest.mark.parametrize("header,held", [("", False), ("other@example.test", True),
                                        ("Rossi S.r.l. <info@rossi.it>", True),
                                        ('Dott. Rossi <"support"@example.test>', True)])
@pytest.mark.parametrize("legacy", [False, True])
def test_installed_kernel_accepts_scheduled_draft_or_review_hold(person, monkeypatch, capsys, header, held, legacy):
    """Run the kernel's real scheduled admission and receipt guard against the engine's RPC."""
    from types import SimpleNamespace
    kernel = pytest.importorskip("cs.interactive_draft")
    from cs import task_assignment
    from zylch.rpc.dispatch import dispatch_raw

    scheduled_header(person, monkeypatch, header, legacy)

    def call(settings, method, params, timeout=None):
        response = asyncio.run(dispatch_raw(json.dumps({"jsonrpc": "2.0", "id": 1, "method": method,
                                                       "params": params}), lambda *a: None))
        assert "error" not in response, response
        return response["result"]

    monkeypatch.setattr(kernel.rpc, "call_sync", call)
    monkeypatch.setattr(kernel.observability_operations, "record", lambda *a, **k: None)
    monkeypatch.setattr(kernel, "_prepared", lambda *a, **k: None)
    monkeypatch.setattr(task_assignment, "_observe_account_projection", lambda *a, **k: None)
    settings = SimpleNamespace(engine_owner_uid="alice", account_map={}, cs_triage_mode="draft")
    args = SimpleNamespace(thread_id=ROOT, source_id=person.source, operation_id="scheduled-header-cli-0001",
                           timeout=150, message=None)
    assert kernel._scheduled_reply(settings, args, "draft") == 0
    receipt = json.loads(capsys.readouterr().out)
    if held:
        assert receipt["state"] == "needs_review" and receipt["cause"] == "reply_to_requires_review"
        assert not person.model.calls and not NativeMailbox.drafts
    else:
        assert receipt["state"] == "completed" and people(the_draft(), "To") == [CUSTOMER]


def test_find_and_replace_older_draft_with_correct_reply_to(person, incoming):
    from person_reply_fixture import put_draft
    from zylch.services.mailbox_draft_mime import build
    row = incoming[2](message(reply_to="answer@example.test"))
    old = put_draft(build(OWNER, to=[CUSTOMER], subject="Re: Subject", body="Old.",
                          in_reply_to=ROOT, references=[ROOT]))
    found = person.ask(thread_key=row["thread_id"], body="Answer.")
    assert found["cause"] == "draft_exists" and found["existing_draft"]["id"] == old
    replaced = person.ask(thread_key=row["thread_id"], body="Answer.", replace_draft_id=old)
    assert replaced["ok"] and replaced["to"] == ["answer@example.test"], replaced
    assert people(the_draft(), "To") == ["answer@example.test"] and len(NativeMailbox.trash) == 1
    send_and_close(person, incoming, row, replaced)


@pytest.mark.parametrize("header", ["answer@example.test", 'Dott. Rossi <"answer"@example.test>',
                                    '"answer"@example.test;'])
def test_installed_kernel_prints_reply_to_and_sends_named_draft(person, incoming, monkeypatch, tmp_path, capsys, header):
    from types import SimpleNamespace
    kernel = pytest.importorskip("cs.interactive_draft")
    from zylch.rpc.dispatch import dispatch_raw

    row = incoming[2](message(reply_to=header))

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
    args = SimpleNamespace(thread_id=row["thread_id"], source_id=row["id"], operation_id="person-header-cli-0001",
                           timeout=150, body_file=str(body), message=None)
    assert kernel._person_reply(settings, args) == 0
    printed = capsys.readouterr()
    assert "Reply-To" in printed.err and "answer@example.test" in printed.err
    draft = json.loads(printed.out)
    args = SimpleNamespace(draft_id=draft["draft_id"], operation_id="person-header-send-0001", timeout=150)
    assert kernel.named_action(settings, args, "send") == 0
    assert json.loads(capsys.readouterr().out)["state"] == "sent"
    assert people(parsed(NativeMailbox.delivered[0]), "To") == ["answer@example.test"]


def test_stored_legacy_identifiers_remain_readable_through_the_reply(person, incoming):
    headers = ROOT + ",<parent@example.test>,<newest@example.test>"
    row = incoming[2](message(mid="<customer-msg@example.test> (gateway)", headers="References: " + headers + "\r\n"))
    person.change(row["id"], thread_id=headers, references=headers)
    result = person.ask(thread_key=headers, source_email_id=row["id"], body="Answer.")
    assert result["ok"], result
    assert str(the_draft()["In-Reply-To"]) == "<customer-msg@example.test>"
    assert str(the_draft()["References"]).split() == [ROOT, "<parent@example.test>", "<newest@example.test>", "<customer-msg@example.test>"]
    send_and_close(person, incoming, row, result)


def test_legacy_alias_follows_valid_root_to_newly_synced_mail(person, incoming):
    parent = "<common-parent@example.test>"
    older = incoming[2](message(mid="<older@example.test>", headers=f"References: (gateway) {parent}\r\n",
                               hours_ago=5))
    person.change(older["id"], thread_id="(gateway)", references=f"(gateway) {parent}")
    incoming[2](message(mid="<newer@example.test>", sender="newer@example.test",
                        headers=f"References: {parent} <older@example.test>\r\n", hours_ago=3), uid=2)
    with db.get_session() as session:
        newer = session.query(Email).filter_by(message_id_header="<newer@example.test>").one().to_dict()
    named = person.ask(thread_key="(gateway)", source_email_id=older["id"], check=True)
    assert named["ok"] and [row["id"] for row in named["newer_messages"]] == [newer["id"]], named
    chosen = person.ask(thread_key="(gateway)", body="Answer.")
    assert chosen["ok"] and chosen["source"]["id"] == newer["id"] and chosen["to"] == ["newer@example.test"], chosen
    send_and_close(person, incoming, newer, chosen)


def test_legacy_contact_form_behind_an_own_mail_is_chosen(person, incoming):
    form = incoming[2](message(sender=OWNER, reply_to="answer@example.test", hours_ago=5))
    incoming[2](message(mid="<ordinary-own@example.test>", sender=OWNER,
                        headers=f"References: {ROOT}\r\n", hours_ago=4), uid=2)
    if hasattr(Email, "reply_to"):
        with db.get_session() as session:
            session.query(Email).update({"reply_to": None})
    result = person.ask(body="Answer.")
    assert result["ok"] and result["source"]["id"] == form["id"] and result["to"] == ["answer@example.test"], result
    assert people(the_draft(), "To") == ["answer@example.test"]
    send_and_close(person, incoming, form, result)


def test_legacy_own_sender_lookup_is_bounded_to_newest_three(person, incoming, monkeypatch):
    from zylch.email.imap_client import IMAPClient

    folder, sync, _ = incoming
    for uid in range(1, 5):
        folder.add(uid, message(mid=f"<own-{uid}@example.test>", sender=OWNER,
                               reply_to="answer@example.test" if uid == 1 else "",
                               headers=f"References: {ROOT}\r\n", hours_ago=7-uid))
    sync()
    if hasattr(Email, "reply_to"):
        with db.get_session() as session:
            session.query(Email).update({"reply_to": None})
    original, attempted = IMAPClient.get_message, []

    def observe(client, message_id, **kwargs):
        attempted.append(message_id)
        return original(client, message_id, **kwargs)

    monkeypatch.setattr(IMAPClient, "get_message", observe)
    result = person.ask(check=True)
    assert result["cause"] == "no_answerable_mail", result
    assert attempted == [f"<own-{uid}@example.test>" for uid in (4, 3, 2)]


def test_legacy_own_sender_is_not_read_when_external_mail_is_answerable(person, incoming, monkeypatch):
    from zylch.email.imap_client import IMAPClient

    customer = incoming[2](message(hours_ago=5))
    incoming[2](message(mid="<own@example.test>", sender=OWNER, reply_to="answer@example.test",
                        headers=f"References: {ROOT}\r\n", hours_ago=4), uid=2)
    if hasattr(Email, "reply_to"):
        with db.get_session() as session:
            session.query(Email).filter_by(message_id_header="<own@example.test>").update({"reply_to": None})
    original, attempted = IMAPClient.get_message, []

    def observe(client, message_id, **kwargs):
        attempted.append(message_id)
        return original(client, message_id, **kwargs)

    monkeypatch.setattr(IMAPClient, "get_message", observe)
    result = person.ask(check=True)
    assert result["ok"] and result["source"]["id"] == customer["id"], result
    assert not attempted


@pytest.mark.parametrize("header,held", [(OWNER, False), ("broken@", False), ("answer@example.test", True)])
def test_legacy_scheduled_send_uses_live_header_before_any_effect(person, monkeypatch, header, held):
    scheduled_header(person, monkeypatch, header, True)
    result = asyncio.run(invoke(person.model, mode="send"))
    if held:
        assert result["ok"] and result["state"] == "needs_review" and result["cause"] == "reply_to_requires_review", result
        assert not person.model.calls and not NativeMailbox.delivered
    else:
        assert result["ok"] and result["state"] == "sent", result
        assert people(parsed(NativeMailbox.delivered[0]), "To") == [CUSTOMER]

@pytest.mark.parametrize("escaped", [False, True])
def test_installed_kernel_scheduled_send_holds_unsynced_human_answer(person, monkeypatch, tmp_path, capsys, escaped):
    import html
    from types import SimpleNamespace
    kernel = pytest.importorskip("cs.interactive_draft")
    from cs import task_assignment
    from zylch.rpc.dispatch import dispatch_raw
    from zylch.services.task_assignment_projection import project

    target = html.escape(ROOT) if escaped else ROOT
    person.mail.add("<unsynced-human@example.test>", OWNER, CUSTOMER, folder='"Sent"', store=False,
                    headers={"In-Reply-To": target, "References": target})
    observed = project(ROOT)

    def call(settings, method, params, timeout=None):
        response = asyncio.run(dispatch_raw(json.dumps({"jsonrpc": "2.0", "id": 1, "method": method,
                                                       "params": params}), lambda *a: None))
        assert "error" not in response, response
        return response["result"]

    monkeypatch.setattr(kernel.rpc, "call_sync", call)
    monkeypatch.setattr(kernel.observability_operations, "record", lambda *a, **k: None)
    holds = []
    monkeypatch.setattr(kernel.observability_operations, "assignment_hold",
                        lambda settings, result, root: holds.append((root, result)))
    monkeypatch.setattr(kernel, "_prepared", lambda *a, **k: None)
    monkeypatch.setattr(task_assignment, "_observe_account_projection", lambda *a, **k: None)
    monkeypatch.setenv("CS_OPERATOR_HEADLESS", "1")
    monkeypatch.setenv("CS_HEADLESS_SEND", "1")
    settings = SimpleNamespace(engine_owner_uid="alice", account_map={}, cs_triage_mode="send",
                               pause_path=tmp_path / "pause")
    args = SimpleNamespace(thread_id=ROOT, source_id=person.source, operation_id="scheduled-sent-header-0001",
                           timeout=150, message=None)
    kernel._scheduled_reply(settings, args, "send")
    receipt = json.loads(capsys.readouterr().out)
    assert not NativeMailbox.transmissions and not person.model.calls, receipt
    assert observed["state"] == "unknown" and observed["hold_auto_reply"] and not observed["complete"], observed
    assert holds and holds[-1][0] == ROOT and holds[-1][1]["hold_auto_reply"]
    assert observed["reply_evidence"][0]["reason"] == "SENT_REPLY_NOT_SYNCED"
    assert receipt.get("state") != "sent"
