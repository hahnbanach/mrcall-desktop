"""Wiring the engine's real memory surfaces to one event's decision.

The commit itself must not decide which store it writes to or which account it
reads as — that is composition, and it is here so a test can drive the real
commit against real split databases without the module choosing for it.

Nothing here writes. It gathers: the bounded candidate set the mnemonic role
is shown, and the read-only callables that produce it.
"""

from __future__ import annotations

import logging
from contextlib import nullcontext
from dataclasses import dataclass
from typing import Any, Callable, Optional, Sequence, Tuple

from zylch.services.preparation import RetrievalDeferred

from .candidates import gather, identity_pairs_of, mines_observation, pinned
from .contracts import FACT, MAX_CANDIDATES, PERSON, Candidate, MemoryEvent

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class CommitContext:
    """The storage surfaces one commit needs, assembled once by the engine.

    Passing them in rather than reaching for globals is what lets a test drive
    the real commit against real split databases without the module deciding
    for itself which store it writes to.
    """

    storage: Any  # zylch.memory.blob_storage.BlobStorage
    get_blob: Callable[[str], Optional[dict]]
    search: Callable[[str, int], Sequence[Any]] = lambda _q, _n: ()
    identifier_blob_ids: Callable[[Sequence[Tuple[str, str]]], Sequence[str]] = lambda _i: ()
    # A consolidation pair: each blob id with the version it was paired at.
    # When set, the role is shown exactly these blobs and nothing retrieved.
    pinned: Tuple[Tuple[str, str], ...] = ()
    commit_guard: Callable = nullcontext
    commit_check: Callable = lambda: None
    proposal_validator: Callable = lambda _event, _proposal: ""
    exact_facts_only: bool = False
    complete_source: Optional[str] = None
    correction_address: Optional[str] = None


def default_context(owner_id: str, *, retrieval: bool = True) -> CommitContext:
    """Wire the engine's real memory surfaces for this account.

    With retrieval disabled only exact reads are wired. Callers supply any
    further restrictions required by their write path.
    """
    from zylch.memory import EmbeddingEngine, MemoryConfig
    from zylch.memory.blob_storage import BlobStorage
    from zylch.memory.hybrid_search import HybridSearchEngine
    from zylch.storage.database import get_session
    from zylch.storage.storage import Storage

    embeddings = EmbeddingEngine(MemoryConfig())
    storage = BlobStorage(get_session, embeddings)
    search_engine = HybridSearchEngine(get_session, embeddings)
    rows = Storage()

    if not retrieval:
        return CommitContext(
            storage=storage,
            get_blob=lambda blob_id: storage.get_blob(blob_id, owner_id),
        )
    return CommitContext(
        storage=storage,
        get_blob=lambda blob_id: storage.get_blob(blob_id, owner_id),
        search=lambda query, limit: search_engine.search(owner_id, query, limit=limit),
        identifier_blob_ids=lambda ids: rows.find_blobs_by_identifiers(owner_id, list(ids)),
    )


def parse_identifiers_block(content: str) -> list:
    """The ``(kind, value)`` pairs a blob's ``#IDENTIFIERS`` header declares.

    One parser, imported rather than reimplemented: it carries rules a second
    copy would lose — multi-value lines, the ``00`` → ``+`` upgrade, and the
    refusal to index a LID-shaped value as a phone. It lives in
    ``workers/memory.py`` because that is where it was written; milestone 6
    converts that module and can move it then.
    """
    from zylch.workers.memory import _parse_identifiers_block

    return _parse_identifiers_block(content or "")


def typed_identifiers(event: MemoryEvent) -> list:
    """The event's identity tokens as ``(kind, value)``, for the identity index.

    The hint's own ``(kind, value)`` pairs when it states them — an ingestion
    child's, in the canonical form the index stores, so a lid keeps the kind
    the parser gave it instead of being dropped by a shape guess — otherwise
    the identity tokens ``candidates.identity_tokens`` yields: for the chat and
    solve adapters, which state no identifiers, the observation's shapes, so
    their turns reach the index exactly as they did; for an automatic child
    with no stated address, nothing, because its observation is the whole
    message and the sender's address must never select a candidate for it.

    Names never reach this index, in either branch. ``person_identifiers``
    deliberately excludes them — two people called Mario Rossi are two people —
    and identity tokens are emails, phones and lids by construction. A name
    still reaches the role as a shared retrieval token and drives the search
    query; it just never selects a candidate through this index.
    """
    hint = event.subject_hint
    if hint is not None and (hint.identifiers or hint.email or hint.phone):
        pairs = list(hint.identifiers)
        if hint.email:
            pairs.append(("email", hint.email.strip().lower()))
        if hint.phone:
            pairs.append(("phone", hint.phone.strip()))
        return pairs
    if (hint and hint.entity_type == PERSON) or not mines_observation(event):
        return []
    return identity_pairs_of(event.observation)


def require_exact_fact(event: MemoryEvent, *, session=None, expected_version: Optional[str] = None) -> dict:
    from zylch.services.facts_store import exact_fact, parse_category, parse_key

    hint = event.subject_hint
    if not hint or hint.entity_type != FACT or not hint.target_blob_id:
        raise RetrievalDeferred("merge health has disabled identity comparison")
    category, key = parse_category(event.suggestion), parse_key(event.suggestion)
    row = exact_fact(event.owner_id, category, key, require_unique=True, session=session)
    if not row or row["blob_id"] != hint.target_blob_id:
        raise RetrievalDeferred("no unique existing fact matches the requested category and key")
    if expected_version is not None and row["updated_at"] != expected_version:
        raise RetrievalDeferred("the pinned fact changed during the decision")
    return row


def candidates_for(event: MemoryEvent, context: CommitContext) -> Tuple[Candidate, ...]:
    """The bounded, read-only comparison set for one event.

    A consolidation pair's context pins its two blobs: they are re-read on
    every round and nothing else is shown — no search, no identity index.
    """
    if context.exact_facts_only:
        row = require_exact_fact(event)
        candidates = gather(event, get_blob=context.get_blob)
        if len(candidates) == 1 and candidates[0].updated_at == row["updated_at"]:
            return candidates
        raise RetrievalDeferred("the pinned fact changed during retrieval")
    if context.pinned:
        return pinned(event, context.get_blob, [blob_id for blob_id, _ in context.pinned])
    typed = typed_identifiers(event)
    identifier_ids = list(context.identifier_blob_ids(typed))[:MAX_CANDIDATES] if typed else []
    return gather(
        event,
        get_blob=context.get_blob,
        search=context.search,
        identifier_blob_ids=identifier_ids,
    )


__all__ = [
    "CommitContext",
    "candidates_for",
    "default_context",
    "parse_identifiers_block",
    "typed_identifiers",
]
