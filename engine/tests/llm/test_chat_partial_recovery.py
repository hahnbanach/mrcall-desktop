import hashlib
import json
import subprocess
import zipfile
from decimal import Decimal

import pytest

from .model_table_world import load_job

job = load_job()


@pytest.mark.parametrize("missing", ["chat-04", "chat-09"])
def test_recovery_reuses_only_verified_cases_and_preserves_cost(tmp_path, missing):
    import measurement_chat_evidence as evidence
    import measurement_chat_recovery as recovery

    model = "anthropic/claude-sonnet-5.5"
    scores = {"openrouter_tau_bench_verified_airline_accuracy": 0.788}
    measure = job.edges_of.Measurement(tmp_path, Decimal(2), "reference", dry=True)
    full = measure("CHAT", model, scores)
    source = next(tmp_path.glob("measure-*/chat-attempt.json"))
    report = evidence.collect(source)
    old = next(r for r in report["outcomes"] if r["case_id"] == missing)
    for key in set(old) - {"case_id", "arm", "attempt", "repetition", "case_sha256"}:
        del old[key]
    old.update(status="error", failure={"phase": "candidate", "category": "exception"})
    archive = tmp_path / "receipt.zip"
    with zipfile.ZipFile(archive, "w") as out:
        out.writestr("chat-case-outcomes.json", json.dumps([report]))
    sha = hashlib.sha256(archive.read_bytes()).hexdigest()
    call = dict(
        kind="measure",
        role="CHAT",
        model=model,
        bound_usd="2",
        spent_usd=str(full["spent_usd"]),
        outcome="not completed: CHAT: not every case was scored",
    )
    args = ({"artifact_id": 1}, model, measure.hashes("CHAT"), next(iter(scores.items())), call)
    with pytest.raises(ValueError, match="Unverified"):
        recovery.load(archive, "0" * 64, *args, mode="scripted")
    with pytest.raises(ValueError, match="Unbound"):
        recovery.load(archive, sha, *args)
    with pytest.raises(ValueError, match="Unexpected set"):
        recovery.load(
            archive,
            sha,
            *args,
            mode="scripted",
            missing="chat-04" if missing == "chat-09" else "chat-09",
        )
    prior = recovery.load(archive, sha, *args, mode="scripted", missing=missing)
    measure.chat_recovery[model] = prior
    cap = Decimal(2) - prior.prior_spend
    with pytest.raises(ValueError, match="cumulative"):
        measure("CHAT", model, scores, Decimal(2))
    with pytest.raises(ValueError, match="benchmark"):
        measure.project("CHAT", model, {})
    resumed = measure("CHAT", model, scores, cap)
    result = resumed["results"]["CHAT"].copy()
    linkage = result.pop("chat_recovery")
    assert result == full["results"]["CHAT"]
    report = evidence.collect(tmp_path / linkage["new_measurement"] / "chat-attempt.json")
    assert [r["case_id"] for r in report["outcomes"]] == [missing]
    assert report["prior_zip_sha256"] == sha
    assert resumed["spent_usd"] == Decimal(report["accounting_micro_usd"]["receipts"]) / 1_000_000
    assert 0 < resumed["spent_usd"] < cap

    def interrupt(command, **kwargs):
        assert command[-2:] == ["--chat-case", missing]
        raise subprocess.TimeoutExpired(command, kwargs["timeout"])

    measure.run = interrupt
    with pytest.raises(job.edges_of.Incomplete) as stopped:
        measure("CHAT", model, scores, cap)
    assert stopped.value.spent_usd + prior.prior_spend == 2
