"""WebSocket JSON-RPC transport for the sidecar (cross-machine backend).

``zylch serve --ws HOST:PORT`` runs this. It exposes the SAME JSON-RPC
dispatch table as the stdio server (``zylch.rpc.dispatch.dispatch_raw``),
but over a WebSocket so the Electron client (or a future mobile client)
can reach an engine running on another machine.

Auth: unlike stdio (which trusts its parent process), every connection
must present a verified Firebase ID token. Phase 1 reads it from the
``Authorization: Bearer <jwt>`` request header — every current client
(Node ``ws``, python ``websockets``, smoke scripts) can set headers. A
browser-friendly ``Sec-WebSocket-Protocol: bearer.<jwt>`` fallback is
deferred to the phase that introduces an actual browser/mobile client.
The token's ``sub`` (Firebase uid) must equal this profile's
``OWNER_ID``; the verified token is installed as the in-memory
``FirebaseSession`` so credit / StarChat calls work exactly as they do
over stdio.

Outbound framing: responses AND notifications for one connection are
funnelled through a single per-connection queue drained by one writer
task. WebSocket sends must not overlap, and notifications can be emitted
from worker threads (e.g. ``update.progress``); the queue + a thread-safe
``call_soon_threadsafe`` hand-off makes both safe.
"""

from __future__ import annotations

import asyncio
from zylch.observability_producers import observed, observe, failure
import json
import logging
import os
import time
from http import HTTPStatus
from typing import Any, Dict, Optional, Tuple

from zylch.auth import get_session, set_session
from zylch.rpc.dispatch import dispatch_raw
from zylch.rpc.reaper import reap_orphans_loop

logger = logging.getLogger(__name__)

# Custom WS close code: the Firebase token expired / auth was lost
# mid-session. The client should refresh its token and reconnect.
# 4000-4999 is the private-use range per RFC 6455.
WS_CLOSE_AUTH_EXPIRED = 4401

# Don't tear the socket down the instant the token hits its `exp`. Most
# launch-time RPCs (inbox, tasks, narration, …) are LOCAL and don't need the
# Firebase token at all, so an immediate 4401 fails them for nothing and the
# renderer reports a burst of "Session expired" (×2 with two windows). A small
# grace lets in-flight local calls finish and gives the renderer's refresh a
# moment to land before we force a reconnect. Auth-requiring calls (credits /
# StarChat) still 401 at the proxy and surface their own error. NOTE: the root
# fix is client-side (force-refresh a near-expiry token before connecting).
WS_AUTH_GRACE_MS = 30_000

# Keepalive, and it is a two-sided trade.
#
# Too short and a briefly blocked event loop kills its own socket with
# `1011 keepalive ping timeout` — the library default gives the pong only
# 20 s. Too long and a peer that is genuinely gone (closed lid, NAT drop)
# keeps its turn alive for the whole timeout, because the socket closing
# is precisely what cancels that turn.
#
# 40 s sits above every on-loop stall that remains: tool bodies that
# block now run in a thread pool, LLM calls run in an executor, and the
# per-turn engine/IMAP rebuild that once cost minutes is cached. What is
# still on the loop is the slash-command handlers, whose IMAP work can
# exceed this on a cold connection — they were already exceeding the 20 s
# default before, so this is strictly more headroom, not a new exposure.
WS_PING_INTERVAL_SECONDS = 20
WS_PING_TIMEOUT_SECONDS = 40


def _expected_owner_uid() -> str:
    """The Firebase uid this profile is bound to (OWNER_ID in its .env)."""
    return os.environ.get("OWNER_ID", "") or ""


def _bearer_from_request(request) -> Optional[str]:
    """Extract the JWT from ``Authorization: Bearer <jwt>``; None if absent."""
    headers = request.headers
    auth = headers.get("Authorization") or headers.get("authorization")
    if not auth:
        return None
    parts = auth.split(None, 1)
    if len(parts) == 2 and parts[0].lower() == "bearer":
        return parts[1].strip() or None
    return None


def _authenticate_blocking(request) -> Tuple[Dict[str, Any], str]:
    """Verify the bearer token and gate ``uid == OWNER_ID``.

    Returns ``(claims, token)`` on success. Raises ``FirebaseAuthError``
    (bad token) or ``PermissionError`` (valid token, wrong owner / no
    OWNER_ID on this profile). Runs Google cert fetch + RS256 verify, so
    callers invoke it via ``asyncio.to_thread``.
    """
    from zylch.rpc.firebase_auth import FirebaseAuthError, verify_firebase_id_token

    token = _bearer_from_request(request)
    if not token:
        raise FirebaseAuthError("missing 'Authorization: Bearer <firebase-id-token>' header")

    claims = verify_firebase_id_token(token)
    uid = claims.get("sub", "")

    expected = _expected_owner_uid()
    if not expected:
        raise PermissionError(
            "this profile has no OWNER_ID — cross-machine serving requires a "
            "Firebase-keyed profile"
        )
    if uid != expected:
        raise PermissionError("token uid does not own this profile")
    return claims, token


async def _process_request(connection, request):
    """Gate the WebSocket handshake on a valid, owning Firebase token.

    Returns ``None`` to accept (stashing the verified claims/token on the
    connection for the handler), or an HTTP error response to reject so
    the socket never opens.
    """
    from zylch.rpc.firebase_auth import FirebaseAuthError

    try:
        claims, token = await asyncio.to_thread(_authenticate_blocking, request)
    except FirebaseAuthError as e:
        failure("authority", e, reason="auth", method="engine.handshake")
        logger.warning("[ws] handshake rejected (401)")
        return connection.respond(HTTPStatus.UNAUTHORIZED, f"unauthorized: {e}\n")
    except PermissionError as e:
        failure("authority", e, reason="auth", method="engine.handshake")
        logger.warning("[ws] handshake forbidden (403)")
        return connection.respond(HTTPStatus.FORBIDDEN, f"forbidden: {e}\n")
    except Exception as e:
        logger.exception("[ws] handshake auth crashed")
        return connection.respond(HTTPStatus.INTERNAL_SERVER_ERROR, f"auth error: {e}\n")

    connection._fb_claims = claims  # type: ignore[attr-defined]
    connection._fb_token = token  # type: ignore[attr-defined]
    return None


async def _handle_connection(connection) -> None:
    """Per-connection loop: install the session, then dispatch frames.

    Each inbound frame is dispatched as its own task (matching the stdio
    server's per-line concurrency) so a long method like ``tasks.solve``
    or ``update.run`` does not block other requests on the same socket.
    All outbound frames go through ``out_q`` + a single writer task.
    """
    claims: Optional[Dict[str, Any]] = getattr(connection, "_fb_claims", None)
    token: Optional[str] = getattr(connection, "_fb_token", None)
    if not claims or not token:
        # _process_request should have gated this; be defensive.
        await connection.close(WS_CLOSE_AUTH_EXPIRED, "unauthenticated")
        return

    uid = claims.get("sub", "")
    email = claims.get("email")
    expires_at_ms = int(claims["exp"]) * 1000
    # Reconstruct the in-memory session from the verified token. The stdio
    # session-update RPCs enforce the same signed identity/expiry admission.
    set_session(uid=uid, email=email, id_token=token, expires_at_ms=expires_at_ms)
    observe("context", "start", method="engine.connection", reason="none")
    logger.info("[ws] client connected")

    from zylch.rpc.workflow_interactive import close_connection, open_connection

    workflow_connection, workflow_token = open_connection(uid)
    loop = asyncio.get_running_loop()
    out_q: "asyncio.Queue[Optional[str]]" = asyncio.Queue()
    inflight: set[asyncio.Task] = set()

    def notify(method: str, params: Dict[str, Any]) -> None:
        # May be called from a worker thread (e.g. update.progress runs in
        # asyncio.to_thread). Hand the send off to the loop thread.
        msg = json.dumps(
            {"jsonrpc": "2.0", "method": method, "params": params},
            ensure_ascii=False,
            default=str,
        )
        loop.call_soon_threadsafe(out_q.put_nowait, msg)

    async def _writer() -> None:
        while True:
            msg = await out_q.get()
            if msg is None:
                return
            try:
                await connection.send(msg)
            except Exception as e:
                logger.debug(f"[ws] send failed (client gone?): {e}")
                return

    async def _handle_one(raw: str) -> None:
        try:
            from zylch.rpc.workflows import document_dispatch

            from zylch.rpc.native_owner_context import authenticated_owner_request

            async def native_dispatch(payload, callback):
                with authenticated_owner_request(uid):
                    return await dispatch_raw(payload, callback)

            resp = await document_dispatch(raw, notify, connection, native_dispatch)
        except Exception:
            logger.exception("[ws] dispatch crashed")
            return
        if resp is not None:
            out_q.put_nowait(json.dumps(resp, ensure_ascii=False, default=str))

    writer_task = asyncio.create_task(_writer())
    try:
        async for raw in connection:
            if isinstance(raw, (bytes, bytearray)):
                raw = raw.decode("utf-8", "replace")
            # Enforce token expiry lazily on each inbound frame: if the
            # cached session is gone or expired, close 4401 so the client
            # refreshes and reconnects.
            sess = get_session()
            if sess is None or sess.is_expired(int(time.time() * 1000) - WS_AUTH_GRACE_MS):
                logger.info(f"[ws] closing uid={uid}: firebase token expired (past grace)")
                await connection.close(WS_CLOSE_AUTH_EXPIRED, "firebase token expired")
                break
            task = asyncio.create_task(_handle_one(raw))
            inflight.add(task)
            task.add_done_callback(inflight.discard)
    except Exception as e:
        failure("context", e, method="engine.connection")
        logger.warning("[ws] connection failed")
    finally:
        workflow_connection.closed = True
        # Cancel the handlers that belong to this client, then wait for
        # everything. Draining a `chat.send` instead let a turn whose
        # socket had died run to completion: it kept composing, committed
        # a draft nobody was waiting for, and left an approval card the
        # operator could answer into a dead turn.
        #
        # Only tasks that opted in (`methods.register_socket_bound_task`)
        # are cancelled. A blanket cancel would hit handlers that perform
        # an irreversible remote action and then record it locally —
        # `emails.archive` IMAP-MOVEs before it sets the local flag,
        # `whatsapp.send_message` sends before it stores the message —
        # where stopping in between desynchronises the mailbox from the
        # local store. Those finish.
        if inflight:
            from zylch.rpc.methods import is_socket_bound

            for task in list(inflight):
                if is_socket_bound(task):
                    task.cancel()
            await asyncio.gather(*inflight, return_exceptions=True)
        await close_connection(workflow_connection, workflow_token)
        out_q.put_nowait(None)
        await asyncio.gather(writer_task, return_exceptions=True)
        observe("context", "result", method="engine.connection", reason="none")
        logger.info("[ws] client disconnected")


def _warmup() -> None:
    """Mirror the stdio server's warmup: force Settings + Storage init so
    the first real RPC doesn't pay the lazy cost. Best-effort."""
    try:
        from zylch.config import settings as _settings
        from zylch.storage.storage import Storage

        _ = _settings.email_address
        Storage.get_instance()
        logger.info("[ws] warmup done (Storage + Settings)")
    except Exception as e:
        logger.warning(f"[ws] warmup failed (non-fatal): {e}")


def _auto_update_enabled() -> bool:
    """Headless auto-update on/off (AUTO_UPDATE_ENABLED, default no)."""
    val = (os.environ.get("AUTO_UPDATE_ENABLED") or "n").strip().lower()
    return val not in ("n", "no", "false", "0", "off", "")


def _auto_update_interval_seconds() -> int:
    """Interval from AUTO_UPDATE_INTERVAL_MINUTES (default 30, clamped 5..360)."""
    raw = (os.environ.get("AUTO_UPDATE_INTERVAL_MINUTES") or "30").strip()
    try:
        minutes = int(raw)
    except ValueError:
        minutes = 30
    minutes = max(5, min(360, minutes))
    return minutes * 60


async def _auto_update_loop() -> None:
    """Headless auto-update — the renderer's ``useAutoUpdate``, server-side.

    A ``serve`` daemon with NO GUI attached still syncs mail, builds
    memory and detects tasks every ``AUTO_UPDATE_INTERVAL_MINUTES``, so
    replies and new leads land without anyone opening the desktop app.
    Runs the same pipeline as ``update.run`` / ``zylch update``.

    Single sequential loop ⇒ its own ticks never overlap. Per-tick
    failures are logged (never swallowed) and the loop keeps running. The
    memory/task stages need an LLM credential (a BYOK key in the profile
    ``.env`` or a live Firebase session for proxy mode); the IMAP sync
    stage runs regardless, so mail still lands headless.
    """
    from zylch.rpc.methods import update_run

    def _notify(method: str, params: Dict[str, Any]) -> None:
        if method == "update.progress":
            logger.debug(f"[auto-update] {params.get('pct')}% {params.get('message')}")

    await asyncio.sleep(60)  # let warmup + any first handshake settle
    while True:
        try:
            if not _auto_update_enabled():
                logger.info("[auto-update] disabled via AUTO_UPDATE_ENABLED — skipping tick")
            else:
                logger.info("[auto-update] tick — running pipeline headless")
                # Refresh the Firebase ID token from the stored refresh token
                # so headless credits-mode survives past the ~1h ID-token life.
                # No-op when the cached token is still fresh or when no refresh
                # token was ever pushed; never fatal to the tick.
                try:
                    from zylch.auth import ensure_fresh_session

                    owner = os.environ.get("OWNER_ID", "")
                    if owner:
                        await asyncio.to_thread(ensure_fresh_session, owner)
                except Exception as e:
                    logger.warning(f"[auto-update] session refresh failed (non-fatal): {e}")
                result = await update_run({}, _notify)
                if isinstance(result, dict) and result.get("busy"):
                    # An on-demand caller (e.g. an operator catch-up) is
                    # already running the pipeline. Nothing failed; this
                    # tick simply had nothing left to do.
                    logger.info("[auto-update] tick skipped — a pipeline run is already in flight")
                elif isinstance(result, dict) and result.get("success"):
                    logger.info("[auto-update] tick OK")
                else:
                    errs = result.get("errors") if isinstance(result, dict) else result
                    logger.warning(f"[auto-update] tick finished with errors: {errs}")
        except asyncio.CancelledError:
            logger.info("[auto-update] cancelled — exiting loop")
            raise
        except Exception:
            logger.exception("[auto-update] tick crashed — will retry next interval")
        await asyncio.sleep(_auto_update_interval_seconds())


def _whatsapp_refresh_interval_seconds() -> int:
    """How often the headless engine re-attaches and re-pulls WhatsApp."""
    raw = os.environ.get("WHATSAPP_REFRESH_MINUTES", "15").strip()
    try:
        minutes = int(raw)
    except ValueError:
        minutes = 15
    return max(60, minutes * 60)


async def _whatsapp_refresh_loop() -> None:
    """Keep WhatsApp attached and its askable data fresh, with no GUI.

    Two jobs the desktop app does for a local engine and nobody did here:
    reconnect after a restart, and re-pull what a linked device is allowed
    to pull. WhatsApp answers an outdated or absent connection with silence,
    and a dead socket looks exactly like a quiet chat, so this loop is what
    stops the channel dying unnoticed — between 2026-09-11 and 2026-09-23 it
    did exactly that on the hosted engine.

    It never pulls message history: WhatsApp Web pushes that from the phone
    on its own schedule and neonize exposes no request for it. Contacts,
    groups and LID contacts are what "refresh everything" can mean here.

    Skips silently when no session is on disk, so an unpaired profile pays
    nothing and never sees a QR it did not ask for.
    """
    from zylch.rpc.whatsapp_actions import (
        _wa_db_path,
        whatsapp_connect,
        whatsapp_status,
        whatsapp_sync,
    )

    interval = _whatsapp_refresh_interval_seconds()
    while True:
        try:
            if not os.path.exists(_wa_db_path()):
                await asyncio.sleep(interval)
                continue

            status = await whatsapp_status({}, notify=lambda *a, **k: None)
            if not (isinstance(status, dict) and status.get("connected")):
                logger.info("[ws] whatsapp refresh: not connected, reattaching")
                res = await whatsapp_connect({}, notify=lambda *a, **k: None)
                if not (isinstance(res, dict) and res.get("ok")):
                    logger.warning(f"[ws] whatsapp refresh: connect returned {res}")
                    await asyncio.sleep(interval)
                    continue

            out = await whatsapp_sync({}, notify=lambda *a, **k: None)
            if isinstance(out, dict) and out.get("ok"):
                logger.info(
                    f"[ws] whatsapp refresh: contacts={out.get('contacts')} "
                    f"groups={out.get('groups')} lid={out.get('lid')}"
                )
            else:
                logger.warning(f"[ws] whatsapp refresh: sync returned {out}")
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.error(f"[ws] whatsapp refresh raised {type(e).__name__}: {e}")
        await asyncio.sleep(interval)


#: Seconds the mail loop waits after start: after warmup and after the
#: auto-update loop's own first tick.
_MAIL_SYNC_FIRST_DELAY_SECONDS = 90
#: How often a disabled mail loop re-reads its setting.
_MAIL_SYNC_DISABLED_POLL_SECONDS = 600


def _mail_sync_interval_seconds() -> int:
    """Interval from MAIL_SYNC_INTERVAL_MINUTES (default 10, clamped 2..360).

    ``0`` or a negative value disables the mail loop: the answer is then 0.
    """
    raw = (os.environ.get("MAIL_SYNC_INTERVAL_MINUTES") or "10").strip()
    try:
        minutes = int(raw)
    except ValueError:
        minutes = 10
    if minutes <= 0:
        return 0
    return max(2, min(360, minutes)) * 60


async def _mail_sync_tick() -> None:
    """One interval of the mail loop: at most one intake, exactly one log line."""
    from zylch.rpc.setup import email_intake_from_daemon
    from zylch.services import external_analysis
    from zylch.services import process_pipeline

    if _mail_sync_interval_seconds() == 0:
        logger.info("[mail-sync] skipped: disabled")
        return
    if not (os.environ.get("EMAIL_ADDRESS") and os.environ.get("EMAIL_PASSWORD")):
        logger.info("[mail-sync] skipped: no mail credentials")
        return
    if process_pipeline._pipeline_lock.locked() and not external_analysis.holds_pipeline():
        # The paid pipeline fetches mail itself as its first stage.
        logger.info("[mail-sync] skipped: pipeline run in flight")
        return
    result = await email_intake_from_daemon()
    errors = result.get("errors") or []
    if result.get("busy"):
        logger.info("[mail-sync] skipped: intake already in flight")
    elif result.get("success"):
        new = (result.get("result") or {}).get("sync_new", 0)
        warnings = f" warnings={len(errors)}" if errors else ""
        logger.info(f"[mail-sync] run completed new={new}{warnings}")
    else:
        titles = "; ".join(str(e.get("title")) for e in errors if isinstance(e, dict))
        logger.warning(f"[mail-sync] run finished with errors: {titles or 'no detail'}")


async def _mail_sync_loop() -> None:
    """Keep the mail archive current with no client asking for a sync.

    A daemon whose clients only read it, such as the second account of an
    operator clone or an MCP client, otherwise answers from an archive as old
    as the last sync somebody asked for. A reply its owner sent by hand is
    then in the provider's Sent folder and not in the archive, and
    ``tasks.assignment.project`` cannot read the thread.

    Every ``MAIL_SYNC_INTERVAL_MINUTES`` this runs the email-only intake of
    ``sync.run {scope: "email"}``: IMAP fetch and local embeddings. It calls
    no language model, no WhatsApp and none of the paid stages that
    ``AUTO_UPDATE_ENABLED`` gates.

    Single sequential loop, so its own runs never overlap. A failed run is
    logged and the loop keeps running. Only the cancellation of this task
    ends it: a ``CancelledError`` that arrives while the task is not being
    cancelled came from the run it awaited, and is logged like any failure.
    """
    await asyncio.sleep(_MAIL_SYNC_FIRST_DELAY_SECONDS)
    while True:
        try:
            await _mail_sync_tick()
        except asyncio.CancelledError:
            task = asyncio.current_task()
            if task is not None and task.cancelling():
                logger.info("[mail-sync] cancelled — exiting loop")
                raise
            logger.warning("[mail-sync] run cancelled outside the loop — will retry next interval")
        except Exception:
            logger.exception("[mail-sync] run crashed — will retry next interval")
        await asyncio.sleep(_mail_sync_interval_seconds() or _MAIL_SYNC_DISABLED_POLL_SECONDS)


@observed("launch", "engine.ws")
async def serve_ws(
    host: Optional[str] = None,
    port: Optional[int] = None,
    warmup: bool = True,
    unix_path: Optional[str] = None,
    voice_listener=None,
    background: bool = True,
    operator_listener=None,
) -> None:
    """Run the WebSocket JSON-RPC server until cancelled.

    Listens on a TCP ``host:port`` OR a Unix domain socket (``unix_path``).
    The Unix-socket mode is for the multi-tenant VPS deploy: each profile's
    daemon owns a socket (named by uid) and Caddy reverse-proxies
    ``/ws/<uid>`` to it — no TCP port juggling across users. The
    ``Authorization: Bearer`` gate is identical (Caddy forwards the header
    through to the upstream).

    ``warmup=False`` is used by tests that only exercise the transport +
    auth path (no DB needed).
    """
    from websockets.asyncio.server import serve, unix_serve

    if warmup:
        _warmup()

    # Generous frame size — a chat.send with embedded email bodies can be
    # large, same rationale as the stdio reader's 16 MiB limit.
    if unix_path:
        # Remove a stale socket left by a SIGKILLed predecessor: asyncio's
        # create_unix_server (py3.12) does NOT pre-unlink, so a leftover file
        # makes bind() fail with EADDRINUSE and the daemon can't respawn. The
        # profile fcntl lock (cli.profiles.acquire_lock, held before we reach
        # here) guarantees we're the only instance, so a residual socket of
        # this name is ours to remove.
        if os.path.exists(unix_path):
            logger.info(f"[ws] removing stale socket {unix_path}")
            os.unlink(unix_path)
        logger.info(f"[ws] serving JSON-RPC on unix:{unix_path}")
        server_cm = unix_serve(
            _handle_connection,
            unix_path,
            process_request=_process_request,
            max_size=16 * 1024 * 1024,
            ping_interval=WS_PING_INTERVAL_SECONDS,
            ping_timeout=WS_PING_TIMEOUT_SECONDS,
        )
    else:
        logger.info(f"[ws] serving JSON-RPC on ws://{host}:{port}")
        server_cm = serve(
            _handle_connection,
            host,
            port,
            process_request=_process_request,
            max_size=16 * 1024 * 1024,
            ping_interval=WS_PING_INTERVAL_SECONDS,
            ping_timeout=WS_PING_TIMEOUT_SECONDS,
        )

    from contextlib import AsyncExitStack

    async with AsyncExitStack() as lifecycle:
        server = await lifecycle.enter_async_context(server_cm)
        if voice_listener is not None:
            await lifecycle.enter_async_context(voice_listener)
        if operator_listener is not None:
            await lifecycle.enter_async_context(operator_listener)
        async def serve_forever():
            if operator_listener is not None:
                return await operator_listener.serve_with(server.serve_forever())
            return await server.serve_forever()
        if not background:
            await serve_forever()
            return
        if unix_path:
            # Guarantee the socket is group-writable so the reverse-proxy
            # (Caddy, group `caddy`, inherited via the setgid /run/mrcalld dir)
            # can connect — independent of the process umask / library default.
            os.chmod(unix_path, 0o660)
            logger.info(f"[ws] chmod 0o660 {unix_path} (group-writable for the reverse-proxy)")
        # Headless auto-update: keep syncing with no GUI attached.
        auto_task = asyncio.create_task(_auto_update_loop())
        logger.info(
            f"[ws] headless auto-update started "
            f"(every {_auto_update_interval_seconds() // 60} min, "
            f"enabled={_auto_update_enabled()})"
        )
        # Keep WhatsApp attached and its askable data fresh (reconnect +
        # contacts/groups/LID). The desktop app does this for a local engine;
        # nothing did it here, which is how the channel died unnoticed.
        wa_task = asyncio.create_task(_whatsapp_refresh_loop())
        logger.info(
            f"[ws] whatsapp refresh started "
            f"(every {_whatsapp_refresh_interval_seconds() // 60} min)"
        )
        # Keep the mail archive current with no client asking for a sync.
        mail_task = asyncio.create_task(_mail_sync_loop())
        mail_interval = _mail_sync_interval_seconds()
        logger.info(
            "[ws] mail sync started "
            + (f"(every {mail_interval // 60} min)" if mail_interval else "(disabled)")
        )
        # Reap zombie children leaked by the whatsmeow Go c-shared lib.
        reaper_task = asyncio.create_task(reap_orphans_loop())
        logger.info("[ws] zombie reaper started (reaps leaked c-shared children)")
        try:
            await serve_forever()
        finally:
            auto_task.cancel()
            wa_task.cancel()
            mail_task.cancel()
            reaper_task.cancel()
            await asyncio.gather(auto_task, wa_task, mail_task, reaper_task, return_exceptions=True)
