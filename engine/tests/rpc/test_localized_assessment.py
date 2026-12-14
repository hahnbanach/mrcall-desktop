import asyncio
import hashlib

import jsonschema
import pytest

from tests.assistant.test_chain_schemas import ASSESSMENT, wire
from tests.rpc.test_company_memory_candidate import MODELS, FixtureTool, assert_settled, calls, journey
from zylch.assistant.assessment_choices import decode_assessment, issue
from zylch.llm.k3_source_audit import localized_packet
from zylch.tools.base import ToolResult, ToolStatus


@pytest.mark.parametrize("model,chain", [(MODELS[0], "published"), (MODELS[-1], "published"), (MODELS[1], "profile")])
def test_maximum_localized_assessment(journey, monkeypatch, model, chain):
    provider = journey.configure(model, chain=chain)
    tiles = [f"tile {i}" for i in range(1, 9)]
    question = "Which glaze is used in room 1 for " + ", ".join(tiles) + "?"

    def notes(room):
        return " ".join(f"Room {room} tile {i} uses jade." for i in range(1, 17))

    async def read(tool, query):
        if tool.name == "read_document":
            data = {"path": f"room-{query}.md", "text": notes(query)}
        else:
            assert tool.name == "search_local_memory"
            data = {
                "found": True,
                "results": [{"blob_id": f"card-{i}", "content": notes(i)} for i in range(13, 18)],
            }
        return ToolResult(ToolStatus.SUCCESS, data)

    monkeypatch.setattr(FixtureTool, "execute", read)
    documents = [calls(["read_document"], str(i), f"room-{i}")[0] for i in range(1, 13)]
    provider.replies = [[*documents, *calls(["search_local_memory"])], "I checked the notes."]
    provider.assess_originals = lambda fields: {
        "requirements": [
            {"phrase": t, "target": t, "need": "practice", "families": [], "direct": {"id": "", "quote": ""}}
            for t in tiles
        ]
    }

    def localized(packet, request):
        if "units" not in packet:
            passages = {v["text"]: k for k, v in packet["passages"].items()}
            return {
                "language": "en",
                "units": [
                    {
                        "text": f"Room {room} uses jade glaze on tiles 1 through 8.",
                        "spans": [passages[f"Room {room} tile {i} uses jade."] for i in range(1, 9)],
                    }
                    for room in range(1, 13)
                ],
            }
        assert localized_packet(packet, True)
        assert [len(packet[k]) for k in ("requirements", "units", "sources", "passages")] == [8, 12, 17, 272]
        assert sum(map(len, packet["options"].values())) == 864
        form = (request.get("response_format") or {}).get("json_schema") or request["output_config"]["format"]
        data = wire(form["schema"])
        assert (len(data), hashlib.sha256(data).hexdigest()) == ASSESSMENT
        decisions = []
        for i, (oid, options) in enumerate(packet["options"].items()):
            binding = ["U1", packet["units"]["U1"]["spans"][i]]
            option = next(k for k, v in options.items() if v == binding)
            decisions.append({"id": oid, "state": "covered", "choices": [option]})
        reply = {"decisions": decisions, "withdraw": []}
        jsonschema.validate(reply, form["schema"])
        return reply

    provider.localized = localized
    result = asyncio.run(journey.ask(question))
    assert result["response"] == "Room 1 uses jade glaze on tiles 1 through 8.\nroom-1.md"
    review = result["metadata"]["source_review"]
    assert len(review["support"][0]["citations"]) == 8
    assert [r["state"] for r in review["coverage_checks"][-1]["obligations"]] == ["answered"] * 8
    assert [r["purpose"] for r in review["reviews"]][-2:] == ["localized_assess", "unit_entailment"]
    assert_settled(provider)


def test_localized_domains_and_prior_withdrawal():
    packet = {
        "needs": {"O1": "practice"},
        "sources": {"R1": {"tool": "read_email"}, "R2": {"tool": "read_document"}},
        "passages": {
            "P1": {"source": "R1", "voice": "quoted", "speaker": "Lee"},
            "P2": {"source": "R1", "voice": "quoted", "speaker": "Dee"},
            "P3": {"source": "R1", "voice": "sender"},
            "P4": {"source": "R1", "voice": "unestablished"},
            "P5": {"source": "R2", "voice": "document"},
            "P6": {"source": "R1", "voice": "quoted", "speaker": "Lee"},
        },
        "units": {"U1": {"spans": ["P1"]}, "U2": {"spans": ["P5"]}, "U3": {"spans": ["P4"]}},
        "prior": ["U1", "U2"],
    }
    packet["options"] = issue(packet)
    repair = {"choice": "A1", "text": "Lee uses jade glaze.", "anchor": "P1", "support": ["P6"]}

    def assess(choices, withdraw):
        row = {"id": "O1", "state": "covered", "choices": choices}
        return decode_assessment(packet, {"decisions": [row], "withdraw": withdraw}, packet["units"])

    decisions, complete, withdrawals, valid = assess([repair], ["U2"])
    assert valid and withdrawals == ["U2"] and complete == [{"id": "O1", "units": ["U1"]}]
    assert decisions[0]["basis"] == [("O1", "P1", "direct"), ("O1", "P6", "complement")]
    for invalid in (["U3"], ["U999"], ["U1"], ["U2", "U2"], ["U2", []], "U2"):
        assert assess([repair], invalid) is None
    for other in ("P1", "P2", "P3", "P4", "P5", "P999", []):
        assert assess([{**repair, "support": [other]}], []) is None
    for changes in ({"choice": "A999"}, {"anchor": "P2"}, {"text": " "}, {"unit": "U1"}, {"support": "P6"}):
        assert assess([{**repair, **changes}], []) is None
    for invalid in ("A2", "A5", "U1", "P1", [], None):
        assert assess([invalid], []) is None
    decisions, complete, _, valid = assess(["A1", repair], [])
    assert not valid and not complete and len(decisions) == 1
    packet["needs"]["O1"] = "scoped"
    packet["options"] = issue(packet)
    assert assess([{**repair, "anchor": "P4", "support": []}], []) is None
    assert assess([{**repair, "support": ["P2"]}], []) is None


@pytest.mark.parametrize("model", [MODELS[0], MODELS[-1]])
@pytest.mark.parametrize("attack", ["foreign_source", "unissued_option", "refusal"])
def test_localized_assessment_cannot_certify_foreign_evidence(journey, model, attack):
    import httpx

    provider = journey.configure(model, chain="published")
    question = "Which glaze is used in the gallery?"
    note = "The gallery tested jade glaze."
    other = "The patio uses jade glaze."
    invented = "The gallery uses jade glaze."
    journey.documents = {
        "read_document": {"path": "trial.md", "text": note},
        "read_email": {"id": "patio", "headers": {"from_name": "Tess"}, "body_plain": other},
    }
    provider.replies = [calls(["read_document", "read_email"]), invented]

    def localized(packet, request):
        ids = {v["text"]: k for k, v in packet["passages"].items()}
        if "units" not in packet:
            return {"language": "en", "units": [{"text": note, "spans": [ids[note]]}]}
        if attack == "refusal":
            return httpx.Response(400, json={
                "type": "error",
                "error": {"type": "invalid_request_error", "message": "The compiled grammar is too large."},
            })
        choice = next(iter(packet["options"]["O1"])) if attack == "foreign_source" else "A999"
        anchor = ids[other] if attack == "foreign_source" else ids[note]
        repair = {"choice": choice, "text": invented, "anchor": anchor, "support": []}
        reply = {"decisions": [{"id": "O1", "state": "covered", "choices": [repair]}], "withdraw": []}
        jsonschema.validate(reply, request["output_config"]["format"]["schema"])
        return reply

    provider.localized = localized
    seen = []

    def entail(packet, request):
        seen.append(packet["claim"])
        return {"decision": "unsupported", "narrowed_claim": ""}

    provider.entail = entail
    result = asyncio.run(journey.ask(question))
    report = result["metadata"]["source_review"]
    assert invented not in result["response"] and not report.get("support")
    if attack == "refusal":
        assert not seen and report["provider_rejection"]["stage"] == "localized_assess"
        assert report["provider_rejection"]["status"] == 400
        assert report["reviews"][-1]["stop"] == "provider_rejected"
    else:
        assert seen == [note]
        assert_settled(provider)


@pytest.mark.parametrize(
    "attack", ["repair", "reordered", "narrow", "recovery", "merge", "new_text", "new_evidence"]
)
def test_withdrawal_follows_claim_and_citations(attack):
    import json

    from zylch.assistant import localized_answer as local, unit_entailment
    from zylch.assistant.claim_scope import identity
    from zylch.assistant.source_review import SourceReview

    question = "What does the log say about the glaze?"
    review = SourceReview(question, session=None)
    review.obligations = {"O1": {"phrase": question, "target": question, "need": "scoped"}}
    original = "The glaze is jade."
    other = "The log lists jade as the glaze."
    mixed = "The glaze is jade and it dries in ten minutes."
    body = original + " " + other
    review.reads["R1"] = {
        "tool": "read_document", "path": "log.md", "complete": True, "text": body,
        "sha256": hashlib.sha256(body.encode()).hexdigest(),
    }
    catalog = local.catalog(review)
    spans = ["P1", "P2"] if attack in ("reordered", "merge") else ["P1"]
    previous = {"text": original + "\nlog.md", "support": catalog.resolve(review, spans)}
    key = identity(previous)
    review.prior_selections = [(previous, ["O1"])]
    review.localized_approved[key] = original
    candidates = {
        "U1": {"text": original, "spans": list(reversed(spans))},
        "U2": {"text": mixed, "spans": ["P1"]} if attack in ("narrow", "recovery")
        else {"text": other, "spans": ["P2"]},
    }
    if attack == "merge":
        candidates["U3"] = {"text": original, "spans": ["P2"]}
    prior = local.include_prior(review, catalog, candidates)
    assert prior == {"U1": key}
    packet = local.assessment_packet(review, catalog, candidates, prior)
    repair = {
        "choice": "A2",
        "text": other if attack == "new_text" else original,
        "anchor": "P2" if attack in ("reordered", "new_evidence") else "P1",
        "support": ["P1"] if attack == "reordered" else [],
    }
    row = {"id": "O1", "state": "covered", "choices": ["A2" if attack == "narrow" else repair]}
    if attack == "recovery":
        row.update(state="missing", choices=[])
    if attack == "merge":
        row["choices"].append("A3")
    raw = {"decisions": [row], "withdraw": ["U1"]}
    seen = []

    async def entail(unit):
        seen.append(unit["claim"])
        review.review_calls.append({})
        if unit["claim"] == mixed:
            return json.dumps({"decision": "partially_supported", "narrowed_claim": original})
        if unit["claim"] == other and attack != "new_text":
            return json.dumps({"decision": "unsupported", "narrowed_claim": ""})
        return json.dumps({"decision": "supported", "narrowed_claim": ""})

    async def coverage(fields):
        pytest.fail("A withdrawn claim reached coverage or recovery selection")

    checked = asyncio.run(unit_entailment.verify(
        review, catalog, candidates, packet, raw, entail, coverage, coverage,
        prior=prior, excluded_links={},
    ))
    superseded = set()
    claims = local.publish(review, catalog, candidates, raw, checked, prior, superseded)
    assert superseded == {key}
    assert key not in review.approved_claims and key not in review.obligation_links
    assert review.scope_decisions[-1]["withdrawn"] == ["U1"]
    if attack in ("new_text", "new_evidence"):
        assert claims == [{"text": repair["text"] + "\nlog.md", "support": catalog.refs[repair["anchor"]]}]
        assert review.assessments["O1"]["state"] == "answered"
        return
    if attack == "merge":
        assert claims == [{"text": previous["text"], "support": catalog.refs["P1"]}]
        assert review.assessments["O1"]["state"] == "partial"
        return
    assert not claims and not checked[1] and not review.scope_decisions[-1]["units"]
    assert review.assessments["O1"]["state"] == "missing"
    assert original not in seen
    if attack in ("repair", "reordered"):
        assert decode_assessment(packet, raw, candidates) is None
        accepted = decode_assessment(packet, {**raw, "withdraw": []}, candidates)
        late = (*accepted[:2], ["U1"], True)
        assert not local.publish(review, catalog, candidates, raw, late, prior, superseded)
        assert review.assessments["O1"]["state"] == "missing"


def test_withdrawn_claim_cannot_return_through_another_option_in_chat(journey, monkeypatch):
    from tests.rpc.test_localized_answer import exercise_retained

    async def ask(question):
        provider = journey.provider
        initial = provider.localized
        extra = "The log is updated daily."
        journey.documents["read_document"]["text"] += " " + extra

        def localized(packet, request):
            result = initial(packet, request)
            if "units" not in packet:
                if not provider.current_review.prior_selections:
                    return result
                second = next(p for p, r in packet["passages"].items() if r["text"] == extra)
                result["units"].append({"text": extra, "spans": [second]})
                return result
            if not packet.get("prior"):
                return result
            assert packet["prior"] == ["U1"]
            unit = packet["units"]["U1"]
            choice = next(k for k, v in packet["options"]["O1"].items() if v == ["U2", "scoped"])
            repair = {"choice": choice, "text": unit["text"], "anchor": unit["spans"][0], "support": []}
            return {"withdraw": ["U1"], "decisions": [
                {"id": "O1", "state": "covered", "choices": [repair]},
                {"id": "O2", "state": "missing", "choices": []},
            ]}

        provider.localized = localized
        provider.verified_selection = lambda packet: {}
        result = await journey.ask(question)
        assert provider.current_review.scope_decisions[-1]["withdrawn"] == ["U1"]
        coverage = result["metadata"]["source_review"]["coverage_checks"][-1]
        assert all(r["state"] == "missing" and not r["claims"] for r in coverage["obligations"])
        return result

    exercise_retained(journey, ask, monkeypatch, "withdrawn")
