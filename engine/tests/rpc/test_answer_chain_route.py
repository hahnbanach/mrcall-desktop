"""The route of the company-answer chain: the model of each stage after the discovery tool loop.

The tool loop runs the profile's CHAT model. Every later stage runs the CHAT pick of the protected table
on the profile's own provider when that pick is Sonnet 5.5, and otherwise the profile's CHAT model
(`model_policy.chain_model`). The scenarios run whole authenticated CHAT turns against the scripted
provider of `test_company_memory_candidate`, with no provider call.
"""

# ruff: noqa: F811 - the journey and coverage fixtures are imported for pytest to inject

import asyncio

import pytest

from tests.rpc.test_chat_source_coverage import coverage_case  # noqa: F401
from tests.rpc.test_company_memory_candidate import CHAIN, MODELS, journey  # noqa: F401
from tests.rpc.test_localized_answer import exercise_paired_proof

K3 = MODELS[1]
HAIKU = "claude-haiku-4-5"
CHAIN_STAGES = {
    "source_access",
    "question_requirements",
    "compact_write",
    "compact_audit",
    "compact_proof",
    "compact_ground",
    "compact_select",
}
# (profile CHAT model, table in force, the chain model the turn must run)
ROUTES = {
    "production": (K3, "published", CHAIN[0]),
    "router_other": (MODELS[0], "published", CHAIN[0]),
    "direct_other": (HAIKU, "published", CHAIN[1]),
    "direct_sonnet": (MODELS[-1], "published", CHAIN[1]),
    "unranked_k3": (K3, "profile", K3),
    "unranked_direct": (HAIKU, "profile", HAIKU),
}
# The paired-proof modes whose turns, together, send every compact stage: each adds the stages named here.
MODES = {
    "direct_complete": set(),
    "indirect_repair": {"compact_repair"},
    "unlinked_several": {"compact_link"},
}


# The endpoint each route's review receipts name, and how it is known.
SERVED = {
    CHAIN[0]: {"endpoint": "Anthropic", "endpoint_source": "reported", "endpoint_pin": "anthropic"},
    CHAIN[1]: {"endpoint": "anthropic", "endpoint_source": "direct"},
    K3: {"endpoint": "DigitalOcean", "endpoint_source": "reported"},
    HAIKU: {"endpoint": "anthropic", "endpoint_source": "direct"},
}


def check_route(provider, model, chain):
    """The model, the endpoint pin and the receipt of every request of the turn; returns its stages."""
    assert provider.chain_model == chain
    loop = [m for kind, m, _ in provider.stage_log if kind == "discovery"]
    later = [(kind, m, body) for kind, m, body in provider.stage_log if kind != "discovery"]
    # The discovery tool loop runs the profile's CHAT model; every later stage runs the chain model.
    assert loop and set(loop) == {model}
    assert later and {m for _, m, _ in later} == {chain}
    if chain.startswith("anthropic/"):
        # Every chain request of an Anthropic model on OpenRouter, formatted or not, is pinned to Anthropic's
        # own endpoint with no fallback; the unformatted ones are named so the test cannot pass without them.
        for kind, _, body in later:
            assert (
                body["provider"]["only"] == ["anthropic"]
                and body["provider"]["allow_fallbacks"] is False
            ), kind
        unformatted = {
            kind for kind, _, body in later if "format" not in (body.get("output_config") or {})
        }
        assert "question_requirements" in unformatted
    else:
        assert all(
            "provider" not in body or body["provider"]["only"] != ["anthropic"]
            for _, _, body in later
        )
    calls = [c for c in provider.current_review.review_calls if "model" in c]
    assert calls and all(c["model"] == chain for c in calls)
    expected = SERVED[chain]
    for call in calls:
        assert {k: call.get(k) for k in ("endpoint", "endpoint_source", "endpoint_pin")} == {
            "endpoint_pin": None,
            **expected,
        }, call["purpose"]
    return {kind for kind, _, _ in later}


def exercise_chain_route(journey, ask, route, mode="direct_complete"):
    """Run the paired-proof `mode` on `route` and check the model of every request; returns what was seen."""
    model, table, chain = ROUTES[route]
    journey.chain = table
    try:
        exercise_paired_proof(journey, ask, mode, model)
    finally:
        journey.chain = "profile"
    stages = check_route(journey.provider, model, chain)
    assert CHAIN_STAGES | MODES[mode] <= stages
    return {
        "route": route,
        "mode": mode,
        "tool_loop": model,
        "chain": chain,
        "stages": sorted(stages),
    }


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("route", ROUTES)
def test_the_tool_loop_runs_the_profile_model_and_every_later_stage_the_chain_model(
    journey, route, mode
):
    exercise_chain_route(journey, journey.ask, route, mode)


def exercise_selection_route(coverage_case, journey, ask, route):
    """A turn that plans its coverage and selects originals before the compact chain, on `route`."""
    model, table, chain = ROUTES[route]
    original = journey.configure
    # The scenario names its own profile model; the route decides it here.
    journey.configure = lambda named, chain=None: original(model, table)
    try:
        asyncio.run(coverage_case("unopened_plan_linked", ask))
    finally:
        journey.configure = original
    stages = check_route(journey.provider, model, chain)
    assert CHAIN_STAGES | {"coverage_plan", "original_selection"} <= stages
    if chain.startswith("anthropic/"):
        # The coverage plan and the original selection are unformatted requests, pinned like the others.
        later = [
            (k, body)
            for k, _, body in journey.provider.stage_log
            if k in ("coverage_plan", "original_selection")
        ]
        assert all(
            "format" not in (body.get("output_config") or {})
            and body["provider"]["only"] == ["anthropic"]
            for _, body in later
        )
    return {"route": route, "tool_loop": model, "chain": chain, "stages": sorted(stages)}


@pytest.mark.parametrize("route", ROUTES)
def test_coverage_plan_and_original_selection_run_the_chain_model(coverage_case, journey, route):
    exercise_selection_route(coverage_case, journey, journey.ask, route)


# The stages a CHAT turn always sends once it opens an original, and the two it sends when they apply.
MANDATORY = (
    "source_access",
    "question_requirements",
    "compact_write",
    "compact_audit",
    "compact_proof",
    "compact_ground",
    "compact_select",
)
REJECTED = (*MANDATORY, "compact_link", "compact_repair")


def exercise_stage_rejection(journey, ask, route, stage):
    """The provider refuses `stage`'s request on `route`: the turn abstains and the receipt keeps it."""
    model, table, chain = ROUTES[route]
    journey.chain = table
    try:
        report = exercise_paired_proof(journey, ask, "rejected_" + stage, model)
    finally:
        journey.chain = "profile"
    assert report["chain_model"] == chain and report["provider_rejection"]["stage"] == stage
    return {"route": route, **report}


@pytest.mark.parametrize("stage", REJECTED)
@pytest.mark.parametrize("route", ["production", "direct_other", "unranked_k3"])
def test_a_provider_rejection_at_a_chain_stage_publishes_no_answer(journey, route, stage):
    exercise_stage_rejection(journey, journey.ask, route, stage)


def test_a_production_like_profile_resolves_the_chain_once_per_turn(journey, monkeypatch):
    from zylch.llm import model_policy

    resolved = []
    chain_model = model_policy.chain_model

    def counted(*args, **kwargs):
        resolved.append(args)
        return chain_model(*args, **kwargs)

    monkeypatch.setattr(model_policy, "chain_model", counted)
    report = exercise_chain_route(journey, journey.ask, "production")
    assert resolved == [(K3, "openrouter")] and report["chain"] == CHAIN[0]


def test_the_chain_model_is_named_in_the_usage_snapshot(journey):
    from zylch.rpc.usage_queries import usage_today

    for route in ("production", "direct_other", "unranked_k3"):
        model, table, chain = ROUTES[route]
        journey.configure(model, table)
        snapshot = asyncio.run(usage_today({}, lambda *args: None))["model_policy"]
        assert snapshot["model"] == model and snapshot["chain_model"] == chain
