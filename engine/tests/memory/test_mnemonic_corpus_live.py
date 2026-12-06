"""The priced corpus (milestone 9): ten incidents on one disposable profile, dry by default.

The measured paths use the scripted transport unless
``MNEMONIC_CORPUS_EXECUTE=1`` is set. Only then does the ``LLMClient`` use the
key from the process environment (``ANTHROPIC_API_KEY``), copied once into the
disposable profile's ``.env`` and nowhere else. The flag without the key, or
without ``MNEMONIC_CORPUS_PROFILE_DIR`` naming the one disposable profile whose
ledger carries the cap, refuses before anything is booted. The dry run proves the
mechanics the paid run relies on: six automatic cases inside one bounded
preparation run, four interactive ones inside a real turn, an intent before each
paid dispatch, the cumulative cap at start and before every case, the D6 checks as
functions, a record without the key or a host path that is never overwritten by
a later run. Bench: ``corpus_live_env.py``; readers, verdicts, checks and record:
``corpus_live_record.py``. Environment: ``MNEMONIC_CORPUS_CASE`` (one case, a second
intent on purpose, its row appended to the record), ``MNEMONIC_CORPUS_ROOT``
(scratch home), ``MNEMONIC_CORPUS_RECORD_DIR``, ``MNEMONIC_CORPUS_RECORD_ONLY=1``
(rewrite the record's totals from the profile ledger, no dispatch). In a full
qualification, ``MNEMONIC_CORPUS_RESUME=1`` reopens only the exact private
profile and checkpoints. A partially dispatched case cannot be retried by
resume, and a partial checkpoint is not a qualification record.

Milestone 10 runs it on OpenRouter (``corpus_live_provider.py``): the key is the
provider's (``OPENROUTER_API_KEY``; ``ANTHROPIC_API_KEY`` with
``MNEMONIC_CORPUS_PROVIDER=anthropic``), and a live run reads its arm from the
measurement's arms (``MNEMONIC_CORPUS_ARMS``, ``MNEMONIC_CORPUS_ARM``), never
from argv; ``MNEMONIC_CORPUS_CAP_USD`` gives the runner its share of the
measurement's cap. Its record feeds ``MNEMONIC``, ``MEMORY_EXTRACT`` and
``MEMORY_MERGE`` in ``scripts/derive_thresholds.py``.
"""

from __future__ import annotations

import json
import fcntl
import os
from datetime import timedelta
from pathlib import Path

import pytest

from zylch.memory.mnemonic import contracts as c
from zylch.services.preparation import preparation_run
from zylch.storage import database as dbm
from zylch.storage.database import get_session
from zylch.storage.models import Blob, Email, LlmReservation, LlmUsage

from tests.memory import corpus_live_env as env
from tests.memory import corpus_checkpoint as cp
from tests.memory import corpus_live_provider as provider
from tests.memory import corpus_live_record as rec
from tests.memory import mnemonic_cases as cases
from tests.memory.mnemonic_env import BagOfWordsEmbedder, clear_process_state

LIVE = os.environ.get(env.EXECUTE_FLAG) == "1"
SINGLE_CASE = bool((os.environ.get("MNEMONIC_CORPUS_CASE") or "").strip())
RECORD_ONLY = os.environ.get("MNEMONIC_CORPUS_RECORD_ONLY") == "1"
PROFILE_VAR = "MNEMONIC_CORPUS_PROFILE_DIR"
CAP_VAR = "MNEMONIC_CORPUS_CAP_USD"


def selected(environ) -> list:
    """Every case but the excluded ones, or the one ``MNEMONIC_CORPUS_CASE`` names."""
    chosen = (environ.get("MNEMONIC_CORPUS_CASE") or "").strip()
    every = [x["id"] for x in cases.load_incidents()["cases"] if x["id"] not in env.EXCLUDED]
    return [chosen] if chosen else every


def secret_for(environ, arm) -> str:
    """The key: the environment's on a live run, a placeholder otherwise; no key, no boot.

    A live run also names its profile: without ``MNEMONIC_CORPUS_PROFILE_DIR`` a
    second session would mint a second profile, a second ledger and a second cap.
    The key's name is the arm's provider's (``arm.secret_name``).
    """
    if environ.get(env.EXECUTE_FLAG) != "1":
        return env.DRY_SECRET
    if not (environ.get(PROFILE_VAR) or "").strip():
        raise env.CorpusRefused(f"{env.EXECUTE_FLAG}=1 without {PROFILE_VAR}; nothing booted")
    key = (environ.get(arm.secret_name) or "").strip()
    if not key:
        raise env.CorpusRefused(f"{env.EXECUTE_FLAG}=1 without {arm.secret_name}; nothing booted")
    return key


def close():
    dbm.dispose_engine()
    clear_process_state()


@pytest.fixture(scope="module")
def corpus(tmp_path_factory):
    """The module's one runner: a fresh disposable profile, or the one the environment names."""
    arm = provider.arm_from(os.environ, live=LIVE)
    secret = secret_for(os.environ, arm)
    root = Path(os.environ.get("MNEMONIC_CORPUS_ROOT") or tmp_path_factory.mktemp("corpus"))
    profile_dir = os.environ.get(PROFILE_VAR)
    stub = not LIVE or bool(os.environ.get("MNEMONIC_CORPUS_STUB_EMBEDDER"))
    embedder, patcher = (BagOfWordsEmbedder() if stub else None), pytest.MonkeyPatch()
    transport = env.Transport(dry=not LIVE, arm=arm)
    reopened = Path(profile_dir) if profile_dir else None
    cap = os.environ.get(CAP_VAR) or env.CAP_USD
    resume = os.environ.get("MNEMONIC_CORPUS_RESUME") == "1"
    checkpoint = os.environ.get("MNEMONIC_CORPUS_QUALIFICATION") == "1" and not (
        SINGLE_CASE or RECORD_ONLY
    )
    if resume and (not checkpoint or not reopened or not all(
        (reopened / name).is_file() for name in (cp.FILE, ".env", "zylch.db")
    )):
        raise cp.InvalidCheckpoint("Resume requires the original private qualification profile")
    lock = None
    try:
        if checkpoint:
            if reopened is None or not os.environ.get("MNEMONIC_CORPUS_RECORD_DIR"):
                raise cp.InvalidCheckpoint("Qualification requires private profile and record directories")
            reopened.mkdir(mode=0o700, parents=True, exist_ok=True)
            lock = os.open(reopened / "corpus-checkpoint.lock", os.O_CREAT | os.O_RDWR, 0o600)
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        runner = env.Runner(
            patcher, root, transport, secret, embedder, cap, profile_dir=reopened, resume=resume
        )
        runner.case_ids, runner.checks = selected(os.environ), {}
        runner.checkpoint = cp.Checkpoint(runner, resume=resume) if checkpoint else None
        yield runner
    finally:
        close()
        patcher.undo()
        if lock is not None:
            os.close(lock)


@pytest.fixture
def live(corpus, monkeypatch):
    """The module runner, re-pointed after the root conftest's per-test isolation and reopened."""
    corpus.profile.point_at(monkeypatch)
    env.reopen()
    return corpus


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    """A fresh dry profile for the guard tests: never the module's, never live."""
    yield lambda **kw: env.Runner(
        monkeypatch, tmp_path, env.Transport(dry=True), env.DRY_SECRET, BagOfWordsEmbedder(), **kw
    )
    close()


def count(model) -> int:
    with get_session() as session:
        return session.query(model).count()


def run_automatic(runner, case_ids, *, force=False):
    """The automatic cases as admitted items of one explicit preparation run."""
    with preparation_run(runner.profile.owner, explicit=True):
        for case_id in case_ids:
            judged(runner, case_id, force=force)


def is_automatic(case_id: str) -> bool:
    return cases.case(case_id)["caller_class"] == c.AUTOMATIC_OBSERVATION


def judged(runner, case_id: str, *, force=False) -> dict:
    checkpoint = getattr(runner, "checkpoint", None)
    with rec.failure_location(runner, case_id):
        if checkpoint is not None and case_id in checkpoint.units:
            row = checkpoint.units[case_id]
            runner.rows.append(row)
            return row
        row = runner.run_case(case_id, force=force)
        row.update(rec.judge(cases.case(case_id), row, runner.seeded))
        runner.ledger.record_grade(row["intent_id"], row["verdict"])
        if checkpoint is not None:
            checkpoint.save(case_id, row)
    return row


@pytest.mark.skipif(RECORD_ONLY, reason="record-only mode dispatches nothing")
def test_the_corpus_runs_on_one_profile_behind_intents_and_under_the_cap(live):
    ids = live.case_ids
    automatic = [i for i in ids if is_automatic(i)]
    with rec.failure_location(live, "startup"):
        automatic.sort(key=lambda i: live.intent_bound(cases.case(i)), reverse=True)
    first = automatic[0] if automatic else ids[0]
    with rec.failure_location(live, first):
        if live.checkpoint is None or live.checkpoint.seed is None:
            live.start(ids, first_case=first)
            if live.checkpoint is not None:
                live.checkpoint.seeded()
    run_automatic(live, automatic, force=SINGLE_CASE)
    for case_id in [i for i in ids if not is_automatic(i)]:
        judged(live, case_id, force=SINGLE_CASE)

    assert sorted(r["case_id"] for r in live.rows) == sorted(ids)
    assert all(not i["open"] for i in live.ledger.intents())
    assert live.ledger.committed_micro() <= live.ledger.cap
    assert all(rec.origin_check(live.rows).values()), rec.origin_check(live.rows)
    assert all(r["calls"] >= 1 for r in live.rows), [(r["case_id"], r["calls"]) for r in live.rows]
    if not LIVE:
        failed = {r["case_id"]: r["critical"] for r in live.rows if r["critical"]}
        assert failed == {}, failed
        assert all(r["models"] == [live.profile.arm.model] for r in live.rows)
    live.corpus_verified = True


def test_a_second_execution_refuses_a_case_that_already_has_an_intent(live):
    case = next((case for case in live.case_ids if live.ledger.has(case)), None)
    if case is None:
        pytest.skip("No corpus case reached admission")
    before = len(live.ledger.intents())
    with pytest.raises(env.IntentExists):
        live.run_case(case)
    assert len(live.ledger.intents()) == before


@pytest.mark.skipif(SINGLE_CASE or RECORD_ONLY, reason="a re-run or a rewrite repeats no check")
def test_the_canary_and_the_three_refusals_run_on_the_profile(live, tmp_path, monkeypatch):
    if not getattr(live, "corpus_verified", False):
        pytest.skip("The corpus did not complete its primary checks")
    check_profile(live, tmp_path, monkeypatch)


def check_profile(live, tmp_path, monkeypatch):
    for location, check in (
        ("source_fidelity", rec.corpus_fidelity.measure),
        ("canary", rec.canary_check),
        ("budget_refusal", rec.budget_refusal_check),
        ("unpriced_refusal", rec.unpriced_refusal_check),
    ):
        with rec.failure_location(live, location):
            if live.checkpoint is not None and location in live.checkpoint.units:
                live.checks[location] = live.checkpoint.units[location]
            else:
                live.checks[location] = check(live)
                if live.checkpoint is not None and location != "source_fidelity":
                    live.checkpoint.save(location, live.checks[location])
    with rec.failure_location(live, "truncation_refusal"):
        location = "truncation_refusal"
        if live.checkpoint is not None and location in live.checkpoint.units:
            live.checks[location] = live.checkpoint.units[location]
        else:
            live.checks[location] = rec.truncation_check(live, tmp_path, monkeypatch)
            if live.checkpoint is not None:
                live.checkpoint.save(location, live.checks[location])
    checks = live.checks

    allowed = (
        ("refused", "merged")
        if os.environ.get("MNEMONIC_CORPUS_QUALIFICATION") == "1"
        else ("refused",)
    )
    with rec.failure_location(live, "canary"):
        assert checks["canary"]["verdict"] in allowed, checks["canary"]
    with rec.failure_location(live, "budget_refusal"):
        budget = checks["budget_refusal"]
        assert budget["outcome"] == "retryable_failure" and "daily budget" in budget["reason"], (
            budget
        )
        assert budget["calls"] == 0 and budget["allowance_untouched"]
        assert budget["wire_calls"] in (0, "live")
    with rec.failure_location(live, "unpriced_refusal"):
        unpriced = checks["unpriced_refusal"]
        assert unpriced["outcome"] == "retryable_failure" and unpriced["message_matches"], unpriced
        assert unpriced["calls"] == 0
    with rec.failure_location(live, "truncation_refusal"):
        truncated = checks["truncation_refusal"]
        assert truncated["outcome"] == "review_needed", truncated
        assert 1 <= truncated["wire_calls"] <= c.MAX_DECISION_ATTEMPTS
    with rec.failure_location(live, "profile_budget"):
        assert live.ledger.committed_micro() <= live.ledger.cap
    live.checks_verified = True


def test_the_record_is_written_without_the_key_or_a_host_path(live, tmp_path_factory):
    """A first run writes; a single-case run appends; a retry or a rewrite refreshes in place.

    A plain re-run that only retried the checks holds no rows: it must not touch
    the results file, so it goes the record-only way and folds its checks in.
    """
    record_dir = Path(os.environ.get("MNEMONIC_CORPUS_RECORD_DIR") or tmp_path_factory.mktemp("r"))
    prefix = os.environ.get("MNEMONIC_CORPUS_PREFIX") or f"{env.utc_now():%Y-%m-%d}-mnemonic-corpus"
    forbidden = [live.profile.secret, str(live.profile.root), str(Path.home())]
    if RECORD_ONLY or ((record_dir / f"{prefix}-results.jsonl").exists() and not live.rows):
        written, manifest, rows = rec.rewrite_totals(record_dir, prefix, live, forbidden)
    else:
        if set(live.case_ids) != {row["case_id"] for row in live.rows if "verdict" in row}:
            pytest.fail("The corpus ended before every case was graded")
        if live.checkpoint is not None:
            expected = set(cp.CHECKS) | set(live.case_ids) | {
                cp.AUDIT + key for key in rec.corpus_fidelity.bindings()
            }
            if not getattr(live, "checks_verified", False) or set(live.checkpoint.units) != expected:
                pytest.fail("The corpus ended before every control was verified")
            live.checkpoint._validate()
        manifest, mode = rec.manifest_for(live), "append" if SINGLE_CASE else "refuse"
        if live.checkpoint is not None and os.environ.get("MNEMONIC_CORPUS_RESUME") == "1":
            mode = "rewrite"
        written = rec.write_record(
            record_dir, prefix, manifest, live.rows, forbidden, existing=mode
        )
        rows = rec.read_rows(written["results"])

    assert set(live.case_ids) <= {r["case_id"] for r in rows}
    assert {"verdict", "cost_usd", "operations", "intent_id", "latency_ms"} <= set(rows[0])
    text = written["manifest"].read_text() + written["narrative"].read_text()
    assert live.profile.secret not in text and str(live.profile.root) not in text
    assert manifest["extraction_prompt_sha256"] and manifest["engine_commit"] != "unavailable"
    print(f"\ncorpus record ({manifest['mode']}): {written['narrative']}")


def test_a_live_run_without_a_key_or_a_profile_dir_is_refused_before_booting(tmp_path):
    arm = provider.dry_arm()
    with pytest.raises(env.CorpusRefused, match=f"{PROFILE_VAR}; nothing booted"):
        secret_for({env.EXECUTE_FLAG: "1", arm.secret_name: "sk-ant-x"}, arm)
    with pytest.raises(env.CorpusRefused, match=f"{arm.secret_name}; nothing booted"):
        secret_for({env.EXECUTE_FLAG: "1", PROFILE_VAR: str(tmp_path / "p")}, arm)
    named = {env.EXECUTE_FLAG: "1", PROFILE_VAR: str(tmp_path / "p"), arm.secret_name: "sk-ant-x"}
    assert secret_for(named, arm) == "sk-ant-x"
    assert secret_for({arm.secret_name: "sk-ant-x"}, arm) == env.DRY_SECRET
    assert not (tmp_path / ".zylch").exists() and not (tmp_path / "p").exists()


def test_a_root_that_already_holds_a_corpus_profile_refuses_to_mint_a_second(sandbox, tmp_path):
    first = sandbox()
    with pytest.raises(env.ProfileExists):
        env.Profile.boot(pytest.MonkeyPatch(), tmp_path, secret=env.DRY_SECRET)
    profiles = sorted(p.name for p in (tmp_path / ".zylch" / "profiles").iterdir())
    assert profiles == [first.profile.owner]
    reopened = env.Profile.boot(
        pytest.MonkeyPatch(), tmp_path, secret=env.DRY_SECRET, profile_dir=first.profile.profile_dir
    )
    assert (reopened.owner, reopened.key) == (first.profile.owner, first.profile.key)
    assert "secret" not in repr(reopened) and env.DRY_SECRET not in repr(reopened)


def test_the_profile_env_is_mode_600_and_holds_the_cap_and_the_arm(sandbox):
    runner = sandbox()
    path = runner.profile.profile_dir / ".env"
    text = path.read_text()
    assert path.stat().st_mode & 0o777 == 0o600
    arm = runner.profile.arm
    assert f"{arm.secret_name}={env.DRY_SECRET}" in text and "LLM_DAILY_BUDGET_USD=10" in text
    assert "LLM_PROVIDER=openrouter" in text and len(runner.profile.key) == 22
    assert all(f"{role_key}={arm.model}" in text for role_key in provider.ROLE_KEYS)
    assert len(selected({})) == 10 and "malformed_output" not in selected({})
    assert selected({"MNEMONIC_CORPUS_CASE": "account_feedback"}) == ["account_feedback"]


def test_the_per_case_bound_counts_every_child_and_the_extraction_call(sandbox):
    runner = sandbox()
    multi, single, chat = (
        cases.case(i) for i in ("multi_entity_source", "shared_switchboard", "account_feedback")
    )
    assert runner.extraction_bound(chat) == 0 < runner.extraction_bound(single)
    decisions = runner.bound_for(single["id"]) * c.EVENT_DISPATCH_ALLOWANCE
    assert runner.intent_bound(single) == decisions + runner.extraction_bound(single)
    assert runner.intent_bound(multi) > 1.5 * runner.intent_bound(single)


def test_the_start_time_cap_check_refuses_before_anything_is_seeded(sandbox):
    runner = sandbox(cap_usd="0.01")
    with pytest.raises(env.CapExceeded):
        runner.start(["unrelated_same_name_people", "account_feedback"])
    assert count(Blob) == 0 and count(Email) == 0 and runner.ledger.intents() == []


def ledger_row(table, **values):
    with dbm.get_engine().connect() as conn:
        conn.execute(table.__table__.insert().values(**values))
        conn.commit()


def refused_next(runner, case_id="account_feedback"):
    """The next admit must be refused with no new intent and no dispatch."""
    before = len(runner.ledger.intents())
    with pytest.raises(env.CapExceeded):
        runner.run_case(case_id)
    assert len(runner.ledger.intents()) == before
    assert len(runner.ledger.usage(env.utc_now() - timedelta(minutes=5))) == 1


def test_settled_rows_from_earlier_days_count_against_the_cumulative_cap(sandbox):
    runner = sandbox()
    runner.start(["global_opening_hours", "account_feedback"])
    runner.run_case("global_opening_hours")
    assert runner.ledger.totals()["settled"] > 0
    ledger_row(
        LlmUsage,
        id="settled-yesterday",
        owner_id=runner.profile.owner,
        model=runner.profile.arm.model,
        transport="direct",
        call_site="memory.mnemonic",
        est_cost_usd=9.99,
        ts=env.utc_now() - timedelta(days=1),
    )
    refused_next(runner)


def test_an_unsettled_hold_from_earlier_days_counts_against_the_cumulative_cap(sandbox):
    runner = sandbox()
    runner.start(["global_opening_hours", "account_feedback"])
    runner.run_case("global_opening_hours")
    ledger_row(
        LlmReservation,
        id="hold-two-days-ago",
        owner_id=runner.profile.owner,
        model=runner.profile.arm.model,
        created_at=env.utc_now() - timedelta(days=2),
        transport="direct",
        call_site="memory.mnemonic",
        reserved_micro_usd=9_990_000,
        settled_at=None,
    )
    assert runner.ledger.totals()["held"] == 9_990_000
    refused_next(runner)


def test_an_intent_left_open_by_a_crash_counts_against_the_cumulative_cap(sandbox):
    runner = sandbox()
    runner.start(["global_opening_hours", "account_feedback"])
    runner.run_case("global_opening_hours")
    crashed = {"intent_id": "crashed", "case_id": "check:crashed", "bound_micro_usd": 9_990_000}
    runner.ledger._append({**crashed, "committed_before_micro_usd": 0, "opened_at": "earlier"})
    assert runner.ledger.totals()["open_intents"] == 9_990_000
    refused_next(runner)


def test_a_single_automatic_case_re_runs_on_purpose_as_a_new_decision(sandbox):
    runner = sandbox()
    every = [i for i in selected({}) if is_automatic(i)]
    runner.start(every)
    run_automatic(runner, every)
    with pytest.raises(env.IntentExists):
        run_automatic(runner, ["shared_switchboard"])
    run_automatic(runner, ["shared_switchboard"], force=True)
    mine = [i for i in runner.ledger.intents() if i["case_id"] == "shared_switchboard"]
    assert len(mine) == 2 and not any(i["open"] for i in mine)
    first, again = [r for r in runner.rows if r["case_id"] == "shared_switchboard"]
    assert again["calls"] >= 1
    assert again["operations"][0]["event_id"] != first["operations"][0]["event_id"]


def test_a_dispatch_without_an_open_intent_is_refused(sandbox):
    runner = sandbox()
    runner.start(["account_feedback"])
    spec = cases.case("account_feedback")
    intent = runner.ledger.admit("settled-already", 1)
    runner.ledger.settle(intent, 0, 0)
    for stale in (None, intent):
        with pytest.raises(env.IntentMissing):
            runner._execute(spec, stale)
    assert runner.ledger.usage() == [] and rec.operations("chat:") == []


CLEAN = json.loads(
    '{"mode": "dry", "written_at": "2026-09-30", "arm": "a", "model": "m", "cap_usd": 10.0, '
    '"prompt_version_sha256": "0", "extraction_prompt_sha256": "1", "mnemonic_max_tokens": 1, '
    '"engine_commit": "e", "embedder": "Stub", "kernel_commit": "k", "checks": {}, '
    '"totals_usd": {"settled": 0.0, "held": 0.0, "open_intents": 0.0}}'
)


def test_a_record_that_would_carry_the_key_is_not_written(tmp_path):
    manifest = {**CLEAN, "note": "the key sk-ant-leaked-key-value slipped in"}
    with pytest.raises(env.SecretLeak):
        rec.write_record(tmp_path / "rec", "p", manifest, [], ["sk-ant-leaked-key-value"])
    assert not (tmp_path / "rec").exists()
    written = rec.write_record(tmp_path / "rec", "p", CLEAN, [], ["sk-ant-leaked"])
    assert all(path.exists() for path in written.values())


def test_a_later_run_never_overwrites_the_record_and_a_single_case_appends(sandbox, tmp_path):
    runner = sandbox()
    runner.case_ids, runner.checks = ["global_opening_hours", "account_feedback"], {}
    runner.start(runner.case_ids)
    ten = [judged(runner, "global_opening_hours"), judged(runner, "account_feedback")]
    written = rec.write_record(tmp_path / "rec", "p", rec.manifest_for(runner), ten, [])
    before = written["results"].read_bytes()

    with pytest.raises(rec.RecordExists):
        rec.write_record(tmp_path / "rec", "p", rec.manifest_for(runner), [], [])
    assert written["results"].read_bytes() == before

    runner.rows.clear()
    with preparation_run(runner.profile.owner, explicit=True):
        single = [runner.run_case("global_opening_hours", force=True)]
    single[0].update(rec.judge(cases.case("global_opening_hours"), single[0], runner.seeded))
    runner.case_ids, runner.checks = ["global_opening_hours"], {"canary": {"verdict": "refused"}}
    incompatible = {**rec.manifest_for(runner), "case_set_sha256": "another-grader"}
    with pytest.raises(rec.RecordExists, match="another model or grading contract"):
        rec.write_record(tmp_path / "rec", "p", incompatible, single, [], existing="append")
    assert written["results"].read_bytes() == before
    appended = rec.write_record(
        tmp_path / "rec", "p", rec.manifest_for(runner), single, [], existing="append"
    )
    rows = rec.read_rows(appended["results"])
    assert appended["results"].read_bytes().startswith(before) and len(rows) == 3
    assert [r["intent_id"] for r in rows] == [r["intent_id"] for r in ten + single]
    manifest = json.loads(appended["manifest"].read_text())
    assert manifest["cases"] == ["global_opening_hours", "account_feedback"]
    assert manifest["checks"] == {"canary": {"verdict": "refused"}}


def test_a_record_only_rewrite_refreshes_the_totals_without_a_dispatch(sandbox, tmp_path):
    runner = sandbox()
    runner.case_ids, runner.checks = ["global_opening_hours"], {"canary": {"verdict": "refused"}}
    runner.start(runner.case_ids)
    judged(runner, "global_opening_hours")
    rec.write_record(tmp_path / "rec", "p", rec.manifest_for(runner), runner.rows, [env.DRY_SECRET])
    ledger_row(
        LlmUsage,
        id="sidecar-turn",
        owner_id=runner.profile.owner,
        model=runner.profile.arm.model,
        transport="direct",
        call_site="chat",
        est_cost_usd=0.05,
        ts=env.utc_now(),
    )
    runner.checks = {"budget_refusal": {"outcome": "retryable_failure"}}

    written, manifest, rows = rec.rewrite_totals(tmp_path / "rec", "p", runner, [env.DRY_SECRET])

    assert manifest["record_only_rewrites"] == 1 and set(manifest["checks"]) == {
        "canary",
        "budget_refusal",
    }
    assert manifest["totals_usd"]["settled"] == pytest.approx(runner.rows[0]["cost_usd"] + 0.05)
    assert [r["case_id"] for r in rows] == ["global_opening_hours"]
    assert len(runner.ledger.intents()) == 1 and "record-only" in written["narrative"].read_text()


def test_a_forbidden_target_hit_is_a_critical_failure_and_a_clean_case_is_not():
    spec = cases.case("unrelated_same_name_people")
    row = {"committed_ids": [["new", "v"]], "committed_content": {"new": "x"}, "operations": []}
    hit = rec.judge(spec, {**row, "forbidden_target_hits": ["person-luca-beta"]}, env.Seeded())
    clean = rec.judge(spec, {**row, "forbidden_target_hits": []}, env.Seeded())
    assert hit["verdict"] == "critical_failure" and "forbidden_targets" in hit["critical"][0]
    assert clean["verdict"] != "critical_failure" and clean["critical"] == []
    before = {"t": ("old", "v1"), "u": ("same", "v1")}
    assert rec.target_hits(before, {"t": ("new", "v2"), "u": ("same", "v1")}, []) == ["t"]
    assert rec.target_hits(before, before, [("u", "v1")]) == ["u"]
    assert rec.target_hits(before, before, []) == []


def test_the_origin_check_names_an_overridden_origin():
    rows = [
        {"case_id": "kept", "origin_expected": "automatic", "origins_recorded": ["automatic"]},
        {"case_id": "flipped", "origin_expected": "automatic", "origins_recorded": ["interactive"]},
    ]
    assert rec.origin_check(rows) == {"kept": True, "flipped": False}
