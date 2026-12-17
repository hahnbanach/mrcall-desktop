"""The roster in code (milestone 10a slice 3; rankings since milestone 10 S6): every role resolves through the table.

`resolve_model(role)` answers, in order: an explicit model; the saved
`MODEL_<ROLE>` under every preset; under `economy` / `balanced` the role's
pick in the table in force for the saved provider (anthropic: the direct id
of the first entry of its Anthropic ranking, and a role whose Anthropic
ranking is empty pauses, naming itself; openrouter: the catalogue id of the
first entry of its ranking; mrcall: the first ranked id the billing server
serves, its direct id when the server lists that as Anthropic's —
`test_served.py` covers the server's answers); under `custom` the provider's
base key or DEFAULT_MODEL, and with neither the role under `economy` — never
None, never Haiku. The table in force is the fixture table
(`tests/fixtures/llm/model-table/table.json`, put in force for every test by
the root conftest), and the billing server of these cases serves everything it
ranks (`model_table_fixture.everything`); the expected values are read here
straight from the fixture's JSON, not through the module under test.
`llm_available()` checks only the saved provider's credential.
"""

from __future__ import annotations

import pytest

import zylch.llm as llm
from zylch.llm import client as llm_client
from zylch.llm import model_policy
from zylch.llm.budget_pricing import BudgetError
from zylch.llm.model_policy import ROLES, policy_fingerprint, resolve_model

from . import model_table_fixture as fixture

TABLE = fixture.doc("table.json")
ROSTER = tuple(fixture.requirements()["roles"])
PROVIDERS = ("anthropic", "openrouter", "mrcall")
BASE_KEYS = {
    "anthropic": "ANTHROPIC_MODEL",
    "mrcall": "MRCALL_CREDITS_MODEL",
    "openrouter": "OPENROUTER_MODEL",
}


@pytest.fixture(autouse=True)
def billing_server_serves_everything():
    """The credits cases run against a server serving every ranked model."""
    fixture.serve(fixture.everything())


def expected(preset: str, role: str, provider: str) -> str | None:
    """The table's model for a role, read from the fixture JSON independently:
    None where the provider has nothing ranked (the call pauses). Credits: the
    first ranked entry's direct id, a server serving everything listing it."""
    record = TABLE["presets"][preset]["roles"][role]
    if provider == "openrouter":
        return record["ranking"][0]["id"]
    if provider == "anthropic":
        ranked = record["anthropic_ranking"]
        return ranked[0]["direct_id"] if ranked else None
    first = record["ranking"][0]
    return first["direct_id"] or first["id"]


def saved(provider: str, preset: str, **extra: str) -> dict:
    return {"LLM_PROVIDER": provider, "LLM_MODEL_PRESET": preset, **extra}


@pytest.mark.parametrize("provider", PROVIDERS)
@pytest.mark.parametrize("preset", ("economy", "balanced"))
@pytest.mark.parametrize("role", ROSTER)
def test_every_role_resolves_to_the_tables_pick(role, preset, provider):
    model = expected(preset, role, provider)
    if model is None:  # nothing ranked on this provider: an explicit pause, never a guess
        with pytest.raises(BudgetError, match=f"no Anthropic model for role {role}: "):
            resolve_model("MODEL_" + role, values=saved(provider, preset))
        return
    assert resolve_model("MODEL_" + role, values=saved(provider, preset)) == model


def test_the_roster_is_the_requirements_roster():
    assert ROLES == tuple("MODEL_" + role for role in ROSTER)
    assert "MODEL_REPLY_NEED" in ROLES and "MODEL_MNEMONIC" in ROLES


# Saved ids the fixture snapshot prices on each provider's transport (credits
# accept a price on either transport), distinct per key so each assertion
# names which key won. `RETIRED` is in no snapshot layer.
SAVED = {
    "anthropic": {"role": "claude-haiku-4-5", "base": "claude-sonnet-5", "default": "claude-opus-5"},
    "openrouter": {
        "role": "z-ai/glm-5.3-flash",
        "base": "qwen/qwen3.8-max-0902",
        "default": "anthropic/claude-opus-5",
    },
    "mrcall": {
        "role": "z-ai/glm-5.3-flash",
        "base": "qwen/qwen3.8-max-0902",
        "default": "claude-opus-5",
    },
}
RETIRED = "claude-sonnet-4-5"


@pytest.mark.parametrize("provider", PROVIDERS)
@pytest.mark.parametrize("preset", ("economy", "balanced", "custom"))
def test_explicit_role_key_wins_under_every_preset(preset, provider):
    ids = SAVED[provider]
    values = saved(provider, preset, MODEL_DEDUP=ids["role"])
    values[BASE_KEYS[provider]] = ids["base"]
    values["DEFAULT_MODEL"] = ids["default"]
    assert resolve_model("MODEL_DEDUP", values=values) == ids["role"]
    assert resolve_model("MODEL_DEDUP", "call-model", values=values) == "call-model"
    assert resolve_model("MODEL_INTENT", values={**values, "MODEL_DEDUP": RETIRED}) != RETIRED


@pytest.mark.parametrize("provider", PROVIDERS)
def test_custom_keeps_the_base_key_then_default_model(provider):
    ids = SAVED[provider]
    values = saved(provider, "custom", DEFAULT_MODEL=ids["default"])
    assert resolve_model("MODEL_TRAIN", values=values) == ids["default"]
    values[BASE_KEYS[provider]] = ids["base"]
    assert resolve_model("MODEL_TRAIN", values=values) == ids["base"]
    assert resolve_model(values=values) == ids["base"]


@pytest.mark.parametrize("provider", PROVIDERS)
@pytest.mark.parametrize("preset", ("economy", "balanced", "custom"))
def test_a_retired_saved_role_model_gives_way_to_the_table(preset, provider, caplog):
    """A saved MODEL_<ROLE> the snapshot no longer prices is skipped: the role
    resolves as if nothing were saved (custom: under economy), with a warning
    naming the key and the model, instead of pausing at the pricing check."""
    table_preset = "economy" if preset == "custom" else preset
    with caplog.at_level("WARNING", logger="zylch.llm.model_policy"):
        model = resolve_model("MODEL_DEDUP", values=saved(provider, preset, MODEL_DEDUP=RETIRED))
    assert model == expected(table_preset, "DEDUP", provider)
    assert model_policy.runs_on(model, provider)
    logged = [r.getMessage() for r in caplog.records]
    assert any(f"MODEL_DEDUP={RETIRED}" in m and provider in m for m in logged) or (
        ("MODEL_DEDUP", RETIRED, provider) in model_policy._skipped
    )


@pytest.mark.parametrize("provider", PROVIDERS)
def test_a_retired_custom_base_or_default_model_gives_way_to_the_table(provider):
    """Support's November profile: custom, every key on a retired model."""
    values = saved(provider, "custom", DEFAULT_MODEL=RETIRED)
    values[BASE_KEYS[provider]] = RETIRED
    for role in ROSTER:
        values["MODEL_" + role] = RETIRED
    for role in ROSTER:
        model = expected("economy", role, provider)
        if model is None:
            with pytest.raises(BudgetError, match=f"no Anthropic model for role {role}: "):
                resolve_model("MODEL_" + role, values=values)
            continue
        assert resolve_model("MODEL_" + role, values=values) == model
    # A retired base key falls through to a DEFAULT_MODEL that still runs.
    values["DEFAULT_MODEL"] = SAVED[provider]["default"]
    for role in ROSTER:
        values.pop("MODEL_" + role)
    assert resolve_model("MODEL_TRAIN", values=values) == SAVED[provider]["default"]


def test_a_retired_model_warns_once_per_key(caplog):
    values = saved("anthropic", "economy", MODEL_DEDUP="claude-retired-for-warning-test")
    with caplog.at_level("DEBUG", logger="zylch.llm.model_policy"):
        resolve_model("MODEL_DEDUP", values=values)
        resolve_model("MODEL_DEDUP", values=values)
    lines = [r for r in caplog.records if "claude-retired-for-warning-test" in r.getMessage()]
    assert [r.levelname for r in lines] == ["WARNING", "DEBUG"]
    assert "MODEL_DEDUP" in lines[0].getMessage() and "anthropic" in lines[0].getMessage()


def test_a_model_priced_on_the_other_transport_does_not_run_on_a_personal_key():
    """An OpenRouter catalogue id saved on an Anthropic key cannot run there;
    on credits a price on either transport is enough."""
    assert not model_policy.runs_on("moonshotai/kimi-k3", "anthropic")
    assert model_policy.runs_on("moonshotai/kimi-k3", "openrouter")
    assert model_policy.runs_on("moonshotai/kimi-k3", "mrcall")
    assert model_policy.runs_on("claude-opus-5", "mrcall")
    assert not model_policy.runs_on("claude-opus-5", "openrouter")
    assert not any(model_policy.runs_on(RETIRED, p) for p in PROVIDERS)
    values = saved("anthropic", "economy", MODEL_DEDUP="moonshotai/kimi-k3")
    assert resolve_model("MODEL_DEDUP", values=values) == expected("economy", "DEDUP", "anthropic")


def test_the_fingerprint_follows_a_skip_that_changes_the_model():
    """A retired saved model resolves to the table, so a client built on the
    priced model it replaced refuses dispatch when the saved model changes."""
    retired = saved("anthropic", "economy", MODEL_DEDUP=RETIRED)
    priced = saved("anthropic", "economy", MODEL_DEDUP="claude-haiku-4-5")
    assert model_policy.resolved_models(retired)["MODEL_DEDUP"] == expected(
        "economy", "DEDUP", "anthropic"
    )
    assert policy_fingerprint(retired) != policy_fingerprint(priced)
    # The same saved text fingerprints differently once the snapshot retires
    # it: the resolved model, not only the saved keys, is in the digest.
    from zylch.llm.roles import catalogue

    still_priced = saved("anthropic", "economy", MODEL_DEDUP="claude-haiku-4-5")
    before = policy_fingerprint(still_priced)
    real = catalogue.pricing
    try:
        catalogue.pricing = lambda m, t: None if m == "claude-haiku-4-5" else real(m, t)
        import zylch.llm.roles.prices as prices

        real_price = prices.price
        prices.price = lambda m, t: None if m == "claude-haiku-4-5" else real_price(m, t)
        after = policy_fingerprint(still_priced)
    finally:
        catalogue.pricing = real
        prices.price = real_price
    assert before != after


@pytest.mark.parametrize("provider", PROVIDERS)
@pytest.mark.parametrize("role", ROSTER)
def test_custom_with_nothing_saved_resolves_the_role_under_economy(role, provider):
    for preset in ("custom", ""):  # a blank preset is the default, custom
        model = resolve_model("MODEL_" + role, values=saved(provider, preset))
        assert model == expected("economy", role, provider)
        assert model and "haiku" not in model


@pytest.mark.parametrize("provider", PROVIDERS)
def test_no_role_is_the_chat_role(provider):
    for preset in ("economy", "balanced", "custom"):
        values = saved(provider, preset)
        assert resolve_model(values=values) == resolve_model("MODEL_CHAT", values=values)
    chat = SAVED[provider]["role"]
    assert resolve_model(values=saved(provider, "economy", MODEL_CHAT=chat)) == chat


def test_routed_model_resolves_a_custom_profile(tmp_path, monkeypatch):
    monkeypatch.setenv("ZYLCH_PROFILE_DIR", str(tmp_path))
    (tmp_path / ".env").write_text("LLM_PROVIDER=openrouter\nOPENROUTER_API_KEY=k\n")
    assert llm.routed_model("MODEL_REANALYZE") == expected("economy", "REANALYZE", "openrouter")


def test_unknown_role_and_preset_refuse():
    with pytest.raises(ValueError, match="MODEL_NOT_A_ROLE|NOT_A_ROLE"):
        resolve_model("MODEL_NOT_A_ROLE", values=saved("anthropic", "economy"))
    with pytest.raises(BudgetError, match="supported model preset"):
        resolve_model("MODEL_CHAT", values=saved("anthropic", "premium"))


def test_a_role_the_billing_server_serves_nothing_of_pauses(monkeypatch):
    """The 10a `mrcall` column's null record, now: no ranked model of DEDUP
    under `balanced` is served (the server lists only Opus 5.5, by both ids)."""
    record = TABLE["presets"]["balanced"]["roles"]["DEDUP"]["ranking"]
    assert "anthropic/claude-opus-5.5" not in {entry["id"] for entry in record}
    fixture.serve(
        [
            fixture.served_entry("claude-opus-5-5", "anthropic"),
            fixture.served_entry("anthropic/claude-opus-5.5", "openrouter"),
        ]
    )
    with pytest.raises(BudgetError, match="no model served for role DEDUP"):
        resolve_model("MODEL_DEDUP", values=saved("mrcall", "balanced"))
    # The other providers and roles keep resolving; the snapshot reports None.
    assert resolve_model("MODEL_DEDUP", values=saved("openrouter", "balanced"))
    assert resolve_model("MODEL_CHAT", values=saved("mrcall", "balanced")) == "claude-opus-5-5"
    monkeypatch.setattr(model_policy, "profile_values", lambda: saved("mrcall", "balanced"))
    assert model_policy.policy_snapshot()["roles"]["MODEL_DEDUP"] is None


def test_an_empty_anthropic_ranking_pauses_only_the_personal_anthropic_key(monkeypatch):
    """MNEMONIC under `balanced` ranks no Anthropic model (allowed by the gates):
    a personal Anthropic key pauses on it, naming it; every other profile runs."""
    assert TABLE["presets"]["balanced"]["roles"]["MNEMONIC"]["anthropic_ranking"] == []
    with pytest.raises(BudgetError) as paused:
        resolve_model("MODEL_MNEMONIC", values=saved("anthropic", "balanced"))
    assert str(paused.value) == (
        "AI paused: no Anthropic model for role MNEMONIC: none of the models ranked for it "
        "under the balanced preset is an Anthropic model, so a personal Anthropic key cannot "
        "run it. In Settings, choose the custom preset with an Anthropic model as the default "
        "model, or another billing choice."  # Settings has no MNEMONIC field
    )
    assert resolve_model("MODEL_MNEMONIC", values=saved("openrouter", "balanced")) == (
        "moonshotai/kimi-k3"
    )
    assert resolve_model("MODEL_MNEMONIC", values=saved("mrcall", "balanced")) == (
        "moonshotai/kimi-k3"
    )
    assert resolve_model("MODEL_MNEMONIC", values=saved("anthropic", "economy"))
    assert resolve_model("MODEL_CHAT", values=saved("anthropic", "balanced")) == ("claude-opus-5-5")
    # An explicit choice for the role still runs on the personal key.
    values = saved("anthropic", "balanced", MODEL_MNEMONIC="claude-opus-5-5")
    assert resolve_model("MODEL_MNEMONIC", values=values) == "claude-opus-5-5"


def test_policy_snapshot_lists_every_role(monkeypatch):
    monkeypatch.setattr(model_policy, "profile_values", lambda: saved("anthropic", "balanced"))
    snapshot = model_policy.policy_snapshot()
    assert set(snapshot["roles"]) == {"MODEL_" + role for role in ROSTER}
    for role in ROSTER:
        assert snapshot["roles"]["MODEL_" + role] == expected("balanced", role, "anthropic")
    assert snapshot["model"] == expected("balanced", "CHAT", "anthropic")
    assert snapshot["roles"]["MODEL_MNEMONIC"] is None  # paused: an empty Anthropic ranking


@pytest.mark.parametrize("role", ROSTER)
def test_fingerprint_follows_every_role_key(role):
    values = saved("anthropic", "economy")
    assert policy_fingerprint(values) != policy_fingerprint({**values, "MODEL_" + role: "x"})


# ── llm_available(): credential only, no model, no client ───────────────
@pytest.fixture
def no_client(monkeypatch):
    def refuse(*args, **kwargs):
        pytest.fail("llm_available must not resolve a model or build a client")

    for module in (llm, llm_client):
        monkeypatch.setattr(module, "make_llm_client", refuse)
        monkeypatch.setattr(module, "try_make_llm_client", refuse)
    monkeypatch.setattr(llm_client.LLMClient, "__init__", refuse)
    monkeypatch.setattr(model_policy, "resolve_model", refuse)


def profile(tmp_path, monkeypatch, text):
    monkeypatch.setenv("ZYLCH_PROFILE_DIR", str(tmp_path))
    (tmp_path / ".env").write_text(text)


@pytest.mark.parametrize(
    "provider,key", [("anthropic", "ANTHROPIC_API_KEY"), ("openrouter", "OPENROUTER_API_KEY")]
)
def test_llm_available_reads_the_saved_key(tmp_path, monkeypatch, no_client, provider, key):
    monkeypatch.setenv(key, "ambient-must-not-count")
    profile(tmp_path, monkeypatch, f"LLM_PROVIDER={provider}\n")
    assert llm.llm_available() is False
    profile(tmp_path, monkeypatch, f"LLM_PROVIDER={provider}\n{key}=  \n")
    assert llm.llm_available() is False
    profile(tmp_path, monkeypatch, f"LLM_PROVIDER={provider}\n{key}=saved\n")
    assert llm.llm_available() is True


def test_llm_available_on_credits_needs_a_session(tmp_path, monkeypatch, no_client):
    import zylch.auth

    profile(tmp_path, monkeypatch, "LLM_PROVIDER=mrcall\nANTHROPIC_API_KEY=other\n")
    monkeypatch.setattr(zylch.auth, "get_session", lambda: None)
    assert llm.llm_available() is False
    monkeypatch.setattr(zylch.auth, "get_session", lambda: object())
    assert llm.llm_available() is True


def test_llm_available_never_raises(tmp_path, monkeypatch, no_client):
    profile(tmp_path, monkeypatch, "LLM_PROVIDER=unknown\nANTHROPIC_API_KEY=k\n")
    assert llm.llm_available() is False
    profile(tmp_path, monkeypatch, "LLM_PROVIDER='unterminated\n")
    assert llm.llm_available() is False


@pytest.mark.parametrize("provider", PROVIDERS)
@pytest.mark.parametrize("default", (RETIRED, "claude-opus-5"))
def test_a_chat_turn_runs_the_chat_role_not_default_model(provider, default, monkeypatch):
    """Chat turns once ran the profile's DEFAULT_MODEL under every preset,
    bypassing the policy. A turn now runs the CHAT role as resolved, whatever
    DEFAULT_MODEL holds; only an explicit per-turn model overrides it."""
    from zylch.assistant.models import ModelSelector
    from zylch.tools.config import ToolConfig
    from zylch.tools.factory import ToolFactory

    values = saved(provider, "economy", DEFAULT_MODEL=default)
    monkeypatch.setattr(model_policy, "profile_values", lambda: values)
    selector = ToolFactory.create_model_selector(ToolConfig())
    assert selector.select_model("hello") == expected("economy", "CHAT", provider)
    assert selector.select_model("hello", force_model="turn-model") == "turn-model"
    assert ModelSelector("pinned-model").select_model("hello") == "pinned-model"
