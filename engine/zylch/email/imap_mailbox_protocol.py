"""Complete exact-message observations on the existing primary IMAP client."""

from __future__ import annotations

import base64
import binascii
from email import policy
from email.parser import BytesParser
import hashlib
import logging
import json
import re
import time
from typing import Any, Sequence

from zylch.services.exact_draft_delivery import EvidenceRefusal
from zylch.services.exact_draft_retirement_imap import RetirementMailbox

from zylch.utils.msgid import legacy_threading, read_threading
from .mailbox_errors import MailboxProviderError


logger = logging.getLogger(__name__)


def _rfc_id(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"<[^<>\s]+@[^<>\s]+>", value):
        raise MailboxProviderError("mailbox_message_id_invalid", non_dispatch=True)
    return value


def _quote(value: str) -> str:
    if not isinstance(value, str) or any(c in value for c in "\r\n\x00"):
        raise MailboxProviderError("mailbox_identity_invalid", non_dispatch=True)
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _responses(parts) -> list[tuple[bytes, list[bytes]]]:
    """The text and the literals of each FETCH response in imaplib's data.

    imaplib gives one response as any number of (text, literal) pairs and one
    closing text, and gives [None] when there is no response.
    """
    found, text, literals = [], b"", []
    for part in parts or []:
        if isinstance(part, bytes):
            found.append((text + part, literals))
            text, literals = b"", []
        elif isinstance(part, tuple) and len(part) == 2 and all(isinstance(item, bytes) for item in part):
            text += part[0] + b" "
            literals.append(part[1])
        elif part is not None:
            raise MailboxProviderError("imap_inventory_incomplete")
    if literals:
        raise MailboxProviderError("imap_inventory_incomplete")
    return found


def _fetch_attributes(metadata: bytes, literals: Sequence[bytes | tuple[int, bytes]] = (), *, syntax=None) -> dict[bytes, Any]:
    """Parse the bounded text of one imaplib FETCH response, never a literal's content.

    imaplib separates literal bytes from the surrounding text. Each {size}
    marker takes the next literal, which is complete only when its length is the
    announced one. Quoted strings decode only IMAP's two quoted escapes;
    parentheses inside a string remain ordinary data. The absence recognizer
    supplies exact wire boundaries and receives the syntax of each attribute.
    """
    pending = iter(literals)
    try:
        if len(metadata) > 65536:
            raise ValueError
        prefix = re.match(rb"(?:\* )?[1-9][0-9]*(?: FETCH)? \(", metadata, re.I)
        if prefix is None:
            raise ValueError
        position = prefix.end()
        count = 0

        def spaces():
            nonlocal position
            start = position
            while position < len(metadata) and metadata[position] == 32:
                position += 1
            if syntax is not None and position - start > 1:
                raise ValueError
            return position != start

        def atom():
            nonlocal position
            start = position
            while position < len(metadata) and metadata[position] not in b' ()"':
                if metadata[position] < 33 or metadata[position] == 127 or metadata[position] in b"{%*":
                    raise ValueError
                position += 1
            if position == start:
                raise ValueError
            return metadata[start:position]

        def value(depth=0):
            nonlocal position, count
            count += 1
            if count > 4096 or depth > 8 or position >= len(metadata):
                raise ValueError
            if metadata[position] == 40:
                position += 1
                result = []
                if position < len(metadata) and metadata[position] == 41:
                    position += 1
                    return result
                while True:
                    result.append(value(depth + 1))
                    separated = spaces()
                    if syntax is not None and separated and metadata[position:position + 1] == b")":
                        raise ValueError
                    if position >= len(metadata):
                        raise ValueError
                    if metadata[position] == 41:
                        position += 1
                        return result
                    if not separated:
                        raise ValueError
            if metadata[position] == 34:
                position += 1
                result = bytearray()
                while position < len(metadata):
                    item = metadata[position]
                    position += 1
                    if item == 34:
                        return bytes(result)
                    if item == 92:
                        if position >= len(metadata) or metadata[position] not in (34, 92):
                            raise ValueError
                        item = metadata[position]
                        position += 1
                    if item in (0, 10, 13):
                        raise ValueError
                    result.append(item)
                raise ValueError
            if metadata[position] == 123:
                start = position
                while position < len(metadata) and metadata[position] != 125:
                    position += 1
                if position >= len(metadata):
                    raise ValueError
                size = metadata[start + 1:position]
                position += 1
                if syntax is not None:
                    boundary, item = next(pending, (None, None))
                    if boundary != position:
                        raise ValueError
                else:
                    item = next(pending, None)
                if not size.isdigit() or item is None or len(item) != int(size):
                    raise ValueError
                return item
            return atom()

        attributes = {}
        while position < len(metadata) and metadata[position] != 41:
            name = atom().upper()
            if name in attributes or not spaces():
                raise ValueError
            absent = re.match(rb"NIL(?=[ )])", metadata[position:position + 4], re.I)
            start = position
            attributes[name] = value()
            if syntax is not None:
                syntax[name] = metadata[start:position]
            if absent:
                attributes[name] = None
            separated = spaces()
            if syntax is not None and separated and metadata[position:position + 1] == b")":
                raise ValueError
            if position < len(metadata) and metadata[position] != 41 and not separated:
                raise ValueError
        if position >= len(metadata) or metadata[position] != 41:
            raise ValueError
        position += 1
        spaces()
        if position != len(metadata) or syntax is not None and next(pending, None) is not None:
            raise ValueError
        return attributes
    except (ValueError, TypeError, IndexError):
        raise MailboxProviderError("imap_inventory_incomplete") from None


def _heads(raw: bytes, headers: bytes) -> bool:
    """Whether BODY[HEADER] holds the headers of a whole message. Gmail folds their long lines differently."""
    return raw[:raw.find(b"\r\n\r\n") + 2].split() == headers.split()


class IMAPProtocol(RetirementMailbox):
    MAX_MESSAGES = 10000
    MAX_MESSAGE_BYTES = 64 * 1024 * 1024
    MAX_INVENTORY_BYTES = 128 * 1024 * 1024
    HEADER_BATCH = 500
    MAX_HEADER_ROUNDS = 5

    # The last draft this session read whole.
    _whole: dict[str, Any] | None = None

    def _check(self) -> None:
        if time.monotonic() >= self._deadline:
            raise MailboxProviderError("imap_observation_timeout")

    def _call(self, operation: str, *args, **kwargs):
        self._check()
        try:
            result = getattr(self.conn, operation)(*args, **kwargs)
        except Exception as error:
            logger.warning("[imap-mailbox] %s failed: %s",
                           "UID " + args[0] if operation == "uid" else "EXAMINE" if operation == "select" else operation.upper(),
                           type(error).__name__)
            getattr(self.client, "_abort_provider", self.client.disconnect)()
            raise MailboxProviderError("imap_provider_unavailable") from None
        self._check()
        return result

    def _select(self, special_use: str) -> str:
        self._check()
        try:
            validity = super()._select(special_use)
        except EvidenceRefusal:
            raise MailboxProviderError("imap_" + special_use.lower() + "_folder_unavailable") from None
        except MailboxProviderError:
            raise
        except Exception as error:
            logger.warning("[imap-mailbox] LIST/EXAMINE %s failed: %s", special_use, type(error).__name__)
            raise MailboxProviderError("imap_provider_unavailable") from None
        self._check()
        return validity

    def _token(self, value: dict[str, Any]) -> str:
        return base64.urlsafe_b64encode(json.dumps(
            {"b": self.binding, **value}, sort_keys=True, separators=(",", ":")
        ).encode()).rstrip(b"=").decode("ascii")

    def _decode(self, token: str, kind: str = "d") -> dict[str, str]:
        try:
            if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,2048}", token):
                raise ValueError
            value = json.loads(base64.b64decode(token + "=" * (-len(token) % 4), altchars=b"-_", validate=True))
            required = {"b", "k", "f", "v", "u"}
            if kind == "m":
                required |= {"h", "r", "g"}
            if (not isinstance(value, dict) or set(value) != required or value.get("k") != kind
                    or value.get("b") != self.binding or any(not isinstance(v, str) for v in value.values())
                    or not all(re.fullmatch(r"[1-9][0-9]{0,9}", value[n]) and int(value[n]) <= 4294967295 for n in ("v", "u"))
                    or any(c in value["f"] for c in "\r\n\x00")):
                raise ValueError
            if kind == "m" and (not re.fullmatch(r"[a-f0-9]{64}", value["h"]) or value["g"] and not value["g"].isdigit()):
                raise ValueError
            if self._token({key: item for key, item in value.items() if key != "b"}) != token:
                raise ValueError
            return value
        except (ValueError, TypeError, UnicodeError, binascii.Error):
            raise MailboxProviderError("imap_draft_identity_invalid", non_dispatch=True) from None

    def _search(self, *criteria: str) -> list[str]:
        status, data = self._call("uid", "SEARCH", None, *criteria)
        if status != "OK" or not isinstance(data, list) or len(data) != 1 or not isinstance(data[0], bytes):
            raise MailboxProviderError("imap_inventory_incomplete")
        values = data[0].split()
        if (len(values) > self.MAX_MESSAGES or len(set(values)) != len(values)
                or any(not re.fullmatch(rb"[1-9][0-9]{0,9}", uid) or int(uid) > 4294967295 for uid in values)):
            raise MailboxProviderError("imap_inventory_exceeds_bound")
        return sorted((uid.decode("ascii") for uid in values), key=int)

    @staticmethod
    def _header(raw: bytes, name: str) -> str:
        message = BytesParser(policy=policy.default).parsebytes(raw, headersonly=True)
        try:
            values = message.get_all(name, [])
        except Exception:  # The standard parser fails in many ways on a malformed value, such as <[id]@host>.
            return ""
        if len(values) != 1 or (getattr(values[0], "defects", []) and not legacy_threading(message, name)):
            return ""
        return (read_threading(values[0]) if name.lower() in ("in-reply-to", "references") else str(values[0])).strip()

    def _items(self, *items: str) -> str:
        """The items of one FETCH, with Gmail's own where the server has them."""
        return "(" + " ".join(["UID", *items] if self.gmail_extensions
                              else ["UID", *(item for item in items if not item.startswith("X-GM-"))]) + ")"

    @staticmethod
    def _labels(special_use: str, observed) -> list[str]:
        labels = {special_use.upper()}
        mapping = {b"\\sent": "SENT", b"\\draft": "DRAFT", b"\\drafts": "DRAFT",
                   b"\\trash": "TRASH", b"\\spam": "SPAM"}
        for label in observed if isinstance(observed, list) else []:
            if isinstance(label, bytes) and label.lower() in mapping:
                labels.add(mapping[label.lower()])
        if special_use == "Drafts":
            labels.discard("DRAFTS")
            labels.add("DRAFT")
        return sorted(labels)

    def _fetch(self, uid: str, validity: str, folder: str, special_use: str,
               known: dict[str, Any] | None = None) -> dict[str, Any]:
        """One whole message.

        ``known`` is a message this session has already read whole. When the
        server shows the same headers, size and Gmail identity, its body is not
        transferred again: an IMAP message never changes under its UID, and MOVE
        keeps it as it is. Anything else is read whole.
        """
        section = "[]" if known is None else "[HEADER]"
        status, parts = self._call("uid", "FETCH", uid, self._items(
            "FLAGS", "RFC822.SIZE", "BODY.PEEK" + section, "X-GM-MSGID", "X-GM-THRID", "X-GM-LABELS"))
        body = b"BODY" + section.encode()
        # The server may add a FETCH response of its own, for example when flags change.
        found = [attributes for attributes in (_fetch_attributes(*response) for response in _responses(parts))
                 if body in attributes]
        if status != "OK" or len(found) != 1:
            raise MailboxProviderError("imap_inventory_incomplete")
        attributes = found[0]
        actual, size, flags, raw = (attributes.get(name) for name in (b"UID", b"RFC822.SIZE", b"FLAGS", body))
        # The parser has compared the literal with the length announced for this transfer. RFC822.SIZE
        # proves nothing: Gmail reports another size for some drafts whose body arrives whole.
        if (actual != uid.encode() or not isinstance(size, bytes) or not size.isdigit() or not isinstance(raw, bytes)
                or not isinstance(flags, list) or any(not isinstance(item, bytes) or not item.isascii() for item in flags)
                or len(raw) > self.MAX_MESSAGE_BYTES):
            raise MailboxProviderError("imap_inventory_incomplete")
        observed_labels = attributes.get(b"X-GM-LABELS")
        if ((self.gmail_extensions or observed_labels is not None)
                and (not isinstance(observed_labels, list)
                     or any(not isinstance(item, bytes) for item in observed_labels))):
            raise MailboxProviderError("imap_inventory_incomplete")
        gm, thread = attributes.get(b"X-GM-MSGID"), attributes.get(b"X-GM-THRID")
        if self.gmail_extensions and any(not isinstance(item, bytes) or not item.isdigit()
                                         or not 0 < int(item) < 2**64 for item in (gm, thread)):
            raise MailboxProviderError("imap_inventory_incomplete")
        if known is not None:
            if (not _heads(known["raw"], raw) or int(size) != known["size"]
                    or (gm.decode() if gm else "") != known["identity"]["gmail_message_id"]):
                return self._fetch(uid, validity, folder, special_use)
            raw = known["raw"]
        message_id = self._header(raw, "Message-ID")
        location = {"k": "d", "f": folder, "v": validity, "u": uid}
        identity = {"binding": self.binding, "folder": folder, "uidvalidity": validity, "uid": uid,
                    "raw_sha256": hashlib.sha256(raw).hexdigest(), "rfc_message_id": message_id,
                    "gmail_message_id": gm.decode() if gm else ""}
        return {"id": self._token(location), "message_id": self._token({**location, "k": "m",
                "h": identity["raw_sha256"], "r": message_id, "g": identity["gmail_message_id"]}),
                "thread_id": thread.decode() if thread else None, "labels": self._labels(special_use, observed_labels),
                "flags": [item.decode("ascii") for item in flags], "raw": raw, "size": int(size), "identity": identity}

    def _fetch_headers(self, uids: list[str], validity: str, special_use: str, *items: str,
                       missing_ok=False) -> dict[str, dict[str, Any]]:
        """The headers of a run of messages, by UID. A message that is not here was not delivered readably."""
        status, parts = self._call("uid", "FETCH", uids[0] if len(uids) == 1 else uids[0] + ":" + uids[-1],
                                   self._items(*items, "BODY.PEEK[HEADER]"))
        if status != "OK":
            if len(uids) == 1:
                return {}
            half = len(uids) // 2  # One message can make a server refuse the whole run.
            return {**self._fetch_headers(uids[:half], validity, special_use, *items),
                    **self._fetch_headers(uids[half:], validity, special_use, *items)}
        rows = {}
        responses = _responses(parts)
        if missing_ok and len(uids) == 1 and not responses:
            # Successful UID FETCH with no response is a missing draft header,
            # just like explicit NIL. The final SEARCH still verifies the UID.
            uid = uids[0]
            return {uid: {"id": self._token({"k": "d", "f": self.folder, "v": validity, "u": uid}),
                          "headers": b"", "labels": [], "flags": [], "header_fetch_ok": True}}
        for response in responses:
            try:
                attributes = _fetch_attributes(*response)
            except MailboxProviderError:
                continue
            uid, flags = attributes.get(b"UID"), attributes.get(b"FLAGS")
            raw = attributes.get(b"BODY[HEADER]")
            if not isinstance(uid, bytes):
                continue
            uid = uid.decode("latin-1")
            # On the individual retry, an observed UID with NIL is readable
            # inventory metadata even though its header is unavailable.
            if not isinstance(raw, bytes) and not (missing_ok and raw is None and uid in uids):
                continue
            rows[uid] = {
                "id": self._token({"k": "d", "f": self.folder, "v": validity, "u": uid}),
                "labels": self._labels(special_use, attributes.get(b"X-GM-LABELS")),
                "flags": [flag.decode("latin-1") for flag in flags if isinstance(flag, bytes)]
                if isinstance(flags, list) else [],
                "headers": raw or b""}
            if missing_ok:
                rows[uid]["header_fetch_ok"] = True
        return rows

    def _headers(self, special_use: str, *, partial=False) -> list[dict[str, Any]]:
        """Every message of a folder by its headers. No body is transferred, whatever a message weighs.

        The reading is complete when a SEARCH names no message whose headers
        are missing, so a message saved meanwhile costs one more round and not a
        failure. A message that was not delivered readably with the others is asked
        for alone, without labels but with flags, so that a deleted draft never counts
        as current. Missing headers may be reported to a person after one retry.
        """
        validity = self._select(special_use)
        folder, rows, asked = self.folder, {}, set()
        for _ in range(self.MAX_HEADER_ROUNDS):
            uids = self._search("ALL")
            missing = [uid for uid in uids if uid not in rows]
            if not missing:
                if uids and not any(rows[uid]["headers"] or rows[uid].get("header_fetch_ok") for uid in uids):
                    raise MailboxProviderError("imap_inventory_incomplete")
                return [rows[uid] for uid in uids]
            fresh = [uid for uid in missing if uid not in asked]
            for start in range(0, len(fresh), self.HEADER_BATCH):
                rows.update(self._fetch_headers(fresh[start:start + self.HEADER_BATCH], validity, special_use,
                                                "FLAGS", "X-GM-LABELS"))
            retried = asked.intersection(missing)
            for uid in retried:
                rows.update(self._fetch_headers([uid], validity, special_use, "FLAGS", missing_ok=partial))
            if partial:
                for uid in retried - rows.keys():
                    rows[uid] = {"id": self._token({"k": "d", "f": folder, "v": validity, "u": uid}),
                                 "headers": b"", "flags": [], "labels": []}
            asked.update(missing)
            if self._select(special_use) != validity or self.folder != folder:
                raise MailboxProviderError("imap_inventory_changed")
        raise MailboxProviderError("imap_inventory_incomplete")

    def _inventory(self, special_use: str, *criteria: str, known: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        validity = self._select(special_use)
        folder = self.folder
        uids = self._search(*(criteria or ("ALL",)))
        rows = []
        total = 0
        for uid in uids:
            row = self._fetch(uid, validity, folder, special_use, known)
            total += len(row["raw"])
            if total > self.MAX_INVENTORY_BYTES:
                raise MailboxProviderError("imap_inventory_exceeds_bound")
            rows.append(row)
        if self._select(special_use) != validity or self.folder != folder or self._search(*(criteria or ("ALL",))) != uids:
            raise MailboxProviderError("imap_inventory_changed")
        return rows

    def _draft(self, token: str) -> dict[str, Any] | None:
        location = self._decode(token)
        validity = self._select("Drafts")
        if self.folder != location["f"] or validity != location["v"]:
            raise MailboxProviderError("imap_uidvalidity_or_folder_changed", non_dispatch=True)
        known = self._whole if self._whole is not None and self._whole["id"] == token else None
        rows = self._inventory("Drafts", "UID", location["u"], known=known)
        if not rows:
            return None
        row = rows[0]
        if len(rows) != 1 or row["id"] != token:
            raise MailboxProviderError("imap_identity_mismatch", non_dispatch=True)
        if {"SENT", "TRASH"}.intersection(row["labels"]) or "\\Deleted" in row["flags"]:
            return None
        self._whole = row
        return row

    def _expected(self, actual: dict[str, Any], expected: dict[str, Any] | None) -> None:
        if expected is not None and any(expected.get(key) != value for key, value in actual["identity"].items()):
            raise MailboxProviderError("imap_draft_identity_changed", non_dispatch=True)

    def _snapshot(self, identity: dict[str, Any]) -> dict[str, str]:
        required = {"binding", "folder", "uidvalidity", "uid", "raw_sha256", "rfc_message_id", "gmail_message_id"}
        if not isinstance(identity, dict) or not required.issubset(identity):
            raise MailboxProviderError("imap_draft_identity_invalid", non_dispatch=True)
        token = self._token({"k": "m", "f": identity["folder"], "v": identity["uidvalidity"],
                             "u": identity["uid"], "h": identity["raw_sha256"],
                             "r": identity["rfc_message_id"], "g": identity["gmail_message_id"]})
        decoded = self._decode(token, "m")
        if identity["binding"] != self.binding:
            raise MailboxProviderError("imap_draft_identity_invalid", non_dispatch=True)
        return decoded

    @staticmethod
    def _matches(row: dict[str, Any], identity: dict[str, Any]) -> bool:
        actual = row["identity"]
        return all(actual[key] == identity[key] for key in ("binding", "raw_sha256", "rfc_message_id", "gmail_message_id"))

    def _trashed(self, identity: dict[str, Any]) -> list[dict[str, Any]]:
        decoded = self._snapshot(identity)
        known = self._whole if self._whole is not None and self._matches(self._whole, identity) else None
        if decoded["g"] and self.gmail_extensions:
            rows = self._inventory("Trash", "X-GM-MSGID", decoded["g"], known=known)
        elif decoded["r"]:
            rows = self._inventory("Trash", "HEADER", "Message-ID", _quote(decoded["r"]), known=known)
        else:
            # Do not turn an identity-free full-folder scan into attribution.
            raise MailboxProviderError("imap_trash_identity_unavailable")
        return [row for row in rows if self._matches(row, identity)]
