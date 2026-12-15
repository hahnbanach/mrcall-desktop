import asyncio
import json

import pytest

from tests.rpc import test_project_evidence_coverage as project
from tests.rpc.test_company_memory_candidate import MODELS, assert_settled, calls, review_json
from zylch.assistant import compact_answer as compact

pytest_plugins = ["tests.rpc.test_company_memory_candidate"]
authenticated = project.authenticated

QUESTION = "List every approved site."
APPROVED = "Alpha was approved."
PROPOSAL = "Beta was only proposed."
UNSAFE = "Beta was approved."


@pytest.mark.parametrize("model", [MODELS[1], MODELS[-1]])
@pytest.mark.parametrize("mode", ["status", "grounding", "audit", "rewrite", "deadline"])
def test_discovery_cannot_revive_rejected_wording(authenticated, model, mode):
    provider = project.setup(authenticated, model)
    authenticated.documents["read_email"]["body_plain"] = APPROVED + "\n" + PROPOSAL
    project.write("gamma", "notes.md", "Gamma inventory.")
    rounds = []
    challenges = []

    def discover(body):
        if body.get("tools"):
            return [{**calls(["read_email"])[0], "input": {"query": "msg", "email_id": "delivery"}}]
        packet = json.loads(body["messages"][-1]["content"])
        if "alternative_families" in packet:
            return json.dumps(
                {"kind": "retrieve", "queries": {"projects": "Gamma", "memory": "inventory"}}
            )
        if "candidates" in packet:
            return json.dumps({"open": [packet["candidates"][0]["id"]]})
        return review_json(gaps=[QUESTION])

    def respond(stage, fields):
        first = len(fields["documents"]) == 1
        if stage == "compact_repair":
            return ""
        if stage == "compact_write":
            refs = [
                pid
                for pid, row in fields["documents"][0]["passages"].items()
                if row["field"] == "body"
            ]
            second = PROPOSAL if not first and mode == "rewrite" else UNSAFE
            return {
                "statements": [
                    compact.written_proposition(s, [pid])
                    for s, pid in zip([APPROVED, second], refs, strict=True)
                ]
            }
        audit = project.verify(stage, fields)
        audit["units"]["U2"] = {
            **audit["units"]["U1"],
            "supported": not (first and mode == "audit"),
        }
        return audit

    def ground(fields, wire):
        rounds.append(fields)
        return {
            uid: "contradicted"
            if mode == "grounding" and uid == "U2" and len(rounds) == 1
            else "supported"
            for uid in fields["propositions"]
        }

    def status(fields, wire):
        challenges.append(fields)
        if mode == "deadline" and len(challenges) > 1:
            review = provider.current_review
            review.started -= review.final_seconds - 4
        return {
            uid: "contradicted"
            if mode != "grounding" and uid == "U2" and len(challenges) == 1
            else "supported"
            for uid in fields["propositions"]
        }

    provider.replies = [discover] * 12
    provider.assess_originals = lambda fields: {
        "requirements": [
            {
                "phrase": QUESTION,
                "target": QUESTION,
                "families": ["mail"],
                "need": "scoped",
                "direct": {"id": "", "quote": ""},
            }
        ]
    }
    provider.compact = respond
    provider.ground = ground
    provider.status = status
    result = asyncio.run(authenticated.ask(QUESTION))
    report = result["metadata"]["source_review"]
    assert_settled(provider)
    assert [len(r["documents"]) for r in rounds] == [1, 2]
    assert len(challenges) == len(rounds)
    assert any(r.get("project") == "gamma" and r["complete"] for r in report["reads"])
    assert rounds[-1]["propositions"]["U2"]["statement"] == (
        PROPOSAL if mode == "rewrite" else UNSAFE
    )
    assert APPROVED in result["response"] and UNSAFE not in result["response"]
    assert (PROPOSAL in result["response"]) == (mode == "rewrite")
    assert len(report["support"]) == (2 if mode == "rewrite" else 1)
    selections = [s for s in report["stages"] if s["stage"] == "publication_selection"]
    assert selections[0]["selected"] == ["U1"]
    assert selections[-1]["selected"] == (["U1", "U2"] if mode == "rewrite" else ["U1"])
    if mode == "deadline":
        assert selections[-1]["stop"] == "deadline"


@pytest.mark.parametrize(
    "mode",
    [
        "narrowing",
        "missing_audit",
        "missing_units",
        "empty_units",
        "short_row",
        "malformed_veto",
        "lost_condition",
        "whole_veto",
        "citation_only",
    ],
)
def test_displaced_statement_cannot_return_with_an_extra_passage(authenticated, mode):
    provider = project.setup(authenticated, MODELS[-1])
    authenticated.documents["read_email"]["body_plain"] = "\n".join(
        (APPROVED, PROPOSAL, "Only proposals for Beta.")
    )
    provider.replies = [calls(["read_email"]), "The record was read."]
    provider.assess_originals = lambda fields: {
        "requirements": [
            {
                "phrase": QUESTION,
                "target": QUESTION,
                "families": [],
                "need": "scoped",
                "direct": {"id": "", "quote": ""},
            }
        ]
    }
    repairs = []

    def respond(stage, fields):
        ids = [
            pid for pid, row in fields["documents"][0]["passages"].items() if row["field"] == "body"
        ]
        initial = PROPOSAL if mode == "citation_only" else UNSAFE
        if stage == "compact_write":
            return {
                "statements": [
                    compact.written_proposition(APPROVED, [ids[0]]),
                    compact.written_proposition(
                        initial, ids[1:] if mode == "citation_only" else [ids[1]]
                    ),
                ]
            }
        if stage == "compact_repair":
            repairs.append(fields)
            return {
                "keep": [{"unit": "U1", "passages": [ids[0]]}],
                "changes": [
                    {
                        "for": "O1",
                        "text": initial,
                        "passages": [ids[2]] if mode == "citation_only" else ids[1:],
                    }
                ],
            }
        malformed = {
            "missing_audit": {},
            "missing_units": {"language": "en", "overall": dict.fromkeys(compact.GLOBAL, True)},
            "empty_units": {"units": []},
            "short_row": {"units": [{"id": "U1", "supported": True}]},
            "malformed_veto": {"units": [{"id": "U1", "supported": False}]},
            "lost_condition": {"units": [{"id": "U1", "requires_units": ["U2"]}]},
            "whole_veto": {"units": [], "overall": {"consistent": False}},
        }
        if repairs and mode in malformed:
            return json.dumps(malformed[mode])
        audit = project.verify(stage, fields)
        audit["units"]["U2"] = dict(audit["units"]["U1"])
        if not repairs:
            if mode not in malformed:
                audit["narrowings"] = [{"unit": "U2", "statement": PROPOSAL, "passages": [ids[1]]}]
            audit["units"]["U2"]["witnesses"] = []
            audit["coverage"]["O1"]["state"] = "partial"
        return audit

    provider.compact = respond
    provider.choose_certified = lambda fields, wire: {
        "O1": {"use": list(fields["certified"]), "complete": len(fields["certified"]) == 2}
    }
    result = asyncio.run(authenticated.ask(QUESTION))
    report = result["metadata"]["source_review"]
    assert_settled(provider)
    assert len(repairs) == 1
    assert UNSAFE not in result["response"]
    if mode in ("malformed_veto", "lost_condition", "whole_veto"):
        assert APPROVED not in result["response"] and not report.get("support")
        return
    assert APPROVED in result["response"]
    assert (PROPOSAL in result["response"]) == (mode == "citation_only")
    assert len(report["support"]) == (2 if mode == "citation_only" else 1)
