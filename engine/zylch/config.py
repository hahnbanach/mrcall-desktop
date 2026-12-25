"""Configuration management for Zylch AI."""

import os

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Zylch AI configuration loaded from .env file."""

    model_config = SettingsConfigDict(
        env_file=(
            ".env",
            os.environ.get(
                "ZYLCH_PROFILE_DIR",
                os.environ.get("ZYLCH_HOME") or os.path.expanduser("~/.zylch"),
            )
            + "/.env",
        ),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Logging
    log_level: str = Field(
        default="DEBUG",
        description="Log level: DEBUG, INFO, WARNING, ERROR",
    )

    # Encryption (for sensitive data at rest)
    encryption_key: str = Field(
        default="",
        description=(
            "Fernet encryption key for API keys."
            " Generate: python -c"
            " 'from cryptography.fernet import Fernet;"
            " print(Fernet.generate_key().decode())'"
        ),
    )

    # Owner / assistant identity (local single-user)
    owner_id: str = Field(
        default="owner_default",
        description="Owner ID for data isolation",
    )
    zylch_assistant_id: str = Field(
        default="default_assistant",
        description="Zylch assistant ID",
    )

    # User identity
    user_email: str = Field(
        default="",
        description="User email address",
    )
    user_display_name: str = Field(
        default="",
        description="User display name",
    )

    # My email addresses (for contact identification)
    my_emails: str = Field(
        default="",
        description=(
            "Comma-separated list of my email addresses (supports wildcards like *@domain.com)"
        ),
    )

    # Performance
    enable_prompt_caching: bool = Field(
        default=True,
        description="Enable prompt caching",
    )

    # Explicit profile billing selection; unset preserves legacy key routing.
    llm_provider: str = Field(
        default="",
        description="Explicit anthropic, mrcall or openrouter; blank preserves legacy billing",
    )
    llm_model_preset: str = Field(
        default="custom", description="Economy, balanced or custom role policy"
    )
    openrouter_api_key: str = Field(
        default="", description="OpenRouter API key for the selected provider"
    )
    openrouter_model: str | None = Field(default=None, description="Explicit OpenRouter model")
    preparation_batch_size: int = Field(
        default=25,
        ge=1,
        le=100,
        description="Shared source-stage attempt limit per paid preparation run",
    )

    anthropic_api_key: str = Field(
        default="",
        description="Anthropic API key (BYOK). Leave empty to use MrCall credits.",
    )

    # MrCall credits transport configuration.
    mrcall_proxy_url: str = Field(
        default="https://zylch.mrcall.ai",
        env="MRCALL_PROXY_URL",
        description=(
            "MrCall proxy base URL for credits-mode LLM calls"
            " (POST /api/desktop/llm/proxy + GET /api/desktop/llm/balance)"
        ),
    )
    sms_business_id: str = Field(
        default="",
        env="SMS_BUSINESS_ID",
        description=(
            "Which business's CALLCREDIT pool to bill for SMS sent from this "
            "profile. Sent to POST /api/desktop/sms/send and validated "
            "server-side against the caller's visible businesses. REQUIRED when "
            "the account can see more than one business (an admin token like "
            "support@, or an owner with several assistants) — without it the "
            "server refuses to guess (400) rather than bill an arbitrary one. "
            "An owner with a single business can leave it blank."
        ),
    )
    mrcall_credits_model: str | None = Field(
        default=None,
        env="MRCALL_CREDITS_MODEL",
        description="Model used by the MrCall-credits proxy transport; blank resolves per role",
    )

    # Firebase identity — the project whose ID tokens the cross-machine
    # WebSocket backend (`zylch serve --ws`) verifies on connect. Same
    # `talkmeapp-e696c` project the desktop renderer and dashboard use.
    # ID tokens carry this as their `aud`; the issuer is
    # https://securetoken.google.com/<project_id>.
    firebase_project_id: str = Field(
        default="talkmeapp-e696c",
        env="FIREBASE_PROJECT_ID",
        description="Firebase project ID for verifying ID tokens on the WS backend",
    )
    # Firebase Web API key — PUBLIC (it identifies the project and is shipped
    # in the desktop renderer's firebase config). Used only to exchange a
    # stored refresh token for a fresh ID token via the Secure Token API, so
    # a headless serve daemon survives past the ~1h ID-token lifetime.
    # Keep this default aligned with app/src/renderer/src/firebase/config.ts.
    # Server requests have no browser referrer; use the Desktop-compatible key.
    firebase_web_api_key: str = Field(
        default="AIzaSyA_LnUBg1dfafu9RMMRNvAm4_ZTfjoHEEI",
        env="FIREBASE_WEB_API_KEY",
        description="Firebase Web API key for the securetoken refresh exchange",
    )

    # LLM models
    default_model: str | None = Field(
        default=None,
        description="Default model for all AI operations; blank resolves per role",
    )
    anthropic_model: str | None = Field(
        default=None,
        description="Anthropic model used for the BYOK transport; blank resolves per role",
    )

    # IMAP/SMTP Email
    email_address: str = Field(
        default="",
        description="Email address for IMAP/SMTP access",
    )
    email_password: str = Field(
        default="",
        description=("App password for IMAP/SMTP (NOT account password)"),
    )
    imap_host: str = Field(
        default="",
        description=("IMAP server hostname (auto-detected from email domain)"),
    )
    imap_port: int = Field(
        default=993,
        description="IMAP server port (default 993)",
    )
    smtp_host: str = Field(
        default="",
        description=("SMTP server hostname (auto-detected from email domain)"),
    )
    smtp_port: int = Field(
        default=587,
        description="SMTP server port (default 587)",
    )
    email_aliases: str = Field(
        default="",
        description=(
            "Additional email addresses the user owns, comma-separated "
            "(e.g. 'carol@example.com,info@example.com'). "
            "Replies from any of these are treated as the user's own — "
            "without this, threads where the user writes from a "
            "non-primary identity look as if the contact had the last "
            "word and `tasks.reanalyze` keeps the task open."
        ),
    )

    colleague_addresses: str = Field(default="", description="Colleague addresses, comma-separated")

    # Email archive
    email_archive_batch_size: int = Field(
        default=10,
        description=("Emails to fetch per batch during archive sync"),
    )

    # WhatsApp (optional channel — neonize/whatsmeow)
    whatsapp_db_path: str = Field(
        default="~/.zylch/whatsapp.db",  # legacy; see whatsapp/client.py
        description=("Path to neonize session database (WhatsApp Web multi-device)"),
    )
    whatsapp_enabled: bool = Field(
        default=False,
        description="Whether WhatsApp channel is connected",
    )

    # MrCall / StarChat (optional channel)
    mrcall_base_url: str = Field(
        default="https://api.mrcall.ai",
        env="MRCALL_BASE_URL",
        description="MrCall API base URL",
    )
    mrcall_realm: str = Field(
        default="mrcall0",
        env="MRCALL_REALM",
        description="MrCall realm",
    )
    # NOTE: the legacy MrCall OAuth2 fields (mrcall_dashboard_url for the
    # consent page, mrcall_client_id, mrcall_client_secret) were removed
    # in 2026-05 along with the delegated/PKCE flow. StarChat is now
    # reached with the Firebase JWT (see zylch.tools.mrcall.starchat_firebase).
    starchat_verify_ssl: bool = Field(
        default=True,
        env="STARCHAT_VERIFY_SSL",
        description="Verify SSL for StarChat API calls",
    )

    # Google Calendar OAuth (optional channel — desktop only)
    # Populate via Google Cloud Console: create an OAuth 2.0 client ID
    # of type "Desktop app" (or "Web application" with the loopback
    # http://127.0.0.1:19275/oauth2/google/callback redirect URI).
    # client_secret: empirically REQUIRED for "Desktop app" type clients
    # even on PKCE — Google's token endpoint returns 400 without it.
    # "Web application" type with the loopback redirect URI does not
    # require a secret. Leave the secret empty for the Web case.
    google_calendar_client_id: str = Field(
        default="",
        env="GOOGLE_CALENDAR_CLIENT_ID",
        description="Google OAuth 2.0 client ID for the Calendar integration",
    )
    google_calendar_client_secret: str = Field(
        default="",
        env="GOOGLE_CALENDAR_CLIENT_SECRET",
        description=(
            "Google OAuth 2.0 client secret for the Calendar integration."
            " Required for 'Desktop app' type clients; leave empty for"
            " 'Web application' type with loopback redirect."
        ),
    )
    # Build-time fallbacks. The Electron main process injects the same
    # Desktop OAuth client used by "Continue with Google" so packaged
    # installs can connect Calendar without manual configuration. The
    # explicit GOOGLE_CALENDAR_CLIENT_ID/SECRET above win when set.
    google_calendar_client_id_default: str = Field(
        default="",
        env="GOOGLE_CALENDAR_CLIENT_ID_DEFAULT",
        description=(
            "Build-time default Google Calendar Client ID, populated by"
            " the Electron main process from the signin OAuth client."
        ),
    )
    google_calendar_client_secret_default: str = Field(
        default="",
        env="GOOGLE_CALENDAR_CLIENT_SECRET_DEFAULT",
        description=(
            "Build-time default Google Calendar Client Secret, populated"
            " by the Electron main process from the signin OAuth client."
        ),
    )

    # Telegram bot (optional interface)
    telegram_bot_token: str = Field(
        default="",
        description="Telegram Bot API token from @BotFather",
    )
    telegram_allowed_user_id: str = Field(
        default="",
        description="Telegram user ID allowed to interact (security). Get via @userinfobot",
    )


# Global settings instance
settings = Settings()
