"""Publish allow-listed CHAT outcomes and account for interrupted attempts."""

import argparse
import json
from pathlib import Path

import measurement_common as common
from measurement_ledger import Ledger, LedgerCorrupt
from resolve_models import write_atomically


def attempt(arms, hashes, dry, cap):
    return {
        "mode": "scripted" if dry else "live",
        "route": "openrouter",
        "arms": sorted(arms),
        "case_set_sha256": hashes[0],
        "prompt_sha256": hashes[1],
        "cap_micro_usd": int(cap * 1_000_000),
    }


def bind(directory, run, dry, cap):
    path = directory / "chat-attempt.json"
    hashes = (run.requests["case_set_sha256"], run.requests["prompt_sha256"])
    manifest = attempt([a["id"] for a in run.arms], hashes, dry, cap)
    if path.exists():
        if json.loads(path.read_bytes()) != manifest:
            raise ValueError("Refusing to reuse a different CHAT assessment attempt")
    elif any((directory / name).exists() for name in ("results.jsonl", "ledger.jsonl")):
        raise ValueError("Existing CHAT evidence lacks an attempt binding")
    else:
        write_atomically(path, json.dumps(manifest), durable=True)


def _outcome(row, manifest, cases):
    if (
        row["arm"] not in manifest["arms"]
        or row["role"] != "CHAT"
        or row.get("mode") != manifest["mode"]
        or row["case_id"] not in cases
        or any(row[k] != manifest[k] for k in ("case_set_sha256", "prompt_sha256"))
    ):
        raise ValueError("Unbound CHAT evidence")
    status = row["status"]
    if status not in {
        "scored",
        "cap",
        "refused",
        "denied",
        "interrupted",
        "skipped",
        "error",
        "unpriced",
    }:
        raise ValueError("Unknown CHAT case status")
    outcome = {k: row[k] for k in ("arm", "case_id", "repetition", "attempt", "status")}
    outcome["case_sha256"] = cases[row["case_id"]]
    if failure := row.get("failure"):
        if (failure.get("phase") not in {"candidate", "judge_request", "judge_transport", "judge_response"}
                or failure.get("category") not in {"transport", "invalid_value", "exception", "local"}):
            raise ValueError("Unknown CHAT failure category")
        outcome["failure"] = {k: failure[k] for k in ("phase", "category")}
    if status == "scored":
        score = row["scoring"]
        outcome.update({k: score[k] for k in ("label_match", "critical", "bars_ok")})
        if any(
            type(v) is not bool for v in (score["label_match"], score["critical"], score["bars_ok"])
        ):
            raise ValueError("Invalid CHAT verdict")
        outcome["request_hashes"] = [d["request_sha256"] for d in row["dispatches"]]
        answer = row["answer"]
        outcome["answer_sha256"] = common.sha256_hex(common.canonical(answer.get("text")))
        assessment = answer.get("deadline_assessment") or answer.get("rule_assessment")
        if assessment:
            outcome["assessment"] = {
                k: assessment[k]
                for k in (
                    "model",
                    "transport",
                    "request_sha256",
                    "criterion_sha256",
                    "matched",
                    "intent",
                )
            }
    return outcome


def _outcomes(directory, manifest, issues):
    cases = {
        c["id"]: common.sha256_hex(common.canonical(c))
        for c in common.load_document("CHAT")["cases"]
    }
    results = directory / "results.jsonl"
    if results.exists():
        with results.open("rb") as stream:
            for line in stream:
                if not line.endswith(b"\n"):
                    issues.add("incomplete_result_row")
                    break
                try:
                    yield _outcome(json.loads(line), manifest, cases)
                except (ValueError, KeyError, TypeError, AttributeError):
                    issues.add("unusable_result_row")


def collect(path):
    directory = path.parent
    issues = set()
    manifest = {}
    try:
        record = json.loads(path.read_bytes())
        required = ("mode", "route", "arms", "case_set_sha256", "prompt_sha256", "cap_micro_usd")
        if (
            record["mode"] not in ("live", "scripted")
            or record["route"] != "openrouter"
            or not isinstance(record["arms"], list)
            or not record["arms"]
            or not all(isinstance(arm, str) for arm in record["arms"])
            or type(record["cap_micro_usd"]) is not int
            or record["cap_micro_usd"] <= 0
        ):
            raise ValueError("Invalid CHAT attempt")
        manifest = {k: record[k] for k in required}
    except (OSError, ValueError, KeyError, TypeError):
        issues.add("unreadable_attempt")
    outcomes = []
    if manifest:
        try:
            outcomes.extend(_outcomes(directory, manifest, issues))
        except OSError:
            issues.add("unreadable_results")
    cap = manifest.get("cap_micro_usd")
    try:
        ledger = Ledger(directory / "ledger.jsonl", 0)
        if not ledger.rows():
            completion = directory / "chat-exit.json"
            code = json.loads(completion.read_bytes()) if completion.exists() else None
            if type(code) is not int or code != 3:
                raise LedgerCorrupt("No dispatch journal or verified cap refusal")
        accounting = ledger.totals()
        settled = {r["id"] for r in ledger.rows() if r["event"] == "settle"}
        open_intents = [
            {k: r[k] for k in ("cell", "model", "attempt", "dispatch", "bound_micro_usd")}
            for r in ledger.rows()
            if r["event"] == "intent" and r["id"] not in settled
        ]
    except (LedgerCorrupt, OSError, ValueError, KeyError, TypeError, AttributeError):
        issues.add("unavailable_dispatch_accounting")
        accounting = {"unresolved_admission_bound": cap}
        open_intents = None
    source = directory / "chat-recovery.json"
    recovery = {}
    if source.exists():
        try:
            prior = json.loads(source.read_bytes())
            recovery["prior_artifact_id"] = int(prior["artifact_id"])
            recovery["prior_zip_sha256"] = prior["zip_sha256"]
            if len(bytes.fromhex(recovery["prior_zip_sha256"])) != 32:
                raise ValueError("Invalid prior digest")
        except (ValueError, KeyError, TypeError, OSError):
            issues.add("unusable_prior_binding")
            recovery = {}
    return {
        **manifest, **recovery,
        "run": directory.parent.name,
        "measurement": directory.name,
        "outcomes": outcomes,
        "accounting_micro_usd": accounting,
        "open_intents": open_intents,
        "issues": sorted(issues),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("work", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    reports = [collect(p) for p in sorted(args.work.glob("run-*/measure-*/chat-attempt.json"))]
    write_atomically(args.output, json.dumps(reports, indent=2) + "\n", durable=True)
