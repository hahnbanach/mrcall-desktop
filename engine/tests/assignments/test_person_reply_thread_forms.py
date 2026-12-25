"""A conversation stored partly under its ID and partly under the HTML-escaped form of it is one conversation.

The engine sent replies whose threading headers were escaped, and the customers' programs copied them. The rows of
such a conversation are stored under `<ID>` and under `&lt;ID&gt;`, and the kernel asks for the first form only.
"""

import asyncio
import html

import pytest

from mail_fixture import REPLY, ROOT
from native_mailbox import OWNER, NativeMailbox
from person_reply_fixture import (  # noqa: F401 (fixtures)
    CUSTOMER, add_mail, journey, person, put_draft, scheduled, the_draft)
from test_scheduled_reply_generation import invoke
from zylch.services.mailbox_draft_mime import build
from zylch.storage.storage import Storage

ESCAPED = html.escape(ROOT)
OTHER = "other@example.test"


def add_escaped(number, **values):
    """A mail of the half that is stored under the escaped ID, with the headers such a mail has."""
    return add_mail(number, thread=ESCAPED, in_reply_to=REPLY,
                    references=f"{ESCAPED}\r\n {html.escape(REPLY)}\r\n {REPLY}", **values)


def codes(result):
    return [warning["code"] for warning in result["warnings"]]


def model_mail(person):
    return [row["id"] for row in person.sent_context()["correspondence"]["emails"]]


# The mail to answer

@pytest.mark.parametrize("asked", [ROOT, ESCAPED], ids=["plain-key", "escaped-key"])
def test_a_named_mail_of_the_escaped_half_is_answered_with_real_ids(person, asked):
    source = add_escaped(1)
    result = person.ask(thread_key=asked, source_email_id=source)
    assert result["cause"] is None and result["ok"], result
    assert result["source"]["id"] == source and result["source"]["thread_id"] == ROOT and result["to"] == [OTHER]
    draft = the_draft()
    assert draft["In-Reply-To"] == "<added-1@example.test>"
    assert str(draft["References"]).split() == [ROOT, REPLY, "<added-1@example.test>"]
    assert person.source in model_mail(person)


@pytest.mark.parametrize("asked", [ROOT, ESCAPED], ids=["plain-key", "escaped-key"])
def test_a_named_mail_of_the_plain_half_is_answered_with_the_whole_history(person, asked):
    other = add_escaped(1)
    result = person.ask(thread_key=asked, source_email_id=person.source)
    assert result["cause"] is None and result["ok"], result
    assert result["source"]["thread_id"] == ROOT and the_draft()["In-Reply-To"] == ROOT
    assert the_draft()["References"] == ROOT
    assert other in model_mail(person) and other in [row["id"] for row in result["newer_messages"]]


@pytest.mark.parametrize("latest", ["escaped", "plain"])
def test_the_latest_mail_is_chosen_across_both_halves(person, latest):
    escaped = add_escaped(1, minutes=9 if latest == "escaped" else 4)
    plain = add_mail(2, minutes=6)
    result = person.ask()
    assert result["source"]["id"] == (escaped if latest == "escaped" else plain), result
    assert result["ok"] and the_draft()["In-Reply-To"] == f"<added-{1 if latest == 'escaped' else 2}@example.test>"
    assert result["newer_messages"] == []


def test_a_repeated_key_shows_the_same_mail_and_the_real_id(person):
    source = add_escaped(1)
    first = person.ask(request_key="the-same-key-0001", source_email_id=source)
    again = person.ask(request_key="the-same-key-0001", source_email_id=source)
    assert first["ok"] and again["ok"] and again["draft_id"] == first["draft_id"], again
    assert again["source"] == first["source"] and NativeMailbox.creates == 1


# What was already done about it

@pytest.mark.parametrize("answers", ["plain", "escaped"])
def test_an_own_answer_in_the_other_half_is_reported(person, answers):
    add = add_mail if answers == "plain" else add_escaped
    source = add_escaped(1) if answers == "plain" else person.source
    own = add(5, sender=OWNER)
    result = person.ask(source_email_id=source)
    assert "already_answered" in codes(result), result
    assert result["ok"] and [row["id"] for row in result["newer_messages"] if row["own"]] == [own]


def test_a_draft_that_answers_the_other_half_is_found(person):
    add_escaped(1, minutes=9)
    handle = put_draft(build(OWNER, to=[OTHER], subject="Re: x", body="Mine", in_reply_to="<added-1@example.test>",
                             references=[ROOT, "<added-1@example.test>"]))
    result = person.ask()
    assert result["cause"] == "draft_exists" and result["existing_draft"]["id"] == handle, result
    assert NativeMailbox.creates == 0 and not person.model.calls


@pytest.mark.parametrize("header", ["In-Reply-To", "References"])
@pytest.mark.parametrize("wrapped", [False, True], ids=["escaped", "escaped-in-brackets"])
def test_a_draft_whose_own_headers_are_escaped_is_found(person, header, wrapped):
    value = f"<{ESCAPED}>" if wrapped else ESCAPED
    handle = put_draft(f"From: {OWNER}\r\nTo: {CUSTOMER}\r\nSubject: Re: x\r\nMessage-ID: <old-draft@example.test>\r\n"
                       f"{header}: {value}\r\n\r\nMine\r\n".encode())
    result = person.ask(source_email_id=person.source)
    assert result["cause"] == "draft_exists" and result["existing_draft"]["id"] == handle, result
    assert NativeMailbox.creates == 0 and not person.model.calls


# Only the exact form

@pytest.mark.parametrize("stored", [
    "&lt;customer-root@example.test.other&gt;", "&lt;Customer-root@example.test&gt;", "&lt;customer-root@example.test",
    "customer-root@example.test", "&amp;lt;customer-root@example.test&amp;gt;", f"{ESCAPED} {ESCAPED}", f"<{ESCAPED}>",
    "&lt;customer&amp;root@example.test&gt;"],
    ids=["longer", "other-case", "cut", "bare", "escaped-twice", "two-ids", "escaped-in-brackets", "ampersand"])
def test_a_similar_id_stays_another_conversation(person, stored):
    other = add_mail(1, thread=stored)
    refused = person.ask(source_email_id=other)
    assert refused["cause"] == "source_unknown" and other not in [row["id"] for row in refused["answerable"]]
    result = person.ask()
    assert result["ok"] and result["source"]["id"] == person.source and result["newer_messages"] == [], result
    assert other not in model_mail(person)


def test_ids_that_differ_by_an_ampersand_entity_stay_apart(person):
    plain, literal = add_mail(1, thread="<a&b@example.test>"), add_mail(2, thread="<a&amp;b@example.test>")
    escaped = add_mail(3, thread="&lt;a&amp;b@example.test&gt;")

    def ids(key):
        return {row["id"] for row in Storage.get_instance().get_thread_emails(OWNER, key)}

    assert ids("<a&b@example.test>") == ids("&lt;a&amp;b@example.test&gt;") == {plain, escaped}
    assert ids("<a&amp;b@example.test>") == {literal}


# The routes that share the history

@pytest.mark.parametrize("asked", [ROOT, ESCAPED], ids=["plain-key", "escaped-key"])
def test_the_operator_mcp_answers_a_mail_of_the_escaped_half(journey, asked):  # noqa: F811
    source = add_escaped(1)

    def prepare(key):
        return asyncio.run(journey.effects.prepare("token", key, asked, source, [], "answer kindly"))

    result = prepare("mcp-prepare-key-0001")
    assert result["state"] == "completed", result
    assert the_draft()["In-Reply-To"] == "<added-1@example.test>"
    assert str(the_draft()["References"]).split() == [ROOT, REPLY, "<added-1@example.test>"]
    with pytest.raises(Exception, match="review_copy_exists_on_thread"):
        prepare("mcp-prepare-key-0002")


@pytest.mark.parametrize("asked", [ROOT, ESCAPED], ids=["plain-key", "escaped-key"])
def test_the_operator_mcp_finds_a_draft_that_lists_under_the_escaped_id(journey, asked):  # noqa: F811
    put_draft(f"From: {OWNER}\r\nTo: {CUSTOMER}\r\nSubject: Re: x\r\nMessage-ID: <old-draft@example.test>\r\n"
              f"In-Reply-To: {ESCAPED}\r\n\r\nMine\r\n".encode())
    source = add_escaped(1)
    with pytest.raises(Exception, match="review_copy_exists_on_thread"):
        asyncio.run(journey.effects.prepare("token", "mcp-prepare-key-0001", asked, source, [], "answer kindly"))
    assert NativeMailbox.creates == 0


def test_a_scheduled_reply_reads_the_whole_history(person):
    own = add_mail(1, thread=ESCAPED, sender=OWNER, references="", in_reply_to=REPLY)
    result = asyncio.run(invoke(person.model, mode="draft"))
    assert result["ok"] and result["state"] == "completed", result
    assert own in model_mail(person)


def test_ordinary_lookup_does_not_parse_ordinary_stored_identifiers(person):
    from zylch.storage import database as db
    from zylch.services.person_request import conversation

    add_mail(19, thread="<unrelated@example.test>")
    calls = []
    with db.get_engine().connect() as conn:
        raw = conn.connection.driver_connection
        def identifier(value):
            calls.append(value)
            return value or ""
        raw.create_function("mail_identifier", 1, identifier)
        raw.create_function("mail_has_identifier", 2, lambda value, _: identifier(value) and 0)
    try:
        assert conversation(OWNER, ROOT)
        assert not calls, calls
    finally:
        from zylch.utils.msgid import first_identifier, read_identifiers
        import json
        with db.get_engine().connect() as conn:
            raw = conn.connection.driver_connection
            raw.create_function("mail_identifier", 1, first_identifier, deterministic=True)
            raw.create_function("mail_has_identifier", 2, lambda value, ids: bool(set(read_identifiers(value)) & set(json.loads(ids))), deterministic=True)
