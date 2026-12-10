"""The wire grammars of the company-answer chain, pinned byte for byte.

Each stage after the discovery tool loop that sends a response grammar sends one of these schemas, as
`output_config.format` or K3's `response_format`. A provider accepts or refuses a grammar as a whole: direct
Sonnet 5.5 accepted the audit grammar of dev64, which dev70 sends unchanged, and refused two larger ones. A
changed grammar is a new provider test, so a change here must be deliberate. The digests are those of the
dev70 wheel, as `json.dumps(schema, separators=(",", ":"))`; every compact grammar is static, whatever the
number of units, requirements or candidates the request carries.
"""

import hashlib
import json

import pytest

from zylch.assistant import compact_answer
from zylch.llm.k3_source_audit import access_format, requirements_format

# stage: (bytes, sha256)
PINNED = {
    "source_access": (231, "8d53344cf41598723e3ab626a5a3fe6a4923d46685315a82f4985ac288695162"),
    "question_requirements": (
        601,
        "60921abb48b531a77e0101e26233a1a73b8ba011fb7ab123875b566eb4cb6b70",
    ),
    "compact_write": (413, "fbe13f83e548af6c3da8e7448a0f896c7eb34c823ecb11abe80510ea7bd9ea56"),
    "compact_audit": (5530, "9feeb7a03c836d8ccedd2a787f58b25528fc0326e7b6c812e9fd01f26659d496"),
    "compact_repair": (532, "89ab192bb6857fa8d86aacedc1b884c519ad8d35f53c1844cfca61f4f5db53cc"),
    "compact_proof": (757, "6ceac714eb3f8652d481febf13afe03519315846bd1a767de6ce95480371dfa7"),
    "compact_ground": (624, "533e18c9e4cd13175fe2f053e9fea9de0e10ddd1322b18563dcad6ba2ca41244"),
    "compact_select": (385, "f1f0f32ea6061893dee3fe2b10f523222112076a5e7b1386fa6146840015fc10"),
    "compact_link": (273, "a58a47c527cafe33a5a8204b5bf9fa4797e2dadbab40b07e3c93ddc0e8761fde"),
}
COMPACT = [stage for stage in PINNED if stage.startswith("compact_")]


def fields(n):
    """A request packet of `n` units, requirements, propositions and candidates."""
    ids = [f"U{i}" for i in range(1, n + 1)]
    return {
        "units": [{"id": uid} for uid in ids],
        "requirements": {f"O{i}": "request" for i in range(1, min(n, 8) + 1)},
        "propositions": {uid: {} for uid in ids[:6]},
        "certified": {uid: {} for uid in ids},
        "candidates": {uid: "" for uid in ids},
    }


def grammar(stage, packet=None):
    if stage == "source_access":
        return access_format()
    if stage == "question_requirements":
        return requirements_format()
    return compact_answer.schema(stage, packet or fields(1))


def wire(schema):
    return json.dumps(schema, separators=(",", ":")).encode()


@pytest.mark.parametrize("stage", PINNED)
def test_every_chain_grammar_is_the_pinned_one(stage):
    form = grammar(stage)
    # The format carries the schema and nothing else.
    assert set(form) == {"type", "schema"} and form["type"] == "json_schema"
    data = wire(form["schema"])
    assert (len(data), hashlib.sha256(data).hexdigest()) == PINNED[stage]


@pytest.mark.parametrize("stage", COMPACT)
@pytest.mark.parametrize("size", [1, 7, 13, 32])
def test_the_compact_grammars_do_not_depend_on_the_request(stage, size):
    assert wire(grammar(stage, fields(size))["schema"]) == wire(grammar(stage)["schema"])


def test_the_audit_grammar_is_the_one_direct_sonnet_accepted():
    data = wire(grammar("compact_audit")["schema"])
    assert len(data) == 5530 and hashlib.sha256(data).hexdigest().startswith("9feeb7a0")


# The answer path without opened originals runs the same chain model after the discovery tool loop, so its
# grammars reach Sonnet 5.5 as well. Three depend on the request: the assessment and the verified selection on
# the choices issued for its units, the narrowed coverage on its requirement IDs. They are pinned for one fixed
# request; `localized_generate` is sent to K3 alone, and pinned with the rest. The digests are those of the
# dev71 wheel.
NO_ORIGINALS = {
    "localized_generate": (321, "de57caae9461b4066ca2b262bd2f9930aec02b64c62c477d5dff26910b22d49d"),
    "localized_assess": (3687, "7610d67c6dbdbcfda778ca3c3dfe8caa99618d9cca1cbfa543c2a912c2c1eed7"),
    "localized_assess_prior": (
        3766,
        "615f38a95199bae5d7ca932ff8f82655c02e1db41c5dca9740df9d97a0b43157",
    ),
    "unit_entailment": (223, "c3df2ed620870f1dc3e1cbae139d86f82419361318ba10d51be659b71ec3e45c"),
    "narrowed_coverage": (430, "931989386a02d126873ca0740f22be2a930f1fc6ab61157668125a403d8b86f1"),
    "verified_selection": (
        1472,
        "87935cfcdca904a4ba070deeae2ddd45cbf92e1f92f890bf57fcf9c07b819ab9",
    ),
}


def assessment(prior=False):
    """Two requirements and three units: one bound to one sender's passage, one whose passages mix an
    established and an unestablished voice, and one from memory."""
    from zylch.assistant.assessment_choices import issue

    packet = {
        "needs": {"O1": "practice", "O2": "scoped"},
        "sources": {"R1": {"tool": "read_email"}, "R2": {"tool": "search_local_memory"}},
        "passages": {
            "P1": {"source": "R1", "voice": "sender", "speaker": "Rhea"},
            "P2": {"source": "R1", "voice": "sender", "speaker": "Rhea"},
            "P3": {"source": "R1", "voice": "unestablished"},
            "P4": {"source": "R2", "voice": "unestablished"},
        },
        "units": {"U1": {"spans": ["P1"]}, "U2": {"spans": ["P2", "P3"]}, "U3": {"spans": ["P4"]}},
    }
    packet["options"] = issue(packet)
    if prior:
        packet["prior"] = ["U1"]
    return packet


def no_originals_grammar(stage):
    from zylch.assistant import unit_entailment, unit_recovery
    from zylch.llm.k3_source_audit import localized_format

    if stage == "localized_generate":
        return localized_format(stage)
    if stage.startswith("localized_assess"):
        return localized_format("localized_assess", assessment(stage.endswith("_prior")))
    if stage == "unit_entailment":
        return unit_entailment.output_format()
    if stage == "narrowed_coverage":
        return unit_entailment.coverage_format({"O1": "first", "O2": "second"})
    return unit_recovery.output_format(assessment())


@pytest.mark.parametrize("stage", NO_ORIGINALS)
def test_every_no_originals_grammar_is_the_pinned_one(stage):
    form = no_originals_grammar(stage)
    assert set(form) == {"type", "schema"} and form["type"] == "json_schema"
    data = wire(form["schema"])
    assert (len(data), hashlib.sha256(data).hexdigest()) == NO_ORIGINALS[stage]
