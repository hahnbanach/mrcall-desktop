"""The OpenRouter route of a company-answer chain request: its endpoint pin and its reasoning field.

A chain request sends source content, so an Anthropic model is pinned to Anthropic's own endpoint with no
fallback (`openrouter_pricing.pinned`, `chain_endpoint`). A formatted request carries no reasoning field
from the shape: `messages_request` turns reasoning off for it, except on a model whose reasoning the
snapshot publishes as mandatory, which refuses `thinking: disabled`.
"""

import asyncio
from types import SimpleNamespace

import pytest

from zylch.assistant.core import ZylchAIAgent
from zylch.llm import openrouter_pricing as pricing
from zylch.llm.k3_reasoning import ENDPOINT, MODEL as K3
from zylch.llm.k3_reasoning import provider_policy as k3_policy
from zylch.llm.openrouter_client import messages_request, reasoning_mandatory
from zylch.llm.response import LLMResponse
from zylch.llm.roles.catalogue import endpoint_tags

MANDATORY = "anthropic/claude-sonnet-5.5"
OPTIONAL = "anthropic/claude-sonnet-5"
FORMAT = {
    "type": "json_schema",
    "schema": {
        "type": "object",
        "properties": {"done": {"type": "boolean"}},
        "required": ["done"],
        "additionalProperties": False,
    },
}


def request(model, **extra):
    return {
        "model": model,
        "messages": [{"role": "user", "content": "{}"}],
        "max_tokens": 64,
        "service_tier": "standard_only",
        **extra,
    }


def test_the_snapshot_says_which_model_must_reason():
    assert reasoning_mandatory(MANDATORY) and not reasoning_mandatory(OPTIONAL)
    assert not reasoning_mandatory("unknown/model") and not reasoning_mandatory(None)


def test_a_formatted_request_disables_reasoning_only_where_it_is_optional():
    formatted = {"output_config": {"format": FORMAT}}
    assert messages_request(request(OPTIONAL, **formatted))["thinking"] == {"type": "disabled"}
    assert "thinking" not in messages_request(request(MANDATORY, **formatted))
    assert "thinking" not in messages_request(request(MANDATORY))
    assert "thinking" not in messages_request(request(OPTIONAL))
    kept = messages_request(request(MANDATORY, thinking={"type": "adaptive"}, **formatted))
    assert kept["thinking"] == {"type": "adaptive"}


@pytest.mark.parametrize("model", [MANDATORY, OPTIONAL])
@pytest.mark.parametrize("formatted", [True, False])
def test_a_pinned_request_names_one_endpoint_and_never_falls_back(model, formatted):
    admitted = endpoint_tags(model)
    assert len(admitted) > 1 and "anthropic" in admitted
    extra = {"output_config": {"format": FORMAT}} if formatted else {}
    free = pricing.provider_policy(model)
    assert free["only"] == admitted and free["allow_fallbacks"] is True
    with pricing.pinned(pricing.chain_endpoint(model)):
        policy = pricing.provider_policy(model)
        body = messages_request(request(model, **extra))
        bound = pricing.request_bound(request(model, **extra))
    assert policy["only"] == ["anthropic"] and policy["allow_fallbacks"] is False
    # Only the endpoint set and the fallback change: price caps, parameters and quantizations stay.
    rest = ("only", "allow_fallbacks")
    assert {k: v for k, v in policy.items() if k not in rest} == {
        k: v for k, v in free.items() if k not in rest
    }
    # The bound is computed for the pinned body, whose provider object names one endpoint.
    assert body["provider"] == policy and 0 < bound <= pricing.request_bound(
        request(model, **extra)
    )
    assert pricing.provider_policy(model) == free


def test_only_an_anthropic_model_is_pinned_and_k3_keeps_its_own_endpoint():
    assert pricing.chain_endpoint(MANDATORY) == pricing.chain_endpoint(OPTIONAL) == "anthropic"
    assert pricing.chain_endpoint(K3) is None and pricing.chain_endpoint(None) is None
    assert pricing.chain_endpoint("claude-sonnet-5-5") is None
    with pricing.pinned(pricing.chain_endpoint(K3)):
        assert k3_policy()["only"] == [ENDPOINT]
        assert pricing.provider_policy(OPTIONAL)["only"] == endpoint_tags(OPTIONAL)


def test_the_pin_follows_a_request_into_its_worker_thread_and_stays_out_of_its_neighbour():
    async def run():
        async def pinned_request():
            with pricing.pinned("anthropic"):
                await asyncio.sleep(0.01)
                return await asyncio.to_thread(pricing.provider_policy, MANDATORY)

        async def free_request():
            await asyncio.sleep(0.005)
            return await asyncio.to_thread(pricing.provider_policy, MANDATORY)

        return await asyncio.gather(pinned_request(), free_request())

    pinned, free = asyncio.run(run())
    assert pinned["only"] == ["anthropic"] and free["only"] == endpoint_tags(MANDATORY)


def served(transport, model, pin, reported=None):
    agent = SimpleNamespace(client=SimpleNamespace(transport=transport))
    response = SimpleNamespace(served_by=reported)
    return ZylchAIAgent._served_endpoint(agent, model, pin, response)


def test_the_receipt_names_the_endpoint_that_served_a_review_request():
    assert served("openrouter", MANDATORY, "anthropic", "Anthropic") == {
        "endpoint": "Anthropic",
        "endpoint_source": "reported",
    }
    # A pinned request that reports no endpoint could only reach its pin.
    assert served("openrouter", MANDATORY, "anthropic") == {
        "endpoint": "anthropic",
        "endpoint_source": "pinned",
    }
    assert served("openrouter", K3, None) == {"endpoint": ENDPOINT, "endpoint_source": "pinned"}
    assert served("direct", "claude-sonnet-5-5", None) == {
        "endpoint": "anthropic",
        "endpoint_source": "direct",
    }
    assert served("openrouter", "other/model", None) == {}
    assert served("proxy", "claude-sonnet-5-5", None) == {}


def test_an_openrouter_reply_reports_its_endpoint_through_the_response():
    raw = SimpleNamespace(content=[], stop_reason="end_turn", usage={}, provider="Anthropic")
    assert LLMResponse(raw).served_by == "Anthropic"
    assert (
        LLMResponse(SimpleNamespace(content=[], stop_reason="end_turn", usage={})).served_by is None
    )
