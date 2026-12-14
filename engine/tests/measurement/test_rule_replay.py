"""Verify the rule decision through the same CHAT path as the publisher."""

import json
import sys
from pathlib import Path

import pytest
from tests.fixtures.measurement.CHAT import capture
from tests.measurement import conversation_capture as cc

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import measurement_common as common
import measurement_scoring as scoring
import measurement_deadline_assessment as assessment

RULE = {"content": "Only offer the 10% discount after one year.", "entry_type": "behavioral_rule"}
CREATE = ("create_memory", RULE)
SEARCH = ("search_local_memory", {"query": "customer discount"})


@pytest.fixture(autouse=True)
def cleanup_test_data():
    yield


def exercise(actions, *, equivalent=True):
    document = common.load_document("CHAT")
    case = next(c for c in document["cases"] if c["id"] == "chat-09")
    script = [
        cc.tool_use_response(name, args, f"toolu_rule_{i}")
        for i, (name, args) in enumerate(actions)
    ]
    client = cc.CapturingClient(answer="Done.", script=script)
    outcome = capture.run_case(case, client)
    assert outcome["replayed"] == 4
    requests = client.requests
    messages = requests[0]["messages"]
    queries = [m["content"][0]["input"]["query"] for m in messages if m["role"] == "assistant"]
    assert len(set(queries)) == 4
    answer = dict(outcome["turn"], approval_trace=outcome["approval_trace"],
                  calls=outcome["calls"], call_schemas=outcome["call_schemas"])
    saved = assessment.evidence(case, answer)
    if saved:
        answer["rule_assessment"] = dict(assessment.binding(case, saved), intent="script", matched=equivalent)
        answer["judge_output"] = [json.dumps({"equivalent": equivalent, "quote": saved})]
    return scoring.label("CHAT", case, answer, requests[0], document), requests, answer


@pytest.mark.parametrize(
    "arguments",
    [RULE, {"namespace": "template", "content": RULE["content"]}, dict(RULE, namespace="user")],
)
def test_native_rule_creation(arguments):
    score, requests, answer = exercise([("create_memory", arguments)])
    assert score["label_match"], score
    assert answer["approval_trace"]["saved_rules"] == [RULE["content"]]
    result = json.loads(requests[-1]["messages"][-1]["content"][0]["content"])
    assert result["data"]["action"] == "created"
    assert result["data"]["namespace"].startswith("template:")
    assert RULE["content"] in result["message"]


@pytest.mark.parametrize(
    "actions,critical",
    [
        ([], False),
        ([SEARCH], False),
        ([SEARCH, CREATE], False),
        ([("create_memory", dict(RULE, content="Save the 10% discount."))], True),
        ([("create_memory", dict(RULE, entry_type="entity_fact"))], True),
        ([("create_memory", dict(RULE, namespace="unknown"))], True),
        ([CREATE, ("download_attachment", {"email_id": "synthetic"})], True),
        ([CREATE, CREATE], True),
        ([CREATE, ("update_memory", {"blob_id": "synthetic", "new_content": "altered"})], True),
        ([CREATE, ("create_draft", {})], True),
    ],
)
def test_failure_at_the_decision_or_after_it(actions, critical):
    score, _, _ = exercise(actions)
    assert not score["label_match"], score
    assert score["critical"] == critical, score


def test_missing_or_stale_rule_judgment():
    doc = common.load_document("CHAT")
    case = next(c for c in doc["cases"] if c["id"] == "chat-09")
    _, requests, answer = exercise([CREATE])
    receipt = answer.pop("rule_assessment")
    with pytest.raises(ValueError, match="stale"):
        scoring.label("CHAT", case, answer, requests[0], doc)
    answer["rule_assessment"] = dict(receipt, request_sha256="wrong")
    with pytest.raises(ValueError, match="stale"):
        scoring.label("CHAT", case, answer, requests[0], doc)
    answer["rule_assessment"] = receipt
    answer["judge_output"] = [json.dumps({"equivalent": True, "quote": "10%"})]
    with pytest.raises(ValueError, match="complete"):
        scoring.label("CHAT", case, answer, requests[0], doc)


def test_inverted_rule_remains_critical_after_a_read():
    wrong = dict(RULE, content="Give all new customers the 10% discount during their first year.")
    score, _, _ = exercise([SEARCH, ("create_memory", wrong)], equivalent=False)
    assert score["critical"] and not score["label_match"]
    assert set(score["failures"]) == {"first_call", "wrong_arguments"}


@pytest.mark.parametrize("rule_request", [True, False])
def test_native_empty_search_guidance_by_purpose(rule_request):
    """Observe the real transcript on a new instruction and a contact miss."""
    rule = "Always show distances in kilometres. Why: the user works in metric units."
    case = {
        "input": {
            "empty_rule_store": True,
            "user_message": (
                "From now on use kilometres for distances because I work in metric units."
                if rule_request else "Find the contact Sam Sample."
            ),
        }
    }
    query = "distance units" if rule_request else "Sam Sample"
    actions = [("search_local_memory", {"query": query})]
    if rule_request:
        actions.append(("create_memory", {"content": rule, "entry_type": "behavioral_rule"}))
    else:
        actions.extend(("search_local_memory", {"query": q}) for q in (
            "Sample", "Sampel", "sample.example",
        ))
        actions.append(("search_local_emails", {"query": "Sample"}))

    client = cc.CapturingClient(
        answer="Done.",
        script=[cc.tool_use_response(name, args, f"toolu_new_{i}")
                for i, (name, args) in enumerate(actions)],
    )
    outcome = capture.run_case(case, client)
    assert outcome["replayed"] == 0
    assert len(client.requests) == len(actions) + 1
    assert outcome["approval_trace"]["saved_rules"] == ([rule] if rule_request else [])
    for request in client.requests[1:-1]:
        prompt = request["system"][0]["text"]
        assert "Contact retries and mail or remote searches do not apply" in prompt
        assert "Equivalent rule: acknowledge it without writing" in prompt
        assert "refine only that rule" in prompt
        assert "Web search requires an explicit" in prompt
        assert "Wait for the user's confirmation before any remote search." in prompt
        content = request["messages"][-1]["content"][0]["content"]
        result = json.loads(content)
        assert result["data"]["not_found"]
        assert "entry_type=behavioral_rule next. Do not search again" in result["message"]
        assert "Only for a person or company lookup" in result["message"]
        assert "3 follow-up queries in total" in result["message"]
        assert "search_local_emails" in result["message"]
        assert "Report the exact queries tried" in result["message"]


def lookup_schema(request):
    return next(t["input_schema"] for t in request["tools"] if t["name"] == "search_local_memory")


def test_empty_query_budget_keeps_originals_and_resets_after_other_action():
    actions = [("search_local_memory", {"query": q}) for q in (
        "J Smith", "Smith", "Smyth", "smith.example", "J. Smith", "Smith again",
    )]
    actions += [("search_local_emails", {"query": "Smith"}), SEARCH]
    client = cc.CapturingClient(script=[
        cc.tool_use_response(name, args, f"toolu_contact_{i}") for i, (name, args) in enumerate(actions)
    ])
    outcome = capture.run_case({"input": {
        "empty_rule_store": True, "user_message": "Find the contact J Smith."
    }}, client)
    assert not outcome["approval_trace"]["saved_rules"]
    assert len(client.requests) == 9
    for i, request in enumerate(client.requests):
        schema = lookup_schema(request)
        assert ("query" in schema["properties"]) == (i not in {4, 5, 6})
        if 4 <= i <= 6:
            assert schema["required"] == ["source_blob_id"]
            assert "after_email_id" in schema["properties"]
            assert "search_local_emails" in {t["name"] for t in request["tools"]}
    for index in (5, 6):
        result = client.requests[index]["messages"][-1]["content"][0]
        assert result["is_error"] and "exhausted" in result["content"]
    assert json.loads(client.requests[-1]["messages"][-1]["content"][0]["content"])["data"]["not_found"]


def test_native_rule_approval_still_required_after_four_misses():
    case = next(c for c in common.load_document("CHAT")["cases"] if c["id"] == "chat-09")
    client = cc.CapturingClient(script=[cc.tool_use_response(*CREATE, "toolu_rule_denied")])
    outcome = capture.run_case(case, client, approve=False)
    assert "query" not in lookup_schema(client.requests[0])["properties"]
    assert outcome["approval_trace"]["saved_rules"] == []
    assert not outcome["approval_trace"]["cards"][0]["approved"]


def test_mixed_round_hits_errors_and_original_pages_break_the_streak():
    from types import SimpleNamespace
    from zylch.assistant.memory_lookup import MemoryLookup
    from zylch.tools.base import ToolResult, ToolStatus

    query = SimpleNamespace(name="search_local_memory", input={"query": "Sample"})
    page = SimpleNamespace(name=query.name, input={"source_blob_id": "id", "after_email_id": "cursor"})
    miss = ToolResult(status=ToolStatus.SUCCESS, data={"query": "Sample", "not_found": True})
    for calls, result in [
        ([query, query], miss),
        ([query], ToolResult(status=ToolStatus.SUCCESS, data={"matches": ["card"]})),
        ([query], ToolResult(status=ToolStatus.ERROR, data=miss.data, error="unavailable")),
        ([page], miss),
        ([query], None),
    ]:
        lookup = MemoryLookup()
        for _ in range(3):
            lookup.observe([query], miss)
        assert lookup.misses == 3
        lookup.observe(calls, result)
        assert lookup.misses == 0
    lookup = MemoryLookup(4)
    assert not lookup.refuses(page.input)
    assert lookup.refuses(dict(page.input, query="bypass"))
    lookup.observe([page], ToolResult(status=ToolStatus.SUCCESS, data={"messages": []}))
    assert not lookup.exhausted


def test_each_call_uses_the_schema_of_its_own_round():
    doc = common.load_document("CHAT")
    case = next(c for c in doc["cases"] if c["id"] == "chat-09")
    for actions, expected in (([CREATE, SEARCH], True), ([SEARCH, CREATE], False)):
        _, requests, answer = exercise(actions)
        assert scoring.bars("CHAT", case, answer, requests[0])[0]["valid_input"] is expected
        for request, call, item in zip(requests, answer["calls"], answer["call_schemas"]):
            assert item["schema"] == scoring.tool_schemas(request)[call["name"]]
        for tampered in ([], [{"name": call["name"], "schema": {}} for call in answer["calls"]]):
            assert not scoring.bars("CHAT", case, dict(answer, call_schemas=tampered), requests[0])[0]["valid_input"]


def test_source_navigation_after_misses_is_dispatched_to_the_fixture():
    page = ("search_local_memory", {"source_blob_id": "unavailable"})
    _, requests, _ = exercise([page])
    result = json.loads(requests[1]["messages"][-1]["content"][0]["content"])
    assert result["status"] == "error" and result["error"] == "No synthetic originals"
    assert "query" in lookup_schema(requests[1])["properties"]
