"""Runs: each arm judged against the reference of its own run; shaped requests checked (S4b7).

- two runs of one role, the reference 22/22 in one and 20/22 in the other:
  an arm scoring 21/22 fails against the first and passes against the
  second, and each result names the run that judged it (``judged_by``);
- the reference, measured in both runs, is judged in each; its result keeps
  both (``runs``), and the role's ``reference`` lists both yardsticks;
- a reference case that misses a bar and the label is credited to the
  yardstick, never counted against it; the reference itself still fails;
- an arm of a run without a complete reference cannot be judged: it goes
  under ``incomplete``;
- ``check_measured`` refuses a result judged by another run's yardstick and a
  reference entry that is not the reference's own results;
- ``measurement_shape``: the headroom fix (code) makes every MiMo v2.6 request at the
  2026-10-04 run's commit and snapshot stale, Sonnet's not, and a request
  shaped on today's commit stale for nobody; the 2026-10-02 snapshot alone
  makes deepseek's CHAT tools stale; a corpus row is checked on the
  decision call's probe; a row with no run commit is refused.
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import derive_thresholds as derive  # noqa: E402
import measurement_shape as shape  # noqa: E402
from tests.measurement.test_derive_thresholds import (  # noqa: E402,F401
    K3,
    ROLE,
    rows,
    synthetic_role,
)

MIMO, SONNET = "xiaomi/mimo-v2.6-pro", "anthropic/claude-sonnet-5.5"
RUN_COMMIT, RUN_SNAPSHOT = (
    "8b18ea69",
    "81998270380cb1927ada4bddf4d8869802edb73a9b042fb8560e2db95c610e05",
)


def in_run(run, rows_):
    return [{**row, "run": run} for row in rows_]


def two_runs():
    """Run A: K3 22/22 (p 1, se 0). Run B: K3 20/22 (p 0.909, se 0.061). One arm 21/22 in each."""
    every = in_run("A", rows(K3, 43.6, 22) + rows("opus", 57.6, 21))
    every += in_run("B", rows(K3, 43.6, 20) + rows("sonnet", 56.0, 21))
    document, unmeasured = derive.derive(every, roles={ROLE: {"rule": "satisfice", "index": "x"}})
    assert unmeasured == {}
    return document, document["roles"][ROLE]


@pytest.mark.usefixtures("synthetic_role")
def test_each_arm_is_judged_against_the_reference_of_its_own_run():
    _doc, role = two_runs()
    opus, sonnet = role["results"]["opus"], role["results"]["sonnet"]
    assert (opus["judged_by"], sonnet["judged_by"]) == ("A", "B")
    assert not opus["pass"] and "below the reference less its standard error" in opus["reasons"]
    assert sonnet["pass"]


@pytest.mark.usefixtures("synthetic_role")
def test_the_reference_is_judged_in_every_run_and_lists_each_yardstick():
    _doc, role = two_runs()
    k3 = role["results"][K3]
    assert k3["judged_by"] == ["A", "B"] and set(k3["runs"]) == {"A", "B"}
    assert (k3["n"], k3["passes"], k3["pass"]) == (44, 42, True)
    yardsticks = role["reference"]["runs"]
    assert yardsticks["A"] == {"n": 22, "passes": 22, "score": 1.0, "se": 0.0}
    assert yardsticks["B"]["score"] == pytest.approx(0.909091) and "score" not in role["reference"]


@pytest.mark.usefixtures("synthetic_role")
def test_a_reference_missing_a_bar_never_lowers_its_runs_yardstick():
    """K3 answers two cases with no tool (bar and label missed), as in rerun 7's REANALYZE."""
    k3 = rows(K3, 43.6, 22)
    for row in k3[-2:]:
        row["scoring"] = {"label_match": False, "bars_ok": False, "critical": False}
    # A bar missed on a label it matched (TASK_SOLVE's language bar) is no miss to credit.
    k3[0]["scoring"] = {"label_match": True, "bars_ok": False, "critical": False}
    every = in_run("R", k3 + rows("entrant", 24.6, 20))
    document, _ = derive.derive(every, roles={ROLE: {"rule": "satisfice", "index": "x"}})
    role = document["roles"][ROLE]
    # Counted as misses, K3's 20/22 would let the entrant's 20/22 pass (p - se = 0.848).
    yardstick = role["reference"]["runs"]["R"]
    assert (yardstick["passes"], yardstick["score"], yardstick["se"]) == (22, 1.0, 0.0)
    assert yardstick["bar_misses_credited"] == [row["case_id"] for row in k3[-2:]]
    entrant = role["results"]["entrant"]
    assert (
        not entrant["pass"] and "below the reference less its standard error" in entrant["reasons"]
    )
    assert not role["results"][K3]["pass"] and role["results"][K3]["passes"] == 20
    assert derive.check_measured(document) == []


@pytest.mark.usefixtures("synthetic_role")
def test_an_entrant_recorded_without_a_score_takes_it_from_the_arms_and_joins_the_ladder():
    """S4b9: rerun 8's arms file scored no entrant; Opus (57.6) failing TRAIN must count."""
    every = in_run("R", rows(K3, 43.6, 22) + rows("cheap", 24.4, 22))
    every += in_run("R", rows("opus", None, 22, bars_ok=False))
    rules = {ROLE: {"rule": "satisfice", "index": "x"}}
    unscored, _ = derive.derive(every, roles=rules)
    assert unscored["roles"][ROLE]["threshold"] == 24.4  # the failing arm outside the ladder
    filled = derive.fill_scores(every, {("opus", "x"): 57.6, ("cheap", "x"): 99.0}, rules)
    assert {r["arm_score"] for r in filled if r["arm"] == "cheap"} == {24.4}  # never replaced
    document, _ = derive.derive(filled, roles=rules)
    role = document["roles"][ROLE]
    assert role["results"]["opus"]["index_score"] == 57.6 and not role["results"]["opus"]["pass"]
    assert role["threshold"] is None and role["measured_only"] is True


@pytest.mark.usefixtures("synthetic_role")
def test_an_arm_of_a_run_without_its_reference_is_not_judged():
    every = in_run("A", rows(K3, 43.6, 22)) + in_run("C", rows("lonely", 30.0, 22))
    document, _ = derive.derive(every, roles={ROLE: {"rule": "satisfice", "index": "x"}})
    role = document["roles"][ROLE]
    assert "lonely" not in role["results"]
    assert "no complete reference result" in role["incomplete"]["lonely"]


@pytest.mark.usefixtures("synthetic_role")
def test_check_measured_refuses_another_runs_yardstick_and_a_borrowed_reference():
    document, _role = two_runs()
    assert derive.check_measured(document) == []
    moved = copy.deepcopy(document)
    moved["roles"][ROLE]["results"]["opus"]["judged_by"] = "B"
    assert any("opus" in p for p in derive.check_measured(moved))
    borrowed = copy.deepcopy(document)
    borrowed["roles"][ROLE]["reference"]["runs"]["A"]["score"] = 0.5
    assert any("yardsticks" in p for p in derive.check_measured(borrowed))


def narration_row(arm):
    """A NARRATION row of the 2026-10-04 run (8b18ea69, snapshot 81998270)."""
    row = {"role": "NARRATION", "arm": arm, "case_id": "narration-01", "status": "scored"}
    return {**row, "run": "r", "run_commit": RUN_COMMIT, "snapshot_version": RUN_SNAPSHOT}


def test_the_headroom_fix_makes_mimos_old_requests_stale_and_no_one_elses():
    rows_ = [narration_row(MIMO), narration_row(SONNET)]
    record = {}
    out = shape.mark_stale(rows_, record)
    assert [r["status"] for r in out] == ["stale_request", "scored"]
    assert record == {"NARRATION": {f"r|{MIMO}": ["narration-01"]}}
    assert shape.stale_cases("NARRATION", MIMO, "1221b0a4", shape.snapshot(None)["version"]) == ()


def test_a_snapshot_change_alone_makes_a_request_stale(monkeypatch):
    """The same run's CHAT tools change when DeepSeek loses strict tool support."""
    deepseek = "deepseek/deepseek-v4-flash"
    later_snapshot = "ceba39dabf9c394c561a10eb96faf57402fa3e81d34588766dac98eb1498cabc"

    def historical_requests(role):
        path = f"tests/fixtures/measurement/{role}/requests.json"
        return json.loads(shape._source(RUN_COMMIT, path))

    monkeypatch.setattr(shape.common, "load_requests", historical_requests)
    native_shaper = shape.shaper
    request = shape.requests_for("CHAT", deepseek)["chat-01"]
    earlier = native_shaper(RUN_COMMIT, RUN_SNAPSHOT).shaped(copy.deepcopy(request))
    later = native_shaper(RUN_COMMIT, later_snapshot).shaped(copy.deepcopy(request))
    call_tool = next(tool for tool in earlier["tools"] if tool["name"] == "initiate_call")
    assert call_tool.pop("strict") is True
    assert earlier == later

    monkeypatch.setattr(
        shape,
        "shaper",
        lambda commit, version: native_shaper(commit or RUN_COMMIT, version or later_snapshot),
    )
    stale_cases = shape.stale_cases.__wrapped__
    assert "chat-01" in stale_cases("CHAT", deepseek, RUN_COMMIT, RUN_SNAPSHOT)
    assert stale_cases("CHAT", deepseek, RUN_COMMIT, later_snapshot) == ()


def test_a_corpus_row_is_checked_on_the_decision_calls_probe():
    old = {"run_commit": "e9bd6d02", "snapshot_version": RUN_SNAPSHOT}
    row = {"role": "MNEMONIC", "arm": MIMO, "case_id": "global_opening_hours", "status": "scored"}
    record = {}
    (out,) = shape.mark_stale([{**row, **old}], record)
    assert out["status"] == "stale_request" and record["MNEMONIC"]
    (kept,) = shape.mark_stale([{**row, **old, "arm": SONNET}], {})
    assert kept["status"] == "scored"


def test_a_row_without_its_run_commit_is_refused():
    row = {"role": "NARRATION", "arm": MIMO, "case_id": "narration-01", "status": "scored"}
    with pytest.raises(shape.ShapeRefused, match="no run commit"):
        shape.mark_stale([{**row, "snapshot_version": RUN_SNAPSHOT}], {})


@pytest.mark.usefixtures("synthetic_role")
def test_daily_qualification_uses_the_raw_aggregate_reference():
    import model_table_measured as daily

    document, role = two_runs()
    candidate = {
        k: v
        for k, v in role["results"]["sonnet"].items()
        if k not in ("pass", "reasons", "judged_by")
    }
    candidate.update(passes=20, score=round(20 / 22, 6))
    daily.record(
        document, ROLE, "daily", candidate, daily.key(role), "2026-10-16T12:00:00Z", role, K3
    )
    result = role["results"]["daily"]
    assert result["pass"] == derive.judged(candidate, role["results"][K3])[0]
    assert derive.check_measured(document) == []
    for changes in (
        {"pass": not result["pass"]},
        {"reasons": ["altered"]},
        {"prompt_sha256": "0" * 64},
        {"passes": 23},
        {"n": False},
        {"judged_by": "B"},
        {"measured_at": "yesterday"},
    ):
        role["results"]["daily"] = {**result, **changes}
        assert any("daily" in problem for problem in derive.check_measured(document)), changes
    role["results"]["daily"] = result
    del result["case_set_sha256"]
    assert any("daily" in problem for problem in derive.check_measured(document))


@pytest.mark.usefixtures("synthetic_role")
def test_daily_reference_refresh_rejudges_each_aggregate():
    import model_table_measured as daily

    document, role = two_runs()
    reference = role["results"][K3]["runs"]["B"]
    raw = {k: v for k, v in reference.items() if k not in ("pass", "reasons", "judged_by")}
    daily.record(document, ROLE, K3, raw, daily.key(role), "2026-10-16T12:00:00Z", role, K3)
    assert role["results"]["opus"]["pass"]
    assert derive.check_measured(document) == []
    role["reference"]["id"] = "opus"
    assert derive.check_measured(document)
