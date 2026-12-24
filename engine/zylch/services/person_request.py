"""A person's explicit request to answer one mail, through Desktop, the kernel or the operator MCP.

The marker names the exact source message a person asked to answer. While it
is active, the draft write, the review write and the exact send keep their
binding checks against that message and skip every hold, assignment, conflict
and inbound-coverage refusal: those protect the scheduled operator, and the
person is the authority here. Only the request handlers set it, around one
request, and a scheduled origin cannot carry it.

This module also owns the questions every person's route asks about a stored
row: which Message-ID a reply to it names (:func:`reply_target`), whether it
can be answered at all (:func:`unanswerable`), and which copy counts when the
same mail lies in several mailboxes (:func:`one_mailbox_each`).
"""

import re
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from email.utils import getaddresses

from zylch.utils.msgid import unescape_ids

from .task_assignment_types import AssignmentError, thread

_request = ContextVar("person_request", default=None)

# What the mailbox itself accepts as an identity (``imap_mailbox_protocol._rfc_id``).
_MESSAGE_ID = re.compile(r"<[^<>\s]+@[^<>\s]+>")
MAX_REFERENCES = 100
# The certified-mail rules (DPCM 2 November 2005) give every provider envelope
# and receipt a sender with this local part; no correspondent writes from it.
CERTIFIED_PROVIDER = "posta-certificata"


@dataclass(frozen=True)
class PersonRequest:
    mailbox: str
    mailbox_id: str
    root: str
    source_id: str
    target: str
    references: tuple
    thread_id: str = ""

    def known_identifiers(self) -> set:
        return {self.root, self.target, *self.references}


def reply_target(row) -> str:
    """The Message-ID a reply to this row names.

    Certified mail is stored under the provider envelope's identity; the
    correspondent knows only the original message inside it.
    """
    return row.get("original_message_id") or row.get("message_id_header") or ""


def certified_refusal(row) -> str | None:
    """Why a certified-mail row holds no customer's message, from its markers."""
    markers = row.get("pec_markers")
    if not markers:
        return None
    if isinstance(markers, dict) and markers.get("kind") == "receipt":
        return "certified_receipt"
    return None if row.get("original_message_id") else "certified_original_unavailable"


def mail_identity(row) -> str:
    """The Message-ID that every stored copy of one mail shares.

    A certified receipt names the mail it is about as its original; it is
    still a mail of its own.
    """
    if certified_refusal(row) == "certified_receipt":
        return row.get("message_id_header") or ""
    return reply_target(row)


def one_mailbox_each(rows, mailbox_ids) -> list:
    """The rows without the further copies of a mail that lies in several mailboxes.

    The first of ``mailbox_ids`` that holds a mail keeps it. Several rows of
    one mail inside one mailbox stay, and so does a row without a Message-ID.
    """
    rank = {identifier: position for position, identifier in enumerate(mailbox_ids)}

    def position(row):
        return rank.get(row.get("mailbox_id"), len(rank))

    best = {}
    for row in rows:
        identity = mail_identity(row)
        best[identity] = min(position(row), best.get(identity, len(rank)))
    return [row for row in rows if not mail_identity(row) or position(row) == best[mail_identity(row)]]


def addresses(row) -> list:
    """The sender addresses of a stored row, as written."""
    return [address.strip() for _, address in getaddresses([row.get("from_email") or ""]) if "@" in address]


def senders(row) -> list:
    return [address.lower() for address in addresses(row)]


def strict_identifier(value) -> bool:
    """Whether a Message-ID may enter a References header, which the engine reads strictly."""
    try:
        return thread(value) == value
    except AssignmentError:
        return False


def unanswerable(row, own=frozenset()) -> str | None:
    """Why a person cannot answer this row, or ``None``.

    ``own`` holds the lower-cased addresses the company writes from.
    """
    refused = certified_refusal(row)
    if refused:
        return refused
    found = senders(row)
    if (not row.get("pec_markers") and len(found) == 1
            and found[0].partition("@")[0] == CERTIFIED_PROVIDER):
        # Stored before the engine unwrapped envelopes: the sender is the provider.
        return "certified_original_unavailable"
    if not _MESSAGE_ID.fullmatch(reply_target(row)):
        return "source_unknown"
    if len(found) != 1:
        return "source_sender_unusable"
    return "source_own_address" if found[0] in own else None


def usable_references(row) -> list:
    """The row's References that are RFC identifiers, root first, within a bound.

    One malformed or endless header of somebody's mail program must not stop
    an answer; what cannot be named is left out of the reply's own header.
    """
    found = []
    for part in unescape_ids(row.get("references") or "").split():
        try:
            found.append(thread(part))
        except AssignmentError:
            continue
    found = list(dict.fromkeys(found))
    return found if len(found) <= MAX_REFERENCES else [found[0], *found[1 - MAX_REFERENCES:]]


def from_row(mailbox: str, row, *, drafted: bool = False) -> PersonRequest:
    """The identity of one stored source row, or a refusal that names its cause.

    ``drafted`` marks a draft the person already has and asks to send: who
    the stored sender was no longer matters, only which message it answers.
    """
    if (
        not isinstance(row, dict)
        or not isinstance(row.get("id"), str)
        or not row["id"]
        or not isinstance(row.get("mailbox_id"), str)
        or not row["mailbox_id"]
        or not isinstance(row.get("thread_id"), str)
        or not row["thread_id"]
    ):
        raise AssignmentError("exact_source_required")
    refused = certified_refusal(row) if drafted else unanswerable(row)
    if refused in {"certified_receipt", "certified_original_unavailable"}:
        raise AssignmentError(refused)
    target = reply_target(row)
    if not _MESSAGE_ID.fullmatch(target):
        raise AssignmentError("exact_source_required")
    references = tuple(usable_references(row))
    try:
        root = thread(unescape_ids(row["thread_id"]))
    except AssignmentError:
        root = references[0] if references else target
    return PersonRequest(
        mailbox=mailbox.strip().lower(),
        mailbox_id=row["mailbox_id"],
        root=root,
        source_id=row["id"],
        target=target,
        references=references,
        thread_id=row["thread_id"],
    )


def matches_row(request: PersonRequest, row) -> bool:
    """Whether a stored row is still the message the person named."""
    return (
        isinstance(row, dict)
        and row.get("id") == request.source_id
        and row.get("mailbox_id") == request.mailbox_id
        and row.get("thread_id") == (request.thread_id or request.root)
        and reply_target(row) == request.target
        and certified_refusal(row) is None
    )


def active():
    return _request.get()


@contextmanager
def scope(request: PersonRequest):
    from .operator_reply_origin import is_scheduled

    if not isinstance(request, PersonRequest):
        raise AssignmentError("person_request_identity_required")
    if is_scheduled() or _request.get() is not None:
        raise AssignmentError("person_request_not_interactive")
    token = _request.set(request)
    try:
        yield request
    finally:
        _request.reset(token)
