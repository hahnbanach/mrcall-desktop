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
