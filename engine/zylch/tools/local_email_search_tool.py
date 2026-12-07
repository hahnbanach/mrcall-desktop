"""LLM tool: search the local email archive with Gmail-style operators.

Wraps :meth:`zylch.storage.storage.Storage.search_emails_flat` and
exposes the same query language as the desktop's Email-tab search bar
(``from:``, ``to:``, ``cc:``, ``subject:``, ``body:``,
``has:attachment``, ``is:unread|read|pinned|auto``,
``before:`` / ``after:`` / ``older_than:`` / ``newer_than:``,
``filename:``).

This is the *local* counterpart to ``search_provider_emails``: full
mailbox history that has already been synced into SQLite, no IMAP
round-trip, no 1-year default cap. Sits between
``search_local_memory`` (entity blobs) and ``search_provider_emails``
(IMAP) in the lookup cascade.
"""

import logging
import textwrap
from typing import Any, Dict, List, Optional

from .base import Tool, ToolResult, ToolStatus
from .session_state import SessionState

logger = logging.getLogger(__name__)

# Bounds on what one call feeds the model. A match is a locator plus a
# preview; the full text is one `read_email` call away. On the IMAP sync
# path `snippet` holds the whole body, so a page of unbounded matches was
# a megabyte — the incident behind both bounds:
# `~/hb/docs/known-issues/2026-09-08-engine-chat-prompt-unbounded.md`.
MAX_MATCHES = 50
PREVIEW_CHARS = 300


def preview_text(text: str, email_id: str, limit: int = PREVIEW_CHARS) -> str:
    """Return `text` whitespace-collapsed, whole when short, else its first
    `limit` characters on a word boundary followed by a marker that says how
    long the text is and how to read it whole."""
    flat = " ".join((text or "").split())
    if len(flat) <= limit:
        return flat
    marker = f" … [preview of {len(flat):,} chars; read_email id={email_id} for the full text]"
    return textwrap.shorten(flat, width=limit + len(marker), placeholder=marker)


class SearchLocalEmailsTool(Tool):
    """Search the user's local SQLite email archive."""

    def __init__(
        self,
        storage,
        session_state: Optional[SessionState] = None,
        owner_id: Optional[str] = None,
    ):
        super().__init__(
            name="search_local_emails",
            description=(
                "Search the user's LOCAL email archive (already synced "
                "to SQLite) using Gmail-style operators: from:, to:, cc:, "
                "subject:, body:, has:attachment, is:unread|read|pinned|"
                "auto, before:YYYY-MM-DD, after:YYYY-MM-DD, "
                "older_than:Nd|w|m|y, newer_than:..., filename:. Bare "
                "terms match across subject/body/snippet/from_email/"
                "from_name. Negate with `-`, quote phrases with \"...\". "
                "Multiple predicates with the same op OR; different ops "
                "AND. Use this AFTER search_local_memory and BEFORE "
                "search_provider_emails — it covers the full local "
                "history (not capped at 1 year) and is instant. Returns "
                "individual matching messages so you can see exactly "
                "which email hit and on what date."
            ),
        )
        self.storage = storage
        self.session_state = session_state
        self._owner_id = owner_id

    def _resolved_owner_id(self) -> Optional[str]:
        if self.session_state is not None:
            oid = self.session_state.get_owner_id()
            if oid:
                return oid
        return self._owner_id

    def _user_email(self, owner_id: str) -> str:
        # Fetched lazily so a profile rename / re-login is reflected
        # without rebuilding the tool. Same indirection used by RPC
        # handlers in ``zylch/rpc/methods.py``.
        try:
            from zylch.api.token_storage import get_email

            return (get_email(owner_id) or "").lower()
        except Exception as e:
            logger.warning(f"[search_local_emails] could not resolve user_email: {e}")
            return ""

    async def execute(
        self,
        query: str = "",
        folder: str = "all",
        limit: int = 50,
        offset: int = 0,
        rank_for: str = "",
        **kwargs: Any,
    ) -> ToolResult:
        if not query or not query.strip():
            return ToolResult(
                status=ToolStatus.ERROR,
                data=None,
                error="query is required",
            )
        owner_id = self._resolved_owner_id()
        if not owner_id:
            return ToolResult(
                status=ToolStatus.ERROR,
                data=None,
                error="No owner_id available",
            )
        folder_norm = (folder or "all").lower()
        if folder_norm not in ("inbox", "sent", "all"):
            folder_norm = "all"
        try:
            limit_i = int(limit)
        except (TypeError, ValueError):
            limit_i = 50
        try:
            offset_i = int(offset)
        except (TypeError, ValueError):
            offset_i = 0
        if limit_i <= 0:
            limit_i = 50
        requested = limit_i
        if limit_i > MAX_MATCHES:
            limit_i = MAX_MATCHES

        logger.debug(
            f"[search_local_emails] execute(query={query!r} folder={folder_norm} "
            f"limit={limit_i} (requested {requested}) offset={offset_i} owner_id={owner_id})"
        )

        # One row past the page tells us whether a next page exists.
        rows = self.storage.search_emails_flat(
            owner_id=owner_id,
            user_email=self._user_email(owner_id),
            query=query,
            folder=folder_norm,
            limit=limit_i + 1,
            offset=offset_i,
            **({"rank_for": rank_for[:512]} if rank_for else {}),
        )
        has_more = len(rows) > limit_i
        emails = rows[:limit_i]
        next_offset = offset_i + len(emails) if has_more else None

        logger.debug(
            f"[search_local_emails] -> {len(emails)} matches has_more={has_more}"
        )

        if not emails:
            return ToolResult(
                status=ToolStatus.SUCCESS,
                data={"matches": [], "count": 0, "query": query, "folder": folder_norm},
                message=(
                    f"No local emails match `{query}` (folder={folder_norm}).\n"
                    "An empty result is a SIGNAL, not a verdict. Before "
                    "telling the user 'not found', run up to 3 follow-up "
                    "queries on this same tool:\n"
                    "  1. DROP ONE TOKEN — if your query had multiple "
                    "words, retry with each word alone. The user's name "
                    "may have a typo in only one of them.\n"
                    "  2. VARY ONE LETTER — Italian spelling often "
                    "confuses single/double consonants and adjacent "
                    "vowels (a/o, e/i, ll/l). Pick the most plausible "
                    "single-character substitution.\n"
                    "  3. SWITCH SURFACE — try an email domain "
                    "(`from:@example.com`), a phone fragment, or a "
                    "role/keyword from context (`body:rspp`, `subject:"
                    "formazione`).\n"
                    "STOP after 3 retries. Then report verbatim every "
                    "query you tried so the user can see and correct a "
                    "typo in their original request. Only suggest "
                    "search_provider_emails with search_all_history=true "
                    "when you've actually exhausted variants."
                ),
            )

        clamp = f" [limit {requested} clamped to {MAX_MATCHES}]" if requested != limit_i else ""
        lines = [
            f"Found {len(emails)} local match(es) for `{query}` (folder={folder_norm}){clamp}:"
        ]
        # The preview lives in the message only; `data.matches` carries the
        # locators, so nothing is echoed twice.
        matches: List[Dict[str, Any]] = []
        for i, e in enumerate(emails, 1):
            sender = e["from_name"] or e["from_email"] or "(unknown)"
            attach = " [attach]" if e.get("has_attachments") else ""
            sent_marker = " ← you" if e.get("is_user_sent") else ""
            date_short = (e.get("date") or "")[:10]
            subject = e.get("subject") or "(no subject)"
            recipient = e.get("to_email") or "?"
            body = e.get("snippet") or ""
            preview = preview_text(body, e["id"])
            lines.append(
                f"  {i}. [{date_short}] {sender} → {recipient}: {subject}{attach}{sent_marker}\n"
                f"     id={e['id']} thread={e['thread_id']}\n"
                f"     {preview}"
            )
            matches.append(
                {
                    "id": e["id"],
                    "thread_id": e["thread_id"],
                    "date": e.get("date") or "",
                    "from_email": e.get("from_email") or "",
                    "from_name": e.get("from_name") or "",
                    "to_email": e.get("to_email") or "",
                    "cc_email": e.get("cc_email") or "",
                    "subject": e.get("subject") or "",
                    "has_attachments": bool(e.get("has_attachments")),
                    "is_user_sent": bool(e.get("is_user_sent")),
                    "body_chars": len(body),
                    **({"excerpt": body[:384]} if rank_for else {}),
                }
            )
        if has_more:
            lines.append(
                f"More matches exist beyond this page: call again with offset={next_offset}"
                " (same query) for the next ones."
            )

        return ToolResult(
            status=ToolStatus.SUCCESS,
            data={
                "matches": matches,
                "count": len(matches),
                "query": query,
                "folder": folder_norm,
                "next_offset": next_offset,
            },
            message="\n".join(lines),
        )

    def get_schema(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": (
                            "Gmail-style search. Examples: "
                            "`from:smith`, "
                            "`subject:invoice has:attachment`, "
                            "`john -is:read`, "
                            "`body:contract after:2025-01-01`, "
                            'subject:"q3 plan". '
                            "Multiple predicates of the same operator "
                            "OR; different operators AND."
                        ),
                    },
                    "folder": {
                        "type": "string",
                        "enum": ["inbox", "sent", "all"],
                        "description": (
                            "Coarse folder filter. Default `all` — "
                            "searches both directions, which is what "
                            "you usually want when looking up a person."
                        ),
                    },
                    "limit": {
                        "type": "integer",
                        "description": (
                            f"Max matching messages per page, at most {MAX_MATCHES} "
                            "(a higher value is clamped). Each match carries a "
                            "short preview; call read_email for a full text."
                        ),
                    },
                    "offset": {
                        "type": "integer",
                        "description": (
                            "Pagination offset. Default 0. When more matches "
                            "exist the result names the offset of the next page."
                        ),
                    },
                },
                "required": ["query"],
            },
        }
