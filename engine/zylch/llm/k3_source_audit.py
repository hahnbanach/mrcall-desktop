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
    decision = record(
        {
            "o": string,
            "state": {"type": "string", "enum": ["answered", "partial", "missing", "withdrawn"]},
            "use": array(string),
        }
    )
    return {"type": "json_schema", "schema": record({"decisions": array(decision)})}


def requirements_format():
    string = {"type": "string"}
    requirement = record(
        {
            "phrase": string,
            "target": string,
            "need": {"type":"string", "enum":["practice","scoped","other"]},
            "direct": record({"id":string, "quote":string}),
            "families": array({"type": "string", "enum": ["projects", "memory", "mail"]}),
        }
    )
    return {"type":"json_schema","schema":record({"requirements":array(requirement)})}


def access_format():
    return {"type":"json_schema","schema":record({"instruction":{"type":"string"},
        "allowed":array({"type":"string","enum":["projects","memory","mail","documents"]})})}


def localized_format(purpose, packet=None):
    string = {"type": "string"}
    if purpose == "localized_generate":
        properties = {
            "language": string,
            "units": array(record({"text": string, "spans": array(string)})),
        }
    else:
        from zylch.assistant.assessment_choices import response_schema
        return {"type":"json_schema","schema":response_schema(packet, record, array)}
    return {"type": "json_schema", "schema": record(properties)}


def localized_packet(packet, assessment):
    keys = {"question", "requirements", "sources", "passages"} | (
        {"units", "needs", "options"} if assessment else set()
    )
    if (
        not isinstance(packet, dict)
        or set(packet) not in ([keys, keys | {"prior"}] if assessment else [keys])
        or not isinstance(packet["question"], str)
        or not packet["question"].strip()
    ):
        return False

    def bounded_map(value, limit):
        return isinstance(value, dict) and 1 <= len(value) <= limit

    requirements, sources, passages = packet["requirements"], packet["sources"], packet["passages"]

    def numbered(key, prefix):
        return (
            isinstance(key, str)
            and key.startswith(prefix)
            and key[len(prefix) :].isascii()
            and key[len(prefix) :].isdigit()
        )

    if not bounded_map(requirements, 8) or not all(
        numbered(k, "O") and isinstance(v, str) for k, v in requirements.items()
    ):
        return False
    allowed = {
        "tool",
        "project",
        "revision",
        "revision_created_at",
        "date",
        "path",
        "source_kind",
        "from_name",
        "from",
        "subject",
    }
    if not bounded_map(sources, 17) or not all(
        isinstance(s, dict)
        and set(s) <= allowed
        and ("revision_created_at" not in s or s.get("tool")=="read_company_project")
        and s.get("tool")
        in ("read_email", "read_document", "read_company_project", "search_local_memory")
        and all(
            isinstance(v, str) and len(v) <= 512 or k == "revision" and type(v) is int
            for k, v in s.items()
        )
        for s in sources.values()
    ):
        return False
    if not bounded_map(passages, 272) or not all(
        numbered(k, "P")
        and isinstance(p, dict)
        and isinstance(p.get("text"), str)
        and (
            set(p) == {"source", "text", "voice"}
            and p["voice"] != "quoted"
            or set(p) == {"source", "text", "voice", "speaker"}
            and p["voice"] == "quoted"
            and isinstance(p["speaker"], str)
            and 0 < len(p["speaker"]) <= 120
            and p["speaker"] in p["text"]
        )
        and isinstance(p["source"], str)
        and p["source"] in sources
        and p["voice"] in ("document", "sender", "quoted", "unestablished")
        and (p["voice"] == "document") == (sources[p["source"]]["tool"] != "read_email")
        and 0 < len(p["text"]) <= 800
        for k, p in passages.items()
    ):
        return False
    if sum(len(p["text"]) for p in passages.values()) > 20000:
        return False
    if assessment:
        needs = packet["needs"]
        if not isinstance(needs, dict) or set(needs) != set(requirements) or not all(
            need in ("practice", "scoped", "other", "unspecified") for need in needs.values()
        ):
            return False
        units = packet["units"]
        if not bounded_map(units, 12):
            return False
        for u in units.values():
            if not isinstance(u, dict):
                return False
            if set(u) == {"same_text_as", "spans"}:
                parent = u["same_text_as"]
                if not isinstance(parent,str) or not isinstance(units.get(parent),dict) or "competing" not in units[parent]:
                    return False
            else:
                if set(u) not in ({"text","spans"}, {"text","spans","competing"}):
                    return False
                if not isinstance(u["text"],str) or not 0 < len(u["text"]) <= 720:
                    return False
                other = u.get("competing", [])
                if not isinstance(other,list) or len(other)>96 or not all(isinstance(p,str) and p in passages for p in other):
                    return False
        valid = all(
            numbered(k, "U")
            and isinstance(u["spans"], list)
            and 1 <= len(u["spans"]) <= 8
            and all(isinstance(p, str) and p in passages for p in u["spans"])
            and len({passages[p]["source"] for p in u["spans"]}) == 1
            for k, u in units.items()
        )
        if not valid:
            return False
        from zylch.assistant.assessment_choices import issue
        prior=packet.get("prior",[])
        return (packet["options"]==issue(packet) and isinstance(prior,list) and len(prior)<=12
                and all(isinstance(k,str) and k in units for k in prior))
    return True


def matches(request):
    from zylch.assistant.compact_answer import enrolled
    if enrolled(request):
        return True
    from zylch.assistant import localized_answer as local
    from zylch.assistant.answer_coverage import ACCESS, ACCESS_CAP, PLAN, PLAN_CAP

    from zylch.assistant.claim_scope import POLICY, RETRY as SCOPE_RETRY

    system = request.get("system")
    messages = request.get("messages")
    if (
        not isinstance(system, str)
        or not (system.startswith((TASK + "\n", POLICY, ACCESS, PLAN, local.GENERATE, local.ASSESS)))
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
    for purpose, policy, cap in [("localized_generate",local.GENERATE,local.GEN_CAP),("localized_assess",local.ASSESS,local.CHECK_CAP)]:
        if instruction in (policy,policy+"\n"+local.RETRY):
            return (request["max_tokens"] <= cap and localized_packet(packet,purpose=="localized_assess")
                    and schema==localized_format(purpose,packet))
    if instruction == ACCESS:
        return (schema==access_format() and request["max_tokens"]==ACCESS_CAP and isinstance(packet,dict)
                and set(packet)=={"question"} and isinstance(packet["question"],str) and bool(packet["question"].strip()))
    if instruction == PLAN:
        return (
            schema == requirements_format()
            and request["max_tokens"] <= PLAN_CAP
            and isinstance(packet, dict)
            and set(packet) == {"question","originals"}
            and isinstance(packet["originals"], dict)
            and len(packet["originals"]) <= 12
            and isinstance(packet["question"], str)
            and bool(packet["question"].strip())
        )
    if instruction in (POLICY, POLICY + "\n" + SCOPE_RETRY):
        return (
            schema == scope_format()
            and request["max_tokens"] <= 2048
            and isinstance(packet, dict)
            and set(packet)
            == {"question", "obligations", "sources", "translations", "proposals", "statements", "prior"}
            and isinstance(packet["question"], str)
            and isinstance(packet["obligations"], dict)
            and 0 < len(packet["obligations"]) <= 8
            and isinstance(packet["sources"], dict)
            and 0 < len(packet["sources"]) <= 16
            and isinstance(packet["translations"], dict)
            and all(
                isinstance(s, dict)
                and isinstance(s.get("provenance"), dict)
                and s["provenance"].get("tool")
                in {"read_email", "read_document", "read_company_project", "search_local_memory"}
                and isinstance(s.get("parts"), list)
                and s["parts"]
                for s in packet["sources"].values()
            )
        )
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
