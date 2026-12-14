"""Local certification checks applied to a grounder verdict.

A grounder voice counts against a statement only when the statement names that person; a named
person still needs the proof's local witness with the same role. A proof contribution is matched to
the displayed statement without regard to letter case.
"""

import asyncio
import json
import time

import pytest

from zylch.assistant import compact_answer
from zylch.assistant.compact_sources import displays_person
from zylch.assistant.source_review import SourceReview

PLAIN = "The reading room opens at nine on weekdays."
NAMED = "According to Ilse Brandt, the reading room opens at nine on weekdays."
FIRST = "According to Ilse, the reading room opens at nine on weekdays."
FAMILY = "Brandt confirmed that the reading room opens at nine on weekdays."
LOWER = "according to ilse brandt the reading room opens at nine on weekdays."
ITALIAN = "Il prestito è di 30 giorni e la tessera vale dal lunedì per chi arriva con un van."
OPENING = "La tessera è gratuita. Di norma arriva in due giorni."
SUPPORT = "Our front desk answers every request within a day."
DATED = "Dal 2025 la tessera cambia."


def confirm(monkeypatch, statement, witnessed, voices, decision="supported"):
    """Run one proposition through the real local checks with a scripted grounder reply."""
    import zylch.llm.budget as budget

    monkeypatch.setattr(budget, "budget_snapshot", lambda owner: {"exceeded": False, "remaining_usd": None})
    review = SourceReview("q", session=None)
    review.started = time.monotonic()
    item = {
        "statement": statement,
        "parts": [{"text": statement, "passages": ["P1"]}],
        "cited": ["P1"],
        "needs": ["O1"],
        "calculations": [],
        "contributions": [{"need": "O1", "fact": statement}],
        "witnesses": [{"anchor": "P1", "at": "P1", "name": "", "role": "fact", "quote": statement}]
        + [{"anchor": "P1", "at": "P1", "name": name, "role": role, "quote": name} for role, name in witnessed],
    }
    reply = json.dumps(
        {
            "verdicts": [
                {
                    "id": "U1",
                    "decision": decision,
                    "essential": ["O1"],
                    "voices": [{"role": role, "name": name} for role, name in voices],
                }
            ]
        }
    )

    async def dispatch(stage, fields, policy, until):
        assert stage == "compact_ground"
        if policy == compact_answer.STATUS:
            assert fields == compact_answer.status_packet(fields)
            row = json.loads(reply)["verdicts"][0]
            return json.dumps({"verdicts": [{**row, "decision": "supported", "essential": []}]})
        assert policy == compact_answer.GROUND and fields["propositions"] == {"U1": item}
        return reply

    async def bound(stage, fields, policy):
        return 0

    packet = {"question": "q", "requirements": {"O1": "q"}, "documents": []}
    accepted = asyncio.run(compact_answer.confirm_propositions(review, packet, {"U1": item}, dispatch, 500, bound))
    (stored,) = review.grounding_decisions.values()
    assert accepted == ({"U1": stored["essential"]} if stored["decision"] == "supported" else {})
    return stored


SPEAKER = ("speaker", "Ilse Brandt")

ACCEPTED = {
    # The recorded failure: the statement names nobody and the grounder lists the senders of the cited mail.
    "undisplayed_senders": (PLAIN, [], [SPEAKER, ("speaker", "Odile"), ("recipient", "Koji Arai")]),
    "no_voices": (PLAIN, [], []),
    "witnessed_speaker": (NAMED, [SPEAKER], [SPEAKER]),
    "witnessed_speaker_and_undisplayed_sender": (NAMED, [SPEAKER], [SPEAKER, ("speaker", "Koji Arai")]),
    "witnessed_first_name": (FIRST, [("speaker", "Ilse")], [("speaker", "ILSE")]),
    # Particles and ordinary words that only coincide with a part of a sender's name.
    "lower_case_particles": (
        ITALIAN,
        [],
        [("speaker", "Luigi Di Prestito"), ("speaker", "Ada La Tessera"), ("speaker", "Rik van Dal"), ("speaker", "Giorni Dal Monte")],
    ),
    "opening_two_letter_particles": (OPENING, [], [("speaker", "Ada La Torre"), ("speaker", "Luigi Di Salvo")]),
    "lower_case_common_words": (SUPPORT, [], [("speaker", "Northwind Front Desk"), ("speaker", "Day Request")]),
    # Known residual: the statement names a person, the proof attests nobody and the grounder lists only
    # somebody else who is not displayed. Nothing local says that the displayed name is a person; closing it
    # needs the provider to enumerate the people of the statement, which is a provider-schema change.
    "named_person_missed_by_proof_and_grounder": (NAMED, [], [("speaker", "Koji Arai")]),
}

REJECTED = {
    "named_without_witness": (NAMED, [], [SPEAKER]),
    "first_name_without_witness": (FIRST, [], [SPEAKER]),
    "family_name_without_witness": (FAMILY, [], [SPEAKER]),
    "lower_case_name_without_witness": (LOWER, [], [SPEAKER]),
    "second_named_person_without_witness": (NAMED + " Koji agreed.", [SPEAKER], [SPEAKER, ("speaker", "Koji Arai")]),
    "witness_not_confirmed": (NAMED, [SPEAKER], []),
    "witness_confirmed_under_another_name": (FIRST, [("speaker", "Ilse")], [SPEAKER]),
    "role_mismatch": (NAMED, [("reported_party", "Ilse Brandt")], [SPEAKER]),
    "extra_role_for_a_witnessed_name": (NAMED, [SPEAKER], [SPEAKER, ("recipient", "Ilse Brandt")]),
    "blank_voice": (PLAIN, [], [("speaker", " ")]),
    "voice_without_letters": (PLAIN, [], [("speaker", "—")]),
    "duplicate_voice": (NAMED, [SPEAKER], [SPEAKER, ("speaker", "ilse brandt")]),
    "duplicate_undisplayed_voice": (PLAIN, [], [("speaker", "Koji Arai"), ("speaker", "Koji Arai")]),
    # The doubt resolves towards the witness: a capitalised word that equals a name word keeps deciding.
    "capitalised_opening_name_word": (DATED, [], [("speaker", "Marco Dal Monte")]),
}


@pytest.mark.parametrize("case", ACCEPTED)
def test_undisplayed_voice_keeps_supported_statement(monkeypatch, case):
    stored = confirm(monkeypatch, *ACCEPTED[case])
    assert stored["decision"] == "supported" and stored["essential"] == ["O1"]


@pytest.mark.parametrize("case", REJECTED)
def test_displayed_voice_requires_matching_witness(monkeypatch, case):
    stored = confirm(monkeypatch, *REJECTED[case])
    assert stored["decision"] == "insufficient" and stored["essential"] == []


def test_voice_check_never_upgrades_a_grounder_decision(monkeypatch):
    stored = confirm(monkeypatch, PLAIN, [], [SPEAKER], decision="uncertain")
    assert stored["decision"] == "uncertain"


@pytest.mark.parametrize(
    "statement,name,shown",
    [
        (NAMED, "Ilse Brandt", True),
        (FIRST, "Ilse Brandt", True),
        (FAMILY, "ILSE BRANDT", True),
        (LOWER, "Ilse Brandt", True),
        (FIRST, "Ilse-Marie Brandt", True),
        (PLAIN, "Ilse Brandt", False),
        (ITALIAN, "Luigi Di Prestito", False),
        (ITALIAN, "Rik van Dal", False),
        (OPENING, "Ada La Torre", False),
        (OPENING, "Luigi Di Salvo", False),
        (SUPPORT, "Northwind Front Desk", False),
        (DATED, "Marco Dal Monte", True),
        ("Brandtner renewed the loan.", "Ilse Brandt", False),
    ],
)
def test_displays_person(statement, name, shown):
    assert displays_person(statement, name) is shown


def grounded(statement, contributions, needs=("O1",)):
    row = {"text": statement, "parts": [{"text": statement, "passages": ["P1"]}], "passages": ["P1"]}
    flags = {"calculations": [], "contributions": contributions, "needs": list(needs), "witnesses": []}
    return compact_answer.grounding_item(row, flags, statement)["contributions"]


def test_contribution_matches_statement_in_any_letter_case():
    statement = "On public holidays, the reading room closes early (17:30) and è tutto."
    exact = {"need": "O1", "fact": "the reading room closes early (17:30)"}
    capital = {"need": "O1", "fact": "The reading room closes early (17:30)"}
    accented = {"fact": "È TUTTO", "need": "O1"}
    kept = grounded(statement, [exact, capital, accented])
    assert kept[0] is exact
    assert kept[1] == exact
    assert kept[2] == {"fact": "è tutto", "need": "O1"} and list(kept[2]) == ["fact", "need"]
    assert all(c["fact"] in statement for c in kept)


@pytest.mark.parametrize(
    "fact",
    [
        "the reading room early closes",
        "the reading  room closes early",
        "the reading room closes early.",
        "the reading roo. closes early",
        " ",
    ],
)
def test_contribution_still_needs_the_same_words_in_the_same_order(fact):
    assert grounded("On public holidays, the reading room closes early", [{"need": "O1", "fact": fact}]) == []


def test_contribution_for_an_unlinked_need_is_dropped():
    statement = "The reading room closes early."
    assert grounded(statement, [{"need": "O2", "fact": "the reading room"}]) == []
