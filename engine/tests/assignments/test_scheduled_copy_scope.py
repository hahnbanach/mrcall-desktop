"""Public scheduled draft/read paths with disposable multi-mailbox evidence."""
import asyncio
import hashlib
import json
import uuid
from datetime import datetime, timezone
from copy import copy

import pytest
from mail_fixture import ROOT
from test_mailbox_caller_journey import journey as journey
from test_mailbox_caller_journey import NativeMailbox, publish_instructions, parsed
from test_projection_mailbox_scope import connect
from zylch.rpc import task_assignments as rpc
from zylch.rpc.draft_actions import drafts_compose_reply
from zylch.services import task_assignment_evidence as evidence, task_assignment_projection as projection, task_assignment_store as store
from zylch.services import task_assignment_sent_index as sent_index
from zylch.storage import database as db
from zylch.storage.models import Email
from zylch.email.mailboxes import build_imap_client as _native_builder


@pytest.fixture
def two(journey, monkeypatch):
    first = journey.mail
    peer = copy(first)
    peer.box = connect("bob@example.test")
    peer.messages = {folder: {} for folder in first.messages}
    peer.calls = []
    providers = {first.box: first, peer.box: peer}
    monkeypatch.setattr(evidence.mailboxes, "build_imap_client", lambda box: providers[box.id].client(box))
    monkeypatch.setattr("zylch.api.token_storage.get_provider", lambda owner: "imap")
    monkeypatch.setattr("zylch.api.token_storage.get_email", lambda owner: owner)
    sent_index.clear()
    yield first, peer
    sent_index.clear()


def duplicate(first, second, **changes):
    with db.get_session() as session:
        row = session.query(Email).filter_by(id=first.root_id).one()
        values = {column.name: getattr(row, column.name) for column in Email.__table__.columns}
        values.update(id=str(uuid.uuid4()), mailbox_id=second.box, **changes)
        session.add(Email(**values))
    return values["id"]


def read(root=ROOT):
    with projection.mail.copy_scope():
        return run_rpc(rpc.project({"thread_key": root}, lambda *args: None))


def test_desktop_thread_keeps_both_selectable_copies(two):
    from zylch.rpc.methods import emails_list_by_thread
    first, peer = two
    later = datetime(2026, 12, 1, tzinfo=timezone.utc)
    peer_id = duplicate(first, peer, date=later, date_timestamp=int(later.timestamp()))
    result = run_rpc(emails_list_by_thread({"thread_id": ROOT}, None))
    assert [row["id"] for row in result["emails"]] == [first.root_id, peer_id]


def test_single_mailbox_thread_keeps_distinct_messages(journey, monkeypatch):
    from zylch.rpc.methods import emails_list_by_thread
    monkeypatch.setattr("zylch.api.token_storage.get_provider", lambda owner: "imap")
    monkeypatch.setattr("zylch.api.token_storage.get_email", lambda owner: owner)
    first = journey.mail
    later = datetime(2026, 12, 1, tzinfo=timezone.utc)
    second_id = duplicate(first, first, gmail_id="distinct-provider-uid",
                          message_id_header="<distinct@example.test>",
                          date=later, date_timestamp=int(later.timestamp()))
    result = run_rpc(emails_list_by_thread({"thread_id": ROOT}, None))
    assert [row["id"] for row in result["emails"]] == [first.root_id, second_id]


@pytest.mark.parametrize("alias", [ROOT, "<copy-alias@example.test>"])
def test_unmarked_assignment_rpc_retains_strict_projection(two, alias):
    first, peer = two
    duplicate(first, peer, thread_id=alias)
    for key in {ROOT, alias}:
        assert run_rpc(rpc.project({"thread_key": key}, None))["hold_auto_reply"]


def test_copy_evidence_uses_primary_uuid_despite_other_content_and_thread(two):
    from zylch.rpc.methods import emails_list_by_thread
    first, peer = two
    alias = "<another-thread@example.test>"
    peer_id = duplicate(first, peer, thread_id=alias, body_plain="Other copy", subject="Different subject", references="invalid",
              date=datetime(2026, 12, 1), has_attachments=True, attachment_filenames=["other.pdf"])
    result = read()
    assert result["state"] == "normal" and result["current_message_ids"] == [ROOT]
    for key, expected_id in ((ROOT, first.root_id), (alias, peer_id)):
        rows = run_rpc(emails_list_by_thread({"thread_id": key}, None))["emails"]
        assert [row["id"] for row in rows] == [expected_id]
        with projection.mail.copy_scope():
            actor, _, _ = evidence.admission()
            logical = projection.mail.preferred(projection.mail.rows(actor, key), first.box)
            assert [row["id"] for row in logical] == [first.root_id]
    assert projection.project(ROOT)["hold_auto_reply"]
    with pytest.raises(Exception):
        store.preview("assign", ROOT, 0, assignee_uid="bob")


@pytest.mark.parametrize("same_box", [False, True])
def test_duplicate_sender_conflict_or_same_box_holds(two, same_box):
    first, peer = two
    if same_box:
        duplicate(first, first, gmail_id="duplicate-provider-uid")
    else:
        duplicate(first, peer, from_email="different@example.test")
    assert read()["hold_auto_reply"]


def test_secondary_only_keeps_unmarked_reply_need_verdict(two, monkeypatch):
    from zylch.rpc.reply_queries import emails_needs_reply
    from zylch.utils.reply_need import Verdict
    first, peer = two
    mid = "<secondary-only@example.test>"
    source_id = peer.add(mid, "customer@example.test", "bob@example.test")
    async def classify(candidates):
        return [Verdict(True, "fixture", "fixture") for _ in candidates]
    monkeypatch.setattr("zylch.utils.reply_need.classify", classify)
    assert read(mid)["hold_auto_reply"]
    result = run_rpc(emails_needs_reply({"thread_ids": [mid]}, None))
    assert result["threads"][mid]["message_id"] == source_id


@pytest.mark.parametrize("synced", [True, False])
def test_peer_actual_sent_answer_is_a_hold(two, synced):
    first, peer = two
    alias = "<peer-thread-alias@example.test>"
    duplicate(first, peer, thread_id=alias)
    source = peer.add("<peer-answer@example.test>", "bob@example.test", "customer@example.test", folder='"Sent"',
                      reply=ROOT if synced else None, store=synced,
                      headers=None if synced else {"In-Reply-To": alias, "References": alias})
    for key in (ROOT, alias):
        result = read(key)
        assert result["hold_auto_reply"]
        if synced:
            assert any(item.get("source_id") == source and item["complete"] for item in result["reply_evidence"])
        else:
            assert any(item.get("reason") == "SENT_REPLY_NOT_SYNCED" for item in result["reply_evidence"])


def schedule(env, journey, monkeypatch, **params):
    from zylch.storage.storage import Storage
    Storage.get_instance()
    publish_instructions(env)
    raw = next(raw for folder in journey.mail.messages.values() for raw in folder.values() if str(parsed(raw)["Message-ID"]) == ROOT)
    monkeypatch.setattr(NativeMailbox, "conversation", lambda self, target: [{"message_id": "source", "raw": raw, "labels": ["INBOX"]}], raising=False)
    return run_rpc(drafts_compose_reply({"source_email_id": journey.mail.root_id, "thread_key": ROOT,
        "request_key": "scheduled-copy-key-0001", "mode": "draft", "operator_origin": "scheduled_operator",
        "operator_origin_version": 1, **params}, lambda *args: None))


@pytest.mark.parametrize("mode", ["draft", "send"])
@pytest.mark.parametrize("roster", ["teammate@example.test", ""])
def test_scheduled_effect_rechecks_late_colleague_answer(env, journey, monkeypatch, mode, roster):
    from zylch.services import operator_reply_operations
    from zylch.services.mailbox_drafts import MailboxDrafts
    from zylch.storage.storage import Storage
    Storage.get_instance()
    publish_instructions(env)
    monkeypatch.setenv("COLLEAGUE_ADDRESSES", roster)
    observations = []

    def conversation(self, target):
        observations.append(target)
        return [{"raw": raw, "labels": ["SENT" if folder == '"Sent"' else "INBOX"]}
                for folder, messages in journey.mail.messages.items() for raw in messages.values()]

    def send(self, raw):
        type(self).transmissions += 1
        self.delivered.append(raw)

    monkeypatch.setattr(NativeMailbox, "conversation", conversation, raising=False)
    monkeypatch.setattr(NativeMailbox, "send_message", send, raising=False)
    original = operator_reply_operations.check_mailbox_write

    def arrive_under_writer(owner, conn):
        original(owner, conn)
        journey.mail.add("<late-colleague-reply@example.test>", "teammate@example.test", "customer@example.test",
                         reply=ROOT, date="Thu, 08 Oct 2026 10:10:00 +0000", store=False)

    monkeypatch.setattr(operator_reply_operations, "check_mailbox_write", arrive_under_writer)
    params = {"source_email_id": journey.mail.root_id, "thread_key": ROOT,
              "request_key": "scheduled-late-answer-0001", "mode": mode,
              "operator_origin": "scheduled_operator", "operator_origin_version": 1}
    result = run_rpc(drafts_compose_reply(params, None))
    if roster:
        assert result["state"] == "answered" and result["ok"] and result["effect_certainty"] == "not-dispatched"
        assert NativeMailbox.creates == NativeMailbox.transmissions == 0
        receipt = MailboxDrafts("alice@example.test").operation("prepare:" + result["operation_id"])
        assert receipt["stage"] == "not_dispatched"
        assert len(observations) == 4
    else:
        assert result["state"] == ("completed" if mode == "draft" else "sent")
        assert NativeMailbox.creates == int(mode == "draft") and NativeMailbox.transmissions == int(mode == "send")
        assert len(observations) == 3
    assert run_rpc(drafts_compose_reply({**params, "recover_only": True}, None)) == result
    if roster:
        # A stop after the mailbox refusal receipt but before the operator result
        # must recover the same answer without another model or mailbox effect.
        with db.get_engine().begin() as conn:
            conn.exec_driver_sql("UPDATE operator_reply_operations SET state='uncertain',result=NULL WHERE id=?",
                                 (result["operation_id"],))
        assert run_rpc(drafts_compose_reply({**params, "recover_only": True}, None)) == result
        assert NativeMailbox.creates == NativeMailbox.transmissions == 0
        assert len(observations) == 4
    assert len(journey.calls) == 1


def test_person_reply_skips_scheduled_colleague_effect_check(env, journey, monkeypatch):
    from zylch.storage.storage import Storage
    Storage.get_instance()
    monkeypatch.setenv("COLLEAGUE_ADDRESSES", "teammate@example.test")
    journey.mail.add("<colleague-reply@example.test>", "teammate@example.test", "customer@example.test",
                     reply=ROOT, date="Thu, 08 Oct 2026 10:10:00 +0000", store=False)
    monkeypatch.setattr(NativeMailbox, "conversation", lambda *args: pytest.fail("scheduled answer read"), raising=False)
    result = run_rpc(drafts_compose_reply({"source_email_id": journey.mail.root_id, "thread_key": ROOT,
        "request_key": "person-on-covered-source-01", "body": "A person's own reply."}, None))
    assert result["ok"] and result["state"] == "completed"
    assert NativeMailbox.creates == 1 and NativeMailbox.transmissions == 0


@pytest.mark.parametrize("mode", ["draft", "send"])
@pytest.mark.parametrize("change", ["missing", "during_generation", "before_effect", "during_effect_read"])
def test_scheduled_reply_binds_colleague_roster(env, journey, monkeypatch, mode, change):
    from zylch.services import operator_reply_generation, operator_reply_operations
    from zylch.services.mailbox_drafts import MailboxDrafts
    from zylch.storage.storage import Storage
    Storage.get_instance()
    publish_instructions(env)
    teammate = "teammate@example.test"
    monkeypatch.setenv("COLLEAGUE_ADDRESSES", "" if change == "missing" else " TEAMMATE@example.test , teammate@example.test")
    observations = []

    def arrive():
        monkeypatch.setenv("COLLEAGUE_ADDRESSES", "")
        journey.mail.add("<roster-mismatch-reply@example.test>", teammate, "customer@example.test",
                         reply=ROOT, date="Thu, 08 Oct 2026 10:10:00 +0000", store=False)

    def conversation(self, target):
        observations.append(target)
        if change == "during_effect_read" and len(observations) == 4:
            arrive()
        return [{"raw": raw, "labels": ["SENT" if folder == '"Sent"' else "INBOX"]}
                for folder, messages in journey.mail.messages.items() for raw in messages.values()]

    def send(self, raw):
        type(self).transmissions += 1
        self.delivered.append(raw)

    monkeypatch.setattr(NativeMailbox, "conversation", conversation, raising=False)
    monkeypatch.setattr(NativeMailbox, "send_message", send, raising=False)
    if change == "missing":
        arrive()
    if change == "during_generation":
        generate = operator_reply_generation.generate

        async def change_roster(*args):
            value = await generate(*args)
            arrive()
            return value

        monkeypatch.setattr(operator_reply_generation, "generate", change_roster)
    if change == "before_effect":
        original = operator_reply_operations.check_mailbox_write

        def arrive_under_writer(owner, conn):
            original(owner, conn)
            arrive()

        monkeypatch.setattr(operator_reply_operations, "check_mailbox_write", arrive_under_writer)
    params = {"source_email_id": journey.mail.root_id, "thread_key": ROOT,
              "request_key": "scheduled-roster-binding-0001", "mode": mode,
              "operator_origin": "scheduled_operator", "operator_origin_version": 1,
              "colleague_roster_sha256": hashlib.sha256(json.dumps([teammate], separators=(",", ":")).encode()).hexdigest()}
    result = run_rpc(drafts_compose_reply(params, None))
    assert not result["ok"] and result["cause"] == "colleague_roster_mismatch"
    assert result["effect_certainty"] == "not-dispatched"
    assert NativeMailbox.creates == NativeMailbox.transmissions == 0
    if change in {"before_effect", "during_effect_read"}:
        receipt = MailboxDrafts("alice@example.test").operation("prepare:" + result["operation_id"])
        assert receipt["stage"] == "not_dispatched"
        assert receipt["result"]["cause"] == "colleague_roster_mismatch"
        with db.get_engine().begin() as conn:
            conn.exec_driver_sql("UPDATE operator_reply_operations SET state='uncertain',result=NULL WHERE id=?",
                                 (result["operation_id"],))
        assert run_rpc(drafts_compose_reply({**params, "recover_only": True}, None)) == result
        assert NativeMailbox.creates == NativeMailbox.transmissions == 0


def test_scheduled_roster_digest_rpc_contract(env, journey, monkeypatch):
    from zylch.rpc.dispatch import dispatch_raw
    from zylch.storage.storage import Storage
    Storage.get_instance()
    publish_instructions(env)
    monkeypatch.setenv("COLLEAGUE_ADDRESSES", "TEAMMATE@example.test, helper@example.test, teammate@example.test")
    digest = hashlib.sha256(json.dumps(["helper@example.test", "teammate@example.test"],
                                       separators=(",", ":")).encode()).hexdigest()
    raw = next(raw for folder in journey.mail.messages.values() for raw in folder.values() if str(parsed(raw)["Message-ID"]) == ROOT)
    monkeypatch.setattr(NativeMailbox, "conversation", lambda self, target: [{"raw": raw, "labels": ["INBOX"]}], raising=False)
    params = {"source_email_id": journey.mail.root_id, "thread_key": ROOT,
              "request_key": "scheduled-roster-contract-0001", "mode": "draft",
              "operator_origin": "scheduled_operator", "operator_origin_version": 1,
              "colleague_roster_sha256": digest}

    def call(fields):
        return run_rpc(dispatch_raw(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "drafts.compose_reply",
                                                "params": fields}), lambda *args: None))

    assert call({**params, "colleague_roster_sha256": "bad"})["error"]["code"] == -32602
    unmarked = {key: value for key, value in params.items() if not key.startswith("operator_origin")}
    assert call(unmarked)["error"]["code"] == -32602
    result = call(params)["result"]
    assert result["ok"] and result["state"] == "completed" and digest not in json.dumps(result)
    assert NativeMailbox.creates == 1 and NativeMailbox.transmissions == 0


def test_legacy_empty_roster_keeps_live_answer_check(env, journey, monkeypatch):
    from zylch.services import operator_reply_generation
    from zylch.storage.storage import Storage
    Storage.get_instance()
    publish_instructions(env)
    monkeypatch.setenv("COLLEAGUE_ADDRESSES", "")
    teammate = "teammate@example.test"

    def conversation(self, target):
        return [{"raw": raw, "labels": ["SENT" if folder == '"Sent"' else "INBOX"]}
                for folder, messages in journey.mail.messages.items() for raw in messages.values()]

    monkeypatch.setattr(NativeMailbox, "conversation", conversation, raising=False)
    generate = operator_reply_generation.generate

    async def activate_roster(*args):
        value = await generate(*args)
        monkeypatch.setenv("COLLEAGUE_ADDRESSES", teammate)
        journey.mail.add("<legacy-roster-reply@example.test>", teammate, "customer@example.test",
                         reply=ROOT, date="Thu, 08 Oct 2026 10:10:00 +0000", store=False)
        return value

    monkeypatch.setattr(operator_reply_generation, "generate", activate_roster)
    result = run_rpc(drafts_compose_reply({"source_email_id": journey.mail.root_id, "thread_key": ROOT,
        "request_key": "scheduled-legacy-roster-0001", "mode": "draft", "operator_origin": "scheduled_operator",
        "operator_origin_version": 1}, None))
    assert result["state"] == "answered" and result["ok"] and result["effect_certainty"] == "not-dispatched"
    assert NativeMailbox.creates == NativeMailbox.transmissions == 0


@pytest.mark.parametrize("alias", [ROOT, "<copy-alias@example.test>"])
def test_scheduled_draft_admits_primary_copy_but_send_stays_strict(env, journey, two, monkeypatch, alias):
    first, peer = two
    duplicate(first, peer, thread_id=alias, body_plain="Other copy")
    result = schedule(env, journey, monkeypatch)
    assert result["state"] == "completed" and NativeMailbox.creates == 1
    assert NativeMailbox.transmissions == 0
    with pytest.raises(Exception):
        schedule(env, journey, monkeypatch, mode="send", request_key="strict-send-key-0001")
    assert NativeMailbox.transmissions == 0


def test_scheduled_draft_rechecks_copy_conflict_under_writer(env, journey, two, monkeypatch):
    first, peer = two
    row_id = duplicate(first, peer)
    original = store.authority
    checked = []
    def authority(actor, space, root, conn, **kwargs):
        if kwargs.get("locked"):
            store.attach_profile(actor, conn)
            conn.exec_driver_sql("UPDATE assignment_profile.emails SET from_email=? WHERE id=?", ("other@example.test", row_id))
            checked.append(True)
        return original(actor, space, root, conn, **kwargs)
    monkeypatch.setattr(store, "authority", authority)
    with pytest.raises(Exception):
        schedule(env, journey, monkeypatch)
    assert checked and NativeMailbox.creates == 0 and journey.calls


def test_refusal_code_survives_rpc_log_filter(two, caplog):
    from zylch.rpc.dispatch import dispatch_raw
    first, peer = two
    duplicate(first, peer, from_email="other@example.test")
    payload = {"jsonrpc": "2.0", "id": 1, "method": "tasks.assignment.project", "params": {"thread_key": ROOT}}
    result = run_rpc(dispatch_raw(json.dumps(payload), lambda *args: None))
    assert result["result"]["hold_auto_reply"]
    assert "assignment.evidence reason=AMBIGUOUS_RFC_ANCESTOR_IDENTITY" in caplog.text
    assert ROOT not in caplog.text and first.root_id not in caplog.text


def test_scheduled_draft_rechecks_active_mailbox_inventory_under_writer(env, journey, two, monkeypatch):
    first, peer = two
    duplicate(first, peer)
    original = store.authority
    checked = []

    def authority(actor, space, root, conn, **kwargs):
        if kwargs.get("locked"):
            store.attach_profile(actor, conn)
            conn.exec_driver_sql("UPDATE assignment_profile.mailboxes SET removed_at=? WHERE id=?", ("2026-12-24", peer.box))
            checked.append(True)
        return original(actor, space, root, conn, **kwargs)

    monkeypatch.setattr(store, "authority", authority)
    with pytest.raises(Exception):
        schedule(env, journey, monkeypatch)
    assert checked and NativeMailbox.creates == 0 and journey.calls


def test_native_person_request_ignores_conflicting_secondary_copy(journey, two, monkeypatch):
    from zylch.operator_mcp.read_port import NativeReadPort

    first, peer = two
    duplicate(first, peer, from_email="different@example.test")
    port = journey.effects.port
    native = NativeReadPort(lambda: port.binding)
    monkeypatch.setattr(port, "thread", native.thread)
    result = run_rpc(journey.effects.prepare("token", "person-copy-key-0001", ROOT,
        first.root_id, [], "answer kindly"))
    assert result["state"] == "completed" and NativeMailbox.creates == 1
    assert len(journey.calls) == 1


def test_native_exact_email_read_preserves_granted_mailbox(journey, two):
    from cs.operator_read import ReadError, ReadOperator
    from zylch.operator_mcp.read_port import NativeReadPort

    first, peer = two
    peer_id = duplicate(first, peer, from_email="different@example.test")
    port = NativeReadPort(lambda: journey.effects.port.binding)
    grant = journey.effects.verifier.grant({})
    operator = ReadOperator(port)
    result = run_rpc(operator.read(grant, ROOT, first.root_id))
    assert result["source_email_id"] == first.root_id
    assert result["email"]["from_email"] == "customer@example.test"
    with pytest.raises(ReadError, match="source_not_allowed"):
        run_rpc(operator.read(grant, ROOT, peer_id))
    assert read()["hold_auto_reply"]


def test_expanded_sent_provider_logs_are_private(two, monkeypatch, caplog):
    import logging
    from mail_fixture import MailConnection
    from zylch.email import mailboxes

    first, peer = two
    providers = {first.box: first, peer.box: peer}
    # Exercise the actual builder, but attach a disposable protocol peer before any IO.
    monkeypatch.setenv("EMAIL_PASSWORD", "fixture-only")
    monkeypatch.setattr(mailboxes, "_stored_secret", lambda *args: "fixture-only")
    monkeypatch.setattr(mailboxes, "decrypt_secret", lambda *args: "fixture-only")
    # The fixture normally replaces the public builder. Restore the original
    # implementation using the reference captured before fixture installation.
    def client(box):
        value = _native_builder(box)
        value._conn = MailConnection(providers[box.id])
        return value

    monkeypatch.setattr(mailboxes, "build_imap_client", client)
    with caplog.at_level(logging.DEBUG):
        result = read()
    assert result["state"] == "normal" and any(call[0] == "SEARCH" for call in peer.calls)
    assert "bob@example.test" not in caplog.text


def historical_mailboxes(owner, count=1000):
    from sqlalchemy import insert
    from zylch.storage.models import Mailbox
    with db.get_engine().begin() as conn:
        conn.execute(insert(Mailbox), [dict(id=str(uuid.uuid4()), owner_id=owner,
            address=f"historical-{i}@example.test", is_primary=False, removed_at=datetime(2026, 12, 1))
            for i in range(count)])


def test_locked_mailbox_digest_ignores_history_and_limits_rows(two):
    from sqlalchemy import event
    from zylch.services import project_store, task_assignment_mail as mail

    actor, space, _ = evidence.admission()
    with mail.copy_scope():
        before = mail.mailbox_digest(actor)
        historical_mailboxes(actor.mailbox)
        with project_store.connection(space, write=True) as (conn, _):
            schema = store.attach_profile(actor, conn)
            statements = []
            event.listen(conn, "before_cursor_execute", lambda _c, _cur, statement, params, ctx, many: statements.append(statement))
            after = mail.mailbox_digest(actor, conn, schema)
            assert after == before
            assert any("LIMIT" in stmt.upper() and "removed_at IS NULL" in stmt for stmt in statements)


def test_locked_mailbox_digest_interrupts_sqlite_and_clears_handler(two, monkeypatch):
    import sqlite3
    from types import SimpleNamespace
    from zylch.services import project_store, task_assignment_mail as mail
    from zylch.services.task_assignment_types import AssignmentError

    actor, space, _ = evidence.admission()
    historical_mailboxes(actor.mailbox)
    with mail.copy_scope(), project_store.connection(space, write=True) as (conn, _):
        schema = store.attach_profile(actor, conn)
        ticks = iter([0.0, 41.0])
        monkeypatch.setattr(mail, "time", SimpleNamespace(monotonic=lambda: next(ticks, 41.0)))
        with pytest.raises(AssignmentError, match="inventory deadline") as interrupted:
            mail.mailbox_digest(actor, conn, schema)
        assert interrupted.value.__context__.orig.sqlite_errorcode == sqlite3.SQLITE_INTERRUPT
        assert conn.exec_driver_sql("SELECT count(*) FROM assignment_profile.mailboxes").scalar() == 1002


def run_rpc(coro):
    """Drive the real event loop even on a host that cannot wake its self-pipe."""
    def make_loop():
        loop = asyncio.new_event_loop()
        def wake():
            loop.call_later(.01, wake)
        loop.call_later(.01, wake)
        return loop
    with asyncio.Runner(loop_factory=make_loop) as runner:
        return runner.run(asyncio.wait_for(coro, timeout=30))


@pytest.fixture(autouse=True)
def wake_nested_runs(monkeypatch):
    # The operation receipt revalidates authority in its own event loop.
    monkeypatch.setattr(asyncio, "run", run_rpc)



def test_marked_sent_ignores_foreign_sender(two):
    first, peer = two
    first.add("<foreign-copy@example.test>", "outsider@example.test", "customer@example.test",
              folder='"Sent"', reply=ROOT, store=False)
    legacy = run_rpc(rpc.project({"thread_key": ROOT}, None))
    assert legacy["state"] == "normal"
    marked = {"operator_origin": "scheduled_operator", "operator_origin_version": 1}
    value = run_rpc(rpc.project({"thread_key": ROOT, **marked}, None))
    assert value["state"] == "normal" and not value["hold_auto_reply"]
    duplicate(first, peer)
    peer.add("<verified-peer-reply@example.test>", "bob@example.test", "customer@example.test",
             folder='"Sent"', reply=ROOT)
    value = run_rpc(rpc.project({"thread_key": ROOT, **marked}, None))
    assert value["hold_auto_reply"] and value["state"] == "needs-assignment"


def test_marked_authority_refusal_retains_decisive_copy_reason(two, caplog):
    first, peer = two
    duplicate(first, peer, from_email="different@example.test")
    marked = {"operator_origin": "scheduled_operator", "operator_origin_version": 1}
    value = run_rpc(rpc.project({"thread_key": ROOT, **marked}, None))
    reason = "AMBIGUOUS_RFC_ANCESTOR_IDENTITY"
    assert value["hold_auto_reply"] and value["reason"] == reason
    messages = [r.getMessage() for r in caplog.records if "assignment.evidence reason=" in r.getMessage()]
    assert messages == [f"assignment.evidence reason={reason}"]


@pytest.mark.parametrize("method", ["emails.list_by_thread", "emails.needs_reply"])
def test_marked_thread_refusal_retains_decisive_copy_reason(two, caplog, monkeypatch, method):
    from zylch.rpc import dispatch
    first, peer = two
    duplicate(first, peer, from_email="different@example.test")
    async def classify(candidates):
        assert not candidates
        return []
    monkeypatch.setattr("zylch.utils.reply_need.classify", classify)
    params = {"thread_id": ROOT} if method == "emails.list_by_thread" else {"thread_ids": [ROOT]}
    params.update(operator_origin="scheduled_operator", operator_origin_version=1)
    request = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
    value = run_rpc(dispatch._dispatch_raw(json.dumps(request), lambda *args: None))
    reason = "AMBIGUOUS_RFC_ANCESTOR_IDENTITY"
    if method == "emails.list_by_thread":
        assert value["error"]["data"]["reason"] == reason
    else:
        assert value["result"]["note"] == f"{reason} (1 thread(s) unreadable)"
    messages = [r.getMessage() for r in caplog.records if "assignment.evidence reason=" in r.getMessage()]
    assert messages == [f"assignment.evidence reason={reason}"]


def test_marked_reads_select_primary_and_keep_legacy(two, monkeypatch):
    from zylch.rpc.methods import emails_list_by_thread, system_capabilities
    from zylch.rpc.reply_queries import emails_needs_reply
    from zylch.utils.reply_need import Verdict
    first, peer = two
    alias = "<copy-variant@example.test>"
    peer_id = duplicate(first, peer, thread_id=alias)
    marked = {"operator_origin": "scheduled_operator", "operator_origin_version": 1}

    async def classify(candidates):
        return [Verdict(True, "fixture", "fixture") for _ in candidates]

    monkeypatch.setattr("zylch.utils.reply_need.classify", classify)
    capabilities = run_rpc(system_capabilities({}, None))
    assert capabilities["scheduled_copy_reads"] == capabilities["scheduled_colleague_answers"] == 1
    assert run_rpc(rpc.project({"thread_key": alias, **marked}, None))["complete"]
    assert run_rpc(emails_list_by_thread({"thread_id": alias, **marked}, None))["emails"][0]["id"] == first.root_id
    assert run_rpc(emails_needs_reply({"thread_ids": [alias], **marked}, None))["threads"][alias]["message_id"] == first.root_id
    assert run_rpc(emails_list_by_thread({"thread_id": alias}, None))["emails"][0]["id"] == peer_id
    with pytest.raises(Exception):
        run_rpc(rpc.project({"thread_key": alias, "operator_origin": "scheduled_operator"}, None))


def test_marked_secondary_only_peer_is_observable(two):
    first, peer = two
    mid = "<secondary-only-peer@example.test>"
    peer.add(mid, "sender@example.test", "bob@example.test")
    result = run_rpc(rpc.project({"thread_key": mid, "operator_origin": "scheduled_operator",
                                      "operator_origin_version": 1}, None))
    assert result["complete"] and mid in result["current_message_ids"]


def test_task_list_resolves_rfc_and_uuid_from_ordinary_create(two):
    from zylch.services import task_source_roots
    import time
    first, peer = two
    actor, _, _ = evidence.admission()
    task = {"id": "test-item", "event_type": "email", "event_id": ROOT,
            "sources": {"emails": [ROOT, first.root_id]}}
    result = task_source_roots.enrich(actor, actor.mailbox, [task], deadline=time.monotonic() + 40)
    assert result == [{**task, "source_root_state": "resolved", "thread_key": ROOT}]
    duplicate(first, peer)
    result = task_source_roots.enrich(actor, actor.mailbox, [task], deadline=time.monotonic() + 40)
    assert result[0]["source_root_state"] == "unresolved"


def test_colleague_is_not_scheduled_inbound(two, monkeypatch):
    first, _peer = two
    mid = "<colleague-reply@example.test>"
    first.add(mid, "teammate@example.test", "customer@example.test", reply=ROOT)
    monkeypatch.setenv("COLLEAGUE_ADDRESSES", "teammate@example.test")
    result = read()
    assert result["current_message_ids"] == [ROOT]
    with projection.mail.copy_scope():
        snapshot = evidence.snapshot(ROOT)
    assert all(not item.endswith(":" + mid) for item in snapshot["covered_inbound"])


def test_scheduled_compose_rejects_colleague_source(env, journey, two, monkeypatch):
    from zylch.services.operator_reply_operations import ReplyOperations, ReplyRefusal
    async def generation(*args, **kwargs):
        pytest.fail("Generation reached for a declared colleague")
    monkeypatch.setattr(ReplyOperations, "prepare", generation)
    monkeypatch.setenv("COLLEAGUE_ADDRESSES", "customer@example.test")
    with pytest.raises(ReplyRefusal, match="exact_source_required"):
        schedule(env, journey, monkeypatch)
    assert NativeMailbox.creates == NativeMailbox.transmissions == 0
