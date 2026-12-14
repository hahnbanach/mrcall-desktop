"""Offline R5 release receipts and adversarial evidence checks."""

import copy
import json
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import measurement_provenance as provenance
import measurement_publication_receipts as receipts


@pytest.fixture
def history():
    repo = provenance.common.ENGINE.parent
    meta = json.loads((receipts.ARCHIVES / "runs.json").read_bytes())
    original = json.loads(provenance.git(repo, "show", receipts.PUBLICATION + "^:v1/results.json"))
    fixtures = {
        m["fixture_revision"]: receipts.source_fixture(repo, m["fixture_revision"], provenance.git)
        for m in meta
    }
    ledger = json.loads(provenance.git(repo, "show", receipts.PUBLICATION + ":v1/ledger.json"))
    ledgers = receipts.unique(ledger["months"]["2026-12"], "run")
    runs = {m["ledger_run"] for m in meta}
    entries = {
        (r["run"], r["model"]): r
        for r in original["results"]
        if r["role"] == "CHAT" and r["run"] in runs
    }
    return meta, fixtures, ledgers, entries


@pytest.mark.parametrize(
    "damage", ["score", "missing", "extra", "charge", "lineage", "recovered_case"]
)
def test_reconstruction_rejects_substitutions(history, damage):
    meta, fixtures, ledgers, entries = history
    run, model = meta[-1]["ledger_run"], "google/gemini-3.5-flash-lite"
    entry = entries[run, model]
    if damage == "score":
        entry["result"]["passes"] += 1
    elif damage == "missing":
        del entries[run, model]
    elif damage == "extra":
        entries["wrong", model] = copy.deepcopy(entry)
    elif damage == "charge":
        next(r for r in ledgers[run]["calls"] if r["model"] == model)["spent_usd"] = "0.001"
    elif damage == "lineage":
        entry["result"]["chat_recovery"]["sources"].pop()
    else:
        entry["result"]["chat_recovery"]["recovered_cases"] = ["chat-09"]
    with pytest.raises(ValueError, match="Invalid CHAT receipt"):
        receipts.recompute(entries, meta, fixtures, ledgers, receipts.ARCHIVES)


def test_absent_or_altered_artifact(tmp_path):
    meta = json.loads((receipts.ARCHIVES / "runs.json").read_bytes())[0]
    with pytest.raises(ValueError, match="missing source archive"):
        receipts.authenticated_reports(tmp_path, meta)
    path = tmp_path / f"{meta['github_run']}.zip"
    shutil.copyfile(receipts.ARCHIVES / path.name, path)
    with path.open("ab") as stream:
        stream.write(b"altered")
    with pytest.raises(ValueError, match="archive digest"):
        receipts.authenticated_reports(tmp_path, meta)


def test_duplicate_report_rejected():
    with pytest.raises(ValueError, match="duplicate model"):
        receipts.unique([{"model": "x"}, {"model": "x"}], "model")


@pytest.fixture
def mixed_journal():
    repo = provenance.common.ENGINE.parent

    def read(name):
        return json.loads(provenance.git(repo, "show", f"{receipts.R5_PREDECESSOR}:v1/{name}.json"))

    journal, ledger = read("results"), read("ledger")
    pair, cases = receipts.source_fixture(repo, receipts.R5_SOURCE, provenance.git)
    run = "2026-12-14T01:00:00Z"
    calls = []
    for i, model in enumerate(("moonshotai/kimi-k3", "anthropic/claude-sonnet-5.5")):
        at = f"2026-12-14T01:0{i + 1}:00Z"
        score = dict(journal["results"][0]["result"], passes=11, score=1.0)
        journal = receipts.results.add(journal, run, model, "CHAT", pair, at, score, cases)
        calls.append(
            dict(role="CHAT", kind="measure", model=model, at=at, spent_usd="0.5", bound_usd="2")
        )
    ledger["months"]["2026-12"].append(
        dict(
            run=run, calls=calls, settled_at="2026-12-14T01:05:00Z", spent_usd="1", reserved_usd="1"
        )
    )

    def get(root, verb, spec):
        if spec == "synthetic:v1/ledger.json":
            return json.dumps(ledger).encode()
        if spec == "synthetic^:v1/results.json":
            return json.dumps(journal).encode()
        return provenance.git(root, verb, spec)

    return repo, journal, ledger, get, read


def test_replay_one_whole_pair_after_preserving_failed_attempts(mixed_journal):
    repo, journal, ledger, get, read = mixed_journal
    req = provenance.common.requirements()
    with pytest.raises(ValueError, match="Ambiguous"):
        provenance.replay(read("measured"), journal, req)
    verified = receipts.verified_checkpoint(repo, "synthetic", journal, get)
    assert len(verified["results"]) == 2
    assert journal["results"][:2] == read("results")["results"]
    pool = {entry["model"] for entry in verified["results"]}
    derived = json.loads(provenance.replay(read("measured"), verified, req, read("table"), pool))
    assert receipts.measured.key(derived["roles"]["CHAT"]) == receipts.measured.key(
        verified["results"][0]
    )


@pytest.mark.parametrize(
    "damage",
    [
        "prefix",
        "prior_charge",
        "source",
        "count",
        "duplicate",
        "missing",
        "floor",
        "unsettled",
        "charge",
        "unknown",
        "identity",
        "ledger_total",
    ],
)
def test_mixed_journal_requires_exact_sources_and_settlements(mixed_journal, damage):
    repo, journal, ledger, get, read = mixed_journal
    entries = journal["results"]
    rows = ledger["months"]["2026-12"]
    if damage == "prefix":
        entries[0]["run"] = entries[1]["run"]
    elif damage == "prior_charge":
        rows[-2]["spent_usd"] = "0"
    elif damage == "source":
        entries[-1]["prompt_sha256"] = entries[0]["prompt_sha256"]
    elif damage == "count":
        entries[-1]["result"]["n"] = 10
    elif damage == "duplicate":
        entries.append(entries[-1])
    elif damage == "missing":
        entries.pop()
    elif damage == "floor":
        entries[-2]["result"].update(passes=10, score=0.909091)
    elif damage == "unsettled":
        rows[-1]["settled_at"] = None
    elif damage == "charge":
        rows[-1]["calls"][-1]["spent_usd"] = "3"
    elif damage == "unknown":
        for entry in entries[2:]:
            entry["prompt_sha256"] = "0" * 64
    elif damage == "identity":
        entries[-1]["case_ids"][0] = "unknown"
    else:
        rows[-1]["spent_usd"] = "0.75"
    for entry in entries[2:]:
        entry["case_binding"] = receipts.results.case_binding(entry)
    with pytest.raises(ValueError):
        receipts.verified_checkpoint(repo, "synthetic", journal, get)
