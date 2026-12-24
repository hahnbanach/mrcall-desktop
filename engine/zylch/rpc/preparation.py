"""Preparation controls: free sync remains the separate sync.run method."""

import asyncio

from zylch.cli.utils import get_owner_id
from zylch.services import external_analysis, preparation


async def preparation_status(params, notify):
    """preparation.status() -> preparation state or result."""
    owner = get_owner_id()
    result = preparation.status(owner)
    from zylch.storage.database import get_engine

    # Count checkpoint slots, not messages: email memory and task are two units.
    counts = {}
    since = preparation.analyze_since(owner)
    left_out = 0
    with get_engine().connect() as conn:
        tables = {
            r[0] for r in conn.exec_driver_sql("SELECT name FROM sqlite_master WHERE type='table'")
        }
        for table in ("emails", "whatsapp_messages", "calendar_events", "mrcall_conversations"):
            if table not in tables:
                continue
            columns = {r[1] for r in conn.exec_driver_sql(f"PRAGMA table_info({table})")}
            for column in ("memory_processed_at", "task_processed_at"):
                if column not in columns:
                    continue
                pending, complete = conn.exec_driver_sql(
                    f"SELECT count(*)-count({column}),count({column}) FROM {table} WHERE owner_id=?",
                    (owner,),
                ).one()
                if since and table == "emails" and "date" in columns:
                    older = conn.exec_driver_sql(
                        f"SELECT count(*) FROM emails WHERE owner_id=? AND {column} IS NULL "
                        "AND datetime(date) < datetime(?)",
                        (owner, since.isoformat()),
                    ).scalar_one()
                    pending -= older
                    left_out += older
                counts[f"{table}:{column}"] = {"pending": pending, "completed": complete}
    if {"qonto_connections", "qonto_transactions", "qonto_checkpoints"} <= tables:
        from zylch.qonto.errors import QontoError
        from zylch.qonto.guard import active_binding
        from zylch.qonto.logging import private_scope
        from zylch.qonto.preparation import pending_counts

        # Private status metadata: no source rows, identifiers or model access.
        # The helper owns the generation guard; never nest its process lock.
        with private_scope():
            try:
                authority, binding = active_binding()
                counts.update(pending_counts(authority, binding))
            except QontoError:
                pass
    result["pending"] = sum(c["pending"] for c in counts.values())
    result["checkpoints_completed"] = sum(c["completed"] for c in counts.values())
    result["channels"] = counts
    result["unit"] = "source-stage attempts"
    # Older than the start date a person chose: kept unprocessed, not waiting.
    result["left_out"] = left_out
    return result


async def preparation_pause(params, notify):
    """preparation.pause() -> preparation state or result."""
    preparation.pause(get_owner_id())
    return await preparation_status({}, notify)


async def preparation_unpause(params, notify):
    """preparation.unpause(since?, all_mail?) -> preparation state or result."""
    preparation.unpause(
        get_owner_id(), params.get("since") or None, params.get("all_mail") is True
    )
    return await preparation_status({}, notify)


async def preparation_resume(params, notify):
    """preparation.resume() -> preparation state or result."""
    from zylch.services.process_pipeline import handle_process
    from zylch.tools.config import ToolConfig

    owner = get_owner_id()
    errors = []

    def progress(pct, message, eta=None):
        notify("preparation.progress", {"pct": pct, "message": message})

    summary = await asyncio.to_thread(
        asyncio.run,
        handle_process(
            ["--resume", "--analyze-only"],
            ToolConfig(),
            owner,
            progress=progress,
            errors_out=errors,
        ),
    )
    result = await preparation_status({}, notify)
    result["success"] = not errors
    result["summary"] = summary
    result["errors"] = [{"stage": e["stage"], "detail": str(e["error"])} for e in errors]
    return result


async def preparation_reset_failures(params, notify):
    """preparation.reset_failures(stage, source) -> preparation state or result."""
    stage, source = params.get("stage"), params.get("source")
    if not isinstance(stage, str) or not isinstance(source, str) or not stage or not source:
        raise ValueError("A stage and source ID are required to reset this item's failure history.")
    return preparation.reset_failure(get_owner_id(), stage, source)


async def preparation_external_start(params, notify):
    """preparation.external_start(since, until?, limit?, max_seconds?) -> started or busy."""
    return await external_analysis.start(
        get_owner_id(),
        params.get("since"),
        params.get("until"),
        params.get("limit"),
        params.get("max_seconds"),
    )


async def preparation_external_next(params, notify):
    """preparation.external_next(wait?, backlog_state?) -> the next request of the run."""
    return await external_analysis.next_request(
        get_owner_id(), params.get("wait"), params.get("backlog_state")
    )


async def preparation_external_answer(params, notify):
    """preparation.external_answer(request_id, answer?, failure?, usage?) -> accepted or not."""
    return external_analysis.answer(
        get_owner_id(),
        params.get("request_id"),
        params.get("answer"),
        params.get("failure"),
        params.get("usage"),
    )


METHODS = {
    "preparation.status": preparation_status,
    "preparation.pause": preparation_pause,
    "preparation.resume": preparation_resume,
    "preparation.unpause": preparation_unpause,
    "preparation.reset_failures": preparation_reset_failures,
    "preparation.external_start": preparation_external_start,
    "preparation.external_next": preparation_external_next,
    "preparation.external_answer": preparation_external_answer,
}
