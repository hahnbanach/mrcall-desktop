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
from test_mailbox_caller_journey import NativeMailbox, OWNER, journey, parsed, publish_instructions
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
