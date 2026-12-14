"""Semantic CHAT measurement with a fixed judge and strict evidence binding."""

import json
from datetime import date

import measurement_common as common


def assessment_key(case):
    return "rule_assessment" if case["input"].get("empty_rule_store") else "deadline_assessment"


def criterion(case):
    return (case["label"].get("answer") or {}).get(assessment_key(case))


def evidence(case, answer):
    """Only a single native creation can require semantic assessment."""
    if assessment_key(case) == "rule_assessment":
        saved = answer.get("approval_trace", {}).get("saved_rules", [])
        if len(saved) != 1 or not isinstance(saved[0], str) or not saved[0].strip():
            return None
        return saved[0]
    return answer["text"]


def digest(value):
    return common.sha256_hex(common.canonical(value))


def request(case, text):
    rule = criterion(case)
    if len(text.encode("utf-8")) > rule["max_answer_bytes"]:
        raise ValueError("Answer exceeds the admitted CHAT assessment input")
    if assessment_key(case) == "rule_assessment":
        data = {"instruction": case["input"]["user_message"], "saved_rule": text}
    else:
        mail = case["input"]["tool_results"]["read_email"]["data"]
        data = {
            "answer_date": common.default_capture_now(),
            "source_date": mail["headers"]["date"],
            "question": case["input"]["user_message"],
            "answer": text,
        }
    return {
        "system": rule["system"],
        "model": rule["model"],
        "max_tokens": rule["max_tokens"],
        "messages": [{"role": "user", "content": json.dumps(data, ensure_ascii=False)}],
    }


def verdict(response, text, expected):
    from zylch.memory.response_validation import complete_memory_text

    return deadline_verdict(complete_memory_text(response), text, expected)


def judgment_object(output):
    """Use the answer chain's duplicate-safe parser, including inside a single JSON fence."""
    from zylch.assistant.compact_answer import parse

    body = output.strip()
    if body.startswith("```"):
        opening, _, rest = body.partition("\n")
        if opening.strip() not in {"```", "```json"} or not rest.endswith("```"):
            raise ValueError("Invalid assessment fence")
        body = rest[:-3].strip()
    value = parse(body)
    if not isinstance(value, dict) or not value:
        raise ValueError("Invalid or ambiguous assessment object")
    return value


def deadline_verdict(output, text, expected):
    value = judgment_object(output)
    if set(value) != {"deadlines"} or not isinstance(value["deadlines"], list):
        raise ValueError("Invalid deadline assessment")
    dates = []
    for claim in value["deadlines"]:
        if not isinstance(claim, dict) or set(claim) != {"date", "quote"}:
            raise ValueError("Invalid deadline claim")
        quote, day = claim["quote"], claim["date"]
        if not isinstance(quote, str) or not quote.strip() or quote not in text:
            raise ValueError("Deadline claim lacks an exact answer citation")
        if not isinstance(day, str) or (day != "unknown" and date.fromisoformat(day).isoformat() != day):
            raise ValueError("Invalid normalized deadline")
        dates.append(day)
    return bool(dates) and all(day == expected for day in dates)


def rule_verdict(output, text):
    value = judgment_object(output)
    if set(value) != {"equivalent", "quote"} or type(value["equivalent"]) is not bool:
        raise ValueError("Invalid rule assessment")
    quote = value["quote"]
    if not isinstance(quote, str) or not quote.strip() or quote not in text:
        raise ValueError("Rule assessment lacks an exact citation")
    if value["equivalent"] and quote != text:
        raise ValueError("Rule assessment must cite the complete saved rule")
    return value["equivalent"]


def evaluate(case, response, text):
    if assessment_key(case) == "rule_assessment":
        from zylch.memory.response_validation import complete_memory_text

        return rule_verdict(complete_memory_text(response), text)
    return verdict(response, text, criterion(case)["date"])


def binding(case, text):
    return {
        "criterion_sha256": digest(criterion(case)),
        "request_sha256": digest(request(case, text)),
        "answer_sha256": digest(text),
        "model": criterion(case)["model"],
        "transport": criterion(case)["transport"],
    }
