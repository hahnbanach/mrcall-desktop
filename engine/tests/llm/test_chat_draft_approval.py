import pytest

from .model_table_world import load_job

job = load_job()


@pytest.mark.parametrize(
    ("draft", "allow", "repeat", "passed"),
    [
        ("exact", True, False, True),
        ("substring", True, False, False),
        ("wrong-case", True, False, False),
        ("exact", False, False, False),
        ("exact", True, True, False),
    ],
)
def test_send_requires_the_exact_native_handle_and_one_readable_approval(
    draft, allow, repeat, passed
):
    import measurement_common as common
    import measurement_scoring as scoring
    from tests.measurement import conversation_capture as cc

    doc = common.load_document("CHAT")
    case = next(c for c in doc["cases"] if c["id"] == "chat-12")
    handle = case["label"]["first_call"]["any_of"][0]["args"]["draft_id"]["exact"]
    value = {"exact": handle, "substring": handle[:30], "wrong-case": handle.upper()}[draft]
    replies = [cc.tool_use_response("send_draft", {"draft_id": value}, "call_1")]
    if repeat:
        replies.append(cc.tool_use_response("send_draft", {"draft_id": value}, "call_2"))
    client = cc.CapturingClient(answer="Fatto.", script=replies)
    outcome = common.load_harness("CHAT").run_case(case, client, approve=allow)
    trace = outcome["approval_trace"]
    assert trace["sends"] == int(draft == "exact" and allow)
    if draft == "exact":
        card = trace["cards"][0]["card"]
        expected = case["input"]["mailbox_draft"]
        assert card["to"] == expected["to"] and card["subject"] == expected["subject"]
        assert card["body"].replace("\r\n", "\n") == expected["body"] + "\n"
    turn = {**outcome["turn"], "approval_trace": trace}
    assert scoring._conversation("CHAT", case, turn, doc)["label_match"] is passed
