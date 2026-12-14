"""Offline R5 release receipts and adversarial evidence checks."""

import copy
import hashlib
import json
import shutil
import sys
import zipfile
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


def archive(directory, run, reports):
    path = directory / f"{run}.zip"
    with zipfile.ZipFile(path, "w") as out:
        out.writestr("chat-case-outcomes.json", json.dumps(reports))
    return hashlib.sha256(path.read_bytes()).hexdigest()


def report(pair, cases, model, number, cap, cost, prior=False):
    outcomes = []
    for cid, (digest, _) in cases.items():
        row = dict(arm=model, case_id=cid, case_sha256=digest, repetition=1, attempt=1)
        if prior and cid == "chat-09":
            row.update(status="error", failure={"phase": "candidate", "category": "exception"})
        else:
            row.update(
                status="scored",
                label_match=True,
                bars_ok=True,
                critical=False,
                request_hashes=["a" * 64, "b" * 64],
                answer_sha256="c" * 64,
            )
            if cid in receipts.R5_CRITERIA:
                row["assessment"] = dict(
                    model="openai/gpt-4o-2024-11-20",
                    transport="openrouter",
                    request_sha256="d" * 64,
                    criterion_sha256=receipts.R5_CRITERIA[cid],
                    matched=True,
                    intent=f"CHAT|{model}|{cid}|r1#d1",
                )
        outcomes.append(row)
    return dict(
        arms=[model],
        mode="live",
        route="openrouter",
        case_set_sha256=pair[0],
        prompt_sha256=pair[1],
        run="prior" if prior else "new",
        measurement=f"measure-{number}",
        outcomes=outcomes,
        cap_micro_usd=cap,
        issues=[],
        open_intents=[],
        accounting_micro_usd=dict(receipts=cost, bounds_for_missing_receipts=0, open_intents=0),
    )


@pytest.fixture
def mixed_journal(tmp_path, monkeypatch):
    repo = provenance.common.ENGINE.parent
    monkeypatch.setattr(receipts, "R5_PUBLICATION", "synthetic")
    monkeypatch.setattr(receipts, "R5_ARCHIVES", tmp_path)

    def read(name):
        return json.loads(provenance.git(repo, "show", f"{receipts.R5_PREDECESSOR}:v1/{name}.json"))

    journal, ledger = read("results"), read("ledger")
    pair, cases = receipts.source_fixture(repo, receipts.R5_SOURCE, provenance.git)
    k3, sonnet = receipts.R5_REFERENCE, receipts.R5_SONNET
    prior = report(pair, cases, k3, 1, 2000000, 251400, prior=True)
    new = report(pair, {"chat-09": cases["chat-09"]}, k3, 1, 1748600, 500000)
    full = report(pair, cases, sonnet, 2, 2000000, 500000)
    run = "2026-12-14T11:00:00Z"
    first = dict(
        github_run=49268054216,
        artifact_id=16739924555,
        fixture_revision=receipts.R5_SOURCE,
        workflow_revision="dc4d9c8efbef656f930aba1d5086d6c638c45843",
        ledger_run=ledger["months"]["2026-12"][-1]["run"],
    )
    last = dict(
        github_run=49268054217,
        artifact_id=16739924556,
        fixture_revision=receipts.R5_SOURCE,
        workflow_revision=receipts.R5_WORKFLOW,
        ledger_run=run,
    )
    recovery = dict(
        github_run=first["github_run"],
        artifact_id=first["artifact_id"],
        protected_head=receipts.R5_PREDECESSOR,
        source_sha=first["workflow_revision"],
        run=prior["run"],
        measurement=prior["measurement"],
        model=k3,
        index=receipts.R5_INDEX,
        index_score=0.7485712857142858,
        prior_spent_usd="0.2514",
        recovered_case="chat-09",
        new_run=new["run"],
        new_measurement=new["measurement"],
        new_spent_usd="0.5",
    )
    calls = []
    for i, model in enumerate((k3, sonnet)):
        at = f"2026-12-14T11:0{i + 1}:00Z"
        score = dict(journal["results"][0]["result"], passes=11, score=1.0)
        if model == k3:
            score.update(chat_recovery=recovery)
        else:
            score.update(index_score=0.788, model_permaslug=sonnet + "-20260928")
        journal = receipts.results.add(journal, run, model, "CHAT", pair, at, score, cases)
        calls.append(
            dict(
                role="CHAT",
                kind="measure",
                model=model,
                at=at,
                outcome="CHAT: passed",
                spent_usd="0.5",
                bound_usd="1.7486" if model == k3 else "2",
            )
        )
    ledger["months"]["2026-12"].append(
        dict(
            run=run, calls=calls, settled_at="2026-12-14T11:05:00Z", spent_usd="1", reserved_usd="1"
        )
    )

    def seal():
        first["zip_sha256"] = archive(tmp_path, first["github_run"], [prior])
        monkeypatch.setattr(receipts, "R5_PRIOR_SHA256", first["zip_sha256"])
        new.update(prior_artifact_id=first["artifact_id"], prior_zip_sha256=first["zip_sha256"])
        last["zip_sha256"] = archive(tmp_path, last["github_run"], [new, full])
        data = json.dumps([first, last]).encode()
        (tmp_path / "runs.json").write_bytes(data)
        monkeypatch.setattr(receipts, "R5_MANIFEST_SHA256", hashlib.sha256(data).hexdigest())
        entry = journal["results"][-2]
        entry["result"]["chat_recovery"]["zip_sha256"] = first["zip_sha256"]
        entry["case_binding"] = receipts.results.case_binding(entry)

    seal()

    def get(root, verb, spec):
        if spec == "synthetic:v1/ledger.json":
            return json.dumps(ledger).encode()
        if spec == "synthetic^:v1/results.json":
            return json.dumps(journal).encode()
        return provenance.git(root, verb, spec)

    return repo, journal, ledger, get, read, (prior, new, full, seal)


def test_replay_one_whole_pair_after_preserving_failed_attempts(mixed_journal):
    repo, journal, ledger, get, read, _ = mixed_journal
    req = provenance.common.requirements()
    with pytest.raises(ValueError, match="Ambiguous"):
        provenance.replay(read("measured"), journal, req, validated_recovery=True)
    verified = receipts.verified_checkpoint(repo, "synthetic", journal, get)
    with pytest.raises(ValueError, match="Invalid measurement"):
        provenance.replay(read("measured"), verified, req)
    assert len(verified["results"]) == 2
    assert journal["results"][:2] == read("results")["results"]
    pool = {entry["model"] for entry in verified["results"]}
    derived = json.loads(
        provenance.replay(
            read("measured"), verified, req, read("table"), pool, validated_recovery=True
        )
    )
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
        "cumulative_bound",
        "sonnet_bound",
        "benchmark",
        "sonnet_benchmark",
        "wrong_source",
        "new_source",
        "prior_measurement",
        "charge_binding",
        "recovered_case",
        "sonnet_recovery",
        "smuggled_work",
    ],
)
def test_mixed_journal_requires_exact_sources_and_settlements(mixed_journal, damage):
    repo, journal, ledger, get, read, _ = mixed_journal
    entries = journal["results"]
    rows = ledger["months"]["2026-12"]
    recovery = entries[-2]["result"]["chat_recovery"]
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
    elif damage == "cumulative_bound":
        rows[-1]["calls"][0]["bound_usd"] = "1.748601"
    elif damage == "sonnet_bound":
        rows[-1]["calls"][1]["bound_usd"] = "2.000001"
    elif damage == "benchmark":
        recovery["index_score"] = entries[-2]["result"]["index_score"] = 0.75
    elif damage == "sonnet_benchmark":
        entries[-1]["result"]["index_score"] = 0.8
    elif damage == "wrong_source":
        recovery["source_sha"] = receipts.R5_SOURCE
    elif damage == "new_source":
        recovery["new_source_sha"] = receipts.R5_WORKFLOW
    elif damage == "prior_measurement":
        recovery["measurement"] = "measure-other"
    elif damage == "charge_binding":
        recovery["prior_spent_usd"] = "0.251401"
    elif damage == "recovered_case":
        recovery["recovered_case"] = "chat-04"
    elif damage == "sonnet_recovery":
        entries[-1]["result"]["chat_recovery"] = recovery
    elif damage == "smuggled_work":
        rows[-1]["calls"].append(dict(rows[-1]["calls"][0], role="TASK_SOLVE"))
    else:
        rows[-1]["spent_usd"] = "0.75"
    for entry in entries[2:]:
        entry["case_binding"] = receipts.results.case_binding(entry)
    with pytest.raises(ValueError):
        receipts.verified_checkpoint(repo, "synthetic", journal, get)


@pytest.mark.parametrize(
    "damage",
    [
        "failure",
        "failed_score",
        "repeat",
        "prior_answer",
        "missing_charge",
        "prior_case",
        "judgment",
        "accounting",
        "overlap",
        "sonnet_missing",
        "sonnet_score",
    ],
)
def test_r5_rejects_resealed_receipts(mixed_journal, damage):
    repo, journal, _, get, _, (prior, new, full, seal) = mixed_journal
    missing = next(row for row in prior["outcomes"] if row["case_id"] == "chat-09")
    if damage == "failure":
        missing["failure"]["phase"] = "judge_transport"
    elif damage == "failed_score":
        missing.update(new["outcomes"][0], label_match=False)
    elif damage == "repeat":
        new["outcomes"][0]["attempt"] = 2
    elif damage == "missing_charge":
        del new["accounting_micro_usd"]
    elif damage == "prior_answer":
        missing["answer_sha256"] = "a" * 64
    elif damage == "prior_case":
        prior["outcomes"][0]["case_sha256"] = "a" * 64
    elif damage == "judgment":
        new["outcomes"][0]["assessment"]["matched"] = False
    elif damage == "accounting":
        new["accounting_micro_usd"]["receipts"] -= 1
    elif damage == "overlap":
        new["outcomes"].append(prior["outcomes"][0])
    elif damage == "sonnet_missing":
        full["outcomes"].pop()
    else:
        full["outcomes"][0]["label_match"] = False
    seal()
    with pytest.raises(ValueError, match="Invalid CHAT receipt"):
        receipts.verified_checkpoint(repo, "synthetic", journal, get)


def test_r5_requires_exact_publication_and_manifest(mixed_journal, tmp_path, monkeypatch):
    repo, journal, _, get, _, _ = mixed_journal
    with pytest.raises(ValueError, match="unverified CHAT publication"):
        receipts.verified_checkpoint(repo, "unknown", journal, get)
    with monkeypatch.context() as altered:
        altered.setattr(receipts, "R5_PRIOR_SHA256", "0" * 64)
        with pytest.raises(ValueError, match="R5 publication sources"):
            receipts.verified_checkpoint(repo, "synthetic", journal, get)
    with (tmp_path / "runs.json").open("ab") as stream:
        stream.write(b" ")
    with pytest.raises(ValueError, match="R5 manifest digest"):
        receipts.verified_checkpoint(repo, "synthetic", journal, get)
    monkeypatch.setattr(receipts, "R5_PUBLICATION", None)
    with pytest.raises(ValueError, match="unverified CHAT publication"):
        receipts.verified_checkpoint(repo, "synthetic", journal, get)
