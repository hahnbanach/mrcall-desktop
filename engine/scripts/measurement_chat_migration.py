"""Rebind verified, unchanged CHAT case results to a revised case set."""

import hashlib
import io
import json
import zipfile
from decimal import Decimal

import measurement_common as common
import model_table_measured as measured
import model_table_results as results
from measurement_chat_recovery import Recovery


def attest_source(archive, digest, model, call, hashes):
    data = archive.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("Source archive digest mismatch")
    with zipfile.ZipFile(io.BytesIO(data)) as bundle:
        if bundle.namelist() != ["chat-case-outcomes.json"]:
            raise ValueError("Unexpected CHAT evidence archive")
        records = [
            r for r in json.loads(bundle.read("chat-case-outcomes.json")) if r["arms"] == [model]
        ]
    if len(records) != 1:
        raise ValueError("Prior CHAT measurement missing or ambiguous")
    r = records[0]
    cost = Decimal(call["spent_usd"])
    if (
        r["mode"] != "live"
        or r["route"] != "openrouter"
        or r["issues"]
        or r["open_intents"] != []
        or tuple(hashes) != (r["case_set_sha256"], r["prompt_sha256"])
        or call["model"] != model
        or call["role"] != "CHAT"
        or call["kind"] != "measure"
        or r["cap_micro_usd"] != Decimal(call["bound_usd"]) * 1_000_000
        or cost <= 0
        or r["accounting_micro_usd"]
        != dict(receipts=int(cost * 1_000_000), bounds_for_missing_receipts=0, open_intents=0)
    ):
        raise ValueError("Unbound or unresolved original CHAT dispatch")
    return r, cost


def migrate(
    model,
    checkpoint,
    records,
    old_cases,
    old_requests,
    binding,
    changed="chat-12",
    *,
    prior_incomplete=False,
):
    results.validate_cases(checkpoint)
    result = checkpoint["result"]
    original = (old_requests["case_set_sha256"], old_requests["prompt_sha256"])
    if (
        checkpoint["model"] != model
        or checkpoint["role"] != "CHAT"
        or (
            not prior_incomplete
            and (checkpoint["case_set_sha256"], checkpoint["prompt_sha256"]) != original
        )
    ):
        raise ValueError("CHAT checkpoint identity mismatch")
    current = common.load_requests("CHAT")
    cases = common.load_document("CHAT")
    old = {c["id"]: c for c in old_cases["cases"]}
    if (
        {k: v for k, v in cases.items() if k != "cases"}
        != {k: v for k, v in old_cases.items() if k != "cases"}
        or len(cases["cases"]) != len(old)
        or set(checkpoint["case_ids"]) != set(old)
        or current["prompt_sha256"] != old_requests["prompt_sha256"]
    ):
        raise ValueError("CHAT case universe or prompt changed")
    old_entries = {c["case_id"]: c for c in old_requests["requests"]}
    new_entries = {c["case_id"]: c for c in current["requests"]}
    if set(old_entries) != set(old) or set(new_entries) != set(old):
        raise ValueError("CHAT requests do not cover the previous cases")
    for case in cases["cases"]:
        cid = case["id"]
        if (case == old[cid] and new_entries[cid] == old_entries[cid]) != (cid != changed):
            raise ValueError("Unexpected CHAT case or effective request change")
    rows = {}
    seen = set()
    for r, _ in records:
        local = set()
        for a in r["outcomes"]:
            cid = a["case_id"]
            if (
                cid in local
                or a["case_sha256"] != common.sha256_hex(common.canonical(old[cid]))
                or a["arm"] != model
                or a["repetition"] != 1
                or a["attempt"] != 1
            ):
                raise ValueError("Stale or duplicate CHAT outcome")
            local.add(cid)
            if cid in rows or (cid in seen and a["status"] != "scored"):
                raise ValueError("Conflicting prior CHAT verdicts")
            seen.add(cid)
            if a["status"] != "scored":
                if a["status"] != "error" or (prior_incomplete and cid != "chat-04"):
                    raise ValueError("Unsupported incomplete original CHAT outcome")
                continue
            flags = {k: a[k] for k in ("label_match", "bars_ok", "critical")}
            digests = [*a["request_hashes"], a["answer_sha256"]]
            if (
                any(type(v) is not bool for v in flags.values())
                or len(digests) < 2
                or any(len(bytes.fromhex(d)) != 32 for d in digests)
            ):
                raise ValueError("Unbound prior CHAT verdict")
            rows[cid] = dict(
                role="CHAT",
                arm=model,
                case_id=cid,
                repetition=1,
                status="scored",
                scoring=flags,
                arm_score=result["index_score"],
                case_set_sha256=current["case_set_sha256"],
                prompt_sha256=current["prompt_sha256"],
            )
    aggregate = measured.aggregate(list(rows.values()), list(old))
    if prior_incomplete:
        if seen != set(old) or set(old).difference(rows) != {"chat-04"} or len(records) != 1:
            raise ValueError("Unexpected incomplete CHAT case set")
    elif not aggregate["complete"] or any(result[k] != v for k, v in aggregate.items()):
        raise ValueError("Original case outcomes do not reproduce the protected aggregate")
    charge = sum(cost for _, cost in records)
    if not 0 < charge < 2:
        raise ValueError("No cumulative CHAT arm headroom")
    del rows[changed]
    remaining = tuple(cid for cid in old if cid not in rows)
    return Recovery(
        model,
        (current["case_set_sha256"], current["prompt_sha256"]),
        "live",
        result["index"],
        result["index_score"],
        remaining[0] if len(remaining) == 1 else remaining,
        charge,
        list(rows.values()),
        {
            **binding,
            "model": model,
            "recovered_cases": list(remaining),
            "prior_spent_usd": str(charge),
            "prior_case_binding": checkpoint["case_binding"],
            "index": result["index"],
            "index_score": result["index_score"],
            "source_case_set_sha256": original[0],
            "destination_case_set_sha256": current["case_set_sha256"],
        },
    )
