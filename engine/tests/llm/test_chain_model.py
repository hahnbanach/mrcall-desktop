"""The model of the company-answer chain after the discovery tool loop (`model_policy.chain_model`).

The chain runs the CHAT pick of the table in force on the profile's own provider when that pick is
Sonnet 5.5, and otherwise the profile's CHAT model. The protected table is the build copy
(`roles/table.json`); the fixture table the root conftest puts in force picks Opus 5.5 for CHAT under
`balanced`, which shows a table that picks another model. No case reaches a network.
"""

from __future__ import annotations

import copy

import pytest

from zylch.llm import model_policy
from zylch.llm.budget_pricing import BudgetError
from zylch.llm.model_policy import CHAIN_MODEL, chain_model
from zylch.llm.roles import served, table

from . import model_table_fixture as fixture

K3 = "moonshotai/kimi-k3"
SONNET = ("anthropic/claude-sonnet-5.5", "claude-sonnet-5-5")
URL = "https://billing.example.test"


def profile(provider, preset="custom", **extra):
    values = {"LLM_PROVIDER": provider, "LLM_MODEL_PRESET": preset, **extra}
    if provider == "mrcall":
        values["MRCALL_PROXY_URL"] = URL
    return values


@pytest.fixture
def published():
    """The protected table of the build in force."""
    document = copy.deepcopy(table._build())
    table.set_table(document)
    return document


def test_the_protected_table_picks_sonnet_for_chat_on_both_presets(published):
    assert CHAIN_MODEL == SONNET[0]
    for preset in table.PRESETS:
        rankings = published["presets"][preset]["roles"]["CHAT"]
        assert rankings["ranking"][0]["id"] == SONNET[0]
        assert rankings["anthropic_ranking"][0]["direct_id"] == SONNET[1]


def test_a_production_like_profile_keeps_k3_for_the_loop_and_runs_the_chain_on_sonnet(published):
    values = profile("openrouter", OPENROUTER_MODEL=K3)
    assert model_policy.resolve_model(values=values) == K3
    assert chain_model(K3, values=values) == SONNET[0]
    assert chain_model(K3, "openrouter", values=values) == SONNET[0]


@pytest.mark.parametrize("chat", ["claude-haiku-4-5", "claude-opus-5", "claude-sonnet-4-5"])
@pytest.mark.parametrize("preset", ["custom", "economy", "balanced"])
def test_a_direct_anthropic_profile_on_another_chat_model_runs_the_chain_on_sonnet(
    published, chat, preset
):
    values = profile("anthropic", preset, ANTHROPIC_MODEL=chat, MODEL_CHAT=chat)
    assert model_policy.resolve_model(values=values) == chat
    assert chain_model(chat, values=values) == SONNET[1]


def test_a_table_that_does_not_pick_sonnet_keeps_the_chat_model(published):
    # The fixture table picks Opus 5.5 for CHAT under balanced, Sonnet 5.5 ranked second.
    fixture.install()
    assert table.ranking("balanced", "CHAT")[1]["id"] == SONNET[0]
    for provider, chat in (("openrouter", K3), ("anthropic", "claude-haiku-4-5")):
        assert chain_model(chat, values=profile(provider, "balanced")) == chat
        assert chain_model(chat, values=profile(provider, "economy")) == SONNET["/" not in chat]


def test_a_table_without_sonnet_for_chat_keeps_the_chat_model(published):
    for preset in published["presets"].values():
        for column in table.COLUMNS:
            preset["roles"]["CHAT"][column] = [
                e for e in preset["roles"]["CHAT"][column] if e["id"] != SONNET[0]
            ]
    table.set_table(published)
    assert chain_model(K3, values=profile("openrouter", "balanced")) == K3
    assert chain_model(K3, values=profile("openrouter")) == K3
    assert chain_model("claude-haiku-4-5", values=profile("anthropic")) == "claude-haiku-4-5"


def test_no_table_or_an_unsupported_preset_keeps_the_chat_model(published, monkeypatch):
    assert chain_model(K3, values=profile("openrouter", "premium")) == K3
    monkeypatch.setattr(table, "document", lambda: None)
    assert chain_model(K3, values=profile("openrouter")) == K3
    assert chain_model("claude-haiku-4-5", values=profile("anthropic")) == "claude-haiku-4-5"


def listing(*models):
    return fixture.capabilities([fixture.served_entry(m, p) for m, p in models])


class Reader:
    def __init__(self, answer):
        self.answer = answer

    def capabilities(self):
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


@pytest.mark.parametrize(
    "answer,expected",
    [
        (listing((SONNET[1], "anthropic"), (K3, "openrouter")), SONNET[1]),
        (listing((SONNET[0], "openrouter")), SONNET[0]),
        # The server serves another model the table ranks: that is the credits pick, not Sonnet.
        (listing((K3, "openrouter")), "claude-opus-5"),
        (listing(), "claude-opus-5"),
        (
            BudgetError("MrCall billing HTTP 503. Request unconfirmed; check reservations."),
            "claude-opus-5",
        ),
    ],
)
def test_on_credits_the_pick_must_be_a_model_the_billing_server_serves(
    published, monkeypatch, answer, expected
):
    served._cache.clear()
    monkeypatch.setattr(served, "_reader", lambda url: Reader(answer))
    values = profile("mrcall", "balanced", MRCALL_CREDITS_MODEL="claude-opus-5")
    assert chain_model("claude-opus-5", values=values) == expected


def test_on_credits_with_no_network_only_the_cached_answer_counts(published, monkeypatch):
    served._cache.clear()
    monkeypatch.setattr(served, "_reader", lambda url: pytest.fail("no read without network"))
    values = profile("mrcall", "balanced")
    assert chain_model("claude-opus-5", values=values, online=False) == "claude-opus-5"
    monkeypatch.setattr(served, "_reader", lambda url: Reader(listing((SONNET[1], "anthropic"))))
    served.served(URL)
    monkeypatch.setattr(served, "_reader", lambda url: pytest.fail("no read without network"))
    assert chain_model("claude-opus-5", values=values, online=False) == SONNET[1]


def test_the_policy_snapshot_names_the_chain_model(published, monkeypatch):
    values = profile("openrouter", OPENROUTER_MODEL=K3, OPENROUTER_API_KEY="synthetic")
    monkeypatch.setattr(model_policy, "profile_values", lambda: values)
    snapshot = model_policy.policy_snapshot()
    assert snapshot["model"] == K3 and snapshot["chain_model"] == SONNET[0]
    direct = profile("anthropic", ANTHROPIC_MODEL="claude-haiku-4-5", ANTHROPIC_API_KEY="synthetic")
    monkeypatch.setattr(model_policy, "profile_values", lambda: direct)
    snapshot = model_policy.policy_snapshot()
    assert snapshot["model"] == "claude-haiku-4-5" and snapshot["chain_model"] == SONNET[1]


def test_the_chain_model_changes_no_policy_fingerprint(published):
    values = profile("openrouter", OPENROUTER_MODEL=K3)
    before = model_policy.policy_fingerprint(values)
    assert chain_model(K3, values=values) == SONNET[0]
    assert model_policy.policy_fingerprint(values) == before
