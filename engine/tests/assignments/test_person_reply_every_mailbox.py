"""A person answers mail of every mailbox the profile has or had; the reply leaves from the primary one."""

import asyncio
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from mail_fixture import REPLY, ROOT
from native_mailbox import OWNER, NativeMailbox, parsed
from person_reply_fixture import (  # noqa: F401 (fixtures)
    CUSTOMER, add_mail, journey, person, scheduled, text_of, the_draft)
from zylch.storage import database as db
from zylch.storage.models import Mailbox
from zylch.storage.storage import Storage

SHOP = "shop@second.test"
ORIGINAL = "<original@customer.test>"
BOTH = pytest.mark.parametrize("removed", [False, True], ids=["active", "switched-off"])


def add_mailbox(address=SHOP, removed=False) -> str:
    with db.get_session() as session:
        box = Mailbox(owner_id=OWNER, address=address, is_primary=False,
                      removed_at=datetime(2026, 11, 1) if removed else None)
        session.add(box)
        session.flush()
        return box.id


def warned(result, code="other_mailbox") -> list:
    return [row["value"] for row in result["warnings"] if row["code"] == code]


def refused(result, cause, detail=None):
    assert (result["ok"], result["cause"]) == (False, cause), result
    assert detail is None or result["detail"] == detail
    return result


# The mail

@BOTH
@pytest.mark.parametrize("named", [False, True], ids=["chosen", "named"])
def test_a_mail_of_another_mailbox_is_answered_from_the_primary_one(person, removed, named):
    person.change(mailbox_id=add_mailbox(removed=removed), to_email=SHOP)
    source = {"source_email_id": person.source} if named else {}
    checked = person.ask(check=True, **source)
    assert checked["state"] == "checked", checked
    assert checked["source"]["id"] == person.source and not NativeMailbox.drafts
    result = person.ask(body="Our answer.", **source)
    assert result["ok"] and result["to"] == [CUSTOMER], result
    assert warned(checked) == warned(result) == [f"the mail came to {SHOP}, and the reply leaves from {OWNER}"]
    draft = the_draft()
    assert (str(draft["From"]), str(draft["In-Reply-To"]), text_of(draft)) == (OWNER, ROOT, "Our answer.")


def test_the_model_reads_the_conversation_across_the_mailboxes(person):
    person.change(mailbox_id=add_mailbox(), body_plain="A question to the shop")
    later = add_mail(1, mailbox_id=add_mailbox("old@second.test", removed=True), body_plain="A detail")
    assert person.ask(source_email_id=person.source)["ok"]
    context = person.sent_context()
    assert context["source"]["body"] == "A question to the shop"
    assert later in [row["id"] for row in context["correspondence"]["emails"]]
    assert text_of(the_draft()) == "The requested answer."


def test_a_mail_that_lies_in_two_mailboxes_is_one_mail_and_the_primary_one_counts(person):
    add_mail(1, sender=CUSTOMER, mailbox_id=add_mailbox(), message_id_header=ROOT, minutes=5)
    result = person.ask(check=True)
    assert result["ok"] and result["source"]["id"] == person.source and not warned(result)
    assert [row["id"] for row in result["newer_messages"] if not row["own"]] == []
    listed = refused(person.ask(source_email_id="unknown", check=True), "source_unknown", "exact_source_required")
    assert [row["id"] for row in listed["answerable"]] == [person.source]


def test_a_copy_named_by_the_person_is_the_same_mail_and_the_same_request(person):
    copy = add_mail(1, sender=CUSTOMER, mailbox_id=add_mailbox(), message_id_header=ROOT)
    params = {"source_email_id": copy, "request_key": "a-key-that-names-a-copy", "body": "Our answer."}
    first = person.ask(**params)
    assert first["ok"] and first["source"]["id"] == person.source and not warned(first)
    for source in (copy, person.source):
        again = person.ask(**{**params, "source_email_id": source})
        assert again["ok"] and again["draft_id"] == first["draft_id"]
    assert NativeMailbox.creates == 1
    refused(person.ask(**{**params, "source_email_id": add_mail(2)}), "request_key_conflict")


def test_a_refusal_about_a_mail_without_a_message_id_still_shows_the_mail(person):
    nameless = add_mail(1, mailbox_id=add_mailbox(), message_id_header=None)
    stop = refused(person.ask(source_email_id=nameless, check=True), "source_unknown")
    assert stop["source"]["id"] == nameless


def test_the_same_mail_that_reaches_the_primary_one_meanwhile_is_not_a_later_mail(person):
    person.change(mailbox_id=add_mailbox())
    arrived = []
    person.during(lambda: arrived.append(add_mail(1, sender=CUSTOMER, message_id_header=ROOT)))
    result = person.ask(source_email_id=person.source)
    assert result["ok"] and arrived and arrived[0] not in [row["id"] for row in result["newer_messages"]]


# Our own addresses

@BOTH
@pytest.mark.parametrize("together", [False, True], ids=["customer-in-the-primary-one", "both-in-the-other-one"])
def test_what_the_other_mailbox_sent_is_ours(person, removed, together):
    box = add_mailbox(removed=removed)
    if together:
        person.change(mailbox_id=box)
    ours = add_mail(1, sender=SHOP, mailbox_id=box)
    result = person.ask(check=True)
    assert result["ok"] and result["source"]["id"] == person.source and result["to"] == [CUSTOMER], result
    assert [row["own"] for row in result["newer_messages"] if row["id"] == ours] == [True]
    assert warned(result, "already_answered") == ["2026-10-09T00:01:00"]
    named = refused(person.ask(source_email_id=ours, check=True), "source_own_address")
    assert [row["id"] for row in named["answerable"]] == [person.source]


def test_a_conversation_that_only_the_switched_off_mailbox_wrote_in_has_nothing_to_answer(person):
    person.change(mailbox_id=add_mailbox(removed=True), from_email=SHOP)
    refused(person.ask(check=True), "no_answerable_mail")
    refused(person.ask(source_email_id=person.source, check=True), "source_own_address")


def test_a_customer_goes_before_the_user_of_a_switched_off_mailbox(person):
    add_mailbox(removed=True)
    theirs = add_mail(1, sender=SHOP)
    result = person.ask(check=True)
    assert result["source"]["id"] == person.source and warned(result, "already_answered")
    named = person.ask(source_email_id=theirs, check=True)
    assert named["ok"] and named["to"] == [SHOP]


def test_somebody_whose_mailbox_was_switched_off_can_still_write_to_us(person):
    add_mailbox(CUSTOMER, removed=True)
    for source in ({}, {"source_email_id": person.source}):
        result = person.ask(check=True, **source)
        assert result["ok"] and result["source"]["id"] == person.source and result["to"] == [CUSTOMER]


# Certified mail, which has a mailbox of its own

def test_a_certified_mail_is_answered_and_its_receipt_points_to_it(person):
    box = add_mailbox("pec@second.test")
    person.change(mailbox_id=box, original_message_id=ORIGINAL, pec_markers={"kind": "transport"})
    receipt = add_mail(1, mailbox_id=box, sender="posta-certificata@provider.test", original_message_id=ORIGINAL,
                       pec_markers={"kind": "receipt", "reference_message_id": ORIGINAL})
    stop = refused(person.ask(source_email_id=receipt), "certified_receipt")
    assert stop["refers_to"]["id"] == person.source and stop["refers_to"]["answerable"] is True
    result = person.ask(body="Our answer.")
    assert result["ok"] and result["source"]["id"] == person.source and warned(result)
    assert str(the_draft()["In-Reply-To"]) == ORIGINAL


def test_a_receipt_is_not_taken_for_the_mail_of_ours_it_confirms(person):
    ours = add_mail(1, sender=OWNER, message_id_header=REPLY)
    receipt = add_mail(2, mailbox_id=add_mailbox("pec@second.test"), sender="posta-certificata@provider.test",
                       original_message_id=REPLY, pec_markers={"kind": "receipt", "reference_message_id": REPLY})
    stop = refused(person.ask(source_email_id=receipt, check=True), "certified_receipt")
    assert stop["source"]["id"] == receipt
    assert (stop["refers_to"]["id"], stop["refers_to"]["answerable"]) == (ours, False)


# The draft, the sending and what the sending closes

def test_the_draft_that_answers_it_can_be_replaced_with_the_handle_that_is_shown(person):
    person.change(mailbox_id=add_mailbox())
    first = person.ask(body="A first text.")
    shown = refused(person.ask(body="A second text."), "draft_exists")["existing_draft"]["id"]
    assert shown == first["draft_id"]
    result = person.ask(body="A second text.", replace_draft_id=shown)
    assert result["ok"] and result["replaced"] == shown and warned(result)
    assert text_of(the_draft()) == "A second text."


def sent_copy(monkeypatch):
    """What the next synchronisation of the primary's Sent folder stores."""
    from zylch.email.imap_client import _parse_message_bytes

    monkeypatch.setattr("zylch.storage.storage._generate_email_embedding", lambda email: None)
    raw = NativeMailbox.delivered[0]
    row, identifier = _parse_message_bytes(raw), str(parsed(raw)["Message-ID"])
    row.update(id=identifier, message_id_header=identifier)
    Storage.get_instance().store_emails_batch(OWNER, [row])
    return row


@BOTH
def test_the_sent_answer_closes_the_task_of_the_mail(person, journey, monkeypatch, removed):  # noqa: F811
    from zylch.workers import task_creation
    from zylch.workers.task_creation_email import analyze_recent_email_events

    asked = datetime.now(timezone.utc) - timedelta(hours=2)
    person.change(mailbox_id=add_mailbox(removed=removed), to_email=SHOP, date=asked,
                  date_timestamp=int(asked.timestamp()), task_processed_at=asked)
    store = Storage.get_instance()
    assert store.store_task_item(OWNER, {
        "event_type": "email", "event_id": person.source, "contact_email": CUSTOMER, "action_required": True,
        "urgency": "medium", "reason": "The customer waits.", "suggested_action": "Answer",
        "sources": {"emails": [person.source], "thread_id": ROOT}})
    assert len(store.get_tasks_by_thread(OWNER, ROOT)) == 1
    draft = person.ask(body="Our answer.")["draft_id"]
    outcome = asyncio.run(journey.effects.send("token", "mailbox-send-key-0000009", draft))
    assert outcome["ok"] and outcome["state"] == "sent", outcome
    assert str(parsed(NativeMailbox.delivered[0])["From"]) == OWNER
    assert sent_copy(monkeypatch)["thread_id"] == ROOT
    with patch.object(task_creation, "make_llm_client", return_value=MagicMock()):
        worker = task_creation.TaskWorker(storage=store, owner_id=OWNER, user_email=OWNER)
    worker._task_prompt, worker._task_prompt_loaded = "A synthetic prompt", True
    worker.hybrid_search = MagicMock()
    worker.hybrid_search.search.return_value = []
    worker._analyze_event = AsyncMock(side_effect=AssertionError("no model is asked about our own answer"))
    asyncio.run(analyze_recent_email_events(worker))
    assert store.get_tasks_by_thread(OWNER, ROOT) == []


# The scheduled operator keeps its limits

def test_a_scheduled_request_still_answers_mail_of_the_primary_mailbox_only(person):
    person.change(mailbox_id=add_mailbox())
    response = person.respond(source_email_id=person.source, operator_origin="scheduled_operator",
                              operator_origin_version=1, request_text="Answer the selected source message.")
    assert "exact_source_required" in str(response), response
    assert not NativeMailbox.drafts and not person.model.calls
