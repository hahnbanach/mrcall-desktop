"""One reviewed full native publisher window, with a zero-inference projection."""

import argparse
import hashlib
import io
import zipfile
import json
import os
from datetime import datetime, timezone
from decimal import Decimal, ROUND_UP
from functools import cache
from pathlib import Path
from tempfile import TemporaryDirectory

import model_table_outcomes as outcomes
import r5_grounded_stage as stage

job = stage.job
D = Decimal
HEAD = "331eac5c0cdb4c0032c46332b064d2214a0f678e"
REF = "refs/heads/verify/memory-r5-grounded-publisher-20261207"
RECEIPT_SHA = "91b265f889884ca2910da57bce87595df75d0487116b17c4259ee90f2b6cd9fd"
QUALIFIED = stage.MODELS
ARMS = stage.RECOVERABLE[2:-1]
USED = D("15.779817")
MAXIMUM = D("7.396883")
CAP = USED + MAXIMUM
verify_requests = cache(job.edges_of.verify_requests)
ASSETS = {
    "snapshot.json",
    "table.json",
    "measured.json",
    "direct-coverage.json",
    "results.json",
    "ledger.json",
}


def validate_sources(data, archives):
    if stage.git(data, "rev-parse", "HEAD").decode().strip() != HEAD:
        raise ValueError("Protected publication head changed")
    files = job.edges_of.DataBranch(data).read()
    with TemporaryDirectory() as work:
        prior = Path(work) / "prior"
        stage.git(data, "worktree", "add", "--detach", str(prior), stage.HEAD)
        try:
            old_files, pool = stage.source_pool(prior, archives)
        finally:
            stage.git(data, "worktree", "remove", str(prior))
    if any(old_files[k] != files[k] for k in ASSETS - {"ledger.json", "results.json"}):
        raise ValueError("An existing published input changed since the stage")
    ledger = job.records.check_ledger(json.loads(files["ledger.json"]))
    if job.records.month_used(ledger, stage.DATE[:7]) != USED:
        raise ValueError("Unreviewed monthly ledger")
    month = ledger["months"][stage.DATE[:7]]
    if any(not entry.get("settled_at") for entry in month):
        raise ValueError("An earlier reservation remains unsettled")
    prior = {
        m: sum(
            (
                D(c["spent_usd"])
                for e in month
                for c in e["calls"]
                if c.get("role") == "CHAT" and c["model"] == m
            ),
            D(0),
        )
        for m in ARMS
    }
    if sum(2 - v for v in prior.values()) != MAXIMUM:
        raise ValueError("Cumulative arm reservations differ from approved limits")
    latest = stage.one([e for e in month if e["run"] == "2026-12-07T17:02:03Z"])
    checkpoint = {}
    for model in QUALIFIED:
        source = pool.pop(model)
        call = stage.one([c for c in latest["calls"] if c["model"] == model])
        record, charge = stage.attest_source(
            archives / "16084601026", RECEIPT_SHA, model, call, stage.HASHES
        )
        current = stage.one(
            [
                r
                for r in json.loads(files["results.json"])["results"]
                if r["model"] == model
                and r["role"] == "CHAT"
                and (r["case_set_sha256"], r["prompt_sha256"]) == stage.HASHES
            ]
        )
        job.results_of.validate_cases(current)
        result = current["result"]
        proof = result["chat_recovery"]
        entry = stage.one(record["outcomes"])
        cid = source.remaining_cases[0]
        case = stage.one(
            [c for c in job.edges_of.common.load_document("CHAT")["cases"] if c["id"] == cid]
        )
        if (
            entry["case_id"] != cid
            or entry["case_sha256"]
            != job.edges_of.common.sha256_hex(job.edges_of.common.canonical(case))
            or entry["status"] != "scored"
            or entry["arm"] != model
            or entry["repetition"] != 1
            or entry["attempt"] != 1
            or current["run"] != latest["run"]
            or (proof["new_run"], proof["new_measurement"])
            != (record["run"], record["measurement"])
            or proof["sources"] != source.binding["sources"]
            or D(proof["new_spent_usd"]) != charge
            or D(proof["prior_spent_usd"]) != source.prior_spend
            or proof["new_source_sha"] != "1520c86495528e908703e24d8e702c5099712edf"
            or not proof["metadata_sha256"]
        ):
            raise ValueError("Unbound current qualified checkpoint")
        row = dict(
            source.rows[0],
            case_id=cid,
            mode="live",
            scoring={k: entry[k] for k in ("bars_ok", "critical", "label_match")},
        )
        rebuilt = job.measured_of.aggregate(source.combine([row]), current["case_ids"])
        if (
            any(result[k] != v for k, v in rebuilt.items())
            or rebuilt["passes"] != 11
            or not rebuilt["complete"]
            or rebuilt["critical"]
            or not rebuilt["bars_ok"]
        ):
            raise ValueError("Current checkpoint did not reproduce eleven passing cases")
        checkpoint[model] = current
    reports = {
        47862660976: (
            16080136588,
            "d766cf62861806a880edc4f10b4566036d1c2ac2fe4cabe2e2707882d4d32e1e",
        ),
        47867453332: (
            16081138711,
            "26b50cfcbca191fb1b825486d1c97931ead6f10a83405dea9cd9a0587f51b5e1",
        ),
    }
    for model, source in pool.items():
        smoke = stage.one(
            [
                r
                for r in json.loads(old_files["results.json"])["smokes"]
                if r["model"] == model and r["outcome"] == "passed"
            ]
        )
        fp = smoke["metadata_sha256"]
        for original in source.binding["sources"]:
            aid, digest = reports[original["github_run"]]
            blob = (archives / str(aid)).read_bytes()
            if hashlib.sha256(blob).hexdigest() != digest:
                raise ValueError("Unverified original metadata report")
            when = datetime.strptime(original["ledger_run"], outcomes.STAMP).replace(
                tzinfo=timezone.utc
            )
            smokes, _ = outcomes.live({"smokes": [smoke]}, when, lambda _: fp, {})
            with zipfile.ZipFile(io.BytesIO(blob)) as z:
                if z.namelist() != ["model-table-report.md"]:
                    raise ValueError("Unexpected original metadata report archive")
                lines = z.read("model-table-report.md").decode().splitlines()
            if (
                smokes.get(model, (None,))[0] != "passed"
                or f"- cached: {model}: {smokes[model][1]}" not in lines
            ):
                raise ValueError(
                    "The original live request metadata were not authenticated for " + model
                )
        source.binding["metadata_sha256"] = fp
        source.binding["metadata_smoke_at"] = smoke["at"]
    return files, pool, prior, checkpoint


class Publisher(job.Run):
    def _verify(self):
        for model in (*QUALIFIED, *self.pool):
            spec = self.ctx["by_id"].get(model)
            if not spec:
                if model in QUALIFIED:
                    raise RuntimeError("The qualified model left the live catalogue")
                continue
            result = self.checkpoint[model]["result"] if model in QUALIFIED else None
            source = self.pool.get(model)
            fp = self._fp(model)
            expected = (
                result["chat_recovery"]["metadata_sha256"]
                if result
                else source.binding["metadata_sha256"]
            )
            if not fp or fp != expected:
                raise RuntimeError("Published request metadata changed for " + model)
            if result:
                if (
                    fp != result["chat_recovery"]["metadata_sha256"]
                    or spec["scores"].get(result["index"]) != result["index_score"]
                ):
                    raise RuntimeError("Qualified checkpoint benchmark or metadata changed")
            else:
                source.validate("live", self.ctx["hashes"]["CHAT"], spec["scores"])
            slug = result.get("model_permaslug") if result else source.binding["prior_permaslug"]
            if spec.get("direct_id") and slug != self.ctx["coverage"].observed.slug(model):
                raise RuntimeError("The direct model release changed for " + model)
        return super()._verify()

    def _blocked(self, check):
        if check.kind in ("smoke", "measure"):
            if (
                check.kind != "measure"
                or check.role != "CHAT"
                or len(self.s["calls"]) >= len(ARMS)
                or check.model != ARMS[len(self.s["calls"])]
            ):
                raise RuntimeError("The live publisher requested an unreviewed admission")
        return super()._blocked(check)

    def _files(self, rec, snapshot, decision):
        if tuple(call["model"] for call in self.s["calls"]) != ARMS or any(
            not call["outcome"].startswith("CHAT: ") for call in self.s["calls"]
        ):
            raise RuntimeError("Missing complete reviewed measurement before publication")
        prior = self.results
        try:
            return self._checked_files(rec, snapshot, decision)
        except BaseException:
            self.results = prior
            raise

    def _checked_files(self, rec, snapshot, decision):
        updates, table = super()._files(rec, snapshot, decision)
        roles = self.ctx["measured"]["roles"]
        release = (*job.edges_of.common.CORPUS_ROLES, "CHAT")
        if any(job.measured_of.key(roles[r]) != job.edges_of.dt.current_hashes(r) for r in release):
            raise RuntimeError("The native assets do not match the reviewed release")
        old = json.loads(rec["published"]["measured.json"])["roles"]
        if any(roles[r] != v for r, v in old.items() if r not in release):
            raise RuntimeError("Unrelated measured evidence changed")
        if any(
            roles["CHAT"]["results"][m]["passes"] != 11 or not roles["CHAT"]["results"][m]["pass"]
            for m in QUALIFIED
        ):
            raise RuntimeError("The qualified current CHAT checkpoints were not published")
        presets = table["presets"]
        if set(presets) != {"balanced", "economy"} or any(
            len(p["roles"]) != 16 or not p["roles"]["CHAT"]["anthropic_ranking"]
            for p in presets.values()
        ):
            raise RuntimeError("Incomplete native role or direct CHAT coverage")
        model = QUALIFIED[1]
        spec = stage.one([c for c in self.ctx["pool"] if c["id"] == model])
        result = roles["CHAT"]["results"][model]
        observed = self.ctx["coverage"].observed
        airline = observed.observe_airline(observed.slug(model))
        if (
            not airline
            or airline["accuracy"] != result["index_score"]
            or airline["model_permaslug"] != result["model_permaslug"]
        ):
            raise RuntimeError(
                "Native selected CHAT candidate lacks a current matching airline benchmark"
            )
        for preset in presets.values():
            pick = preset["roles"]["CHAT"]["anthropic_ranking"][0]
            if (pick["id"], pick["direct_id"]) != (model, spec["direct_id"]):
                raise RuntimeError("Native direct CHAT head differs from the qualified candidate")
        self.direct_airline = airline
        return updates, table


def run(args, raw, preview, favorable, bound_data):
    files, pool, prior, checkpoint = bound_data
    memory = dict(files)
    edges = job.edges_of.default(args.data, None, args.work, CAP)
    measure = edges.measure_bounded
    measure.chat_recovery = pool
    edges.sources = lambda _: raw
    edges.verify_requests = verify_requests
    attempts = []

    def bound(role, model):
        if role != "CHAT" or model not in ARMS:
            raise RuntimeError("Unreviewed native publisher dispatch")
        return 2 - prior[model]

    def scoped(role, model, scores, cap):
        if not 0 < cap <= bound(role, model) or model in [a["model"] for a in attempts]:
            raise RuntimeError("Unexpected or duplicate dispatch")
        cases = job.edges_of.dt.current_case_ids(role)
        source = pool.get(model)
        missing = list(source.remaining_cases) if source else cases
        amount = measure.project(role, model, scores).quantize(D("0.000001"), rounding=ROUND_UP)
        attempts.append(
            dict(
                model=model,
                cases=missing,
                prior_usd=str(prior[model]),
                maximum_usd=str(bound(role, model)),
                projected_usd=str(amount),
            )
        )
        if not preview:
            return measure(role, model, scores, cap)
        index = job.edges_of.common.requirements()["roles"][role]["index"]
        rows = [
            dict(
                case_id=cid,
                arm=model,
                role=role,
                arm_score=scores.get(index),
                repetition=1,
                mode="live",
                status="scored",
                scoring=dict(label_match=favorable, bars_ok=True, critical=False),
                case_set_sha256=stage.HASHES[0],
                prompt_sha256=stage.HASHES[1],
            )
            for cid in missing
        ]
        combined = source.combine(rows) if source else rows
        return dict(
            results={role: job.measured_of.aggregate(combined, cases)},
            case_ids={role: cases},
            spent_usd=amount,
        )

    def refuse(*_):
        raise RuntimeError("Unexpected smoke or unbounded dispatch")

    edges.smoke = refuse
    edges.measure = refuse
    edges.measure_bounded = scoped
    edges.measurement_bound = bound
    if preview:
        edges.read = lambda: dict(memory)
        edges.push = lambda updates, _: memory.update({k: v.encode() for k, v in updates.items()})
        edges.preflight = lambda: None
    pub = Publisher(edges, job.rm.ROLES, CAP, False, 90)
    pub.pool = pool
    pub.checkpoint = checkpoint
    summary = pub()
    receipt = dict(
        mode="zero-inference" if preview else "paid",
        conditional_verdict="pass" if favorable else "fail",
        protected_head=HEAD,
        as_of=raw["read_at"],
        attempts=attempts,
        status=summary["status"],
        code=summary["code"],
        problems=summary["problems"],
        spend=summary.get("spend"),
        calls=summary["calls"],
        deferred=summary["deferred"],
    )
    if preview and summary["code"] == 0:
        table = json.loads(memory["table.json"])
        measured = json.loads(memory["measured.json"])
        sizes = {k: len(v["roles"]) for k, v in table["presets"].items()}
        receipt.update(
            presets=sizes,
            native_direct_airline=pub.direct_airline,
            direct_chat={
                k: v["roles"]["CHAT"]["anthropic_ranking"][0] for k, v in table["presets"].items()
            },
            release_hashes={
                k: job.measured_of.key(v)
                for k, v in measured["roles"].items()
                if k in (*job.edges_of.common.CORPUS_ROLES, "CHAT")
            },
            assets={k: hashlib.sha256(memory[k]).hexdigest() for k in sorted(ASSETS)},
        )
    return receipt


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=("preview", "paid"), required=True)
    for name in ("data", "archives", "work"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--fixture", type=Path)
    args = parser.parse_args()

    def admitted():
        return (
            not args.fixture
            and os.environ.get("GITHUB_REF") == REF
            and os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch"
            and datetime.now(timezone.utc).date().isoformat() == stage.DATE
        )

    if args.mode == "paid" and not admitted():
        raise SystemExit("Paid admission requires the reviewed ref, date and fresh metadata")
    bound_data = validate_sources(args.data, args.archives)
    raw = job.rm.read_sources(args.fixture, json.loads(job.rm.REQUIREMENTS.read_bytes()))
    projections = [run(args, raw, True, positive, bound_data) for positive in (True, False)]
    report = dict(
        mode="zero-inference", maximum_usd=str(MAXIMUM), month_cap=str(CAP), projections=projections
    )
    Path("r5-qualification-preview.json").write_text(json.dumps(report, indent=2))
    if any(p["code"] for p in projections):
        raise SystemExit("Full native projection did not publish")
    if args.mode == "preview":
        return 0
    if not admitted():
        raise SystemExit("Admission expired")
    receipt = run(args, raw, False, False, validate_sources(args.data, args.archives))
    Path("model-table-report.md").write_text(json.dumps(receipt, indent=2))
    return receipt["code"]


if __name__ == "__main__":
    job.process.interrupt_on_terminate()
    raise SystemExit(main())
