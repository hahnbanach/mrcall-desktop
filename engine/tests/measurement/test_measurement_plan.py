"""The committed derivation: plan, exclusions and stale-shape supersession (milestone 10, S4b10).

- the original source and plan derive the protected bootstrap. Every subsequent
  publication reproduces from its parent journal, through to the packaged file;
- an exclusion is applied only when its claim holds: ``prompt`` refuses a
  row measured on today's prompt; ``denied`` needs a cell refused before
  inference and the arm answered in full in ``superseded_by``; an entry
  without a reason, of another kind, or matching no row is refused;
- ``supersede_stale`` drops an arm's stale-shape run only when the arm has a
  complete current-shape run of the role, and never a current-shape row: a
  model that missed a case in a current-shape run keeps that miss (deepseek's
  NARRATION in s4c).
"""

from __future__ import annotations

import copy
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import measurement_common as common  # noqa: E402
import measurement_plan as plan  # noqa: E402
import measurement_provenance as provenance  # noqa: E402
import measurement_runs as runs  # noqa: E402

OPUS, K3 = "anthropic/claude-opus-5.5", "moonshotai/kimi-k3"


def test_the_committed_measured_json_is_derived_from_the_committed_plan(tmp_path, monkeypatch):
    foreign = tmp_path / "zylch"
    foreign.mkdir()
    (foreign / "__init__.py").write_text('raise RuntimeError("loaded caller package")')
    monkeypatch.setenv("PYTHONPATH", str(tmp_path))
    provenance.verify(common.MEASURED.read_bytes())


def chat_rows(run, arm, prompt, statuses=("scored",) * 3, error=None):
    cases = ["chat-01", "chat-02", "chat-03"]
    return [
        {
            "run": run,
            "role": "CHAT",
            "arm": arm,
            "case_id": case,
            "status": status,
            "prompt_sha256": prompt,
            "error": error if status == "error" else None,
        }
        for case, status in zip(cases, statuses)
    ]


@pytest.fixture
def three_chat_cases(monkeypatch):
    real = common.load_document
    cases = {"cases": [{"id": c} for c in ("chat-01", "chat-02", "chat-03")]}
    monkeypatch.setattr(
        common, "load_document", lambda role: copy.deepcopy(cases) if role == "CHAT" else real(role)
    )


def today(role):
    return "new"


def entry(**fields):
    return {
        "run": "old",
        "role": "CHAT",
        "arms": "*",
        "kind": "prompt",
        "why": "replaced",
        **fields,
    }


def test_a_prompt_exclusion_drops_only_rows_of_another_prompt():
    rows = chat_rows("old", OPUS, "stale") + chat_rows("new", OPUS, "new")
    kept, record = plan.apply_exclusions(rows, [entry()], today)
    assert {r["run"] for r in kept} == {"new"} and record[0]["rows"] == 3
    with pytest.raises(plan.ExclusionRefused, match="today's prompt"):
        plan.apply_exclusions(chat_rows("old", OPUS, "new"), [entry()], today)


@pytest.mark.usefixtures("three_chat_cases")
def test_a_denied_exclusion_needs_a_refused_cell_and_a_complete_later_run():
    cut = chat_rows("r3", OPUS, "new", ("scored", "error", "error"), "BudgetError: (HTTP 402)")
    later = chat_rows("r4", OPUS, "new")
    denied = entry(run="r3", arms=[OPUS], kind="denied", superseded_by="r4")
    kept, _ = plan.apply_exclusions(cut + later, [denied], today)
    assert {r["run"] for r in kept} == {"r4"}
    failed = chat_rows("r3", OPUS, "new", ("scored", "error", "error"), "HTTP 500 upstream")
    with pytest.raises(plan.ExclusionRefused, match="refused before inference"):
        plan.apply_exclusions(failed + later, [denied], today)
    with pytest.raises(plan.ExclusionRefused, match="not answered in full"):
        plan.apply_exclusions(cut + later[:2], [denied], today)


@pytest.mark.parametrize(
    "bad, message",
    [({"why": ""}, "no reason"), ({"kind": "chosen"}, "kind"), ({"run": "none"}, "no row")],
)
def test_an_exclusion_without_reason_kind_or_rows_is_refused(bad, message):
    with pytest.raises(plan.ExclusionRefused, match=message):
        plan.apply_exclusions(chat_rows("old", OPUS, "stale"), [entry(**bad)], today)


def narration(run, arm, statuses, label=True):
    return [
        {
            "run": run,
            "role": "NARRATION",
            "arm": arm,
            "case_id": f"n-{n}",
            "status": status,
            "repetition": 1,
            "scoring": {"label_match": label, "bars_ok": True, "critical": False},
        }
        for n, status in enumerate(statuses)
    ]


def test_a_stale_run_is_superseded_only_by_a_complete_current_run_and_never_a_current_row():
    cases = ["n-0", "n-1"]
    mimo = narration("s4c", "mimo", ["stale_request"] * 2) + narration("r6", "mimo", ["scored"] * 2)
    pro = narration("s4c", "pro", ["stale_request"] * 2)  # never measured again: stays
    deepseek = narration("s4c", "ds", ["scored"] * 2, label=False) + narration(
        "r6", "ds", ["scored"] * 2
    )
    kept, dropped = runs.supersede_stale(mimo + pro + deepseek, cases)
    assert dropped == {"mimo": ["s4c"]}
    assert {(r["arm"], r["run"]) for r in kept} == {
        ("mimo", "r6"),
        ("pro", "s4c"),
        ("ds", "s4c"),
        ("ds", "r6"),
    }
    partial = narration("s4c", "mimo", ["stale_request"] * 2) + narration("r6", "mimo", ["scored"])
    assert runs.supersede_stale(partial, cases)[1] == {}  # the later run is not complete


def test_a_mixed_run_is_never_superseded_and_keeps_its_current_rows():
    """S4b11: one stale and one current row in s4c, a complete current r6."""
    cases = ["n-0", "n-1"]
    mixed = narration("s4c", "mimo", ["stale_request", "scored"])
    rows = mixed + narration("r6", "mimo", ["scored"] * 2)
    kept, dropped = runs.supersede_stale(rows, cases)
    assert dropped == {} and len(kept) == 4  # no current row lost, nothing superseded
    current = [r for r in kept if r["run"] == "s4c" and r["status"] == "scored"]
    assert [r["case_id"] for r in current] == ["n-1"]


def test_only_a_refusal_before_inference_counts_as_denied():
    """401, 402 and 403 prove no work was done; a 429 is a retryable refusal, not a denial."""
    assert plan.DENIED == ("HTTP 401", "HTTP 402", "HTTP 403")
    cut = chat_rows("r3", OPUS, "new", ("scored", "error", "error"), "OpenRouter (HTTP 429)")
    later = chat_rows("r4", OPUS, "new")
    denied = entry(run="r3", arms=[OPUS], kind="denied", superseded_by="r4")
    with pytest.raises(plan.ExclusionRefused, match="refused before inference"):
        plan.apply_exclusions(cut + later, [denied], today)


def test_replay_rejects_an_ambiguous_checkpoint_and_bad_measurement_inputs():
    import json

    repo = common.ENGINE.parent
    parent = "37171080eb8229e84b24b728cff411465eeaa956"
    checkpoint = json.loads(provenance.git(repo, "show", f"{parent}:{provenance.RESULTS}"))
    before = json.loads(provenance.git(repo, "show", f"{parent}:{provenance.MEASURED}"))
    entry = checkpoint["results"][0]
    for entries, error in (
        ([entry, entry], "Duplicate measurement"),
        ([{**entry, "result": {**entry["result"], "passes": -1}}], "Invalid measurement"),
        ([{**entry, "prompt_sha256": "0" * 64}], "no matching published case and prompt"),
    ):
        with pytest.raises(ValueError, match=error):
            provenance.replay(before, {**checkpoint, "results": entries}, common.requirements())


@pytest.mark.parametrize(
    "extra",
    [
        {"unknown": True},
        {"model_permaslug": None},
        {"model_permaslug": 20260101},
        {"model_permaslug": " "},
        {"model_permaslug": "model-20260101"},
        {"model_permaslug": "anthropic/claude-sonnet-5"},
        {"model_permaslug": "anthropic/claude-sonnet-5-20260231"},
    ],
)
def test_replay_rejects_malformed_direct_release_or_unknown_fields(extra):
    import json

    repo = common.ENGINE.parent
    parent = "37171080eb8229e84b24b728cff411465eeaa956"
    checkpoint = json.loads(provenance.git(repo, "show", f"{parent}:{provenance.RESULTS}"))
    before = json.loads(provenance.git(repo, "show", f"{parent}:{provenance.MEASURED}"))
    checkpoint["results"][0]["result"].update(extra)
    with pytest.raises(ValueError, match="Invalid measurement"):
        provenance.replay(before, checkpoint, common.requirements())


def protected_publication_for(repo, resource):
    publications = provenance.git(
        repo, "log", "--first-parent", "--full-history", "--format=%H",
        provenance.PROTECTED, "--", provenance.MEASURED,
    ).decode().splitlines()
    for commit in publications:
        if provenance.git(repo, "show", f"{commit}:{provenance.MEASURED}") == resource:
            return commit
    raise ValueError("No protected publication matches the packaged measured.json bytes")


def test_next_protected_publication_and_tampered_checkpoint(tmp_path):
    import json

    import model_table_measured as daily
    import model_table_records as records
    import model_table_results as journal

    repo = common.ENGINE.parent
    clone = tmp_path / "data"
    provenance.git(repo, "clone", "--quiet", "--shared", "--no-checkout", ".", str(clone))
    packaged = common.MEASURED.read_bytes()
    base = protected_publication_for(repo, packaged)
    with pytest.raises(ValueError, match="No protected publication matches"):
        protected_publication_for(repo, packaged + b" ")
    provenance.git(clone, "checkout", "--quiet", "--detach", base)
    requirements = common.requirements()
    measured_file = clone / provenance.MEASURED
    before = json.loads(measured_file.read_bytes())
    role, body = next(iter(before["roles"].items()))
    raw = {
        "n": 11,
        "passes": 10,
        "score": round(10 / 11, 6),
        "index_score": None,
        "complete": True,
        "critical": False,
        "bars_ok": True,
    }
    at, model = "2026-12-03T19:00:00Z", "synthetic/model"
    pending = journal.add(journal.empty(), at, model, role, daily.key(body), at, raw)
    (clone / provenance.RESULTS).write_text(records.dump(pending))

    def commit(*paths):
        provenance.git(clone, "add", "--", *paths)
        provenance.git(
            clone,
            "-c",
            "user.name=Measurement Test",
            "-c",
            "user.email=test@example.invalid",
            "commit",
            "--quiet",
            "-m",
            "Record synthetic evidence",
        )

    commit(provenance.RESULTS)
    daily.record(
        before,
        role,
        model,
        raw,
        daily.key(body),
        at,
        requirements["roles"][role],
        requirements["reference"],
    )
    published = records.dump(before).encode()
    measured_file.write_bytes(published)
    (clone / provenance.RESULTS).write_text(records.dump(journal.empty()))
    commit(provenance.MEASURED, provenance.RESULTS)
    provenance.git(clone, "update-ref", provenance.PROTECTED, "HEAD")
    receipts = provenance.verify(published, "HEAD", clone)
    assert receipts[-1] == (
        provenance.revision(clone, "HEAD^"),
        provenance.revision(clone, "HEAD"),
        1,
    )
    with pytest.raises(provenance.HistoryUnavailable, match="Missing Git history"):
        provenance.verify(published, "refs/heads/absent", clone)
    body["results"][model]["measured_at"] = "2026-12-03T19:00:01Z"
    altered = records.dump(before).encode()
    with pytest.raises(ValueError, match="Packaged measured.json differs"):
        provenance.verify(altered, "HEAD", clone)
    measured_file.write_bytes(altered)
    commit(provenance.MEASURED)
    with pytest.raises(ValueError, match="outside the protected"):
        provenance.verify(altered, "HEAD", clone)
    provenance.git(clone, "update-ref", provenance.PROTECTED, "HEAD")
    with pytest.raises(ValueError, match="does not reproduce"):
        provenance.verify(altered, "HEAD", clone)


def test_equal_timestamp_requires_the_same_paid_observation():
    import json

    import model_table_results as journal

    publication = "3e1273597ae74fe10c7e121c8a73996204113c9d"
    before = json.loads(
        provenance.git(common.ENGINE.parent, "show", f"{publication}:{provenance.MEASURED}")
    )
    role, model = "COMPACTION", "inclusionai/ling-3.0-flash"
    held = before["roles"][role]["results"][model]
    fields = ("n", "passes", "score", "bars_ok", "critical", "complete", "index_score")
    raw = {field: held[field] for field in fields}
    pair = held["case_set_sha256"], held["prompt_sha256"]
    at = held["measured_at"]
    pending = journal.add(journal.empty(), at, model, role, pair, at, raw)
    original = copy.deepcopy(before)
    provenance.replay(before, pending, common.requirements())
    assert before == original
    pending["results"][0]["result"].update(passes=0, score=0.0)
    with pytest.raises(ValueError, match="Conflicting measurement"):
        provenance.replay(before, pending, common.requirements())


@pytest.mark.parametrize("new_cases", [False, True])
def test_changed_prompt_stages_the_reference_then_promotes_the_measured_rankings(
    monkeypatch, new_cases
):
    import json

    import derive_thresholds as derive
    import model_table_measured as daily
    import model_table_results as journal

    requirements = common.requirements()
    role, reference, model = "COMPACTION", requirements["reference"], "synthetic/model"
    before = json.loads(common.MEASURED.read_bytes())
    body = before["roles"][role]
    before["roles"] = {role: body}
    original = copy.deepcopy(before)
    pair = ("e" * 64 if new_cases else body["case_set_sha256"]), "c" * 64
    real = derive.current_hashes
    monkeypatch.setattr(derive, "current_hashes", lambda r: pair if r == role else real(r))
    rule = requirements["roles"][role]
    n = 7 if new_cases else 5
    current_ids = derive.current_case_ids
    monkeypatch.setattr(
        derive,
        "current_case_ids",
        lambda r: list(map(str, range(n))) if r == role else current_ids(r),
    )
    raw = {
        "n": n,
        "passes": 4,
        "score": round(4 / n, 6),
        "bars_ok": True,
        "critical": False,
        "complete": True,
        "index_score": None,
    }
    at = "2026-12-03T19:00:00Z"
    table = {"presets": {"balanced": {"roles": {role: {"ranking": [{"id": model}]}}}}}
    market = {model, reference}
    pending = journal.add(journal.empty(), at, reference, role, pair, at, raw)
    with pytest.raises(provenance.HistoryUnavailable, match="eligible model pool"):
        provenance.replay(copy.deepcopy(before), pending, requirements, table, market, {reference})
    expected = copy.deepcopy(before)
    assert daily.record(expected, role, reference, raw, pair, at, rule, reference)[0] == "stage"
    assert json.loads(provenance.replay(before, pending, requirements, table, market)) == expected
    assert before["roles"] == original["roles"]
    assert derive.check_measured(before) == []
    tampered = copy.deepcopy(before)
    tampered["remeasure"][role]["results"][reference]["pass"] = False
    assert any(
        "invalid staged measurement" in problem for problem in derive.check_measured(tampered)
    )
    conflict = copy.deepcopy(pending)
    conflict["results"][0]["result"].update(passes=0, score=0.0)
    with pytest.raises(ValueError, match="Conflicting measurement"):
        provenance.replay(before, conflict, requirements, table, market)
    challenger = journal.add(journal.empty(), at, model, role, pair, at, raw)
    daily.record(expected, role, model, raw, pair, at, rule, reference)
    daily.swap(expected, role, rule, reference)
    assert (
        json.loads(provenance.replay(before, challenger, requirements, table, market)) == expected
    )
    both = journal.add(pending, at, model, role, pair, at, raw)
    assert (
        json.loads(provenance.replay(original, both, requirements, table, market, {reference}))
        == expected
    )
    assert "remeasure" not in before
    assert derive.check_measured(before) == []
