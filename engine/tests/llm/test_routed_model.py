"""routed_model() + per-worker model-routing wiring (P4 / FIX 3).

routed_model() reads a MODEL_* knob LIVE from saved profile settings (blank/unset,
or a model the price snapshot no longer lists →
the role's table pick; under the default `custom` preset with no base model,
the role under `economy`, never None). The wiring tests assert each worker passes the
resolved value straight to its client factory, so flipping a knob in the
profile .env re-routes exactly that worker on its next call — no restart.
The profile these tests save has no provider and no key, so it bills MrCall
credits: an unset knob runs the first ranked id the billing server serves
(milestone 10 S6), here a server serving every model the fixture table ranks.
"""

import types
from unittest.mock import MagicMock

import pytest

from zylch.llm import routed_model

from . import model_table_fixture as fixture
from .test_model_policy_roles import expected


@pytest.fixture
def saved_model(tmp_path, monkeypatch):
    fixture.serve(fixture.everything())
    monkeypatch.setenv("ZYLCH_PROFILE_DIR", str(tmp_path))
    path = tmp_path / ".env"
    values = {}
    path.write_text("")

    def save(key, value=None):
        if value is None:
            values.pop(key, None)
        else:
            values[key] = value
        path.write_text("".join(f'{k}="{v}"\n' for k, v in values.items()))

    return save


# ── routed_model() unit behaviour ───────────────────────────────────────
def test_routed_model_returns_value_when_set(monkeypatch, saved_model):
    saved_model("MODEL_UNIT_TEST", "claude-sonnet-5")
    assert routed_model("MODEL_UNIT_TEST") == "claude-sonnet-5"


def test_routed_model_skips_a_retired_saved_model(monkeypatch, saved_model):
    saved_model("MODEL_DEDUP", "claude-sonnet-4-5")
    assert routed_model("MODEL_DEDUP") == expected("economy", "DEDUP", "mrcall")


def test_routed_model_strips_whitespace(monkeypatch, saved_model):
    saved_model("MODEL_UNIT_TEST", "  claude-haiku-4-5  ")
    assert routed_model("MODEL_UNIT_TEST") == "claude-haiku-4-5"


def test_routed_model_blank_is_the_role_default(monkeypatch, saved_model):
    saved_model("MODEL_DEDUP", "   ")
    assert routed_model("MODEL_DEDUP") == expected("economy", "DEDUP", "mrcall")


def test_routed_model_unset_is_the_role_default(monkeypatch, saved_model):
    saved_model("MODEL_DEDUP")
    assert routed_model("MODEL_DEDUP") == expected("economy", "DEDUP", "mrcall")


def test_routed_model_is_isolated_per_key(monkeypatch, saved_model):
    saved_model("MODEL_A", "claude-opus-5")
    saved_model("MODEL_INTENT")
    assert routed_model("MODEL_A") == "claude-opus-5"
    assert routed_model("MODEL_INTENT") == expected("economy", "INTENT", "mrcall")


# ── wiring: MODEL_TASK_DETECTION → TaskWorker.__init__ ──────────────────
def _neuter_heavy_worker_deps(monkeypatch, module):
    """Stub the embedding/search machinery so a worker's __init__ is cheap."""
    monkeypatch.setattr(module, "EmbeddingEngine", lambda *a, **k: object())
    monkeypatch.setattr(module, "HybridSearchEngine", lambda *a, **k: object())
    if hasattr(module, "BlobStorage"):
        monkeypatch.setattr(module, "BlobStorage", lambda *a, **k: object())


def test_task_detection_knob_wired(monkeypatch, saved_model):
    import zylch.workers.task_creation as tc

    captured = {}
    monkeypatch.setattr(
        tc, "make_llm_client", lambda model=None: captured.setdefault("model", model)
    )
    _neuter_heavy_worker_deps(monkeypatch, tc)
    monkeypatch.setattr(
        "zylch.workers.thread_presenter.load_user_aliases_for_owner",
        lambda owner: [],
    )

    saved_model("MODEL_TASK_DETECTION", "z-ai/glm-5.3-flash")
    tc.TaskWorker(MagicMock(), "owner@x.io", "owner@x.io")
    assert captured["model"] == "z-ai/glm-5.3-flash"


def test_task_detection_knob_default_is_the_role_default(monkeypatch, saved_model):
    import zylch.workers.task_creation as tc

    captured = {}
    monkeypatch.setattr(
        tc, "make_llm_client", lambda model=None: captured.setdefault("model", model)
    )
    _neuter_heavy_worker_deps(monkeypatch, tc)
    monkeypatch.setattr(
        "zylch.workers.thread_presenter.load_user_aliases_for_owner",
        lambda owner: [],
    )

    saved_model("MODEL_TASK_DETECTION")
    tc.TaskWorker(MagicMock(), "owner@x.io", "owner@x.io")
    assert captured["model"] == expected("economy", "TASK_DETECTION", "mrcall")


# ── wiring: MODEL_MEMORY_EXTRACT + MODEL_MEMORY_MERGE → MemoryWorker ─────
def test_memory_extract_and_merge_knobs_wired(monkeypatch, saved_model):
    import zylch.workers.memory as mem

    captured = {}
    monkeypatch.setattr(
        mem, "make_llm_client", lambda model=None: captured.setdefault("extract", model)
    )

    class _FakeMerge:
        def __init__(self, model=None):
            captured["merge"] = model

    monkeypatch.setattr(mem, "LLMMergeService", _FakeMerge)
    _neuter_heavy_worker_deps(monkeypatch, mem)

    saved_model("MODEL_MEMORY_EXTRACT", "qwen/qwen3.8-max-0902")
    saved_model("MODEL_MEMORY_MERGE", "anthropic/claude-opus-5")
    mem.MemoryWorker(MagicMock(), "owner@x.io")
    assert captured["extract"] == "qwen/qwen3.8-max-0902"
    assert captured["merge"] == "anthropic/claude-opus-5"


# ── wiring: MODEL_MEMORY_MERGE → merge_gate_selfcheck's own service ─────
def test_merge_gate_uses_memory_merge_knob(monkeypatch, saved_model):
    from zylch.memory.llm_merge import merge_gate_selfcheck

    captured = {}

    def _fake_factory(model=None):
        captured["model"] = model
        client = MagicMock()
        client.model = model or "default"
        client.create_message_sync.return_value = types.SimpleNamespace(
            stop_reason="end_turn",
            content=[types.SimpleNamespace(type="text", text='{"action": "SKIP", "reason": "x"}')],
        )
        return client

    monkeypatch.setattr("zylch.memory.llm_merge.make_llm_client", _fake_factory)
    saved_model("MODEL_MEMORY_MERGE", "anthropic/claude-sonnet-5")

    res = merge_gate_selfcheck()  # merge_service=None → builds its own
    assert captured["model"] == "anthropic/claude-sonnet-5"
    assert res["healthy"] is True  # SKIP → the role did not fold the two
