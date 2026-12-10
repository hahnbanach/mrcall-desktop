"""The pieces under the answer chain's per-stage reasoning control (`assistant/stage_reasoning.py`).

The one request shape keeps a formatted request's explicit adaptive reasoning at a published effort; a reply
reports what it spent reasoning; and a transport waits long enough for a reply to fill its cap.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from zylch.assistant import stage_reasoning
from zylch.llm.request_shape import shape
from zylch.llm.response import LLMResponse
from zylch.llm.sdk_request import reply_timeout

FORMAT = {"type": "json_schema", "schema": {"type": "object", "properties": {}, "additionalProperties": False}}
# Claude Sonnet 5.5 as the catalogue publishes it: reasoning mandatory, efforts low to max.
SONNET_5_5 = {"reasoning": {"mandatory": True, "efforts": ["max", "xhigh", "high", "medium", "low"]},
              "structured_outputs": True}


def request(**fields):
    return {"model": "claude-sonnet-5-5", "max_tokens": 16384,
            "messages": [{"role": "user", "content": "x"}], **fields}


def test_a_formatted_request_keeps_its_explicit_adaptive_reasoning_at_a_published_effort():
    out = shape(request(thinking={"type": "adaptive"}, output_config={"effort": "high", "format": FORMAT}),
                SONNET_5_5)
    # Sent as stated, with no headroom: the caller sized the cap for reasoning plus reply.
    assert out["thinking"] == {"type": "adaptive"}
    assert out["output_config"] == {"effort": "high", "format": FORMAT} and out["max_tokens"] == 16384


@pytest.mark.parametrize("thinking,effort", [
    (None, "high"), ({"type": "disabled"}, "high"), ({"type": "enabled", "budget_tokens": 10}, "high"),
    ({"type": "adaptive"}, None), ({"type": "adaptive"}, "minimal"), ({"type": "adaptive"}, "none"),
])
def test_a_formatted_request_without_an_explicit_published_effort_carries_no_reasoning(thinking, effort):
    config = {"format": FORMAT, **({"effort": effort} if effort else {})}
    fields = {"output_config": config, **({"thinking": thinking} if thinking else {})}
    out = shape(request(**fields), SONNET_5_5)
    assert "thinking" not in out and out["output_config"] == {"format": FORMAT} and out["max_tokens"] == 16384


def test_an_effort_the_model_does_not_publish_is_not_sent():
    haiku = {"reasoning": {"mandatory": False, "efforts": [], "default_enabled": None}}
    out = shape(request(thinking={"type": "adaptive"}, output_config={"effort": "high", "format": FORMAT}), haiku)
    assert "thinking" not in out and out["output_config"] == {"format": FORMAT}


def test_an_unformatted_request_is_still_shaped_from_the_metadata():
    # The caller's effort is replaced by the lowest published one, with reasoning headroom, as before.
    out = shape(request(thinking={"type": "adaptive"}, output_config={"effort": "high"}, max_tokens=2048),
                SONNET_5_5)
    assert out["thinking"] == {"type": "adaptive"} and out["output_config"] == {"effort": "low"}
    assert out["max_tokens"] == 2048 + 1024


@pytest.mark.parametrize("model,transport,applies", [
    ("claude-sonnet-5-5", "direct", True),
    ("anthropic/claude-sonnet-5.5", "openrouter", True),
    ("claude-sonnet-5-5", "proxy", True),
    ("moonshotai/kimi-k3", "openrouter", False),  # its adapter decides its whole request
    ("claude-haiku-4-5", "direct", False),  # publishes no effort
    ("anthropic/claude-sonnet-5", "openrouter", False),  # optional reasoning, turned off for a formatted request
    ("claude-opus-5", "direct", True),  # on by default where the transport leaves it on
    (None, "direct", False),
])
def test_the_control_applies_where_a_formatted_stage_reasons_unasked(model, transport, applies):
    assert stage_reasoning.applies(model, transport) is applies


def test_each_stage_names_its_effort_and_cap_and_a_larger_cap_at_a_lower_effort_on_its_repeat():
    for stage, (first, again) in stage_reasoning.CAPS.items():
        tokens, fields = stage_reasoning.controls(stage, FORMAT, cap=1408)
        assert tokens == (first if first is not None else 1408)
        assert fields == {"thinking": {"type": "adaptive"}, "output_config": {"effort": "high", "format": FORMAT}}
        tokens, fields = stage_reasoning.controls(stage, FORMAT, cap=1408, repeat=True)
        assert tokens == again and tokens > (first or 1408)
        assert fields["output_config"] == {"effort": "low", "format": FORMAT}
    assert stage_reasoning.REPEATED == set(stage_reasoning.CAPS)


def anthropic_reply(usage, content):
    return SimpleNamespace(stop_reason="max_tokens", content=content, usage=usage, model="claude-sonnet-5-5")


def test_a_reply_reports_its_reasoning_tokens_and_blocks():
    thinking = SimpleNamespace(type="thinking", thinking="", signature="s")
    # Through OpenRouter the usage is a dict; Anthropic reports output_tokens_details.thinking_tokens.
    reply = LLMResponse(anthropic_reply({"input_tokens": 9, "output_tokens": 8192,
                                         "output_tokens_details": {"thinking_tokens": 8192}}, [thinking]))
    assert reply.reported_reasoning_tokens == 8192
    assert reply.reasoning_receipt == {"content_blocks": ["thinking"], "reasoning_blocks": 1, "thinking_chars": 0,
                                       "reasoning_tokens": 8192}
    # The SDK's usage object, and a reply that names no reasoning tokens.
    usage = SimpleNamespace(model_dump=lambda: {"input_tokens": 9, "output_tokens": 30})
    text = SimpleNamespace(type="text", text="{}")
    summary = SimpleNamespace(type="thinking", thinking="abc", signature="s")
    reply = LLMResponse(anthropic_reply(usage, [summary, text]))
    assert reply.reported_reasoning_tokens is None
    assert reply.reasoning_receipt == {"content_blocks": ["thinking", "text"], "reasoning_blocks": 1,
                                       "thinking_chars": 3}
    # The K3 adapter's chat-completions usage keeps its own field.
    k3 = LLMResponse(anthropic_reply({"completion_tokens": 9, "completion_tokens_details": {"reasoning_tokens": 7},
                                      "output_tokens_details": {"thinking_tokens": 7}}, []))
    assert k3.reported_reasoning_tokens == 7
    # The adapter's own zero, when the provider reported no reasoning, is not a report.
    silent = LLMResponse(anthropic_reply({"completion_tokens": 9, "output_tokens_details": {"thinking_tokens": 0}}, []))
    assert silent.reported_reasoning_tokens is None and "reasoning_tokens" not in silent.reasoning_receipt


def test_a_transport_waits_long_enough_for_a_reply_to_fill_its_cap():
    assert reply_timeout({"max_tokens": 4096}, 120, "direct") == 120
    assert reply_timeout({"max_tokens": 5120}, 120, "direct") == 120
    assert reply_timeout({}, 180, "openrouter") == 180
    # Below the slowest measured Sonnet 5.5 replies (125 tokens per second direct, 89 through OpenRouter), plus
    # a minute for the input.
    assert reply_timeout({"max_tokens": 16384}, 120, "direct") == pytest.approx(60 + 16384 / 100)
    assert reply_timeout({"max_tokens": 24576}, 180, "openrouter") == pytest.approx(60 + 24576 / 80)
    assert reply_timeout({"max_tokens": 24576}, 180, "proxy") == pytest.approx(60 + 24576 / 80)
    assert reply_timeout({"max_tokens": 8192}, 180, "openrouter") == 180


def test_the_direct_sdk_waits_longer_only_for_a_request_whose_cap_needs_it(monkeypatch):
    from zylch.llm import client as client_module
    from zylch.llm.client import LLMClient

    sent = []

    class Messages:
        def __init__(self, timeout):
            self.timeout = timeout

        def create(self, **kwargs):
            sent.append((self.timeout, kwargs["max_tokens"]))
            raise RuntimeError("stop after dispatch")

    class SDK:
        messages = Messages(None)

        def with_options(self, timeout):
            return SimpleNamespace(messages=Messages(timeout))

    llm = LLMClient.__new__(LLMClient)
    llm.transport, llm.model, llm._client = "direct", "claude-sonnet-5-5", SDK()
    monkeypatch.setattr(llm, "_prepare_message", lambda *a, **k: ({"model": "claude-sonnet-5-5",
                        "max_tokens": k.get("max_tokens", a[4] if len(a) > 4 else 4096),
                        "messages": [{"role": "user", "content": "x"}]}, None, None))
    monkeypatch.setattr("zylch.llm.budget.reserve", lambda *a, **k: SimpleNamespace(transport="direct"))
    monkeypatch.setattr("zylch.services.preparation.record_dispatch", lambda: None)
    monkeypatch.setattr("zylch.qonto.history.check_before_disclosure", lambda: None)
    monkeypatch.setattr("zylch.qonto.publication_guard.check_before_disclosure", lambda: None)
    for tokens in (4096, 16384):
        with pytest.raises(RuntimeError):
            llm.create_message_sync(messages=[{"role": "user", "content": "x"}], max_tokens=tokens)
    assert sent == [(None, 4096), (pytest.approx(60 + 16384 / 100), 16384)]
    assert client_module.DIRECT_TIMEOUT == 120.0


def test_openrouter_waits_long_enough_for_a_reply_to_fill_its_cap(monkeypatch):
    import httpx

    from zylch.llm import openrouter_client
    from zylch.llm.openrouter_client import OpenRouterClient

    waits = []

    class Client:
        def __init__(self, timeout, follow_redirects):
            waits.append(timeout)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def post(self, *a, **k):
            return httpx.Response(500, json={})

    monkeypatch.setattr(openrouter_client.httpx, "Client", Client)
    monkeypatch.setattr(openrouter_client, "request_bound", lambda request: 1)
    monkeypatch.setattr(openrouter_client, "messages_request", lambda request: dict(request))
    for tokens in (8192, 24576):
        with pytest.raises(openrouter_client.OpenRouterHTTPError):
            OpenRouterClient("fake-test-key").create(model="anthropic/claude-sonnet-5.5", max_tokens=tokens,
                                                     messages=[{"role": "user", "content": "x"}])
    assert waits == [180, pytest.approx(60 + 24576 / 80)]
