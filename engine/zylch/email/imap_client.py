"""IMAP/SMTP email client for Zylch standalone.

Replaces Gmail/Outlook OAuth API clients with standard
IMAP + app password. Works with any IMAP provider.
"""

import functools
import imaplib
import logging
import itertools
import mimetypes
import os
import re
import smtplib
import threading
import time
import socket
import subprocess
import sys
import json
from contextlib import contextmanager
import email as email_lib
from dataclasses import dataclass
from email.header import decode_header
from email.message import EmailMessage
from email.mime.text import MIMEText
from email.utils import formatdate, make_msgid, parseaddr
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple, Iterator
from datetime import datetime

from . import provider_diagnostics
from .imap_absence import recording_factory
from .mailbox_errors import IncompleteProviderObservation
from zylch.utils.msgid import clean_message_id, clean_references, first_identifier, header_ids, threading_policy
from zylch.utils.safe_paths import (
    PathRefused,
    confine,
    refuse_live_database,
    safe_attachment_name,
)

logger = logging.getLogger(__name__)


# ─── Transport deadlines ──────────────────────────────────────────────
#
# Both sockets here were unbounded. A bare `imaplib.IMAP4_SSL(host, port)`
# or `smtplib.SMTP(host, port)` inherits the kernel's TCP retry budget —
# ~15 minutes at best, and *forever* against a peer that accepts the
# connection and then stops answering. That is not a theoretical shape:
# the 108-second IMAP connect that stalled a whole chat turn is the same
# socket with nothing to stop it.
#
# Both values below are PER SOCKET OPERATION, not per call: Python sets
# them on the socket, so each connect / each recv gets its own deadline.

# Bounds the cold path — TCP handshake, TLS handshake, server greeting,
# LOGIN. A handshake that needs more than this is broken rather than
# slow, even on a phone tether, and capping each step here is what keeps
# `connect()` from reproducing the 108-second stall.
IMAP_CONNECT_TIMEOUT_SECONDS = 30

# Relaxed once authenticated, because a healthy server may legitimately
# think for a long time before the first byte of a SEARCH over a large
# mailbox. Generous for that, still far below anything a human or the
# 30-minute auto-update tick would read as a hang.
IMAP_COMMAND_TIMEOUT_SECONDS = 120


def _smtp_timeout_seconds() -> float:
    """The deadline an SMTP socket must be built with.

    Imported from `storage`, which derives each draft's send-claim window
    from it (`storage.send_claim_window_minutes`): the window after which
    a `sending` draft may be re-claimed has to sit above the worst case
    of a bounded send, or a slow-but-legitimate delivery gets sent twice.
    That worst case is the SUM of this deadline over every blocking round
    trip `send` below performs — nine fixed, plus one RCPT TO per
    recipient — which is why the window is per draft rather than a
    constant. One definition of the deadline, so the derivation stays a
    consequence instead of an assumption.

    Imported lazily to keep `zylch.email` free of a module-level
    dependency on the storage layer.
    """
    from zylch.storage.storage import SMTP_TRANSPORT_TIMEOUT_SECONDS

    return SMTP_TRANSPORT_TIMEOUT_SECONDS


def _imap_serialized(method: Callable) -> Callable:
    """Serialize an IMAP operation on the client's connection lock.

    One `IMAPClient` is shared by every tool in the process, and tool
    bodies run in a worker thread pool, so two operations can reach the
    same `imaplib` connection at once. imaplib gives no ordering
    guarantee there: interleaved commands read each other's untagged
    responses. The lock is re-entrant, so a public method that calls a
    decorated helper keeps its whole SELECT/SEARCH/FETCH sequence atomic
    rather than releasing between steps.

    SMTP sends are deliberately NOT serialized — they open their own
    connection and must not queue behind a long folder scan.
    """

    @functools.wraps(method)
    def wrapper(self, *args, **kwargs):
        with self._imap_lock:
            return method(self, *args, **kwargs)

    return wrapper


class IMAPError(RuntimeError):
    """Base class for IMAP failures that must NOT be read as 'no mail'.

    The sync path used to translate every protocol failure into an empty
    result: a SEARCH that returned NO looked exactly like an empty
    mailbox, so a broken folder scan advanced the sync floor as if it had
    seen everything. These exceptions exist so a caller has to decide
    explicitly, and so the cursor never advances over a failure.

    Only folder-wide failures raise. Per-message FETCH failures are
    returned as counted UID lists instead: one unreadable message must
    hold the cursor without costing the whole folder its scan.
    """


class IMAPLoginRefused(IMAPError):
    """The server explicitly rejected LOGIN."""


class IMAPFolderError(IMAPError):
    """SELECT/EXAMINE of a folder failed, or the folder is unusable."""


class IMAPSearchError(IMAPError):
    """A SEARCH command returned a non-OK status or an unparsable result."""


class IMAPMessageNotFound(IMAPError):
    """A Message-ID the source folder does not hold (D3: a named failure)."""


def _scrub_secret(text: str, secret: str) -> str:
    """Remove every printed form of ``secret`` from ``text``.

    An error built from a bytes payload prints the credential escaped
    (``\\`` for a backslash, ``\'`` for a quote, ``\xc3\xa4`` for a
    non-ASCII byte), so the plain form, the ``str`` escaped form and the
    ``bytes`` escaped form are all replaced.
    """
    if not secret or not text:
        return text
    forms = {secret, repr(secret)[1:-1], str(secret.encode("utf-8"))[2:-1]}
    for form in forms:
        if form:
            text = text.replace(form, "***")
    return text


def temporary_imap_response(response) -> bool:
    """Recognize the response code without using the server's descriptive text."""
    if isinstance(response, bytes):
        response = response.decode("ascii", "replace")
    return bool(re.match(r"(?i)^(?:NO\s+)?\[(?:UNAVAILABLE|SERVERBUG|INUSE|LIMIT|TRYLATER|TEMPFAIL)\]", str(response).strip()))


def _safe_login_error(error: BaseException) -> str:
    """A login failure's description without the server's text.

    The server's reply can echo the credential (a fake or a broken
    provider): only the classification survives; the exception chain
    keeps the original for the error classifier.
    """
    text = str(error).upper()
    if "AUTHENTICATIONFAILED" in text or "INVALID CREDENTIALS" in text or "LOGIN" in text:
        return "the server rejected the username or password"
    return "the server refused the login"


# IMAP date literals are `dd-Mon-yyyy` with ENGLISH month abbreviations
# (RFC 3501). `strftime("%b")` is locale-dependent — under it_IT it emits
# "ago" for August and the server rejects the search — so the month names
# are spelled out here instead.
_IMAP_MONTHS = (
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
)


def format_imap_date(dt: datetime) -> str:
    """Format a datetime as an RFC 3501 date literal (locale-independent)."""
    return f"{dt.day:02d}-{_IMAP_MONTHS[dt.month - 1]}-{dt.year}"


@dataclass(frozen=True)
class FolderState:
    """What EXAMINE told us about a folder.

    ``uidvalidity`` anchors the sync cursor: if it changes, every UID we
    stored for that folder is meaningless. ``uidnext`` is the UID the
    next delivered message will get, so ``uidnext - 1`` is the highest
    UID that currently exists.
    """

    name: str
    uidvalidity: int
    uidnext: int
    exists: int


@dataclass(frozen=True)
class FolderScan:
    """The result of one read-only pass over a folder.

    ``unresolved_uids`` is the load-bearing field: those are UIDs the
    server matched but whose identity we could not establish. They are
    the reason a sync cursor is allowed to stall — silence about them is
    what turned a fetch failure into a permanently skipped message.
    """

    state: FolderState
    uids: List[int]
    message_ids: Dict[int, str]
    unresolved_uids: List[int]


# Common IMAP server presets: domain -> (imap_host, imap_port)
IMAP_PRESETS: Dict[str, tuple] = {
    "gmail.com": ("imap.gmail.com", 993),
    "googlemail.com": ("imap.gmail.com", 993),
    "outlook.com": ("outlook.office365.com", 993),
    "hotmail.com": ("outlook.office365.com", 993),
    "live.com": ("outlook.office365.com", 993),
    "yahoo.com": ("imap.mail.yahoo.com", 993),
    "yahoo.it": ("imap.mail.yahoo.com", 993),
    "icloud.com": ("imap.mail.me.com", 993),
    "me.com": ("imap.mail.me.com", 993),
    "fastmail.com": ("imap.fastmail.com", 993),
}

# Common SMTP server presets: domain -> (smtp_host, smtp_port)
SMTP_PRESETS: Dict[str, tuple] = {
    "gmail.com": ("smtp.gmail.com", 587),
    "googlemail.com": ("smtp.gmail.com", 587),
    "outlook.com": ("smtp.office365.com", 587),
    "hotmail.com": ("smtp.office365.com", 587),
    "live.com": ("smtp.office365.com", 587),
    "yahoo.com": ("smtp.mail.yahoo.com", 587),
    "yahoo.it": ("smtp.mail.yahoo.com", 587),
    "icloud.com": ("smtp.mail.me.com", 587),
    "me.com": ("smtp.mail.me.com", 587),
    "fastmail.com": ("smtp.fastmail.com", 587),
}


def _resolve_host(
    email_addr: str,
    explicit_host: Optional[str],
    explicit_port: Optional[int],
    presets: Dict[str, tuple],
    fallback_prefix: str,
    fallback_port: int,
) -> tuple:
    """Resolve host/port from presets or explicit values.

    Args:
        email_addr: User email address
        explicit_host: Explicitly provided host (overrides preset)
        explicit_port: Explicitly provided port (overrides preset)
        presets: Dict mapping domain -> (host, port)
        fallback_prefix: Protocol prefix for the Google fallback host
            ("imap" -> imap.gmail.com, "smtp" -> smtp.gmail.com)
        fallback_port: Default port when no preset matches

    Returns:
        Tuple of (host, port)
    """
    domain = email_addr.split("@")[1].lower()
    preset = presets.get(domain)
    # No preset for this domain → default to Google (imap.gmail.com /
    # smtp.gmail.com). Most custom domains are on Google Workspace (e.g.
    # @mrcall.ai, MX aspmx.l.google.com); the old `<prefix>.<domain>` guess
    # was usually a non-existent host. An explicit host always wins.
    host = explicit_host or (preset[0] if preset else f"{fallback_prefix}.gmail.com")
    port = explicit_port or (preset[1] if preset else fallback_port)
    return host, port


def _decode_header_value(raw: Optional[str]) -> str:
    """Decode RFC 2047 encoded header into plain string.

    Args:
        raw: Raw header value (may be encoded)

    Returns:
        Decoded unicode string
    """
    if not raw:
        return ""
    parts = decode_header(raw)
    decoded_parts = []
    for data, charset in parts:
        if isinstance(data, bytes):
            enc = charset or "utf-8"
            try:
                decoded_parts.append(data.decode(enc))
            except (UnicodeDecodeError, LookupError):
                decoded_parts.append(data.decode("latin-1", errors="replace"))
        else:
            decoded_parts.append(data)
    return "".join(decoded_parts)


def save_attachments(msg: email_lib.message.Message, save_dir: str) -> list[dict[str, str]]:
    """Write every attachment part of `msg` under `save_dir`.

    The sender's filename is reduced to a basename (`safe_attachment_name`)
    and the final path is confined to `save_dir`, so a name like
    `../../x` or `/home/<other>/.env` can never land outside the folder.
    """
    os.makedirs(save_dir, exist_ok=True)
    results: list[dict[str, str]] = []
    for part in user_attachments(msg):
        filename = safe_attachment_name(_decode_header_value(part.get_filename()), len(results))
        payload = part.get_payload(decode=True)
        if not payload:
            continue
        try:
            path = confine(os.path.join(save_dir, filename), [save_dir])
        except PathRefused:
            logger.warning("[IMAP] attachment name refused, skipped")
            continue
        with open(path, "wb") as f:
            f.write(payload)
        results.append(
            {
                "filename": filename,
                "content_type": part.get_content_type(),
                "path": path,
                "size": len(payload),
            },
        )
        logger.info(f"[IMAP] Saved attachment: {filename} ({len(payload)} bytes)")
    return results


def _extract_attachment_filenames(
    msg: email_lib.message.Message,
) -> List[str]:
    """Walk a parsed MIME message and collect attachment filenames.

    Recognizes a part as an attachment when it has a
    ``Content-Disposition: attachment`` header OR when it carries a
    ``filename`` parameter (covers some inline images sent with a name).
    Filenames are RFC 2047-decoded. Parts without a usable filename are
    skipped — we only surface things the user could meaningfully see.

    Returns:
        List of filename strings (may be empty).
    """
    if not msg.is_multipart():
        # Single-part messages can still be a bare attachment, but in
        # practice IMAP-delivered mail uses multipart for that. Keep
        # the simple case simple.
        disp = str(msg.get("Content-Disposition", ""))
        if "attachment" in disp.lower():
            name = msg.get_filename()
            if name:
                return [_decode_header_value(name)]
        return []

    names: List[str] = []
    for part in msg.walk():
        # Skip the multipart wrappers themselves.
        if part.get_content_maintype() == "multipart":
            continue
        disp = str(part.get("Content-Disposition", "")).lower()
        filename = part.get_filename()
        is_attachment = "attachment" in disp or bool(filename)
        if not is_attachment:
            continue
        if not filename:
            # Attachment-disposed part without a filename — skip rather
            # than invent one; the LLM only needs human-meaningful names.
            continue
        names.append(_decode_header_value(filename))
    return names


def _extract_plain_body(
    msg: email_lib.message.Message,
) -> tuple:
    """Extract plain text and HTML body from email message.

    Walks multipart messages recursively.

    Args:
        msg: Parsed email.message.Message

    Returns:
        Tuple of (plain_text, html_text)
    """
    plain = ""
    html = ""
    if msg.is_multipart():
        for part in msg.walk():
            ct = part.get_content_type()
            disp = str(part.get("Content-Disposition", ""))
            if "attachment" in disp:
                continue
            payload = part.get_payload(decode=True)
            if payload is None:
                continue
            charset = part.get_content_charset() or "utf-8"
            try:
                text = payload.decode(charset)
            except (UnicodeDecodeError, LookupError):
                text = payload.decode("latin-1", errors="replace")
            if ct == "text/plain" and not plain:
                plain = text
            elif ct == "text/html" and not html:
                html = text
    else:
        payload = msg.get_payload(decode=True)
        if payload:
            charset = msg.get_content_charset() or "utf-8"
            try:
                text = payload.decode(charset)
            except (UnicodeDecodeError, LookupError):
                text = payload.decode("latin-1", errors="replace")
            ct = msg.get_content_type()
            if ct == "text/html":
                html = text
            else:
                plain = text
    # Fallback: extract text from HTML if no plain text
    if not plain and html:
        try:
            from bs4 import BeautifulSoup

            soup = BeautifulSoup(html, "html.parser")
            plain = soup.get_text(separator="\n", strip=True)
        except Exception:
            pass

    return plain, html


def _parse_message_bytes(raw: Any) -> Optional[Dict[str, Any]]:
    """Parse raw RFC 822 bytes into the archive's message dict.

    Module-level (not a method) so the sequence-number path and the UID
    path share exactly one parser, and so it is testable without a
    connection. Returns None when ``raw`` is not bytes — a shape the
    server should never send, but one that must not read as "empty
    message" further up.
    """
    if not isinstance(raw, (bytes, bytearray)):
        logger.warning(f"[IMAP] _parse_message_bytes: unexpected payload type {type(raw)}")
        return None

    msg = email_lib.message_from_bytes(bytes(raw))

    # PEC (D4): a transport envelope wraps the sender's message in a
    # message/rfc822 part. Sender, subject, body, attachments, threading
    # and the auto-reply headers come from that original; the row's
    # identity (message_id -> gmail_id and message_id_header) stays the
    # envelope's Message-ID, because that is what the server holds.
    # Receipts and anomaly wrappers are parsed as they are, markers kept.
    from zylch.email.pec import is_provider_part, pec_original

    unwrap = pec_original(msg)
    source = msg
    original_message_id: Optional[str] = None
    pec_markers: Optional[Dict[str, Any]] = None
    if unwrap is not None:
        pec_markers = unwrap.envelope.to_markers()
        if unwrap.original is not None:
            source = unwrap.original
            # An original without a Message-ID: the envelope's reference
            # header names it, when the provider set one.
            original_message_id = (
                " ".join(str(source.get("Message-ID", "")).split())
                or unwrap.envelope.reference_message_id
                or None
            )

    # Decode headers
    subject = _decode_header_value(source.get("Subject"))
    from_header = _decode_header_value(source.get("From"))
    to_header = _decode_header_value(source.get("To", ""))
    # Some programs repeat the header instead of listing everybody in one.
    cc_header = ", ".join(filter(None, (_decode_header_value(value).strip()
                                        for value in source.get_all("Cc", []))))
    date_header = source.get("Date", "") or msg.get("Date", "")
    message_id = msg.get("Message-ID", "")
    in_reply_to = header_ids(source.get("In-Reply-To", ""))
    references_raw = header_ids(source.get("References", ""))

    # Parse from name/email
    from_name, from_email = parseaddr(from_header)

    # Extract body
    body_plain, body_html = _extract_plain_body(source)

    # Attachment metadata — filenames only, no bytes. The LLM and the
    # desktop Email tab need to know what files are present without
    # paying for a re-fetch via fetch_attachments(). For a PEC envelope
    # these are the original's parts: the .eml wrapper and daticert.xml
    # are the provider's, not the user's.
    attachment_filenames = _extract_attachment_filenames(source)
    if unwrap is not None:
        # A receipt or an envelope without its original is parsed as is:
        # the provider's parts (daticert.xml, smime.p7s, postacert.eml)
        # are still not the user's.
        attachment_filenames = [n for n in attachment_filenames if not is_provider_part(n)]

    # Thread ID: use References chain or Message-ID. A wrapped original
    # threads by its own id: replies to it reference that id, not the
    # envelope's.
    anchor = first_identifier(original_message_id or message_id)
    thread_id = ""
    if references_raw:
        refs = references_raw.strip().split()
        thread_id = refs[0] if refs else anchor
    elif in_reply_to:
        thread_id = first_identifier(in_reply_to)
    else:
        thread_id = anchor

    return {
        "message_id": message_id.strip(),
        "from_email": from_email,
        "from_name": from_name,
        "from": from_header,
        "to_email": to_header,
        "to": to_header,
        "cc_email": cc_header,
        "reply_to": ", ".join(str(value) for value in source.get_all("Reply-To", [])),
        "cc": cc_header,
        "subject": subject,
        "date": date_header,
        "body_plain": body_plain,
        "body_html": body_html,
        "body": body_plain or body_html,
        "thread_id": thread_id.strip(),
        "in_reply_to": (in_reply_to.strip() if in_reply_to else ""),
        "references": (references_raw.strip() if references_raw else ""),
        "snippet": body_plain or body_html or "",
        # Attachment metadata. NEVER includes raw bytes — only filenames.
        "has_attachments": bool(attachment_filenames),
        "attachment_filenames": attachment_filenames,
        # Auto-reply detection headers (the original's, for a PEC envelope)
        "auto_submitted": source.get("Auto-Submitted", ""),
        "x_autoreply": source.get("X-Autoreply", ""),
        "precedence": source.get("Precedence", ""),
        "x_auto_response_suppress": source.get("X-Auto-Response-Suppress", ""),
        # PEC (D4): the wrapped original's Message-ID and the envelope markers
        "original_message_id": original_message_id,
        "pec_markers": pec_markers,
    }


def user_attachment_source(msg: email_lib.message.Message) -> email_lib.message.Message:
    """The message whose parts are the user's attachments.

    For a PEC transport envelope that is the wrapped original, found
    through the envelope's containers (S/MIME-signed envelopes wrap the
    mixed body in ``multipart/signed``); for any other message, the
    message itself. See :func:`user_attachments` for the parts.
    """
    from zylch.email.pec import pec_original

    unwrap = pec_original(msg)
    if unwrap is not None and unwrap.original is not None:
        return unwrap.original
    return msg


def user_attachments(msg: email_lib.message.Message) -> List[email_lib.message.Message]:
    """The attachment parts a user may download from ``msg``.

    The parts of :func:`user_attachment_source`, minus the PEC provider's
    own files (``postacert.eml``, ``daticert.xml``, ``smime.p7s``) on any
    PEC-marked message.
    """
    from zylch.email.pec import detect_envelope, is_provider_part

    pec = detect_envelope(msg) is not None
    out: List[email_lib.message.Message] = []
    for part in user_attachment_source(msg).walk():
        if "attachment" not in str(part.get("Content-Disposition", "")).lower():
            continue
        # An attached message is not a file (it decodes to no bytes); the
        # files inside it are reached by the walk, as they always were.
        if part.get_content_type() == "message/rfc822":
            continue
        if pec and is_provider_part(part.get_filename()):
            continue
        out.append(part)
    return out


def _parse_uid_from_prefix(prefix: Any) -> Optional[int]:
    """Extract the UID from a FETCH response prefix.

    imaplib hands back entries shaped like
    ``(b'12 (UID 4711 BODY[HEADER.FIELDS (MESSAGE-ID)] {58}', b'...')``.
    We always ask for ``UID`` explicitly in the fetch item list so this
    match is not at the mercy of server-side response ordering.
    """
    if isinstance(prefix, (bytes, bytearray)):
        text = bytes(prefix).decode("utf-8", errors="replace")
    elif isinstance(prefix, str):
        text = prefix
    else:
        return None
    match = re.search(r"\bUID\s+(\d+)", text)
    return int(match.group(1)) if match else None


def _extract_message_id_header(raw: Any) -> str:
    """Pull the Message-ID value out of a HEADER.FIELDS fetch payload.

    Parsed with the email module rather than by splitting lines: RFC 5322
    allows a header to be folded across lines, and a long Message-ID
    (Exchange emits 90+ character ones) can legitimately arrive as
    ``Message-ID:\\r\\n <...>``. A line-based reader would call that
    message "no Message-ID" and skip it — silently losing exactly the
    kind of mail this whole change exists to stop losing.
    """
    if isinstance(raw, (bytes, bytearray)):
        payload = bytes(raw)
    elif isinstance(raw, str):
        payload = raw.encode("utf-8", errors="replace")
    else:
        return ""
    parsed = email_lib.message_from_bytes(payload)
    value = parsed.get("Message-ID")
    if not value:
        return ""
    # Unfold: the parser keeps the CRLF+WSP of a folded value.
    return " ".join(str(value).split())


def _safe_connect_cause(error: Exception, password: str) -> Exception:
    """Keep transport classification without a credential-bearing traceback."""
    message = _scrub_secret(str(error), password)
    if isinstance(error, (OSError, imaplib.IMAP4.error)):
        return type(error)(message)
    return RuntimeError(message)


class IMAPClient:
    """IMAP email client with SMTP sending support.

    Replaces GmailClient/OutlookClient for standalone mode.
    Uses standard imaplib/smtplib with app passwords.
    """

    def __init__(
        self,
        email_addr: str,
        password: str,
        imap_host: Optional[str] = None,
        imap_port: Optional[int] = None,
        smtp_host: Optional[str] = None,
        smtp_port: Optional[int] = None,
    ):
        """Initialize IMAP/SMTP client.

        Auto-detects server from email domain if not provided.

        Args:
            email_addr: Full email address (e.g. user@gmail.com)
            password: App password (NOT account password)
            imap_host: IMAP server hostname (auto-detected)
            imap_port: IMAP server port (default 993)
            smtp_host: SMTP server hostname (auto-detected)
            smtp_port: SMTP server port (default 587)
        """
        self.email_addr = email_addr
        self.password = password

        self.imap_host, self.imap_port = _resolve_host(
            email_addr,
            imap_host,
            imap_port,
            IMAP_PRESETS,
            "imap",
            993,
        )
        self.smtp_host, self.smtp_port = _resolve_host(
            email_addr,
            smtp_host,
            smtp_port,
            SMTP_PRESETS,
            "smtp",
            587,
        )

        self._provider_diagnostic = provider_diagnostics.current()
        self._provider_deadline = None
        self._projection_connection = None
        self._selected_read = None
        self._deadline_connection = None
        self._connection_versions = itertools.count(1)
        self._connection_generation = 0
        self._connection = None
        self._connection_change_callback = None
        self._imap_lock = threading.RLock()
        self._conn: Optional[imaplib.IMAP4_SSL] = None
        self._sent_folder: Optional[str] = None
        self._sent_folder_resolved: bool = False
        # Guards every IMAP command sequence: this client is shared
        # process-wide and its callers run in worker threads.
        self._imap_lock = threading.RLock()

        logger.debug(
            f"[IMAP] Configured for {email_addr} "
            f"imap={self.imap_host}:{self.imap_port} "
            f"smtp={self.smtp_host}:{self.smtp_port}"
        )

    @property
    def _conn(self):
        return self._connection

    @_conn.setter
    def _conn(self, connection):
        previous = self._connection
        self._connection = connection
        if previous is not None or connection is not None:
            self._connection_generation = next(self._connection_versions)
            callback = self._connection_change_callback
            if callback is not None:
                callback(self)

    def _resolve_provider_addresses(self):
        if getattr(sys, "frozen", False):
            raise IMAPError("Bounded DNS resolver unavailable in frozen engine")
        command = [
            sys.executable,
            "-I",
            "-c",
            "import json,socket,sys; print(json.dumps(socket.getaddrinfo(sys.argv[1],int(sys.argv[2]),type=socket.SOCK_STREAM)[:32]))",
            self.imap_host,
            str(self.imap_port),
        ]
        child = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
            env={},
        )
        try:
            output, _ = child.communicate(
                timeout=self._remaining_timeout(IMAP_CONNECT_TIMEOUT_SECONDS)
            )
        except BaseException:
            child.kill()
            child.wait()
            raise
        finally:
            child.stdout.close()
        if child.returncode != 0 or len(output) > 65536:
            raise IMAPError("IMAP provider name resolution failed")
        try:
            addresses = json.loads(output)
        except (ValueError, TypeError):
            raise IMAPError("IMAP provider name resolution failed") from None
        if not addresses:
            raise IMAPError("IMAP provider name resolution failed")
        return addresses

    def _remaining_timeout(self, maximum):
        if self._provider_deadline is None:
            return maximum
        remaining = self._provider_deadline - time.monotonic()
        if remaining <= 0:
            raise IMAPError("IMAP evidence deadline expired")
        return min(maximum, remaining)

    @provider_diagnostics.client_operation("guard")
    def _deadline_check(self):
        timeout = self._remaining_timeout(IMAP_COMMAND_TIMEOUT_SECONDS)
        conn = self._conn or self._deadline_connection
        sock = getattr(conn, "sock", None)
        if sock is not None:
            sock.settimeout(timeout)

    @provider_diagnostics.client_operation("abort")
    def _abort_provider(self):
        conn = self._conn or self._deadline_connection
        sock = getattr(conn, "sock", None)
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        self._discard_connection(conn)
        self._conn = None
        self._deadline_connection = None

    @contextmanager
    def provider_deadline(self, deadline):
        remaining = deadline - time.monotonic()
        if remaining <= 0 or not self._imap_lock.acquire(timeout=max(0, remaining)):
            raise IMAPError("IMAP evidence deadline expired")
        previous = self._provider_deadline
        timer = None
        try:
            self._provider_deadline = min(previous, deadline) if previous is not None else deadline
            recorder = self._provider_diagnostic
            if recorder is not None and recorder.deadline is None:
                recorder.deadline = self._provider_deadline
            self._deadline_check()
            callback, target = recorder.timer(self, self._abort_provider) if recorder is not None else (self._abort_provider, None)
            timer = threading.Timer(self._remaining_timeout(float("inf")), callback)
            timer.daemon = True
            timer.start()
            yield self
            self._deadline_check()
        except BaseException:
            self._abort_provider()
            raise
        finally:
            if timer is not None:
                timer.cancel()
                if recorder is not None:
                    recorder.record(self, self._conn or self._deadline_connection, "timer", "cancelled", target=target)
                timer.join()
                if recorder is not None:
                    recorder.record(self, self._conn or self._deadline_connection, "timer", "joined", target=target)
            self._provider_deadline = previous
            if previous is None:
                self._deadline_connection = None
            try:
                if self._conn is not None:
                    try:
                        self._deadline_check()
                    except (IMAPError, OSError):
                        self._abort_provider()
            finally:
                self._imap_lock.release()

    def _select_folder(self, conn: Any, folder: str, *, readonly: bool = False) -> tuple:
        self._selected_read = None
        return conn.select(folder, readonly=readonly)

    @contextmanager
    def _selected_folder(self, folder: str, *, deadline: Optional[float] = None, connect_after: bool = False) -> Iterator[dict]:
        with self._imap_lock:
            state = (self.examine_existing(folder, deadline=deadline) if deadline is not None
                     else self.examine_folder(folder))
            conn = self._ensure_connected() if connect_after else self._conn
            selected = {"connection": conn, "state": state, "thread": threading.get_ident(),
                        "deadline": self._provider_deadline}
            self._selected_read = selected
            try:
                self._check_selected_read(selected)
                yield selected
            finally:
                if self._selected_read is selected:
                    self._selected_read = None

    def _check_selected_read(self, selected: dict) -> imaplib.IMAP4_SSL:
        if (self._selected_read is not selected or selected["thread"] != threading.get_ident()
                or selected["connection"] is not self._conn or self._conn is None
                or selected["deadline"] != self._provider_deadline):
            raise IMAPError("Selected read scope changed")
        scope = self._projection_connection
        if scope is not None and (scope["thread"] != threading.get_ident()
                or scope["deadline"] != self._provider_deadline
                or scope["connection"] is not self._conn):
            raise IMAPError("Projection connection scope changed")
        if self._provider_deadline is not None:
            self._deadline_check()
        return self._conn

    def _scan_fetch_folder(self, folder: str, criteria_builder: Callable, validate_scan: Callable, validate_messages: Callable, *, deadline: float) -> tuple:
        with self._imap_lock:
            if self._provider_deadline is None or self._provider_deadline > deadline:
                raise IMAPError("Provider read scope unavailable")
            with self._selected_folder(folder, deadline=deadline) as selected:
                scan = self._scan_folder_selected(selected, criteria_builder)
                validate_scan(scan)
                self._check_selected_read(selected)
                messages, failed = self._fetch_messages_by_uid_selected(selected, scan.uids)
                validate_messages(scan, messages, failed)
                self._check_selected_read(selected)
                after = self.examine_folder(folder)
                return scan, messages, failed, after

    def examine_existing(self, folder, *, deadline):
        with self.provider_deadline(deadline):
            conn = self._ensure_connected()
            self._deadline_check()
            status, data = self._select_folder(conn, folder, readonly=True)
            if status != "OK" or not isinstance(data, list) or len(data) != 1:
                raise IMAPFolderError("Incomplete folder state")
            try:
                exists = int(data[0])
                _, values = conn.response("UIDVALIDITY")
                uidvalidity = int(values[0])
                _, values = conn.response("UIDNEXT")
                uidnext = int(values[0])
            except (ValueError, TypeError, IndexError):
                raise IMAPFolderError("Incomplete folder state") from None
            if uidvalidity <= 0 or uidnext <= 0 or exists < 0:
                raise IMAPFolderError("Incomplete folder state")
            return FolderState(folder, uidvalidity, uidnext, exists)

    def folder_headers(
        self, folder, *, deadline, max_messages=50000, max_bytes=32 * 1024 * 1024, uids=None, criteria=None, byte_budget=None, proof=False
    ):
        if max_messages is None:
            raise IMAPError("Invalid inventory limits")
        with self._folder_header_read(folder, deadline=deadline, max_messages=max_messages,
                max_bytes=max_bytes, uids=uids, criteria=criteria, byte_budget=byte_budget,
                proof=proof) as (_, read_selected):
            return read_selected()

    @contextmanager
    def _folder_header_read(
        self, folder, *, deadline, max_messages=50000, max_bytes=32 * 1024 * 1024, uids=None, criteria=None, byte_budget=None, proof=False
    ):
        with self.provider_deadline(deadline):
            if type(proof) is not bool:
                raise IMAPError("Invalid header proof mode")
            if (max_messages is not None and max_messages <= 0) or max_bytes <= 0:
                raise IMAPError("Invalid inventory limits")
            if byte_budget is not None:
                if (not isinstance(byte_budget, list) or len(byte_budget) != 1
                        or type(byte_budget[0]) is not int or byte_budget[0] <= 0):
                    raise IMAPError("Invalid aggregate header byte limit")
                max_bytes = min(max_bytes, byte_budget[0])
            if criteria is not None and (uids is not None or not isinstance(criteria, str)
                    or not criteria or len(criteria) > 16384 or not criteria.isascii()
                    or any(c in criteria for c in "\r\n\x00")):
                raise IMAPError("Invalid header search criteria")
            conn = self._ensure_connected()
            originals = {}
            wire_bytes = 0
            for method_name in ("read", "readline"):
                original = getattr(conn, method_name, None)
                if original is None:
                    continue
                originals[method_name] = original

                def bounded_read(*args, _original=original, **kwargs):
                    nonlocal wire_bytes
                    self._deadline_check()
                    if args and isinstance(args[0], int) and args[0] > max_bytes - wire_bytes:
                        raise IMAPError("Header inventory response exceeds byte limit")
                    data = _original(*args, **kwargs)
                    wire_bytes += len(data)
                    if wire_bytes > max_bytes:
                        raise IMAPError("Header inventory response exceeds byte limit")
                    return data

                setattr(conn, method_name, bounded_read)
            try:
                with self._selected_folder(folder, deadline=deadline) as selected:
                    before = selected["state"]
                    if selected["connection"] is not conn:
                        raise IMAPError("Header inventory connection changed")
                    if max_messages is None:
                        if uids is None:
                            raise IMAPError("Candidate header scope unavailable")
                        max_messages = max(1, before.exists)

                    def read_selected():
                        self._check_selected_read(selected)
                        if criteria is None and before.exists > max_messages:
                            raise IMAPError("Header inventory exceeds message limit")
                        if uids is None:
                            self._check_selected_read(selected)
                            status, data = conn.uid("SEARCH", None, "ALL" if criteria is None else criteria)
                            if (
                                status != "OK"
                                or not isinstance(data, list)
                                or len(data) != 1
                                or not isinstance(data[0], bytes)
                            ):
                                raise IMAPError("Incomplete header inventory search")
                            tokens = data[0].split()
                            if len(data[0]) > max_bytes or len(tokens) > max_messages:
                                raise IMAPError("Header inventory search exceeds limits")
                            if any(not token.isdigit() or int(token) <= 0 for token in tokens):
                                raise IMAPError("Malformed header inventory UID")
                            wanted = [int(token) for token in tokens]
                            if (
                                len(set(wanted)) != len(wanted)
                                or (criteria is None and len(wanted) != before.exists)
                                or len(wanted) > before.exists
                                or any(uid >= before.uidnext for uid in wanted)
                            ):
                                raise IMAPError("Header inventory UID set is incomplete")
                            search_bytes = len(data[0])
                        else:
                            wanted = list(uids)
                            if (
                                len(wanted) > 200
                                or any(
                                    type(uid) is not int or uid <= 0 or uid >= before.uidnext
                                    for uid in wanted
                                )
                                or len(set(wanted)) != len(wanted)
                            ):
                                raise IMAPError("Invalid candidate UID set")
                            search_bytes = 0
                        result = {}
                        payload_bytes = search_bytes
                        fields = "MESSAGE-ID FROM TO CC REFERENCES IN-REPLY-TO AUTO-SUBMITTED X-AUTOREPLY PRECEDENCE X-AUTO-RESPONSE-SUPPRESS"
                        if proof:
                            from zylch.email.pec import MARKER_HEADERS, detect_envelope

                            fields += " DATE REPLY-TO " + " ".join(MARKER_HEADERS)
                        for start in range(0, len(wanted), 200):
                            batch = set(wanted[start : start + 200])
                            self._check_selected_read(selected)
                            status, data = conn.uid(
                                "FETCH",
                                ",".join(map(str, sorted(batch))),
                                f"(UID FLAGS BODY.PEEK[HEADER.FIELDS ({fields})])",
                            )
                            if status != "OK" or not isinstance(data, list):
                                raise IMAPError("Incomplete header inventory fetch")
                            seen = set()
                            flag_data = {}
                            last_uid = None
                            for entry in data:
                                if isinstance(entry, bytes):
                                    uid = _parse_uid_from_prefix(entry)
                                    match = re.search(rb"\bFLAGS\s+\(([^)]*)\)", entry, re.I)
                                    uid = uid if uid is not None else last_uid
                                    if uid in batch and match is not None:
                                        flag_data[uid] = tuple(match.group(1).decode("ascii").split())
                                    elif entry.strip() != b")":
                                        raise IMAPError("Malformed header inventory fetch")
                                    continue
                                if (
                                    not isinstance(entry, tuple)
                                    or len(entry) != 2
                                    or not all(isinstance(part, bytes) for part in entry)
                                ):
                                    raise IMAPError("Malformed header inventory fetch")
                                prefix, payload = entry
                                uid = _parse_uid_from_prefix(prefix)
                                last_uid = uid
                                if (
                                    uid not in batch
                                    or uid in seen
                                    or b"BODY[HEADER.FIELDS" not in prefix.upper()
                                ):
                                    raise IMAPError("Unexpected header inventory UID or body")
                                payload_bytes += len(prefix) + len(payload)
                                if payload_bytes > max_bytes:
                                    raise IMAPError("Header inventory response exceeds byte limit")
                                parsed = email_lib.message_from_bytes(payload)
                                allowed = {field.lower() for field in fields.split()}
                                if (
                                    parsed.get_payload()
                                    or any(name.lower() not in allowed for name in parsed.keys())
                                    or any(len(parsed.get_all(name, [])) > 1 for name in allowed - {"reply-to"})
                                ):
                                    raise IMAPError("Unexpected or duplicate inventory header")
                                value = lambda name: " ".join(str(parsed.get(name, "")).split())
                                if not value("Message-ID"):
                                    raise IMAPError("Missing inventory message identity")
                                row = {
                                    "message_id": value("Message-ID"),
                                    "from_email": value("From"),
                                    "to": value("To"),
                                    "cc": value("Cc"),
                                    "references": header_ids(value("References")),
                                    "in_reply_to": header_ids(value("In-Reply-To")),
                                }
                                for field in (
                                    "Auto-Submitted",
                                    "X-Autoreply",
                                    "Precedence",
                                    "X-Auto-Response-Suppress",
                                ):
                                    row[field.lower().replace("-", "_")] = value(field)
                                if proof:
                                    marker = detect_envelope(parsed)
                                    row["date"] = value("Date")
                                    row["reply_to"] = ", ".join(str(item) for item in parsed.get_all("Reply-To", []))
                                    row["pec_markers"] = marker.to_markers() if marker else None
                                match = re.search(rb"\bFLAGS\s+\(([^)]*)\)", prefix, re.I)
                                if match is not None:
                                    flag_data[uid] = tuple(match.group(1).decode("ascii").split())
                                result[uid] = row
                                seen.add(uid)
                            if seen != batch or set(flag_data) != batch:
                                raise IMAPError("Header inventory fetch is incomplete")
                            for uid in batch:
                                result[uid]["flags"] = flag_data[uid]
                        self._check_selected_read(selected)
                        after = self.examine_existing(folder, deadline=deadline)
                        if after != before:
                            raise IMAPError("Folder changed during header inventory")
                        if byte_budget is not None:
                            byte_budget[0] -= max(wire_bytes, payload_bytes)
                        return result, after
                    yield before, read_selected
            finally:
                for method_name, original in originals.items():
                    setattr(conn, method_name, original)

    @_imap_serialized
    def connect(self) -> None:
        """Connect and authenticate to the IMAP server.

        Every step is bounded by `IMAP_CONNECT_TIMEOUT_SECONDS`; the
        socket is then relaxed to `IMAP_COMMAND_TIMEOUT_SECONDS` for the
        rest of its life, so a slow SEARCH is not mistaken for a dead
        server.

        Raises:
            IMAPError: The server did not complete the handshake or the
                login inside the deadline, or refused the credentials.
                `self._conn` is left None, so the next call retries from
                scratch rather than reusing a half-built connection.
        """
        logger.debug(
            f"[IMAP] Connecting to {self.imap_host}:{self.imap_port} "
            f"(timeout={IMAP_CONNECT_TIMEOUT_SECONDS}s)"
        )
        conn = None
        logging_in = False
        try:
            factory = imaplib.IMAP4_SSL
            if self._provider_diagnostic is not None:
                factory = provider_diagnostics.factory(factory, self, self._provider_diagnostic)
            if self._provider_deadline is not None:
                owner = self

                class BoundedIMAP(factory):
                    def _create_socket(inner, timeout):
                        addresses = owner._resolve_provider_addresses()
                        last_error = None
                        for family, kind, protocol, _, address in addresses:
                            sock = socket.socket(family, kind, protocol)
                            inner.sock = sock
                            owner._deadline_connection = inner
                            try:
                                sock.settimeout(owner._remaining_timeout(timeout))
                                sock.connect(tuple(address))
                                owner._deadline_check()
                                with provider_diagnostics.operation(owner, inner, "tls"):
                                    sock = inner.ssl_context.wrap_socket(
                                        sock, server_hostname=inner.host
                                    )
                                inner.sock = sock
                                owner._deadline_check()
                                return sock
                            except OSError as error:
                                sock.close()
                                last_error = error
                        raise last_error or IMAPError("IMAP provider connection failed")

                factory = BoundedIMAP
            conn = recording_factory(factory)(
                self.imap_host,
                self.imap_port,
                timeout=self._remaining_timeout(IMAP_CONNECT_TIMEOUT_SECONDS),
            )
            logging_in = True
            conn.login(self.email_addr, self.password)
            logging_in = False
            # Authenticated: give ordinary commands room to breathe.
            sock = getattr(conn, "sock", None)
            if sock is not None:
                sock.settimeout(self._remaining_timeout(IMAP_COMMAND_TIMEOUT_SECONDS))
        except OSError as e:
            # socket.timeout is an OSError subclass, as are refusals and
            # TLS/DNS failures. Never leave a half-built connection
            # behind: `_ensure_connected` would find a non-None `_conn`
            # and reconnect around it, leaking the socket.
            self._discard_connection(conn)
            raise IMAPError(
                _scrub_secret(
                    f"IMAP connect to {self.imap_host}:{self.imap_port} failed after "
                    f"{IMAP_CONNECT_TIMEOUT_SECONDS}s: {type(e).__name__}: {e}",
                    self.password,
                )
            ) from _safe_connect_cause(e, self.password)
        except Exception as e:
            self._discard_connection(conn)
            # Never the server's text here: it could echo the credential. The
            # cause preserves classification without retaining credential-bearing text.
            rejected = logging_in and isinstance(e, imaplib.IMAP4.error) and not isinstance(e, imaplib.IMAP4.abort)
            if rejected:
                rejected = not temporary_imap_response(e.args[0] if e.args else "")
            kind = IMAPLoginRefused if rejected else IMAPError
            raise kind(
                f"IMAP login for {self.email_addr} failed: {type(e).__name__}: "
                f"{_safe_login_error(e)}"
            ) from _safe_connect_cause(e, self.password)

        self._conn = conn
        logger.info(f"[IMAP] Connected as {self.email_addr}")

    def _discard_connection(self, conn) -> None:
        """Close a connection we are about to stop referencing."""
        if conn is None:
            return
        if self._conn is conn:
            self._conn = None
        try:
            conn.shutdown()
        except Exception as e:
            logger.debug("[IMAP] discarding failed connection: %s", type(e).__name__)
            sock = getattr(conn, "sock", None)
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass

    @_imap_serialized
    def disconnect(self, *, strict=False) -> None:
        """Disconnect from IMAP server."""
        if strict:
            conn = self._conn
            if conn is None:
                raise IncompleteProviderObservation("logout")
            try:
                # imaplib.logout returns on BYE, before the tagged response.
                conn.state = "LOGOUT"
                tag = conn._command("LOGOUT")
                while conn.tagged_commands[tag] is None:
                    conn._get_response()
                # The record includes all trailing bytes and the peer's EOF.
                while True:
                    self._deadline_check()
                    if not conn.readline():
                        break
                self._deadline_check()
                conn.shutdown()
            except Exception:
                self._discard_connection(conn)
                raise IncompleteProviderObservation("logout") from None
            finally:
                self._conn = self._deadline_connection = None
        elif self._conn:
            try:
                self._conn.logout()
            except Exception:
                self._discard_connection(self._conn)
            self._conn = None
        logger.debug("[IMAP] Disconnected")

    @_imap_serialized
    @contextmanager
    def projection_connection(self, deadline):
        if self._provider_deadline is None or self._provider_deadline != deadline or self._projection_connection is not None:
            raise IMAPError("Projection connection scope unavailable")
        self._deadline_check()
        self._projection_connection = {
            "thread": threading.get_ident(), "deadline": deadline,
            "connection": self._conn, "started": self._conn is not None,
        }
        try:
            yield self
            self._deadline_check()
        finally:
            self._projection_connection = None

    def _ensure_connected(self) -> imaplib.IMAP4_SSL:
        """Ensure IMAP connection is active.

        Reconnects if the connection was dropped.

        Returns:
            Active IMAP connection

        Raises:
            IMAPError: If a connection cannot be established inside
                `IMAP_CONNECT_TIMEOUT_SECONDS`.
        """
        scope = self._projection_connection
        if scope is not None:
            if scope["thread"] != threading.get_ident() or scope["deadline"] != self._provider_deadline:
                raise IMAPError("Projection connection scope changed")
            self._deadline_check()
            if scope["started"]:
                if self._conn is None or self._conn is not scope["connection"]:
                    raise IMAPError("Projection connection changed")
            else:
                scope["started"] = True
                self.connect()
                scope["connection"] = self._conn
            self._deadline_check()
            if self._conn is None:
                raise IMAPError("Projection connection unavailable")
            return self._conn
        if self._conn is None:
            self.connect()
            return self._conn
        try:
            self._conn.noop()
        except Exception:
            logger.debug("[IMAP] Connection lost, reconnecting")
            # Let go of the dead one first: `connect()` raising would
            # otherwise leave this stale object in place to be probed
            # again on every later call.
            dead, self._conn = self._conn, None
            self._discard_connection(dead)
            self.connect()
        return self._conn

    @_imap_serialized
    def fetch_emails(
        self,
        folder: str = "INBOX",
        since: Optional[datetime] = None,
        limit: int = 100,
    ) -> List[Dict[str, Any]]:
        """Fetch emails from a folder.

        Args:
            folder: IMAP folder name (default INBOX)
            since: Only fetch emails after this date
            limit: Max emails to fetch

        Returns:
            List of email dicts with: message_id, from_email,
            from_name, to_email, cc_email, subject, date,
            body_plain, body_html, thread_id, in_reply_to,
            references
        """
        conn = self._ensure_connected()

        logger.debug(f"[IMAP] fetch_emails(folder={folder}, " f"since={since}, limit={limit})")

        status, _ = self._select_folder(conn, folder, readonly=True)
        if status != "OK":
            logger.error(f"[IMAP] Cannot select folder {folder}")
            return []

        # Build IMAP search criteria
        if since:
            date_str = since.strftime("%d-%b-%Y")
            criteria = f'(SINCE "{date_str}")'
        else:
            criteria = "ALL"

        status, data = conn.search(None, criteria)
        if status != "OK" or not data[0]:
            logger.debug(f"[IMAP] No messages match criteria " f"{criteria}")
            return []

        msg_nums = data[0].split()
        # Take most recent (last N)
        msg_nums = msg_nums[-limit:]

        logger.debug(f"[IMAP] Found {len(msg_nums)} messages, " f"fetching...")

        results = []
        for num in msg_nums:
            try:
                parsed = self._fetch_one(conn, num)
                if parsed:
                    results.append(parsed)
            except Exception as e:
                logger.warning(f"[IMAP] Error fetching msg {num}: {e}")

        logger.info(f"[IMAP] fetch_emails -> {len(results)} emails " f"from {folder}")
        return results

    @_imap_serialized
    def _fetch_one(
        self,
        conn: imaplib.IMAP4_SSL,
        msg_num: bytes,
    ) -> Optional[Dict[str, Any]]:
        """Fetch and parse a single email by sequence number.

        Uses ``BODY.PEEK[]`` rather than ``RFC822``: the latter is
        defined to set the ``\\Seen`` flag. Read-only SELECT hides that
        today, but a peek fetch means the sync path can never mark a
        customer's mail as read even if a caller opens the folder
        read/write.

        Args:
            conn: Active IMAP connection
            msg_num: IMAP message sequence number

        Returns:
            Parsed email dict or None on error
        """
        status, data = conn.fetch(msg_num, "(BODY.PEEK[])")
        if status != "OK" or not data or not data[0]:
            logger.warning(f"[IMAP] fetch({msg_num!r}) -> status={status!r}, no data")
            return None

        entry = data[0]
        if not isinstance(entry, tuple) or len(entry) < 2:
            logger.warning(f"[IMAP] fetch({msg_num!r}) -> unexpected response shape")
            return None

        return _parse_message_bytes(entry[1])

    @_imap_serialized
    def _find_sent_folder(self) -> Optional[str]:
        """Find the Sent mail folder name (cached per session).

        Uses IMAP LIST to find the folder with \\Sent flag.
        Returns the name quoted for IMAP SELECT.
        Result is cached — IMAP LIST is only called once.
        """
        if self._sent_folder_resolved:
            return self._sent_folder

        result = self._find_sent_folder_uncached()
        self._sent_folder = result
        self._sent_folder_resolved = True
        return result

    @_imap_serialized
    def _find_sent_folder_uncached(self) -> Optional[str]:
        """Find the Sent mail folder (no cache)."""
        conn = self._ensure_connected()
        status, folders = conn.list()
        if status != "OK":
            return None

        for folder_line in folders:
            decoded = folder_line.decode(
                "utf-8",
                errors="replace",
            )
            if "\\Sent" in decoded:
                # Extract folder name (last quoted string)
                parts = decoded.rsplit('"', 2)
                if len(parts) >= 2:
                    name = parts[-2]
                    logger.debug(
                        f"[IMAP] Found Sent folder: {name}",
                    )
                    return f'"{name}"'

        # Fallback: try common names
        for name in (
            '"[Gmail]/Sent Mail"',
            "Sent",
            '"Sent Messages"',
            "INBOX.Sent",
        ):
            try:
                status, _ = self._select_folder(conn, name, readonly=True)
                if status == "OK":
                    logger.debug(
                        f"[IMAP] Sent folder fallback:" f" {name}",
                    )
                    return name
            except Exception:
                continue
        return None

    @_imap_serialized
    def find_archive_folder(self) -> Optional[str]:
        """Find the Archive/All-Mail folder name.

        Strategy:
          1. LIST and scan SPECIAL-USE flags: `\\All` (Gmail "All Mail",
             which is where Gmail's "Archive" button moves mail) wins
             over `\\Archive` (standard IMAP archive).
          2. Fallback to provider-specific common names.

        Returns the name quoted for IMAP SELECT/MOVE (so spaces and
        brackets work), or None if no archive-like folder is found.
        """
        conn = self._ensure_connected()
        status, folders = conn.list()
        if status != "OK":
            logger.warning("[IMAP] find_archive_folder: LIST failed")
            return None

        all_flag_name: Optional[str] = None
        archive_flag_name: Optional[str] = None

        for folder_line in folders:
            decoded = folder_line.decode("utf-8", errors="replace")
            # SPECIAL-USE flags show up in the flags segment before the
            # delimiter/name, e.g. `(\HasNoChildren \All) "/" "[Gmail]/All Mail"`.
            if "\\All" in decoded and all_flag_name is None:
                parts = decoded.rsplit('"', 2)
                if len(parts) >= 2:
                    all_flag_name = f'"{parts[-2]}"'
            if "\\Archive" in decoded and archive_flag_name is None:
                parts = decoded.rsplit('"', 2)
                if len(parts) >= 2:
                    archive_flag_name = f'"{parts[-2]}"'

        if all_flag_name:
            logger.debug(f"[IMAP] Archive folder (\\All): {all_flag_name}")
            return all_flag_name
        if archive_flag_name:
            logger.debug(f"[IMAP] Archive folder (\\Archive): {archive_flag_name}")
            return archive_flag_name

        # Fallbacks by convention.
        for name in (
            '"[Gmail]/All Mail"',
            "Archive",
            '"Archives"',
            "INBOX.Archive",
        ):
            try:
                status, _ = self._select_folder(conn, name, readonly=True)
                if status == "OK":
                    logger.debug(f"[IMAP] Archive folder fallback: {name}")
                    return name
            except Exception:
                continue

        logger.warning("[IMAP] No archive folder found")
        return None

    @_imap_serialized
    def move_message_by_message_id(
        self,
        message_id_header: str,
        dest_folder: str,
        source_folder: str = "INBOX",
    ) -> bool:
        """Move a single message (identified by its RFC 822 Message-ID)
        from `source_folder` to `dest_folder`.

        Uses IMAP UID SEARCH on the Message-ID header, then UID MOVE
        (preferred) or UID COPY+EXPUNGE as fallback for servers without
        RFC 6851 MOVE. Returns True iff at least one message was moved;
        returns False on protocol errors.

        Raises:
            IMAPMessageNotFound: the source folder holds no message with
                that Message-ID. Named, never a silent success (D3): the
                caller must not flag a row archived whose copy this
                mailbox never moved.

        `dest_folder` must already be IMAP-quoted if it contains spaces
        or brackets — use `find_archive_folder()` output directly.
        """
        if not message_id_header:
            logger.debug("[IMAP] move_message_by_message_id: empty message-id")
            return False

        conn = self._ensure_connected()

        # Open source folder read/write — MOVE/COPY require it.
        status, _ = self._select_folder(conn, source_folder, readonly=False)
        if status != "OK":
            logger.warning(f"[IMAP] move: cannot select {source_folder}")
            return False

        # UID SEARCH HEADER Message-ID "<...>". The header value must be
        # quoted. imaplib takes each token as a separate argument.
        try:
            status, data = conn.uid(
                "SEARCH",
                None,
                "HEADER",
                "Message-ID",
                message_id_header,
            )
        except Exception as e:
            raise IMAPSearchError(f"UID SEARCH in {source_folder} raised: {e}") from e

        if status != "OK":
            # A protocol failure is not "the message is not here".
            raise IMAPSearchError(f"UID SEARCH in {source_folder} -> status={status!r}")
        if not data or not data[0] or not data[0].split():
            raise IMAPMessageNotFound(
                f"message {message_id_header} not found in {source_folder} of {self.email_addr}"
            )

        uids = data[0].split()

        uid_set = b",".join(uids).decode("ascii")

        # Try UID MOVE first (RFC 6851).
        try:
            status, _ = conn.uid("MOVE", uid_set, dest_folder)
            if status == "OK":
                logger.debug(
                    f"[IMAP] MOVE uid={uid_set} src={source_folder} " f"dst={dest_folder} -> OK"
                )
                return True
            logger.debug(f"[IMAP] UID MOVE returned {status!r}, falling back to COPY+EXPUNGE")
        except Exception as e:
            logger.debug(f"[IMAP] UID MOVE not supported ({e}), falling back to COPY+EXPUNGE")

        # Fallback: COPY + STORE \Deleted + EXPUNGE.
        try:
            status, _ = conn.uid("COPY", uid_set, dest_folder)
            if status != "OK":
                logger.warning(f"[IMAP] UID COPY failed for uid={uid_set} -> {dest_folder}")
                return False
            conn.uid("STORE", uid_set, "+FLAGS", "(\\Deleted)")
            conn.expunge()
            logger.debug(
                f"[IMAP] COPY+EXPUNGE uid={uid_set} src={source_folder} dst={dest_folder} -> OK"
            )
            return True
        except Exception as e:
            logger.warning(f"[IMAP] COPY+EXPUNGE failed: {e}")
            return False

    @_imap_serialized
    def find_message_folder(self, message_id_header: str, folders: List[str]) -> Optional[str]:
        """The first of ``folders`` holding ``message_id_header``, or ``None``.

        Read-only SELECT plus ``UID SEARCH HEADER Message-ID``; a folder
        that cannot be selected is skipped, a SEARCH that answers non-OK
        is a protocol failure (``IMAPSearchError``), never "not here".
        """
        conn = self._ensure_connected()
        for folder in folders:
            try:
                status, _ = self._select_folder(conn, folder, readonly=True)
            except Exception as e:
                logger.debug(f"[IMAP] find_message_folder: select {folder} raised: {e}")
                continue
            if status != "OK":
                continue
            status, data = conn.uid("SEARCH", None, "HEADER", "Message-ID", message_id_header)
            if status != "OK":
                raise IMAPSearchError(f"UID SEARCH in {folder} -> status={status!r}")
            if data and data[0] and data[0].split():
                return folder
        return None

    @_imap_serialized
    def sync_folders(self) -> List[str]:
        """Folders the archive sync must scan, in scan order.

        INBOX first (cheapest, the common case), then Sent (so task
        detection sees our own replies), then the provider's
        Archive/All-Mail folder.

        The archive folder is not optional bonus coverage: on Gmail the
        "Archive" button only removes the INBOX label, so a message that
        is filtered or archived — by a human in Superhuman, or by the
        operator's own `emails.archive` — disappears from INBOX while
        still being live mail. Scanning INBOX+Sent only made such a
        message invisible to the archive forever.

        Returns:
            Ordered, de-duplicated list of IMAP folder names (quoted
            where the provider needs it). Never empty: INBOX always
            participates.
        """
        folders = ["INBOX"]
        seen = {"inbox"}

        for finder, label in (
            (self._find_sent_folder, "sent"),
            (self.find_archive_folder, "archive"),
        ):
            try:
                name = finder()
            except Exception as e:
                logger.error(f"[IMAP] sync_folders: {label} folder discovery failed: {e}")
                continue
            if not name:
                logger.warning(f"[IMAP] sync_folders: no {label} folder found")
                continue
            key = name.strip('"').lower()
            if key in seen:
                continue
            seen.add(key)
            folders.append(name)

        logger.info(f"[IMAP] sync_folders -> {folders}")
        return folders

    @_imap_serialized
    def examine_folder(self, folder: str) -> FolderState:
        """EXAMINE a folder read-only and report its UID state.

        Args:
            folder: IMAP folder name, quoted if it needs quoting.

        Returns:
            FolderState with UIDVALIDITY / UIDNEXT / EXISTS.

        Raises:
            IMAPFolderError: the folder could not be selected. NEVER
                returns a neutral value — "cannot open the folder" and
                "the folder is empty" must not be indistinguishable.
        """
        conn = self._ensure_connected()

        try:
            status, data = self._select_folder(conn, folder, readonly=True)
        except Exception as e:
            raise IMAPFolderError(f"EXAMINE {folder} raised: {e}") from e

        if status != "OK":
            raise IMAPFolderError(f"EXAMINE {folder} -> status={status!r} data={data!r}")

        exists = 0
        if data and data[0] not in (None, b"", ""):
            try:
                exists = int(data[0])
            except (TypeError, ValueError):
                exists = 0

        def _code(name: str, default: int) -> int:
            typ, values = conn.response(name)
            if not values or values[0] in (None, b"", ""):
                return default
            try:
                return int(values[0])
            except (TypeError, ValueError):
                return default

        uidvalidity = _code("UIDVALIDITY", 0)
        uidnext = _code("UIDNEXT", 0)

        if uidvalidity <= 0:
            # Without UIDVALIDITY the cursor has no anchor and stored
            # UIDs cannot be trusted. Refuse rather than sync blind.
            raise IMAPFolderError(f"EXAMINE {folder} returned no usable UIDVALIDITY")

        state = FolderState(
            name=folder,
            uidvalidity=uidvalidity,
            uidnext=uidnext,
            exists=exists,
        )
        logger.debug(
            f"[IMAP] examine_folder(folder={folder}) -> uidvalidity={uidvalidity} "
            f"uidnext={uidnext} exists={exists}"
        )
        return state

    @_imap_serialized
    def has_gmail_labels(self) -> bool:
        """Whether the server can search Gmail's labels.

        Asked on the authenticated connection: imaplib's own list is the one
        the server gave before login.

        Raises:
            IMAPError: the server did not answer. "Unknown" must not read as
                "no", or a sync would store Gmail's drafts as sent mail.
        """
        conn = self._ensure_connected()
        try:
            status, data = conn.capability()
        except Exception as e:
            raise IMAPError(f"CAPABILITY raised: {e}") from e
        if status != "OK" or not data or not all(isinstance(line, bytes) for line in data):
            raise IMAPError(f"CAPABILITY -> status={status!r} data={data!r}")
        return b"X-GM-EXT-1" in b" ".join(data).upper().split()

    @_imap_serialized
    def _uid_search_selected(self, folder: str, criteria: str) -> List[int]:
        """UID SEARCH in the ALREADY-selected folder.

        Raises:
            IMAPSearchError: on a non-OK status or an unparsable
                response. A failed search must never look like an empty
                mailbox — that is precisely how the old code let a
                broken scan advance the sync floor.
        """
        conn = self._ensure_connected()
        try:
            status, data = conn.uid("SEARCH", None, criteria)
        except Exception as e:
            raise IMAPSearchError(f"UID SEARCH {criteria!r} in {folder} raised: {e}") from e

        if status != "OK":
            raise IMAPSearchError(
                f"UID SEARCH {criteria!r} in {folder} -> status={status!r} data={data!r}"
            )

        if not data or data[0] in (None, b"", ""):
            logger.debug(f"[IMAP] UID SEARCH {criteria!r} in {folder} -> 0 uids")
            return []

        raw = data[0]
        if isinstance(raw, (bytes, bytearray)):
            tokens = bytes(raw).split()
        else:
            tokens = str(raw).split()

        uids: List[int] = []
        for token in tokens:
            try:
                uids.append(int(token))
            except (TypeError, ValueError):
                raise IMAPSearchError(
                    f"UID SEARCH {criteria!r} in {folder} returned non-numeric uid {token!r}"
                )

        uids.sort()
        logger.debug(f"[IMAP] UID SEARCH {criteria!r} in {folder} -> {len(uids)} uids")
        return uids

    @_imap_serialized
    def uid_search(self, folder: str, criteria: str) -> List[int]:
        """EXAMINE ``folder`` then UID SEARCH it. Raises on failure."""
        self.examine_folder(folder)
        return self._uid_search_selected(folder, criteria)

    @_imap_serialized
    def _fetch_message_ids_selected(
        self,
        folder: str,
        uids: Sequence[int],
        chunk_size: int = 200,
    ) -> Tuple[Dict[int, str], List[int]]:
        """Batched Message-ID header fetch in the ALREADY-selected folder.

        Returns:
            (uid -> Message-ID header value, list of UIDs we failed to
            resolve). The failure list is what blocks the sync cursor:
            a UID whose identity we could not establish must not be
            skipped over silently.
        """
        conn = self._ensure_connected()
        resolved: Dict[int, str] = {}
        failed: List[int] = []

        wanted = sorted(set(int(u) for u in uids))
        for start in range(0, len(wanted), chunk_size):
            chunk = wanted[start : start + chunk_size]
            uid_set = ",".join(str(u) for u in chunk)
            data: Any = []
            try:
                status, data = conn.uid(
                    "FETCH",
                    uid_set,
                    "(UID BODY.PEEK[HEADER.FIELDS (MESSAGE-ID)])",
                )
            except Exception as e:
                logger.error(
                    f"[IMAP] header FETCH raised for {len(chunk)} uids in {folder}: {e}",
                )
                status, data = "NO", []

            if status != "OK":
                logger.error(
                    f"[IMAP] header FETCH -> status={status!r} for {len(chunk)} uids in "
                    f"{folder}; retrying them one by one to isolate the bad uid(s)",
                )
                data = []

            for entry in data or []:
                if not isinstance(entry, tuple) or len(entry) < 2:
                    continue
                uid = _parse_uid_from_prefix(entry[0])
                if uid is None:
                    continue
                message_id = _extract_message_id_header(entry[1])
                resolved[uid] = message_id

            missing = [u for u in chunk if u not in resolved]
            for uid in missing:
                # One retry on its own — a single bad message must not
                # cost us the whole batch, and a UID that vanished
                # between SEARCH and FETCH (expunged by another client)
                # is a legitimate, loggable no-op rather than a failure.
                single = self._fetch_single_message_id(folder, uid)
                if single is None:
                    failed.append(uid)
                else:
                    resolved[uid] = single

        if failed:
            logger.error(
                f"[IMAP] {folder}: could not resolve Message-ID for {len(failed)} uid(s): "
                f"{failed} — the sync cursor will NOT advance past the lowest of them"
            )
        logger.debug(
            f"[IMAP] _fetch_message_ids_selected({folder}) -> {len(resolved)} resolved, "
            f"{len(failed)} failed"
        )
        return resolved, failed

    @_imap_serialized
    def _fetch_single_message_id(self, folder: str, uid: int) -> Optional[str]:
        """Retry a single UID's Message-ID fetch. None means 'failed'.

        An empty string is a valid answer: the message exists but has no
        Message-ID header. That is a data problem, not a fetch failure,
        and is handled by the caller.
        """
        conn = self._ensure_connected()
        try:
            status, data = conn.uid(
                "FETCH",
                str(uid),
                "(UID BODY.PEEK[HEADER.FIELDS (MESSAGE-ID)])",
            )
        except Exception as e:
            logger.warning(f"[IMAP] {folder}: single header FETCH uid={uid} raised: {e}")
            return None
        if status != "OK":
            logger.warning(f"[IMAP] {folder}: single header FETCH uid={uid} -> {status!r}")
            return None
        for entry in data or []:
            if isinstance(entry, tuple) and len(entry) >= 2:
                return _extract_message_id_header(entry[1])
        # No tuple in the response: on Gmail this is what an expunged
        # UID looks like. Nothing to ingest and nothing to block on.
        logger.warning(
            f"[IMAP] {folder}: uid={uid} returned no data (expunged since SEARCH?) — skipping"
        )
        return ""

    @_imap_serialized
    def scan_folder(
        self,
        folder: str,
        criteria_builder: Callable[[FolderState], str],
    ) -> "FolderScan":
        """One read-only pass over a folder: EXAMINE + UID SEARCH + IDs.

        Holds the folder selection for the whole pass so a sync tick
        costs one SELECT, one SEARCH and one batched header FETCH per
        folder.

        Args:
            folder: IMAP folder name (quoted if needed).
            criteria_builder: called with the FolderState that EXAMINE
                returned and must return raw IMAP SEARCH criteria, e.g.
                ``(OR UID 4711:* SINCE "25-Jul-2026")``. It is a callback
                rather than a plain string because the criteria depend on
                UIDVALIDITY — the caller has to see the folder's current
                UIDVALIDITY before it can decide whether its stored UID
                cursor is still meaningful — and doing that with a second
                EXAMINE would double the round trips on every tick.

        Returns:
            FolderScan with the folder state, the matching UIDs, the
            uid -> Message-ID map, and the UIDs that could not be
            resolved.

        Raises:
            IMAPFolderError, IMAPSearchError: never swallowed here.
        """
        with self._selected_folder(folder) as selected:
            return self._scan_folder_selected(selected, criteria_builder)

    def _scan_folder_selected(self, selected: dict, criteria_builder: Callable[[FolderState], str]) -> FolderScan:
        conn = self._check_selected_read(selected)
        state = selected["state"]
        folder = state.name
        criteria = criteria_builder(state)
        self._check_selected_read(selected)
        uids = self._uid_search_selected(folder, criteria)
        self._check_selected_read(selected)
        message_ids, failed = self._fetch_message_ids_selected(folder, uids)
        self._check_selected_read(selected)
        logger.info(
            f"[IMAP] scan_folder({folder}) criteria={criteria!r} -> {len(uids)} uid(s), "
            f"{len(message_ids)} resolved, {len(failed)} unresolved "
            f"(uidvalidity={state.uidvalidity}, uidnext={state.uidnext})"
        )
        return FolderScan(
            state=state,
            uids=uids,
            message_ids=message_ids,
            unresolved_uids=failed,
        )

    @_imap_serialized
    def fetch_messages_by_uid(
        self,
        folder: str,
        uids: Sequence[int],
    ) -> Tuple[Dict[int, Dict[str, Any]], List[int]]:
        """Fetch full messages by UID from ``folder`` (read-only, peek).

        Args:
            folder: IMAP folder name (quoted if needed).
            uids: UIDs to fetch.

        Returns:
            (uid -> parsed message dict, list of UIDs that failed).
            Failures are counted and returned, never silently dropped:
            the caller needs them to hold the sync cursor back.

        Raises:
            IMAPFolderError: the folder could not be examined.
        """
        wanted = sorted(set(int(u) for u in uids))
        if not wanted:
            return {}, []

        with self._selected_folder(folder, connect_after=True) as selected:
            return self._fetch_messages_by_uid_selected(selected, wanted)

    def _fetch_messages_by_uid_selected(self, selected: dict, uids: Sequence[int]) -> Tuple[Dict[int, Dict[str, Any]], List[int]]:
        conn = self._check_selected_read(selected)
        folder = selected["state"].name
        wanted = sorted(set(int(uid) for uid in uids))
        messages: Dict[int, Dict[str, Any]] = {}
        failed: List[int] = []

        for uid in wanted:
            self._check_selected_read(selected)
            try:
                status, data = conn.uid("FETCH", str(uid), "(UID BODY.PEEK[])")
            except Exception as e:
                logger.error(f"[IMAP] {folder}: FETCH uid={uid} raised: {e}")
                failed.append(uid)
                continue
            if status != "OK":
                logger.error(f"[IMAP] {folder}: FETCH uid={uid} -> status={status!r}")
                failed.append(uid)
                continue

            parsed = None
            for entry in data or []:
                if isinstance(entry, tuple) and len(entry) >= 2:
                    parsed = _parse_message_bytes(entry[1])
                    break
            if parsed is None:
                logger.error(f"[IMAP] {folder}: FETCH uid={uid} returned no message body")
                failed.append(uid)
                continue
            messages[uid] = parsed

        if failed:
            logger.error(
                f"[IMAP] {folder}: {len(failed)}/{len(wanted)} message fetch(es) FAILED: {failed}"
            )
        logger.info(
            f"[IMAP] fetch_messages_by_uid({folder}) -> {len(messages)}/{len(wanted)} fetched, "
            f"{len(failed)} failed"
        )
        return messages, failed

    @_imap_serialized
    def get_message(self, message_id: str, *, exact=False) -> Optional[Dict[str, Any]]:
        """Get a single message by Message-ID header.

        Searches INBOX and Sent folders.

        Args:
            message_id: RFC 5322 Message-ID value

        Returns:
            Parsed email dict or None
        """
        conn = self._ensure_connected()

        logger.debug(f"[IMAP] get_message(message_id={message_id})")

        # Search INBOX first, then Sent
        if exact:
            # Search by the readable identifier and prove the exact stored text before returning.
            wanted = first_identifier(message_id)
            if any(char in wanted for char in "\r\n\x00"):
                return None
            query = '(HEADER Message-ID "' + wanted.replace("\\", "\\\\").replace('"', '\\"') + '" NOT DRAFT)'
            for folder in self.sync_folders():
                scan = self.scan_folder(folder, lambda _: query)
                matches = [uid for uid, value in scan.message_ids.items() if value == message_id]
                if scan.unresolved_uids or len(matches) > 1:
                    return None
                if matches:
                    values, failed = self.fetch_messages_by_uid(folder, matches)
                    value = values.get(matches[0])
                    return value if not failed and value and value["message_id"] == message_id else None
            return None

        folders = ["INBOX"]
        sent = self._find_sent_folder()
        if sent:
            folders.append(sent)
        for folder in folders:
            try:
                self._select_folder(conn, folder, readonly=True)
            except Exception:
                continue
            status, data = conn.search(None, f'(HEADER Message-ID "{message_id}")')
            if status == "OK" and data[0]:
                return self._fetch_one(conn, data[0].split()[-1])

        logger.debug(f"[IMAP] Message not found: {message_id}")
        return None

    @_imap_serialized
    def fetch_attachments(
        self,
        message_id: str,
        save_dir: str = "/tmp/zylch/attachments",
    ) -> List[Dict[str, str]]:
        """Download attachments from an email.

        Args:
            message_id: RFC 5322 Message-ID value
            save_dir: Directory to save files

        Returns:
            List of {"filename", "content_type", "path"}
        """
        conn = self._ensure_connected()

        # Search across folders, not just INBOX. On Gmail an *archived*
        # message lives only in "[Gmail]/All Mail" (the Archive button just
        # removes the INBOX label), and a message the user sent lives in
        # Sent — INBOX-only meant attachments on archived/sent mail came
        # back as "no attachments found" even though the file is right
        # there. INBOX first (cheapest, the common case), then archive,
        # then Sent; stop at the first folder that has the message.
        folders = ["INBOX"]
        archive = self.find_archive_folder()
        if archive and archive not in folders:
            folders.append(archive)
        sent = self._find_sent_folder()
        if sent and sent not in folders:
            folders.append(sent)

        def candidates():
            # Prefer the usual folders; discover all selectable folders only
            # when those do not hold this exact message.
            yield from folders
            status, listed = conn.list()
            if status != "OK":
                raise IMAPError("Attachment lookup failed: cannot list IMAP folders")
            seen = {f.strip('"') for f in folders}
            for entry in listed or []:
                if not isinstance(entry, bytes):
                    raise IMAPError("Attachment lookup failed: unsupported IMAP folder listing")
                match = re.match(rb'\(([^)]*)\) (?:"(?:[^"\\]|\\.)*"|NIL) (.+)$', entry)
                if not match:
                    raise IMAPError("Attachment lookup failed: malformed IMAP folder listing")
                if b"\\noselect" in match.group(1).lower():
                    continue
                folder = match.group(2).decode("utf-8")
                key = folder.strip('"')
                if key not in seen:
                    seen.add(key)
                    yield folder

        lookup_failed = False
        msg = None
        for folder in candidates():
            try:
                status, _ = self._select_folder(conn, folder, readonly=True)
                if status != "OK":
                    lookup_failed = True
                    continue
                status, data = conn.uid(
                    "SEARCH", None,
                    f'(HEADER Message-ID "{message_id}")',
                )
                if status != "OK":
                    lookup_failed = True
                    continue
                if not data or not data[0]:
                    continue
                # PEEK preserves the unread state, including on providers
                # that do not enforce EXAMINE's read-only semantics.
                status, fetched = conn.uid("FETCH", data[0].split()[-1], "(BODY.PEEK[])")
                bodies = [
                    item[1] for item in (fetched or [])
                    if isinstance(item, tuple) and len(item) > 1 and isinstance(item[1], bytes)
                ]
                if status != "OK" or not bodies:
                    raise IMAPError("Attachment lookup failed: message body unavailable")
                msg = email_lib.message_from_bytes(bodies[0])
                if str(msg.get("Message-ID", "")).strip() != message_id.strip():
                    raise IMAPError("Attachment lookup failed: fetched message identity mismatch")
                break
            except IMAPError:
                raise
            except Exception:
                lookup_failed = True
                continue

        if msg is not None:
            # File errors must reach the caller; do not reinterpret a failed
            # write as another folder-search failure.
            return save_attachments(msg, save_dir)
        if lookup_failed:
            raise IMAPError("Attachment lookup incomplete; attachment presence not verified")
        raise IMAPError("Message not found in selectable IMAP folders; attachments not checked")

    @_imap_serialized
    def get_batch(
        self,
        message_ids: List[str],
        format: str = "full",
    ) -> List[Dict[str, Any]]:
        """Get multiple messages by Message-ID headers.

        Provides interface compatibility with GmailClient.

        Args:
            message_ids: List of Message-ID values
            format: Ignored (kept for API compat)

        Returns:
            List of parsed email dicts
        """
        logger.debug(f"[IMAP] get_batch(count={len(message_ids)})")
        results = []
        for mid in message_ids:
            msg = self.get_message(mid)
            if msg:
                results.append(msg)
        logger.info(f"[IMAP] get_batch -> {len(results)}" f"/{len(message_ids)} fetched")
        return results

    @_imap_serialized
    def search(
        self,
        query: str,
        folder: str = "INBOX",
        limit: int = 20,
    ) -> List[Dict[str, Any]]:
        """Search emails by keyword.

        Uses IMAP SEARCH TEXT command for server-side search.

        Args:
            query: Search keywords
            folder: IMAP folder to search
            limit: Max results

        Returns:
            List of matching email dicts
        """
        conn = self._ensure_connected()

        logger.debug(f"[IMAP] search(query={query}, " f"folder={folder}, limit={limit})")

        self._select_folder(conn, folder, readonly=True)

        # Build IMAP search criteria from query
        imap_criteria = self._gmail_query_to_imap(query)

        status, data = conn.search(None, imap_criteria)
        if status != "OK" or not data[0]:
            logger.debug(f"[IMAP] No search results for: {query}")
            return []

        msg_nums = data[0].split()[-limit:]

        results = []
        for num in msg_nums:
            try:
                parsed = self._fetch_one(conn, num)
                if parsed:
                    results.append(parsed)
            except Exception as e:
                logger.warning(f"[IMAP] Error fetching search " f"result {num}: {e}")

        logger.info(f"[IMAP] search -> {len(results)} results " f"for '{query}'")
        return results

    @_imap_serialized
    def search_messages(
        self,
        query: str,
        max_results: int = 50,
    ) -> List[Dict[str, Any]]:
        """Search messages (GmailClient-compatible interface).

        Args:
            query: Gmail-style search query
            max_results: Maximum results

        Returns:
            List of email dicts
        """
        return self.search(query=query, limit=max_results)

    def prepare_message(self, to, subject, body, cc=None, bcc=None, in_reply_to=None, references=None, attachment_paths=None):
        cc_list = [a.strip() for a in (cc or []) if a and a.strip()]
        bcc_list = [a.strip() for a in (bcc or []) if a and a.strip()]
        # Last gate before the wire: a draft persisted before this check
        # existed, or written by any other path, must still not put a
        # non-`msg-id` on the header. See `zylch/utils/msgid.py`.
        in_reply_to = clean_message_id(in_reply_to)
        references = clean_references(references)

        logger.debug(
            f"[SMTP] send(to={to}, subject={subject},"
            f" cc={len(cc_list)}, bcc={len(bcc_list)},"
            f" attachments={len(attachment_paths or [])})"
        )

        has_attachments = bool(attachment_paths)
        msg: Any
        if has_attachments:
            msg = EmailMessage()
            msg.set_content(body)
        else:
            msg = MIMEText(body, "plain", "utf-8")

        msg["From"] = self.email_addr
        msg["To"] = to
        msg["Subject"] = subject
        msg["Date"] = formatdate(localtime=True)
        msg["Message-ID"] = make_msgid(domain=self.email_addr.split("@")[1])

        if cc_list:
            # Cc header is visible to all recipients.
            msg["Cc"] = ", ".join(cc_list)
        # NOTE: NEVER set a Bcc header. Bcc is implicit and must only be
        # delivered via the SMTP envelope (to_addrs below).
        if in_reply_to:
            msg["In-Reply-To"] = in_reply_to
        if references:
            msg["References"] = references

        from zylch.services.operator_reply_origin import automatic

        if automatic(self.email_addr, in_reply_to, references):
            msg['Auto-Submitted'] = 'auto-replied'

        if has_attachments:
            for path in attachment_paths or []:
                if not os.path.isfile(path):
                    raise FileNotFoundError(f"Attachment not found: {path}")
                ctype, _ = mimetypes.guess_type(path)
                if ctype is None:
                    maintype, subtype = "application", "octet-stream"
                else:
                    maintype, subtype = ctype.split("/", 1)
                refuse_live_database(path)
                with open(path, "rb") as fh:
                    data = fh.read()
                msg.add_attachment(
                    data,
                    maintype=maintype,
                    subtype=subtype,
                    filename=os.path.basename(path),
                )

        # Collect all recipients for the SMTP envelope. BCC recipients
        # must be included here so SMTP delivers to them, but we already
        # omitted the Bcc header above so they remain invisible to
        # To/Cc recipients.
        recipients = [addr.strip() for addr in to.split(",") if addr.strip()]
        recipients.extend(cc_list)
        recipients.extend(bcc_list)

        return msg, recipients

    def send(
        self,
        to: str,
        subject: str,
        body: str,
        cc: Optional[List[str]] = None,
        bcc: Optional[List[str]] = None,
        in_reply_to: Optional[str] = None,
        references: Optional[str] = None,
        attachment_paths: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """Send email via SMTP.

        Args:
            to: Recipient email address (or comma-separated list).
            subject: Email subject.
            body: Plain text body.
            cc: Optional list of CC email addresses. Added to the Cc
                header and to the SMTP recipient list.
            bcc: Optional list of BCC email addresses. Added to the
                SMTP recipient list but NOT to any header (Bcc is
                invisible to other recipients).
            in_reply_to: Message-ID for reply threading.
            references: References header for threading.
            attachment_paths: Optional list of local file paths to attach.
                When present, the message is built as a multipart using
                ``email.message.EmailMessage``; when absent, legacy
                ``MIMEText`` is used for backwards compatibility.

        Returns:
            Dict with message_id of sent email.
        """
        msg, recipients = self.prepare_message(to, subject, body, cc, bcc, in_reply_to, references, attachment_paths)
        from zylch.services.exact_operator_send_context import transport_message, wire_started
        msg = transport_message(msg, self.email_addr, recipients)
        has_attachments = bool(attachment_paths)

        # Bounded on purpose, and per socket operation. Unbounded, one
        # stalled send outlives the window after which its draft becomes
        # claimable again (`storage.send_claim_window_minutes`, computed
        # from this deadline and from the number of recipients gathered
        # just above) and the same mail goes out twice.
        smtp_timeout = _smtp_timeout_seconds()
        try:
            with smtplib.SMTP(self.smtp_host, self.smtp_port, timeout=smtp_timeout) as smtp:
                smtp.ehlo()
                smtp.starttls()
                smtp.ehlo()
                smtp.login(self.email_addr, self.password)
                msg.policy = threading_policy(msg.policy)
                wire_started()
                if has_attachments:
                    # EmailMessage: use send_message so envelope headers are
                    # handled consistently with multipart payloads.
                    smtp.send_message(msg, self.email_addr, recipients)
                else:
                    smtp.sendmail(
                        self.email_addr,
                        recipients,
                        msg.as_string(),
                    )

            sent_id = msg["Message-ID"]
            logger.info(f"[SMTP] Email sent to {to}: {subject} " f"(id={sent_id})")
            return {"id": sent_id, "status": "sent"}

        except Exception as e:
            logger.error(f"[SMTP] Failed to send: {e}")
            raise

    def send_message(
        self,
        to: str,
        subject: str,
        body: str,
        from_email: Optional[str] = None,
        cc: Optional[List[str]] = None,
        bcc: Optional[List[str]] = None,
        in_reply_to: Optional[str] = None,
        references: Optional[str] = None,
        thread_id: Optional[str] = None,
        attachment_paths: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """Send email (GmailClient-compatible interface).

        Args:
            to: Recipient email.
            subject: Email subject.
            body: Email body.
            from_email: Ignored (uses self.email_addr).
            cc: Optional list of CC recipients. Appears in the Cc
                header and in the SMTP envelope.
            bcc: Optional list of BCC recipients. Added to the SMTP
                envelope ONLY — no Bcc header is emitted.
            in_reply_to: Message-ID for threading.
            references: References header for threading.
            thread_id: Ignored (IMAP uses Message-ID refs).
            attachment_paths: Local file paths to attach.

        Returns:
            Dict with sent message info.
        """
        result = self.send(
            to=to,
            subject=subject,
            body=body,
            cc=cc,
            bcc=bcc,
            in_reply_to=in_reply_to,
            references=references,
            attachment_paths=attachment_paths,
        )
        return result

    def _gmail_query_to_imap(self, query: str) -> str:
        """Convert Gmail-style query to IMAP SEARCH criteria.

        Supports:
        - after:YYYY/MM/DD -> SINCE DD-Mon-YYYY
        - from:addr -> FROM addr
        - to:addr -> TO addr
        - OR operator -> OR (...)
        - bare text -> TEXT "..."

        Args:
            query: Gmail-style search query

        Returns:
            IMAP SEARCH criteria string
        """
        import re

        if not query or not query.strip():
            return "ALL"

        parts = []
        remaining = query.strip()

        # Extract after: date
        after_match = re.search(r"after:(\d{4})/(\d{2})/(\d{2})", remaining)
        if after_match:
            y, m, d = after_match.groups()
            dt = datetime(int(y), int(m), int(d))
            imap_date = dt.strftime("%d-%b-%Y")
            parts.append(f'SINCE "{imap_date}"')
            remaining = remaining[: after_match.start()] + remaining[after_match.end() :]

        # Extract from: and to: directives
        for directive in ("from", "to"):
            pattern = rf"{directive}:(\S+)"
            match = re.search(pattern, remaining)
            if match:
                value = match.group(1)
                imap_key = directive.upper()
                parts.append(f'{imap_key} "{value}"')
                remaining = remaining[: match.start()] + remaining[match.end() :]

        # Handle OR operator for remaining text
        remaining = remaining.strip()
        if remaining:
            # Check for "X OR Y" pattern
            or_match = re.match(r"(.+?)\s+OR\s+(.+)", remaining)
            if or_match:
                left = or_match.group(1).strip()
                right = or_match.group(2).strip()
                parts.append(f'OR TEXT "{left}" TEXT "{right}"')
            elif remaining:
                parts.append(f'TEXT "{remaining}"')

        if not parts:
            return "ALL"

        # IMAP search: multiple criteria are ANDed
        result = " ".join(parts)
        logger.debug(f"[IMAP] Query '{query}' -> IMAP '{result}'")
        return result
