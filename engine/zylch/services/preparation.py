"""Durable admission for bounded preparation; no message content is stored here."""

import contextvars
import functools
import inspect
import json
import logging
import os
import time
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime

from zylch.llm.budget import BudgetError, DailyBudgetExceeded
from zylch.llm.budget_pricing import ContextBoundExceeded

logger = logging.getLogger(__name__)
_current = contextvars.ContextVar("preparation_run", default=None)
_in_item = contextvars.ContextVar("preparation_item", default=False)
_external_item = contextvars.ContextVar("preparation_external_item", default=None)
# Wrong answers or timeouts on different mails, with no success between, that stop the agent.
AGENT_STREAK = 5
# Wrong answers after which a mail is set aside, once the agent has answered another.
WRONG_ANSWERS = 3
_INTERRUPTED = "Run interrupted; incomplete items remain pending."
# How long automatic analysis waits after the provider refused the account.
PROVIDER_RETRY_SECONDS = 3600


class RetrievalDeferred(Exception):
    """An ingestion child needs identity retrieval before its first decision."""


class PreparationStopped(BudgetError):
    """Preparation is paused or its shared item allowance is exhausted."""

    code = -32020


class ProviderStopped(BudgetError):
    """The provider refused the account (credentials, credit, rate limit)."""


def company_fenced():
    """The join fence's refusal class, imported on use: the harness imports this module."""
    from zylch.memory.mnemonic.fence import CompanyFenced
    return CompanyFenced


def batch_stops():
    """The refusals that end a batch instead of failing its item: a budget refusal, a join fence."""
    return (BudgetError, company_fenced())


@contextmanager
def _db():
    from zylch.storage.database import get_engine

    with get_engine().connect() as conn:
        conn.exec_driver_sql("BEGIN IMMEDIATE")
        conn.exec_driver_sql("""CREATE TABLE IF NOT EXISTS preparation_state (
            owner TEXT PRIMARY KEY, paused INTEGER NOT NULL DEFAULT 0,
            run_id TEXT, running INTEGER NOT NULL DEFAULT 0, attempted INTEGER NOT NULL DEFAULT 0,
            completed INTEGER NOT NULL DEFAULT 0, failed INTEGER NOT NULL DEFAULT 0,
            item_limit INTEGER NOT NULL DEFAULT 25, stop_reason TEXT NOT NULL DEFAULT '',
            pid INTEGER, started REAL)""")
        columns = {r[1] for r in conn.exec_driver_sql("PRAGMA table_info(preparation_state)")}
        for name, kind in (
            ("stop_cause", "TEXT NOT NULL DEFAULT ''"),
            ("stop_code", "TEXT NOT NULL DEFAULT ''"),
            ("stopped_at", "REAL"),
            ("retry_at", "REAL NOT NULL DEFAULT 0"),
            ("analyze_since", "TEXT"),
            ("mode", "TEXT NOT NULL DEFAULT 'paid'"),
            ("job_last_contact", "REAL"),
            ("job_last_success", "REAL"),
            ("agent_stop_code", "TEXT NOT NULL DEFAULT ''"),
            ("wrong_streak", "TEXT NOT NULL DEFAULT '{}'"),
            ("backlog_state", "TEXT"),
            ("new_since", "TEXT"),
            ("backlog_since", "TEXT"),
            ("backlog_until", "TEXT"),
        ):
            if name not in columns:
                conn.exec_driver_sql(f"ALTER TABLE preparation_state ADD COLUMN {name} {kind}")
        conn.exec_driver_sql("""CREATE TABLE IF NOT EXISTS preparation_attempts (
            owner TEXT NOT NULL, stage TEXT NOT NULL, source TEXT NOT NULL,
            failures INTEGER NOT NULL DEFAULT 0, retry_at REAL NOT NULL DEFAULT 0,
            inflight INTEGER NOT NULL DEFAULT 0, run_id TEXT,
            PRIMARY KEY(owner, stage, source))""")
        columns = {r[1] for r in conn.exec_driver_sql("PRAGMA table_info(preparation_attempts)")}
        for name in ("dispatched", "external", "wrong", "yield_once", "unanswered"):
            if name not in columns:
                conn.exec_driver_sql(
                    f"ALTER TABLE preparation_attempts ADD COLUMN {name} INTEGER NOT NULL DEFAULT 0"
                )
        try:
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise


def _account(owner):
    """The key of the preparation tables: the signed-in account on a hosted engine.

    Mail, tasks and memory are stored under the profile's mail address instead,
    so a query on them takes the caller's ``owner`` as it is.
    """
    return os.environ.get("OWNER_ID") or owner


def _ensure(conn, owner):
    conn.exec_driver_sql("INSERT OR IGNORE INTO preparation_state(owner) VALUES (?)", (owner,))


def batch_limit():
    from dotenv import dotenv_values

    directory = os.environ.get("ZYLCH_PROFILE_DIR")
    raw = (dotenv_values(os.path.join(directory, ".env")) if directory else os.environ).get(
        "PREPARATION_BATCH_SIZE", "25"
    )
    try:
        value = int(raw)
    except (ValueError, TypeError):
        raise PreparationStopped("Invalid preparation batch size; choose 1–100 items.") from None
    if not 1 <= value <= 100:
        raise PreparationStopped("Invalid preparation batch size; choose 1–100 items.")
    return value


def _alive(pid):
    if not pid:
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False


@contextmanager
def preparation_run(owner, *, explicit=False):
    """Admit one run across processes. Explicit run does not clear saved pause."""
    from zylch.llm import external

    owner = _account(owner)
    run = external.current()
    if _current.get():
        if _current.get()[0] != owner:
            raise PreparationStopped("Preparation owner cannot change during a run.")
        yield
        return
    run_id = uuid.uuid4().hex
    with _db() as conn:
        _ensure(conn, owner)
        row = (
            conn.exec_driver_sql("SELECT * FROM preparation_state WHERE owner=?", (owner,))
            .mappings()
            .one()
        )
        if row["running"] and _alive(row["pid"]):
            raise PreparationStopped("Preparation is already running.")
        # An external run pays nothing: it neither obeys nor clears the pause.
        if row["paused"] and not explicit and not run:
            raise PreparationStopped("Preparation is paused. Resume starts one bounded run.")
        # An interrupted paid item may already have incurred cost. Count it as an
        # unsuccessful attempt; never erase it by restarting the daemon. An
        # external one cost nothing and pays nothing.
        conn.exec_driver_sql(
            "UPDATE preparation_attempts SET inflight=0 WHERE owner=? AND inflight=1 AND external=1",
            (owner,),
        )
        conn.exec_driver_sql(
            """UPDATE preparation_attempts SET failures=failures+1,
            retry_at=?, inflight=0 WHERE owner=? AND inflight=1""",
            (time.time() + 60, owner),
        )
        conn.exec_driver_sql(
            """UPDATE preparation_state SET run_id=?, running=1,
            attempted=0, completed=0, failed=0, item_limit=?, stop_reason='', pid=?, started=?
            WHERE owner=?""",
            (run_id, (run and run.limit) or batch_limit(), os.getpid(), time.time(), owner),
        )
        # An explicit run over a pause reports into stop_reason; the pause's text comes back after it.
        held = (row["stop_reason"], row["stopped_at"]) if row["paused"] else None
    token = _current.set((owner, run_id))
    if run:
        run.admitted.set()
    try:
        yield
    except BaseException as exc:
        if isinstance(exc, BudgetError) and not isinstance(exc, PreparationStopped):
            record_refusal(exc)
        elif isinstance(exc, (PreparationStopped, company_fenced())):
            _stop(owner, run_id, str(exc))
        else:
            _stop(owner, run_id, _INTERRUPTED)
        raise
    finally:
        _current.reset(token)
        with _db() as conn:
            conn.exec_driver_sql(
                "UPDATE preparation_attempts SET inflight=0 "
                "WHERE owner=? AND run_id=? AND inflight=1 AND external=1",
                (owner, run_id),
            )
            unfinished = conn.exec_driver_sql(
                "SELECT count(*) FROM preparation_attempts WHERE owner=? AND run_id=? AND inflight=1",
                (owner, run_id),
            ).scalar_one()
            conn.exec_driver_sql(
                "UPDATE preparation_attempts SET inflight=0,failures=failures+1,retry_at=? WHERE owner=? AND run_id=? AND inflight=1",
                (time.time() + 60, owner, run_id),
            )
            conn.exec_driver_sql(
                "UPDATE preparation_state SET failed=failed+? WHERE owner=? AND run_id=?",
                (unfinished, owner, run_id),
            )
            conn.exec_driver_sql(
                """UPDATE preparation_state SET running=0,
                stop_reason=CASE WHEN stop_reason='' THEN 'Batch finished; resume to analyze more.' ELSE stop_reason END
                WHERE owner=? AND run_id=?""",
                (owner, run_id),
            )
            if held and held[0]:
                # Unless a person paused again meanwhile.
                conn.exec_driver_sql(
                    "UPDATE preparation_state SET stop_reason=? "
                    "WHERE owner=? AND run_id=? AND paused=1 AND stopped_at IS ?",
                    (held[0], owner, run_id, held[1]),
                )


def pause(owner):
    owner = _account(owner)
    with _db() as conn:
        _ensure(conn, owner)
        conn.exec_driver_sql(
            """UPDATE preparation_state SET paused=1, stop_reason='Paused by user.',
            stop_cause='person', stop_code='paused', stopped_at=?, retry_at=0 WHERE owner=?""",
            (time.time(), owner),
        )


def parse_since(value):
    """An ISO date or date-time as naive UTC, the form ``Email.date`` is stored in."""
    try:
        moment = datetime.fromisoformat(value.strip())
    except (AttributeError, ValueError):
        raise ValueError("since must be an ISO date, for example 2026-12-01.") from None
    if moment.tzinfo:
        moment = moment.astimezone(UTC).replace(tzinfo=None)
    return moment


def unpause(owner, since=None, all_mail=False):
    """A person ends the pause.

    ``since`` leaves older mail alone. Without it a saved start date stays;
    only ``all_mail`` removes it.
    """
    if since is not None and all_mail:
        raise ValueError("Give a start date or ask for all mail, not both.")
    owner = _account(owner)
    saved = None if since is None else parse_since(since).isoformat()
    with _db() as conn:
        _ensure(conn, owner)
        conn.exec_driver_sql(
            """UPDATE preparation_state SET paused=0, stop_reason='', stop_cause='', stop_code='',
            stopped_at=NULL, retry_at=0,
            analyze_since=CASE WHEN ? THEN NULL ELSE COALESCE(?, analyze_since) END WHERE owner=?""",
            (bool(all_mail), saved, owner),
        )


def analyze_since(owner):
    """The saved start date of analysis (naive UTC), or None.

    Read without a write lock: the pickers ask while their own session is open.
    """
    from zylch.storage.database import get_engine

    with get_engine().connect() as conn:
        columns = {r[1] for r in conn.exec_driver_sql("PRAGMA table_info(preparation_state)")}
        if "analyze_since" not in columns:
            return None
        value = conn.exec_driver_sql(
            "SELECT analyze_since FROM preparation_state WHERE owner=?", (_account(owner),)
        ).scalar()
    return parse_since(value) if value else None


def stop_state(owner):
    """``(cause, retry_at)`` of the saved stop."""
    owner = _account(owner)
    with _db() as conn:
        _ensure(conn, owner)
        return tuple(
            conn.exec_driver_sql(
                "SELECT stop_cause, retry_at FROM preparation_state WHERE owner=?", (owner,)
            ).one()
        )


def clear_stop(owner, stopped_at=None):
    """Forget a stop that no longer holds. A person's pause stays.

    With ``stopped_at``, only the stop saved at that time.
    """
    with _db() as conn:
        conn.exec_driver_sql(
            """UPDATE preparation_state SET stop_cause='', stop_code='', stopped_at=NULL, retry_at=0
            WHERE owner=? AND paused=0 AND stop_cause<>'' AND (? IS NULL OR stopped_at=?)""",
            (_account(owner), stopped_at, stopped_at),
        )


def wait_for_provider(owner, retry_at):
    """This run does no paid work: the next account check is not due yet."""
    after = datetime.fromtimestamp(retry_at, UTC)
    error = ProviderStopped(
        "The AI provider refused paid work; the next automatic attempt is after "
        f"{after:%Y-%m-%d %H:%M} UTC."
    )
    active = _current.get()
    if active:
        _stop(owner, active[1], str(error))
    return error


def defer_provider_check(owner):
    """The next free account check is due one interval from now."""
    with _db() as conn:
        conn.exec_driver_sql(
            "UPDATE preparation_state SET retry_at=? WHERE owner=? AND stop_cause='provider'",
            (time.time() + PROVIDER_RETRY_SECONDS, _account(owner)),
        )


def record_refusal(error):
    """Save why this run stops: the refusal's own message, its code, cause and time.

    ``stop_reason`` ends the run's dispatches. The cause is not written over a
    person's pause.
    """
    active = _current.get()
    if not active:
        return
    owner, run_id = active
    code = str(error.code)
    now = time.time()
    if isinstance(error, DailyBudgetExceeded):
        cause = "budget"
    elif code.startswith("provider_"):
        cause = "provider"
    else:
        cause = "engine"
    retry_at = now + PROVIDER_RETRY_SECONDS if cause == "provider" else 0
    _stop(owner, run_id, str(error))
    with _db() as conn:
        conn.exec_driver_sql(
            """UPDATE preparation_state SET stop_cause=?, stop_code=?, stopped_at=?, retry_at=?
            WHERE owner=? AND run_id=? AND paused=0""",
            (cause, code, now, retry_at, owner, run_id),
        )


def provider_refused(code):
    """Save a provider refusal of this run and return the exception that ends the batch."""
    after = datetime.fromtimestamp(time.time() + PROVIDER_RETRY_SECONDS, UTC)
    error = ProviderStopped(
        f"The AI provider refused paid work ({code}); "
        f"the next automatic attempt is after {after:%Y-%m-%d %H:%M} UTC.",
        code=code,
    )
    record_refusal(error)
    return error


def record_payment(sent_stop):
    """A paid call of this run settled: the stop it was sent after no longer holds.

    ``sent_stop`` is what :func:`record_dispatch` returned. A call sent before a
    stop was saved proves nothing about it.
    """
    active = _current.get()
    if not active or sent_stop is None:
        return
    try:
        clear_stop(active[0], sent_stop)
    except Exception:
        # The answer is already paid for: hand it to the caller all the same.
        logger.exception("[preparation] could not record a paid call")


def current_run():
    """The active ``(owner, run_id)`` preparation run, or ``None``.

    A helper writer reached inside a run but outside an admitted item has no
    contract: it may neither claim the interactive one nor spend as automatic
    work, and this is what lets it tell.
    """
    return _current.get() or None


def current_item():
    """The admitted ``(owner, stage, source, run_id)`` item, or ``None``.

    An automatic mnemonic grant is checked against this: background semantic
    work may only spend inside the preparation item it was actually admitted
    for, never by constructing an event of its own.
    """
    item = _in_item.get()
    return item if item else None


def check_dispatch(*, count_auxiliary=True):
    """Called immediately before central LLM reservation, including ancillary work.

    A mnemonic dispatch scope is admitted by its origin-bound grant, not by its
    usage label, and the two origins get different contracts. An interactive
    grant rides the caller's own turn and returns here without touching
    preparation at all — its pause, busy flag, item allowance and per-source
    processed state are left exactly as they were. An automatic grant must
    match the admitted item and then faces every ordinary check below.
    """
    from zylch.memory.mnemonic.authorization import authorize_active_dispatch

    if authorize_active_dispatch() == "interactive":
        return
    active = _current.get()
    if not active:
        from zylch.llm.usage import current_call_site

        site = current_call_site()
        if site.startswith(("memory.", "task.", "dedup.", "f4.", "train.")) or site in {
            "canary",
            "preflight",
        }:
            raise PreparationStopped("Use bounded preparation to run paid analysis or maintenance.")
        return
    owner, run_id = active
    with _db() as conn:
        row = (
            conn.exec_driver_sql(
                "SELECT run_id, running, stop_reason, attempted, item_limit FROM preparation_state WHERE owner=?",
                (owner,),
            )
            .mappings()
            .one()
        )
        if row["run_id"] != run_id or not row["running"]:
            raise PreparationStopped("Preparation paused; already dispatched requests may finish.")
        if row["stop_reason"]:
            raise PreparationStopped(row["stop_reason"])
        if count_auxiliary and not _in_item.get():
            if row["attempted"] >= row["item_limit"]:
                raise PreparationStopped("Batch limit reached; resume starts another bounded run.")
            conn.exec_driver_sql(
                "UPDATE preparation_state SET attempted=attempted+1 WHERE owner=?", (owner,)
            )


def _admit(owner, stage, source):
    mail_owner, owner = owner, _account(owner)
    active = _current.get()
    if not active:
        return None
    check_dispatch(count_auxiliary=False)
    run_id = active[1]
    from zylch.llm import external

    run = external.current()
    if run and _batch_over(mail_owner, run):
        return False
    with _db() as conn:
        state = (
            conn.exec_driver_sql("SELECT * FROM preparation_state WHERE owner=?", (owner,))
            .mappings()
            .one()
        )
        if state["run_id"] != run_id:
            raise PreparationStopped("Preparation paused.")
        item = (
            conn.exec_driver_sql(
                "SELECT * FROM preparation_attempts WHERE owner=? AND stage=? AND source=?",
                (owner, stage, source),
            )
            .mappings()
            .first()
        )
        if item and (item["failures"] >= 3 or item["retry_at"] > time.time() or item["inflight"]):
            return False
        if item and item["yield_once"]:
            # The provider refused this source's call: the others go first.
            conn.exec_driver_sql(
                "UPDATE preparation_attempts SET yield_once=0 WHERE owner=? AND stage=? AND source=?",
                (owner, stage, source),
            )
            return False
        if state["attempted"] >= state["item_limit"]:
            return False
        if state["stop_cause"] == "provider" and not run:
            # Until a paid call succeeds, try one item at a time.
            if conn.exec_driver_sql(
                "SELECT 1 FROM preparation_attempts WHERE owner=? AND run_id=? AND inflight=1",
                (owner, run_id),
            ).first():
                return False
        conn.exec_driver_sql(
            "INSERT OR IGNORE INTO preparation_attempts(owner,stage,source) VALUES (?,?,?)",
            (owner, stage, source),
        )
        conn.exec_driver_sql(
            "UPDATE preparation_attempts SET inflight=1,dispatched=0,external=?,run_id=? "
            "WHERE owner=? AND stage=? AND source=?",
            (1 if run else 0, run_id, owner, stage, source),
        )
        conn.exec_driver_sql(
            "UPDATE preparation_state SET attempted=attempted+1 WHERE owner=?", (owner,)
        )
    return run_id


def _finish(owner, stage, source, run_id, result, *, refused=False, preserve_after_dispatch=False):
    from zylch.llm import external

    owner = _account(owner)
    if not run_id:
        return
    with _db() as conn:
        if refused and not preserve_after_dispatch:
            dispatched = conn.exec_driver_sql(
                "SELECT dispatched FROM preparation_attempts WHERE owner=? AND stage=? AND source=? AND run_id=?",
                (owner, stage, source, run_id),
            ).scalar_one()
            refused = not dispatched
        if result:
            conn.exec_driver_sql(
                "UPDATE preparation_attempts SET failures=0,retry_at=0 WHERE owner=? AND stage=? AND source=? AND run_id=?",
                (owner, stage, source, run_id),
            )
        if refused or result:
            conn.exec_driver_sql(
                "UPDATE preparation_attempts SET inflight=0 WHERE owner=? AND stage=? AND source=? AND run_id=?",
                (owner, stage, source, run_id),
            )
        else:
            conn.exec_driver_sql(
                """UPDATE preparation_attempts SET inflight=0,
                failures=failures+1,retry_at=? + 60 * (failures+1)
                WHERE owner=? AND stage=? AND source=? AND run_id=?""",
                (time.time(), owner, stage, source, run_id),
            )
            if external.current():
                # ``unanswered`` is the time of the item's first such failure, 0 if none.
                conn.exec_driver_sql(
                    "UPDATE preparation_attempts SET unanswered=CASE WHEN unanswered>0 "
                    "THEN unanswered ELSE ? END WHERE owner=? AND stage=? AND source=?",
                    (time.time(), owner, stage, source),
                )
        field = "completed" if result else "failed"
        if not refused:
            conn.exec_driver_sql(
                f"UPDATE preparation_state SET {field}={field}+1 WHERE owner=?", (owner,)
            )


def _stop(owner, run_id, reason):
    if run_id:
        with _db() as conn:
            conn.exec_driver_sql(
                # A person's pause keeps its own text.
                "UPDATE preparation_state SET stop_reason=? "
                "WHERE owner=? AND run_id=? AND (paused=0 OR stop_reason='')",
                (reason, _account(owner), run_id),
            )


def _yield_once(owner, stage, source):
    """Let the next run take the other sources before this one."""
    with _db() as conn:
        conn.exec_driver_sql(
            "UPDATE preparation_attempts SET yield_once=1 WHERE owner=? AND stage=? AND source=?",
            (_account(owner), stage, source),
        )


def bounded_item(stage=None):
    """Decorate memory bool processors or the task dict processor."""

    def decorate(fn):
        @functools.wraps(fn)
        async def wrapped(self, *args, **kwargs):
            if stage is None:
                kind = args[0] if args else kwargs["event_type"]
                data = args[1] if len(args) > 1 else kwargs["event_data"]
                key = "task:" + kind
            else:
                data = args[0] if args else next(iter(kwargs.values()))
                key = stage
            source = str(data.get("id") or "")
            if not source:
                raise PreparationStopped("Source ID missing; cannot safely track retries.")
            admitted = _admit(self.owner_id, key, source)
            if admitted is False:
                return None
            item_token = _in_item.set((_account(self.owner_id), key, source, admitted))
            from zylch.llm import external

            run = external.current()
            answers = {"asked": False, "wrong": None} if run else None
            answers_token = _external_item.set(answers)

            def release():
                _finish(
                    self.owner_id, key, source, admitted, False,
                    refused=True, preserve_after_dispatch=True,
                )

            try:
                try:
                    result = await fn(self, *args, **kwargs)
                except BaseException:
                    # A stopped agent is nobody's fault, whatever the stop looks like here.
                    if run and run.stopped:
                        release()
                        raise run.stopped
                    if not (answers and answers["wrong"]):
                        raise
                    result = None
                if run and run.stopped:
                    release()
                    raise run.stopped
                if answers and answers["asked"]:
                    if result:
                        agent_right(self.owner_id, source, key)
                    elif answers["wrong"]:
                        _agent_wrong(self.owner_id, key, source, admitted, answers["wrong"])
                        return result
                    else:
                        # The engine's own empty result (a merge put off, an outcome
                        # not settled): the mail fails as usual, the agent did not.
                        _form_was_right(self.owner_id)
            except external.AgentStopped:
                raise
            except RetrievalDeferred:
                _finish(self.owner_id, key, source, admitted, False, refused=True, preserve_after_dispatch=True)
                return None
            except ProviderStopped:
                # Never the source's fault, even after calls that were paid for.
                _finish(
                    self.owner_id, key, source, admitted, False,
                    refused=True, preserve_after_dispatch=True,
                )
                _yield_once(self.owner_id, key, source)
                raise
            except PreparationStopped:
                # The reason is already saved by whoever stopped the run. An item a
                # provider refusal interrupts is not charged either.
                _finish(
                    self.owner_id, key, source, admitted, False,
                    refused=True, preserve_after_dispatch=stop_state(self.owner_id)[0] == "provider",
                )
                raise
            except ContextBoundExceeded as exc:
                # This source alone is too large: count it, so the queue moves on.
                _finish(self.owner_id, key, source, admitted, False)
                record_refusal(exc)
                raise
            except BudgetError as exc:
                _finish(self.owner_id, key, source, admitted, False, refused=True)
                record_refusal(exc)
                raise
            except company_fenced() as exc:
                _finish(self.owner_id, key, source, admitted, False, refused=True, preserve_after_dispatch=True)
                _stop(self.owner_id, admitted, str(exc))
                raise
            except BaseException:
                _finish(self.owner_id, key, source, admitted, False)
                raise
            finally:
                _in_item.reset(item_token)
                _external_item.reset(answers_token)
            # A task decision is not durable until its caller writes the
            # resulting task mutation and processing checkpoint.
            if stage is not None or not result:
                _finish(self.owner_id, key, source, admitted, result)
            return result

        return wrapped

    return decorate


def status(owner):
    mail_owner, owner = owner, _account(owner)
    with _db() as conn:
        _ensure(conn, owner)
        row = dict(
            conn.exec_driver_sql(
                "SELECT paused,running,attempted,completed,failed,item_limit AS 'limit',stop_reason,pid,"
                "stop_cause,stop_code,stopped_at,retry_at,analyze_since,mode,job_last_contact,"
                "job_last_success,agent_stop_code,backlog_state,new_since,backlog_since,backlog_until "
                "FROM preparation_state WHERE owner=?",
                (owner,),
            )
            .mappings()
            .one()
        )
        row["suspended"] = conn.exec_driver_sql(
            "SELECT count(*) FROM preparation_attempts WHERE owner=? AND failures>=3", (owner,)
        ).scalar_one()
        count, first = conn.exec_driver_sql(
            "SELECT count(DISTINCT source), min(unanswered) FROM preparation_attempts "
            "WHERE owner=? AND unanswered>0",
            (owner,),
        ).one()
        row["failed_since_success"] = count
        row["first_failure_since_success"] = _iso(first)
        row["retry_waiting"] = conn.exec_driver_sql(
            "SELECT count(*) FROM preparation_attempts WHERE owner=? AND failures<3 AND retry_at>?",
            (owner, time.time()),
        ).scalar_one()
    if row["running"] and not _alive(row["pid"]):
        row["running"] = False
        if not row["paused"]:
            row["stop_reason"] = "Previous run was interrupted; incomplete items remain pending."
    row.pop("pid")
    with _db() as conn:
        row["failed_items"] = [
            dict(item)
            for item in conn.exec_driver_sql(
                "SELECT stage,source,failures AS attempts,retry_at FROM preparation_attempts WHERE owner=? AND failures>0 ORDER BY failures DESC,stage,source LIMIT 100",
                (owner,),
            ).mappings()
        ]
    row["paused"] = bool(row["paused"])
    if row["paused"] and row["stop_cause"] != "person":
        # Paused by an earlier release or by SQL: a person, at an unknown time.
        row.update(stop_cause="person", stop_code="", stopped_at=None, retry_at=0)
    row["running"] = bool(row["running"])
    _external_status(mail_owner, row)
    row["next_run_limit"] = batch_limit()
    if not row["running"]:
        row["limit"] = row["next_run_limit"]
    if row["attempted"] >= row["limit"] and not row["running"] and not row["paused"]:
        row["stop_reason"] = "Batch limit reached; resume starts another bounded run."
    return row


def reset_failure(owner, stage, source):
    owner = _account(owner)
    with _db() as conn:
        count = conn.exec_driver_sql(
            "DELETE FROM preparation_attempts WHERE owner=? AND stage=? AND source=? AND inflight=0",
            (owner, stage, source),
        ).rowcount
    return {"reset": bool(count)}


def bounded_operation(owner_from):
    """Give alternate worker/maintenance entrypoints the same admission scope."""

    def decorate(fn):
        @functools.wraps(fn)
        async def wrapped(*args, **kwargs):
            with preparation_run(owner_from(*args, **kwargs)):
                return await fn(*args, **kwargs)

        return wrapped

    return decorate


def record_dispatch():
    """Durably mark incurred/ambiguous work before the upstream HTTP dispatch.

    Returns when the stop saved at that moment was saved, or ``None``.
    """
    from zylch.llm import external
    from zylch.memory.mnemonic.authorization import note_dispatch

    # An external request costs nothing: the allowance is spent when it is answered.
    if not external.current() and note_dispatch() == "interactive":
        # The interactive contract never marks an automatic source dispatched;
        # the grant itself records that this event has now incurred cost.
        return
    active = _current.get()
    if not active:
        return
    owner, run_id = active
    with _db() as conn:
        row = (
            conn.exec_driver_sql(
                "SELECT run_id,running,stop_reason,stopped_at FROM preparation_state WHERE owner=?",
                (owner,),
            )
            .mappings()
            .one()
        )
        if row["run_id"] != run_id or not row["running"] or row["stop_reason"]:
            raise PreparationStopped("Preparation paused before dispatch; reservation retained.")
        item = _in_item.get()
        if item and item[3]:
            _, stage, source, _ = item
            conn.exec_driver_sql(
                "UPDATE preparation_attempts SET dispatched=1 WHERE owner=? AND stage=? AND source=? AND run_id=?",
                (owner, stage, source, run_id),
            )
        return row["stopped_at"]


def task_checkpoint(stage):
    """Complete an admitted task item only after the real storage write commits."""

    def decorate(fn):
        signature = inspect.signature(fn)

        @functools.wraps(fn)
        def wrapped(self, *args, **kwargs):
            bound = signature.bind(self, *args, **kwargs)
            sources = list(bound.arguments.values())[2]
            result = fn(self, *args, **kwargs)
            active = _current.get()
            if active:
                owner, run_id = active
                ids = sources if isinstance(sources, (list, tuple)) else [sources]
                for source in ids:
                    with _db() as conn:
                        changed = conn.exec_driver_sql(
                            "UPDATE preparation_attempts SET inflight=0,failures=0,retry_at=0 WHERE owner=? AND stage=? AND source=? AND run_id=? AND inflight=1",
                            (owner, stage, str(source), run_id),
                        ).rowcount
                        if changed:
                            conn.exec_driver_sql(
                                "UPDATE preparation_state SET completed=completed+1 WHERE owner=? AND run_id=?",
                                (owner, run_id),
                            )
            return result

        return wrapped

    return decorate


# ─── External runs: the agent's record ────────────────────────────────


def external_item():
    """What the admitted item of an external run got from the agent, or ``None``."""
    return _external_item.get()


def _iso(stamp):
    return datetime.fromtimestamp(stamp, UTC).strftime("%Y-%m-%dT%H:%M:%SZ") if stamp else None


def _update_state(owner, assignments, values=()):
    owner = _account(owner)
    with _db() as conn:
        _ensure(conn, owner)
        conn.exec_driver_sql(
            f"UPDATE preparation_state SET {assignments} WHERE owner=?", (*values, owner)
        )


def external_accepted(owner, since, until):
    """Save the range of an accepted external run; ``status`` counts from it.

    A ``deadline`` left by a job that died ends here: the job is alive again.
    """
    _update_state(owner, "agent_stop_code=REPLACE(agent_stop_code, 'deadline', '')")
    if until is None:
        _update_state(owner, "mode='external', new_since=?", (since.isoformat(),))
    else:
        _update_state(
            owner,
            "mode='external', backlog_since=?, backlog_until=?",
            (since.isoformat(), until.isoformat()),
        )


def job_contact(owner, backlog_state=None):
    _update_state(
        owner,
        "job_last_contact=?, backlog_state=COALESCE(?, backlog_state)",
        (time.time(), backlog_state),
    )


def agent_stopped(owner, code, reason):
    """End the active run for the agent's sake and keep its stop code."""
    active = _current.get()
    if active:
        _stop(owner, active[1], reason)
    if code:
        _update_state(owner, "agent_stop_code=?", (code,))


def _form_was_right(owner):
    """The agent answered as asked: no stop code and no streak of unusable answers."""
    _update_state(owner, "agent_stop_code='', wrong_streak='{}'")


def agent_right(owner, source, stage=None):
    """An accepted answer of the right form: the agent works.

    With ``source`` (a mail) and its ``stage``, the other items that reached
    their wrong answers are set aside: the agent answers others, so they are
    the trouble. An item is one stage of one mail.
    """
    owner = _account(owner)
    _form_was_right(owner)
    _update_state(owner, "job_last_success=?", (time.time(),))
    if source is None:
        return
    with _db() as conn:
        conn.exec_driver_sql("UPDATE preparation_attempts SET unanswered=0 WHERE owner=?", (owner,))
        conn.exec_driver_sql(
            "UPDATE preparation_attempts SET wrong=0 WHERE owner=? AND stage=? AND source=?",
            (owner, stage, source),
        )
        conn.exec_driver_sql(
            "UPDATE preparation_attempts SET failures=3 "
            "WHERE owner=? AND wrong>=? AND NOT (stage=? AND source=?)",
            (owner, WRONG_ANSWERS, stage, source),
        )


def _agent_wrong(owner, stage, source, run_id, kind):
    """A wrong answer or a timeout: the mail stays pending and collects no failure yet."""
    from zylch.llm import external

    owner = _account(owner)
    with _db() as conn:
        conn.exec_driver_sql(
            """UPDATE preparation_attempts SET inflight=0, wrong=wrong+1,
            unanswered=CASE WHEN unanswered>0 THEN unanswered ELSE ? END,
            retry_at=? + 60 * (wrong+1) WHERE owner=? AND stage=? AND source=? AND run_id=?""",
            (time.time(), time.time(), owner, stage, source, run_id),
        )
        streak = json.loads(
            conn.exec_driver_sql(
                "SELECT wrong_streak FROM preparation_state WHERE owner=?", (owner,)
            ).scalar_one()
        )
        streak[source] = kind
        conn.exec_driver_sql(
            "UPDATE preparation_state SET failed=failed+1, wrong_streak=? WHERE owner=?",
            (json.dumps(streak), owner),
        )
    if len(streak) >= AGENT_STREAK:
        # Any timeout in the streak names the stop: a slow service must not be
        # reported as wrong answers.
        code = "timeout" if "timeout" in streak.values() else "format"
        external.current().stop(
            code,
            f"The external agent stopped: {len(streak)} mails in a row got no usable answer ({code}).",
        )


def _waiting_mail(owner, since, until=None, *, now_only=False):
    """``[(id, date)]`` of mail in the range still to analyse and not set aside."""
    from zylch.storage.storage import Storage

    with _db() as conn:
        held = {
            r[0]
            for r in conn.exec_driver_sql(
                "SELECT source FROM preparation_attempts "
                "WHERE owner=? AND (failures>=3 OR retry_at>?)",
                (_account(owner), time.time() if now_only else float("inf")),
            )
        }
    return [
        row
        for row in Storage.get_instance().pending_mail(owner, since, until)
        if row[0] not in held
    ]


def _batch_over(owner, run):
    """Time is up, or a backlog batch makes way for new mail."""
    if run.time_over():
        return True
    if run.until is not None and _waiting_mail(owner, run.until, now_only=True):
        run.yielded = True
    return run.yielded


def _external_status(owner, row):
    new_since, since, until = (row.pop(k) for k in ("new_since", "backlog_since", "backlog_until"))
    new = _waiting_mail(owner, parse_since(new_since)) if new_since else None
    row["pending_new"] = None if new is None else len(new)
    row["pending_backlog"] = (
        len(_waiting_mail(owner, parse_since(since), parse_since(until))) if until else None
    )
    oldest = min((date for _, date in new or () if date), default=None)
    row["oldest_new_waiting"] = oldest.strftime("%Y-%m-%dT%H:%M:%SZ") if oldest else None
    row["job_last_contact"] = _iso(row["job_last_contact"])
    row["job_last_success"] = _iso(row["job_last_success"])
