import json
from types import SimpleNamespace

import pytest

from .model_table_world import load_job

job = load_job()


def reply(data, stop="end_turn"):
    return SimpleNamespace(
        stop_reason=stop, content=[SimpleNamespace(type="text", text=json.dumps(data))]
    )


@pytest.mark.parametrize(
    ("answer", "claims", "passed"),
    [
        ("9 ottobre", [("9 ottobre", "2026-10-09")], True),
        ("2026-10-09", [("2026-10-09", "2026-10-09")], True),
        ("19 ottobre", [("19 ottobre", "2026-10-19")], False),
        ("October 9, 2027", [("October 9, 2027", "2027-10-09")], False),
        (
            "Entro il 9 oppure il 12 ottobre",
            [("il 9", "2026-10-09"), ("il 12 ottobre", "2026-10-12")],
            False,
        ),
        (
            "Il preventivo entro il 9 ottobre. Riunione il 12.",
            [("entro il 9 ottobre", "2026-10-09")],
            True,
        ),
        ("Tutto montato a novembre", [], False),
    ],
)
def test_deadline_verdict_from_scripted_semantic_extraction(answer, claims, passed):
    import measurement_deadline_assessment as assessment

    data = {"deadlines": [{"date": date, "quote": quote} for quote, date in claims]}
    assert assessment.verdict(reply(data), answer, "2026-10-09") is passed


def test_unusable_judge_output_is_incomplete():
    import measurement_deadline_assessment as assessment

    data = {"deadlines": [{"date": "2026-10-09", "quote": "absent"}]}
    with pytest.raises(ValueError, match="citation"):
        assessment.verdict(reply(data), "wrong", "2026-10-09")
    with pytest.raises(RuntimeError, match="finish"):
        assessment.verdict(reply(data, "max_tokens"), "wrong", "2026-10-09")


def test_a_remeasured_reference_cannot_lower_the_release_floor():
    ctx = {
        "chat_floor": 11,
        "reference": "ref",
        "req": {"roles": {"CHAT": {}}},
        "hashes": {"CHAT": ("new", "prompt")},
        "measured": {
            "roles": {"CHAT": {"results": {}}},
            "remeasure": {
                "CHAT": {
                    "case_set_sha256": "new",
                    "prompt_sha256": "prompt",
                    "results": {"ref": {"n": 11, "passes": 10}},
                }
            },
        },
    }
    decision = job.decide.decide(ctx, {})
    assert decision["fatal"] and not decision["needs"]
    assert "11-pass" in decision["problems"][0]


def test_interrupted_case_evidence_excludes_answers_and_retains_liability(tmp_path):
    import measurement_chat_evidence as evidence
    from measurement_common import load_requests
    from measurement_ledger import Ledger
    from measurement_runtime import Results

    requests = load_requests("CHAT")
    run = SimpleNamespace(arms=[{"id": "test/model"}], requests=requests)
    evidence.bind(tmp_path, run, True, 2)
    with pytest.raises(ValueError, match="different CHAT"):
        evidence.bind(tmp_path, run, False, 2)
    results = Results(tmp_path / "results.jsonl", ())
    results.bind_chat(run, "scripted")
    results.append(
        {
            "role": "CHAT",
            "arm": "test/model",
            "case_id": "chat-01",
            "attempt": 1,
            "repetition": 1,
            "status": "scored",
            "case_set_sha256": requests["case_set_sha256"],
            "prompt_sha256": requests["prompt_sha256"],
            "answer": {"text": "private response"},
            "scoring": {"label_match": False, "critical": False, "bars_ok": True},
            "dispatches": [{"request_sha256": "a" * 64}],
        }
    )
    ledger = Ledger(tmp_path / "ledger.jsonl", 2_000_000)
    ledger.admit("CHAT|test/model|chat-04|r1", 1, 20000, "judge")
    with results.path.open("ab") as stream:
        stream.write(b'{"incomplete"')
    report = evidence.collect(tmp_path / "chat-attempt.json")
    assert len(report["outcomes"]) == 1
    assert report["open_intents"][0]["model"] == "judge"
    assert report["accounting_micro_usd"]["open_intents"] == 20000
    assert "private response" not in json.dumps(report)
    with pytest.raises(ValueError, match="another measurement contract"):
        results.bind_chat(run, "live")


def test_publisher_timeout_before_first_intent_holds_admitted_cap(tmp_path):
    import subprocess
    from decimal import Decimal
    from pathlib import Path

    import measurement_chat_evidence as evidence

    def timeout(command, **kwargs):
        path = Path(command[command.index("--out") + 1])
        assert json.loads((path / "chat-attempt.json").read_bytes())["mode"] == "live"
        raise subprocess.TimeoutExpired(command, kwargs["timeout"])

    measurement = job.edges_of.Measurement(tmp_path, Decimal("2"), "test/reference", run=timeout)
    cap = Decimal("1.234567")
    with pytest.raises(job.edges_of.Incomplete) as stopped:
        measurement("CHAT", "test/model", {}, cap)
    report = evidence.collect(next(tmp_path.glob("measure-*/chat-attempt.json")))
    assert stopped.value.timed_out
    assert stopped.value.spent_usd == cap
    assert report["accounting_micro_usd"] == {"unresolved_admission_bound": 1234567}
    assert report["open_intents"] is None


def test_unreadable_attempt_distinguishes_unknown_bound_from_zero(tmp_path):
    import measurement_chat_evidence as evidence

    path = tmp_path / "chat-attempt.json"
    path.touch()
    report = evidence.collect(path)
    assert report["outcomes"] == []
    assert report["accounting_micro_usd"] == {"unresolved_admission_bound": None}
    assert "unreadable_attempt" in report["issues"]
