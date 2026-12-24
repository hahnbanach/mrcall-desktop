"""The model request of a person's reply on each provider, and the unchanged one of the other routes."""

import asyncio
import hashlib
import json
from types import SimpleNamespace

import httpx
import pytest

from native_mailbox import NativeMailbox
from person_reply_fixture import journey, person, scheduled, text_of, the_draft  # noqa: F401 (fixtures)
from zylch.llm.budget import budget_snapshot
from zylch.llm.client import LLMClient
from zylch.llm.openrouter_client import OpenRouterClient

ANSWER = json.dumps({"body": "The requested answer.", "reason": "", "missing_facts": []})
SONNET = "anthropic/claude-sonnet-5.5"
K3 = "moonshotai/kimi-k3"


def reserved(person):
    from os import environ
    return budget_snapshot(environ["OWNER_ID"])["reserved_usd"]


def test_the_direct_provider_reserves_the_whole_limit_before_the_call(person):
    held = []
    person.during(lambda: held.append(reserved(person)))
    assert person.ask(source_email_id=person.source)["ok"]
    assert held[0] >= 16384 * 10 / 1_000_000 and reserved(person) == 0  # USD 10 or more per million output tokens.
    call = person.model.calls[0]
    assert (call["thinking"]["type"], call["output_config"]["effort"], call["max_tokens"]) == ("adaptive", "low", 16384)


def openrouter(person, monkeypatch, model, answer):
    bodies, held = [], []

    def respond(request):
        bodies.append(json.loads(request.content))
        held.append(reserved(person))
        return answer(bodies[-1])
    client = LLMClient("openrouter", api_key="fixture", model=model)
    client._client = OpenRouterClient("fixture", http_client=httpx.Client(transport=httpx.MockTransport(respond)))
    monkeypatch.setattr("zylch.llm.routed_model", lambda role: model)
    monkeypatch.setattr("zylch.llm.make_llm_client", lambda *, model: client)
    return bodies, held


def test_openrouter_gets_the_same_effort_and_no_schema_its_model_does_not_publish(person, monkeypatch):
    def answer(body):
        return httpx.Response(200, json={
            "id": "fixture", "model": SONNET, "stop_reason": "end_turn", "provider": "Anthropic",
            "content": [{"type": "thinking", "thinking": "", "signature": "s"},
                        {"type": "text", "text": f"```json\n{ANSWER}\n```"}],
            "usage": {"input_tokens": 10, "output_tokens": 2, "cost": 0.0001}})
    bodies, held = openrouter(person, monkeypatch, SONNET, answer)
    result = person.ask(source_email_id=person.source)
    assert result["ok"] and text_of(the_draft()) == "The requested answer.", result
    assert len(bodies) == 1 and bodies[0]["thinking"] == {"type": "adaptive"}
    assert bodies[0]["output_config"] == {"effort": "low"} and bodies[0]["max_tokens"] >= 16384
    assert held[0] >= 16384 * 10 / 1_000_000 and reserved(person) == 0


@pytest.mark.parametrize("status,cause", [(402, "budget_reached"), (429, "provider_error"), (503, "provider_error")])
def test_openrouter_failures_say_whether_money_is_the_reason(person, monkeypatch, status, cause):
    openrouter(person, monkeypatch, SONNET, lambda body: httpx.Response(status, json={"error": {"message": "no"}}))
    result = person.ask(source_email_id=person.source)
    assert not result["ok"] and result["cause"] == cause and not NativeMailbox.drafts, result


def test_a_connection_that_breaks_is_a_provider_error(person, monkeypatch):
    def answer(body):
        raise httpx.ConnectTimeout("fixture")
    openrouter(person, monkeypatch, SONNET, answer)
    assert person.ask(source_email_id=person.source)["cause"] == "provider_error"


def test_an_adapter_model_keeps_its_own_reasoning(person, monkeypatch):
    from zylch.services.operator_reply_generation import _person_shape
    assert _person_shape(K3) == {}
    assert "format" in _person_shape("claude-sonnet-5-5")["output_config"]
    assert "format" in _person_shape("a-model-the-catalogue-does-not-list")["output_config"]


def test_the_scheduled_and_mcp_request_is_byte_for_byte_the_one_of_64ea534d(monkeypatch):
    from zylch.services import operator_reply_generation
    sent = {}

    class Client:
        async def create_message(self, **request):
            sent.update(request)
            return SimpleNamespace(complete_text_only=False)
    monkeypatch.setattr("zylch.llm.routed_model", lambda role: role)
    monkeypatch.setattr("zylch.llm.make_llm_client", lambda *, model: Client())
    context = {"source": {"id": "1", "thread_id": "<r@x>", "from_email": "a@x", "subject": "S", "body_plain": "B"},
               "instructions": [{"path": "procedures.md", "text": "T"}], "correspondence": {"emails": [{"id": "1"}]}}
    with pytest.raises(Exception, match="incomplete_or_tool_generation_refused"):
        asyncio.run(operator_reply_generation.generate(context, "Answer è."))
    digest = hashlib.sha256(json.dumps(sent, sort_keys=True).encode()).hexdigest()
    assert digest == "92c4e193662250e5f28ee28a33fb749402901180c6bc5846ae54459a6f1ec813"
