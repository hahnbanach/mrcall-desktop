"""Consequential ownership freshness and exact-ancestry regressions."""

import html
import time
from email import message_from_bytes

import pytest

from mail_fixture import MailFixture, ROOT, REPLY
from zylch.services import task_assignment_mail as identities
from zylch.services import task_assignment_projection as projection
from zylch.services import task_assignment_sent_index as index
from zylch.services.task_assignment_types import AssignmentError
from zylch.storage import database as db
from zylch.storage.models import Email


@pytest.fixture
def mail(env, monkeypatch):
    index.clear()
    fixture = MailFixture(monkeypatch)
    yield fixture
    index.clear()


def empty_sent(mail):
    mail.messages['"Sent"'].clear()
    with db.get_session() as session:
        session.query(Email).filter(Email.id == mail.reply_id).delete()


def test_exact_descendant_without_references(env, mail):
    parent = "<customer-descendant@example.test>"
    mail.add(parent, "customer@example.test", "alice@example.test", reply=ROOT)
    mail.replace_reply(reply=parent)
    uid, raw = next(iter(mail.messages['"Sent"'].items()))
    message = message_from_bytes(raw)
    del message["References"]
    mail.messages['"Sent"'][uid] = message.as_bytes()
    with db.get_session() as session:
        row = session.query(Email).filter(Email.id == mail.reply_id).one()
        row.references = None
        row.thread_id = ROOT
    found = identities.rows(projection.evidence.admission()[0], ROOT)
    assert {row["message_id_header"] for row in found} == {ROOT, REPLY, parent}
    held = projection.project(ROOT)
    assert held["state"] == "needs-assignment" and held["hold_auto_reply"]
    assert held["current_message_ids"] == sorted([ROOT, parent])


@pytest.mark.parametrize(
    "ancestor",
    [
        {"message_id": "<parent@example.test>", "in_reply_to": "<missing@example.test>"},
        {"message_id": "<parent@example.test>", "in_reply_to": "<child@example.test>"},
        {"message_id": "<parent@example.test>", "references": "<other-root@example.test>"},
    ],
)
def test_unproved_or_cyclic_ancestry_cannot_authorize(ancestor):
    message = {"message_id": "<child@example.test>", "in_reply_to": "<parent@example.test>"}
    try:
        assert not identities.belongs(message, ROOT, [ancestor, message])
    except AssignmentError:
        pass


def test_cross_mailbox_parent_rejected():
    with pytest.raises(AssignmentError):
        identities.belongs(
            {
                "message_id": "<child@example.test>",
                "in_reply_to": "<parent@example.test>",
                "mailbox_id": "a",
            },
            ROOT,
            [{"message_id": "<parent@example.test>", "in_reply_to": ROOT, "mailbox_id": "b"}],
        )


def test_conflicting_references_rejected():
    with pytest.raises(AssignmentError):
        identities.belongs(
            {"message_id": REPLY, "in_reply_to": ROOT, "references": "<foreign@example.test>"}, ROOT
        )


def test_empty_peer_and_fresh_complete_cache(env, mail):
    empty_sent(mail)
    first = projection.project(ROOT)
    assert first["complete"] and first["state"] == "normal"
    searches = len([call for call in mail.calls if call[0] == "SEARCH"])
    for _ in range(3):
        assert projection.project(ROOT)["state"] == "normal"
    assert len([call for call in mail.calls if call[0] == "SEARCH"]) == searches
    assert all(call[2][-1] != "ALL" for call in mail.calls if call[0] == "SEARCH")
    assert any(
        "HEADER References" in str(call) and "HEADER In-Reply-To" in str(call)
        for call in mail.calls
    )


@pytest.mark.parametrize("target", [ROOT, html.escape(ROOT)], ids=["plain", "escaped"])
def test_unsynced_new_sent_human_reply_invalidates_empty_cache(env, mail, target):
    empty_sent(mail)
    assert projection.project(ROOT)["state"] == "normal"
    mail.add(
        "<unsynced-human@example.test>",
        "alice@example.test",
        "customer@example.test",
        folder='"Sent"',
        headers={"In-Reply-To": target, "References": target},
        store=False,
    )
    held = projection.project(ROOT)
    assert not held["complete"] and held["hold_auto_reply"]
    assert held["reply_evidence"][0]["reason"] == "SENT_REPLY_NOT_SYNCED"


def test_new_synced_human_reply_and_uidvalidity_rebuild(env, mail):
    empty_sent(mail)
    assert projection.project(ROOT)["state"] == "normal"
    mail.add(
        "<fresh-human@example.test>",
        "alice@example.test",
        "customer@example.test",
        folder='"Sent"',
        reply=ROOT,
    )
    assert projection.project(ROOT)["state"] == "needs-assignment"
    mail.uidvalidity += 1
    assert projection.project(ROOT)["state"] == "needs-assignment"


def test_failed_rebuild_does_not_reuse_prior_empty_view(env, mail):
    empty_sent(mail)
    assert projection.project(ROOT)["state"] == "normal"
    mail.add(
        "<new-human@example.test>",
        "alice@example.test",
        "customer@example.test",
        folder='"Sent"',
        reply=ROOT,
        store=False,
    )
    mail.fail_fetch = True
    assert projection.project(ROOT)["state"] == "unknown"
    mail.fail_fetch = False
    assert projection.project(ROOT)["hold_auto_reply"]


def test_same_uid_draft_to_sent_change_uses_fresh_flags(env, mail, monkeypatch):
    original = mail.uid
    flags = [True]

    def changed(command, *args):
        status, data = original(command, *args)
        if command == "FETCH" and flags[0]:
            data = [
                (prefix.replace(b"FLAGS ()", b"FLAGS (\\Draft)"), body) for prefix, body in data
            ]
        return status, data

    monkeypatch.setattr(mail, "uid", changed)
    assert projection.project(ROOT)["state"] == "normal"
    flags[0] = False
    assert projection.project(ROOT)["state"] == "needs-assignment"


def test_expired_budget_and_failed_scope_are_never_empty_authority(env, mail):
    actor, _, current = projection.evidence.admission()
    with pytest.raises(AssignmentError):
        index.candidates(
            actor, current, identities.rows(actor, ROOT), ROOT, deadline=time.monotonic() - 1
        )
    mail.fail_search = True
    assert projection.project(ROOT)["state"] == "unknown"


def test_same_count_new_uid_not_hidden(env, mail):
    mail.replace_reply(headers={"Auto-Submitted": "auto-replied"})
    assert projection.project(ROOT)["state"] == "normal"
    mail.replace_reply()
    assert projection.project(ROOT)["state"] == "needs-assignment"


def test_private_body_is_not_in_projection(env, mail):
    mail.replace_reply(body="customer-secret-body-unique-sentinel")
    held = projection.project(ROOT)
    assert held["hold_auto_reply"] and "customer-secret-body-unique-sentinel" not in str(held)


def test_unrelated_malformed_or_duplicate_history_is_not_global_veto(env, mail):
    empty_sent(mail)
    mail.add(
        "<other@example.test>",
        "alice@example.test",
        "other@example.test",
        folder='"Sent"',
        headers={"References": "malformed-unrelated"},
        store=False,
    )
    mail.add(
        "<other@example.test>",
        "alice@example.test",
        "other@example.test",
        folder='"Sent"',
        headers={"References": "malformed-unrelated"},
        store=False,
    )
    assert projection.project(ROOT)["state"] == "normal"


def test_duplicate_related_identity_remains_held(env, mail):
    mail.add(
        REPLY,
        "alice@example.test",
        "customer@example.test",
        folder='"Sent"',
        reply=ROOT,
        store=False,
    )
    assert projection.project(ROOT)["state"] == "unknown"


def test_concurrent_requests_share_only_complete_index(env, mail, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor

    empty_sent(mail)
    actor, _, current = projection.evidence.admission()
    known = identities.rows(actor, ROOT)
    original = mail.uid
    searches = []

    def slowed(command, *args):
        if command == "SEARCH" and "HEADER Message-ID" in args[-1]:
            searches.append(1)
            time.sleep(0.03)
        return original(command, *args)

    monkeypatch.setattr(mail, "uid", slowed)
    with ThreadPoolExecutor(max_workers=2) as pool:
        pending = [
            pool.submit(
                index.candidates, actor, current, known, ROOT, deadline=time.monotonic() + 5
            )
            for _ in range(2)
        ]
        assert [item.result() for item in pending] == [[], []]
    assert searches == [1]


def test_mailbox_scope_change_does_not_reuse_absence(env, mail):
    from zylch.storage.models import Mailbox

    empty_sent(mail)
    assert projection.project(ROOT)["state"] == "normal"
    with db.get_session() as session:
        box = session.query(Mailbox).filter(Mailbox.id == mail.box).one()
        box.imap_port = 994
    mail.fail_search = True
    assert projection.project(ROOT)["state"] == "unknown"


def test_signed_source_and_closed_coverage_respect_expired_provider_budget(env, mail):
    evidence = projection.evidence
    held = evidence.reply(mail.reply_id, ROOT, deadline=time.monotonic() - 1)
    assert not held["complete"] and held["judgement"] == "UNKNOWN"
    with pytest.raises(Exception):
        evidence.snapshot(ROOT, deadline=time.monotonic() - 1)


@pytest.mark.parametrize(
    "child",
    [
        {
            "message_id": "<child@example.test>",
            "references": ROOT + " <parent@example.test>",
            "in_reply_to": "<parent@example.test>",
            "mailbox_id": "a",
        },
        {
            "message_id": "<child@example.test>",
            "references": ROOT + " <parent@example.test>",
            "mailbox_id": "a",
        },
    ],
)
def test_references_cannot_bypass_conflicting_or_cross_mailbox_ancestors(child):
    with pytest.raises(AssignmentError):
        identities.belongs(
            child,
            ROOT,
            [{"message_id": "<parent@example.test>", "in_reply_to": ROOT, "mailbox_id": "b"}],
        )
    with pytest.raises(AssignmentError):
        identities.belongs(
            child,
            ROOT,
            [
                {
                    "message_id": "<parent@example.test>",
                    "in_reply_to": "<foreign-root@example.test>",
                    "mailbox_id": "a",
                }
            ],
        )


def test_scope_invalidation_lock_wait_is_bounded_and_keeps_busy_entry(env, mail):
    import threading
    from types import SimpleNamespace

    empty_sent(mail)
    assert projection.project(ROOT)["state"] == "normal"
    actor, _, current = projection.evidence.admission()
    old_key, old = next(iter(index._entries.items()))
    held, release = threading.Event(), threading.Event()

    def busy():
        with old.lock:
            held.set()
            release.wait(2)

    thread = threading.Thread(target=busy)
    thread.start()
    assert held.wait(1)
    start = time.monotonic()
    try:
        with pytest.raises(AssignmentError):
            index._entry(
                actor, SimpleNamespace(id=mail.box), "changed-scope", time.monotonic() + 0.04
            )
        assert time.monotonic() - start < 0.15
        assert index._entries[old_key] is old and old.state is not None
    finally:
        release.set()
        thread.join(1)


@pytest.mark.parametrize("count", [24, 128])
def test_growing_references_history_has_bounded_memoized_cost(count):
    history = [{"message_id": ROOT, "mailbox_id": "a"}]
    for number in range(1, count):
        history.append(
            {
                "message_id": f"<n{number}@example.test>",
                "mailbox_id": "a",
                "references": " ".join(row["message_id"] for row in history),
                "in_reply_to": history[-1]["message_id"],
            }
        )
    started = time.monotonic()
    graph = identities.Ancestry(ROOT, history, deadline=started + 2)
    assert all(identities.belongs(row, ROOT, graph) for row in history)
    assert len(graph.memo) == count and time.monotonic() - started < 1


def test_cpu_graph_expired_budget_fails_before_any_provider_io():
    with pytest.raises(AssignmentError):
        identities.Ancestry(ROOT, [{"message_id": ROOT}], deadline=time.monotonic() - 1)


def test_duplicate_ancestor_identity_refused():
    with pytest.raises(AssignmentError):
        identities.Ancestry(ROOT, [{"message_id": ROOT}, {"message_id": ROOT}])


@pytest.mark.parametrize("mailbox_count", [1, 2])
@pytest.mark.parametrize("with_colleagues", [False, True])
def test_marked_independent_roots_overlap_and_reuse_only_fresh_headers(env, mail, monkeypatch, mailbox_count, with_colleagues):
    import asyncio
    import threading
    from copy import copy
    from zylch.rpc import task_assignments, methods
    from zylch.email import mailboxes

    empty_sent(mail)
    other = "<independent-root-1@example.test>"
    roots = (ROOT, other, "<independent-root-2@example.test>", "<independent-root-3@example.test>")
    for key in roots[1:]:
        mail.add(key, "another@example.test", "alice@example.test")
    if with_colleagues:
        monkeypatch.setenv("COLLEAGUE_ADDRESSES", "teammate@example.test")
        for i, key in enumerate(roots):
            mail.add(f"<colleague-inbound-{i}@example.test>", "teammate@example.test", "another@example.test",
                     headers={"In-Reply-To": key, "References": key})
    providers = {mail.box: mail}
    if mailbox_count == 2:
        from test_projection_mailbox_scope import connect as add_mailbox
        peer = copy(mail)
        peer.box = add_mailbox("bob@example.test")
        peer.messages = {folder: {} for folder in mail.messages}
        providers[peer.box] = peer
    for provider in providers.values():
        for i, key in enumerate(roots):
            sender = "teammate@example.test" if with_colleagues else "outsider@example.test"
            provider.add(f"<foreign-{i}@example.test>", sender, "alice@example.test",
                         folder='"Sent"', store=False, headers={"In-Reply-To": key, "References": key})
    barriers = {box: threading.Barrier(len(roots)) for box in providers}
    crossed = []
    connections = {box: [] for box in providers}

    def connect(box):
        fixture = copy(providers[box.id])
        fixture.calls = []
        connections[box.id].append(fixture)
        original = fixture.uid
        first_search = True

        def counted(command, *args):
            nonlocal first_search
            if command == "SEARCH" and first_search and len(connections[box.id]) <= len(roots):
                first_search = False
                try:
                    barriers[box.id].wait(timeout=2)
                    crossed.append(True)
                except threading.BrokenBarrierError:
                    pass
            return original(command, *args)

        fixture.uid = counted
        return fixture.client(box)

    monkeypatch.setattr(mailboxes, "build_imap_client", connect)
    loop = asyncio.new_event_loop()
    try:
        async def read_group():
            tasks = [asyncio.create_task(task_assignments.project(
                {"thread_key": root, "operator_origin": "scheduled_operator", "operator_origin_version": 1}, None))
                for root in roots]
            while not all(task.done() for task in tasks):
                await asyncio.sleep(.01)
            return [task.result() for task in tasks]

        async def read_one(root):
            task = asyncio.create_task(task_assignments.project(
                {"thread_key": root, "operator_origin": "scheduled_operator", "operator_origin_version": 1}, None))
            while not task.done():
                await asyncio.sleep(.01)
            return task.result()

        for key, row in zip(roots, loop.run_until_complete(read_group()), strict=True):
            assert row["state"] == "normal" and row["current_message_ids"] == [key]
        assert all(len(group) == len(roots) for group in connections.values())
        cold = [sum(call[0] == "FETCH" for call in connection.calls)
                for group in connections.values() for connection in group]
        for root in roots:
            row = loop.run_until_complete(read_one(root))
            assert row["state"] == "normal" and row["current_message_ids"] == [root]
        warm = [sum(call[0] == "FETCH" for call in connection.calls)
                for group in connections.values() for connection in group[len(roots):]]
        print(f"Marked roots, {mailbox_count} mailbox(es): cold connections={len(cold)} fetches={cold}; warm connections={len(warm)} fetches={warm}")
        assert crossed == [True] * (len(roots) * mailbox_count), "independent Sent reads must not block on another root's cache lock"
        assert all(len(group) == 2 * len(roots) for group in connections.values())
        assert all(count > 0 for count in cold) and warm == [0] * (len(roots) * mailbox_count)
        # The cached absence of a reply is usable only with the same live Sent state.
        answering = peer if mailbox_count == 2 else mail
        answering.add("<new-answer@example.test>", "bob@example.test" if mailbox_count == 2 else "alice@example.test",
                      "another@example.test", folder='"Sent"', headers={"In-Reply-To": other, "References": other})
        assert loop.run_until_complete(read_one(other))["hold_auto_reply"]
        assert loop.run_until_complete(methods.system_capabilities({}, None))["scheduled_projection_parallelism"] == 4
    finally:
        loop.close()


def test_concurrent_exact_repairs_take_bounded_turns(monkeypatch):
    import threading
    from concurrent.futures import ThreadPoolExecutor

    barrier = threading.Barrier(2)
    lock = threading.Lock()
    active = 0
    peak = 0
    deadline = time.monotonic() + 3

    def project(root, *, deadline=None):
        if deadline is not None:
            return {"state": "needs-assignment", "hold_auto_reply": True, "reply_evidence": []}
        index._missing_witness.get().append((time_limit,))
        barrier.wait(timeout=2)
        return {"state": "unknown", "reply_evidence": [
            {"complete": False, "reason": "SENT_REPLY_NOT_SYNCED"}]}

    def repair(root, original_deadline):
        nonlocal active, peak
        assert original_deadline == deadline
        with lock:
            active += 1
            peak = max(peak, active)
        time.sleep(.05)
        with lock:
            active -= 1
        return True

    time_limit = deadline
    monkeypatch.setattr(index, "_recover_witness", repair)
    with ThreadPoolExecutor(2) as pool:
        futures = [pool.submit(index.recover_projection, root, project)
                   for root in (ROOT, "<independent-root@example.test>")]
        results = [future.result(timeout=3) for future in futures]
    assert all(result["hold_auto_reply"] for result in results)
    assert peak == 1


def test_concurrent_aliases_reproject_one_repaired_sent_witness(env, mail, monkeypatch):
    import asyncio
    import threading
    from copy import copy
    from zylch.email import mailboxes
    from zylch.email.imap_client import IMAPClient
    from zylch.rpc import task_assignments
    from test_projection_mailbox_scope import connect as add_mailbox

    empty_sent(mail)
    alias = "<alias-root@example.test>"
    peer = copy(mail)
    peer.box = add_mailbox("bob@example.test")
    peer.messages = {folder: {} for folder in mail.messages}
    peer_root = peer.add(ROOT, "customer@example.test", "bob@example.test")
    with db.get_session() as session:
        session.query(Email).filter_by(id=peer_root).one().thread_id = alias
    mid = "<missing-peer-reply@example.test>"
    peer.add(mid, "bob@example.test", "customer@example.test", folder='"Sent"', reply=ROOT, store=False)
    providers = {mail.box: mail, peer.box: peer}
    monkeypatch.setattr(mailboxes, "build_imap_client", lambda box: copy(providers[box.id]).client(box))
    original_project = projection.project
    barrier = threading.Barrier(2)

    def synchronized_project(root, *, deadline=None):
        value = original_project(root, deadline=deadline)
        if deadline is None:
            assert any(item["reason"] == "SENT_REPLY_NOT_SYNCED" for item in value["reply_evidence"])
            barrier.wait(timeout=3)
        return value

    monkeypatch.setattr(projection, "project", synchronized_project)
    fetch = IMAPClient.fetch_messages_by_uid
    repairs = []

    def track(client, folder, uids):
        repairs.append(tuple(uids))
        return fetch(client, folder, uids)

    monkeypatch.setattr(IMAPClient, "fetch_messages_by_uid", track)
    loop = asyncio.new_event_loop()
    try:
        async def read_both():
            tasks = [asyncio.create_task(task_assignments.project(
                {"thread_key": root, "operator_origin": "scheduled_operator", "operator_origin_version": 1}, None))
                for root in (ROOT, alias)]
            while not all(task.done() for task in tasks):
                await asyncio.sleep(.01)
            return [task.result() for task in tasks]

        results = loop.run_until_complete(read_both())
    finally:
        loop.close()
    with db.get_session() as session:
        assert session.query(Email).filter_by(message_id_header=mid, mailbox_id=peer.box).count() == 1
    assert len(repairs) == 1
    assert all(value["state"] == "needs-assignment" and value["hold_auto_reply"] for value in results)


@pytest.mark.parametrize("case", ["valid", "automatic", "bad-date", "conflict", "unscoped", "multiple",
                                  "concurrent-vanished", "concurrent-late-vanished", "repaired-vanished"])
def test_marked_exact_missing_sent_repair(env, mail, monkeypatch, case):
    import asyncio
    from zylch.rpc import task_assignments
    from zylch.storage import storage
    from zylch.email.imap_client import IMAPClient
    from zylch.email import sync_cursor
    from datetime import datetime

    empty_sent(mail)
    mid = "<missing-witness@example.test>"
    mail.add(mid, "alice@example.test", "customer@example.test", folder='"Sent"',
             reply=ROOT, store=False, date="invalid" if case == "bad-date" else "Thu, 08 Oct 2026 10:00:00 +0000",
             headers={"Auto-Submitted": "auto-replied"} if case == "automatic" else None)
    assert sync_cursor.set_cursor("alice@example.test", "Sent", mail.uidvalidity, 1, mail.box)
    cursor = sync_cursor.get_cursor("alice@example.test", "Sent", mail.box)
    if case == "unscoped":
        with db.get_session() as session:
            session.add(Email(owner_id="alice@example.test", mailbox_id=mail.box, gmail_id=mid,
                              thread_id="<other-root@example.test>", message_id_header=mid,
                              date=datetime(2026, 10, 8), body_plain="Unscoped original"))
    if case == "multiple":
        mail.add("<second-witness@example.test>", "alice@example.test", "customer@example.test",
                 folder='"Sent"', reply=ROOT, store=False)
    if case == "conflict":
        insert = storage.Storage.store_emails_batch
        def concurrent_row(self, owner, emails, **kwargs):
            with db.get_session() as session:
                session.add(Email(owner_id=owner, mailbox_id=mail.box, gmail_id=emails[0]["id"],
                                  thread_id=ROOT, message_id_header=mid, date=datetime(2026, 10, 8), body_plain="Concurrent original"))
            return insert(self, owner, emails, **kwargs)
        monkeypatch.setattr(storage.Storage, "store_emails_batch", concurrent_row)
    if case.endswith("-vanished"):
        recover = index._recover_witness

        def interrupted(root, actor, box, scope, folder, state, uid, header, deadline):
            if case.startswith("concurrent-"):
                # A concurrent intake archives the exact witness without changing its provider UID.
                with db.get_session() as session:
                    session.add(Email(owner_id=actor.mailbox, mailbox_id=box.id, gmail_id=mid,
                                      thread_id=ROOT, message_id_header=mid, from_email="alice@example.test",
                                      to_email="customer@example.test", references=ROOT, in_reply_to=ROOT,
                                      date=datetime(2026, 10, 8, 10), body_plain="A real reply"))
                if case == "concurrent-vanished":
                    mail.messages[folder].pop(uid)
            repaired = recover(root, actor, box, scope, folder, state, uid, header, deadline)
            if case in {"concurrent-late-vanished", "repaired-vanished"}:
                mail.messages[folder].pop(uid)
            return repaired

        monkeypatch.setattr(index, "_recover_witness", interrupted)
    monkeypatch.setattr(storage, "_generate_email_embedding", lambda email: None)
    fetch = IMAPClient.fetch_messages_by_uid
    exact_fetches = []
    def track(client, folder, uids):
        exact_fetches.append((folder, tuple(uids)))
        return fetch(client, folder, uids)
    monkeypatch.setattr(IMAPClient, "fetch_messages_by_uid", track)
    loop = asyncio.new_event_loop()
    try:
        # Keep the sandbox loop waking while its executor delivers the result.
        async def read():
            task = asyncio.create_task(task_assignments.project(
                {"thread_key": ROOT, "operator_origin": "scheduled_operator",
                 "operator_origin_version": 1}, None))
            while not task.done():
                await asyncio.sleep(.01)
            return task.result()
        value = loop.run_until_complete(read())
    finally:
        loop.close()
    with db.get_session() as session:
        rows = session.query(Email).filter_by(message_id_header=mid).all()
        assert len(rows) == int(case in {"valid", "automatic", "conflict", "unscoped"} or case.endswith("-vanished"))
        if case == "conflict":
            assert rows[0].body_plain == "Concurrent original"
    assert sync_cursor.get_cursor("alice@example.test", "Sent", mail.box) == cursor
    if case == "automatic":
        assert value["state"] == "normal" and value["hold_auto_reply"] is False
    else:
        assert value["hold_auto_reply"]
        assert value["state"] == ("needs-assignment" if case == "valid" else "unknown")
    assert len(exact_fetches) == int(case not in {"unscoped", "multiple", "concurrent-vanished", "concurrent-late-vanished"})


@pytest.mark.parametrize("case", ["covered", "newer", "vanished", "ancestry-changed"])
@pytest.mark.parametrize("with_colleagues", [False, True])
def test_marked_reopened_assignment_exact_sent_repair(env, mail, monkeypatch, case, with_colleagues):
    import asyncio
    from zylch.email.imap_client import IMAPClient
    from zylch.rpc import task_assignments
    from zylch.storage import storage

    empty_sent(mail)
    intent = task_assignments._preview({"operation": "assign", "thread_key": ROOT,
                                        "expected_revision": 0, "assignee_uid": "bob"})
    projection.store.commit(intent, env.sign(intent), evidence=projection.evidence.LiveEvidence())
    intent = task_assignments._preview({"operation": "close", "thread_key": ROOT,
                                        "expected_revision": 1, "reason": "Handled",
                                        "handled_ref": "fixture-handled"})
    projection.store.commit(intent, env.sign(intent), evidence=projection.evidence.LiveEvidence())
    prior = ROOT
    if with_colleagues:
        monkeypatch.setenv("COLLEAGUE_ADDRESSES", "teammate@example.test")
        prior = "<colleague-after-close@example.test>"
        mail.add(prior, "teammate@example.test", "customer@example.test", reply=ROOT)
    later = "<later-inbound@example.test>"
    mail.add(later, "customer@example.test", "alice@example.test", reply=ROOT,
             date="Thu, 08 Oct 2026 11:00:00 +0000")
    mid = "<missing-previous-reply@example.test>"
    target = later if case == "newer" else prior
    mail.add(mid, "alice@example.test", "customer@example.test", folder='"Sent"', store=False,
             date="Thu, 08 Oct 2026 10:01:00 +0000",
             headers={"In-Reply-To": target, "References": ROOT + " " + target if target != ROOT else ROOT})
    sent_uid = max(mail.messages['"Sent"'])
    if case in {"vanished", "ancestry-changed"}:
        recover = index._recover_witness

        def interrupted(root, actor, box, scope, folder, state, uid, header, deadline):
            repaired = recover(root, actor, box, scope, folder, state, uid, header, deadline)
            if repaired and case == "vanished":
                mail.messages[folder].pop(uid)
            elif repaired:
                message = message_from_bytes(mail.messages[folder][uid])
                message.replace_header("In-Reply-To", later)
                message.replace_header("References", ROOT + " " + later)
                mail.messages[folder][uid] = message.as_bytes()
            return repaired

        monkeypatch.setattr(index, "_recover_witness", interrupted)
    monkeypatch.setattr(storage, "_generate_email_embedding", lambda email: None)
    fetch = IMAPClient.fetch_messages_by_uid
    sent_fetches = []

    def track(client, folder, uids):
        if folder == '"Sent"':
            sent_fetches.append(tuple(uids))
        return fetch(client, folder, uids)

    monkeypatch.setattr(IMAPClient, "fetch_messages_by_uid", track)
    loop = asyncio.new_event_loop()
    try:
        async def read():
            task = asyncio.create_task(task_assignments.project(
                {"thread_key": ROOT, "operator_origin": "scheduled_operator",
                 "operator_origin_version": 1}, None))
            while not task.done():
                await asyncio.sleep(.01)
            return task.result()
        value = loop.run_until_complete(read())
    finally:
        loop.close()
    with db.get_session() as session:
        assert session.query(Email).filter_by(message_id_header=mid, mailbox_id=mail.box).count() == 1
    assert sent_fetches == [(sent_uid,)]
    if case == "covered":
        assert value["state"] == "later-inbound" and value["complete"] and not value["hold_auto_reply"]
        assert later in value["current_message_ids"] and later not in value["covered_message_ids"]
        assert value["current_message_ids"] == sorted([ROOT, later])
        assert value["covered_message_ids"] == [ROOT]
        witness = next(item["source"] for item in value["reply_evidence"] if item["complete"])
        assert witness["message_id"] == mid and witness["mailbox_id"] == mail.box
        assert witness["observation_only"] is True
        assert witness["provider"] == {"folder": '"Sent"', "uid": sent_uid, "uidvalidity": mail.uidvalidity}
    else:
        assert value["hold_auto_reply"] and value["state"] == "unknown"
        if case == "vanished":
            assert value["reply_evidence"][0]["reason"] == "SENT_REPAIR_UNAVAILABLE"
        if case == "ancestry-changed":
            assert value["reason"] == "CONFLICTING_RFC_SOURCE_IDENTITY"


def test_marked_projection_refusal_retains_finite_source_reason(env, mail, caplog):
    from zylch.services.task_assignment_types import report_projection_refusal
    mail.fail_search = True
    with identities.copy_scope(observation=True):
        value = projection.project(ROOT)
        report_projection_refusal(value)
    assert value["hold_auto_reply"] and value["reason"] == "PROJECTION_SOURCE_UNAVAILABLE"
    assert len([r for r in caplog.records if "assignment.evidence reason=" in r.getMessage()]) == 1
    assert "PROJECTION_SOURCE_UNAVAILABLE" in caplog.text
