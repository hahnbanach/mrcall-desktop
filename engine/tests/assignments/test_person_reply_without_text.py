"""The person has decided to answer: a model that returns no text is asked once more, never obeyed."""

import json

import pytest

from native_mailbox import NativeMailbox
from person_reply_fixture import journey, person, scheduled, table, text_of, the_draft  # noqa: F401 (fixtures)
from test_person_reply_causes import refused
from test_person_reply_model import SONNET, openrouter
from zylch.llm import budget
from zylch.storage import database as db
from zylch.storage.models import LlmReservation

REASON = "The mail is an automatic acknowledgement, so no reply is needed."
NOTHING = {"body": "", "reason": REASON, "missing_facts": []}
TEXT = {"body": "Thank you, we will wait for your answer.", "reason": "The mail is automatic.", "missing_facts": []}


def answers(person, *values):
    """One model answer per call; a call too many fails."""
    left = iter(values)
    person.during(lambda: person.answer(next(left)))


def operation():
    return table("operator_reply_operations")[0]


def paid():
    with db.get_session() as session:
        return {row.id: row.settled_at is not None for row in session.query(LlmReservation).all()}


def one_dispatch_rule(caplog):
    """How often the operation refused a paid request: the ledger names the class of the refusal."""
    return caplog.text.count("ledger transaction failed error=ReplyRefusal")


@pytest.mark.parametrize("first", [
    NOTHING, {**NOTHING, "body": " \n"}, {**NOTHING, "body": None}, {"reason": REASON}, REASON,
], ids=["empty", "blank", "null", "absent", "prose"])
def test_an_answer_without_a_text_is_asked_once_more(person, first):
    answers(person, first, TEXT)
    result = person.ask(source_email_id=person.source)
    assert result["ok"] and text_of(the_draft()) == TEXT["body"], result
    assert result["review"] == {"reason": "The mail is automatic.", "missing_facts": []}
    one, two = person.model.calls
    # The same request, plus a statement of the omission from the engine and not from the mail.
    assert two["messages"] == one["messages"] and two["max_tokens"] == one["max_tokens"]
    assert two["system"] != one["system"] and "previous answer" in json.dumps(two["system"])
    assert "previous answer" not in json.dumps(one["system"]) and REASON not in json.dumps(two)
    linked = json.loads(operation()["reservation_ids"])
    assert len(linked) == 2 and paid() == dict.fromkeys(linked, True)


def test_two_answers_without_a_text_return_the_reason_of_the_model(person):
    params = {"source_email_id": person.source, "request_key": "a-mail-that-needs-no-reply"}
    answers(person, {**NOTHING, "reason": "Unclear."}, NOTHING)
    first = refused(person.ask(**params), "generation_unusable", "bounded_plain_draft_body_required")
    assert first["review"] == {"reason": REASON, "missing_facts": []} and first["unsaved_body"] is None
    assert len(person.model.calls) == 2 and not NativeMailbox.drafts and operation()["state"] == "failed_before_dispatch"
    again = refused(person.ask(**params), "generation_unusable", "bounded_plain_draft_body_required")
    assert again["review"] == first["review"] and len(person.model.calls) == 2


@pytest.mark.parametrize("last", [{"body": "", "reason": "", "missing_facts": []}, "No."], ids=["no-reason", "prose"])
def test_a_reason_given_once_is_kept(person, last):
    answers(person, NOTHING, last)
    assert refused(person.ask(source_email_id=person.source), "generation_unusable")["review"]["reason"] == REASON


def test_a_second_request_that_fails_keeps_the_reason_of_the_first(person):
    params = {"source_email_id": person.source, "request_key": "a-provider-that-fails-later"}
    answers(person, NOTHING, NOTHING)
    count = person.model.calls.action

    def fail_second():
        count()
        person.model.status = 500 if len(person.model.calls) == 2 else 200
    person.during(fail_second)
    result = refused(person.ask(**params), "provider_error", "reply_generation_provider_error")
    assert result["review"]["reason"] == REASON and len(person.model.calls) == 2
    assert person.ask(**params)["review"]["reason"] == REASON and len(person.model.calls) == 2


def test_the_second_request_needs_its_own_place_in_the_daily_budget(person, monkeypatch):
    person.answer(NOTHING)
    person.during(lambda: monkeypatch.setattr(budget, "_budget", lambda: 1))
    result = refused(person.ask(source_email_id=person.source), "budget_reached")
    assert result["review"]["reason"] == REASON and len(person.model.calls) == 1 == len(paid())


def test_no_second_request_while_the_cost_of_the_first_is_unknown(person, monkeypatch, caplog):
    person.answer(NOTHING)
    monkeypatch.setattr(budget, "settle", lambda *args, **kwargs: 0)
    result = refused(person.ask(source_email_id=person.source), "budget_reached")
    assert result["review"]["reason"] == REASON and one_dispatch_rule(caplog) == 1
    assert len(person.model.calls) == 1 and list(paid().values()) == [False]


def test_a_third_request_and_one_nobody_allowed_are_refused(person, monkeypatch, caplog):
    """The limit is the operation's, whatever the code that writes the text does."""
    from zylch.services import operator_reply_generation as generation
    write = generation.generate_for_person

    async def twice(context, request, **kwargs):
        await write(context, request, **kwargs)
        return await write(context, request, **kwargs)
    person.answer(NOTHING)
    with monkeypatch.context() as patch:
        patch.setattr(generation, "generate_for_person", twice)
        refused(person.ask(source_email_id=person.source), "budget_reached")
    assert len(person.model.calls) == 1 == one_dispatch_rule(caplog)

    async def twice_when_allowed(context, request, **kwargs):
        return await (twice if kwargs else write)(context, request, **kwargs)
    monkeypatch.setattr(generation, "generate_for_person", twice_when_allowed)
    refused(person.ask(source_email_id=person.source), "budget_reached")
    assert len(person.model.calls) == 3 and one_dispatch_rule(caplog) == 2


@pytest.mark.parametrize("payload,cause", [
    ({"stop_reason": "max_tokens"}, "generation_cut_off"), ({"stop_reason": "refusal"}, "generation_unusable"),
], ids=["cut-off", "provider-refusal"])
def test_an_answer_that_did_not_finish_is_not_asked_again(person, payload, cause):
    person.answer(NOTHING, **payload)
    refused(person.ask(source_email_id=person.source), cause, "incomplete_or_tool_generation_refused")
    assert len(person.model.calls) == 1


def test_openrouter_is_asked_once_more_too(person, monkeypatch):
    import httpx

    def answer(body):
        return httpx.Response(200, json={
            "id": "fixture", "model": SONNET, "stop_reason": "end_turn", "provider": "Anthropic",
            "content": [{"type": "text", "text": json.dumps(NOTHING if len(bodies) == 1 else TEXT)}],
            "usage": {"input_tokens": 10, "output_tokens": 2, "cost": 0.0001}})
    bodies, held = openrouter(person, monkeypatch, SONNET, answer)
    result = person.ask(source_email_id=person.source)
    assert result["ok"] and text_of(the_draft()) == TEXT["body"], result
    assert len(bodies) == 2 and bodies[0]["messages"] == bodies[1]["messages"]
    # Each request holds its own maximum, never both at once: the first is settled before the second.
    assert held[0] >= 16384 * 10 / 1_000_000 and held[1] == pytest.approx(held[0], rel=0.05)
