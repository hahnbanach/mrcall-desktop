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
    claim = record({"text": string, "support": array(cite)})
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


def matches(request):
    system = request.get("system")
    messages = request.get("messages")
    if (
        not isinstance(system, str)
        or not system.startswith(TASK + "\n")
        or request.get("tools")
        or request.get("tool_choice")
        or request["output_config"].get("format") != output_format()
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
    if instruction not in (base, base + "\n" + RETRY):
        return False
    try:
        packet = json.loads(messages[0]["content"])
    except (ValueError, KeyError, TypeError):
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
