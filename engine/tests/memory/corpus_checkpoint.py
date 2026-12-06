"""Private, resumable evidence for one native corpus qualification."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import subprocess
import tempfile
from contextlib import closing
from pathlib import Path

from scripts import model_table_process
from tests.memory import corpus_fidelity, corpus_live_env as env
from tests.memory import corpus_live_record as rec
from zylch.llm.roles import catalogue
from zylch.memory.mnemonic.contracts import MAX_DECISION_ATTEMPTS
from zylch.storage import Storage, database

FILE = "corpus-checkpoint.json"
CHECKS = {
    "canary": "check:canary",
    "budget_refusal": "check:budget",
    "unpriced_refusal": "check:unpriced",
    "truncation_refusal": None,
}
AUDIT = "check:source-fidelity:"
VERDICTS = {"pass", "noncritical", "critical_failure"}


class InvalidCheckpoint(env.CorpusRefused):
    """Saved evaluation evidence cannot be reused under the current inputs."""


def atomic(path: Path, text: str) -> None:
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, delete=False
    ) as handle:
        temp = Path(handle.name)
        try:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
            os.replace(temp, path)
            descriptor = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
        finally:
            temp.unlink(missing_ok=True)


def identity(runner):
    stored_prompt = Storage().get_agent_prompt(runner.profile.owner, "memory_message")
    if stored_prompt != env.EXTRACTION_PROMPT:
        raise InvalidCheckpoint("The saved extraction prompt differs from the corpus input")
    manifest = rec.manifest_for(runner, include_accounting=False)
    # Bind the actual code and effective catalogue, not just version labels.
    # An uncommitted controlled transport has a distinct replay identity.
    diff = subprocess.check_output(
        ["git", "-C", str(env.ENGINE_ROOT), "diff", "--binary", "HEAD", "--", "."]
    )
    fields = (
        "arm",
        "arm_id",
        "provider",
        "mode",
        "cases",
        "excluded",
        "case_set_sha256",
        "prompt_version_sha256",
        "extraction_prompt_sha256",
        "merge_prompt_sha256",
        "cap_usd",
        "engine_commit",
        "embedder",
    )
    return {
        **{key: manifest[key] for key in fields},
        "catalogue": corpus_fidelity.digest(catalogue.layers()),
        "working_source": hashlib.sha256(diff).hexdigest(),
        "checkpoint_code": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "profile_settings": hashlib.sha256(
            (runner.profile.profile_dir / ".env").read_bytes()
        ).hexdigest(),
        "workspace": corpus_fidelity.digest(
            {
                "root": str(runner.profile.root.resolve()),
                "profile": str(runner.profile.profile_dir.resolve()),
                "record": str(Path(os.environ["MNEMONIC_CORPUS_RECORD_DIR"]).resolve()),
                "prefix": os.environ.get("MNEMONIC_CORPUS_PREFIX"),
            }
        ),
        "qualification": os.environ.get("MNEMONIC_CORPUS_QUALIFICATION") == "1",
        "owner": runner.profile.owner,
    }


def store_identity():
    """The actual private and shared SQLite state, reading committed WAL rows too."""
    result = []
    for engine in (database.get_engine(), database.current_memory_engine()):
        if engine is None or engine.url.database is None:
            raise InvalidCheckpoint("The original qualification stores are not attached")
        path = Path(engine.url.database).resolve(strict=True)
        digest = hashlib.sha256()
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as conn:
            conn.execute("BEGIN")
            for line in conn.iterdump():
                # SIGINT can unwind a finished automatic item's outer batch.
                # Admit that normal running/stop-reason transition only. Keep
                # the durable pause, counters, policy and preparation attempts.
                if line.startswith('INSERT INTO "preparation_state" VALUES('):
                    continue
                digest.update(line.encode() + b"\n")
            if conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'preparation_state'"
            ).fetchone():
                states = conn.execute(
                    "SELECT owner, paused, run_id, attempted, completed, failed, item_limit, pid, "
                    "started FROM preparation_state ORDER BY owner"
                ).fetchall()
                digest.update(json.dumps(states).encode())
        result.append(digest.hexdigest())
    return result


class Checkpoint:
    def __init__(self, runner, *, resume):
        self.runner = runner
        self.path = runner.profile.profile_dir / FILE
        self.binding = identity(runner)
        self.units = {}
        self.seed = None
        if resume:
            self._read()
        elif self.path.exists() or runner.ledger.path.exists():
            raise InvalidCheckpoint("An existing corpus requires an explicit validated resume")

    def _read(self):
        try:
            value = json.loads(
                self.path.read_text(), object_pairs_hook=model_table_process._unique_journal_fields
            )
            if set(value) != {"state", "sha256"}:
                raise ValueError("Invalid checkpoint envelope")
            state = value["state"]
            if corpus_fidelity.digest(state) != value["sha256"]:
                raise ValueError("Damaged checkpoint")
            if state["binding"] != self.binding or state["schema"] != 1:
                raise ValueError("Different corpus inputs")
            if state["stores"] != store_identity():
                raise ValueError("The original corpus stores have changed since the checkpoint")
            self.seed, self.units = state["seed"], state["units"]
            if (
                not isinstance(self.seed["ids"], dict)
                or self.seed["ids"].keys() != self.seed["versions"].keys()
                or not all(
                    isinstance(item, str) and item
                    for field in ("ids", "versions")
                    for item in self.seed[field].values()
                )
            ):
                raise ValueError("Invalid seeded target map")
            self._validate()
        except (OSError, KeyError, TypeError, ValueError, AttributeError) as err:
            raise InvalidCheckpoint("Cannot resume the saved corpus evidence") from err
        self.runner.seeded.ids.update(self.seed["ids"])
        self.runner.seeded.versions.update(self.seed["versions"])

    def _settlements(self):
        ledger = self.runner.ledger
        if not ledger.path.exists():
            if ledger.committed_micro():
                raise ValueError("Missing evaluation journal")
            return {}, {}
        accounted = model_table_process.corpus_intents_accounting(ledger.path, self.runner.case_ids)
        if accounted is None or sum(ledger.totals().values()) != int(accounted[0] * 1_000_000):
            raise ValueError("The evaluation and native accounting disagree")
        intents = {row["intent_id"]: row for row in ledger.intents()}
        receipts, grades = {}, {}
        for line in ledger.path.read_text().splitlines():
            entry = json.loads(line)
            if "graded_intent_id" in entry:
                grades[entry["graded_intent_id"]] = entry["verdict"]
            if entry.get("settled"):
                receipt = {**intents[entry["intent_id"]], **entry}
                unit = receipt["case_id"]
                if unit in receipts or receipt["held_micro_usd"]:
                    raise ValueError("Duplicate or unresolved case receipt")
                receipts[unit] = receipt
        if len(receipts) != len(intents):
            raise ValueError("An intent remains open")
        return receipts, grades

    def _validate(self):
        from tests.memory import mnemonic_cases as cases

        audits = corpus_fidelity.bindings()
        receipts, grades = self._settlements()
        primary = set(self.runner.case_ids)
        tools = set(CHECKS)
        audit_units = {AUDIT + key: spec for key, spec in audits.items()}
        if set(self.units) - (primary | tools | set(audit_units)):
            raise ValueError("Unexpected corpus unit")
        for unit, row in self.units.items():
            charged = CHECKS.get(unit, unit)
            if charged is not None:
                receipt = receipts.pop(charged)
                cost = row.get("cost_micro_usd")
                if cost is None:
                    cost = env.micro_usd(row["cost_usd"])
                if (
                    row["intent_id"] != receipt["intent_id"]
                    or row["calls"] != receipt["calls"]
                    or cost != receipt["cost_micro_usd"]
                ):
                    raise ValueError("Corpus evidence and dispatch receipt disagree")
            if unit in primary:
                spec = cases.case(unit)
                if (
                    row["case_id"] != unit
                    or row["caller_class"] != spec["caller_class"]
                    or row["verdict"] not in VERDICTS
                    or row["origins_recorded"] != [cases.build(unit)[0].origin]
                    or row["calls"] < 1
                    or row["models"] != [self.runner.profile.arm.model]
                    or row["seeded_ids"] != self.seed["ids"]
                    or grades.pop(row["intent_id"]) != row["verdict"]
                    or any(
                        row[key] != value
                        for key, value in rec.judge(
                            spec,
                            row,
                            env.Seeded(ids=self.seed["ids"], versions=self.seed["versions"]),
                        ).items()
                    )
                ):
                    raise ValueError("Wrongly bound primary case")
            elif unit in audit_units:
                if (
                    row["request_sha256"] != audit_units[unit]["request_sha256"]
                    or not (row["accepted"] is None or type(row["accepted"]) is bool)
                    or row["calls"] != 1
                    or row["model"] != self.runner.profile.arm.model
                ):
                    raise ValueError("Wrongly bound source audit")
            elif unit == "canary" and row.get("verdict") not in ("refused", "merged"):
                raise ValueError("Invalid canary result")
            elif unit == "budget_refusal" and not (
                row["outcome"] == "retryable_failure"
                and "daily budget" in row["reason"]
                and row["calls"] == 0
                and row["allowance_untouched"] is True
                and row["wire_calls"] in (0, "live")
            ):
                raise ValueError("Invalid budget refusal")
            elif unit == "unpriced_refusal" and not (
                row["outcome"] == "retryable_failure"
                and row["message_matches"] is True
                and row["calls"] == 0
            ):
                raise ValueError("Invalid unpriced refusal")
            elif unit == "truncation_refusal" and not (
                row["outcome"] == "review_needed"
                and row["mode"] == "scripted_control"
                and 1 <= row["wire_calls"] <= MAX_DECISION_ATTEMPTS
            ):
                raise ValueError("Invalid truncation refusal")
        if receipts or grades:
            raise ValueError("A charged case has no checkpoint")

    def _write(self):
        state = {
            "schema": 1,
            "binding": self.binding,
            "seed": self.seed,
            "units": self.units,
            "stores": store_identity(),
        }
        text = json.dumps(
            {"state": state, "sha256": corpus_fidelity.digest(state)}, allow_nan=False
        )
        profile = self.runner.profile
        if any(
            secret and secret in text
            for secret in (profile.secret, profile.key, str(profile.root), str(Path.home()))
        ):
            raise env.SecretLeak("Private values cannot enter corpus evidence")
        atomic(self.path, text)

    def seeded(self):
        self.seed = {
            "ids": dict(self.runner.seeded.ids),
            "versions": dict(self.runner.seeded.versions),
        }
        self._write()

    def save(self, unit, row):
        if unit in self.units:
            raise InvalidCheckpoint("A corpus unit already has checkpoint evidence")
        self.units[unit] = row
        self._write()
