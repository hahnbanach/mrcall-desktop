import re
from typing import ClassVar

from zylch.services import project_store as store
from zylch.services.operator_instructions import PROJECT as RESERVED_PROJECT
from zylch.services.project_pages import document_page, validate_continuation
from zylch.services.request_policy import is_read_only
from zylch.services.task_assignment_identity import actor
from zylch.services.task_assignment_types import AssignmentError

from .base import Tool, ToolResult, ToolStatus

TEXT = {"type": "string"}
NUMBER = {"type": "integer", "minimum": 0}
LOCATION = {"project": TEXT, "path": TEXT}
PAGING = {"limit": {"type": "integer", "minimum": 1, "maximum": 20}, "offset": NUMBER}


class ProjectReadTool(Tool):
    def __init__(self, owner, profile, space):
        super().__init__(self.tool_name, self.purpose)
        self.owner = owner
        self.profile = profile
        self.space = space

    def get_schema(self):
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": {
                "type": "object",
                "properties": self.fields,
                "required": self.required,
                "additionalProperties": False,
            },
        }

    def check(self):
        from zylch.cli.utils import get_owner_id

        if not is_read_only() or self.owner != get_owner_id() or actor() != self.profile:
            store.invalid("Company source binding changed")
        with store.connection(self.space):
            pass

    def check_disclosure(self):
        from zylch.services.preparation import RetrievalDeferred

        try:
            self.check()
        except Exception as error:
            raise RetrievalDeferred("Company source permission could not be established") from error

    def validate(self, params):
        if set(params) - self.fields.keys() or not all(k in params for k in self.required):
            store.invalid()
        if "project" in params:
            store.validate_project(params["project"])
            if params["project"] == RESERVED_PROJECT:
                store.invalid("Reserved project")
        if "path" in params:
            store.validate_path(params["path"])
        if "query" in params and (
            not isinstance(params["query"], str) or len(params["query"]) > 256
        ):
            store.invalid("Invalid project search phrase")
        if "limit" in params and store.integer(params["limit"], 1) > 20:
            store.invalid("Request up to 20 items per page")
        if "offset" in params:
            store.integer(params["offset"])
        if "revision" in params:
            store.integer(params["revision"], 1)
        if "sha256" in params and (
            not isinstance(params["sha256"], str)
            or not re.fullmatch("[0-9a-f]{64}", params["sha256"])
        ):
            store.invalid("Invalid project digest")

    async def execute(self, validation_only=False, **params):
        try:
            self.validate(params)
            self.check()
            data = self.fetch(**params)
            if data.pop("space_id") != self.space:
                store.invalid("Company source binding changed")
            self.check()
            return ToolResult(ToolStatus.SUCCESS, data)
        except (store.ProjectError, AssignmentError) as error:
            return ToolResult(ToolStatus.ERROR, None, error=str(error))


class SearchProjects(ProjectReadTool):
    tool_name = "search_company_projects"
    purpose = (
        "Discover current shared company documents across projects by phrase in their "
        "content, path or project name. Use short distinctive terms in the source language or an "
        "empty query to browse. When the literal phrase has no matches, search all its distinctive terms together. Set exact_phrase=true when the user requests literal matching. Follow next_offset. Hits are metadata; open the relevant revisions."
    )
    fields: ClassVar[dict] = {"query": TEXT, "exact_phrase":{"type":"boolean"}, **PAGING}
    required: ClassVar[list] = ["query"]

    def fetch(self, query, limit=10, offset=0, exact_phrase=False):
        return store.search_documents(query, limit, offset, exact_phrase=exact_phrase)


class ProjectHistory(ProjectReadTool):
    tool_name = "company_project_history"
    purpose = "List dated revisions of a shared company document, newest first. Follow next_offset."
    fields: ClassVar[dict] = {**LOCATION, **PAGING}
    required: ClassVar[list] = list(LOCATION)

    def fetch(self, project, path, limit=10, offset=0):
        result = store.listing(project, path, limit, offset)
        end = offset + len(result["items"])
        return {**result, "next_offset": end if end < result["total"] else None}


class ReadProject(ProjectReadTool):
    tool_name = "read_company_project"
    purpose = (
        "Read a shared company document at the current or specified historical revision. "
        "Follow the exact next_read arguments until complete. Preserve dates, revision and source "
        "attribution. Binary pages contain encoded bytes, not extracted text."
    )
    fields: ClassVar[dict] = {
        **LOCATION,
        "revision": {"type": "integer", "minimum": 1},
        "offset": NUMBER,
        "sha256": TEXT,
        "encoding": {"type": "string", "enum": ["utf8", "base64"]},
    }
    required: ClassVar[list] = list(LOCATION)

    def validate(self, params):
        super().validate(params)
        validate_continuation(
            params.get("revision"),
            params.get("offset", 0),
            params.get("sha256"),
            params.get("encoding", "utf8"),
        )

    def fetch(self, project, path, revision=None, offset=0, sha256=None, encoding="utf8"):
        result = store.read(project, path, revision)
        return document_page(result, project, path, revision, offset, sha256, encoding)


def project_read_tools(owner):
    from zylch.cli.utils import get_owner_id

    if not is_read_only() or not owner or get_owner_id() != owner:
        return []
    try:
        profile = actor()
        with store.connection() as (_, space):
            return [
                tool(owner, profile, space)
                for tool in (SearchProjects, ProjectHistory, ReadProject)
            ]
    except (AssignmentError, store.ProjectError):
        return []
