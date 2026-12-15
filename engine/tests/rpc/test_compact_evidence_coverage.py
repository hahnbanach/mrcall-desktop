"""Authenticated CHAT with synthetic originals and independent provider replies."""

import asyncio
import hashlib
import json
import time

import pytest

from tests.rpc import test_company_memory_candidate as candidate
from tests.rpc.test_company_memory_candidate import MODELS, OWNER, assert_settled, calls
from zylch.assistant import compact_answer as compact
from zylch.auth import clear_session, set_session


journey = candidate.journey
REQUESTS = ("Qui a rapporté le report des fouilles", "quelle date est proposée", "sous quelle condition")
QUESTION = ", ".join(REQUESTS) + " ?"
SOURCE = "J’ai dit à Éva que Luc avait proposé de reporter les fouilles."
ATTRIBUTED = "Élie a dit à Éva que Luc avait proposé de reporter les fouilles."
CORRECTED = "Élie a rapporté à Éva la proposition de Luc de reporter les fouilles."
LIMIT = "En 2025 seulement, une reprise le 5 mai est proposée."
DATE = "Pour 2025 seulement, la reprise est proposée le 5 mai."
CONDITION = "La reprise en 2025 exige le permis du musée."
UNSAFE = "La reprise est approuvée le 5 mai."
ROLES = [
    {"role": "speaker", "name": "Élie"},
    {"role": "reported_party", "name": "Luc"},
    {"role": "recipient", "name": "Éva"},
]


def turn(journey, model, mode):
    provider = journey.configure(model, chain="published")
    journey.documents["read_email"] = {
        "id": "excavation", "headers": {"subject": "Calendrier", "from_name": "Élise" if mode == "similar" else "Élie"},
        "body_plain": "\n\n".join((SOURCE, LIMIT, CONDITION)),
    }
    if mode == "no_header":
        del journey.documents["read_email"]["headers"]["from_name"]
    provider.replies = [calls(["read_email"]), "J’ai lu le message."]
    provider.assess_originals = lambda packet: {"requirements": [
        {"phrase": q, "target": q, "families": [], "need": "scoped", "direct": {"id": "", "quote": ""}}
        for q in REQUESTS
    ]}
    repairs = []
    rounds = []
    challenges = []

    def respond(stage, packet):
        refs = {r["text"].strip(): p for p, r in packet["documents"][0]["passages"].items()}
        if stage == "compact_write":
            first = compact.written_proposition(ATTRIBUTED, [refs[SOURCE]])
            if mode == "narrow":
                first = compact.written_proposition(ATTRIBUTED + " Les fouilles sont annulées.", [refs[SOURCE], refs[LIMIT]])
            second = compact.written_proposition(DATE, [refs[LIMIT]])
            third = compact.written_proposition(CONDITION, [refs[CONDITION]])
            if mode in ("narrow", "primary_rebind", "status_rebind", "audit_rebind", "lost_links", "too_many"):
                third = compact.written_proposition(UNSAFE, [refs[LIMIT]])
            return {"statements": [first, second] if mode == "gap" else [first, second, third]}
        if stage == "compact_repair":
            repairs.append(packet)
            if mode in ("rewrite", "reprove"):
                return {"keep": [{"unit": "U2", "passages": [refs[LIMIT]]},
                                 {"unit": "U3", "passages": [refs[CONDITION]]}],
                        "changes": [{"for": "U1", "text": CORRECTED if mode == "rewrite" else ATTRIBUTED,
                                     "passages": [refs[SOURCE], refs["Élie"]]}]}
            if mode not in ("gap", "narrow", "primary_rebind", "status_rebind", "audit_rebind", "lost_links", "too_many"):
                return ""
            changes = [{"for": "O3" if mode == "gap" else "U3",
                        "text": UNSAFE if mode.endswith("_rebind") else CONDITION,
                        "passages": [refs[CONDITION]]}]
            return {"keep": [{"unit": "U1", "passages": [refs[SOURCE]]},
                             {"unit": "U2", "passages": [refs[LIMIT]]}],
                    "changes": changes * (4 if mode == "too_many" else 1)}
        flags = {**dict.fromkeys(compact.LOCAL, True), "comparison": "not_applicable",
                 "derived": False, "independent": True, "calculations": []}
        checks = {row["id"]: {**flags, "needs": ["O2" if row["text"] == DATE else
                                                "O3" if row["text"] in (CONDITION, UNSAFE) else "O1"]}
                  for row in packet["units"]}
        anchor = refs[SOURCE]
        voices = [{"anchor": anchor, "at": anchor, "quote": SOURCE, **v} for v in ROLES]
        voices[0].update(at=refs.get("Élie", refs.get("Élise")), quote="Élise" if mode == "similar" else "Élie")
        if mode == "no_header" or mode == "reprove" and not repairs:
            voices.pop(0)
        if mode == "duplicate_proof":
            voices.append(voices[-1])
        actor_id = "U3" if repairs and mode in ("rewrite", "reprove") else "U1"
        checks[actor_id]["witnesses"] = [
            {"anchor": anchor, "at": anchor, "name": "", "role": "fact", "quote": SOURCE}, *voices
        ]
        if actor_id == "U3":
            header = refs["Élie"]
            checks[actor_id]["witnesses"].append(
                {"anchor": header, "at": header, "name": "", "role": "fact", "quote": "Élie"}
            )
        if mode == "local_context":
            checks["U2"]["witnesses"] = [{"anchor": refs[LIMIT], "at": refs[LIMIT], "name": "",
                                           "role": "fact", "quote": "une reprise le 5 mai est proposée."}]
        if repairs and mode == "lost_links":
            checks["U1"].update(needs=[], contributions=[], witnesses=[])
        if not repairs and mode == "audit_rebind":
            checks["U3"].update(supported=False)
        coverage = {oid: {"state": "covered", "gap": ""} for oid in packet["requirements"]}
        if mode == "gap" and not repairs:
            coverage["O3"] = {"state": "missing", "gap": REQUESTS[-1]}
        if mode in ("exclude", "attachment"):
            checks["U3"].update(needs=["O2", "O3"], answer_use="condition", independent=mode != "attachment")
        narrowings = [{"unit": "U1", "statement": ATTRIBUTED, "passages": [anchor]}] if mode == "narrow" and not repairs else []
        return {"language": "fr", "overall": dict.fromkeys(compact.GLOBAL, True), "narrowings": narrowings,
                "units": checks, "coverage": coverage}

    def check(packet, status):
        (challenges if status else rounds).append(packet)
        result = {}
        for uid, item in packet["propositions"].items():
            decision = "supported"
            if item["statement"] == UNSAFE and not repairs and status == (mode != "primary_rebind"):
                decision = "insufficient"
            roles = ROLES if item["statement"] in (ATTRIBUTED, CORRECTED) else []
            if mode in ("rewrite", "reprove") and roles and not repairs and status:
                roles = ROLES[1:]
            if roles and status:
                roles = {"wrong": [*ROLES[1:], {"role": "recipient", "name": "Élie"}],
                         "missing": ROLES[1:], "duplicate": [*ROLES, ROLES[0]]}.get(mode, roles)
            result[uid] = {"decision": decision, "voices": roles, "essential": [] if status else item["needs"]}
        return result

    def choose(packet, wire):
        choices = {oid: {"use": [uid for uid in packet["certified"] if oid in provider.compact_flags[uid]["needs"]],
                         "complete": True} for oid in packet["requirements"]}
        if mode == "lost_links":
            choices["O1"]["use"] = ["U1"]
        if mode == "exclude":
            choices["O2"].update(use=["U2"], exclude=["U3"])
        return choices

    provider.compact = respond
    provider.ground = lambda p, wire: check(p, False)
    provider.status = lambda p, wire: check(p, True)
    provider.choose_certified = choose
    set_session(uid=OWNER, email=OWNER + "@example.test", id_token="local-control",
                expires_at_ms=int(time.time() * 1000) + 600000)
    try:
        result = asyncio.run(journey.ask(QUESTION))
        assert_settled(provider)
        assert UNSAFE not in result["response"]
        return result["response"], result["metadata"]["source_review"], repairs, rounds, challenges
    finally:
        clear_session()


@pytest.mark.parametrize("model", [MODELS[1], MODELS[-1]])
@pytest.mark.parametrize("mode", ["correct", "wrong", "missing", "duplicate", "no_header", "similar", "duplicate_proof"])
def test_attribution_needs_exact_roles_and_witnesses(journey, model, mode):
    text, report, repairs, rounds, challenges = turn(journey, model, mode)
    assert (ATTRIBUTED in text) == (mode == "correct")
    assert DATE in text and CONDITION in text
    assert len(rounds) == len(challenges) == 1
    assert "Élie" not in json.dumps(report["stages"], ensure_ascii=False)
    if mode in ("wrong", "missing", "duplicate", "no_header"):
        reasons = repairs[0]["rejections"]["units"]["U1"]
        for reason in {"wrong": ["missing", "extra"], "missing": ["missing"], "no_header": ["extra"],
                       "duplicate": ["duplicate"]}[mode]:
            assert any(reason + "_voice" in code for code in reasons)
        assert "Élie" not in json.dumps(reasons, ensure_ascii=False)


@pytest.mark.parametrize("mode", [
    "narrow", "gap", "lost_links", "primary_rebind", "status_rebind", "audit_rebind", "too_many",
])
def test_repair_keeps_exact_units_and_rechecks_every_claim(journey, mode):
    text, report, repairs, rounds, challenges = turn(journey, MODELS[-1], mode)
    assert ATTRIBUTED in text and DATE in text
    assert (CONDITION in text) == (mode in ("gap", "narrow", "lost_links"))
    assert len(repairs) == 1
    corrected = repairs[0]["units"][0]
    assert corrected["text"] == ATTRIBUTED and len(corrected["passages"]) == 1
    assert json.loads(repairs[0]["answer"])["statements"][0]["parts"] == corrected["parts"]
    assert list(repairs[0]["unit_evidence"]["U1"]) == corrected["passages"]
    if mode == "too_many":
        assert {"stage": "repair_validation", "stop": "change_limit"} in report["stages"]
    else:
        assert len(rounds) == len(challenges) == 2
        assert rounds[-1]["propositions"]["U1"] == rounds[0]["propositions"]["U1"]
        assert not challenges[-1]["propositions"]["U1"]["witnesses"]


def test_local_witness_keeps_the_governing_period(journey):
    text, report, _, rounds, _ = turn(journey, MODELS[-1], "local_context")
    assert DATE in text
    assert rounds[0]["propositions"]["U2"]["witnesses"][0]["quote"] == LIMIT
    assert report["support"][1]["citations"][0]["quote_sha256"] == hashlib.sha256(LIMIT.encode()).hexdigest()


@pytest.mark.parametrize("mode", ["exclude", "attachment"])
def test_coverage_reflects_final_filtered_dependencies(journey, mode):
    text, report, _, _, _ = turn(journey, MODELS[-1], mode)
    assert ATTRIBUTED in text and DATE in text
    decisions = {r["id"]: r["state"] for r in report["coverage_checks"][-1]["obligations"]}
    assert decisions["O1"] == "answered" and decisions["O2"] == "partial"
    assert (CONDITION in text) == (mode == "exclude")


@pytest.mark.parametrize("mode", ["rewrite", "reprove"])
def test_corrected_attribution_requires_full_recertification(journey, mode):
    text, report, repairs, rounds, challenges = turn(journey, MODELS[1], mode)
    assert len(rounds) == len(challenges) == 2 and len(repairs) == 1
    expected = CORRECTED if mode == "rewrite" else ATTRIBUTED
    assert expected in text and DATE in text and CONDITION in text
    assert len(report["support"]) == 3
    assert rounds[-1]["propositions"]["U3"]["statement"] == expected
    assert challenges[-1]["propositions"]["U3"]["statement"] == expected
    assert len(rounds[-1]["propositions"]["U3"]["cited"]) == 2
    assert len(rounds[-1]["propositions"]["U3"]["witnesses"]) == 5
    assert not challenges[-1]["propositions"]["U3"]["witnesses"]
    reason = "status_missing_voice" if mode == "rewrite" else "grounding_extra_voice"
    assert reason in repairs[0]["rejections"]["units"]["U1"]


@pytest.mark.parametrize("model", [MODELS[1], MODELS[-1]])
@pytest.mark.parametrize("separate", [False, True])
def test_selector_silently_omitting_an_essential_answer_is_partial(journey, model, separate):
    question = "Which galleries were restored?"
    facts = ["The east gallery was restored.", "The west gallery was restored."]
    provider = journey.configure(model, chain="published")
    journey.documents["read_email"] = {
        "id": "restoration", "headers": {"subject": "Restoration report"}, "body_plain": "\n\n".join(facts),
    }
    if separate:
        journey.documents["read_email"]["body_plain"] = facts[0]
        journey.documents["read_document"] = {"path": "west.md", "text": facts[1]}
    provider.replies = [calls(["read_email", "read_document"] if separate else ["read_email"]), "I checked the report."]
    provider.assess_originals = lambda fields: {"requirements": [
        {"phrase": question, "target": question, "families": [], "need": "practice" if separate else "scoped",
         "direct": {"id": "R1", "quote": facts[0]} if separate else {"id": "", "quote": ""}}
    ]}

    def respond(stage, packet):
        if stage == "compact_write":
            refs = {row["text"].strip(): key for doc in packet["documents"] for key, row in doc["passages"].items()}
            return {"statements": [compact.written_proposition(fact, [refs[fact]]) for fact in facts]}
        flags = {**dict.fromkeys(compact.LOCAL, True), "comparison": "not_applicable",
                 "independent": True, "derived": False, "calculations": [], "needs": ["O1"]}
        return {"language": "en", "overall": dict.fromkeys(compact.GLOBAL, True),
                "units": {"U1": dict(flags), "U2": dict(flags)}, "coverage": {"O1": {"state": "covered", "gap": ""}}}

    provider.compact = respond
    provider.choose_certified = lambda packet, wire: {"O1": {"use": ["U1"], "exclude": [], "complete": True}}
    set_session(uid=OWNER, email=OWNER + "@example.test", id_token="local-control",
                expires_at_ms=int(time.time() * 1000) + 600000)
    try:
        result = asyncio.run(journey.ask(question))
        report = result["metadata"]["source_review"]
        assert facts[0] in result["response"] and facts[1] not in result["response"]
        assert report["coverage_checks"][-1]["obligations"][0]["state"] == "partial"
        selection = next(row for row in report["stages"] if row["stage"] == "publication_selection")
        assert selection.get("supplements", {}) == ({"O1": ["U2"]} if separate else {})
        assert selection["omitted"] == {"O1": ["U2"]}
        assert_settled(provider)
    finally:
        clear_session()
