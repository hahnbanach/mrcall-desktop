"""Read the full headers and body of an email from the local store.

Complements `search_emails` (which returns previews/snippets) and
`download_attachment` (which fetches attached files). When the LLM needs
the complete text of a specific message — e.g. to quote it in a reply or
to understand context the snippet truncates — it calls this tool.
"""

import logging
from typing import Any, Dict, List, Optional

from .base import Tool, ToolResult, ToolStatus
from .session_state import SessionState
from ..assistant.turn_context import get_turn_id

logger = logging.getLogger(__name__)


def _collect_attachment_filenames(email_row: Dict[str, Any]) -> List[str]:
    """Read the persisted attachment filename list off the email row.

    Populated at sync time by IMAPClient._fetch_one (incoming) and at send
    time by Storage.insert_sent_email (outgoing). Older rows that pre-date
    the column will return [] until the next full re-sync.
    """
    raw = email_row.get("attachment_filenames")
    if not raw:
        return []
    if isinstance(raw, list):
        return [str(n) for n in raw if n]
    # Defensive: SQLite JSON column normally hands us a list, but if a
    # legacy row stored a JSON-encoded string, decode it.
    if isinstance(raw, str):
        import json

        try:
            decoded = json.loads(raw)
        except Exception:
            return []
        if isinstance(decoded, list):
            return [str(n) for n in decoded if n]
    return []


def _looks_like_auto_reply(email_row: Dict[str, Any]) -> bool:
    """Heuristic fallback when the `is_auto_reply` column is missing/unset."""
    val = email_row.get("is_auto_reply")
    if val is not None:
        return bool(val)
    subject = (email_row.get("subject") or "").lower()
    markers = ("out of office", "auto-reply", "automatic reply", "fuori ufficio", "autorisposta")
    return any(m in subject for m in markers)


class ReadEmailTool(Tool):
    """Read the full body and headers of an email by ID."""

    def __init__(
        self,
        storage,
        session_state: Optional[SessionState] = None,
        owner_id: Optional[str] = None,
    ):
        super().__init__(
            name="read_email",
            description=(
                "Read the full body and headers of an email by ID. Use this when"
                " you need the complete text, not a preview. Accepts either the"
                " internal UUID from search_emails or the provider message_id."
            ),
        )
        self.storage = storage
        self.session_state = session_state
        self._owner_id = owner_id

    def _get_owner_id(self) -> Optional[str]:
        if self.session_state is not None:
            oid = self.session_state.get_owner_id()
            if oid:
                return oid
        return self._owner_id

    async def execute(self, email_id: str = "", source_blob_id: str = "", body_offset: int = 0, body_sha256: str = "", **kwargs) -> ToolResult:
        turn_id = get_turn_id()
        logger.debug(f"[read_email turn={turn_id}] execute(email_id={email_id!r})")
        if not email_id:
            result = ToolResult(
                status=ToolStatus.ERROR,
                data=None,
                error="No email_id provided",
            )
            logger.debug(f"[read_email turn={turn_id}] -> status={result.status}")
            return result

        owner_id = self._get_owner_id()
        if not owner_id:
            result = ToolResult(
                status=ToolStatus.ERROR,
                data=None,
                error="No owner_id available",
            )
            logger.debug(f"[read_email turn={turn_id}] -> status={result.status}")
            return result

        if source_blob_id:
            from zylch.memory.company_key import require_company_key
            from zylch.memory.email_sources import linked_email_ids
            from zylch.memory.mnemonic.session import company_transaction
            from zylch.qonto.provenance import excluded_blob_ids
            from zylch.storage.models import EmailBlob

            with company_transaction() as company:
                key = require_company_key()
                link = linked_email_ids(owner_id, key, source_blob_id).where(
                    EmailBlob.email_id == email_id
                )
                readable = (
                    source_blob_id not in excluded_blob_ids(company, key)
                    and company.scalar(link) is not None
                )
                email = (
                    self.storage.get_email_by_supabase_id(
                        owner_id, email_id, active_mailboxes_only=True
                    )
                    if readable
                    else None
                )
        else:
            from zylch.services.request_policy import is_read_only

            if is_read_only():
                email = self.storage.get_email_by_supabase_id(owner_id, email_id, active_mailboxes_only=True)
            else:
                email = self.storage.get_email_by_supabase_id(owner_id, email_id)
            if not email:
                email = self.storage.get_email_by_id(owner_id, email_id)
        if not email:
            result = ToolResult(
                status=ToolStatus.ERROR,
                data=None,
                error=f"email not found: {email_id}",
            )
            logger.debug(f"[read_email turn={turn_id}] -> status={result.status}")
            return result

        attachment_names = _collect_attachment_filenames(email)
        # Trust the column when it's populated; fall back to the derived
        # filenames list otherwise (covers legacy rows written before the
        # column existed but re-synced into the parsed pipeline).
        has_attachments = bool(email.get("has_attachments")) or bool(attachment_names)

        data = {
            "id": email.get("id"),
            "gmail_id": email.get("gmail_id"),
            "thread_id": email.get("thread_id"),
            "headers": {
                "from": email.get("from_email"),
                "from_name": email.get("from_name"),
                "to": email.get("to_email"),
                "cc": email.get("cc_email"),
                "subject": email.get("subject"),
                "date": email.get("date"),
                "message_id": email.get("message_id_header"),
                "in_reply_to": email.get("in_reply_to"),
                "references": email.get("references"),
            },
            "body_plain": email.get("body_plain") or "",
            "body_html": email.get("body_html") or "",
            "is_auto_reply": _looks_like_auto_reply(email),
            "has_attachments": has_attachments,
            "attachment_filenames": attachment_names,
            "snippet": email.get("snippet") or "",
        }

        import hashlib
        import json
        from zylch.assistant.budget import TOOL_RESULT_MAX_CHARS

        title_length=sum(len(json.dumps(data["headers"].get(k),ensure_ascii=False)) for k in ("subject","from"))
        if body_offset or body_sha256 or len(json.dumps(data,ensure_ascii=False))+title_length > TOOL_RESULT_MAX_CHARS-2048:
            field = "body_plain" if data["body_plain"] else "body_html"
            body = data[field]
            digest = hashlib.sha256(body.encode()).hexdigest()
            if (not body or type(body_offset) is not int or not 0 <= body_offset < len(body)
                    or (body_offset or body_sha256) and body_sha256 != digest):
                return ToolResult(status=ToolStatus.ERROR,data=None,error="Unavailable email body continuation.")
            stop = min(len(body), body_offset+24576)
            while len(json.dumps(body[body_offset:stop],ensure_ascii=False))>48000:
                stop = body_offset+(stop-body_offset)//2
            next_read = ({"email_id":email_id,"body_offset":stop,"body_sha256":digest,
                          **({"source_blob_id":source_blob_id} if source_blob_id else {})} if stop<len(body) else None)
            headers={k:v for k,v in data["headers"].items() if isinstance(v,str) and len(v)<=512}
            return ToolResult(status=ToolStatus.SUCCESS,data={"id":data["id"],"headers":headers,"body_field":field,
                "body_page":body[body_offset:stop],"body_offset":body_offset,"body_sha256":digest,
                "body_length":len(body),"next_read":next_read})

        body_len = len(data["body_plain"])
        logger.debug(
            f"[read_email turn={turn_id}] -> status=success"
            f" body_plain_len={body_len}"
            f" has_attachments={data['has_attachments']}"
        )

        return ToolResult(
            status=ToolStatus.SUCCESS,
            data=data,
            message=(
                f"Loaded email '{data['headers']['subject']}' from"
                f" {data['headers']['from']} (body: {body_len} chars)."
            ),
        )

    def get_schema(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": {
                "type": "object",
                "properties": {
                    "body_offset":{"type":"integer","description":"Character offset issued in next_read."},
                    "body_sha256":{"type":"string","description":"Exact email body digest issued with the continuation."},
                    "source_blob_id": {
                        "type": "string",
                        "description": "For a memory card's linked original, pass its blob_id with the email_id.",
                    },
                    "email_id": {
                        "type": "string",
                        "description": (
                            "Email ID — either the internal UUID returned by"
                            " search_emails or the provider's message_id."
                        ),
                    },
                },
                "required": ["email_id"],
            },
        }
