"""Settings schema for the Zylch profile `.env`.

Single source of truth for the editable fields exposed to the desktop
Settings tab and to anything else that needs to know "what can I edit
in a profile". Mirrors the prompts asked by `zylch init`
(`zylch/cli/setup.py`); secrets are flagged so the RPC layer can mask
them on read.

Reading and writing the actual `.env` lives in
`zylch.services.settings_io` to keep this file pure metadata.
"""

from __future__ import annotations

from typing import Any, Dict, List, TypedDict

from zylch.llm import roles
from zylch.services.credential_policy import excluded_finance_setting


class ModelChoice(TypedDict, total=False):
    value: str  # model id written to the .env (direct or OpenRouter catalogue id)
    label: str  # readable name derived from the id (`roles.label`)
    note: str  # one-line hint: the transport the id runs on


class SettingsField(TypedDict, total=False):
    key: str
    label: str
    type: str  # one of: text, password, number, select, textarea, model
    group: str
    optional: bool
    options: List[str]
    model_choices: List[ModelChoice]  # for type "model": the tier dropdown
    suggested: str  # for type "model": canonical id greyed as "recommended"
    help: str
    secret: bool  # True for password / api keys — masked in settings_get
    default: str  # placeholder / first-option hint shown when the value is unset


# Legacy schema choices; Desktop uses the billing-specific llm.models catalog.
# Choices, role suggestions, the OpenRouter default and the preset help come
# from the role table through its reader (`zylch/llm/roles/__init__.py`), at
# each `get_schema()` call: the table in force is refreshed at run time
# (`zylch/llm/roles/distribution.py`), so nothing is read at import.


# Order = display order. Groups are also rendered in this order.
SETTINGS_SCHEMA: List[SettingsField] = [
    {"key": "ANTHROPIC_MODEL", "label": "Personal Anthropic model", "type": "text",
     "group": "LLM", "optional": True, "help": "Used by custom policy; role overrides remain active."},
    {"key": "MRCALL_CREDITS_MODEL", "label": "MrCall credits model", "type": "text",
     "group": "LLM", "optional": True, "help": "Select an available billing-server model; no personal key required."},
    {
        "key": "LLM_PROVIDER",
        "label": "AI billing provider",
        "type": "select",
        "group": "LLM",
        "optional": True,
        "options": ["anthropic", "mrcall", "openrouter"],
        "help": "Choose billing explicitly. Blank preserves existing profile routing; switching models never switches billing.",
    },
    {
        "key": "LLM_MODEL_PRESET",
        "label": "Model policy",
        "type": "select",
        "group": "LLM",
        "optional": True,
        "options": ["economy", "balanced", "custom"],
        "default": "custom",
    },
    {
        "key": "OPENROUTER_API_KEY",
        "label": "OpenRouter API key",
        "type": "password",
        "group": "LLM",
        "optional": True,
        "secret": True,
        "help": "Used only when OpenRouter is explicitly selected.",
    },
    {
        "key": "OPENROUTER_MODEL",
        "label": "OpenRouter custom model",
        "type": "text",
        "group": "LLM",
        "optional": True,
        "help": "Only models with a verified price ceiling can run. Memory quality on OpenRouter is unmeasured.",
    },
    {
        "key": "PREPARATION_BATCH_SIZE",
        "label": "Preparation items per run",
        "type": "number",
        "group": "LLM",
        "optional": True,
        "default": "25",
        "help": "1–100 source-stage attempts per paid preparation run, shared across memory and tasks. The daily USD allowance still applies.",
    },
    # ─── LLM ─────────────────────────────────────────────────
    #
    # Credentials do not override explicit provider selection.
    {
        "key": "ANTHROPIC_API_KEY",
        "label": "Anthropic API key (BYOK)",
        "type": "password",
        "group": "LLM",
        "optional": True,
        "secret": True,
        "help": (
            "Used when Anthropic is selected. Legacy profiles without explicit "
            "provider selection use this key if present, otherwise MrCall credits."
        ),
    },
    {
        "key": "SMS_BUSINESS_ID",
        "label": "SMS billing business",
        "type": "text",
        "group": "LLM",
        "optional": True,
        "help": (
            "Which business's credits to bill for SMS you send. Required if "
            "your account can see more than one business (e.g. an admin "
            "account, or you manage several assistants) — otherwise the "
            "server refuses to guess. Leave blank if you have a single "
            "business."
        ),
    },
    {
        "key": "LLM_DAILY_BUDGET_USD",
        "label": "Daily LLM budget (USD)",
        "type": "number",
        "group": "LLM",
        "optional": True,
        "default": "10",
        "help": (
            "Daily USD limit for all engine AI, including chat and memory. "
            "Each request reserves its maximum estimated cost before sending. "
            "Completed spending resets at 00:00 UTC; uncertain requests stay reserved. "
            "Default 10; 0 pauses AI. Other apps and hosts sharing your key are separate."
        ),
    },
    # Per-worker model overrides. Each pins ONE background job to a specific
    # model so extraction-shaped jobs can drop to a cheaper tier
    # while judgment-shaped jobs stay strong. Blank = engine default (current
    # behaviour). Applied on the worker's next call — no daemon restart.
    {
        "key": "MODEL_TASK_DETECTION",
        "label": "Model — task detection",
        "type": "model",
        "group": "LLM",
        "optional": True,
        "help": (
            "Which model reads new mail and decides what becomes a task. "
            "Judgment-shaped work on customer mail — the suggestion keeps it "
            "strong. Engine default leaves it unset. Applies on the next "
            "call — no restart."
        ),
    },
    {
        "key": "MODEL_REANALYZE",
        "label": "Model — task re-analysis (F4)",
        "type": "model",
        "group": "LLM",
        "optional": True,
        "help": (
            "Which model re-judges open tasks when their thread gets new "
            "activity. Applies on the next call — no restart."
        ),
    },
    {
        "key": "MODEL_DEDUP",
        "label": "Model — dedup sweeps (F8/F9)",
        "type": "model",
        "group": "LLM",
        "optional": True,
        "help": (
            "Which model runs the cluster- and topic-dedup sweeps over the "
            "open-task list. Applies on the next call — no restart."
        ),
    },
    {
        "key": "MODEL_MEMORY_EXTRACT",
        "label": "Model — memory extraction",
        "type": "model",
        "group": "LLM",
        "optional": True,
        "help": (
            "Which model extracts facts into memory. Rigid structured "
            "output — a smaller model usually suffices. Applies on the next "
            "call — no restart."
        ),
    },
    {
        "key": "MODEL_MEMORY_MERGE",
        "label": "Model — memory merge gate",
        "type": "model",
        "group": "LLM",
        "optional": True,
        "help": (
            "Which model guards the memory merge gate. Keep this strong — "
            "the 2026-06 broken-open incident showed this is not where to "
            "economise. Applies on the next call — no restart."
        ),
    },
    # ─── Email (IMAP) ────────────────────────────────────────
    {
        "key": "EMAIL_ADDRESS",
        "label": "Email address",
        "type": "text",
        "group": "Email",
        "optional": True,
    },
    {
        "key": "EMAIL_PASSWORD",
        "label": "App password",
        "type": "password",
        "group": "Email",
        "optional": True,
        "secret": True,
        "help": "Email provider app password (not your account password).",
    },
    {
        "key": "IMAP_HOST",
        "label": "IMAP host",
        "type": "text",
        "group": "Email",
        "optional": True,
    },
    {
        "key": "IMAP_PORT",
        "label": "IMAP port",
        "type": "number",
        "group": "Email",
        "optional": True,
    },
    {
        "key": "SMTP_HOST",
        "label": "SMTP host",
        "type": "text",
        "group": "Email",
        "optional": True,
    },
    {
        "key": "SMTP_PORT",
        "label": "SMTP port",
        "type": "number",
        "group": "Email",
        "optional": True,
    },
    {
        "key": "EMAIL_ALIASES",
        "label": "Email aliases",
        "type": "text",
        "group": "Email",
        "optional": True,
        "help": (
            "Other email addresses you also write from, comma-separated "
            "(e.g. 'carol@example.com, info@example.com'). "
            "Replies from any of these count as YOUR reply for task "
            "tracking — without them, threads where you wrote from a "
            "secondary address look like the contact had the last word "
            "and the task stays open."
        ),
    },
    {"key": "COLLEAGUE_ADDRESSES", "label": "Colleague addresses", "type": "text", "group": "Email",
     "optional": True, "help": "Exact comma-separated addresses of colleagues who answer customers."},
    # ─── Sync ────────────────────────────────────────────────
    #
    # While the desktop app is open, the renderer schedules an
    # automatic Update at this interval (the same RPC that the manual
    # "Update" button calls — IMAP sync + WhatsApp + memory + task
    # detection). Toggle off if the auto-loop gets in the way; the
    # manual button stays available either way.
    #
    # No effect when the app is closed: real cron / launchd scheduling
    # is a separate, future workstream (see docs/active-context.md).
    {
        "key": "AUTO_UPDATE_ENABLED",
        "label": "Automatically synchronize and analyze",
        "type": "select",
        "group": "Sync",
        "optional": True,
        "options": ["Yes", "No"],
        "default": "No",
        "help": (
            "Off by default. Enabling allows paid bounded preparation every "
            "AUTO_UPDATE_INTERVAL_MINUTES while it is open. The "
            "manual Update button is always available."
        ),
    },
    {
        "key": "AUTO_UPDATE_INTERVAL_MINUTES",
        "label": "Auto-Update interval (minutes)",
        "type": "number",
        "group": "Sync",
        "optional": True,
        "default": "30",
        "help": "Minutes between automatic Updates. Allowed range 5–360.",
    },
    {
        "key": "TASK_BACKLOG_MAX_AGE_DAYS",
        "label": "Task backlog max age (days)",
        "type": "number",
        "group": "Sync",
        "optional": True,
        "default": "14",
        "help": (
            "Backlog hygiene runs every Update without any AI, even when "
            "the LLM is unavailable. Any email still un-analyzed for task "
            "detection after this many days is marked processed so it stops "
            "being retried every tick — this bounds retry of analyses that "
            "keep failing (e.g. the LLM was down). Default 14."
        ),
    },
    {
        "key": "FORCE_FULL_SWEEPS",
        "label": "Force full AI sweeps every Update",
        "type": "select",
        "group": "Sync",
        "optional": True,
        "options": ["No", "Yes"],
        "default": "No",
        "help": (
            "Emergency bypass for the event-gating that skips AI sweeps "
            "when nothing changed since the last Update. Yes = every "
            "Update behaves like the daily full pass (re-analyze every "
            "open task, always run the dedup sweeps) — the old, "
            "always-on cost profile. Leave No unless gating misbehaves."
        ),
    },
    # ─── Google ─────────────────────────────────────────────
    # Calendar is connected via the "Connect Google Calendar" button in
    # the Settings → Integrations section (PKCE OAuth on :19275, using the
    # Desktop OAuth client injected as GOOGLE_CALENDAR_CLIENT_ID_DEFAULT
    # by the Electron main process). No editable field is exposed — the
    # button is the whole flow. A power-user who needs a different OAuth
    # client can still set GOOGLE_CALENDAR_CLIENT_ID / _SECRET by hand in
    # the profile `.env` (config.py reads them via Pydantic); they're just
    # not surfaced in the Settings UI because the override confused users.
    # ─── Personal data ──────────────────────────────────────
    {
        "key": "USER_FULL_NAME",
        "label": "Full name",
        "type": "text",
        "group": "Personal data",
        "optional": True,
    },
    {
        "key": "USER_PHONE",
        "label": "Phone number",
        "type": "text",
        "group": "Personal data",
        "optional": True,
    },
    {
        "key": "USER_CODICE_FISCALE",
        "label": "Codice fiscale",
        "type": "text",
        "group": "Personal data",
        "optional": True,
    },
    {
        "key": "USER_DATE_OF_BIRTH",
        "label": "Date of birth",
        "type": "text",
        "group": "Personal data",
        "optional": True,
    },
    {
        "key": "USER_ADDRESS",
        "label": "Address",
        "type": "text",
        "group": "Personal data",
        "optional": True,
    },
    {
        "key": "USER_IBAN",
        "label": "IBAN",
        "type": "text",
        "group": "Personal data",
        "optional": True,
    },
    {
        "key": "USER_COMPANY",
        "label": "Company name",
        "type": "text",
        "group": "Personal data",
        "optional": True,
    },
    {
        "key": "USER_VAT_NUMBER",
        "label": "VAT / P.IVA",
        "type": "text",
        "group": "Personal data",
        "optional": True,
    },
    {
        "key": "USER_LANGUAGE",
        "label": "Preferred language",
        "type": "text",
        "group": "Personal data",
        "optional": True,
        "help": (
            "Two-letter code the assistant uses when talking to you: "
            "it / en / es / fr / de. Leave empty to match the language "
            "of the latest incoming message."
        ),
    },
    # ─── Memory ─────────────────────────────────────────────
    #
    # The company memory key: a random 128-bit capability. Every profile
    # holding the same key shares one company memory. Minted by the engine
    # on first boot when unset (storage migration 0001_company_key); pasted
    # at account creation to join an existing memory. Secret at rest — the
    # Settings tab reads it back through `settings.get_secret` and shows it
    # in a card of its own, never as a masked password field.
    {
        "key": "MEMORY_KEY",
        "label": "Company memory key",
        "type": "password",
        "group": "Memory",
        "optional": True,
        "secret": True,
        "help": (
            "Accounts that share this key share one company memory. Copy it "
            "from here to a colleague; paste theirs at account creation to "
            "join their memory."
        ),
    },
    # ─── Documents & notes ──────────────────────────────────
    {
        "key": "DOCUMENT_PATHS",
        "label": "Document folders",
        "type": "text",
        "group": "Documents & notes",
        "optional": True,
        "help": "Comma-separated absolute paths.",
        "picker": "directories",
    },
    {
        "key": "DOWNLOADS_DIR",
        "label": "Downloads folder",
        "type": "text",
        "group": "Documents & notes",
        "optional": True,
        "help": "Where download_attachment saves files. Defaults to ~/Downloads.",
        "picker": "directory",
    },
    {
        "key": "USER_SECRET_INSTRUCTIONS",
        "label": "Secret instructions",
        "type": "textarea",
        "group": "Documents & notes",
        "optional": True,
        # NOT marked secret: "secret" here means "never leak to contacts /
        # emails / drafts", not "hide from the account owner editing their
        # own Settings". Masking this field in the UI led the user to
        # believe it wasn't being saved.
        "help": "Instructions Zylch follows but never reveals to contacts.",
    },
]


# Set of keys whose value is a secret (used by settings_get to mask).
SECRET_KEYS = {f["key"] for f in SETTINGS_SCHEMA if f.get("secret") and not excluded_finance_setting(f["key"])}

# Set of all known keys (used by settings_update to validate).
KNOWN_KEYS = {f["key"] for f in SETTINGS_SCHEMA if not excluded_finance_setting(f["key"])}


def get_schema() -> List[Dict[str, Any]]:
    """Return the schema as a plain list of dicts (JSON-serialisable).

    The model fields are filled at the call from the table in force: every
    ``type: "model"`` field offers `roles.model_choices()` (the rankings, no
    excluded family) and greys its role's suggestion when the table has one;
    the preset help states the ceilings and the OpenRouter field's placeholder
    is the economy CHAT pick when the table has one. An excluded finance
    setting (`credential_policy.excluded_finance_setting`) is not listed."""
    choices: List[ModelChoice] = roles.model_choices()
    fields = []
    for template in SETTINGS_SCHEMA:
        if excluded_finance_setting(template["key"]):
            continue
        field = dict(template)
        if field["type"] == "model":
            field["model_choices"] = choices
            suggestion = roles.suggested(field["key"])
            if suggestion:
                field["suggested"] = suggestion
        elif field["key"] == "LLM_MODEL_PRESET":
            field["help"] = roles.preset_help()
        elif field["key"] == "OPENROUTER_MODEL":
            default = roles.default_model("openrouter")
            if default:
                field["default"] = default
        fields.append(field)
    return fields
