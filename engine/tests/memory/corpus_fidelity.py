"""Frozen decisions for the automatic source auditor, graded on the actual model response."""

import asyncio
import hashlib
import json
from pathlib import Path

from types import SimpleNamespace

from zylch.services.preparation import bounded_item, preparation_run
from zylch.memory.mnemonic import authorization, prompts, source_fidelity
from zylch.memory.mnemonic.contracts import Candidate
from zylch.memory.mnemonic.ingestion import Source, _parent
from zylch.memory.mnemonic.proposals import Proposal, WriteTarget
from zylch.memory.response_validation import MemoryResponseError

from tests.memory import corpus_live_provider as provider

FIXTURE = Path(__file__).parents[1] / "fixtures" / "mnemonic" / "source_fidelity.json"


def digest(value):
    canonical = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode()).hexdigest()


def inputs():
    for row in json.loads(FIXTURE.read_bytes()):
        prior = row["prior"]
        proposal = Proposal(
            "UPDATE" if prior else "CREATE",
            "PERSON",
            "entity",
            row["content"],
            write_set=(WriteTarget("target", "version", "target"),) if prior else (),
        )
        yield row, proposal


def requests():
    for row, proposal in inputs():
        yield row, source_fidelity.request(row["original"], row["prior"], proposal)


def projected_requests(spec):
    from tests.memory import mnemonic_cases
    from tests.memory.corpus_live_env import Seeded
    from zylch.memory.mnemonic import agent

    event, candidates = mnemonic_cases.build(spec["id"])
    shown = {c.blob_id: c.content for c in candidates}
    for key in Seeded.decision_keys(spec):
        payload = json.loads(mnemonic_cases.decision_text(key))
        if payload["action"] in ("CREATE", "UPDATE"):
            proposal = agent._proposal_from(payload)
            previous = shown[proposal.target.blob_id] if proposal.target else None
            yield source_fidelity.request(event.observation, previous, proposal)


def bindings():
    return {
        row["id"]: {"request_sha256": digest(query), "expected": row["supported"]}
        for row, query in requests()
    }


def case_digest(incidents):
    from tests.memory.corpus_live_env import EXTRACTION_PROMPT

    checker = hashlib.sha256(Path(source_fidelity.__file__).read_bytes()).hexdigest()
    return digest(
        {
            "incidents": incidents,
            "automatic_outcome_grading": merge_digest(),
            "extract": EXTRACTION_PROMPT,
            "auditor": checker,
            "source_fidelity": json.loads(FIXTURE.read_bytes()),
        }
    )


def merge_digest():
    return digest(
        {
            "decision": prompts.MNEMONIC_INSTRUCTIONS,
            "source_fidelity": {row["id"]: digest(query) for row, query in requests()},
        }
    )


def scripted_support(query):
    data = json.loads(query["messages"][0]["content"])
    return json.dumps(
        {
            "support": [
                {
                    "lines": [int(n) for n in data["lines"]],
                    "from": "original",
                    "quote": data["original"],
                }
            ]
        }
    )


def measure(runner):
    from zylch.llm import routed_model
    from zylch.llm.client import make_llm_client

    checks = {}
    checkpoint = getattr(runner, "checkpoint", None)
    for case, proposal in inputs():
        key = case["id"]
        unit = "check:source-fidelity:" + key
        if checkpoint is not None and unit in checkpoint.units:
            checks[key] = checkpoint.units[unit]
            continue
        query = source_fidelity.request(case["original"], case["prior"], proposal)
        if runner.transport.dry:
            answer = (
                scripted_support(query) if case["supported"] else '{"issue":"unsupported claim"}'
            )
            client = provider.scripted_client(runner.profile.arm, answer)
        else:
            client = make_llm_client(model=routed_model("MODEL_MEMORY_MERGE"))

        captured = []

        def send(**effective):
            if effective != query or captured:
                raise RuntimeError("The native source audit differs from the admitted request")
            captured.append(digest(effective))
            return client.create_message_sync(**effective)

        @bounded_item("memory:email")
        async def evaluate(owner, item):
            source = Source("email", item["id"], case["original"], "memory:email")
            event = _parent(owner.owner_id, runner.profile.key, source)
            prior = [Candidate("target", case["prior"], "version")] if case["prior"] else []
            grant = authorization.issue_grant(event)
            try:
                return source_fidelity.check(
                    SimpleNamespace(create_message_sync=send), grant, event, proposal, prior
                ).ok
            except MemoryResponseError:
                return None
            finally:
                authorization.revoke_grant(grant)

        def check():
            with preparation_run(runner.profile.owner, explicit=True):
                return asyncio.run(
                    evaluate(
                        SimpleNamespace(owner_id=runner.profile.owner),
                        {"id": "source-fidelity-" + case["id"]},
                    )
                )

        bound = provider.bound(runner.profile.arm, query)
        intent = runner.ledger.admit(unit, bound)
        result, usage, cost = runner.dispatch(intent, check)
        if (
            len(captured) != 1
            or len(usage) != 1
            or usage[0]["call_site"] != source_fidelity.CALL_SITE
        ):
            raise RuntimeError("The source audit was not settled under its own call site")
        checks[key] = {
            "request_sha256": captured[0],
            "accepted": result,
            "calls": len(usage),
            "model": usage[0]["model"],
            "intent_id": intent["intent_id"],
            "cost_micro_usd": cost,
        }
        if checkpoint is not None:
            checkpoint.save(unit, checks[key])
    return checks
