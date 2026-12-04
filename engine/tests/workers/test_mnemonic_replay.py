"""Ingestion through the harness: one replay contract for every channel.

Against real split databases with the real worker, the real ``LLMClient`` and
the real reservation ledger — only the provider transport is scripted: the
extraction answers with entity blocks, the mnemonic role with decisions. The
crashes are real ``BaseException``s raised from injected faults, and a resume
is a new preparation run after the backoff, on the same files. What one
source commits, links and indexes is ``test_mnemonic_ingestion.py``; the bench
is ``tests/workers/ingestion_env.py``.
"""

from __future__ import annotations

import asyncio
import json
from concurrent.futures import ThreadPoolExecutor

import pytest

from zylch.llm.budget import BudgetError, budget_snapshot
from zylch.memory.blob_storage import BlobStorage
from zylch.memory.mnemonic import ingestion, journal, manifest
from zylch.memory.mnemonic.turn import revocable_turn
from zylch.services import preparation
from zylch.services.preparation import PreparationStopped, preparation_run
from zylch.storage.database import get_session
from zylch.storage.models import (
    BlobVersion, CalendarBlob, CalendarEvent, EmailBlob, MemoryOperation, MrcallConversation, WhatsAppBlob, WhatsAppMessage,
)
from zylch.storage.storage import Storage

from tests.memory.mnemonic_env import COMPANY_A, COMPANY_B, OWNER_A, OWNER_B, BagOfWordsEmbedder, boot, text_response
from tests.workers.ingestion_env import (
    ACME,
    FACT_ENTITY,
    LUCA,
    Crash,
    attempt_rows,
    blobs,
    booted,
    children_of,
    create_decision,
    decision_client,
    email_processed,
    extraction,
    links,
    make_worker,
    operations,
    parent_of,
    resume,
    role_messages,
    run,
    seed_calendar,
    seed_email,
    seed_mrcall,
    seed_whatsapp,
    update_decision,
)
from tests.memory import seeding


@pytest.fixture
def embedder():
    return BagOfWordsEmbedder()


@pytest.fixture
def profile(tmp_path, monkeypatch, embedder):
    yield from booted(tmp_path, monkeypatch, embedder)


# ─── Crashes and resumes ──────────────────────────────────────────────


def test_a_crash_before_the_manifest_save_re_extracts_on_resume(profile, monkeypatch):
    mail = seed_email()
    worker = make_worker([extraction(LUCA), extraction(LUCA)], [create_decision(LUCA, "PERSON")])
    real = manifest.record_manifest
    crashes = {"left": 1}

    def crashing(*args, **kwargs):
        if crashes["left"]:
            crashes["left"] -= 1
            raise Crash()
        return real(*args, **kwargs)

    monkeypatch.setattr(ingestion.manifest, "record_manifest", crashing)
    with pytest.raises(Crash):
        run(worker, "process_email", mail)
    parent = parent_of("mail-1")
    assert parent["state"] == "pending" and children_of(parent["event_id"]) == {}
    assert worker.client._client.messages.create.call_count == 1
    assert not email_processed("mail-1")

    resume(profile)
    assert run(worker, "process_email", mail) is True
    assert worker.client._client.messages.create.call_count == 2
    assert len(blobs()) == 1 and email_processed("mail-1")


def test_a_crash_between_children_resumes_only_the_unfinished_child(profile):
    mail = seed_email()
    worker = make_worker([extraction(LUCA, ACME)], [create_decision(LUCA, "PERSON"), Crash()])

    with pytest.raises(Crash):
        run(worker, "process_email", mail)
    parent = parent_of("mail-1")
    kids = children_of(parent["event_id"])
    assert kids[f"{parent['event_id']}:0"]["state"] == "committed"
    assert kids[f"{parent['event_id']}:1"]["state"] == "pending"
    assert len(blobs()) == 1 and not email_processed("mail-1")

    resume(profile)
    worker.decision_client = decision_client([create_decision(ACME, "COMPANY")])
    assert run(worker, "process_email", mail) is True
    assert worker.client._client.messages.create.call_count == 1  # no second extraction
    assert worker.decision_client._client.messages.create.call_count == 2  # only the unfinished child
    assert len(blobs()) == 2 and email_processed("mail-1")
    assert parent_of("mail-1")["state"] == "committed"


def test_a_crash_after_the_commit_and_before_the_checkpoint_marks_on_resume_without_paying(profile, monkeypatch):
    mail = seed_email()
    worker = make_worker([extraction(LUCA)], [create_decision(LUCA, "PERSON")])
    real = Storage.mark_email_processed
    crashes = {"left": 1}

    def crashing(self, owner_id, email_id):
        if crashes["left"]:
            crashes["left"] -= 1
            raise Crash()
        return real(self, owner_id, email_id)

    monkeypatch.setattr(Storage, "mark_email_processed", crashing)
    with pytest.raises(Crash):
        run(worker, "process_email", mail)
    assert parent_of("mail-1")["state"] == "committed"
    assert len(blobs()) == 1 and not email_processed("mail-1")

    resume(profile)
    assert run(worker, "process_email", mail) is True
    assert worker.client._client.messages.create.call_count == 1
    assert worker.decision_client._client.messages.create.call_count == 2
    assert len(blobs()) == 1 and email_processed("mail-1")


def test_a_pause_between_children_arrives_as_preparation_stopped_and_keeps_the_attempt_row(profile, monkeypatch):
    mail = seed_email()
    worker = make_worker(
        [extraction(LUCA, ACME)],
        [create_decision(LUCA, "PERSON"), create_decision(ACME, "COMPANY")],
    )
    real = ingestion.submit

    def pausing(child, **kwargs):
        result = real(child, **kwargs)
        preparation.pause(OWNER_A)  # the user presses pause after the first child
        return result

    monkeypatch.setattr(ingestion, "submit", pausing)
    with pytest.raises(PreparationStopped):
        run(worker, "process_email", mail)

    assert worker.decision_client._client.messages.create.call_count == 2
    parent = parent_of("mail-1")
    kids = children_of(parent["event_id"])
    assert kids[f"{parent['event_id']}:0"]["state"] == "committed"
    assert kids[f"{parent['event_id']}:1"]["state"] == "failed"
    assert parent["state"] == "pending"
    assert not email_processed("mail-1")
    rows = attempt_rows()
    assert rows == [{"stage": "memory:email", "source": "mail-1", "inflight": 0, "dispatched": 1, "failures": 1}]


def test_a_budget_refusal_in_a_child_costs_no_allowance_and_stops_the_batch(profile, monkeypatch):
    first, second = seed_email("mail-1"), seed_email("mail-2", body="Second mail about Acme.")
    worker = make_worker([extraction(LUCA), extraction(ACME)], [create_decision(LUCA, "PERSON")])
    from zylch.llm import budget

    real_reserve = budget.reserve

    def refusing(request_kwargs, transport, **kwargs):
        from zylch.llm.usage import current_call_site

        if current_call_site() == "memory.mnemonic":
            raise BudgetError("Daily AI budget unavailable")
        return real_reserve(request_kwargs, transport, **kwargs)

    monkeypatch.setattr(budget, "reserve", refusing)

    with pytest.raises(BudgetError), preparation_run(OWNER_A):
        asyncio.run(worker.process_batch([first, second], concurrency=1))

    parent = parent_of("mail-1")
    child = children_of(parent["event_id"])[f"{parent['event_id']}:0"]
    assert child["state"] == "failed"
    assert child["allowance"] == journal.EVENT_DISPATCH_ALLOWANCE  # refused before dispatch
    assert worker.decision_client._client.messages.create.call_count == 0
    assert worker.client._client.messages.create.call_count == 1  # the batch stopped before mail-2
    assert blobs() == {} and not email_processed("mail-1") and not email_processed("mail-2")


def test_an_extraction_refused_by_the_budget_leaves_the_parent_pending_and_resumes(profile, monkeypatch):
    """The refusal happens before the parent's dispatch: the exception reaches
    the batch untouched, the parent keeps its row and its lease with no manifest,
    and the next run re-extracts under a fresh claim."""
    mail = seed_email()
    worker = make_worker([extraction(LUCA)], [create_decision(LUCA, "PERSON")])
    from zylch.llm import budget

    real_reserve = budget.reserve
    refusing = {"on": True}

    def maybe_refuse(request_kwargs, transport, **kwargs):
        from zylch.llm.usage import current_call_site

        if refusing["on"] and current_call_site() == "memory.extract":
            raise BudgetError("Daily AI budget unavailable")
        return real_reserve(request_kwargs, transport, **kwargs)

    monkeypatch.setattr(budget, "reserve", maybe_refuse)
    with pytest.raises(BudgetError):
        run(worker, "process_email", mail)
    parent = parent_of("mail-1")
    assert parent["state"] == "pending" and parent["lease"]
    assert manifest.read_manifest(parent["event_id"]) is None
    assert worker.client._client.messages.create.call_count == 0
    assert parent["allowance"] == journal.EVENT_DISPATCH_ALLOWANCE

    refusing["on"] = False
    resume(profile)
    assert run(worker, "process_email", mail) is True
    assert worker.client._client.messages.create.call_count == 1
    assert len(blobs()) == 1 and email_processed("mail-1")


def test_a_source_edit_is_a_new_parent_and_never_an_old_digest_reused(profile):
    mail = seed_email(body="First version.")
    worker = make_worker([extraction(LUCA), extraction(LUCA)], [create_decision(LUCA, "PERSON")])
    assert run(worker, "process_email", mail) is True
    edited = {**mail, "body_plain": "Second version, the voice note transcribed."}
    profile.clock[0] += 1000
    # The second pass sees the blob the first one created, so a second CREATE
    # would be refused as a duplicate: the role updates it.
    (luca_id, _content), = blobs().items()
    version = BlobStorage(get_session, profile.embedder).get_blob(luca_id, OWNER_A)["updated_at"]
    worker.decision_client = decision_client([update_decision(luca_id, version, LUCA.replace("Purchasing", "Now sales"), "PERSON")])

    assert run(worker, "process_email", edited) is True

    parents = [r for r in operations().values() if r["parent_event_id"] is None]
    assert len(parents) == 2 and len({p["source_ref"] for p in parents}) == 2
    assert worker.client._client.messages.create.call_count == 2


def test_an_oversized_extraction_is_a_review_and_nothing_is_written(profile):
    mail = seed_email()
    many = [LUCA.replace("Luca Bianchi", f"Person {i}") for i in range(ingestion.MAX_EXTRACTED_ENTITIES + 1)]
    worker = make_worker([extraction(*many)], [])
    assert run(worker, "process_email", mail) is False
    parent = parent_of("mail-1")
    assert parent["state"] == "review" and "bound" in parent["result"]["reason"]
    assert children_of(parent["event_id"]) == {}
    assert blobs() == {} and not email_processed("mail-1")


@pytest.mark.parametrize("fact_first", [False, True])
def test_unhealthy_mixed_source_resumes_only_the_unfinished_person(profile, fact_first):
    first = seed_email("mail-1", sender="luca@alpha.example")
    second = seed_email("mail-2", body="Luca now works in sales. Our list price is EUR 120.")
    worker = make_worker([extraction(LUCA)], [create_decision(LUCA, "PERSON")])
    assert run(worker, "process_email", first)
    person, = blobs()
    storage = BlobStorage(get_session, profile.embedder)
    old_fact = "Category: pricing\nKey: list\nValue: EUR 100"
    fact = seeding.store_blob(storage, OWNER_A, f"facts:{COMPANY_A}", old_fact, "seed")["id"]
    fact_version = storage.get_blob(fact, OWNER_A)["updated_at"]
    updated = LUCA.replace("Purchasing at Alpha.", "Now sales at Alpha.")
    children = (FACT_ENTITY, updated) if fact_first else (updated, FACT_ENTITY)
    worker = make_worker([extraction(*children)], [update_decision(fact, fact_version, FACT_ENTITY, "FACT")])
    worker.merge_enabled = False
    assert run(worker, "process_email", second) is None
    assert blobs() == {person: LUCA, fact: FACT_ENTITY}
    assert [[c["blob_id"] for c in m["candidates"]] for m in role_messages(worker)] == [[fact]]
    parent = parent_of("mail-2")
    assert parent["state"] == "pending" and not email_processed("mail-2")
    parent_id = parent["event_id"]
    stored = manifest.read_manifest(parent_id)
    assert [entry["content"] for entry in stored] == list(children)
    kids = children_of(parent_id)
    pending_id = ingestion.child_event_id(parent_id, int(fact_first))
    fact_id = ingestion.child_event_id(parent_id, int(not fact_first))
    assert kids[pending_id]["state"] == "pending" and kids[fact_id]["state"] == "committed"
    charged = budget_snapshot(OWNER_A)["spent_usd"]
    assert charged > 0
    for _ in range(4):
        resume(profile)
        worker = make_worker([], [])
        worker.merge_enabled = False
        assert run(worker, "process_email", second) is None
        assert not role_messages(worker) and not worker.client._client.messages.create.called
        assert budget_snapshot(OWNER_A)["spent_usd"] == charged
        assert not email_processed("mail-2") and parent_of("mail-2")["state"] == "pending"
        assert children_of(parent_id) == kids
        assert manifest.read_manifest(parent_id) == stored and blobs() == {person: LUCA, fact: FACT_ENTITY}
        assert next(row for row in attempt_rows() if row["source"] == "mail-2")["failures"] == 0

    resume(profile)
    person_version = storage.get_blob(person, OWNER_A)["updated_at"]
    worker = make_worker([], [update_decision(person, person_version, updated, "PERSON")])
    assert run(worker, "process_email", second)
    assert not worker.client._client.messages.create.called and len(role_messages(worker)) == 1
    assert email_processed("mail-2") and parent_of("mail-2")["state"] == "committed"
    assert blobs() == {person: updated, fact: FACT_ENTITY}
    assert links(EmailBlob, "email_id", "mail-1") == {person}
    assert links(EmailBlob, "email_id", "mail-2") == {person, fact}
    with get_session() as session:
        assert sorted((v.blob_id, v.content) for v in session.query(BlobVersion)) == sorted(
            [(person, LUCA), (fact, old_fact)]
        )
    charged = budget_snapshot(OWNER_A)["spent_usd"]
    resume(profile)
    worker = make_worker([], [])
    worker.merge_enabled = False
    assert run(worker, "process_email", second)
    assert budget_snapshot(OWNER_A)["spent_usd"] == charged
    assert not role_messages(worker) and not worker.client._client.messages.create.called


def test_unhealthy_gate_defers_namesakes_new_subjects_and_ambiguous_facts(profile, tmp_path, monkeypatch):
    old_fact = "Category: pricing\nKey: list\nValue: EUR 100"
    storage = BlobStorage(get_session, profile.embedder)
    foreign = seeding.store_blob(storage, OWNER_A, f"facts:{COMPANY_A}", old_fact, "seed")["id"]
    boot(monkeypatch, tmp_path, OWNER_B, COMPANY_B)
    mail = seed_email(owner=OWNER_B)
    namesake = LUCA.replace("luca@alpha.example", "luca@other.example")
    seeded = seeding.store_blob(storage, OWNER_B, f"user:{COMPANY_B}", namesake, "seed")["id"]
    worker = make_worker([extraction(LUCA, ACME, FACT_ENTITY)], [], owner=OWNER_B)
    worker.merge_enabled = False
    assert run(worker, "process_email", mail) is None
    assert blobs() == {seeded: namesake}
    assert not role_messages(worker)
    for value in ("100", "110"):
        seeding.store_blob(storage, OWNER_B, f"facts:{COMPANY_B}", old_fact.replace("100", value), "seed")
    expected = blobs()
    resume(profile)
    worker = make_worker([], [], owner=OWNER_B)
    worker.merge_enabled = False
    assert run(worker, "process_email", mail) is None
    assert not role_messages(worker) and not worker.client._client.messages.create.called
    assert not email_processed("mail-1") and blobs() == expected
    assert {row["state"] for row in operations().values()} == {"pending"}
    boot(monkeypatch, tmp_path, OWNER_A, COMPANY_A)
    assert blobs() == {foreign: old_fact} and operations() == {}


def test_unhealthy_gate_defers_untyped_calendar_extraction(profile):
    item = seed_calendar()
    worker = make_worker(["Marta Riva attended as finance lead."], [])
    worker.merge_enabled = False
    assert run(worker, "process_calendar_event", item) is None
    assert not role_messages(worker) and not blobs()
    assert {row["state"] for row in operations().values()} == {"pending"}
    with get_session() as session:
        assert session.get(CalendarEvent, item["id"]).memory_processed_at is None


def test_unhealthy_gate_defers_a_fact_that_disappears_before_comparison(profile, monkeypatch):
    storage = BlobStorage(get_session, profile.embedder)
    old = "Category: pricing\nKey: list\nValue: EUR 100"
    fact = seeding.store_blob(storage, OWNER_A, f"facts:{COMPANY_A}", old, "seed")["id"]
    mail = seed_email()
    worker = make_worker([extraction(FACT_ENTITY)], [])
    worker.merge_enabled = False
    monkeypatch.setattr(worker.blob_storage, "get_blob", lambda *_: None)
    assert run(worker, "process_email", mail) is None
    assert blobs() == {fact: old} and not email_processed(mail["id"])
    assert not role_messages(worker)
    assert {row["state"] for row in operations().values()} == {"pending"}


@pytest.mark.parametrize("action", ["CREATE", "UPDATE"])
def test_unhealthy_gate_refuses_to_change_the_fact_identity(profile, action):
    storage = BlobStorage(get_session, profile.embedder)
    old = "Category: pricing\nKey: list\nValue: EUR 100"
    fact = seeding.store_blob(storage, OWNER_A, f"facts:{COMPANY_A}", old, "seed")["id"]
    version = storage.get_blob(fact, OWNER_A)["updated_at"]
    changed = FACT_ENTITY.replace("Category: pricing", "Category: wholesale")
    decision = (create_decision(ACME, "COMPANY") if action == "CREATE"
                else update_decision(fact, version, changed, "FACT"))
    worker = make_worker([extraction(FACT_ENTITY)], [decision])
    worker.merge_enabled = False
    mail = seed_email()
    assert run(worker, "process_email", mail) is False
    assert blobs() == {fact: old} and not email_processed(mail["id"])
    assert parent_of(mail["id"])["state"] == "review"
    assert len(role_messages(worker)) == 1


@pytest.mark.parametrize(
    "concurrent_change,decision",
    [("duplicate", "UPDATE"), ("duplicate", "SKIP"), ("duplicate", "REVIEW"),
     ("new_version", "UPDATE"), ("restriction", "UPDATE")],
)
def test_unhealthy_fact_rechecks_the_current_eligible_row_under_the_write_lock(profile, concurrent_change, decision):
    storage = BlobStorage(get_session, profile.embedder)
    namespace = f"facts:{COMPANY_A}"
    old = "Category: pricing\nKey: list\nValue: EUR 100"
    concurrent_value = old.replace("100", "110")
    fact = seeding.store_blob(storage, OWNER_A, namespace, old, "seed")["id"]
    version = storage.get_blob(fact, OWNER_A)["updated_at"]
    mail = seed_email(body="Our price list now states EUR 120 per unit.")
    worker = make_worker([extraction(FACT_ENTITY)], [])
    worker.merge_enabled = False
    duplicate = None

    def change():
        nonlocal duplicate
        if concurrent_change == "duplicate":
            duplicate = seeding.store_blob(storage, OWNER_A, namespace, concurrent_value)["id"]
        elif concurrent_change == "new_version":
            seeding.update_blob(storage, fact, OWNER_A, concurrent_value)
        else:
            parent_id = parent_of(mail["id"])["event_id"]
            with journal.company_transaction(write=True) as session:
                session.get(MemoryOperation, parent_id).restrictions = [{"blob_id": fact, "version": version}]

    def reply(**kwargs):
        from tests.memory.corpus_fidelity import scripted_support
        if "lines" in json.loads(kwargs["messages"][0]["content"]):
            return text_response(scripted_support(kwargs))
        with ThreadPoolExecutor(max_workers=1) as pool:
            pool.submit(change).result(timeout=10)
        if decision == "UPDATE":
            return text_response(update_decision(fact, version, FACT_ENTITY, "FACT"))
        return text_response(json.dumps({"action": decision, "reason": "The proposed correction is uncertain."}))

    worker.decision_client._client.messages.create.side_effect = reply
    assert run(worker, "process_email", mail) is None
    assert len(role_messages(worker)) == 1
    assert not email_processed(mail["id"]) and not links(EmailBlob, "email_id", mail["id"])
    parent = parent_of(mail["id"])
    child, = children_of(parent["event_id"]).values()
    assert parent["state"] == child["state"] == "pending" and child["attempts"] == 1
    assert attempt_rows()[0]["failures"] == 0
    assert blobs()[fact] == (concurrent_value if concurrent_change == "new_version" else old)
    charged = budget_snapshot(OWNER_A)["spent_usd"]

    if concurrent_change != "new_version":
        resume(profile)
        worker = make_worker([], [])
        worker.merge_enabled = False
        assert run(worker, "process_email", mail) is None
        assert not role_messages(worker) and not worker.client._client.messages.create.called
        assert budget_snapshot(OWNER_A)["spent_usd"] == charged
        assert children_of(parent["event_id"])[child["event_id"]] == child
        assert not email_processed(mail["id"])
        if concurrent_change == "restriction":
            return
        assert storage.delete_blob(duplicate, OWNER_A)

    resume(profile)
    current_version = storage.get_blob(fact, OWNER_A)["updated_at"]
    worker = make_worker([], [update_decision(fact, current_version, FACT_ENTITY, "FACT")])
    worker.merge_enabled = False
    assert run(worker, "process_email", mail)
    assert email_processed(mail["id"]) and blobs() == {fact: FACT_ENTITY}
    assert links(EmailBlob, "email_id", mail["id"]) == {fact}
    assert len(role_messages(worker)) == 1 and not worker.client._client.messages.create.called
    with get_session() as session:
        retained = session.query(BlobVersion).filter_by(blob_id=fact, operation_id=child["event_id"]).all()
        assert [row.content for row in retained] == [concurrent_value if concurrent_change == "new_version" else old]


def test_deferred_items_do_not_stop_the_batch_before_a_pinned_fact(profile):
    storage = BlobStorage(get_session, profile.embedder)
    fact = seeding.store_blob(
        storage, OWNER_A, f"facts:{COMPANY_A}", "Category: pricing\nKey: list\nValue: EUR 100", "seed"
    )["id"]
    version = storage.get_blob(fact, OWNER_A)["updated_at"]
    mails = [seed_email(f"mail-{i}") for i in range(4)]
    worker = make_worker(
        [extraction(LUCA)] * 3 + [extraction(FACT_ENTITY)],
        [update_decision(fact, version, FACT_ENTITY, "FACT")],
    )
    worker.merge_enabled = False
    assert asyncio.run(worker.process_batch(mails, concurrency=1)) == 1
    assert [email_processed(mail["id"]) for mail in mails] == [False, False, False, True]
    assert blobs() == {fact: FACT_ENTITY}
    assert [row["failures"] for row in attempt_rows()] == [0] * 4


@pytest.mark.parametrize(
    "kind, seeder, method, model, column, marker",
    [
        ("whatsapp", seed_whatsapp, "process_whatsapp_message", WhatsAppBlob, "whatsapp_message_id", WhatsAppMessage),
        ("calendar", seed_calendar, "process_calendar_event", CalendarBlob, "event_id", CalendarEvent),
        ("mrcall", seed_mrcall, "process_mrcall_conversation", None, None, MrcallConversation),
    ],
)
def test_whatsapp_calendar_and_mrcall_run_the_same_path(profile, kind, seeder, method, model, column, marker):
    item = seeder()
    extracted = "Marta Riva of Acme attended as finance lead." if kind == "calendar" else extraction(LUCA)
    decided = create_decision(
        "#IDENTIFIERS\nEntity type: PERSON\nScope: entity\nName: Marta Riva\nCompany: Acme\n#ABOUT\nFinance lead." if kind == "calendar" else LUCA,
        "PERSON",
    )
    worker = make_worker([extracted], [decided])

    assert run(worker, method, item) is True

    assert len(blobs()) == 1
    parent = next(r for r in operations().values() if r["parent_event_id"] is None)
    assert parent["source_ref"].startswith(f"{kind}:{item['id']}@")
    assert parent["state"] == "committed"
    if model is not None:
        assert links(model, column, item["id"]) == set(blobs())
    with get_session() as session:
        assert session.get(marker, item["id"]).memory_processed_at is not None


# ─── A refusal a later run can satisfy is not a review ────────────────


def test_extraction_outside_an_admitted_item_keeps_the_source_retryable(profile):
    """Reached with no preparation run behind it, the worker gets no grant:
    nothing is asked of a provider, the parent stays pending, and the same
    source commits on the next admitted run with the extraction still to spend."""
    mail = seed_email()
    worker = make_worker([extraction(LUCA)], [create_decision(LUCA, "PERSON")])

    asyncio.run(worker.process_email(mail))

    parent = parent_of("mail-1")
    assert parent["state"] == "pending" and children_of(parent["event_id"]) == {}
    assert blobs() == {} and not email_processed("mail-1")

    run(worker, "process_email", mail)

    assert parent_of("mail-1")["state"] == "committed" and email_processed("mail-1")
    assert len(blobs()) == 1


def test_a_turn_cancelled_before_extraction_keeps_the_source_retryable(profile):
    mail = seed_email()
    worker = make_worker([extraction(LUCA)], [create_decision(LUCA, "PERSON")])

    with revocable_turn() as handle:
        handle.cancel("stopped before extraction")
        run(worker, "process_email", mail)

    parent = parent_of("mail-1")
    assert parent["state"] == "pending" and blobs() == {} and not email_processed("mail-1")
    resume(profile)  # the scheduler's own backoff, elapsed

    run(worker, "process_email", mail)

    assert parent_of("mail-1")["state"] == "committed" and email_processed("mail-1")
