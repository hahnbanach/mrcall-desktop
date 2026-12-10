import hashlib
import json

import pytest

from zylch.assistant.core import ZylchAIAgent
from zylch.assistant.source_review import SourceReview
from zylch.llm.response import ToolUseBlock
from zylch.tools.base import ToolResult, ToolStatus


def reviewed(body, *, field="body_plain", headers=None, status="success"):
    review = SourceReview("Which berth?")
    block = ToolUseBlock(id="read", name="read_email", input={"email_id": "alpha"})
    reply = ToolResult(ToolStatus(status), {"id": "alpha", field: body, "headers": headers or {}})
    wire = ZylchAIAgent._format_tool_result(None, reply)
    review.observe([block], [{"tool_use_id": "read", "content": wire}])
    return review


@pytest.mark.parametrize("line_break", ["\r\n", "\n"])
def test_wrapped_receipt_identifies_original_unicode_span(line_break):
    body = f"Ñ. Cuve{line_break}réservée 12."
    review = reviewed(body)
    span = review._citation({"id": "R1", "quote": "Cuve réservée 12", "start": 9000})
    assert (
        span["start"] == 3 and body[span["start"] : span["end"]] == f"Cuve{line_break}réservée 12"
    )
    assert span["span_sha256"] == hashlib.sha256(body[3:-1].encode()).hexdigest()
    assert span["source_sha256"] == hashlib.sha256(body.encode()).hexdigest()
    assert span["email_id"] == "alpha" and span["field"] == "body_plain"
    assert span["supplied_quote_sha256"] != span["quote_sha256"]


@pytest.mark.parametrize(
    ("body", "quote"),
    [
        ("Alpha\r\n\r\nBravo", "Alpha Bravo"),
        ("Alpha\n \nBravo", "Alpha Bravo"),
        ("Alpha\r\n Bravo", "Alpha Bravo"),
        ("Alpha\r\n> Bravo", "Alpha > Bravo"),
        ("> Alpha\r\nBravo", "Alpha Bravo"),
        ("Alpha\r\nFrom: Pat", "Alpha From: Pat"),
        ("Alpha\r\nReply To: Pat", "Alpha Reply To: Pat"),
        ("Alpha\r\n2. Bravo", "Alpha 2. Bravo"),
        ("Alpha\r\n* Bravo", "Alpha * Bravo"),
        ("Subject: Alpha\r\nBravo", "Alpha Bravo"),
        ("Alpha\n--mime-boundary\nBravo", "Alpha --mime-boundary Bravo"),
        ("Alpha\nOn Monday Pat wrote:\nBravo", "Alpha On Monday Pat wrote: Bravo"),
        ("Alpha\nBravo Alpha\r\nBravo", "Alpha Bravo"),
        ("no\r\nberth 12", "berth 13"),
        ("no\r\nberth 12", "No berth 12"),
        ("no\r\nberth 12", "no, berth 12"),
        ("no\r\nberth 12", "yes berth 12"),
        ("café\r\nberth", "cafe\u0301 berth"),
        ("Alpha\tBravo", "Alpha Bravo"),
    ],
)
def test_changes_and_source_boundaries_are_rejected(body, quote):
    assert reviewed(body)._citation({"id": "R1", "quote": quote}) is None


@pytest.mark.parametrize(
    "line",
    [
        "— Original Message —",
        "***",
        "X.Reviewer: B",
        "α.Reviewer: B",
        "X!#$%&'*+-.^_`|~: Owner",
        "──────",
        "… archived reply …",
        "※ notice ※",
    ],
)
def test_decorated_separator_or_header_never_links_passages(line):
    body = f"Alpha\r\n{line}\r\nBravo"
    assert reviewed(body)._citation({"id": "R1", "quote": body.replace("\r\n", " ")}) is None


def test_only_complete_plain_body_supports_wrapped_quotes():
    cite = {"id": "R1", "quote": "Alpha Bravo"}
    assert reviewed("Alpha\r\nBravo", field="body_html")._citation(cite) is None
    assert reviewed("Alpha\r\nBravo", status="error")._citation(cite) is None
    assert reviewed("Alpha", headers={"subject": "Bravo"})._citation(cite) is None
    assert reviewed("Other", headers={"subject": "Alpha\nBravo"})._citation(cite) is None
    assert reviewed("Alpha\nBravo")._citation({**cite, "id": "R2"}) is None
    exact = reviewed("Alpha Bravo; Alpha\nBravo")._citation(cite)
    assert exact["match"] == "exact" and exact["start"] == 0


@pytest.mark.parametrize("change", ["unchanged", "changed", "revoked"])
def test_previously_supported_wrapped_body_requires_unchanged_authorized_bytes(change):
    import asyncio
    from types import SimpleNamespace

    from zylch.services.preparation import RetrievalDeferred

    review = reviewed("Alpha\r\nBravo")
    verdict = {
        "kind": "company",
        "claims": [
            {
                "text": "The notice says Alpha Bravo.",
                "support": [{"id": "R1", "quote": "Alpha Bravo"}],
            }
        ],
        "language": "en",
        "gaps": [],
        "follow_up": "",
    }
    from zylch.assistant.claim_scope import identity
    review.approved_claims.add(identity(verdict["claims"][0]))
    assert review.evaluate(json.dumps(verdict), "", True)[0] == verdict["claims"][0]["text"]
    assert review.support[0]["citations"][0]["match"] == "line_wrap"

    async def reread(tool, params):
        assert tool == "read_email" and params == {"email_id": "alpha"}
        if change == "unchanged":
            return ToolResult(
                ToolStatus.SUCCESS, {"id": "alpha", "body_plain": "Alpha\r\nBravo", "headers": {}}
            )
        if change == "changed":
            return ToolResult(
                ToolStatus.SUCCESS, {"id": "alpha", "body_plain": "Bravo was withdrawn."}
            )
        return ToolResult(ToolStatus.ERROR, None, error="No longer accessible")

    agent = SimpleNamespace(
        _call_tool=reread,
        _format_tool_result=lambda result: ZylchAIAgent._format_tool_result(None, result),
    )
    if change == "unchanged":
        asyncio.run(ZylchAIAgent._recheck_partial_sources(agent, review))
    else:
        with pytest.raises(RetrievalDeferred):
            asyncio.run(ZylchAIAgent._recheck_partial_sources(agent, review))
