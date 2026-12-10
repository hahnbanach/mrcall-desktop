import asyncio
import base64

from zylch.auth import clear_session
from zylch.services import project_store as store
from zylch.services.operator_instructions import PROJECT
from zylch.services.request_policy import policy_scope
from zylch.tools.base import ToolStatus
from zylch.tools.project_tools import project_read_tools


def test_read_only_company_registry_and_pinned_pages(env, monkeypatch):
    asyncio.run(read_only_company_registry_and_pinned_pages(env, monkeypatch))


async def read_only_company_registry_and_pinned_pages(env, monkeypatch):
    from zylch.services.chat_service import ChatService
    from zylch.tools import factory

    monkeypatch.setattr(factory, "get_shared_engine", lambda config: object())
    owner = "alice@example.test"
    content = "original 🦔 " * 900

    def write(project, path, value, revision=0):
        return store.write(
            env.space, project, path, base64.b64encode(value.encode()).decode(), revision, owner
        )

    for n in range(25):
        write("other", f"{n}.txt", "needle " + "x" * 8192)
    write(PROJECT, "hidden.txt", "needle secret")
    current = write("opaque", "notes.txt", "needle " + content)
    assert project_read_tools(owner) == []
    with policy_scope("read_only"):
        service = ChatService()
        await service._initialize_agent(owner)
        agent = service.agent
        names = {s["name"] for s in agent._get_tool_schemas()}
        assert {
            "search_company_projects",
            "company_project_history",
            "read_company_project",
        } <= names
        search, history, read = (
            agent.tool_map[name]
            for name in (
                "search_company_projects",
                "company_project_history",
                "read_company_project",
            )
        )

        async def run(tool, **kw):
            return await agent._execute_off_loop(tool, kw)

        from unittest.mock import Mock

        with monkeypatch.context() as patch:
            lookup = Mock(side_effect=AssertionError("Invalid input reached company storage"))
            patch.setattr(store, "connection", lookup)
            for tool in (read, history):
                for invalid in (
                    {},
                    {"project": "opaque"},
                    {"path": "notes.txt"},
                    {"project": None, "path": None},
                    {"project": None, "path": "notes.txt"},
                    {"project": "opaque", "path": None},
                    {"project": PROJECT, "path": "hidden.txt"},
                ):
                    refused = await run(tool, **invalid)
                    assert refused.status is ToolStatus.ERROR and refused.data is None
            for tool, invalid in (
                (search, {"query": None}),
                (search, {"query": "", "offset": False}),
                (history, {"project": "opaque", "path": "notes.txt", "limit": 21}),
                (read, {"project": "opaque", "path": "notes.txt", "revision": None}),
                (read, {"project": "opaque", "path": "notes.txt", "encoding": None}),
                (read, {"project": "opaque", "path": "notes.txt", "offset": 1}),
                (read, {"project": "opaque", "path": "notes.txt", "sha256": "wrong"}),
            ):
                refused = await run(tool, **invalid)
                assert refused.status is ToolStatus.ERROR and refused.data is None
            lookup.assert_not_called()

        seen = []
        offset = 0
        while offset is not None:
            page = await run(search, query="needle", offset=offset)
            assert page.status is ToolStatus.SUCCESS
            seen.extend(page.data["items"])
            offset = page.data["next_offset"]
        assert len(seen) == 26 and not any(doc["project"] == PROJECT for doc in seen)
        doc = next(doc for doc in seen if doc["project"] == "opaque")
        assert doc["sha256"] == current["sha256"]
        args = {"project": "opaque", "path": "notes.txt"}
        first = (await run(read, **args)).data
        assert first["complete"] is False
        write("opaque", "notes.txt", "revised", 1)
        second = (await run(read, **first["next_read"])).data
        assert second["complete"] and first["text"] + second["text"] == "needle " + content
        assert (await run(read, **args)).data["text"] == "revised"
        assert (await run(read, **args, offset=1)).status is ToolStatus.ERROR
        assert (
            await run(read, **dict(first["next_read"], sha256="wrong"))
        ).status is ToolStatus.ERROR
        assert [d["revision"] for d in (await run(history, **args)).data["items"]] == [2, 1]
        assert (await run(read, project="opaque", path="absent")).status is ToolStatus.ERROR
        for tool in (read, history):
            assert (await run(tool, project=PROJECT, path="hidden.txt")).status is ToolStatus.ERROR
        env.select("bob")
        assert (await run(read, **first["next_read"])).status is ToolStatus.ERROR
        assert project_read_tools("bob@example.test")
        clear_session()
        assert project_read_tools("bob@example.test") == []


def test_company_replacement_refuses_prior_page(env, monkeypatch):
    asyncio.run(company_replacement_refuses_prior_page(env, monkeypatch))


async def company_replacement_refuses_prior_page(env, monkeypatch):
    from zylch.memory.company_key import mint_key
    from zylch.memory.store import open_memory_engine, prepare_store
    from zylch.storage import database

    owner = "alice@example.test"
    with policy_scope("read_only"):
        _, _, read = project_read_tools(owner)
        second_key = mint_key()
        second = open_memory_engine(second_key, create=True)
        prepare_store(second, second_key, created_by="fixture")
        database.set_memory_engine(second, None)
        assert (await read.execute(project="unrelated", path="notes")).status is ToolStatus.ERROR


def test_identity_change_at_reservation_prevents_disclosure(env, monkeypatch):
    from unittest.mock import Mock

    import pytest

    from tests.llm.test_mnemonic_admission import client
    from zylch.llm import budget
    from zylch.services.preparation import RetrievalDeferred

    def reserve(*args, **kwargs):
        clear_session()
        return "held"

    settle = Mock()
    monkeypatch.setattr(budget, "reserve", reserve)
    monkeypatch.setattr(budget, "settle", settle)
    llm = client()
    with policy_scope("read_only"):
        _, _, read = project_read_tools("alice@example.test")
        with pytest.raises(RetrievalDeferred):
            llm.create_message_sync(
                messages=[{"role": "user", "content": "company original"}],
                before_source_disclosure=read.check_disclosure,
            )
    llm._client.messages.create.assert_not_called()
    settle.assert_called_once_with("held", {"input_tokens": 0, "output_tokens": 0, "cost": 0})


def test_ranked_project_pages_keep_identity_exclusion_and_revision(env, monkeypatch):
    async def run():
        from zylch.assistant.source_review import SourceReview

        owner = "alice@example.test"
        for index in range(32):
            store.write(
                env.space,
                "archive",
                f"{index:02}.txt",
                base64.b64encode(b"Buoy charter records a historic berth.").decode(),
                0,
                owner,
            )
        for project in ("zulu-yard", PROJECT):
            for revision, text in enumerate(
                ("Buoy office note.", "Buoy inspection authority assigned berth Q11.")
            ):
                store.write(
                    env.space,
                    project,
                    "charter.txt",
                    base64.b64encode(text.encode()).decode(),
                    revision,
                    owner,
                )
        scored = []
        original_score = store._project_signals

        def observe(content, project, path, *args):
            scored.append((project, path))
            return original_score(content, project, path, *args)

        monkeypatch.setattr(store, "_project_signals", observe)
        with policy_scope("read_only"):
            search, history, read = project_read_tools(owner)
            review = SourceReview("Which berth was assigned by the buoy inspection authority?")

            async def find(offset=0):
                return await review.read_tools(
                    lambda: search.execute(query="buoy", limit=3, offset=offset)
                )

            first = (await find()).data
            assert len(scored) == len(set(scored)) == 33
            assert all(project != PROJECT for project, _ in scored)
            top = first["items"][0]
            assert (
                top["project"] == "zulu-yard" and top["revision"] == 2 and "Q11" in top["excerpt"]
            )
            seen = list(first["items"])
            offset = first["next_offset"]
            while offset is not None:
                page = (await find(offset)).data
                seen.extend(page["items"])
                offset = page["next_offset"]
            assert [(r["project"], r["path"]) for r in seen] == [
                ("zulu-yard", "charter.txt"),
                *(("archive", f"{i:02}.txt") for i in range(32)),
            ]
            assert (await find()).data == first
            assert (await search.execute(query="buoy", rank_for="extra")).status is ToolStatus.ERROR
            loc = {"project": top["project"], "path": top["path"]}
            revisions = (await history.execute(**loc)).data["items"]
            documents = [
                (await read.execute(**loc, revision=r["revision"], sha256=r["sha256"])).data
                for r in revisions
            ]
            assert [r["text"] for r in documents] == [
                "Buoy inspection authority assigned berth Q11.",
                "Buoy office note.",
            ]
            env.select("bob")
            assert (await find()).status is ToolStatus.ERROR

    asyncio.run(run())


def test_only_exact_authorized_project_exposes_its_current_entry(env):
    for project, path in (
        ("mesa", "dispatch.txt"),
        ("mesa", "status.md"),
        ("mesa-large", "status.md"),
        (PROJECT, "status.md"),
    ):
        store.write(env.space, project, path, base64.b64encode(b"mesa").decode(), 0, "alice")

    def hits(query, offset=0):
        return store.search_documents(query, 1, offset)["items"]

    (first,) = hits("MESA")
    assert (first["project"], first["path"], first["project_role"]) == (
        "mesa",
        "status.md",
        "entry_point",
    )
    (second,) = hits("mesa", 1)
    assert "project_role" not in second
    assert "project_role" not in hits("mes")[0]
    assert not any(row["project"] == PROJECT or "project_role" in row for row in hits(PROJECT))
    store.write(
        env.space, "mesa", "status.md", base64.b64encode(b"new status").decode(), 1, "alice"
    )
    (current,) = hits("mesa")
    assert current["revision"] == 2 and current["sha256"] != first["sha256"]
    assert store.read("mesa", "status.md", first["revision"])["sha256"] == first["sha256"]
    store.write(env.space, "other", "dispatch.txt", base64.b64encode(b"mesa").decode(), 0, "alice")
    assert "project_role" not in hits("other")[0]
