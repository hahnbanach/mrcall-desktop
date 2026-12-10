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


def exercise_chain_route(journey, ask, route, mode="direct_complete"):
    """Run the paired-proof `mode` on `route` and check the model of every request; returns what was seen."""
    model, table, chain = ROUTES[route]
    journey.chain = table
    try:
        exercise_paired_proof(journey, ask, mode, model)
    finally:
        journey.chain = "profile"
    provider = journey.provider
    assert provider.chain_model == chain
    loop = [m for kind, m, _ in provider.stage_log if kind == "discovery"]
    later = [(kind, m) for kind, m, _ in provider.stage_log if kind != "discovery"]
    # The discovery tool loop runs the profile's CHAT model; every later stage runs the chain model.
    assert loop and set(loop) == {model}
    assert later and {m for _, m in later} == {chain}
    calls = provider.current_review.review_calls
    assert calls and all(
        call["model"] == chain for call in calls if "purpose" in call and "model" in call
    )
    stages = {kind for kind, _ in later}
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
    provider = journey.provider
    loop = {m for kind, m, _ in provider.stage_log if kind == "discovery"}
    later = {(kind, m) for kind, m, _ in provider.stage_log if kind != "discovery"}
    assert loop == {model} and {m for _, m in later} == {chain}
    stages = {kind for kind, _ in later}
    assert CHAIN_STAGES | {"coverage_plan", "original_selection"} <= stages
    return {"route": route, "tool_loop": model, "chain": chain, "stages": sorted(stages)}


@pytest.mark.parametrize("route", ROUTES)
def test_coverage_plan_and_original_selection_run_the_chain_model(
    coverage_case, journey, route
):  # noqa: F811
    exercise_selection_route(coverage_case, journey, journey.ask, route)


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
