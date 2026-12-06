"""The publisher resumes the native child under one admission, not a second payment."""

import json
import subprocess
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest

from .model_table_world import K3, load_job

job = load_job()
edges = job.edges_of


@pytest.fixture
def phases(monkeypatch):
    monkeypatch.setattr(job.deadline_of, "K3_CORPUS_LIMIT_MINUTES", 80)
    monkeypatch.setattr(job.deadline_of, "K3_CORPUS_PRIMARY_MINUTES", 45)


def test_two_actual_children_reuse_the_same_native_accounting(tmp_path, phases):
    starts = []

    def run(argv, **kwargs):
        contract = kwargs["env"]
        profile = Path(contract["MNEMONIC_CORPUS_PROFILE_DIR"])
        ledger = profile / "corpus-intents.jsonl"
        before = ledger.read_bytes() if ledger.is_file() else b""
        starts.append((profile, contract, before, kwargs["timeout"]))
        return edges.limited_run(argv, **kwargs)

    measure = edges.Measurement(tmp_path, Decimal("2"), K3, dry=True, run=run)
    measure.set_deadline(datetime.now(timezone.utc) + timedelta(minutes=90))
    result = measure("MNEMONIC", K3, {})
    first, second = starts
    profile = first[0]
    assert profile == second[0]
    assert first[1]["MNEMONIC_CORPUS_CAP_USD"] == second[1]["MNEMONIC_CORPUS_CAP_USD"] == "2"
    assert first[2] == b"" and second[2].count(b'"graded_intent_id"') == 10
    assert "MNEMONIC_CORPUS_RESUME" not in first[1] and second[1]["MNEMONIC_CORPUS_RESUME"] == "1"
    assert 0 < first[3] <= 45 * 60 - edges.GRACE_SECONDS
    assert 0 < second[3] < 80 * 60 - edges.GRACE_SECONDS
    assert not (profile / ".env").exists()
    journal = profile / "corpus-intents.jsonl"
    assert journal.read_bytes().startswith(second[2])
    ids = [
        row["case_id"]
        for row in map(json.loads, journal.read_text().splitlines())
        if "case_id" in row
    ]
    assert len(ids) == len(set(ids)) == 19
    assert (
        result["spent_usd"]
        == edges.corpus_intents_accounting(journal, edges.dt.current_case_ids("MNEMONIC"))[0]
    )
    assert [result["results"][role]["n"] for role in edges.common.CORPUS_ROLES] == [10, 6, 13]
    safe = (profile.parent / "corpus-progress.json").read_text()
    assert len(json.loads(safe)["cases"]) == 10 and len(json.loads(safe)["controls"]) == 10
    assert not any(token in safe for token in ("committed_content", "root", str(tmp_path), ".env"))


def test_late_admission_cannot_start_a_child(tmp_path, phases):
    def no_dispatch(*args, **kwargs):
        pytest.fail("The publisher attempted dispatch after its absolute deadline")

    measure = edges.Measurement(tmp_path, Decimal("2"), K3, dry=True, run=no_dispatch)
    measure.set_deadline(datetime.now(timezone.utc) + timedelta(seconds=edges.GRACE_SECONDS))
    with pytest.raises(edges.Incomplete, match="expired before dispatch") as caught:
        measure("MNEMONIC", K3, {})
    assert caught.value.spent_usd == 0


def test_time_spent_reaping_the_first_child_cannot_be_reused(tmp_path, monkeypatch, phases):
    stop = 0
    calls = []

    def run(command, **kwargs):
        nonlocal stop
        calls.append(kwargs["timeout"])
        stop = 80 * 60 - edges.GRACE_SECONDS
        raise subprocess.TimeoutExpired(command, kwargs["timeout"])

    monkeypatch.setattr(edges, "time", SimpleNamespace(monotonic=lambda: stop))
    monkeypatch.setattr(
        edges.corpus_attempt, "progress", lambda *_: {"cases": ["first"], "controls": []}
    )
    measure = edges.Measurement(tmp_path, Decimal("2"), K3, dry=True, run=run)
    measure.set_deadline(datetime.now(timezone.utc) + timedelta(minutes=90))
    with pytest.raises(edges.Incomplete, match="deadline exhausted") as failure:
        measure("MNEMONIC", K3, {})
    assert len(calls) == 1 and failure.value.spent_usd == Decimal("2")
