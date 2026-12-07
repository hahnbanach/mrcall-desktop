import asyncio
import base64
import json
import time
from datetime import datetime
from types import SimpleNamespace

import pytest

from tests.rpc.test_company_memory_candidate import (
    MODELS,
    OWNER,
    assert_settled,
    calls,
    review_json,
    snapshot,
)
from zylch.auth import clear_session, set_session
from zylch.rpc import firebase_auth
from zylch.services import project_store
from zylch.storage import database
from zylch.storage.models import Blob, Email, EmailBlob
from zylch.storage.storage import Storage
from zylch.tools import ToolFactory
from zylch.tools.contact_tools import SearchLocalMemoryTool
from zylch.tools.local_email_search_tool import SearchLocalEmailsTool
from zylch.tools.read_email_tool import ReadEmailTool


pytest_plugins = ["tests.rpc.test_company_memory_candidate"]


@pytest.fixture
def coverage_case(journey, monkeypatch):
    async def run(scenario, ask, baseline=False):
        owner = OWNER + "@example.test"
        expiry = int(time.time()) + 600
        token = "local-control"

        def verify(value):
            assert value == token
            return {"sub": OWNER, "email": owner, "exp": expiry}

        monkeypatch.setattr(firebase_auth, "verify_firebase_id_token", verify)
        set_session(uid=OWNER, email=owner, id_token=token, expires_at_ms=expiry * 1000)
        monkeypatch.setenv("MEMORY_KEY", "")
        model = journey.configure(MODELS[-1])
        question = "Which berth did the buoy inspection team assign?"
        statement = "The inspection team assigned berth Q11."
        project = scenario in {"sufficient", "already_supported"}
        revision = scenario == "revision"
        pending = scenario in {"pending", "direct_pending"}
        project_text = "Safety vests are stored in the forepeak."
        if project:
            project_text = statement
        elif revision or pending:
            project_text = "Buoy inspection. " + "x" * 8300 + statement
        with project_store.connection() as (_, space):
            pass
        project_store.create(
            space, "quay", {"notice.txt": base64.b64encode(project_text.encode()).decode()}, owner
        )
        hit = SimpleNamespace(
            blob_id="log",
            namespace="user:company",
            content="Inspectors visited.",
            hybrid_score=1,
            fts_score=1,
            semantic_score=1,
        )
        with database.get_session() as session:
            session.add(
                Blob(id=hit.blob_id, namespace=hit.namespace, owner_id=owner, content=hit.content)
            )
            session.flush()
            session.add(
                Email(
                    id="original",
                    gmail_id="original",
                    thread_id="log",
                    owner_id="peer@example.test" if scenario == "restricted" else owner,
                    date=datetime(2026, 5, 1),
                    subject="Buoy inspection",
                    body_plain="Inspection paint was ordered." if pending else statement,
                )
            )
            session.add(EmailBlob(blob_id=hit.blob_id, email_id="original", owner_id=owner))

        async def tools(*args, **kwargs):
            return [
                SearchLocalMemoryTool(SimpleNamespace(search=lambda **kw: [hit]), owner_id=owner),
                SearchLocalEmailsTool(Storage(), owner_id=owner),
                ReadEmailTool(Storage(), owner_id=owner),
            ], None

        monkeypatch.setattr(ToolFactory, "create_all_tools", tools)
        before = snapshot()

        options = []

        def dispatch(body):
            if "tools" in body:
                if scenario == "pending" and len(model.requests) == 1:
                    return calls(["search_company_projects"], "notice.txt")
                if project or pending:
                    if len(model.requests) == (2 if scenario == "pending" else 1):
                        return [
                            {
                                "type": "tool_use",
                                "name": "read_company_project",
                                "id": "notice",
                                "input": {"project": "quay", "path": "notice.txt"},
                            }
                        ]
                    if scenario == "sufficient":
                        return statement
                tool = "search_local_emails" if revision else "search_company_projects"
                return calls([tool], "mooring", str(len(model.requests)))
            payload = json.loads(body["messages"][0]["content"])
            if "alternative_families" in payload and not project:
                queries = (
                    {"projects": "buoy"} if revision else {"memory": "buoy", "mail": "subject:buoy"}
                )
                return json.dumps({"kind": "retrieve", "queries": queries})
            if "candidates" in payload:
                if pending:
                    options.extend(payload["candidates"])
                    return '{"open":["C1"]}'
                return '{"open":["invented-handle"]}'
            for key, row in payload["reads"].items():
                if row.get("complete") and statement in row.get("text", ""):
                    return review_json([(statement, key, statement)])
            return review_json(gaps=["Which berth"])

        model.replies = [dispatch] * 16
        try:
            result = await ask(question)
            receipt = result["metadata"]["source_review"]
            tools_read = [r["tool"] for r in receipt["reads"]]
            if baseline:
                assert tools_read == ["search_company_projects"] * 10
                assert statement not in result["response"]
            elif project:
                if scenario == "already_supported":
                    assert tools_read == [
                        "read_company_project",
                        *(["search_company_projects"] * 2),
                    ]
                    assert receipt["coverage"]["stop"] == "supported_before_search"
                else:
                    assert tools_read == ["read_company_project"]
                assert result["response"] == statement, result
            elif pending:
                pages = [r for r in receipt["reads"] if r["tool"] == "read_company_project"]
                assert [p["offset"] for p in pages] == [0, 8192]
                assert pages[1]["requested_revision"] == pages[0]["revision"] == 1
                assert options[0]["id"] == "C1"
                assert (
                    options[0]["params"]["sha256"]
                    == project_store.read("quay", "notice.txt", 1)["sha256"]
                )
                assert options[0]["params"]["offset"] == 8192
                assert any(c["tool"] == "read_email" and c["id"] != "C1" for c in options)
                assert not any(r["tool"] == "read_email" for r in receipt["reads"])
                assert receipt["coverage"]["opened"] == ["C1"]
                assert receipt["coverage"]["selected"] == ["memory", "mail"]
                assert receipt["support"][0]["citations"][0]["id"] == pages[1]["id"]
                assert result["response"] == statement
            elif revision:
                coverage = receipt["coverage"]
                assert coverage["family"] == "mail" and coverage["selected"] == ["projects"]
                pages = [r for r in receipt["reads"] if r["tool"] == "read_company_project"]
                assert [p["offset"] for p in pages] == [0, 8192]
                assert all(p["complete"] and p["requested_revision"] == 1 for p in pages)
                assert result["response"] == statement
                assert len(coverage["rounds"]) <= 10
            else:
                coverage = receipt["coverage"]
                assert set(coverage["selected"]) == {"memory", "mail"}
                assert len(coverage["rounds"]) <= 10
                assert tools_read.count("search_company_projects") == 2
                assert [r[0]["outcome"] for r in coverage["rounds"][:2]] == ["empty", "empty"]
                assert "search_local_memory" in tools_read and "search_local_emails" in tools_read
                if scenario == "restricted":
                    assert "read_email" not in tools_read and statement not in result["response"]
                    assert "Which berth" in result["response"]
                else:
                    assert tools_read[-1] == "read_email" and result["response"] == statement
                    assert receipt["reads"][-1]["source_linked"]
                    assert receipt["support"][0]["citations"][0]["id"] == receipt["reads"][-1]["id"]
            assert snapshot() == before
            assert_settled(model)
            return {
                "scenario": scenario,
                "provider_calls": len(model.requests),
                "review": receipt,
                "response": result["response"],
                "protected_store_unchanged": True,
                "external_spend": 0,
            }
        finally:
            clear_session()

    return run


@pytest.mark.parametrize(
    "scenario",
    [
        "linked",
        "restricted",
        "sufficient",
        "revision",
        "already_supported",
        "pending",
        "direct_pending",
    ],
)
def test_scoped_retrieval_after_repeated_discovery(coverage_case, journey, scenario):
    asyncio.run(coverage_case(scenario, journey.ask))


def test_followup_memory_page_keeps_its_original_link_scope():
    from zylch.assistant.source_coverage import SourceCoverage

    coverage = SourceCoverage()
    coverage.track(
        "search_local_memory",
        {"messages": [{"email_id": "harbour-note"}], "next_after_email_id": None},
        "R2",
        {"source_blob_id": "mooring", "after_email_id": "first-note"},
    )
    assert coverage.candidates[0]["params"] == {
        "source_blob_id": "mooring",
        "email_id": "harbour-note",
    }
