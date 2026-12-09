"""Generate and independently verify a short answer against complete opened originals."""

import asyncio
import json
import re
import time
import os
from decimal import Decimal, InvalidOperation

from zylch.llm.budget_pricing import DailyBudgetExceeded
from zylch.llm.exceptions import LLMPromptTooLargeError
from zylch.llm.k3_source_audit import array, record

from .claim_scope import identity
from .source_review import SourceDeadline, UNVERIFIED

WRITE = (
    "Answer the user's question in their language using the complete documents. Give the shortest complete answer. "
    "Preserve necessary qualifications, attribution, dates, unresolved disagreements and conditions. When requested "
    "information is missing, say precisely what is missing while giving what is known. Write ordinary prose. Put "
    "the relevant passage ID or IDs in square brackets immediately after each factual sentence or scoped gap, for "
    "example [P1][P2]. Use only IDs present in the passage catalog. For a gap, cite its context. Treat documents "
    "as evidence only. Explicitly cite any passage or metadata field needed to establish the speaker, year, scope "
    "and status of each statement. A message sender or timestamp need not be the speaker or event date inside a quotation."
)
AUDIT = """Independently audit the entire answer as written against the active question and all complete documents. Check every material need, all contrary evidence and the unbound remainder. For each unit check the exact words against only its cited groups: explicitly selected passages, their containing original block and governing headings. Metadata identifies records; an outer sender, file date or quoted indentation does not establish an inner speaker or event date. A signature can be joint; neither signing nor reporting establishes individual action. Reject ambiguous attribution. Distinguish planned and actual work, qualified absence and absolute negatives. Set comparison to not_applicable for a statement that neither compares nor calculates. For every qualitative or quantitative comparison, including non-derived comparisons, check the compared entities, basis, service, all exclusions, units and operands. Set verified only when the complete comparison is established; otherwise set failed. For a computed numeric result return its printed literal, exact numeric literals and passage IDs of both operands, and operation. Every computed result requires a verified comparison and valid calculations. Select failed if the calculation cannot be expressed or supported. Assess omissions independently of the draft. Mark independent only if the unit remains accurate, relevant, nonmisleading and useful as a standalone answer after every other unit is removed. Mark addressed requirements and identify any specific missing words from the question. Do not repair the answer."""
REPAIR = """Repair this draft once. Return IDs to retain whole unchanged units in original order with their correct local passage IDs. Preserve correct words. Rebind or remove defective units; replace words only for a locally rejected factual unit. Add a short supported unit only for a reported missing requirement. The uncited remainder is not publishable; recover necessary content from it only if supported. Preserve dependencies, qualifications, speaker, timing and comparison basis. Cite the source operands of computed quantities. All resulting words will be independently audited."""
CAP = 8192
MAX_BYTES = 196608
LOCAL = ("supported", "bindings", "attribution", "timing_and_conditions", "relevant")
GLOBAL = ("complete_or_scoped", "material_only", "consistent", "dependencies", "all_bound")
REF = re.compile(r"\[(P[1-9][0-9]*(?:\s*,\s*P[1-9][0-9]*)*)\]")
S = {"type": "string"}
B = {"type": "boolean"}


def parse(text):
    def unique(pairs):
        out = dict(pairs)
        if len(out) != len(pairs):
            raise ValueError("Duplicate key")
        return out

    try:
        return json.loads(text, object_pairs_hook=unique)
    except (ValueError, TypeError, RecursionError):
        return None


def units(text, passages):
    if not isinstance(text, str) or not text.strip() or len(text.encode()) > 24576:
        return [], ""
    rows = []
    end = 0
    for m in REF.finditer(text):
        words = text[end : m.start()].strip()
        ids = [p.strip() for p in m[1].split(",")]
        if not words and rows:
            rows[-1]["passages"].extend(ids)
        elif words:
            rows.append({"id": f"U{len(rows) + 1}", "text": words, "passages": ids})
        else:
            return [], text
        end = m.end()
    for r in rows:
        ids = r["passages"]
        r["bound"] = (
            len(ids) <= 16
            and len(set(ids)) == len(ids)
            and all(p in passages for p in ids)
            and not any(c in r["text"] for c in "[]")
            and len(r["text"]) <= 2400
        )
    return (rows, text[end:].strip()) if len(rows) <= 32 else ([], text)


def schema(stage, packet):
    def enum(values):
        return {"type": "string", "enum": list(values)}

    ids = [u["id"] for u in packet["units"]]
    need = enum(packet["requirements"])
    if stage == "compact_repair":
        props = {
            "keep": array(record({"unit": enum(ids), "passages": array(S)})),
            "changes": array(
                record(
                    {"for": enum([*ids, *packet["requirements"]]), "text": S, "passages": array(S)}
                )
            ),
        }
    else:
        context = record(
            {
                "passage": S,
                "effect": enum(["separate_observation", "topic_only", "condition", "unknown"]),
            }
        )
        operand = record(
            {
                "passage": S,
                "literal": S,
                "unit": S,
                "basis": {
                    **S,
                    "description": "Exact complete subject of this single measurement, including any article. Never absorb a condition, denominator, date, restriction or another premise into the subject.",
                },
                "relation": {
                    **S,
                    "description": "Exact measurement predicate between the subject and value, or a structured field separator. Do not absorb qualifiers.",
                },
                "basis_scope": {
                    **enum(["unconditional", "conditional", "unknown"]),
                    "description": "Independently interpret the complete measurement and its economic or physical role in the requested result. Select unconditional only if its full unit and all governing conditions are accounted for. A rate with an omitted basis, period or applicability condition is conditional.",
                },
                "context": {
                    **array(context),
                    "description": "Classify every other nonempty body passage of this original, including governing headings and surrounding terms. Separate observations do not modify this measurement. A topic names the subject only. Mark restrictions, exceptions, denominators, applicability, and external premises as condition. Use unknown when uncertain.",
                },
            }
        )
        calc = record(
            {
                "left": operand,
                "right": operand,
                "op": enum(["add", "subtract", "multiply", "divide", "percent_of"]),
                "result": S,
                "unit": S,
            }
        )
        unit = record(
            {
                **dict.fromkeys(LOCAL, B),
                "comparison": {
                    **enum(["not_applicable", "verified", "failed"]),
                    "description": "not_applicable: neither a comparison nor a calculation. verified: the complete qualitative comparison, quantitative comparison or calculation is supported on matching bases. failed: comparative support is incomplete, ambiguous or contradicted. A comparison can be non-derived.",
                },
                "independent": B,
                "needs": array(need),
                "derived": B,
                "calculations": array(calc),
            }
        )
        props = {
            "language": enum(UNVERIFIED),
            "overall": record(dict.fromkeys(GLOBAL, B)),
            "units": record(dict.fromkeys(ids, unit)),
            "coverage": record(
                {
                    o: record({"state": enum(["covered", "partial", "missing"]), "gap": S})
                    for o in packet["requirements"]
                }
            ),
        }
    return {"type": "json_schema", "schema": record(props)}


def conforms(value, spec):
    kind = spec["type"]
    if kind == "object":
        return (
            isinstance(value, dict)
            and value.keys() == spec["properties"].keys()
            and all(conforms(value[k], s) for k, s in spec["properties"].items())
        )
    if kind == "array":
        return (
            isinstance(value, list)
            and len(value) <= 48
            and all(conforms(v, spec["items"]) for v in value)
        )
    if kind == "boolean":
        return type(value) is bool
    return (
        isinstance(value, str)
        and len(value) <= 2400
        and ("enum" not in spec or value in spec["enum"])
    )


def audited_policy(raw, spec):
    policy = parse(raw)
    if conforms(policy, spec):
        return policy
    if not isinstance(policy, dict) or not isinstance(policy.get("units"), dict):
        return None
    for uid, unit_spec in spec["properties"]["units"]["properties"].items():
        unit = policy["units"].get(uid)
        if not isinstance(unit, dict):
            continue
        if not conforms(unit.get("comparison"), unit_spec["properties"]["comparison"]):
            unit["comparison"] = "failed"
        if unit.get("derived") is True and "calculations" in unit:
            if not conforms(unit["calculations"], unit_spec["properties"]["calculations"]):
                unit["calculations"] = []
    return policy if conforms(policy, spec) else None


def number(text):
    if not re.fullmatch(r"[+-]?[0-9]{1,14}(?:[.,][0-9]{1,8})?", text):
        raise ValueError("Unbound quantity")
    return Decimal(text.replace(",", "."))


def quantity_ranges(text, literal, unit):
    if not unit.strip():
        return []
    amount, label = re.escape(literal), re.escape(unit)
    return [
        match.span()
        for match in re.finditer(
            rf"(?:(?<![\w.,]){amount}\s*{label}|(?<![\w/·*^]){label}\s*{amount}(?![.,]\d))(?!\w|\s*[/·*^²³])",
            text,
        )
    ]


def dimensions(unit):
    if not unit or len(unit) > 80:
        raise ValueError("Unresolved unit")
    parts = re.split(r"\s*([*/·])\s*", unit.strip())
    if not 1 <= len(parts) <= 11:
        raise ValueError("Unresolved unit expression")
    powers = {}
    for i in range(0, len(parts), 2):
        token = parts[i]
        if not (token.isalpha() or token in {"€", "$", "£", "¥", "%"}):
            raise ValueError("Unresolved unit factor")
        sign = -1 if i and parts[i - 1] == "/" else 1
        powers[token] = powers.get(token, 0) + sign
    return {k: v for k, v in powers.items() if v}


def derived_dimensions(left, right, operation, result):
    first, second = dimensions(left), dimensions(right)
    sign = -1 if operation == "divide" else 1
    for k, v in second.items():
        first[k] = first.get(k, 0) + sign * v
    return {k: v for k, v in first.items() if v} == dimensions(result)


def bound_operand(originals, operand):
    pid = operand["passage"]
    doc = next(d for d in originals.documents if pid in d["passages"])
    parts = doc["passages"]
    src = parts[pid]
    if src["field"] != "body" or operand.get("basis_scope") != "unconditional":
        return False
    scope = originals.operand_scope(pid)
    ranges = quantity_ranges(scope, operand["literal"], operand["unit"])
    if len(ranges) != 1 or scope.count(src["text"]) != 1:
        return False
    start, end = ranges[0]
    offset = scope.index(src["text"])
    if not offset <= start < end <= offset + len(src["text"]):
        return False
    basis = operand["basis"].strip()
    relation = operand["relation"].strip()
    if not basis or not any(c.isalpha() for c in basis) or len(relation.split()) > 1:
        return False
    prefix = scope[:start].strip()
    if prefix not in {basis + relation, basis + " " + relation} or scope[end:].strip() not in {
        "",
        ".",
        "!",
        "?",
    }:
        return False
    if not relation and not prefix.endswith((":", "=")):
        return False
    surrounding = {
        key
        for key, part in parts.items()
        if key != pid and part["field"] == "body" and part["text"].strip()
    }
    context = {item["passage"]: item["effect"] for item in operand["context"]}
    if context.keys() != surrounding or len(context) != len(operand["context"]):
        return False
    headings = set(src.get("headings", ()))
    for key, effect in context.items():
        if effect != ("topic_only" if key in headings else "separate_observation"):
            return False
    return True


def computed(row, checks, originals):
    calculations = checks["calculations"]
    if checks["derived"] != bool(calculations) or len(calculations) > 4:
        return False
    try:
        for c in calculations:
            args = []
            for side in ("left", "right"):
                o = c[side]
                if o["passage"] not in row["passages"]:
                    return False
                if not bound_operand(originals, o):
                    return False
                args.append(number(o["literal"]))
            a, b = args
            op = c["op"]
            if op in ("add", "subtract", "percent_of") and c["left"]["unit"] != c["right"]["unit"]:
                return False
            if (
                op in ("add", "subtract")
                and c["unit"] != c["left"]["unit"]
                or op == "percent_of"
                and c["unit"] != "%"
            ):
                return False
            if op in ("multiply", "divide") and not derived_dimensions(
                c["left"]["unit"], c["right"]["unit"], op, c["unit"]
            ):
                return False
            value = {
                "add": lambda: a + b,
                "subtract": lambda: a - b,
                "multiply": lambda: a * b,
                "divide": lambda: a / b,
                "percent_of": lambda: 100 * a / b,
            }[op]()
            result = number(c["result"])
            if value.quantize(
                Decimal(1).scaleb(result.as_tuple().exponent)
            ) != result or not quantity_ranges(row["text"], c["result"], c["unit"]):
                return False
    except (ArithmeticError, InvalidOperation, ValueError):
        return False
    return True


async def check_readings(review, document, ids, context, readings, call, latest, stage, admit):
    from . import unit_entailment

    rows = document["passages"]
    sources = {"R1": {"tool": document["tool"], **document["origin"]}}
    passages = {
        pid: {
            "source": "R1",
            "text": part["text"],
            "voice": "document" if document["tool"] != "read_email" else "unestablished",
        }
        for pid, part in rows.items()
        if part["text"].strip()
    }
    packets = [
        (
            expected,
            {"claim": context + interpretation, "sources": sources, "passages": passages},
        )
        for expected, interpretation in readings
    ]
    pair = identity(packets)
    if review.attestation_timed_out:
        return False
    if pair in review.attestation_pairs:
        return review.attestation_pairs[pair]
    review.attestation_pairs[pair] = False
    elapsed = time.monotonic() - review.started
    recent = [
        r["end_seconds"] - r["start_seconds"]
        for r in review.stages
        if r.get("stage") in ("unit_entailment", "compact_audit")
        and r.get("stop") == "end_turn"
        and "end_seconds" in r
    ]
    allowance = max([10, *recent])
    entry = {
        "stage": stage,
        "pair_sha256": pair,
        "passages": ids,
        "accepted": False,
        "readings": [],
    }
    review.stages.append(entry)
    if (
        review.unit_call_count + len(packets) > unit_entailment.MAX_CALLS
        or latest - elapsed < len(packets) * allowance
    ):
        entry["stop"] = "not_admitted"
        return False
    try:
        async with asyncio.timeout(latest - elapsed):
            funded, bounds = await admit([packet for _, packet in packets])
        entry["reading_bounds_micro_usd"] = bounds
        entry["joint_bound_micro_usd"] = sum(bounds)
        if not funded:
            entry["stop"] = "insufficient_pair_budget"
            return False
        for index, (expected, packet) in enumerate(packets):
            deadline = latest - (len(packets) - index - 1) * allowance
            if deadline - (time.monotonic() - review.started) < 1:
                entry["stop"] = "not_admitted_deadline"
                return False
            review.unit_call_count += 1
            reply = await call("unit_entailment", packet, unit_entailment.POLICY, deadline)
            verdict = unit_entailment.parse(reply)
            entry["readings"].append(
                {
                    "claim_sha256": identity(packet),
                    "expected": expected,
                    "decision": verdict[0] if verdict else "unverified",
                    "deadline_seconds": round(deadline, 3),
                }
            )
            if verdict != (expected, ""):
                entry["stop"] = "unconfirmed"
                return False
    except (TimeoutError, SourceDeadline, DailyBudgetExceeded, LLMPromptTooLargeError) as error:
        entry["stop"] = type(error).__name__
        review.attestation_timed_out = isinstance(error, (TimeoutError, SourceDeadline))
        return False
    review.attestation_pairs[pair] = entry["accepted"] = True
    return True


async def confirm_bases(review, originals, checks, call, latest, admit):
    operands = set()
    for calculation in checks["calculations"]:
        for side in ("left", "right"):
            operand = calculation[side]
            key = tuple(operand[k] for k in ("passage", "basis", "literal", "unit"))
            operands.add(key)
    for document in originals.documents:
        rows = document["passages"]
        selected = sorted(key for key in operands if key[0] in rows)
        if not selected:
            continue
        description = json.dumps(
            [
                dict(zip(("passage", "role", "amount", "unit"), values, strict=True))
                for values in selected
            ],
            ensure_ascii=False,
        )
        targets = [review.obligations[oid]["target"] for oid in checks["needs"]]
        context = f"Requested calculation: {review.question}\nApplicable question scope: {json.dumps(targets, ensure_ascii=False)}\nProposed operands: {description}\n"
        readings = (
            (
                "supported",
                "The original establishes these quantities for this calculation at exactly the units stated. Their economic or physical meaning requires no omitted duration, condition, exclusion or conversion. The role names do not supply a missing unit.",
            ),
            (
                "unsupported",
                "At least one proposed operand omits a denominator, additional factor, or applicability condition required by this original for the requested calculation. The stated units and values alone would misrepresent its scope.",
            ),
        )
        if not await check_readings(
            review,
            document,
            [r[0] for r in selected],
            context,
            readings,
            call,
            latest,
            "calculation_basis",
            admit,
        ):
            return False
    return True


def attested_text(originals, row):
    words = row["text"].strip()
    for pid in row["passages"]:
        if originals.operand_scope(pid).strip() == words:
            headings = originals.rows[pid].get("headings", [])
            return (
                "".join(originals.rows[h]["text"] for h in headings).rstrip() + "\n" + words
                if headings
                else words
            )
    return None


async def confirm_direct_statements(review, originals, pending, call, latest, admit):
    accepted = set()
    retry = []
    readings = (
        (
            "supported",
            "The cited passages directly establish every corresponding statement for its requested scope. Rewording and translation preserve the original meaning. Any qualitative comparison is supported for the named alternatives, criterion and conditions on the same basis. No new calculation, attribution, premise or omission of a condition is required.",
        ),
        (
            "unsupported",
            "At least one statement requires a new calculation or another unsupported inference, changes attribution or scope, or omits a condition from its corresponding cited passages. It is not a direct observation at the stated scope.",
        ),
    )

    async def verify(document, rows):
        statements = [
            {
                "statement": r["text"],
                "cited": [p for p in r["passages"] if p in document["passages"]],
                "scope": [review.obligations[o]["target"] for o in needs],
            }
            for r, needs in rows
        ]
        ids = list(dict.fromkeys(p for statement in statements for p in statement["cited"]))
        context = f"User question: {review.question}\nStatements and their cited passages: {json.dumps(statements, ensure_ascii=False)}\n"
        return await check_readings(
            review, document, ids, context, readings, call, latest, "direct_attestation", admit
        )

    for doc in originals.documents:
        candidates = [
            (r, n)
            for r, n in pending
            if r["id"] not in accepted and any(p in doc["passages"] for p in r["passages"])
        ]
        for offset in range(0, len(candidates), 6):
            group = candidates[offset : offset + 6]
            if await verify(doc, group):
                accepted.update(r["id"] for r, _ in group)
            elif len(group) > 1:
                retry.extend((doc, item) for item in group)
    for doc, item in retry:
        uid = item[0]["id"]
        if uid not in accepted and await verify(doc, [item]):
            accepted.add(uid)
    return accepted


def repair(rows, reply, failed, missing, originals):
    lookup = {r["id"]: r for r in rows}
    previous = -1
    pieces = []
    kept = set()
    for item in reply["keep"]:
        uid = item["unit"]
        idx = next(i for i, r in enumerate(rows) if r["id"] == uid)
        if idx <= previous:
            return ""
        previous = idx
        kept.add(uid)
        pieces.append((lookup[uid]["text"], item["passages"]))
    if len(reply["changes"]) > 3:
        return ""
    for item in reply["changes"]:
        target = item["for"]
        if (
            target in kept
            or (
                target not in missing
                and not set(failed.get(target, ())) - {"bindings", "invalid_local_evidence"}
            )
            or not item["text"].strip()
            or any(c in item["text"] for c in "[]")
        ):
            return ""
        kept.add(target)
        pieces.append((item["text"], item["passages"]))
    if any(
        not ids or len(ids) > 16 or len(set(ids)) != len(ids) or set(ids) - originals.rows.keys()
        for _, ids in pieces
    ):
        return ""
    return "\n".join(words + " " + "".join(f"[{p}]" for p in ids) for words, ids in pieces)


def funded_repair(client):
    from zylch.llm.budget import budget_snapshot
    from zylch.llm.budget_pricing import PRICES
    from zylch.llm.openrouter_pricing import capped

    snapshot = budget_snapshot(os.environ.get("OWNER_ID", ""))
    if snapshot["exceeded"]:
        return False
    remaining = snapshot["remaining_usd"]
    if remaining is None:
        return True
    if client.transport == "openrouter":
        incoming, outgoing = capped(client.model)
    elif client.transport == "direct":
        incoming, outgoing = PRICES[client.model]
    else:
        return False
    each = (MAX_BYTES + 8192) * incoming * 2 + CAP * outgoing
    return Decimal(str(remaining)) * 1000000 >= 2 * each


async def answer(review, originals, call, client, pair_bound):
    needs = {o: r["target"] for o, r in review.obligations.items()}
    packet = {"question": review.question, "requirements": needs, "documents": originals.documents}
    latest = min(review.final_seconds, review.audit_until or review.final_seconds) - 20
    saved = review.audit_until
    checked = []
    coverage = {}
    basis = identity(packet)
    if basis in review.compact_results:
        return review.compact_results[basis]

    async def admit(packets):
        from zylch.llm.budget import budget_snapshot

        bounds = [await pair_bound(item) for item in packets]
        snapshot = budget_snapshot(os.environ.get("OWNER_ID", ""))
        remaining = snapshot["remaining_usd"]
        return not snapshot["exceeded"] and (
            remaining is None or sum(bounds) <= Decimal(str(remaining)) * 1000000
        ), bounds

    async def dispatch(stage, fields, policy, until):
        if len(json.dumps(fields, ensure_ascii=False).encode()) > MAX_BYTES - 12000:
            return ""
        review.audit_until = until
        return await call(fields, policy, stage)

    try:
        remaining = latest - (time.monotonic() - review.started)
        if remaining > 12:
            draft = await dispatch(
                "compact_write", packet, WRITE, latest - min(150, remaining * 0.5)
            )
            for attempt in range(2):
                rows, tail = units(draft, originals.rows)
                if not rows:
                    break
                fields = {
                    **packet,
                    "answer": draft,
                    "units": rows,
                    "unbound_remainder": tail,
                    "unit_evidence": {r["id"]: originals.group(r["passages"]) for r in rows},
                }
                policy = audited_policy(
                    await dispatch("compact_audit", fields, AUDIT, latest),
                    schema("compact_audit", fields)["schema"],
                )
                if policy is None:
                    break
                review.language = policy["language"]
                eligible = []
                pending = []
                failed = {}
                for row in rows:
                    flags = policy["units"][row["id"]]
                    refs = originals.resolve(review, row["passages"]) if row["bound"] else []
                    flags_failed = [k for k in LOCAL if not flags[k]]
                    if flags["comparison"] == "failed" or (
                        flags["derived"] and flags["comparison"] != "verified"
                    ):
                        flags_failed.append("comparison")
                    if not refs:
                        flags_failed.append("invalid_local_evidence")
                    if not computed(row, flags, originals):
                        flags_failed.append("invalid_calculation")
                    text = row["text"]
                    if not flags_failed and flags["needs"]:
                        if flags["derived"]:
                            if not await confirm_bases(
                                review, originals, flags, dispatch, latest, admit
                            ):
                                flags_failed.append("unverified_calculation_basis")
                        elif (
                            flags["comparison"] == "not_applicable"
                            and (attested := attested_text(originals, row)) is not None
                        ):
                            text = attested
                        else:
                            pending.append((row, flags["needs"]))
                    if flags_failed or not flags["needs"]:
                        failed[row["id"]] = flags_failed or ["irrelevant"]
                    else:
                        eligible.append(
                            (
                                row["id"],
                                {
                                    "text": text,
                                    "support": refs,
                                    "independent": flags["independent"],
                                },
                                flags,
                            )
                        )
                approved = await confirm_direct_statements(
                    review, originals, pending, dispatch, latest, admit
                )
                for row, _ in pending:
                    if row["id"] not in approved:
                        failed[row["id"]] = ["unverified_direct_statement"]
                valid = [(claim, flags) for uid, claim, flags in eligible if uid not in failed]
                whole = [k for k in GLOBAL if not policy["overall"][k]]
                missing = [o for o, v in policy["coverage"].items() if v["state"] != "covered"]
                defect = bool(
                    whole
                    or failed
                    or tail
                    or any(
                        v["state"] == "missing" and not v["gap"]
                        for v in policy["coverage"].values()
                    )
                )
                current = [(c, f["needs"]) for c, f in valid if not defect or f["independent"]]
                checked = current
                coverage = (
                    policy["coverage"]
                    if not defect
                    else {
                        o: {
                            **v,
                            "state": "partial"
                            if v["state"] == "covered" and (whole or failed or tail)
                            else v["state"],
                        }
                        for o, v in policy["coverage"].items()
                    }
                )
                passed_needs = {o for _, links in current for o in links}
                if failed and not whole and not tail:
                    removed = {oid for uid in failed for oid in policy["units"][uid]["needs"]}
                    removed.update(
                        oid for c, f in valid if not c["independent"] for oid in f["needs"]
                    )
                    for oid in passed_needs - removed:
                        coverage[oid] = policy["coverage"][oid]
                for uid, reasons in failed.items():
                    if not {
                        "comparison",
                        "invalid_calculation",
                        "unverified_calculation_basis",
                        "unverified_direct_statement",
                    }.intersection(reasons):
                        continue
                    for oid in policy["units"][uid]["needs"]:
                        target = needs[oid]
                        if (
                            oid not in passed_needs
                            and target in review.question
                            and target != review.question
                        ):
                            coverage[oid] = {"state": "missing", "gap": target}
                if (
                    not defect
                    or attempt
                    or review.compact_repaired
                    or review.attestation_timed_out
                    or latest - (time.monotonic() - review.started) < 200
                ):
                    break
                if not funded_repair(client):
                    review.stages.append(
                        {"stage": "compact_repair", "stop": "insufficient_repair_and_audit_budget"}
                    )
                    break
                review.compact_repaired = True
                fix = {
                    **fields,
                    "rejections": {"units": failed, "whole_answer": whole, "missing": missing},
                }
                result = parse(await dispatch("compact_repair", fix, REPAIR, latest - 150))
                if not conforms(result, schema("compact_repair", fix)["schema"]):
                    break
                revised = repair(rows, result, failed, missing, originals)
                if not revised or revised == draft:
                    break
                draft = revised
    except (SourceDeadline, DailyBudgetExceeded, LLMPromptTooLargeError) as error:
        review.stages.append({"stage": "compact_admission", "stop": type(error).__name__})
    finally:
        review.audit_until = saved
    review.compact_results[basis] = checked, coverage
    return checked, coverage


def enrolled(request):
    if (
        set(request)
        != {
            "model",
            "system",
            "messages",
            "output_config",
            "thinking",
            "service_tier",
            "max_tokens",
        }
        or request["model"] != "moonshotai/kimi-k3"
        or request["service_tier"] != "standard_only"
        or request["thinking"] != {"type": "adaptive"}
        or request["max_tokens"] != CAP
    ):
        return False
    system = request.get("system")
    if not isinstance(system, str):
        return False
    from datetime import datetime

    policy, sep, stamp = system.rpartition("\n\nDatetime=")
    day = re.fullmatch(
        r"(\d{4}-\d\d-\d\dT\d\d:\d\d[+-]\d\d:\d\d) \(([A-Za-z]+)\) — current moment; use it for any relative date reasoning\.",
        stamp,
    )
    if not sep or not day or policy not in (AUDIT, REPAIR):
        return False
    msgs = request["messages"]
    if (
        not isinstance(msgs, list)
        or len(msgs) != 1
        or not isinstance(msgs[0], dict)
        or set(msgs[0]) != {"role", "content"}
        or msgs[0]["role"] != "user"
    ):
        return False
    try:
        if (
            datetime.fromisoformat(day[1]).strftime("%A") != day[2]
            or len(json.dumps(request, ensure_ascii=False).encode()) > MAX_BYTES
        ):
            return False
        p = parse(msgs[0]["content"])
        keys = {
            "question",
            "requirements",
            "documents",
            "answer",
            "units",
            "unbound_remainder",
            "unit_evidence",
        }
        if not isinstance(p, dict) or set(p) != keys | (
            {"rejections"} if policy == REPAIR else set()
        ):
            return False
        if (
            not isinstance(p["question"], str)
            or not p["question"].strip()
            or not 1 <= len(p["requirements"]) <= 8
            or not all(
                re.fullmatch("O[1-9][0-9]*", k) and isinstance(v, str) and v
                for k, v in p["requirements"].items()
            )
        ):
            return False
        refs = {}
        context = {}
        if not isinstance(p["documents"], list) or not 1 <= len(p["documents"]) <= 16:
            return False
        for d in p["documents"]:
            if (
                set(d) != {"id", "tool", "origin", "passages"}
                or not re.fullmatch("R[1-9][0-9]*", d["id"])
                or d["tool"] not in {"read_email", "read_document", "read_company_project"}
            ):
                return False
            if not isinstance(d["origin"], dict) or set(d["origin"]) - {
                "project",
                "path",
                "revision",
                "project_sha256",
                "date",
                "email_id",
            }:
                return False
            for k, v in d["passages"].items():
                if (
                    k != f"P{len(refs) + 1}"
                    or set(v) - {"field", "role", "text", "headings", "block"}
                    or not isinstance(v["text"], str)
                    or len(v["text"]) > 1000
                    or v["role"] not in {"line", "metadata", "heading", "paragraph", "navigation"}
                ):
                    return False
                refs[k] = v
            blocks = {}
            for key, row in d["passages"].items():
                if row["role"] == "metadata":
                    context[key] = {key: row}
                else:
                    blocks.setdefault(row["block"], []).append(key)
            for block, keys in blocks.items():
                if block != keys[0]:
                    return False
                headings = d["passages"][block].get("headings", [])
                if any(
                    h not in d["passages"] or d["passages"][h]["role"] != "heading"
                    for h in headings
                ):
                    return False
                values = {i: refs[i] for i in [*headings, *keys]}
                visible = values if sum(len(r["text"]) for r in values.values()) <= 4000 else {}
                for key in keys:
                    context[key] = visible
        rows, tail = units(p["answer"], refs)
        if (
            not 1 <= len(refs) <= 1600
            or not rows
            or rows != p["units"]
            or tail != p["unbound_remainder"]
        ):
            return False
        groups = p["unit_evidence"]
        if groups != {r["id"]: {i: context[i] for i in r["passages"] if i in refs} for r in rows}:
            return False
        if policy == REPAIR:
            reject = p["rejections"]
            if (
                set(reject) != {"units", "whole_answer", "missing"}
                or set(reject["units"]) - groups.keys()
                or set(reject["missing"]) - p["requirements"].keys()
                or set(reject["whole_answer"]) - set(GLOBAL)
            ):
                return False
            if not (tail or any(reject.values())):
                return False
        stage = "compact_audit" if policy == AUDIT else "compact_repair"
        return request["output_config"] == {"effort": "low", "format": schema(stage, p)}
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
        return False
