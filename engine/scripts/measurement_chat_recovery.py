"""Verified previous CHAT case outcomes used for a scoped measurement."""

import hashlib
import io
import json
import zipfile
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

import measurement_common as common


@dataclass
class Recovery:
    model: str
    hashes: tuple
    mode: str
    index: str
    score: float
    missing: str | tuple[str, ...]
    prior_spend: Decimal
    rows: list
    binding: dict

    @property
    def remaining_cases(self):
        return (self.missing,) if isinstance(self.missing, str) else self.missing

    def validate(self, mode, hashes, scores):
        if (
            mode != self.mode
            or tuple(hashes) != self.hashes
            or scores.get(self.index) != self.score
        ):
            raise ValueError("CHAT recovery mode, benchmark or request identity changed")

    def combine(self, fresh):
        expected = set(self.remaining_cases)
        if len(fresh) != len(expected) or {r["case_id"] for r in fresh} != expected:
            raise ValueError("CHAT recovery must supply exactly the missing results")
        for row in fresh:
            if (
                row["arm"] != self.model
                or row["role"] != "CHAT"
                or row["repetition"] != 1
                or row["mode"] != self.mode
                or row.get("arm_score") != self.score
                or (row["case_set_sha256"], row["prompt_sha256"]) != self.hashes
            ):
                raise ValueError("New CHAT result belongs to a different measurement")
        return [*self.rows, *fresh]


def load(
    path: Path, sha256, source, model, hashes, benchmark, call, *, mode="live", missing="chat-04"
):
    if missing not in {"chat-04", "chat-09"}:
        raise ValueError("Unsupported incomplete CHAT case")
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != sha256:
        raise ValueError("Unverified CHAT recovery artifact")

    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if archive.namelist() != ["chat-case-outcomes.json"]:
            raise ValueError("Unexpected CHAT recovery archive")
        reports = json.loads(archive.read("chat-case-outcomes.json"))
    matches = [r for r in reports if r["arms"] == [model]]
    if len(matches) != 1:
        raise ValueError("Ambiguous CHAT attempt")
    r = matches[0]
    accounting = r["accounting_micro_usd"]
    paid = Decimal(accounting["receipts"]) / 1_000_000
    if (
        r["issues"] != []
        or r["open_intents"] != []
        or accounting
        != {"receipts": accounting["receipts"], "bounds_for_missing_receipts": 0, "open_intents": 0}
        or r["mode"] != mode
        or r["route"] != "openrouter"
        or (r["case_set_sha256"], r["prompt_sha256"]) != tuple(hashes)
        or call["model"] != model
        or call["role"] != "CHAT"
        or call["kind"] != "measure"
        or call["outcome"] != "not completed: CHAT: not every case was scored"
        or paid != Decimal(call["spent_usd"])
        or not 0 < paid < Decimal(call["bound_usd"]) <= 2
        or r["cap_micro_usd"] != int(Decimal(call["bound_usd"]) * 1_000_000)
    ):
        raise ValueError("Unbound or unresolved prior CHAT attempt")
    cases = {
        c["id"]: common.sha256_hex(common.canonical(c))
        for c in common.load_document("CHAT")["cases"]
    }
    outcomes = r["outcomes"]
    if len(outcomes) != len(cases) or {a["case_id"] for a in outcomes} != set(cases):
        raise ValueError("Missing or repeated prior CHAT case")
    rows = []
    for a in outcomes:
        cid = a["case_id"]
        if (
            a["arm"] != model
            or a["case_sha256"] != cases[cid]
            or a["repetition"] != 1
            or a["attempt"] != 1
        ):
            raise ValueError("Prior CHAT case identity mismatch")
        if cid == missing and a["status"] == "error":
            if missing == "chat-09" and (
                a.get("failure") != {"phase": "candidate", "category": "exception"}
                or set(a)
                != {"arm", "case_id", "repetition", "attempt", "status", "case_sha256", "failure"}
            ):
                raise ValueError("Expected an unscored candidate exception")
            continue
        if cid == missing or a["status"] != "scored":
            raise ValueError("Unexpected set of incomplete CHAT cases")
        digests = [a["answer_sha256"], *a["request_hashes"]]
        if len(digests) < 2 or any(len(bytes.fromhex(d)) != 32 for d in digests):
            raise ValueError("Prior CHAT case lacks a request or answer binding")
        scoring = {k: a[k] for k in ("bars_ok", "critical", "label_match")}
        if any(type(v) is not bool for v in scoring.values()):
            raise ValueError("Invalid prior CHAT verdict")
        rows.append(
            dict(
                role="CHAT",
                arm=model,
                case_id=cid,
                repetition=1,
                status="scored",
                scoring=scoring,
                arm_score=benchmark[1],
                case_set_sha256=hashes[0],
                prompt_sha256=hashes[1],
            )
        )
    binding = {
        **source,
        "zip_sha256": sha256,
        "run": r["run"],
        "measurement": r["measurement"],
        "model": model,
        "index": benchmark[0],
        "index_score": benchmark[1],
        "prior_spent_usd": str(paid),
        "recovered_case": missing,
    }
    return Recovery(model, tuple(hashes), mode, *benchmark, missing, paid, rows, binding)
