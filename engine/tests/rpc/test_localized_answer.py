import asyncio
import json
import time

import httpx
import pytest

from tests.rpc.test_company_memory_candidate import MODELS, assert_settled, calls, journey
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

    original = FixtureTool.execute

    def exhaust():
        from pathlib import Path
        import os

        settings = Path(os.environ["ZYLCH_PROFILE_DIR"]) / ".env"
        settings.write_text(
            settings.read_text().replace("LLM_DAILY_BUDGET_USD=20", "LLM_DAILY_BUDGET_USD=0")
        )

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

    def route(body):
        if body.get("tools"):
            return (
                calls(["read_document"])
                if len(provider.scripted_requests) == 1
                else "Read the notice."
            )
        packet = json.loads(body["messages"][-1]["content"])
        if "alternative_families" in packet:
            return json.dumps({"kind": "retrieve", "queries": {"mail": "Assignment"}})
        return json.dumps({"open": [packet["candidates"][0]["id"]]})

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
                    settings.write_text(
                        settings.read_text().replace(
                            "LLM_DAILY_BUDGET_USD=20", "LLM_DAILY_BUDGET_USD=0"
                        )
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

    provider.localized = localized
    r = asyncio.run(ask(question))
    review = r["metadata"]["source_review"]
    assert seen == (1 if variant.startswith("budget_") else 2)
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
    assert_settled(provider)
    return {"scenario": variant, "assessments": seen, "settled": True}


@pytest.mark.parametrize("variant", ["retained", "withdrawn", "revoked"])
def test_previous_checked_unit_is_revalidated(journey, monkeypatch, variant):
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
