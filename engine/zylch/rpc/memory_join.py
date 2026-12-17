"""Joining and inspecting the company memory over RPC.

``memory.join`` is the ONLY write path for ``MEMORY_KEY`` once memory
lives in a store per company: it merges, writes the key, and rebinds the
running engine in-process — the three things a ``settings.update`` plus
restart cannot do (no merge; and a headless daemon has no restart).

``memory.list`` pages through the people and companies of the bound
company's memory for an operator reading it from outside Desktop: free,
read-only, with counts the caller can check its reading against.

None of these return a filesystem path. ``cs memory`` on the kernel side
resolves the engine's memory to an RPC endpoint plus a reachability
verdict, and that shape stays untouched.
"""

from __future__ import annotations

import asyncio
import logging
import re
from contextlib import contextmanager
from typing import Any, Awaitable, Callable, Dict

logger = logging.getLogger(__name__)

NotifyFn = Callable[[str, Dict[str, Any]], None]


async def memory_status(params: Dict[str, Any], notify: NotifyFn) -> Any:
    """memory.status() -> {has_key, available, reason, joining?, joining_reason?, self_notion?, blob_count?, contributors?}.

    Whether this profile's memory is usable, and when it is not, why —
    "no company memory store exists for this key on this host" is the
    answer a typed unknown key gets, with memory disabled and mail sync
    untouched. Sizes and the company's self-notion when available, and
    whether an active join fence holds the company (``joining``, with the
    refusal it answers), never the destination it joins.
    """
    from zylch.memory.join import status

    out = status()
    logger.debug(f"[rpc] memory.status -> available={out.get('available')}")
    return out


async def memory_join_preview(params: Dict[str, Any], notify: NotifyFn) -> Any:
    """memory.join_preview(key?) -> {well_formed, exists, reason, self_notion?, blob_count?, fact_count?, contributors?}.

    The echo before the join: what memory this key names, how big it is,
    whose contributions it holds. Creates nothing; an unknown key answers
    ``exists: false``. Optional because a refusal is an answer, never a
    transport error.
    """
    from zylch.memory.join import preview

    key = params.get("key")
    out = preview(key if isinstance(key, str) else "")
    logger.debug(f"[rpc] memory.join_preview -> exists={out.get('exists')}")
    return out


async def memory_join(params: Dict[str, Any], notify: NotifyFn) -> Any:
    """memory.join(key?) -> {ok, reason?, blocking?, already?, merged?, self_notion?, blob_count?, contributors?}.

    Merge this profile's memory into the store ``key`` names, write the
    key to the profile, rebind the running engine to the joined store.
    Refuses a malformed or unknown key with ``ok: false``; the old store
    stays on disk. While this profile's memory work in its current company
    is unsettled the join is refused with ``blocking``: one entry per
    operation, with ``event_id``, ``state``, ``source_ref`` and the ``verb``
    (an engine CLI command) that settles it. It never drains: that is the
    CLI's ``zylch memory-join --drain``.
    """
    from zylch import runtime
    from zylch.memory.join import join

    if runtime.is_serving():
        # A hosted daemon runs as a Unix user that is a member of exactly
        # its company's group and has no bind mount for another company's
        # store directory (plan M2.5): the join is an operator action there.
        logger.info("[rpc] memory.join refused: hosted engine, operator action")
        return {
            "ok": False,
            "reason": "on a hosted engine the company join is an operator action (join-company.sh)",
            "operator_action": True,
        }

    key = params.get("key")
    out = join(key if isinstance(key, str) else "")
    logger.info(f"[rpc] memory.join -> ok={out.get('ok')} already={out.get('already', False)}")
    return out


_LIST_KINDS = ("person", "company")
_LIST_CURSOR = re.compile(r"[A-Za-z0-9_-]{1,64}")
_LIST_DEFAULT_LIMIT = 100
_LIST_MAX_LIMIT = 200


class MemoryListError(RuntimeError):
    """The one error an unexpected listing failure becomes.

    Its message is fixed: the dispatcher returns and logs ``str(error)``, and
    a database error's text carries its query parameters — here the company
    key, which is a capability that is never logged.
    """

    code = -32603


def _invalid(message: str) -> ValueError:
    err = ValueError(message)
    err.code = -32602  # type: ignore[attr-defined]
    return err


@contextmanager
def _read_session():
    """A session on the bound stores that is closed, never committed."""
    from zylch.storage.database import get_session_factory

    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()


def _reader():
    """The read half of blob storage, without the embedding model a writer loads.

    Constructing ``EmbeddingEngine`` loads the ONNX model; a listing needs
    none of it, only the session.
    """
    from zylch.memory.blob_reads import BlobReads

    reader = BlobReads()
    reader._get_session = _read_session  # type: ignore[attr-defined]
    return reader


async def memory_list(params: Dict[str, Any], notify: NotifyFn) -> Any:
    """memory.list(kind?, cursor?, limit?) -> {available, reason, kind, records, next_cursor, counts, held_back_rules, mutation_seq}.

    One page of the people and companies in this profile's company memory,
    in ascending id order, each with its full text and its stated kind
    (``person``, ``company``, ``other`` with ``stated_type``, or
    ``unstated``). ``kind`` is ``person`` or ``company``; absent means every
    record. ``cursor`` is the previous page's ``next_cursor``; ``limit`` is
    1-200, default 100. ``counts`` covers the whole population whatever the
    filter or page; ``held_back_rules`` counts working rules filed among
    people and companies, which are never returned. ``mutation_seq`` changes
    when memory changes: compare it across pages. Free and read-only.
    """
    kind = params.get("kind")
    if kind is not None and kind not in _LIST_KINDS:
        raise _invalid("kind must be 'person', 'company' or absent")
    cursor = params.get("cursor")
    if cursor is not None and (not isinstance(cursor, str) or not _LIST_CURSOR.fullmatch(cursor)):
        raise _invalid("cursor must be the next_cursor of a previous page")
    limit = params.get("limit")
    if limit is None:
        limit = _LIST_DEFAULT_LIMIT
    if type(limit) is not int or not 1 <= limit <= _LIST_MAX_LIMIT:
        raise _invalid(f"limit must be an integer from 1 to {_LIST_MAX_LIMIT}")

    from zylch.cli.utils import get_owner_id
    from zylch.memory.blob_reads import ENTITY_KINDS
    from zylch.memory.company_key import current_company_key
    from zylch.storage import database as dbm

    reason = dbm.memory_unavailable_reason()
    if current_company_key() is None or reason is not None or dbm.current_memory_engine() is None:
        logger.debug(f"[rpc] memory.list -> unavailable reason={reason!r}")
        return {
            "available": False,
            "reason": reason or "this profile has no company memory key",
            "kind": kind,
            "records": [],
            "next_cursor": None,
            "counts": {**{name: 0 for name in ENTITY_KINDS}, "total": 0},
            "held_back_rules": 0,
            "mutation_seq": None,
        }

    owner_id = get_owner_id()
    try:
        page = await asyncio.to_thread(_reader().list_entity_records, owner_id, kind, cursor, limit)
    except Exception as e:  # noqa: BLE001 - re-raised as one fixed message
        logger.warning(f"[rpc] memory.list failed: {type(e).__name__}")
        raise MemoryListError("company memory listing is unavailable") from None
    logger.debug(
        f"[rpc] memory.list(kind={kind}, cursor={cursor}, limit={limit}) -> "
        f"records={len(page['records'])} next={page['next_cursor'] is not None} "
        f"counts={page['counts']} held_back_rules={page['held_back_rules']} "
        f"mutation_seq={page['mutation_seq']}"
    )
    return {"available": True, "reason": "", "kind": kind, **page}


METHODS: Dict[str, Callable[[Dict[str, Any], NotifyFn], Awaitable[Any]]] = {
    "memory.status": memory_status,
    "memory.list": memory_list,
    "memory.join_preview": memory_join_preview,
    "memory.join": memory_join,
}
