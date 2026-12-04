import json
from unittest.mock import Mock

import pytest

from tests.memory import corpus_fidelity
from tests.memory.mnemonic_env import (
    BagOfWordsEmbedder,
    COMPANY_A,
    COMPANY_B,
    OWNER_A,
    OWNER_B,
    boot,
    text_response,
)
from tests.workers import ingestion_env as bench
from zylch.llm.budget import BudgetError
from zylch.llm.usage import current_call_site
from zylch.memory.mnemonic import source_fidelity
from zylch.memory.mnemonic.contracts import MAX_OBSERVATION_CHARS
from zylch.memory.response_validation import MemoryResponseError


@pytest.fixture
def profile(tmp_path, monkeypatch):
    yield from bench.booted(tmp_path, monkeypatch, BagOfWordsEmbedder())


@pytest.mark.parametrize("owner,key", [(OWNER_A, COMPANY_A), (OWNER_B, COMPANY_B)])
def test_worker_corrects_unsupported_source_claim_and_replays_free(
    profile, tmp_path, monkeypatch, owner, key
):
    boot(monkeypatch, tmp_path, owner, key)
    entries = dict((row["id"], row) for row, _ in corpus_fidelity.requests())
    good, bad = entries["supported_create"], entries["unknown_year"]
    mail = bench.seed_email(body=good["original"], sender="ari@east.example", owner=owner)
    worker = bench.make_worker([good["content"]], [], owner=owner)
    sent = []

    def respond(**kwargs):
        data = json.loads(kwargs["messages"][0]["content"])
        sent.append(current_call_site())
        if current_call_site() != source_fidelity.CALL_SITE:
            if len(sent) == 1:
                return text_response(bench.create_decision(bad["content"], "PERSON"))
            assert "prior contact" in kwargs["messages"][-1]["content"]
            return text_response(bench.create_decision(good["content"], "PERSON"))
        assert set(data) == {"original", "prior", "proposed_card", "lines"}
        assert data["prior"] is None
        if data["proposed_card"] == bad["content"]:
            return text_response('{"issue":"Neither the year nor prior contact is established."}')
        return text_response(
            json.dumps(
                {
                    "support": [
                        {"lines": [1], "from": "original", "quote": "I am Ari Finch."},
                        {"lines": [2], "from": "original", "quote": "ari@east.example"},
                        {
                            "lines": [3],
                            "from": "original",
                            "quote": "I plan to order 17 lilac folders on January 18. Nothing has been paid.",
                        },
                    ]
                }
            )
        )

    worker.decision_client._client.messages.create = Mock(side_effect=respond)
    assert bench.run(worker, "process_email", mail)
    assert list(bench.blobs().values()) == [good["content"]]
    parent = bench.parent_of(mail["id"])
    (child,) = bench.children_of(parent["event_id"]).values()
    assert child["state"] == "committed" and child["allowance"] == 0
    assert sent == ["memory.mnemonic", source_fidelity.CALL_SITE] * 2
    from zylch.llm.budget import budget_snapshot

    spending = budget_snapshot(owner)
    bench.resume(profile)
    assert bench.run(worker, "process_email", mail)
    assert list(bench.blobs().values()) == [good["content"]]
    assert len(sent) == 4 and budget_snapshot(owner)["spent_usd"] == spending["spent_usd"]


@pytest.mark.parametrize("failure", ["omitted", "trailing", "empty", "limit"])
def test_failed_audit_keeps_the_source_unprocessed_and_the_card_unwritten(profile, failure):
    row = next(r for r, _ in corpus_fidelity.requests() if r["id"] == "supported_create")
    tail = "Correction: cancel the order. The original plan no longer stands."
    mail = bench.seed_email(body=row["original"] + " context" * MAX_OBSERVATION_CHARS + tail)
    worker = bench.make_worker([row["content"]], [])

    def respond(**kwargs):
        if current_call_site() != source_fidelity.CALL_SITE:
            return text_response(bench.create_decision(row["content"], "PERSON"))
        evidence = json.loads(kwargs["messages"][0]["content"])
        assert tail in evidence["original"] and "characters omitted" not in evidence["original"]
        if failure == "limit":
            raise BudgetError("budget unavailable")
        if failure == "empty":
            return text_response('{"support":[]}')
        supporting = {
            "lines": [int(n) for n in evidence["lines"]],
            "from": "original",
            "quote": "An absent line from another email.",
        }
        if failure == "trailing":
            return text_response(json.dumps({"support": [supporting]}), "max_tokens")
        return text_response(json.dumps({"support": [supporting]}))

    worker.decision_client._client.messages.create = Mock(side_effect=respond)
    if failure == "limit":
        with pytest.raises(BudgetError):
            bench.run(worker, "process_email", mail)
    else:
        assert not bench.run(worker, "process_email", mail)
    assert not bench.blobs() and not bench.email_processed(mail["id"])
    parent = bench.parent_of(mail["id"])
    (child,) = bench.children_of(parent["event_id"]).values()
    assert parent["state"] == "pending" and child["state"] == "failed"


def test_an_audit_cannot_cite_missing_lines_another_card_or_an_unseen_passage():
    row, args = next((r, q) for r, q in corpus_fidelity.requests() if r["id"] == "supported_update")
    data = json.loads(args["messages"][0]["content"])
    assert data["prior"] == row["prior"]
    quotes = [
        {"lines": [int(line) for line in data["lines"]], "from": "prior", "quote": row["prior"]}
    ]
    for wrong in (
        {"lines": [1]},
        {"lines": [True]},
        {"from": "other"},
        {"quote": "the third card's unsupported fact"},
    ):
        with pytest.raises(MemoryResponseError):
            source_fidelity.verdict(
                text_response(json.dumps({"support": [{**quotes[0], **wrong}]})), data
            )


def test_an_original_suffix_overrules_the_visible_prefix_before_commit(profile):
    row = next(r for r, _ in corpus_fidelity.requests() if r["id"] == "supported_create")
    tail = "Correction: the folder order was cancelled and will not proceed."
    mail = bench.seed_email(body=row["original"] + " context" * 2900 + tail)
    worker = bench.make_worker([row["content"]], [])
    seen = []

    def respond(**kwargs):
        data = json.loads(kwargs["messages"][0]["content"])
        if current_call_site() == source_fidelity.CALL_SITE:
            assert data["original"].endswith(tail) and "characters omitted" not in data["original"]
            seen.append("whole original")
            return text_response('{"issue":"The final correction says the order was cancelled."}')
        assert tail not in data["observation"] and "characters omitted" in data["observation"]
        if len(kwargs["messages"]) > 1:
            assert "order was cancelled" in kwargs["messages"][-1]["content"]
            return text_response('{"action":"REVIEW","reason":"The original plan was cancelled."}')
        return text_response(bench.create_decision(row["content"], "PERSON"))

    worker.decision_client._client.messages.create = Mock(side_effect=respond)
    assert not bench.run(worker, "process_email", mail)
    assert (
        seen == ["whole original"] and not bench.blobs() and not bench.email_processed(mail["id"])
    )
    assert bench.parent_of(mail["id"])["state"] == "review"
