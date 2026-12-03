import json
from decimal import Decimal

import pytest

from zylch.llm.roles import impute, resolver

from .resolver_fixture import ROLES, entry, outcome


def airline(slug, value, **fields):
    return {
        "source": "openrouter",
        "model_permaslug": slug,
        "benchmark_type": "tau_bench_verified_airline",
        "accuracy": value,
        **fields,
    }


@pytest.mark.parametrize("value", [None, "0.9", True, -0.1, 1.1, float("nan"), float("inf")])
def test_invalid_or_conflicting_airline_scores_are_ineligible_only_for_that_metric(value):
    rows = [
        airline("vendor/ok", 1),
        airline("vendor/ok", 1),
        airline("vendor/zero", 0),
        airline("vendor/conflict", 0.8),
        airline("vendor/conflict", 0.9),
        airline("vendor/conflict", 0.8),
        airline("vendor/bad", value),
        airline("vendor/other", 0.9, source="artificial-analysis"),
        airline("vendor/wrong-task", 0.95, benchmark_type="gpqa_diamond"),
    ]
    assert impute.airline_accuracy(rows) == {
        "vendor/ok": 1,
        "vendor/zero": 0,
        "vendor/conflict": None,
        "vendor/bad": None,
    }


def test_current_two_roles_rank_only_observed_exact_model_accuracy_and_passing_arms():
    req = resolver.validate_requirements(json.loads((ROLES / "requirements.json").read_bytes()))
    metric = impute.AIRLINE_ACCURACY
    roles = [role for role, rule in req["roles"].items() if rule["index"] == metric]
    assert roles == ["CHAT", "TASK_SOLVE"]
    kept, benchmarks = [], []
    for name in ("best", "runner-up", "failed", "missing"):
        model = f"vendor/{name}"
        row = entry(model)
        slug = row["canonical_slug"]
        kept.append({"entry": row, "id": model, "price": Decimal("1"), "direct_id": None})
        benchmarks.append(
            {
                "source": "artificial-analysis",
                "model_permaslug": slug,
                "intelligence_index": 95,
                "agentic_index": 99,
            }
        )
        if name != "missing":
            accuracy = {"failed": 1, "best": 0.88, "runner-up": 0.81}[name]
            benchmarks.append(airline(slug, accuracy))
        else:
            benchmarks.append(airline(model, 1))
    result = impute.scored(kept, benchmarks, {"intelligence", metric}, req["common"])
    assert result["fits"] == {}
    assert result["pool"][-1]["scores"][metric] is None
    assert all(not arm["imputed"] for arm in result["pool"])
    measured = outcome(
        passed=["vendor/best", "vendor/runner-up", "vendor/missing"], failed=["vendor/failed"]
    )
    for role in roles:
        rank = resolver.rank(req["roles"][role], result["pool"], measured, Decimal("10"))
        assert [arm["id"] for arm in rank] == ["vendor/best", "vendor/runner-up"]
