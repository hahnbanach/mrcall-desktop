"""Publish allow-listed CHAT outcomes and account for interrupted attempts."""

import argparse
import json
from pathlib import Path

import measurement_common as common
from measurement_ledger import Ledger, LedgerCorrupt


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
        path.write_text(json.dumps(manifest), encoding="utf-8")


def collect(path):
    directory = path.parent
    manifest = json.loads(path.read_bytes())
    cases = {
        c["id"]: common.sha256_hex(common.canonical(c))
        for c in common.load_document("CHAT")["cases"]
    }
    outcomes = []
    results = directory / "results.jsonl"
    if results.exists():
        with results.open("rb") as stream:
            for line in stream:
                if not line.endswith(b"\n"):
                    break
                row = json.loads(line)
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
                if status == "scored":
                    score = row["scoring"]
                    outcome.update({k: score[k] for k in ("label_match", "critical", "bars_ok")})
                    if any(
                        type(v) is not bool
                        for v in (score["label_match"], score["critical"], score["bars_ok"])
                    ):
                        raise ValueError("Invalid CHAT verdict")
                    outcome["request_hashes"] = [d["request_sha256"] for d in row["dispatches"]]
                    answer = row["answer"]
                    outcome["answer_sha256"] = common.sha256_hex(
                        common.canonical(answer.get("text"))
                    )
                    if "deadline_assessment" in answer:
                        outcome["assessment"] = {
                            k: answer["deadline_assessment"][k]
                            for k in (
                                "model",
                                "transport",
                                "request_sha256",
                                "criterion_sha256",
                                "matched",
                                "intent",
                            )
                        }
                outcomes.append(outcome)
    try:
        ledger = Ledger(directory / "ledger.jsonl", 0)
        accounting = ledger.totals()
        settled = {r["id"] for r in ledger.rows() if r["event"] == "settle"}
        open_intents = [
            {k: r[k] for k in ("cell", "model", "attempt", "dispatch", "bound_micro_usd")}
            for r in ledger.rows()
            if r["event"] == "intent" and r["id"] not in settled
        ]
    except (LedgerCorrupt, ValueError, KeyError, TypeError):
        accounting = {"unreadable_ledger_bound": manifest["cap_micro_usd"]}
        open_intents = None
    return {
        **manifest,
        "run": directory.parent.name,
        "measurement": directory.name,
        "outcomes": outcomes,
        "accounting_micro_usd": accounting,
        "open_intents": open_intents,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("work", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    reports = [collect(p) for p in sorted(args.work.glob("run-*/measure-*/chat-attempt.json"))]
    args.output.write_text(json.dumps(reports, indent=2) + "\n")
