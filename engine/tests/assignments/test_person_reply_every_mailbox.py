"""A person answers mail of every mailbox the profile has or had; the reply leaves from the primary one."""

import asyncio
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from mail_fixture import REPLY, ROOT
from native_mailbox import OWNER, NativeMailbox, parsed
from person_reply_fixture import (  # noqa: F401 (fixtures)
    CUSTOMER, add_mail, journey, person, put_draft, scheduled, text_of, the_draft)
from zylch.services.mailbox_draft_mime import build
from zylch.storage import database as db
from zylch.storage.models import Mailbox
from zylch.storage.storage import Storage

SHOP = "shop@second.test"
ORIGINAL = "<original@customer.test>"
ELSEWHERE = "<the-same-conversation@second.test>"  # The thread ID that the other mailbox gives it.
BOTH = pytest.mark.parametrize("removed", [False, True], ids=["active", "switched-off"])
THREADS = pytest.mark.parametrize("thread", [ROOT, ELSEWHERE], ids=["one-thread", "two-threads"])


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
    assert first["ok"] and first["source"]["id"] == copy and warned(first)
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


# One mail under two thread IDs

@pytest.mark.parametrize("typed", [ROOT, ELSEWHERE])
def test_the_primary_copy_counts_whichever_thread_is_named(person, typed):
    box = add_mailbox()
    copy = add_mail(1, thread=ELSEWHERE, sender=CUSTOMER, mailbox_id=box, message_id_header=ROOT)
    for source in ({}, {"source_email_id": copy}, {"source_email_id": person.source}):
        result = person.ask(thread_key=typed, check=True, **source)
        selected = source.get("source_email_id", person.source)
        assert result["ok"] and result["source"]["id"] == selected, result
        assert result["source"]["thread_id"] == (ELSEWHERE if selected == copy else ROOT)
        assert bool(warned(result)) == (selected == copy)
        assert copy not in [row["id"] for row in result["newer_messages"]]
    later = add_mail(2, thread=ELSEWHERE, sender=CUSTOMER, mailbox_id=box)
    result = person.ask(thread_key=typed, check=True)
    assert result["ok"] and result["source"]["id"] == later and warned(result)


def test_threads_are_joined_through_every_mail_they_share(person):
    box, third = add_mailbox(), "<a-third-thread@example.test>"
    add_mail(1, thread=ELSEWHERE, mailbox_id=box, message_id_header=ROOT, sender=CUSTOMER)
    add_mail(2, thread=ELSEWHERE, mailbox_id=box, message_id_header="<shared@example.test>")
    add_mail(3, thread=third, message_id_header="<shared@example.test>")
    last = add_mail(4, thread=third, sender=CUSTOMER)
    add_mail(5, thread="<unrelated@example.test>", sender=CUSTOMER)
    for typed in (ROOT, ELSEWHERE, third):
        assert person.ask(thread_key=typed, check=True)["source"]["id"] == last


def test_another_thread_whose_mail_answers_this_one_is_a_conversation_of_its_own(person):
    add_mail(1, thread=ELSEWHERE, sender=CUSTOMER, in_reply_to=ROOT)
    result = person.ask(check=True)
    assert result["source"]["id"] == person.source and result["newer_messages"] == []


def test_the_same_request_through_the_other_thread_gives_the_same_draft(person):
    copy = add_mail(1, thread=ELSEWHERE, sender=CUSTOMER, mailbox_id=add_mailbox(), message_id_header=ROOT)
    params = {"thread_key": ELSEWHERE, "source_email_id": copy, "request_key": "a-key-for-two-threads",
              "body": "Our answer."}
    first = person.ask(**params)
    assert first["ok"] and first["source"]["id"] == copy
    for thread in (ELSEWHERE, ROOT):
        for source in (copy, person.source, None):
            again = person.ask(**{**params, "thread_key": thread, "source_email_id": source})
            assert again["ok"] and again["draft_id"] == first["draft_id"], again
    assert NativeMailbox.creates == 1
    other = add_mail(2, thread="<unrelated@example.test>", sender=CUSTOMER)
    for changes in ({"thread_key": "<unrelated@example.test>"}, {"source_email_id": other},
                    {"thread_key": "<unrelated@example.test>", "source_email_id": None}):
        refused(person.ask(**{**params, **changes}), "request_key_conflict")


@pytest.mark.parametrize("answered_in", ["the-primary-one", "the-other-one"])
def test_an_answer_in_one_thread_is_known_in_the_other(person, answered_in):
    box = add_mailbox()
    add_mail(1, thread=ELSEWHERE, sender=CUSTOMER, mailbox_id=box, message_id_header=ROOT)
    ours = (add_mail(2, sender=OWNER) if answered_in == "the-primary-one"
            else add_mail(2, thread=ELSEWHERE, sender=SHOP, mailbox_id=box))
    for typed in (ROOT, ELSEWHERE):
        result = person.ask(thread_key=typed, check=True)
        assert result["ok"] and result["source"]["id"] == person.source, result
        assert warned(result, "already_answered") == ["2026-10-09T00:02:00"]
        assert [row["own"] for row in result["newer_messages"] if row["id"] == ours] == [True]


# The MCP sends the draft a person has, whatever thread the store keeps the mail under

def sent(journey, draft):  # noqa: F811
    outcome = asyncio.run(journey.effects.send("token", "mailbox-send-key-0000011", draft))
    assert outcome["ok"] and outcome["state"] == "sent", outcome
    message = parsed(NativeMailbox.delivered[0])
    assert NativeMailbox.transmissions == 1 and str(message["From"]) == OWNER
    return message


@pytest.mark.parametrize("stored", ["a thread without an identifier", "<broken @example.test>", "&lt;half@example.test"])
def test_the_mcp_sends_an_answer_to_a_mail_with_an_unusual_thread(person, journey, monkeypatch, stored):  # noqa: F811
    person.change(thread_id=stored)
    draft = person.ask(thread_key=stored, body="Our answer.")
    assert draft["ok"] and not warned(draft, "already_answered"), draft
    assert str(sent(journey, draft["draft_id"])["In-Reply-To"]) == ROOT
    # The next synchronisation stores our answer under the thread its own headers give.
    assert sent_copy(monkeypatch)["thread_id"] == ROOT != stored
    again = person.ask(thread_key=stored, check=True)
    assert again["ok"] and again["source"]["id"] == person.source and warned(again, "already_answered"), again


@BOTH
def test_the_mcp_sends_an_answer_written_by_hand_under_another_thread(person, journey, removed):  # noqa: F811
    """A mail program names the ancestors it knows, not the thread ID the engine stored."""
    person.change(mailbox_id=add_mailbox(removed=removed))
    add_mail(1, thread=ELSEWHERE, sender="posta-certificata@provider.test", original_message_id=ROOT,
             pec_markers={"kind": "receipt", "reference_message_id": ROOT})
    earlier = "<earlier@customer.test>"
    person.change(references=earlier)
    draft = put_draft(build(OWNER, to=[CUSTOMER], subject="Re: Question", body="By hand.", in_reply_to=ROOT,
                            references=[earlier, ROOT], message_id="<by-hand@example.test>"))
    message = sent(journey, draft)
    assert text_of(message) == "By hand." and str(message["References"]).split() == [earlier, ROOT]


def test_the_mcp_sends_an_answer_to_a_mail_that_lies_under_two_threads(person, journey):  # noqa: F811
    copy = add_mail(1, thread=ELSEWHERE, sender=CUSTOMER, mailbox_id=add_mailbox(), message_id_header=ROOT)
    draft = person.ask(thread_key=ELSEWHERE, source_email_id=copy, body="Our answer.")["draft_id"]
    assert str(sent(journey, draft)["In-Reply-To"]) == ROOT


def test_the_mcp_still_refuses_a_draft_that_answers_no_stored_mail(person, journey):  # noqa: F811
    for number, target in enumerate((None, "<never-stored@example.test>")):
        draft = put_draft(build(OWNER, to=[CUSTOMER], subject="Hello", body="By hand.", in_reply_to=target,
                                message_id=f"<by-hand-{number}@example.test>"), f"by-hand-{number}")
        with pytest.raises(Exception, match="exact_reply_source_unavailable"):
            asyncio.run(journey.effects.send("token", f"mailbox-send-key-000002{number}", draft))
    assert NativeMailbox.transmissions == 0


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


@THREADS
def test_what_a_former_colleague_sent_us_a_copy_of_stays_ours(person, thread):
    """His mailbox shows that he wrote to the customer for us; the primary one holds the copy that counts."""
    values = {"thread": thread, "sender": SHOP, "message_id_header": "<for-the-customer@second.test>"}
    add_mail(1, mailbox_id=add_mailbox(removed=True), **values)
    add_mail(2, mailbox_id=add_mailbox("third@second.test"), message_id_header=ROOT, thread=thread, sender=CUSTOMER)
    ours = add_mail(3, minutes=1, **{**values, "thread": ROOT})
    result = person.ask(source_email_id=None)
    assert result["ok"] and result["source"]["id"] == person.source and result["to"] == [CUSTOMER], result
    assert [row["own"] for row in result["newer_messages"] if row["id"] == ours] == [True]
    assert warned(result, "already_answered")
    shown = {row["id"]: row["written_by_us"] for row in person.sent_context()["correspondence"]["emails"]}
    assert shown[ours] is True
    assert ours not in [row["id"] for row in refused(
        person.ask(source_email_id=ours, check=True), "source_own_address")["answerable"]]


def test_a_conversation_with_only_a_former_colleagues_copy_has_nothing_to_answer(person):
    """Without another mail from outside, his own mail must not become the one that is answered."""
    person.change(from_email=SHOP)
    add_mail(1, thread=ELSEWHERE, sender=SHOP, mailbox_id=add_mailbox(removed=True), message_id_header=ROOT)
    refused(person.ask(check=True), "no_answerable_mail")
    refused(person.ask(source_email_id=person.source, check=True), "source_own_address")


@BOTH
def test_our_mailboxes_are_left_out_of_the_copied_people(person, removed):
    add_mailbox(removed=removed)
    person.change(cc_email=f"Shop <{SHOP.upper()}>, A Friend <friend@third.test>")
    result = person.ask(body="Our answer.")
    assert result["ok"] and result["cc"] == ["friend@third.test"], result
    assert [address.addr_spec for address in the_draft()["Cc"].addresses] == ["friend@third.test"]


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


def test_a_receipt_for_a_mail_that_a_switched_off_mailbox_sent_does_not_offer_it(person):
    box = add_mailbox("pec@second.test", removed=True)
    values = {"thread": ELSEWHERE, "sender": "pec@second.test", "message_id_header": ORIGINAL}
    add_mail(1, mailbox_id=box, **values)
    ours = add_mail(2, minutes=1, **values)
    receipt = add_mail(3, mailbox_id=box, sender="posta-certificata@provider.test", original_message_id=ORIGINAL,
                       pec_markers={"kind": "receipt", "reference_message_id": ORIGINAL})
    stop = refused(person.ask(source_email_id=receipt, check=True), "certified_receipt")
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
    from zylch.storage.models import Email, TaskItem
    from zylch.workers import task_creation
    from zylch.workers.task_answered import close_answered_tasks
    from zylch.workers.task_creation_email import analyze_recent_email_events

    asked = datetime.now(timezone.utc) - timedelta(hours=2)
    person.change(mailbox_id=add_mailbox(removed=removed), to_email=SHOP, date=asked,
                  date_timestamp=int(asked.timestamp()), task_processed_at=asked)
    store = Storage.get_instance()
    assert store.store_task_item(OWNER, {
        "event_type": "email", "event_id": person.source, "contact_email": CUSTOMER, "action_required": True,
        "urgency": "medium", "reason": "The customer waits.", "suggested_action": "Answer",
        "sources": {"emails": [person.source], "thread_id": ROOT}})
    with db.get_session() as session:
        task = session.query(TaskItem).filter_by(owner_id=OWNER, event_id=person.source).one()
        task.created_at = asked + timedelta(hours=1)
    tasks = store.get_tasks_by_thread(OWNER, ROOT)
    assert len(tasks) == 1
    draft = person.ask(body="Our answer.")["draft_id"]
    outcome = asyncio.run(journey.effects.send("token", "mailbox-send-key-0000009", draft))
    assert outcome["ok"] and outcome["state"] == "sent", outcome
    assert str(parsed(NativeMailbox.delivered[0])["From"]) == OWNER
    reply = sent_copy(monkeypatch)
    assert reply["thread_id"] == ROOT
    with db.get_session() as session:
        # Mail sync also stores the timestamp derived from the Date header.
        stored = session.query(Email).filter_by(owner_id=OWNER, gmail_id=reply["id"]).one()
        stored.date_timestamp = int(stored.date.replace(tzinfo=timezone.utc).timestamp())
    assert len(store.get_unprocessed_emails_for_task(OWNER)) == 1
    with (patch.object(task_creation, "make_llm_client", return_value=MagicMock()),
          patch.object(task_creation, "EmbeddingEngine", return_value=MagicMock())):
        worker = task_creation.TaskWorker(storage=store, owner_id=OWNER, user_email=OWNER)
    worker._task_prompt, worker._task_prompt_loaded = "A synthetic prompt", True
    worker.hybrid_search = MagicMock()
    worker.hybrid_search.search.return_value = []
    worker._analyze_event = AsyncMock(side_effect=AssertionError("no model is asked about our own answer"))
    asyncio.run(analyze_recent_email_events(worker))
    worker._analyze_event.assert_not_called()
    assert store.get_unprocessed_emails_for_task(OWNER) == []
    assert store.get_tasks_by_thread(OWNER, ROOT) == tasks
    assert close_answered_tasks(OWNER, store) == (int(not removed), 0)
    assert store.get_tasks_by_thread(OWNER, ROOT) == (tasks if removed else [])


# The scheduled operator keeps its limits

def test_a_scheduled_request_still_answers_mail_of_the_primary_mailbox_only(person):
    person.change(mailbox_id=add_mailbox())
    response = person.respond(source_email_id=person.source, operator_origin="scheduled_operator",
                              operator_origin_version=1, request_text="Answer the selected source message.")
    assert "exact_source_required" in str(response), response
    assert not NativeMailbox.drafts and not person.model.calls


def test_selected_copy_supplies_the_reply_fields_and_model_source(person):
    earlier = "<copy-ancestor@customer.test>"
    person.change(cc_email="first@customer.test", body_plain="First copy")
    copy = add_mail(1, sender=CUSTOMER, mailbox_id=add_mailbox(), message_id_header=ROOT,
                    thread=ELSEWHERE, cc_email="second@customer.test",
                    body_plain="Selected copy and quoted words", references=earlier)
    person.change(source_id=copy, subject="Copy subject")
    result = person.ask(thread_key=ROOT, source_email_id=copy)
    assert result["ok"] and result["source"]["id"] == copy and result["cc"] == ["second@customer.test"], result
    shown = person.sent_context()
    assert shown["source"]["body"] == "Selected copy and quoted words"
    assert shown["correspondence"]["emails"] == []
    draft = the_draft()
    assert str(draft["To"]) == CUSTOMER and str(draft["Cc"]) == "second@customer.test"
    assert str(draft["Subject"]) == "Re: Copy subject"
    assert str(draft["In-Reply-To"]) == ROOT and str(draft["References"]).split() == [ELSEWHERE, earlier, ROOT]


@pytest.mark.parametrize("certified", [False, True])
def test_same_id_with_another_sender_is_a_distinct_mail(person, certified):
    person.change(from_email=OWNER)
    values = {"message_id_header": ROOT}
    if certified:
        person.change(original_message_id=ORIGINAL, pec_markers={"kind": "transport"})
        values.update(message_id_header="<another-envelope@provider.test>", original_message_id=ORIGINAL,
                      pec_markers={"kind": "transport"})
    selected = add_mail(1, sender=CUSTOMER, mailbox_id=add_mailbox(), **values)
    result = person.ask(source_email_id=selected, body="Our answer.")
    assert result["ok"] and result["source"]["id"] == selected and result["to"] == [CUSTOMER], result
    assert str(the_draft()["In-Reply-To"]) == (ORIGINAL if certified else ROOT)


def test_same_id_different_customer_does_not_replace_selected_source_or_hide_existing_draft(person):
    customer = "another@customer.test"
    selected = add_mail(1, sender=customer, mailbox_id=add_mailbox(), message_id_header=ROOT)
    result = person.ask(source_email_id=selected, body="Answer.", request_key="selected-customer-reply-key")
    assert result["ok"] and result["source"]["id"] == selected and result["to"] == [customer], result
    refused(person.ask(source_email_id=person.source, body="Answer.", request_key="selected-customer-reply-key"),
            "request_key_conflict")
    existing = refused(person.ask(source_email_id=person.source, body="Other reply."), "draft_exists")
    assert existing["existing_draft"]["id"] == result["draft_id"]


@pytest.mark.parametrize("bad", ["", "broken thread"])
def test_unusable_copy_thread_adds_no_other_mails(person, bad):
    person.change(thread_id=bad)
    box = add_mailbox()
    copy = add_mail(1, sender=CUSTOMER, mailbox_id=box, message_id_header=ROOT, thread=ELSEWHERE)
    other = add_mail(2, thread=bad, sender="another@customer.test")
    assert refused(person.ask(thread_key=ELSEWHERE, source_email_id=other, check=True), "source_unknown")
    if bad:
        checked = person.ask(thread_key=bad, source_email_id=person.source, check=True)
        assert checked["ok"] and other not in [row["id"] for row in checked["newer_messages"]]
    result = person.ask(thread_key=ELSEWHERE, source_email_id=person.source, body="Answer.")
    assert result["ok"] and result["source"]["id"] == person.source, result
    assert str(the_draft()["References"]) == ROOT
    assert person.ask(thread_key=ELSEWHERE, source_email_id=copy, body="Answer.", check=True)["cause"] == "draft_exists"


def test_mail_itself_supplies_missing_thread(person, journey):
    person.change(thread_id="")
    result = person.ask(source_email_id=person.source, body="Answer.")
    assert result["ok"], result
    assert str(sent(journey, result["draft_id"])["In-Reply-To"]) == ROOT


@pytest.mark.parametrize("certified", [False, True])
def test_mcp_refuses_unbound_sender_collision(person, journey, certified):
    target = ORIGINAL if certified else ROOT
    values = {"message_id_header": ROOT}
    if certified:
        person.change(original_message_id=target, pec_markers={"kind": "transport"})
        values.update(original_message_id=target, message_id_header="<other-envelope@provider.test>",
                      pec_markers={"kind": "transport"})
    add_mail(1, sender="another@customer.test", mailbox_id=add_mailbox(), thread=ELSEWHERE, **values)
    draft = put_draft(build(OWNER, to=[CUSTOMER], subject="Answer", body="By hand.", in_reply_to=target,
                            references=[target]))
    with pytest.raises(Exception, match="exact_reply_source_unavailable"):
        asyncio.run(journey.effects.send("token", "ambiguous-source-send-key", draft))
    assert NativeMailbox.transmissions == 0


def test_mcp_rejects_foreign_refs_even_when_source_is_established(person, journey):
    result = person.ask(body="Answer.")
    add_mail(1, sender="another@customer.test", mailbox_id=add_mailbox(), thread=ELSEWHERE, message_id_header=ROOT)
    value = next(iter(NativeMailbox.drafts.values()))
    value["raw"] = build(OWNER, to=[CUSTOMER], subject="Changed", body="Answer.", in_reply_to=ROOT,
                         references=[ELSEWHERE, ROOT], message_id=str(parsed(value["raw"])["Message-ID"]))
    outcome = asyncio.run(journey.effects.send("token", "foreign-reference-send-key", result["draft_id"]))
    assert not outcome["ok"] and NativeMailbox.transmissions == 0, outcome


def test_mcp_answers_established_source_and_accepts_refs_from_genuine_copies(person, journey):
    earlier = "<copy-ancestor@customer.test>"
    add_mail(1, sender=CUSTOMER, mailbox_id=add_mailbox(), thread=ELSEWHERE, message_id_header=ROOT, references=earlier)
    result = person.ask(body="Answer.")
    other = add_mail(2, sender="another@customer.test", mailbox_id=add_mailbox("third@second.test"), message_id_header=ROOT)
    from zylch.services.mailbox_drafts import MailboxDrafts
    existing = MailboxDrafts(OWNER).create(to=["another@customer.test"], subject="Other answer", body="Other text.",
                                          thread_id=ROOT, in_reply_to=ROOT, references=[ROOT], source_id=other,
                                          request_key="ordinary-reuse-after-person")
    assert existing["id"] == result["draft_id"] and not existing["created"]
    value = next(iter(NativeMailbox.drafts.values()))
    value["raw"] = build(OWNER, to=[CUSTOMER], subject="Changed", body="Answer.", in_reply_to=ROOT,
                         references=[earlier, ELSEWHERE, ROOT], message_id=str(parsed(value["raw"])["Message-ID"]))
    message = sent(journey, result["draft_id"])
    assert str(message["To"]) == CUSTOMER and str(message["References"]).split() == [earlier, ELSEWHERE, ROOT]


@pytest.mark.parametrize("edit", [False, True])
def test_mcp_does_not_use_an_ordinary_create_receipt_to_resolve_ambiguity(person, journey, edit):
    from zylch.services.mailbox_drafts import MailboxDrafts

    second = add_mail(1, sender="another@customer.test", mailbox_id=add_mailbox(), message_id_header=ROOT)
    draft = put_draft(build(OWNER, to=[CUSTOMER], subject="Answer", body="By hand.", in_reply_to=ROOT,
                            references=[ROOT]))
    reused = MailboxDrafts(OWNER).create(to=[CUSTOMER], subject="Other answer", body="Other text.",
                                        in_reply_to=ROOT, thread_id=ROOT, references=[ROOT], source_id=second,
                                        request_key="ordinary-create-selected-key")
    assert reused["id"] == draft and not reused["created"]
    if edit:
        from zylch.rpc.draft_actions import drafts_update
        edited = asyncio.run(drafts_update({"draft_id": draft, "body": "Edited answer.",
                                            "request_key": "unverified-ordinary-edit"}, lambda *a: None))
        assert edited["ok"], edited
        draft = edited["draft"]["id"]
    with pytest.raises(Exception, match="exact_reply_source_unavailable"):
        asyncio.run(journey.effects.send("token", "ordinary-reused-draft-send", draft))
    assert NativeMailbox.transmissions == 0


@pytest.mark.parametrize("collision", [False, True])
def test_mcp_falls_back_to_unambiguous_source_if_recorded_row_is_gone(person, journey, collision):
    from zylch.storage.models import Email

    draft = person.ask(body="Answer.")["draft_id"]
    with db.get_session() as session:
        session.query(Email).filter(Email.id == person.source).delete()
    add_mail(1, sender=CUSTOMER, message_id_header=ROOT)
    if collision:
        add_mail(2, sender="another@customer.test", mailbox_id=add_mailbox(), message_id_header=ROOT)
        with pytest.raises(Exception, match="exact_reply_source_unavailable"):
            asyncio.run(journey.effects.send("token", "removed-source-send-key", draft))
        assert NativeMailbox.transmissions == 0
    else:
        assert str(sent(journey, draft)["To"]) == CUSTOMER


def test_mcp_uses_completed_mailbox_receipt_when_reply_record_is_unclosed(person, journey):
    result = person.ask(body="Answer.")
    with db.get_engine().begin() as conn:
        conn.exec_driver_sql("UPDATE operator_reply_operations SET state='uncertain', result=NULL WHERE id=?",
                             (result["operation_id"],))
    add_mail(1, sender="another@customer.test", mailbox_id=add_mailbox(), message_id_header=ROOT)
    assert str(sent(journey, result["draft_id"])["To"]) == CUSTOMER


@pytest.mark.parametrize("edits", [1, 2])
def test_mcp_keeps_the_prepared_source_after_ordinary_body_edits(person, journey, edits, monkeypatch):
    from zylch.rpc.draft_actions import drafts_update

    if edits == 2:
        # The real IMAP provider also retains the old RFC Message-ID in its update proof.
        original_get = NativeMailbox.get_draft

        def get_with_rfc_id(self, identifier):
            value = original_get(self, identifier)
            if value is not None:
                value["identity"]["rfc_message_id"] = str(parsed(value["raw"])["Message-ID"])
            return value

        monkeypatch.setattr(NativeMailbox, "get_draft", get_with_rfc_id)
    draft = person.ask(body="Answer.")["draft_id"]
    add_mail(1, sender="another@customer.test", mailbox_id=add_mailbox(), message_id_header=ROOT)
    for number in range(edits):
        body = f"Edited answer {number}."
        edited = asyncio.run(drafts_update({"draft_id": draft, "body": body,
                                            "request_key": f"ordinary-body-edit-{number}"}, lambda *a: None))
        assert edited["ok"] and edited["draft"]["source_id"] == person.source, edited
        assert edited["draft"]["id"] != draft
        draft = edited["draft"]["id"]
    message = sent(journey, draft)
    assert str(message["To"]) == CUSTOMER and text_of(message) == body


@pytest.mark.parametrize("wrong_id", [False, True])
@pytest.mark.parametrize("historical", [False, True], ids=["current", "historical-edit"])
def test_ordinary_reuse_does_not_change_prepared_source_after_edit(person, journey, monkeypatch, wrong_id, historical):
    from zylch.rpc.draft_actions import drafts_update
    from zylch.services.mailbox_drafts import MailboxDrafts

    draft = person.ask(body="Answer.")["draft_id"]
    other = add_mail(1, sender="another@customer.test", mailbox_id=add_mailbox(), message_id_header=ROOT)
    service = MailboxDrafts(OWNER)
    reused = service.create(to=[CUSTOMER], subject="Other answer", body="Other text.", in_reply_to=ROOT,
                            thread_id=ROOT, references=[ROOT], source_id=other if wrong_id else None,
                            request_key="ordinary-reuse-before-edit-key")
    assert reused["id"] == draft and not reused["created"]
    with monkeypatch.context() as patch:
        if historical:
            # Reproduce an edit recorded by the old lookup selecting the reuse receipt.
            from zylch.storage.mailbox_operations import MailboxOperations
            original = MailboxOperations.provenance
            reused_receipt = service.operation("ordinary-reuse-before-edit-key")

            def old_lookup(self, owner, draft_id, *args):
                return reused_receipt if draft_id == draft else original(self, owner, draft_id, *args)

            patch.setattr(MailboxOperations, "provenance", old_lookup)
        edited = asyncio.run(drafts_update({"draft_id": draft, "body": "Edited answer.",
                                            "request_key": "edit-after-reuse-key"}, lambda *a: None))
    expected = (other if wrong_id else None) if historical else person.source
    assert edited["ok"] and edited["draft"]["source_id"] == expected, edited
    message = sent(journey, edited["draft"]["id"])
    assert str(message["To"]) == CUSTOMER and text_of(message) == "Edited answer."
