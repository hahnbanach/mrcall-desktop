"""Durable preparation behavior with real SQLite and fake semantic work."""

import asyncio
from datetime import datetime
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import create_engine

# These bind ``get_engine`` when first imported: import them before a test patches it.
from zylch.qonto import history, history_receipts, repository  # noqa: F401
from zylch.llm.budget import BudgetError
from zylch.services import preparation as p


@pytest.fixture
def ledger(tmp_path, monkeypatch):
    from zylch.storage import database

    engine = create_engine(f"sqlite:///{tmp_path / 'profile.db'}")
    monkeypatch.setattr(database, "get_engine", lambda: engine)
    monkeypatch.delenv("ZYLCH_PROFILE_DIR", raising=False)
    monkeypatch.delenv("OWNER_ID", raising=False)
    monkeypatch.setenv("PREPARATION_BATCH_SIZE", "25")
    yield engine
    engine.dispose()


def test_shared_limit_across_channels_and_stages(ledger):
    calls = []

    class Worker:
        owner_id = "owner"

        @p.bounded_item("memory:email")
        async def memory(self, data):
            calls.append(data["id"])
            p.check_dispatch()
            p.check_dispatch()  # multiple merge calls belong to the same item
            return True

        @p.bounded_item()
        async def task(self, kind, event_data):
            calls.append(event_data["id"])
            self.mark("owner", event_data["id"])
            return {"task_action": "none"}

        @p.task_checkpoint("task:whatsapp")
        def mark(self, owner, source):
            pass

    async def run():
        w = Worker()
        with p.preparation_run("owner"):
            await asyncio.gather(*(w.memory({"id": str(i)}) for i in range(20)))
            await asyncio.gather(*(w.task("whatsapp", {"id": str(i)}) for i in range(20)))

    asyncio.run(run())
    assert len(calls) == 25
    state = p.status("owner")
    assert state["attempted"] == state["completed"] == 25
    assert not state["running"]


def test_failures_backoff_and_explicit_reset_survive_runs(ledger, monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(p.time, "time", lambda: clock[0])
    calls = []

    class Worker:
        owner_id = "owner"

        @p.bounded_item("memory:email")
        async def memory(self, data):
            calls.append(data["id"])
            return False

    def run():
        with p.preparation_run("owner", explicit=True):
            asyncio.run(Worker().memory({"id": "failed"}))

    for i in range(3):
        run()
        run()  # pressing resume cannot skip durable backoff
        clock[0] += 1000
    run()
    assert len(calls) == 3
    assert p.status("owner")["suspended"] == 1
    p.reset_failure("owner", "memory:email", "failed")
    run()
    assert len(calls) == 4


def test_budget_refusal_is_not_semantic_failure(ledger):
    class Worker:
        owner_id = "owner"

        @p.bounded_item("memory:email")
        async def memory(self, data):
            raise BudgetError("Daily budget exhausted")

    for _ in range(4):
        with pytest.raises(BudgetError), p.preparation_run("owner"):
            asyncio.run(Worker().memory({"id": "pending"}))
    with p._db() as conn:
        assert conn.exec_driver_sql("SELECT failures,inflight FROM preparation_attempts").one() == (
            0,
            0,
        )


def test_pause_stops_dispatch_resume_is_one_run_only(ledger):
    with p.preparation_run("owner"):
        p.check_dispatch()
        p.pause("owner")
        with pytest.raises(p.PreparationStopped):
            p.check_dispatch()
    assert not p.status("owner")["running"]
    with pytest.raises(p.PreparationStopped), p.preparation_run("owner"):
        pass
    with p.preparation_run("owner", explicit=True):
        p.check_dispatch()
    assert p.status("owner")["paused"]
    with pytest.raises(p.PreparationStopped), p.preparation_run("owner"):
        pass


def test_crash_attempt_and_concurrent_run_refusal(ledger):
    with p.preparation_run("owner"):
        p._admit("owner", "memory:email", "interrupted")
        # A fresh execution context (another RPC/thread) cannot admit a run.
        import contextvars

        def competing():
            with pytest.raises(p.PreparationStopped), p.preparation_run("owner"):
                pass

        contextvars.Context().run(competing)
    with p.preparation_run("owner"):
        assert p._admit("owner", "memory:email", "interrupted") is False
    with p._db() as conn:
        assert conn.exec_driver_sql("SELECT failures,inflight FROM preparation_attempts").one() == (
            1,
            0,
        )


def test_auxiliary_work_consumes_shared_allowance(ledger, monkeypatch):
    monkeypatch.setenv("PREPARATION_BATCH_SIZE", "2")
    with p.preparation_run("owner"):
        p.check_dispatch()  # training
        p.check_dispatch()  # canary
        with pytest.raises(p.PreparationStopped):
            p.check_dispatch()  # sweep refuses before upstream
    assert p.status("owner")["attempted"] == 2


def test_rpc_status_uses_real_checkpoints(ledger, monkeypatch):
    from zylch.rpc import preparation as rpc

    monkeypatch.setattr(rpc, "get_owner_id", lambda: "owner")
    with ledger.begin() as conn:
        conn.exec_driver_sql(
            "CREATE TABLE emails(id TEXT, owner_id TEXT, memory_processed_at TEXT, task_processed_at TEXT)"
        )
        conn.exec_driver_sql(
            "INSERT INTO emails VALUES ('one','owner','done',NULL),('two','owner',NULL,NULL),('other','other',NULL,NULL)"
        )
    result = asyncio.run(rpc.preparation_status({}, lambda *args: None))
    assert result["pending"] == 3
    assert result["checkpoints_completed"] == 1


def test_dispatched_budget_error_counts_uncertain_failure(ledger):
    class Worker:
        owner_id = "owner"

        @p.bounded_item("memory:email")
        async def memory(self, data):
            p.record_dispatch()
            raise BudgetError("Upstream returned unverifiable usage")

    with pytest.raises(BudgetError), p.preparation_run("owner"):
        asyncio.run(Worker().memory({"id": "uncertain"}))
    with p._db() as conn:
        assert conn.exec_driver_sql(
            "SELECT failures,inflight,dispatched FROM preparation_attempts"
        ).one() == (1, 0, 1)


def test_actual_memory_worker_preserves_failed_checkpoint_and_accepts_skip(tmp_path, monkeypatch):
    """The real worker on real files: a failed extraction leaves the mail's
    checkpoint alone and counts a failure; an explicit empty extraction is a
    recorded skip that marks it and counts a completion."""
    from zylch.storage.database import get_session
    from zylch.storage.models import Email

    from tests.memory.mnemonic_env import OWNER_A, BagOfWordsEmbedder
    from tests.workers.ingestion_env import booted, make_worker, seed_email

    bench = booted(tmp_path, monkeypatch, BagOfWordsEmbedder())
    next(bench)
    try:
        bad = seed_email("bad")
        skip = seed_email("skip")
        worker = make_worker([], [])

        def extract(email, contact):
            if email["id"] == "bad":
                raise RuntimeError("Provider unavailable")
            return []  # parsed explicit semantic SKIP

        worker._extract_entities = extract
        with p.preparation_run(OWNER_A):
            assert not asyncio.run(worker.process_email(bad))
            assert asyncio.run(worker.process_email(skip))
        with get_session() as session:
            assert session.get(Email, "bad").memory_processed_at is None
            assert session.get(Email, "skip").memory_processed_at is not None
        assert p.status(OWNER_A)["failed"] == 1
        assert p.status(OWNER_A)["completed"] == 1
    finally:
        next(bench, None)


def test_outside_legacy_private_calls_are_refused_before_dispatch(ledger):
    from zylch.llm.usage import call_site

    with call_site("memory.extract"), pytest.raises(p.PreparationStopped):
        p.check_dispatch()
    with call_site("chat"):
        p.check_dispatch()


def test_task_decision_without_committed_checkpoint_counts_failure(ledger):
    class Worker:
        owner_id = "owner"

        @p.bounded_item()
        async def analyze(self, kind, event_data):
            p.record_dispatch()
            return {"task_action": "create"}

    with p.preparation_run("owner"):
        asyncio.run(Worker().analyze("calendar", {"id": "write-failed"}))
        # Simulate caller's task write failing after successful inference.
    assert p.status("owner")["failed"] == 1
    assert p.status("owner")["completed"] == 0
    with p._db() as conn:
        assert conn.exec_driver_sql("SELECT failures,inflight FROM preparation_attempts").one() == (
            1,
            0,
        )


def test_account_email_change_does_not_reset_failure_history(ledger, monkeypatch):
    monkeypatch.setenv("OWNER_ID", "immutable")
    with p.preparation_run("old@example.test"):
        p._admit("old@example.test", "task:email", "source")
    assert p.status("new@example.test")["failed"] == 1
    with p.preparation_run("new@example.test"):
        assert p._admit("new@example.test", "task:email", "source") is False


def test_suspended_whatsapp_prefix_does_not_starve_later_items(ledger):
    from zylch.workers.memory import MemoryWorker

    class Worker:
        owner_id = "owner"
        process_whatsapp_batch = MemoryWorker.process_whatsapp_batch

        @p.bounded_item("memory:whatsapp")
        async def process_whatsapp_message(self, data):
            return True

    with p._db() as conn:
        for i in range(3):
            conn.exec_driver_sql(
                "INSERT INTO preparation_attempts(owner,stage,source,failures) VALUES ('owner','memory:whatsapp',?,3)",
                (str(i),),
            )
    assert (
        asyncio.run(
            Worker().process_whatsapp_batch([{"id": str(i)} for i in range(4)], concurrency=1)
        )
        == 1
    )
    assert p.status("owner")["completed"] == 1


def test_actual_client_uncertain_usage_retains_money_and_counts_item_failure(ledger, monkeypatch):
    from unittest.mock import Mock

    from zylch.llm.budget import budget_snapshot
    from zylch.llm.client import LLMClient
    from zylch.storage import database
    from zylch.storage.models import LlmReservation, LlmUsage

    database.Base.metadata.create_all(ledger, tables=[LlmUsage.__table__, LlmReservation.__table__])
    monkeypatch.setenv("OWNER_ID", "owner")
    monkeypatch.setenv("LLM_DAILY_BUDGET_USD", "5")
    client = LLMClient(transport="direct", api_key="fake", model="claude-haiku-4-5")
    client._client.messages.create = Mock(
        return_value=SimpleNamespace(
            model="claude-haiku-4-5", content=[], stop_reason="end_turn", usage=None
        )
    )

    class Worker:
        owner_id = "owner"

        @p.bounded_item("memory:email")
        async def process(self, data):
            await client.create_message(
                messages=[{"role": "user", "content": "semantic fixture"}], max_tokens=32
            )
            return True

    with pytest.raises(BudgetError), p.preparation_run("owner"):
        asyncio.run(Worker().process({"id": "uncertain"}))
    client._client.messages.create.assert_called_once()
    assert budget_snapshot("owner")["reserved_usd"] > 0
    assert p.status("owner")["failed"] == 1
    with p._db() as conn:
        assert conn.exec_driver_sql(
            "SELECT failures,dispatched,inflight FROM preparation_attempts"
        ).one() == (1, 1, 0)


# ─── Why analysis stops, and what starts it again ─────────────────────
#
# Real SQLite and the real client; only the provider's wire is a fake.

MODEL = "z-ai/glm-5.3-flash"
HOUR = 3600


class Provider:
    """OpenRouter on the wire: ``paid`` counts inference, ``checks`` free key reads."""

    def __init__(self):
        self.status = 200
        self.paid = 0
        self.checks = 0

    def __call__(self, request):
        import json

        import httpx

        if request.method == "GET":
            self.checks += request.url.path.endswith("/key")
            status = 200 if self.status == 200 else 401
            return httpx.Response(status, json={"data": {}})
        self.paid += 1
        if self.status != 200:
            return httpx.Response(self.status, json={"error": {"message": "no credits"}})
        return httpx.Response(
            200,
            json={
                "model": json.loads(request.content)["model"],
                "content": [{"type": "text", "text": "ok"}],
                "stop_reason": "end_turn",
                "usage": {"input_tokens": 1, "output_tokens": 1, "cost": 0.000001},
            },
        )


@pytest.fixture
def profile(tmp_path, monkeypatch):
    """A real profile database, a clock, and a client on a fake OpenRouter."""
    import httpx

    from zylch.llm.client import LLMClient
    from zylch.llm.openrouter_client import OpenRouterClient
    from zylch.storage import database

    monkeypatch.setenv("ZYLCH_DB_PATH", str(tmp_path / "profile.db"))
    monkeypatch.setenv("EMAIL_ADDRESS", "owner@example.test")
    monkeypatch.setenv("OWNER_ID", "owner")
    (tmp_path / ".env").write_text("LLM_DAILY_BUDGET_USD=5\nPREPARATION_BATCH_SIZE=25\n")
    monkeypatch.setenv("ZYLCH_PROFILE_DIR", str(tmp_path))
    database.dispose_engine()
    database.init_db()
    clock = [1_800_000_000.0]
    monkeypatch.setattr(p.time, "time", lambda: clock[0])
    provider = Provider()
    client = LLMClient("openrouter", api_key="synthetic", model=MODEL)
    client._client = OpenRouterClient(
        "synthetic", http_client=httpx.Client(transport=httpx.MockTransport(provider))
    )
    yield SimpleNamespace(client=client, provider=provider, clock=clock, dir=tmp_path)
    database.dispose_engine()


def seed_mail(source, date=None):
    from zylch.storage.database import get_session
    from zylch.storage.models import Email

    with get_session() as session:
        session.add(
            Email(
                id=source,
                owner_id="owner",
                gmail_id=source,
                thread_id=source,
                from_email="customer@example.test",
                subject="order",
                date=date or datetime(2026, 12, 1),
                body_plain="text",
            )
        )


class Analyzer:
    """One admitted item per mail; ``calls`` paid requests each."""

    owner_id = "owner"

    def __init__(self, client, *, text=None, calls=1):
        self.client, self.text, self.calls, self.seen = client, text or {}, calls, []

    @p.bounded_item("memory:email")
    async def one(self, data):
        self.seen.append(data["id"])
        for _ in range(self.calls):
            await self.client.create_message(
                messages=[{"role": "user", "content": self.text.get(data["id"], "mail")}],
                max_tokens=32,
            )
        return True

    async def batch(self, *sources):
        for source in sources:
            await self.one({"id": source})


def analyze(analyzer, *sources, explicit=False):
    with p.preparation_run("owner", explicit=explicit):
        asyncio.run(analyzer.batch(*sources))


def failures():
    with p._db() as conn:
        rows = conn.exec_driver_sql("SELECT source,failures FROM preparation_attempts").all()
    return dict(map(tuple, rows))


def test_a_mail_too_large_for_the_model_says_so_and_the_queue_moves_on(profile):
    worker = Analyzer(profile.client, text={"large": "x" * 5_000_000})
    with pytest.raises(BudgetError):
        analyze(worker, "first", "large", "next")
    state = p.status("owner")
    assert "context bound" in state["stop_reason"]
    assert (state["stop_cause"], state["stop_code"]) == ("engine", "context_bound")
    assert state["stopped_at"] == profile.clock[0]
    assert failures() == {"first": 0, "large": 1}
    assert profile.provider.paid == 1
    worker.seen.clear()
    analyze(worker, "large", "next")
    assert worker.seen == ["next"]
    assert p.status("owner")["stop_cause"] == ""


def test_a_pause_during_an_admitted_item_stays_the_persons(profile):
    class Worker:
        owner_id = "owner"

        @p.bounded_item("memory:email")
        async def one(self, data):
            p.pause("owner")
            p.check_dispatch()

    with pytest.raises(p.PreparationStopped), p.preparation_run("owner"):
        asyncio.run(Worker().one({"id": "held"}))
    state = p.status("owner")
    assert state["stop_reason"] == "Paused by user."
    assert (state["paused"], state["stop_cause"]) == (True, "person")
    assert failures() == {"held": 0}


@pytest.mark.parametrize(
    "broken,cause,code,message",
    [
        ("budget", "budget", "daily_budget", "daily budget"),
        ("ledger", "engine", "ledger_unavailable", "ledger"),
        ("settings", "engine", "settings_unreadable", "saved"),
    ],
)
def test_each_local_refusal_saves_its_own_cause(profile, monkeypatch, broken, cause, code, message):
    if broken == "budget":
        (profile.dir / ".env").write_text("LLM_DAILY_BUDGET_USD=0\n")
    elif broken == "ledger":
        from zylch.storage.database import get_engine

        with get_engine().begin() as conn:
            conn.exec_driver_sql("DROP TABLE llm_reservations")
    else:
        (profile.dir / ".env").write_text('LLM_DAILY_BUDGET_USD="5\n')
    with pytest.raises(BudgetError):
        analyze(Analyzer(profile.client), "pending")
    state = p.status("owner")
    assert (state["stop_cause"], state["stop_code"]) == (cause, code)
    assert message in state["stop_reason"]
    assert state["stopped_at"] == profile.clock[0]
    assert failures() == {"pending": 0}


def tick(profile, worker, *args):
    """One run of the real update pipeline; returns how often mail sync ran."""
    from unittest.mock import AsyncMock, patch

    from zylch.services import process_pipeline as pp
    from zylch.storage.storage import Storage

    async def memory(owner, store):
        for row in Storage().get_unprocessed_emails(owner):
            if await worker.one(row):
                store.mark_email_processed(owner, row["id"])
        return 0, 0

    sync = AsyncMock(return_value={"success": True, "new_messages": 0})
    with (
        patch.object(pp, "_run_sync", sync),
        patch.object(pp, "_run_whatsapp_sync", return_value={"skipped": True, "reason": "test"}),
        patch("zylch.llm.client.make_llm_client", lambda *a, **k: profile.client),
        patch("zylch.llm.routed_model", lambda role: MODEL),
        patch.object(pp, "_run_memory", memory),
        patch.object(pp, "_run_tasks", AsyncMock(return_value="tasks")),
        patch("zylch.services.command_handlers.handle_tasks", AsyncMock(return_value="no tasks")),
    ):
        asyncio.run(pp.handle_process(list(args), None, "owner", errors_out=[]))
    return sync.await_count


def test_a_provider_refusal_is_checked_once_an_hour_and_ends_on_success(profile):
    for source in ("a", "b", "c"):
        seed_mail(source)
    worker, provider = Analyzer(profile.client), profile.provider
    provider.status = 402
    # The first free check passes; the paid call is refused.
    real = profile.client.check_transport

    async def passes():
        return None

    profile.client.check_transport = passes
    tick(profile, worker)
    profile.client.check_transport = real
    state = p.status("owner")
    assert (state["stop_cause"], state["stop_code"]) == ("provider", "provider_402")
    assert provider.paid == 1
    assert set(failures().values()) == {0}
    # Within the hour: mail still syncs, no check and no paid call.
    assert tick(profile, worker) == 1
    assert (provider.checks, provider.paid) == (0, 1)
    state = p.status("owner")
    assert "next automatic attempt" in state["stop_reason"]
    assert state["retry_at"] == profile.clock[0] + HOUR
    profile.clock[0] += HOUR + 1
    tick(profile, worker)
    tick(profile, worker)
    assert (provider.checks, provider.paid) == (1, 1)
    assert p.status("owner")["stop_cause"] == "provider"
    provider.status = 200
    profile.clock[0] += HOUR + 1
    tick(profile, worker)
    state = p.status("owner")
    assert (state["stop_cause"], state["stop_code"], state["stopped_at"]) == ("", "", None)
    assert provider.paid == 3
    tick(profile, worker)  # the refused mail, last
    assert provider.paid == 4


def test_a_direct_provider_refusal_tries_one_item_an_hour(profile):
    from unittest.mock import Mock

    import anthropic
    import httpx

    from zylch.llm.client import LLMClient

    client = LLMClient(transport="direct", api_key="fake", model="claude-haiku-4-5")
    response = httpx.Response(401, request=httpx.Request("POST", "https://example.invalid"))
    client._client.messages.create = Mock(
        side_effect=anthropic.AuthenticationError("invalid x-api-key", response=response, body=None)
    )
    worker = Analyzer(client)
    for attempt, source in ((1, "a"), (2, "b")):
        with pytest.raises(BudgetError):
            analyze(worker, "a", "b", "c")
        assert client._client.messages.create.call_count == attempt
        assert worker.seen[-1] == source
        assert p.status("owner")["stop_code"] == "provider_401"
        assert set(failures().values()) == {0}
        profile.clock[0] += HOUR + 1


def test_a_provider_refusal_never_counts_against_a_mail_even_one_paid_for(profile):
    provider = profile.provider

    class Refused(Analyzer):
        @p.bounded_item("memory:email")
        async def one(self, data):
            for status in (200, 402):
                provider.status = status
                await self.client.create_message(
                    messages=[{"role": "user", "content": "mail"}], max_tokens=32
                )

    for _ in range(4):
        with pytest.raises(BudgetError):
            analyze(Refused(profile.client), "paid")
        assert failures() == {"paid": 0}
        analyze(Refused(profile.client), "paid")  # the next run passes it over once
        profile.clock[0] += HOUR + 1


def test_a_provider_refusal_does_not_count_against_the_mails_it_interrupts(profile):
    provider = profile.provider
    client = profile.client

    async def run():
        first_paid, refused = asyncio.Event(), asyncio.Event()

        class Worker:
            owner_id = "owner"

            @p.bounded_item("memory:email")
            async def one(self, data):
                if data["id"] == "sibling":
                    await client.create_message(
                        messages=[{"role": "user", "content": "mail"}], max_tokens=32
                    )
                    first_paid.set()
                    await refused.wait()
                else:
                    await first_paid.wait()
                    provider.status = 402
                try:
                    await client.create_message(
                        messages=[{"role": "user", "content": "mail"}], max_tokens=32
                    )
                finally:
                    refused.set()

        worker = Worker()
        with p.preparation_run("owner"):
            return await asyncio.gather(
                worker.one({"id": "sibling"}),
                worker.one({"id": "refused"}),
                return_exceptions=True,
            )

    results = asyncio.run(run())
    assert all(isinstance(result, BudgetError) for result in results)
    assert failures() == {"sibling": 0, "refused": 0}


def test_a_refusal_after_a_person_paused_keeps_the_persons_text(profile):
    provider = profile.provider

    class Worker(Analyzer):
        @p.bounded_item("memory:email")
        async def one(self, data):
            def pause_then_refuse(request):
                p.pause("owner")
                provider.status = 402
                return provider(request)

            self.client._client._http._transport = httpx.MockTransport(pause_then_refuse)
            await self.client.create_message(
                messages=[{"role": "user", "content": "mail"}], max_tokens=32
            )

    with pytest.raises(BudgetError):
        analyze(Worker(profile.client), "held")
    state = p.status("owner")
    assert state["stop_reason"] == "Paused by user."
    assert (state["paused"], state["stop_cause"]) == (True, "person")


def test_an_explicit_run_keeps_the_text_of_the_pause_it_runs_over(profile):
    p.pause("owner")
    with p._db() as conn:
        conn.exec_driver_sql(
            "UPDATE preparation_state SET stop_reason='Paused for verified release activation.'"
        )
    profile.provider.status = 402
    with pytest.raises(BudgetError):
        analyze(Analyzer(profile.client), "a", explicit=True)
    assert p.status("owner")["stop_reason"] == "Paused for verified release activation."
    (profile.dir / ".env").write_text("LLM_DAILY_BUDGET_USD=5\nPREPARATION_BATCH_SIZE=1\n")
    profile.provider.status = 200
    analyze(Analyzer(profile.client), "b", explicit=True)
    assert p.status("owner")["stop_reason"] == "Paused for verified release activation."


def test_a_call_sent_before_a_refusal_does_not_clear_it(profile):
    import threading

    sent, saved = threading.Event(), threading.Event()
    provider = profile.provider

    def handler(request):
        if b"refused" in request.content:
            assert sent.wait(10)
            return httpx.Response(402, json={"error": {"message": "no credits"}})
        sent.set()
        assert saved.wait(10)
        return provider(request)

    profile.client._client._http._transport = httpx.MockTransport(handler)

    class Worker(Analyzer):
        @p.bounded_item("memory:email")
        async def one(self, data):
            try:
                await self.client.create_message(
                    messages=[{"role": "user", "content": data["id"]}], max_tokens=32
                )
            finally:
                if data["id"] == "refused":
                    saved.set()
            return True

    async def run():
        worker = Worker(profile.client)
        with p.preparation_run("owner"):
            return await asyncio.gather(
                worker.one({"id": "earlier"}),
                worker.one({"id": "refused"}),
                return_exceptions=True,
            )

    earlier, refused = asyncio.run(run())
    assert earlier is True and isinstance(refused, BudgetError)
    state = p.status("owner")
    assert (state["stop_cause"], state["stop_code"]) == ("provider", "provider_402")
    assert state["retry_at"] == profile.clock[0] + HOUR


def test_a_mail_the_provider_refuses_is_taken_last_by_the_next_run(profile):
    provider = profile.provider

    def handler(request):
        provider.status = 429 if b"bad" in request.content else 200
        return provider(request)

    profile.client._client._http._transport = httpx.MockTransport(handler)
    worker = Analyzer(profile.client, text={"bad": "bad"})
    with pytest.raises(BudgetError):
        analyze(worker, "bad", "b", "c")
    profile.clock[0] += HOUR + 1
    worker.seen.clear()
    analyze(worker, "bad", "b", "c")
    assert worker.seen == ["b", "c"]
    assert p.status("owner")["stop_cause"] == ""
    worker.seen.clear()
    with pytest.raises(BudgetError):
        analyze(worker, "bad")
    assert worker.seen == ["bad"]
    assert failures()["bad"] == 0


OLD_SCHEMA = """CREATE TABLE preparation_state (
    owner TEXT PRIMARY KEY, paused INTEGER NOT NULL DEFAULT 0,
    run_id TEXT, running INTEGER NOT NULL DEFAULT 0, attempted INTEGER NOT NULL DEFAULT 0,
    completed INTEGER NOT NULL DEFAULT 0, failed INTEGER NOT NULL DEFAULT 0,
    item_limit INTEGER NOT NULL DEFAULT 25, stop_reason TEXT NOT NULL DEFAULT '',
    pid INTEGER, started REAL)"""


def test_a_pause_saved_by_an_earlier_release_waits_for_a_person(ledger):
    with ledger.begin() as conn:
        conn.exec_driver_sql(OLD_SCHEMA)
        conn.exec_driver_sql(
            "INSERT INTO preparation_state(owner,paused,stop_reason) VALUES ('owner',1,'budget')"
        )
    with pytest.raises(p.PreparationStopped), p.preparation_run("owner"):
        pass
    state = p.status("owner")
    assert (state["paused"], state["stop_cause"], state["stopped_at"]) == (True, "person", None)
    p.unpause("owner")
    with p.preparation_run("owner"):
        p.check_dispatch()
    state = p.status("owner")
    assert (state["paused"], state["stop_cause"]) == (False, "")


def test_a_start_date_leaves_older_mail_alone_until_an_earlier_one(profile, monkeypatch):
    from zylch.memory import join
    from zylch.memory.mnemonic import authorization
    from zylch.rpc import preparation as rpc
    from zylch.storage.storage import Storage

    monkeypatch.setattr(rpc, "get_owner_id", lambda: "owner")
    monkeypatch.setattr(authorization, "_current_owners", lambda: {"owner"})
    seed_mail("old", datetime(2026, 10, 21))
    seed_mail("new", datetime(2026, 12, 2))
    p.pause("owner")

    def pickers():
        store = Storage()
        return (
            [row["id"] for row in store.get_unprocessed_emails("owner")],
            [row["id"] for row in store.get_unprocessed_emails_for_task("owner")],
        )

    result = asyncio.run(rpc.METHODS["preparation.unpause"]({"since": "2026-12-01"}, None))
    assert (result["paused"], result["analyze_since"]) == (False, "2026-12-01T00:00:00")
    assert result["pending"] == 2 and result["left_out"] == 2  # memory and tasks
    assert pickers() == (["new"], ["new"])
    assert join._unprocessed("email") == {"new"}
    worker = Analyzer(profile.client)
    tick(profile, worker)
    assert worker.seen == ["new"]
    assert join._unprocessed("email") == set()
    # No date keeps the saved one, also over a later pause.
    p.pause("owner")
    result = asyncio.run(rpc.METHODS["preparation.unpause"]({}, None))
    assert (result["paused"], result["analyze_since"]) == (False, "2026-12-01T00:00:00")
    assert result["left_out"] == 2
    with pytest.raises(ValueError):
        asyncio.run(
            rpc.METHODS["preparation.unpause"]({"since": "2026-01-01", "all_mail": True}, None)
        )
    result = asyncio.run(rpc.METHODS["preparation.unpause"]({"all_mail": True}, None))
    assert result["analyze_since"] is None and result["left_out"] == 0
    tick(profile, worker)
    assert worker.seen == ["new", "old"]
