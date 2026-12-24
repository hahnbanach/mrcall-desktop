"""The Drafts folder as a person's reply reads it.

Somebody else's broken draft must not stop an answer, so a draft is matched on
its raw threading headers first and presented afterwards. Only a failure to
read the folder itself stops the request.
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, field
from email import policy
from email.parser import BytesParser
from email.utils import parsedate_to_datetime

from zylch.email.mailbox_errors import MailboxProviderError

from .mailbox_draft_mime import attachments, handle, row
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
        found = re.findall(r"<[^<>\s]+>", " ".join(str(value) for value in message.get_all(name, [])))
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

    raw = value["raw"]
    message = _headers(raw)
    try:
        saved = parsedate_to_datetime(str(message.get("Date") or "")).isoformat()
    except (TypeError, ValueError):
        saved = None
    return {"id": handle(owner, value["id"]), "to": people(raw, "To"), "cc": people(raw, "Cc"),
            "subject": " ".join(_decode_header_value(str(message.get("Subject") or "")).split()),
            "updated_at": saved}


@dataclass
class Folder:
    """One complete reading of Drafts."""

    owner: str
    values: dict = field(default_factory=dict)

    def answering(self, target) -> dict | None:
        """The newest draft that answers one mail."""
        found = [value for value in self.values.values() if target in answered_mail(value["raw"])]
        return outline(self.owner, found[-1]) if found else None

    def warnings(self) -> list:
        """The drafts nobody can read and that do not say which mail they answer."""
        found = []
        for identifier, value in self.values.items():
            if answered_mail(value["raw"]):
                continue
            try:
                row(self.owner, value)
            except Exception as error:
                logger.info("[person-reply] draft skipped, not readable: %s", internal_name(error))
                found.append({"code": "draft_unreadable", "value": identifier})
        return found

    def holds(self, message_id) -> bool:
        return any(" ".join(str(_headers(value["raw"]).get("Message-ID") or "").split()) == message_id
                   for value in self.values.values())


def folder(owner, client) -> Folder:
    """Every draft of the mailbox. Gmail saves while a person types, so a folder that
    moved during the reading is read once more."""
    try:
        values = client.list_drafts()
    except MailboxProviderError as error:
        if error.reason not in {"imap_inventory_changed", "imap_inventory_incomplete"}:
            raise
        values = client.list_drafts()
    return Folder(owner, {handle(owner, value["id"]): value for value in values})


def read(service) -> Folder:
    try:
        with service.provider() as client:
            return folder(service.owner, client)
    except Exception as error:
        raise Refusal("drafts_unreadable", internal_name(error)) from error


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
    if receipt["kind"] not in {"create", "update"} or drafts.holds(receipt["message_id"]):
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
