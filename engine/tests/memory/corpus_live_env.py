"""The priced-corpus runner's bench (milestone 9): one disposable profile, one cap, one seam.

Everything the opt-in runner ``test_mnemonic_corpus_live.py`` needs that the
frozen benches do not give it: a disposable profile under a scratch
``$ZYLCH_HOME`` whose ``.env`` is written here (mode 600, the provider key from
the process environment and nowhere else), the corpus seeded through
``tests/memory/seeding.py`` with the fixture's blob ids mapped to the ids the
store assigned, a durable per-case intent written before each paid dispatch,
and the runner's own cumulative cap over intents and settled ledger rows.

The dry/live seam is :class:`Transport`: dry scripts the provider transport of
the real ``LLMClient`` exactly as ``mnemonic_env.client`` does, live hands the
engine nothing and lets it build its client from the profile. Every other path
— the real preparation run, the real ingestion, the real turn, the real
reservation ledger and the real journal — is the same in both. The verdicts
and the record are the test module's.

Milestone 10 moved the provider out of this bench (``corpus_live_provider.py``):
the profile's provider, the secret's name, the arm — read from the
measurement's arms, written to ``MODEL_MNEMONIC``, ``MODEL_MEMORY_EXTRACT``
and ``MODEL_MEMORY_MERGE`` — the scripted wire of a dry run and the bound of
a request are the arm's, OpenRouter by default.
"""

from __future__ import annotations

import asyncio
import json
import os
import secrets
import time
import uuid
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Dict, List, Optional, Sequence
from unittest.mock import MagicMock, patch

from sqlalchemy import select

from zylch.llm.budget_pricing import micro_usd
from zylch.memory.mnemonic import commit as commit_mod
from zylch.memory.mnemonic.contracts import (
    AUTOMATIC_OBSERVATION,
    EVENT_DISPATCH_ALLOWANCE,
    REQUIRED_FAMILY,
)
from zylch.memory.mnemonic.turn import revocable_turn
from zylch.storage import database as dbm
from zylch.storage.database import get_session
from zylch.storage.models import LlmReservation, LlmUsage
from zylch.storage.storage import Storage
from zylch.workers import memory as mem_mod

from tests.memory import corpus_live_provider as provider
from tests.memory import mnemonic_cases as cases
from tests.memory import seeding
from tests.memory.mnemonic_env import clear_process_state, stub_embedder

ENGINE_ROOT = Path(__file__).resolve().parents[2]
CAP_USD = "10"
EXECUTE_FLAG = "MNEMONIC_CORPUS_EXECUTE"
DRY_SECRET = provider.DRY_SECRET
EXCLUDED = ("malformed_output",)
EXTRACTION_PROMPT = (
    "Extract durable business memory from one message: one block per subject, starting with "
    "#IDENTIFIERS (Entity type: PERSON|COMPANY|FACT, Scope, Name, Email, Phone, Company when "
    "stated), then #ABOUT and #HISTORY. Never give the sender's address to a person the message "
    "merely mentions. Return SKIP when nothing durable is stated."
)


class CorpusRefused(RuntimeError):
    """The runner refused before any paid work: a cap, a missing or duplicate intent, a leak."""


class CapExceeded(CorpusRefused): ...


class IntentMissing(CorpusRefused): ...


class IntentExists(CorpusRefused): ...


class SecretLeak(CorpusRefused): ...


class ProfileExists(CorpusRefused): ...


def utc_now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


@dataclass(frozen=True)
class Transport:
    """The one difference between the dry run and the paid run."""

    dry: bool
    arm: provider.Arm = field(default_factory=provider.dry_arm)

    def decision_kwargs(self, texts, *, scripted=None) -> dict:
        """``submit`` arguments: a scripted client when dry (``scripted`` overrides), nothing live."""
        if not self.dry:
            return {}
        return {"client": scripted or provider.scripted_client(self.arm, *texts)}

    def worker(self, owner: str, extractions, decisions):
        """The real ``MemoryWorker``; dry scripts both of its clients at the wire."""
        if not self.dry:
            return mem_mod.MemoryWorker(storage=Storage(), owner_id=owner)
        with patch.object(mem_mod, "make_llm_client", return_value=MagicMock()):
            worker = mem_mod.MemoryWorker(storage=Storage(), owner_id=owner)
        worker.client = provider.scripted_client(self.arm, *extractions)
        from tests.memory.corpus_fidelity import scripted_support
        from zylch.llm.usage import current_call_site
        from zylch.memory.mnemonic.source_fidelity import CALL_SITE

        worker.decision_client = provider.scripted_client(self.arm, *decisions)
        replies = worker.decision_client._client.messages.create.side_effect

        def respond(**kwargs):
            if current_call_site() == CALL_SITE:
                return provider.text_response(self.arm, scripted_support(kwargs))
            return next(replies)

        worker.decision_client._client.messages.create.side_effect = respond
        return worker


@dataclass(frozen=True)
class Profile:
    root: Path
    profile_dir: Path
    owner: str
    key: str
    secret: str = field(repr=False)
    arm: provider.Arm = field(default_factory=provider.dry_arm)
    budget: str = CAP_USD

    @classmethod
    def boot(
        cls, monkeypatch, root: Path, *, secret: str, profile_dir=None, arm=None, budget=CAP_USD,
        resume=False,
    ):
        """Mint or reopen the profile; never mint a second one under ``root`` (a second ledger)."""
        if profile_dir is not None and (profile_dir / ".env").exists():
            from dotenv import dotenv_values

            saved = dotenv_values(profile_dir / ".env")
            owner, key = str(saved["OWNER_ID"]), str(saved["MEMORY_KEY"])
            measured = saved.get(provider.ROLE_KEYS[0])
            if measured and measured != (arm or provider.dry_arm()).model:
                # One profile, one ledger, one arm: a second arm gets its own profile.
                raise ProfileExists(f"{profile_dir.name} measures {measured}; boot another")
            if resume and (
                saved.get("LLM_PROVIDER") != arm.provider
                or saved.get(arm.secret_name) != secret
                or micro_usd(saved.get("LLM_DAILY_BUDGET_USD", "-1")) != micro_usd(budget)
                or any(saved.get(role) != arm.model for role in provider.ROLE_KEYS)
            ):
                raise CorpusRefused("The private profile settings differ from the original run")
        else:
            if resume:
                raise CorpusRefused("The original qualification profile is missing")
            taken = sorted(p.name for p in (root / ".zylch" / "profiles").glob("corpus-*"))
            if taken:
                raise ProfileExists(
                    f"{root} already holds a corpus profile ({taken[0]}); reopen it"
                )
            owner, key = "corpus-" + secrets.token_hex(6), secrets.token_urlsafe(16)
            profile_dir = profile_dir or root / ".zylch" / "profiles" / owner
        profile = cls(root, profile_dir, owner, key, secret, arm or provider.dry_arm(), budget)
        if not resume:
            profile.write_env()
        profile.point_at(monkeypatch)
        reopen()
        os.chmod(profile_dir / ".env", 0o600)
        if not resume:
            Storage().store_agent_prompt(owner, "memory_message", EXTRACTION_PROMPT, {})
        return profile

    def write_env(self, *, budget: str | None = None, extra: Sequence[str] = ()) -> None:
        """The saved settings, mode 600; the budget lives here, never in the environment.

        The arm's provider and secret, the arm on every memory role key; a later
        ``extra`` line for the same key wins (the reader keeps the last one).
        """
        daily_cap = self.budget if budget is None else min(Decimal(budget), Decimal(self.budget))
        lines = [
            f"EMAIL_ADDRESS={self.owner}@example.invalid",
            f"OWNER_ID={self.owner}",
            f"MEMORY_KEY={self.key}",
            "MEMORY_KEY_SOURCE=mint",
            f"LLM_PROVIDER={self.arm.provider}",
            f"{self.arm.secret_name}={self.secret}",
            *(f"{role_key}={self.arm.model}" for role_key in provider.ROLE_KEYS),
            f"LLM_DAILY_BUDGET_USD={daily_cap}",
            *extra,
        ]
        self.profile_dir.mkdir(parents=True, exist_ok=True)
        path = self.profile_dir / ".env"
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write("\n".join(lines) + "\n")
        os.chmod(path, 0o600)

    def point_at(self, monkeypatch) -> None:
        """Re-point the process at this profile — after ``tests/conftest.py``'s autouse fixture."""
        home = self.root / ".zylch"
        for key, value in {
            "ZYLCH_HOME": str(home),
            "ZYLCH_PROFILE_DIR": str(self.profile_dir),
            "ZYLCH_DB_PATH": str(self.profile_dir / "zylch.db"),
            "MEMORY_DB_DIR": str(home / "memory"),
            "OWNER_ID": self.owner,
            "EMAIL_ADDRESS": f"{self.owner}@example.invalid",
            "MEMORY_KEY": self.key,
            "MEMORY_KEY_SOURCE": "mint",
        }.items():
            monkeypatch.setenv(key, value)


def reopen() -> None:
    dbm.dispose_engine()
    clear_process_state()
    dbm.init_db()


@dataclass
class Seeded:
    """The fixture's blob ids and versions as the store actually assigned them."""

    ids: Dict[str, str] = field(default_factory=dict)
    versions: Dict[str, str] = field(default_factory=dict)

    @staticmethod
    def decision_keys(spec: dict) -> List[str]:
        if spec["id"] == "multi_entity_source":
            return ["multi_entity_source__person", "multi_entity_source__company"]
        return [spec["id"]]

    def real(self, fixture_id: str) -> str:
        return self.ids.get(fixture_id, fixture_id)

    def rewrite(self, text: str) -> str:
        for fixture_id, real_id in self.ids.items():
            text = text.replace(cases.version_of(fixture_id), self.versions[fixture_id])
            text = text.replace(fixture_id, real_id)
        return text

    def decisions(self, spec: dict) -> List[str]:
        """The scripted decision per child, on the store's own ids and versions."""
        return [self.rewrite(cases.decision_text(key)) for key in self.decision_keys(spec)]

    def seed_candidates(self, profile: Profile, spec: dict, storage) -> None:
        """The case's candidates as real blobs, through the test-only seeding door."""
        from zylch.memory.mnemonic.wiring import parse_identifiers_block

        for entry in spec.get("candidates", []):
            if entry["id"] in self.ids:
                continue
            family = REQUIRED_FAMILY[entry["entity_type"]]
            holder = profile.key if family in ("user", "facts") else profile.owner
            content = cases.candidate_content(entry)
            blob = seeding.store_blob(storage, profile.owner, f"{family}:{holder}", content, "seed")
            self.ids[entry["id"]] = blob["id"]
            self.versions[entry["id"]] = storage.get_blob(blob["id"], profile.owner)["updated_at"]
            pairs = parse_identifiers_block(content)
            if pairs:
                seeding.add_person_identifiers(profile.owner, blob["id"], pairs)

    @staticmethod
    def seed_mail(profile: Profile, spec: dict, tag: str) -> dict:
        """The observation as a real, unprocessed mail row, one per intent.

        The mail id carries the intent's tag: ``(owner, gmail_id)`` is unique, and the
        parent operation's id derives from the source id and the rendered text, so the
        same source would replay the first decision unpaid. A replay is not a
        re-decision; a re-run asked for on purpose varies the source id instead.
        """
        from tests.workers.ingestion_env import seed_email

        sender = f"sender-{spec['id']}@corpus.invalid"
        observation = spec["original_observation"]
        return seed_email(f"corpus-{spec['id']}-{tag}", observation, sender, owner=profile.owner)

    @staticmethod
    def extraction(spec: dict) -> str:
        """The dry extraction: one entity per expected child, headers from the hint."""
        text = spec["original_observation"]
        if spec["id"] == "multi_entity_source":
            person = entity_block("PERSON", text, name="Marta Riva", company="Acme")
            return "\n---ENTITY---\n".join([person, entity_block("COMPANY", text, name="Acme")])
        hint = spec["subject_hint"]
        return entity_block(
            hint["entity_type"], text, **{k: hint.get(k) for k in ("name", "email")}
        )


def entity_block(entity_type: str, observation: str, **identifiers) -> str:
    lines = ["#IDENTIFIERS", f"Entity type: {entity_type}", "Scope: entity"]
    for label in ("Name", "Email", "Phone", "Company"):
        if identifiers.get(label.lower()):
            lines.append(f"{label}: {identifiers[label.lower()]}")
    return "\n".join(lines + ["#ABOUT", observation])


class Ledger:
    """The runner's own accounting: durable intents plus the profile's whole ledger.

    ``budget.reserve`` compares against spend since UTC midnight; this compares
    every settled row of the profile since its first run, every unsettled hold
    and every intent still open against the milestone's cap. It is the first
    bound; the daily budget in the profile's ``.env`` is the second.
    """

    def __init__(self, profile: Profile, cap_usd: str = CAP_USD):
        self.path = profile.profile_dir / "corpus-intents.jsonl"
        self.cap = micro_usd(cap_usd)

    @staticmethod
    def rows(table, *where) -> List[dict]:
        with dbm.get_engine().connect() as conn:
            stmt = select(table.__table__).where(*where)
            return [dict(r) for r in conn.execute(stmt).mappings()]

    @classmethod
    def usage(cls, since: Optional[datetime] = None) -> List[dict]:
        return cls.rows(LlmUsage, *([LlmUsage.ts >= since] if since is not None else []))

    @classmethod
    def holds(cls) -> List[dict]:
        return cls.rows(LlmReservation, LlmReservation.settled_at.is_(None))

    def intents(self) -> List[dict]:
        lines = self.path.read_text().splitlines() if self.path.exists() else []
        records = [json.loads(line) for line in lines if line]
        settled = {r["intent_id"] for r in records if r.get("settled")}
        return [{**r, "open": r["intent_id"] not in settled} for r in records if "case_id" in r]

    def has(self, case_id: str) -> bool:
        return any(i["case_id"] == case_id for i in self.intents())

    def is_open(self, intent_id: str) -> bool:
        return any(i["intent_id"] == intent_id and i["open"] for i in self.intents())

    def totals(self) -> Dict[str, int]:
        return {
            "settled": sum(micro_usd(r["est_cost_usd"] or 0) for r in self.usage()),
            "held": sum(int(r["reserved_micro_usd"]) for r in self.holds()),
            "open_intents": sum(int(i["bound_micro_usd"]) for i in self.intents() if i["open"]),
        }

    def committed_micro(self) -> int:
        return sum(self.totals().values())

    def check(self, bound_micro: int) -> int:
        total = self.committed_micro()
        if total + bound_micro > self.cap:
            usd = f"committed {total / 1e6:.4f} + bound {bound_micro / 1e6:.4f} > cap {self.cap / 1e6:.2f}"
            raise CapExceeded(f"USD {usd}; nothing dispatched")
        return total

    def admit(self, case_id: str, bound_micro: int, *, force: bool = False) -> dict:
        """Write the case's intent — after the cap check, before any dispatch."""
        if self.has(case_id) and not force:
            raise IntentExists(f"{case_id} already has an intent; MNEMONIC_CORPUS_CASE re-runs it")
        intent = {
            "intent_id": uuid.uuid4().hex,
            "case_id": case_id,
            "bound_micro_usd": int(bound_micro),
            "committed_before_micro_usd": self.check(bound_micro),
            "opened_at": utc_now().isoformat(),
        }
        self._append(intent)
        return intent

    def settle(self, intent: dict, cost_micro: int, calls: int, *, held_micro: int = 0) -> None:
        record = {
            "intent_id": intent["intent_id"],
            "settled": True,
            "calls": calls,
            "held_micro_usd": held_micro,
        }
        self._append({**record, "cost_micro_usd": int(cost_micro), "at": utc_now().isoformat()})

    def record_grade(self, intent_id: str, verdict: str) -> None:
        self._append({"graded_intent_id": intent_id, "verdict": verdict})

    def record_failure(self, location: str, kind: str) -> None:
        self._append({"failed_case": location, "failure_kind": kind})

    def _append(self, record: dict) -> None:
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record) + "\n")
            handle.flush()
            os.fsync(handle.fileno())


class Runner:
    """One disposable profile, the corpus on it, and every dispatch behind an intent."""

    def __init__(
        self, monkeypatch, root, transport, secret, embedder, cap_usd=CAP_USD, profile_dir=None,
        resume=False,
    ):
        from zylch.memory import EmbeddingEngine, MemoryConfig
        from zylch.memory.blob_storage import BlobStorage

        self.transport = transport
        if embedder is not None:
            # The worker binds the class by name at import, so the shared stub alone
            # would leave it on the real model while the seeded blobs use the stub.
            stub_embedder(monkeypatch, embedder)
            monkeypatch.setattr(mem_mod, "EmbeddingEngine", lambda *a, **k: embedder)
        self.profile = Profile.boot(
            monkeypatch,
            root,
            secret=secret,
            profile_dir=profile_dir,
            arm=transport.arm,
            budget=cap_usd,
            resume=resume,
        )
        self.ledger = Ledger(self.profile, cap_usd)
        self.seeded = Seeded()
        self.storage = BlobStorage(get_session, embedder or EmbeddingEngine(MemoryConfig()))
        self.rows: List[dict] = []
        self.checkpoint = None

    def _bound(self, request: dict) -> int:
        """One request's reservation bound, priced exactly as ``budget.reserve`` prices it:
        the dict the client would send on the arm's transport (``corpus_live_provider``)."""
        return provider.bound(self.profile.arm, request)

    def bound_for(self, case_id: str) -> int:
        """One decision request's reservation bound for this case, as the engine prices it."""
        return self._bound(provider.decision_request(case_id))

    def extraction_bound(self, spec: dict) -> int:
        """The worker's extraction call for an automatic case; nothing for an interactive one."""
        if spec["caller_class"] != AUTOMATIC_OBSERVATION:
            return 0
        return self._bound(provider.extraction_request(spec, EXTRACTION_PROMPT))

    def intent_bound(self, spec: dict) -> int:
        """One extraction plus the decision allowance per expected child."""
        children = len(Seeded.decision_keys(spec))
        decisions = self.bound_for(spec["id"]) * EVENT_DISPATCH_ALLOWANCE * children
        return decisions + self.extraction_bound(spec)

    def start(self, case_ids: Sequence[str], *, first_case: Optional[str] = None) -> None:
        """The start-time cap check, then the candidates — before any mail or intent exists."""
        self.ledger.check(self.intent_bound(cases.case(first_case or case_ids[0])))
        for case_id in case_ids:
            self.seeded.seed_candidates(self.profile, cases.case(case_id), self.storage)

    def run_case(self, case_id: str, *, force: bool = False) -> dict:
        spec = cases.case(case_id)
        return self._execute(spec, self.ledger.admit(case_id, self.intent_bound(spec), force=force))

    def dispatch(self, intent: Optional[dict], fn):
        """Every paid path passes here: no open intent, no dispatch; the cost is settled after."""
        if intent is None or not self.ledger.is_open(intent["intent_id"]):
            raise IntentMissing("no open intent for this dispatch; refusing it")
        since = utc_now()
        from zylch.llm import budget
        from zylch.llm.budget_pricing import request_bound

        reserve = budget.reserve
        original = self.ledger.totals()

        def reserve_bounded(request, transport, *, quote=None):
            current = self.ledger.totals()
            accrued = sum(current[k] - original[k] for k in ("settled", "held"))
            if accrued + request_bound(request, transport) > intent["bound_micro_usd"]:
                raise CapExceeded("The next native reservation exceeds the remaining case intent")
            return reserve(request, transport, quote=quote)

        with patch.object(budget, "reserve", reserve_bounded):
            out = fn()
        usage = self.ledger.usage(since)
        cost = sum(micro_usd(r["est_cost_usd"] or 0) for r in usage)
        held = max(self.ledger.totals()["held"] - original["held"], 0)
        self.ledger.settle(intent, cost + held, len(usage), held_micro=held)
        return out, usage, cost

    def _execute(self, spec: dict, intent: Optional[dict]) -> dict:
        """One case behind its open intent; the row is mechanical, the verdict is the record's."""
        from tests.memory.corpus_live_record import blob_snapshot, target_hits

        targets = [self.seeded.real(t) for t in spec["expected"].get("forbidden_targets", [])]
        before, clock = blob_snapshot(targets), time.perf_counter()
        automatic = spec["caller_class"] == AUTOMATIC_OBSERVATION
        tag = intent["intent_id"][:8] if intent else ""
        run = (
            (lambda: self._automatic(spec, tag)) if automatic else (lambda: self.interactive(spec))
        )
        ops, usage, cost = self.dispatch(intent, run)
        children = [o for o in ops if o["parent_event_id"]] or ops
        committed = [tuple(p) for o in children for p in o["committed_ids"]]
        row = {
            "case_id": spec["id"],
            "caller_class": spec["caller_class"],
            "origin_expected": cases.build(spec["id"])[0].origin,
            "origins_recorded": sorted({o["origin"] for o in ops}),
            "operations": ops,
            "committed_ids": [list(p) for p in committed],
            "committed_content": {b: (blob_snapshot([b]).get(b) or ("",))[0] for b, _ in committed},
            "forbidden_target_hits": target_hits(before, blob_snapshot(targets), committed),
            "seeded_ids": {f: self.seeded.real(f) for f in self.seeded.ids},
            "intent_id": intent["intent_id"],
            "cost_usd": cost / 1e6,
            "calls": len(usage),
            "call_sites": sorted({r["call_site"] for r in usage}),
            "models": sorted({r["model"] for r in usage}),
            "latency_ms": round((time.perf_counter() - clock) * 1000),
            "committed_after_micro_usd": self.ledger.committed_micro(),
            "extraction_failures": getattr(self, "extraction_failures", []) if automatic else [],
        }
        self.rows.append(row)
        return row

    def interactive(self, spec: dict, kwargs: Optional[dict] = None) -> List[dict]:
        """A real turn: the interactive grant, ``submit`` through the ordinary path, a fresh id."""
        event, _ = cases.build(spec["id"])
        if kwargs is None:
            kwargs = self.transport.decision_kwargs(self.seeded.decisions(spec))
        with revocable_turn() as handle:
            event = replace(
                event,
                owner_id=self.profile.owner,
                company_key=self.profile.key,
                cancellation=handle,
            )
            commit_mod.submit(event, **kwargs)
        from tests.memory.corpus_live_record import operations

        return operations(event.event_id)

    def _automatic(self, spec: dict, tag: str) -> List[dict]:
        """One admitted item of the surrounding preparation run: the real worker, a real mail."""
        mail = self.seeded.seed_mail(self.profile, spec, tag)
        extraction, decisions = [self.seeded.extraction(spec)], self.seeded.decisions(spec)
        worker = self.transport.worker(self.profile.owner, extraction, decisions)
        self.extraction_failures = provider.record_failed_extractions(worker)
        asyncio.run(worker.process_email(mail))
        from tests.memory.corpus_live_record import operations

        return operations(f"email:{mail['id']}@")
