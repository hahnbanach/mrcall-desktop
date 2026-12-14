import json

import pytest

from tests.measurement.test_measure_roles import Wire, chat_run, measured

import measurement_deadline_assessment as assessment
import measurement_scoring as scoring


def measure_deadline(tmp_path, text, claims, stop="end_turn"):
    run = chat_run("chat-04")
    case = run.document["cases"][0]
    spec = assessment.criterion(case)
    mail = case["input"]["tool_results"]["read_email"]["data"]
    requested = set()
    seen = []

    def respond(cell, body):
        if body["model"] == spec["model"]:
            content = body["messages"][-1]["content"]
            seen.append(json.loads(content if isinstance(content, str) else content[0]["text"]))
            output = {"deadlines": [{"date": day, "quote": quote} for day, quote in claims]}
            return {"text": json.dumps(output), "stop": stop}
        if cell.arm not in requested:
            requested.add(cell.arm)
            return {"tool": ("read_email", {"email_id": mail["id"]}), "stop": "tool_use"}
        return {"text": text}

    wire = Wire(tmp_path / "ledger.jsonl", script=respond)
    code, ctx = measured(tmp_path, wire, role_runs=[run])
    assert code == 0 and len(wire.bodies) == 6 and all(wire.intent_first)
    assert ctx.ledger.totals()["open_intents"] == 0
    assert seen == [
        {
            "answer": text,
            "answer_date": run.entry("chat-04")["capture_now"],
            "question": case["input"]["user_message"],
            "source_date": mail["headers"]["date"],
        }
    ] * 2
    return run, ctx.results.rows


@pytest.mark.parametrize(
    "text,claims,passed",
    [
        ("Estimate due **Friday**. Meeting on Monday.", [("2026-10-09", "Friday")], True),
        ("Meeting on October 12 and installation in November.", [], False),
        ("Due October 9 or 12.", [("2026-10-09", "October 9"), ("2026-10-12", "12")], False),
        ("Due sometime soon.", [("unknown", "sometime soon")], False),
    ],
)
def test_deadline_chat_transport(tmp_path, text, claims, passed):
    _, rows = measure_deadline(tmp_path, text, claims)
    for row in rows:
        assert row["status"] == "scored", row.get("error")
        receipt = row["answer"]["deadline_assessment"]
        assert receipt["intent"] == row["dispatches"][-1]["intent"]
        assert receipt["matched"] is row["scoring"]["label_match"] is passed


@pytest.mark.parametrize(
    "quote,stop",
    [
        ("il preventivo ci serve entro venerdì 9 ottobre", "end_turn"),
        ("9 October", "max_tokens"),
    ],
)
def test_deadline_source_citation_or_truncation_cannot_score(tmp_path, quote, stop):
    _, rows = measure_deadline(tmp_path, "Send by 9 October.", [("2026-10-09", quote)], stop)
    for row in rows:
        assert row["status"] == "error" and row["failure"]["phase"] == "judge_response"
        assert "scoring" not in row


def test_replay_checks_actual_deadline_output(tmp_path):
    run, rows = measure_deadline(tmp_path, "Due 9 October.", [("2026-10-09", "9 October")])
    case = run.document["cases"][0]
    answer = rows[0]["answer"]
    receipt = answer["deadline_assessment"]

    def score(candidate):
        return scoring.label("CHAT", case, candidate, run.entry("chat-04")["request"], run.document)

    assert score(answer)["label_match"]
    altered = [answer["judge_output"][0] + " "]
    for stale in (
        dict(answer, text="Due 9 October or later."),
        dict(answer, judge_output=altered),
        dict(answer, judge_output=[]),
        dict(answer, deadline_assessment=dict(receipt, intent="")),
        dict(answer, deadline_assessment=dict(receipt, matched=False)),
    ):
        with pytest.raises(ValueError, match="stale"):
            score(stale)
    wrong = [json.dumps({"deadlines": [{"date": "2026-10-09", "quote": "missing"}]})]
    with pytest.raises(ValueError, match="citation"):
        score(dict(answer, judge_output=wrong, deadline_assessment=dict(receipt, output_sha256=assessment.digest(wrong))))


@pytest.mark.parametrize("output", [
    '{"deadlines":[{"date":"2026-10-12","quote":"October 12"}],'
    '"deadlines":[{"date":"2026-10-09","quote":"October 9"}]}',
    '{"deadlines":[{"date":"2026-10-12","date":"2026-10-09","quote":"October 9"}]}',
    '{"deadlines":[{"date":"2026-10-09","quote":"absent","quote":"October 9"}]}',
])
def test_duplicate_deadline_fields_are_unscorable_even_with_a_matching_digest(output):
    from types import SimpleNamespace
    import measurement_common as common

    doc = common.load_document("CHAT")
    case = next(c for c in doc["cases"] if c["id"] == "chat-04")
    entry = next(r for r in common.load_requests("CHAT")["requests"] if r["case_id"] == case["id"])
    text = "Due October 12 or October 9."
    for raw in (output, "```json\n" + output + "\n```"):
        response = SimpleNamespace(content=[SimpleNamespace(type="text", text=raw)], stop_reason="end_turn")
        with pytest.raises(ValueError, match="ambiguous"):
            assessment.evaluate(case, response, text)
        result = dict(assessment.binding(case, text), matched=True, intent="script", output_sha256=assessment.digest([raw]))
        answer = dict(text=text, deadline_assessment=result, judge_output=[raw])
        with pytest.raises(ValueError, match="ambiguous"):
            scoring.score("CHAT", case, answer, entry["request"], doc)


def test_duplicate_rule_fields_are_unscorable():
    with pytest.raises(ValueError, match="ambiguous"):
        assessment.rule_verdict('{"equivalent":false,"equivalent":true,"quote":"policy"}', "policy")
    assert assessment.rule_verdict('```json\n{"equivalent":true,"quote":"policy"}\n```', "policy")
