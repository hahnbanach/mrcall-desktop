"""The proof instruction states the witness rules that local validation applies.

The instruction asked for every witness at "the issued passage it intersects" and for a fact witness at its
anchor. A fact witness whose phrase runs into the next passage then had two answers, and only the anchor is
valid: the dev69 paid turn voided all six units on such witnesses. The instruction now names one place for
each kind of witness, as `compact_sources.witness_span` checks it, and the proof grammar is unchanged.
"""

import hashlib
import json

from zylch.assistant import compact_answer
from zylch.assistant.compact_sources import witness_span

# The proof grammar of dev70, as `json.dumps(schema, separators=(",", ":"))`.
PROOF_SCHEMA = (757, "6ceac714eb3f8652d481febf13afe03519315846bd1a767de6ce95480371dfa7")
BODY = "The tool shed is unlocked at seven each morning."
ROWS = {
    "P1": {"field": "from_name", "role": "metadata", "text": "Rhea"},
    "P2": {"field": "body", "role": "line", "text": BODY[:26]},
    "P3": {"field": "body", "role": "line", "text": BODY[26:]},
}
LOCATIONS = {"P1": ("R1", 0, 4), "P2": ("R1", 0, 26), "P3": ("R1", 26, len(BODY))}
BODIES = {"R1": (BODY, {0: "R1"})}
STATEMENT = "Rhea writes that the tool shed is unlocked at seven each morning."


def witness(**fields):
    return {"anchor": "P2", "at": "P2", "quote": BODY, "role": "fact", "name": "", **fields}


def valid(proof, statement=STATEMENT):
    return witness_span(ROWS, LOCATIONS, BODIES, ["P2"], statement, proof) is not None


def test_the_instruction_names_one_place_for_each_kind_of_witness():
    proof = compact_answer.PROOF
    assert "at the issued passage it intersects" not in proof
    assert "role fact, name empty, anchor and at both that passage" in proof
    assert (
        "must include words of that passage itself and may continue across adjacent pieces" in proof
    )
    assert (
        "the displayed statement names" in proof
        and "Record no person the statement does not name" in proof
    )
    assert "at the issued passage of that same document which the quote overlaps" in proof


def test_witnesses_written_as_instructed_validate_and_the_other_reading_does_not():
    # A fact witness at its anchor whose phrase continues into the next passage.
    assert valid(witness())
    # The phrase placed at the passage it runs into, as the old wording also allowed: not valid.
    assert not valid(witness(at="P3"))
    # An attribution witness of the person the statement names, at the header of the same document.
    assert valid(witness(at="P1", quote="Rhea", role="speaker", name="Rhea"))
    # A person the statement does not name: not valid, and it voids the unit's whole proof.
    assert not valid(witness(at="P1", quote="Rhea", role="speaker", name="Rhea"), BODY)


def test_the_proof_grammar_is_unchanged():
    fields = {"units": [{"id": "U1"}], "requirements": {"O1": "request"}}
    wire = json.dumps(
        compact_answer.schema("compact_proof", fields)["schema"], separators=(",", ":")
    ).encode()
    assert (len(wire), hashlib.sha256(wire).hexdigest()) == PROOF_SCHEMA
