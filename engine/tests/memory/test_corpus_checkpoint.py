"""Hard interruption and fresh process replay through the native corpus runner."""

import json
import os
import signal
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import pytest

from tests.memory.corpus_checkpoint import FILE
from tests.memory.corpus_fidelity import digest

ENGINE = Path(__file__).resolve().parents[2]
NATIVE = "tests/memory/test_mnemonic_corpus_live.py"
NODES = [
    "test_the_corpus_runs_on_one_profile_behind_intents_and_under_the_cap",
    "test_the_canary_and_the_three_refusals_run_on_the_profile",
    "test_the_record_is_written_without_the_key_or_a_host_path",
]
PLUGIN = """
import os
import time
from pathlib import Path

def pytest_configure():
    from tests.memory.corpus_checkpoint import Checkpoint
    from tests.memory.corpus_live_env import Runner

    stop = os.environ.get('CORPUS_TEST_STOP')
    marker = Path(os.environ['CORPUS_TEST_MARKER'])

    def pause():
        marker.touch()
        while True:
            time.sleep(1)

    save = Checkpoint.save
    def after_save(self, unit, row):
        save(self, unit, row)
        if stop == 'between' and unit == 'check:source-fidelity:supported_create':
            pause()
        if stop == 'interrupt_automatic' and row.get('caller_class') == 'automatic_observation':
            pause()

    dispatch = Runner.dispatch
    def before_dispatch(self, intent, fn):
        if stop == 'in_flight' and intent['case_id'] == 'check:source-fidelity:supported_update':
            pause()
        return dispatch(self, intent, fn)

    Checkpoint.save = after_save
    Runner.dispatch = before_dispatch
"""


@pytest.fixture
def trial(tmp_path):
    (tmp_path / "corpus_stop.py").write_text(PLUGIN)
    home = tmp_path / "home"
    home.mkdir()
    variables = {
        "HOME": str(home),
        "PATH": os.environ.get("PATH", os.defpath),
        "PYTHONPATH": str(tmp_path),
        "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        "MNEMONIC_CORPUS_QUALIFICATION": "1",
        "MNEMONIC_CORPUS_PROFILE_DIR": str(tmp_path / "profile"),
        "MNEMONIC_CORPUS_ROOT": str(tmp_path / "root"),
        "MNEMONIC_CORPUS_RECORD_DIR": str(tmp_path / "record"),
        "MNEMONIC_CORPUS_PREFIX": "trial",
        "CORPUS_TEST_MARKER": str(tmp_path / "paused"),
    }
    command = [
        sys.executable,
        "-m",
        "pytest",
        "-q",
        "--tb=short",
        "-p",
        "no:cacheprovider",
        "-p",
        "corpus_stop",
        *(f"{NATIVE}::{node}" for node in NODES),
    ]

    def invoke(label, *, stop=None, success=True, **extra):
        with (tmp_path / f"{label}.log").open("w") as log:
            if stop is None:
                run = subprocess.run(
                    command,
                    cwd=ENGINE,
                    env={**variables, **extra},
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    check=False,
                    timeout=100,
                )
                assert (run.returncode == 0) is success, tmp_path / f"{label}.log"
                return
            child = subprocess.Popen(
                command,
                cwd=ENGINE,
                stdout=log,
                stderr=subprocess.STDOUT,
                env={**variables, "CORPUS_TEST_STOP": stop},
            )
            try:
                until = time.monotonic() + 100
                while not (tmp_path / "paused").exists():
                    assert child.poll() is None and time.monotonic() < until, (
                        tmp_path / f"{label}.log"
                    )
                    time.sleep(0.05)
                if stop == "interrupt_automatic":
                    child.send_signal(signal.SIGINT)
                    assert child.wait(timeout=10) == 2
            finally:
                if child.poll() is None:
                    child.kill()
                    assert child.wait(timeout=10) == -9

    return invoke


def usage(profile):
    with sqlite3.connect((profile / "zylch.db").as_uri() + "?mode=ro", uri=True) as db:
        return db.execute("SELECT id, est_cost_usd FROM llm_usage ORDER BY id").fetchall()


def test_killed_child_resumes_from_case_evidence_without_repaying(trial, tmp_path):
    trial("first", stop="between")
    profile = tmp_path / "profile"
    path = profile / FILE
    manifest = tmp_path / "record/trial-manifest.json"
    assert not manifest.exists()
    old = json.loads(path.read_text())
    assert len(old["state"]["units"]) == 14
    journal = profile / "corpus-intents.jsonl"
    prefix, spent = journal.read_bytes(), usage(profile)
    settings = (profile / ".env").read_bytes()
    assert spent

    # Changing the admission limit must not change the stored profile or its ledger.
    trial("wrong-input", success=False, MNEMONIC_CORPUS_RESUME="1", MNEMONIC_CORPUS_CAP_USD="9")
    assert (profile / ".env").read_bytes() == settings
    assert journal.read_bytes() == prefix and usage(profile) == spent
    (profile / ".env").write_bytes(
        b"".join(
            b"MEMORY_KEY=BBBBBBBBBBBBBBBBBBBBBB\n" if line.startswith(b"MEMORY_KEY=") else line
            for line in settings.splitlines(keepends=True)
        )
    )
    trial("different-company-store", success=False, MNEMONIC_CORPUS_RESUME="1")
    assert not manifest.exists() and journal.read_bytes() == prefix and usage(profile) == spent
    (profile / ".env").write_bytes(settings)

    with sqlite3.connect(profile / "zylch.db") as db:
        (prompt,) = db.execute(
            "SELECT agent_prompt FROM agent_prompts WHERE agent_type = 'memory_message'"
        ).fetchone()
        db.execute("UPDATE agent_prompts SET agent_prompt = 'changed native extraction input'")
    trial("different-extraction-input", success=False, MNEMONIC_CORPUS_RESUME="1")
    assert not manifest.exists() and journal.read_bytes() == prefix and usage(profile) == spent
    with sqlite3.connect(profile / "zylch.db") as db:
        db.execute("UPDATE agent_prompts SET agent_prompt = ?", (prompt,))
    # A missing charged case is not recovered by resubmitting it.
    incomplete = json.loads(path.read_text())
    incomplete["state"]["units"].pop("check:source-fidelity:supported_create")
    incomplete["sha256"] = digest(incomplete["state"])
    path.write_text(json.dumps(incomplete))
    trial("missing-paid-case", success=False, MNEMONIC_CORPUS_RESUME="1")
    assert not manifest.exists() and journal.read_bytes() == prefix and usage(profile) == spent

    wrong_binding = json.loads(path.read_text())
    wrong_binding["state"]["units"] = json.loads(json.dumps(old["state"]["units"]))
    wrong_binding["state"]["units"]["check:source-fidelity:supported_create"]["request_sha256"] = (
        "0" * 64
    )
    wrong_binding["sha256"] = digest(wrong_binding["state"])
    path.write_text(json.dumps(wrong_binding))
    trial("wrong-audit-request", success=False, MNEMONIC_CORPUS_RESUME="1")
    assert not manifest.exists() and journal.read_bytes() == prefix and usage(profile) == spent

    path.write_text(json.dumps(old))
    trial("resume", MNEMONIC_CORPUS_RESUME="1")
    recovered = json.loads(path.read_text())["state"]["units"]
    assert len(recovered) == 20
    assert {key: recovered[key] for key in old["state"]["units"]} == old["state"]["units"]
    assert journal.read_bytes().startswith(prefix) and set(usage(profile)) > set(spent)
    intents = [
        json.loads(line)["case_id"]
        for line in journal.read_text().splitlines()
        if "case_id" in json.loads(line)
    ]
    assert len(intents) == len(set(intents)) == 19
    assert len(json.loads(manifest.read_text())["checks"]["source_fidelity"]) == 6

    final_journal, final_usage = journal.read_bytes(), usage(profile)
    trial("completed-replay", MNEMONIC_CORPUS_RESUME="1")
    assert journal.read_bytes() == final_journal and usage(profile) == final_usage


def test_killed_child_preserves_and_refuses_open_intent(trial, tmp_path):
    trial("first", stop="in_flight")
    profile = tmp_path / "profile"
    journal = profile / "corpus-intents.jsonl"
    prefix, spent = journal.read_bytes(), usage(profile)
    open_intent = json.loads(prefix.splitlines()[-1])
    assert open_intent["case_id"] == "check:source-fidelity:supported_update"
    assert open_intent["bound_micro_usd"] > 0
    trial("blocked-resume", success=False, MNEMONIC_CORPUS_RESUME="1")
    assert journal.read_bytes() == prefix and usage(profile) == spent
    assert not (tmp_path / "record/trial-manifest.json").exists()


def test_sigint_unwind_after_a_paid_automatic_case_keeps_its_evidence(trial, tmp_path):
    trial("first", stop="interrupt_automatic")
    profile = tmp_path / "profile"
    path = profile / FILE
    previous = json.loads(path.read_text())["state"]["units"]
    assert len(previous) == 1
    journal = profile / "corpus-intents.jsonl"
    prefix, spent = journal.read_bytes(), usage(profile)
    with sqlite3.connect(profile / "zylch.db") as db:
        assert db.execute("SELECT running FROM preparation_state").fetchall() == [(0,)]

    trial("resume", MNEMONIC_CORPUS_RESUME="1")
    resumed = json.loads(path.read_text())["state"]["units"]
    assert len(resumed) == 20 and {unit: resumed[unit] for unit in previous} == previous
    assert journal.read_bytes().startswith(prefix) and set(usage(profile)) > set(spent)
    intents = [
        row["case_id"]
        for row in map(json.loads, journal.read_text().splitlines())
        if "case_id" in row
    ]
    assert len(intents) == len(set(intents)) == 19
