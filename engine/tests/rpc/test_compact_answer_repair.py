import asyncio
import time

import pytest

from tests.rpc.test_company_memory_candidate import MODELS, OWNER, assert_settled, calls, journey
from zylch.assistant import compact_answer as compact
from zylch.auth import clear_session, set_session


ACCESS = "Members may borrow the telescope."
CONDITION = "A training session is required before borrowing the telescope."
DURATION = "The telescope loan lasts three days."
RETURN = "Return the telescope at the north desk."
FALSE = "The telescope can be returned anywhere."
TOPICS = ["Who may borrow the telescope and for how long", "where must it be returned"]
QUESTION = ", and ".join(TOPICS) + "?"


def invoke(journey, provider, ask, prefix=""):
    set_session(uid=OWNER, email=OWNER + "@example.test", id_token="local-control",
                expires_at_ms=int(time.time() * 1000) + 600000)
    try:
        provider.replies = [calls(["read_document"]), "I read the loan rules."]
        journey.documents["read_document"] = {
            "path": "loans.md", "text": prefix + "\n\n".join((ACCESS, CONDITION, DURATION, RETURN))
        }
        provider.assess_originals = lambda packet: {"requirements": [
            {"phrase": q, "target": q, "families": [], "need": "scoped", "direct": {"id": "", "quote": ""}}
            for q in TOPICS
        ]}
        result = asyncio.run(ask(QUESTION))
        assert_settled(provider)
        return result["response"], result["metadata"]["source_review"]
    finally:
        clear_session()


def audit(packet):
    checks = {}
    for unit in packet["units"]:
        checks[unit["id"]] = {
            **dict.fromkeys(compact.LOCAL, True), "independent": True, "derived": False,
            "comparison": "not_applicable", "calculations": [], "answer_use": "answer",
            "needs": ["O2" if unit["text"] in (RETURN, FALSE) else "O1"],
        }
    return {
        "language": "en", "overall": dict.fromkeys(compact.GLOBAL, True), "units": checks,
        "coverage": {oid: {"state": "covered", "gap": ""} for oid in packet["requirements"]},
    }


def passages(packet):
    return {entry["text"].strip(): key for key, entry in packet["documents"][0]["passages"].items()}


def exercise_contributions(journey, ask, mode, model):
    provider = journey.configure(model, chain="published")
    seen = []

    def respond(stage, packet):
        refs = passages(packet)
        if stage == "compact_write":
            return {"statements": [compact.written_proposition(s, [refs[s]])
                                   for s in (ACCESS, CONDITION, DURATION, RETURN)]}
        if stage == "compact_repair":
            return ""
        result = audit(packet)
        units = result["units"]
        units["U1"].update(independent=False, requires_units=["U2"])
        units["U2"].update(answer_use="condition", independent=False, needs=["O2"], contributions=[])
        units["U3"]["contributions"] = [] if mode == "omitted" else [{"need": "O1", "fact": "three-day loan"}]
        units["U4"]["contributions"] = []
        if mode == "loose_quote":
            units["U2"]["witnesses"] = [{"anchor": refs[CONDITION], "at": refs[CONDITION],
                                         "role": "fact", "name": "", "quote": "Training is mandatory."}]
        return result

    def link(packet, wire):
        seen.append("link")
        assert packet["candidates"] == ({"U2": CONDITION} if mode != "loose_quote" else {}) | {
            "U3": DURATION, "U4": RETURN
        }
        selected = [uid for uid in packet["candidates"] if uid != "U4"]
        return {"links": [{"id": "O1", "use": selected},
                          {"id": "O2", "use": ["U999" if mode == "unissued" else "U4"]}]}

    def ground(packet, wire):
        seen.append("ground")
        verdicts = {}
        for uid, item in packet["propositions"].items():
            if mode == "unissued" and uid == "U4":
                assert not item["contributions"] and uid not in packet["basic_answer"]
            else:
                assert item["contributions"] == [{"need": "O2" if uid == "U4" else "O1",
                                                  "fact": item["statement"]}]
            verdicts[uid] = {"decision": "contradicted" if mode == "contradiction" and uid == "U2" else "supported",
                             "essential": ["O2" if uid == "U4" else "O1"], "voices": []}
        return verdicts

    def select(packet, wire):
        seen.append("select")
        use = [uid for uid in ("U1", "U3") if uid in packet["certified"]]
        return {"O1": {"use": use, "complete": len(use) == 2, "exclude": ["U2"] if mode == "exclude" else []},
                "O2": {"use": ["U4"], "complete": True}}

    provider.compact = respond
    provider.link_requirements = link
    provider.ground = ground
    provider.choose_certified = select
    text, report = invoke(journey, provider, ask)
    assert seen == ["link", "ground", "select"]
    assert DURATION in text and (RETURN in text) == (mode != "unissued")
    for sentence in (ACCESS, CONDITION):
        assert (sentence in text) == (mode in ("complete", "unissued", "omitted"))
    validation = next(row for row in report["stages"] if row["stage"] == "compact_validation")
    assert ("invalid_contribution" in validation["losses"]["U3"]) == (mode != "omitted")
    if mode == "loose_quote":
        assert "invalid_fact_span" in validation["losses"]["U2"]
    if mode == "unissued":
        admission = next(row for row in report["stages"] if row["stage"] == "grounding_admission")
        assert admission["losses"]["U4"] == "invalid_essential_links"
    return report


@pytest.mark.parametrize("model", [MODELS[1], MODELS[-1]])
@pytest.mark.parametrize("mode", ["complete", "omitted", "unissued", "loose_quote", "contradiction", "exclude"])
def test_missing_contributions_require_explicit_links_and_fresh_grounding(journey, mode, model):
    exercise_contributions(journey, journey.ask, mode, model)


def exercise_repair(journey, ask, mode, model):
    provider = journey.configure(model, chain="published")
    rounds = []

    def respond(stage, packet):
        refs = passages(packet)
        if stage == "compact_write":
            return {"statements": [compact.written_proposition(s, [refs[RETURN if s == FALSE else s]])
                                   for s in (FALSE, ACCESS, CONDITION, DURATION)]}
        if stage == "compact_repair":
            keep = [{"unit": unit["id"], "passages": unit["passages"]} for unit in packet["units"][1:]
                    if mode not in ("omit_condition", "drop_rejected_condition") or unit["text"] != CONDITION]
            return {"keep": keep, "changes": [{"for": "U1", "text": FALSE if mode == "revive" else RETURN,
                                               "passages": [refs[RETURN]]}]}
        result = audit(packet)
        units = result["units"]
        if packet["units"][0]["text"] == FALSE:
            units["U2"].update(independent=False, requires_units=["U3"])
            units["U3"].update(answer_use="condition", independent=False)
            if mode == "drop_rejected_condition":
                units["U3"]["supported"] = False
        else:
            units["U2"].update(answer_use="condition", independent=False)
            for uid in ("U1", "U2", "U3"):
                units[uid].update(witnesses=[], contributions=[])
            if mode == "audit_veto":
                units["U2"]["supported"] = False
        return result

    def ground(packet, wire):
        rounds.append([item["statement"] for item in packet["propositions"].values()])
        rejected = [FALSE] + ([CONDITION] if mode == "ground_veto" and len(rounds) > 1 else [])
        return {uid: "contradicted" if item["statement"] in rejected else "supported"
                for uid, item in packet["propositions"].items()}

    provider.compact = respond
    provider.ground = ground
    if mode == "invalid_proof":
        provider.prove = lambda packet, result: result if packet["units"][0]["text"] == FALSE else {"proofs": "invalid"}
    text, report = invoke(journey, provider, ask)
    assert DURATION in text and FALSE not in text
    assert (RETURN in text) == (mode not in ("omit_condition", "revive", "invalid_proof", "drop_rejected_condition"))
    assert (ACCESS in text) == (CONDITION in text) == (mode not in ("ground_veto", "audit_veto", "drop_rejected_condition"))
    validation = [row for row in report["stages"] if row["stage"] == "compact_validation"]
    if mode in ("omit_condition", "drop_rejected_condition"):
        assert len(validation) == 1
        stop = "lost_dependency" if mode == "drop_rejected_condition" else "lost_required_unit"
        assert {"stage": "repair_validation", "stop": stop} in report["stages"]
    else:
        assert len(validation) == 2 and FALSE not in rounds[-1]
        assert validation[-1]["retained"] == (["U1", "U3"] if mode == "audit_veto" else ["U1", "U2", "U3"])
    return report


@pytest.mark.parametrize("mode", ["complete", "omit_condition", "audit_veto", "ground_veto", "revive",
                                  "invalid_proof", "drop_rejected_condition"])
def test_repair_preserves_bound_evidence_and_respects_contrary_judgments(journey, mode):
    exercise_repair(journey, journey.ask, mode, MODELS[-1])


def exercise_unresolved_repair(journey, ask, route, outcome, model):
    provider = journey.configure(model, chain="published")
    compared = outcome == "downgrade"
    statement = "The telescope loan is shorter than a week." if compared else ACCESS
    source = DURATION if compared else ACCESS
    observed = []

    def respond(stage, packet):
        refs = passages(packet)
        if stage == "compact_write":
            return {"statements": [compact.written_proposition(statement, [refs[source]]),
                                   compact.written_proposition(CONDITION, [refs[CONDITION]])]}
        if stage == "compact_repair":
            observed.append("repair")
            assert packet["rejections"]["units"]["U1"] == ["unresolved_requirement"]
            keep = []
            changes = []
            if route == "keep":
                keep.append({"unit": "U1", "passages": [refs[source]]})
                if outcome in ("retain", "replace"):
                    changes.append({"for": "O2", "text": RETURN, "passages": [refs[RETURN]]})
            else:
                wording = statement + " There are no exceptions." if route == "narrow" else statement
                changes.append({"for": "O1", "text": wording, "passages": [refs[source]]})
            if outcome in ("retain", "replace"):
                keep.append({"unit": "U2", "passages": [refs[CONDITION]]})
            return {"keep": keep, "changes": changes}
        result = audit(packet)
        if "repair" not in observed:
            result["units"]["U1"].update(needs=[], independent=compared, requires_units=[] if compared else ["U2"],
                                         comparison="verified" if compared else "not_applicable")
            result["units"]["U2"].update(answer_use="condition", independent=False)
        elif route == "narrow":
            result["narrowings"] = [{"unit": packet["units"][-1]["id"], "statement": statement,
                                     "passages": [refs[source]]}]
        elif outcome == "replace":
            result["narrowings"] = [{"unit": "U2", "statement": "A training session is available.",
                                     "passages": [refs[CONDITION]]}]
        return result

    def link(packet, wire):
        assert packet["candidates"] == {"U1": statement}
        observed.append("link")
        return {"links": "invalid"}

    def ground(packet, wire):
        items = packet["propositions"]
        if "repair" not in observed:
            assert list(items) == ["U2"] and items["U2"]["statement"] == CONDITION
            observed.append("first_ground")
        return dict.fromkeys(items, "supported")

    def choose(packet, wire):
        use = [uid for uid, item in packet["certified"].items() if item["text"] == statement]
        if outcome == "retain":
            assert len(use) == 1
            condition, = packet["certified"][use[0]]["requires"]
            assert packet["certified"][condition]["text"] == CONDITION
        return {"O1": {"use": use, "complete": bool(use)}, "O2": {"use": [], "complete": False}}

    provider.compact = respond
    provider.link_requirements = link
    provider.ground = ground
    provider.choose_certified = choose
    text, report = invoke(journey, provider, ask)
    assert observed == ["link", "first_ground", "repair"]
    assert (statement in text) == (outcome == "retain")
    assert (CONDITION in text) == (outcome == "retain")
    if outcome == "downgrade":
        assert any("lost_comparison_check" in causes for stage in report["stages"]
                   if stage["stage"] == "compact_validation" for causes in stage["losses"].values())
    return report


@pytest.mark.parametrize("route", ["keep", "change", "narrow"])
@pytest.mark.parametrize("outcome", ["drop", "retain", "downgrade"])
def test_unresolved_repair_preserves_first_audit_restrictions(journey, route, outcome):
    exercise_unresolved_repair(journey, journey.ask, route, outcome, MODELS[-1])


def test_repaired_condition_cannot_be_narrowed_away(journey):
    exercise_unresolved_repair(journey, journey.ask, "keep", "replace", MODELS[1])


def exercise_evidence_identity(journey, ask, mode, model):
    provider = journey.configure(model, chain="published")
    heading = "## Weekdays"
    displayed = heading + "\n" + ACCESS
    duplicate = mode.startswith("duplicate")
    required = mode in ("dropped", "retained", "duplicate_condition", "contradicted_with_condition")
    observed = []

    def respond(stage, packet):
        refs = passages(packet)
        if stage == "compact_write":
            if mode == "second_pass":
                return {"statements": [compact.written_proposition(FALSE, [refs[RETURN]])]}
            first = displayed if mode == "reverse" else ACCESS
            rows = [compact.written_proposition(first, [refs[ACCESS]])]
            if duplicate:
                duplicate_text = displayed if mode == "duplicate_heading" else ACCESS
                rows.append(compact.written_proposition(duplicate_text, [refs[ACCESS]]))
            if required:
                rows.append(compact.written_proposition(CONDITION, [refs[CONDITION]]))
            if mode == "orphan":
                rows.append(compact.written_proposition(FALSE, [refs[RETURN]]))
            return {"statements": rows}
        if stage == "compact_repair":
            observed.append("repair")
            if mode == "second_pass":
                return {"keep": [], "changes": [
                    {"for": target, "text": ACCESS, "passages": [refs[ACCESS]]} for target in ("U1", "O1")
                ]}
            if duplicate:
                return ""
            if mode == "orphan":
                return {"keep": [{"unit": "U1", "passages": [refs[ACCESS]]}],
                        "changes": [{"for": "U2", "text": RETURN, "passages": [refs[RETURN]]}]}
            keep = [{"unit": "U2", "passages": [refs[CONDITION]]}] if mode == "retained" else []
            replacement = ACCESS if mode == "reverse" else displayed
            return {"keep": keep, "changes": [{"for": "O1", "text": replacement, "passages": [refs[ACCESS]]}]}
        result = audit(packet)
        flags = result["units"]
        if "repair" not in observed:
            if required:
                dep = "U3" if duplicate else "U2"
                flags["U1"].update(independent=False, requires_units=[dep])
                flags[dep].update(answer_use="condition", independent=False)
            if mode in ("dropped", "retained"):
                flags["U1"]["needs"] = []
            if mode == "unissued":
                flags["U1"]["requires_units"] = ["U999"]
            if mode == "orphan":
                flags["U1"]["independent"] = False
            if mode == "duplicate_audit":
                flags["U1"]["supported"] = False
        return result

    def ground(packet, wire):
        items = packet["propositions"]
        observed.append("ground")
        assert all(item["statement"] != ACCESS for item in items.values())
        verdicts = dict.fromkeys(items, "supported")
        if mode == "second_pass":
            verdicts["U1"] = "contradicted"
        elif "repair" not in observed:
            if mode == "orphan":
                verdicts["U2"] = "contradicted"
            elif mode in ("contradicted", "contradicted_with_condition", "reverse",
                          "duplicate", "duplicate_heading", "duplicate_last"):
                verdicts["U2" if mode == "duplicate_last" else "U1"] = "contradicted"
        return verdicts

    def choose(packet, wire):
        observed.append("select")
        matching = [uid for uid, item in packet["certified"].items() if item["text"] == displayed]
        answers = matching[:1] if mode == "duplicate_last" else matching[-1:]
        return {"O1": {"use": answers, "complete": bool(answers)},
                "O2": {"use": [], "complete": False}}

    provider.compact = respond
    provider.link_requirements = lambda packet, wire: {"links": "invalid"}
    provider.ground = ground
    provider.choose_certified = choose
    text, report = invoke(journey, provider, ask, heading + "\n\n")
    expected = mode in ("retained", "duplicate_condition")
    assert (ACCESS in text) == (CONDITION in text) == expected
    assert (RETURN in text) == (mode == "orphan")
    if mode == "unissued":
        assert not observed and not report.get("support")
    elif mode == "second_pass":
        assert observed == ["ground", "repair", "ground"]
    elif expected:
        assert "select" in observed
    else:
        assert "repair" in observed
    return report


@pytest.mark.parametrize("mode", ["contradicted", "contradicted_with_condition", "reverse", "dropped", "retained",
                                  "duplicate", "duplicate_heading", "duplicate_last", "duplicate_audit",
                                  "duplicate_condition", "orphan", "unissued", "second_pass"])
def test_negative_decisions_and_conditions_follow_raw_and_displayed_evidence(journey, mode):
    exercise_evidence_identity(journey, journey.ask, mode, MODELS[-1])


def exercise_nested_condition(journey, ask, exclude, model):
    provider = journey.configure(model, chain="published")
    qualification = "This applies only during school terms."

    def respond(stage, packet):
        if stage == "compact_write":
            refs = passages(packet)
            return {"statements": [compact.written_proposition(s, [refs[s]])
                                   for s in (ACCESS, CONDITION, DURATION, qualification, RETURN)]}
        if stage == "compact_repair":
            return ""
        result = audit(packet)
        units = result["units"]
        units["U1"].update(independent=False, requires_units=["U2", "U3"])
        units["U2"].update(independent=False, answer_use="condition")
        units["U3"].update(independent=False, requires_units=["U4"])
        units["U4"].update(independent=False, answer_use="condition")
        return result

    provider.compact = respond
    provider.ground = lambda fields, wire: {uid: "supported" for uid in fields["propositions"]}
    provider.choose_certified = lambda fields, wire: {
        "O1": {"use": ["U1", "U4"], "exclude": ["U2"] if exclude else [], "complete": True},
        "O2": {"use": ["U5"], "complete": True},
    }
    text, report = invoke(journey, provider, ask, qualification + "\n\n")
    stage = next(row for row in report["stages"] if row["stage"] == "publication_selection")
    assert stage["assessed"] == ["O1", "O2"]
    assert RETURN in text
    assert stage["selected"] == (["U5"] if exclude else ["U1", "U2", "U3", "U4", "U5"])
    for sentence in (ACCESS, CONDITION, DURATION, qualification):
        assert (sentence in text) == (not exclude)
    return report


@pytest.mark.parametrize("exclude", [True, False])
def test_nested_condition_stays_only_with_the_answer_that_requires_it(journey, exclude):
    exercise_nested_condition(journey, journey.ask, exclude, MODELS[-1])


def exercise_supplement(journey, ask, mode, model):
    provider = journey.configure(model, chain="published")
    question = TOPICS[0] + "?"
    provider.replies = [calls(["read_email", "read_document"]), "I checked the notes."]
    journey.documents["read_email"] = {"id": "club-note", "headers": {"from_name": "Kit", "subject": "Access"},
                                       "body_plain": ACCESS}
    journey.documents["read_document"] = {"path": "duration.md", "text": DURATION}

    def requirements(fields):
        mail = next((h for h, row in fields["originals"].items() if row["tool"] == "read_email"), "")
        return {"requirements": [{"phrase": question, "target": question, "families": [], "need": "practice",
                                   "direct": {"id": mail, "quote": ACCESS if mail else ""}}]}

    def respond(stage, packet):
        if stage == "compact_write":
            refs = {r["text"].strip(): k for d in packet["documents"] for k, r in d["passages"].items()}
            return {"statements": [compact.written_proposition(s, [refs[s]]) for s in (ACCESS, DURATION)]}
        if stage == "compact_repair":
            return ""
        result = audit(packet)
        result["units"]["U1"].update(independent=False, requires_units=["U2"])
        result["units"]["U2"].update(contributions=[])
        return result

    provider.compact = respond
    provider.assess_originals = requirements
    provider.link_requirements = lambda packet, wire: {"links": [{"id": "O1", "use": ["U2"]}]}
    provider.ground = lambda fields, wire: {uid: "supported" for uid in fields["propositions"]}
    provider.choose_certified = lambda fields, wire: "" if mode == "absent" else {
        "O1": {"use": ["U1"] if mode == "unnamed" else ["U1", "U2"], "complete": mode != "partial"}}
    set_session(uid=OWNER, email=OWNER + "@example.test", id_token="local-control",
                expires_at_ms=int(time.time() * 1000) + 600000)
    try:
        result = asyncio.run(ask(question))
        assert_settled(provider)
        report = result["metadata"]["source_review"]
        entry = next(s for s in report["stages"] if s["stage"] == "publication_selection")
        assert entry["supplements"] == {"O1": ["U2"]}
        assert entry["selected"] == (["U1", "U2"] if mode == "complete" else [])
        assert all((s in result["response"]) == (mode == "complete") for s in (ACCESS, DURATION))
        return report
    finally:
        clear_session()


@pytest.mark.parametrize("mode", ["absent", "partial", "unnamed", "complete"])
def test_requirement_link_does_not_authorize_an_unselected_supplement(journey, mode):
    exercise_supplement(journey, journey.ask, mode, MODELS[-1])
