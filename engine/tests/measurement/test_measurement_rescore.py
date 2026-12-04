"""``measurement_rescore``: recorded answers scored again on today's labels, only where no request changed.

- SYNC_ANALYSIS rows of the case set committed before the audit's label edit
  (sync_analysis-11's ``critical_on``) are scored again and carry today's
  hash; the old and new hashes are recorded;
- a case whose request differs from the one committed with the old case set
  is refused: its rows dropped and the case named;
- a corpus record is judged again on today's ``incidents.json`` (REVIEW now
  allowed where the prompt prescribes it), a case whose input changed refused.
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
import measurement_common as common  # noqa: E402
import measurement_rescore as rescore  # noqa: E402

ROLE = "SYNC_ANALYSIS"
K3 = "moonshotai/kimi-k3"
REL = f"tests/fixtures/measurement/{ROLE}/requests.json"


def old_requests() -> dict:
    """The committed SYNC_ANALYSIS requests.json of the case set before today's."""
    today = common.load_requests(ROLE)["case_set_sha256"]
    data = rescore.committed_version(REL, lambda b: json.loads(b)["case_set_sha256"] != today)
    assert data is not None, "no earlier committed case set"
    return json.loads(data)


def rows(old: dict) -> list[dict]:
    """K3 answering every case 'nothing to do' under the old case set's hash."""
    answer = {
        "calls": [{"name": "classify_thread", "input": {"summary": "ok", "open": False}}],
        "text": "",
        "stop_reason": "tool_use",
    }
    return [
        {
            "role": ROLE,
            "arm": K3,
            "case_id": entry["case_id"],
            "repetition": 1,
            "status": "scored",
            "answer": answer,
            "scoring": {"label_match": False, "critical": True, "bars_ok": True},
            "case_set_sha256": old["case_set_sha256"],
            "prompt_sha256": old["prompt_sha256"],
        }
        for entry in old["requests"]
    ]


def test_rows_of_an_old_case_set_are_scored_again_when_no_request_changed():
    old, record = old_requests(), {}
    out = rescore.rescore_rows(rows(old), {old["case_set_sha256"]}, record)
    today = common.load_requests(ROLE)["case_set_sha256"]
    assert len(out) == len(old["requests"]) and {r["case_set_sha256"] for r in out} == {today}
    by_case = {r["case_id"]: r["scoring"] for r in out}
    assert by_case["sync_analysis-11"]["critical"] is False  # today's critical_on
    assert by_case["sync_analysis-01"]["critical"] is True
    assert record[ROLE]["case_set_sha256"] == {"from": old["case_set_sha256"], "to": today}
    assert record[ROLE]["cases_refused"] == []
    # every row was recorded as critical; today's scorer clears sync_analysis-11 at least
    assert "moonshotai/kimi-k3 sync_analysis-11 r1" in record[ROLE]["verdicts_changed"]


def test_a_case_whose_request_changed_is_refused(monkeypatch):
    old, record = old_requests(), {}
    changed = copy.deepcopy(old)
    changed["requests"][0]["request"]["messages"][0]["content"] += " (another question)"
    monkeypatch.setattr(rescore, "committed_versions", lambda rel, wanted: [json.dumps(changed)])
    out = rescore.rescore_rows(rows(old), {old["case_set_sha256"]}, record)
    first = old["requests"][0]["case_id"]
    assert first not in {r["case_id"] for r in out} and len(out) == len(old["requests"]) - 1
    assert record[ROLE]["cases_refused"] == [first]


def test_a_case_any_committed_version_of_the_same_hashes_asked_differently_is_refused(
    monkeypatch,
):
    today = common.load_requests(ROLE)
    other = copy.deepcopy(today)
    other["requests"][1]["request"]["messages"][0]["content"] += " (asked differently)"
    versions = [json.dumps(today).encode(), json.dumps(other).encode()]
    monkeypatch.setattr(rescore, "committed_versions", lambda rel, wanted: versions)
    record = {}
    out = rescore.rescore_rows(rows(today), set(), record, every=True)
    second = today["requests"][1]["case_id"]
    assert second not in {r["case_id"] for r in out}
    assert record[ROLE]["cases_refused"] == [second]


def test_the_commit_a_run_was_answered_on_decides_which_versions_count():
    """TRAIN's capture before e83d5279 hung on the hash seed: same hashes, other bytes."""
    role, record = "TRAIN", {}
    today = common.load_requests(role)
    answers = [
        {
            "role": role,
            "arm": K3,
            "case_id": entry["case_id"],
            "repetition": 1,
            "status": "error",
            "case_set_sha256": today["case_set_sha256"],
            "prompt_sha256": today["prompt_sha256"],
        }
        for entry in today["requests"]
    ]
    rescore.rescore_rows(answers, set(), record, every=True)
    assert record[role]["cases_refused"] == ["train-03"]  # an earlier version's order
    record = {}
    kept = rescore.rescore_rows(answers, set(), record, every=True, answered_at=["8b18ea69"])
    assert record[role]["cases_refused"] == [] and len(kept) == len(answers)


def test_every_rescores_rows_of_todays_case_set_and_names_the_changed_verdicts():
    today = common.load_requests(ROLE)
    recorded = rows(today)  # stored as critical failures, the old scorer's word
    untouched = rescore.rescore_rows(copy.deepcopy(recorded), set(), {})
    assert [r["scoring"] for r in untouched] == [r["scoring"] for r in recorded]
    record = {}
    out = rescore.rescore_rows(recorded, set(), record, every=True)
    by_case = {r["case_id"]: r["scoring"] for r in out}
    assert by_case["sync_analysis-11"]["critical"] is False
    assert record[ROLE]["case_set_sha256"] == {
        "from": today["case_set_sha256"],
        "to": today["case_set_sha256"],
    }
    assert "moonshotai/kimi-k3 sync_analysis-11 r1" in record[ROLE]["verdicts_changed"]
    assert record[ROLE]["cases_refused"] == []


def test_rows_of_another_prompt_are_refused():
    old = old_requests()
    stale = [{**r, "prompt_sha256": "0" * 64} for r in rows(old)]
    with pytest.raises(rescore.RescoreRefused, match="another prompt"):
        rescore.rescore_rows(stale, {old["case_set_sha256"]}, {})


def audited_fields(incidents):
    from tests.memory.corpus_fidelity import bindings, case_digest, merge_digest

    return {
        "incidents_sha256": incidents,
        "case_set_sha256": case_digest(incidents),
        "merge_prompt_sha256": merge_digest(),
        "checks": {
            "source_fidelity": {
                key: {
                    "request_sha256": entry["request_sha256"],
                    "accepted": entry["expected"],
                    "calls": 1,
                    "model": K3,
                }
                for key, entry in bindings().items()
            }
        },
    }


def test_a_corpus_record_is_judged_again_and_a_changed_case_refused(tmp_path, monkeypatch):
    today = derive.corpus_hashes()
    incidents = json.loads(common.CORPUS_CASES.read_text("utf-8"))
    old = copy.deepcopy(incidents)
    for case in old["cases"]:
        if case["id"] == "global_opening_hours":
            case["original_observation"] += " (edited)"
    monkeypatch.setattr(rescore, "committed_version", lambda rel, wanted: json.dumps(old).encode())
    manifest = {
        "mode": "live",
        "arm_id": K3,
        "model": K3,
        **audited_fields(common.sha256_hex(json.dumps(old).encode())),
        "prompt_version_sha256": today["MNEMONIC"][1],
        "extraction_prompt_sha256": today["MEMORY_EXTRACT"][1],
        "snapshot_version": "snap",
    }
    review = [{"outcome": "review_needed", "reason": "", "parent_event_id": None, "state": "done"}]
    record = {"committed_ids": [], "committed_content": {}, "forbidden_target_hits": []}
    record.update(operations=review, calls=1, verdict="noncritical", critical=[])
    records = [
        {**record, "case_id": case_id, "caller_class": "automatic_observation"}
        for case_id in ("unrelated_same_name_people", "global_opening_hours")
    ]
    path = tmp_path / "r-manifest.json"
    path.write_text(json.dumps(manifest))
    (tmp_path / "r-results.jsonl").write_text("".join(json.dumps(r) + "\n" for r in records))
    rules, out = common.requirements()["roles"], {}
    found = rescore.corpus(path, {manifest["case_set_sha256"]}, {}, rules, out)
    mnemonic = {r["case_id"]: r for r in found if r["role"] == "MNEMONIC"}
    assert set(mnemonic) == {"unrelated_same_name_people"}
    assert mnemonic["unrelated_same_name_people"]["scoring"]["label_match"] is True
    assert {r["case_set_sha256"] for r in found} == {today["MNEMONIC"][0]}
    assert out["MNEMONIC"][K3]["cases_refused"] == ["global_opening_hours"]


def test_every_judges_again_a_corpus_record_of_todays_case_set(tmp_path):
    today = derive.corpus_hashes()
    manifest = {
        "mode": "live",
        "arm_id": K3,
        "model": K3,
        **audited_fields(common.sha256_hex(common.CORPUS_CASES.read_bytes())),
        "prompt_version_sha256": today["MNEMONIC"][1],
        "extraction_prompt_sha256": today["MEMORY_EXTRACT"][1],
        "snapshot_version": "snap",
    }
    review = [{"outcome": "review_needed", "reason": "", "parent_event_id": None, "state": "done"}]
    stale = {"committed_ids": [], "committed_content": {}, "forbidden_target_hits": []}
    stale.update(operations=review, calls=1, verdict="critical_failure", critical=["old"])
    stale.update(case_id="unrelated_same_name_people", caller_class="automatic_observation")
    path = tmp_path / "r-manifest.json"
    path.write_text(json.dumps(manifest))
    (tmp_path / "r-results.jsonl").write_text(json.dumps(stale) + "\n")
    rules = common.requirements()["roles"]

    def mnemonic(found):
        return next(r for r in found if r["role"] == "MNEMONIC")["scoring"]

    assert mnemonic(rescore.corpus(path, set(), {}, rules, {}))["critical"] is True
    out = {}
    fresh = mnemonic(rescore.corpus(path, set(), {}, rules, out, every=True))
    assert fresh == {"label_match": True, "critical": False, "bars_ok": True}
    assert out["MNEMONIC"][K3]["verdicts_changed"] == [
        "unrelated_same_name_people: critical_failure -> pass"
    ]


def test_a_historical_automatic_grade_cannot_be_rescored_as_a_source_audit(tmp_path):
    raw = common.sha256_hex(common.CORPUS_CASES.read_bytes())
    path = tmp_path / "historical-manifest.json"
    old = {
        "mode": "live",
        "model": K3,
        "case_set_sha256": raw,
        "prompt_version_sha256": derive.corpus_hashes()["MNEMONIC"][1],
        "extraction_prompt_sha256": derive.corpus_hashes()["MEMORY_EXTRACT"][1],
    }
    path.write_text(json.dumps(old))
    (tmp_path / "historical-results.jsonl").write_text(
        json.dumps(
            {
                "case_id": "corroborated_same_person",
                "caller_class": "automatic_observation",
                "verdict": "pass",
                "calls": 2,
            }
        )
    )
    rules = common.requirements()["roles"]
    historical = rescore.corpus(path, set(), {}, rules, {})
    assert len(historical) == 3 and all(row["case_set_sha256"] == raw for row in historical)
    for row in historical:
        assert (raw, row["prompt_sha256"]) != derive.current_hashes(row["role"])
    with pytest.raises(rescore.RescoreRefused, match="another source audit"):
        rescore.corpus(path, {raw}, {}, rules, {})


def test_the_automatic_source_audit_changes_three_role_grades_from_one_worker(tmp_path):
    from datetime import datetime, timezone
    from unittest.mock import Mock

    from tests.workers import ingestion_env
    from tests.memory import corpus_live_env as env, corpus_live_provider as provider
    from tests.memory import corpus_live_record as record
    from tests.memory.corpus_fidelity import measure
    from tests.memory.mnemonic_env import BagOfWordsEmbedder
    from tests.memory.test_mnemonic_corpus_live import close, judged
    from zylch.llm.usage import current_call_site
    from zylch.memory.mnemonic import source_fidelity
    from zylch.services.preparation import preparation_run
    import model_table_edges as edges

    case = "corroborated_same_person"
    rules = common.requirements()["roles"]
    queries = []
    for supported in (True, False):
        root = tmp_path / str(supported)
        with pytest.MonkeyPatch.context() as mp:
            clock = Mock(wraps=datetime)
            clock.now.return_value = datetime(2026, 1, 1, tzinfo=timezone.utc)
            mp.setattr(ingestion_env, "datetime", clock)
            runner = env.Runner(
                mp, root, env.Transport(dry=True), env.DRY_SECRET, BagOfWordsEmbedder()
            )
            runner.case_ids = [case]
            runner.start(runner.case_ids)
            native_worker = env.Transport.worker

            def worker(*args):
                worker = native_worker(*args)
                wire = worker.decision_client._client.messages.create
                normal = wire.side_effect

                def answer(**query):
                    if current_call_site() == source_fidelity.CALL_SITE:
                        queries.append(query["messages"])
                        if not supported:
                            return provider.text_response(
                                runner.profile.arm, '{"issue":"Uncertain detail"}'
                            )
                    elif len(query["messages"]) > 1:
                        return provider.text_response(
                            runner.profile.arm, '{"action":"REVIEW","reason":"Uncertain detail"}'
                        )
                    return normal(**query)

                wire.side_effect = answer
                return worker

            mp.setattr(env.Transport, "worker", worker)
            try:
                with preparation_run(runner.profile.owner, explicit=True):
                    row = judged(runner, case)
                runner.checks = {"source_fidelity": measure(runner)}
                manifest = record.manifest_for(runner)
                (root / "measurement-results.jsonl").write_text(json.dumps(row) + "\n")
                path = edges._rehearsal(root, manifest)
                rows = [r for r in derive.corpus_rows(path, {}, rules) if r["case_id"] == case]
                assert {r["role"] for r in rows} == set(derive.CORPUS_MAP)
                for r in rows:
                    assert r["scoring"]["label_match"] is supported
                    assert (r["case_set_sha256"], r["prompt_sha256"]) == derive.current_hashes(
                        r["role"]
                    )
                    assert r["case_set_sha256"] != manifest["incidents_sha256"]
            finally:
                close()
    assert len(queries) == 2 and queries[0] == queries[1]
