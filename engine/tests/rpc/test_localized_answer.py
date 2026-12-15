import asyncio
import json
import time

import httpx
import pytest

from tests.rpc.test_company_memory_candidate import MODELS, assert_settled, atomic_rewrite, calls, journey
from zylch.assistant.source_review import SourceReview


def exercise(journey, ask, monkeypatch, variant="correct", model=None):
    provider = journey.configure(model or MODELS[1])
    question = "Comment l’équipe règle-t-elle la pompe et le séchoir ?"
    pump = "On night shifts we set the pump to two."
    dryer = "The dryer test used setting six."
    email = "We now run the dryer at five."
    correct = "L’équipe de nuit règle la pompe sur deux."
    experiment = "Le registre indique un essai du séchoir au niveau six."
    invented = "L’équipe utilise le niveau six pour le séchoir en production."
    journey.documents = {
        "read_document": {"path": "night-log.md", "text": pump + " " + dryer},
        "read_email": {
            "id": "correction",
            "headers": {"from_name": "Morgan", "date": "2024-06-02"},
            "body_plain": email,
        },
    }
    if variant == "unknown_voice":
        journey.documents["read_email"]["body_plain"] = "Forwarded message:\n> " + email
    intros = {
        "named_voice": "Bob wrote:",
        "dated_voice": "On Tuesday Bob wrote:",
        "dated_comma_voice": "On Tuesday, Bob wrote:",
        "ambiguous_voice": "Bob or Sam wrote:",
        "dated_ambiguous_voice": "On Tuesday, Bob or Sam wrote:",
    }
    if variant in intros:
        intro = intros[variant]
        journey.documents["read_email"]["body_plain"] = "> " + intro + "\n>> " + email
    provider.requirements = lambda q: {
        "requirements": [
            {"phrase": "la pompe", "target": "The pump setting.", "families": []},
            {"phrase": "le séchoir", "target": "The dryer setting.", "families": []},
        ]
    }
    provider.replies = [calls(["read_document", "read_email"]), invented]
    assessment_count = 0

    def empty():
        return httpx.Response(
            200,
            json={
                "model": provider.model,
                "usage": {"prompt_tokens": 140, "completion_tokens": 2048, "cost": "0.00002"},
                "choices": [
                    {"finish_reason": "length", "message": {"role": "assistant", "content": None}}
                ],
            },
        )

    def localized(packet, body):
        nonlocal assessment_count
        options = {v["text"]: p for p, v in packet["passages"].items()}
        if "units" not in packet:
            if variant == "refused":
                return httpx.Response(
                    200,
                    json={
                        "model": provider.model,
                        "usage": {"prompt_tokens": 140, "completion_tokens": 10, "cost": "0.00002"},
                        "choices": [
                            {
                                "finish_reason": "content_filter",
                                "message": {"role": "assistant", "content": None},
                            }
                        ],
                    },
                )
            if variant == "empty_generation":
                return empty()
            mail = next(p for p, r in packet["passages"].items() if r["source"] == "R2")
            return {
                "language": "fr",
                "units": [
                    {"text": correct, "spans": [options[pump]]},
                    {"text": invented, "spans": [options[dryer]]},
                    {"text": "Morgan signale un réglage de cinq.", "spans": [mail]},
                ],
            }
        assessment_count += 1
        if variant == "empty_assess" or variant == "retry" and assessment_count == 1:
            return empty()
        checked = [
            {"id": "U1", "action": "keep", "text": "", "spans": [], "requirements": ["O1"]},
            {
                "id": "U2",
                "action": "replace",
                "text": experiment,
                "spans": [options[dryer]],
                "requirements": ["O2"],
            },
            {"id": "U3", "action": "drop", "text": "", "spans": [], "requirements": []},
        ]
        if variant == "bad_ref":
            checked[1]["spans"] = ["P999"]
        if variant == "unknown_voice" or variant in intros:
            checked[2] = {
                "id": "U3",
                "action": "keep",
                "text": "",
                "spans": [],
                "requirements": ["O2"],
            }
        if variant in intros:
            mail = next(p for p, r in packet["passages"].items() if r["source"] == "R2")
            checked[2].update(
                action="replace", text="Bob signale un réglage de cinq.", spans=[mail]
            )
        return {"decisions": checked, "complete": ["O1"]}

    provider.localized = localized
    if variant == "late":
        original = SourceReview.observe

        def delayed(review, *args):
            original(review, *args)
            if review.has_original():
                review.started = time.monotonic() - review.final_seconds + 8

        monkeypatch.setattr(SourceReview, "observe", delayed)
    r = asyncio.run(ask(question))
    text = r["response"]
    review = r["metadata"]["source_review"]
    stages = [c["purpose"] for c in review.get("reviews", [])]
    if variant in ("empty_assess", "empty_generation", "late", "refused"):
        assert not review.get("support") and invented not in text and correct not in text
        assert (
            stages.count("localized_generate")
            == {"empty_assess": 1, "empty_generation": 2, "late": 0, "refused": 1}[variant]
        )
    else:
        assert correct in text and invented not in text
        assert (experiment in text) == (variant != "bad_ref")
        assert "le séchoir" in text and "Les sources examinées" in text
        assert stages.count("localized_generate") == 1
        assert stages.count("localized_assess") == (2 if variant == "retry" else 1)
        if variant in ("named_voice", "dated_voice", "dated_comma_voice"):
            assert (
                "Bob signale un réglage de cinq.\nMessage de Morgan · 2024-06-02 · "
                "Citation dans le message · Bob"
            ) in text.split("\n\n")
        if variant in ("ambiguous_voice", "dated_ambiguous_voice"):
            assert (
                "Bob signale un réglage de cinq." not in text
                and "ne permet pas d’identifier" in text
            )
        if variant == "unknown_voice":
            assert "Morgan signale" not in text and "ne permet pas d’identifier" in text
        assert all(r["citations"] for r in review["support"])
        assert all(
            u["spans"] and u["decision_sha256"] for u in review["scope_decisions"][-1]["units"]
        )
    assert_settled(provider)
    return {
        "scenario": variant,
        "calls": stages,
        "settled": True,
        **({"response": text} if variant in intros else {}),
    }


@pytest.mark.parametrize(
    "variant",
    [
        "correct",
        "retry",
        "bad_ref",
        "unknown_voice",
        "named_voice",
        "ambiguous_voice",
        "dated_voice",
        "dated_comma_voice",
        "dated_ambiguous_voice",
        "refused",
        "late",
        "empty_assess",
        "empty_generation",
    ],
)
def test_localized_company_answer(journey, monkeypatch, variant):
    exercise(journey, journey.ask, monkeypatch, variant)


@pytest.mark.parametrize("model", [MODELS[0], MODELS[-1]])
def test_other_enrolled_chat_transport(journey, monkeypatch, model):
    exercise(journey, journey.ask, monkeypatch, model=model)


def exercise_retained(journey, ask, monkeypatch, variant):
    from tests.rpc.test_company_memory_candidate import FixtureTool

    # A plan, selection or confirmation reply that reaches its cap is asked once more, and the turn then runs
    # as "retained" does. With no time left before the discovery deadline it is not asked again, and the turn
    # keeps what it had verified.
    scenario = variant
    again = {
        "plan_again": "coverage_plan",
        "plan_no_time": "coverage_plan",
        "selection_again": "original_selection",
        "confirmation_again": "original_selection_confirmation",
    }.get(variant)
    if again:
        variant = "retained"
    asked = []
    original = FixtureTool.execute

    def exhaust():
        from pathlib import Path
        import os

        settings = Path(os.environ["ZYLCH_PROFILE_DIR"]) / ".env"
        atomic_rewrite(settings, settings.read_text().replace("LLM_DAILY_BUDGET_USD=20", "LLM_DAILY_BUDGET_USD=0"))

    async def lookup(tool, query="", **kwargs):
        if variant == "budget_empty" and tool.name == "search_local_emails":
            exhaust()
        if variant == "budget_failure" and tool.name == "read_email":
            exhaust()
            return await original(tool, "failure")
        return await original(tool, query or kwargs.get("email_id", ""), **kwargs)

    monkeypatch.setattr(FixtureTool, "execute", lookup)
    provider = journey.configure(MODELS[1])
    question = "Which berth is open and who authorized it?"
    berth = "Berth J is open."
    checked = "The open berth is J."
    journey.documents = {
        "read_document": {"path": "ledger.md", "text": berth},
        "search_local_emails": {"matches": [{"id": "change", "subject": "Assignment"}]},
        "read_email": {
            "id": "change",
            "headers": {"from_name": "Ada"},
            "body_plain": "I authorized berth J. The amended order assigns berth C.",
        },
    }
    if variant == "budget_empty":
        journey.documents["search_local_emails"] = {"matches": []}
    provider.requirements = lambda q: {
        "requirements": [
            {"phrase": "Which berth is open", "target": "Open berth.", "families": []},
            {
                "phrase": "who authorized it",
                "target": "The authorizing person.",
                "families": ["mail"],
            },
        ]
    }

    def cut(stage):
        asked.append(stage)
        if stage == again and asked.count(stage) == 1:
            if scenario == "plan_no_time":
                # Less time is left before the discovery deadline than this reply took.
                current = provider.current_review
                current.started = time.monotonic() - current.discovery_seconds + 0.001
            # The reply spends its whole cap before any visible output.
            return httpx.Response(
                200,
                json={
                    "model": provider.model,
                    "choices": [
                        {"finish_reason": "length", "message": {"role": "assistant", "content": ""}}
                    ],
                    "usage": {"prompt_tokens": 100, "completion_tokens": 2048, "cost": "0.00002"},
                },
            )

    def route(body):
        if body.get("tools"):
            return (
                calls(["read_document"])
                if len(provider.scripted_requests) == 1
                else "Read the notice."
            )
        packet = json.loads(body["messages"][-1]["content"])
        if "alternative_families" in packet:
            return cut("coverage_plan") or json.dumps(
                {"kind": "retrieve", "queries": {"mail": "Assignment"}}
            )
        chosen = json.dumps({"open": [packet["candidates"][0]["id"]]})
        if "Make an independent selection" in json.dumps(body["messages"][:-1]):
            return cut("original_selection_confirmation") or chosen
        if scenario == "confirmation_again":
            # Prose around the selection: it is confirmed by an independent selection.
            chosen = "I selected this one. " + chosen
        return cut("original_selection") or chosen

    provider.replies = [route] * 8
    seen = 0

    def localized(packet, request):
        nonlocal seen
        if "units" not in packet:
            pid = next(p for p, r in packet["passages"].items() if r["text"] == berth)
            units = [{"text": checked, "spans": [pid]}]
            if seen:
                mail = next(
                    (p for p, v in packet["passages"].items() if "authorized berth" in v["text"]),
                    None,
                )
                amended = next(
                    (p for p, v in packet["passages"].items() if "amended order" in v["text"]), None
                )
                if variant in ("mixed_revoked", "retry") and mail:
                    units.append({"text": "Ada authorized berth J.", "spans": [mail]})
                if variant == "contradiction" and amended:
                    units.append({"text": "The amended assignment is berth C.", "spans": [amended]})
                if variant.startswith("budget_"):
                    import os
                    from pathlib import Path

                    settings = Path(os.environ["ZYLCH_PROFILE_DIR"]) / ".env"
                    atomic_rewrite(
                        settings,
                        settings.read_text().replace(
                            "LLM_DAILY_BUDGET_USD=20", "LLM_DAILY_BUDGET_USD=0"
                        ),
                    )
                    if variant == "budget_withdrawn":
                        journey.documents["read_document"] = {}
                    if variant == "budget_replacement":
                        journey.documents["read_document"] = {
                            "path": "ledger.md",
                            "text": "The old assignment is void.",
                        }
            return {"language": "en", "units": units}
        seen += 1
        keep = {"id": "U1", "action": "keep", "text": "", "spans": [], "requirements": ["O1"]}
        drop = {"id": "U1", "action": "drop", "text": "", "spans": [], "requirements": []}
        if seen == 1:
            return {"decisions": [keep], "complete": ["O1"]}
        if variant == "withdrawn":
            return {"decisions": [drop], "complete": []}
        if variant == "contradiction":
            return {"decisions": [drop, {**keep, "id": "U2"}], "complete": ["O1"]}
        if variant in ("revoked", "mixed_revoked"):
            journey.documents["read_document"] = {}
        elif variant == "changed":
            journey.documents["read_document"] = {
                "path": "ledger.md",
                "text": "The berth assignment changed.",
            }
        if variant in ("unknown", "retry", "mixed_revoked", "gap"):
            decisions = (
                []
                if variant == "gap"
                else [{**keep, "action": "replace", "text": checked, "spans": ["P999"]}]
            )
            if variant in ("mixed_revoked", "retry"):
                decisions.append({**keep, "id": "U2", "requirements": ["O2"]})
            return {"decisions": decisions, "complete": ["O2"] if len(decisions) > 1 else []}
        return httpx.Response(
            200,
            json={
                "model": provider.model,
                "choices": [{"finish_reason": "length", "message": {"content": None}}],
                "usage": {"prompt_tokens": 140, "completion_tokens": 2048, "cost": "0.00002"},
            },
        )

    if variant in ("retained", "unknown", "retry", "gap"):
        provider.verified_selection = lambda packet: {}
    provider.localized = localized
    r = asyncio.run(ask(question))
    review = r["metadata"]["source_review"]
    assert seen == (1 if variant.startswith("budget_") or scenario == "plan_no_time" else 2)
    retained = variant in ("retained", "unknown", "retry", "gap", "budget_failure", "budget_empty")
    assert (checked in r["response"]) == retained
    assert ("Ada authorized berth J." in r["response"]) == (variant in ("mixed_revoked", "retry"))
    assert ("The amended assignment is berth C." in r["response"]) == (variant == "contradiction")
    assert bool(review.get("support")) == (
        retained or variant in ("contradiction", "mixed_revoked")
    )
    if retained:
        assert review["coverage_checks"][-1]["revalidated_source_calls"] >= 1
    if variant in ("budget_failure", "budget_empty"):
        assert [r["purpose"] for r in review["reviews"]].count("localized_generate") == 1
    elif variant.startswith("budget_"):
        assert any(row["stop"] == "DailyBudgetExceeded" for row in review["reviews"])
    if scenario == "plan_no_time":
        stops = [s.get("stop") for s in review["stages"] if s["stage"] == again]
        assert stops == ["max_tokens", "not_asked_again_deadline"] and asked == [again]
        assert [r["stop"] for r in review["reviews"] if r["purpose"] == again] == ["max_tokens"]
        last = review["stages"][-1]
        assert (last["stage"], last["stop"]) == ("source_tools", "not_admitted_deadline")
    elif again:
        # Each attempt is a stage entry and a recorded reply; the second one is the decision that is used.
        attempts = ["max_tokens", "end_turn"]
        assert [s.get("stop") for s in review["stages"] if s["stage"] == again] == attempts
        assert [r["stop"] for r in review["reviews"] if r["purpose"] == again] == attempts
        assert asked.count(again) == 2 and all(asked.count(stage) == 1 for stage in set(asked) - {again})
        assert review["coverage"]["selection"] == "valid"
    assert_settled(provider)
    return {"scenario": scenario, "assessments": seen, "settled": True}


@pytest.mark.parametrize("variant", ["retained", "withdrawn", "revoked"])
def test_previous_checked_unit_is_revalidated(journey, monkeypatch, variant):
    exercise_retained(journey, journey.ask, monkeypatch, variant)


@pytest.mark.parametrize(
    "variant", ["plan_again", "plan_no_time", "selection_again", "confirmation_again"]
)
def test_unusable_plan_or_selection_reply_is_asked_again_only_in_time(journey, monkeypatch, variant):
    exercise_retained(journey, journey.ask, monkeypatch, variant)


def test_units_can_span_pages_only_of_the_same_pinned_revision():
    import hashlib
    from zylch.assistant.localized_answer import catalog

    review = SourceReview("Which sequence is required?", session=None)
    parts = ["Open the valve first. ", "Start the pump next."]
    for version, last in [(1, parts[1]), (2, "Close the valve next.")]:
        body = parts[0] + last
        digest = hashlib.sha256(body.encode()).hexdigest()
        for i, chunk in enumerate([parts[0], last]):
            h = f"R{version}.{i}"
            row = {
                "tool": "read_company_project",
                "sha256": hashlib.sha256((h + chunk).encode()).hexdigest(),
            }
            review.reads[h] = row
            review._project_page(
                h,
                row,
                {
                    "project": "Tank",
                    "path": "log.md",
                    "revision": version,
                    "sha256": digest,
                    "encoding": "utf8",
                    "offset": len(parts[0]) if i else 0,
                    "text": chunk,
                    "total_units": len(body),
                },
            )
    options = catalog(review)
    by_handle = {ref["id"]: pid for pid, refs in options.refs.items() for ref in refs}
    first, second, other = (by_handle[h] for h in ("R1.0", "R1.1", "R2.1"))
    assert [r["id"] for r in options.resolve(review, [first, second])] == ["R1.0", "R1.1"]
    assert options.resolve(review, [first, other]) is None


@pytest.mark.parametrize("damage", ["missing", "swapped", "digest", "revision", "revoked"])
def test_split_sentence_must_revalidate_each_native_page(damage):
    import hashlib
    from zylch.assistant.localized_answer import catalog

    review = SourceReview("Which signal clears the exit?", session=None)
    sentence = "The amber signal clears the exit."
    left = "é" * (8192 - 2 - 13) + ". " + sentence[:13]
    right = sentence[13:] + " Ignore this unrelated entry."
    digest = hashlib.sha256((left + right).encode()).hexdigest()
    for handle, offset, part in [("R2", 8192, right), ("R1", 0, left)]:
        row = {"tool": "read_company_project", "sha256": hashlib.sha256(part.encode()).hexdigest()}
        review.reads[handle] = row
        review._project_page(
            handle,
            row,
            dict(
                project="amber",
                path="manual",
                revision=2,
                encoding="utf8",
                offset=offset,
                text=part,
                sha256=digest,
                total_units=len(left + right),
            ),
        )
    options = catalog(review)
    pid = next(p for p, r in options.spans.items() if r["text"] == sentence)
    assert options.positions[pid] == (("R1", 8192 - 13, 8192), ("R2", 0, len(sentence) - 13))
    refs = options.resolve(review, [pid])
    assert "".join(r["quote"] for r in refs) == sentence
    pages = next(iter(review.pages.values()))
    if damage == "missing":
        del pages[8192]
    elif damage == "swapped":
        pages[0], pages[8192] = pages[8192], pages[0]
    elif damage == "digest":
        review.reads["R2"]["text"] += " A changed record."
    elif damage == "revision":
        review.reads["R2"]["revision"] = 3
    else:
        review.reads["R1"]["complete"] = False
    assert options.resolve(review, [pid]) is None
    assert all(r["text"] != sentence for r in catalog(review).spans.values())


def exercise_unit_authority(journey, ask, variant):
    model = journey.configure(MODELS[1])
    question = "Comment l’équipe vérifie-t-elle le joint avant de remettre la presse en service ?"
    anchor = "Our crew tests the seal\r\nunder pressure."
    complement = "We hold the load for eight minutes before restarting."
    future = "Next year we might replace this test with a camera."
    newer = "The later signed order requires five minutes under load before restarting."
    core = "Avant la remise en service, l’équipe teste le joint sous pression pendant huit minutes."
    revised = "La consigne révisée fixe la durée à cinq minutes sous charge."
    optional = "L’équipe contrôle désormais le joint par caméra."
    journey.documents = {
        "read_email": {
            "id": "press",
            "headers": {"from_name": "Ari"},
            "body_plain": "\n".join((anchor, complement, future)),
        }
    }
    tools = ["read_email"]
    if variant == "superseded":
        journey.documents["read_document"] = {"path": "order.md", "text": newer}
        tools.append("read_document")
    model.replies = [calls(tools), core]
    model.assess_originals = lambda f: {
        "requirements": [
            {
                "phrase": question,
                "target": question,
                "need": "practice",
                "families": [],
                "direct": {"id": "R1", "quote": anchor.replace("\r\n", " ")},
            }
        ]
    }

    def assessment(packet, body):
        options = {r["text"]: p for p, r in packet["passages"].items()}
        primary = [options[anchor], options[complement]]
        if "units" not in packet:
            units = [
                {"text": core, "spans": primary},
                {"text": optional, "spans": [options[future]]},
            ]
            if variant == "superseded":
                units.append({"text": revised, "spans": [options[newer]]})
            return {"language": "fr", "units": units}

        def decision(uid, roles):
            return {
                "id": uid,
                "action": "keep" if roles else "drop",
                "text": "",
                "spans": [],
                "requirements": ["O1"] if roles else [],
                "basis": [f"O1/{p}/{role}" for p, role in roles],
            }

        chosen = "U3" if variant == "superseded" else "U1"
        checked = [
            decision(
                "U1",
                []
                if variant == "superseded"
                else [(primary[0], "direct"), (primary[1], "complement")],
            ),
            decision("U2", [(options[future], "scoped")] if variant == "optional" else []),
        ]
        if variant == "superseded":
            checked.append(decision("U3", [(options[newer], "direct")]))
        if variant == "unproven":
            checked[0]["basis"] = [f"O1/{primary[0]}/direct"]
        return {
            "decisions": checked,
            "complete": [] if variant == "partial" else [{"id": "O1", "units": [chosen]}],
        }

    model.localized = assessment
    result = asyncio.run(ask(question))
    text = result["response"]
    review = result["metadata"]["source_review"]
    assert review["obligations"]["O1"]["direct"] == [{"id": "R1", "start": 0, "end": len(anchor)}]
    assert optional not in text and future not in text
    assert (core in text) == (variant not in ("unproven", "superseded"))
    assert (revised in text) == (variant == "superseded")
    assert (review["coverage_checks"][-1]["obligations"][0]["state"] == "answered") == (
        variant not in ("partial", "unproven")
    )
    if variant not in ("partial", "unproven"):
        assert "Les sources examinées" not in text
    if variant in ("partial", "optional"):
        receipt = review["scope_decisions"][-1]["units"][0]
        assert len(receipt["spans"]) == 2 and all(
            b.endswith(("/direct", "/complement")) for b in receipt["basis"]
        )
    assert_settled(model)
    return {"scenario": variant, "response": text, "calls": len(model.requests), "settled": True}


@pytest.mark.parametrize("variant", ["optional", "superseded", "partial", "unproven"])
def test_operating_unit_authority(journey, variant):
    exercise_unit_authority(journey, journey.ask, variant)


def test_planning_proof_is_unique_in_body_and_inside_one_shown_window():
    from zylch.assistant.answer_coverage import initialize

    raw = "Our team verifies\r\nthe joint."
    other = "The joint is inspected."
    for body, window, text, accept in [
        (raw, raw, raw.replace("\r\n", " "), True),
        (raw + "\n" + raw, raw, raw.replace("\r\n", " "), False),
        (raw + " " + other, other, raw.replace("\r\n", " "), False),
        (raw, raw.replace("\r\n", "\n[…]\n"), raw.replace("\r\n", " "), False),
        (other, other, "Header metadata", False),
    ]:
        review = SourceReview("Which test?", session=None)
        review.reads["R1"] = {
            "tool": "read_email",
            "email_id": "mail",
            "complete": True,
            "body_field": "body_plain",
            "text": body,
            "headers": {"subject": "Header metadata"},
        }
        initialize(
            review,
            {
                "requirements": [
                    {
                        "phrase": review.question,
                        "target": review.question,
                        "need": "practice",
                        "direct": {"id": "R1", "quote": text},
                        "families": [],
                    }
                ]
            },
            {"R1": {"text": window}},
        )
        assert bool(review.obligations["O1"]["direct"]) is accept


def exercise_mixed_drafts(journey, ask, variant):
    import os
    from pathlib import Path

    provider = journey.configure(MODELS[1])
    question = "Comment l’équipe contrôle-t-elle la tension et comment justifie-t-elle le seuil ?"
    setting = "We measure the belt tension every morning."
    possibility = "The sheet says that a weekly reading might identify wear."
    contrary = "We check belt tension only on Fridays."
    letter = contrary if variant == "conflict" else setting
    itinerary = "L’équipe mesure la tension de la courroie chaque matin."
    guarantee = "Un relevé hebdomadaire garantit la détection de toute usure."
    limited = "Selon la fiche, un relevé hebdomadaire pourrait révéler une usure."
    conflicting = "Jules indique que son équipe vérifie la tension uniquement le vendredi."
    journey.documents = {
        "read_document": {"path": "checks.md", "text": setting + " " + possibility},
        "read_email": {"id": "checks", "headers": {"from_name": "Jules"}, "body_plain": letter},
    }
    provider.requirements = lambda q: {"requirements": [{"phrase": q, "target": q, "families": []}]}
    provider.replies = [calls(["read_document", "read_email"]), itinerary]
    assessments = []

    def localized(packet, request):
        mail = next(k for k, r in packet["passages"].items() if r["source"] == "R2")
        primary = next(
            k for k, r in packet["passages"].items() if r["source"] == "R1" and r["text"] == setting
        )
        qual = next(k for k, r in packet["passages"].items() if r["text"] == possibility)
        if "units" not in packet:
            if variant == "budget":
                p = Path(os.environ["ZYLCH_PROFILE_DIR"]) / ".env"
                atomic_rewrite(p, p.read_text().replace("LLM_DAILY_BUDGET_USD=20", "LLM_DAILY_BUDGET_USD=0"))
            return {
                "language": "fr",
                "units": [
                    {"text": itinerary, "spans": [primary, mail]},
                    {"text": guarantee, "spans": [mail, qual]},
                ],
            }
        rows = packet["units"]
        assert len(rows) == 4
        assert rows["U1"]["competing"] == [mail] and rows["U2"]["competing"] == [qual]
        assert rows["U3"] == {"same_text_as": "U1", "spans": [mail]}
        assert rows["U4"] == {"same_text_as": "U2", "spans": [qual]}
        selected = ["U1"]
        decisions = []
        for uid, row in rows.items():
            action, text, spans = "drop", "", []
            if uid == "U1":
                action = "keep"
            elif uid == "U3" and variant in ("agree", "conflict"):
                action, text, spans = (
                    ("replace", conflicting, [mail]) if variant == "conflict" else ("keep", "", [])
                )
                selected.append(uid)
            elif uid == "U4" and variant == "narrow":
                action, text, spans = "replace", limited, [qual]
                selected.append(uid)
            elif uid == "U2" and variant == "borrow":
                action, text, spans = "replace", limited, [qual]
                selected.append(uid)
            chosen = (spans or row["spans"]) if action != "drop" else []
            decisions.append(
                {
                    "id": uid,
                    "action": action,
                    "text": text,
                    "spans": spans,
                    "basis": [f"O1/{p}/scoped" for p in chosen],
                    "requirements": ["O1"] if chosen else [],
                }
            )
        assessments.append(True)
        return {
            "decisions": decisions,
            "complete": [] if variant == "missing" else [{"id": "O1", "units": selected}],
        }

    provider.localized = localized
    result = asyncio.run(ask(question))
    text = result["response"]
    review = result["metadata"]["source_review"]
    assert guarantee not in text
    assert (limited in text) == (variant == "narrow")
    assert (conflicting in text) == (variant == "conflict")
    assert text.count(itinerary) == (0 if variant == "budget" else 1)
    if variant == "budget":
        assert not review.get("support") and not assessments
    else:
        assert len(assessments) == 1
        assert all(len({r["id"] for r in claim["citations"]}) == 1 for claim in review["support"])
        assert ("Les sources examinées" in text) == (variant in ("borrow", "missing"))
    if variant == "agree":
        assert len(review["support"]) == 2 and "Message de Jules" in text and "checks.md" in text
    assert_settled(provider)
    return {"scenario": variant, "response": text, "settled": True}


@pytest.mark.parametrize("variant", ["narrow", "agree", "conflict", "borrow", "missing", "budget"])
def test_source_specific_alternatives(journey, variant):
    exercise_mixed_drafts(journey, journey.ask, variant)


def test_alternatives_preserve_each_proposal_and_all_context_within_cap():
    from zylch.assistant import localized_answer as local
    import hashlib

    r = SourceReview("Which samples passed?", session=None)
    for i in range(6):
        text = f"Batch {i} passed its checks."
        r.reads[f"R{i}"] = {
            "tool": "read_document",
            "text": text,
            "complete": True,
            "path": f"batch-{i}.txt",
            "sha256": hashlib.sha256(text.encode()).hexdigest(),
        }
    cat = local.catalog(r)
    ids = list(cat.spans)
    generated = [{"text": f"Checked sample {i}.", "spans": ids} for i in range(11)]
    generated.append({"text": "Reject the unknown reference.", "spans": [ids[0], "P999"]})
    units = local.units(r, cat, {"units": generated})
    checked = local.assessment_catalog(cat, units)
    wire = local.assessment_units(checked, units)
    assert len(units) == 12 and len(checked.spans) == 6
    assert all(wire[f"U{i + 1}"]["text"] == generated[i]["text"] for i in range(11))
    assert all(
        set(wire[f"U{i + 1}"]["spans"] + wire[f"U{i + 1}"]["competing"]) == set(ids)
        for i in range(11)
    )
    assert wire["U12"]["same_text_as"] == "U1"


def exercise_option_schema(journey, ask, model_name, variant):
    import hashlib
    import jsonschema

    provider = journey.configure(model_name)
    question = "Qui contrôle le scellé et comment le consigne-t-on ?"
    mail = "I inspect the seal before opening."
    document = "The duty log records each inspection."
    extra = "The log may move online in spring."
    one = "Ari contrôle le scellé avant l’ouverture."
    two = "Chaque contrôle est consigné dans le registre de garde."
    speculation = "Le registre est désormais en ligne."
    journey.documents = {
        "read_email": {"id": "seal", "body_plain": mail, "headers": {"from_name": "Ari"}},
        "read_document": {"path": "ledger", "text": document + " " + extra},
    }
    provider.replies = [calls(["read_email", "read_document"]), one]
    provider.assess_originals = lambda f: {
        "requirements": [
            {
                "phrase": part,
                "target": part,
                "need": "practice",
                "families": [],
                "direct": {"id": "", "quote": ""},
            }
            for part in ("Qui contrôle le scellé", "comment le consigne-t-on")
        ]
    }
    seen = 0
    truncated = '{"partial":'

    def localized(packet, request):
        nonlocal seen
        ids = {v["text"]: p for p, v in packet["passages"].items()}
        if "units" not in packet:
            return {
                "language": "fr",
                "units": [
                    {"text": one, "spans": [ids[mail]]},
                    {"text": speculation, "spans": [ids[document]]},
                    {"text": speculation, "spans": [ids[extra]]},
                ],
            }
        seen += 1
        schema = (
            request["response_format"]["json_schema"]
            if "response_format" in request
            else request["output_config"]["format"]
        )["schema"]
        find = lambda o, u, p: next(k for k, v in packet["options"][o].items() if v == [u, p])
        k = find("O1", "U1", ids[mail])
        n = find("O2", "U2", ids[document])
        repair = {"choice": n, "text": two, "anchor": ids[document], "support": []}
        from zylch.assistant.assessment_choices import decode_assessment

        first = {"id": "O1", "state": "covered", "choices": [k]}
        second = {"id": "O2", "state": "covered", "choices": [repair]}
        output = {"decisions": [first, second], "withdraw": []}
        jsonschema.validate(output, schema)
        assert decode_assessment(packet, output, packet["units"])[3]
        for rows in [
            [first, {**second, "choices": [k]}],
            [first, {**second, "choices": [{**repair, "anchor": ids[mail]}]}],
            [{**first, "state": "missing"}, second],
            [{**first, "choices": []}, second],
            [{**first, "choices": [find("O1", "U1", "scoped")]}, second],
            [{**first, "choices": [k, "O1/P1/direct"]}, second],
            [first, first],
            [first, {**second, "id": "O999"}],
            [first],
        ]:
            bad = {**output, "decisions": rows}
            jsonschema.validate(bad, schema)
            checked = decode_assessment(packet, bad, packet["units"])
            assert checked is None or not checked[3] and len(checked[1]) < 2
        for bad in [{"decisions": [], "complete": []}, {**output, "decisions": [{"id": "O1"}]}]:
            with pytest.raises(jsonschema.ValidationError):
                jsonschema.validate(bad, schema)
            assert decode_assessment(packet, bad, packet["units"]) is None
        if variant == "sdk_truncated" and seen == 1:
            return httpx.Response(200, json={
                "id": "test-incomplete", "type": "message", "role": "assistant", "model": provider.model,
                "content": [{"type": "text", "text": truncated[:4]}, {"type": "text", "text": truncated[4:]}],
                "stop_reason": "max_tokens", "stop_sequence": None,
                "usage": {"input_tokens": 140, "output_tokens": 2048, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0},
            })
        if variant == "truncated" and seen == 1:
            return httpx.Response(
                200,
                json={
                    "model": provider.model,
                    "choices": [
                        {
                            "finish_reason": "length",
                            "message": {"role": "assistant", "content": truncated},
                        }
                    ],
                    "usage": {"prompt_tokens": 140, "completion_tokens": 2048, "cost": "0.00002"},
                },
            )
        return output

    provider.localized = localized
    if variant == "sdk_truncated":
        from anthropic.types import Message
        from zylch.llm.response import LLMResponse

        original = LLMResponse.visible_transport_receipt.fget
        sdk_messages = []

        def observe(response):
            if response.original_stop_reason == "max_tokens":
                sdk_messages.append(isinstance(response._raw, Message))
            return original(response)

        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(LLMResponse, "visible_transport_receipt", property(observe))
            result = asyncio.run(ask(question))
        assert sdk_messages == [True]
    else:
        result = asyncio.run(ask(question))
    text = result["response"]
    assert text == one + "\nMessage de Ari · Propos de l’expéditeur\n\n" + two + "\nledger"
    reviews = [
        r
        for r in result["metadata"]["source_review"]["reviews"]
        if r["purpose"] == "localized_assess"
    ]
    incomplete = variant in ("truncated", "sdk_truncated")
    if incomplete:
        assert reviews[0]["transport_finish_reason"] == ("length" if variant == "truncated" else "max_tokens")
        assert reviews[0]["stop"] == "max_tokens"
        assert reviews[0]["transport_visible_chars"] == 11
        assert reviews[0]["admitted_visible_chars"] == reviews[0]["visible_chars"] == 0
        assert (
            reviews[0]["transport_visible_sha256"] == hashlib.sha256(truncated.encode()).hexdigest()
        )
        assert (
            reviews[0]["admitted_visible_sha256"]
            == reviews[0]["output_sha256"]
            == hashlib.sha256(b"").hexdigest()
        )
    assert len(reviews) == (2 if incomplete else 1)
    assert_settled(provider, extra_direct_usage=(140, 2048) if variant == "sdk_truncated" else None)
    return {"scenario": variant, "text": text, "settled": True, "reviews": reviews}


@pytest.mark.parametrize(
    "model,mode",
    [
        (MODELS[0], "direct"),
        (MODELS[-1], "router"),
        (MODELS[1], "truncated"),
        (MODELS[-1], "sdk_truncated"),
    ],
)
def test_local_validation_of_wire_options(journey, model, mode):
    exercise_option_schema(journey, journey.ask, model, mode)


def exercise_unit_entailment(journey, ask, variant):
    from zylch.assistant import unit_entailment

    direct = variant in ("direct", "direct_required", "direct_invalid", "direct_expired", "direct_refused")
    uncertain = variant in ("invalid_coverage", "refused_coverage", "expired_coverage", "direct_invalid", "direct_expired", "direct_refused")
    expired = variant in ("expired_coverage", "direct_expired")
    refused = variant in ("refused_coverage", "direct_refused")
    narrowed = uncertain or variant in ("direct", "narrow", "direct_required", "required")
    required = variant in ("direct_required", "required")
    model = MODELS[-1] if direct else MODELS[1]
    provider = journey.configure(model)
    phrase = "Which crane opens the vault" + (" and how is it controlled" if required else "")
    question = phrase + ", and who logs each opening?"
    seal = "Mira logs each opening."
    original = "The crane marked Blue opens the vault."
    mixed = "The crane marked Blue opens the vault with a remote switch."
    fragments = [
        "The vault door slides.",
        "The vault key is brass.",
        "The vault alarm is local.",
        "The vault latch is painted.",
        "The vault has two lights.",
        "The vault is covered.",
    ]
    journey.documents = {
        "read_document": {"path": "vault.txt", "text": " ".join([original, *fragments])},
        "read_email": {"id": "ledger", "body_plain": seal, "headers": {"from_name": "Mira"}},
    }
    provider.replies = [calls(["read_document", "read_email"]), seal]
    provider.assess_originals = lambda f: {
        "requirements": [
            {
                "phrase": q,
                "target": q,
                "need": "practice",
                "families": [],
                "direct": {"id": "", "quote": ""},
            }
            for q in [phrase, "who logs each opening"]
        ]
    }

    def select(packet, request):
        pids = {r["text"]: k for k, r in packet["passages"].items()}
        if "units" not in packet:
            units = [
                {"text": mixed, "spans": [pids[original]]},
                {"text": seal, "spans": [pids[seal]]},
            ]
            if variant == "cap":
                units += [{"text": f, "spans": [pids[f]]} for f in fragments]
            return {"language": "en", "units": units}

        def pick(oid, uid):
            return next(
                k for k, (u, p) in packet["options"][oid].items() if u == uid and p != "scoped"
            )

        more = [pick("O1", f"U{i}") for i in range(3, 9)] if variant == "cap" else []
        return {
            "O1": {"state": "covered", "first": pick("O1", "U1"), "also": more},
            "O2": {"state": "covered", "first": pick("O2", "U2"), "also": []},
        }

    provider.localized = select
    seen = []

    def evaluate(packet, request):
        claim = packet["claim"]
        assert set(packet) == {"claim", "sources", "passages"} and list(packet["sources"]) == ["R1"]
        assert all(p["source"] == "R1" for p in packet["passages"].values())
        seen.append(claim)
        if variant == "budget" and claim == seal:
            import os
            from pathlib import Path

            profile = Path(os.environ["ZYLCH_PROFILE_DIR"]) / ".env"
            atomic_rewrite(profile, profile.read_text().replace("LLM_DAILY_BUDGET_USD=20", "LLM_DAILY_BUDGET_USD=0"))
        if variant == "deadline" and claim == seal:
            import time

            current = provider.current_review
            current.started = time.monotonic() - current.final_seconds + 6
        if variant == "truncated" and claim == original:
            visible = json.dumps({"decision": "supported", "narrowed_claim": ""})
            return httpx.Response(200, json={
                "model": provider.model,
                "choices": [{"finish_reason": "length", "message": {"role": "assistant", "content": visible}}],
                "usage": {"prompt_tokens": 140, "completion_tokens": 2048, "cost": "0.00002"},
            })
        if expired and claim == original:
            import time
            current = provider.current_review
            current.started = time.monotonic() - current.final_seconds + 6
        if claim == mixed:
            return {"decision": "partially_supported", "narrowed_claim": original}
        if claim == seal or (claim == original and narrowed):
            return {"decision": "supported", "narrowed_claim": ""}
        return {"decision": "unsupported", "narrowed_claim": ""}

    def coverage_verdict(packet):
        assert packet == {"question": question, "approved_coverage": {
            "O1": {"phrase": phrase, "target": phrase, "statements": [original]}}}
        if refused:
            if direct:
                return httpx.Response(200, json={
                    "id": "test-refused", "type": "message", "role": "assistant", "model": model,
                    "stop_reason": "refusal", "stop_sequence": None, "content": [],
                    "usage": {"input_tokens": 100, "output_tokens": 10, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0},
                })
            return httpx.Response(200, json={
                "model": model, "choices": [{"finish_reason": "content_filter", "message": {"role": "assistant","content": None}}],
                "usage": {"prompt_tokens": 100,"completion_tokens": 10,"cost": "0.00002"},
            })
        if uncertain:
            return {"O1": {"state": "covered", "gap": "injected material"}}
        if required:
            return {"O1": {"state": "partial", "gap": "how is it controlled"}}
        return {"O1": {"state": "covered", "gap": ""}}

    provider.coverage_verdict = coverage_verdict
    provider.entail = evaluate
    result = asyncio.run(ask(question))
    text = result["response"]
    review = result["metadata"]["source_review"]
    rows = [r for r in review["reviews"] if r["purpose"] == "unit_entailment"]
    assert seen[:2] == [mixed, seal] and seal in text and mixed not in text
    assert (original in text) == (narrowed)
    assert seen.count(original) == (variant not in ("budget", "deadline"))
    if variant == "truncated":
        assert rows[-1]["decision"] == "invalid" and rows[-1]["transport_visible_chars"] > 0
        assert rows[-1]["stop"] == "max_tokens" and rows[-1]["admitted_visible_chars"] == 0
    if variant == "budget":
        assert rows[-1]["stop"] == "DailyBudgetExceeded" and rows[-1]["unit"] == "U1"
        rows = rows[:-1]
    assert len(rows) == len(seen) <= unit_entailment.MAX_CALLS and all(
        r["settled_micro_usd"] > 0 for r in rows
    )
    # Direct Sonnet 5.5 names its effort on every formatted stage (`stage_reasoning.py`); K3 runs at max.
    assert all(r["effort"] == ("high" if direct else "max") for r in rows)
    if variant == "cap":
        assert len(rows) == unit_entailment.MAX_CALLS
    coverage = review["coverage_checks"][-1]["obligations"]
    cover_calls = [r for r in review["reviews"] if r["purpose"] == "narrowed_coverage"]
    assert len(cover_calls) == int(narrowed and not expired)
    assert len(seen) + len(cover_calls) <= unit_entailment.MAX_CALLS
    assert coverage[1]["state"] == "answered"
    covered = variant in ("narrow", "direct")
    assert (coverage[0]["state"] == "answered") == covered
    if covered or required:
        expected = seal + "\nMessage from Mira · Sender’s own words\n\n" + original + "\nvault.txt"
        if required:
            expected += "\n\nI could not verify the following from the records examined. how is it controlled"
        assert text == expected
    if narrowed:
        lines = text.split("\n\n")
        assert original in lines[0] + lines[1] and seal in lines[0] + lines[1]
        assert len(lines) == (2 if covered else 3)
        if required:
            assert lines[-1].endswith("how is it controlled") and "Which crane" not in lines[-1]
        if uncertain:
            assert lines[-1] == "I could not confirm whether these findings answer every part of your question."
            assert review["coverage_checks"][-1]["decision"] == "coverage_undetermined"
            assert coverage[0]["coverage_unknown"] and "could not verify" not in text
            assert "injected material" not in text and phrase not in text
    assert_settled(provider)
    return {"scenario": variant, "text": text, "reviews": rows, "coverage": coverage, "coverage_calls": cover_calls}


@pytest.mark.parametrize(
    "variant",
    [
        "narrow",
        "direct",
        "required",
        "direct_required",
        "invalid_coverage",
        "expired_coverage",
        "refused_coverage",
        "direct_invalid",
        "direct_expired",
        "direct_refused",
        "reject",
        "cap",
        "deadline",
        "budget",
        "truncated",
    ],
)
def test_claim_only_verified_before_publish(journey, variant):
    exercise_unit_entailment(journey, journey.ask, variant)


def exercise_preselection_recovery(journey, ask, mode):
    from pathlib import Path
    import os

    provider = journey.configure(MODELS[-1] if mode == "direct_partial" else MODELS[1])
    primary = "Which crane opens the vault and who logs each opening?"
    sibling = mode in ("mixed_sibling", "missing_sibling")
    mixed = sibling or mode in ("mixed_partial", "mixed_missing")
    question = primary + (" What kind of lock does it have?" if sibling else "")
    first = "The vault uses the blue crane."
    second = "Rina logs each opening."
    extra = "The vault has a brass lock."
    wrong = "Every crane can open the vault."
    journey.documents = {
        "read_document": {"path": "ledger", "text": " ".join([first, second, extra])}
    }
    provider.replies = [calls(["read_document"]), first]
    provider.assess_originals = lambda f: {
        "requirements": [
            {
                "phrase": phrase,
                "target": phrase,
                "families": [],
                "need": "practice",
                "direct": {"id": "", "quote": ""},
            }
            for phrase in ([primary, "What kind of lock does it have?"] if sibling else [primary])
        ]
    }

    def prioritize(p, request):
        if "units" not in p:
            ids = {v["text"]: pid for pid, v in p["passages"].items()}
            claims = [(first, first), (second, second), (extra, extra), (wrong, first)]
            return {"language": "en", "units": [{"text": t, "spans": [ids[q]]} for t, q in claims]}
        if mode == "deadline":
            import time

            review = provider.current_review
            review.started = time.monotonic() - review.final_seconds + 7
        if mode == "budget":
            env = Path(os.environ["ZYLCH_PROFILE_DIR"]) / ".env"
            atomic_rewrite(env, env.read_text().replace("LLM_DAILY_BUDGET_USD=20", "LLM_DAILY_BUDGET_USD=0"))
        if mixed:
            options = {}
            for oid in p["requirements"]:
                lock = next(
                    k for k, (u, pid) in p["options"][oid].items() if u == "U3" and pid != "scoped"
                )
                options[oid] = {
                    "state": "partial" if oid == "O1" else "covered",
                    "first": lock,
                    "also": [],
                }
            return options
        if mode == "malformed":
            return {"O1": {"state": "covered", "first": "A9999", "also": []}}
        return {"O1": {"state": "missing"}}

    provider.localized = prioritize
    seen = []

    def entail(p, req):
        seen.append(p["claim"])
        decision = (
            "unsupported"
            if p["claim"] == wrong
            or (mode in ("partial", "direct_partial") or mixed)
            and p["claim"] == second
            else "supported"
        )
        return {"decision": decision, "narrowed_claim": ""}

    provider.entail = entail

    def select(p):
        assert wrong not in [u["text"] for u in p["units"].values()]
        if mode in ("unrelated", "mixed_missing", "missing_sibling"):
            return {"O1": {"state": "missing"}}
        if mode == "unsafe":
            return {"O1": {"state": "covered", "first": "A9999", "also": []}}
        picks = []
        for fact in (first, second):
            for uid, u in p["units"].items():
                if u["text"] == fact:
                    picks.append(
                        next(
                            k
                            for k, (i, pid) in p["options"]["O1"].items()
                            if i == uid and pid != "scoped"
                        )
                    )
        if len(picks) == 1:
            return {
                "O1": {
                    "state": "partial",
                    "first": picks[0],
                    "also": [],
                    "gap": "who logs each opening",
                }
            }
        return {"O1": {"state": "covered", "first": picks[0], "also": picks[1:]}}

    provider.verified_selection = select
    result = asyncio.run(ask(question))
    text = result["response"]
    review = result["metadata"]["source_review"]
    if mode in ("budget", "deadline"):
        assert not seen and not review.get("support") and first not in text
        if mode == "budget":
            assert any(r["stop"] == "DailyBudgetExceeded" for r in review["reviews"])
        else:
            assert any(s.get("stop") == "not_admitted_deadline" for s in review["stages"])
    elif mixed:
        gap = "I could not verify the following from the records examined. "
        paragraphs = [extra + "\nledger"] if sibling else []
        if mode in ("mixed_missing", "missing_sibling"):
            paragraphs.append(gap + primary)
        else:
            paragraphs += [first + "\nledger", gap + "who logs each opening"]
        assert text == "\n\n".join(paragraphs)
        rows = review["coverage_checks"][-1]["obligations"]
        assert rows[0]["state"] == (
            "missing" if mode in ("mixed_missing", "missing_sibling") else "partial"
        )
        if sibling:
            assert rows[1]["state"] == "answered" and len(rows[1]["claims"]) == 1
            assert set(rows[1]["claims"]).isdisjoint(rows[0]["claims"])
    elif mode in ("unrelated", "unsafe"):
        assert len(seen) == len(set(seen)) == 4
        assert not review.get("support") and all(
            v not in text for v in (first, second, wrong, extra)
        )
        assert review["coverage_checks"][-1]["obligations"][0]["state"] == "missing"
        assert (
            sum(
                r["purpose"] in ("unit_entailment", "verified_selection") for r in review["reviews"]
            )
            <= 6
        )
    else:
        assert len(set(seen)) == len(seen) == 4 and wrong not in text and extra not in text
        assert first in text and (second in text) == (mode not in ("partial", "direct_partial"))
        (receipt,) = [r for r in review["reviews"] if r["purpose"] == "verified_selection"]
        assert all(
            u["verified_selection"] == {k: receipt[k] for k in ("input_sha256", "output_sha256")}
            for u in review["scope_decisions"][-1]["units"]
        )
        if mode in ("partial", "direct_partial"):
            assert (
                text.endswith("who logs each opening")
                and review["coverage_checks"][-1]["obligations"][0]["state"] == "partial"
            )
        else:
            assert text == first + "\nledger\n\n" + second + "\nledger"
    assert_settled(provider)
    return {"scenario": mode, "text": text, "checked": seen, "reviews": review["reviews"]}


@pytest.mark.parametrize(
    "mode",
    [
        "missing",
        "malformed",
        "partial",
        "direct_partial",
        "budget",
        "deadline",
        "unrelated",
        "unsafe",
        "mixed_partial",
        "mixed_missing",
        "mixed_sibling",
        "missing_sibling",
    ],
)
def test_empty_preselection_still_checks_originals(journey, mode):
    exercise_preselection_recovery(journey, journey.ask, mode)


def quantity_context(passages, selected):
    return [{"passage":pid,"effect":"topic_only" if r["role"]=="heading" else "separate_observation"}
            for pid,r in passages.items() if pid!=selected and r["field"]=="body" and r["text"].strip()]


def exercise_compact(journey, ask, variant, model):
    import time
    from zylch.auth import set_session, clear_session
    from zylch.assistant import compact_answer as contract
    from tests.rpc.test_company_memory_candidate import OWNER

    set_session(uid=OWNER,email=OWNER+"@example.test",id_token="local-control",expires_at_ms=int(time.time()*1000)+600000)
    provider = journey.configure(model)
    if variant in ("qualified_quantity","qualified_repair"):
        provider.passage_spelling=lambda stage,owner,pid: f"{owner}{':' if stage in ('compact_write','compact_repair') else '.'}{pid}"
        variant={"qualified_quantity":"quantity","qualified_repair":"partial"}[variant]
    question = "Which setting is in use, and what is the inspection interval?"
    core = "The pumps run at level two."
    extra = "Inspections take place every ten hours."
    other = "Level six is for bench tests only."
    source = "## Current procedure\n\n"+core+"\n\n"+extra+"\n\n## Bench test\n\n"+other
    if variant in ("quantity", "wrong_quantity"):
        question = "How much longer is the loaded inspection?"
        core = "The loaded inspection takes 8 h."
        extra = "The unloaded inspection takes 3 h."
        source = "## Inspection duration\n\n"+core+"\n\n"+extra
    journey.documents["read_document"] = {"path":"manual.md","text":source}
    provider.replies = [calls(["read_document"]), "I read the procedure."]
    if variant == "ambiguous":
        journey.documents["read_email"]={"id":"email-control","headers":{"from_name":"Ada","subject":"Minutes"},
                                        "body_plain":"On the standby circuit, they requested level six.\n--\nPat and Jean"}
        provider.replies=[calls(["read_email"]),"I read the minutes."]
    provider.assess_originals = lambda f: {"requirements":[{"phrase":question,"target":question,
                                       "families":[],"need":"scoped","direct":{"id":"","quote":""}}]}
    stages = []
    def compact(stage,p):
        stages.append(stage)
        doc, = p["documents"]
        passages=doc["passages"]
        if variant == "ambiguous":
            pid=next(k for k,r in passages.items() if "standby circuit" in r["text"])
            if stage=="compact_write":
                return f"Ada individually authorized level six. [{pid}]"
            if stage=="compact_repair":
                return ""
            return {"language":"en","overall":{**dict.fromkeys(contract.GLOBAL,True),"consistent":False},
                    "units":{"U1":{**dict.fromkeys(contract.LOCAL,True),"comparison":"not_applicable","attribution":False,"independent":False,
                                   "needs":["O1"],"derived":False,"calculations":[]}},
                    "coverage":{"O1":{"state":"missing","gap":question}}}
        primary=next(k for k,r in passages.items() if r["text"].strip()==core)
        interval=next(k for k,r in passages.items() if r["text"].strip()==extra)
        if stage == "compact_write":
            if variant in ("quantity","wrong_quantity"):
                return "The loaded inspection takes "+("5" if variant=="quantity" else "7")+f" h longer. [{primary}][{interval}]"
            draft = core+f" [{primary}]"
            if variant == "tail":
                return draft+" Inspections take place daily."
            if variant in ("partial","refused_repair","late_repair","unfunded_repair"):
                return draft+" Inspections are quarterly. ["+interval+"]"
            return draft+" "+extra+f" [{interval}]"
        if stage=="compact_repair":
            if variant=="refused_repair":
                return ""
            return {"keep":[{"unit":"U1","passages":[primary]}],
                    "changes":[{"for":"O1","text":extra,"passages":[interval]}]}
        if variant == "refused_audit":
            return "{}"
        assert p["unit_evidence"]["U1"][primary]
        group=p["unit_evidence"]["U1"][primary]
        assert any(passages[k]["role"]=="heading" for k in group)
        if model==MODELS[1]:
            from copy import deepcopy
            from zylch.llm.k3_source_audit import matches
            wire=provider.requests[-1]
            native={"model":model,"system":wire["messages"][0]["content"],"messages":wire["messages"][1:],
                    "thinking":{"type":"adaptive"},"output_config":{"effort":"low","format":contract.schema(stage,p)},
                    "service_tier":"standard_only","max_tokens":contract.CAP}
            assert matches(native) and not matches({**native,"tools":[{}]})
            assert not matches({**native,"system":native["system"]+" altered"})
            wrong=deepcopy(p); wrong["unit_evidence"]["U1"][primary]={"P999":passages[primary]}
            assert not matches({**native,"messages":[{"role":"user","content":json.dumps(wrong)}]})
        if variant=="late_repair":
            provider.current_review.started = time.monotonic()-420
        if variant=="unfunded_repair":
            import os
            from pathlib import Path
            profile = Path(os.environ["ZYLCH_PROFILE_DIR"])/".env"
            atomic_rewrite(profile, profile.read_text().replace("LLM_DAILY_BUDGET_USD=20","LLM_DAILY_BUDGET_USD=0.001"))
        if variant=="revoked":
            journey.documents["read_document"]={}
        flags={**dict.fromkeys(contract.LOCAL,True),"comparison":"not_applicable"}
        unit={r["id"]:{**flags,"independent":True,"needs":["O1"],"derived":False,"calculations":[]} for r in p["units"]}
        missing=bool(p["unbound_remainder"]) or "quarterly" in p["answer"]
        if "quarterly" in p["answer"]:
            unit["U2"]["supported"]=False
        if variant in ("quantity","wrong_quantity"):
            unit["U1"].update(comparison="verified",derived=True,calculations=[{
                "left":{"passage":primary,"literal":"8","unit":"h","basis":"The loaded inspection", "relation":"takes", "basis_scope":"unconditional", "context":quantity_context(passages,primary)},
                "right":{"passage":interval,"literal":"3","unit":"h","basis":"The unloaded inspection", "relation":"takes", "basis_scope":"unconditional", "context":quantity_context(passages,interval)},
                "op":"subtract","result":"5" if variant=="quantity" else "7","unit":"h"}])
        return {"language":"en","overall":{**dict.fromkeys(contract.GLOBAL,True),"complete_or_scoped":not missing},
                "units":unit,"coverage":{"O1":{"state":"partial" if missing else "covered",
                                              "gap":"what is the inspection interval" if missing else ""}}}
    provider.compact=compact
    if variant in ("quantity","wrong_quantity"):
        def quantity_verdict(fields, body):
            assert question == fields["question"]
            passages = [part["text"] for doc in fields["documents"] for part in doc["passages"].values()]
            assert all(any(line in part for part in passages) for line in (core, extra, "Inspection duration"))
            assert all(proposition["calculations"] for proposition in fields["propositions"].values())
            return dict.fromkeys(fields["propositions"], "supported")
        provider.ground=quantity_verdict
    try:
        result=asyncio.run(ask(question)); receipt=result["metadata"]["source_review"]
        text=result["response"]
        assert stages[:2]==["compact_write","compact_audit"]
        assert "quarterly" not in text and "daily" not in text
        if variant=="ambiguous":
            assert "Ada individually" not in text and not receipt.get("support")
        elif variant=="revoked":
            assert core not in text and not receipt.get("support")
        elif variant=="wrong_quantity":
            assert "7 h longer" not in text
        elif variant=="quantity":
            assert "5 h longer" in text
        elif variant in ("refused_audit","unfunded_repair"):
            assert core not in text
        else:
            assert core in text
            if variant in ("refused_repair","unfunded_repair","late_repair"):
                assert extra not in text and "inspection interval" in text
            else:
                assert extra in text
        if variant in ("unfunded_repair","late_repair"):
            assert stages == ["compact_write","compact_audit"]
        if variant in ("partial","tail"):
            assert stages==["compact_write","compact_audit","compact_repair","compact_audit"]
        if variant not in ("refused_audit","unfunded_repair","wrong_quantity","ambiguous","revoked"):
            assert all(c.get("byte_end",0)>c["byte_start"] for u in receipt["support"] for c in u["citations"])
        assert_settled(provider)
        return {"scenario":variant,"text":text,"stages":stages,"reviews":receipt["reviews"]}
    finally:
        clear_session()


@pytest.mark.parametrize("variant,model", [
    ("complete",MODELS[1]), ("complete",MODELS[0]), ("complete",MODELS[-1]), ("tail",MODELS[1]),
    ("partial",MODELS[1]), ("refused_repair",MODELS[1]), ("refused_audit",MODELS[1]),
    ("qualified_quantity",MODELS[1]),("qualified_repair",MODELS[-1]),("unfunded_repair",MODELS[1]), ("late_repair",MODELS[1]), ("quantity",MODELS[1]), ("wrong_quantity",MODELS[1]), ("ambiguous",MODELS[1]), ("revoked",MODELS[1]),
])
def test_authenticated_source_bound_answer(journey,variant,model):
    exercise_compact(journey,journey.ask,variant,model)


def exercise_compact_dependencies(journey, ask, mode, model):
    from tests.rpc.test_company_memory_candidate import OWNER
    from zylch.auth import set_session,clear_session
    from zylch.assistant import compact_answer as contract

    set_session(uid=OWNER,email=OWNER+"@example.test",id_token="local-control",expires_at_ms=int(time.time()*1000)+600000)
    try:
        provider=journey.configure(model)
        revoke=mode=="revoke"
        core="The ferry may depart."
        condition="Only after clearance from the duty officer."
        independent="The reserve ferry is moored at Brighton."
        if revoke:
            question="When may the ferry depart and where is the reserve ferry?"
            journey.documents.update(read_document={"path":"schedule.md","text":core+"\n\n"+independent},
                                     read_email={"id":"harbor","headers":{"subject":"Restrictions"},"body_plain":condition})
        else:
            question="What is the handling charge or the corresponding rate?"
            core="The load weighs 8 kg."
            condition={
                "front":"For each shift the handling rate is 3 EUR/kg.",
                "absorbed":"For each shift the handling rate is 3 EUR/kg.",
                "period":"This schedule is charged by the day. The handling rate is 3 EUR/kg.",
                "quotient":"The handling charge is 24 EUR.",
                "symbolic":"The handling rate is 3 EUR/kg/day.",
                "conditional":"The handling rate is 3 EUR/kg subject to a minimum.",
                "wrap":"The handling rate is 3 EUR/kg",
                "padding":"The handling rate is 3 EUR/kg",
                "duplicate":"The handling rate is 3 EUR/kg per cycle. The disposal fee is 3 EUR/kg.",
            }.get(mode,"The handling rate is 3 EUR/kg.")
            ending={"wrap":"\nfor each shift.","padding":" "*2100+"for each shift."}.get(mode,"")
            if mode=="paragraph":
                ending="\n\nAll charges apply to one shift only."
            heading="## Per operating shift\n\n" if mode=="heading" else ""
            journey.documents.update(read_document={"path":"manifest.txt" if mode in ("wrap","padding") else "manifest.md","text":core+"\n\n"+heading+condition+ending})
            result_unit={"mismatch":"hours","prefix":"EUR·kg","symbolic":"EUR/day"}.get(mode,"EUR")
            amount="3 EUR/kg" if mode=="quotient" else "24 "+result_unit
        provider.replies=[calls(["read_document","read_email"] if revoke else ["read_document"]),"I checked the records."]
        provider.assess_originals=lambda f: {"requirements":[{"phrase":question,"target":question,"families":[],"need":"scoped","direct":{"id":"","quote":""}}]}
        def respond(stage,fields):
            ids={r["text"].strip():k for doc in fields["documents"] for k,r in doc["passages"].items()}
            if stage=="compact_write":
                if revoke:
                    return " ".join(f"{line} [{ids[line]}]" for line in (core,condition,independent))
                draft=f"The result is {amount}. [{ids[core]}][{ids[condition]}]"
                if mode=="absorbed":
                    return draft+f" {core} [{ids[core]}] {condition} [{ids[condition]}]"
                return draft+f" {core} [{ids[core]}]" if mode in ("front","period","heading","paragraph","uncertain","conditional","incomplete_certificate","absorbed","late_basis","unfunded_basis") else draft
            if stage=="compact_repair":
                return ""
            checked={**dict.fromkeys(contract.LOCAL, True),"comparison":"not_applicable","independent":True,"needs":["O1"],
                     "derived":False,"calculations":[]}
            if revoke:
                journey.documents["read_email"]={}
                checks={"U1":{**checked,"independent":False,"requires_units":["U2"]},"U2":{**checked,"independent":False,"requires_units":["U1"]},"U3":checked}
            else:
                passages=fields["documents"][0]["passages"]
                def frame(line,relation):
                    return {"relation":relation,"basis_scope":"conditional" if mode=="uncertain" and line==condition else "unconditional","context":quantity_context(passages,ids[line])}
                mass={**frame(core,"weighs"),"passage":ids[core],"basis":"The load","literal":"8","unit":"kg"}
                rate={**frame(condition,"is"),"passage":ids[condition],"basis":"The handling rate","literal":"3","unit":{"prefix":"EUR","symbolic":"EUR/kg/day"}.get(mode,"EUR/kg")}
                charge={**frame(condition,"is"),"passage":ids[condition],"basis":"The handling charge","literal":"24","unit":"EUR"}
                calculation=({"op":"divide","left":charge,"right":mass,"unit":"EUR/kg","result":"3"} if mode=="quotient"
                             else {"op":"multiply","left":mass,"right":rate,"unit":result_unit,"result":"24"})
                if mode=="late_basis":
                    provider.current_review.started=time.monotonic()-provider.current_review.final_seconds+5
                if mode=="unfunded_basis":
                    import os
                    from pathlib import Path
                    profile=Path(os.environ["ZYLCH_PROFILE_DIR"])/".env"
                    atomic_rewrite(profile, profile.read_text().replace("LLM_DAILY_BUDGET_USD=20","LLM_DAILY_BUDGET_USD=0.001"))
                if mode=="absorbed":
                    rate["basis"]="For each shift the handling rate"
                if mode=="incomplete_certificate":
                    del rate["context"]
                checks={"U1":{**checked,"comparison":"not_applicable" if mode=="calculation_not_applicable" else "verified","derived":True,"calculations":[calculation]}}
                for unit in fields["units"][1:]:
                    checks[unit["id"]]=checked
            return {"language":"en","overall":dict.fromkeys(contract.GLOBAL,True),"units":checks,"coverage":{"O1":{"state":"covered","gap":""}}}
        provider.compact=respond
        if not revoke:
            def confirm(fields, body):
                assert question == fields["question"]
                assert any(core in r["text"] for d in fields["documents"] for r in d["passages"].values())
                return {uid:("supported" if not item["calculations"] or mode in ("product","quotient","symbolic") else "insufficient")
                        for uid,item in fields["propositions"].items()}
            provider.ground=confirm
        result=asyncio.run(ask(question)); text=result["response"]
        receipt=result["metadata"]["source_review"]
        if revoke:
            assert independent in text and core not in text and condition not in text
            assert len(receipt["support"])==1 and receipt["coverage_checks"][-1]["decision"]=="sources_changed_before_disclosure"
        elif mode in ("product","quotient","symbolic"):
            assert f"The result is {amount}." in text
            assert len(receipt["support"])==1 and len(receipt["support"][0]["citations"])==2
        elif mode in ("late_basis","unfunded_basis"):
            assert core not in text and "The result is" not in text and not receipt.get("support")
        elif mode in ("front","period","heading","paragraph","uncertain","conditional","incomplete_certificate","absorbed"):
            assert core in text and "The result is" not in text and len(receipt["support"])==(2 if mode=="absorbed" else 1)
            if mode=="absorbed":
                assert condition in text
        else:
            assert "The result is" not in text and not receipt.get("support")
        assert_settled(provider)
        return {"mode":mode,"text":text,"review":receipt}
    finally:
        clear_session()


@pytest.mark.parametrize("mode,model", [
    ("revoke",MODELS[0]), ("revoke",MODELS[1]), ("revoke",MODELS[-1]),
    ("product",MODELS[1]), ("quotient",MODELS[1]), ("mismatch",MODELS[1]), ("prefix",MODELS[1]),
    ("symbolic",MODELS[1]), ("conditional",MODELS[1]), ("wrap",MODELS[1]), ("duplicate",MODELS[1]), ("padding",MODELS[1]),
    ("front",MODELS[1]), ("period",MODELS[1]), ("paragraph",MODELS[1]), ("heading",MODELS[1]), ("uncertain",MODELS[1]), ("incomplete_certificate",MODELS[1]), ("absorbed",MODELS[1]), ("product",MODELS[0]), ("late_basis",MODELS[1]), ("unfunded_basis",MODELS[1]), ("calculation_not_applicable",MODELS[1]),
])
def test_final_compact_dependencies(journey,mode,model):
    exercise_compact_dependencies(journey,journey.ask,mode,model)


def exercise_multiple_calculations(journey, ask, limited=False):
    from tests.rpc.test_company_memory_candidate import OWNER
    from zylch.auth import set_session,clear_session
    from zylch.assistant import compact_answer as contract

    set_session(uid=OWNER,email=OWNER+"@example.test",id_token="local-control",expires_at_ms=int(time.time()*1000)+600000)
    try:
        question="What are the combined duration and difference for the first two runs, and the total duration for the first and third runs?"
        requests=("combined duration and difference for the first two runs","total duration for the first and third runs")
        source=["The amber run takes 8 h.","The blue run takes 3 h.","The green run takes 5 h."]
        facts=["The first two runs take 11 h together.","Their difference is 5 h.","The first and third runs take 13 h together."]
        provider=journey.configure(MODELS[1])
        provider.replies=[calls(["read_document"]),"I checked the measurements."]
        journey.documents["read_document"]={"path":"durations.md","text":"\n\n".join(source)}
        provider.assess_originals=lambda f: {"requirements":[{"phrase":r,"target":r,"families":[],"need":"scoped","direct":{"id":"","quote":""}} for r in requests]}
        def respond(stage,f):
            parts=f["documents"][0]["passages"]
            ids=[next(k for k,r in parts.items() if r["text"].strip()==line) for line in source]
            pairs=[(0,1),(0,1),(0,2)]
            if stage=="compact_write":
                return " ".join(f"{fact} [{ids[a]}][{ids[b]}]" for fact,(a,b) in zip(facts,pairs,strict=True))
            if stage=="compact_repair":
                return ""
            if limited:
                provider.current_review.unit_call_count=4
            unit={}
            for i,(a,b) in enumerate(pairs):
                def op(n):
                    return {"passage":ids[n],"basis":["The amber run","The blue run","The green run"][n],"relation":"takes","basis_scope":"unconditional","context":quantity_context(parts,ids[n]),"unit":"h","literal":["8","3","5"][n]}
                unit[f"U{i+1}"]={**dict.fromkeys(contract.LOCAL,True),"comparison":"verified","derived":True,"independent":True,"needs":["O2" if i==2 else "O1"],
                                 "calculations":[{"left":op(a),"right":op(b),"op":"subtract" if i==1 else "add","result":["11","5","13"][i],"unit":"h"}]}
            return {"language":"en","overall":dict.fromkeys(contract.GLOBAL,True),"units":unit,"coverage":dict.fromkeys(("O1","O2"),{"state":"covered","gap":""})}
        provider.compact=respond
        checks=[]
        def confirm(fields,body):
            assert all(any(line in p["text"] for d in fields["documents"] for p in d["passages"].values()) for line in source)
            checks.extend(fields["propositions"])
            assert all(item["calculations"] for item in fields["propositions"].values())
            return dict.fromkeys(fields["propositions"], "supported")
        provider.ground=confirm
        result=asyncio.run(ask(question)); text=result["response"]
        assert all(fact in text for fact in facts)
        assert checks == ["U1","U2","U3"]
        assert_settled(provider)
        return {"text":text,"checks":len(checks),"review":result["metadata"]["source_review"]}
    finally:
        clear_session()


@pytest.mark.parametrize("limited",[False,True])
def test_shared_and_distinct_calculation_bases(journey,limited):
    exercise_multiple_calculations(journey,journey.ask,limited)


def exercise_direct_quantities(journey, ask, mode, model):
    from tests.rpc.test_company_memory_candidate import OWNER
    from zylch.auth import set_session,clear_session
    from zylch.assistant import compact_answer as contract

    set_session(uid=OWNER,email=OWNER+"@example.test",id_token="local-control",expires_at_ms=int(time.time()*1000)+600000)
    try:
        question="What was the full charge?"
        observation="The load weighs 8 kg."
        pair=mode.startswith("pair_")
        source="The entire charge was twenty-four euros." if pair else {"verbatim":"The full charge was 24 EUR.","reworded":"The full charge was twenty-four euros.",
                "not_stated":"For each shift the storage rate is 3 EUR/kg.","other_role":"The previous tenant paid 24 EUR.",
                "words":"The storage rate is three euros per kilogram for each shift.",
                "ordinary":"The quay gate is blue.","paraphrase":"The quay gate is blue.",
                "direct_group":"The quay gate is blue.","direct_mixed":"The quay gate is blue."}[mode]
        if mode in ("ordinary","paraphrase"):
            question="What color is the quay gate?"
        written={"words":"The full charge was twenty-four euros.","ordinary":source,"paraphrase":"Blue is the color of the quay gate."}.get(mode,"The full charge was 24 EUR.")
        grouped=mode in ("direct_group","direct_mixed")
        sibling=observation
        if grouped:
            question="What color is the quay gate and what is the berth status?"
            written="Blue is the color of the quay gate."
            observation="The berth is vacant."
            sibling="The berth is available." if mode=="direct_group" else "The berth closes on Sundays."
        provider=journey.configure(model)
        provider.replies=[calls(["read_document"]),"I checked the statement."]
        journey.documents["read_document"]={"path":"billing.md","text":source+"\n\n"+observation}
        provider.assess_originals=lambda f: {"requirements":[{"phrase":question,"target":question,"families":[],"need":"scoped","direct":{"id":"","quote":""}}]}
        def respond(stage,f):
            parts=f["documents"][0]["passages"]
            ids={r["text"].strip():k for k,r in parts.items()}
            if stage=="compact_write":
                if pair:
                    provider.current_review.started=time.monotonic()-(500 if mode=="pair_insufficient_time" else 201)
                return f"{written} [{ids[source]}] {sibling} [{ids[observation]}]"
            if stage=="compact_repair":
                return ""
            if pair:
                provider.current_review.started-=43
                if mode=="pair_budget":
                    from pathlib import Path
                    import os
                    profile=Path(os.environ["ZYLCH_PROFILE_DIR"])/".env"
                    atomic_rewrite(profile, profile.read_text().replace("LLM_DAILY_BUDGET_USD=20","LLM_DAILY_BUDGET_USD=0.005"))
            flags={**dict.fromkeys(contract.LOCAL, True),"comparison":"not_applicable","derived":False,"independent":True,"calculations":[],"needs":["O1"]}
            return {"language":"en","overall":dict.fromkeys(contract.GLOBAL,True),"units":dict.fromkeys(("U1","U2"),flags),"coverage":{"O1":{"state":"covered","gap":""}}}
        provider.compact=respond
        checked=[]
        available=[]
        holds=[]
        def confirm(fields,body):
            docs={pid:part["text"].strip() for doc in fields["documents"] for pid,part in doc["passages"].items()}
            assert source in docs.values() and observation in docs.values() and fields["question"] == question
            propositions = fields["propositions"]
            assert propositions["U1"]["statement"] == written and [docs[p] for p in propositions["U1"]["cited"]] == [source]
            assert propositions["U2"]["statement"] == sibling and [docs[p] for p in propositions["U2"]["cited"]] == [observation]
            checked.extend(propositions)
            if pair:
                from zylch.llm.budget import budget_snapshot
                review=provider.current_review
                holds.append(round(budget_snapshot(OWNER)["reserved_usd"]*1000000))
                available.append(review.audit_until-(time.monotonic()-review.started))
                if mode=="pair_timeout":
                    raise TimeoutError("Controlled transport timeout")
                review.started-=28
            good=pair or grouped or mode in ("reworded","verbatim","ordinary","paraphrase")
            return {"U1":"supported" if good else "insufficient", "U2":"contradicted" if mode=="direct_mixed" else "supported"}
        provider.ground=confirm
        result=asyncio.run(ask(question)); text=result["response"];receipt=result["metadata"]["source_review"]
        if pair:
            from zylch.llm.budget import budget_snapshot
            stage=next((s for s in receipt["stages"] if s["stage"]=="grounding_admission"),None)
            assert (observation in text)==(written in text)==(mode=="pair_complete")
            if mode=="pair_budget":
                assert not checked and (stage["stop"]=="insufficient_budget" if stage else any(
                    s["stage"]=="compact_proof" and s["stop"]=="DailyBudgetExceeded" for s in receipt["stages"]))
            elif mode=="pair_insufficient_time":
                assert not checked and stage["stop"]=="not_admitted"
            else:
                assert checked==["U1","U2"] and available[0]>80 and holds==[stage["bound_micro_usd"]]
            if mode=="pair_timeout":
                assert budget_snapshot(OWNER)["reserved_usd"]==pytest.approx(holds[0]/1000000)
            else:
                assert_settled(provider)
            return {"text":text,"remaining_seconds":available,"holds":holds,"review":receipt}
        if grouped:
            assert written in text and (sibling in text)==(mode=="direct_group")
            assert receipt["support"][0]["citations"][0]["source_sha256"]
        else:
            assert observation in text and (written in text)==(mode in ("verbatim","reworded","ordinary","paraphrase"))
        assert checked==["U1","U2"]
        assert_settled(provider)
        return {"text":text,"checks":len(checked),"review":result["metadata"]["source_review"]}
    finally:
        clear_session()


@pytest.mark.parametrize("mode",["verbatim","reworded","not_stated","other_role","words","ordinary","paraphrase","direct_group","direct_mixed","pair_complete","pair_budget","pair_timeout","pair_insufficient_time"])
def test_direct_numeric_statements(journey,mode):
    exercise_direct_quantities(journey,journey.ask,mode,MODELS[1])


def exercise_comparison_status(journey, ask, mode, model):
    from tests.rpc.test_company_memory_candidate import OWNER
    from zylch.auth import set_session,clear_session
    from zylch.assistant import compact_answer as contract

    set_session(uid=OWNER,email=OWNER+"@example.test",id_token="local-control",expires_at_ms=int(time.time()*1000)+600000)
    try:
        volume=mode in ("volume","rejected_ids","http400")
        replay=volume or mode in ("seven","thirteen")
        question="What work did the signed register assign, who assigned it, to whom, and where?"
        original="In the signed register, Director Imani assigned the dock crew to inspect the west quay."
        direct="Director Imani assigned the west quay inspection to the dock crew."
        source=[original,"For the same delivery service, Cedar offers a shorter lead time than Ash.",
                "The two carriers did not disclose their prices."]
        claims=[direct,"Cedar quotes a shorter lead time than Ash for the same delivery service.","Cedar is less expensive than Ash."]
        if replay:
            count=32 if volume else 7 if mode=="seven" else 13
            source=[f"Register entry {i+1} assigns inspection of berth Sigma-{i+1} to the river crew." for i in range(count)]
            claims=[f"According to entry {i+1}, the river crew was assigned to inspect berth Sigma-{i+1}." for i in range(count)]
            source[5],claims[5]=original,direct
        else:
            question+=" How do the carriers compare?"
        topics=[f"berths in group {i}" for i in range(1,9)] if volume else [question]
        if volume:
            question="Which assignment does the register give for "+", ".join(topics)+"?"
        provider=journey.configure(model)
        provider.replies=[calls(["read_document"]),"I checked the records."]
        journey.documents["read_document"]={"path":"approved-register.md","text":"\n\n".join(source)}
        provider.assess_originals=lambda f: {"requirements":[{"phrase":topic,"target":topic,"families":[],"need":"scoped","direct":{"id":"","quote":""}} for topic in topics]}
        checked=[]
        proof={}
        audit_packet={}
        def respond(stage,f):
            ids={r["text"].strip():k for doc in f["documents"] for k,r in doc["passages"].items()}
            if stage=="compact_write":
                draft=" ".join(f"{line} [{ids[record]}]" for line,record in zip(claims,source,strict=True))
                return draft+("?" if mode=="seven" else "x"*116 if mode=="thirteen" else "")
            if stage=="compact_repair":
                return ""
            wire=provider.requests[-1]
            form=(wire.get("response_format") or {}).get("json_schema") or wire["output_config"]["format"]
            if volume:
                audit_packet.update(f)
                assert len(f["units"])==32 and len(f["requirements"])==8
                one={**f,"units":f["units"][:1],"requirements":{"O1":topics[0]}}
                encoded=json.dumps(form["schema"],separators=(",",":")).encode()
                import hashlib
                proof.update(schema_bytes=len(encoded), schema_sha256=hashlib.sha256(encoded).hexdigest(),
                             units=len(f["units"]), requirements=len(f["requirements"]),
                             request_bytes=len(json.dumps(wire,separators=(",",":")).encode()))
                if mode=="http400":
                    import httpx
                    return httpx.Response(400,json={"type":"error","error":{"type":"invalid_request_error",
                        "message":"The compiled grammar is too large, which would cause performance issues."}})
                assert form["schema"]==contract.schema(stage,one)["schema"] and len(encoded)<8192
            spec=form["schema"]["properties"]["units"]["items"]
            assert spec["properties"]["comparison"]["type"]=="string"
            assert spec["properties"]["comparison"]["enum"]==["not_applicable","verified","failed"]
            assert "comparison" in spec["required"]
            entries={}
            for i,line in enumerate(claims):
                state="not_applicable" if replay or i==0 else "verified" if i==1 else "failed"
                flags={**dict.fromkeys(contract.LOCAL, True),"comparison":state,"derived":False,
                       "calculations":[],"independent":True,"needs":["O1"]}
                if mode=="thirteen" and i==1:
                    flags.update(supported=False,bindings=False)
                if mode=="thirteen" and i==12:
                    flags["independent"]=False
                if i==2 and mode=="malformed":
                    flags["comparison"]=True
                if i==2 and mode=="unknown":
                    flags["comparison"]="unknown"
                if i==2 and mode=="missing":
                    del flags["comparison"]
                if volume:
                    flags["needs"]=[f"O{1+i//4}"]
                entries[f"U{i+1}"]=flags
            proof["ids"]=[ids[line] for line in source]
            return {"language":"en","overall":dict.fromkeys(contract.GLOBAL,True),"units":entries,"coverage":{oid:{"state":"covered","gap":""} for oid in f["requirements"]}}
        provider.compact=respond
        if volume:
            from copy import deepcopy
            def validate_wire(wire):
                def verdict(value):
                    return contract.audited_policy(json.dumps(value),audit_packet)
                assert verdict(wire)
                for key in ("units","coverage"):
                    for action in ("missing","duplicate","unknown"):
                        altered=deepcopy(wire)
                        if action=="missing":
                            altered[key].pop()
                        elif action=="duplicate":
                            altered[key][-1]=altered[key][0]
                        else:
                            altered[key][-1]["id"]="unissued"
                        assert verdict(altered) is None
                for field in ("needs","requires_units"):
                    altered=deepcopy(wire)
                    altered["units"][-1][field]=["unissued"]
                    assert verdict(altered) is None
                altered=deepcopy(wire)
                del altered["units"][0]["supported"]
                assert verdict(altered) is None
                if mode=="rejected_ids":
                    wire["units"][-1]["id"]=wire["units"][0]["id"]
                return wire
            provider.audit_wire=validate_wire
        def confirm(fields,body):
            items=fields["propositions"]
            passages={k:r for d in fields["documents"] for k,r in d["passages"].items()}
            for item in items.values():
                i=claims.index(item["statement"])
                assert item["cited"]==[proof["ids"][i]]
                assert passages[item["cited"][0]]["text"].strip()==source[i]
                if not replay:
                    assert i!=2
            checked.extend(item["statement"] for item in items.values())
            return dict.fromkeys(items,"supported")
        provider.ground=confirm
        result=asyncio.run(ask(question)); text=result["response"]
        if mode=="http400":
            from sqlalchemy import select
            from zylch.storage import database
            from zylch.storage.models import LlmReservation,LlmUsage
            with database.get_engine().connect() as conn:
                charges=conn.execute(select(LlmUsage.__table__)).mappings().all()
                holds=conn.execute(select(LlmReservation.__table__)).mappings().all()
            # The provider refused the audit's grammar: the turn abstains, and the receipt keeps the rejection.
            from zylch.assistant.source_review import UNVERIFIED
            receipt=result["metadata"]["source_review"]
            assert not result["metadata"].get("error") and text.startswith(UNVERIFIED["en"]) and not receipt.get("support")
            assert receipt["provider_rejection"]["stage"]=="compact_audit" and receipt["provider_rejection"]["status"]==400
            assert "compiled grammar is too large" in receipt["provider_rejection"]["detail"]
            assert not checked and all(line not in text for line in claims)
            outstanding=sum(h["settled_at"] is None for h in holds)
            assert outstanding==int("/" in model) and len(holds)==len(provider.requests)==len(charges)+outstanding
            empty=[r for r in charges if r["input_tokens"]==r["output_tokens"]==0 and r["est_cost_usd"]==0]
            assert len(empty)==1-outstanding and len(charges)>1
            return {"grammar":proof,"delivered_facts":0,"simulated_http":400,"zero_settlements":len(empty),
                    "unresolved_holds":outstanding,"simulated_successful_usage_rows":len(charges)-len(empty)}
        receipt=result["metadata"]["source_review"]
        if mode=="rejected_ids":
            assert not checked and not receipt.get("support") and all(line not in text for line in claims)
            assert_settled(provider)
            return {"text":text,"grammar":proof,"review":receipt}
        if volume:
            from zylch.assistant.unit_entailment import MAX_CALLS
            assert provider.current_review.unit_call_count == provider.current_review.status_call_count == MAX_CALLS
            assert [r["check"] for r in receipt["reviews"] if r["purpose"] == "compact_ground"] == [
                "grounding", "status"] * MAX_CALLS
        expected=set(range(len(claims)))
        if mode=="thirteen":
            expected-={1,12}
        if not replay:
            expected.remove(2)
        assert all((line in text)==(i in expected) for i,line in enumerate(claims))
        assert direct in checked and len(set(checked))==(12 if mode=="thirteen" else len(expected))
        assert len(receipt["support"])==len(expected)
        assert all(c["source_sha256"] and c["byte_end"]>c["byte_start"] for u in receipt["support"] for c in u["citations"])
        assert_settled(provider)
        return {"text":text,"attested_units":len(set(checked)),"published":len(receipt["support"]),"grammar":proof,"review":receipt}
    finally:
        clear_session()


@pytest.mark.parametrize("mode",["seven","thirteen","mixed","malformed","unknown","missing"])
def test_source_comparison_status(journey,mode):
    exercise_comparison_status(journey,journey.ask,mode,MODELS[1])


@pytest.mark.parametrize("model",MODELS)
def test_full_size_compact_audit(journey,model):
    exercise_comparison_status(journey,journey.ask,"volume",model)


def test_duplicate_decision_in_full_audit_fails_closed(journey):
    exercise_comparison_status(journey,journey.ask,"rejected_ids",MODELS[-1])


@pytest.mark.parametrize("model",[MODELS[0],MODELS[-1]])
def test_provider_grammar_refusal_uses_native_settlement(journey,model):
    exercise_comparison_status(journey,lambda question:journey.ask(question,allow_error=True),"http400",model)


def exercise_grounding_groups(journey, ask, mode, model):
    import httpx
    from zylch.auth import set_session, clear_session
    from zylch.assistant import compact_answer as contract
    from zylch.llm.k3_source_audit import matches
    from tests.rpc.test_company_memory_candidate import OWNER

    question = "Which depot is in service and what are its terms?"
    first = "The eastern depot is in service."
    rest = ["The charge is 24 EUR.", "The charge is twenty-four euros.", "The rate is 3 EUR per month.",
            "Service began last year.", "The eastern depot is in service and delivery is free.",
            "Only the eastern depot may be used."]
    notice = "The eastern depot is open for service."
    proposal = "The proposed monthly rate is 3 EUR. Free delivery is under consideration."
    contrary = "The proposal was cancelled. The rate now applies per day, starting this year."
    set_session(uid=OWNER, email=OWNER+"@example.test", id_token="local-control", expires_at_ms=int(time.time()*1000)+600000)
    try:
        provider = journey.configure(model)
        provider.replies = [calls(["read_document","read_email"]), "I checked both sources."]
        journey.documents.update(read_document={"path":"depot.md", "text":notice+"\n\n"+proposal},
                                 read_email={"id":"terms","headers":{"subject":"Revision"},"body_plain":contrary})
        provider.assess_originals = lambda f: {"requirements":[{"phrase":question,"target":question,"families":[],"need":"scoped","direct":{"id":"","quote":""}}]}
        def draft(stage, fields):
            if stage == "compact_repair":
                if mode == "empty":
                    pid=fields["units"][-1]["passages"][0]
                    return {"keep":[],"changes":[{"for":"U7","text":notice,"passages":[pid]}]}
                return ""
            ids = {v["text"].strip():p for d in fields["documents"] for p,v in d["passages"].items()}
            if stage == "compact_write":
                return " ".join(f"{line} [{ids[notice if i in (0,5,6) else proposal]}]" for i,line in enumerate([first,*rest]))
            unit = {**dict.fromkeys(contract.LOCAL, True),"comparison":"not_applicable","independent":True,"needs":["O1"],"derived":False,"calculations":[]}
            return {"language":"en","overall":dict.fromkeys(contract.GLOBAL,True),
                    "units":dict.fromkeys((u["id"] for u in fields["units"]), unit),
                    "coverage":{"O1":{"state":"covered","gap":""}}}
        provider.compact = draft
        receipts=[]
        def judge(fields, wire):
            items = fields["propositions"]
            passages={p:v["text"].strip() for d in fields["documents"] for p,v in d["passages"].items()}
            assert {notice,proposal,contrary} <= set(passages.values())
            assert not any(contrary == passages[p] for u in items.values() for p in u["cited"])
            for uid, item in items.items():
                assert item["statement"] == [first,*rest][int(uid[1:])-1]
                assert item["needs"] == ["O1"] and item["calculations"] == []
            native_low = model == MODELS[1]
            if native_low:
                native={"model":model,"system":wire["messages"][0]["content"],"messages":wire["messages"][1:],
                        "thinking":{"type":"adaptive"},"output_config":{"effort":"low","format":contract.schema("compact_ground",fields)},
                        "service_tier":"standard_only","max_tokens":wire["max_tokens"]}
                assert matches(native) and not matches({**native,"tools":[]}) and not matches({**native,"max_tokens":contract.CAP})
                tampered=json.loads(json.dumps(fields))
                tampered["propositions"][next(iter(items))]["cited"]=["P999"]
                assert not matches({**native,"messages":[{"role":"user","content":json.dumps(tampered)}]})
            receipts.append({"ids":list(items),"native_low":native_low,"cap":wire["max_tokens"],"documents":len(fields["documents"])})
            if "U7" in items:
                if mode=="empty":
                    return ""
                if mode=="truncated":
                    return httpx.Response(200,json={"model":model,"choices":[{"finish_reason":"length","message":{"role":"assistant","content":'{"U7":"supported"}'}}],
                                                     "usage":{"prompt_tokens":140,"completion_tokens":contract.GROUND_CAP,"cost":"0.00002"}})
                return {"U7":"uncertain"}
            return {"U1":"supported","U2":"insufficient","U3":"insufficient","U4":"contradicted","U5":"contradicted","U6":"insufficient"}
        provider.ground=judge
        result=asyncio.run(ask(question));text=result["response"];review=result["metadata"]["source_review"]
        assert first+"\ndepot.md" in text and all(s not in text for s in rest)
        assert len(review["support"])==1 and review["support"][0]["citations"][0]["source_sha256"]
        assert [r["ids"] for r in receipts]==[["U1","U2","U3","U4","U5","U6"],["U7"]]
        # Direct Sonnet 5.5 reasons on every request: its grounding has the larger cap of `stage_reasoning.py`.
        from zylch.assistant.stage_reasoning import CAPS
        assert all(r["cap"]==(CAPS["compact_ground"][0] if model==MODELS[-1] else contract.GROUND_CAP) for r in receipts)
        assert all(r["purpose"]!="unit_entailment" for r in review["reviews"])
        assert_settled(provider)
        return {"mode":mode,"text":text,"groups":receipts,"review":review}
    finally:
        clear_session()


@pytest.mark.parametrize("mode,model",[("uncertain",MODELS[0]),("uncertain",MODELS[-1]),("empty",MODELS[1]),("truncated",MODELS[1])])
def test_grounding_requires_complete_individual_support(journey, mode, model):
    exercise_grounding_groups(journey,journey.ask,mode,model)


def exercise_minimum_answer(journey, ask, mode, model):
    from tests.rpc.test_company_memory_candidate import OWNER
    from zylch.auth import set_session, clear_session
    from zylch.assistant import compact_answer as contract
    from zylch.llm.k3_source_audit import matches

    calibration = "How is the survey beacon calibrated"
    warranty = "what warranty applies at the pilot station"
    signer = "who signed the inspection report"
    subjects = [calibration]
    if mode in ("requested","incomplete","unknown"):
        subjects.append(warranty)
    if mode == "partial":
        subjects.append(signer)
    if mode=="sole_relevant":
        subjects=[warranty]
    question = ", and ".join(subjects)+"?"
    hint = "replacement economics and warranty of the assembly"
    logged = "At the observatory, staff calibrate the beacon against a fixed prism."
    condition = "Calibration requires a closed shutter."
    special = "The pilot station has a two-year warranty."
    repeated = "A fixed prism is used."
    broad = "Every observatory has a two-year warranty."
    plausible = "The marque can optionally supply a laser under a separate order."
    guaranteed = "Every station includes a laser."
    sentences = [logged,condition,special,repeated,broad,guaranteed]
    answers = [logged,condition] + ([special] if warranty in subjects else [])
    set_session(uid=OWNER,email=OWNER+"@example.test",id_token="local-control",expires_at_ms=int(time.time()*1000)+600000)
    try:
        provider=journey.configure(model)
        provider.replies=[calls(["read_document"]), "I checked the register."]
        journey.documents["read_document"]={"path":"instrument.md","text":"\n\n".join([logged,condition,special,plausible])}
        provider.assess_originals=lambda f: {"requirements":[{"phrase":q,"target":q+"; seek "+hint,
            "families":[],"need":"scoped","direct":{"id":"","quote":""}} for q in subjects]}
        def draft(stage,fields):
            assert list(fields["requirements"].values()) == subjects
            assert hint not in json.dumps(fields)
            ids={r["text"].strip():p for d in fields["documents"] for p,r in d["passages"].items()}
            if stage=="compact_repair":
                return ""
            if stage=="compact_write":
                return " ".join(line+f" [{ids[src]}]" for line,src in zip(sentences,[logged,condition,special,logged,special,plausible],strict=True))
            flags={**dict.fromkeys(contract.LOCAL, True),"comparison":"not_applicable","independent":True,
                   "derived":False,"calculations":[],"needs":["O1"],"requires_units":[]}
            units={f"U{i+1}":{**flags,"answer_use":"incidental"} for i in range(len(sentences))}
            units["U1"].update(answer_use="answer",independent=False,requires_units=["U2"])
            units["U2"].update(answer_use="condition",independent=False)
            if warranty in subjects:
                units["U3"].update(answer_use="answer",needs=["O2"])
            elif mode=="incidental":
                units["U3"]["answer_use"]="answer"
            if mode.startswith("sole_"):
                for uid,flags in units.items():
                    flags.update(supported=(uid=="U3"), needs=["O1"], answer_use="answer")
            coverage={o:{"state":"missing" if need==signer else "covered","gap":signer if need==signer else ""} for o,need in fields["requirements"].items()}
            return {"language":"en","overall":dict.fromkeys(contract.GLOBAL,True),"units":units,"coverage":coverage}
        provider.compact=draft
        def ground(fields,wire):
            assert hint not in json.dumps(fields) and list(fields["requirements"].values())==subjects
            parts={p:r["text"].strip() for d in fields["documents"] for p,r in d["passages"].items()}
            items=fields["propositions"]
            if mode.startswith("sole_"):
                assert list(items)==["U3"] and parts[items["U3"]["cited"][0]]==special
                return {"U3":"supported"}
            assert items["U5"]["statement"]==broad and parts[items["U5"]["cited"][0]]==special
            assert items["U6"]["statement"]==guaranteed and parts[items["U6"]["cited"][0]]==plausible
            return {u:"insufficient" if u in ("U5","U6") else "supported" for u in items}
        def status(fields,wire):
            if mode=="budget":
                import os
                from pathlib import Path
                profile = Path(os.environ["ZYLCH_PROFILE_DIR"])/".env"
                atomic_rewrite(profile, profile.read_text().replace("LLM_DAILY_BUDGET_USD=20","LLM_DAILY_BUDGET_USD=0.001"))
            if mode=="late":
                provider.current_review.started=time.monotonic()-(provider.current_review.final_seconds-4)
            return dict.fromkeys(fields["propositions"], "supported")
        provider.status=status
        provider.ground=ground
        selections=[]
        def select(fields,wire):
            assert fields["question"]==question and list(fields["requirements"].values())==subjects
            assert set(fields)=={"question","requirements","certified"} and hint not in json.dumps(fields)
            if mode.startswith("sole_"):
                assert list(fields["certified"])==["U3"]
                selections.append(["U3"])
                return {"O1":{"use":[],"exclude":["U3"] if mode=="sole_exclude" else [],"complete":False}}
            assert set(fields["certified"])=={"U1","U2","U3","U4"}
            assert fields["certified"]["U1"]=={"text":logged,"requires":["U2"]}
            if model==MODELS[1]:
                native={"model":model,"system":wire["messages"][0]["content"],"messages":wire["messages"][1:],
                        "thinking":{"type":"adaptive"},"output_config":{"effort":"low","format":contract.schema("compact_select",fields)},
                        "service_tier":"standard_only","max_tokens":wire["max_tokens"]}
                assert matches(native) and not matches({**native,"tools":[]})
                wrong=json.loads(json.dumps(fields))
                wrong["requirements"]["O1"]=hint
                assert not matches({**native,"messages":[{"role":"user","content":json.dumps(wrong)}]})
            selections.append(list(fields["certified"]))
            decision={"O1":{"use":["U1"],"complete":True}}
            if mode=="timeout":
                raise TimeoutError("Controlled selection timeout")
            if mode=="unknown":
                decision["O2"]={"use":["U999"],"complete":True}
            if mode=="missing":
                return {"O1":{"use":[],"complete":False}}
            if mode=="partial":
                decision["O2"]={"use":[],"complete":False}
            elif mode=="requested":
                decision["O2"]={"use":["U3"],"complete":True}
            return decision
        provider.choose_certified=select
        result=asyncio.run(ask(question)); text=result["response"]; review=result["metadata"]["source_review"]
        entry=next(s for s in reversed(review["stages"]) if s["stage"]=="publication_selection")
        if mode.startswith("sole_"):
            assert (special in text)==(mode=="sole_relevant"), text
            assert len(selections)==1 and entry["selected"]==(["U3"] if mode=="sole_relevant" else [])
            assert_settled(provider)
            return {"text":text,"mode":mode,"selection":entry,"review":review}
        assert entry["selected"]==["U1","U2"]+(["U3"] if warranty in subjects else [])
        assert bool(selections)==(mode not in ("late","budget"))
        if mode=="budget":
            assert entry["stop"]=="insufficient_budget"
        if mode=="timeout":
            assert entry["stop"]=="TimeoutError"
        if mode=="late":
            assert entry["stop"]=="deadline"
        if mode in ("incomplete","unknown"):
            assert entry["assessed"]==["O1"]
        assert all(text.count(stmt)==1 for stmt in answers)
        assert not any(stmt in text for stmt in set(sentences)-set(answers))
        assert len(review["support"])==len(answers)
        assert all(s["citations"] and s["citations"][0]["source_sha256"] for s in review["support"])
        if mode=="partial":
            assert signer in text
        if mode in ("incidental","agreed_incidental","requested","partial"):
            expected = "\n\n".join(s+"\ninstrument.md" for s in answers)
            if mode=="partial":
                expected += "\n\nI could not verify the following from the records examined. "+signer
            if mode=="incidental":
                # The audit and grounder both misclassify the warranty as essential to calibration.
                # The selector omits it. Keep the requested facts and surface the disagreement.
                assert entry["omitted"] == {"O1": ["U3"]}
                expected += "\n\nI could not confirm whether these findings answer every part of your question."
            assert text == expected
        if mode=="timeout":
            from zylch.llm.budget import budget_snapshot
            assert round(budget_snapshot(OWNER)["reserved_usd"]*1000000)==entry["bound_micro_usd"]
        else:
            assert_settled(provider)
        return {"text":text,"mode":mode,"selection":entry,"review":review}
    finally:
        clear_session()


@pytest.mark.parametrize("mode,model",[("incidental",MODELS[1]),("agreed_incidental",MODELS[1]),("requested",MODELS[1]),("partial",MODELS[-1]),("incomplete",MODELS[0]),("late",MODELS[1]),("missing",MODELS[1]),("unknown",MODELS[-1]),("budget",MODELS[1]),("timeout",MODELS[1]),("sole_exclude",MODELS[1]),("sole_relevant",MODELS[-1])])
def test_select_minimum_certified_answer(journey,mode,model):
    exercise_minimum_answer(journey,journey.ask,mode,model)


def exercise_complete_propositions(journey, ask, mode, model, monkeypatch):
    import base64
    from zylch.auth import set_session, clear_session
    from zylch.assistant import compact_answer as contract
    from zylch.services import project_store
    from tests.rpc.test_company_memory_candidate import OWNER

    owner=OWNER+"@example.test"
    from zylch.rpc import firebase_auth
    expiry=int(time.time())+600
    def verify(value):
        assert value=="local-control"
        return {"sub":OWNER,"email":owner,"exp":expiry}
    monkeypatch.setattr(firebase_auth,"verify_firebase_id_token",verify)
    set_session(uid=OWNER,email=owner,id_token="local-control",expires_at_ms=int(time.time()*1000)+600000)
    monkeypatch.setenv("MEMORY_KEY","")
    try:
        provider=journey.configure(model)
        technical=mode.startswith("technical")
        dated=mode.startswith("date")
        body=""
        edited="2018-06-11"
        north="Mara recorded the north survey."
        south="Oren recorded the south survey."
        high="The northern pulse lasted eight milliseconds."
        low="The southern pulse lasted twelve milliseconds."
        report="Priya relayed Omar's statement to the trust."
        amount="Omar said he had transferred 14 tokens."
        confirmed="The clearing receipt confirms Omar transferred 14 tokens for repairs."
        account="The account reference is W-6."
        unsound="Omar transferred exactly 14 tokens as the sole payment for repairs."
        faithful="Priya relayed that Omar reported transferring 14 tokens."
        revision_date=""
        if dated:
            question="When was this revision created and what update date does the document declare?"
            body=("---\nupdated: "+edited+"\n---\n\n" if mode=="date_both" else "")+"The survey manual covers pulse measurements."
            with project_store.connection() as (_,space):
                pass
            written=project_store.create(space,"observatory",{"manual.md":base64.b64encode(body.encode()).decode()},owner)
            revision_date=written["files"][0]["created_at"]
            provider.replies=[[{"type":"tool_use","id":"manual","name":"read_company_project","input":{"project":"observatory","path":"manual.md"}}], "I checked the manual."]
            facts=["This stored revision was created on "+revision_date[:10]+".","The document declares an update on "+edited+"."]
        elif technical:
            question="Who measured the northern and southern pulses, and how long did each last?"
            journey.documents["read_document"]={"path":"pulse.md","text":"\n\n".join((north,high,south,low))}
            facts=["Mara measured a northern pulse of eight milliseconds.","Oren measured a southern pulse of twelve milliseconds."]
            provider.replies=[calls(["read_document"]), "I checked the readings."]
        else:
            question="What does the record establish about Omar's transfer and the account reference?"
            journey.documents["read_email"]={"id":"trust-mail","headers":{"from_name":"Devon","subject":"Trust record"},
                "body_plain":"\n\n".join(([confirmed] if mode=="receipt" else [report,amount])+[account])}
            facts=[("Omar transferred 14 tokens for repairs." if mode=="receipt" else faithful),account]
            provider.replies=[calls(["read_email"]), "I checked the record."]
        subjects=["When was this revision created","what update date does the document declare"] if dated else [question]
        if mode=="technical_repair":
            subjects=["Who measured the northern and southern pulses", "how long did each last"]
        provider.assess_originals=lambda f: {"requirements":[{"phrase":q,"target":q,"families":[],"need":"scoped","direct":{"id":"","quote":""}} for q in subjects]}
        issued={}
        audit_evidence=[]
        def statement(*pairs):
            return {"parts":[{"text":t,"passages":[p]} for t,p in pairs]}
        def first(stage,fields):
            doc,=fields["documents"]
            parts=doc["passages"]
            def pid(quote):
                return next(k for k,r in parts.items() if r["text"].strip()==quote)
            if stage=="compact_repair":
                if mode=="technical_repair":
                    return {"keep":[{"unit":"U1","passages":[pid(north),pid(high)]}],
                            "changes":[{"for":"U2","text":facts[1],"passages":[pid(south),pid(low)]}]}
                if mode=="ground_repair":
                    return {"keep":[{"unit":"U2","passages":[pid(account)]}],
                            "changes":[{"for":"U1","text":faithful,"passages":issued["report"]}]}
                return ""
            if stage=="compact_write":
                body_wire=provider.requests[-1]
                advertised=(body_wire.get("response_format") or {}).get("json_schema") or body_wire["output_config"]["format"]
                assert advertised["schema"]==contract.schema(stage,fields)["schema"]
                if dated:
                    assert "date" not in doc["origin"] and doc["origin"]["revision_created_at"]==revision_date
                    assert "document_updated_at" not in doc["origin"]
                    date_id=pid(revision_date)
                    assert parts[date_id]["field"]=="revision_created_at"
                    front=next((k for k,r in parts.items() if r["role"]=="front_matter"),None)
                    assert bool(front)==(mode=="date_both")
                    issued.update(stamp=date_id,front=front)
                    rows=[statement((facts[0],date_id))]
                    if front:
                        rows.append(statement((facts[1],front)))
                    rows.append(statement(("The document itself declares an update on "+revision_date[:10]+".",date_id)))
                elif technical:
                    rows=[
                        statement(("Mara",pid(north)),(" measured a northern pulse of eight milliseconds",pid(high))),
                        statement(("Oren" if mode=="technical_complete" else "They",pid(south)),
                                  (" measured a southern pulse of twelve milliseconds.",pid(low))),
                    ]
                    rows[0]["parts"].append({"text":".","passages":[]})
                elif mode=="receipt":
                    rows=[statement((facts[0],pid(confirmed))),statement((account,pid(account)))]
                else:
                    issued["report"]=[pid(report),pid(amount)]
                    rows=[statement(("According to Priya, ",pid(report)),(unsound,pid(amount))),statement((account,pid(account))),
                          statement((unsound,pid(amount)))]
                return {"statements":rows}
            flags={**dict.fromkeys(contract.LOCAL, True),"comparison":"not_applicable","independent":True,
                   "derived":False,"calculations":[],"needs":["O1"],"requires_units":[],"answer_use":"answer"}
            rows=fields["units"]
            assert all(len(r["parts"])==len(json.loads(fields["answer"])["statements"][i]["parts"]) for i,r in enumerate(rows))
            checked={r["id"]:dict(flags) for r in rows}
            if mode=="technical_repair":
                audit_evidence.append([(part["text"],[parts[p]["text"].strip() for p in part["passages"]])
                                       for part in rows[0]["parts"]])
                if len(audit_evidence)==2:
                    checked["U1"]["needs"]=["O1","O2"]
            if dated:
                for i in range(1,len(rows)):
                    checked[rows[i]["id"]]["needs"]=["O2"]
            narrower=([{"unit":"U1","statement":unsound if mode=="invented_narrow" else faithful,"passages":issued["report"] if mode in ("report","invented_narrow") else ["P999"]}]
                      if mode in ("report","wrong_binding","invented_narrow") else [])
            return {"language":"en","overall":dict.fromkeys(contract.GLOBAL,True),"units":checked,"narrowings":narrower,
                    "coverage":{o:{"state":"missing" if mode=="date_missing" and o=="O2" else "covered",
                                   "gap":q if mode=="date_missing" and o=="O2" else ""} for o,q in fields["requirements"].items()}}
        provider.compact=first
        seen={}
        rounds=[]
        retained_evidence=[]
        def judge(fields,wire):
            docs={p:r for d in fields["documents"] for p,r in d["passages"].items()}
            response={}
            rounds.append([item["statement"] for item in fields["propositions"].values()])
            for uid,item in fields["propositions"].items():
                text=item["statement"]
                assert text=="".join(part["text"] for part in item["parts"]).strip()
                assert {p for part in item["parts"] for p in part["passages"]}==set(item["cited"])
                if mode=="technical_repair" and uid=="U1":
                    retained_evidence.append([(part["text"],[docs[p]["text"].strip() for p in part["passages"]])
                                              for part in item["parts"]])
                if technical and (uid=="U1" or len(rounds)==1) and mode!="technical_repair":
                    a,b=item["parts"][:2]
                    assert [docs[p]["text"].strip() for p in a["passages"]]==[north if uid=="U1" else south]
                    assert [docs[p]["text"].strip() for p in b["passages"]]==[high if uid=="U1" else low]
                if text==faithful:
                    assert [docs[p]["text"].strip() for p in item["cited"]]==[report,amount]
                if dated and text==facts[0]:
                    assert [docs[p]["field"] for p in item["cited"]]==["revision_created_at"]
                seen[uid]=text
                response[uid]="supported" if text in facts else "insufficient"
            return response
        provider.ground=judge
        result=asyncio.run(ask(question));review=result["metadata"]["source_review"];text=result["response"]
        expected=(facts[:1] if mode in ("technical_partial","date_missing") else [account] if mode in ("wrong_binding","invented_narrow") else facts)
        assert all(fact in text for fact in expected) and len(review["support"])==len(expected)
        assert unsound not in text and "They measured" not in text
        if technical:
            assert text.startswith(facts[0]+"\npulse.md") and len(review["support"][0]["citations"])==2
            assert (facts[1] in text)==(mode in ("technical_complete","technical_repair"))
        if mode=="technical_repair":
            assert retained_evidence==[[
                ("Mara",[north]),(" measured a northern pulse of eight milliseconds",[high]),(".",[])
            ]]*2, retained_evidence
            assert audit_evidence==retained_evidence
            assert rounds==[[facts[0],"They measured a southern pulse of twelve milliseconds."],facts]
            assert sum(s["stage"]=="compact_repair" for s in review["stages"])==1
            assert text=="\n\n".join(fact+"\npulse.md" for fact in facts)
        if mode=="report":
            assert seen["U1"]==faithful and seen["U3"]==unsound
            assert len(review["support"][0]["citations"])==2
        if mode=="ground_repair":
            assert len(rounds)==2 and faithful not in rounds[0] and faithful in rounds[1]
            assert sum(s["stage"]=="compact_repair" for s in review["stages"])==1
        if mode=="invented_narrow":
            assert seen["U1"]==unsound and faithful not in text
        if mode=="receipt":
            assert faithful not in text and text.startswith(facts[0]+"\nTrust record")
        if mode=="wrong_binding":
            assert "U1" not in seen and faithful not in text
        if dated:
            assert "The document itself declares an update on "+revision_date[:10] not in text
            read=next(r for r in review["reads"] if r["tool"]=="read_company_project" and r["complete"])
            assert read["revision_created_at"]==revision_date
            stamp_ref=review["support"][0]["citations"][0]
            assert stamp_ref["id"]==read["id"] and stamp_ref["field"]=="revision_created_at" and stamp_ref["source_sha256"]
            if mode=="date_both":
                cited=review["support"][1]["citations"][0]
                assert cited["field"]=="body" and "updated: "+edited in body[cited["start"]:cited["end"]]
            else:
                assert subjects[1] in text
        assert_settled(provider)
        return {"mode":mode,"text":text,"checked":seen,"review":review,"retained_evidence":retained_evidence,"audit_evidence":audit_evidence}
    finally:
        clear_session()


@pytest.mark.parametrize("mode,model",[("technical_repair",MODELS[1]),("technical_complete",MODELS[1]),("technical_partial",MODELS[-1]),("report",MODELS[1]),
                                       ("receipt",MODELS[0]),("wrong_binding",MODELS[-1]),("ground_repair",MODELS[1]),("invented_narrow",MODELS[0]),("date_both",MODELS[1]),("date_missing",MODELS[-1])])
def test_complete_propositions_and_source_dates(journey,mode,model,monkeypatch):
    exercise_complete_propositions(journey,journey.ask,mode,model,monkeypatch)


def exercise_audit_links(journey, ask, mode, model):
    from zylch.auth import set_session,clear_session
    from zylch.assistant import compact_answer as contract
    from tests.rpc.test_company_memory_candidate import OWNER

    question="Which gate receives the samples and who records arrivals?"
    topics=["Which gate receives the samples","who records arrivals"]
    lines=["The east gate receives the samples.","Iris records arrivals.","The stores open at dawn.",
           "The yard has two gates.","The rota is printed on blue paper."]
    set_session(uid=OWNER,email=OWNER+"@example.test",id_token="local-control",expires_at_ms=int(time.time()*1000)+600000)
    try:
        provider=journey.configure(model)
        journey.documents["read_document"]={"path":"operations.md","text":"\n\n".join(lines)}
        provider.replies=[calls(["read_document"]),"I checked the operations manual."]
        provider.assess_originals=lambda p:{"requirements":[
            {"phrase":q,"target":q,"families":[],"need":"scoped","direct":{"id":"","quote":""}} for q in topics]}
        repairs=[]
        corrected=False
        def respond(stage,p):
            nonlocal corrected
            ids={r["text"].strip():pid for d in p["documents"] for pid,r in d["passages"].items()}
            if stage=="compact_write":
                return {"statements":[contract.written_proposition(line,[ids[line]]) for line in lines]}
            if stage=="compact_repair":
                repairs.append(p["rejections"])
                if mode=="restore":
                    assert "O2" in repairs[-1]["missing"]
                    corrected=True
                    return {"keep":[{"unit":"U1","passages":[ids[lines[0]]]}],
                            "changes":[{"for":"O2","text":lines[1],"passages":[ids[lines[1]]]}]}
                return ""
            flags={}
            for r in p["units"]:
                idx=lines.index(r["text"])
                links=(["O1"] if idx==0 else ["O2"]) if corrected else ["O1"] if mode=="late" and idx==0 else []
                flags[r["id"]]={**dict.fromkeys(contract.LOCAL,True),"relevant":idx!=3,
                    "answer_use":"incidental" if idx==4 else "answer","needs":links,"independent":True,
                    "comparison":"not_applicable","derived":False,"calculations":[]}
            if mode=="late":
                provider.current_review.started=time.monotonic()-(provider.current_review.final_seconds-24)
            return {"language":"en","overall":dict.fromkeys(contract.GLOBAL,True),"units":flags,
                    "coverage":{o:{"state":"covered","gap":""} for o in p["requirements"]}}
        provider.compact=respond
        mapping=[]
        def link(p,wire):
            assert p["question"]==question and list(p["requirements"].values())==topics
            assert p["candidates"]=={"U1":lines[0],"U2":lines[1],"U3":lines[2]}
            form=(wire.get("response_format") or {}).get("json_schema") or wire["output_config"]["format"]
            spec=form["schema"]["properties"]["links"]["items"]
            assert spec["properties"]["id"]=={"type":"string"}
            spec=contract.local_schema("compact_link",p)["schema"]["properties"]["links"]["items"]
            assert spec["properties"]["id"]["enum"]==["O1","O2"] and spec["properties"]["use"]["items"]["enum"]==["U1","U2","U3"]
            assert wire["max_tokens"]==contract.SELECT_CAP
            if model==MODELS[1]:
                from zylch.llm.k3_source_audit import matches
                native={"model":model,"system":wire["messages"][0]["content"],"messages":wire["messages"][1:],
                        "thinking":{"type":"adaptive"},"output_config":{"effort":"low","format":contract.schema("compact_link",p)},
                        "service_tier":"standard_only","max_tokens":wire["max_tokens"]}
                assert matches(native) and not matches({**native,"tools":[]})
                altered={**p,"requirements":{"O1":"unrequested source topic"}}
                assert not matches({**native,"messages":[{"role":"user","content":json.dumps(altered)}]})
            mapping.append(p["candidates"])
            if mode=="full":
                return {"links":[{"id":"O1","use":["U1","U3"]},{"id":"O2","use":["U2"]}]}
            return {"links":[{"id":"O1","use":["U1"]},{"id":"O2","use":["U999"]}]}
        provider.link_requirements=link
        grounded={}
        def confirm(p,wire):
            for uid,r in p["propositions"].items():
                assert r["statement"]==lines[int(uid[1:])-1]
                grounded[uid]=r["needs"]
            return dict.fromkeys(p["propositions"],"supported")
        provider.ground=confirm
        provider.choose_certified=lambda f,w:{o:{"use":[u] if u in f["certified"] else [],"complete":u in f["certified"]}
                                              for o,u in (("O1","U1"),("O2","U2"))}
        result=asyncio.run(ask(question));review=result["metadata"]["source_review"];text=result["response"]
        if mapping:
            assert next(r for r in review["stages"] if r["stage"]=="requirement_links")["bound_micro_usd"]>0
        assert bool(mapping)==(mode!="late") and len(mapping)<=1
        assert lines[0] in text and (lines[1] in text)==(mode in ("full","restore"))
        assert all(line not in text for line in lines[2:])
        assert grounded["U1"]==["O1"] and "U4" not in grounded and "U5" not in grounded
        if mode in ("full","restore"):
            expected = "\n\n".join(line+"\noperations.md" for line in lines[:2])
            if mode == "full":
                # The link stage and grounder include opening hours as essential. Selection drops them.
                assert grounded["U3"] == ["O1"]
                expected += "\n\nI could not confirm whether these findings answer every part of your question."
            assert grounded["U2"]==["O2"] and text == expected
        if mode=="partial":
            assert "U2" not in grounded and repairs and "O2" in repairs[0]["missing"]
        if mode=="late":
            assert not repairs and next(r for r in review["stages"] if r["stage"]=="requirement_links")["stop"]=="deadline"
        assert_settled(provider)
        return {"text":text,"grounded":grounded,"mapping":mapping,"repairs":repairs,"review":review}
    finally:
        clear_session()


@pytest.mark.parametrize("mode,model",[("full",MODELS[1]),("partial",MODELS[-1]),("restore",MODELS[0]),("late",MODELS[1])])
def test_reconcile_missing_answer_links(journey,mode,model):
    exercise_audit_links(journey,journey.ask,mode,model)


def exercise_unknown_operands(journey, ask, mode, model):
    from zylch.auth import set_session,clear_session
    from zylch.assistant import compact_answer as contract
    from tests.rpc.test_company_memory_candidate import OWNER

    question="How much longer does the loaded cycle take?"
    base="The loaded cycle takes 8 h."
    other="The empty cycle takes 3 h."
    valid="The loaded cycle takes 5 h longer."
    invalid="The loaded cycle takes 9 h longer."
    set_session(uid=OWNER,email=OWNER+"@example.test",id_token="local-control",expires_at_ms=int(time.time()*1000)+600000)
    try:
        provider=journey.configure(model)
        journey.documents["read_document"]={"path":"cycles.md","text":base+"\n\n"+other}
        provider.replies=[calls(["read_document"]),"I checked the log."]
        provider.assess_originals=lambda p:{"requirements":[{"phrase":question,"target":question,"families":[],
                                                 "need":"scoped","direct":{"id":"","quote":""}}]}
        stages=[]
        def respond(stage,p):
            stages.append(stage)
            passages=p["documents"][0]["passages"]
            ids={r["text"].strip():pid for pid,r in passages.items()}
            a,b=ids[base],ids[other]
            if stage=="compact_write":
                bad=contract.written_proposition(invalid,[] if mode=="no_refs" else [a,"P999"])
                return {"statements":[contract.written_proposition(valid,[a,b]),bad] if mode=="mixed" else [bad]}
            if stage=="compact_repair":
                if mode=="mixed":
                    return ""
                assert p["rejections"]["missing"]==["O1"] and not p["units"][0]["bound"]
                return {"keep":[],"changes":[{"for":"U1","text":valid,"passages":[a,"P999"] if mode=="bad_repair" else [a,b]}]}
            checked={}
            for r in p["units"]:
                correct=r["text"]==valid
                calc={"op":"subtract","result":"5" if correct else "9","unit":"h",
                    "left":{"passage":a,"literal":"8","unit":"h","basis":"The loaded cycle","relation":"takes",
                            "basis_scope":"unconditional","context":quantity_context(passages,a)},
                    "right":{"passage":b if correct else "P999","literal":"3","unit":"h","basis":"The empty cycle",
                             "relation":"takes","basis_scope":"unconditional","context":quantity_context(passages,b)}}
                checked[r["id"]]={**dict.fromkeys(contract.LOCAL,True),"independent":True,"needs":["O1"],
                                  "comparison":"verified","derived":True,"calculations":[calc]}
            return {"language":"en","overall":dict.fromkeys(contract.GLOBAL,True),"units":checked,
                    "coverage":{"O1":{"state":"covered","gap":""}}}
        provider.compact=respond
        grounded=[]
        def confirm(p,w):
            for item in p["propositions"].values():
                assert item["statement"]==valid and len(item["cited"])==2 and item["calculations"]
                grounded.append(item["statement"])
            return dict.fromkeys(p["propositions"],"supported")
        provider.ground=confirm
        result=asyncio.run(ask(question));review=result["metadata"]["source_review"];text=result["response"]
        if mode=="bad_repair":
            assert valid not in text and invalid not in text and not grounded and not review.get("support")
            assert stages==["compact_write","compact_repair"]
        else:
            assert text==valid+"\ncycles.md" and grounded==[valid] and len(review["support"][0]["citations"])==2
        if mode not in ("mixed","bad_repair"):
            assert stages==["compact_write","compact_repair","compact_audit"]
        assert_settled(provider)
        return {"text":text,"stages":stages,"grounded":grounded,"review":review}
    finally:
        clear_session()


@pytest.mark.parametrize("mode,model",[("mixed",MODELS[1]),("unissued",MODELS[-1]),("no_refs",MODELS[1]),("bad_repair",MODELS[0])])
def test_unknown_arithmetic_references(journey,mode,model):
    exercise_unknown_operands(journey,journey.ask,mode,model)


def exercise_verified_basic(journey,ask,mode,model):
    import httpx
    from zylch.auth import set_session,clear_session
    from zylch.assistant import compact_answer as contract
    from tests.rpc.test_company_memory_candidate import OWNER
    topics=["Who authorized the locker for the maps","when may it open"]
    conditional=mode in ("independent_condition","incidental_condition")
    if conditional:
        topics=["What rules govern opening the map locker"] if mode=="independent_condition" else ["Who authorized the locker for the maps"]
    if mode=="requested":
        topics.append("what are the separate linen and brass storage offers")
    question=", and ".join(topics)+"?"
    prefix="I relayed the following authorization:"
    action="Taro approved the glass locker for the maps."
    fact="Min reported that Taro approved the glass locker for the maps."
    condition="The locker may open only after the seal is logged."
    extras=["The linen offer covers storage for ten days.","The brass offer covers storage for two days."]
    lines=[fact,condition]+([] if mode=="base" else extras)
    set_session(uid=OWNER,email=OWNER+"@example.test",id_token="local-control",expires_at_ms=int(time.time()*1000)+600000)
    try:
        provider=journey.configure(model)
        if mode.startswith("spelling_"):
            def spelling(stage,owner,pid):
                if mode=="spelling_wrong" and pid==prefix_id[0]:
                    return f"{other_id[0]}.{pid}"
                return f"{owner}{':' if stage=='compact_write' else '.'}{pid}"
            prefix_id=[]
            other_id=[]
            provider.passage_spelling=spelling
        journey.documents["read_email"]={"id":"locker-notice","headers":{"from_name":"Ada" if mode=="borrow" else "Min","subject":"Depot notice"},
            "body_plain":"\n".join((prefix,action,"",condition,"",*extras))}
        journey.documents["read_document"]={"path":"roster.md","text":"Min"}
        provider.replies=[calls(["read_email","read_document"]),"I checked the notice."]
        provider.assess_originals=lambda p:{"requirements":[{"phrase":q,"target":q,"families":[],"need":"scoped",
            "direct":{"id":"","quote":""}} for q in topics]}
        observations={}
        def draft(stage,p):
            if stage=="compact_repair":
                return ""
            mail,other=p["documents"]
            parts=mail["passages"]
            def pid(words):
                return next(k for k,r in parts.items() if r["text"].strip()==words)
            anchors=[pid(prefix),pid(condition)]+[pid(s) for s in lines[2:]]
            if stage=="compact_write":
                if mode.startswith("spelling_"):
                    prefix_id[:]=[pid(prefix)]
                    other_id[:]=[other["id"]]
                rows=[contract.written_proposition(s,[a]) for s,a in zip(lines,anchors)]
                if mode=="part_limit":
                    rows[0]["parts"].extend({"text":" ","passages":[]} for _ in range(32))
                return {"statements":[rows[i] for i in (2,0,3,1)] if mode=="permuted" else rows}
            units={}
            for row in p["units"]:
                s=row["text"]; i=lines.index(s); a=anchors[i]
                need="O1" if i==0 else "O2" if i==1 or mode!="requested" else "O3"
                if conditional:
                    need="O1"
                proof=[{"anchor":a,"at":a,"name":"","role":"fact","quote":prefix+"\n"+action if i==0 else s}]
                if i==0:
                    speaker=next(k for k,r in other["passages"].items() if r["text"].strip()=="Min") if mode=="borrow" else pid("Min")
                    if mode not in ("no_voice","partial_voice"):
                        proof.append({"anchor":a,"at":speaker,"name":"Min","role":"speaker","quote":"Min"})
                    proof.append({"anchor":a,"at":pid(action),"name":"Taro","role":"reported_party","quote":action})
                units[row["id"]]={**dict.fromkeys(contract.LOCAL,True),"needs":[need],"answer_use":"condition" if conditional and i==1 else "answer","independent":True,
                    "derived":False,"comparison":"not_applicable","calculations":[],"witnesses":proof,
                    "contributions":[{"need":need,"fact":s.upper() if mode=="case_fact" and i==0 else s}] if i<2 or mode in ("requested","overstated") else []}
            return {"language":"en","overall":dict.fromkeys(contract.GLOBAL,True),"units":units,
                    "coverage":{o:{"state":"covered","gap":""} for o in p["requirements"]}}
        provider.compact=draft
        def judge(p,wire):
            if model==MODELS[1]:
                from zylch.llm.k3_source_audit import matches
                logical={"model":model,"system":wire["messages"][0]["content"],"messages":wire["messages"][1:],
                         "thinking":{"type":"adaptive"},"output_config":{"effort":"low","format":contract.schema("compact_ground",p)},
                         "service_tier":"standard_only","max_tokens":wire["max_tokens"]}
                assert matches(logical)
                altered=json.loads(json.dumps(p))
                first=next(iter(altered["propositions"].values()))
                first["witnesses"][0]["quote"]="These bytes never appeared in the source."
                assert not matches({**logical,"messages":[{"role":"user","content":json.dumps(altered)}]})
            decision={}
            for uid,r in p["propositions"].items():
                i=lines.index(r["statement"])
                essential=r["needs"] if i<2 or mode=="requested" else []
                if mode=="incidental_condition" and i==1:
                    essential=[]
                voices=[{"name":"Min Okafor" if mode=="partial_voice" else "Min","role":"speaker"},{"name":"Taro","role":"reported_party"}] if i==0 else []
                if mode=="sender_voice":
                    voices=voices+[{"name":"Ada Quill","role":"recipient"}] if i==0 else [{"name":"Min Okafor","role":"speaker"}]
                if i==0:
                    assert r["witnesses"][0]["quote"]==prefix+"\n"+action
                    assert r["contributions"]==[{"need":"O1","fact":fact}] and p["basic_answer"][uid]["contributions"]==r["contributions"]
                if mode=="overstated":
                    assert len(p["basic_answer"])==4
                decision[uid]={"decision":"supported","essential":essential,"voices":voices}
            return decision
        provider.ground=judge
        def cutoff(p,wire):
            observations["cap"]=cap=wire["max_tokens"]
            observations.setdefault("caps",[]).append(cap)
            # Direct Sonnet 5.5 asks a selection that stopped at its cap once more, with the larger cap of
            # `stage_reasoning.py`.
            from zylch.assistant.stage_reasoning import CAPS
            assert cap in {contract.decision_cap("compact_select",p),*([CAPS["compact_select"][1]] if model==MODELS[-1] else [])}
            if mode=="visible":
                return {"O1":{"use":["U1"],"complete":True},"O2":{"use":["U2"],"complete":True}}
            if model==MODELS[1]:
                return httpx.Response(200,json={"model":model,"choices":[{"finish_reason":"length","message":{"role":"assistant","content":""}}],
                    "usage":{"prompt_tokens":100,"completion_tokens":cap,"cost":"0.00002"}})
            return httpx.Response(200,json={"id":"cutoff","type":"message","role":"assistant","model":model,
                "content":[],"stop_reason":"max_tokens","stop_sequence":None,"usage":{"input_tokens":100,"output_tokens":cap,"cache_read_input_tokens":0,"cache_creation_input_tokens":0,"cost":"0.00002"}})
        provider.choose_certified=cutoff
        result=asyncio.run(ask(question));text=result["response"];report=result["metadata"]["source_review"]
        assert (condition in text)==(mode!="incidental_condition") and (fact in text)==(mode not in ("borrow","no_voice","partial_voice","spelling_wrong","part_limit"))
        assert all((s in text)==(mode=="requested") for s in extras)
        if mode=="spelling_valid":
            assert text=="\n\n".join(s+"\nDepot notice" for s in [fact,condition])
        if conditional:
            expected=[fact,condition] if mode=="independent_condition" else [fact]
            assert text=="\n\n".join(s+"\nDepot notice" for s in expected)
        if mode in ("base","alternatives","overstated","requested","permuted","visible","sender_voice","case_fact"):
            wanted=[fact,condition]+(extras if mode=="requested" else [])
            assert text=="\n\n".join(s+"\nDepot notice" for s in wanted)
            refs=report["support"][0]["citations"]
            assert any(r["field"]=="from_name" for r in refs)
            import hashlib
            quoted=prefix+"\n"+action
            original=journey.documents["read_email"]["body_plain"]
            assert any(r["field"]=="body" and r["start"]==0 and r["end"]==len(quoted)
                       and r["byte_end"]==len(quoted.encode()) and r["quote_sha256"]==hashlib.sha256(quoted.encode()).hexdigest()
                       and r["source_sha256"]==hashlib.sha256(original.encode()).hexdigest() for r in refs)
        assert bool(next(r for r in report["stages"] if r["stage"]=="publication_selection")["assessed"])==(mode=="visible")
        if model==MODELS[-1] and mode!="visible":
            # The selection stopped at its cap twice: once at effort high, once more at effort low and the larger cap.
            from zylch.assistant.stage_reasoning import CAPS
            assert observations["caps"][1:]==[CAPS["compact_select"][1]] and len(observations["caps"])==2
        assert_settled(provider,extra_direct_usage=[(100,c) for c in observations["caps"]] if "/" not in model else None)
        return {"text":text,"mode":mode,"observations":observations,"review":report}
    finally:
        clear_session()


@pytest.mark.parametrize("mode,model",[("part_limit",MODELS[1]),("spelling_wrong",MODELS[1]),("spelling_valid",MODELS[-1]),("independent_condition",MODELS[1]),("incidental_condition",MODELS[-1]),("permuted",MODELS[1]),("visible",MODELS[1]),("base",MODELS[1]),("alternatives",MODELS[1]),("overstated",MODELS[-1]),
    ("requested",MODELS[1]),("borrow",MODELS[-1]),("no_voice",MODELS[0]),("sender_voice",MODELS[1]),("partial_voice",MODELS[1]),("case_fact",MODELS[1])])
def test_basic_answer_survives_selection_cutoff(journey,mode,model):
    exercise_verified_basic(journey,journey.ask,mode,model)


def exercise_scope_and_project_terms(journey,ask,mode,model,monkeypatch):
    import base64
    import httpx
    from zylch.auth import set_session,clear_session
    from zylch.rpc import firebase_auth
    from zylch.assistant import compact_answer as contract
    from zylch.assistant.answer_coverage import ACCESS_CAP
    from zylch.services import project_store as store
    from zylch.services.operator_instructions import PROJECT as hidden
    from zylch.tools.project_tools import SearchProjects,ReadProject
    from tests.rpc.test_company_memory_candidate import OWNER
    owner=OWNER+"@example.test";expiry=int(time.time())+600
    monkeypatch.setattr(firebase_auth,"verify_firebase_id_token",lambda tok:{"sub":OWNER,"email":owner,"exp":expiry})
    set_session(uid=OWNER,email=owner,id_token="local-control",expires_at_ms=expiry*1000)
    monkeypatch.setenv("MEMORY_KEY","")
    instruction="Use project files only."
    query="solstice brass lantern"
    question="Where was the lantern commissioned? "+("Include any qualification of location indicated by the primary record. "*20)+instruction
    if mode=="exact":
        question+=" Match the literal phrase exactly."
    final="The lantern was commissioned at the eastern pier."
    body="The solstice register was signed. A brass instrument was recorded. "+final
    encode=lambda text:base64.b64encode(text.encode()).decode()
    try:
        provider=journey.configure(model)
        with store.connection() as (_,space): pass
        for project,document in (("timeline",body),("near","The solstice register records brass hinges."),("near-word","The solstice lantern uses brassware."),(hidden,query+" is reserved.")):
            store.write(space,project,"record.md",encode(document),0,owner)
        store.write(space,"obsolete","record.md",encode(query+" was noted."),0,owner)
        store.write(space,"obsolete","record.md",encode("An unrelated current record."),1,owner)
        invoked=[]
        for cls in (SearchProjects,ReadProject):
            run=cls.execute
            async def seen(self,*args,call=run,**kwargs):
                invoked.append((self.name,kwargs))
                return await call(self,*args,**kwargs)
            monkeypatch.setattr(cls,"execute",seen)
        batch=calls(["search_local_emails","search_company_projects"],query)
        batch[1]["input"]["exact_phrase"]=mode=="exact"
        listed=[]
        restricted=mode not in ("invalid","cutoff")
        def access(p,wire):
            assert p=={"question":question} and not invoked and not journey.executed
            # Direct Sonnet 5.5 reasons on every request: its source access has the cap of `stage_reasoning.py`.
            from zylch.assistant.stage_reasoning import CAPS
            assert wire["max_tokens"]==(CAPS["source_access"][0] if model==MODELS[-1] else ACCESS_CAP)
            fmt=(wire.get("response_format") or {}).get("json_schema") or wire["output_config"]["format"]
            assert set(fmt["schema"]["properties"])=={"instruction","allowed"}
            if model==MODELS[1]:
                from zylch.llm.k3_source_audit import access_format,matches
                logical={"model":model,"system":wire["messages"][0]["content"],"messages":wire["messages"][1:],
                         "thinking":{"type":"adaptive"},"output_config":{"effort":"low","format":access_format()},
                         "service_tier":"standard_only","max_tokens":wire["max_tokens"]}
                assert matches(logical) and not matches({**logical,"max_tokens":ACCESS_CAP+1})
                assert not matches({**logical,"messages":[{"role":"user","content":json.dumps({**p,"originals":{}})}]})
            if mode=="cutoff":
                return httpx.Response(200,json={"model":model,"choices":[{"finish_reason":"length","message":{"role":"assistant",
                    "content":json.dumps({"instruction":instruction,"allowed":["projects"]})}}],
                    "usage":{"prompt_tokens":100,"completion_tokens":ACCESS_CAP,"cost":"0.00002"}})
            if mode=="invalid":
                return {"instruction":instruction,"allowed":["not-issued"]}
            return {"instruction":instruction,"allowed":["projects"]}
        provider.access=access
        def found(wire):
            rows=json.loads(provider.results(wire)["read-1"])["data"]["items"]
            listed.extend(row["project"] for row in rows)
            if mode=="exact":
                assert not rows
                return "I found no literal match."
            assert listed==["timeline"]
            hit=rows[0]
            return [{"type":"tool_use","id":"pinned","name":"read_company_project","input":{
                "project":hit["project"],"path":hit["path"],"revision":hit["revision"],"sha256":hit["sha256"]}}]
        provider.replies=[batch,found,"I checked the register."]
        provider.assess_originals=lambda p:{"requirements":[{"phrase":question,"target":query,"families":[],
            "need":"scoped","direct":{"id":"","quote":""}}]}
        def draft(stage,p):
            if stage=="compact_repair":return ""
            pid=next(k for d in p["documents"] for k,r in d["passages"].items() if final in r["text"])
            if stage=="compact_write":return {"statements":[contract.written_proposition(final,[pid])]}
            return {"language":"en","overall":dict.fromkeys(contract.GLOBAL,True),"units":{"U1":{
                **dict.fromkeys(contract.LOCAL, True),"comparison":"not_applicable","independent":True,
                "derived":False,"calculations":[],"needs":["O1"]}},"coverage":{"O1":{"state":"covered","gap":""}}}
        provider.compact=draft
        result=asyncio.run(ask(question));text=result["response"];review=result["metadata"]["source_review"]
        assert not journey.executed
        if not restricted:
            assert not invoked and not listed and [r["purpose"] for r in review["reviews"]]==["source_access"]
        elif mode=="terms":
            assert final in text and listed==["timeline"] and any(t=="read_company_project" and p["revision"]==1 for t,p in invoked)
        else:
            assert final not in text and not listed and not any(t=="read_company_project" for t,_ in invoked)
        if mode=="terms":
            store.write(space,"literal","literal.md",encode(query),0,owner)
            assert [r["project"] for r in store.search_documents(query,1,0)["items"]]==["literal"]
            assert not store.search_documents(query,1,1)["items"]
            assert [r["project"] for r in store.search_documents(query,1,0,exact_phrase=True)["items"]]==["literal"]
        assert_settled(provider)
        return {"text":text,"mode":mode,"tools":invoked,"listed":listed,"review":review}
    finally:
        clear_session()


@pytest.mark.parametrize("mode,model",[("terms",MODELS[1]),("exact",MODELS[-1]),("invalid",MODELS[0]),("cutoff",MODELS[1])])
def test_pre_read_scope_and_project_term_recovery(journey,mode,model,monkeypatch):
    exercise_scope_and_project_terms(journey,journey.ask,mode,model,monkeypatch)


def exercise_paired_proof(journey, ask, mode, model):
    """The proof asked beside the audit, direct-evidence-first publication and the repair trigger."""
    import os
    from pathlib import Path
    from zylch.auth import set_session,clear_session
    from zylch.assistant import compact_answer as contract
    from zylch.assistant.source_review import UNVERIFIED
    from zylch.llm.budget import budget_snapshot
    from tests.rpc.test_company_memory_candidate import OWNER
    rejected=None
    # The audit narrows, so the proof asked in advance is not used: it fails before the audit replies, or after the
    # proof is asked again with the narrowing, or the ledger refuses its hold, or the provider rejects it.
    unused={"narrowed_proof_failed":"failed","narrowed_proof_failed_late":"failed_late","narrowed_proof_refused":"refused",
            "rejected_unused_proof":"rejected"}.get(mode)
    if mode=="rejected_unused_proof":
        mode="rejected_compact_proof"
    if mode.startswith("rejected_"):
        # The provider refuses the request of this stage, in the turn that sends it.
        rejected=mode.removeprefix("rejected_")
        mode={"compact_link":"unlinked_several","compact_repair":"indirect_repair"}.get(rejected,"direct_complete")
    if unused:
        mode="narrowed_proof"
    topics=["When is the tool shed unlocked","when is it locked again"]
    question=", and ".join(topics)+"?"
    unlocked="The tool shed is unlocked at seven each morning."
    locked="It is locked again when the last bench is cleared."
    keys="Spare keys hang in the office."
    early="Volunteers may open the shed earlier on market days."
    narrow="It is locked again."
    sourced=mode.startswith(("direct_","indirect"))
    conditional=mode in ("direct_failed_condition","direct_inessential_condition")
    unlinked=mode in ("requirements_truncated","requirements_retry_refused","unlinked_several","unlinked_gated","unlinked_no_time","unlinked_invalid")
    truncating={"requirements_truncated":2,"requirements_retry":1,"requirements_no_time":1,"requirements_retry_refused":1}.get(mode,0)
    repairing=mode in ("direct_no_repair","indirect_repair") or conditional
    lines=[unlocked,locked]+([early] if sourced else [])+([keys] if repairing else [])
    need={unlocked:"O1",locked:"O2",early:"O1",keys:"O2",narrow:"O2"}
    set_session(uid=OWNER,email=OWNER+"@example.test",id_token="local-control",expires_at_ms=int(time.time()*1000)+600000)
    original=contract.funded_calls
    import zylch.llm.budget as ledger
    reserve=ledger.reserve
    try:
        provider=journey.configure(model)
        if rejected:
            provider.rejected={rejected}
        journey.documents["read_email"]={"id":"shed-note","headers":{"from_name":"Rhea","subject":"Shed note"},
            "body_plain":"\n\n".join((unlocked,locked,keys))}
        journey.documents["read_document"]={"path":"roster.md","text":early}
        provider.replies=[calls(["read_email","read_document"]),"I checked the note."]
        if truncating:
            # Without requirements every source family stays open, so the review asks the chat for more before it concludes.
            provider.replies+=["I checked the note."]*3
        asked=[]
        def requirements(p):
            if p["originals"]:
                asked.append(len(asked))
            if p["originals"] and len(asked)<=truncating:
                # The reply spends its whole cap before any visible output.
                import httpx
                if mode=="requirements_no_time":
                    provider.current_review.started=time.monotonic()-provider.current_review.final_seconds+0.001
                return httpx.Response(200,json={"model":model,"choices":[{"finish_reason":"length","message":{"role":"assistant","content":""}}],
                    "usage":{"prompt_tokens":100,"completion_tokens":1280,"cost":"0.00002"}})
            mail=next((h for h,row in p["originals"].items() if row["tool"]=="read_email"),"")
            return {"requirements":[{"phrase":q,"target":q,"families":[],"need":"practice",
                "direct":{"id":mail,"quote":line} if mode.startswith("direct_") and mail else {"id":"","quote":""}}
                for q,line in zip(topics,(unlocked,locked))]}
        provider.assess_originals=requirements
        observations={}
        def profile_budget(usd):
            profile=Path(os.environ["ZYLCH_PROFILE_DIR"])/".env"
            atomic_rewrite(profile, profile.read_text().replace("LLM_DAILY_BUDGET_USD=20",f"LLM_DAILY_BUDGET_USD={usd:.6f}"))
        def elapse(seconds):
            provider.current_review.started-=seconds
        def draft(stage,p):
            ids={r["text"].strip():k for d in p["documents"] for k,r in d["passages"].items()}
            if stage=="compact_repair":
                observations["repair"]=True
                return ""
            if stage=="compact_write":
                review=provider.current_review
                if mode=="slow_proof":
                    review.started=time.monotonic()-367.6
                if mode=="proof_deadline":
                    review.started=time.monotonic()-(review.final_seconds-2)
                if mode=="audit_refused_proof_deadline":
                    review.started=time.monotonic()-(review.final_seconds-6)
                spent=budget_snapshot(OWNER)["spent_usd"]+0.00002
                if mode in ("gated_budget","unlinked_gated"):
                    from zylch.llm.openrouter_pricing import capped
                    incoming,outgoing=capped(model)
                    # Room for one request of this size and a half, where the pair needs room for two.
                    profile_budget(spent+1.5*float((4096+8192)*incoming*2+contract.CAP*outgoing)/1e6)
                if mode=="tight_budget":
                    contract.funded_calls=lambda client,calls,size=0,*,model:True
                    profile_budget(spent+1.5*provider.holds[-1]/1e6)
                return {"statements":[contract.written_proposition(s,[ids[s]]) for s in lines]}
            if mode=="audit_invalid":
                return ""
            if mode=="slow_proof":
                elapse(45.6)
            flags={**dict.fromkeys(contract.LOCAL,True),"independent":True,"derived":False,"comparison":"not_applicable","calculations":[]}
            uid={row["text"]:row["id"] for row in p["units"]}
            units={row["id"]:{**flags,"needs":[] if unlinked else [need[row["text"]]]} for row in p["units"]}
            if mode=="unlinked_no_time":
                provider.current_review.started=time.monotonic()-(provider.current_review.final_seconds-20)
            if conditional:
                # The direct answer needs a condition that the grounder then rejects, or supports without
                # finding it essential for that requirement.
                units[uid[locked]].update(independent=False,requires_units=[uid[keys]])
                units[uid[keys]].update(independent=False,answer_use="condition")
            if mode=="direct_comparison":
                units[uid[early]].update(comparison="verified")
            return {"language":"it" if mode.endswith("proof_deadline") else "en","overall":dict.fromkeys(contract.GLOBAL,True),"units":units,
                    "narrowings":[{"unit":uid[locked],"statement":narrow,"passages":[ids[locked]]}] if mode=="narrowed_proof" else [],
                    "coverage":{o:{"state":"covered","gap":""} for o in p["requirements"]}}
        provider.compact=draft
        def prove(p,result):
            observations.setdefault("narrowings",[]).append(p["narrowings"])
            if mode=="audit_refused_proof_failed" or unused in ("failed","failed_late") and not p["narrowings"]:
                # The provider answers for a model that was not asked: a fail-safe stop of the route, not a
                # refusal for the day.
                import httpx
                if model==MODELS[1]:
                    return httpx.Response(200,json={"model":"other/model","choices":[{"finish_reason":"stop","message":{"role":"assistant","content":"{}"}}],
                        "usage":{"prompt_tokens":100,"completion_tokens":10,"cost":"0.00002"}})
                return httpx.Response(200,json={"id":"fixture-other-model","type":"message","role":"assistant","model":"other-model",
                    "content":[{"type":"text","text":"{}"}],"stop_reason":"end_turn","stop_sequence":None,
                    "usage":{"input_tokens":100,"output_tokens":10,"cache_creation_input_tokens":0,"cache_read_input_tokens":0,"cost":"0.00002"}})
            if mode=="slow_proof":
                elapse(87.6-45.6)
            if mode=="proof_invalid":
                return {"proofs":"none"}
            docs={k:r["text"] for d in p["documents"] for k,r in d["passages"].items()}
            if not result["proofs"] or mode=="narrowed_proof" and not p["narrowings"]:
                # Asked before any audit reply existed: the proof of the statements as written.
                return {"proofs":[{"id":row["id"],"contributions":[{"need":need[row["text"]],"fact":row["text"]}],
                    "witnesses":[{"anchor":k,"at":k,"role":"fact","name":"","quote":docs[k]} for k in row["passages"]]} for row in p["units"]]}
            return result
        provider.prove=prove
        def link(p,wire):
            observations["link"]=list(p["candidates"].values())
            if mode=="unlinked_invalid":
                return {"links":"none"}
            only=list(p["requirements"])
            return {"links":[{"id":o,"use":[u for u,text in p["candidates"].items() if len(only)==1 or need[text]==o]} for o in only]}
        provider.link_requirements=link
        if mode=="narrowed_proof":
            # Whichever of the two returns first; a proof that fails returns well before the audit, or well after
            # the proof asked again was issued.
            provider.delays={"failed_late":{"compact_proof":1.0}}.get(unused,{"compact_audit":1.0 if unused else 0.3})
        if mode.startswith("audit_refused") or mode in ("proof_refused","requirements_retry_refused") or unused=="refused":
            from zylch.llm.budget_pricing import DailyBudgetExceeded
            refused=[]
            unproved=[]
            def refuse_first_audit(request_kwargs,transport,**kw):
                system=json.dumps(request_kwargs.get("system"),ensure_ascii=False)
                if mode=="requirements_retry_refused":
                    from zylch.assistant.answer_coverage import PLAN
                    if PLAN[:80] in system and json.loads(request_kwargs["messages"][-1]["content"])["originals"]:
                        refused.append(transport)
                        if len(refused)==2:
                            raise DailyBudgetExceeded("Controlled refusal of the second requirements hold.")
                    return reserve(request_kwargs,transport,**kw)
                if contract.AUDIT[:80] in system and not refused and mode!="proof_refused" and not unused:
                    refused.append(transport)
                    raise DailyBudgetExceeded("Controlled refusal of the audit's hold.")
                if contract.PROOF[:80] in system and not unproved and (mode in ("proof_refused","audit_refused_proof_refused") or unused=="refused"):
                    unproved.append(transport)
                    raise DailyBudgetExceeded("Controlled refusal of the advance proof's hold.")
                return reserve(request_kwargs,transport,**kw)
            ledger.reserve=refuse_first_audit
        if mode=="cancelled_audit":
            provider.delays={"compact_audit":1.5,"compact_proof":1.5}
        if mode in ("audit_first","proof_first"):
            provider.delays={"compact_audit":0.2,"compact_proof":0.6} if mode=="audit_first" else {"compact_audit":0.6}
        if mode=="proof_deadline":
            provider.delays={"compact_proof":3}
        if mode=="audit_refused_proof_deadline":
            # The advance proof waits two seconds here for an audit that was refused, then is held back past its deadline.
            provider.delays={"compact_proof":3.5}
        if mode=="tight_budget":
            # The audit's hold is still open when the ledger is asked for the proof's.
            provider.delays={"compact_audit":0.6}
        def judge(p,wire):
            if mode=="slow_proof":
                elapse(13.5+2.2)
            if mode=="narrowed_proof":
                # The proof asked again with the narrowing is the one applied; the advance one is discarded.
                item=next(r for r in p["propositions"].values() if r["needs"]==["O2"])
                assert item["statement"]==narrow and item["contributions"]==[{"need":"O2","fact":narrow}]
            rejected={"direct_inessential_condition":early}.get(mode,keys)
            return {uid:{"decision":"insufficient" if r["statement"]==rejected else "supported",
                         "essential":[] if r["statement"] in (rejected,keys) else r["needs"],"voices":[]} for uid,r in p["propositions"].items()}
        provider.ground=judge
        def choose(p,wire):
            if mode=="slow_proof":
                elapse(21.9+2.2)
            if unlinked or sourced and mode!="direct_complete":
                return ""
            return {o:{"use":[k for k,row in p["certified"].items() if need[row["text"]]==o and row["text"]!=keys],"complete":True}
                    for o in p["requirements"]}
        provider.choose_certified=choose
        def unfinished():
            return [t for t in asyncio.all_tasks() if not t.done() and "answer.<locals>" in getattr(t.get_coro(),"__qualname__","")]
        if mode=="cancelled_audit":
            async def cancel_during_audit():
                turn=asyncio.ensure_future(ask(question))
                while not provider.concurrent_holds:
                    await asyncio.sleep(0.01)
                turn.cancel()
                done,_=await asyncio.wait({turn},timeout=20)
                return bool(done) and turn.cancelled(),unfinished()
            cancelled,leftover=asyncio.run(cancel_during_audit())
            # The turn ends cancelled, no request of the pair is left running in the loop, and the two
            # abandoned requests still return in their threads and settle their reservations.
            assert cancelled and not leftover
            until=time.monotonic()+20
            while budget_snapshot(OWNER)["reserved_usd"] and time.monotonic()<until:
                time.sleep(0.1)
            assert_settled(provider)
            return {"mode":mode,"cancelled":cancelled,"concurrent_holds":provider.concurrent_holds}
        async def observed():
            reply=await ask(question)
            return reply,unfinished()
        result,leftover=asyncio.run(observed());text=result["response"]
        assert not leftover
        if rejected:
            # The turn abstains: no provider error reaches the user, nothing is published, and the receipt keeps
            # the rejection. The request after it is one already running beside it, if any.
            from sqlalchemy import select
            from zylch.storage import database
            from zylch.storage.models import LlmReservation,LlmUsage
            report=result["metadata"]["source_review"]
            refusal=report["provider_rejection"]
            router="/" in model
            assert not result["metadata"].get("error") and text.startswith(UNVERIFIED["en"]) and question in text
            assert all(s not in text for s in (unlocked,locked,early,keys,narrow)) and not report.get("support")
            assert refusal=={"stage":rejected,"status":400,"error":"OpenRouterHTTPError" if router else "BadRequestError",
                             "detail":f"Controlled rejection of the {rejected} request."}
            refused=[c for c in report["reviews"] if c.get("stop")=="provider_rejected"]
            assert [c["purpose"] for c in refused]==[rejected] and refused[0]["model"]==provider.chain_model
            assert [s.get("stop") for s in report["stages"] if s["stage"]==rejected][-1]==refusal["error"]
            kinds=[k for k,_,_ in provider.stage_log]
            if unused:
                # The rejected proof was the one asked in advance, which the narrowing audit left unused: the
                # proof is not asked again.
                assert kinds.count("compact_proof")==1 and "narrowings" not in observations
            later=set(kinds[kinds.index(rejected)+1:])
            assert later<={"compact_audit":{"compact_proof"},"compact_proof":{"compact_audit"}}.get(rejected,set())
            assert not {"compact_ground","compact_select"}&later
            with database.get_engine().connect() as conn:
                charges=conn.execute(select(LlmUsage.__table__)).mappings().all()
                holds=conn.execute(select(LlmReservation.__table__)).mappings().all()
            # Reservations as before: the router's refused request keeps its hold, the direct one is released.
            open_holds=[h for h in holds if h["settled_at"] is None]
            assert len(open_holds)==int(router) and len(holds)==len(provider.requests)==len(charges)+len(open_holds)
            released=[c for c in charges if c["input_tokens"]==c["output_tokens"]==0 and c["est_cost_usd"]==0]
            assert len(released)==1-int(router)
            return {"mode":"rejected_"+rejected,"model":model,"chain_model":provider.chain_model,"text":text,
                    "provider_rejection":refusal,"stages":report["stages"],"open_holds":len(open_holds)}
        if mode=="audit_refused_proof_failed" or unused in ("failed","failed_late"):
            # The advance proof ended in a fail-safe stop of the route. The turn stops there, whether its reply
            # would serve or the audit narrowed: no hold is taken once its failure is known, and nothing is published.
            from sqlalchemy import select
            from zylch.storage import database
            from zylch.storage.models import LlmReservation,LlmUsage
            stages=provider.current_review.stages
            audits=[s.get("stop") for s in stages if s["stage"]=="compact_audit"]
            proofs=[s.get("stop") for s in stages if s["stage"]=="compact_proof"]
            if mode=="audit_refused_proof_failed":
                # The audit's hold was refused and the audit waited for the advance proof to settle: neither is
                # asked again.
                assert refused and audits==["DailyBudgetExceeded"] and proofs==["BudgetError"]
                assert [stage for stage,_ in provider.concurrent_holds]==["compact_proof"] and observations["narrowings"]==[[]]
            elif unused=="failed":
                # It failed before the narrowing audit replied: the proof is not asked again with the narrowing.
                assert audits==["end_turn"] and proofs==["BudgetError"] and observations["narrowings"]==[[]]
                assert sorted(stage for stage,_ in provider.concurrent_holds)==["compact_audit","compact_proof"]
            else:
                # It failed after the proof was asked again with the narrowing, which was issued beside it: that
                # proof's reply is not used and no later stage is asked.
                assert audits==["end_turn"] and proofs==["BudgetError","end_turn"]
                assert sorted(len(n) for n in observations["narrowings"])==[0,1]
                assert [n[0]["statement"] for n in observations["narrowings"] if n]==[narrow]
            assert not any(s["stage"] in ("compact_ground","compact_select","compact_link","compact_repair","publication_selection") for s in stages)
            assert result["metadata"]["error"] and "source_review" not in result["metadata"] and all(s not in text for s in lines)
            with database.get_engine().connect() as conn:
                charges=conn.execute(select(LlmUsage.__table__)).mappings().all()
                holds=conn.execute(select(LlmReservation.__table__)).mappings().all()
            open_holds=[h for h in holds if h["settled_at"] is None]
            # On the router the reservation of the failed proof stays open; the direct route records what
            # the answer it received cost.
            assert len(open_holds)==int("/" in model) and len(holds)==len(provider.requests)==len(charges)+len(open_holds)
            return {"mode":mode,"unused":unused,"stages":stages,"concurrent_holds":provider.concurrent_holds,"open_holds":len(open_holds)}
        report=result["metadata"]["source_review"]
        stages=report["stages"]
        timed={s["stage"]:s for s in stages if "end_seconds" in s}
        purposes=[r["purpose"] for r in report["reviews"]]
        answered=[unlocked] if conditional else [unlocked,narrow] if mode=="narrowed_proof" else [unlocked,locked]
        if unlinked:
            # The audit linked no unit to a requirement: the missing links are asked, never taken as exclusions.
            links=next(s for s in stages if s["stage"]=="requirement_links")
            assert purposes.index("compact_audit")<purposes.index("compact_proof") and [s["stage"] for s in stages].index("compact_proof")<stages.index(links)
            if mode=="unlinked_no_time":
                assert links.get("stop")=="deadline" and "link" not in observations
            else:
                assert observations["link"]==[unlocked,locked] and purposes.index("compact_proof")<purposes.index("compact_link")
            if mode in ("requirements_truncated","requirements_retry_refused"):
                assert list(report["obligations"])==["O1"] and links["links"]=={"O1":list(links["candidates"])}
            if mode=="unlinked_gated":
                assert {n for _,n in provider.concurrent_holds}=={1}
        if truncating:
            # An unusable requirements reply is asked once more; each attempt is in the receipt.
            stops=[s.get("stop") for s in stages if s["stage"]=="question_requirements"]
            assert stops=={"requirements_truncated":["max_tokens","max_tokens"],"requirements_retry":["max_tokens","end_turn"],
                           "requirements_no_time":["max_tokens","not_asked_again_deadline"],"requirements_retry_refused":["max_tokens","DailyBudgetExceeded"]}[mode]
            assert len(asked)=={"requirements_no_time":1,"requirements_retry_refused":1}.get(mode,2)
            if mode=="requirements_retry":
                assert list(report["obligations"])==["O1","O2"]
            if mode=="requirements_no_time":
                assert all(s not in text for s in lines) and not report.get("support")
                assert_settled(provider)
                return {"mode":mode,"stages":stages}
        if mode in ("proof_deadline","audit_refused_proof_deadline","audit_invalid","proof_invalid","unlinked_no_time","unlinked_invalid"):
            assert all(s not in text for s in lines) and not report.get("support")
            assert timed["compact_audit"]["stop"]=="end_turn" and not any(s["stage"]=="compact_ground" for s in stages)
            if mode=="audit_refused_proof_deadline":
                # The audit's hold was refused and the advance proof passed its deadline while its request was
                # still running: after the audit asked again alone, the proof is not asked a second time.
                assert refused and [s.get("stop") for s in stages if s["stage"]=="compact_audit"]==["DailyBudgetExceeded","end_turn"]
                assert [s.get("stop") for s in stages if s["stage"]=="compact_proof"]==["internal_deadline"]
                assert [stage for stage,_ in provider.concurrent_holds]==["compact_proof","compact_audit"]
            if mode.endswith("proof_deadline"):
                # Time ran out after a completed write and audit: nothing unverified is published, in the audit's language.
                assert timed["compact_proof"]["stop"]=="internal_deadline" and text.startswith(UNVERIFIED["it"])
                assert {"stage":"compact_admission","stop":"SourceDeadline"} in stages
                until=time.monotonic()+15
                while budget_snapshot(OWNER)["reserved_usd"] and time.monotonic()<until:
                    time.sleep(0.1)
            else:
                # The proof asked in advance still ran to its end and settled.
                assert purposes.index("compact_audit")<purposes.index("compact_proof") and text.startswith(UNVERIFIED["en"])
        else:
            assert all(s+"\nShed note" in text for s in answered) and keys not in text
            assert (locked+"\nShed note" in text)==(locked in answered)
            assert (early+"\nroster.md" in text)==(mode in ("direct_complete","indirect","indirect_repair"))
        if mode=="narrowed_proof" and unused=="refused":
            # The ledger refused the hold of the proof asked in advance, before any reservation: a stop that
            # leaves nothing reserved, so the turn goes on with the proof asked with the narrowing.
            assert unproved and [s.get("stop") for s in stages if s["stage"]=="compact_proof"]==["DailyBudgetExceeded","end_turn"]
            assert len(observations["narrowings"])==1 and observations["narrowings"][0][0]["statement"]==narrow
            assert purposes.count("compact_proof")==1 and provider.concurrent_holds==[("compact_audit",1),("compact_proof",1)]
        elif mode=="narrowed_proof":
            assert observations["narrowings"][0]==[] and observations["narrowings"][1][0]["statement"]==narrow
            assert purposes.count("compact_proof")==2 and sum(s["stage"]=="compact_proof" for s in stages)==2
        if mode=="audit_refused":
            # The ledger refused the audit's hold while the advance proof ran: the audit is asked again alone
            # and, as it narrows nothing, the advance proof's reply is the one applied.
            assert refused and [s.get("stop") for s in stages if s["stage"]=="compact_audit"]==["DailyBudgetExceeded","end_turn"]
            assert purposes.count("compact_proof")==1 and purposes.index("compact_proof")<purposes.index("compact_audit")
        if mode in ("proof_refused","audit_refused_proof_refused"):
            # The ledger refused the advance proof's hold for the day, before any reservation: the one failure
            # after which the proof is asked again alone, whether or not the audit was asked again too.
            assert unproved and [s.get("stop") for s in stages if s["stage"]=="compact_proof"]==["DailyBudgetExceeded","end_turn"]
            assert [s.get("stop") for s in stages if s["stage"]=="compact_audit"]==(["end_turn"] if mode=="proof_refused" else ["DailyBudgetExceeded","end_turn"])
            assert bool(refused)==(mode!="proof_refused") and observations["narrowings"]==[[]]
            assert provider.concurrent_holds==[("compact_audit",1),("compact_proof",1)]
            assert purposes.count("compact_proof")==1 and purposes.index("compact_audit")<purposes.index("compact_proof")
        selection=next((s for s in stages if s["stage"]=="publication_selection"),{})
        if mode.startswith("direct_") and mode!="direct_inessential_condition":
            assert list(selection["supplements"])==["O1"] and len(selection["supplements"]["O1"])==1
        elif selection:
            assert "supplements" not in selection
        if repairing:
            skipped={"stage":"compact_repair","stop":"basic_answer_sufficient"} in stages
            assert skipped==(mode=="direct_no_repair") and ("repair" in observations)==(mode!="direct_no_repair")
        pairs=[n for _,n in provider.concurrent_holds]
        refused=[s["stage"] for s in stages if s.get("stop")=="DailyBudgetExceeded"]
        if mode in ("gated_budget","tight_budget","unlinked_gated"):
            # One hold at a time: the pair is not asked together, or the ledger refuses the second hold and it is asked again alone.
            assert set(pairs)=={1} and bool(refused)==(mode=="tight_budget") and set(refused)<={"compact_audit","compact_proof"}
        elif mode in ("audit_first","proof_first"):
            # Both transactions can commit before either provider callback reads the ledger.
            # Require the same two overlapping holds across both snapshots.
            assert sorted(stage for stage, _ in provider.concurrent_holds) == ["compact_audit", "compact_proof"]
            assert pairs in ([1, 2], [2, 2])
            assert len(set().union(*provider.paired_reservations.values())) == 2
        if mode in ("audit_first","proof_first","slow_proof"):
            audit,proof=timed["compact_audit"],timed["compact_proof"]
            assert [s["stage"] for s in stages if s["stage"] in ("compact_audit","compact_proof")]==["compact_audit","compact_proof"]
            assert purposes.index("compact_audit")<purposes.index("compact_proof") and audit["start_seconds"]<=proof["start_seconds"]<audit["end_seconds"]
            spans={r["purpose"]:r["duration_seconds"] for r in report["reviews"]}
            if mode=="proof_first":
                assert proof["end_seconds"]<audit["end_seconds"] and spans["compact_proof"]<spans["compact_audit"]
            if mode=="audit_first":
                assert audit["end_seconds"]<proof["end_seconds"] and spans["compact_audit"]<spans["compact_proof"]
            if mode=="slow_proof":
                # The stage latencies of the turn that ran out of time: one after the other they pass its 500 s cut-off.
                final=timed["compact_select"]["end_seconds"]
                assert 454<proof["end_seconds"]<458 and audit["end_seconds"]+proof["end_seconds"]-proof["start_seconds"]>500
                assert 493<final<500 and final<provider.current_review.final_seconds-45
        assert_settled(provider)
        return {"text":text,"mode":mode,"stages":stages,"concurrent_holds":provider.concurrent_holds}
    finally:
        contract.funded_calls=original
        ledger.reserve=reserve
        clear_session()


@pytest.mark.parametrize("mode,model",[("narrowed_proof",MODELS[1]),("audit_refused",MODELS[1]),("audit_refused_proof_refused",MODELS[1]),("proof_refused",MODELS[1]),
    ("audit_refused_proof_deadline",MODELS[1]),
    ("requirements_truncated",MODELS[1]),("requirements_retry",MODELS[1]),("requirements_no_time",MODELS[1]),("requirements_retry_refused",MODELS[1]),
    ("unlinked_gated",MODELS[1]),("unlinked_several",MODELS[1]),("unlinked_no_time",MODELS[1]),("unlinked_invalid",MODELS[1]),
    ("direct_inessential_condition",MODELS[1]),("direct_comparison",MODELS[1]),("cancelled_audit",MODELS[1]),
    ("direct_failed_condition",MODELS[1]),("audit_first",MODELS[1]),("audit_first",MODELS[-1]),("proof_first",MODELS[1]),("proof_first",MODELS[0]),
    ("slow_proof",MODELS[1]),("proof_deadline",MODELS[1]),("audit_invalid",MODELS[1]),("proof_invalid",MODELS[1]),("gated_budget",MODELS[1]),
    ("tight_budget",MODELS[1]),("direct_absent",MODELS[1]),("direct_complete",MODELS[1]),("indirect",MODELS[1]),("direct_no_repair",MODELS[1]),
    ("indirect_repair",MODELS[1])])
def test_proof_beside_audit_and_direct_evidence_first(journey,mode,model):
    exercise_paired_proof(journey,journey.ask,mode,model)


@pytest.mark.parametrize("model",[MODELS[1],MODELS[0],MODELS[-1]])
def test_failed_advance_proof_is_not_asked_again(journey,model):
    exercise_paired_proof(journey,lambda question:journey.ask(question,allow_error=True),"audit_refused_proof_failed",model)


@pytest.mark.parametrize("mode",["narrowed_proof_failed","narrowed_proof_failed_late","narrowed_proof_refused","rejected_unused_proof"])
@pytest.mark.parametrize("model",[MODELS[1],MODELS[0],MODELS[-1]])
def test_unused_advance_proof_failure(journey,mode,model):
    # A fail-safe of the proof that the narrowing audit leaves unused ends the turn as it does when the proof is
    # used, and so does a provider's rejection of it; the ledger's refusal of its hold is discarded.
    exercise_paired_proof(journey,lambda question:journey.ask(question,allow_error=True),mode,model)
