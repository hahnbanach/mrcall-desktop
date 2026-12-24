"""One analysis batch answered by a job outside the engine (``preparation.external_*``).

The batch is the ordinary pipeline (``handle_process --analyze-only``) on its own
thread, with an :class:`~zylch.llm.external.ExternalRun` bound to that thread's
context. The RPC handlers hand its requests to the job and its answers back.
"""

from __future__ import annotations

import asyncio
import contextvars
import logging
import threading
import time
from datetime import date

from zylch.llm import external
from zylch.services import preparation

logger = logging.getLogger(__name__)

MAX_WAIT = 30
MAX_SECONDS = 600
BACKLOG_STATES = ("running", "outside_window", "weekly_ceiling", "done")

_runs: dict = {}  # account -> ExternalRun
_guard = threading.Lock()


class InvalidParams(ValueError):
    code = -32602


def _active(owner):
    run = _runs.get(preparation._account(owner))
    return run if run and not run.finished.is_set() else None


def holds_pipeline() -> bool:
    """Whether the pipeline now running is an external one, which fetches no mail."""
    return any(r.admitted.is_set() and not r.finished.is_set() for r in list(_runs.values()))


def _day(value, name):
    try:
        return preparation.parse_since(date.fromisoformat(value).isoformat())
    except (TypeError, ValueError):
        raise InvalidParams(f"{name} must be a date, for example 2026-12-01.") from None


def _positive(value, name, default):
    if value is None:
        return default
    if type(value) is not int or value < 1:
        raise InvalidParams(f"{name} must be a positive integer.")
    return value


def _work(run):
    from zylch.services.process_pipeline import handle_process
    from zylch.tools.config import ToolConfig

    external.bind(run)
    try:
        errors = []
        summary = asyncio.run(
            handle_process(["--analyze-only"], ToolConfig(), run.owner, errors_out=errors)
        )
        logger.info("[external-analysis] batch ended: %d error(s)", len(errors))
        for error in errors:
            logger.warning("[external-analysis] %s: %s", error["stage"], error["error"])
        logger.debug("[external-analysis] %s", summary)
    except Exception as error:
        run.error = error
        logger.exception("[external-analysis] batch failed")
    finally:
        run.finished.set()


def _start(run):
    run.error = None
    context = contextvars.copy_context()
    threading.Thread(
        target=context.run, args=(_work, run), name="external-analysis", daemon=True
    ).start()
    while not (run.admitted.wait(0.05) or run.finished.is_set()):
        pass


async def start(owner, since, until=None, limit=None, max_seconds=None, clock=time.monotonic):
    from zylch.services.process_pipeline import pipeline_running_for

    since = _day(since, "since")
    until = None if until is None else _day(until, "until")
    limit = _positive(limit, "limit", None)
    max_seconds = _positive(max_seconds, "max_seconds", MAX_SECONDS)
    account = preparation._account(owner)
    busy = {"started": False, "reason": "busy"}
    with _guard:
        if _active(owner) or pipeline_running_for() is not None:
            return busy
        # The pipeline reads the mail of ``run.owner``; ``account`` only keys the run.
        run = external.ExternalRun(owner, since, until, limit, max_seconds, clock=clock)
        _runs[account] = run
    await asyncio.to_thread(_start, run)
    if not run.admitted.is_set():
        if run.error:
            raise run.error
        return busy
    preparation.external_accepted(account, since, until)
    return {"started": True}


async def next_request(owner, wait=None, backlog_state=None):
    wait = MAX_WAIT if wait is None else wait
    if isinstance(wait, bool) or not isinstance(wait, (int, float)) or wait < 0:
        raise InvalidParams("wait must be a number of seconds.")
    if backlog_state is not None and backlog_state not in BACKLOG_STATES:
        raise InvalidParams(f"backlog_state must be one of {', '.join(BACKLOG_STATES)}.")
    preparation.job_contact(owner, backlog_state)
    ends = time.monotonic() + min(wait, MAX_WAIT)
    while True:
        run = _active(owner)
        if not run:
            return {"running": False, "request": None}
        request = run.take()
        if request or time.monotonic() >= ends:
            return {"running": True, "request": request}
        await asyncio.sleep(0.05)


def answer(owner, request_id, answer=None, failure=None, usage=None):
    if (answer is None) == (failure is None):
        raise InvalidParams("Give either an answer or a failure.")
    if answer is not None and not isinstance(answer, str):
        raise InvalidParams("answer must be a string.")
    if failure is not None and failure not in external.FAILURES:
        raise InvalidParams(f"failure must be one of {', '.join(external.FAILURES)}.")
    if usage is not None and not (
        isinstance(usage, dict)
        and all(type(usage.get(k) or 0) is int for k in external.USAGE_KEYS)
    ):
        raise InvalidParams("usage must hold integer token counts.")
    preparation.job_contact(owner)
    run = _active(owner)
    return {"accepted": bool(run and run.answer(request_id, answer, failure, usage))}
