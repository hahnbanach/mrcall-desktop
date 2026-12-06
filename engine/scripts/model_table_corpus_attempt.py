"""Publish only the safe projection of a private native corpus checkpoint."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import derive_thresholds as dt
from model_table_process import _unique_journal_fields, corpus_intents_accounting

CHECKPOINT = "corpus-checkpoint.json"
VERDICTS = {"pass", "noncritical", "critical_failure"}
CONTROLS = {
    "canary": ("verdict", {"refused", "merged"}),
    "budget_refusal": ("outcome", {"retryable_failure"}),
    "unpriced_refusal": ("outcome", {"retryable_failure"}),
    "truncation_refusal": ("outcome", {"review_needed"}),
}


def audit_units():
    return {
        "check:source-fidelity:" + case.removeprefix("source_fidelity:"): case
        for case in dt.current_case_ids("MEMORY_MERGE")
        if case.startswith("source_fidelity:")
    }


def _digest(value):
    canonical = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode()).hexdigest()


def _hex(value, size):
    return (
        value
        if isinstance(value, str)
        and len(value) == size
        and all(c in "0123456789abcdef" for c in value)
        else None
    )


def progress(profile: Path, model: str):
    """Report observed judgments, not an input for scoring or qualification."""
    report = {"model": model, "cases": [], "controls": [], "accounting": None}
    cases = dt.current_case_ids("MNEMONIC")
    audits = audit_units()
    accounted = corpus_intents_accounting(profile / "corpus-intents.jsonl", cases, audits)
    if accounted is not None:
        report["accounting"] = {"accounted_usd": str(accounted[0]), "status": accounted[1]}
    try:
        record = json.loads(
            (profile / CHECKPOINT).read_text(), object_pairs_hook=_unique_journal_fields
        )
        state = record["state"]
        binding = state["binding"]
        cp_hash = _hex(record["sha256"], 64)
        if (
            state["schema"] != 1
            or cp_hash != _digest(state)
            or binding["provider"] != "openrouter"
            or binding["arm_id"] != model
            or binding["case_set_sha256"] != dt.current_hashes("MNEMONIC")[0]
        ):
            return report
        primary, controls = [], []
        for unit, value in state["units"].items():
            intent = _hex(value.get("intent_id"), 32)
            if (
                unit in cases
                and value["case_id"] == unit
                and intent
                and value["verdict"] in VERDICTS
            ):
                primary.append({"case": unit, "verdict": value["verdict"], "intent_id": intent})
            elif unit in audits:
                request = _hex(value["request_sha256"], 64)
                accepted = value["accepted"]
                if intent and request and (accepted is None or type(accepted) is bool):
                    controls.append(
                        {
                            "case": audits[unit],
                            "accepted": accepted,
                            "intent_id": intent,
                            "request_sha256": request,
                        }
                    )
            elif unit in CONTROLS:
                kind, allowed = CONTROLS[unit]
                if value[kind] in allowed:
                    controls.append({"case": unit, kind: value[kind], "intent_id": intent})
        report.update(
            cases=primary,
            controls=controls,
            checkpoint_sha256=cp_hash,
            case_set_sha256=dt.current_hashes("MNEMONIC")[0],
        )
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass  # absent or invalid partial evidence carries no observed judgments
    return report


def retain(out: Path, profile: Path, model: str) -> None:
    report = progress(profile, model)
    if report["cases"] or report["controls"] or report["accounting"] is not None:
        (out / "corpus-progress.json").write_text(json.dumps(report, indent=2) + "\n")
