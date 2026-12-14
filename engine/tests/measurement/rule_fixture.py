"""Native rule tools with an empty synthetic index and a recording store."""

from zylch.services import prefs_store
from zylch.tools.base import ToolResult, ToolStatus
from zylch.tools.contact_tools import SearchLocalMemoryTool
from zylch.tools.create_memory_tool import CreateMemoryTool


class EmptyIndex:
    def search(self, *, owner_id, query, limit):
        return []


def install(mp, tools, owner, trace):
    search = SearchLocalMemoryTool(search_engine=EmptyIndex(), owner_id=owner)
    create = CreateMemoryTool(owner_id=owner)
    trace["saved_rules"] = []

    async def lookup(**kwargs):
        if kwargs.get("source_blob_id"):
            return ToolResult(status=ToolStatus.ERROR, data=None, error="No synthetic originals")
        return await search.execute(**kwargs)

    def save(owner_id, content, *, writer):
        if owner_id != owner or writer != "create_memory":
            raise ValueError("Unexpected rule writer")
        trace["saved_rules"].append(content)
        return {"action": "created", "blob_id": "b0d4e6f8-1a2b-4c3d-8e9f-0a1b2c3d4e5f"}

    def refuse_entity(*args, **kwargs):
        return ToolResult(status=ToolStatus.ERROR, data=None, error="No synthetic contact store")

    mp.setattr(prefs_store, "store_rule", save)
    mp.setattr(create, "_submit_event", refuse_entity)
    by_name = {t.name: t for t in tools}
    mp.setattr(by_name["search_local_memory"], "execute", lookup)
    mp.setattr(by_name["create_memory"], "execute", create.execute)
