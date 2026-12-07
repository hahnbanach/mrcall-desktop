"""The daily model-table job's edges: what it reads, what it pays for, where it pushes.

`model_table_job.py` takes each of these as a plain callable, so its tests
replace every one with a fake and nothing is paid or pushed.

- `DataBranch` (`model_table_branch.py`): the checkout of the `model-table`
  data branch: `read`, `push`, and `lock`, held for the whole run.
- `Smoke`: the paid smoke of one model on the engine's real transport — the
  two-turn tool loop of `model_smoke.py`, through its own disposable profile
  and its own journal, which admits each call against the engine's bound
  under the job's per-smoke cap (USD 0.20, `decide.SMOKE_CAP_USD`; D8's USD
  0.05 is the expected spend the job flags above, `model_table_job.py`),
  the key from the environment only.
- `Measurement`: a role's measurement of one model through slice S4b's
  tooling; this adapter is the one place that knows its calls. A harness
  role (one with a `requests.json`) is measured by `model_table_measure.py`
  in a process of its own: `measure_roles.py`'s loop on exactly the arm it is
  given — the model alone, so the reference runs only when it is the model
  (the job judges a challenger against the reference's recorded result,
  `model_table_measured.py`) — with its disposable profile (the key from the
  environment), its ledger (an intent before each dispatch, the admitted limit
  checked on the settled spend plus the bound of every open intent, no
  retry) and its results. A memory role (`MNEMONIC`, `MEMORY_EXTRACT`,
  `MEMORY_MERGE`) is measured by the M9 corpus runner on OpenRouter
  (`tests/memory/test_mnemonic_corpus_live.py`, under pytest), one run for
  all three roles: the arm from `MNEMONIC_CORPUS_ARMS` and
  `MNEMONIC_CORPUS_ARM` (never argv), its own disposable profile
  (`MNEMONIC_CORPUS_PROFILE_DIR`, whose `.env` holding the key is deleted
  after the run), its own ledger and disposable profile capped at `MNEMONIC_CORPUS_CAP_USD`,
  the exact bound the publisher reserved before the runner starts (at most USD 2), and
  `MNEMONIC_CORPUS_EXECUTE=1` only on a paid run. What a measurement spent is
  what its own ledger says: S4b's receipts plus the bound of every missing
  receipt and open intent, or the corpus record's `totals_usd` (settled, held,
  open intents). A corpus run that wrote no record (stopped at its time
  limit, or killed) is charged from its intents journal
  (`profile/corpus-intents.jsonl`: each settled case's cost plus the bound of
  every open one), and its whole cap only when that journal cannot be read.
  A measurement process runs under its time limit (`model_table_process`);
  one stopped there raises `Incomplete` with `timed_out`. That settled
  spend is what the job charges to the month, never an estimate. The rows are
  read with S4b's readers (`derive_thresholds.corpus_rows` for a corpus
  record; it refuses a dry one) and aggregated as `derive_thresholds` does
  (`model_table_measured.aggregate`). A measurement that did not score every
  case (a cap stop, a transport error, an interruption) or whose rows carry
  other hashes than today's (`derive_thresholds.current_hashes`) is no
  result: it raises `Incomplete` with what it spent, and a later run
  measures again. `project` is S4b's free projection
  (`measurement_projection`): the expected spend, compared with the per-role
  cap before anything is sent. `dry` (tests only) runs S4b's scripted
  transports: the driver's `--dry-run`, and the corpus runner without
  `MNEMONIC_CORPUS_EXECUTE`, whose dry record is then read as a rehearsal.
  A role's current hashes are today's (`derive_thresholds.current_hashes`); a
  role without them has no measurement here, so the job never pays to
  measure it and takes its recorded hashes as current.
- `sources`: the live read (or a fixture) through `resolve_models.read_sources`.
"""

from __future__ import annotations

import importlib.util
import contextlib
import json
import logging
import os
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Callable

import derive_thresholds as dt
import measurement_common as common
import model_table_coverage as coverage
import model_table_corpus_attempt as corpus_attempt
import model_table_deadline as deadline_of
import model_table_decide as decide
import model_table_measured as measured_of
import resolve_models as rm
from model_table_branch import FILES, DataBranch
from model_table_process import (
    GRACE_SECONDS,
    corpus_exit,
    corpus_intents_accounting,
    limited_run,
    sweep_keys,
)

logger = logging.getLogger(__name__)
__all__ = ["FILES", "DataBranch", "limited_run"]
TRANSPORT = "openrouter"
KEY = "OPENROUTER_API_KEY"
MICRO = Decimal(10) ** 6
DRIVER = Path(__file__).resolve().parent / "model_table_measure.py"
CORPUS_TESTS = "tests/memory/test_mnemonic_corpus_live.py"
CORPUS_ENV, CORPUS_PREFIX = "MNEMONIC_CORPUS_", "measurement"


@dataclass
class Edges:
    """Everything a run reads, pays for or pushes, each a plain callable."""

    read: Callable[[], dict]
    push: Callable[[dict, str], None]
    sources: Callable[[dict], dict]
    hashes: Callable[[str], object]
    measurable: Callable[[str], bool]
    smoke: Callable[[str], dict]
    measure: Callable[[str, str, dict], dict]
    project: Callable[[str, str, dict], object]
    preflight: Callable[[], None]
    verify_requests: Callable[[], None]
    now: Callable[[], datetime]
    lock: Callable[[], object] = field(default=contextlib.nullcontext)
    historical: Callable[[dict, dict], dict] | None = None
    measure_bounded: Callable[[str, str, dict, Decimal], dict] | None = None
    set_measurement_deadline: Callable[[datetime], None] | None = None
    measurement_bound: Callable[[str, str], Decimal] | None = None


class Smoke:
    """The paid smoke of one model (see the module docstring)."""

    def __init__(self, work: Path, cap: Decimal, budget: Decimal, transport: str = TRANSPORT):
        self.work, self.cap, self.budget, self.transport = Path(work), cap, budget, transport
        self.count = 0
        self.profiled = False

    def preflight(self) -> None:
        """Raise unless a smoke can be sent: the key present, the script loadable."""
        if not os.environ.get(KEY, "").strip():
            raise RuntimeError(f"{KEY} is not set")
        import model_smoke  # noqa: F401 - the engine and its SDKs must load

    def __call__(self, model: str) -> dict:
        """`{passed, spent_usd, detail}` for one model's two-turn loop; `passed`
        is None when the loop did not run, which says nothing of the model:
        nothing was sent (its journal holds no intent, e.g. the engine could
        not price the call), or a call was not sent because its bound would
        cross the smoke's cap."""
        import model_smoke

        if not self.profiled:
            # One disposable profile for the run; its daily budget is the
            # month's cap, and each smoke's own journal caps that smoke.
            model_smoke._profile(self.work / "smoke-profile", float(self.budget))
            self.profiled = True
        self.count += 1
        ledger = model_smoke.Ledger(self.work / f"smoke-{self.count}.jsonl", float(self.cap))
        row = model_smoke.smoke_model(
            model_smoke._factory(self.transport, model), self.transport, ledger
        )
        spent = Decimal(ledger.used()) / MICRO
        failure = row.get("failure") or ""
        sent = any(entry.get("event") == "intent" for entry in ledger.rows())
        ran = sent and not failure.startswith("not sent")
        passed = row["passed"] is True if ran else None
        return {"passed": passed, "spent_usd": spent, "detail": failure or None}


class Incomplete(RuntimeError):
    """A measurement that gave no result (module docstring); `spent_usd` is
    what its own ledger says it spent, charged to the month all the same.
    `timed_out`: it was stopped at its time limit, for `roles`."""

    def __init__(self, message: str, spent_usd: Decimal, roles=(), timed_out=False):
        super().__init__(message)
        self.spent_usd, self.roles, self.timed_out = spent_usd, tuple(roles), timed_out


def _lines(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    text = path.read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def _why(done) -> str:
    """The last line a finished process wrote (its refusal), or its exit code."""
    lines = [line for line in f"{done.stdout or ''}\n{done.stderr or ''}".splitlines() if line]
    return lines[-1].strip() if lines else f"exit {done.returncode}"


def _environment(contract: dict) -> dict:
    """The process environment (the key included) with no corpus variable but
    `contract`'s, and the engine importable."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(CORPUS_ENV)}
    path = env.get("PYTHONPATH")
    env["PYTHONPATH"] = os.pathsep.join([str(rm.ENGINE), *([path] if path else [])])
    return {**env, **contract}


def _rehearsal(record: Path, manifest: dict) -> Path:
    """A dry corpus record copied and labelled live, which S4b's reader reads
    (it refuses a dry record): `dry` measurements only, in tests."""
    rows = (record / f"{CORPUS_PREFIX}-results.jsonl").read_text(encoding="utf-8")
    (record / "rehearsal-results.jsonl").write_text(rows, encoding="utf-8")
    path = record / "rehearsal-manifest.json"
    path.write_text(json.dumps({**manifest, "mode": "live"}), encoding="utf-8")
    return path


class Measurement:
    """A role's measurement of one model (see the module docstring)."""

    def __init__(self, work, cap, reference, *, dry=False, python=sys.executable, run=None):
        self.chat_recovery = {}
        self.work, self.cap, self.reference = Path(work), Decimal(cap), reference
        self.dry, self.python, self.run = dry, python, run or limited_run
        self.count = 0
        self.deadline_at: datetime | None = None
        # Each process started: its argv and its corpus variables (never the key).
        self.commands: list[tuple[list[str], dict]] = []

    def hashes(self, role: str) -> tuple[str, str] | None:
        """The role's current `(case_set_sha256, prompt_sha256)` (S4b's
        `current_hashes`: today's), or None."""
        if role not in common.HARNESS_ROLES + common.CORPUS_ROLES:
            return None
        try:
            return tuple(dt.current_hashes(role))
        except (dt.Refused, OSError, ValueError, ImportError):
            return None

    def measurable(self, role: str) -> bool:
        """Whether the job can measure `role`: its hashes today are known, and
        a memory role's runner (pytest) is installed."""
        if self.hashes(role) is None:
            return False
        return role not in common.CORPUS_ROLES or importlib.util.find_spec("pytest") is not None

    def preflight(self) -> None:
        """Raise unless a measurement can be sent: the key present (not on a
        dry run), S4b's loop loadable."""
        if not self.dry and not os.environ.get(KEY, "").strip():
            raise RuntimeError(f"{KEY} is not set")
        import measure_roles  # noqa: F401 - S4b's loop and the engine must load

    def _arm(self, role: str, model: str, scores: dict) -> dict:
        index = common.requirements()["roles"][role]["index"]
        reference = model == self.reference
        return {"id": model, "score": scores.get(index), "index": index, "reference": reference}

    def project(self, role: str, model: str, scores: dict) -> Decimal:
        """The spend to expect from measuring `model` on `role` (S4b's free
        projection: no call, nothing reserved); a memory role's is the corpus
        run's, which measures all three."""
        import measurement_projection as projection

        common.importable()
        if role in common.CORPUS_ROLES:
            return projection.corpus_arm(model)[2]
        import measure_roles

        try:
            arms = {role: [self._arm(role, model, scores)]}
            run = measure_roles.load_runs([role], arms, check_fresh=False)[0]
        except SystemExit as refused:  # load_runs refuses by exiting
            raise RuntimeError(f"refused: {refused}") from None
        recovery = self.chat_recovery.get(model) if role == "CHAT" else None
        if recovery:
            recovery.validate("scripted" if self.dry else "live", self.hashes(role), scores)
            client = projection.client_for(model)
            return sum(projection.harness_cell(run, model, c, client)[1] for c in run.document["cases"]
                       if c["id"] in recovery.remaining_cases)
        return projection.role_arm(run, model)[2]

    def __call__(self, role: str, model: str, scores: dict, cap: Decimal | None = None) -> dict:
        """`{results: {role: result}, spent_usd}`: the role's result, or the
        three memory roles' for a corpus run. Raises Incomplete."""
        cap = self.cap if cap is None else Decimal(cap)
        if (
            not cap.is_finite()
            or not 0 < cap <= min(self.cap, decide.MEASURE_USD)
            or cap * MICRO != int(cap * MICRO)
        ):
            raise ValueError("Invalid measurement admission bound")
        self.count += 1
        self.work.mkdir(mode=0o700, parents=True, exist_ok=True)
        # A directory of its own (private), never one an earlier run left.
        out = Path(tempfile.mkdtemp(prefix=f"measure-{self.count}-", dir=self.work))
        if role in common.CORPUS_ROLES:
            return self._corpus(model, scores, out, cap)
        return self._harness(role, model, scores, out, cap)

    def _start(self, command: list[str], env: dict, role: str, model: str, *, seconds=None):
        """Run one measurement process under its time limit
        (`model_table_deadline.limit_minutes`): stopped there, it is a
        process that failed, and what its ledger recorded is charged."""
        self.commands.append((command, {k: v for k, v in env.items() if k.startswith(CORPUS_ENV)}))
        minutes = deadline_of.limit_minutes("measure", role, model)
        timeout = minutes * 60 if seconds is None else seconds
        try:
            return self.run(
                command,
                cwd=str(rm.ENGINE),
                env=env,
                capture_output=True,
                text=True,
                check=False,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired as stopped:
            logger.debug(f"[model-table] measurement {role} stopped after {minutes} min")
            why = (f"stopped at its time limit of {minutes} min" if seconds is None
                   else "stopped at its admitted phase time limit")
            done = subprocess.CompletedProcess(stopped.cmd, -2, "", why)
            done.timed_out = True
            return done

    def set_deadline(self, at: datetime):
        self.deadline_at = at

    def _phased_corpus(self, command, report, contract, model, profile):
        """Both children use the same admission, ledger, private profile and wall clock."""
        role = common.CORPUS_ROLES[0]
        primary = deadline_of.K3_CORPUS_PRIMARY_MINUTES
        total = deadline_of.limit_minutes("measure", role, model)
        if self.deadline_at is None or not 0 < primary < total:
            raise RuntimeError("Corpus phases require an admitted total deadline")
        end = time.monotonic() + total * 60

        def remainder():
            absolute = (self.deadline_at - datetime.now(timezone.utc)).total_seconds()
            return min(end - time.monotonic(), absolute) - GRACE_SECONDS

        def expired():
            result = subprocess.CompletedProcess(command, -2, "", "corpus deadline exhausted")
            result.timed_out = True
            return result

        seconds = min(remainder(), primary * 60 - GRACE_SECONDS)
        if seconds <= 0:
            raise Incomplete("The corpus deadline expired before dispatch", Decimal(0),
                             common.CORPUS_ROLES)
        node = "test_the_corpus_runs_on_one_profile_behind_intents_and_under_the_cap"
        first = self._start(
            [*command[:-1], f"{CORPUS_TESTS}::{node}"], _environment(contract), role, model,
            seconds=seconds,
        )
        progress = corpus_attempt.progress(profile, model)
        if not progress["cases"] or (first.returncode and not getattr(first, "timed_out", False)):
            return first
        report.unlink(missing_ok=True)
        seconds = remainder()
        if seconds <= 0:
            return expired()
        resumed = self._start(
            command, _environment({**contract, "MNEMONIC_CORPUS_RESUME": "1"}), role, model,
            seconds=seconds,
        )
        if resumed.returncode and getattr(first, "timed_out", False):
            resumed.timed_out = True
            resumed.stderr = "primary phase reached its limit and resume did not complete"
        return resumed

    def _result(self, role: str, rows: list[dict], cases: list[str], spent: Decimal) -> dict:
        """The arm's result from its rows of `role`, or Incomplete (module docstring)."""
        if {(r["case_set_sha256"], r["prompt_sha256"]) for r in rows} != {self.hashes(role)}:
            raise Incomplete(f"{role}: measured on other cases or prompts than today's", spent)
        result = measured_of.aggregate(rows, cases)
        if not result["complete"] or result["n"] != len(cases):
            raise Incomplete(f"{role}: not every case was scored", spent)
        return result

    def _harness(self, role: str, model: str, scores: dict, out: Path, cap: Decimal) -> dict:
        from measurement_ledger import Ledger, LedgerCorrupt

        recovery = self.chat_recovery.get(model) if role == "CHAT" else None
        if recovery:
            recovery.validate("scripted" if self.dry else "live", self.hashes(role), scores)
            if cap + recovery.prior_spend > decide.MEASURE_USD:
                raise ValueError("CHAT recovery exceeds the cumulative arm cap")
            rm.write_atomically(out / "chat-recovery.json", json.dumps(recovery.binding), durable=True)
        if role == "CHAT":
            from measurement_chat_evidence import attempt

            expected = attempt([model], self.hashes(role), self.dry, cap)
            rm.write_atomically(out / "chat-attempt.json", json.dumps(expected), durable=True)
        (out / "arms.json").write_text(json.dumps([self._arm(role, model, scores)]), "utf-8")
        command = [self.python, str(DRIVER), "--role", role, "--arms", str(out / "arms.json")]
        command += ["--out", str(out), "--cap", str(cap)] + (["--dry-run"] if self.dry else [])
        if recovery:
            for case_id in recovery.remaining_cases:
                command += ["--chat-case", case_id]
        # Its disposable profile (and key file) is made under `out`, where
        # `model_table_process.sweep_keys` finds it should the job be killed.
        done = self._start(command, _environment({"TMPDIR": str(out)}), role, model)
        if role == "CHAT":
            rm.write_atomically(out / "chat-exit.json", json.dumps(done.returncode), durable=True)
        try:  # receipts, plus the bound of every missing receipt and open intent
            ledger = Ledger(out / "ledger.jsonl", 0)
            spent = Decimal(ledger.committed()) / MICRO
        except (LedgerCorrupt, OSError, KeyError, TypeError, ValueError) as err:
            raise Incomplete(f"{role}: unreadable dispatch ledger", cap, (role,)) from err
        if done.returncode != 0:
            stopped = getattr(done, "timed_out", False)
            missing_journal = not ledger.path.exists() or (role == "CHAT" and not ledger.rows())
            if missing_journal and done.returncode != 3:
                spent = cap
            raise Incomplete(f"{role} on {model}: {_why(done)}", spent, (role,), stopped)
        if role == "CHAT":
            try:
                binding = json.loads((out / "chat-attempt.json").read_bytes())
            except (OSError, ValueError) as err:
                raise Incomplete("CHAT: missing or unreadable attempt binding", spent, (role,)) from err
            if binding != expected:
                raise Incomplete("CHAT: mismatched measurement mode or inputs", spent, (role,))
        rows = [r for r in _lines(out / "results.jsonl") if (r["role"], r["arm"]) == (role, model)]
        cases = dt.current_case_ids(role)
        if recovery:
            try:
                rows = recovery.combine(rows)
            except ValueError as err:
                raise Incomplete(str(err), spent, (role,)) from err
        result = self._result(role, rows, cases, spent)
        if recovery:
            result["chat_recovery"] = {**recovery.binding, "new_measurement": out.name,
                                       "new_run": out.parent.name, "new_spent_usd": str(spent)}
        if not ledger.rows() or ledger.totals()["open_intents"]:
            raise Incomplete(
                f"{role}: unresolved dispatch ledger", spent if ledger.rows() else cap, (role,)
            )
        return {
            "results": {role: result},
            "case_ids": {role: cases},
            "spent_usd": spent,
        }

    def _corpus(self, model: str, scores: dict, out: Path, cap: Decimal) -> dict:
        rules = common.requirements()["roles"]
        arms = {"roles": {}}
        for role in common.CORPUS_ROLES:
            index = rules[role]["index"]
            arms["roles"][role] = {
                "index": index,
                "arms": [{"id": model, "score": scores.get(index)}],
            }
        (out / "arms.json").write_text(json.dumps(arms), encoding="utf-8")
        record, profile = out / "record", out / "profile"
        record.mkdir(mode=0o700)
        contract = {
            "MNEMONIC_CORPUS_ARMS": str(out / "arms.json"),
            "MNEMONIC_CORPUS_ARM": model,
            "MNEMONIC_CORPUS_QUALIFICATION": "1",
            "MNEMONIC_CORPUS_PROFILE_DIR": str(profile),
            "MNEMONIC_CORPUS_CAP_USD": str(cap),
            "MNEMONIC_CORPUS_ROOT": str(out / "root"),
            "MNEMONIC_CORPUS_RECORD_DIR": str(record),
            "MNEMONIC_CORPUS_PREFIX": CORPUS_PREFIX,
        }
        if not self.dry:
            contract["MNEMONIC_CORPUS_EXECUTE"] = "1"
        report = out / "pytest.xml"
        command = [self.python, "-m", "pytest", "-q", "-p", "no:cacheprovider"]
        command += [f"--junitxml={report}", CORPUS_TESTS]
        try:
            if deadline_of.K3_CORPUS_PRIMARY_MINUTES and model == deadline_of._k3():
                done = self._phased_corpus(command, report, contract, model, profile)
            else:
                done = self._start(command, _environment(contract), common.CORPUS_ROLES[0], model)
            diagnostic = corpus_exit(done, report, CORPUS_TESTS)
        finally:
            (profile / ".env").unlink(missing_ok=True)  # the key's one copy on disk
            report.unlink(missing_ok=True)
            try:
                corpus_attempt.retain(out, profile, model)
            except OSError:
                logger.warning("Could not retain safe corpus progress")
        path = record / f"{CORPUS_PREFIX}-manifest.json"
        if not path.is_file():  # its intents say what it spent; unreadable: its whole cap
            spent, accounting = corpus_intents_accounting(
                profile / "corpus-intents.jsonl", dt.current_case_ids("MNEMONIC"),
                corpus_attempt.audit_units(),
            ) or (cap, "charged at the admitted bound")
            why = f"the corpus runner wrote no record: {diagnostic}; {accounting}"
            stopped = getattr(done, "timed_out", False)
            raise Incomplete(why, spent, common.CORPUS_ROLES, stopped)
        manifest = json.loads(path.read_text(encoding="utf-8"))
        totals = manifest["totals_usd"]
        if set(totals) != {"settled", "held", "open_intents"} or not all(
            Decimal(str(v)).is_finite() and Decimal(str(v)) >= 0 for v in totals.values()
        ):
            raise Incomplete("the corpus record has incomplete spending totals", cap)
        spent = sum((Decimal(str(v)) for v in totals.values()), Decimal(0))
        if done.returncode and manifest.get("mode") == ("dry" if self.dry else "live"):
            accounted = corpus_intents_accounting(
                profile / "corpus-intents.jsonl", dt.current_case_ids("MNEMONIC"),
                corpus_attempt.audit_units(),
            )
            accounting = accounted[1] if accounted else "charged from the corpus record"
            raise Incomplete(
                f"the corpus runner failed: {diagnostic}; {accounting}",
                accounted[0] if accounted else spent,
                common.CORPUS_ROLES,
                getattr(done, "timed_out", False),
            )
        if self.dry and manifest.get("mode") == "dry":
            path = _rehearsal(record, manifest)
        try:
            rows = dt.corpus_rows(path, dt.index_scores(arms), rules)
        except dt.Refused as refused:
            raise Incomplete(str(refused), spent) from None
        if (
            manifest.get("arm_id") != model
            or manifest.get("model") != model
            or manifest.get("provider") != TRANSPORT
        ):
            raise Incomplete("the corpus record belongs to a different model", spent)
        if set(manifest.get("cases") or ()) != set(dt.current_case_ids("MNEMONIC")):
            raise Incomplete("the corpus run did not record every case", spent)
        if manifest.get("cap_usd") is None or Decimal(str(manifest["cap_usd"])) != cap:
            raise Incomplete("the corpus record has a different admission limit", cap)
        if any(Decimal(str(manifest["totals_usd"].get(k, 0))) for k in ("held", "open_intents")):
            raise Incomplete(
                "the corpus has unresolved dispatches", min(spent, cap), common.CORPUS_ROLES
            )
        if done.returncode:
            raise Incomplete(
                f"the corpus runner failed: {diagnostic}; charged from the corpus record",
                spent,
                common.CORPUS_ROLES,
            )
        results = {}
        cases = {role: dt.current_case_ids(role) for role in common.CORPUS_ROLES}
        for role in common.CORPUS_ROLES:
            mine = [r for r in rows if r["role"] == role]
            results[role] = self._result(role, mine, cases[role], spent)
        return {"results": results, "case_ids": cases, "spent_usd": spent}


def sources(fixture: Path | None):
    """The live read, or a fixture directory's payloads, for the requirements given."""
    return lambda req: rm.read_sources(fixture, req)


def verify_requests() -> None:
    script = Path(__file__).with_name("build_measurement_requests.py")
    checked = subprocess.run(
        [sys.executable, "-E", str(script), "--check"],
        cwd=rm.ENGINE,
        capture_output=True,
        text=True,
    )
    if checked.returncode:
        reason = checked.stdout.strip() or _why(checked)
        raise RuntimeError(f"Measurement request recapture failed: {reason}")


def default(data: Path, fixture: Path | None, work: Path | None, budget: Decimal) -> Edges:
    """The real edges: the data branch's checkout `data`, the live read (or
    `fixture`), the paid checks journaled under `work` (a temporary directory
    when None, created private when missing: the first paid check may be a
    measurement), the smoke profile's daily budget `budget`.

    Each run journals in a directory of its own, `work/run-<start>-*`: the
    smokes' journals are numbered per run, and a run reusing an earlier
    run's journal would count that run's spend as its own. A key file an
    earlier run left in a measurement profile under `work` (it was killed
    before deleting it) is deleted first (`model_table_process.sweep_keys`)."""
    work = Path(work or tempfile.mkdtemp(prefix="model-table-job-"))
    work.mkdir(mode=0o700, parents=True, exist_ok=True)
    sweep_keys(work)
    start = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    work = Path(tempfile.mkdtemp(prefix=f"run-{start}-", dir=work))
    branch = DataBranch(data)
    reference = json.loads(rm.REQUIREMENTS.read_text(encoding="utf-8"))["reference"]
    smoke = Smoke(work, decide.SMOKE_CAP_USD, budget)
    measure = Measurement(work, decide.MEASURE_USD, reference)

    def preflight() -> None:
        smoke.preflight()
        measure.preflight()

    return Edges(
        read=branch.read,
        push=branch.push,
        sources=sources(fixture),
        hashes=measure.hashes,
        measurable=measure.measurable,
        smoke=smoke,
        measure=measure,
        measure_bounded=measure,
        set_measurement_deadline=measure.set_deadline,
        project=measure.project,
        preflight=preflight,
        verify_requests=verify_requests,
        now=lambda: datetime.now(timezone.utc),
        lock=branch.lock,
        historical=lambda req, table: coverage.historical(branch, req, table),
    )
