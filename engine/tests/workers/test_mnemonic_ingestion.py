"""Ingestion through the harness: what one source commits, links and indexes.

Against real split databases with the real worker, the real ``LLMClient`` and
the real reservation ledger — only the provider transport is scripted: the
extraction answers with entity blocks, the mnemonic role with decisions. What
these hold is the shape of a committed source: one blob per extracted entity,
the source link and the identity rows for each, the sender in none of them,
the candidates the role is shown, a FACT pinned to its exact row, an empty
extraction as a recorded skip, a long source shown bounded. The crashes,
resumes and refusals are ``test_mnemonic_replay.py``; the bench is
``tests/workers/ingestion_env.py``.
"""

from __future__ import annotations

import json

import pytest

from zylch.memory.blob_storage import BlobStorage
from zylch.memory.mnemonic import ingestion
from zylch.storage.database import get_session
from zylch.storage.models import EmailBlob

from tests.memory.mnemonic_env import COMPANY_A, OWNER_A, BagOfWordsEmbedder
from tests.workers.ingestion_env import (
    ACME,
    FACT_ENTITY,
    LUCA,
    NAME_ONLY,
    blobs,
    booted,
    children_of,
    create_decision,
    email_processed,
    extraction,
    identifiers,
    links,
    make_worker,
    parent_of,
    role_messages,
    run,
    seed_email,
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


# ─── The commit, the links, the identifiers, the sender ───────────────


def test_one_mail_with_two_entities_commits_two_blobs_and_the_sender_is_in_neither(profile):
    mail = seed_email()
    worker = make_worker(
        [extraction(LUCA, ACME)],
        [create_decision(LUCA, "PERSON"), create_decision(ACME, "COMPANY")],
    )

    assert run(worker, "process_email", mail) is True

    stored = blobs()
    assert len(stored) == 2
    assert links(EmailBlob, "email_id", "mail-1") == set(stored)
    rows = identifiers()
    assert {(k, v) for _, k, v in rows} == {("email", "luca@alpha.example"), ("email", "info@acme.test")}
    assert not any(v == "mario@acme.test" for _, _, v in rows)
    shown = role_messages(worker)
    assert shown[0]["subject_hint"] == {
        "entity_type": "PERSON",
        "name": "Luca Bianchi",
        "identifiers": [["email", "luca@alpha.example"]],
    }
    assert "mario@acme.test" not in json.dumps(shown[0]["subject_hint"])
    assert shown[0]["caller_class"] == "automatic_observation"
    parent = parent_of("mail-1")
    assert parent["state"] == "committed"
    assert len(parent["result"]["committed_ids"]) == 2
    kids = children_of(parent["event_id"])
    assert sorted(kids) == [f"{parent['event_id']}:0", f"{parent['event_id']}:1"]
    assert {k["state"] for k in kids.values()} == {"committed"}
    assert email_processed("mail-1")


def test_a_name_only_entity_gets_a_blob_and_no_identifier(profile):
    mail = seed_email()
    worker = make_worker([extraction(NAME_ONLY)], [create_decision(NAME_ONLY, "COMPANY")])
    assert run(worker, "process_email", mail) is True
    assert len(blobs()) == 1
    assert identifiers() == set()
    assert role_messages(worker)[0]["subject_hint"] == {"entity_type": "COMPANY", "name": "Example Ltd"}


NAME_ONLY_PERSON = (
    "#IDENTIFIERS\nEntity type: PERSON\nScope: entity\nName: Luca Bianchi\nCompany: Acme\n"
    "#ABOUT\nColleague of the sender; will call about the order."
)


def test_a_name_only_person_never_inherits_the_senders_identity(profile):
    """The sender has a blob whose address is in the identity index. A person
    the mail merely mentions, with a name and no address of their own, must not
    be judged by that address: the index is not asked with it, the sender's
    blob is not evidence, and the person is created."""
    storage = BlobStorage(get_session, profile.embedder)
    sender = seeding.store_blob(
        storage, OWNER_A,
        f"user:{COMPANY_A}",
        "#IDENTIFIERS\nEntity type: PERSON\nScope: entity\nName: Mario Verdi\nEmail: mario@acme.test\n#ABOUT\nBuyer.",
        "seed",
    )
    seeding.add_person_identifiers(OWNER_A, sender["id"], [("email", "mario@acme.test")])
    mail = seed_email(body="Luca Bianchi, my colleague at Acme, will call you about the order.")
    worker = make_worker([extraction(NAME_ONLY_PERSON)], [create_decision(NAME_ONLY_PERSON, "PERSON")])
    asked = []
    real = worker.storage.find_blobs_by_identifiers

    def spying(owner_id, identifiers):
        asked.append(list(identifiers))
        return real(owner_id, identifiers)

    worker.storage.find_blobs_by_identifiers = spying

    assert run(worker, "process_email", mail) is True

    assert asked == []  # a name states no identity, so the index is never asked
    shown = role_messages(worker)[0]
    assert shown["subject_hint"] == {"entity_type": "PERSON", "name": "Luca Bianchi", "company": "Acme"}
    assert all(c["shared_identifiers"] == 0 for c in shown["candidates"])
    assert len(blobs()) == 2
    assert {v for _, _, v in identifiers()} == {"mario@acme.test"}


def test_the_candidates_the_role_is_shown_are_identifier_first_then_cosine(profile):
    """The ``test_person_identifiers`` incident, on the harness: blob A is in
    the identity index, blob B is only a cosine match, and A is shown first."""
    storage = BlobStorage(get_session, profile.embedder)
    a = seeding.store_blob(storage, OWNER_A, f"user:{COMPANY_A}", LUCA.replace("Purchasing at Alpha.", "Old note."), "seed")
    seeding.add_person_identifiers(OWNER_A, a["id"], [("email", "luca@alpha.example")])
    b = seeding.store_blob(
        storage, OWNER_A,
        f"user:{COMPANY_A}",
        "#IDENTIFIERS\nEntity type: PERSON\nName: Luca Bianchi\n#ABOUT\nPurchasing at Alpha, maybe.",
        "seed",
    )
    version = storage.get_blob(a["id"], OWNER_A)["updated_at"]
    mail = seed_email()
    worker = make_worker([extraction(LUCA)], [update_decision(a["id"], version, LUCA, "PERSON")])

    assert run(worker, "process_email", mail) is True

    shown = role_messages(worker)[0]["candidates"]
    assert [c["blob_id"] for c in shown][:2] == [a["id"], b["id"]]
    assert shown[0]["shared_identifiers"] >= 1
    assert blobs()[a["id"]] == LUCA
    assert len(blobs()) == 2


def test_a_blob_the_identity_index_finds_by_lid_is_shown_as_an_identifier_match(profile):
    """A ``LID:`` header line is read on the candidate side, so a blob the index
    found by lid is shown as what it is — an identifier match — rather than
    dropped or passed off as a cosine neighbour."""
    lid = "185800503328844@lid"
    nina = (
        "#IDENTIFIERS\nEntity type: PERSON\nScope: entity\nName: Nina Rossi\n"
        f"LID: {lid}\n#ABOUT\nWrites on WhatsApp about the order.\n#HISTORY\n- asked for the invoice"
    )
    storage = BlobStorage(get_session, profile.embedder)
    known = seeding.store_blob(
        storage, OWNER_A,
        f"user:{COMPANY_A}",
        f"#IDENTIFIERS\nEntity type: PERSON\nName: N. Rossi\nLID: {lid}\n#ABOUT\nOld note.",
        "seed",
    )
    seeding.add_person_identifiers(OWNER_A, known["id"], [("lid", lid)])
    worker = make_worker([extraction(nina)], [create_decision(nina, "PERSON")])

    assert run(worker, "process_whatsapp_message", seed_whatsapp()) is True

    shown = role_messages(worker)[0]["candidates"]
    assert shown[0]["blob_id"] == known["id"]
    assert shown[0]["retrieved_by"].startswith("identifier")
    assert shown[0]["shared_identifiers"] >= 1


def test_a_fact_entity_pins_its_exact_row(profile):
    storage = BlobStorage(get_session, profile.embedder)
    fact = seeding.store_blob(storage, OWNER_A, f"facts:{COMPANY_A}", "Category: pricing\nKey: list\nValue: EUR 100 per unit", "seed")
    version = storage.get_blob(fact["id"], OWNER_A)["updated_at"]
    mail = seed_email(body="Our list price is now EUR 120 per unit.")
    worker = make_worker([extraction(FACT_ENTITY)], [update_decision(fact["id"], version, FACT_ENTITY, "FACT")])

    assert run(worker, "process_email", mail) is True

    shown = role_messages(worker)[0]
    assert shown["subject_hint"] == {"entity_type": "FACT", "target_blob_id": fact["id"]}
    assert shown["candidates"][0]["blob_id"] == fact["id"]
    assert blobs()[fact["id"]] == FACT_ENTITY
    assert len(blobs()) == 1


def test_an_empty_extraction_is_a_recorded_skip_that_marks_the_source(profile):
    mail = seed_email()
    worker = make_worker(["SKIP"], [])
    assert run(worker, "process_email", mail) is True
    parent = parent_of("mail-1")
    assert parent["state"] == "skipped"
    assert children_of(parent["event_id"]) == {}
    assert blobs() == {}
    assert email_processed("mail-1")


def test_a_long_source_is_extracted_in_full_and_shown_bounded(profile):
    body = ("Acme confirms the order. " * 1200).strip()  # > 20,000 characters
    mail = seed_email(body=body)
    worker = make_worker([extraction(ACME)], [create_decision(ACME, "COMPANY")])

    assert run(worker, "process_email", mail) is True

    sent_to_extraction = worker.client._client.messages.create.call_args.kwargs["messages"][0]["content"]
    assert body in sent_to_extraction
    shown = role_messages(worker)[0]
    assert len(shown["observation"]) <= ingestion.MAX_OBSERVATION_CHARS
    assert "[observation truncated:" in shown["observation"]
    full = worker._format_email_data(mail, "mario@acme.test")
    assert shown["source"]["revision"] == ingestion.Source("email", "mail-1", full, "memory:email").revision


def test_distinct_source_messages_preserve_shared_mailbox_on_one_person(profile):
    from tests.workers.ingestion_env import resume

    first = LUCA.replace("#ABOUT", "Shared email: team@alpha.example\n#ABOUT")
    flat = first.replace("\nShared email: ", ", ")
    mail = seed_email(
        body="Luca Bianchi at luca@alpha.example also uses our team mailbox team@alpha.example."
    )
    worker = make_worker([extraction(first)], [create_decision(flat, "PERSON")])
    assert run(worker, "process_email", mail)
    (key,) = blobs()
    assert blobs()[key] == first
    resume(profile)
    store = BlobStorage(get_session, profile.embedder)
    version = store.get_blob(key, OWNER_A)["updated_at"]
    second = first + "\n- requested four boxes"
    mail = seed_email("mail-2", "Luca Bianchi at luca@alpha.example requests four boxes.")
    worker = make_worker(
        [extraction(LUCA + "\n- requested four boxes")],
        [update_decision(key, version, second.replace("\nShared email: ", ", "), "PERSON")],
    )
    assert run(worker, "process_email", mail)
    assert blobs() == {key: second}
    assert identifiers() == {
        (key, "email", "luca@alpha.example"),
        (key, "shared_email", "team@alpha.example"),
    }
    assert links(EmailBlob, "email_id", "mail-1") == links(EmailBlob, "email_id", "mail-2") == {key}


def _known_person(profile, content=LUCA, address="luca@alpha.example", kind="email"):
    storage = BlobStorage(get_session, profile.embedder)
    row = seeding.store_blob(storage, OWNER_A, f"user:{COMPANY_A}", content)
    seeding.add_person_identifiers(OWNER_A, row["id"], [(kind, address)])
    return storage.get_blob(row["id"], OWNER_A)


_CORRECTION = "My order is corrected to 23 folders."
_IDENTITY = "I am Luca Bianchi, luca@alpha.example."
_REVIEW = json.dumps(dict(decision="UPDATE", identity_quote=_IDENTITY,
                          prior_quote="wrote about the order", correction_quote=_CORRECTION))


@pytest.mark.parametrize("resume_state", ["original", "legacy", "changed_card", "changed_address"])
def test_skipped_email_correction_resumes_only_pinned_update(profile, monkeypatch, resume_state):
    from tests.workers.ingestion_env import Crash, resume

    card = _known_person(profile)
    mail = seed_email(body=f"{_IDENTITY} {_CORRECTION}")
    updated = LUCA + "\n- " + _CORRECTION
    worker = make_worker(["SKIP", _REVIEW], [update_decision(card["id"], card["updated_at"], updated, "PERSON")])
    with monkeypatch.context() as patch:
        def crash(*args, **kwargs):
            raise Crash()
        patch.setattr(ingestion, "submit", crash)
        with pytest.raises(Crash):
            run(worker, "process_email", mail)
    packet = json.loads(worker.client._client.messages.create.call_args_list[1].kwargs["messages"][0]["content"])
    assert packet["existing_card"] == LUCA and packet["card_revision"] == card["updated_at"]
    assert packet["owner_instructions"] == worker._custom_prompt and mail["body_plain"] in packet["email"]
    entry = parent_of(mail["id"])["payload"]["manifest"][0]
    assert "content" not in entry
    assert entry["email_correction"]["address"] == "luca@alpha.example"
    assert entry["email_correction"]["blob_id"] == card["id"]
    assert entry["email_correction"]["version"] == card["updated_at"]
    if resume_state in ("legacy", "changed_address"):
        from copy import deepcopy
        from zylch.storage.models import MemoryOperation

        parent_id = parent_of(mail["id"])["event_id"]
        with get_session() as session:
            row = session.get(MemoryOperation, parent_id)
            payload = deepcopy(row.payload)
            bound = payload["manifest"][0]["email_correction"]
            if resume_state == "legacy":
                del bound["address"]
            else:
                bound["address"] = "different@alpha.example"
            row.payload = payload
    resume(profile)
    if resume_state == "changed_address":
        assert not run(worker, "process_email", mail)
        assert parent_of(mail["id"])["state"] == "review"
        assert not links(EmailBlob, "email_id", mail["id"])
        assert worker.decision_client._client.messages.create.call_count == 0
        return
    if resume_state == "changed_card":
        changed = LUCA + "\n- an independent correction"
        seeding.update_blob(BlobStorage(get_session, profile.embedder), card["id"], OWNER_A, changed)
        assert not run(worker, "process_email", mail)
        assert parent_of(mail["id"])["state"] == "review"
        assert blobs() == {card["id"]: changed} and not links(EmailBlob, "email_id", mail["id"])
        assert worker.decision_client._client.messages.create.call_count == 0
        return
    assert run(worker, "process_email", mail)
    assert blobs() == {card["id"]: updated} and links(EmailBlob, "email_id", mail["id"]) == {card["id"]}
    assert parent_of(mail["id"])["state"] == "committed"
    assert worker.client._client.messages.create.call_count == 2


@pytest.mark.parametrize("kind,body,count", [
    ("email", "Luca Bianchi corrected his order, call +12025550180.", 1),
    ("shared_email", _IDENTITY, 1),
    ("email", _IDENTITY + " Also kim@alpha.example.", 1),
    ("duplicate", _IDENTITY, 1),
    ("email", _IDENTITY + " Could you advertise this event?", 2),
])
def test_email_skip_preserves_unattributed_or_unrelated_sources(profile, kind, body, count):
    _known_person(profile, kind="email" if kind == "duplicate" else kind)
    if kind == "duplicate":
        _known_person(profile, content=LUCA.replace("Luca Bianchi", "A different contact"))
    original = blobs()
    mail = seed_email(body=body, sender="luca@alpha.example")
    worker = make_worker(["SKIP", '{"decision":"SKIP"}'], [])
    assert run(worker, "process_email", mail) and blobs() == original
    assert parent_of(mail["id"])["state"] == "skipped"
    assert worker.client._client.messages.create.call_count == count
    assert worker.decision_client._client.messages.create.call_count == 0


@pytest.mark.parametrize("review,decision,expected", [
    ('{"decision":"UPDATE"}', None, "pending"),
    (_REVIEW.replace("23 folders", "499 folders"), None, "pending"),
    (_REVIEW, create_decision(LUCA, "PERSON"), "review"),
])
def test_email_correction_cannot_create_or_checkpoint_bad_evidence(profile, review, decision, expected):
    card = _known_person(profile)
    mail = seed_email(body=f"{_IDENTITY} {_CORRECTION}")
    worker = make_worker(["SKIP", review], [decision] * 3 if decision else [])
    assert not run(worker, "process_email", mail)
    assert blobs() == {card["id"]: LUCA} and not email_processed(mail["id"])
    assert parent_of(mail["id"])["state"] == expected


@pytest.mark.parametrize("when,kind", [
    ("reviewer", "email"), ("restart", "shared_email"), ("audit", "shared_email"),
    ("retry", "email"), ("commit", "email"),
])
def test_email_correction_requires_unique_person_until_commit(profile, monkeypatch, when, kind):
    from tests.workers.ingestion_env import Crash, resume

    card = _known_person(profile)
    mail = seed_email(body=f"{_IDENTITY} {_CORRECTION}")
    updated = LUCA + "\n- " + _CORRECTION
    decision = update_decision(card["id"], card["updated_at"], updated, "PERSON")
    worker = make_worker(["SKIP", _REVIEW], ["malformed", decision] if when == "retry" else [decision])
    competing = LUCA.replace("Luca Bianchi", "A different person")
    if kind == "shared_email":
        competing = competing.replace("Email:", "Shared email:")

    if when == "reviewer":
        dispatch = worker.client.create_message_sync

        def collide_before_review(**kwargs):
            if worker.client._client.messages.create.call_count == 1:
                _known_person(profile, competing, kind=kind)
            return dispatch(**kwargs)

        monkeypatch.setattr(worker.client, "create_message_sync", collide_before_review)
    elif when == "restart":
        def crash(*args, **kwargs):
            raise Crash()

        with monkeypatch.context() as patch:
            patch.setattr(ingestion, "submit", crash)
            with pytest.raises(Crash):
                run(worker, "process_email", mail)
        resume(profile)
        _known_person(profile, competing, kind=kind)
    else:
        provider = worker.decision_client._client.messages.create
        respond = provider.side_effect

        def collide(**kwargs):
            if provider.call_count == (2 if when == "commit" else 1):
                _known_person(profile, competing, kind=kind)
            return respond(**kwargs)

        provider.side_effect = collide

    assert not run(worker, "process_email", mail)
    assert parent_of(mail["id"])["state"] == ("pending" if when == "reviewer" else "review")
    assert blobs()[card["id"]] == LUCA and len(blobs()) == 2
    assert not email_processed(mail["id"]) and not links(EmailBlob, "email_id", mail["id"])
    assert worker.client._client.messages.create.call_count == (1 if when == "reviewer" else 2)
    assert worker.decision_client._client.messages.create.call_count == {
        "reviewer": 0, "restart": 0, "audit": 1, "retry": 1, "commit": 2
    }[when]


def _exclude_person(card, exclusion):
    from zylch.storage.models import Blob, MemoryOperation

    with get_session() as session:
        if exclusion in ("prefs", "template", "facts"):
            row = session.get(Blob, card["id"])
            row.namespace = f"{exclusion}:{OWNER_A if exclusion != 'facts' else COMPANY_A}"
        else:
            session.add(MemoryOperation(
                event_id="eligibility-control", owner_id=OWNER_A, company_key=COMPANY_A,
                source_ref=f"{exclusion}:control@1", input_digest="test",
                origin="automatic", caller_class="automatic_observation", state="committed",
                restrictions=[{"blob_id": card["id"]}] if exclusion == "restricted" else [],
                result={"committed_ids": [[card["id"], card["updated_at"]]]} if exclusion == "qonto" else {},
            ))


@pytest.mark.parametrize("exclusion", ["prefs", "template", "facts", "qonto", "restricted"])
def test_skipped_email_cannot_disclose_ineligible_card(profile, exclusion):
    card = _known_person(profile)
    _exclude_person(card, exclusion)
    mail = seed_email(body=f"{_IDENTITY} {_CORRECTION}")
    worker = make_worker(["SKIP"], [])
    assert run(worker, "process_email", mail)
    calls = worker.client._client.messages.create.call_args_list
    assert len(calls) == 1 and "Purchasing at Alpha" not in repr(calls)
    assert worker.decision_client._client.messages.create.call_count == 0
    assert not links(EmailBlob, "email_id", mail["id"])


@pytest.mark.parametrize("when,exclusion", [
    ("resume", "prefs"), ("retry", "restricted"), ("commit", "qonto")
])
def test_email_correction_rechecks_source_access(profile, monkeypatch, when, exclusion):
    from tests.workers.ingestion_env import Crash, resume

    card = _known_person(profile)
    mail = seed_email(body=f"{_IDENTITY} {_CORRECTION}")
    updated = LUCA + "\n- " + _CORRECTION
    decision = update_decision(card["id"], card["updated_at"], updated, "PERSON")
    worker = make_worker(["SKIP", _REVIEW], ["malformed", decision] if when == "retry" else [decision])
    provider = worker.decision_client._client.messages.create
    if when == "resume":
        def crash(*args, **kwargs):
            raise Crash()

        with monkeypatch.context() as patch:
            patch.setattr(ingestion, "submit", crash)
            with pytest.raises(Crash):
                run(worker, "process_email", mail)
        resume(profile)
        _exclude_person(card, exclusion)
    else:
        respond = provider.side_effect

        def revoke(**kwargs):
            result = respond(**kwargs)
            if provider.call_count == (1 if when == "retry" else 2):
                _exclude_person(card, exclusion)
            return result

        provider.side_effect = revoke

    assert not run(worker, "process_email", mail)
    assert parent_of(mail["id"])["state"] == "review"
    assert provider.call_count == {"resume": 0, "retry": 1, "commit": 2}[when]
    assert blobs()[card["id"]] == LUCA and not links(EmailBlob, "email_id", mail["id"])


def test_email_guard_uses_ingestion_events_and_retries_store_failure_before_dispatch(profile, monkeypatch):
    from zylch.llm import budget
    from zylch.memory.mnemonic import source_fidelity
    from zylch.memory.mnemonic.proposals import WriteTarget
    from tests.workers.ingestion_env import resume

    card = _known_person(profile)
    mail = seed_email(body=f"{_IDENTITY} {_CORRECTION}")
    updated = LUCA + "\n- " + _CORRECTION
    worker = make_worker(
        ["SKIP", "SKIP", _REVIEW],
        [update_decision(card["id"], card["updated_at"], updated, "PERSON")],
    )
    reserve = budget.reserve
    check = source_fidelity.require_eligible
    seen = set()
    reserved_calls = 0

    def reserving(*args, **kwargs):
        nonlocal reserved_calls
        hold = reserve(*args, **kwargs)
        reserved_calls += 1
        return hold

    def checking(session, event, target):
        assert isinstance(event, ingestion.MemoryEvent)
        assert event.source_id == mail["id"] and event.company_key == COMPANY_A
        assert target == WriteTarget(card["id"], card["updated_at"])
        seen.add(event.event_id)
        if reserved_calls == 2:
            raise OSError("company store read failed")
        return check(session, event, target)

    monkeypatch.setattr(source_fidelity, "require_eligible", checking)
    with monkeypatch.context() as patch:
        patch.setattr(budget, "reserve", reserving)
        assert run(worker, "process_email", mail) is None
    parent = parent_of(mail["id"])
    assert parent["state"] == "pending" and seen == {parent["event_id"]}
    assert worker.client._client.messages.create.call_count == 1
    assert budget.budget_snapshot(OWNER_A)["reserved_usd"] == 0
    assert not email_processed(mail["id"]) and not links(EmailBlob, "email_id", mail["id"])
    reserved_calls = 0
    resume(profile)
    assert run(worker, "process_email", mail)
    assert seen == {parent["event_id"], *children_of(parent["event_id"])}
    assert blobs() == {card["id"]: updated}
