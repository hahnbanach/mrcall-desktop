"""The bounded K3 request for synthesizing claims from verified company originals."""

import json

TASK = "Synthesize company claims from this turn's verified source packet."
RETRY = (
    "The first synthesis ended without a complete answer. Return the concise JSON now. "
    "Cover every material part, attribute conflicting accounts, and cite short verbatim spans "
    "from each complete original. Put only unresolved parts in gaps."
)
CAP = 4096


def record(properties):
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def array(items):
    return {"type": "array", "items": items}


def output_format():
    string = {"type": "string"}
    cite = record({"id": string, "quote": string})
    claim = record({"text": string, "source_language": string, "support": array(cite)})
    return {
        "type": "json_schema",
        "schema": record(
            {
                "kind": {"type": "string", "enum": ["company"]},
                "claims": array(claim),
                "language": string,
                "gaps": array(string),
                "follow_up": string,
            }
        ),
    }


def scope_format():
    string = {"type": "string"}
    check = record(
        {
            "id": string,
            "decision": {"type": "string", "enum": ["keep", "unsupported", "irrelevant", "repair"]},
            "addresses": string,
            "replacement": string,
            "additional_support": array(record({"id": string, "quote": string})),
            "gap": string,
        }
    )
    coverage = record(
        {
            "id": string,
            "state": {"type": "string", "enum": ["answered", "partial", "missing", "unavailable"]},
            "claims": array(string),
            "reason": string,
            "primary": array(record({
                "claim": string, "id": string, "quote": string,
                "role": {"type":"string","enum":["account","decision","proposal","observation","record","conflict"]},
                "voice": {"type":"string","enum":["sender","quoted","uncertain","document"]},
                "speaker": string, "attribution_context": string, "speaker_required": {"type":"boolean"},
                "faithful_translation": {"type":"boolean"},
            })),
            "next_families": array({"type": "string", "enum": ["projects", "memory", "mail"]}),
        }
    )
    return {
        "type": "json_schema",
        "schema": record({"checks": array(check), "coverage": array(coverage)}),
    }


def requirements_format():
    string = {"type": "string"}
    requirement = record(
        {
            "phrase": string,
            "target": string,
            "families": array({"type": "string", "enum": ["projects", "memory", "mail"]}),
        }
    )
    return {"type": "json_schema", "schema": record({"requirements": array(requirement)})}


def matches(request):
    from zylch.assistant.answer_coverage import PLAN

    from zylch.assistant.claim_scope import POLICY, identity

    system = request.get("system")
    messages = request.get("messages")
    if (
        not isinstance(system, str)
        or not (
            system.startswith(TASK + "\n") or system.startswith(POLICY) or system.startswith(PLAN)
        )
        or request.get("tools")
        or request.get("tool_choice")
        or type(request.get("max_tokens")) is not int
        or not 1 <= request["max_tokens"] <= CAP
        or not isinstance(messages, list)
        or len(messages) != 1
        or not isinstance(messages[0], dict)
        or messages[0].get("role") != "user"
    ):
        return False
    from zylch.assistant.source_review import REVIEW_POLICY

    base = TASK + "\n" + REVIEW_POLICY
    prefix, delimiter, clock_line = system.rpartition("\n\nDatetime=")
    instruction = (
        prefix if delimiter and len(clock_line) < 140 and "\n" not in clock_line else system
    )
    try:
        packet = json.loads(messages[0]["content"])
    except (ValueError, KeyError, TypeError):
        return False
    schema = request["output_config"].get("format")
    if instruction == PLAN:
        return (
            schema == requirements_format()
            and request["max_tokens"] <= 768
            and isinstance(packet, dict)
            and set(packet) == {"question"}
            and isinstance(packet["question"], str)
            and bool(packet["question"].strip())
        )
    if instruction == POLICY:
        if not (
            schema == scope_format()
            and request["max_tokens"] <= 2048
            and isinstance(packet, dict)
            and isinstance(packet.get("question"), str)
            and isinstance(packet.get("claims"), dict)
            and 0 < len(packet["claims"]) <= 24
            and isinstance(packet.get("reads"), dict)
            and isinstance(packet.get("passages"), dict)
            and bool(packet["passages"])
        ):
            return False
        for claim in packet["claims"].values():
            if not isinstance(claim, dict) or not isinstance(claim.get("text"), str):
                return False
            refs = claim.get("support")
            if (
                not isinstance(refs, list)
                or not 1 <= len(refs) <= 12
                or not all(isinstance(r, dict) for r in refs)
            ):
                return False
            keys = [identity(ref) for ref in refs]
            if claim.get("passages") != keys:
                return False
            for key, ref in zip(keys, refs):
                span = packet["passages"].get(key)
                if (
                    not isinstance(span, dict)
                    or not isinstance(ref.get("id"), str)
                    or span.get("id") != ref["id"]
                    or not isinstance(ref.get("quote"), str)
                    or not isinstance(span.get("text"), str)
                    or not span["text"]
                    or not isinstance(span.get("source"), dict)
                    or span["source"].get("tool")
                    not in {
                        "read_email",
                        "read_document",
                        "read_company_project",
                        "search_local_memory",
                    }
                ):
                    return False
        return True
    if instruction not in (base, base + "\n" + RETRY) or schema != output_format():
        return False
    return (
        isinstance(packet, dict)
        and isinstance(packet.get("question"), str)
        and isinstance(packet.get("reads"), dict)
        and any(
            isinstance(row, dict)
            and row.get("complete") is True
            and row.get("tool") in {"read_email", "read_document", "read_company_project"}
            and isinstance(row.get("text"), str)
            and row["text"]
            for row in packet["reads"].values()
        )
    )
