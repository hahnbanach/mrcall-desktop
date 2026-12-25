"""The Drafts folder as a person's reply reads it.

A draft of another mail must not stop an answer, whatever it weighs and
however broken it is. The folder is therefore read by its headers alone, and a
draft is matched on its raw threading headers. Only the draft a person names is
read whole. Failed folder reads are retried on fresh connections.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from email import policy
from email.errors import HeaderParseError
from email.parser import BytesParser
from email.utils import parsedate_to_datetime

from zylch.utils.msgid import first_identifier, read_identifiers

from .mailbox_draft_mime import MailboxDraftError, attachments, handle, native_id, parse, recipients
from .person_reply_result import Refusal, internal_name

logger = logging.getLogger(__name__)

# No mailbox session lasts longer than two minutes (``imap_mailbox._deadline``), and one write opens
# at most two. An effect older than this can no longer reach the folder.
SETTLED_AFTER = 300


def _headers(raw):
    return BytesParser(policy=policy.compat32).parsebytes(raw, headersonly=True)


def answered_mail(raw) -> set:
    """The Message-IDs a draft answers: In-Reply-To, or else the last of References."""
    message = _headers(raw)
    for name in ("In-Reply-To", "References"):
        found = read_identifiers(" ".join(str(value) for value in message.get_all(name, [])))
        if found:
            return set(found) if name == "In-Reply-To" else {found[-1]}
    return set()


def people(raw, name) -> list:
    from .operator_reply_generation import read_addresses

    return read_addresses(", ".join(str(value) for value in _headers(raw).get_all(name, [])))[0]


def has_attachments(raw) -> bool:
    return bool(attachments(BytesParser(policy=policy.compat32).parsebytes(raw)))


def outline(owner, value) -> dict:
    """What the person needs to recognize a draft, read from headers a strict parser may refuse."""
    from zylch.email.imap_client import _decode_header_value

    headers = value["headers"]
    message = _headers(headers)
    try:
        saved = parsedate_to_datetime(str(message.get("Date") or "")).isoformat()
    except (TypeError, ValueError, OverflowError):
        saved = None
    subject = str(message.get("Subject") or "")
    try:
        subject = _decode_header_value(subject)
    except (HeaderParseError, ValueError):  # A broken encoded word is shown as it is written.
        pass
    return {"id": handle(owner, value["id"]), "to": people(headers, "To"), "cc": people(headers, "Cc"),
            "subject": " ".join(subject.split()), "updated_at": saved}


def _presentable(headers) -> None:
    """Raise what presenting these headers raises. The body is not judged: nothing here reads it."""
    if headers.splitlines()[-1:] != [b""]:
        raise MailboxDraftError("mailbox_headers_incomplete")
    message = parse(headers, headersonly=True)
    recipients(message)
    for name in ("Subject", "In-Reply-To", "References"):
        str(message.get(name) or "")


@dataclass
class Folder:
    """One complete reading of Drafts: the ``id`` and the ``headers`` of each draft, by handle."""

    owner: str
    values: dict = field(default_factory=dict)

    def answering(self, target) -> dict | None:
        """The newest draft that answers one mail."""
        found = [value for value in self.values.values() if target in answered_mail(value["headers"])]
        return outline(self.owner, found[-1]) if found else None

    def warnings(self) -> list:
        """The drafts nobody can read and that do not say which mail they answer."""
        missing = sum(not value["headers"] for value in self.values.values())
        found = [{"code": "Some drafts could not be read and may answer this same mail", "value": str(missing)}] if missing else []
        for identifier, value in self.values.items():
            if not value["headers"]:
                continue
            if answered_mail(value["headers"]):
                continue
            try:
                _presentable(value["headers"])
            except Exception as error:
                logger.info("[person-reply] draft skipped, not readable: %s", internal_name(error))
                found.append({"code": "draft_unreadable", "value": identifier})
        return found

    def holds(self, message_id) -> bool:
        return any(first_identifier(_headers(value["headers"]).get("Message-ID")) == first_identifier(message_id)
                   for value in self.values.values())


def folder(owner, client) -> Folder:
    """Every current draft of the mailbox, by its headers."""
    values = client.draft_headers(partial=True)
    return Folder(owner, {handle(owner, value["id"]): value for value in values})


def read(service) -> Folder:
    deadline = time.monotonic() + 15
    for attempt in range(3):
        try:
            with service.provider(deadline=min(deadline, time.monotonic() + 5)) as client:
                return folder(service.owner, client)
        except Exception as error:
            reason = internal_name(error)
            logger.warning("[person-reply] Drafts read attempt %s failed: %s", attempt + 1, reason)
            if reason == "imap_login_refused" or attempt == 2 or time.monotonic() >= deadline:
                raise Refusal("drafts_unreadable", reason) from error


def whole(service, draft_id) -> bytes | None:
    """The complete message of the one draft a person names, or None when it is gone."""
    try:
        with service.provider() as client:
            value = client.get_draft(native_id(service.owner, draft_id))
    except Exception as error:
        raise Refusal("drafts_unreadable", internal_name(error)) from error
    return value["raw"] if value is not None else None


def settlement(receipt, drafts: Folder) -> tuple | None:
    """What a complete reading of Drafts says about an interrupted effect, or None while it is open.

    An engine that stops during a write leaves a receipt nobody closes, and
    one receipt fences its mail. After ``SETTLED_AFTER`` the effect cannot
    arrive any more, so the folder is the answer. A send is never settled
    here: only Sent can answer for it.
    """
    if time.time() - receipt["updated_at"] < SETTLED_AFTER:
        return None
    if receipt["stage"] == "reserved":
        # A write marks its receipt before it touches the mailbox. This one never got there.
        return "not_dispatched", "mailbox_operation_abandoned"
    if (receipt["kind"] not in {"create", "update"} or drafts.holds(receipt["message_id"])
            or any(not value["headers"] for value in drafts.values.values())):
        return None
    if receipt["kind"] == "update" and receipt["target"] in drafts.values:
        return "not_dispatched", "draft_update_not_dispatched"
    return "completed", "draft_no_longer_available"


def settle(service, receipt, drafts: Folder) -> bool:
    found = settlement(receipt, drafts)
    if found is None:
        return False
    stage, cause = found
    result = service._outcome({**receipt, "stage": stage}, cause=cause)
    settled = service.operations.settle(receipt, stage, result=result, before=time.time() - SETTLED_AFTER)
    logger.info("[person-reply] interrupted %s settled=%s stage=%s", receipt["kind"], settled, stage)
    return settled


def fence(service, target, drafts: Folder, *, read_only=False) -> dict | None:
    """The unfinished operation that still holds this mail, or None.

    ``read_only`` (a check) reads the receipts and recovers nothing.
    """
    seen = set()
    while True:
        receipt = service.operations.pending_source(service.owner, target)
        if receipt is None:
            return None
        if read_only:
            return receipt if settlement(receipt, drafts) is None else None
        if receipt["id"] in seen:
            return receipt
        seen.add(receipt["id"])
        if settle(service, receipt, drafts):
            continue
        if any(not value["headers"] for value in drafts.values.values()):
            return receipt
        try:
            recovered = service.recover(receipt["request_key"])
        except Exception as error:
            logger.warning("[person-reply] pending %s not recovered: %s", receipt["kind"], internal_name(error))
            return receipt
        if not recovered.get("ok"):
            return receipt


def engaged(service, draft_id) -> dict | None:
    """The operation that keeps a named draft from being replaced, or None.

    The engine may have sent a draft that is still in the folder, because its
    removal failed: that send stays its last word.
    """
    if draft_id is None:
        return None
    return (service.operations.for_draft(service.owner, draft_id)
            or service.operations.for_draft(service.owner, draft_id, kind="update", active_only=True))
