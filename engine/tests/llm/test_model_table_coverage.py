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
    result.update(
        measured_at=world.READ_AT,
        case_set_sha256=world.CS,
        prompt_sha256=world.PH,
        model_permaslug=world.SONNET + "-20260101",
    )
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


def test_legacy_measurement_cannot_acquire_a_release_from_todays_score(observed):
    rig = observed
    rig.world.models[world.SONNET]["scored"] = True
    measured = json.loads(rig.files["measured.json"])
    del measured["roles"][role]["results"][world.SONNET]["model_permaslug"]
    rig.files["measured.json"] = json.dumps(measured).encode()
    del rig.files[field]
    assert rig.run() == 0
    assert field not in rig.fake.files
    rig.world.models[world.SONNET]["scored"] = False
    assert rig.run(files=dict(rig.fake.files)) == 0
    assert not rig.ranking("economy", role, "anthropic_ranking")
    assert not rig.fake.smoked


def test_new_release_needs_its_own_measurement_before_its_score_can_be_retained(
    observed, monkeypatch
):
    rig = observed
    old_slug = world.SONNET + "-20260101"
    new_slug = world.SONNET + "-20261015"
    rig.world.models[world.SONNET]["scored"] = True
    raw = rig.world.raw

    def later_catalogue():
        sources = raw()
        for source, field in (("catalogue", "canonical_slug"), ("benchmarks", "model_permaslug")):
            doc = json.loads(sources[source])
            for row in doc["data"]:
                if row.get(field) == old_slug:
                    row[field] = new_slug
            if source == "benchmarks":
                doc["meta"]["as_of"] = "2026-10-16T05:00:00Z"
            sources[source] = json.dumps(doc).encode()
        sources["read_at"] = "2026-10-16T05:17:30Z"
        return sources

    rig.world.raw = later_catalogue
    day = world.NOW + timedelta(days=2)
    assert rig.run(now=day) == 0
    assert not rig.fake.measured
    assert key not in rig.doc(field)["cells"]
    scored = dict(rig.fake.files)
    assert rig.run(files=scored, now=day + timedelta(days=1)) == 0
    assert key not in rig.doc(field)["cells"]
    rig.world.models[world.SONNET]["scored"] = False
    assert rig.run(files=scored, now=day + timedelta(days=2)) == 0
    assert not rig.ranking("economy", role, "anthropic_ranking")
    assert not rig.fake.smoked

    rig.world.models[world.SONNET]["scored"] = True
    updated = {role: (world.CS, "f" * 64)}

    def interrupted(*args):
        raise RuntimeError("interrupted before publication")

    with monkeypatch.context() as patch:
        patch.setattr(job.Run, "_finish", interrupted)
        assert rig.run(files=scored, now=day + timedelta(days=3), hashes=updated) == 1
    assert (role, world.SONNET) in rig.fake.measured
    checkpoint = rig.doc("results.json")
    receipts = checkpoint["results"]
    paid = next(e for e in receipts if e["model"] == world.SONNET and e["role"] == role)
    assert paid["result"]["model_permaslug"] == new_slug
    assert rig.run(files=dict(rig.fake.files), now=day + timedelta(days=4), hashes=updated) == 0
    assert not rig.fake.measured
    measured = rig.doc("measured.json")["roles"][role]["results"][world.SONNET]
    assert measured["model_permaslug"] == new_slug
    import measurement_provenance as provenance

    def replay(start):
        return provenance.replay(
            json.loads(start),
            checkpoint,
            rig.req,
            json.loads(scored["table.json"]),
            rig.world.models,
        )

    published = rig.fake.files["measured.json"]
    assert replay(scored["measured.json"]) == published
    assert replay(published) == published
    paid["result"]["model_permaslug"] = old_slug
    with pytest.raises(ValueError, match="Conflicting measurement"):
        replay(published)
    del paid["result"]["model_permaslug"]
    with pytest.raises(ValueError, match="Conflicting measurement"):
        replay(published)
    assert rig.doc(field)["cells"][key]["qualification_sha256"] == job.coverage.digest(measured)
    rig.world.models[world.SONNET]["scored"] = False
    assert rig.run(files=dict(rig.fake.files), now=day + timedelta(days=5), hashes=updated) == 0
    assert rig.ranking("economy", role, "anthropic_ranking") == [world.SONNET]


def test_unscored_direct_incumbent_is_requalified_and_replayed_once(observed, monkeypatch):
    rig = observed
    original_files = dict(rig.files)
    proof = json.loads(rig.files[field])["cells"][key]
    updated = {role: (world.CS, "f" * 64)}

    def interrupt(*args):
        raise RuntimeError("before final publish")

    with monkeypatch.context() as patch:
        patch.setattr(job.Run, "_finish", interrupt)
        assert rig.run(hashes=updated) == 1
    assert rig.fake.measured.count((role, world.SONNET)) == 1
    assert rig.fake.files["table.json"] == original_files["table.json"]

    assert rig.run(files=rig.fake.read(), now=world.NOW + timedelta(days=1), hashes=updated) == 0
    assert not rig.fake.measured
    assert rig.ranking("economy", role, "anthropic_ranking") == [world.SONNET]
    assert world.SONNET not in rig.ranking("economy", role, "ranking")
    result = rig.doc("measured.json")["roles"][role]["results"][world.SONNET]
    assert result["pass"] and result["prompt_sha256"] == updated[role][1]
    assert result["model_permaslug"] == proof["record"]["model_permaslug"]
    assert result["index_score"] == proof["record"]["intelligence_index"]
    assert rig.doc(field)["cells"][key] == {
        **proof,
        "qualification_sha256": job.coverage.digest(result),
    }
    assert rig.run(files=original_files, hashes=updated, measure_fails={(role, world.SONNET)}) == 0
    assert rig.ranking("economy", role, "anthropic_ranking") == []
    assert rig.run("--monthly-cap-usd", "0.01", files=original_files, hashes=updated) == 1
    assert rig.fake.files["table.json"] == original_files["table.json"]


@pytest.fixture
def direct_chat(tmp_path, monkeypatch):
    airline = job.coverage.impute.AIRLINE_ACCURACY
    initial = world.measured(
        CHAT=world.outcome(passed=[world.K3, world.QWEN, world.OPUS]),
        **{role: world.ladder()},
    )
    initial["roles"][role]["results"][world.SONNET].update(
        measured_at=world.READ_AT, case_set_sha256=world.CS, prompt_sha256=world.PH,
        model_permaslug=world.SONNET + "-20260101",
    )
    req = world.requirements(("CHAT", role))
    req["roles"]["CHAT"]["index"] = airline
    live = {"score": None, "duplicate": False}
    old_raw = world.World.raw

    def raw(self):
        source = old_raw(self)
        document = json.loads(source["benchmarks"])
        scores = {world.K3: 0.8, world.QWEN: 0.77, world.OPUS: 0.76}
        if live["score"] is not None:
            scores[world.SONNET] = live["score"]
        rows = [
            dict(source="openrouter", benchmark_type=job.coverage.impute.AIRLINE_BENCHMARK,
                 model_permaslug=model + "-20260101", accuracy=value)
            for model, value in scores.items()
        ]
        if live["duplicate"]:
            rows.append({**rows[-1], "accuracy": 0.4})
        document["data"].extend(rows)
        document["meta"]["model_count"] = len({r["model_permaslug"] for r in document["data"]})
        source["benchmarks"] = json.dumps(document).encode()
        return source

    monkeypatch.setattr(world.World, "raw", raw)
    rig = world.Rig(job, tmp_path, req, initial)
    assert rig.run() == 0
    rig.files = dict(rig.fake.files)
    old = json.loads(rig.files["measured.json"])
    old["roles"]["CHAT"]["results"][world.OPUS].update(world.result(world.OPUS, False))
    rig.files["measured.json"] = json.dumps(old).encode()
    rig.world.models[world.SONNET]["scored"] = False
    live["score"] = 0.74
    old_measure = world.FakeEdges.measure

    def measure(self, name, model, scores):
        result = old_measure(self, name, model, scores)
        if name == "CHAT":
            result["results"][name]["index_score"] = scores[airline]
        return result

    monkeypatch.setattr(world.FakeEdges, "measure", measure)
    return rig, live


def test_direct_chat_recovers_and_reads_its_own_proof_without_memory_cells(direct_chat, monkeypatch):
    rig, _ = direct_chat

    def interrupt(*args):
        raise RuntimeError("before final publish")

    with monkeypatch.context() as patch:
        patch.setattr(job.Run, "_finish", interrupt)
        assert rig.run() == 1
    assert rig.fake.measured == [("CHAT", world.SONNET)]
    assert rig.run(files=rig.fake.read(), now=world.NOW + timedelta(days=1)) == 0, rig.report
    assert not rig.fake.measured
    assert rig.ranking("balanced", "CHAT", "anthropic_ranking") == [world.SONNET]
    assert world.SONNET not in rig.ranking("balanced", "CHAT")
    receipt = rig.doc(field)["chat_cells"]["balanced/CHAT"]
    assert receipt["record"]["intelligence_index"] == 66
    assert receipt["airline"]["accuracy"] == 0.74
    evidence = rig.doc(field)
    evidence["cells"] = {}
    files = {**rig.fake.files, field: json.dumps(evidence).encode()}
    assert rig.run(files=files, now=world.NOW + timedelta(days=2)) == 0, rig.report
    assert not rig.fake.measured
    assert rig.doc(field)["chat_cells"]["balanced/CHAT"] == receipt


@pytest.mark.parametrize("reason", ["missing", "conflict", "price", "failed", "tampered", "changed-aa"])
def test_direct_chat_requires_both_observations_and_a_complete_pass(direct_chat, reason):
    rig, live = direct_chat
    if reason != "failed":
        assert rig.run() == 0, rig.report
        files = dict(rig.fake.files)
    if reason == "missing":
        live["score"] = None
    if reason == "conflict":
        live["duplicate"] = True
    if reason == "price":
        rig.world.models[world.SONNET]["out"] = "20.1"
    if reason == "changed-aa":
        rig.world.models[world.SONNET].update(scored=True, intelligence=99)
    if reason == "tampered":
        evidence = rig.doc(field)
        evidence["chat_cells"]["balanced/CHAT"]["record"]["intelligence_index"] = 99
        files[field] = json.dumps(evidence).encode()
        assert rig.run(files=files) == 1
        assert "Invalid direct CHAT evidence" in rig.report and not rig.fake.measured
        return
    if reason == "failed":
        assert rig.run(measure_fails={("CHAT", world.SONNET)}) == 1
        assert rig.fake.measured == [("CHAT", world.SONNET)]
        assert rig.fake.files["table.json"] == rig.files["table.json"]
        assert rig.run(files=rig.fake.read(), now=world.NOW + timedelta(days=1)) == 1
    else:
        assert rig.run(files=files, now=world.NOW + timedelta(days=1)) == 1
        assert rig.fake.files["table.json"] == files["table.json"]
    assert not rig.fake.measured


@pytest.mark.parametrize("scored", [False, True])
def test_direct_chat_updates_single_airline_observation_without_repaying(direct_chat, scored):
    rig, live = direct_chat
    assert rig.run() == 0, rig.report
    files = dict(rig.fake.files)
    original = rig.doc(field)["chat_cells"]["balanced/CHAT"]
    live["score"] = 0.75
    rig.world.models[world.SONNET]["scored"] = scored
    assert rig.run(files=files, now=world.NOW + timedelta(days=1)) == 0, rig.report
    assert not rig.fake.measured and not rig.fake.smoked
    assert rig.fake.files["measured.json"] == files["measured.json"]
    receipt = rig.doc(field)["chat_cells"]["balanced/CHAT"]
    assert receipt["airline"]["accuracy"] == 0.75
    assert receipt["measurement_airline"] == original["airline"]
    assert receipt["qualification_sha256"] == original["qualification_sha256"]
    rig.world.models[world.SONNET]["scored"] = False
    assert rig.run(files=rig.fake.read(), now=world.NOW + timedelta(days=2)) == 0, rig.report
    assert not rig.fake.measured and not rig.fake.smoked
    assert rig.doc(field)["chat_cells"]["balanced/CHAT"] == receipt
