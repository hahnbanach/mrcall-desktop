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
