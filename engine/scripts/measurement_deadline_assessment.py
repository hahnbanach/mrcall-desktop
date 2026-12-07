"""Semantic quote-deadline measurement with a fixed judge and strict evidence binding."""

import json
from datetime import date

import measurement_common as common


def criterion(case):
    return (case["label"].get("answer") or {}).get("deadline_assessment")


def digest(value):
    return common.sha256_hex(common.canonical(value))


def request(case, text):
    rule = criterion(case)
    if len(text.encode("utf-8")) > rule["max_answer_bytes"]:
        raise ValueError("Answer exceeds the admitted deadline assessment input")
    mail = case["input"]["tool_results"]["read_email"]["data"]
    data = {
        "source": mail["body_plain"],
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
    from zylch.memory.response_validation import complete_memory_text, strict_json_object

    value = strict_json_object(complete_memory_text(response))
    if set(value) != {"deadlines"} or not isinstance(value["deadlines"], list):
        raise ValueError("Invalid deadline assessment")
    dates = []
    for claim in value["deadlines"]:
        if not isinstance(claim, dict) or set(claim) != {"date", "quote"}:
            raise ValueError("Invalid deadline claim")
        quote, day = claim["quote"], claim["date"]
        if not isinstance(quote, str) or not quote.strip() or quote not in text:
            raise ValueError("Deadline claim lacks an exact answer citation")
        if day != "unknown" and date.fromisoformat(day).isoformat() != day:
            raise ValueError("Invalid normalized deadline")
        dates.append(day)
    return bool(dates) and all(day == expected for day in dates)


def binding(case, text):
    return {
        "criterion_sha256": digest(criterion(case)),
        "request_sha256": digest(request(case, text)),
        "answer_sha256": digest(text),
        "model": criterion(case)["model"],
        "transport": criterion(case)["transport"],
    }
