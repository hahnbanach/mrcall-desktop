"""One reviewed R5 publisher window. Preview uses no inference or protected writes."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from decimal import ROUND_UP, Decimal
from pathlib import Path

import model_table_job as job

HEAD = "6282dea4a3fad8d2819e60d688691eb925d43cae"
REF = "refs/heads/verify/memory-r5-chat-qualification-20261207"
DAY = "2026-12-07"
CAP = Decimal("22.118532")
MAXIMUM = Decimal("8.62")
MODELS = ('moonshotai/kimi-k3', 'anthropic/claude-sonnet-5.5', 'deepseek/deepseek-v4-pro', 'deepseek/deepseek-v4-pro-0813', 'google/gemini-3.5-flash-lite', 'xiaomi/mimo-v2.6-flash', 'inclusionai/ling-3.1-flash', 'z-ai/glm-5.3', 'anthropic/claude-sonnet-5')
EXPECTED_HASHES = {'MNEMONIC': ['e59f43e58ba7ae51c255b4cc8431983401f865a3f07a87f0971522745898a052', '9d4a1fdfe1f5fbb8e4f3876e602c24e3c729e05f7786f4d59a71a64164715d1b'], 'MEMORY_EXTRACT': ['e59f43e58ba7ae51c255b4cc8431983401f865a3f07a87f0971522745898a052', '352eaba92e38fd718125eb3572a6b429b6a4b35be57ba4498ebcb6b6f3f84cc1'], 'MEMORY_MERGE': ['e59f43e58ba7ae51c255b4cc8431983401f865a3f07a87f0971522745898a052', '5f0a3794f2b1e33c1d778ec8355eb8743af4a6b29bd32bd3958928de30cb81c5'], 'CHAT': ['9d1ee8a9625c74a5452a0a791a50bed513cf3fab72f1e0838796bffbef5b5784', 'afcac9112085b5653fcdef3e018de7001e6508344ab083034b064addaa81220b']}
MEASURE = job.edges_of.Measurement


def release_hashes():
    engine = job.rm.ENGINE.resolve()
    sys.path.insert(0, str(engine))
    import tests
    import zylch

    if (
        Path(tests.__file__).resolve().parent != engine / "tests"
        or Path(zylch.__file__).resolve().parent != engine / "zylch"
    ):
        raise SystemExit(
            "The current checkout's engine and qualification readers are not loaded."
        )
    roles = (*job.edges_of.common.CORPUS_ROLES, "CHAT")
    return {role: job.edges_of.dt.current_hashes(role) for role in roles}


def bind_hashes(measure_hashes, expected):
    def present(role):
        actual = measure_hashes(role)
        if role in expected and actual != expected[role]:
            raise RuntimeError(
                f"The exact current release identity is unavailable for {role}"
            )
        return actual

    return present


def bind(data: Path):
    head = subprocess.check_output(
        ["git", "-C", str(data), "rev-parse", "HEAD"], text=True
    ).strip()
    if head != HEAD:
        raise SystemExit("Protected head changed. This window cannot dispatch.")
    files = job.edges_of.DataBranch(data).read()
    used = job.records.month_used(json.loads(files["ledger.json"]), DAY[:7])
    if CAP - used != MAXIMUM:
        raise SystemExit("The one-use cap and exact protected ledger do not reconcile.")
    return files


def preview(files, raw, work, start, hashes):
    req = json.loads(job.rm.REQUIREMENTS.read_bytes())
    baseline = json.loads(files["measured.json"])
    reference = req["reference"]
    roles = tuple(job.edges_of.common.CORPUS_ROLES)
    measure = MEASURE(work / "project", Decimal(2), reference, dry=True)
    attempted = []
    smokes = []

    def smoke(model):
        smokes.append(model)
        return {"passed": True, "spent_usd": Decimal("0.01"), "detail": None}

    def predicted(role, model, scores):
        return measure.project(role, model, scores)

    def complete(role, model, scores, cap):
        amount = predicted(role, model, scores).quantize(
            Decimal("0.000001"), rounding=ROUND_UP
        )
        if not 0 < amount <= cap <= 2:
            raise RuntimeError(
                "The complete projected arm does not fit its reservation"
            )
        results, case_ids = {}, {}
        for scoped in roles if role in roles else (role,):
            held = baseline["roles"][scoped]["results"].get(model, {})
            good = model == reference or held.get("pass", False)
            if scoped == "CHAT":
                good = model == reference or model in {"z-ai/glm-5.3", "anthropic/claude-sonnet-5"}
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
        attempted.append({"role": role, "model": model, "projection_usd": str(amount)})
        return {"results": results, "case_ids": case_ids, "spent_usd": amount}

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
        project=predicted,
        preflight=lambda: None,
        verify_requests=job.edges_of.verify_requests,
        now=lambda: start,
    )
    summary = job.Run(edges, job.rm.ROLES, CAP, False, 90)()
    reference_count = sum(
        entry["role"] in roles and entry["model"] == reference for entry in attempted
    )
    measured = json.loads(files["measured.json"])["roles"]
    complete = all(
        job.measured_of.key(measured[role]) == tuple(key)
        for role, key in hashes.items()
    )
    eligible = (
        summary["code"] == 0 and complete
        and tuple((a["role"], a["model"]) for a in attempted) == tuple(("CHAT", m) for m in MODELS)
        and all(m in MODELS for m in smokes)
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
    Path("r5-qualification-preview.json").write_text(
        json.dumps(report, indent=2) + "\n"
    )
    if not eligible:
        raise SystemExit(
            "The full fresh projection does not permit publication. No inference sent."
        )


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
    ):
        raise SystemExit(
            "The paid window requires the reviewed ref, date and fresh metadata."
        )
    files = bind(args.data)
    hashes = release_hashes()
    job.deadline_of.K3_CORPUS_PRIMARY_MINUTES = 45
    job.deadline_of.K3_CORPUS_LIMIT_MINUTES = 80
    req = json.loads(job.rm.REQUIREMENTS.read_bytes())
    raw = job.rm.read_sources(args.fixture, req)
    # Start the paid publisher's clock after the zero-inference preflight,
    # using the precise metadata just used to price every projected arm.
    preview(files, raw, args.work, start, hashes)
    if args.mode == "preview":
        return 0
    bind(args.data)
    if datetime.now(timezone.utc).date().isoformat() != DAY:
        raise SystemExit("The reviewed paid window has expired. No inference sent.")
    edges = job.edges_of.default(args.data, None, args.work, CAP)
    edges.hashes = bind_hashes(edges.hashes, hashes)
    edges.sources = lambda _: raw
    bounded = edges.measure_bounded
    allowed = iter(MODELS)

    def scoped(role, model, scores, cap):
        if role != "CHAT" or model != next(allowed, None) or cap > 2:
            raise RuntimeError("The live measurement is outside the reviewed CHAT sequence")
        return bounded(role, model, scores, cap)

    edges.measure_bounded = scoped
    original_smoke = edges.smoke

    def scoped_smoke(model):
        if model not in MODELS:
            raise RuntimeError("The live smoke is outside the reviewed model set")
        return original_smoke(model)

    edges.smoke = scoped_smoke
    job.MONTHLY_CAP_USD = CAP
    return job.main(
        [
            "--data",
            str(args.data),
            "--work",
            str(args.work),
            "--monthly-cap-usd",
            str(CAP),
            "--deadline-minutes",
            "90",
        ],
        edges=edges,
    )


if __name__ == "__main__":
    job.process.interrupt_on_terminate()
    raise SystemExit(main())
