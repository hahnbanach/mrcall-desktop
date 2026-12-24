"""Atomic per-owner LLM cost admission in the existing profile SQLite store."""

import logging
import os
from contextlib import contextmanager
from contextvars import Context
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy import func, inspect, select

from .budget_pricing import BudgetError, DailyBudgetExceeded, micro_usd, request_bound, usage_cost

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Reservation:
    id: str
    owner_id: str
    model: str
    transport: str
    reserved_micro_usd: int
    call_site: str


# How long a reservation can still be covering a call that is actually running.
# Generous on purpose: a single long-context or maximum-reasoning request is
# minutes, never an hour, so nothing in flight is ever dropped from the gate.
# Past it, a hold is unresolved liability rather than live exposure — see
# `_totals`.
IN_FLIGHT_HORIZON = timedelta(hours=1)


def _now():
    return datetime.now(UTC).replace(tzinfo=None)


def _budget():
    from .model_policy import isolated_voice_unlimited

    profile_dir = os.environ.get("ZYLCH_PROFILE_DIR")
    if profile_dir:
        from io import StringIO
        from pathlib import Path

        from dotenv import dotenv_values
        from dotenv.parser import parse_stream

        try:
            content = (Path(profile_dir) / ".env").read_text(encoding="utf-8")
            if any(binding.error for binding in parse_stream(StringIO(content))):
                raise BudgetError(
                    "AI paused: saved profile settings are malformed.", code="settings_unreadable"
                )
            values = dotenv_values(stream=StringIO(content), interpolate=False)
        except (OSError, UnicodeError):
            raise BudgetError(
                "AI paused: the saved budget setting is unavailable.", code="settings_unreadable"
            ) from None
        if isolated_voice_unlimited(values, profile_dir):
            return None
        raw = values.get("LLM_DAILY_BUDGET_USD", "")
    else:
        raw = os.environ.get("LLM_DAILY_BUDGET_USD", "")
    return micro_usd(str(raw or "").strip() or "10")


@contextmanager
def _transaction():
    from zylch.storage.database import get_engine

    try:
        engine = get_engine()
        with engine.connect() as conn:
            if not inspect(conn).has_table("llm_usage") or not inspect(conn).has_table(
                "llm_reservations"
            ):
                raise BudgetError(
                    "AI paused: budget ledger is unavailable; initialize the engine database.",
                    code="ledger_unavailable",
                )
            conn.commit()
            conn.exec_driver_sql("BEGIN IMMEDIATE")
            try:
                yield conn
                conn.commit()
            except BaseException:
                conn.rollback()
                raise
    except BudgetError:
        raise
    except Exception as error:  # noqa: BLE001 — fail closed without leaking database details
        # The caller sees one neutral sentence. The class and SQLite's own code
        # name the cause here, without the statement, its values or the path.
        # A model request logs in a private scope, which blanks every line. These
        # two names hold no content, so the line is written outside that scope.
        Context().run(
            logger.error,
            "[budget] ledger transaction failed error=%s sqlite=%s",
            type(error).__name__,
            getattr(getattr(error, "orig", error), "sqlite_errorname", None),
        )
        raise BudgetError(
            "AI paused: budget ledger is unavailable; no new paid call was authorized.",
            code="ledger_unavailable",
        ) from None


def _totals(conn, owner_id, now):
    from zylch.storage.models import LlmReservation, LlmUsage

    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    costs = conn.execute(select(LlmUsage.est_cost_usd).where(LlmUsage.ts >= midnight)).scalars()
    # The profile database is the allowance boundary. Legacy rows carry email
    # owners, which can change; partitioning by owner would reopen allowance.
    spent = sum(micro_usd(cost) for cost in costs)
    # A reservation is taken immediately before the spend and exists to cover
    # ONE call while it is in flight: an unknown cost that a concurrent call
    # must not be allowed to overshoot. That is the whole of its job, and it
    # ends when the call does.
    #
    # Summing every unsettled hold ever made — which this did — gave it a
    # second job it cannot do. A hold that outlives its call is not protecting
    # a spend in progress; it is an unresolved liability from a call that is
    # long over, and counting it against the CURRENT allowance shrinks every
    # following day forever. Observed 2026-09-21 on support@mrcall.ai: $4.82
    # actually spent against a $20 cap, blocked by $14.33 of holds going back
    # to 09-19 — 72% of the day's allowance consumed by calls that had ended
    # two days earlier. Nothing released them: a direct-provider hold has no
    # receipt path, so `usage.reconcile` cannot settle it.
    #
    # So the gate is the in-flight horizon, not the calendar. A hold younger
    # than IN_FLIGHT_HORIZON may still be covering a live call and gates in
    # full — including one taken minutes before midnight, which is the case
    # the old "holds survive midnight" rule existed for. An older one cannot
    # be covering anything and is reported instead of gating; it is never
    # deleted, and `budget_snapshot` surfaces it so the liability stays
    # visible rather than silently eating tomorrow.
    horizon = now - IN_FLIGHT_HORIZON
    holds = conn.execute(
        select(LlmReservation.reserved_micro_usd).where(
            LlmReservation.settled_at.is_(None), LlmReservation.created_at >= horizon
        )
    ).scalars()
    reserved = 0
    for value in holds:
        if type(value) is not int or value < 0:
            raise BudgetError("AI paused: budget ledger contains an invalid reservation.")
        reserved += value
    stale = conn.execute(
        select(func.count(), func.coalesce(func.sum(LlmReservation.reserved_micro_usd), 0)).where(
            LlmReservation.settled_at.is_(None), LlmReservation.created_at < horizon
        )
    ).one()
    return spent, reserved, midnight + timedelta(days=1), (int(stale[0]), int(stale[1]))


def _pricing_fault(conn):
    """A persisted bound breach invalidates further automatic admission."""
    from zylch.storage.models import LlmReservation, LlmUsage

    return (
        conn.execute(
            select(LlmReservation.id)
            .join(LlmUsage, LlmUsage.id == LlmReservation.id)
            .where(
                func.round(LlmUsage.est_cost_usd * 1_000_000) > LlmReservation.reserved_micro_usd
            )
            .limit(1)
        ).first()
        is not None
    )


def reservation_bound(request_kwargs, transport, *, quote=None):
    if transport == "proxy":
        from .bounded_proxy import validate_quote
        return validate_quote(request_kwargs, quote, os.environ.get("OWNER_ID","").strip())
    return request_bound(request_kwargs, transport)


def reserve(request_kwargs, transport, *, quote=None):
    from zylch.llm.usage import current_call_site
    from zylch.storage.models import LlmReservation

    owner_id = os.environ.get("OWNER_ID", "").strip()
    if not isinstance(owner_id, str) or not owner_id.strip():
        raise BudgetError("AI paused: account identity is unavailable.")
    amount = reservation_bound(request_kwargs, transport, quote=quote)
    reservation = Reservation(
        str(uuid4()), owner_id, request_kwargs["model"], transport, amount, current_call_site()
    )
    with _transaction() as conn:
        cap = _budget()
        now = _now()
        spent, held, reset, _stale = _totals(conn, owner_id, now)
        if _pricing_fault(conn):
            raise BudgetError(
                "AI paused: recorded provider usage exceeded its bound; pricing reconciliation is required.",
                code="pricing_fault",
            )
        if cap is not None and (cap == 0 or spent + held + amount > cap):
            raise DailyBudgetExceeded(
                f"AI paused: daily budget ${cap / 1e6:.2f}; "
                f"used or reserved ${(spent + held) / 1e6:.2f}. "
                f"This request needs up to ${amount / 1e6:.2f}. "
                f"Daily usage resets at {reset.isoformat()}Z; unresolved calls remain reserved."
            )
        if transport == "proxy":
            from zylch.storage.models import LlmBillingAuthorization
            conn.execute(LlmBillingAuthorization.__table__.insert().values(
                reservation_id=reservation.id, quote=quote,
            ))
        conn.execute(
            LlmReservation.__table__.insert().values(
                id=reservation.id,
                owner_id=owner_id,
                created_at=now,
                model=reservation.model,
                transport=transport,
                call_site=reservation.call_site,
                reserved_micro_usd=amount,
            )
        )
        from zylch.services.operator_reply_operations import link_reservation

        link_reservation(conn, reservation, request_kwargs)
    return reservation


def settle(reservation, response_usage, *, receipt=None):
    from zylch.storage.models import LlmReservation, LlmUsage

    if reservation.transport == "proxy":
        amount, counts = None, {}
    elif reservation.transport == "openai_voice":
        from .openai_voice import usage_cost as openai_cost
        amount, counts = openai_cost(reservation.model, response_usage)
    elif reservation.transport == "openrouter":
        from .openrouter_pricing import usage_cost as router_cost

        amount, counts = router_cost(reservation.model, response_usage)
    else:
        amount, counts = usage_cost(reservation.model, response_usage)
    with _transaction() as conn:
        row = (
            conn.execute(
                select(LlmReservation.__table__).where(LlmReservation.id == reservation.id)
            )
            .mappings()
            .one_or_none()
        )
        if row is None or any(
            row[key] != getattr(reservation, key)
            for key in ("owner_id", "model", "transport", "reserved_micro_usd", "call_site")
        ):
            raise BudgetError("AI paused: budget reservation does not match this request.")
        if row["settled_at"] is not None:
            return
        if reservation.transport == "proxy":
            from zylch.storage.models import LlmBillingAuthorization
            from .bounded_proxy import validate_receipt
            authorization = conn.execute(select(LlmBillingAuthorization.__table__).where(
                LlmBillingAuthorization.reservation_id == reservation.id
            )).mappings().one_or_none()
            if authorization is None:
                raise BudgetError("MrCall authorization missing; reservation retained.")
            amount = validate_receipt(reservation, authorization["quote"], receipt)
            # The verified debit receipt is authoritative even if token usage
            # was lost with a response. Reconciliation never fabricates tokens.
            counts = {}
            for key in ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"):
                value = response_usage.get(key, 0) if isinstance(response_usage, dict) else 0
                counts[key] = value if type(value) is int and value >= 0 else 0
            conn.execute(LlmBillingAuthorization.__table__.update().where(
                LlmBillingAuthorization.reservation_id == reservation.id
            ).values(receipt=receipt))
        now = _now()
        conn.execute(
            LlmUsage.__table__.insert().values(
                id=reservation.id,
                owner_id=reservation.owner_id,
                ts=now,
                model=reservation.model,
                transport=reservation.transport,
                call_site=reservation.call_site,
                est_cost_usd=amount / 1e6,
                **counts,
            )
        )
        conn.execute(
            LlmReservation.__table__.update()
            .where(LlmReservation.id == reservation.id)
            .values(settled_at=now)
        )
        # If actual usage exceeds its bound, account for the full liability;
        # future calls see it. Do not roll back an already incurred charge.
    if amount > reservation.reserved_micro_usd:
        raise BudgetError(
            "AI paused: provider usage exceeded its reserved estimate; recorded in full.",
            code="settlement_overrun",
        )
    return amount


def budget_snapshot(owner_id):
    with _transaction() as conn:
        cap = _budget()
        spent, held, reset, stale = _totals(conn, owner_id, _now())
        fault = _pricing_fault(conn)
    exceeded = (cap is not None and spent + held >= cap) or fault
    return {
        "spent_usd": spent / 1e6,
        "budget_usd": None if cap is None else cap / 1e6,
        "exceeded": exceeded,
        "reserved_usd": held / 1e6,
        "remaining_usd": 0.0 if fault else (None if cap is None else max(0, cap - spent - held) / 1e6),
        "pricing_fault": fault,
        "resets_at": reset.isoformat() + "Z",
        "paused": exceeded,
        # Unsettled holds from earlier days. They no longer gate today — see
        # `_totals` — but they are real unresolved liability and are reported
        # so nobody has to read the ledger by hand to find them.
        "stale_holds": stale[0],
        "stale_holds_usd": stale[1] / 1e6,
    }
