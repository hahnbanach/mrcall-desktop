"""Publication answers each requirement from the document of its own direct evidence.

A certified answer unit bound to that document is the basic answer; answer units bound only to other
documents are supplements that an absent, invalid or incomplete selection never publishes.
"""

import asyncio
import json
import time

import pytest

from zylch.assistant import compact_answer
from zylch.assistant.source_review import SourceReview

OWN = "The workshop trues wheels on Tuesdays."
OTHER = "Wheels are trued within two days for club members."
MIXED = "The workshop trues wheels on Tuesdays, within two days for club members."
CONDITION = "Tuesday service needs a booking made the day before."
SECOND = "Brake pads are fitted on Fridays."


def unit(text, *handles, use="answer", needs=("O1",), requires=(), independent=True):
    claim = {"text": text, "support": [{"id": h} for h in handles], "independent": independent and not requires}
    flags = {
        "requires_units": list(requires),
        "independent": independent,
        "answer_use": use,
        "needs": list(needs),
        "basic_needs": list(needs),
    }
    return claim, flags


def review_with(direct):
    review = SourceReview("When does the workshop true wheels and fit brake pads?", session=None)
    review.started = time.monotonic()
    review.reads = {
        "R1": {"tool": "read_email", "email_id": "service-note"},
        "R1b": {"tool": "read_email", "email_id": "service-note"},
        "R2": {"tool": "read_email", "email_id": "club-offer"},
        "R3": {"tool": "read_company_project", "project": "shop", "path": "hours.md", "revision": 4},
    }
    review.obligations = {
        oid: {"phrase": oid, "target": oid, "need": "practice", "families": [], "direct": [{"id": h, "start": 0, "end": 5}] if h else []}
        for oid, h in direct.items()
    }
    return review


def select(monkeypatch, review, candidates, reply):
    import zylch.llm.budget as budget

    monkeypatch.setattr(budget, "budget_snapshot", lambda owner: {"exceeded": False, "remaining_usd": None})
    needs = {oid: row["phrase"] for oid, row in review.obligations.items()}
    coverage = {oid: {"state": "covered", "gap": ""} for oid in needs}

    async def dispatch(stage, fields, policy, until):
        assert stage == "compact_select" and set(fields["certified"]) == set(candidates)
        return reply if isinstance(reply, str) else json.dumps({"decisions": [{"id": oid, **row} for oid, row in reply.items()]})

    async def bound(stage, fields):
        return 0

    checked, adjusted = asyncio.run(
        compact_answer.select_certified(review, review.question, needs, candidates, coverage, dispatch, bound, 500)
    )
    entry = next(s for s in review.stages if s["stage"] == "publication_selection")
    return {claim["text"]: links for claim, links in checked}, adjusted, entry


ABSENT = ""
INVALID = {"O1": {"use": ["U9"], "exclude": [], "complete": True}}
EMPTY = {"O1": {"use": [], "exclude": [], "complete": False}}
INCOMPLETE = {"O1": {"use": ["U1", "U2"], "exclude": [], "complete": False}}
SUPPLEMENT_ONLY_INCOMPLETE = {"O1": {"use": ["U2"], "exclude": [], "complete": False}}


@pytest.mark.parametrize("reply", [ABSENT, "not json", INVALID, EMPTY, INCOMPLETE, SUPPLEMENT_ONLY_INCOMPLETE])
def test_other_document_unit_is_not_published_without_a_complete_selection(monkeypatch, reply):
    review = review_with({"O1": "R1"})
    published, _, entry = select(monkeypatch, review, {"U1": unit(OWN, "R1"), "U2": unit(OTHER, "R2")}, reply)
    assert published == {OWN: ["O1"]}
    assert entry["supplements"] == {"O1": ["U2"]} and entry["selected"] == ["U1"]


@pytest.mark.parametrize("use", [["U1", "U2"], ["U2"]])
def test_complete_selection_adds_the_supplement_beside_the_direct_unit(monkeypatch, use):
    review = review_with({"O1": "R1"})
    reply = {"O1": {"use": use, "exclude": [], "complete": True}}
    published, adjusted, _ = select(monkeypatch, review, {"U1": unit(OWN, "R1"), "U2": unit(OTHER, "R2")}, reply)
    assert published == {OWN: ["O1"], OTHER: ["O1"]} and adjusted["O1"]["state"] == "covered"


def test_supplement_is_never_published_without_a_direct_unit(monkeypatch):
    review = review_with({"O1": "R1"})
    reply = {"O1": {"use": ["U2"], "exclude": ["U1"], "complete": True}}
    published, adjusted, _ = select(monkeypatch, review, {"U1": unit(OWN, "R1"), "U2": unit(OTHER, "R2")}, reply)
    assert published == {} and adjusted["O1"]["state"] == "partial"


@pytest.mark.parametrize("direct", [None, "R3"])
def test_requirement_without_a_direct_bound_unit_keeps_every_certified_unit(monkeypatch, direct):
    review = review_with({"O1": direct})
    published, _, entry = select(monkeypatch, review, {"U1": unit(OWN, "R1"), "U2": unit(OTHER, "R2")}, ABSENT)
    assert published == {OWN: ["O1"], OTHER: ["O1"]} and "supplements" not in entry


def test_condition_required_by_the_direct_unit_is_kept(monkeypatch):
    review = review_with({"O1": "R1"})
    candidates = {
        "U1": unit(OWN, "R1", requires=["U3"]),
        "U2": unit(OTHER, "R2"),
        "U3": unit(CONDITION, "R2", use="condition", independent=False),
    }
    published, _, _ = select(monkeypatch, review, candidates, ABSENT)
    assert published == {OWN: ["O1"], CONDITION: ["O1"]}


def test_independent_condition_from_another_document_is_not_held_back(monkeypatch):
    review = review_with({"O1": "R1"})
    candidates = {"U1": unit(OWN, "R1"), "U2": unit(OTHER, "R2"), "U3": unit(CONDITION, "R2", use="condition")}
    published, _, entry = select(monkeypatch, review, candidates, ABSENT)
    assert published == {OWN: ["O1"], CONDITION: ["O1"]} and entry["supplements"] == {"O1": ["U2"]}


def test_single_document_statement_outranks_a_mixed_one(monkeypatch):
    review = review_with({"O1": "R1"})
    candidates = {"U1": unit(MIXED, "R1", "R2"), "U2": unit(OWN, "R1b", "R1")}
    published, _, entry = select(monkeypatch, review, candidates, ABSENT)
    assert published == {OWN: ["O1"]} and entry["supplements"] == {"O1": ["U1"]}


def test_mixed_statement_answers_when_no_single_document_one_exists(monkeypatch):
    review = review_with({"O1": "R1"})
    candidates = {"U1": unit(MIXED, "R1", "R2"), "U2": unit(OTHER, "R2")}
    published, _, entry = select(monkeypatch, review, candidates, ABSENT)
    assert published == {MIXED: ["O1"]} and entry["supplements"] == {"O1": ["U2"]}


def test_each_requirement_is_ranked_by_its_own_direct_evidence(monkeypatch):
    review = review_with({"O1": "R1", "O2": "R3"})
    candidates = {
        "U1": unit(OWN, "R1"),
        "U2": unit(OTHER, "R2", needs=("O1", "O2")),
        "U3": unit(SECOND, "R3", needs=("O2",)),
    }
    published, _, entry = select(monkeypatch, review, candidates, ABSENT)
    assert published == {OWN: ["O1"], SECOND: ["O2"]} and entry["supplements"] == {"O1": ["U2"], "O2": ["U2"]}


def test_pages_of_one_message_are_one_document():
    review = review_with({"O1": "R1"})
    assert compact_answer.source_identity(review, "R1") == compact_answer.source_identity(review, "R1b")
    assert compact_answer.source_identity(review, "R1") != compact_answer.source_identity(review, "R2")
    assert compact_answer.source_identity(review, "R3") == ("shop", "hours.md", 4)
    assert compact_answer.source_identity(review, "R7") == "R7"


def test_comparison_is_a_direct_answer_only_when_it_cites_the_direct_document(monkeypatch):
    review = review_with({"O1": "R1"})
    compared = unit(MIXED, "R1", "R2")
    compared[1]["comparison"] = "verified"
    elsewhere = unit(SECOND, "R2", "R3")
    elsewhere[1]["derived"] = True
    candidates = {"U1": unit(OWN, "R1"), "U2": compared, "U3": elsewhere, "U4": unit(OTHER, "R2")}
    published, _, entry = select(monkeypatch, review, candidates, ABSENT)
    # A comparison over other documents alone is a supplement like any other unit bound only to them.
    assert published == {OWN: ["O1"], MIXED: ["O1"]} and entry["supplements"] == {"O1": ["U3", "U4"]}
    reply = {"O1": {"use": ["U1", "U3"], "exclude": [], "complete": True}}
    published, _, _ = select(monkeypatch, review_with({"O1": "R1"}), candidates, reply)
    assert published == {OWN: ["O1"], SECOND: ["O1"]}


def test_unit_whose_required_unit_is_missing_cannot_be_published():
    candidates = {"U1": unit(OWN, "R1", requires=["U3"]), "U2": unit(OTHER, "R2")}
    assert list(compact_answer.complete_units(candidates)) == ["U2"]
    candidates["U3"] = unit(CONDITION, "R2", use="condition", independent=False)
    assert list(compact_answer.complete_units(candidates)) == ["U1", "U2", "U3"]


def test_repair_check_sees_exactly_what_selection_keeps(monkeypatch):
    review = review_with({"O1": "R1"})
    needs = {"O1": "O1"}
    alone = {"U1": unit(OWN, "R1")}
    assert compact_answer.directly_answered(review, needs, alone)
    # The direct answer requires a condition that failed certification and is absent.
    absent = {"U1": unit(OWN, "R1", requires=["U3"], independent=False)}
    # The condition is certified but the grounder did not find it essential for this requirement.
    inessential = {**absent, "U3": unit(CONDITION, "R1", use="condition", independent=False, needs=())}
    # Only a unit bound to another document answers the requirement.
    elsewhere = {"U2": unit(OTHER, "R2")}
    for candidates in (absent, inessential, elsewhere, {}):
        assert not compact_answer.directly_answered(review, needs, candidates)
    for candidates in (absent, inessential):
        available, fallback, _ = compact_answer.basic_selection(review, needs, candidates)
        assert not compact_answer.kept_units("O1", fallback["O1"], available)
    published, _, _ = select(monkeypatch, review_with({"O1": "R1"}), inessential, ABSENT)
    assert published == {}
    essential = {**absent, "U3": unit(CONDITION, "R2", use="condition", independent=False)}
    assert compact_answer.directly_answered(review, needs, essential)


@pytest.mark.parametrize("exclude", [True, False])
@pytest.mark.parametrize("leaf_use", ["answer", "condition"])
def test_selection_rechecks_attachment_after_removing_an_unreachable_parent(monkeypatch, exclude, leaf_use):
    candidates = {
        "U1": unit(OWN, "R1", requires=["U2", "U3"], independent=False),
        "U2": unit(CONDITION, "R1", use="condition", independent=False),
        "U3": unit("Members collect the wheels at the desk.", "R1", requires=["U4"], independent=False),
        "U4": unit("It opens at noon.", "R1", use=leaf_use, independent=False),
    }
    reply = {"O1": {"use": ["U1", "U4"], "exclude": ["U2"] if exclude else [], "complete": True}}
    published, adjusted, entry = select(monkeypatch, review_with({"O1": None}), candidates, reply)
    assert entry["selected"] == ([] if exclude else list(candidates))
    assert set(published) == (set() if exclude else {claim["text"] for claim, _ in candidates.values()})
    assert adjusted["O1"]["state"] == ("partial" if exclude else "covered")


def test_dependent_conditions_cannot_support_one_another_without_an_answer(monkeypatch):
    candidates = {
        "U1": unit(OWN, "R1", requires=["U2"], independent=False),
        "U2": unit(CONDITION, "R1", use="condition", requires=["U3"], independent=False),
        "U3": unit("Bookings close at noon.", "R1", use="condition", independent=False),
    }
    reply = {"O1": {"use": ["U2", "U3"], "exclude": ["U1"], "complete": True}}
    published, adjusted, _ = select(monkeypatch, review_with({"O1": None}), candidates, reply)
    assert not published and adjusted["O1"]["state"] == "partial"


@pytest.mark.parametrize("reply", [
    ABSENT, INVALID, EMPTY, INCOMPLETE, SUPPLEMENT_ONLY_INCOMPLETE,
    {"O1": {"use": ["U1"], "exclude": [], "complete": True}},
    {"O1": {"use": ["U1"], "exclude": ["U2"], "complete": True}},
])
@pytest.mark.parametrize("indirect", [True, False])
def test_dependency_cannot_introduce_a_supplement_without_explicit_selection(monkeypatch, reply, indirect):
    candidates = {
        "U1": unit(OWN, "R1", requires=["U3" if indirect else "U2"], independent=False),
        "U2": unit(OTHER, "R2"),
    }
    if indirect:
        candidates["U3"] = unit(CONDITION, "R2", use="condition", requires=["U2"], independent=False)
    review = review_with({"O1": "R1"})
    assert not compact_answer.directly_answered(review, {"O1": "O1"}, candidates)
    published, adjusted, entry = select(monkeypatch, review, candidates, reply)
    assert not published and entry["selected"] == [] and adjusted["O1"]["state"] == "partial"
    complete = {"O1": {"use": ["U1", "U2"], "exclude": [], "complete": True}}
    published, adjusted, entry = select(monkeypatch, review_with({"O1": "R1"}), candidates, complete)
    assert entry["selected"] == list(candidates) and adjusted["O1"]["state"] == "covered"
