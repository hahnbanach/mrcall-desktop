"""One reviewed R5 publisher window. Preview uses no inference or protected writes."""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from decimal import ROUND_UP, Decimal
from pathlib import Path

import model_table_job as job

HEAD = "f2b8950cde9a7cbd09edd0985374e28999d45a22"
REF = "refs/heads/verify/memory-r5-dev75-recovery-20261214"
DAY = "2026-12-14"
MAXIMUM = Decimal("3.748600")
CAP = Decimal("20.341252")
MODELS = ("moonshotai/kimi-k3", "anthropic/claude-sonnet-5.5")
# Simulated settlements include margin over December 7 receipts. The publisher
# separately requires each native projection to fit the actual remaining cap.
ESTIMATES = dict(zip(MODELS, (Decimal("0.30"), Decimal("1.05"))))
PROJECTIONS = dict(zip(MODELS, (Decimal("0.1956692"), Decimal("1.304003"))))
SMOKES = ("xiaomi/mimo-v2.6-flash",)
EXPECTED_HASHES = {
    "MNEMONIC": [
        "e59f43e58ba7ae51c255b4cc8431983401f865a3f07a87f0971522745898a052",
        "9d4a1fdfe1f5fbb8e4f3876e602c24e3c729e05f7786f4d59a71a64164715d1b",
    ],
    "MEMORY_EXTRACT": [
        "e59f43e58ba7ae51c255b4cc8431983401f865a3f07a87f0971522745898a052",
        "352eaba92e38fd718125eb3572a6b429b6a4b35be57ba4498ebcb6b6f3f84cc1",
    ],
    "MEMORY_MERGE": [
        "e59f43e58ba7ae51c255b4cc8431983401f865a3f07a87f0971522745898a052",
        "5f0a3794f2b1e33c1d778ec8355eb8743af4a6b29bd32bd3958928de30cb81c5",
    ],
    "CHAT": [
        "66c5a5965d2f35c3917b08603e1fa2ffd5f98db53c6e1595a30d19a1cd14b461",
        "417811aff47c6b16e1714b05932894f863cdbfe58f39ce7f308e6202f41b69a8",
    ],
}
MEASURE = job.edges_of.Measurement


def release_hashes():
    engine = job.rm.ENGINE.resolve()
    sys.path.insert(0, str(engine))
    for name in ("tests", "zylch"):
        spec = importlib.util.find_spec(name)
        if (
            not spec
            or not spec.origin
            or Path(spec.origin).resolve() != engine / name / "__init__.py"
        ):
            raise SystemExit(f"The qualification reader {name} is outside this checkout.")
    roles = (*job.edges_of.common.CORPUS_ROLES, "CHAT")
    return {role: job.edges_of.dt.current_hashes(role) for role in roles}


def bind_hashes(measure_hashes, expected):
    def present(role):
        actual = measure_hashes(role)
        if role in expected and actual != expected[role]:
            raise RuntimeError(f"The exact current release identity is unavailable for {role}")
        return actual

    return present


def bind(data: Path):
    head = subprocess.check_output(["git", "-C", str(data), "rev-parse", "HEAD"], text=True).strip()
    if head != HEAD or subprocess.check_output(
        ["git", "-C", str(data), "status", "--porcelain", "--untracked-files=all"]
    ):
        raise SystemExit("Protected head changed. This window cannot dispatch.")
    files = job.edges_of.DataBranch(data).read()
    used = job.records.month_used(json.loads(files["ledger.json"]), DAY[:7])
    if CAP - used != MAXIMUM:
        raise SystemExit("The one-use cap and exact protected ledger do not reconcile.")
    return files


ARCHIVE_SHA = "97fb9899dbd041ff81c157804845332d81d3af9243df81477e06b2657ac5ace9"
SOURCE = dict(
    artifact_id=16739924555,
    github_run=49268054216,
    protected_head=HEAD,
    source_sha="dc4d9c8efbef656f930aba1d5086d6c638c45843",
)
INDEX = "openrouter_tau_bench_verified_airline_accuracy"


def recover(files, hashes):
    from measurement_chat_recovery import load

    archive = job.rm.ENGINE / "tests/fixtures/measurement/publications/2026-12-14/49268054216.zip"
    row = json.loads(files["ledger.json"])["months"]["2026-12"][-1]
    if (
        row["run"] != "2026-12-14T10:45:12Z"
        or not row["settled_at"]
        or row["spent_usd"] != row["reserved_usd"]
        or row["spent_usd"] != "0.2514"
    ):
        raise job.Failed("Missing settled CHAT receipt")
    (call,) = row["calls"]
    baseline = json.loads(files["measured.json"])["roles"]["CHAT"]["results"][MODELS[0]]
    if baseline["index"] != INDEX or baseline["index_score"] != 0.7485712857142858:
        raise job.Failed("Unexpected reference benchmark")
    prior = load(
        archive,
        ARCHIVE_SHA,
        SOURCE,
        MODELS[0],
        hashes["CHAT"],
        (INDEX, baseline["index_score"]),
        call,
        missing="chat-09",
    )
    if len(prior.rows) != 10 or any(
        r["scoring"] != dict(label_match=True, critical=False, bars_ok=True) for r in prior.rows
    ):
        raise job.Failed("Unverified original verdicts")
    return {MODELS[0]: prior}


def arm_bound(pool, role, model):
    if role != "CHAT" or model not in MODELS:
        raise job.Failed("Unexpected CHAT arm")
    return Decimal(2) - (pool[model].prior_spend if model in pool else Decimal(0))


def preview(files, raw, work, start, hashes, pool):
    req = json.loads(job.rm.REQUIREMENTS.read_bytes())
    baseline = json.loads(files["measured.json"])
    reference = req["reference"]
    roles = tuple(job.edges_of.common.CORPUS_ROLES)
    measure = MEASURE(work / "project", Decimal(2), reference)
    measure.chat_recovery = pool
    attempted = []
    smokes = []

    def smoke(model):
        smokes.append(model)
        return {"passed": True, "spent_usd": Decimal("0.01"), "detail": None}

    def predicted(role, model, scores):
        return measure.project(role, model, scores)

    def complete(role, model, scores, cap):
        amount = predicted(role, model, scores).quantize(Decimal("0.000001"), rounding=ROUND_UP)
        if not 0 < amount <= cap <= 2:
            raise RuntimeError("The complete projected arm does not fit its reservation")
        simulated = ESTIMATES.get(model, amount)
        if simulated > cap:
            raise RuntimeError("The estimated settlement exceeds its reservation")
        results, case_ids = {}, {}
        for scoped in roles if role in roles else (role,):
            held = baseline["roles"][scoped]["results"].get(model, {})
            good = model == reference or held.get("pass", False)
            case_ids[scoped] = job.edges_of.dt.current_case_ids(scoped)
            n = len(case_ids[scoped])
            results[scoped] = dict(
                n=n,
                passes=n if good else 0,
                score=float(good),
                complete=True,
                bars_ok=True,
                critical=False,
                index_score=scores.get(req["roles"][scoped]["index"]),
            )
        if model in pool:
            prior = pool[model]
            new = dict(
                prior.rows[0],
                case_id=prior.missing,
                mode=prior.mode,
                scoring=dict(label_match=True, critical=False, bars_ok=True),
            )
            results[role] = job.measured_of.aggregate(prior.combine([new]), case_ids[role])
        attempted.append(
            {
                "role": role,
                "model": model,
                "projection_usd": str(amount),
                "benchmark": scores.get(INDEX),
                "cases_to_dispatch": list(pool[model].remaining_cases)
                if model in pool
                else case_ids[role],
                "prior_spent_usd": str(pool[model].prior_spend) if model in pool else "0",
                "simulated_settlement_usd": str(simulated),
                "admitted_usd": str(cap),
            }
        )
        return {"results": results, "case_ids": case_ids, "spent_usd": simulated}

    def mock_push(updates, _message):
        files.update({key: value.encode() for key, value in updates.items()})

    def disabled(*_args):
        raise RuntimeError("The preview may not use native dispatch")

    edges = job.edges_of.Edges(
        read=lambda: dict(files),
        push=mock_push,
        sources=lambda _: raw,
        hashes=bind_hashes(measure.hashes, hashes),
        measurable=measure.measurable,
        smoke=smoke,
        measure=disabled,
        measure_bounded=complete,
        measurement_bound=lambda role, model: arm_bound(pool, role, model),
        project=predicted,
        preflight=lambda: None,
        verify_requests=job.edges_of.verify_requests,
        now=lambda: start,
    )
    summary = ReviewedWindow(edges, job.rm.ROLES, CAP, False, 90, required_smokes=None)()
    reference_count = sum(
        entry["role"] in roles and entry["model"] == reference for entry in attempted
    )
    measured = json.loads(files["measured.json"])["roles"]
    complete = all(
        job.measured_of.key(measured[role]) == tuple(key) for role, key in hashes.items()
    )
    eligible = (
        summary["code"] == 0
        and complete
        and tuple((a["role"], a["model"]) for a in attempted) == tuple(("CHAT", m) for m in MODELS)
        and tuple(smokes) in ((), SMOKES)
        and {k: list(v) for k, v in hashes.items()} == EXPECTED_HASHES
        and Decimal(str(summary["spend"]["reserved"])) <= MAXIMUM
    )
    report = {
        "mode": "zero_inference_projection",
        "protected_head": HEAD,
        "as_of": raw["read_at"],
        "monthly_cap_usd": str(CAP),
        "maximum_exposure_usd": str(MAXIMUM),
        "projection": summary.get("spend"),
        "live_release_identities": hashes,
        "phased_reference_count": reference_count,
        "simulated_release_inputs_current": complete,
        "would_publish_with_simulated_qualification": eligible,
        "problems": summary["problems"],
        "measurements": attempted,
        "smokes": smokes,
    }
    Path("r5-qualification-preview.json").write_text(json.dumps(report, indent=2) + "\n")
    if not eligible:
        raise SystemExit(
            "The full fresh projection does not permit publication. No inference sent."
        )

    return tuple(smokes)


class ReviewedWindow(job.Run):
    """Refuse unexpected work before the native ledger can reserve it."""

    def __init__(self, *args, required_smokes=None):
        super().__init__(*args)
        if required_smokes not in (None, (), SMOKES):
            raise job.Failed("Unreviewed metadata probe")
        # Only the simulated run may discover which reviewed probe is needed.
        self.required_smokes = required_smokes
        self.allowed_smokes = SMOKES if required_smokes is None else required_smokes

    def _blocked(self, check):
        sequence = {
            "smoke": [job.decide.Check("smoke", model) for model in self.allowed_smokes],
            "measure": [job.decide.Check("measure", model, "CHAT") for model in MODELS],
        }.get(check.kind, [])
        done = sum(call["kind"] == check.kind for call in self.s["calls"])
        if done >= len(sequence) or check != sequence[done]:
            raise job.Failed(f"Outside the reviewed window: {check}")
        if check.kind == "measure":
            if self.edges.measure_bounded is None:
                raise job.Failed("Unbounded measurements are disabled")
            key = (check.role, check.model)
            if key not in self.state["projected"]:
                self._project(check)
            if self.state["projected"].get(key) != PROJECTIONS[check.model]:
                raise job.Failed(f"Projection changed for {check}")
            if check.model == MODELS[1]:
                pair = tuple(EXPECTED_HASHES["CHAT"])
                stage = job.measured_of.staged(self.ctx["measured"], "CHAT", pair)
                ref = (stage or {}).get("results", {}).get(MODELS[0], {})
                if not (
                    ref.get("pass") is True
                    and ref.get("complete") is True
                    and ref.get("n") == ref.get("passes") == 11
                    and ref.get("critical") is False
                    and ref.get("bars_ok") is True
                    and job.measured_of.key(ref) == pair
                ):
                    raise job.Failed("The staged reference did not qualify")
        return super()._blocked(check)

    def _files(self, rec, snap, d):
        calls = self.s["calls"]
        for kind, expected in (("smoke", self.required_smokes), ("measure", MODELS)):
            if expected is None:
                continue
            if tuple(c["model"] for c in calls if c["kind"] == kind) != expected:
                raise job.Failed("Incomplete reviewed sequence")
        chat = self.ctx["measured"]["roles"]["CHAT"]
        if job.measured_of.key(chat) != tuple(EXPECTED_HASHES["CHAT"]) or not all(
            chat["results"].get(model, {}).get("pass") for model in MODELS
        ):
            raise job.Failed("The reviewed CHAT pair did not qualify")
        for preset in d["presets"].values():
            for column in job.decide.COLUMNS:
                ranking = preset["roles"]["CHAT"][column]
                if not ranking or ranking[0]["id"] != MODELS[-1]:
                    raise job.Failed("The reviewed CHAT selection changed")
        return super()._files(rec, snap, d)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("preview", "paid"), required=True)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--fixture", type=Path, help="Local preview only")
    args = parser.parse_args()
    start = datetime.now(timezone.utc)
    if args.mode == "paid" and (
        args.fixture is not None
        or os.environ.get("GITHUB_EVENT_NAME") != "workflow_dispatch"
        or os.environ.get("GITHUB_REF") != REF
        or start.date().isoformat() != DAY
        or not 15 <= start.hour * 60 + start.minute < 22 * 60
    ):
        raise SystemExit("The paid window requires the reviewed ref, date and fresh metadata.")
    files = bind(args.data)
    hashes = release_hashes()
    req = json.loads(job.rm.REQUIREMENTS.read_bytes())
    raw = job.rm.read_sources(args.fixture, req)
    # Start the paid publisher's clock after the zero-inference preflight,
    # using the precise metadata just used to price every projected arm.
    pool = recover(files, hashes)
    required_smokes = preview(files, raw, args.work, start, hashes, pool)
    if args.mode == "preview":
        return 0
    bind(args.data)
    now = datetime.now(timezone.utc)
    if now.date().isoformat() != DAY or not 15 <= now.hour * 60 + now.minute < 22 * 60:
        raise SystemExit("The reviewed paid window has expired. No inference sent.")
    edges = job.edges_of.default(args.data, None, args.work, CAP)
    edges.hashes = bind_hashes(edges.hashes, hashes)
    edges.sources = lambda _: raw
    edges.measure_bounded.chat_recovery = pool
    edges.measurement_bound = lambda role, model: arm_bound(pool, role, model)
    summary = ReviewedWindow(edges, job.rm.ROLES, CAP, False, 90, required_smokes=required_smokes)()
    report = job.records.report(summary)
    Path("model-table-report.md").write_text(report, encoding="utf-8")
    print(report)
    return summary["code"]


if __name__ == "__main__":
    job.process.interrupt_on_terminate()
    raise SystemExit(main())
