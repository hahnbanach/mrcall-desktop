"""One-use publisher checks. No transport or real ledger."""

from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

import r5_qualification_window as window

job = window.job
check = job.decide.Check


@pytest.mark.parametrize(
    "requested",
    [
        check("smoke", "other"),
        check("smoke", window.SMOKES[0]),
        check("measure", "other", "CHAT"),
        check("measure", window.MODELS[0], "CHAT"),
        check("measure", window.MODELS[0], "MNEMONIC"),
    ],
)
def test_unexpected_fallback_never_reserves_or_dispatches(requested):
    now = datetime.now(timezone.utc)
    edges = SimpleNamespace(
        now=lambda: now,
        set_measurement_deadline=None,
        push=Mock(),
        measure_bounded=Mock(),
        smoke=Mock(),
    )
    run = window.ReviewedWindow(edges, job.rm.ROLES, window.CAP, False, 90)
    run.ctx = {}
    run.spend = job.records.Spend({"months": {}}, now, window.CAP, edges)
    for kind, models in (("smoke", window.SMOKES), ("measure", window.MODELS)):
        for model in models:
            run.s["calls"].append({"kind": kind, "model": model})
    run.spend.consumed = Decimal("1.36")
    with (
        patch.object(
            job.decide, "decide", return_value=dict(fatal=False, needs=[(requested, "fallback")])
        ),
        patch.object(run, "_cached_smoke", return_value=None),
    ):
        with pytest.raises(job.Failed, match="Outside"):
            run._verify()
    assert run.spend.consumed == Decimal("1.36") and not run.spend.inflight and not run.spend.opened
    edges.push.assert_not_called()
    edges.smoke.assert_not_called()
    edges.measure_bounded.assert_not_called()


@pytest.mark.parametrize("model", window.MODELS)
@pytest.mark.parametrize("delta", [Decimal("0.00000001"), Decimal("-0.00000001"), Decimal("0.01")])
def test_unrounded_projection_drift_precedes_admission(model, delta):
    now = datetime.now(timezone.utc)
    edges = SimpleNamespace(now=lambda: now, set_measurement_deadline=None, measure_bounded=Mock())
    run = window.ReviewedWindow(edges, job.rm.ROLES, window.CAP, False, 90)
    run.s["calls"] = [
        {"kind": "measure", "model": m} for m in window.MODELS[: window.MODELS.index(model)]
    ]
    run.spend = Mock()
    run.state["projected"][("CHAT", model)] = window.PROJECTIONS[model] + delta
    with pytest.raises(job.Failed, match="Projection changed"):
        run._blocked(check("measure", model, "CHAT"))
    run.spend.admit.assert_not_called()
