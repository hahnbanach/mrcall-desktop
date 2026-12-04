"""A missing external score can preserve only its qualified, release-bound direct incumbent."""

import json
from datetime import timedelta

import pytest

from tests.llm import model_table_world as world

job = world.load_job()
field = job.coverage.FILE
role = "TASK_DETECTION"
key = "economy/" + role


@pytest.fixture
def observed(tmp_path):
    measured = world.measured(**{role: world.ladder()})
    measured["roles"] = {role: measured["roles"][role]}
    result = measured["roles"][role]["results"][world.SONNET]
    result.update(measured_at=world.READ_AT, case_set_sha256=world.CS, prompt_sha256=world.PH)
    rig = world.Rig(job, tmp_path, world.requirements((role,)), measured)
    assert rig.run() == 0
    rig.files = dict(rig.fake.files)
    proof = json.loads(rig.files[field])["cells"][key]
    assert proof["record"]["intelligence_index"] == result["index_score"]
    rig.world.models[world.SONNET]["scored"] = False
    return rig


def ranking(files):
    return json.loads(files["table.json"])["presets"]["economy"]["roles"][role]


def test_direct_incumbent_is_smoked_once_and_preserves_no_general_ranking(observed):
    rig = observed
    assert rig.run() == 0
    assert rig.fake.smoked == [world.SONNET]
    assert not rig.fake.measured
    assert not rig.fake.violations
    first = dict(rig.fake.files)
    direct = ranking(first)["anthropic_ranking"]
    assert direct == ranking(rig.files)["anthropic_ranking"]
    assert world.SONNET not in {e["id"] for e in ranking(first)["ranking"]}
    assert "after its current benchmark disappeared" in rig.report
    assert rig.run(files=first, now=world.NOW + timedelta(days=1)) == 0
    assert rig.fake.smoked == [] and ranking(rig.fake.files)["anthropic_ranking"] == direct
    assert rig.run(files=first, now=world.NOW + timedelta(days=8)) == 0
    assert rig.fake.smoked == [world.SONNET]


@pytest.mark.parametrize(
    "reason",
    [
        "failed-corpus",
        "new-hash",
        "ceiling",
        "expired",
        "different-release",
        "conflicting-benchmark",
        "missing-tool",
        "ambiguous-release",
        "updated-measurement",
        "earlier-failed-smoke",
    ],
)
def test_disqualified_direct_incumbent_stays_out(observed, reason):
    rig = observed
    spec = rig.world.models[world.SONNET]
    if reason == "failed-corpus":
        measured = json.loads(rig.files["measured.json"])
        measured["roles"][role]["results"][world.SONNET]["pass"] = False
        rig.files["measured.json"] = json.dumps(measured).encode()
    if reason == "new-hash":
        measured = json.loads(rig.files["measured.json"])
        measured["roles"][role]["results"][world.SONNET]["prompt_sha256"] = "0" * 64
        rig.files["measured.json"] = json.dumps(measured).encode()
    if reason == "ceiling":
        spec["out"] = "10.1"
    if reason == "expired":
        spec["expiry"] = "2026-10-30"
    if reason == "different-release":
        old = rig.world.entry
        rig.world.entry = lambda model: (
            {**old(model), "canonical_slug": model + "-20260102"}
            if model == world.SONNET
            else old(model)
        )
    if reason == "missing-tool":
        spec["parameters"].remove("tools")
    if reason == "conflicting-benchmark":
        raw = rig.world.raw

        def conflict():
            src = raw()
            doc = json.loads(src["benchmarks"])
            for score in (65, 66):
                doc["data"].append(
                    {
                        "source": "artificial-analysis",
                        "model_permaslug": world.SONNET + "-20260101",
                        "intelligence_index": score,
                    }
                )
            doc["meta"]["model_count"] = len({r["model_permaslug"] for r in doc["data"]})
            src["benchmarks"] = json.dumps(doc).encode()
            return src

        rig.world.raw = conflict
    if reason == "updated-measurement":
        measured = json.loads(rig.files["measured.json"])
        measured["roles"][role]["results"][world.SONNET]["measured_at"] = "2026-10-15T00:00:00Z"
        rig.files["measured.json"] = json.dumps(measured).encode()
    if reason == "ambiguous-release":
        old = rig.world.entry
        rig.world.entry = lambda model: (
            {**old(model), "canonical_slug": world.SONNET + "-20260101"}
            if model == world.OPUS
            else old(model)
        )
    if reason == "earlier-failed-smoke":
        assert rig.run(smoke_fails={world.SONNET}) == 0
        rig.files = dict(rig.fake.files)
    assert rig.run() == 0, rig.report
    assert ranking(rig.fake.files)["anthropic_ranking"] == []
    assert rig.fake.smoked == []


def test_rejected_proof_belongs_to_a_different_protected_publication(observed):
    rig = observed
    data = json.loads(rig.files[field])
    data["table_version"] = "1" * 64
    rig.files[field] = json.dumps(data).encode()
    assert rig.run() == 1 and not rig.fake.smoked


@pytest.mark.parametrize("flags", [("--dry-run",), ("--monthly-cap-usd", "0.19")])
def test_no_publish_when_the_continuity_smoke_has_no_admission(observed, flags):
    rig = observed
    assert rig.run(*flags) == 1
    assert "smoke deferred" in rig.report and not rig.fake.pushes and not rig.fake.smoked


def test_new_qualified_direct_pick_supersedes_proof(observed):
    rig = observed
    rig.world.models[world.OPUS]["out"] = "9"
    assert rig.run() == 0
    assert rig.ranking("economy", role, "anthropic_ranking") == [world.OPUS]
    assert not rig.fake.smoked
    files = dict(rig.fake.files)
    rig.world.models[world.OPUS]["out"] = "20"
    assert rig.run(files=files) == 0
    assert rig.ranking("economy", role, "anthropic_ranking") == []


def test_unrelated_protected_history_cannot_bootstrap(tmp_path):
    import subprocess

    from model_table_branch import DataBranch

    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / "v1").mkdir()
    (tmp_path / "v1/table.json").write_text("{}")
    branch = DataBranch(tmp_path)
    branch._git("add", "v1/table.json")
    branch._git(
        "-c",
        "user.name=Test",
        "-c",
        "user.email=t@example.invalid",
        "commit",
        "-qm",
        "Different decision",
    )
    with pytest.raises(RuntimeError, match="exact protected decision"):
        job.coverage.historical(branch, {}, {})
