"""Saved provider and role policy; credentials never choose an explicit policy."""

import logging
import os
from pathlib import Path

from dotenv import dotenv_values

from . import role_pause
from .budget_pricing import BudgetError
from .roles import served, table

logger = logging.getLogger(__name__)
# (key, model, provider) already warned about: the first skip is a warning,
# repeats are debug, since every resolution and fingerprint re-reads them.
_skipped: set[tuple[str, str, str]] = set()

# One MODEL_<ROLE> profile key per role of the roster in roles/requirements.json.
ROLES = tuple("MODEL_" + role for role in table.roles())
BASE_KEYS = {
    "anthropic": "ANTHROPIC_MODEL",
    "mrcall": "MRCALL_CREDITS_MODEL",
    "openrouter": "OPENROUTER_MODEL",
}
PROXY_URL = "https://zylch.mrcall.ai"
# The model the company-answer chain runs after the discovery tool loop
# (`chain_model`), by its catalogue id, wherever the table in force picks it
# for CHAT on the profile's provider.
CHAIN_MODEL = "anthropic/claude-sonnet-5.5"
# The provider each client transport bills through.
TRANSPORT_PROVIDERS = {"direct": "anthropic", "openrouter": "openrouter", "proxy": "mrcall"}


def profile_values():
    directory = os.environ.get("ZYLCH_PROFILE_DIR")
    if not directory:
        return dict(os.environ)
    try:
        path = Path(directory) / ".env"
        text = path.read_text(encoding="utf-8")
        from io import StringIO

        from dotenv.parser import parse_stream

        if any(binding.error for binding in parse_stream(StringIO(text))):
            raise ValueError
        return dict(dotenv_values(stream=StringIO(text), interpolate=False))
    except (OSError, UnicodeError, ValueError):
        raise BudgetError(
            "AI paused: saved provider settings are unavailable or malformed."
        ) from None


def profile_value(key):
    return str(profile_values().get(key) or "").strip()


def resolve_provider(values=None):
    values = profile_values() if values is None else values
    explicit = str(values.get("LLM_PROVIDER") or "").strip()
    if explicit:
        if explicit not in ("anthropic", "mrcall", "openrouter"):
            raise BudgetError("AI paused: select a supported LLM provider.")
        return explicit
    # Legacy profiles retain their existing billing path; ambient shell keys
    # never override an active profile's explicit or legacy credentials.
    return "anthropic" if str(values.get("ANTHROPIC_API_KEY") or "").strip() else "mrcall"


def proxy_url(values):
    """The billing server a credits profile uses: MRCALL_PROXY_URL, else the default."""
    return str(values.get("MRCALL_PROXY_URL") or "").strip() or PROXY_URL


def credits_client(values, model):
    """The MrCall credits client for `model` (`make_llm_client`'s credits branch):
    the signed-in session, the profile's billing server and business, and the
    policy fingerprint the client keeps."""
    from zylch.auth import get_session

    from .client import LLMClient

    session = get_session()
    if session is None:
        raise RuntimeError("Sign in to use the selected MrCall credits billing mode.")
    client = LLMClient(
        transport="proxy",
        firebase_session=session,
        model=model,
        proxy_base_url=proxy_url(values),
        billing_business_id=str(values.get("SMS_BUSINESS_ID") or "").strip(),
    )
    client._saved_policy_fingerprint = client_fingerprint(values)
    return client


def resolve_model(role=None, model=None, *, values=None):
    """The model a call runs: an explicit model, else the saved MODEL_<ROLE>
    under every preset, else the role's pick in the table for `economy` /
    `balanced` on the saved provider. `custom` keeps the provider's base key
    (or DEFAULT_MODEL) and, with none saved, resolves the role under
    `economy`, so nobody is left model-less. A saved model counts only while
    the price snapshot lets it run on the provider (`runs_on`); a retired one
    is skipped and the table decides. No role means the base model, resolved
    as role CHAT.

    The pick reads the role's rankings in the table in force (`roles/table.py`):
    on OpenRouter its first ranked id; on a personal Anthropic key the first
    entry of its Anthropic ranking, and an empty one pauses that role with an
    explicit message; on MrCall credits the first ranked id the billing server
    serves (`roles/served.py`, its v2 capabilities read at most once an hour),
    and none served pauses the role, naming it. Nothing is guessed."""
    from . import external

    if external.current():
        # The job chooses the model. The profile's provider, its billing server
        # and its session have no part in an external run.
        return (model or "").strip() or external.PROVIDER
    values = profile_values() if values is None else values
    provider = resolve_provider(values)
    if model and model.strip():
        return model.strip()
    return _resolve(role or "MODEL_CHAT", values, provider, online=True)


def runs_on(model, provider):
    """True when `model` can run on `provider`: on a personal key the price
    snapshot prices it on that key's transport (`roles/prices.py`); on MrCall
    credits it prices it on either transport, since the billing server accepts
    any model its snapshot prices. A model the snapshot no longer lists, such
    as a retired one, runs nowhere."""
    from .roles import catalogue
    from .roles.prices import price

    if provider == "mrcall":
        return any(catalogue.pricing(model, t) for t in catalogue.TRANSPORTS)
    return bool(price(model, "direct" if provider == "anthropic" else "openrouter"))


def _saved(key, values, provider):
    """The model saved under `key` when it can run on `provider`, else None.
    A saved model that cannot run is skipped with a warning, so the role falls
    to the table instead of pausing on a model nobody can bill."""
    model = str(values.get(key) or "").strip()
    if not model:
        return None
    if runs_on(model, provider):
        return model
    first = (key, model, provider) not in _skipped
    _skipped.add((key, model, provider))
    (logger.warning if first else logger.debug)(
        f"[model_policy] saved {key}={model} cannot run on {provider} "
        "(not in the price snapshot); the role table decides instead"
    )
    return None


def _choice(role, values, provider):
    """The model saved for `role`, or None and the (preset, role) whose ranking
    decides. A saved model counts only while it can run (`runs_on`)."""
    saved = _saved(role, values, provider)
    if saved:
        return saved, None
    preset = str(values.get("LLM_MODEL_PRESET") or "custom").strip()
    if preset not in ("economy", "balanced", "custom"):
        raise BudgetError("AI paused: select a supported model preset.")
    if preset == "custom":
        explicit = _saved(BASE_KEYS[provider], values, provider) or _saved(
            "DEFAULT_MODEL", values, provider
        )
        if explicit:
            return explicit, None
        preset = "economy"
    return None, (preset, role.removeprefix("MODEL_"))


def _resolve(role, values, provider, *, online):
    """`role`'s model; on credits the served set is read when `online`, else
    only the cached one is used (no network)."""
    model, ranked = _choice(role, values, provider)
    if model:
        return model
    preset, name = ranked
    if provider == "mrcall":
        return served.pick(preset, name, proxy_url(values), online=online)
    return table.pick(preset, name, provider)


def chain_model(chat_model, provider=None, *, values=None, online=True):
    """The model of every stage of the company-answer chain after the discovery
    tool loop, which runs `chat_model`, the profile's CHAT model.

    It is the CHAT pick of the table in force on `provider` (the profile's own
    by default) when that pick is `CHAIN_MODEL`: under the profile's preset,
    and under `economy` for a `custom` profile, as a role with no saved model
    resolves. On OpenRouter the pick is the first `ranking` entry's catalogue
    id, on a personal Anthropic key the first `anthropic_ranking` entry's
    direct id, and on MrCall credits the first ranked id the billing server
    serves (`roles/served.py`, read when `online`, else only the cached
    answer). In every other case the chain keeps `chat_model`: the table picks
    another model, no table is in force, the preset is unsupported, or the
    billing server's answer is unread, unreadable or serves none of the
    ranked models. The provider is never another one than the profile's."""
    values = profile_values() if values is None else values
    try:
        provider = provider or resolve_provider(values)
        preset = str(values.get("LLM_MODEL_PRESET") or "custom").strip()
        if preset == "custom":
            preset = "economy"
        if preset not in table.PRESETS:
            return chat_model
        if provider == "mrcall":
            entries = table.ranking(preset, "CHAT")
            url = proxy_url(values)
            models = served.served(url) if online else served.cached(url)
            if models is None:
                return chat_model
            picked = served.choose(preset, "CHAT", entries, models)
            first = next(e for e in entries if picked in (e["id"], e.get("direct_id")))
        elif provider in table.PROVIDERS:
            anthropic = provider == "anthropic"
            entries = table.ranking(preset, "CHAT", "anthropic_ranking" if anthropic else "ranking")
            if not entries:
                return chat_model
            first = entries[0]
            picked = first["direct_id"] if anthropic else first["id"]
        else:
            return chat_model
    except (BudgetError, ValueError):
        return chat_model
    return picked if first["id"] == CHAIN_MODEL and picked else chat_model


def policy_snapshot():
    values = profile_values()
    provider = resolve_provider(values)
    if provider == "mrcall":
        # One read of the served set (cached one hour) for every role below,
        # each then resolved from the cache; a failed read leaves them None.
        try:
            served.served(proxy_url(values))
        except BudgetError:
            pass
    model = _snapshot_model(None, values)
    return {
        "provider": provider,
        "preset": str(values.get("LLM_MODEL_PRESET") or "custom"),
        "model": model,
        # The company-answer chain after the discovery tool loop (`chain_model`),
        # resolved with no network; the tool loop runs `model`.
        "chain_model": chain_model(model, provider, values=values, online=False),
        "roles": {role: _snapshot_model(role, values) for role in ROLES},
        # A role read as None above because it pauses, and why (role_pause.py).
        "paused": role_pause.reasons(ROLES, values),
        "quality_status": (
            "OpenRouter memory/task quality has not been measured."
            if provider == "openrouter"
            else "No new task-quality benchmark performed."
        ),
        "credential_configured": provider == "mrcall"
        or bool(
            str(
                values.get(
                    "OPENROUTER_API_KEY" if provider == "openrouter" else "ANTHROPIC_API_KEY"
                )
                or ""
            ).strip()
        ),
    }


def _snapshot_model(role, values):
    """A role the table cannot serve on this provider reads as None, not a crash."""
    try:
        return _resolve(role or "MODEL_CHAT", values, resolve_provider(values), online=False)
    except BudgetError:
        return None


def resolved_models(values):
    """``{MODEL_<ROLE>: model}`` as this profile resolves every role now, with no
    network (credits from the cached served set); None for a role that pauses."""
    try:
        provider = resolve_provider(values)
    except BudgetError:
        return {}
    models = {}
    for role in ROLES:
        try:
            models[role] = _resolve(role, values, provider, online=False)
        except (BudgetError, ValueError):
            models[role] = None
    return models


def _ranked_on_credits(values):
    """True when the profile is on credits and some role is decided by a ranking."""
    try:
        provider = resolve_provider(values)
        return provider == "mrcall" and any(_choice(r, values, provider)[1] for r in ROLES)
    except BudgetError:
        return False


def client_fingerprint(values):
    """The fingerprint a new client keeps. A credits profile whose roles a
    ranking decides reads the served set first (cached one hour), so the first
    read after the client is built does not change its fingerprint."""
    if _ranked_on_credits(values):
        served.served(proxy_url(values))
    return policy_fingerprint(values)


def policy_fingerprint(values=None):
    """In-memory digest only: refuse stale clients without storing credentials.

    It covers the saved policy keys and the model each role resolves to
    (`resolved_models`: no network, credits from the cached served set), not the
    table's version: a table refresh or a change of the served set that moves a
    model this profile runs reads as a settings change and aborts the runs in
    progress, a price refresh or a reorder that moves none of them does not
    (brief D9)."""
    import hashlib
    import json

    values = profile_values() if values is None else values
    keys = (
        *ROLES,
        "LLM_PROVIDER",
        "LLM_MODEL_PRESET",
        *BASE_KEYS.values(),
        "DEFAULT_MODEL",
        "ANTHROPIC_API_KEY",
        "OPENROUTER_API_KEY",
        "MRCALL_PROXY_URL",
        "SMS_BUSINESS_ID",
        "VOICE_ENGINE_PROVIDER",
        "OPENAI_API_KEY",
        "OPENAI_PROJECT_ID",
    )
    selected = {key: values.get(key) for key in keys}
    selected["resolved"] = resolved_models(values)
    return hashlib.sha256(json.dumps(selected, sort_keys=True).encode()).digest()


def isolated_voice_unlimited(values=None, directory=None):
    """Explicit file-only operator override, restricted to the isolated voice profile."""
    values = profile_values() if values is None else values
    return values.get("VOICE_ENGINE_UNLIMITED") == "1" and isolated_voice_profile(values, directory)


def isolated_voice_profile(values=None, directory=None):
    """Validate the isolated profile markers without changing ordinary policy."""
    directory = directory or os.environ.get("ZYLCH_PROFILE_DIR")
    if not directory:
        return False
    values = profile_values() if values is None else values
    uid = Path(directory).name
    return (
        all(
            values.get(key) == uid
            for key in ("OWNER_ID", "VOICE_SMOKE_TEST_PROFILE", "VOICE_ENGINE_ISOLATED_PROFILE")
        )
        and not (Path(directory) / "zylch.db").exists()
    )
