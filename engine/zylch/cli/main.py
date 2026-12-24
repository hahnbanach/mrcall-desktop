"""Zylch CLI — local sales intelligence assistant.

Entry point for the `zylch` command. Uses click for subcommand
dispatch, defaults to interactive chat when invoked bare.
"""

import atexit
import logging
import os
from pathlib import Path
import sys

import click

logger = logging.getLogger(__name__)


_update_data = None  # (version, notes), False (no update), or None (pending)


def _check_update():
    """Check GitHub for newer release (non-blocking)."""
    import threading

    def _check():
        global _update_data
        try:
            import httpx

            from zylch import __version__

            resp = httpx.get(
                "https://api.github.com/repos/example-owner/zylch" "/releases/latest",
                timeout=3,
            )
            if resp.status_code != 200:
                _update_data = False
                return
            data = resp.json()
            latest = data.get("tag_name", "").lstrip("v")
            if not latest or latest == __version__:
                _update_data = False
                return

            # Proper semver compare
            def _ver(v):
                return tuple(int(x) for x in v.split("."))

            if _ver(latest) > _ver(__version__):
                body = (data.get("body") or "").strip()
                _update_data = (latest, body)
            else:
                _update_data = False
        except Exception:
            _update_data = False

    threading.Thread(
        target=_check,
        daemon=True,
        name="update-check",
    ).start()


def _show_update():
    """Show update info and offer to upgrade."""
    import subprocess
    import sys
    import time

    from zylch import __version__

    # Wait for background thread (up to 3s)
    for _ in range(6):
        if _update_data is not None:
            break
        time.sleep(0.5)
    if not _update_data or _update_data is False:
        return

    latest, notes = _update_data

    click.echo(
        f"\n  New version available:" f" v{__version__} → v{latest}",
    )
    if notes:
        # Show release notes (non-tech summary)
        for line in notes.splitlines()[:5]:
            if line.strip():
                click.echo(f"    {line.strip()}")
    click.echo()

    if click.confirm("  Upgrade now?", default=True):
        # Detect install method and upgrade
        is_binary = getattr(sys, "frozen", False)
        if is_binary:
            click.echo("  Downloading update...")
            try:
                subprocess.run(
                    [
                        "bash",
                        "-c",
                        "curl -sfL https://raw.githubusercontent.com"
                        "/example-owner/zylch/main/scripts/install.sh | bash",
                    ],
                    check=True,
                )
                click.echo(
                    "  Updated! Restart zylch to use" f" v{latest}.",
                )
                raise SystemExit(0)
            except subprocess.CalledProcessError:
                click.echo(
                    "  Update failed. Run manually:\n"
                    "  curl -sL https://raw.githubusercontent"
                    ".com/example-owner/zylch/main/scripts"
                    "/install.sh | bash",
                )
        else:
            click.echo("  Upgrading via pip...")
            try:
                subprocess.run(
                    [sys.executable, "-m", "pip", "install", "--upgrade", "zylch"],
                    check=True,
                )
                click.echo(
                    f"  Updated to v{latest}!" f" Restart zylch.",
                )
                raise SystemExit(0)
            except subprocess.CalledProcessError:
                click.echo(
                    "  Update failed. Run manually:\n" "  pip install --upgrade zylch",
                )
    click.echo()


def _configure_logging():
    """Set up logging: console (WARNING only), file (DEBUG).

    Console shows only warnings/errors — no noise.
    File gets everything (DEBUG) for troubleshooting.
    Override console with LOG_LEVEL env var if needed.
    """
    # Console (stderr) defaults to DEBUG — Mario's standing policy is
    # that mrcall-desktop must boot loud. The Electron sidecar pipe
    # surfaces every line to the dev console so the proxy /
    # task_executor breadcrumbs (`[mrcall-proxy]`, `[executor]`) are
    # immediately visible when something goes sideways with Solve.
    # Set LOG_LEVEL=WARNING on the env if you really want it quiet for
    # a packaged build.
    console_level = os.environ.get(
        "LOG_LEVEL",
        "DEBUG",
    ).upper()
    # Root logger at DEBUG so file handler catches all
    logging.basicConfig(
        level=logging.DEBUG,
        format="%(asctime)s %(name)s %(levelname)s %(message)s",
        datefmt="%H:%M:%S",
        handlers=[],  # No default handler
    )
    # Console handler: WARNING+ (quiet)
    console_handler = logging.StreamHandler()
    console_handler.setLevel(
        getattr(logging, console_level, logging.WARNING),
    )
    console_handler.setFormatter(
        logging.Formatter(
            "%(asctime)s %(name)s %(levelname)s %(message)s",
            datefmt="%H:%M:%S",
        )
    )
    logging.getLogger().addHandler(console_handler)

    # Suppress noisy third-party loggers on console
    for noisy in (
        "httpx",
        "httpcore",
        "huggingface_hub",
        "fastembed",
        "onnxruntime",
        "urllib3",
        # The Anthropic/OpenAI SDKs DEBUG-log the FULL request body (system
        # prompt ~10 KB + messages + tools) on every call. Left at DEBUG, a
        # serve daemon looping on a failing LLM wrote a 1.6 GB zylch.log.
        "anthropic",
        "openai",
        # Protocol DEBUG records include raw RPC text frames. Root DEBUG is
        # useful for engine breadcrumbs, but these frames can carry secrets
        # and selected company facts into the journal and profile log.
        "websockets",
    ):
        logging.getLogger(noisy).setLevel(logging.ERROR)


def _setup_log_file():
    """Add file handler after profile is activated."""
    profile_dir = os.environ.get("ZYLCH_PROFILE_DIR")
    if not profile_dir:
        return

    from zylch.observability_retention import ProfileLogHandler

    log_path = os.path.join(profile_dir, "zylch.log")
    handler = ProfileLogHandler(Path(profile_dir))
    handler.setLevel(logging.DEBUG)
    handler.setFormatter(
        logging.Formatter(
            "%(asctime)s %(name)s %(levelname)s %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
    )
    logging.getLogger().addHandler(handler)
    logger.debug(f"[CLI] Log file: {log_path}")


def _setup_profile(profile_name: str | None = None, lock: bool = True):
    """Select and activate a profile for subcommands.

    Args:
        profile_name: Explicit profile name. If None, interactive selection.
        lock: If True, acquire exclusive lock (for write ops).
              If False, just activate without locking (read-only).
    """
    from zylch.cli.profiles import (
        activate_profile,
        acquire_lock,
        migrate_legacy_profile,
        release_lock,
        select_profile,
    )

    migrate_legacy_profile()
    profile = select_profile(profile_name)

    if lock:
        if not acquire_lock(profile):
            click.echo(f"Profile '{profile}' is already in use" f" by another session.")
            raise SystemExit(1)
        atexit.register(release_lock)

    activate_profile(profile)
    _setup_log_file()
    _show_update()
    return profile


@click.group(invoke_without_command=True)
@click.version_option(
    version=__import__("zylch").__version__,
    prog_name="zylch",
)
@click.option(
    "-p",
    "--profile",
    default=None,
    help="Profile name (email). Auto-selects if only one exists.",
)
@click.pass_context
def cli(ctx, profile):
    """Zylch — Sales Intelligence."""
    _configure_logging()
    _check_update()
    ctx.ensure_object(dict)
    ctx.obj["profile"] = profile
    if ctx.invoked_subcommand is None:
        logger.info("[CLI] No subcommand, entering chat")
        from zylch.cli.chat import interactive_chat

        _setup_profile(profile)
        interactive_chat()


@cli.command()
def init():
    """Manage profiles: create, edit, delete."""
    logger.info("[CLI] Running init wizard")
    from zylch.cli.setup import run_init

    run_init()


@cli.command(name="profiles")
def list_profiles_cmd():
    """List available profiles."""
    from zylch.cli.profiles import list_profiles, migrate_legacy_profile

    migrate_legacy_profile()
    profiles = list_profiles()
    if not profiles:
        click.echo("No profiles. Run 'zylch init' to create one.")
        return
    for name in profiles:
        click.echo(f"  {name}")


@cli.command()
@click.pass_context
def update(ctx):
    """Sync + analyze + detect tasks. Cron-friendly."""
    _configure_logging()
    profile_name = ctx.obj.get("profile") if ctx.obj else None
    profile = _setup_profile(profile_name)
    logger.info(f"[CLI] Running update, profile={profile}")
    from zylch.cli.commands import run_update

    run_update()


@cli.command()
@click.pass_context
def sync(ctx):
    """Sync emails and WhatsApp (fetch only, no AI)."""
    _configure_logging()
    profile_name = ctx.obj.get("profile") if ctx.obj else None
    profile = _setup_profile(profile_name)
    logger.info(f"[CLI] Running sync, profile={profile}")
    from zylch.cli.commands import run_sync

    run_sync()


@cli.command()
@click.pass_context
def tasks(ctx):
    """Show actionable tasks."""
    _configure_logging()
    profile_name = ctx.obj.get("profile") if ctx.obj else None
    profile = _setup_profile(profile_name)
    logger.info(f"[CLI] Running tasks, profile={profile}")
    from zylch.cli.commands import run_tasks

    run_tasks()


@cli.command()
@click.pass_context
def status(ctx):
    """Show sync status and stats."""
    _configure_logging()
    profile_name = ctx.obj.get("profile") if ctx.obj else None
    profile = _setup_profile(profile_name, lock=False)
    logger.info(f"[CLI] Running status, profile={profile}")
    from zylch.cli.commands import run_status

    run_status()


from zylch.cli.memory_commands import MEMORY_COMMANDS  # noqa: E402
from zylch.cli.tenant_commands import TENANT_COMMANDS  # noqa: E402

for _command in MEMORY_COMMANDS + TENANT_COMMANDS:
    cli.add_command(_command)


def _pin_hosted_encryption_key(unit_key: str | None) -> None:
    """A hosted daemon's key comes from the unit's EnvironmentFile only.

    `activate_profile` and `load_env` load the profile .env with
    override=True, so an ENCRYPTION_KEY line there would silently beat the
    per-profile key file (plan M2.6): restore the unit's value and say so.
    """
    loaded = os.environ.get("ENCRYPTION_KEY")
    if unit_key and loaded != unit_key:
        logger.warning("[CLI] serve: profile .env carries ENCRYPTION_KEY; ignored on a hosted engine")
        os.environ["ENCRYPTION_KEY"] = unit_key
    elif not unit_key and loaded:
        logger.warning("[CLI] serve: ENCRYPTION_KEY came from the profile .env, not the unit")
        del os.environ["ENCRYPTION_KEY"]


@cli.command()
@click.pass_context
def rpc(ctx):
    """JSON-RPC 2.0 sidecar over stdin/stdout (for Electron desktop app).

    Reads line-delimited JSON-RPC requests from stdin and writes
    responses/notifications to stdout. Logs go to the profile log file
    and stderr only — stdout is the RPC wire.
    """
    import asyncio
    import logging as _logging
    import sys

    # Configure logging BEFORE profile setup, with stderr as console
    # so we never pollute stdout (which is the RPC wire).
    _configure_logging()
    root = _logging.getLogger()
    for h in list(root.handlers):
        if isinstance(h, _logging.StreamHandler) and getattr(h, "stream", None) is sys.stdout:
            root.removeHandler(h)
    has_stderr = any(
        isinstance(h, _logging.StreamHandler) and getattr(h, "stream", None) is sys.stderr
        for h in root.handlers
    )
    if not has_stderr:
        stderr_h = _logging.StreamHandler(sys.stderr)
        stderr_h.setLevel(_logging.WARNING)
        stderr_h.setFormatter(
            _logging.Formatter(
                "%(asctime)s %(name)s %(levelname)s %(message)s",
                datefmt="%H:%M:%S",
            )
        )
        root.addHandler(stderr_h)

    # Activate profile manually (not _setup_profile — it calls
    # _show_update which writes to stdout and would corrupt the wire).
    from zylch.cli.profiles import (
        activate_profile,
        acquire_lock,
        migrate_legacy_profile,
        release_lock,
        select_profile,
    )
    from zylch.cli.utils import load_env

    profile_name = ctx.obj.get("profile") if ctx.obj else None
    migrate_legacy_profile()
    profile = select_profile(profile_name)
    if not acquire_lock(profile):
        sys.stderr.write(f"Profile '{profile}' is already in use by another session.\n")
        raise SystemExit(1)
    atexit.register(release_lock)
    activate_profile(profile)
    _setup_log_file()
    load_env()
    logger.info(f"[CLI] rpc server starting, profile={profile}")

    from zylch.rpc.server import serve

    asyncio.run(serve())


@cli.command()
@click.option(
    "--ws",
    "ws_addr",
    default="127.0.0.1:5174",
    help="WebSocket bind address HOST:PORT (default 127.0.0.1:5174)",
)
@click.option(
    "--unix",
    "unix_path",
    default=None,
    help="Unix-socket path to listen on instead of --ws (for a Caddy reverse-proxy).",
)
@click.option(
    "--voice-config",
    type=click.Path(path_type=Path, exists=True, dir_okay=False),
    default=None,
    help="Protected production voice configuration for this one daemon.",
)
@click.option("--mcp", default=None, help="Optional MCP HTTP bind address HOST:PORT.")
@click.option("--mcp-unix", default=None, help="Optional separate MCP HTTP Unix socket.")
@click.option("--mcp-host", multiple=True, help="Exact permitted MCP HTTP Host; repeatable.")
@click.option("--mcp-origin", multiple=True, help="Exact permitted MCP Origin; repeatable.")
@click.option(
    "--mcp-trust-file",
    type=click.Path(path_type=Path),
    default=None,
    help="Protected operator registration file for native legal sessions.",
)
@click.pass_context
@click.option(
    "--operator-config",
    type=click.Path(path_type=Path, exists=True, dir_okay=False),
    default=None,
    help="Protected opt-in Linux operator MCP configuration for this profile.",
)
def serve(ctx, ws_addr, unix_path, voice_config, operator_config, mcp, mcp_unix, mcp_host, mcp_origin, mcp_trust_file):
    """WebSocket JSON-RPC backend for cross-machine clients.

    Same RPC surface as `rpc` (stdio) but over a WebSocket, so an
    Electron / mobile client on another machine can drive this engine.
    Every connection must present a Firebase ID token whose uid owns this
    profile (OWNER_ID in the profile .env):

        zylch -p <uid> serve --ws 127.0.0.1:5174
    """
    import asyncio
    import sys

    from zylch.cli.mcp import run_with_listener, validate_listener

    mcp_options = validate_listener(mcp, mcp_unix, mcp_host, mcp_origin, mcp_trust_file)

    _configure_logging()

    # Activate profile manually (not _setup_profile — it calls
    # _show_update which writes to stdout). Mirrors the `rpc` subcommand.
    from zylch.cli.profiles import (
        activate_profile,
        acquire_lock,
        migrate_legacy_profile,
        release_lock,
        select_profile,
    )
    from zylch.cli.utils import load_env

    from zylch import runtime

    # Hosted-engine policy (path confinement, no run_python) keys on this
    # flag; set before the profile .env is loaded so nothing in it can
    # influence it. See docs/briefs/2026-09-29-toward-sandbox.md.
    runtime.mark_serving()

    profile_name = ctx.obj.get("profile") if ctx.obj else None
    migrate_legacy_profile()
    profile = select_profile(profile_name)
    if not acquire_lock(profile):
        sys.stderr.write(f"Profile '{profile}' is already in use by another session.\n")
        raise SystemExit(1)
    atexit.register(release_lock)
    unit_key = os.environ.get("ENCRYPTION_KEY")
    activate_profile(profile)
    _setup_log_file()
    load_env()
    _pin_hosted_encryption_key(unit_key)

    owner_uid = os.environ.get("OWNER_ID", "")
    if not owner_uid:
        sys.stderr.write(
            "This profile has no OWNER_ID (Firebase uid). Cross-machine "
            "serving requires a Firebase-keyed profile — sign in via the "
            "desktop app first.\n"
        )
        raise SystemExit(1)

    # Hosted start-time self-check (plan M2.6): a key must be present and
    # every stored credential must decrypt under it, or the unit fails
    # now rather than surfacing later as "no refresh token".
    from zylch.utils.encryption import DecryptionError, EncryptionUnavailable, assert_encryption_ready
    from zylch.qonto.errors import QontoError
    from zylch.qonto.secrets import assert_hosted_credentials_ready

    try:
        from zylch.storage.storage import Storage

        samples = [row.get("credentials") for row in Storage.get_instance().list_oauth_token_rows()]
        checked = assert_encryption_ready(samples)
        qonto_checked = assert_hosted_credentials_ready()
        logger.info(
            f"[CLI] serve: encryption self-check passed ({checked} OAuth credential(s), "
            f"{qonto_checked} Qonto credential(s))"
        )
    except (EncryptionUnavailable, DecryptionError, QontoError) as e:
        sys.stderr.write(f"encryption self-check failed: {e}\n")
        raise SystemExit(3) from None

    from zylch.rpc.server_ws import serve_ws

    voice_context = None
    if voice_config is not None:
        if not unix_path:
            raise click.UsageError("Production voice requires the existing Unix socket")
        from zylch.cli.profiles import get_profile_dir
        from zylch.config import settings
        from zylch.services.voice.listener import voice_listener
        from zylch.services.voice.production_config import load_production_config

        config = load_production_config(voice_config, Path(get_profile_dir(profile)))
        if config.owner_uid != owner_uid:
            raise click.UsageError("Production voice owner does not match this profile")
        os.environ["VOICE_PRODUCTION_OWNER_UID"] = config.owner_uid
        os.environ["VOICE_PRODUCTION_BUSINESS_ID"] = config.business_id
        os.environ["VOICE_PRODUCTION_NUMBER"] = config.test_number
        settings.firebase_web_api_key = config.firebase_web_api_key.get_secret_value()
        voice_context = voice_listener(config, 8787)

    operator_context = None
    if operator_config is not None:
        if not unix_path:
            raise click.UsageError("Operator MCP requires the hosted Unix socket")
        try:
            from zylch.operator_mcp.runtime import profile_listener
            operator_context = profile_listener(operator_config)
        except Exception:
            raise click.ClickException("Operator MCP configuration or dependencies unavailable") from None

    if unix_path:
        logger.info(f"[CLI] serve --unix {unix_path} profile={profile} owner={owner_uid}")
        coro = serve_ws(unix_path=unix_path, voice_listener=voice_context, operator_listener=operator_context)
    else:
        host, sep, port_str = ws_addr.rpartition(":")
        if not sep or not host or not port_str.isdigit():
            sys.stderr.write(f"Invalid --ws address {ws_addr!r}; expected HOST:PORT.\n")
            raise SystemExit(2)
        port = int(port_str)
        logger.info(f"[CLI] serve --ws {host}:{port} profile={profile} owner={owner_uid}")
        coro = serve_ws(host, port)

    try:
        asyncio.run(run_with_listener(coro, mcp_options))
    except KeyboardInterrupt:
        logger.info("[CLI] serve interrupted, shutting down")


@cli.command(name="voice-smoke")
@click.option("--port", default=8787, show_default=True, type=click.IntRange(1, 65535))
@click.pass_context
def voice_smoke(ctx, port):
    """Run the bounded GPT-Live SIP test webhook (never production routing)."""
    from pathlib import Path
    from zylch.cli.profiles import acquire_lock, get_profile_dir, release_lock, select_profile
    from zylch.services.voice.smoke_config import SmokeConfigurationError, load_smoke_config

    profile = ctx.obj.get("profile") if ctx.obj else None
    if not profile:
        raise click.UsageError("pass -p <isolated-test-firebase-uid>; auto-selection is refused")
    try:
        profile = select_profile(profile)
        config = load_smoke_config(Path(get_profile_dir(profile)))
    except SmokeConfigurationError as exc:
        raise click.UsageError(str(exc)) from exc
    try:
        from zylch.services.voice.live_sip_smoke import run_smoke_server
    except ImportError:
        raise click.ClickException(
            "install the voice-smoke extra in an isolated environment"
        ) from None
    if not acquire_lock(profile):
        raise click.ClickException("selected test profile is already in use")
    try:
        run_smoke_server(config, port)
    except Exception:
        raise click.ClickException("voice smoke stopped; inspect its sanitized ledger") from None
    finally:
        release_lock()


@cli.command()
def telegram():
    """Start Telegram bot interface."""
    logger.info("[CLI] Starting Telegram bot")
    from zylch.cli.utils import load_env

    load_env()
    from zylch.telegram.bot import run_telegram_bot

    run_telegram_bot()


def main():
    """Entry point for pipx / setuptools console_scripts."""
    # The packaged binary is its own interpreter: this is how the engine
    # reads the WhatsApp session database from a second process.
    from zylch.whatsapp import session_db

    if sys.argv[1:2] == [session_db.CHILD_FLAG]:
        sys.exit(session_db.main(sys.argv[2:]))

    # Suppress multiprocessing resource_tracker warnings
    # (fastembed/onnxruntime spawn processes that die on exit)
    import warnings

    warnings.filterwarnings(
        "ignore",
        "resource_tracker",
    )
    cli()


if __name__ == "__main__":
    main()
