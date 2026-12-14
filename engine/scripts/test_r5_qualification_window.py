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


def test_exact_smoke_selection_carried_from_fresh_preview():
    edges = SimpleNamespace(now=lambda: datetime.now(timezone.utc), set_measurement_deadline=None)

    def create(smokes):
        return window.ReviewedWindow(
            edges, job.rm.ROLES, window.CAP, False, 90, required_smokes=smokes
        )

    with pytest.raises(job.Failed, match="Unreviewed"):
        create(("other",))
    with pytest.raises(job.Failed, match="Unreviewed"):
        create(window.SMOKES * 2)
    smoke = check("smoke", window.SMOKES[0])
    with patch.object(job.Run, "_blocked", return_value=None) as admit:
        with pytest.raises(job.Failed, match="Outside"):
            create(())._blocked(smoke)
        admit.assert_not_called()
        assert create(window.SMOKES)._blocked(smoke) is None
        admit.assert_called_once_with(smoke)
    with pytest.raises(job.Failed, match="Incomplete"):
        create(window.SMOKES)._files({}, {}, {})


@pytest.mark.parametrize("damage", ["bars", "critical", "wrong_hash", "passes", "missing", "none"])
def test_only_fully_qualified_staged_reference_allows_sonnet(damage):
    now = datetime.now(timezone.utc)
    edges = SimpleNamespace(now=lambda: now, set_measurement_deadline=None, measure_bounded=Mock())
    run = window.ReviewedWindow(edges, job.rm.ROLES, window.CAP, False, 90)
    k3, sonnet = window.MODELS
    run.s["calls"] = [{"kind": "measure", "model": k3}]
    run.state["projected"][("CHAT", sonnet)] = window.PROJECTIONS[sonnet]
    pair = window.EXPECTED_HASHES["CHAT"]
    stage = job.measured_of.staged({}, "CHAT", pair, create=True)
    ref = dict(
        n=11,
        passes=11,
        score=1,
        complete=True,
        critical=damage == "critical",
        bars_ok=damage != "bars",
    )
    item = job.measured_of.judge(ref, ref)
    item.update(case_set_sha256=pair[0], prompt_sha256=pair[1])
    if damage == "wrong_hash":
        item["prompt_sha256"] = "0" * 64
    if damage == "passes":
        item["passes"] = 10
    if damage != "missing":
        stage["results"][k3] = item
    run.ctx = {"measured": {"remeasure": {"CHAT": stage}}}
    ask = check("measure", sonnet, "CHAT")
    with patch.object(job.Run, "_blocked", return_value=None) as admit:
        if damage == "none":
            assert run._blocked(ask) is None
            admit.assert_called_once_with(ask)
        else:
            with pytest.raises(job.Failed, match="staged reference"):
                run._blocked(ask)
            admit.assert_not_called()
