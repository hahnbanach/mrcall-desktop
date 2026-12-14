"""Authenticated read-only CHAT turns with synthetic originals and scripted provider judgments."""

import asyncio
import json
import time

import httpx
import pytest

from tests.rpc.test_company_memory_candidate import MODELS, OWNER, FixtureTool, assert_settled, calls, journey, review_json
from zylch.assistant import compact_answer as compact
from zylch.auth import clear_session, set_session

QUESTION = "What are the market hours and admission rules?"
OPEN = "The market opens at dawn."
RULE = "All visitors enter free."
LIMIT = "This admission schedule is a draft for the island site only. Council approval is pending."
QUALIFIED = "The draft proposes free admission at the island site, pending council approval."
APPROVED = "The council approved free entry for residents on Tuesdays."
FILLER = "The exhibits are catalogued by year of acquisition. " * 90
LATER = "Revision 4 supersedes revision 3. Free admission has been withdrawn."
HISTORY = "In 2023 the market admitted all visitors free."
NAMED = "Mira reported that the island ticket office would close."
VOICE = {"role": "speaker", "name": "Mira"}


def exercise_source_status(journey, ask, mode, model, chain="published"):
    from zylch.llm.budget import budget_snapshot

    provider = journey.configure(model, chain=chain)
    repairing = mode == "repair" or mode.startswith("revive")
    set_session(uid=OWNER, email=OWNER + "@example.test", id_token="local-control",
                expires_at_ms=int(time.time() * 1000) + 600000)
    try:
        candidate = {
            "proposal": QUALIFIED, "approved": APPROVED, "attributed": NAMED, "voice": NAMED,
            "history": HISTORY, "translation": "L'entrée est gratuite pour tout le monde.",
            "misattributed": "Mira closed the island ticket office.",
        }.get(mode, RULE)
        citation = {
            "approved": APPROVED, "history": HISTORY, "attributed": NAMED, "voice": NAMED,
            "misattributed": NAMED, "wrong_source": "The island market is well attended.",
        }.get(mode, RULE)
        limit = {
            "history": "Revision 3 was in force throughout 2023.",
            "revision": "Revision 3 was in force throughout 2023.",
            "eligibility": "Free entry applies only to resident children with a valid pass.",
            "negation": "The council did not authorize this admission schedule.",
            "translation": "Il s'agit d'une proposition soumise à l'approbation du conseil.",
            "wrong_source": "See the ticket counter for admission details.",
        }.get(mode, LIMIT)
        mail = OPEN + "\n\n" + (LATER if mode in ("revision", "history") else RULE if mode == "wrong_source" else APPROVED)
        document = "\n\n".join((citation, FILLER, limit))
        journey.documents.update(read_document={"path": "schedule.md", "text": document},
                                 read_email={"id": "bulletin", "headers": {"subject": "Hours"}, "body_plain": mail})
        provider.replies = [calls(["read_email", "read_document"]), "I checked both records."]
        provider.assess_originals = lambda p: {"requirements": [{
            "phrase": QUESTION, "target": QUESTION, "families": [], "need": "practice",
            "direct": {"id": "R1", "quote": OPEN} if p["originals"] and not repairing else {"id": "", "quote": ""},
        }]}
        replacement = QUALIFIED if mode == "repair" else candidate.upper() + "!" if mode == "revive_case" else candidate
        groundings = []
        challenges = []
        selections = []
        repairs = []

        def write_or_audit(stage, fields):
            ids = {row["text"].strip(): key for d in fields["documents"] for key, row in d["passages"].items()}
            cited = [ids[citation]]
            if mode in ("proposal", "repair", "revive_reduce", "revive_reorder"):
                cited.append(ids[limit])
            if stage == "compact_write":
                draft = candidate + " The pool is closed." if mode == "narrow" else candidate
                return {"statements": [compact.written_proposition(OPEN, [ids[OPEN]]),
                                       compact.written_proposition(draft, cited)]}
            if stage == "compact_repair":
                repairs.append(fields["rejections"])
                if not repairing:
                    return ""
                assert fields["rejections"]["units"]["U2"] == ["source_status"]
                refs = {"revive_other": [ids[APPROVED]], "revive_reduce": [ids[citation]],
                        "revive_reorder": list(reversed(cited))}.get(mode, [ids[citation], ids[limit]])
                return {"keep": [{"unit": "U1", "passages": [ids[OPEN]]}],
                        "changes": [{"for": "U2", "text": replacement, "passages": refs}]}
            flags = {**dict.fromkeys(compact.LOCAL, True), "comparison": "not_applicable",
                     "derived": False, "independent": True, "calculations": [], "needs": ["O1"]}
            checks = {row["id"]: dict(flags) for row in fields["units"]}
            if mode in ("condition", "dependent", "draft", "repair", "revive"):
                checks["U2"].update(answer_use="condition")
            if mode == "dependent":
                checks["U1"].update(independent=False, requires_units=["U2"])
                checks["U2"].update(independent=False)
            if mode == "omitted":
                checks["U2"].update(needs=[], contributions=[])
            if mode in ("attributed", "voice", "misattributed"):
                checks["U2"]["witnesses"] = [
                    {"anchor": cited[0], "at": cited[0], "role": "fact", "name": "", "quote": NAMED},
                    {"anchor": cited[0], "at": cited[0], **VOICE, "quote": NAMED},
                ]
            return {"language": "en", "overall": dict.fromkeys(compact.GLOBAL, True), "units": checks,
                    "narrowings": [{"unit": "U2", "statement": candidate, "passages": cited}] if mode == "narrow" else [],
                    "coverage": {"O1": {"state": "covered", "gap": ""}}}

        def primary(fields, wire):
            groundings.append(fields)
            assert all(item["witnesses"] and item["contributions"] for item in fields["propositions"].values())
            if mode == "deadline":
                provider.current_review.started -= provider.current_review.final_seconds - 5
            if mode == "budget":
                import os
                from pathlib import Path
                from tests.rpc.test_company_memory_candidate import atomic_rewrite
                settings = Path(os.environ["ZYLCH_PROFILE_DIR"]) / ".env"
                atomic_rewrite(settings, settings.read_text().replace("LLM_DAILY_BUDGET_USD=20", "LLM_DAILY_BUDGET_USD=0.005"))
            if mode == "calls":
                from zylch.assistant.unit_entailment import MAX_CALLS
                provider.current_review.status_call_count = MAX_CALLS
            return {uid: "contradicted" if mode == "primary_veto" and uid == "U2" else "supported"
                    for uid in fields["propositions"]}

        def status(fields, wire):
            challenges.append(fields)
            original = groundings[-1]
            assert fields["basic_answer"] == {}
            for key in ("question", "requirements", "documents"):
                assert fields[key] == original[key]
            assert fields["propositions"] == {
                uid: {**item, "witnesses": [], "contributions": [], "calculations": [],
                      "needs": list(fields["requirements"])}
                for uid, item in original["propositions"].items()
            }
            full = "".join(p["text"] for p in fields["documents"][1]["passages"].values() if p["field"] == "body")
            assert full == document
            assert len([m for m in wire["messages"] if m["role"] == "user"]) == 1
            if mode == "refusal":
                return httpx.Response(400, json={"type": "error", "error": {
                    "type": "invalid_request_error", "message": "Controlled status rejection."}})
            if mode == "missing":
                return {"U1": "supported"}
            if mode == "duplicate":
                row = {"id": "U1", "decision": "supported", "essential": [], "voices": []}
                return json.dumps({"verdicts": [row, row]})
            if mode == "malformed":
                return {"U1": "supported", "U2": {"decision": "supported", "voices": []}}
            if mode == "empty":
                return ""
            result = {}
            for uid, item in fields["propositions"].items():
                statement = item["statement"]
                decision = "supported" if statement in (OPEN, APPROVED, HISTORY, QUALIFIED, NAMED) or mode in (
                    "primary_veto", "invalid_links") else "uncertain" if mode == "uncertain" else "contradicted" if mode in (
                    "revision", "negation") else "insufficient"
                if mode.startswith("revive") and len(challenges) > 1:
                    decision = "supported"
                result[uid] = {"decision": decision, "essential": ["O1"] if mode == "invalid_links" and uid == "U2" else [],
                               "voices": [VOICE] if statement == NAMED and mode != "voice" else []}
            return result

        def choose(fields, wire):
            selections.append(fields["certified"])
            if mode == "absent_selection":
                return ""
            return {"O1": {"use": ["U1", "U2"], "complete": True}}

        provider.compact = write_or_audit
        provider.ground = primary
        provider.status = status
        provider.choose_certified = choose
        provider.link_requirements = lambda p, wire: {"links": [{"id": "O1", "use": list(p["candidates"])}]}
        result = asyncio.run(ask(QUESTION))
        text = result["response"]
        report = result["metadata"]["source_review"]
        positive = mode in ("proposal", "approved", "attributed", "history")
        abstain = mode in ("dependent", "missing", "duplicate", "malformed", "empty", "deadline", "calls", "refusal", "budget")
        assert (candidate in text) == positive, text
        if mode.startswith("revive"):
            assert replacement not in text
        assert (OPEN in text) == (not abstain), text
        assert (QUALIFIED in text) == (mode in ("repair", "proposal"))
        assert len(report.get("support", [])) == (0 if abstain else 2 if positive or mode == "repair" else 1)
        assert all(candidate not in [c["text"] for c in selected.values()] for selected in selections) or positive
        assert groundings[0]["propositions"]["U2"]["statement"] == candidate
        admissions = [s for s in report["stages"] if s["stage"] == "status_admission"]
        assert admissions and all(NAMED not in json.dumps(row) and "Mira" not in json.dumps(row) for row in admissions)
        if mode in ("deadline", "calls", "budget"):
            assert not challenges
            assert admissions[0]["stop"] == ("insufficient_budget" if mode == "budget" else "not_admitted")
        else:
            assert len(challenges) == len(groundings)
            assert [r["check"] for r in report["reviews"] if r["purpose"] == "compact_ground"] == [
                "grounding", "status"] * len(challenges)
        if repairing:
            assert repairs and len(challenges) == 2
            if mode == "revive_reorder":
                assert "U2" not in challenges[1]["propositions"]
            else:
                assert challenges[1]["propositions"]["U2"]["statement"] == replacement
        sent = [provider.holds[i] for i, (stage, _, _) in enumerate(provider.stage_log) if stage == "compact_ground"]
        expected = [s["bound_micro_usd"] for s in report["stages"]
                    if s["stage"] in ("grounding_admission", "status_admission")
                    and s.get("stop") not in ("not_admitted", "insufficient_budget")]
        assert sent == expected
        if mode == "refusal":
            assert report["provider_rejection"]["status"] == 400
            assert (budget_snapshot(OWNER)["reserved_usd"] > 0) == ("/" in model)
        else:
            assert_settled(provider)
        return report
    finally:
        clear_session()


@pytest.mark.parametrize("model", [MODELS[1], MODELS[-1]])
@pytest.mark.parametrize("mode", [
    "draft", "proposal", "approved", "history", "revision", "eligibility", "negation", "translation",
    "wrong_source", "attributed", "voice", "misattributed", "condition", "dependent", "supplement", "omitted",
    "repair", "revive", "revive_case", "revive_reduce", "revive_reorder", "revive_other", "narrow", "primary_veto", "invalid_links", "missing", "duplicate", "malformed",
    "empty", "uncertain", "absent_selection", "deadline", "calls", "budget", "refusal",
])
def test_source_status(journey, mode, model):
    exercise_source_status(journey, journey.ask, mode, model)


def test_incomplete_original_cannot_supply_a_status_or_local_fact(journey):
    provider = journey.configure(MODELS[-1], chain="published")
    journey.documents.update(
        read_document={"path": "schedule.md", "text": RULE + FILLER * 20 + LIMIT},
        read_email={"id": "hours", "headers": {"subject": "Hours"}, "body_plain": OPEN},
    )
    provider.replies = [calls(["read_email", "read_document"]), "I read the schedule."]

    def compact_reply(stage, fields):
        assert [d["id"] for d in fields["documents"]] == ["R1"]
        if stage == "compact_write":
            pid = next(k for k, row in fields["documents"][0]["passages"].items() if row["text"] == OPEN)
            return {"statements": [compact.written_proposition(OPEN, [pid]),
                                   compact.written_proposition(RULE, ["P999"])]}
        if stage == "compact_repair":
            return ""
        flags = {**dict.fromkeys(compact.LOCAL, True), "comparison": "not_applicable",
                 "derived": False, "independent": True, "calculations": [], "needs": ["O1"]}
        return {"language": "en", "overall": dict.fromkeys(compact.GLOBAL, True),
                "units": {"U1": flags, "U2": flags}, "coverage": {"O1": {"state": "covered", "gap": ""}}}

    provider.compact = compact_reply
    set_session(uid=OWNER, email=OWNER + "@example.test", id_token="local-control",
                expires_at_ms=int(time.time() * 1000) + 600000)
    try:
        result = asyncio.run(journey.ask(QUESTION))
        report = result["metadata"]["source_review"]
        assert [r["complete"] for r in report["reads"]] == [True, False]
        assert [s["ids"] for s in report["stages"] if s["stage"] == "status_admission"] == [["U1"]]
        assert OPEN in result["response"] and RULE not in result["response"]
        assert_settled(provider)
    finally:
        clear_session()


def test_status_enrollment_is_distinct_from_the_witness_check(journey):
    from copy import deepcopy
    from zylch.llm.k3_source_audit import matches

    exercise_source_status(journey, journey.ask, "draft", MODELS[1], chain="profile")
    checks = [body for stage, _, body in journey.provider.stage_log if stage == "compact_ground"]
    assert len(checks) == 2

    def request(body, fields):
        return {"model": MODELS[1], "system": body["messages"][0]["content"],
                "messages": [{"role": "user", "content": json.dumps(fields, ensure_ascii=False)}],
                "thinking": {"type": "adaptive"}, "service_tier": "standard_only", "max_tokens": body["max_tokens"],
                "output_config": {"effort": "low", "format": compact.schema("compact_ground", fields)}}

    primary, status = [json.loads(body["messages"][1]["content"]) for body in checks]
    assert matches(request(checks[0], primary)) and matches(request(checks[1], status))
    assert not matches(request(checks[0], status)) and not matches(request(checks[1], primary))
    for key in ("witnesses", "contributions"):
        altered = deepcopy(status)
        altered["propositions"]["U2"][key] = primary["propositions"]["U2"][key]
        assert not matches(request(checks[1], altered))
    assert not matches(request(checks[1], {**status, "basic_answer": primary["basic_answer"]}))


def test_cached_grounding_requires_both_checks_on_the_complete_context(monkeypatch):
    from zylch.assistant.source_review import SourceReview
    from zylch.llm import budget

    monkeypatch.setattr(budget, "budget_snapshot", lambda owner: {"exceeded": False, "remaining_usd": None})
    review = SourceReview(QUESTION, session=None)
    packet = {"question": QUESTION, "requirements": {"O1": QUESTION}, "documents": [{"id": "R1", "body": RULE}]}
    item = {"statement": RULE, "parts": [{"text": RULE, "passages": ["P1"]}], "cited": ["P1"],
            "needs": ["O1"], "calculations": [], "contributions": [{"need": "O1", "fact": RULE}],
            "witnesses": [{"anchor": "P1", "at": "P1", "role": "fact", "name": "", "quote": RULE}]}
    policies = []

    async def bound(stage, fields, policy):
        return 0

    async def dispatch(stage, fields, policy, latest):
        policies.append(policy)
        status = policy == compact.STATUS
        return json.dumps({"verdicts": [{
            "id": "U1", "decision": "insufficient" if status and len(policies) > 2 else "supported",
            "essential": [] if status else ["O1"], "voices": [],
        }]})

    def confirm():
        return asyncio.run(compact.confirm_propositions(review, packet, {"U1": item}, dispatch, 500, bound))

    assert confirm() == confirm() == {"U1": ["O1"]}
    packet["documents"].append({"id": "R2", "body": LATER})
    assert confirm() == confirm() == {}
    item["statement"] = QUALIFIED
    item["parts"][0]["text"] = QUALIFIED
    item["contributions"][0]["fact"] = QUALIFIED
    assert confirm() == {}
    assert policies == [compact.GROUND, compact.STATUS] * 3


@pytest.mark.parametrize("counter, admission", [
    ("unit_call_count", "grounding_admission"), ("status_call_count", "status_admission"),
])
def test_answer_reuse_and_exhaustion_across_source_reads(monkeypatch, counter, admission):
    from types import SimpleNamespace
    from zylch.assistant.compact_sources import Originals
    from zylch.assistant.source_review import SourceReview
    from zylch.assistant.unit_entailment import MAX_CALLS
    from zylch.llm import budget

    monkeypatch.setattr(budget, "budget_snapshot", lambda owner: {"exceeded": False, "remaining_usd": None})
    review = SourceReview(QUESTION, session=None)
    review.final_seconds = 100
    review.obligations = {"O1": {"target": QUESTION}}
    review.reads = {"R1": {"tool": "read_document", "complete": True, "text": OPEN, "path": "hours.md"}}
    setattr(review, counter, MAX_CALLS - 1)
    client = SimpleNamespace(transport="synthetic", model=MODELS[-1])
    policies = []

    async def bound(stage, fields, policy=None):
        return 0

    async def call(fields, policy, stage):
        policies.append(policy)
        if policy == compact.WRITE:
            return json.dumps({"statements": [compact.written_proposition(OPEN, ["P2"])]})
        if policy == compact.AUDIT:
            return json.dumps({
                "language": "en", "overall": dict.fromkeys(compact.GLOBAL, True), "narrowings": [],
                "units": [{"id": "U1", **dict.fromkeys(compact.LOCAL, True), "comparison": "not_applicable",
                           "independent": True, "derived": False, "calculations": [], "needs": ["O1"],
                           "answer_use": "answer", "requires_units": []}],
                "coverage": [{"id": "O1", "state": "covered", "gap": ""}],
            })
        if policy == compact.PROOF:
            return json.dumps({"proofs": [{
                "id": "U1", "contributions": [{"need": "O1", "fact": OPEN}],
                "witnesses": [{"anchor": "P2", "at": "P2", "quote": OPEN, "role": "fact", "name": ""}],
            }]})
        if policy == compact.SELECT:
            return json.dumps({"decisions": [{"id": "O1", "use": ["U1"], "exclude": [], "complete": True}]})
        assert stage == "compact_ground"
        return json.dumps({"verdicts": [{"id": "U1", "voices": [], "decision": "supported",
                                         "essential": [] if policy == compact.STATUS else ["O1"]}]})

    def run():
        return asyncio.run(compact.answer(review, Originals(review), call, client, bound))[0]

    assert run() == run() and policies.count(compact.STATUS) == 1
    assert policies.count(compact.SELECT) == 1 and getattr(review, counter) == MAX_CALLS
    review.reads["R2"] = {"tool": "read_document", "complete": True, "text": LATER, "path": "notice.md"}
    assert run() == []
    assert policies.count(compact.STATUS) == 1 and policies.count(compact.SELECT) == 1
    assert policies.count(compact.GROUND) == (1 if counter == "unit_call_count" else 2)
    assert review.stages[-1]["stage"] == admission and review.stages[-1]["stop"] == "not_admitted"
    assert getattr(review, counter) == MAX_CALLS


@pytest.mark.parametrize("mode", ["initial_overflow", "veto_overflow", "prior_overflow",
                                  "veto_again", "prior_revoked", "prior_renewed"])
def test_status_after_discovery(journey, monkeypatch, mode):
    execute = FixtureTool.execute

    async def lookup(tool, query="", **kwargs):
        return await execute(tool, query or kwargs.get("email_id", ""), **kwargs)

    monkeypatch.setattr(FixtureTool, "execute", lookup)
    provider = journey.configure(MODELS[-1], chain="published")
    prior = mode.startswith("prior_")
    initial = mode == "initial_overflow"
    overflow = mode.endswith("_overflow")
    claim = OPEN if prior else RULE
    journey.documents = {
        "read_document": {"path": "schedule.md", "text": "\n\n".join([claim, FILLER, LIMIT])},
        "search_local_emails": {"matches": [{"id": "hours", "subject": "Hours"}]},
        "search_local_memory": {"results": []},
        "read_email": {"id": "hours", "headers": {"subject": "Hours"},
                       "body_plain": "Unrelated inventory.\n" * (1620 if overflow else 3)},
    }
    previous = []

    def search(body):
        previous.extend(provider.current_review.prior_selections)
        return json.dumps({"kind": "retrieve", "queries": {"mail": "hours"}})

    provider.replies = [calls(["read_document", "read_email"] if initial else ["read_document"]),
                        "Here is the report.", search, json.dumps({"open": ["C1"]})]
    provider.assess_originals = lambda f: {"requirements": [{
        "phrase": QUESTION, "target": QUESTION, "families": [] if initial else ["mail"],
        "need": "other", "direct": {"id": "", "quote": ""},
    }]}

    def write_or_audit(stage, fields):
        if stage == "compact_repair":
            return ""
        if stage == "compact_write":
            pid = next(k for k, row in fields["documents"][0]["passages"].items() if row["text"].strip() == claim)
            return {"statements": [compact.written_proposition(claim, [pid])]}
        flags = {**dict.fromkeys(compact.LOCAL, True), "comparison": "not_applicable",
                 "independent": True, "derived": False, "calculations": [], "needs": ["O1"]}
        return {"language": "en", "overall": dict.fromkeys(compact.GLOBAL, True), "units": {"U1": flags},
                "coverage": {"O1": {"state": "covered", "gap": ""}}}

    def localized(fields, body):
        if prior:
            return ""
        if "units" not in fields:
            pid = next(k for k, row in fields["passages"].items() if row["text"].strip() == claim)
            return {"language": "en", "units": [{"text": claim, "spans": [pid]}]}
        return {"decisions": [{"id": "U1", "action": "keep", "text": "", "spans": [], "requirements": ["O1"]}],
                "complete": ["O1"]}

    provider.compact = write_or_audit
    provider.localized = localized
    provider.choose_certified = lambda f, b: {"O1": {"use": ["U1"], "complete": False}}
    provider.status = lambda f, b: {
        "U1": "supported" if prior and (len(f["documents"]) == 1 or mode == "prior_renewed") else "insufficient"
    }
    set_session(uid=OWNER, email=OWNER + "@example.test", id_token="local-control",
                expires_at_ms=int(time.time() * 1000) + 600000)
    try:
        result = asyncio.run(journey.ask(QUESTION))
        report = result["metadata"]["source_review"]
        assert any(row["tool"] == "read_email" and row["complete"] for row in report["reads"])
        assert bool(previous) == prior
        assert (claim in result["response"]) == (mode == "prior_renewed")
        assert bool(report.get("support")) == (mode == "prior_renewed")
        assert not {"localized_generate", "localized_assess", "unit_entailment"}.intersection(
            row["purpose"] for row in report["reviews"])
        assert [r["check"] for r in report["reviews"] if r["purpose"] == "compact_ground"] == [
            "grounding", "status"] * (0 if initial else 1 if overflow else 2)
        assert any(s["stage"] == "compact_admission" and s["stop"] == "incomplete_context"
                   for s in report["stages"]) == overflow
        assert_settled(provider)
    finally:
        clear_session()


def test_authenticated_memory_card_without_original_keeps_localized_review(journey):
    provider = journey.configure(MODELS[-1], chain="published")
    journey.documents = {"search_local_memory": {
        "found": True, "results": [{"blob_id": "hours-card", "content": OPEN}],
    }}
    provider.replies = [calls(["search_local_memory"]), OPEN, review_json([(OPEN, "R1.1", OPEN)])]
    set_session(uid=OWNER, email=OWNER + "@example.test", id_token="local-control",
                expires_at_ms=int(time.time() * 1000) + 600000)
    try:
        result = asyncio.run(journey.ask("Which hours are recorded on the market card?"))
        report = result["metadata"]["source_review"]
        assert OPEN in result["response"] and "Company memory card" in result["response"]
        assert report["support"][0]["citations"][0]["id"] == "R1.1"
        assert any(r["purpose"] == "localized_generate" for r in report["reviews"])
        assert_settled(provider)
    finally:
        clear_session()
