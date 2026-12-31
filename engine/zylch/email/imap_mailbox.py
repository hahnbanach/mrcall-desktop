"""Mailbox drafts over the platform's existing app-password IMAP/SMTP path."""

from __future__ import annotations

from contextlib import nullcontext
from email import policy
from email.parser import BytesParser
import hashlib
import json
import re
import time
from typing import Any

from zylch.utils.msgid import imap_or, imap_thread_terms, is_message_id, read_identifiers, read_threading
from zylch.services.exact_draft_delivery import EvidenceRefusal
from zylch.services.exact_draft_retirement_imap import RetirementMailbox

from .imap_mailbox_protocol import IMAPProtocol, _quote, _rfc_id
from .mailbox_errors import IncompleteProviderObservation, MailboxProviderError, MailboxSourceMissing
from .imap_client import IMAPLoginRefused, temporary_imap_response


def provider_binding(owner: str, mailbox_id: str, host: str, port: int) -> str:
    material = [owner.strip().lower(), mailbox_id, str(host).lower(), int(port)]
    return hashlib.sha256(json.dumps(material, separators=(",", ":")).encode()).hexdigest()


def _mime_signature(raw: bytes, *, sending: bool = False):
    message = BytesParser(policy=policy.default).parsebytes(raw)
    ignored = {"message-id", "date"} if sending else set()
    headers = sorted((name.lower(), " ".join(read_threading(value).split()) if name.lower() in ("in-reply-to", "references") else str(value))
                     for name, value in message.items()
                     if name.lower() not in ignored and not name.lower().startswith("received")
                     and name.lower() not in {"return-path", "delivered-to", "x-received"})
    parts = [(part.get_content_type(), part.get_content_disposition(), part.get_filename(),
              str(part.get("Content-ID") or ""), None if part.is_multipart() else part.get_payload(decode=True))
             for part in message.walk()]
    return headers, parts


class IMAPMailbox(IMAPProtocol):
    """Exact current-message handles, one APPEND/DATA and recoverable UID MOVE."""

    def __init__(self, owner: str, *, client=None, mailbox_id: str | None = None, deadline=None) -> None:
        self.owner = owner.strip().lower()
        self.client = None
        self.folder = None
        self._closed = False
        self._require_clean_close = False
        self._absence = None
        self._deadline = deadline if deadline is not None else time.monotonic() + 120
        self._bounded_read = deadline is not None
        self._scope = None
        try:
            if client is None:
                from . import mailboxes

                mailbox = mailboxes.primary(self.owner)
                if mailbox is None or mailbox.address.strip().lower() != self.owner:
                    raise MailboxProviderError("mailbox_unavailable", non_dispatch=True)
                mailbox_id = mailbox.id
                client = mailboxes.build_imap_client(mailbox)
            if (str(client.email_addr).strip().lower() != self.owner or not mailbox_id):
                raise MailboxProviderError("mailbox_owner_mismatch", non_dispatch=True)
            self.client = client
            self.binding = provider_binding(self.owner, mailbox_id, client.imap_host, client.imap_port)
            self._scope = client.provider_deadline(self._deadline) if hasattr(client, "provider_deadline") else nullcontext()
            self._scope.__enter__()
            self.conn = client._ensure_connected()
            # imaplib caches its greeting-time capabilities before LOGIN.
            # Extensions enabled after authentication require a fresh command.
            self.capabilities = self._authenticated_capabilities()
            self.gmail_extensions = "X-GM-EXT-1" in self.capabilities
            self.can_move = "MOVE" in self.capabilities
        except IMAPLoginRefused:
            try:
                self.close()
            finally:
                raise MailboxProviderError("imap_login_refused" if self._bounded_read else "mailbox_connection_unavailable",
                                           non_dispatch=True) from None
        except MailboxProviderError:
            self.close()
            raise
        except Exception:
            self.close()
            raise MailboxProviderError("mailbox_connection_unavailable", non_dispatch=True) from None

    def _authenticated_capabilities(self) -> frozenset[str]:
        # LOGIN can leave an unsolicited CAPABILITY in this local response
        # buffer. Bind the observation to the command we issue now.
        self.conn.untagged_responses.pop("CAPABILITY", None)
        try:
            response = self._call("capability")
        except MailboxProviderError:
            raise MailboxProviderError("imap_capability_unavailable", non_dispatch=True) from None
        if not isinstance(response, tuple) or len(response) != 2:
            raise MailboxProviderError("imap_capability_incomplete", non_dispatch=True)
        status, data = response
        if status != "OK":
            raise MailboxProviderError("imap_capability_unavailable", non_dispatch=True)
        if (not isinstance(data, list) or len(data) != 1 or not isinstance(data[0], bytes)
                or not 0 < len(data[0]) <= 65536):
            raise MailboxProviderError("imap_capability_incomplete", non_dispatch=True)
        tokens = data[0].split(b" ")
        # CAPABILITY values are protocol atoms, never quoted strings or MIME.
        if (len(tokens) > 1024 or any(not token or any(
                byte < 33 or byte > 126 or byte in b'(){%*"\\]'
                for byte in token) for token in tokens)):
            raise MailboxProviderError("imap_capability_incomplete", non_dispatch=True)
        capabilities = frozenset(token.decode("ascii").upper() for token in tokens)
        if not {"IMAP4REV1", "IMAP4REV2"}.intersection(capabilities):
            raise MailboxProviderError("imap_capability_incomplete", non_dispatch=True)
        return capabilities

    def require_clean_close(self) -> None:
        self._require_clean_close = True

    def close(self) -> None:
        if self._closed:
            if self._require_clean_close:
                raise IncompleteProviderObservation("logout")
            return
        self._closed = True
        strict = self._require_clean_close
        record = getattr(self.conn, "absence_record", None) if strict else None
        try:
            if strict:
                self._check()
                if (record is None or self._absence is None
                        or getattr(self.client, "_conn", None) is not self.conn):
                    raise IncompleteProviderObservation("sequence")
                # Keep the existing provider deadline active through LOGOUT.
                self.client.disconnect(strict=True)
            elif self._bounded_read and self.client is not None and hasattr(self.client, "_abort_provider"):
                self.client._abort_provider()
        finally:
            try:
                if self._scope is not None:
                    scope, self._scope = self._scope, None
                    scope.__exit__(None, None, None)
            except Exception:
                raise MailboxProviderError("imap_observation_unavailable") from None
            finally:
                if self.client is not None and (not strict or getattr(self.client, "_conn", self.conn) is not None):
                    self.client.disconnect()
        if strict:
            try:
                self._check()
                record.validate(self.gmail_extensions, *self._absence)
                self._check()
            finally:
                self.conn.absence_record = self._absence = None

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.close()

    @staticmethod
    def _current(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [row for row in rows
                if not {"SENT", "TRASH"}.intersection(row["labels"]) and "\\Deleted" not in row["flags"]]

    def list_drafts(self) -> list[dict[str, Any]]:
        return self._current(self._inventory("Drafts"))

    def draft_headers(self, *, partial=False) -> list[dict[str, Any]]:
        """Every current draft as ``id`` and ``headers``, for a caller that needs no body."""
        rows = self._current(self._headers("Drafts", partial=partial))
        if rows and not any(row["headers"] or row.get("header_fetch_ok") for row in rows):
            raise MailboxProviderError("imap_inventory_incomplete")
        return rows

    def get_draft(self, draft_id: str) -> dict[str, Any] | None:
        return self._draft(draft_id)

    def find_drafts(self, message_id: str) -> list[dict[str, Any]]:
        wanted = _rfc_id(message_id)
        return [row for row in self._current(self._inventory("Drafts", "HEADER", "Message-ID", _quote(wanted)))
                if self._header(row["raw"], "Message-ID") == wanted]

    def sent(self, message_id: str) -> list[dict[str, Any]]:
        wanted = _rfc_id(message_id)
        return [row for row in self._inventory("Sent", "HEADER", "Message-ID", _quote(wanted))
                if self._header(row["raw"], "Message-ID") == wanted]

    def thread_for_message(self, message_id: str) -> None:
        _rfc_id(message_id)
        # IMAP threading is conveyed in MIME In-Reply-To/References, not an API
        # container parameter. Source authority is checked by the service.
        return None

    def _missing_source(self, rows, wanted):
        from zylch.services.task_assignment_mail import Ancestry

        if not is_message_id(wanted):
            raise MailboxProviderError("imap_source_inventory_incomplete")
        try:
            candidates = []
            for row in rows:
                mid = row["identity"]["rfc_message_id"]
                if not is_message_id(mid):
                    raise ValueError
                candidate = {"message_id_header": mid}
                raw = row["raw"]
                boundary = re.search(rb"\r?\n\r?\n", raw)
                header_block = raw[:boundary.end()] if boundary else raw
                header_block.decode("utf-8")
                if (not header_block.endswith(b"\n")
                        or re.search(rb"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]|\r(?!\n)", header_block)
                        or b"\r\n" in header_block and re.search(rb"(?<!\r)\n", header_block)):
                    raise ValueError
                message = BytesParser(policy=policy.default).parsebytes(raw, headersonly=True)
                if message.defects or any(getattr(header, "defects", ()) for header in message.values()):
                    raise ValueError
                seen = set()
                for name, value in message.raw_items():
                    name = name.lower()
                    threading = name in {"in-reply-to", "references"}
                    if name in seen and (threading or policy.default.header_max_count(name) == 1):
                        raise ValueError
                    seen.add(name)
                    if threading:
                        identifiers = re.split(r"[ \t\r\n]+|(?<=>)(?=<)", value.strip(" \t\r\n"))
                        if not all(is_message_id(item) for item in identifiers):
                            raise ValueError
                        candidate[name.replace("-", "_")] = " ".join(identifiers)
                candidates.append(candidate)
            ancestry = Ancestry(wanted, candidates, deadline=self._deadline)
            for candidate in candidates:
                ancestry.lineage(candidate)
        except Exception:
            raise MailboxProviderError("imap_source_inventory_incomplete") from None
        self._absence = wanted, rows
        raise MailboxSourceMissing(wanted, self.binding)

    def conversation(self, message_id: str) -> list[dict[str, Any]]:
        wanted = _rfc_id(message_id)
        quote = _quote(wanted)
        if self.gmail_extensions:
            candidates = self._inventory("All", "HEADER", "Message-ID", quote)
            source = [row for row in candidates
                      if self._header(row["raw"], "Message-ID") == wanted]
            if not source:
                self._missing_source(candidates, wanted)
            if getattr(self.conn, "absence_record", None) is not None:
                self.conn.absence_record = None
            if len(source) != 1:
                raise MailboxProviderError("imap_source_inventory_incomplete")
            rows = self._inventory("All", "X-GM-THRID", source[0]["thread_id"])
            if (any(row["thread_id"] != source[0]["thread_id"] for row in rows)
                    or sum(self._header(row["raw"], "Message-ID") == wanted for row in rows) != 1):
                raise MailboxProviderError("imap_source_inventory_incomplete")
            return rows
        criteria = imap_or(imap_thread_terms(wanted))
        rows = self._inventory("All", criteria)
        selected = []
        for row in rows:
            message = BytesParser(policy=policy.default).parsebytes(row["raw"], headersonly=True)
            refs = read_identifiers(message.get("References")) + read_identifiers(message.get("In-Reply-To"))
            if self._header(row["raw"], "Message-ID") == wanted or wanted in refs:
                selected.append(row)
        count = sum(self._header(row["raw"], "Message-ID") == wanted for row in selected)
        if count == 0:
            self._missing_source(rows, wanted)
        if getattr(self.conn, "absence_record", None) is not None:
            self.conn.absence_record = None
        if count != 1:
            raise MailboxProviderError("imap_source_inventory_incomplete")
        return selected

    def _append_deadline(self):
        """A bounded preparation is over; APPEND and its verification get their usual budget."""
        if not self._bounded_read:
            return
        scope, self._scope = self._scope, None
        try:
            scope.__exit__(None, None, None)
            if getattr(self.client, "_conn", self.conn) is not self.conn:
                raise MailboxProviderError("imap_provider_unavailable")
            self._deadline = time.monotonic() + 120
            scope = self.client.provider_deadline(self._deadline) if hasattr(self.client, "provider_deadline") else nullcontext()
            scope.__enter__()
            self._scope = scope
            self._bounded_read = False
        except Exception:
            raise MailboxProviderError("imap_observation_unavailable", non_dispatch=True) from None

    def create_draft(self, raw: bytes, thread_id=None) -> dict[str, Any]:
        if not isinstance(raw, bytes) or not raw or len(raw) > self.MAX_MESSAGE_BYTES:
            raise MailboxProviderError("mailbox_message_invalid", non_dispatch=True)
        message_id = _rfc_id(self._header(raw, "Message-ID"))
        try:
            self._select("Drafts")
            # An existing identity is never an invitation to APPEND another copy.
            if self.find_drafts(message_id):
                raise MailboxProviderError("imap_message_id_already_exists", non_dispatch=True)
            self._select("Drafts")
            self.conn.untagged_responses.pop("APPENDUID", None)
            self._append_deadline()
        except MailboxProviderError as error:
            error.before_append = True  # No APPEND has been attempted.
            raise
        status, data = self._call("append", self.folder, "(\\Draft)", None, raw)
        if status != "OK":
            error = MailboxProviderError("imap_append_refused", non_dispatch=True)
            # Only a complete tagged NO with a temporary response code proves a retryable rejection.
            error.temporary_rejection = (status == "NO" and isinstance(data, list) and len(data) == 1
                                         and temporary_imap_response(data[0]))
            raise error
        append_responses = list(data or []) + list(self.conn.untagged_responses.get("APPENDUID", []))
        found = self.find_drafts(message_id)
        if len(found) != 1:
            raise MailboxProviderError("imap_append_unconfirmed")
        if _mime_signature(found[0]["raw"]) != _mime_signature(raw):
            raise MailboxProviderError("imap_append_readback_differs")
        mappings = []
        for item in append_responses:
            if isinstance(item, bytes):
                match = re.search(rb"(?:APPENDUID )?(\d+) (\d+)(?=\]|$)", item)
                if b"APPENDUID" in item and not match:
                    raise MailboxProviderError("imap_appenduid_invalid")
                if match:
                    mappings.append(tuple(value.decode() for value in match.groups()))
        expected = (found[0]["identity"]["uidvalidity"], found[0]["identity"]["uid"])
        if mappings and set(mappings) != {expected}:
            raise MailboxProviderError("imap_appenduid_mismatch")
        return found[0]

    def update_draft(self, draft_id: str, raw: bytes, thread_id=None, *, expected_identity=None) -> dict[str, Any]:
        if not isinstance(raw, bytes) or not raw or len(raw) > self.MAX_MESSAGE_BYTES:
            raise MailboxProviderError("mailbox_message_invalid", non_dispatch=True)
        current = self.get_draft(draft_id)
        if current is None:
            raise MailboxProviderError("named_draft_not_found", non_dispatch=True)
        self._expected(current, expected_identity)
        new_id = _rfc_id(self._header(raw, "Message-ID"))
        if new_id == current["identity"]["rfc_message_id"]:
            raise MailboxProviderError("imap_replacement_message_id_reused", non_dispatch=True)
        self.trash_draft(draft_id, expected_identity=current["identity"])
        try:
            return self.create_draft(raw, thread_id=thread_id)
        except MailboxProviderError as error:
            # The old draft has moved. An APPEND rejection is not evidence that
            # the whole replacement had no effect; recovery retains its fence.
            error.non_dispatch = False
            error.progress = {"old_draft_retired": True, "old_identity": current["identity"]}
            raise

    def recover_trash(self, identity: dict[str, Any]) -> dict[str, Any]:
        decoded = self._snapshot(identity)
        original = self._token({"k": "d", "f": decoded["f"], "v": decoded["v"], "u": decoded["u"]})
        if self.get_draft(original) is not None:
            return {"ok": False, "state": "present", "cause": "imap_trash_unconfirmed"}
        matches = self._trashed(identity)
        if len(matches) != 1:
            return {"ok": False, "state": "unconfirmed", "cause": "imap_trash_unconfirmed"}
        return {"ok": True, "state": "trashed", "verified": True,
                "identity": matches[0]["identity"], "message_id": matches[0]["message_id"]}

    def trash_draft(self, draft_id: str, *, expected_identity=None) -> dict[str, Any]:
        current = self.get_draft(draft_id)
        if current is None:
            raise MailboxProviderError("named_draft_not_found", non_dispatch=True)
        self._expected(current, expected_identity)
        if not self.can_move:
            raise MailboxProviderError("imap_exact_move_unsupported", non_dispatch=True)
        identity = current["identity"]
        trash_validity = self._select("Trash")
        trash = {"folder": self.folder, "uidvalidity": trash_validity}
        target = {"folder": identity["folder"], "uidvalidity": identity["uidvalidity"], "uid": identity["uid"]}
        self.conn.untagged_responses.pop("COPYUID", None)
        try:
            self._check()
            result = RetirementMailbox.move(self, target, trash)
            self._check()
        except EvidenceRefusal:
            raise MailboxProviderError("imap_move_unconfirmed") from None
        except Exception:
            raise MailboxProviderError("imap_move_unconfirmed") from None
        proof = self.recover_trash(identity)
        if not proof["ok"]:
            raise MailboxProviderError("imap_trash_unconfirmed")
        copied = result.get("copyuid")
        if copied and (copied["uidvalidity"] != proof["identity"]["uidvalidity"]
                       or copied["uid"] != proof["identity"]["uid"]):
            raise MailboxProviderError("imap_copyuid_mismatch")
        return {**proof, "id": draft_id, "status": "trashed", "copyuid": copied}

    def retire_sent_draft(self, draft_id: str, *, expected_identity=None) -> dict[str, Any]:
        current = self.get_draft(draft_id)
        if current is None:
            return {"ok": True, "state": "absent", "verified": True}
        self._expected(current, expected_identity)
        return self.trash_draft(draft_id, expected_identity=expected_identity)

    def get_message(self, message_id: str) -> dict[str, Any] | None:
        decoded = self._decode(message_id, "m")
        identity = {"binding": self.binding, "folder": decoded["f"], "uidvalidity": decoded["v"],
                    "uid": decoded["u"], "raw_sha256": decoded["h"],
                    "rfc_message_id": decoded["r"], "gmail_message_id": decoded["g"]}
        for special in ("Drafts", "Sent", "Trash", "All"):
            validity = self._select(special)
            if self.folder != decoded["f"]:
                continue
            if validity != decoded["v"]:
                raise MailboxProviderError("imap_uidvalidity_or_folder_changed")
            rows = self._inventory(special, "UID", decoded["u"])
            if rows:
                if len(rows) != 1 or not self._matches(rows[0], identity):
                    raise MailboxProviderError("imap_message_identity_changed")
                return rows[0]
            break
        # MOVE changes the per-folder UID, but the immutable provider message
        # and raw digest permit read-only recovery in Trash, never reassociation
        # to another current draft.
        matches = self._trashed(identity)
        if len(matches) > 1:
            raise MailboxProviderError("imap_message_identity_ambiguous")
        return matches[0] if matches else None

    def send_draft(self, draft_id: str, raw: bytes, *, expected_identity=None) -> dict[str, Any]:
        current = self.get_draft(draft_id)
        if current is None:
            raise MailboxProviderError("named_draft_not_found", non_dispatch=True)
        self._expected(current, expected_identity)
        if _mime_signature(raw, sending=True) != _mime_signature(current["raw"], sending=True):
            raise MailboxProviderError("imap_draft_changed_before_send", non_dispatch=True)
        if self._header(raw, "Message-ID") == current["identity"]["rfc_message_id"]:
            raise MailboxProviderError("imap_send_message_id_reused", non_dispatch=True)
        return self.send_message(raw)

    def send_message(self, raw: bytes) -> dict[str, Any]:
        from .imap_mailbox_smtp import send_raw

        return send_raw(self.client, raw)
