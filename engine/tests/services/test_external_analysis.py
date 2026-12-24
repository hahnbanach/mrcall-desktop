"""One analysis batch answered by a fake job: no provider, a clock the test controls."""

import asyncio
import json
import threading
import time
from datetime import date

import pytest

from zylch.llm import external
from zylch.services import external_analysis, preparation

OWNER = "external-owner"


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture(autouse=True)
def db(tmp_path, monkeypatch):
    from zylch.storage import database

    monkeypatch.setenv("ZYLCH_DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setenv("OWNER_ID", OWNER)
    monkeypatch.setenv("PREPARATION_BATCH_SIZE", "20")
    database.dispose_engine()
    database.init_db()
    yield
    external_analysis._runs.clear()
    database.dispose_engine()


def test_paid_transports_are_refused_inside_a_run():
    from zylch.llm.client import LLMClient

    token = external.bind(external.ExternalRun(OWNER, None))
    try:
        for transport in ("direct", "proxy", "openrouter", "openai_voice"):
            with pytest.raises(preparation.PreparationStopped, match="refused"):
                LLMClient(transport=transport, api_key="k", model="m")
        assert LLMClient(transport="external", model="m").transport == "external"
    finally:
        external._run.reset(token)
    with pytest.raises(preparation.PreparationStopped, match="only inside"):
        LLMClient(transport="external", model="m")


def test_a_client_built_outside_the_run_cannot_be_used_inside_it():
    from zylch.llm.client import LLMClient

    client = LLMClient(transport="direct", api_key="k", model="claude-sonnet-4-5")
    token = external.bind(external.ExternalRun(OWNER, None))
    try:
        with pytest.raises(preparation.PreparationStopped, match="refused"):
            client.create_message_sync(messages=[{"role": "user", "content": "x"}])
    finally:
        external._run.reset(token)


def waiting(run, count):
    """Ask ``count`` requests from their own threads; return threads and outcomes."""
    outcomes = []

    def ask(i):
        try:
            outcomes.append((i, run.ask("s", f"p{i}", 10)))
        except external.AgentStopped as error:
            outcomes.append((i, str(error)))

    threads = [threading.Thread(target=ask, args=(i,), daemon=True) for i in range(count)]
    for thread in threads:
        thread.start()
    return threads, outcomes


def take(run):
    deadline = time.time() + 5
    while time.time() < deadline:
        request = run.take()
        if request:
            return request
        time.sleep(0.01)
    raise AssertionError("no request offered")


def test_the_unfetched_limit_does_not_count_the_wait_behind_a_slow_call():
    clock = Clock()
    run = external.ExternalRun(OWNER, None, max_seconds=10_000, clock=clock)
    threads, outcomes = waiting(run, 5)
    for _ in range(5):
        request = take(run)
        clock.now += 250  # longer than the 60 s limit while the others wait
        time.sleep(0.15)
        assert run.answer(request["request_id"], "ok")
    for thread in threads:
        thread.join(5)
    assert run.stopped is None
    assert [answer for _, (answer, _f, _u) in outcomes] == ["ok"] * 5


def test_an_unfetched_request_ends_the_batch_and_blames_nothing():
    clock = Clock()
    run = external.ExternalRun(OWNER, None, clock=clock)
    threads, outcomes = waiting(run, 3)
    time.sleep(0.15)
    clock.now += 61
    for thread in threads:
        thread.join(5)
    assert len(outcomes) == 3 and all("No job fetched" in text for _, text in outcomes)
    assert preparation.status(OWNER)["agent_stop_code"] == ""


# ─── a batch through the engine's own admission ──────────────────────


class Worker:
    """The task processor's shape: one item, one ``task_decision`` request."""

    owner_id = OWNER

    @preparation.bounded_item()
    async def _analyze_event(self, kind, data):
        from zylch.llm.client import make_llm_client
        from zylch.llm.usage import call_site

        schema = {
            "type": "object",
            "properties": {"task_action": {"type": "string", "enum": ["none", "create"]}},
            "required": ["task_action"],
        }
        try:
            with call_site("task.detect"):
                response = await make_llm_client().create_message(
                    messages=[{"role": "user", "content": data["id"]}],
                    tools=[{"name": "task_decision", "input_schema": schema}],
                    max_tokens=100,
                )
        except preparation.batch_stops():
            raise
        except Exception:
            return None
        if response.stop_reason != "tool_use" or data["id"].startswith("deferred"):
            return None  # "deferred": a right answer the engine could not act on
        return response.content[0].input


RIGHT = json.dumps({"task_action": "none"})


def batch(ids, reply, clock=None, **options):
    """Run one batch over ``ids``; ``reply(request)`` answers like the job would."""
    clock = clock or Clock()
    run = external.ExternalRun(OWNER, None, clock=clock, max_seconds=100_000, **options)
    results, asked = {}, []

    async def items():
        worker = Worker()
        for item in ids:
            results[item] = await worker._analyze_event("email", {"id": item})

    def engine():
        external.bind(run)
        try:
            with preparation.preparation_run(OWNER):
                asyncio.run(items())
        except preparation.PreparationStopped as error:
            results["stopped"] = str(error)
        finally:
            run.finished.set()

    thread = threading.Thread(target=engine, daemon=True)
    thread.start()
    deadline = time.time() + 30
    while not run.finished.is_set() and time.time() < deadline:
        request = run.take()
        if request:
            item = request["prompt"].split("\n")[0]
            asked.append(item)
            kind, value = reply(item)
            if kind == "silent":
                clock.now += 301
            else:
                assert run.answer(request["request_id"], **{kind: value})
        time.sleep(0.005)
    thread.join(5)
    assert run.finished.is_set()
    return results, asked


def rows():
    from zylch.storage.database import get_engine

    with get_engine().connect() as conn:
        return {
            r["source"]: dict(r)
            for r in conn.exec_driver_sql("SELECT * FROM preparation_attempts").mappings()
        }


def sql(statement):
    from zylch.storage.database import get_engine

    with get_engine().begin() as conn:
        conn.exec_driver_sql(statement)


def free(source):
    row = rows()[source]
    return (row["failures"], row["wrong"], row["inflight"])


def test_a_right_answer_completes_and_records_a_free_usage_row():
    from zylch.storage.database import get_engine

    results, _ = batch(["a"], lambda item: ("answer", f"```json\n{RIGHT}\n```"))
    assert results["a"] == {"task_action": "none"}
    with get_engine().connect() as conn:
        usage = conn.exec_driver_sql(
            "SELECT transport, model, call_site, est_cost_usd FROM llm_usage"
        ).fetchall()
        reserved = conn.exec_driver_sql(
            "SELECT name FROM sqlite_master WHERE name='llm_budget_reservations'"
        ).first()
        assert not reserved or not conn.exec_driver_sql(
            "SELECT COUNT(*) FROM llm_budget_reservations"
        ).scalar()
    assert [tuple(r) for r in usage] == [
        ("claude-subscription", "claude-subscription", "task.detect", 0.0)
    ]
    status = preparation.status(OWNER)
    assert status["job_last_success"] and status["agent_stop_code"] == ""


@pytest.mark.parametrize("code", ["quota", "login", "isolation", "error"])
def test_an_agent_failure_ends_the_batch_and_charges_nothing(code):
    results, asked = batch(["a", "b"], lambda item: ("failure", code))
    assert asked == ["a"] and "stopped" in results
    assert free("a") == (0, 0, 0)
    status = preparation.status(OWNER)
    assert status["agent_stop_code"] == code and status["failed_items"] == []
    # The next batch starts again, and a right answer clears the code.
    results, _ = batch(["a"], lambda item: ("answer", RIGHT))
    assert results["a"] and preparation.status(OWNER)["agent_stop_code"] == ""


def test_after_four_expired_requests_on_one_mail_the_fifth_succeeds():
    for _ in range(4):
        batch(["a"], lambda item: ("silent", None))
        assert preparation.status(OWNER)["agent_stop_code"] == "deadline"
        assert free("a") == (0, 0, 0)
    results, _ = batch(["a"], lambda item: ("answer", RIGHT))
    assert results["a"] == {"task_action": "none"}


def test_a_restart_with_a_request_out_charges_nothing():
    from zylch.storage.database import get_engine

    batch(["a"], lambda item: ("failure", "quota"))
    # The state a killed daemon leaves: an external item still in flight.
    with get_engine().begin() as conn:
        conn.exec_driver_sql("UPDATE preparation_attempts SET inflight=1, external=1")
        conn.exec_driver_sql("UPDATE preparation_state SET running=1, pid=999999999")
    with preparation.preparation_run(OWNER):
        pass
    assert free("a") == (0, 0, 0)


def test_an_answer_is_taken_once():
    clock = Clock()
    run = external.ExternalRun(OWNER, None, clock=clock)
    threads, outcomes = waiting(run, 1)
    request = take(run)
    assert not run.answer("unknown", "x")
    assert run.answer(request["request_id"], "first")
    assert not run.answer(request["request_id"], "second")
    threads[0].join(5)
    assert outcomes[0][1][0] == "first"


def later():
    """Skip the retry backoff of the mails that got no usable answer."""
    sql("UPDATE preparation_attempts SET retry_at=0")


def test_a_bad_mail_does_not_stop_the_queue_and_is_set_aside_after_three():
    def reply(item):
        return ("answer", "not json" if item == "bad" else RIGHT)

    for i in range(3):
        if i:
            later()
        results, _ = batch(["bad", f"good{i}"], reply)
        assert results[f"good{i}"] and "stopped" not in results
    assert free("bad")[0] == 3
    later()
    _, asked = batch(["bad"], reply)
    assert asked == [] and len(preparation.status(OWNER)["failed_items"]) == 1


def test_a_mail_that_always_times_out_does_not_stop_the_others():
    def reply(item):
        return ("failure", "timeout") if item == "slow" else ("answer", RIGHT)

    for i in range(3):
        if i:
            later()
        results, _ = batch(["slow", f"good{i}"], reply)
        assert results[f"good{i}"] and "stopped" not in results
    assert free("slow")[0] == 3
    assert preparation.status(OWNER)["agent_stop_code"] == ""


@pytest.mark.parametrize(
    "outcome,code", [(("failure", "timeout"), "timeout"), (("answer", "no"), "format")]
)
def test_five_mails_without_a_usable_answer_stop_the_agent_with_their_own_code(outcome, code):
    ids = [f"m{i}" for i in range(7)]
    results, asked = batch(ids, lambda item: outcome)
    assert asked == ids[:5] and "stopped" in results
    assert preparation.status(OWNER)["agent_stop_code"] == code
    assert all(rows()[i]["failures"] == 0 for i in ids[:5])


def test_the_batch_ends_at_its_item_limit():
    results, asked = batch(["a", "b", "c"], lambda item: ("answer", RIGHT), limit=2)
    assert asked == ["a", "b"] and results["c"] is None


def test_the_job_gets_its_requests_and_the_mail_loop_keeps_running(monkeypatch):
    from zylch.services import process_pipeline

    async def pipeline(args, config, owner, progress=None, errors_out=None):
        worker = Worker()
        await worker._analyze_event("email", {"id": "a"})
        return "done"

    monkeypatch.setattr(process_pipeline, "_run_pipeline", pipeline)

    async def job():
        assert await external_analysis.next_request(OWNER, 0, "done") == {
            "running": False,
            "request": None,
        }
        assert await external_analysis.start(OWNER, "2026-12-01") == {"started": True}
        assert await external_analysis.start(OWNER, "2026-12-01") == {
            "started": False,
            "reason": "busy",
        }
        first = await external_analysis.next_request(OWNER, 5)
        assert first["running"] and set(first["request"]) == {
            "request_id",
            "system",
            "prompt",
            "max_tokens",
        }
        # A request is out: the pipeline is held by a run that fetches no mail.
        assert process_pipeline._pipeline_lock.locked()
        assert external_analysis.holds_pipeline()
        request_id = first["request"]["request_id"]
        usage = {"input_tokens": 7, "output_tokens": 3}
        assert external_analysis.answer(OWNER, request_id, RIGHT, usage=usage) == {
            "accepted": True
        }
        assert external_analysis.answer(OWNER, request_id, RIGHT) == {"accepted": False}
        while (await external_analysis.next_request(OWNER, 1))["running"]:
            pass

    asyncio.run(job())
    assert not process_pipeline._pipeline_lock.locked()
    assert not external_analysis.holds_pipeline()
    status = preparation.status(OWNER)
    assert status["mode"] == "external" and status["backlog_state"] == "done"
    assert status["job_last_contact"] and status["pending_new"] == 0


def test_an_external_run_neither_obeys_nor_clears_a_pause():
    preparation.pause(OWNER)
    results, _ = batch(["a"], lambda item: ("answer", RIGHT))
    assert results["a"] and preparation.status(OWNER)["paused"]


def test_a_dead_job_charges_nothing_and_frees_the_pipeline():
    clock = Clock()
    run = external.ExternalRun(OWNER, None, clock=clock, max_seconds=100_000)

    async def one():
        await Worker()._analyze_event("email", {"id": "a"})

    def engine():
        external.bind(run)
        with pytest.raises(preparation.PreparationStopped):
            with preparation.preparation_run(OWNER):
                asyncio.run(one())
        run.finished.set()

    thread = threading.Thread(target=engine, daemon=True)
    thread.start()
    while run._offered is None:
        time.sleep(0.01)
    clock.now += 61
    thread.join(10)
    assert run.finished.is_set() and free("a") == (0, 0, 0)
    assert preparation.status(OWNER)["running"] is False


# ─── the real pipeline, from external_start to the last answer ───────


def test_a_deadline_left_by_a_dead_job_ends_when_the_next_run_starts():
    batch(["a"], lambda item: ("silent", None))
    assert preparation.status(OWNER)["agent_stop_code"] == "deadline"
    preparation.external_accepted(OWNER, date(2026, 12, 2), None)
    assert preparation.status(OWNER)["agent_stop_code"] == ""
    batch(["a"], lambda item: ("failure", "quota"))
    preparation.external_accepted(OWNER, date(2026, 12, 2), None)
    assert preparation.status(OWNER)["agent_stop_code"] == "quota"  # any other code stands


def test_mails_failed_since_the_last_accepted_answer_are_counted_past_the_list_limit():
    batch(["x"], lambda item: ("answer", RIGHT))
    sql(
        "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i+1 FROM n WHERE i<150) "
        "INSERT INTO preparation_attempts(owner,stage,source,failures) "
        f"SELECT '{OWNER}', 'memory:email', 'old' || i, 9 FROM n"
    )
    assert preparation.status(OWNER)["failed_since_success"] == 0
    batch(["a", "b"], lambda item: ("answer", "not json"))
    status = preparation.status(OWNER)
    assert status["failed_since_success"] == 2 and len(status["failed_items"]) == 100
    batch(["c"], lambda item: ("answer", RIGHT))
    assert preparation.status(OWNER)["failed_since_success"] == 0


def test_the_first_failure_time_stands_until_an_accepted_answer(monkeypatch):
    now = [1_800_000_000.0]
    monkeypatch.setattr(preparation.time, "time", lambda: now[0])

    def first():
        return preparation.status(OWNER)["first_failure_since_success"]

    assert first() is None
    batch(["a"], lambda item: ("answer", "not json"))
    at_first = first()
    assert at_first == "2027-01-15T08:00:00Z"
    now[0] += 3600
    batch(["a", "b"], lambda item: ("answer", "not json"))
    assert preparation.status(OWNER)["failed_since_success"] == 2 and first() == at_first
    batch(["c"], lambda item: ("answer", RIGHT))
    assert first() is None


def test_a_paid_run_sets_no_first_failure_time():
    class Paid:
        owner_id = OWNER

        @preparation.bounded_item("memory:email")
        async def process(self, data):
            return False

    with preparation.preparation_run(OWNER):
        asyncio.run(Paid().process({"id": "a"}))
    status = preparation.status(OWNER)
    assert rows()["a"]["failures"] == 1
    assert status["failed_since_success"] == 0 and status["first_failure_since_success"] is None


def test_an_empty_result_that_is_not_the_models_fault_is_not_a_wrong_format():
    ids = [f"deferred{i}" for i in range(6)]
    results, asked = batch(ids, lambda item: ("answer", RIGHT))
    assert asked == ids and "stopped" not in results
    assert [free(i) for i in ids] == [(1, 0, 0)] * 6
    status = preparation.status(OWNER)
    assert status["agent_stop_code"] == "" and status["job_last_success"] is None
    assert status["failed_since_success"] == 6


def test_an_extraction_the_engine_cannot_read_is_a_wrong_format(mailbox):
    mail(mailbox, "new", "t1", 3)

    def reply(request):
        if "`task_decision`" in request["prompt"]:
            return plain_reply(request)
        return "#IDENTIFIER\nName: A\n#IDENTIFIER\nName: B"

    asyncio.run(drive(reply, since="2026-12-02", limit=50))
    from zylch.storage.database import get_engine

    with get_engine().connect() as conn:
        memory = conn.exec_driver_sql(
            "SELECT wrong, failures, unanswered FROM preparation_attempts "
            "WHERE stage='memory:email'"
        ).fetchall()
    # The accepted task decision for the same mail leaves the memory item's count.
    assert [tuple(r) for r in memory] == [(1, 0, 0)]


def mail(storage, mid, thread, day, sender="client@example.org"):
    from datetime import datetime, timezone

    moment = datetime(2026, 12, day, 12, tzinfo=timezone.utc)
    storage.store_email(
        OWNER,
        {
            "id": mid,
            "thread_id": thread,
            "from_email": sender,
            "to_email": "me@example.com",
            "subject": f"subject {mid}",
            "date": moment.replace(tzinfo=None),
            "date_timestamp": int(moment.timestamp()),
            "body_plain": f"body-{mid} please send me the offer",
        },
    )
    return mid


@pytest.fixture
def mailbox(monkeypatch):
    from zylch.storage import storage as storage_module

    monkeypatch.setenv("EMAIL_ADDRESS", "me@example.com")
    monkeypatch.setenv("EMAIL_PASSWORD", "x")
    monkeypatch.setattr(storage_module, "_generate_email_embedding", lambda email: None)
    storage = storage_module.Storage.get_instance()
    storage.store_agent_prompt(OWNER, "task_email", "Decide whether the mail needs action.")
    storage.store_agent_prompt(OWNER, "memory_message", "Extract the people in the mail.")
    return storage


async def drive(reply, during=None, **start):
    """What the job does: start a batch and answer until the engine says it is over."""
    requests = []
    assert (await external_analysis.start(OWNER, **start))["started"]
    while True:
        step = await external_analysis.next_request(OWNER, 1)
        if not step["running"]:
            return requests
        request = step["request"]
        if not request:
            continue
        requests.append(request)
        if during:
            await during()
            during = None
        assert external_analysis.answer(OWNER, request["request_id"], reply(request))["accepted"]


def plain_reply(request):
    if "`task_decision`" in request["prompt"]:
        return json.dumps(
            {
                "task_action": "none",
                "action_required": False,
                "urgency": "low",
                "reason": "no",
                "suggested_action": "",
            }
        )
    return "SKIP"


def marks():
    from zylch.storage.database import get_engine

    with get_engine().connect() as conn:
        return {
            r[0]: (r[1] is not None, r[2] is not None)
            for r in conn.exec_driver_sql(
                "SELECT gmail_id, memory_processed_at, task_processed_at FROM emails"
            )
        }


def test_the_real_pipeline_runs_on_the_job_and_does_not_reopen_a_thread(mailbox, monkeypatch):
    from zylch.rpc import server_ws, setup

    mail(mailbox, "old", "t1", 2)
    mail(mailbox, "new", "t1", 3)
    mail(mailbox, "before", "t2", 1)
    synced = []

    async def intake():
        synced.append(True)
        return {"success": True, "result": {}}

    monkeypatch.setattr(setup, "email_intake_from_daemon", intake)

    async def sync_during_a_wait():
        await server_ws._mail_sync_tick()

    requests = asyncio.run(
        drive(plain_reply, during=sync_during_a_wait, since="2026-12-02", limit=50)
    )
    assert synced == [True]
    text = "\n".join(r["prompt"] for r in requests)
    assert "body-before" not in text  # older than `since`
    assert marks()["old"] == (True, True) and marks()["new"] == (True, True)
    assert marks()["before"] == (False, False)
    status = preparation.status(OWNER)
    assert status["agent_stop_code"] == "" and status["pending_new"] == 0, status

    # An older mail of a decided thread: memory reads it, task detection does not.
    mail(mailbox, "late", "t1", 2)
    requests = asyncio.run(drive(plain_reply, since="2026-12-02", limit=50))
    assert not [r for r in requests if "`task_decision`" in r["prompt"]], requests
    assert marks()["late"] == (True, True)


@pytest.mark.parametrize("provider", ["mrcall", "anthropic"])
def test_a_batch_needs_no_key_no_session_and_no_billing_server(
    mailbox, tmp_path, monkeypatch, provider
):
    profile = tmp_path / "profile"
    profile.mkdir()
    (profile / ".env").write_text(f"LLM_PROVIDER={provider}\nLLM_MODEL_PRESET=economy\n")
    monkeypatch.setenv("ZYLCH_PROFILE_DIR", str(profile))
    for key in ("ANTHROPIC_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    mail(mailbox, "new", "t1", 3)

    requests = asyncio.run(drive(plain_reply, since="2026-12-02", limit=50))

    assert requests and marks()["new"] == (True, True)
    assert preparation.status(OWNER)["agent_stop_code"] == ""


def test_a_backlog_batch_reads_its_range_and_makes_way_for_new_mail(mailbox):
    mail(mailbox, "b1", "t1", 2)
    mail(mailbox, "b2", "t2", 3)
    mail(mailbox, "fresh", "t3", 20)

    requests = asyncio.run(drive(plain_reply, since="2026-12-01", until="2026-12-10", limit=50))
    # New mail waits: the backlog batch analyses no mail.
    assert not [r for r in requests if "body-" in r["prompt"]], requests
    status = preparation.status(OWNER)
    assert status["pending_backlog"] == 2 and status["pending_new"] is None


def test_a_hosted_engine_keeps_the_mail_under_another_owner_than_the_account(mailbox, monkeypatch):
    # OWNER_ID is the signed-in account; mail lies under the e-mail address,
    # which is the owner every caller passes.
    account = "hosted-account"
    monkeypatch.setenv("OWNER_ID", account)
    monkeypatch.setenv("EMAIL_ADDRESS", OWNER)
    mail(mailbox, "new", "t1", 20)
    mail(mailbox, "older", "t2", 3)

    # The older mail is a backlog batch, which makes way while new mail waits.
    requests = asyncio.run(drive(plain_reply, since="2026-12-01", until="2026-12-10", limit=50))
    assert not [r for r in requests if "body-" in r["prompt"]], requests

    requests = asyncio.run(drive(plain_reply, since="2026-12-10", limit=50))
    assert any("body-new" in r["prompt"] for r in requests), requests
    assert marks() == {"new": (True, True), "older": (False, False)}
    status = preparation.status(OWNER)
    assert status["pending_new"] == 0 and status["pending_backlog"] == 1, status

    mail(mailbox, "later", "t3", 21)
    assert preparation.status(OWNER)["pending_new"] == 1
    from zylch.storage.database import get_engine

    with get_engine().connect() as conn:
        for table in ("preparation_state", "preparation_attempts"):
            owners = conn.exec_driver_sql(f"SELECT DISTINCT owner FROM {table}").fetchall()
            assert [r[0] for r in owners] == [account], table
