"""One-use R5 native draft qualification. Only the two incremental checkpoints may be written."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import model_table_job as job
import model_table_outcomes as outcomes

sys.path.insert(0, str(job.rm.ENGINE.resolve()))
from measurement_chat_migration import attest_source, migrate

REPO = job.rm.ENGINE.parent
HEAD = "44c815ad068530634880121d155d8ff23c7dc48e"
BASE = "3cadf541630082393948d12143fca0f7d78fcd80"
REF = "refs/heads/verify/memory-r5-grounded-draft-20261207"
DATE = "2026-12-07"
MODELS = ("moonshotai/kimi-k3", "anthropic/claude-sonnet-5.5")
PRIOR = (
    (
        47862660976,
        16081390260,
        "214a4d4c29ae001b9e8d0d45470ad7916586f3845d3c570e3b1549d6e1f40d1a",
        "2026-12-07T16:09:40Z",
    ),
    (
        47867453332,
        16081252321,
        "dc0dba274be1e56815969575e7000ea1c6c7ebbe863016dd6d34ad3a5044a64e",
        "2026-12-07T16:32:24Z",
    ),
)
HASHES = (
    "f308ab6a8007eebaf14bcd519906f0d8795a66488be601dbe953c7355ba8c2d8",
    "afcac9112085b5653fcdef3e018de7001e6508344ab083034b064addaa81220b",
)
USED = Decimal("15.651674")
MAXIMUM = Decimal("2.847510")
CAP = USED + MAXIMUM


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args])


def one(rows):
    if len(rows) != 1:
        raise ValueError("Missing or repeated source identity")
    return rows[0]


PARTIAL = "anthropic/claude-sonnet-5"
RECOVERABLE = (
    *MODELS,
    "deepseek/deepseek-v4-pro",
    "deepseek/deepseek-v4-pro-0813",
    "google/gemini-3.5-flash-lite",
    "xiaomi/mimo-v2.6-flash",
    PARTIAL,
)
LAST = (
    47871275498,
    16082987904,
    "db3c9c6cd5fa86b21389084c18edfdb1bd54a9362d850fbcea9222d3f6f0dd84",
    "2026-12-07T16:51:05Z",
)
LAST_SOURCE = "271528360e9d41deb966b6f99688ebee04e715c2"


def source_pool(data, archives):
    if git(data, "rev-parse", "HEAD").decode().strip() != HEAD:
        raise ValueError("The protected ledger changed")
    files = job.edges_of.DataBranch(data).read()
    ledger = job.records.check_ledger(json.loads(files["ledger.json"]))
    if job.records.month_used(ledger, DATE[:7]) != USED:
        raise ValueError("The admission does not match the settled ledger")
    snapshots = job.edges_of.common

    def old(name):
        return git(REPO, "show", BASE + ":engine/tests/fixtures/measurement/CHAT/" + name + ".json")

    for asset in (
        "engine/zylch/llm/roles/snapshot.json",
        "engine/zylch/llm/roles/requirements.json",
        "engine/scripts/measurement_deadline_assessment.py",
    ):
        if (REPO / asset).read_bytes() != git(REPO, "show", BASE + ":" + asset):
            raise ValueError("The underlying runtime or deadline judge contract changed")
    old_cases, old_req = old("cases"), json.loads(old("requests"))
    source_hash = snapshots.sha256_hex(old_cases)
    if (
        source_hash != old_req["case_set_sha256"]
        or job.edges_of.dt.current_hashes("CHAT") != HASHES
    ):
        raise ValueError("Unexpected CHAT release identities")
    checkpoint_doc = json.loads(files["results.json"])
    sources = {}
    for model in RECOVERABLE:
        score_hash = (
            "3cd501697fb98ba55af6990690c60086f7b31acd44aff096d8f23f7efa04646a"
            if model == PARTIAL
            else source_hash
        )
        checkpoint = one(
            [
                r
                for r in checkpoint_doc["results"]
                if r["role"] == "CHAT"
                and r["model"] == model
                and r["case_set_sha256"] == score_hash
                and r["prompt_sha256"] == old_req["prompt_sha256"]
            ]
        )
        proven = []
        lineage = []
        inputs = (
            (PRIOR[1],)
            if model == PARTIAL
            else PRIOR[: 2 if model in (MODELS[1], "google/gemini-3.5-flash-lite") else 1]
        )
        for run, artifact, sha, stamp in inputs:
            settled = one([r for r in ledger["months"][DATE[:7]] if r["run"] == stamp])
            if not settled.get("settled_at") or Decimal(settled["spent_usd"]) != sum(
                Decimal(c["spent_usd"]) for c in settled["calls"]
            ):
                raise ValueError("Original run has outstanding liabilities")
            call = one(
                [r for r in settled["calls"] if r.get("model") == model and r.get("role") == "CHAT"]
            )
            rec = attest_source(
                archives / str(artifact), sha, model, call, (source_hash, old_req["prompt_sha256"])
            )
            proven.append(rec)
            lineage.append(
                dict(github_run=run, artifact_id=artifact, zip_sha256=sha, ledger_run=stamp)
            )
        if len(proven) > 1:
            prev = checkpoint["result"]["chat_recovery"]
            if (
                prev["zip_sha256"] != PRIOR[0][2]
                or proven[1][0].get("prior_zip_sha256") != PRIOR[0][2]
                or prev["new_measurement"] != proven[1][0]["measurement"]
            ):
                raise ValueError("Broken original recovery chain")
        binding = {
            **lineage[0],
            "new_source_sha": git(REPO, "rev-parse", "HEAD").decode().strip(),
            "prior_permaslug": checkpoint["result"].get("model_permaslug"),
            "sources": lineage,
            "protected_head": HEAD,
            "source_sha": BASE,
        }
        if model == PARTIAL and call["outcome"] != "not completed: CHAT: not every case was scored":
            raise ValueError("Missing authenticated incomplete CHAT charge")
        source = migrate(
            model,
            checkpoint,
            proven,
            json.loads(old_cases),
            old_req,
            binding,
            prior_incomplete=model == PARTIAL,
        )
        if model in MODELS:
            prev_root = LAST_SOURCE + ":engine/tests/fixtures/measurement/CHAT/"
            prior_bytes = git(REPO, "show", prev_root + "cases.json")
            prior_doc = json.loads(prior_bytes)
            prior_req = json.loads(git(REPO, "show", prev_root + "requests.json"))
            prior_hash = snapshots.sha256_hex(prior_bytes)
            if prior_req["case_set_sha256"] != prior_hash:
                raise ValueError("Prior staged fixture digest mismatch")
            previous = one(
                [
                    r
                    for r in checkpoint_doc["results"]
                    if r["role"] == "CHAT"
                    and r["model"] == model
                    and r["case_set_sha256"] == prior_hash
                ]
            )
            job.results_of.validate_cases(previous)
            run, aid, sha, stamp = LAST
            settled = one([r for r in ledger["months"][DATE[:7]] if r["run"] == stamp])
            if not settled.get("settled_at") or Decimal(settled["spent_usd"]) != sum(
                Decimal(c["spent_usd"]) for c in settled["calls"]
            ):
                raise ValueError("Unsettled staged ledger")
            call = one(
                [c for c in settled["calls"] if c.get("model") == model and c.get("role") == "CHAT"]
            )
            r, charge = attest_source(
                archives / str(aid), sha, model, call, (prior_hash, prior_req["prompt_sha256"])
            )
            row = one(r["outcomes"])
            recorded = previous["result"]["chat_recovery"]
            expected = one([c for c in prior_doc["cases"] if c["id"] == "chat-12"])
            if (
                r.get("prior_zip_sha256") != lineage[0]["zip_sha256"]
                or row["arm"] != model
                or row["case_id"] != "chat-12"
                or row["case_sha256"] != snapshots.sha256_hex(snapshots.canonical(expected))
                or row["repetition"] != 1
                or row["attempt"] != 1
                or row["status"] != "scored"
                or recorded["new_measurement"] != r["measurement"]
                or recorded["new_run"] != r["run"]
                or recorded["prior_case_binding"] != checkpoint["case_binding"]
                or recorded["sources"] != lineage
                or Decimal(recorded["prior_spent_usd"]) != source.prior_spend
                or Decimal(recorded["new_spent_usd"]) != charge
            ):
                raise ValueError("Unbound or unresolved prior staged case")
            flags = {k: row[k] for k in ("label_match", "critical", "bars_ok")}
            if any(type(v) is not bool for v in flags.values()):
                raise ValueError("Invalid superseded verdict")
            cast = dict(source.rows[0], case_id="chat-12", scoring=flags)
            combined = job.measured_of.aggregate([*source.rows, cast], checkpoint["case_ids"])
            if any(previous["result"][k] != v for k, v in combined.items()):
                raise ValueError("Prior staged aggregate differs from its authenticated outcomes")
            source.prior_spend += charge
            source.binding["sources"] = lineage + [
                dict(github_run=run, artifact_id=aid, zip_sha256=sha, ledger_run=stamp)
            ]
            source.binding.update(
                prior_spent_usd=str(source.prior_spend),
                superseded_case_binding=previous["case_binding"],
            )
        sources[model] = source
    return files, sources
