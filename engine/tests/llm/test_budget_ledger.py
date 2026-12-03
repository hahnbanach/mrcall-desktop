"""Real SQLite admission without network or provider credentials."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import pytest
from sqlalchemy import create_engine, select

from zylch.llm import budget
from zylch.llm.budget_pricing import BudgetError, request_bound
from zylch.storage import database
from zylch.storage.models import LlmReservation, LlmUsage


@pytest.fixture(autouse=True)
def prices(price_snapshot):
    """Milestone 10 S3: prices from the committed fixture snapshot, never the
    build copy the coordinator refreshes; every expected value is unchanged."""
    yield price_snapshot


@pytest.fixture
def ledger(tmp_path, monkeypatch):
    path = tmp_path / "profile.db"
    engine = create_engine(f"sqlite:///{path}", connect_args={"timeout": 20})
    LlmUsage.__table__.create(engine)
    LlmReservation.__table__.create(engine)
    monkeypatch.setattr(database, "get_engine", lambda: engine)
    monkeypatch.delenv("ZYLCH_PROFILE_DIR", raising=False)
    monkeypatch.setenv("OWNER_ID", "immutable-uid")
    monkeypatch.setenv("LLM_DAILY_BUDGET_USD", "5")
    yield engine
    engine.dispose()


def request(**extra):
    return {
        "model": "claude-haiku-4-5",
        "messages": [{"role": "user", "content": "hello"}],
        "max_tokens": 100,
        **extra,
    }


def test_atomic_concurrent_admission(ledger, monkeypatch):
    amount = request_bound(request(), "direct")
    monkeypatch.setenv("LLM_DAILY_BUDGET_USD", str(amount * 3 / 1e6))

    def attempt(_):
        try:
            return budget.reserve(request(), "direct")
        except BudgetError:
            return None

    with ThreadPoolExecutor(max_workers=12) as pool:
        results = list(pool.map(attempt, range(24)))
    assert len([r for r in results if r]) == 3
    snapshot = budget.budget_snapshot("different-email")
    assert snapshot["reserved_usd"] == amount * 3 / 1e6
    assert snapshot["remaining_usd"] == 0


def test_settlement_atomic_idempotent(ledger):
    hold = budget.reserve(request(), "direct")
    usage = {"input_tokens": 50, "output_tokens": 10}
    budget.settle(hold, usage)
    budget.settle(hold, usage)
    state = budget.budget_snapshot("ignored-display-email")
    assert state["reserved_usd"] == 0
    assert state["spent_usd"] == 0.0001
    with ledger.connect() as conn:
        rows = conn.execute(select(LlmUsage.__table__)).mappings().all()
    assert len(rows) == 1
    assert rows[0]["owner_id"] == "immutable-uid"


def test_legacy_email_totals_and_rounding(ledger):
    with ledger.begin() as conn:
        for owner in ("old-email", "new-email"):
            conn.execute(LlmUsage.__table__.insert().values(owner_id=owner, est_cost_usd=0.0000001))
    assert budget.budget_snapshot("immutable-uid")["spent_usd"] == 0.000002


def test_restart_and_midnight_preserve_uncertain_holds(ledger, monkeypatch):
    today = datetime(2026, 9, 11, 23, 59)  # noqa: DTZ001 — database stores naive UTC
    monkeypatch.setattr(budget, "_now", lambda: today)
    hold = budget.reserve(request(), "direct")
    # Fresh engine represents another process/restart on the same database.
    replacement = create_engine(ledger.url)
    monkeypatch.setattr(database, "get_engine", lambda: replacement)
    today += timedelta(minutes=2)
    state = budget.budget_snapshot("new-email")
    assert state["reserved_usd"] == hold.reserved_micro_usd / 1e6
    assert state["resets_at"] == "2026-09-13T00:00:00Z"
    budget.settle(hold, {"input_tokens": 50, "output_tokens": 10})
    assert budget.budget_snapshot("uid")["spent_usd"] == 0.0001
    replacement.dispose()


@pytest.mark.parametrize("raw", ["0", "-1", "NaN", "inf", "garbage"])
def test_invalid_or_zero_budget_blocks(ledger, monkeypatch, raw):
    monkeypatch.setenv("LLM_DAILY_BUDGET_USD", raw)
    with pytest.raises(BudgetError):
        budget.reserve(request(), "direct")


def test_missing_ledger_refuses(tmp_path, monkeypatch):
    empty = create_engine(f"sqlite:///{tmp_path / 'empty.db'}")
    monkeypatch.setattr(database, "get_engine", lambda: empty)
    monkeypatch.setenv("OWNER_ID", "uid")
    with pytest.raises(BudgetError, match="ledger"):
        budget.reserve(request(), "direct")
    empty.dispose()


@pytest.mark.parametrize(
    "usage",
    [
        {},
        {"input_tokens": 1},
        {"input_tokens": -1, "output_tokens": 0},
        {"input_tokens": 0, "output_tokens": "4"},
    ],
)
def test_invalid_usage_preserves_hold(ledger, usage):
    hold = budget.reserve(request(), "direct")
    with pytest.raises(BudgetError):
        budget.settle(hold, usage)
    assert budget.budget_snapshot("uid")["reserved_usd"] > 0


def test_settlement_insert_failure_rolls_back(ledger):
    hold = budget.reserve(request(), "direct")
    with ledger.begin() as conn:
        conn.exec_driver_sql(
            "CREATE TRIGGER no_usage BEFORE INSERT ON llm_usage BEGIN SELECT RAISE(ABORT, 'test'); END"
        )
    with pytest.raises(BudgetError):
        budget.settle(hold, {"input_tokens": 1, "output_tokens": 1})
    assert budget.budget_snapshot("uid")["reserved_usd"] > 0
    assert budget.budget_snapshot("uid")["spent_usd"] == 0


@pytest.mark.parametrize(
    "kwargs",
    [
        {"model": "unknown"},
        {"service_tier": "auto"},
        {"speed": "fast"},
        {"stream": True},
        {"tools": [{"type": "web_search_20250305", "name": "web_search", "max_uses": 3}]},
        {"messages": [{"role": "user", "content": [{"type": "image", "source": {}}]}]},
    ],
)
def test_unpriced_shapes_refused(ledger, kwargs):
    with pytest.raises(BudgetError):
        budget.reserve(request(**kwargs), "direct")


def test_proxy_requires_valid_customer_debit_quote(ledger):
    with pytest.raises(BudgetError, match="debit quote"):
        budget.reserve(request(), "proxy")


def test_large_request_refused(ledger):
    with pytest.raises(BudgetError, match="200000-token"):
        budget.reserve(request(messages=[{"role": "user", "content": "x" * 3_000_000}]), "direct")


def test_missing_identity_refuses(ledger, monkeypatch):
    monkeypatch.delenv("OWNER_ID")
    with pytest.raises(BudgetError, match="identity"):
        budget.reserve(request(), "direct")


def _process_attempt(database_url, cap, queue, snapshot):
    """Independent engine and connection, not an inherited transaction.

    A spawned process inherits no catalogue layer, so it pins the parent's
    fixture snapshot itself and prices from it, never from the build copy."""
    import os

    from zylch.llm.roles import catalogue

    catalogue.set_layers(snapshot, build=False)
    engine = create_engine(database_url, connect_args={"timeout": 20})
    database.get_engine = lambda: engine
    os.environ["OWNER_ID"] = "immutable-uid"
    os.environ["LLM_DAILY_BUDGET_USD"] = cap
    try:
        budget.reserve(request(), "direct")
        queue.put(True)
    except BudgetError:
        queue.put(False)
    finally:
        engine.dispose()


def test_independent_processes_share_allowance(ledger, prices):
    import multiprocessing

    ctx = multiprocessing.get_context("spawn")
    queue = ctx.Queue()
    cap = str(request_bound(request(), "direct") * 2 / 1e6)
    args = (str(ledger.url), cap, queue, prices)
    processes = [ctx.Process(target=_process_attempt, args=args) for _ in range(4)]
    for process in processes:
        process.start()
    outcomes = [queue.get(timeout=30) for _ in processes]
    for process in processes:
        process.join(timeout=30)
        assert process.exitcode == 0
    assert sum(outcomes) == 2


def test_changed_identity_does_not_reset_profile_budget(ledger, monkeypatch):
    amount = request_bound(request(), "direct")
    monkeypatch.setenv("LLM_DAILY_BUDGET_USD", str(amount / 1e6))
    budget.reserve(request(), "direct")
    monkeypatch.setenv("OWNER_ID", "changed-identity")
    with pytest.raises(BudgetError):
        budget.reserve(request(), "direct")


def test_corrupt_historical_cost_blocks(ledger):
    with ledger.begin() as conn:
        conn.execute(LlmUsage.__table__.insert().values(owner_id="old-email", est_cost_usd=-1))
    with pytest.raises(BudgetError):
        budget.reserve(request(), "direct")


def test_cache_writes_settle_conservatively(ledger):
    hold = budget.reserve(request(), "direct")
    budget.settle(
        hold,
        {
            "input_tokens": 0,
            "output_tokens": 1,
            "cache_creation_input_tokens": 100,
            "cache_read_input_tokens": 1,
        },
    )
    assert budget.budget_snapshot("uid")["spent_usd"] == 0.000206


def test_live_profile_budget_beats_stale_environment(ledger, monkeypatch, tmp_path):
    monkeypatch.setenv("ZYLCH_PROFILE_DIR", str(tmp_path))
    monkeypatch.setenv("LLM_DAILY_BUDGET_USD", "5")
    settings = tmp_path / ".env"
    settings.write_text("LLM_DAILY_BUDGET_USD=5\n")
    budget.reserve(request(), "direct")
    settings.write_text("LLM_DAILY_BUDGET_USD=0\n")
    with pytest.raises(BudgetError):
        budget.reserve(request(), "direct")
    assert budget.budget_snapshot("uid")["budget_usd"] == 0


def test_profile_missing_setting_uses_default_not_ambient(ledger, monkeypatch, tmp_path):
    monkeypatch.setenv("ZYLCH_PROFILE_DIR", str(tmp_path))
    monkeypatch.setenv("LLM_DAILY_BUDGET_USD", "999")
    (tmp_path / ".env").write_text("OWNER_ID=uid\n")
    assert budget.budget_snapshot("uid")["budget_usd"] == 10


def test_unreadable_profile_refuses(ledger, monkeypatch, tmp_path):
    monkeypatch.setenv("ZYLCH_PROFILE_DIR", str(tmp_path / "missing"))
    with pytest.raises(BudgetError, match="saved budget"):
        budget.reserve(request(), "direct")


def test_standard_tier_admitted_priority_retains_hold(ledger):
    hold = budget.reserve(request(service_tier="standard_only"), "direct")
    with pytest.raises(BudgetError, match="service-tier"):
        budget.settle(hold, {"input_tokens": 1, "output_tokens": 1, "service_tier": "priority"})
    assert budget.budget_snapshot("uid")["reserved_usd"] > 0


def test_output_included_in_context_bound(ledger, monkeypatch):
    monkeypatch.setenv("LLM_DAILY_BUDGET_USD", "20")
    prompt = [{"role": "user", "content": "x" * 250_000}]
    # The same input is admitted on its own and refused once the requested
    # output has to fit beside it in the window.
    assert budget.reserve(
        request(model="claude-sonnet-4-5", max_tokens=100, messages=prompt), "direct"
    )
    with pytest.raises(BudgetError, match="200000-token"):
        budget.reserve(
            request(model="claude-sonnet-4-5", max_tokens=100000, messages=prompt),
            "direct",
        )


def test_grounding_prompt_inside_the_window_is_admitted(ledger, monkeypatch):
    """A prompt that fits the window is admitted whatever its byte count.

    The shape is the support@mrcall.ai grounding turn of 2026-09-22 that
    `cs ask` could not run: 9 messages, 30 tool schemas and 201,615
    payload characters, which the provider counts as roughly 84,000 input
    tokens. Pricing may read a byte as a token; admission may not.
    """
    monkeypatch.setenv("LLM_DAILY_BUDGET_USD", "20")
    assert budget.reserve(
        request(
            model="claude-opus-5",
            max_tokens=4096,
            messages=[
                {"role": "user" if i % 2 == 0 else "assistant", "content": "x" * 22_400}
                for i in range(9)
            ],
            tools=[
                {"name": f"tool_{i}", "description": "d", "input_schema": {"type": "object"}}
                for i in range(30)
            ],
        ),
        "direct",
    )


def test_other_process_stale_cap_cannot_override_saved_pause(ledger, monkeypatch, tmp_path, prices):
    import multiprocessing

    monkeypatch.setenv("ZYLCH_PROFILE_DIR", str(tmp_path))
    (tmp_path / ".env").write_text("LLM_DAILY_BUDGET_USD=0\n")
    ctx = multiprocessing.get_context("spawn")
    queue = ctx.Queue()
    child = ctx.Process(target=_process_attempt, args=(str(ledger.url), "5", queue, prices))
    child.start()
    assert queue.get(timeout=30) is False
    child.join(timeout=30)
    assert child.exitcode == 0


def test_malformed_saved_budget_does_not_default_open(tmp_path, monkeypatch):
    from zylch.llm.budget import _budget

    profile = tmp_path / "malformed-profile"
    profile.mkdir()
    (profile / ".env").write_text('LLM_DAILY_BUDGET_USD="0\n')
    monkeypatch.setenv("ZYLCH_PROFILE_DIR", str(profile))
    with pytest.raises(BudgetError, match="malformed"):
        _budget()


def test_bound_breach_persists_across_midnight_and_restart(ledger, monkeypatch):
    from datetime import timedelta

    from zylch.llm import budget
    from zylch.storage import database

    request = {
        "model": "claude-haiku-4-5",
        "messages": [{"role": "user", "content": "hi"}],
        "max_tokens": 1,
    }
    reservation = budget.reserve(request, "direct")
    with pytest.raises(BudgetError, match="exceeded"):
        budget.settle(reservation, {"input_tokens": 100000, "output_tokens": 1})
    assert budget.budget_snapshot("uid")["pricing_fault"] is True
    tomorrow = budget._now() + timedelta(days=1)
    monkeypatch.setattr(budget, "_now", lambda: tomorrow)
    ledger.dispose()
    reopened = create_engine(ledger.url)
    monkeypatch.setattr(database, "get_engine", lambda: reopened)
    with pytest.raises(BudgetError, match="reconciliation"):
        budget.reserve(request, "direct")
    assert budget.budget_snapshot("uid")["remaining_usd"] == 0


def test_a_hold_older_than_the_in_flight_horizon_stops_gating_but_is_reported(
    ledger, monkeypatch
):
    """The leak that emptied a $20 cap with $4.82 of real spending.

    A direct-provider hold has no receipt path, so a call that dies between
    reserve and settle leaves a reservation nothing can close. Summed without
    a horizon, those corpses gated every later day: on 2026-09-21 support@
    carried 95 of them, $14.33, the oldest from 09-19, and a $1.09 customer
    reply was refused against a cap with $15.18 genuinely unspent.
    """
    clock = datetime(2026, 9, 19, 3, 0)  # noqa: DTZ001 — database stores naive UTC
    monkeypatch.setattr(budget, "_now", lambda: clock)
    abandoned = budget.reserve(request(), "direct")

    # Two days later. Nothing settled it, and nothing ever will.
    clock = datetime(2026, 9, 21, 20, 40)  # noqa: DTZ001
    state = budget.budget_snapshot("immutable-uid")

    assert state["reserved_usd"] == 0.0, "a two-day-old hold is not live exposure"
    assert state["stale_holds"] == 1
    assert state["stale_holds_usd"] == abandoned.reserved_micro_usd / 1e6
    assert state["remaining_usd"] == state["budget_usd"], "the day starts whole"
    assert not state["paused"]

    # The row is still there: reported, never deleted.
    with ledger.connect() as conn:
        rows = conn.execute(
            select(LlmReservation.id).where(LlmReservation.settled_at.is_(None))
        ).all()
    assert len(rows) == 1


def test_a_hold_inside_the_horizon_still_gates(ledger, monkeypatch):
    """The case the old rule existed for: a call that is genuinely running."""
    clock = datetime(2026, 9, 21, 23, 59)  # noqa: DTZ001
    monkeypatch.setattr(budget, "_now", lambda: clock)
    live = budget.reserve(request(), "direct")

    clock = datetime(2026, 9, 22, 0, 1)  # noqa: DTZ001 — two minutes later, past midnight
    state = budget.budget_snapshot("immutable-uid")

    assert state["reserved_usd"] == live.reserved_micro_usd / 1e6
    assert state["stale_holds"] == 0


class _Raise:
    """A provider client whose dispatch fails the way the wild one does."""

    def __init__(self, exc):
        self._exc = exc
        self.messages = self

    def create(self, **_kwargs):
        raise self._exc


def _dispatch(monkeypatch, exc):
    from zylch.llm import client as llm_client

    c = llm_client.LLMClient.__new__(llm_client.LLMClient)
    c.transport = "direct"
    c.model = "claude-haiku-4-5"
    c._client = _Raise(exc)
    return c


def test_a_rejected_request_gives_its_hold_back(ledger, monkeypatch):
    """A 400 never ran inference, so its reservation is not a liability.

    `reply_need` swallows the exception, so a hold kept here is kept forever:
    the direct transport has no receipt and `usage.reconcile` cannot close it.
    """
    import anthropic
    from zylch.llm import client as llm_client

    response = type("R", (), {"status_code": 400, "headers": {}, "request": None})()
    exc = anthropic.BadRequestError("bad", response=response, body=None)
    assert llm_client._rejected_before_inference(exc)

    held = budget.reserve(request(), "direct")
    llm_client._release_hold(held, budget.settle)
    assert budget.budget_snapshot("immutable-uid")["reserved_usd"] == 0.0


def test_an_ambiguous_failure_keeps_its_hold(ledger):
    """A timeout may have been served after we stopped listening."""
    import anthropic
    from zylch.llm import client as llm_client

    assert not llm_client._rejected_before_inference(
        anthropic.APITimeoutError(request=None)
    )
    assert not llm_client._rejected_before_inference(RuntimeError("who knows"))

    held = budget.reserve(request(), "direct")
    assert budget.budget_snapshot("immutable-uid")["reserved_usd"] == (
        held.reserved_micro_usd / 1e6
    )


def test_direct_sdk_disconnect_after_receiving_the_request_retains_its_maximum(ledger):
    import json
    from http.server import BaseHTTPRequestHandler, HTTPServer

    import anthropic

    from zylch.llm.client import LLMClient

    received = []

    class DisconnectAfterBody(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            received.append((body, budget.budget_snapshot("immutable-uid")["reserved_usd"]))
            self.close_connection = True

    client = LLMClient("direct", api_key="fixture", model=request()["model"])
    with HTTPServer(("127.0.0.1", 0), DisconnectAfterBody) as server, client._client as sdk:
        server.timeout = 3
        sdk.base_url = f"http://127.0.0.1:{server.server_port}"
        with ThreadPoolExecutor(max_workers=1) as pool:
            served = pool.submit(server.handle_request)
            with pytest.raises(anthropic.APIConnectionError) as raised:
                client.create_message_sync(messages=request()["messages"], max_tokens=100)
            served.result(timeout=5)

    assert type(raised.value.__cause__).__name__ == "RemoteProtocolError"
    [(body, admitted)] = received
    assert body["messages"] == request()["messages"] and admitted > 0
    state = budget.budget_snapshot("immutable-uid")
    assert state["reserved_usd"] == admitted and state["spent_usd"] == 0
    with ledger.connect() as conn:
        row = conn.execute(select(LlmReservation.reserved_micro_usd, LlmReservation.settled_at)).one()
        assert row == (round(admitted * 1_000_000), None)
        assert not conn.execute(select(LlmUsage.id)).first()


def test_a_response_we_could_not_handle_is_still_settled(ledger):
    """The provider answered and charged; only our parsing failed."""
    from zylch.llm import client as llm_client

    held = budget.reserve(request(), "direct")
    raw = type("Raw", (), {"usage": {"input_tokens": 50, "output_tokens": 10}})()
    llm_client._settle_from_raw(held, raw, None, budget.settle)

    state = budget.budget_snapshot("immutable-uid")
    assert state["reserved_usd"] == 0.0
    assert state["spent_usd"] == 0.0001
