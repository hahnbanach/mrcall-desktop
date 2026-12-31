"""Scheduled reply decisions across the guarded SDK, SQLite and a synthetic mailbox."""

import asyncio
import json
from base64 import b64encode
from importlib import import_module
from threading import Event
from types import SimpleNamespace

import anthropic
import pytest
from jsonschema import Draft202012Validator

from mail_fixture import ROOT
from test_mailbox_caller_journey import (
    NativeMailbox, OWNER, absence_lock_observations, journey, negotiated_hold_rpc, parsed,
    publish_instructions, scheduled_rpc, source_wire,
)
from zylch.llm.client import LLMClient
from zylch.rpc.draft_actions import drafts_compose_reply
from zylch.services import operator_reply_generation as generation
from zylch.services import project_store
from zylch.services.mailbox_drafts import MailboxDrafts
from zylch.services.operator_reply_generation import generate
from zylch.services.operator_reply_operations import ReplyRefusal
from zylch.storage import database as db
from zylch.storage.models import LlmReservation, LlmUsage
from zylch.storage.storage import Storage


DRAFT = {"decision": "draft", "body": "The requested answer.", "reason": "", "missing_facts": []}
REVIEW = {"decision": "needs_review", "body": "", "reason": "Price requires confirmation.", "missing_facts": ["Price"]}
PRIVATE_REASON = "Internal explanation: the sender supplied the current terms."


def review_decision(**fields):
    return {**REVIEW, **fields}


def text_block(value):
    # Keep real UTF-8 byte lengths, while escaped lone surrogates can exercise field validation.
    text = json.dumps(value, ensure_ascii=False).encode("utf-8", "backslashreplace").decode("utf-8")
    return {"type": "text", "text": text}


# What the reply model really returns: its reasoning is mandatory, so a block of it precedes
# every answer. Under the provider's default display its text is empty and only signed.
REASONING = {"type": "thinking", "thinking": "", "signature": "fixture-signature"}


@pytest.fixture
def scheduled(env, journey, monkeypatch):
    Storage.get_instance()
    publish_instructions(env)
    source = next(raw for folder in journey.mail.messages.values() for raw in folder.values()
                  if str(parsed(raw)["Message-ID"]) == ROOT)
    monkeypatch.setattr(NativeMailbox, "conversation", lambda self, target: [
        {"message_id": "native-source", "raw": source, "labels": ["INBOX"]}], raising=False)

    def send(self, raw):
        type(self).transmissions += 1
        self.delivered.append(raw)

    monkeypatch.setattr(NativeMailbox, "send_message", send, raising=False)
    payload = {"id": "msg_fixture", "type": "message", "role": "assistant", "model": "claude-sonnet-5-5",
               "content": [text_block(DRAFT)], "stop_reason": "end_turn", "stop_sequence": None,
               "usage": {"input_tokens": 32, "output_tokens": 12, "cache_read_input_tokens": 0,
                         "cache_creation_input_tokens": 0}}
    fixture = SimpleNamespace(calls=[], status=200, payload=payload, params={
        "thread_key": ROOT, "source_email_id": journey.mail.root_id, "request_key": "generated-reply-fixture-01",
        "mode": "send", "operator_origin": "scheduled_operator", "operator_origin_version": 1,
        "request_text": "Address the exact question in the selected message."})

    sdk_http = import_module(anthropic.DefaultHttpxClient.__base__.__module__)

    def respond(request):
        assert request.url.path == "/v1/messages"
        fixture.calls.append(json.loads(request.content))
        if fixture.status != 200:
            return sdk_http.Response(fixture.status, json={"type": "error", "error": {
                "type": "api_error", "message": "Provider diagnostic that must stay private."}})
        return sdk_http.Response(200, json={**fixture.payload,
                                            "content": [REASONING, *fixture.payload["content"]]})

    client = LLMClient("direct", api_key="fixture", model=payload["model"])
    client._client.close()
    with anthropic.Anthropic(api_key="fixture", max_retries=0, http_client=anthropic.DefaultHttpxClient(
            transport=sdk_http.MockTransport(respond))) as sdk:
        client._client = sdk
        fixture.client = client
        monkeypatch.setattr("zylch.llm.routed_model", lambda role: payload["model"] if role == "MODEL_TASK_SOLVE" else None)
        monkeypatch.setattr("zylch.llm.make_llm_client", lambda *, model: client if model == payload["model"] else None)
        monkeypatch.setattr(generation, "generate", generate)
        yield fixture


def invoke(scheduled, **overrides):
    return drafts_compose_reply({**scheduled.params, **overrides}, lambda *args: None)


def paid_attempts():
    with db.get_session() as session:
        return [(row.id, row.settled_at is not None) for row in session.query(LlmReservation).all()]


def test_request_with_stale_instructions_refuses_before_model_or_mailbox_dispatch(scheduled):
    with pytest.raises(ReplyRefusal, match="current_instruction_versions_required"):
        asyncio.run(invoke(scheduled, instruction_versions=[]))
    assert not scheduled.calls and not paid_attempts()
    assert NativeMailbox.transmissions == NativeMailbox.creates == 0


@pytest.mark.parametrize("mode", ["draft", "send"])
def test_unpriced_route_refuses_before_sdk_or_mailbox_dispatch(env, scheduled, mode):
    scheduled.params["mode"] = mode
    scheduled.client.model = "unpriced-fixture-model"
    first = asyncio.run(invoke(scheduled))
    assert first["state"] == "failed_before_dispatch" and first["effect_certainty"] == "not-dispatched"
    assert first["cause"] == "reply_generation_budget_or_provider_refusal"
    env.select("alice")
    assert asyncio.run(invoke(scheduled)) == asyncio.run(invoke(scheduled, recover_only=True)) == first
    assert not scheduled.calls and not paid_attempts() and first["reservation_ids"] == []
    with db.get_session() as session:
        assert session.query(LlmUsage).count() == 0
    with db.get_engine().connect() as conn:
        assert conn.exec_driver_sql("SELECT COUNT(*) FROM mailbox_operation_receipts").scalar_one() == 0
    assert NativeMailbox.creates == NativeMailbox.transmissions == NativeMailbox.updates == 0
    assert not NativeMailbox.trash


@pytest.mark.parametrize("mode", ["draft", "send"])
@pytest.mark.parametrize("decision", [
    DRAFT,
    {**DRAFT, "reason": PRIVATE_REASON},
    {**DRAFT, "body": "é" * 32768, "reason": "é" * 2048},
    REVIEW,
    review_decision(reason="Published instructions require supervisor approval.", missing_facts=[]),
    review_decision(reason="é" * 2048, missing_facts=["é" * 512] + [f"Fact {n}" for n in range(1, 20)]),
], ids=["draft", "internal-reason", "draft-inclusive-limits", "review", "policy-escalation", "review-inclusive-limits"])
def test_scheduled_decision_uses_exact_context_and_one_native_schema(env, scheduled, mode, decision):
    scheduled.params["mode"] = mode
    if decision["decision"] == "needs_review" and not decision["missing_facts"]:
        policy = b64encode(b"All replies require supervisor approval.").decode()
        project_store.write(env.space, "operator-instructions", "procedures.md", policy, 1, "fixture")
    scheduled.payload["content"] = [text_block(decision)]
    result = asyncio.run(invoke(scheduled))
    assert result["ok"], result
    assert len(scheduled.calls) == 1
    wire = scheduled.calls[0]
    assert wire["model"] == "claude-sonnet-5-5" and wire["max_tokens"] == 8192
    assert "tools" not in wire and "tool_choice" not in wire
    form = wire["output_config"]["format"]
    assert form["type"] == "json_schema"
    assert "nonblank and at most 4096 UTF-8 bytes" in wire["system"]
    assert "up to 20 entries, each a nonblank string of at most 1024 UTF-8 bytes" in wire["system"]
    assert "When policy requires escalation and no facts are missing, return an empty missing_facts array" in wire["system"]
    assert form["schema"] == {
        "type": "object", "additionalProperties": False, "required": ["decision", "body", "reason", "missing_facts"],
        "properties": {
            "decision": {"type": "string", "enum": ["draft", "needs_review"]}, "body": {"type": "string"},
            "reason": {"type": "string"}, "missing_facts": {"type": "array", "items": {"type": "string"}},
        },
    }
    validator = Draft202012Validator(form["schema"])
    validator.validate(decision)
    for invalid in ({"reply": {"decision": "draft", "body": "old"}}, {"decision": "draft"},
                    {**DRAFT, "reason": False}, {**REVIEW, "extra": True}, {**REVIEW, "decision": "unknown"}):
        assert not validator.is_valid(invalid)
    request = json.loads(wire["messages"][0]["content"])
    assert request["request"] == scheduled.params["request_text"]
    assert request["context"]["source"]["id"] == scheduled.params["source_email_id"]
    assert {d["path"] for d in request["context"]["instructions"]} == {"procedures.md", "mail/alice@example.test.md"}
    assert request["context"]["correspondence"]["emails"]
    env.select("alice")
    again = asyncio.run(invoke(scheduled, recover_only=True))
    assert again == asyncio.run(invoke(scheduled)) == result
    assert len(scheduled.calls) == 1
    assert paid_attempts() == [(result["reservation_ids"][0], True)]
    with db.get_session() as session:
        assert session.query(LlmUsage.id, LlmUsage.input_tokens, LlmUsage.output_tokens).all() == [
            (result["reservation_ids"][0], 32, 12)]
    with db.get_engine().connect() as conn:
        receipt_count = conn.exec_driver_sql("SELECT COUNT(*) FROM mailbox_operation_receipts").scalar_one()
        saved = json.loads(conn.exec_driver_sql("SELECT result FROM operator_reply_operations").scalar_one())
    assert NativeMailbox.updates == 0 and not NativeMailbox.trash
    if decision["decision"] == "draft":
        assert result["state"] == ("sent" if mode == "send" else "completed") and receipt_count == 1
        assert NativeMailbox.transmissions == int(mode == "send") and NativeMailbox.creates == int(mode == "draft")
        raw = NativeMailbox.delivered[0] if mode == "send" else next(iter(NativeMailbox.drafts.values()))["raw"]
        assert parsed(raw).get_content().rstrip("\r\n") == decision["body"]
        assert PRIVATE_REASON not in json.dumps(result) and PRIVATE_REASON not in json.dumps(saved)
    else:
        expected = {key: decision[key] for key in ("reason", "missing_facts")}
        assert result["state"] == "needs_review" and result["review"] == saved == expected
        assert receipt_count == NativeMailbox.transmissions == NativeMailbox.creates == 0


def test_the_fixture_model_is_the_one_the_role_table_gives_and_it_always_reasons(monkeypatch):
    """The refusal this file once required reached production when the table moved to a model
    whose reasoning is mandatory. A new pick must be mirrored here, reply shape included."""
    from zylch.llm.roles.catalogue import metadata

    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    monkeypatch.setenv("LLM_MODEL_PRESET", "balanced")
    for name in ("MODEL_TASK_SOLVE", "ANTHROPIC_MODEL"):
        monkeypatch.delenv(name, raising=False)
    model = import_module("zylch.llm").routed_model("MODEL_TASK_SOLVE")
    assert model == "claude-sonnet-5-5" and metadata(model)["reasoning"]["mandatory"] is True


@pytest.mark.parametrize("mode", ["draft", "send"])
@pytest.mark.parametrize("content,stop,status,cause", [
    ([{"type": "text", "text": "Private malformed output."}], "end_turn", 200, "structured_draft_required"),
    ([{"type": "text", "text": '{"decision":"draft"'}], "end_turn", 200, "structured_draft_required"),
    ([{"type": "text", "text": '{"decision":"draft","body":"x","reason":"","missing_facts":[],"reason":""}'}],
     "end_turn", 200, "structured_draft_required"),
    ([], "end_turn", 200, "structured_draft_required"),
    ([text_block(DRAFT)], "max_tokens", 200, "incomplete_or_tool_generation_refused"),
    ([text_block(DRAFT), {"type": "redacted_thinking", "data": ""}],
     "end_turn", 200, "incomplete_or_tool_generation_refused"),
    ([text_block(DRAFT), {"type": "tool_use", "id": "call", "name": "send", "input": {}}],
     "end_turn", 200, "incomplete_or_tool_generation_refused"),
    ([text_block(DRAFT)], "refusal", 200, "incomplete_or_tool_generation_refused"),
    ([{**text_block(DRAFT), "refusal": "provider refused"}], "end_turn", 200, "incomplete_or_tool_generation_refused"),
    ([{"type": "text", "text": " " * 70001}], "end_turn", 200, "generation_response_too_large"),
    ([], "end_turn", 500, "reply_generation_provider_error"),
], ids=["malformed", "partial", "duplicate", "empty", "truncated", "malformed-reasoning", "tool", "refusal",
        "text-block-refusal", "oversize-envelope", "provider-error"])
def test_reopen_preserves_body_free_generation_failure_and_original_paid_attempt(
        env, scheduled, monkeypatch, mode, content, stop, status, cause):
    scheduled.params["mode"] = mode
    scheduled.payload.update(content=content, stop_reason=stop)
    scheduled.status = status
    assert_generation_failure(env, scheduled, monkeypatch, cause)


@pytest.mark.parametrize("mode", ["draft", "send"])
@pytest.mark.parametrize("decision,cause", [
    ({"reply": {"decision": "draft", "body": "old"}}, "structured_reply_decision_required"),
    ([DRAFT], "structured_reply_decision_required"),
    ({**DRAFT, "extra": False}, "structured_reply_decision_required"),
    ({k: v for k, v in DRAFT.items() if k != "reason"}, "structured_reply_decision_required"),
    ({**DRAFT, "decision": "unknown"}, "structured_reply_decision_required"),
    ({**DRAFT, "decision": []}, "structured_reply_decision_required"),
    ({**DRAFT, "missing_facts": ["Price"]}, "structured_reply_decision_required"),
    ({**DRAFT, "missing_facts": {}}, "structured_reply_decision_required"),
    ({**REVIEW, "body": "Must not send"}, "structured_reply_decision_required"),
    ({**REVIEW, "body": " "}, "structured_reply_decision_required"),
    ({**REVIEW, "body": None}, "structured_reply_decision_required"),
    ({**DRAFT, "body": None}, "structured_reply_decision_required"),
    ({**DRAFT, "body": "  "}, "bounded_plain_draft_body_required"),
    ({**DRAFT, "body": "\ud800"}, "bounded_plain_draft_body_required"),
    ({**DRAFT, "body": "é" * 32768 + "x"}, "bounded_plain_draft_body_required"),
    ({**DRAFT, "reason": None}, "review_reason_not_string"),
    ({**DRAFT, "reason": "  "}, "review_reason_blank"),
    ({**DRAFT, "reason": "\ud800"}, "review_reason_invalid_utf8"),
    ({**DRAFT, "reason": "é" * 2048 + "x"}, "review_reason_too_large"),
], ids=["nested", "array", "extra", "missing", "unknown", "decision-type", "draft-with-facts", "draft-facts-type",
        "review-with-body", "review-with-whitespace", "review-body-type", "draft-body-type", "draft-body-blank",
        "draft-body-utf8", "draft-body-size", "draft-reason-type", "draft-reason-blank", "draft-reason-utf8",
        "draft-reason-size"])
def test_invalid_flat_decision_never_reaches_mailbox(env, scheduled, monkeypatch, mode, decision, cause):
    scheduled.params["mode"] = mode
    scheduled.payload["content"] = [text_block(decision)]
    assert_generation_failure(env, scheduled, monkeypatch, cause)


@pytest.mark.parametrize("mode", ["draft", "send"])
@pytest.mark.parametrize("fields,cause", [
    ({"reason": None}, "review_reason_not_string"),
    ({"reason": " \t"}, "review_reason_blank"),
    ({"reason": "\ud800"}, "review_reason_invalid_utf8"),
    ({"reason": "é" * 2048 + "x"}, "review_reason_too_large"),
    ({"missing_facts": {"private": "value"}}, "review_missing_facts_not_array"),
    ({"missing_facts": [f"Fact {n}" for n in range(21)]}, "review_missing_facts_too_many"),
    ({"missing_facts": ["Private fact", 1]}, "review_fact_not_string"),
    ({"missing_facts": ["Private fact", " \n"]}, "review_fact_blank"),
    ({"missing_facts": ["Private fact", "\udc00"]}, "review_fact_invalid_utf8"),
    ({"missing_facts": ["Private fact", "é" * 512 + "x"]}, "review_fact_too_large"),
])
def test_invalid_review_identifies_the_field_and_constraint_after_reopen(env, scheduled, monkeypatch, mode, fields, cause):
    scheduled.params["mode"] = mode
    scheduled.payload["content"] = [text_block(review_decision(**fields))]
    assert_generation_failure(env, scheduled, monkeypatch, cause)


def assert_generation_failure(env, scheduled, monkeypatch, cause):
    first = asyncio.run(invoke(scheduled))
    assert first["ok"] is False and first["state"] == "failed_before_dispatch", first
    assert first["effect_certainty"] == "not-dispatched" and first["cause"] == cause
    with db.get_engine().connect() as conn:
        row = conn.exec_driver_sql("SELECT id, result FROM operator_reply_operations").one()
        assert row.id == first["operation_id"]
        assert json.loads(row.result) == {"stage": "generation", "cause": cause, "effect_certainty": "not-dispatched"}
        assert conn.exec_driver_sql("SELECT COUNT(*) FROM mailbox_operation_receipts").scalar_one() == 0
    monkeypatch.setattr(NativeMailbox, "__init__", lambda *args: pytest.fail("recovery opened provider"))
    env.select("alice")
    assert asyncio.run(invoke(scheduled)) == first
    assert asyncio.run(invoke(scheduled, recover_only=True)) == first
    reservation = first["reservation_ids"][0]
    assert len(scheduled.calls) == 1 and paid_attempts() == [(reservation, scheduled.status == 200)]
    with db.get_session() as session:
        usage = session.query(LlmUsage.id, LlmUsage.input_tokens, LlmUsage.output_tokens).all()
        assert usage == ([(reservation, 32, 12)] if scheduled.status == 200 else [])
    assert NativeMailbox.transmissions == NativeMailbox.creates == NativeMailbox.updates == 0
    assert not NativeMailbox.trash and not NativeMailbox.drafts and not NativeMailbox.delivered


@pytest.mark.parametrize("facts", [[], ["Confirmed terms"]])
def test_reopen_preserves_pre_dev16_terminal_review(env, scheduled, monkeypatch, facts):
    scheduled.payload["content"] = [text_block(REVIEW)]
    first = asyncio.run(invoke(scheduled))
    historical = {"reason": "Supervisor must approve.", "missing_facts": facts}
    with db.get_engine().begin() as conn:
        conn.exec_driver_sql("UPDATE operator_reply_operations SET result=? WHERE id=?",
                             (json.dumps(historical), first["operation_id"]))
    env.select("alice")
    monkeypatch.setattr(NativeMailbox, "__init__", lambda *args: pytest.fail("legacy recovery opened provider"))
    expected = {**first, "review": historical}
    assert asyncio.run(invoke(scheduled)) == asyncio.run(invoke(scheduled, recover_only=True)) == expected
    assert len(scheduled.calls) == 1 and paid_attempts() == [(first["reservation_ids"][0], True)]
    assert NativeMailbox.transmissions == NativeMailbox.creates == NativeMailbox.updates == 0


def test_reopen_preserves_dev14_generic_review_failure(env, scheduled, monkeypatch):
    scheduled.payload["content"] = [text_block(review_decision(reason=""))]
    first = asyncio.run(invoke(scheduled))
    historical = {"stage": "generation", "cause": "bounded_internal_review_required", "effect_certainty": "not-dispatched"}
    with db.get_engine().begin() as conn:
        conn.exec_driver_sql("UPDATE operator_reply_operations SET result=? WHERE id=?",
                             (json.dumps(historical), first["operation_id"]))
    env.select("alice")
    monkeypatch.setattr(NativeMailbox, "__init__", lambda *args: pytest.fail("legacy recovery opened provider"))
    expected = {**first, "cause": historical["cause"], "result": historical}
    assert asyncio.run(invoke(scheduled)) == asyncio.run(invoke(scheduled, recover_only=True)) == expected
    assert len(scheduled.calls) == 1 and paid_attempts() == [(first["reservation_ids"][0], True)]
    with db.get_engine().connect() as conn:
        assert json.loads(conn.exec_driver_sql("SELECT result FROM operator_reply_operations").scalar_one()) == historical
        assert conn.exec_driver_sql("SELECT COUNT(*) FROM mailbox_operation_receipts").scalar_one() == 0


def test_old_paid_operation_without_mailbox_receipt_stays_uncertain(env, scheduled, monkeypatch):
    scheduled.payload["content"] = []
    first = asyncio.run(invoke(scheduled))
    with db.get_engine().begin() as conn:
        conn.exec_driver_sql("UPDATE operator_reply_operations SET state='uncertain',result=NULL WHERE id=?",
                             (first["operation_id"],))
    env.select("alice")
    monkeypatch.setattr(NativeMailbox, "__init__", lambda *args: pytest.fail("legacy recovery opened provider"))
    recovered = asyncio.run(invoke(scheduled))
    assert not recovered["ok"] and recovered["state"] == "uncertain"
    assert recovered["operation_id"] == first["operation_id"]
    assert recovered["cause"] == "reply_operation_without_mailbox_receipt" and recovered["effect_certainty"] == "unknown"
    assert paid_attempts() == [(first["reservation_ids"][0], True)] and len(scheduled.calls) == 1
    with db.get_engine().connect() as conn:
        assert conn.exec_driver_sql("SELECT state, result FROM operator_reply_operations").one() == ("uncertain", None)
    assert NativeMailbox.transmissions == NativeMailbox.creates == 0


@pytest.mark.parametrize("reserved", [False, True], ids=["before-receipt", "after-reservation"])
def test_cancelled_writer_reconciles_only_original_send(env, scheduled, monkeypatch, reserved):
    entered, release = Event(), Event()
    sent = NativeMailbox.sent

    def pause_writer():
        entered.set()
        assert release.wait(10)

    if reserved:
        reserve = MailboxDrafts._reserve
        def after_reserve(*args, **kwargs):
            receipt = reserve(*args, **kwargs)
            pause_writer()
            return receipt
        monkeypatch.setattr(MailboxDrafts, "_reserve", after_reserve)
    else:
        persist = generation.persist
        def before_receipt(*args, **kwargs):
            pause_writer()
            return persist(*args, **kwargs)
        monkeypatch.setattr(generation, "persist", before_receipt)
    monkeypatch.setattr(NativeMailbox, "sent", lambda self, message: [])

    async def cancel():
        task = asyncio.create_task(invoke(scheduled))
        try:
            assert await asyncio.to_thread(entered.wait, 10)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            result = await invoke(scheduled, recover_only=True)
            assert result["state"] == "uncertain" and result["effect_certainty"] == "unknown", result
            assert result["cause"] == ("mailbox_operation_reserved" if reserved else "reply_operation_without_mailbox_receipt")
            assert NativeMailbox.transmissions == 0
            return result["operation_id"]
        finally:
            release.set()

    operation = asyncio.run(cancel())
    env.select("alice")
    pending = asyncio.run(invoke(scheduled))
    assert not pending["ok"] and pending["state"] == "uncertain" and pending["operation_id"] == operation
    assert pending["cause"] == "sent_not_yet_confirmed" and pending["effect_certainty"] == "unconfirmed"
    monkeypatch.setattr(NativeMailbox, "sent", sent)
    async def concurrent_recovery():
        return await asyncio.gather(invoke(scheduled, recover_only=True), invoke(scheduled, recover_only=True))

    confirmed, again = asyncio.run(concurrent_recovery())
    assert confirmed["ok"] and confirmed["state"] == "sent" and confirmed["message_id"] == pending["message_id"]
    assert confirmed["generation_operation_id"] == operation
    assert confirmed["operation_id"] == pending["mailbox_operation_id"]
    assert again["ok"] and again["message_id"] == confirmed["message_id"]
    assert len(scheduled.calls) == NativeMailbox.transmissions == 1 and NativeMailbox.creates == 0
    assert paid_attempts() == [(pending["reservation_ids"][0], True)]


@pytest.mark.parametrize("incident,state,cause", [
    ("human_draft", "draft_exists", "scheduled_draft_exists"),
    ("changed_rules", "failed_before_dispatch", "instructions_changed_before_private_commit"),
    ("two_senders", "failed_before_dispatch", "one_external_source_sender_required"),
])
def test_admitted_pre_writer_outcome_survives_reopen_with_its_paid_identity(
        scheduled, env, monkeypatch, incident, state, cause):
    from zylch.services.mailbox_draft_mime import build
    from zylch.services.operator_reply_operations import ReplyOperations
    from zylch.storage.models import Email

    if incident == "human_draft":
        async def person_saves_a_draft(context, request):
            decision = await generate(context, request)
            raw = build("alice@example.test", to=["customer@example.test"], subject="Review",
                        body="Human mailbox draft", message_id="<edit@example.test>",
                        in_reply_to=ROOT, references=[ROOT], thread_id=ROOT)
            NativeMailbox("alice@example.test").create_draft(raw, thread_id="native-thread")
            return decision
        monkeypatch.setattr(generation, "generate", person_saves_a_draft)
    elif incident == "changed_rules":
        scheduled.payload["content"] = [text_block(REVIEW)]
        finish = ReplyOperations._finish_review
        def publish_then_commit(*args):
            revision = b64encode(b"New published instructions.").decode()
            project_store.write(env.space, "operator-instructions", "procedures.md", revision, 1, "fixture")
            return finish(*args)
        monkeypatch.setattr(ReplyOperations, "_finish_review", publish_then_commit)
    else:
        with db.get_session() as session:
            source = session.get(Email, scheduled.params["source_email_id"])
            source.from_email = "first@example.test, second@example.test"

    first = asyncio.run(invoke(scheduled))
    assert first["state"] == state and first["cause"] == cause
    assert first["ok"] is (incident == "human_draft") and first["effect_certainty"] == "not-dispatched"
    assert first["operation_id"] == first["generation_operation_id"]
    assert len(first["reservation_ids"]) == 1 and paid_attempts() == [(first["reservation_ids"][0], True)]
    env.select("alice")
    monkeypatch.setattr(NativeMailbox, "__init__", lambda *args: pytest.fail("pre-writer recovery opened provider"))
    assert asyncio.run(invoke(scheduled)) == first
    assert asyncio.run(invoke(scheduled, recover_only=True)) == first
    with db.get_engine().connect() as conn:
        assert conn.exec_driver_sql("SELECT COUNT(*) FROM mailbox_operation_receipts").scalar_one() == 0
    assert len(scheduled.calls) == 1 and NativeMailbox.transmissions == 0
    assert NativeMailbox.creates == int(incident == "human_draft")


@pytest.mark.parametrize("paid", [False, True])
def test_missing_source_revalidation_preserves_admitted_receipt(env, journey, scheduled, monkeypatch, paid,
                                                               absence_lock_observations):
    from zylch.services.operator_reply_operations import ReplyOperations

    mailbox = source_wire(journey, monkeypatch)
    scheduled.params["mode"] = "draft"
    if paid:
        async def generate_then_remove(context, request):
            decision = await generate(context, request)
            mailbox.remove()
            return decision
        monkeypatch.setattr(generation, "generate", generate_then_remove)
    else:
        read_context = ReplyOperations._context
        reads = 0

        async def read_then_remove(self, *args):
            nonlocal reads
            result = await read_context(self, *args)
            reads += 1
            if reads == 1:
                mailbox.remove()
            return result
        monkeypatch.setattr(ReplyOperations, "_context", read_then_remove)

    response = negotiated_hold_rpc(journey, **scheduled.params)
    first = response.get("result") or {}
    assert first.get("state") == "mailbox_source_missing", response
    assert absence_lock_observations == [ROOT, ROOT]
    expected = {"stage": "context", "cause": "mailbox_source_missing", "effect_certainty": "not-dispatched"}
    assert first["ok"] and first["result"] == expected
    assert first["source_message_id"] == ROOT and first["thread_key"] == ROOT
    assert first["source_email_id"] == scheduled.params["source_email_id"]
    assert first["request_key"] == scheduled.params["request_key"]
    assert first["operation_id"] == first["generation_operation_id"]
    with db.get_engine().connect() as conn:
        saved = conn.exec_driver_sql("SELECT id, state, result, payload, reservation_ids FROM operator_reply_operations").one()
        assert saved.id == first["operation_id"] and saved.state == "failed_before_dispatch"
        assert json.loads(saved.result) == expected
        assert json.loads(saved.reservation_ids) == first["reservation_ids"]
        assert conn.exec_driver_sql("SELECT COUNT(*) FROM mailbox_operation_receipts").scalar_one() == 0
    assert paid_attempts() == [(identity, True) for identity in first["reservation_ids"]]
    assert len(first["reservation_ids"]) == len(scheduled.calls) == int(paid)
    env.select("alice")
    monkeypatch.setattr("zylch.email.imap_mailbox.IMAPMailbox",
                        lambda *args: pytest.fail("admitted missing-source recovery opened provider"))
    assert scheduled_rpc(journey, **scheduled.params, missing_source_hold_version=1, recover_only=True)["result"] == first
    old = scheduled_rpc(journey, **scheduled.params, recover_only=True)["result"]
    assert not old["ok"] and old["state"] == "failed_before_dispatch" and old["result"] == expected
    assert old["operation_id"] == first["operation_id"] and old["reservation_ids"] == first["reservation_ids"]
    assert "missing_source_hold_version" not in old and old["review"] is None
    with monkeypatch.context() as patch:
        load_dev96_recovery(patch)
        env.select("alice")
        rolled_back = scheduled_rpc(journey, **scheduled.params, recover_only=True)
        assert rolled_back["result"] == old
    env.select("alice")
    assert scheduled_rpc(journey, **scheduled.params, missing_source_hold_version=1, recover_only=True)["result"] == first
    with db.get_engine().connect() as conn:
        assert conn.exec_driver_sql("SELECT id, state, result, payload, reservation_ids FROM operator_reply_operations").one() == saved
    assert mailbox.wire.appends == 0 and not mailbox.wire.rows["Drafts"]
    assert len(scheduled.calls) == int(paid)
    from zylch.email import mailboxes
    env.select("bob")
    mailboxes.ensure_primary_mailbox()
    foreign = scheduled_rpc(journey, **scheduled.params, missing_source_hold_version=1, recover_only=True)
    assert "reply_operation_not_found" in foreign["error"]["message"], foreign


def test_admitted_incomplete_provider_record_preserves_private_failure(env, journey, scheduled, monkeypatch):
    mailbox = source_wire(journey, monkeypatch)
    scheduled.params["mode"] = "draft"
    original_select = mailbox.wire.select

    async def generate_then_remove(context, request):
        decision = await generate(context, request)
        mailbox.remove()

        def unrecognized_selection(folder, readonly=False):
            result = original_select(folder, readonly=readonly)
            mailbox.wire.untagged_responses["OK"] = [b"[UNKNOWN2] Fixture private response"]
            return result

        monkeypatch.setattr(mailbox.wire, "select", unrecognized_selection)
        return decision

    monkeypatch.setattr(generation, "generate", generate_then_remove)
    params = {**scheduled.params, "missing_source_hold_version": 1}
    response = scheduled_rpc(journey, **params)
    first = response.get("result") or {}
    assert first.get("state") == "failed_before_dispatch", response
    assert not first["ok"] and first["result"] == {
        "stage": "context", "cause": "reply_context_check_failed", "effect_certainty": "not-dispatched",
    }
    assert len(first["reservation_ids"]) == len(scheduled.calls) == 1
    assert paid_attempts() == [(identity, True) for identity in first["reservation_ids"]]
    with db.get_engine().connect() as conn:
        saved = conn.exec_driver_sql("SELECT id, state, result, reservation_ids, attribution FROM operator_reply_operations").one()
        assert saved.state == "failed_before_dispatch" and json.loads(saved.result) == first["result"]
        assert json.loads(saved.attribution)["observation_reason"] == "imap_observation_response_code"
        assert conn.exec_driver_sql("SELECT COUNT(*) FROM mailbox_operation_receipts").scalar_one() == 0
    monkeypatch.setattr("zylch.email.imap_mailbox.IMAPMailbox",
                        lambda *args: pytest.fail("admitted failure recovery opened provider"))
    assert scheduled_rpc(journey, **params, recover_only=True)["result"] == first
    with monkeypatch.context() as patch:
        load_dev96_recovery(patch)
        old_params = {key: value for key, value in params.items() if key != "missing_source_hold_version"}
        assert scheduled_rpc(journey, **old_params, recover_only=True)["result"] == first
    assert scheduled_rpc(journey, **params, recover_only=True)["result"] == first
    assert mailbox.wire.appends == 0 and len(scheduled.calls) == 1


@pytest.mark.parametrize("recover_only", [False, True])
@pytest.mark.parametrize("field", ["message_id_header", "invalid_alias", "missing_authority", "duplicate_payload", "duplicate_result"])
def test_retained_absence_rejects_impossible_source_or_ambiguous_receipt(env, journey, scheduled, monkeypatch,
                                                                      recover_only, field):
    from zylch.services.operator_reply_operations import _hash, _json

    mailbox = source_wire(journey, monkeypatch)
    scheduled.params["mode"] = "draft"

    async def generate_then_remove(context, request):
        decision = await generate(context, request)
        mailbox.remove()
        return decision

    monkeypatch.setattr(generation, "generate", generate_then_remove)
    initial = scheduled_rpc(journey, **scheduled.params, missing_source_hold_version=1)["result"]
    assert initial["state"] == "mailbox_source_missing"
    with db.get_engine().begin() as conn:
        row = conn.exec_driver_sql("SELECT payload, result FROM operator_reply_operations").one()
        payload = json.loads(row.payload)
        if field == "duplicate_payload":
            conn.exec_driver_sql("UPDATE operator_reply_operations SET payload=?", ('{"mode":"send",' + row.payload[1:],))
        elif field == "duplicate_result":
            conn.exec_driver_sql("UPDATE operator_reply_operations SET result=?",
                                 ('{"effect_certainty":"unknown",' + row.result[1:],))
        else:
            source = payload["context"]["source"]
            if field == "missing_authority":
                source["message_id"] = source.pop("message_id_header")
            elif field == "invalid_alias":
                source["thread_id"] = "<invalid..alias@example.test>"
            else:
                suffix = "@example.test>"
                source[field] = "<" + "a" * (999 - len(suffix) - 1) + suffix
            conn.exec_driver_sql("UPDATE operator_reply_operations SET payload=?,payload_hash=?",
                                 (_json(payload), _hash(payload)))
        saved = conn.exec_driver_sql("SELECT * FROM operator_reply_operations").one()
    response = scheduled_rpc(journey, **scheduled.params, missing_source_hold_version=1, recover_only=recover_only)
    assert response.get("error"), response
    with db.get_engine().connect() as conn:
        assert conn.exec_driver_sql("SELECT * FROM operator_reply_operations").one() == saved
    assert mailbox.wire.appends == 0 and len(scheduled.calls) == 1


def test_missing_source_recovery_preserves_admitted_identity_at_limit(env, journey, scheduled, monkeypatch):
    mailbox = source_wire(journey, monkeypatch)
    suffix = "@example.test>"
    target = "<" + "a" * (998 - len(suffix) - 1) + suffix
    scheduled.params["mode"] = "draft"
    scheduled.params["source_email_id"] = journey.mail.add(target, "customer@example.test", OWNER,
                                                          reply=ROOT, date="Thu, 08 Oct 2026 12:00:00 +0000")
    raw = next(raw for folder in journey.mail.messages.values() for raw in folder.values()
               if str(parsed(raw)["Message-ID"]) == target)
    uid = mailbox.wire.add(raw, "All")

    async def generate_then_remove(context, request):
        decision = await generate(context, request)
        mailbox.wire.rows["All"].pop(uid)
        for folder in journey.mail.messages.values():
            for key, value in list(folder.items()):
                if value == raw:
                    del folder[key]
        return decision

    monkeypatch.setattr(generation, "generate", generate_then_remove)
    first = scheduled_rpc(journey, **scheduled.params, missing_source_hold_version=1)["result"]
    assert first["state"] == "mailbox_source_missing" and first["source_message_id"] == target
    for recover_only in (False, True):
        assert scheduled_rpc(journey, **scheduled.params, missing_source_hold_version=1,
                             recover_only=recover_only)["result"] == first
    assert mailbox.wire.appends == 0 and len(scheduled.calls) == 1


def load_dev96_recovery(monkeypatch):
    import subprocess
    import sys
    from importlib.util import module_from_spec, spec_from_loader
    from pathlib import Path
    from zylch import services

    root = Path(__file__).resolve().parents[3]
    tag = "hosted-engine-0.1.57.dev96"
    if subprocess.run(["git", "rev-parse", "--verify", tag], cwd=root,
                      capture_output=True).returncode:
        pytest.skip("The installed predecessor tag is unavailable in this checkout.")
    leaves = ("operator_reply_operations", "mailbox_reply")
    for leaf in leaves:
        import_module(f"zylch.services.{leaf}")
    for leaf in leaves:
        name = f"zylch.services.{leaf}"
        origin = f"{tag}:engine/zylch/services/{leaf}.py"
        content = subprocess.check_output(["git", "show", origin], cwd=root)
        spec = spec_from_loader(name, loader=None, origin=origin)
        module = module_from_spec(spec)
        monkeypatch.setitem(sys.modules, name, module)
        monkeypatch.setattr(services, leaf, module)
        exec(compile(content, origin, "exec"), module.__dict__)


def test_admitted_missing_source_refuses_receipt_inserted_at_final_context_check(env, journey, scheduled, monkeypatch):
    from zylch.services.operator_reply_operations import ReplyOperations

    mailbox = source_wire(journey, monkeypatch)
    scheduled.params["mode"] = "draft"
    context = ReplyOperations._context
    contexts, created = [], []

    async def read_then_remove(self, *args):
        try:
            value = await context(self, *args)
        except ReplyRefusal as error:
            if str(error) == "mailbox_source_missing":
                service = MailboxDrafts(OWNER)
                receipt, token = service._reserve("concurrent-admitted-fixture-create", "create", ROOT, ROOT, {})
                created.append(service.operations.advance(receipt, token, "dispatch_possible"))
            raise
        contexts.append(value)
        if len(contexts) == 1:
            mailbox.remove()
        return value

    monkeypatch.setattr(ReplyOperations, "_context", read_then_remove)
    response = scheduled_rpc(journey, **scheduled.params, missing_source_hold_version=1)
    assert created and MailboxDrafts(OWNER).operation(created[0]["request_key"])["stage"] == "dispatch_possible"
    assert (response.get("result") or {}).get("state") != "mailbox_source_missing", response
    with db.get_engine().connect() as conn:
        result = conn.exec_driver_sql("SELECT result FROM operator_reply_operations").scalar_one()
    assert not result or json.loads(result).get("cause") != "mailbox_source_missing"
    assert mailbox.wire.appends == len(scheduled.calls) == 0


@pytest.mark.parametrize("distinct_source", [False, True])
def test_missing_source_recovery_rechecks_pending_receipt_after_commit(env, journey, scheduled, monkeypatch, distinct_source):
    from zylch.services.operator_reply_operations import ReplyOperations

    mailbox = source_wire(journey, monkeypatch)
    scheduled.params["mode"] = "draft"
    target = ROOT
    if distinct_source:
        target = "<later-source@example.test>"
        scheduled.params["source_email_id"] = journey.mail.add(target, "customer@example.test", OWNER,
                                                               reply=ROOT, date="Thu, 08 Oct 2026 12:00:00 +0000")
        raw = next(raw for folder in journey.mail.messages.values() for raw in folder.values()
                   if str(parsed(raw)["Message-ID"]) == target)
        mailbox.wire.add(raw, "All")
    context, recover = ReplyOperations._context, ReplyOperations.recover
    observed, committed, created = [], [], []

    async def read_then_remove(self, *args):
        value = await context(self, *args)
        if not observed:
            mailbox.wire.rows["All"].pop(next(uid for uid, item in mailbox.wire.rows["All"].items()
                                                 if str(parsed(item["raw"])["Message-ID"]) == target))
        observed.append(value)
        return value

    async def insert_after_commit(self, **kwargs):
        if not created:
            with db.get_engine().connect() as conn:
                committed.append(conn.exec_driver_sql("SELECT * FROM operator_reply_operations").one())
            assert committed[0].state == "failed_before_dispatch"
            assert json.loads(committed[0].result)["cause"] == "mailbox_source_missing"
            service = MailboxDrafts(OWNER)
            receipt, token = service._reserve("late-recovery-fixture-create", "create", ROOT, target, {})
            created.append(service.operations.advance(receipt, token, "dispatch_possible"))
        return await recover(self, **kwargs)

    monkeypatch.setattr(ReplyOperations, "_context", read_then_remove)
    monkeypatch.setattr(ReplyOperations, "recover", insert_after_commit)
    response = scheduled_rpc(journey, **scheduled.params, missing_source_hold_version=1)
    assert created and MailboxDrafts(OWNER).operation(created[0]["request_key"])["stage"] == "dispatch_possible"
    assert response.get("error"), response
    assert scheduled_rpc(journey, **scheduled.params, missing_source_hold_version=1, recover_only=True).get("error")
    with db.get_engine().connect() as conn:
        assert conn.exec_driver_sql("SELECT * FROM operator_reply_operations").one() == committed[0]
    assert mailbox.wire.appends == len(scheduled.calls) == 0


def test_admitted_missing_source_does_not_claim_definite_failure_with_own_receipt(env, journey, scheduled, monkeypatch):
    from zylch.services.operator_reply_operations import ReplyOperations

    mailbox = source_wire(journey, monkeypatch)
    scheduled.params["mode"] = "draft"
    context = ReplyOperations._context
    reads = []

    async def read_then_insert(self, *args):
        if reads:
            with db.get_engine().connect() as conn:
                operation = conn.exec_driver_sql("SELECT id FROM operator_reply_operations").scalar_one()
            service = MailboxDrafts(OWNER)
            receipt, token = service._reserve("prepare:" + operation, "create", ROOT, ROOT, {})
            service.operations.advance(receipt, token, "dispatch_possible")
            mailbox.remove()
        value = await context(self, *args)
        reads.append(True)
        return value

    monkeypatch.setattr(ReplyOperations, "_context", read_then_insert)
    response = scheduled_rpc(journey, **scheduled.params, missing_source_hold_version=1)
    assert response.get("error") or (response.get("result") or {}).get("effect_certainty") in {"unknown", "unconfirmed"}, response
    with db.get_engine().connect() as conn:
        state, result = conn.exec_driver_sql("SELECT state, result FROM operator_reply_operations").one()
        assert state == "uncertain" and result is None
        assert conn.exec_driver_sql("SELECT stage FROM mailbox_operation_receipts").scalar_one() == "dispatch_possible"
    assert mailbox.wire.appends == len(scheduled.calls) == 0


def test_unopted_missing_source_after_admission_keeps_legacy_failure(env, journey, scheduled, monkeypatch):
    from zylch.services.operator_reply_operations import ReplyOperations

    mailbox = source_wire(journey, monkeypatch)
    scheduled.params["mode"] = "draft"
    context = ReplyOperations._context
    reads = []

    async def read_then_remove(self, *args):
        value = await context(self, *args)
        reads.append(True)
        if len(reads) == 1:
            mailbox.remove()
        return value

    monkeypatch.setattr(ReplyOperations, "_context", read_then_remove)
    result = scheduled_rpc(journey, **scheduled.params)["result"]
    assert not result["ok"] and result["state"] == "failed_before_dispatch"
    assert result["result"] == {"stage": "context", "cause": "reply_context_check_failed",
                                "effect_certainty": "not-dispatched"}


@pytest.mark.parametrize("contradiction", ["reserved", "dispatch_possible", "completed", "previous-owner", "id", "mailbox_id",
                                          "message_id_header", "message_id_too_long", "original_message_id", "pec_markers",
                                          "thread_id", "attribution", "duplicate_attribution", "reservation"])
def test_recovered_missing_source_refuses_contradictory_receipt_or_binding(env, journey, scheduled, monkeypatch, contradiction):
    from uuid import uuid4
    from zylch.services.operator_reply_operations import _hash, _json

    mailbox = source_wire(journey, monkeypatch)
    scheduled.params["mode"] = "draft"

    async def generate_then_remove(context, request):
        decision = await generate(context, request)
        mailbox.remove()
        return decision

    monkeypatch.setattr(generation, "generate", generate_then_remove)
    first = scheduled_rpc(journey, **scheduled.params, missing_source_hold_version=1)["result"]
    assert first["state"] == "mailbox_source_missing"
    operation = first["operation_id"]
    if contradiction in {"reserved", "dispatch_possible", "completed", "previous-owner"}:
        service = MailboxDrafts("previous@example.test", mailbox_id="fixture-previous") if contradiction == "previous-owner" else MailboxDrafts(OWNER)
        receipt, token = service._reserve("prepare:" + operation, "create", ROOT, ROOT, {})
        if contradiction != "reserved":
            service.operations.advance(receipt, token, "dispatch_possible" if contradiction == "previous-owner" else contradiction)
    elif contradiction in {"attribution", "duplicate_attribution", "reservation"}:
        with db.get_engine().begin() as conn:
            if contradiction == "attribution":
                attribution = json.loads(conn.exec_driver_sql("SELECT attribution FROM operator_reply_operations").scalar_one())
                attribution["client_id"] = "other-fixture-client"
                conn.exec_driver_sql("UPDATE operator_reply_operations SET attribution=?", (_json(attribution),))
            elif contradiction == "duplicate_attribution":
                attribution = conn.exec_driver_sql("SELECT attribution FROM operator_reply_operations").scalar_one()
                conn.exec_driver_sql("UPDATE operator_reply_operations SET attribution=?",
                                     ('{"client_id":"other-fixture-client",' + attribution[1:],))
            else:
                conn.exec_driver_sql("UPDATE operator_reply_operations SET reservation_ids=?", (_json([str(uuid4())]),))
    else:
        with db.get_engine().begin() as conn:
            payload = json.loads(conn.exec_driver_sql("SELECT payload FROM operator_reply_operations WHERE id=?",
                                                        (operation,)).scalar_one())
            if contradiction == "message_id_too_long":
                payload["context"]["source"]["message_id_header"] = "<" + "a" * 16385 + "@example.test>"
            else:
                payload["context"]["source"][contradiction] = ("<bad..id@example.test>" if contradiction == "message_id_header"
                                                                   else str(uuid4()))
            conn.exec_driver_sql("UPDATE operator_reply_operations SET payload=?, payload_hash=? WHERE id=?",
                                 (_json(payload), _hash(payload), operation))
    response = scheduled_rpc(journey, **scheduled.params, missing_source_hold_version=1, recover_only=True)
    assert (response.get("result") or {}).get("state") != "mailbox_source_missing", response
    assert mailbox.wire.appends == 0 and len(scheduled.calls) == 1


@pytest.mark.parametrize("identity,invalid", [
    ("source_email_id", "invalid-fixture-identity"), ("operation_id", "invalid-fixture-identity"),
    ("thread_key", "invalid-fixture-identity"), ("thread_key", "<bad..root@example.test>"),
    ("thread_key", "<bad,root@example.test>"),
])
def test_recovered_missing_source_refuses_malformed_binding(env, journey, scheduled, monkeypatch, identity, invalid):
    from zylch.services.operator_reply_operations import _hash, _json

    mailbox = source_wire(journey, monkeypatch)
    scheduled.params["mode"] = "draft"

    async def generate_then_remove(context, request):
        decision = await generate(context, request)
        mailbox.remove()
        return decision

    monkeypatch.setattr(generation, "generate", generate_then_remove)
    first = scheduled_rpc(journey, **scheduled.params, missing_source_hold_version=1)["result"]
    assert first["state"] == "mailbox_source_missing"
    operation = first["operation_id"]
    params = dict(scheduled.params)
    with db.get_engine().begin() as conn:
        if identity in {"source_email_id", "thread_key"}:
            payload = json.loads(conn.exec_driver_sql("SELECT payload FROM operator_reply_operations WHERE id=?",
                                                        (operation,)).scalar_one())
            if identity == "source_email_id":
                payload["context"]["source"]["id"] = invalid
            payload["source"][identity] = params[identity] = invalid
            conn.exec_driver_sql("UPDATE operator_reply_operations SET payload=?, payload_hash=? WHERE id=?",
                                 (_json(payload), _hash(payload), operation))
        else:
            conn.exec_driver_sql("UPDATE operator_reply_operations SET id=? WHERE id=?", (invalid, operation))
    response = scheduled_rpc(journey, **params, missing_source_hold_version=1, recover_only=True)
    assert (response.get("result") or {}).get("state") != "mailbox_source_missing", response
    assert mailbox.wire.appends == 0 and len(scheduled.calls) == 1


@pytest.mark.parametrize("changed", ["thread_key", "request_key"])
def test_missing_source_recovery_refuses_payload_changed_after_admission_lookup(env, journey, scheduled, monkeypatch, changed):
    from zylch.services.operator_reply_operations import ReplyOperations, _hash, _json

    mailbox = source_wire(journey, monkeypatch)
    scheduled.params["mode"] = "draft"

    async def generate_then_remove(context, request):
        value = await generate(context, request)
        mailbox.remove()
        return value

    monkeypatch.setattr(generation, "generate", generate_then_remove)
    first = scheduled_rpc(journey, **scheduled.params, missing_source_hold_version=1)["result"]
    assert first["state"] == "mailbox_source_missing"
    recover = ReplyOperations.recover

    async def change_after_lookup(self, **kwargs):
        with db.get_engine().begin() as conn:
            if changed == "request_key":
                conn.exec_driver_sql("UPDATE operator_reply_operations SET request_key=?", ("other-fixture-request-key",))
            else:
                payload = json.loads(conn.exec_driver_sql("SELECT payload FROM operator_reply_operations").scalar_one())
                payload["source"]["thread_key"] = "<another-root@example.test>"
                conn.exec_driver_sql("UPDATE operator_reply_operations SET payload=?, payload_hash=?",
                                     (_json(payload), _hash(payload)))
        return await recover(self, **kwargs)

    monkeypatch.setattr(ReplyOperations, "recover", change_after_lookup)
    response = scheduled_rpc(journey, **scheduled.params, missing_source_hold_version=1, recover_only=True)
    assert response.get("error"), response
    assert mailbox.wire.appends == 0 and len(scheduled.calls) == 1


@pytest.mark.parametrize("shape", ["result_state", "stored_state", "success_cause"])
def test_recovery_refuses_unproved_wire_hold_after_completed_append(env, journey, scheduled, monkeypatch, shape):
    mailbox = source_wire(journey, monkeypatch)
    scheduled.params["mode"] = "draft"
    first = scheduled_rpc(journey, **scheduled.params)["result"]
    assert first["ok"] and first["state"] == "completed"
    result = {"cause": "mailbox_source_missing", "effect_certainty": "not-dispatched"}
    state = "completed"
    if shape == "result_state":
        result.update(state="mailbox_source_missing", missing_source_hold_version=1, ok=True)
    if shape == "stored_state":
        state = "mailbox_source_missing"
        result["ok"] = True
    with db.get_engine().begin() as conn:
        conn.exec_driver_sql("UPDATE operator_reply_operations SET state=?, result=? WHERE id=?",
                             (state, json.dumps(result), first["operation_id"]))
    mailbox.remove()
    response = scheduled_rpc(journey, **scheduled.params, missing_source_hold_version=1, recover_only=True)
    assert response.get("error"), response
    assert mailbox.wire.appends == len(scheduled.calls) == 1


@pytest.mark.parametrize("state,fields", [
    ("failed_before_dispatch", {"cause": "mailbox_source_missing", "created": True}),
    ("failed_before_dispatch", {}),
    ("answered", {"cause": "scheduled_answered"}),
    ("draft_exists", {"cause": "scheduled_draft_exists"}),
    ("needs_review", {"reason": "Fixture review.", "missing_facts": []}),
    ("completed", {"state": "failed_before_dispatch", "ok": False}),
    ("uncertain", {}),
])
def test_negotiated_recovery_refuses_definite_claim_after_confirmed_append(env, journey, scheduled, monkeypatch, state, fields):
    from zylch.services.operator_reply_operations import _json

    mailbox = source_wire(journey, monkeypatch)
    scheduled.params["mode"] = "draft"
    first = scheduled_rpc(journey, **scheduled.params, missing_source_hold_version=1)["result"]
    assert first["ok"] and first["state"] == "completed"
    failure = (fields if state == "needs_review" else
               {"cause": "reply_context_check_failed", "stage": "context", "effect_certainty": "not-dispatched", **fields})
    with db.get_engine().begin() as conn:
        conn.exec_driver_sql("UPDATE operator_reply_operations SET state=?, result=? WHERE id=?",
                             (state, _json(failure), first["operation_id"]))
        assert conn.exec_driver_sql("SELECT stage FROM mailbox_operation_receipts").scalar_one() == "completed"
        saved = conn.exec_driver_sql("SELECT * FROM operator_reply_operations").one()
    mailbox.remove()
    for recovery in (False, True):
        response = scheduled_rpc(journey, **scheduled.params, missing_source_hold_version=1, recover_only=recovery)
        assert response.get("error"), response
    with db.get_engine().connect() as conn:
        assert conn.exec_driver_sql("SELECT * FROM operator_reply_operations").one() == saved
        assert conn.exec_driver_sql("SELECT stage FROM mailbox_operation_receipts").scalar_one() == "completed"
    assert mailbox.wire.appends == len(scheduled.calls) == 1


@pytest.mark.parametrize("mutation", [
    {"cause": "mailbox_source_missing", "stage": "generation"},
    {"cause": "mailbox_source_missing", "effect_certainty": "unknown"},
    {"cause": "fixture_unproved_failure"},
    {"created": True, "source_email_id": "invalid-fixture-source"},
    {"stage": "mailbox"},
])
def test_negotiated_recovery_refuses_unproved_negative_result(env, journey, scheduled, monkeypatch, mutation):
    from zylch.services.operator_reply_operations import _json

    mailbox = source_wire(journey, monkeypatch)
    scheduled.params["mode"] = "draft"
    scheduled.client.model = "unpriced-fixture-model"
    first = scheduled_rpc(journey, **scheduled.params, missing_source_hold_version=1)["result"]
    assert first["state"] == "failed_before_dispatch" and first["effect_certainty"] == "not-dispatched"
    with db.get_engine().begin() as conn:
        conn.exec_driver_sql("UPDATE operator_reply_operations SET result=? WHERE id=?",
                             (_json({**first["result"], **mutation}), first["operation_id"]))
    for recovery in (False, True):
        response = scheduled_rpc(journey, **scheduled.params, missing_source_hold_version=1, recover_only=recovery)
        assert response.get("error"), response
    assert mailbox.wire.appends == len(scheduled.calls) == 0


@pytest.mark.parametrize("state,stored_alias", [("needs_review", None), ("needs_review", "escaped"), ("answered", None),
                                                ("draft_exists", None), ("failed_before_dispatch", None),
                                                ("failed_before_dispatch", 998), ("failed_before_dispatch", 999),
                                                ("failed_before_dispatch", 1015)])
def test_negotiated_recovery_preserves_genuine_predecessor_disposition(env, journey, scheduled, monkeypatch, state, stored_alias):
    mailbox = source_wire(journey, monkeypatch)
    scheduled.params["mode"] = "draft"
    if stored_alias is not None:
        from html import escape
        from zylch.storage.models import Email
        with db.get_session() as session:
            suffix = "@example.test>"
            alias = (escape(ROOT) if stored_alias == "escaped" else
                     "<" + "a" * (stored_alias - len(suffix) - 1) + suffix)
            session.query(Email).filter(Email.id == journey.mail.root_id).one().thread_id = alias
    if state == "needs_review":
        scheduled.payload["content"] = [text_block(REVIEW)]
    elif state == "failed_before_dispatch":
        scheduled.client.model = "unpriced-fixture-model"
    else:
        async def generate_then_reply(context, request):
            value = await generate(context, request)
            mid = "<provider-reply-fixture@example.test>"
            journey.mail.add(mid, OWNER, "customer@example.test", reply=ROOT, store=False,
                             date="Thu, 08 Oct 2026 10:01:00 +0000")
            raw = next(raw for folder in journey.mail.messages.values() for raw in folder.values()
                       if str(parsed(raw)["Message-ID"]) == mid)
            mailbox.wire.add(raw, "All" if state == "answered" else "Drafts",
                             labels=("Sent",) if state == "answered" else ())
            return value

        monkeypatch.setattr(generation, "generate", generate_then_reply)
    with monkeypatch.context() as patch:
        load_dev96_recovery(patch)
        from zylch.services import operator_reply_operations as predecessor
        patch.setattr(generation, "ReviewRequired", predecessor.ReviewRequired)
        patch.setattr(generation, "ReplyRefusal", predecessor.ReplyRefusal)
        first = scheduled_rpc(journey, **scheduled.params)["result"]
    # The predecessor may fail its review recording on an escaped archive alias;
    # that actual admitted negative disposition remains recoverable unchanged.
    assert first["state"] == ("failed_before_dispatch" if stored_alias == "escaped" else state) and first["operation_id"]
    calls = len(scheduled.calls)
    env.select("alice")
    assert scheduled_rpc(journey, **scheduled.params, recover_only=True)["result"] == first
    for recovery in (False, True):
        reply = scheduled_rpc(journey, **scheduled.params, missing_source_hold_version=1, recover_only=recovery)
        assert reply.get("result") == first, reply
    assert mailbox.wire.appends == 0 and len(scheduled.calls) == calls


@pytest.mark.parametrize("corruption", ["missing", "stage", "source", "result", "identity", "digest", "duplicate_result"])
def test_negotiated_recovery_requires_matching_terminal_mailbox_receipt(env, journey, scheduled, monkeypatch, corruption):
    from zylch.services import operator_reply_operations

    mailbox = source_wire(journey, monkeypatch)
    scheduled.params["mode"] = "draft"
    monkeypatch.setenv("COLLEAGUE_ADDRESSES", "member@example.test")
    original = operator_reply_operations.check_mailbox_write

    def roster_changes(owner, conn):
        original(owner, conn)
        monkeypatch.setenv("COLLEAGUE_ADDRESSES", "")

    monkeypatch.setattr(operator_reply_operations, "check_mailbox_write", roster_changes)
    first = scheduled_rpc(journey, **scheduled.params, missing_source_hold_version=1)["result"]
    assert first["state"] == "failed_before_dispatch" and first["cause"] == "colleague_roster_mismatch"
    assert scheduled_rpc(journey, **scheduled.params, missing_source_hold_version=1, recover_only=True)["result"] == first
    with db.get_engine().begin() as conn:
        receipt = conn.exec_driver_sql("SELECT * FROM mailbox_operation_receipts").one()
        assert receipt.stage == "not_dispatched" and receipt.id == first["mailbox_operation_id"]
        if corruption == "missing":
            conn.exec_driver_sql("DELETE FROM mailbox_operation_receipts WHERE id=?", (receipt.id,))
        elif corruption == "result":
            altered = {**json.loads(receipt.result), "source_id": "invalid-fixture-source"}
            conn.exec_driver_sql("UPDATE mailbox_operation_receipts SET result=? WHERE id=?", (json.dumps(altered), receipt.id))
        elif corruption == "duplicate_result":
            conn.exec_driver_sql("UPDATE mailbox_operation_receipts SET result=? WHERE id=?",
                                 ('{"effect_certainty":"verified",' + receipt.result[1:], receipt.id))
        else:
            column, value = {"stage": ("stage", "completed"), "source": ("source", "<other@example.test>"),
                             "identity": ("id", "invalid-fixture-receipt"), "digest": ("payload_digest", "invalid-fixture-digest")}[corruption]
            conn.exec_driver_sql(f"UPDATE mailbox_operation_receipts SET {column}=? WHERE id=?", (value, receipt.id))
    for recovery in (False, True):
        response = scheduled_rpc(journey, **scheduled.params, missing_source_hold_version=1, recover_only=recovery)
        assert response.get("error"), response
    assert mailbox.wire.appends == 0 and len(scheduled.calls) == 1


def test_negotiated_uncertain_recovery_does_not_promote_contradictory_receipt(env, journey, scheduled, monkeypatch):
    from zylch.services import operator_reply_operations

    mailbox = source_wire(journey, monkeypatch)
    scheduled.params["mode"] = "draft"
    monkeypatch.setenv("COLLEAGUE_ADDRESSES", "member@example.test")
    original = operator_reply_operations.check_mailbox_write

    def roster_changes(owner, conn):
        original(owner, conn)
        monkeypatch.setenv("COLLEAGUE_ADDRESSES", "")

    monkeypatch.setattr(operator_reply_operations, "check_mailbox_write", roster_changes)
    first = scheduled_rpc(journey, **scheduled.params, missing_source_hold_version=1)["result"]
    assert first["state"] == "failed_before_dispatch" and first["cause"] == "colleague_roster_mismatch"
    with db.get_engine().begin() as conn:
        conn.exec_driver_sql("UPDATE operator_reply_operations SET state='uncertain', result=NULL")
        conn.exec_driver_sql("UPDATE mailbox_operation_receipts SET source=?", ("<other@example.test>",))
        saved = conn.exec_driver_sql("SELECT * FROM operator_reply_operations").one()
    response = scheduled_rpc(journey, **scheduled.params, missing_source_hold_version=1, recover_only=True)
    assert response.get("error"), response
    with db.get_engine().connect() as conn:
        assert conn.exec_driver_sql("SELECT * FROM operator_reply_operations").one() == saved
    assert mailbox.wire.appends == 0 and len(scheduled.calls) == 1


@pytest.mark.parametrize("readback", [False, True], ids=["unconfirmed", "verified"])
def test_missing_source_recovery_retains_original_possible_append(env, journey, scheduled, monkeypatch, readback):
    mailbox = source_wire(journey, monkeypatch)
    scheduled.params["mode"] = "draft"
    append = mailbox.wire.append

    def lost(*args):
        append(*args)
        if not readback:
            mailbox.wire.rows["Drafts"].clear()
        raise OSError("Fixture response lost")

    monkeypatch.setattr(mailbox.wire, "append", lost)
    first = scheduled_rpc(journey, **scheduled.params, missing_source_hold_version=1)
    assert first.get("error"), first
    assert mailbox.wire.appends == len(scheduled.calls) == 1
    with db.get_engine().connect() as conn:
        operation, = conn.exec_driver_sql("SELECT id FROM operator_reply_operations").one()
        receipt = conn.exec_driver_sql("SELECT id, stage, message_id FROM mailbox_operation_receipts").one()
        assert receipt.stage == "unconfirmed"
    mailbox.remove()
    env.select("alice")
    response = scheduled_rpc(journey, **scheduled.params, missing_source_hold_version=1, recover_only=True)
    recovered = response["result"]
    assert recovered["operation_id"] == operation and recovered["reservation_ids"]
    if readback:
        assert recovered["ok"] and recovered["state"] == "completed" and recovered["current_draft"] == {"exists": True}
        assert recovered["result"]["draft_id"]
        raw, = [value["raw"] for value in mailbox.wire.rows["Drafts"].values()]
        assert str(parsed(raw)["Message-ID"]) == receipt.message_id
    else:
        assert not recovered["ok"] and recovered["state"] == "uncertain"
        assert recovered["effect_certainty"] == "unconfirmed" and recovered["mailbox_operation_id"] == receipt.id
    assert scheduled_rpc(journey, **scheduled.params, missing_source_hold_version=1)["result"] == recovered
    assert mailbox.wire.appends == len(scheduled.calls) == 1


def test_missing_source_under_locked_policy_keeps_original_mailbox_receipt(env, journey, scheduled, monkeypatch):
    from zylch.services import operator_reply_operations

    mailbox = source_wire(journey, monkeypatch)
    scheduled.params["mode"] = "draft"
    monkeypatch.setenv("COLLEAGUE_ADDRESSES", "member@example.test")
    locked_check = operator_reply_operations.check_mailbox_write

    def remove_under_lock(owner, conn):
        locked_check(owner, conn)
        mailbox.remove()

    monkeypatch.setattr(operator_reply_operations, "check_mailbox_write", remove_under_lock)
    first = scheduled_rpc(journey, **scheduled.params, missing_source_hold_version=1)
    assert first.get("error"), first
    with db.get_engine().connect() as conn:
        operation, = conn.exec_driver_sql("SELECT id FROM operator_reply_operations").one()
        receipt = conn.exec_driver_sql("SELECT id, stage, message_id FROM mailbox_operation_receipts").one()
        assert receipt.stage == "not_dispatched"
    assert mailbox.wire.appends == 0 and len(scheduled.calls) == 1
    env.select("alice")
    recovered = scheduled_rpc(journey, **scheduled.params, missing_source_hold_version=1, recover_only=True)["result"]
    assert not recovered["ok"] and recovered["state"] == "uncertain", recovered
    assert recovered["effect_certainty"] == "unknown", recovered
    assert recovered["operation_id"] == operation and recovered["mailbox_operation_id"] == receipt.id
    assert recovered["message_id"] == receipt.message_id
    assert mailbox.wire.appends == 0 and len(scheduled.calls) == 1


@pytest.mark.parametrize("scheduled_call", [False, True], ids=["person", "unattended"])
def test_a_persons_draft_keeps_the_copied_people_and_an_unattended_reply_does_not(
        env, scheduled, monkeypatch, scheduled_call):
    from zylch.storage.models import Email

    monkeypatch.setenv("EMAIL_ALIASES", "alias@example.test")
    sender = "customer@example.test"
    with db.get_session() as session:
        session.query(Email).filter(Email.id == scheduled.params["source_email_id"]).update({
            Email.cc_email: f'"Rossi, Ada" <ada@example.test>, Bo <bo@example.test>, ADA@example.test, '
                            f'{sender}, alice@example.test, alias@example.test'})
    scheduled.params["mode"] = "draft"
    if not scheduled_call:
        for key in ("operator_origin", "operator_origin_version"):
            scheduled.params.pop(key)
    result = asyncio.run(invoke(scheduled))
    assert result["ok"] and result["state"] == "completed", result
    draft = parsed(next(iter(NativeMailbox.drafts.values()))["raw"])
    assert [a.addr_spec for a in draft["To"].addresses] == [sender]
    copied = [a.addr_spec for a in draft["Cc"].addresses] if draft["Cc"] else []
    assert copied == ([] if scheduled_call else ["ada@example.test", "bo@example.test"])


def test_scheduled_send_preserves_nineteen_long_references(scheduled, journey, monkeypatch):
    from email.parser import BytesParser
    from email import policy

    chain = [ROOT] + [f"<{index:02d}" + "x" * 230 + "@example.test>" for index in range(18)]
    target = "<" + "t" * 235 + "@example.test>"
    source = journey.mail.add(target, "customer@example.test", OWNER,
                              date="Fri, 09 Oct 2026 10:00:00 +0000",
                              headers={"References": " ".join(chain), "In-Reply-To": chain[-1]})
    raws = [raw for folder in journey.mail.messages.values() for raw in folder.values()]
    monkeypatch.setattr(NativeMailbox, "conversation", lambda self, target: [
        {"message_id": str(index), "raw": raw, "labels": ["INBOX"]} for index, raw in enumerate(raws)])
    result = asyncio.run(invoke(scheduled, source_email_id=source))
    assert result["ok"] and result["state"] == "sent", result
    raw, = NativeMailbox.delivered
    message = BytesParser(policy=policy.default).parsebytes(raw)
    assert str(message["In-Reply-To"]).strip() == target
    assert str(message["References"]).split() == chain + [target]
    assert b"=?" not in raw.split(b"\r\n\r\n", 1)[0]


def test_scheduled_send_decodes_legacy_ancestry_before_checking_bound(scheduled, journey, monkeypatch):
    from email import policy
    from email.parser import BytesParser
    from zylch.storage.models import Email

    chain = [ROOT] + [f"<{index:02d}" + "x" * 883 + "@example.test>" for index in range(17)]
    target = "<legacy-long-ancestry@example.test>"
    source = journey.mail.add(target, "customer@example.test", OWNER,
                              date="Fri, 09 Oct 2026 10:00:00 +0000",
                              headers={"References": " ".join(chain), "In-Reply-To": chain[-1]})
    raws = [raw for folder in journey.mail.messages.values() for raw in folder.values()]
    original = next(raw for raw in raws if str(parsed(raw)["Message-ID"]) == target)
    legacy = BytesParser(policy=policy.compat32).parsebytes(original)["References"]
    assert len(legacy) > 16384 and len(" ".join(chain)) < 16384
    with db.get_session() as session:
        session.query(Email).filter_by(id=source).one().references = legacy
    monkeypatch.setattr(NativeMailbox, "conversation", lambda self, target: [
        {"message_id": str(index), "raw": raw, "labels": ["INBOX"]} for index, raw in enumerate(raws)])
    result = asyncio.run(invoke(scheduled, source_email_id=source))
    assert result["ok"] and result["state"] == "sent", result
    assert str(parsed(NativeMailbox.delivered[0])["References"]).split() == chain + [target]


def test_missing_source_recovery_preserves_long_stored_alias(env, journey, scheduled, monkeypatch):
    from zylch.storage.models import Email

    mailbox = source_wire(journey, monkeypatch)
    scheduled.params["mode"] = "draft"
    alias = "<" + "a" * 1000 + "@example.test>"
    with db.get_session() as session:
        session.query(Email).filter(Email.id == journey.mail.root_id).one().thread_id = alias

    async def generate_then_remove(context, request):
        decision = await generate(context, request)
        mailbox.remove()
        return decision

    monkeypatch.setattr(generation, "generate", generate_then_remove)
    first = scheduled_rpc(journey, **scheduled.params, missing_source_hold_version=1)
    with db.get_engine().connect() as conn:
        row = conn.exec_driver_sql("SELECT * FROM operator_reply_operations").one()
        assert row.state == "failed_before_dispatch"
        assert json.loads(row.payload)["context"]["source"]["thread_id"] == alias
    assert first.get("result", {}).get("state") == "mailbox_source_missing", first
    for recover_only in (False, True):
        assert scheduled_rpc(journey, **scheduled.params, missing_source_hold_version=1,
                             recover_only=recover_only)["result"] == first["result"]
    with db.get_engine().connect() as conn:
        assert conn.exec_driver_sql("SELECT * FROM operator_reply_operations").one() == row
    assert mailbox.wire.appends == 0 and len(scheduled.calls) == 1
