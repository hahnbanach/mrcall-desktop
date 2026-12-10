"""The requirements reply states the question's language, which the turn's notices follow.

Before this, only the audit's reply set the turn's language: a turn whose audit returned no usable decision
abstained in English whatever the question's language. The unformatted requirements request asks for it; K3's
formatted request keeps its instruction and grammar unchanged.
"""

from types import SimpleNamespace

import pytest

from zylch.assistant import answer_coverage
from zylch.assistant.source_review import UNVERIFIED
from zylch.llm.k3_reasoning import MODEL as K3


def review(question="Quando viene aperto il capanno?"):
    return SimpleNamespace(question=question, language="en", obligations={}, discovery_hints={},
                           planned_ranges={}, reads={})


def test_the_unformatted_requirements_request_asks_for_the_question_language():
    assert answer_coverage.plan(K3) == answer_coverage.PLAN
    for model in ("claude-sonnet-5-5", "anthropic/claude-sonnet-5.5", "claude-haiku-4-5"):
        assert answer_coverage.plan(model) == answer_coverage.PLAN + answer_coverage.LANGUAGE
    assert '"language"' in answer_coverage.LANGUAGE


@pytest.mark.parametrize("stated,language", [("it", "it"), (" IT ", "it"), ("de", "de"), ("pt", "en"),
                                             (None, "en"), (7, "en")])
def test_the_requirements_reply_sets_the_turn_language_it_has_a_notice_for(stated, language):
    turn = review()
    reply = {"requirements": [{"phrase": "Quando viene aperto il capanno", "target": "t", "families": []}]}
    if stated is not None:
        reply["language"] = stated
    answer_coverage.initialize(turn, reply)
    assert turn.language == language and language in UNVERIFIED
    assert list(turn.obligations) == ["O1"]
