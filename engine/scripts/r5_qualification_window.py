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


class Stage(job.Run):
    def _verify(self):
        for model in MODELS:
            source = self.pool[model]
            spec = self.ctx["by_id"][model]
            source.validate("live", self.ctx["hashes"]["CHAT"], spec["scores"])
            static = json.loads((job.rm.ROLES / "snapshot.json").read_bytes())
            direct = spec.get("direct_id")
            if direct and source.binding["prior_permaslug"] != self.ctx["coverage"].observed.slug(
                model
            ):
                raise RuntimeError("The direct model release changed")
            source.binding["metadata_sha256"] = self._fp(model)
            if not self._fp(model) or self._fp(model) != outcomes.fingerprint(
                static, model, direct
            ):
                raise RuntimeError("The live request metadata differ from the measured release")
            check = job.decide.Check("measure", model, "CHAT")
            self._project(check)
            reason = self._blocked(check)
            if reason:
                raise RuntimeError(reason)
            self._perform(check, "current native mailbox approval, unchanged verified CHAT rows")
            if ("CHAT", model) not in self.state["fresh"]:
                raise RuntimeError("The current CHAT case remains unscored")
            current = one(
                [
                    r
                    for r in self.results["results"]
                    if r["run"] == self.s["run"]
                    and r["role"] == "CHAT"
                    and r["model"] == model
                    and (r["case_set_sha256"], r["prompt_sha256"]) == HASHES
                ]
            )
            if model == MODELS[0] and (
                current["result"]["passes"] != 11
                or not current["result"]["bars_ok"]
                or current["result"]["critical"]
            ):
                raise RuntimeError("The live reference did not clear the unchanged release gate")
        return {"problems": []}

    def _finish(self, rec, snap, decision):
        self._settle_alone()
        if not self.s["problems"]:
            self.s.update(status="staged incremental CHAT checkpoints", code=0)


def execute(data, work, pool, files, raw, preview):
    edges = job.edges_of.default(data, None, work, CAP)
    measure = edges.measure_bounded
    measure.chat_recovery = pool

    def bound(role, model):
        if role != "CHAT" or model not in MODELS:
            raise RuntimeError("Unreviewed measurement")
        return Decimal(2) - pool[model].prior_spend

    def scoped(role, model, scores, cap):
        if not 0 < cap <= bound(role, model):
            raise RuntimeError("Invalid cumulative admission")
        if not preview:
            return measure(role, model, scores, cap)
        prior = pool[model]
        row = dict(
            prior.rows[0],
            case_id=prior.missing,
            mode="live",
            scoring=dict(label_match=True, critical=False, bars_ok=True),
        )
        ids = job.edges_of.dt.current_case_ids(role)
        combined = job.measured_of.aggregate(prior.combine([row]), ids)
        return dict(
            results={role: combined},
            case_ids={role: ids},
            spent_usd=measure.project(role, model, scores).quantize(Decimal("0.000001")),
        )

    def refuse(*_):
        raise RuntimeError("No extra smoke or full arm may dispatch")

    edges.smoke = edges.measure = refuse
    edges.measure_bounded = scoped
    edges.measurement_bound = bound
    edges.sources = lambda _: raw
    push = edges.push

    def write(updates, message):
        if not set(updates) <= {"ledger.json", "results.json"}:
            raise RuntimeError("Stage may only checkpoint and settle")
        if preview:
            files.update({k: v.encode() for k, v in updates.items()})
        else:
            push(updates, message)

    edges.push = write
    if preview:
        edges.read = lambda: dict(files)
        edges.preflight = lambda: None
    run = Stage(edges, job.rm.ROLES, CAP, False, 90)
    run.pool = pool
    summary = run()
    return dict(
        mode="zero-inference preview" if preview else "paid checkpoint",
        summary=summary,
        incremental_cases={m: pool[m].missing for m in MODELS},
        reusable_cases_for_publisher={
            m: dict(
                reusable=len(r.rows),
                remaining=list(r.remaining_cases),
                prior_spent_usd=str(r.prior_spend),
            )
            for m, r in pool.items()
        },
        original_costs={m: str(pool[m].prior_spend) for m in MODELS},
        maximum_additional_usd=str(MAXIMUM),
        protected_head=HEAD,
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=("preview", "paid"), required=True)
    for key in ("data", "archives", "work"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--fixture", type=Path)
    args = parser.parse_args()

    def admitted():
        return (
            os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch"
            and os.environ.get("GITHUB_REF") == REF
            and datetime.now(timezone.utc).date().isoformat() == DATE
            and not args.fixture
        )

    if args.mode == "paid" and not admitted():
        raise SystemExit("Admission requires this exact live manual window")
    files, pool = source_pool(args.data, args.archives)
    req = json.loads(job.rm.REQUIREMENTS.read_bytes())
    raw = job.rm.read_sources(args.fixture, req)
    receipt = execute(args.data, args.work, pool, dict(files), raw, True)
    Path("r5-qualification-preview.json").write_text(json.dumps(receipt, indent=2))
    if receipt["summary"]["code"] or args.mode == "preview":
        return receipt["summary"]["code"]
    if not admitted():
        raise SystemExit("Window expired")
    files, pool = source_pool(args.data, args.archives)
    receipt = execute(args.data, args.work, pool, files, raw, False)
    Path("model-table-report.md").write_text(job.records.report(receipt["summary"]))
    return receipt["summary"]["code"]


if __name__ == "__main__":
    job.process.interrupt_on_terminate()
    raise SystemExit(main())
