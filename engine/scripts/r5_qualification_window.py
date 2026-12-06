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

HEAD = "fe732b0a6ff61232b495d3c5e070ab9688809ca8"
REF = "refs/heads/verify/memory-r5-phased-qualification-20261206"
DAY = "2026-12-06"
CAP = Decimal("17.05")
MAXIMUM = Decimal("7.713556")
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
                good = model in {"z-ai/glm-5.3", "anthropic/claude-sonnet-5"}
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
        smoke=lambda _: {"passed": True, "spent_usd": Decimal("0.01"), "detail": None},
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
    eligible = summary["code"] == 0 and reference_count == 1 and complete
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
