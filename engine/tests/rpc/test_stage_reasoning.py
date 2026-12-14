"""A formatted chain stage that spends its whole output cap reasoning, on the Sonnet 5.5 chain routes.

Whole authenticated CHAT turns against the scripted provider of `test_company_memory_candidate`, with no
provider call. The discovery tool loop runs the profile's CHAT model; every later stage runs Claude Sonnet 5.5,
through OpenRouter on the Production route and direct on the direct route. A scripted reply that "exhausts its
cap" stops at `max_tokens` with only a reasoning block and every output token reported as reasoning, the shape of
the December 10 trial audit.
"""

# ruff: noqa: F811 - the journey fixture is imported for pytest to inject

import asyncio
import json
import time

import httpx
import pytest

from tests.rpc.test_company_memory_candidate import CHAIN, MODELS, OWNER, calls, journey  # noqa: F401

ROUTES = {"production": (MODELS[1], CHAIN[0]), "direct": (MODELS[-1], CHAIN[1])}
QUESTION = "Quando viene aperto il capanno degli attrezzi, e quando viene richiuso?"
TOPICS = ["Quando viene aperto il capanno degli attrezzi", "quando viene richiuso"]
UNLOCKED = "Il capanno viene aperto alle sette ogni mattina."
LOCKED = "Viene richiuso quando l'ultimo banco è sgombro."
# mode: (stage that exhausts its cap, how many of its replies do, what makes the repeat impossible)
MODES = {
    "audit_repeat": ("compact_audit", 1, None),
    "audit_exhausted": ("compact_audit", 2, None),
    "audit_exhausted_unstated": ("compact_audit", 2, None),
    "audit_no_time": ("compact_audit", 1, "deadline"),
    "proof_repeat": ("compact_proof", 1, None),
    "ground_repeat": ("compact_ground", 1, None),
    "status_repeat": ("compact_ground", 1, None),
    "select_repeat": ("compact_select", 1, None),
    "write_repeat": ("compact_write", 1, None),
    "access_repeat": ("source_access", 1, None),
}


def exhausted(model, cap, router):
    """A reply that spent all of `cap` reasoning: a reasoning block, no text, stopped at `max_tokens`."""
    usage = {"input_tokens": 100, "output_tokens": cap, "cache_creation_input_tokens": 0,
             "cache_read_input_tokens": 0, "output_tokens_details": {"thinking_tokens": cap}}
    if router:
        usage["cost"] = "0.00002"
    return httpx.Response(200, json={
        "id": "fixture-exhausted", "type": "message", "role": "assistant", "model": model,
        **({"provider": "Anthropic"} if router else {}),
        "content": [{"type": "thinking", "thinking": "", "signature": "fixture-signature"}],
        "stop_reason": "max_tokens", "stop_sequence": None, "usage": usage,
    })


def exercise_cap_exhaustion(journey, ask, mode, route):
    """Run `mode` on `route`; returns what the receipt and the provider saw."""
    from sqlalchemy import select

    from zylch.assistant import compact_answer as contract
    from zylch.assistant import stage_reasoning
    from zylch.assistant.answer_coverage import LANGUAGE
    from zylch.assistant.source_review import UNVERIFIED
    from zylch.auth import clear_session, set_session
    from zylch.storage import database
    from zylch.storage.models import LlmReservation, LlmUsage
    import zylch.llm.budget as ledger

    stage, failures, blocked = MODES[mode]
    model, chain = ROUTES[route]
    router = "/" in chain
    set_session(uid=OWNER, email=OWNER + "@example.test", id_token="local-control",
                expires_at_ms=int(time.time() * 1000) + 600000)
    journey.chain = "published"
    reserve = ledger.reserve
    try:
        provider = journey.configure(model)
        assert provider.chain_model == chain
        journey.documents["read_email"] = {"id": "shed-note", "headers": {"from_name": "Rhea", "subject": "Nota"},
                                           "body_plain": "\n\n".join((UNLOCKED, LOCKED))}
        provider.replies = [calls(["read_email"]), "Ho letto la nota."]
        need = {UNLOCKED: "O1", LOCKED: "O2"}
        seen = {}
        # Every reservation, in order, with the stage whose instruction it carries.
        holds = []

        def recorded(request_kwargs, transport, **kw):
            reservation = reserve(request_kwargs, transport, **kw)
            system = json.dumps(request_kwargs.get("system"), ensure_ascii=False)
            kind = next((name for name, text in (("compact_audit", contract.AUDIT), ("compact_proof", contract.PROOF),
                         ("compact_ground", contract.STATUS if mode == "status_repeat" else contract.GROUND),
                         ("compact_select", contract.SELECT))
                         if text[:80] in system), None)
            holds.append((kind, reservation.id))
            return reservation

        ledger.reserve = recorded

        def settled(reservation_id):
            with database.get_engine().connect() as conn:
                row = conn.execute(select(LlmReservation.__table__).where(
                    LlmReservation.id == reservation_id)).mappings().one()
            return row["settled_at"] is not None

        def attempt(name):
            """Count the request; True when this one exhausts its cap."""
            seen[name] = seen.get(name, 0) + 1
            if name != stage:
                return False
            if seen[name] == 2:
                # The repeat: the first request of this stage has settled its hold before this one was sent.
                first = next(rid for kind, rid in holds if kind == name) if name in (
                    "compact_audit", "compact_proof", "compact_ground", "compact_select") else None
                assert first is None or settled(first)
            if seen[name] == 1 and blocked == "deadline":
                review = provider.current_review
                # Too little time is left before the audit's own deadline for a reply as long as this one.
                review.started = time.monotonic() - (review.final_seconds - 45.5)
            return seen[name] <= failures

        def cap_of(name):
            return next(body["max_tokens"] for stage, _, body in reversed(provider.stage_log) if stage == name)

        def requirements(p):
            reply = {"requirements": [{"phrase": q, "target": q, "families": [], "need": "other",
                                       "direct": {"id": "", "quote": ""}} for q in TOPICS]}
            if mode != "audit_exhausted_unstated":
                reply["language"] = "it"
            return reply

        provider.assess_originals = requirements

        def source_access(fields, body):
            if attempt("source_access"):
                return exhausted(body["model"], body["max_tokens"], router)
            return {"instruction": "", "allowed": ["projects", "memory", "mail", "documents"]}

        provider.access = source_access

        def compact(name, p):
            ids = {r["text"].strip(): k for d in p["documents"] for k, r in d["passages"].items()}
            if attempt(name):
                return exhausted(chain, cap_of(name), router)
            if name == "compact_write":
                return {"statements": [contract.written_proposition(s, [ids[s]]) for s in (UNLOCKED, LOCKED)]}
            flags = {**dict.fromkeys(contract.LOCAL, True), "independent": True, "derived": False,
                     "comparison": "not_applicable", "calculations": []}
            return {"language": "it", "overall": dict.fromkeys(contract.GLOBAL, True), "narrowings": [],
                    "units": {row["id"]: {**flags, "needs": [need[row["text"]]]} for row in p["units"]},
                    "coverage": {o: {"state": "covered", "gap": ""} for o in p["requirements"]}}

        provider.compact = compact
        provider.delays = {"compact_audit": 1.0} if blocked == "deadline" else {}

        def prove(p, result):
            if attempt("compact_proof"):
                return exhausted(chain, cap_of("compact_proof"), router)
            docs = {k: r["text"] for d in p["documents"] for k, r in d["passages"].items()}
            return {"proofs": [{"id": row["id"], "contributions": [{"need": need[row["text"]], "fact": row["text"]}],
                                "witnesses": [{"anchor": k, "at": k, "role": "fact", "name": "", "quote": docs[k]}
                                              for k in row["passages"]]} for row in p["units"]]}

        provider.prove = prove

        def judge(p, wire):
            if mode != "status_repeat" and attempt("compact_ground"):
                return exhausted(wire["model"], wire["max_tokens"], router)
            return {uid: {"decision": "supported", "essential": r["needs"], "voices": []}
                    for uid, r in p["propositions"].items()}

        provider.ground = judge

        def status(p, wire):
            if mode == "status_repeat" and attempt("compact_ground"):
                return exhausted(wire["model"], wire["max_tokens"], router)
            return dict.fromkeys(p["propositions"], "supported")

        provider.status = status

        def choose(p, wire):
            if attempt("compact_select"):
                return exhausted(wire["model"], wire["max_tokens"], router)
            return {o: {"use": [k for k, row in p["certified"].items() if need[row["text"]] == o], "complete": True}
                    for o in p["requirements"]}

        provider.choose_certified = choose
        result = asyncio.run(ask(QUESTION))
        text = result["response"]
        report = result["metadata"]["source_review"]
        reviews = report["reviews"]
        stages = report["stages"]
        bodies = [(kind, body) for kind, _, body in provider.stage_log if kind == stage]
        rows = [r for r in reviews if r["purpose"] == stage]
        if stage == "compact_ground":
            expected = ["grounding", "status", "status"] if mode == "status_repeat" else ["grounding", "grounding", "status"]
            assert [r["check"] for r in rows] == expected
            for check, (_, body) in zip(expected, bodies, strict=True):
                instruction = contract.STATUS if check == "status" else contract.GROUND
                assert instruction[:80] in json.dumps(body["system"])
            other = 0 if mode == "status_repeat" else -1
            assert rows.pop(other)["stop"] == "end_turn"
            bodies.pop(other)
        first_cap, repeat_cap = stage_reasoning.CAPS[stage]
        if first_cap is None:
            first_cap = contract.decision_cap(stage, json.loads(bodies[0][1]["messages"][-1]["content"]))

        # The request: explicit adaptive reasoning at effort high and the stage's cap; the repeat at effort low
        # and the larger cap. The grammar is the stage's own, unchanged.
        def reasoning(body):
            return (body["thinking"]["type"], body["output_config"]["effort"], body["max_tokens"])

        asked = 1 if blocked else min(failures + 1, 2)
        assert len(bodies) == asked, [k for k, _, _ in provider.stage_log]
        assert reasoning(bodies[0][1]) == ("adaptive", "high", first_cap)
        if asked == 2:
            assert reasoning(bodies[1][1]) == ("adaptive", "low", repeat_cap)
            assert bodies[0][1]["output_config"]["format"] == bodies[1][1]["output_config"]["format"]
        if not router:
            assert all(body["thinking"]["block_binding"] == {"prefix_mismatch_behavior": "drop_block"}
                       for _, body in bodies)
        # The receipt of each attempt: its stop, its output tokens and the reasoning the provider reports.
        assert [r["stop"] for r in rows] == ["max_tokens"] * min(failures, asked) + ["end_turn"] * (asked - min(failures, asked))
        exhausted_row = rows[0]
        assert exhausted_row["output_tokens"] == first_cap and exhausted_row["reasoning_tokens"] == first_cap
        assert exhausted_row["content_blocks"] == ["thinking"] and exhausted_row["reasoning_blocks"] == 1
        assert exhausted_row["thinking"] == "adaptive" and exhausted_row["hold"] == "settled"
        if stage != "source_access":
            assert exhausted_row["effort"] == "high" and exhausted_row["output_cap"] == first_cap
            assert exhausted_row["visible_chars"] == 0 and exhausted_row["settled_micro_usd"] > 0
        if asked == 2:
            assert exhausted_row["asked_again"] == "output_cap" and rows[1]["attempt"] == 2
            assert rows[1]["output_tokens"] == (repeat_cap if failures == 2 else 10)
        else:
            assert "asked_again" not in exhausted_row
            assert {"stage": stage, "stop": "not_asked_again_deadline"} in stages
        # Every other chain stage of the turn names its reasoning in its receipt too.
        for row in reviews:
            assert "stop" in row and "output_tokens" in row and "content_blocks" in row, row["purpose"]
        requirements_body = next(body for kind, _, body in provider.stage_log if kind == "question_requirements")
        system = json.dumps(requirements_body["system"], ensure_ascii=False)
        assert json.dumps(LANGUAGE, ensure_ascii=False)[1:-1] in system
        answered = mode in ("audit_repeat", "proof_repeat", "ground_repeat", "status_repeat", "select_repeat", "write_repeat",
                            "access_repeat")
        if answered:
            assert UNLOCKED in text and LOCKED in text and report.get("support")
        else:
            # Nothing certified: the turn abstains in the question's language, as the requirements reply stated it.
            assert UNLOCKED not in text and LOCKED not in text and not report.get("support")
            language = "en" if mode == "audit_exhausted_unstated" else "it"
            assert text.startswith(UNVERIFIED[language]), text
            assert not any(s["stage"] in ("compact_ground", "compact_select") for s in stages)
        # Every hold settled, and no charge exceeded its reservation.
        until = time.monotonic() + 10
        from zylch.llm.budget import budget_snapshot

        while budget_snapshot(OWNER)["reserved_usd"] and time.monotonic() < until:
            time.sleep(0.05)
        with database.get_engine().connect() as conn:
            charges = conn.execute(select(LlmUsage.__table__)).mappings().all()
            reservations = conn.execute(select(LlmReservation.__table__)).mappings().all()
        assert len(reservations) == len(charges) == len(provider.requests)
        assert all(r["settled_at"] is not None for r in reservations)
        by_id = {r["id"]: r for r in reservations}
        assert all(0 < c["est_cost_usd"] * 1_000_000 <= by_id[c["id"]]["reserved_micro_usd"] for c in charges)
        assert all(n <= 2 for _, n in provider.concurrent_holds)
        return {"route": route, "mode": mode, "stage": stage, "text": text,
                "attempts": [{k: r.get(k) for k in ("stop", "output_tokens", "reasoning_tokens", "content_blocks",
                                                    "effort", "output_cap", "asked_again", "attempt", "hold")}
                             for r in rows],
                "requests": [reasoning(body) for _, body in bodies], "stages": stages}
    finally:
        ledger.reserve = reserve
        journey.chain = "profile"
        clear_session()


@pytest.mark.parametrize("route", ROUTES)
@pytest.mark.parametrize("mode", ["audit_repeat", "audit_exhausted", "audit_no_time", "audit_exhausted_unstated"])
def test_a_cap_exhausted_audit_is_asked_once_more_in_time(journey, mode, route):
    exercise_cap_exhaustion(journey, journey.ask, mode, route)


@pytest.mark.parametrize("mode", ["proof_repeat", "ground_repeat", "status_repeat", "select_repeat", "write_repeat", "access_repeat"])
def test_every_formatted_stage_is_asked_once_more_after_its_cap(journey, mode):
    exercise_cap_exhaustion(journey, journey.ask, mode, "production")
