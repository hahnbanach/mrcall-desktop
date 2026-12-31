"""JSON-RPC method handlers for the Zylch sidecar.

Each handler is an async callable `(params: dict, notify: Callable) -> Any`.
- `params` is the JSON-RPC `params` object (already defaulted to {}).
- `notify(method, params)` emits a JSON-RPC notification to stdout.
- The return value becomes the `result` field of the response.

All handlers log at DEBUG to the log file (not stdout — stdout is the wire).
"""

from __future__ import annotations

import asyncio
import logging
import os
from collections import OrderedDict
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Dict, Optional

from zylch.qonto.task_access import desktop_task_rpc, ordinary_tasks
from zylch.rpc.qonto import METHODS as _QONTO_METHODS

logger = logging.getLogger(__name__)

NotifyFn = Callable[[str, Dict[str, Any]], None]


# ─── Solve state ─────────────────────────────────────────────
# Single-user, single-process. Only ONE solve actually executes at a
# time — `_solve_lock` is the serialisation point — but additional
# `tasks.solve` calls QUEUE on the lock instead of being rejected. The
# user can open three tasks in a row, see all three "in coda", and they
# play out one after the other without losing work.
#
# `_solve_tasks` tracks every running asyncio Task (queued + active) so
# `tasks.solve.cancel(task_id)` can interrupt either a queued solve
# (cancelling its `await _solve_lock.acquire()`) or the active one
# (cancellation propagates into the executor's await loops).
_solve_lock = asyncio.Lock()
_active_executor = None  # type: Optional[Any]
_solve_tasks: Dict[str, asyncio.Task] = {}
# Fire-and-forget background tasks (e.g. correction learning). Held here
# so the event loop keeps a strong reference — without it asyncio may GC
# the task mid-run.
_bg_tasks: set = set()

# Upper bound on simultaneous queued+active solves. Prevents a stuck UI
# (or a misclick spree) from accumulating tens of LLM-burning solves
# the user didn't actually want. 5 is arbitrary but well above any
# realistic interactive use; raise if telemetry says otherwise.
_MAX_SOLVE_QUEUE = 5


class SolveInProgressError(Exception):
    """Raised when a second tasks.solve starts for the SAME task_id while
    the first is still running. Kept for back-compat with older clients;
    new clients see `SolveQueueFullError` for the "too many" case."""

    code = -32000


class SolveQueueFullError(Exception):
    """Raised when more than `_MAX_SOLVE_QUEUE` solves are queued. The
    client should drain the existing queue before opening more tasks."""

    code = -32002


class ChatBusyError(Exception):
    """Raised when a chat.send arrives for a conversation whose previous
    turn is still awaiting approval."""

    code = -32001


# ─── Chat approval state ─────────────────────────────────────
# tool_use_id -> Future[bool] (resolved by chat.approve)
_pending_approvals: Dict[str, asyncio.Future] = {}
# conversation_id -> asyncio.Task running the current chat.send
_active_chats: Dict[str, asyncio.Task] = {}
# conversation_id -> set[tool_name] of tools auto-approved for the rest of
# this conversation. Populated when the user picks "Allow for session" on
# an approval prompt; consulted before notifying the desktop.
_session_auto_approvals: Dict[str, set] = {}
# tool_use_id -> (conversation_id, tool_name). Populated when we notify
# the desktop of a pending approval; used by chat.approve to attribute a
# "session" grant to the right conversation + tool without trusting the
# client to send them again.
_approval_meta: Dict[str, tuple] = {}
# tool_use_id -> tool_name, for approvals whose turn died before an answer
# arrived (its WebSocket dropped, or it was cancelled). Kept ONLY so
# `chat.approve` can tell the operator what happened instead of answering
# a bare "unknown tool_use_id" — the card is on screen and the honest
# answer is "that turn is gone and nothing was sent".
_abandoned_approvals: "OrderedDict[str, str]" = OrderedDict()
_MAX_ABANDONED_APPROVALS = 64

from zylch.memory.mnemonic.contracts import Cancellation  # noqa: E402
from zylch.memory.mnemonic.turn import revocable_turn  # noqa: E402

# The asyncio Tasks that must not outlive the connection that asked for
# them. A `chat.send` composes and writes on behalf of a client that is
# watching; with the client gone the work has no owner and is cancelled
# (see `server_ws._handle_connection`). Membership is opt-in and narrow
# ON PURPOSE: other handlers — `emails.archive`, `whatsapp.send_message`
# — perform an irreversible remote action and THEN record it locally, so
# cancelling them mid-flight would desynchronise the mailbox from the
# local store. Those are drained, not cancelled.
_socket_bound_tasks: set = set()


def register_socket_bound_task() -> None:
    """Mark the running task as one to cancel when its socket dies."""
    task = asyncio.current_task()
    if task is not None:
        _socket_bound_tasks.add(task)
        task.add_done_callback(_socket_bound_tasks.discard)


def is_socket_bound(task: asyncio.Task) -> bool:
    """True when `task` must be cancelled with its connection."""
    return task in _socket_bound_tasks


def _note_abandoned_approval(tool_use_id: str, tool_name: str) -> None:
    """Record that a turn died with this approval still unanswered."""
    _abandoned_approvals[tool_use_id] = tool_name
    _abandoned_approvals.move_to_end(tool_use_id)
    while len(_abandoned_approvals) > _MAX_ABANDONED_APPROVALS:
        _abandoned_approvals.popitem(last=False)


def _should_auto_approve(conversation_id: str, tool_name: str) -> bool:
    """Return True if `tool_name` was whitelisted for `conversation_id`
    via a prior `chat.approve(mode="session")`.
    """
    allowed = _session_auto_approvals.get(conversation_id)
    return bool(allowed and tool_name in allowed)


def _approval_preview(tool_name: str, tool_input: Dict[str, Any]) -> str:
    """Build a short, human-friendly preview string (<500 chars, no full body)."""
    try:
        from zylch.services.task_executor import format_approval_preview

        preview = format_approval_preview(tool_name, tool_input)
    except Exception:
        preview = f"{tool_name}: keys={list((tool_input or {}).keys())}"
    if preview and len(preview) > 500:
        preview = preview[:497] + "..."
    return preview


def _owner_id() -> str:
    from zylch.cli.utils import get_owner_id

    return get_owner_id()


# ─── Tasks ───────────────────────────────────────────────────




@desktop_task_rpc
async def tasks_list(params: Dict[str, Any], notify: NotifyFn) -> Any:
    """tasks.list(include_completed=False, include_skipped=False,
    limit=200, due_filter="all") -> list of task dicts.

    ``due_filter`` decides what to do with tasks parked into the future
    by ``tasks.snooze`` (``due_at``):

    - ``"all"`` (DEFAULT) — every task, snoozed or not. Identical to the
      behaviour before ``due_at`` existed, so no caller changes by
      accident; the desktop UI, which knows nothing of the field, keeps
      seeing exactly what it saw.
    - ``"due_now"`` — only tasks actionable right now (``due_at`` NULL
      or already past). This is the "what should I do today" list.
    """
    from zylch.storage.storage import Storage

    include_completed = bool(params.get("include_completed", False))
    include_skipped = bool(params.get("include_skipped", False))
    limit = int(params.get("limit", 200))
    due_filter = params.get("due_filter", "all")
    if due_filter not in ("all", "due_now"):
        raise ValueError(f"due_filter must be 'all' or 'due_now', got {due_filter!r}")
    owner_id = _owner_id()
    logger.debug(
        f"[rpc] tasks.list owner_id={owner_id} "
        f"include_completed={include_completed} "
        f"include_skipped={include_skipped} limit={limit} "
        f"due_filter={due_filter}"
    )

    store = Storage.get_instance()
    tasks = store.get_task_items(
        owner_id=owner_id,
        limit=limit,
        include_completed=include_completed,
        due_filter=due_filter,
    )
    if not include_skipped:
        tasks = [t for t in tasks if not (t.get("sources") or {}).get("skipped_at")]
    from zylch.services import task_assignment_identity, task_source_roots

    if any(task_source_roots.email_backed(row) for row in tasks):
        import time

        actor = await asyncio.to_thread(task_assignment_identity.actor)
        tasks = await asyncio.to_thread(task_source_roots.enrich, actor, owner_id, tasks,
                                       deadline=time.monotonic() + 10)
    logger.debug(f"[rpc] tasks.list -> {len(tasks)} tasks")
    return tasks


async def tasks_create(params: Dict[str, Any], notify: NotifyFn) -> Any:
    """tasks.create(contact_email, title, event_id, event_type="email",
    contact_name?, contact_phone?, urgency?, reason?, suggested_action?,
    action_required=True, channel?, sources?, reopen_if_closed=False)
    -> {ok, task_id, created, reopened} | {ok: false, closed: true, …}.

    Record a task the engine's own detection pipeline never created (e.g. a
    mail it did not see). Wraps storage.store_task_item — the SAME table the
    detection pipeline writes — so the task lives in the ledger and its
    lifecycle (complete/reopen/skip) works normally. Idempotent: upsert on
    (owner_id, event_type, event_id), so re-creating the same event is a no-op
    update, never a duplicate.

    CLOSED TARGETS. When the key already belongs to a task somebody
    CLOSED, an upsert would rewrite its content while leaving it closed —
    the caller gets ``ok: true`` and nothing the user can see changes.
    Instead:

    - ``reopen_if_closed`` absent/false → NOTHING is written. The reply
      is ``{ok: false, closed: true, task_id, completed_at, close_note,
      error}`` and ``error`` tells the caller which flag revives it.
    - ``reopen_if_closed: true`` → the task is revived (close fields
      cleared, dedup protection stamped) and refreshed with the supplied
      content; the reply carries ``reopened: true``.
    """
    from zylch.storage.storage import Storage

    contact_email = (params.get("contact_email") or "").strip()
    title = (params.get("title") or "").strip()
    event_id = (params.get("event_id") or "").strip()
    if not contact_email or not title or not event_id:
        raise ValueError("contact_email, title and event_id are required")

    event_type = params.get("event_type") or "email"
    reopen_if_closed = bool(params.get("reopen_if_closed", False))
    item = {
        "event_type": event_type,
        "event_id": event_id,
        "contact_email": contact_email,
        "contact_phone": params.get("contact_phone"),
        "contact_name": params.get("contact_name") or contact_email,
        "title": title,
        "action_required": params.get("action_required", True),
        "urgency": params.get("urgency") or "medium",
        "reason": params.get("reason"),
        "suggested_action": params.get("suggested_action"),
        "sources": params.get("sources") or {},
        "channel": params.get("channel"),
    }
    owner_id = _owner_id()
    logger.debug(
        f"[rpc] tasks.create owner_id={owner_id} contact={contact_email} "
        f"event_type={event_type} event_id={event_id} "
        f"reopen_if_closed={reopen_if_closed}"
    )
    store = Storage.get_instance()
    existed = store.get_task_by_event(
        owner_id=owner_id, event_type=event_type, event_id=event_id
    )
    if existed and existed.get("completed_at") and not reopen_if_closed:
        logger.warning(
            f"[rpc] tasks.create REFUSED — task {existed.get('id')} for "
            f"({event_type}, {event_id}) is closed "
            f"(completed_at={existed.get('completed_at')}); nothing written"
        )
        return {
            "ok": False,
            "closed": True,
            "task_id": existed.get("id"),
            "created": False,
            "completed_at": existed.get("completed_at"),
            "close_note": existed.get("close_note"),
            "close_actor": existed.get("close_actor"),
            "error": (
                "task already exists and is CLOSED — nothing was written. "
                "Pass reopen_if_closed=true to revive it with this content, "
                "or create a task under a different event_id."
            ),
        }

    reviving = bool(existed and existed.get("completed_at") and reopen_if_closed)
    ok = store.store_task_item(
        owner_id=owner_id, item=item, reopen_if_closed=reviving
    )
    task = (
        store.get_task_by_event(
            owner_id=owner_id, event_type=event_type, event_id=event_id
        )
        if ok
        else None
    )
    logger.debug(
        f"[rpc] tasks.create -> ok={ok} task_id={task.get('id') if task else None} "
        f"reopened={reviving}"
    )
    return {
        "ok": bool(ok),
        "task_id": task.get("id") if task else None,
        "created": bool(ok and existed is None),
        "reopened": bool(ok and reviving),
    }


@desktop_task_rpc
async def tasks_complete(params: Dict[str, Any], notify: NotifyFn) -> Any:
    """tasks.complete(task_id, note?, actor?, why?) -> {ok: bool}.

    `note` is an optional free-text closing reason. Stored on
    `task_items.close_note` and shown next to the task in the
    Closed view; never injected into any LLM prompt.

    A close is the one irreversible thing this ledger does, so it is
    recorded with WHO did it and WHY — the same audit convention
    ``tasks.snooze`` follows. `actor` is a stable machine token
    (``human`` for a user action in the desktop, otherwise the calling
    code path or external operator, e.g. ``operator``); it lands in
    `task_items.close_actor`. `why` is the audit reason and falls back
    to `note`. Both default to the desktop-human close, so a caller
    written before these params existed is unaffected.
    """
    from zylch.storage.storage import Storage

    task_id = params.get("task_id")
    if not task_id:
        raise ValueError("task_id is required")

    raw_note = params.get("note")
    note: str | None
    if raw_note is None:
        note = None
    elif isinstance(raw_note, str):
        note = raw_note
    else:
        raise ValueError("note must be a string when provided")

    raw_actor = params.get("actor")
    if raw_actor is not None and not isinstance(raw_actor, str):
        raise ValueError("actor must be a string when provided")
    actor = (raw_actor or "human").strip() or "human"

    raw_why = params.get("why")
    if raw_why is not None and not isinstance(raw_why, str):
        raise ValueError("why must be a string when provided")
    why = (
        (raw_why or "").strip()
        or note
        or "closed by the user from the desktop Tasks view"
    )

    owner_id = _owner_id()
    logger.debug(
        f"[rpc] tasks.complete owner_id={owner_id} task_id={task_id} "
        f"note_len={len(note) if note else 0} actor={actor}"
    )
    store = Storage.get_instance()
    ok = store.complete_task_item(
        owner_id=owner_id,
        task_id=task_id,
        note=note,
        actor=actor,
        why=why,
    )
    logger.debug(f"[rpc] tasks.complete -> {ok}")
    return {"ok": bool(ok)}


@desktop_task_rpc
async def tasks_snooze(params: Dict[str, Any], notify: NotifyFn) -> Any:
    """tasks.snooze(task_id, due_at?, days?, actor?, why?) -> {ok, due_at, …}.

    Park an OPEN task until a moment in the future — the "call me back
    in N days" the ledger never had. Give EXACTLY ONE of:

    - ``due_at`` — absolute epoch seconds, UTC;
    - ``days`` — relative to now (``3`` = three days from now; ``0`` or
      a negative value makes the task actionable again immediately).

    A snooze is not a close. The task stays open with its urgency
    intact; it merely drops out of ``tasks.list(due_filter="due_now")``,
    out of the F4 reanalyze sweep, and out of reach of the phone
    age-close until it comes due. ``actor`` and ``why`` follow the same
    audit convention closing a task does — they default to the human
    desktop action, and are recorded on the task's snooze history.

    Returns ``{ok: false, error: …}`` for a missing or already-closed
    task; reviving a closed task is ``tasks.reopen``'s job.
    """
    from zylch.storage.storage import Storage

    task_id = params.get("task_id")
    if not task_id:
        raise ValueError("task_id is required")
    if not isinstance(task_id, str):
        raise ValueError("task_id must be a string")

    raw_due_at = params.get("due_at")
    raw_days = params.get("days")
    if (raw_due_at is None) == (raw_days is None):
        raise ValueError("pass exactly one of due_at (epoch seconds) or days")
    due_at = float(raw_due_at) if raw_due_at is not None else None
    days = float(raw_days) if raw_days is not None else None

    actor = (params.get("actor") or "human").strip() or "human"
    why = (params.get("why") or "").strip() or "snoozed by the user from the desktop Tasks view"

    owner_id = _owner_id()
    logger.debug(
        f"[rpc] tasks.snooze owner_id={owner_id} task_id={task_id} "
        f"due_at={due_at} days={days} actor={actor}"
    )
    store = Storage.get_instance()
    resolved = store.snooze_task_item(
        owner_id=owner_id,
        task_id=task_id,
        due_at=due_at,
        days=days,
        actor=actor,
        why=why,
    )
    if resolved is None:
        logger.warning(f"[rpc] tasks.snooze -> refused task_id={task_id}")
        return {
            "ok": False,
            "task_id": task_id,
            "due_at": None,
            "error": "no OPEN task with that id — a closed task must be reopened first",
        }
    logger.debug(f"[rpc] tasks.snooze -> ok due_at={resolved}")
    return {"ok": True, "task_id": task_id, "due_at": resolved}


@desktop_task_rpc
async def tasks_reopen(params: Dict[str, Any], notify: NotifyFn) -> Any:
    """tasks.reopen(task_id) -> {ok: bool}.

    Clears `completed_at` so a closed task is open again. Mirrors
    tasks.complete.
    """
    from zylch.storage.storage import Storage

    task_id = params.get("task_id")
    if not task_id:
        raise ValueError("task_id is required")

    owner_id = _owner_id()
    logger.debug(f"[rpc] tasks.reopen owner_id={owner_id} task_id={task_id}")
    store = Storage.get_instance()
    ok = store.reopen_task_item(owner_id=owner_id, task_id=task_id)
    logger.debug(f"[rpc] tasks.reopen -> {ok}")
    return {"ok": bool(ok)}


@desktop_task_rpc
async def tasks_pin(params: Dict[str, Any], notify: NotifyFn) -> Any:
    """tasks.pin(task_id, pinned: bool) -> {ok: bool}.

    Toggles the pinned flag on a task. Pinned tasks float to the top of
    `tasks.list` regardless of urgency.
    """
    from zylch.storage.storage import Storage

    task_id = params.get("task_id")
    if not task_id:
        raise ValueError("task_id is required")
    if "pinned" not in params:
        raise ValueError("pinned is required")
    pinned = bool(params.get("pinned"))

    owner_id = _owner_id()
    logger.debug(f"[rpc] tasks.pin owner_id={owner_id} task_id={task_id} pinned={pinned}")
    store = Storage.get_instance()
    ok = store.set_task_pinned(owner_id=owner_id, task_id=task_id, pinned=pinned)
    logger.debug(f"[rpc] tasks.pin -> {ok}")
    return {"ok": bool(ok)}


@desktop_task_rpc
async def tasks_skip(params: Dict[str, Any], notify: NotifyFn) -> Any:
    """tasks.skip(task_id) -> {ok: bool}.

    Non-destructive: stores `skipped_at` ISO timestamp inside the
    existing `sources` JSON field. Skipped tasks are filtered out
    of `tasks.list` unless `include_skipped=True`.
    """
    from zylch.qonto.task_access import task_session, visible_tasks
    from zylch.qonto.task_records import user_edit
    from zylch.storage.models import TaskItem

    task_id = params.get("task_id")
    if not task_id:
        raise ValueError("task_id is required")
    owner_id = _owner_id()
    logger.debug(f"[rpc] tasks.skip owner_id={owner_id} task_id={task_id}")

    try:
        with task_session() as session:
            task = (
                session.query(TaskItem)
                .filter(
                    TaskItem.id == task_id,
                    visible_tasks(owner_id),
                )
                .one_or_none()
            )
            if task is None:
                return {"ok": False, "error": "task not found"}
            sources = dict(task.sources or {})
            sources["skipped_at"] = datetime.now(timezone.utc).isoformat()
            task.sources = sources
            user_edit(task, "skipped_at")
            session.flush()
    except Exception:
        logger.exception(f"[rpc] tasks.skip failed for {task_id}")
        return {"ok": False, "error": "Task operation failed"}
    return {"ok": True}


# ─── Solve ───────────────────────────────────────────────────


async def tasks_reanalyze(params: Dict[str, Any], notify: NotifyFn) -> Any:
    """tasks.reanalyze(task_id) -> {ok, action, reason, task_id}.

    Forces an LLM re-evaluation of a single open task using the latest
    thread history. Applies the decision to storage:
      - action='close'  -> sets completed_at = now() (returned as 'closed')
      - action='update' -> updates urgency/suggested_action/reason (returned
        as 'updated')
      - action='keep'   -> no DB change (returned as 'kept')

    Reuses the exact same thread history builder as the task worker.
    """
    from zylch.workers.task_reanalyze import reanalyze_task

    task_id = params.get("task_id")
    if not task_id:
        raise ValueError("task_id is required")

    owner_id = _owner_id()
    logger.debug(f"[rpc] tasks.reanalyze owner_id={owner_id} task_id={task_id}")
    result = await reanalyze_task(task_id=task_id, owner_id=owner_id)
    logger.debug(f"[rpc] tasks.reanalyze -> {result}")
    return result


async def _maybe_reanalyze_after_solve(
    executor: "Any",
    task_id: str,
    owner_id: str,
) -> Optional[Dict[str, Any]]:
    """Run a single reanalyze pass after a solve that mutated state.

    Returns a small dict the caller folds into the `done` event payload
    (``{action: 'kept'|'closed'|'updated'|'skipped', reason: str?}``),
    or ``None`` on hard failure / no reanalyze needed.

    Skipped when ``executor.mutating_actions_taken == 0`` — pure
    research solves (the LLM just searched memory and answered) don't
    change the world, so reanalyze would burn one LLM call to confirm
    "still open".
    """
    from zylch.workers.task_reanalyze import reanalyze_task

    try:
        n = getattr(executor, "mutating_actions_taken", 0)
    except Exception:
        n = 0
    if n <= 0:
        return None
    logger.info(
        f"[rpc] tasks.solve post-run auto-reanalyze task_id={task_id} "
        f"mutating_actions={n}"
    )
    try:
        result = await reanalyze_task(task_id=task_id, owner_id=owner_id)
    except Exception as e:
        logger.warning(f"[rpc] auto-reanalyze raised: {e}")
        return {"action": "skipped", "error": str(e)}
    if not isinstance(result, dict):
        return {"action": "skipped"}
    return {
        "action": result.get("action") or "skipped",
        "reason": result.get("reason"),
    }


async def tasks_solve(params: Dict[str, Any], notify: NotifyFn) -> Any:
    """tasks.solve(task_id, instructions="") — streams `tasks.solve.event`
    notifications; pauses on tool approval (waits for tasks.solve.approve).
    Returns {ok, result} when done.
    """
    from zylch.llm import make_llm_client, routed_model
    from zylch.services.solve_constants import (
        SOLVE_SYSTEM_PROMPT,
        SOLVE_TOOLS,
        build_task_context,
        get_personal_data_section,
        get_user_language_directive,
    )
    from zylch.services.solve_context import solve_scope
    from zylch.services.solve_memory import solve_context_from_task
    from zylch.services.task_executor import TaskExecutor
    from zylch.storage.storage import Storage

    global _active_executor

    task_id = params.get("task_id")
    if not task_id:
        raise ValueError("task_id is required")
    instructions = params.get("instructions", "") or ""

    if task_id in _solve_tasks:
        # Same task already running or queued — second open is a no-op
        # rather than a queue insert (the renderer's "Open" button is
        # idempotent for a given task).
        raise SolveInProgressError(
            f"solve already running or queued for task_id={task_id}"
        )

    if len(_solve_tasks) >= _MAX_SOLVE_QUEUE:
        raise SolveQueueFullError(
            f"solve queue is full ({_MAX_SOLVE_QUEUE} simultaneous solves); "
            f"wait for one to finish or cancel it"
        )

    # Register the asyncio task running THIS handler so
    # `tasks.solve.cancel(task_id)` can find and cancel it whether it's
    # still waiting on the lock (queued) or actively executing.
    current_task = asyncio.current_task()
    if current_task is not None:
        _solve_tasks[task_id] = current_task

    # Tag every event we emit with task_id so the client can route to
    # the matching conversation. With multiple solves potentially queued,
    # the previous "implicit-attribution-to-active-conv" contract breaks
    # down — events MUST carry their owning task_id.
    def _notify(event: Dict[str, Any]) -> None:
        event_with_id = {**event, "task_id": task_id}
        logger.debug(
            f"[rpc] tasks.solve.event type={event.get('type')} task_id={task_id}"
        )
        notify("tasks.solve.event", event_with_id)

    try:
        # If the lock is currently held by another solve, this one is
        # going to queue. Tell the renderer so it can render an "in
        # coda" affordance instead of letting the conversation look
        # frozen until the previous solve wraps up.
        if _solve_lock.locked():
            _notify({"type": "queued"})

        async with _solve_lock:
            _notify({"type": "starting"})

            owner_id = _owner_id()
            logger.debug(
                f"[rpc] tasks.solve owner_id={owner_id} task_id={task_id} "
                f"instructions_len={len(instructions)}"
            )

            store = Storage.get_instance()
            # Direct lookup, not a 1000-row page scanned in Python: the
            # old form reported "task not found" for anything past row
            # 1000 and for tasks the default filter excluded — a lookup
            # failure dressed up as a missing task.
            task = store.get_task_by_id(owner_id=owner_id, task_id=task_id)
            if task is None:
                # Emit a done event so the client clears its busy state.
                _notify({"type": "done", "result": {"task_missing": True}})
                return {"ok": False, "error": "task not found"}

            context = build_task_context(task, store, owner_id)
            user_email = os.environ.get("EMAIL_ADDRESS", "")
            user_name = user_email.split("@")[0] if user_email else "the user"

            client = make_llm_client(model=routed_model("MODEL_TASK_SOLVE"))
            system = SOLVE_SYSTEM_PROMPT.format(
                user_name=user_name,
                personal_data_section=get_personal_data_section(owner_id=owner_id),
                user_language_directive=get_user_language_directive(),
            )

            user_msg = (
                f"Solve this task. Use tools to research if needed,"
                f" then propose a concrete solution.\n\n{context}"
            )
            if instructions.strip():
                user_msg += f"\n\nUser instructions: {instructions}"
            messages = [{"role": "user", "content": user_msg}]

            executor = TaskExecutor(
                client,
                system,
                messages,
                store,
                owner_id,
                SOLVE_TOOLS,
            )
            _active_executor = executor
            # What this solve is working on, kept apart: the instruction the
            # human typed is theirs, the task's own text is an observation. A
            # memory write decided later in the loop needs that distinction and
            # cannot recover it from the concatenated prompt above.
            solve_context = solve_context_from_task(task, instructions)
            try:
                final: Dict[str, Any] = {}
                done_event: Dict[str, Any] = {}
                with revocable_turn(), solve_scope(solve_context):
                    async for event in executor.run():
                        if event["type"] == "done":
                            # Hold the done event back — we may decorate it
                            # with auto-reanalyze fields below before
                            # emitting, so the renderer can flip the task
                            # from open to closed in a single beat.
                            done_event = event
                            break
                        if event["type"] == "error":
                            _notify(event)
                            final = {"ok": False, "error": event["message"]}
                            break
                        _notify(event)

                    # Learn durable rules from any edits the user made to
                    # approval-gated sends. Fire-and-forget in a thread so it
                    # never delays the response; the function never raises.
                    # Spawned INSIDE the solve's turn on purpose: the task
                    # copies this context, so the learning's memory writes
                    # carry the turn's cancellation handle and ride this
                    # solve's interactive contract (mnemonic/entry.py).
                    corrections = list(getattr(executor, "corrections", []))
                    if corrections:
                        from zylch.services.correction_learning import (
                            learn_from_corrections,
                        )

                        bg = asyncio.create_task(
                            asyncio.to_thread(
                                learn_from_corrections, corrections, owner_id
                            )
                        )
                        _bg_tasks.add(bg)
                        bg.add_done_callback(_bg_tasks.discard)

                if done_event:
                    # Auto-reanalyze after a solve that mutated state
                    # (send_email, send_whatsapp, send_sms,
                    # update_memory, run_python). Without this, the
                    # task stays "open" until the next manual Update on
                    # the row OR the next global update.run — exactly
                    # the friction Mario hit when the assistant sent a
                    # reply via solve and the task list didn't flip.
                    # Read-only solves (search-only conversations) skip
                    # this to save the extra LLM call.
                    auto = await _maybe_reanalyze_after_solve(
                        executor=executor,
                        task_id=task_id,
                        owner_id=owner_id,
                    )
                    if auto is not None:
                        done_event = {
                            **done_event,
                            "result": {**done_event.get("result", {}), "auto_reanalyzed": auto},
                        }
                    _notify(done_event)
                    final = {"ok": True, "result": done_event["result"]}

                return final or {"ok": False, "error": "stream ended"}
            finally:
                _active_executor = None
    except asyncio.CancelledError:
        # Cancelled via `tasks.solve.cancel(task_id)` — either while
        # queued (lock acquire interrupted) or mid-run (CancelledError
        # propagated through the executor's awaits). Either way emit a
        # clean `done` event so the renderer flips busy → false.
        logger.debug(f"[rpc] tasks.solve cancelled task_id={task_id}")
        try:
            _notify({"type": "done", "result": {"cancelled": True}})
        except Exception:
            pass
        return {"ok": True, "result": {"cancelled": True}}
    finally:
        _solve_tasks.pop(task_id, None)


async def tasks_solve_approve(
    params: Dict[str, Any],
    notify: NotifyFn,
) -> Any:
    """tasks.solve.approve(tool_use_id, approved?, edited_input=None).

    ``approved`` defaults to False (a deny), so a caller that omits it
    still reaches the handler — the `?` records the default the code has
    always applied.
    """
    tool_use_id = params.get("tool_use_id")
    approved = bool(params.get("approved", False))
    edited_input = params.get("edited_input")
    if not tool_use_id:
        raise ValueError("tool_use_id is required")
    logger.debug(
        f"[rpc] tasks.solve.approve tool_use_id={tool_use_id} "
        f"approved={approved} has_edit={edited_input is not None}"
    )
    ex = _active_executor
    if ex is None:
        return {"ok": False, "error": "no active solve"}
    ok = await ex.approve(tool_use_id, approved, edited_input)
    return {"ok": bool(ok)}


async def tasks_solve_cancel(
    params: Dict[str, Any],
    notify: NotifyFn,
) -> Any:
    """tasks.solve.cancel(task_id?) — abort a solve.

    With `task_id` (new clients): cancels the asyncio Task running that
    solve. Works for both queued solves (interrupts the
    `await _solve_lock.acquire()`) and the active one (cancellation
    propagates into the executor's awaits, including any pending
    approval futures).

    Without `task_id` (back-compat with older renderers): cancels the
    active executor's pending approval futures only, matching the
    legacy single-solve semantics.
    """
    task_id = params.get("task_id")

    if task_id:
        task = _solve_tasks.get(task_id)
        if task is None:
            return {"ok": False, "error": "no solve for that task_id"}
        if not task.done():
            task.cancel()
        logger.debug(f"[rpc] tasks.solve.cancel task_id={task_id} → cancelled")
        return {"ok": True, "task_id": task_id}

    # Legacy path: cancel the active executor's pending approvals.
    ex = _active_executor
    if ex is None:
        return {"ok": False, "error": "no active solve"}
    cancelled = 0
    for fut in list(ex._pending.values()):
        if not fut.done():
            fut.set_exception(asyncio.CancelledError())
            cancelled += 1
    logger.debug(f"[rpc] tasks.solve.cancel cancelled_pending={cancelled}")
    return {"ok": True, "cancelled_pending": cancelled}


# ─── Chat ────────────────────────────────────────────────────


async def _admit_operator_reply(owner_id, draft, notify):
    from sqlalchemy import select
    from zylch.storage import database as db
    from zylch.storage.models import Email
    from zylch.services import task_assignment_evidence as evidence
    from zylch.services import task_assignment_identity as identity
    from zylch.services import task_assignment_mail as mail
    from zylch.services.operator_reply_origin import snapshot
    from zylch.services.task_assignment_types import AssignmentError, thread
    from zylch.rpc import task_assignments

    target = thread(draft.get('in_reply_to'))

    def source():
        actor, space, _ = evidence.admission()
        if owner_id != actor.mailbox:
            raise AssignmentError('Scheduled reply profile owner mismatch')
        scope = [Email.mailbox_id == mail.primary_id(owner_id)] if mail.copy_mode.get() else []
        with db.get_engine().connect() as conn:
            found = list(conn.execute(select(Email.__table__).where(
                Email.owner_id == actor.mailbox, Email.message_id_header == target, *scope,
            ).limit(2)).mappings())
        if len(found) != 1:
            raise AssignmentError('Exact scheduled reply original unavailable')
        original = dict(found[0])
        root = thread(draft.get('thread_id'))
        keys, _, known = mail.component(actor, root)
        members = [row for row in known if row['id'] == original['id']]
        if len(members) != 1 or mail.row_identity(members[0]) != mail.row_identity(original):
            raise AssignmentError('Scheduled reply original identity unavailable')
        refs = draft.get('references') or []
        refs = mail.references(' '.join(refs) if isinstance(refs, list) else refs)
        if not refs or refs[-1] != target or any(ref not in keys for ref in refs):
            raise AssignmentError('Scheduled reply headers must retain exact original')
        identity.recheck(actor, space)
        return actor, space, root, mail.row_identity(original)

    actor, space, root, original = await asyncio.to_thread(source)
    value = await task_assignments.project({'thread_key': root}, notify)
    if (not isinstance(value, dict) or type(value.get('version')) is not int
            or value['version'] != 1 or value.get('actor_uid') != actor.uid
            or value.get('source_owner_uid') != actor.uid or value.get('space_id') != space
            or value.get('thread_key') != root or value.get('complete') is not True
            or value.get('hold_auto_reply') is not False
            or value.get('state') not in {'normal', 'later-inbound'}):
        raise AssignmentError('Assignment authority holds the scheduled reply')
    for name in ('current_message_ids', 'covered_message_ids'):
        ids = value.get(name)
        if not isinstance(ids, list) or any(not isinstance(mid, str) for mid in ids):
            raise AssignmentError('Scheduled reply coverage unavailable')
        for mid in ids:
            thread(mid)
    if (target not in value['current_message_ids']
            or value['state'] == 'later-inbound' and target in value['covered_message_ids']):
        raise AssignmentError('Scheduled reply original is not current unanswered work')
    current_actor, current_space, current_root, current_original = await asyncio.to_thread(source)
    if (current_actor != actor or current_space != space or current_root != root
            or current_original != original):
        raise AssignmentError('Scheduled reply source changed during admission')
    await asyncio.to_thread(identity.recheck, actor, space)
    return {**snapshot(owner_id, draft), '_assignment': {
        'space_id': space, 'task': value.get('task'), 'route_digest': value['route_digest'],
        'authoritative_thread_key': value['authoritative_thread_key'],
        'component_thread_keys': value['component_thread_keys'],
        'source': original,
    }}


async def chat_send(params: Dict[str, Any], notify: NotifyFn) -> Any:
    """chat.send(message, conversation_history=[], conversation_id="general",
    context={}, mutation_policy?, policy_version?, history_mode?,
    history_handle?, history_revision?, assignment_thread_key?,
    assignment_policy_version?, operator_origin?, operator_origin_version?) -> ChatService result with managed binding fields.

    Destructive tools trigger `chat.pending_approval` notifications; the
    client must respond via `chat.approve` to resume.
    """
    from zylch.services import operator_reply_origin

    from zylch.qonto.logging import private_scope as private_chat_logs

    scheduled_origin = operator_reply_origin.validate(params)
    from zylch.services.chat_service import ChatService
    from zylch.services.request_policy import (
        READ_ONLY_POLICY,
        READ_ONLY_POLICY_VERSION,
        policy_scope,
    )

    from zylch.services.task_assignment_draft_policy import VERSION, scope as assignment_scope
    from zylch.services.task_assignment_types import AssignmentError, thread

    assignment_root = params.get("assignment_thread_key")
    if assignment_root is not None:
        thread(assignment_root)
        if params.get("assignment_policy_version") != VERSION:
            raise AssignmentError("Assignment draft policy version required", -32602)
    elif params.get("assignment_policy_version") is not None:
        raise AssignmentError("Assignment draft thread required", -32602)

    message = params.get("message")
    if not message:
        raise ValueError("message is required")
    conversation_history = params.get("conversation_history") or []
    conversation_id = str(params.get("conversation_id") or "general")
    req_context = params.get("context") or {}
    if not isinstance(req_context, dict):
        req_context = {}
    mutation_policy = params.get("mutation_policy")
    policy_version = params.get("policy_version")
    if mutation_policy is not None and mutation_policy != READ_ONLY_POLICY:
        raise ValueError(f"unsupported mutation_policy: {mutation_policy!r}")
    if mutation_policy == READ_ONLY_POLICY and policy_version != READ_ONLY_POLICY_VERSION:
        raise ValueError(
            f"read-only policy version {READ_ONLY_POLICY_VERSION} is required"
        )

    # This turn belongs to the client that asked for it: if that client
    # goes away, the turn goes with it rather than composing and
    # committing for nobody.
    register_socket_bound_task()

    # Concurrency guard per conversation_id
    existing = _active_chats.get(conversation_id)
    if existing is not None and not existing.done():
        raise ChatBusyError("chat busy, approve or decline pending action first")

    from zylch.qonto import history as finance_history

    admission_task = asyncio.current_task()
    _active_chats[conversation_id] = admission_task
    try:
        history_guard = await finance_history.admit(params)
    except BaseException:
        if _active_chats.get(conversation_id) is admission_task:
            _active_chats.pop(conversation_id, None)
        raise
    if history_guard is not None:
        conversation_history = history_guard.canonical_history

    owner_id = _owner_id()
    logger.debug(
        f"[rpc] chat.send owner_id={owner_id} "
        f"conversation_id={conversation_id} "
        f"message_len={len(message)} "
        f"history_len={len(conversation_history)} "
        f"has_context={bool(req_context)}"
    )

    # Optional context notification (confirms task scoping to the UI)
    task_id = req_context.get("task_id") if isinstance(req_context, dict) else None
    if task_id and history_guard is None:
        try:
            notify(
                "chat.context",
                {
                    "conversation_id": conversation_id,
                    "task_id": task_id,
                },
            )
        except Exception as e:
            logger.warning(f"[rpc] chat.context notify failed: {e}")

    async def approval_callback(
        tool_use_id: str,
        tool_name: str,
        tool_input: Dict[str, Any],
    ) -> tuple:
        # Returns (approved, edited_input | None). edited_input carries
        # any changes the user made to the draft in the approval card.
        # Session-level auto-approval: if the user previously picked
        # "Allow for session" on this tool in this conversation, skip the
        # prompt entirely. (Send tools never get a session grant — see
        # the renderer ApprovalCard — so this only fires for tools like
        # run_python where re-editing isn't a concern.)
        if _should_auto_approve(conversation_id, tool_name):
            logger.debug(
                f"[approval] auto-approved by session: tool={tool_name} " f"conv={conversation_id}"
            )
            return (True, None)

        loop = asyncio.get_event_loop()
        fut: asyncio.Future = loop.create_future()
        _pending_approvals[tool_use_id] = fut
        # Remember which conversation owns this tool_use so chat.approve
        # can attribute a session-mode grant to the right conversation.
        _approval_meta[tool_use_id] = (conversation_id, tool_name)
        preview = _approval_preview(tool_name, tool_input)
        try:
            input_keys = list((tool_input or {}).keys())
        except Exception:
            input_keys = []
        logger.debug(
            f"[rpc] chat.pending_approval conversation_id={conversation_id} "
            f"tool_use_id={tool_use_id} tool={tool_name} keys={input_keys}"
        )
        try:
            notify(
                "chat.pending_approval",
                {
                    "conversation_id": conversation_id,
                    "tool_use_id": tool_use_id,
                    "name": tool_name,
                    "input": tool_input,
                    "preview": preview,
                },
            )
        except Exception as e:
            logger.warning(f"[rpc] pending_approval notify failed: {e}")
        edited_input = None
        try:
            result = await asyncio.wait_for(fut, timeout=600)
            # chat_approve resolves the future with (approved, edited_input).
            if isinstance(result, tuple):
                approved = bool(result[0])
                edited_input = result[1] if len(result) > 1 else None
            else:
                approved = bool(result)
        except asyncio.TimeoutError:
            logger.warning(f"[rpc] approval timeout tool_use_id={tool_use_id}")
            if not fut.done():
                fut.cancel()
            approved = False
        except asyncio.CancelledError:
            # The turn was cancelled while parked here — its socket died,
            # or the client aborted. The card may still be on the
            # operator's screen, so leave a breadcrumb `chat.approve` can
            # answer with.
            logger.info(
                f"[rpc] chat turn cancelled while awaiting approval "
                f"tool_use_id={tool_use_id} tool={tool_name}"
            )
            _note_abandoned_approval(tool_use_id, tool_name)
            raise
        finally:
            _pending_approvals.pop(tool_use_id, None)
            _approval_meta.pop(tool_use_id, None)
        logger.debug(
            f"[approval] tool={tool_name} approved={approved} "
            f"edited={edited_input is not None}"
        )
        return (bool(approved), edited_input)

    # The turn scope, installed by the driver that owns the turn — the same
    # arrangement `tasks.solve` uses.
    #
    # The cancellation handle is built HERE rather than inside `_run`, because
    # `_run` is a Task with its own copied context: a handle installed in there
    # is invisible to the `except` below, which is the one place that learns the
    # turn was cancelled. The handle itself is shared by reference, so revoking
    # it from this frame reaches the decision wherever it is running.
    turn = Cancellation()

    async def _run():
        from contextlib import nullcontext
        from zylch.qonto.logging import progress_scope

        progress = (
            progress_scope(
                lambda payload: notify(
                    "chat.progress", {"conversation_id": conversation_id, **payload}
                )
            )
            if history_guard is not None
            else nullcontext()
        )
        with (
            finance_history.turn_scope(history_guard),
            progress,
            private_chat_logs() if mutation_policy == READ_ONLY_POLICY else nullcontext(),
            policy_scope(mutation_policy),
            assignment_scope(assignment_root),
            revocable_turn(turn),
            operator_reply_origin.scope(
                (lambda owner, draft: _admit_operator_reply(owner, draft, notify))
                if scheduled_origin else None
            ),
        ):
            service = ChatService()
            result = await service.process_message(
                user_message=message,
                user_id=owner_id,
                conversation_history=conversation_history,
                context=req_context,
                approval_callback=approval_callback,
            )
            if history_guard is not None:
                finance_history.check_before_disclosure()
                canonical = (
                    service.agent.get_history()
                    if service.agent is not None
                    else history_guard.canonical_history
                )
                result = finance_history.finish(history_guard, canonical, result)
            return result

    task = asyncio.create_task(_run())
    _active_chats[conversation_id] = task
    try:
        result = await task
    except asyncio.CancelledError:
        # The socket died, or the client aborted. A memory decision may still be
        # on a worker thread holding this turn's grant, and that grant holds this
        # handle by reference — so revoking it here stops the thread's next paid
        # call even though `_run`'s context is already gone.
        turn.cancel("the chat turn was cancelled")
        raise
    finally:
        finance_history.abort(history_guard)
        if _active_chats.get(conversation_id) is task:
            _active_chats.pop(conversation_id, None)

    finance_history.check_delivery(history_guard)
    logger.debug("[rpc] chat.send -> result keys=%s", list(result.keys()))
    return result


async def system_capabilities(params: Dict[str, Any], notify: NotifyFn) -> Any:
    """system.capabilities() -> protocol capabilities supported by this engine."""
    from zylch.services.request_policy import READ_ONLY_POLICY_VERSION

    from zylch.workflows.resources import list_workflows

    return {"observability": 1, "private_workflows": 1, "workflow_selection_method": "workflows.suggest", "workflows": list_workflows(), "chat_read_only_policy": READ_ONLY_POLICY_VERSION, "chat_history_binding": 1, "assignment_draft_policy": 1, "operator_reply_provenance": 1, "stripe": 1, "stripe_payment_method_links": 1, "stripe_payment_links": 1, "mailbox_drafts": 1, "mailbox_reply": 1, "scheduled_copy_reads": 1, "scheduled_projection_parallelism": 4, "scheduled_colleague_answers": 1, "scheduled_missing_source_hold": 1, "person_reply": 1, "memory_list": 1}


async def chat_approve(params: Dict[str, Any], notify: NotifyFn) -> Any:
    """chat.approve(tool_use_id, mode?, approved?, edited_input?) -> {ok: true}.

    Three modes:
      - "once"    -> approve only this single tool call (default).
      - "session" -> approve this call AND auto-approve future calls to
                     the same tool_name within the same conversation.
      - "deny"    -> reject this single tool call.

    Back-compat: if `mode` is absent, the legacy `approved: bool` is
    honored (`true` -> "once", `false` -> "deny").

    Unknown tool_use_id -> ValueError (maps to JSON-RPC -32602 via
    server's INVALID_PARAMS handling).
    """
    tool_use_id = params.get("tool_use_id")
    if not tool_use_id:
        raise ValueError("tool_use_id is required")

    # Optional edited tool input from the approval card (e.g. a corrected
    # WhatsApp / email body). Applied by the agent before the tool runs.
    edited_input = params.get("edited_input")
    if edited_input is not None and not isinstance(edited_input, dict):
        edited_input = None

    mode = params.get("mode")
    if mode is None:
        # Legacy path: `approved: bool`.
        mode = "once" if bool(params.get("approved", False)) else "deny"
    if mode not in ("once", "session", "deny"):
        err = ValueError(f"invalid mode: {mode!r} (expected once|session|deny)")
        err.code = -32602  # type: ignore[attr-defined]
        raise err

    approved = mode in ("once", "session")
    logger.debug(
        f"[rpc] chat.approve tool_use_id={tool_use_id} mode={mode} " f"approved={approved}"
    )

    fut = _pending_approvals.pop(tool_use_id, None)
    meta = _approval_meta.pop(tool_use_id, None)
    if fut is None:
        abandoned = _abandoned_approvals.pop(tool_use_id, None)
        if abandoned is not None:
            # The card is real; the turn behind it is not. Say so — a
            # bare "unknown tool_use_id" reads like a bug and leaves the
            # operator unsure whether the mail went out.
            message = (
                f"the turn that asked to run {abandoned} is no longer running "
                f"(its connection dropped, or it was cancelled), so nothing was "
                f"done and nothing was sent. Ask again to get a fresh approval."
            )
        else:
            message = (
                f"no pending approval for tool_use_id={tool_use_id} — it was "
                f"already answered, it timed out, or its turn is gone. Nothing "
                f"was sent."
            )
        err = ValueError(message)
        err.code = -32602  # type: ignore[attr-defined]
        raise err

    if mode == "session" and meta is not None:
        conv_id, tool_name = meta
        allowed = _session_auto_approvals.setdefault(conv_id, set())
        allowed.add(tool_name)
        logger.debug(f"[approval] session-approval added: conv={conv_id} " f"tool={tool_name}")

    if not fut.done():
        # Only forward edits when actually approving — a deny carries no
        # input.
        fut.set_result((approved, edited_input if approved else None))
    return {"ok": True}


# ─── Update ──────────────────────────────────────────────────


def _task_change_key(task: Dict[str, Any]) -> str:
    """Return the field used to detect whether an open task was touched by
    the pipeline. `TaskItem` has no `updated_at` column; `analyzed_at`
    is rewritten each time the analyzer revisits a thread, so it is
    the de-facto 'last changed' marker.
    """
    return str(task.get("analyzed_at") or "")


def _pending_email_counts(owner_id: str) -> Dict[str, int]:
    """The email counts the ETA is built from, over the owner's active mailboxes.

    ``pending_*`` count only the first stored copy of a message held by
    several mailboxes (the copy the pickers will process); ``total`` is
    every row in an active mailbox, for first-sync detection.
    """
    from sqlalchemy import or_

    from zylch.services.preparation import analyze_since
    from zylch.storage.database import get_session
    from zylch.storage.models import Email
    from zylch.storage.storage import Storage

    active = Storage.active_mailbox_filter(owner_id)
    first_copy = Storage.first_copy_filter(owner_id)
    since = analyze_since(owner_id)
    with get_session() as session:
        pending = session.query(Email).filter(Email.owner_id == owner_id, active, first_copy)
        if since:
            pending = pending.filter(Email.date >= since)
        return {
            "pending_memory": pending.filter(Email.memory_processed_at.is_(None)).count(),
            "pending_tasks": pending.filter(Email.task_processed_at.is_(None)).count(),
            "pending_any": pending.filter(
                or_(Email.memory_processed_at.is_(None), Email.task_processed_at.is_(None))
            ).count(),
            "total": session.query(Email).filter(Email.owner_id == owner_id, active).count(),
        }


def _estimate_update_eta(store, owner_id: str) -> str:
    """Rough human-readable ETA for update.run.

    Three big cost centres dominate wall clock:
    - Memory extraction: ~2-3s per pending email + WhatsApp message
      (LLM-bound, batched but serial inside the worker).
    - Task detection: ~2-3s per pending email (separate LLM call).
    - The three task sweeps (F4 reanalyze + F8 dedup + F9 topic dedup):
      F4 up to ~30s (10 reanalyze calls × ~3s), F8 ~20s when there are
      duplicates to cluster, F9 ~25s on profiles with ≥ 4 open tasks
      (one Opus pass over the whole open list).

    The previous estimator counted only pending emails and reported
    "under 1 minute" on profiles with no pending emails — which is
    wildly wrong on a profile with 50+ open tasks that the sweeps still
    have to grind through. Now we sum all three centres and add a
    first-sync bump when the email table is empty.
    """
    try:
        counts = _pending_email_counts(owner_id)
    except Exception as e:
        logger.warning(f"[rpc] update ETA calc failed: {e}")
        return "unknown"
    pending_mem = counts["pending_memory"]
    pending_tasks = counts["pending_tasks"]
    pending_any = counts["pending_any"]
    total = counts["total"]

    # Open task count drives F4 + F8 + F9 sweep cost. The sweeps run
    # even when no new emails arrived — this is exactly the case where
    # the old estimator under-reported.
    try:
        open_tasks = len(
            store.get_task_items(owner_id=owner_id, action_required=True, limit=10000)
        )
    except Exception:
        open_tasks = 0

    # Pending WhatsApp messages — same memory-extraction cost as emails.
    try:
        pending_wa = len(store.get_unprocessed_whatsapp_messages(owner_id))
    except Exception:
        pending_wa = 0

    first_run_bump = 0
    if total == 0:
        # First run: IMAP will pull ~60 days. Assume ~25 emails/day,
        # which is a typical business inbox shape.
        first_run_bump = 1500

    # Per-item LLM cost averaged across cache hits and misses.
    secs = 0
    secs += (pending_mem + pending_wa) * 3  # memory extraction
    secs += pending_tasks * 3  # task detection
    secs += min(open_tasks, 10) * 3  # F4 reanalyze (capped)
    secs += 20 if open_tasks >= 2 else 0  # F8 dedup arbiter
    secs += 25 if open_tasks >= 4 else 0  # F9 topic dedup (Opus)
    secs += first_run_bump * 3  # first-sync proxy
    secs += 20  # IMAP + WA sync + summary overhead

    if pending_any == 0 and open_tasks == 0 and first_run_bump == 0:
        # Truly nothing to do — IMAP fetch + finalisation only.
        return "under 1 minute"
    if secs < 60:
        return "under 1 minute"
    if secs < 2 * 60:
        return "1-2 minutes"
    if secs < 5 * 60:
        return "2-5 minutes"
    if secs < 15 * 60:
        return "5-15 minutes"
    if secs < 30 * 60:
        return "15-30 minutes"
    if secs < 60 * 60:
        return "30-60 minutes"
    if secs < 2 * 60 * 60:
        return "1-2 hours"
    return "2+ hours (first sync — grab a coffee)"


def _truncate(s: Any, n: int) -> str:
    s = "" if s is None else str(s)
    if len(s) <= n:
        return s
    return s[: n - 1].rstrip() + "…"


def _format_task_line(task: Dict[str, Any]) -> str:
    """One bullet: **Contact**: reason (id prefix)."""
    contact = task.get("contact_name") or task.get("contact_email") or "(unknown)"
    reason = _truncate(task.get("reason") or task.get("suggested_action") or "", 200)
    task_id = str(task.get("id") or "")
    id_prefix = task_id[:8] if task_id else ""
    suffix = f" ({id_prefix})" if id_prefix else ""
    return f"- **{contact}**: {reason}{suffix}"


def build_update_diff_summary(
    before_open: Dict[str, str],
    after_open_by_id: Dict[str, Dict[str, Any]],
    closed_after: Dict[str, Dict[str, Any]],
) -> Dict[str, Any]:
    """Build the markdown summary + machine-readable diff for `update.run`.

    Args:
        before_open: {task_id: analyzed_at_iso} of tasks open BEFORE the
            pipeline ran.
        after_open_by_id: {task_id: task_dict} of tasks still open AFTER
            the pipeline.
        closed_after: {task_id: task_dict} of tasks that were in
            `before_open` but are now completed.

    Returns:
        {"summary": markdown, "updated_tasks": {"created": [...],
         "closed": [...], "updated": [...]}}
    """
    before_ids = set(before_open.keys())
    after_ids = set(after_open_by_id.keys())

    created_ids = sorted(after_ids - before_ids)
    closed_ids = sorted(closed_after.keys())
    updated_ids = sorted(
        tid
        for tid in (before_ids & after_ids)
        if _task_change_key(after_open_by_id[tid]) != before_open.get(tid, "")
    )

    created_tasks = [after_open_by_id[tid] for tid in created_ids]
    closed_tasks = [closed_after[tid] for tid in closed_ids]
    updated_tasks = [after_open_by_id[tid] for tid in updated_ids]

    if not created_ids and not closed_ids and not updated_ids:
        summary = "**Update complete**\n\nNo changes this run."
    else:
        parts: list[str] = ["**Update complete**"]
        if created_tasks:
            parts.append("")
            parts.append(f"🆕 Created ({len(created_tasks)}):")
            parts.extend(_format_task_line(t) for t in created_tasks)
        if closed_tasks:
            parts.append("")
            parts.append(f"✅ Closed ({len(closed_tasks)}):")
            parts.extend(_format_task_line(t) for t in closed_tasks)
        if updated_tasks:
            parts.append("")
            parts.append(f"✏️ Updated ({len(updated_tasks)}):")
            parts.extend(_format_task_line(t) for t in updated_tasks)
        summary = "\n".join(parts)

    return {
        "summary": summary,
        "updated_tasks": {
            "created": created_ids,
            "closed": closed_ids,
            "updated": updated_ids,
        },
    }


async def update_run(params: Dict[str, Any], notify: NotifyFn) -> Any:
    """update.run() -> pipeline result with a DIFF summary.

    Mirrors the CLI `zylch update` path: calls
    `process_pipeline.handle_process([], config, owner_id)`, but
    replaces the inner "dump every open task" summary with a diff of
    THIS run (tasks created / closed / updated since we started).

    Emits coarse `update.progress` notifications at start (0%) and end
    (100%).

    Return shape:
        {
            "success": True,
            "busy": False,
            "summary": "<markdown diff>",
            "updated_tasks": {"created": [...], "closed": [...],
                              "updated": [...]},
        }

    `busy` is True — with `success` False and an empty diff — when the
    pipeline's single-flight guard refused this call because a run was
    already in flight (typically the headless auto-update tick). The
    caller asked for a fresh pass and one is already producing it;
    nothing here ran, and saying so beats reporting "no changes".
    """
    from zylch.services.process_pipeline import PIPELINE_BUSY_MESSAGE, handle_process
    from zylch.storage.database import get_session
    from zylch.storage.models import TaskItem
    from zylch.storage.storage import Storage
    from zylch.tools.config import ToolConfig

    owner_id = _owner_id()
    logger.debug(f"[rpc] update.run owner_id={owner_id}")

    email_addr = os.environ.get("EMAIL_ADDRESS", "")
    email_pass = os.environ.get("EMAIL_PASSWORD", "")
    if not email_addr or not email_pass:
        raise RuntimeError("Email not configured for this profile — run `zylch init`.")

    def _emit(pct: int, message: str, eta: Optional[str] = None) -> None:
        payload: Dict[str, Any] = {"pct": int(pct), "message": str(message)}
        if eta:
            payload["eta"] = str(eta)
        try:
            notify("update.progress", payload)
        except Exception as e:
            logger.warning(f"[rpc] update.progress notify failed: {e}")

    store = Storage.get_instance()

    # ── Snapshot BEFORE ──────────────────────────────────────
    # Map {task_id: analyzed_at} of currently-open tasks. We use
    # `analyzed_at` as the change-marker because `TaskItem` has no
    # `updated_at` column and `analyzed_at` is rewritten on every
    # re-analysis of the underlying thread.
    try:
        before_tasks = store.get_task_items(owner_id=owner_id, limit=10000)
        before_open: Dict[str, str] = {
            str(t.get("id")): _task_change_key(t) for t in before_tasks if t.get("id")
        }
    except Exception as e:
        logger.warning(f"[rpc] update.run: before-snapshot failed, diff will be empty: {e}")
        before_open = {}

    # Initial ETA. Factors in pending memory + pending tasks + open-task
    # sweep cost (F4/F8/F9) + first-sync proxy. Re-emitted at each
    # pipeline stage boundary with a tightened estimate from the worker.
    eta_text = _estimate_update_eta(store, owner_id)
    _emit(0, "Starting full pipeline…", eta_text)

    # Pipeline-side progress callback. Runs on the worker thread; the
    # JSON-RPC writer is thread-safe (see server.py `_stdout_lock`),
    # so we can call notify directly from here.
    def _pipeline_progress(pct: int, msg: str, eta: Optional[str]) -> None:
        _emit(pct, msg, eta)

    # Per-stage failures are collected here instead of being swallowed:
    # the pipeline appends {stage, error} for every stage that failed, so
    # we can surface a decent message rather than the old false "Update
    # complete / No changes" when (e.g.) the IMAP sync threw.
    pipeline_errors: list = []

    # Run the pipeline in a worker thread with its own event loop. The
    # pipeline is declared async but internally does blocking work
    # (IMAP, SQLAlchemy sync, FTS) that would otherwise starve the
    # RPC server's main loop — meaning settings.schema, tasks.list,
    # etc. can't respond for the 2+ minutes update.run takes. With
    # to_thread the main loop stays free. process_pipeline.console now
    # writes to stderr, so we no longer need to swap sys.stdout.
    try:
        config = ToolConfig.from_settings()
        # The inner summary is the full open-tasks dump, which the diff
        # below replaces — EXCEPT for the one value that is not a
        # summary at all: the single-flight sentinel, which says this
        # call never ran the pipeline.
        pipeline_result = await asyncio.to_thread(
            asyncio.run,
            handle_process(
                [], config, owner_id, progress=_pipeline_progress, errors_out=pipeline_errors
            ),
        )
        if pipeline_result == PIPELINE_BUSY_MESSAGE:
            logger.info("[rpc] update.run refused — a pipeline run is already in flight")
            _emit(100, "Already running")
            return {
                "success": False,
                "busy": True,
                "summary": PIPELINE_BUSY_MESSAGE,
                "errors": [],
                "updated_tasks": {"created": [], "closed": [], "updated": []},
            }
    except Exception as e:
        # Unexpected crash outside the per-stage guards: treat it as a
        # fatal pipeline error and surface it below, rather than raising a
        # raw JSON-RPC error the renderer would show verbatim.
        logger.exception("[rpc] update.run failed")
        pipeline_errors.append({"stage": "pipeline", "error": e})

    # ── Snapshot AFTER ───────────────────────────────────────
    try:
        after_tasks = store.get_task_items(owner_id=owner_id, limit=10000)
        after_open_by_id: Dict[str, Dict[str, Any]] = {
            str(t.get("id")): t for t in after_tasks if t.get("id")
        }
    except Exception as e:
        logger.warning(f"[rpc] update.run: after-snapshot failed: {e}")
        after_open_by_id = {}

    # Tasks that were open before but no longer appear in the open list
    # — either completed or hard-deleted. Fetch those rows directly so
    # we can present their contact/reason in the "Closed" section.
    closed_after: Dict[str, Dict[str, Any]] = {}
    missing_from_after = [tid for tid in before_open if tid not in after_open_by_id]
    if missing_from_after:
        try:
            with get_session() as session:
                rows = (
                    session.query(TaskItem)
                    .filter(
                        ordinary_tasks(owner_id),
                        TaskItem.id.in_(missing_from_after),
                        TaskItem.completed_at.isnot(None),
                    )
                    .all()
                )
                for r in rows:
                    d = r.to_dict()
                    tid = str(d.get("id") or "")
                    if tid:
                        closed_after[tid] = d
        except Exception as e:
            logger.warning(f"[rpc] update.run: closed-lookup failed: {e}")

    diff = build_update_diff_summary(before_open, after_open_by_id, closed_after)

    # Turn any collected stage failures into clear, structured messages.
    from zylch.services.error_messages import humanize_entry

    humanized = [humanize_entry(item) for item in pipeline_errors]
    fatal = [h for h in humanized if h.get("severity") == "error"]

    logger.debug(
        "[rpc] update.run -> diff created=%d closed=%d updated=%d errors=%d (fatal=%d)",
        len(diff["updated_tasks"]["created"]),
        len(diff["updated_tasks"]["closed"]),
        len(diff["updated_tasks"]["updated"]),
        len(humanized),
        len(fatal),
    )

    if fatal:
        lead = fatal[0]
        _emit(100, lead["title"])
        summary = f"**Update failed**\n\n{lead['title']}\n\n{lead['detail']}"
        if lead.get("action"):
            summary += f"\n\n→ {lead['action']}"
        return {
            "success": False,
            "busy": False,
            "summary": summary,
            "errors": humanized,
            "updated_tasks": diff["updated_tasks"],
        }

    _emit(100, "Done")
    return {
        "success": True,
        "busy": False,
        "summary": diff["summary"],
        "errors": humanized,  # non-fatal warnings only (e.g. WhatsApp), if any
        "updated_tasks": diff["updated_tasks"],
    }


# ─── Narration ───────────────────────────────────────────────


async def narration_summarize(
    params: Dict[str, Any],
    notify: NotifyFn,
) -> Any:
    """narration.summarize(lines?, context="") -> {"text": str}.

    Summarizes recent sidecar stderr lines into a short first-person
    Italian sentence using Haiku, for display while a chat.send is
    in flight. Never raises; returns {"text": ""} on any failure —
    including the no-`lines` call, which is why `lines` is optional.
    """
    import re

    from zylch.qonto.history import reject_known_evidence

    reject_known_evidence(params)
    lines = params.get("lines") or []
    context = params.get("context") or ""
    if not isinstance(lines, list) or not lines:
        return {"text": ""}

    # Layer 1 — pre-filter locally: drop init/startup/technical log lines
    # before paying for a Haiku call. These produce narrations like "Sto
    # inizializzando il client LLM…" which are noise to the user.
    init_patterns = [
        re.compile(r"initiali[sz]ing", re.IGNORECASE),
        re.compile(r"\bstart(?:ing|up)\b", re.IGNORECASE),
        re.compile(r"connect(?:ing|ed)\s+to", re.IGNORECASE),
        re.compile(r"loading\s+model", re.IGNORECASE),
        re.compile(r"spawn(?:ed|ing)", re.IGNORECASE),
        re.compile(r"asyncio\."),
        re.compile(r"\[rpc\]\s+server\s+(?:start|listening)", re.IGNORECASE),
        re.compile(r"\bPRAGMA\b"),
        re.compile(r"\bSELECT\s"),
        re.compile(r"__init__"),
    ]

    ansi = re.compile(r"\x1b\[[0-9;]*m")
    cleaned = []
    for ln in lines[-20:]:
        s = ansi.sub("", str(ln)).strip()
        if not s:
            continue
        if " DEBUG " in s:
            continue
        if any(p.search(s) for p in init_patterns):
            continue
        cleaned.append(s[:300])
    if not cleaned:
        return {"text": ""}

    joined = "\n".join(cleaned)
    # Layer 2 — tighter Haiku prompt: explicitly tell the model to ignore
    # any remaining setup/SQL/startup noise and only narrate user-visible
    # actions.
    system = (
        "Riassumi in una singola frase in italiano, in prima persona, "
        "al presente, max 80 caratteri, cosa Zylch sta facendo adesso "
        "in base alle righe di log fornite. Parla come Zylch stesso "
        "('Sto scaricando…', 'Sto cercando…', 'Sto componendo l'email…')."
        " Ignora righe di log di inizializzazione, startup, loading, "
        "connessione, query SQL interne. Concentrati SOLO su azioni "
        "concrete che l'utente può capire: scaricare, cercare, inviare, "
        "leggere, firmare. Se le righe contengono solo setup tecnico, "
        "rispondi con 'Sto pensando alla tua richiesta.' (esatto). "
        " Se vedi un errore o warning importante, dillo in modo empatico "
        "e breve. Se non c'è niente di significativo, rispondi con una "
        "stringa vuota. Non aggiungere virgolette, prefissi, o spiegazioni."
    )
    if context:
        user = f"Contesto utente: {context[:200]}\n\n" f"Ultime righe di log:\n{joined}"
    else:
        user = f"Ultime righe di log:\n{joined}"

    try:
        from zylch.llm import routed_model, try_make_llm_client

        # Narration is a "nice to have" — silently skip if no LLM is
        # configured rather than surfacing an error toast.
        client = try_make_llm_client(model=routed_model("MODEL_NARRATION"))
        if client is None:
            return {"text": ""}

        resp = await asyncio.to_thread(
            client.create_message_sync,
            messages=[{"role": "user", "content": user}],
            system=system,
            max_tokens=60,
        )
        text = ""
        if resp.content:
            blk = resp.content[0]
            text = getattr(blk, "text", "") or ""
        text = text.strip().strip("\"'").strip()
        logger.debug(f"[rpc] narration.summarize -> {text!r}")
        return {"text": text}
    except Exception as e:
        from zylch.llm.role_pause import narration_failed

        return narration_failed("summarize", e, logger)


# ─── Emails ──────────────────────────────────────────────────


async def emails_list_by_thread(
    params: Dict[str, Any],
    notify: NotifyFn,
) -> Any:
    """emails.list_by_thread(thread_id, operator_origin?, operator_origin_version?) -> {"emails": [...]}.

    Returns the full thread in chronological order (date ASC) with a
    provider-uniform shape; each row carries `mailbox_id`,
    `mailbox_address`, `original_message_id` and `pec_markers` (the last
    two non-null only on PEC rows). Dispatch:
      - provider == 'imap'      -> local DB (Email table)
      - provider == 'google'    -> GmailClient.threads.get (not available
                                    in standalone repo; returns error)
      - provider == 'microsoft' -> not implemented
    """
    from zylch.api.token_storage import get_email, get_provider
    from zylch.storage.storage import Storage
    from zylch.workers.thread_presenter import strip_quoted

    from zylch.services.operator_reply_origin import validate
    marked = validate(params)
    thread_id = params.get("thread_id")
    if not thread_id:
        raise ValueError("thread_id is required")

    owner_id = _owner_id()
    provider = get_provider(owner_id)
    user_email = (get_email(owner_id) or "").lower()
    # Ours = the primary plus the active mailboxes' addresses (verified by
    # their connections); declared aliases are not, exactly as
    # `emails.needs_reply` reads it (D2), so the two never disagree.
    from zylch.email.identity import verified_user_addresses, colleague_addresses

    colleagues = colleague_addresses()
    user_set = set(verified_user_addresses(owner_id))
    if user_email:
        user_set.add(user_email)
    logger.debug(
        f"[rpc] emails.list_by_thread owner_id={owner_id} "
        f"provider={provider} thread_id={thread_id}"
    )

    if provider == "imap":
        from zylch.email.mailboxes import for_owner

        store = Storage.get_instance()
        if marked:
            from zylch.services.task_assignment_mail import scheduled_thread_rows
            rows, _ = await asyncio.to_thread(scheduled_thread_rows, owner_id, thread_id)
        else:
            rows = store.get_thread_emails(owner_id=owner_id, thread_id=thread_id)
        addresses = {m.id: m.address for m in for_owner(owner_id, include_removed=True)}
        out = []
        for r in rows:
            from_email = (r.get("from_email") or "").strip()
            date_val = r.get("date")
            # `to_dict()` isoformats datetime columns.
            date_iso = date_val if isinstance(date_val, str) else ""
            body_raw = r.get("body_plain") or ""
            body_clean = strip_quoted(body_raw, cap=None) if body_raw else ""
            # HTML body is returned raw: strip_quoted is a plain-text
            # heuristic and would mangle tags. The renderer sandboxes
            # the HTML inside an <iframe sandbox=""> so untrusted markup
            # can't execute scripts or navigate the host.
            body_html_raw = r.get("body_html") or ""
            # Attachment metadata persisted by IMAPClient at sync time
            # (see imap_client._extract_attachment_filenames). JSON column
            # may come back as a list or, on legacy rows, a JSON-encoded
            # string — normalize both.
            raw_attach = r.get("attachment_filenames")
            if isinstance(raw_attach, list):
                attach_names = [str(n) for n in raw_attach if n]
            elif isinstance(raw_attach, str) and raw_attach.strip():
                try:
                    import json as _json

                    decoded = _json.loads(raw_attach)
                    attach_names = (
                        [str(n) for n in decoded if n] if isinstance(decoded, list) else []
                    )
                except Exception:
                    attach_names = []
            else:
                attach_names = []
            out.append(
                {
                    "id": r.get("id") or "",
                    "message_id_header": r.get("message_id_header"),
                    "from_email": from_email,
                    "from_name": r.get("from_name") or "",
                    "to_email": r.get("to_email") or "",
                    "cc_email": r.get("cc_email") or "",
                    "date": date_iso,
                    "subject": r.get("subject") or "",
                    "body_plain": body_clean,
                    "body_html": body_html_raw,
                    "is_auto_reply": bool(r.get("is_auto_reply")),
                    "is_user_sent": from_email.lower() in user_set,
                    **({"is_colleague": True} if from_email.lower() in colleagues else {}),
                    "has_attachments": bool(r.get("has_attachments")) or bool(attach_names),
                    "attachment_filenames": attach_names,
                    # The mailbox this copy came from, and the PEC original
                    # behind an envelope (both None-safe, additive).
                    "mailbox_id": r.get("mailbox_id"),
                    "mailbox_address": addresses.get(r.get("mailbox_id")),
                    "original_message_id": r.get("original_message_id"),
                    "pec_markers": r.get("pec_markers"),
                }
            )
        logger.debug(
            f"[rpc] emails.list_by_thread -> {len(out)} emails " f"(thread_id={thread_id})"
        )
        return {"emails": out}

    if provider == "google":
        # No GmailClient module exists in the standalone repo — every
        # `from zylch.tools.gmail import GmailClient` is a broken import.
        err = ValueError("Google provider: GmailClient not available in standalone build")
        err.code = -32000  # type: ignore[attr-defined]
        raise err

    if provider == "microsoft":
        err = ValueError("Microsoft provider not implemented yet for this call")
        err.code = -32000  # type: ignore[attr-defined]
        raise err

    err = ValueError(f"Unknown provider: {provider!r}")
    err.code = -32000  # type: ignore[attr-defined]
    raise err


async def emails_list_inbox(
    params: Dict[str, Any],
    notify: NotifyFn,
) -> Any:
    """emails.list_inbox(limit=50, offset=0, mailbox_id?) -> {"threads": [...]}.

    Returns thread summaries for the desktop Email tab's Inbox. See
    `Storage.list_inbox_threads` for the precise grouping/filtering
    rules. Each thread dict carries the latest message's metadata plus
    `pinned`, `unread`, `message_count` and `mailbox_ids` (the mailboxes
    holding rows of the thread). `mailbox_id` restricts the rows to one
    mailbox: the threads as that mailbox sees them.
    """
    from zylch.api.token_storage import get_email
    from zylch.storage.storage import Storage

    limit = int(params.get("limit", 50))
    offset = int(params.get("offset", 0))
    owner_id = _owner_id()
    user_email = (get_email(owner_id) or "").lower()
    logger.debug(
        f"[rpc] emails.list_inbox owner_id={owner_id} "
        f"limit={limit} offset={offset} user_email={'present' if user_email else 'absent'}"
    )
    store = Storage.get_instance()
    threads = store.list_inbox_threads(
        owner_id=owner_id,
        user_email=user_email,
        limit=limit,
        offset=offset,
        mailbox_id=str(params.get("mailbox_id") or "") or None,
    )
    logger.debug(f"[rpc] emails.list_inbox -> {len(threads)} threads")
    return {"threads": threads}


async def emails_list_sent(
    params: Dict[str, Any],
    notify: NotifyFn,
) -> Any:
    """emails.list_sent(limit=50, offset=0, mailbox_id?) -> {"threads": [...]}.

    Symmetric to `emails.list_inbox` but filters for threads whose
    latest email was sent from any address the user writes from (the
    primary, declared aliases, active mailboxes). `mailbox_id` restricts
    the rows to one mailbox; summaries carry `mailbox_ids`.
    """
    from zylch.api.token_storage import get_email
    from zylch.storage.storage import Storage

    limit = int(params.get("limit", 50))
    offset = int(params.get("offset", 0))
    owner_id = _owner_id()
    user_email = (get_email(owner_id) or "").lower()
    logger.debug(
        f"[rpc] emails.list_sent owner_id={owner_id} "
        f"limit={limit} offset={offset} user_email={'present' if user_email else 'absent'}"
    )
    store = Storage.get_instance()
    threads = store.list_sent_threads(
        owner_id=owner_id,
        user_email=user_email,
        limit=limit,
        offset=offset,
        mailbox_id=str(params.get("mailbox_id") or "") or None,
    )
    logger.debug(f"[rpc] emails.list_sent -> {len(threads)} threads")
    return {"threads": threads}


async def emails_search(
    params: Dict[str, Any],
    notify: NotifyFn,
) -> Any:
    """emails.search(query?, folder='inbox', limit=50, offset=0, mailbox_id?) -> {"threads": [...]}.

    Gmail-style query language. Supported operators:
    ``from:`` / ``to:`` / ``cc:`` / ``subject:`` / ``body:``,
    ``has:attachment``, ``is:unread|read|pinned|auto``,
    ``before:YYYY-MM-DD`` / ``after:YYYY-MM-DD``,
    ``older_than:Nd|w|m|y`` / ``newer_than:…``, ``filename:``.
    Bare terms match in subject/body/snippet/from. Prefix with ``-`` to
    negate. ``folder`` is ``inbox`` / ``sent`` / ``all``.

    ``query`` is optional: an absent or empty query is an unfiltered
    browse of ``folder``, which is what the renderer's "clear search"
    already sends. ``mailbox_id`` restricts the rows to one mailbox;
    summaries carry ``mailbox_ids``.
    """
    from zylch.api.token_storage import get_email
    from zylch.storage.storage import Storage

    query = str(params.get("query", "") or "")
    folder = str(params.get("folder", "inbox") or "inbox").lower()
    if folder not in ("inbox", "sent", "all"):
        folder = "inbox"
    limit = int(params.get("limit", 50))
    offset = int(params.get("offset", 0))
    owner_id = _owner_id()
    user_email = (get_email(owner_id) or "").lower()
    logger.debug(
        f"[rpc] emails.search owner_id={owner_id} folder={folder} "
        f"limit={limit} offset={offset} query_len={len(query)} "
        f"user_email={'present' if user_email else 'absent'}"
    )
    store = Storage.get_instance()
    threads = store.search_threads(
        owner_id=owner_id,
        user_email=user_email,
        query=query,
        folder=folder,
        limit=limit,
        offset=offset,
        mailbox_id=str(params.get("mailbox_id") or "") or None,
    )
    logger.debug(f"[rpc] emails.search -> {len(threads)} threads")
    return {"threads": threads}


async def emails_pin(
    params: Dict[str, Any],
    notify: NotifyFn,
) -> Any:
    """emails.pin(thread_id, pinned: bool) -> {ok, affected}.

    Pin is a thread-level flag stored on every row of the thread via
    `pinned_at`. `affected` is the number of rows whose pinned_at
    actually changed — re-pinning an already pinned thread returns 0.
    """
    from zylch.storage.storage import Storage

    thread_id = params.get("thread_id")
    if not thread_id:
        raise ValueError("thread_id is required")
    if "pinned" not in params:
        raise ValueError("pinned is required")
    pinned = bool(params.get("pinned"))

    owner_id = _owner_id()
    logger.debug(f"[rpc] emails.pin owner_id={owner_id} thread_id={thread_id} pinned={pinned}")
    store = Storage.get_instance()
    affected = store.set_thread_pinned(owner_id=owner_id, thread_id=thread_id, pinned=pinned)
    logger.debug(f"[rpc] emails.pin -> affected={affected}")
    return {"ok": True, "affected": int(affected)}


async def emails_mark_read(
    params: Dict[str, Any],
    notify: NotifyFn,
) -> Any:
    """emails.mark_read(thread_id) -> {ok, affected}.

    Sets `read_at = now()` on every row of the thread that doesn't
    already have one. Idempotent; fire-and-forget from the renderer
    when the user opens a thread.
    """
    from zylch.storage.storage import Storage

    thread_id = params.get("thread_id")
    if not thread_id:
        raise ValueError("thread_id is required")

    owner_id = _owner_id()
    logger.debug(f"[rpc] emails.mark_read owner_id={owner_id} thread_id={thread_id}")
    store = Storage.get_instance()
    affected = store.mark_thread_read(owner_id=owner_id, thread_id=thread_id)
    logger.debug(f"[rpc] emails.mark_read -> affected={affected}")
    return {"ok": True, "affected": int(affected)}


async def narration_predict(
    params: Dict[str, Any],
    notify: NotifyFn,
) -> Any:
    """narration.predict(message?, context="") -> {"text": str}.

    Predicts in first-person Italian what Zylch is about to do, based on
    the user's message. Used as the immediate placeholder while a
    chat.send is in flight, before stderr-driven narration kicks in.
    Never raises; returns {"text": ""} on any failure — including the
    no-`message` call, which is why `message` is optional.
    """
    from zylch.qonto.history import reject_known_evidence

    reject_known_evidence(params)
    message = params.get("message") or ""
    context = params.get("context") or ""
    if not isinstance(message, str):
        message = str(message)
    message = message.strip()
    if not message:
        return {"text": ""}

    logger.debug(
        f"[rpc] narration.predict message_len={len(message)} " f"has_context={bool(context)}"
    )

    system = (
        "You predict, in Italian first person, what Zylch is about to do "
        "based on the user's request. "
        "Respond with EXACTLY ONE Italian sentence, max 80 characters, "
        "starting with 'Sto '. "
        "Do not explain. Do not warn. Do not comment on the content. "
        "Do not analyze phishing/fraud/risk. "
        "Do not use markdown, bullets, emoji, or newlines. "
        "Do not quote the user's message. "
        "If the request is ambiguous, respond exactly: "
        "'Sto pensando alla tua richiesta.'"
    )
    user = f"Richiesta: {message[:500]}"
    if context:
        user += f"\nContesto: {context[:300]}"

    fallback = "Sto pensando alla tua richiesta."

    try:
        from zylch.llm import routed_model, try_make_llm_client

        client = try_make_llm_client(model=routed_model("MODEL_NARRATION"))
        if client is None:
            return {"text": ""}

        resp = await asyncio.to_thread(
            client.create_message_sync,
            messages=[{"role": "user", "content": user}],
            system=system,
            max_tokens=40,
        )
        text = ""
        if resp.content:
            blk = resp.content[0]
            text = getattr(blk, "text", "") or ""

        # Post-process: first non-empty line only, strip decorations.
        raw = text
        first_line = ""
        for line in (raw or "").split("\n"):
            stripped = line.strip()
            if stripped:
                first_line = stripped
                break
        # Strip common decorations: quotes, asterisks, emoji-bullets, leading dashes
        cleaned = first_line.strip()
        for ch in ("\U0001f6a9", "\U0001f534", "\U0001f7e2", "\U0001f7e1"):
            cleaned = cleaned.replace(ch, "")
        cleaned = cleaned.strip().strip("\"'`").strip()
        # Remove leading markdown markers
        while cleaned.startswith(("**", "- ", "* ", "> ", "#")):
            if cleaned.startswith("**"):
                cleaned = cleaned[2:].strip()
            else:
                cleaned = cleaned[2:].strip()
        # Strip trailing ** if present
        if cleaned.endswith("**"):
            cleaned = cleaned[:-2].strip()
        # Safety cap
        if len(cleaned) > 100:
            cleaned = cleaned[:100].rstrip()

        # Validate: must start with "Sto " (accept case-insensitive 'sto ')
        if not cleaned or not cleaned[:4].lower().startswith("sto "):
            logger.debug(f"[rpc] narration.predict fallback: raw={raw!r} cleaned={cleaned!r}")
            return {"text": fallback}

        logger.debug(f"[rpc] narration.predict -> {cleaned!r}")
        return {"text": cleaned}
    except Exception as e:
        from zylch.llm.role_pause import narration_failed

        return narration_failed("predict", e, logger)


# ─── Settings ────────────────────────────────────────────────


async def settings_schema(params: Dict[str, Any], notify: NotifyFn) -> Any:
    """settings.schema() -> list of field descriptors (no values)."""
    from zylch.services.settings_schema import get_schema

    schema = get_schema()
    logger.debug(f"[rpc] settings.schema -> {len(schema)} fields")
    return {"fields": schema}


async def settings_get(params: Dict[str, Any], notify: NotifyFn) -> Any:
    """settings.get() -> {key: value} for the active profile's .env.

    Secret fields (password / api_key) are ALWAYS masked: returns
    `"<set>"` if a value is present, `""` if absent. Non-secret fields
    are returned verbatim. There is no `include_secrets` opt-out — for
    editing, the user simply types a new value to overwrite.
    """
    from zylch.services.settings_io import read_env
    from zylch.services.settings_schema import KNOWN_KEYS, SECRET_KEYS

    raw = read_env()
    out: Dict[str, str] = {}
    from zylch.services.credential_policy import excluded_finance_setting

    for key in KNOWN_KEYS:
        if excluded_finance_setting(key):
            continue
        value = raw.get(key, "")
        if key in SECRET_KEYS:
            out[key] = "<set>" if value else ""
        else:
            out[key] = value
    # NEVER log values. Just key counts.
    masked = sum(1 for k in KNOWN_KEYS if k in SECRET_KEYS and raw.get(k))
    logger.debug(
        f"[rpc] settings.get -> {len(out)} keys, {masked} secrets masked",
    )
    result: dict[str, Any] = {"values": out}
    from zylch import runtime

    if runtime.is_serving():
        # Additive sibling of `values`: keys the hosted engine accepts but
        # does not honour, with the reason. `values` keeps its shape.
        from zylch.tools.paths import HOSTED_IGNORED_SETTINGS

        result["ignored"] = dict(HOSTED_IGNORED_SETTINGS)
    return result


async def settings_get_secret(params: Dict[str, Any], notify: NotifyFn) -> Any:
    """settings.get_secret(key) -> {key, value} for ONE secret field.

    The deliberate counterpart to `settings.get`'s mask, not a hole in it.
    `settings.get` returns every key at once and is what a UI renders, so a
    secret in that payload would leak onto a screen or into a log; here the
    caller names one key and gets its raw value, and nothing is logged but
    the key and whether it was set.

    Who may call it is decided one layer up: every websocket connection is
    gated `token.sub == OWNER_ID` (`server_ws.py`), so the only caller that
    reaches this is the profile's own owner — who can already read and send
    this mailbox's mail through the engine. What it adds is a credential
    that outlives the token, so it stays deliberate: one key per call,
    secrets only, empty when unset.

    Its reason to exist is `cs init` on a machine that is not the engine's:
    a clone needs the mailbox's own IMAP/SMTP credential (Gmail Sent is its
    dedup ground truth, and fixed-template bulk is cs-owned), and the
    alternative was asking a human to paste an app password.
    """
    from zylch.services.settings_io import read_env
    from zylch.services.settings_schema import SECRET_KEYS

    key = str(params.get("key") or "").strip()
    if not key:
        raise ValueError("settings.get_secret requires 'key'")
    from zylch.services.credential_policy import excluded_finance_setting

    if excluded_finance_setting(key):
        raise ValueError("Finance credentials are not available through Settings")
    if key not in SECRET_KEYS:
        raise ValueError(
            f"{key!r} is not a secret field — read it with settings.get"
        )
    value = read_env().get(key, "")
    logger.info(f"[rpc] settings.get_secret {key} -> {'set' if value else 'unset'}")
    return {"key": key, "value": value}


_EMAIL_REGEX = None


def _is_valid_email(email: str) -> bool:
    """Lightweight email check: must contain `@` and a dotted domain.

    Deliberately permissive — RFC-strict validation belongs in the IMAP
    handshake, not in the wizard. We just want to reject obvious junk
    (empty / no `@` / no domain dot).
    """
    import re

    global _EMAIL_REGEX
    if _EMAIL_REGEX is None:
        _EMAIL_REGEX = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
    return bool(_EMAIL_REGEX.match((email or "").strip()))


async def profiles_create(params: Dict[str, Any], notify: NotifyFn) -> Any:
    """profiles.create(email, values) -> {ok, profile} | error.

    Creates a brand-new profile under `~/.zylch/profiles/<email>/` and
    writes the supplied `values` dict into its `.env`. Validates:
      - email shape (`@` + dotted domain)
      - profile does NOT already exist
      - all keys in `values` are part of the settings schema
      - required obligatory fields are present (LLM provider + matching
        API key + email address)

    NEVER logs values — only key names and counts.
    """
    import os

    from zylch.cli.profiles import get_profile_dir, profile_exists
    from zylch.services.settings_io import _quote
    from zylch.services.settings_schema import KNOWN_KEYS

    email = (params.get("email") or "").strip()
    values = params.get("values")

    if not isinstance(values, dict):
        err = ValueError("'values' must be an object {key: value}")
        err.code = -32602  # type: ignore[attr-defined]
        raise err

    if not _is_valid_email(email):
        err = ValueError(f"Invalid email address: {email!r}")
        err.code = -32602  # type: ignore[attr-defined]
        raise err

    if profile_exists(email):
        err = ValueError(f"Profile already exists: {email}")
        err.code = -32602  # type: ignore[attr-defined]
        raise err

    profile_dir = get_profile_dir(email)
    # Defensive: even if `.env` does not exist, the directory might (e.g.
    # a half-written previous attempt). Still treat that as "exists" so
    # we never clobber files belonging to another in-flight wizard.
    if os.path.isdir(profile_dir):
        err = ValueError(f"Profile directory already exists: {email}")
        err.code = -32602  # type: ignore[attr-defined]
        raise err

    # Validate keys against the known schema.
    cleaned: Dict[str, str] = {}
    unknown: list[str] = []
    from zylch.services.credential_policy import excluded_finance_setting

    for key, value in values.items():
        if excluded_finance_setting(key) or key not in KNOWN_KEYS:
            unknown.append(key)
            continue
        if not isinstance(value, str):
            value = "" if value is None else str(value)
        if key == "LLM_DAILY_BUDGET_USD" and value.strip():
            import math
            try:
                amount = float(value)
                if not math.isfinite(amount) or amount < 0:
                    raise ValueError()
            except (ValueError, OverflowError):
                err = ValueError("Daily LLM budget must be a finite non-negative USD amount; 0 pauses AI")
                err.code = -32602
                raise err from None
        cleaned[key] = value
    if unknown:
        err = ValueError(f"unknown setting keys: {sorted(unknown)}")
        err.code = -32602  # type: ignore[attr-defined]
        raise err

    # No LLM-side validation here. The engine has one provider
    # (Anthropic) and two transports (BYOK direct vs MrCall-credits
    # proxy); selection happens at runtime in
    # `zylch.llm.client.make_llm_client()` based on the presence of
    # ANTHROPIC_API_KEY in .env. The KNOWN_KEYS check above already
    # rejects unknown keys; IMAP password is recommended but deferred
    # to the user.
    if not cleaned.get("EMAIL_ADDRESS"):
        # Force the email field to match the profile name so the .env is
        # internally consistent.
        cleaned["EMAIL_ADDRESS"] = email

    logger.debug(
        f"[rpc] profiles.create email={email} keys={sorted(cleaned.keys())}",
    )

    # Create the profile directory (mode 0o700 — same as zylch init).
    try:
        os.makedirs(profile_dir, mode=0o700, exist_ok=False)
    except FileExistsError:
        err = ValueError(f"Profile directory already exists: {email}")
        err.code = -32602  # type: ignore[attr-defined]
        raise err
    except OSError as e:
        err = RuntimeError(f"Failed to create profile dir: {e}")
        raise err

    # Write `.env` directly. We deliberately do NOT call
    # `settings_io.update_env`, because that helper resolves the path
    # from the *active* profile (this RPC runs inside an existing
    # sidecar bound to a different profile). Instead we write the file
    # ourselves with the same quoting semantics.
    env_path = os.path.join(profile_dir, ".env")
    lines: list[str] = ["# Created by Zylch desktop New Profile wizard\n"]
    for key, value in cleaned.items():
        lines.append(f"{key}={_quote(value)}\n")
    fd = os.open(env_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.writelines(lines)
            f.flush()
            os.fsync(f.fileno())
    except Exception:
        # Best-effort cleanup of the partial env file + dir.
        try:
            os.unlink(env_path)
        except OSError:
            pass
        try:
            os.rmdir(profile_dir)
        except OSError:
            pass
        raise

    logger.info(
        f"[rpc] profiles.create -> created profile={email} keys={sorted(cleaned.keys())}",
    )
    return {"ok": True, "profile": email}


async def settings_update(params: Dict[str, Any], notify: NotifyFn) -> Any:
    """settings.update(updates: {key: value}) -> {ok, applied: [keys]}.

    Validates that all keys are known (defined in the schema). Skips
    secret values that look like the unmasked placeholder `"<set>"` —
    that means the UI sent the masked value back unchanged.
    """
    from zylch.services.settings_io import update_env
    from zylch.services.settings_schema import KNOWN_KEYS, SECRET_KEYS

    updates = params.get("updates")
    if not isinstance(updates, dict):
        err = ValueError("'updates' must be an object {key: value}")
        err.code = -32602  # type: ignore[attr-defined]
        raise err

    # Filter and validate.
    cleaned: Dict[str, str] = {}
    skipped: list[str] = []
    unknown: list[str] = []
    from zylch.services.credential_policy import excluded_finance_setting

    for key, value in updates.items():
        if excluded_finance_setting(key) or key not in KNOWN_KEYS:
            unknown.append(key)
            continue
        if key == "MEMORY_KEY":
            # The only write path for the company memory key is
            # `memory.join`: it merges, writes, and rebinds the running
            # engine. A value written here would boot the engine on a
            # different store with no merge and orphan the current one.
            err = ValueError("MEMORY_KEY cannot be set through settings.update — use memory.join")
            err.code = -32602  # type: ignore[attr-defined]
            raise err
        if not isinstance(value, str):
            value = "" if value is None else str(value)
        if key in SECRET_KEYS and value == "<set>":
            # UI sent the placeholder back unchanged — keep stored value.
            skipped.append(key)
            continue
        enums = {
            "LLM_PROVIDER": {"", "anthropic", "mrcall", "openrouter"},
            "LLM_MODEL_PRESET": {"", "economy", "balanced", "custom"},
        }
        if key in enums and value.strip() not in enums[key]:
            err = ValueError(f"Invalid choice for {key}")
            err.code = -32602
            raise err
        if key == "PREPARATION_BATCH_SIZE" and value.strip():
            try:
                if not value.strip().isascii() or not value.strip().isdigit() or not 1 <= int(value) <= 100:
                    raise ValueError()
            except ValueError:
                err = ValueError("Preparation batch size must be an integer from 1 to 100")
                err.code = -32602
                raise err from None
        if key == "LLM_DAILY_BUDGET_USD" and value.strip():
            import math
            try:
                amount = float(value)
                if not math.isfinite(amount) or amount < 0:
                    raise ValueError()
            except (ValueError, OverflowError):
                err = ValueError("Daily LLM budget must be a finite non-negative USD amount; 0 pauses AI")
                err.code = -32602
                raise err from None
        cleaned[key] = value

    if unknown:
        err = ValueError(f"unknown setting keys: {sorted(unknown)}")
        err.code = -32602  # type: ignore[attr-defined]
        raise err

    logger.debug(
        f"[rpc] settings.update keys={sorted(cleaned.keys())} "
        f"skipped_unchanged={sorted(skipped)}",
    )
    applied = update_env(cleaned)
    return {"ok": True, "applied": applied, "skipped_unchanged": skipped}


# Dispatch table — kept explicit so adding/removing methods is obvious.
METHODS: Dict[str, Callable[[Dict[str, Any], NotifyFn], Awaitable[Any]]] = {
    "tasks.list": tasks_list,
    "tasks.create": tasks_create,
    "tasks.complete": tasks_complete,
    "tasks.snooze": tasks_snooze,
    "tasks.reopen": tasks_reopen,
    "tasks.skip": tasks_skip,
    "tasks.pin": tasks_pin,
    "tasks.reanalyze": tasks_reanalyze,
    "tasks.solve": tasks_solve,
    "tasks.solve.approve": tasks_solve_approve,
    "tasks.solve.cancel": tasks_solve_cancel,
    "chat.send": chat_send,
    "system.capabilities": system_capabilities,
    "chat.approve": chat_approve,
    "update.run": update_run,
    "narration.summarize": narration_summarize,
    "narration.predict": narration_predict,
    "emails.list_by_thread": emails_list_by_thread,
    "emails.list_inbox": emails_list_inbox,
    "emails.list_sent": emails_list_sent,
    "emails.search": emails_search,
    "emails.pin": emails_pin,
    "emails.mark_read": emails_mark_read,
    "settings.schema": settings_schema,
    "settings.get": settings_get,
    "settings.get_secret": settings_get_secret,
    "settings.update": settings_update,
    "profiles.create": profiles_create,
}

# Archive + soft-delete handlers live in a sibling module to keep this
# dispatcher from growing. Merged after the explicit table so a name
# collision surfaces immediately via the duplicate-key guard.
from zylch.rpc.email_actions import METHODS as _EMAIL_ACTION_METHODS  # noqa: E402

for _name, _fn in _EMAIL_ACTION_METHODS.items():
    if _name in METHODS:
        raise RuntimeError(f"Duplicate RPC method name: {_name}")
    METHODS[_name] = _fn

# Task read-only queries (thread filter for the desktop "Open from Inbox"
# flow) — same merge pattern as email_actions to keep dispatcher small.
from zylch.rpc.task_queries import METHODS as _TASK_QUERY_METHODS  # noqa: E402

for _name, _fn in _TASK_QUERY_METHODS.items():
    if _name in METHODS:
        raise RuntimeError(f"Duplicate RPC method name: {_name}")
    METHODS[_name] = _fn

# "Does this message still need a reply from us?" — the engine's own
# judgement, asked for rather than re-derived by whoever holds the mail.
from zylch.rpc.reply_queries import METHODS as _REPLY_QUERY_METHODS  # noqa: E402

for _name, _fn in _REPLY_QUERY_METHODS.items():
    if _name in METHODS:
        raise RuntimeError(f"Duplicate RPC method name: {_name}")
    METHODS[_name] = _fn

# Firebase account session — `account.set_firebase_token` is what the
# renderer calls after signin (and on every proactive refresh) to hand
# the engine a fresh Bearer token for outgoing StarChat calls.
from zylch.rpc.account import METHODS as _ACCOUNT_METHODS  # noqa: E402

for _name, _fn in _ACCOUNT_METHODS.items():
    if _name in METHODS:
        raise RuntimeError(f"Duplicate RPC method name: {_name}")
    METHODS[_name] = _fn

# MrCall actions driven by the desktop renderer — these all use the
# active Firebase session as Bearer credential against StarChat.
from zylch.rpc.mrcall_actions import METHODS as _MRCALL_METHODS  # noqa: E402

for _name, _fn in _MRCALL_METHODS.items():
    if _name in METHODS:
        raise RuntimeError(f"Duplicate RPC method name: {_name}")
    METHODS[_name] = _fn

# The profile's mailboxes (list, presets, test, add, update, remove): the
# additional-mailbox surface, passwords encrypted under MAILBOX_SECRET_KEY.
from zylch.rpc.mailboxes import METHODS as _MAILBOX_METHODS  # noqa: E402

for _name, _fn in _MAILBOX_METHODS.items():
    if _name in METHODS:
        raise RuntimeError(f"RPC method name collision: {_name}")
    METHODS[_name] = _fn

# Outreach campaigns — durable state for operator-driven outreach
# (mrcall-cs / support sessions): campaign.create/list/add_contact/
# contacts/update_contact. None of these send anything.
from zylch.rpc.campaign_actions import METHODS as _CAMPAIGN_METHODS  # noqa: E402

for _name, _fn in _CAMPAIGN_METHODS.items():
    if _name in METHODS:
        raise RuntimeError(f"Duplicate RPC method name: {_name}")
    METHODS[_name] = _fn

# Engine drafts — read-only `drafts.list` over the `Draft` model so the
# desktop UI / operator tooling can enumerate composed reply/outreach
# drafts. Owner-scoped; sends nothing.
from zylch.rpc.draft_queries import METHODS as _DRAFT_QUERY_METHODS  # noqa: E402

for _name, _fn in _DRAFT_QUERY_METHODS.items():
    if _name in METHODS:
        raise RuntimeError(f"Duplicate RPC method name: {_name}")
    METHODS[_name] = _fn

# Engine drafts, write side — `drafts.discard` retires one draft whose
# conversation has moved past it. Owner-scoped; sends nothing.
from zylch.rpc.draft_actions import METHODS as _DRAFT_ACTION_METHODS  # noqa: E402

for _name, _fn in _DRAFT_ACTION_METHODS.items():
    if _name in METHODS:
        raise RuntimeError(f"Duplicate RPC method name: {_name}")
    METHODS[_name] = _fn

# Company memory key — mint on creation, validate a pasted key.
from zylch.rpc.memory_key import METHODS as _MEMORY_KEY_METHODS  # noqa: E402

for _name, _fn in _MEMORY_KEY_METHODS.items():
    if _name in METHODS:
        raise RuntimeError(f"duplicate RPC method registration: {_name}")
    METHODS[_name] = _fn

# Company memory store — status, join preview, join (the key's only write path).
from zylch.rpc.memory_join import METHODS as _MEMORY_JOIN_METHODS  # noqa: E402

for _name, _fn in _MEMORY_JOIN_METHODS.items():
    if _name in METHODS:
        raise RuntimeError(f"duplicate RPC method registration: {_name}")
    METHODS[_name] = _fn

# Maintenance RPCs — manual triggers for the dedup sweep + memory
# reconsolidation pass. These are the "Clean up tasks" /
# "Reconsolidate memory" buttons in Settings.
from zylch.rpc.maintenance import METHODS as _MAINT_METHODS  # noqa: E402

for _name, _fn in _MAINT_METHODS.items():
    if _name in METHODS:
        raise RuntimeError(f"Duplicate RPC method name: {_name}")
    METHODS[_name] = _fn

# Google integrations (Calendar OAuth in this iteration) — desktop UI
# triggers consent, engine completes the PKCE flow on :19275.
from zylch.rpc.google_actions import METHODS as _GOOGLE_METHODS  # noqa: E402

for _name, _fn in _GOOGLE_METHODS.items():
    if _name in METHODS:
        raise RuntimeError(f"Duplicate RPC method name: {_name}")
    METHODS[_name] = _fn

# WhatsApp connection (neonize / whatsmeow) — desktop UI triggers QR
# scan flow, engine emits PNG QR via notification and awaits connect.
from zylch.rpc.whatsapp_actions import METHODS as _WHATSAPP_METHODS  # noqa: E402

for _name, _fn in _WHATSAPP_METHODS.items():
    if _name in METHODS:
        raise RuntimeError(f"Duplicate RPC method name: {_name}")
    METHODS[_name] = _fn

# Agent training ("Train assistant" button) — runs the 3 personalised
# trainers (memory_message, task_email, emailer) serially with progress
# notifications.
from zylch.rpc.agents import METHODS as _AGENTS_METHODS  # noqa: E402

for _name, _fn in _AGENTS_METHODS.items():
    if _name in METHODS:
        raise RuntimeError(f"Duplicate RPC method name: {_name}")
    METHODS[_name] = _fn

# Update-view setup helpers — `sync.run` (data-fetch only, used by the
# new Sync card) and `setup.state` (read-only snapshot used to gate the
# Train + Update cards on having data / trained agents).
from zylch.rpc.setup import METHODS as _SETUP_METHODS  # noqa: E402

for _name, _fn in _SETUP_METHODS.items():
    if _name in METHODS:
        raise RuntimeError(f"Duplicate RPC method name: {_name}")
    METHODS[_name] = _fn

# SMS sender (SMS_FROM) — the desktop Settings field reads/writes the
# per-business StarChat variable via mrcall-agent /api/desktop/sms/sender.
from zylch.rpc.sms_actions import METHODS as _SMS_METHODS  # noqa: E402

for _name, _fn in _SMS_METHODS.items():
    if _name in METHODS:
        raise RuntimeError(f"Duplicate RPC method name: {_name}")
    METHODS[_name] = _fn

# LLM spend visibility — `usage.today` returns today's estimated spend,
# the live daily cap, whether it tripped, and a per-call-site breakdown.
from zylch.rpc.usage_queries import METHODS as _USAGE_METHODS  # noqa: E402

for _name, _fn in _USAGE_METHODS.items():
    if _name in METHODS:
        raise RuntimeError(f"Duplicate RPC method name: {_name}")
    METHODS[_name] = _fn


# Written company project memory (separate from generated blobs).
from zylch.rpc.projects import METHODS as _PROJECT_METHODS  # noqa: E402

for _name, _fn in _PROJECT_METHODS.items():
    if _name in METHODS:
        raise RuntimeError(f"duplicate RPC method registration: {_name}")
    METHODS[_name] = _fn

# Standing operator instructions: one write door + read-only preview.
from zylch.rpc.instructions import METHODS as _INSTRUCTION_METHODS  # noqa: E402

for _name, _fn in _INSTRUCTION_METHODS.items():
    if _name in METHODS:
        raise RuntimeError(f"duplicate RPC method registration: {_name}")
    METHODS[_name] = _fn

from zylch.rpc.preparation import METHODS as _PREPARATION_METHODS  # noqa: E402

for _name, _fn in _PREPARATION_METHODS.items():
    if _name in METHODS:
        raise RuntimeError(f"duplicate RPC method registration: {_name}")
    METHODS[_name] = _fn

from zylch.rpc.voice_actions import METHODS as _VOICE_METHODS  # noqa: E402

for _name, _fn in _VOICE_METHODS.items():
    if _name in METHODS:
        raise RuntimeError(f"duplicate RPC method registration: {_name}")
    METHODS[_name] = _fn

for _name, _fn in _QONTO_METHODS.items():
    if _name in METHODS:
        raise RuntimeError(f"duplicate RPC method registration: {_name}")
    METHODS[_name] = _fn

from zylch.rpc.task_assignments import METHODS as _ASSIGNMENT_METHODS

for _name, _fn in _ASSIGNMENT_METHODS.items():
    if _name in METHODS:
        raise RuntimeError(f"Duplicate RPC method name: {_name}")
    METHODS[_name] = _fn

from zylch.rpc.exact_drafts import METHODS as _EXACT_DRAFT_METHODS
METHODS.update(_EXACT_DRAFT_METHODS)

# Scoped transitional workflow registry; existing actor methods are preserved.
from zylch.rpc.workflows import METHODS as _workflow_bridge_methods
for _name, _fn in _workflow_bridge_methods.items():
    if _name in METHODS:
        raise RuntimeError("Duplicate workflow method")
    METHODS[_name] = _fn

from zylch.rpc.stripe import METHODS as _STRIPE_METHODS


for _name, _fn in _STRIPE_METHODS.items():
    if _name in METHODS:
        raise RuntimeError(f"duplicate RPC method registration: {_name}")
    METHODS[_name] = _fn

from zylch.rpc.operator_operations import METHODS as _OPERATOR_MANAGEMENT_METHODS
for _name, _fn in _OPERATOR_MANAGEMENT_METHODS.items():
    if _name in METHODS:
        raise RuntimeError(f"Duplicate RPC method name: {_name}")
    METHODS[_name] = _fn

from zylch.rpc.diagnostics import METHODS as _DIAGNOSTIC_METHODS

for _name, _fn in _DIAGNOSTIC_METHODS.items():
    if _name in METHODS:
        raise RuntimeError(f"Duplicate RPC method name: {_name}")
    METHODS[_name] = _fn
