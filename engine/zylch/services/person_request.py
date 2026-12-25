"""A person's explicit request to answer one mail, through Desktop, the kernel or the operator MCP.

The marker names the exact source message a person asked to answer. While it
is active, the draft write, the review write and the exact send keep their
binding checks against that message and skip every hold, assignment, conflict
and inbound-coverage refusal: those protect the scheduled operator, and the
person is the authority here. Only the request handlers set it, around one
request, and a scheduled origin cannot carry it.

This module also owns the questions every person's route asks about a stored
row: which Message-ID a reply to it names (:func:`reply_target`), whether it
can be answered at all (:func:`unanswerable`), which mails are one conversation
(:func:`conversation`), and which copy counts when the same mail lies in
several mailboxes (:func:`one_mailbox_each`). A mail is known by its
Message-ID and sender: two mailboxes can keep the same mail under different
thread IDs.
"""

import re
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from email.utils import getaddresses

from zylch.utils.msgid import first_identifier, outside_comments, plain_thread_id, read_identifiers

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
    thread_id: str | None = None
    reply_to: str | None = None

    def known_identifiers(self) -> set:
        return {self.root, self.target, *self.references}


def reply_target(row) -> str:
    """The Message-ID a reply to this row names.

    Certified mail is stored under the provider envelope's identity; the
    correspondent knows only the original message inside it.
    """
    return first_identifier(row.get("original_message_id") or row.get("message_id_header"))


def certified_refusal(row) -> str | None:
    """Why a certified-mail row holds no customer's message, from its markers."""
    markers = row.get("pec_markers")
    if not markers:
        return None
    if isinstance(markers, dict) and markers.get("kind") == "receipt":
        return "certified_receipt"
    return None if row.get("original_message_id") else "certified_original_unavailable"


def mail_message_id(row) -> str:
    """The original Message-ID, or the receipt's own ID for a certified receipt."""
    if certified_refusal(row) == "certified_receipt":
        return first_identifier(row.get("message_id_header"))
    return reply_target(row)


def mail_identity(row) -> tuple | None:
    """Copies share the Message-ID and sender address."""
    identifier, sender = mail_message_id(row), senders(row)
    return (identifier, sender[0]) if _MESSAGE_ID.fullmatch(identifier) and len(sender) == 1 else None


def stored_thread(row) -> str | None:
    value = first_identifier(row.get("thread_id"))
    return value if strict_identifier(value) else None


def one_mailbox_each(rows, mailbox_ids) -> list:
    """The rows without the further copies of a mail that lies in several mailboxes.

    The first of ``mailbox_ids`` that holds a mail keeps it. Several rows of
    one mail inside one mailbox also count once; a row without an identity stays.
    """
    rank = {identifier: position for position, identifier in enumerate(mailbox_ids)}

    def position(row):
        return rank.get(row.get("mailbox_id"), len(rank))

    best, distinct = {}, []
    for row in rows:
        identity = mail_identity(row)
        if identity is None:
            distinct.append(row)
        elif identity not in best or position(row) < position(best[identity]):
            best[identity] = row
    return [*best.values(), *distinct]


def conversation(owner, thread_id, ours=lambda row: False, *, source_id=None) -> list:
    """Every stored row of a conversation, in any mailbox the profile has or had.

    The threads of all copies of one mail are one conversation, so each of
    their IDs gives the same rows. ``ours`` tells which mails we wrote: our
    answers belong to the conversation wherever they are stored, because an
    answer cannot carry a thread ID that is no identifier.
    """
    from zylch.storage.storage import Storage

    store, rows, read, waiting = Storage.get_instance(), {}, set(), {plain_thread_id(thread_id)}
    while waiting:
        read |= waiting
        found = [row for name in waiting for row in store.get_thread_emails(owner, name, every_mailbox=True)]
        if not rows:
            # A missing stored thread still permits the mail's own ID as an entry.
            found.extend(row for row in store.get_emails_by_message_ids(owner, list(waiting))
                         if stored_thread(row) is None and mail_message_id(row) in waiting)
            if source_id is not None:
                named = next((row for row in found if row["id"] == source_id), None)
                named = named or store.get_email_by_supabase_id(owner, source_id)
                if named is not None:
                    identity = mail_identity(named)
                    if not read_identifiers(thread_id) and any(
                            row["id"] == source_id or identity and mail_identity(row) == identity for row in found):
                        # A named mail can enter through a malformed alias; unrelated
                        # rows stored under that unusable identifier do not follow it.
                        found = [named]
                    elif stored_thread(named) is None and (source_root(named) in waiting
                                                          or mail_message_id(named) in waiting):
                        found.append(named)
        mails = {mail_identity(row) for row in found if row["id"] not in rows} - {None}
        targets = {identity[0] for identity in mails}
        near = store.get_emails_by_message_ids(owner, sorted(targets), answers=True)
        copies = [row for row in near if mail_identity(row) in mails]
        # In another thread an answer can be inferred only for an unambiguous ID.
        identities = {}
        for row in near:
            if mail_message_id(row) in targets:
                identities.setdefault(mail_message_id(row), set()).add(mail_identity(row))
        unambiguous = {target for target, known in identities.items() if len(known) == 1 and None not in known}
        answers = [row for row in near if set(read_identifiers(row.get("in_reply_to"))) & unambiguous and ours(row)]
        rows.update((row["id"], row) for row in (*found, *copies, *answers))
        # A legacy alias may be unusable even though its References names a real root.
        waiting = {conversation_root(row) for row in copies} - read
        waiting = {name for name in waiting if read_identifiers(name)}
    return list(rows.values())


def outgoing(rows, boxes) -> set:
    """The identity of every mail that one of our mailboxes sent itself, whichever copy shows it.

    ``boxes`` gives the address of each mailbox the profile has or had.
    """
    return {mail_identity(row) for row in rows if boxes.get(row.get("mailbox_id")) in senders(row)} - {None}


def source_rows(owner, target) -> list:
    from zylch.storage.storage import Storage

    return [row for row in Storage.get_instance().get_emails_by_message_ids(owner, [target] if target else [])
            if reply_target(row) == target and certified_refusal(row) != "certified_receipt"]


def answered_by(owner, draft, source_id=None) -> dict | None:
    """Find the recorded source or a single mail identified by In-Reply-To."""
    from zylch.email import mailboxes
    from zylch.storage.storage import Storage

    rows = source_rows(owner, first_identifier(draft.get("in_reply_to")))
    if source_id and Storage.get_instance().get_email_by_supabase_id(owner, source_id):
        return next((row for row in rows if row["id"] == source_id), None)
    identities = {mail_identity(row) for row in rows}
    if len(rows) > 1 and (len(identities) != 1 or None in identities):
        return None
    return min(one_mailbox_each(rows, [box.id for box in mailboxes.ranked(owner)]),
               key=lambda row: bool(row.get("pec_markers")), default=None)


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


def reply_addresses(value):
    """Read usable addresses even when the display names are malformed."""
    from .operator_reply_generation import complete_address
    from email import policy
    from email.headerregistry import Address

    header = " ".join((value or "").split())
    if not header:
        return [], False
    try:
        parsed = policy.default.header_factory("Reply-To", header)
        if not parsed.defects:
            found = [complete_address(address.addr_spec) for address in parsed.addresses]
            return [address for address in found if address], not found or not all(found)
    except Exception:  # Malformed headers can also raise in the parser.
        pass
    # Normalize a quoted local part before masking the remaining quoted names.
    def quoted(match):
        if match[1]:
            try:
                return complete_address(Address(addr_spec=match[0]).addr_spec) or '""'
            except Exception:  # An unusable quoted address still counts as a failed entry.
                pass
        return '""'

    clean = re.sub(r'"(?:\\.|[^"\\])*"(?:\s*(@[^\s<>,;]+))?|"(?:\\.|[^"\\])*$',
                   quoted, outside_comments(header, quoted_names=True))
    parts = re.split(r"[,;]", clean)
    found, unusable = [], False
    for index, part in enumerate(parts):
        brackets = re.findall(r"<([^<>]*)>", part)
        candidates = [*brackets, *part.rsplit(">", 1)[-1].split()] if brackets else part.split()
        addresses = [complete_address(candidate) for candidate in candidates]
        found.extend(address for address in addresses if address)
        # A comma in an unquoted display name may precede the angle address.
        name = ("@" not in part and not brackets and part.strip() != '""'
                and index + 1 < len(parts) and "<" in parts[index + 1])
        unusable |= bool(part.strip() and not name and (not addresses or not all(addresses)))
    return found, unusable or not found


def reply_recipients(row, own=()):
    """Usable external Reply-To addresses, or the original sender."""
    found, _ = reply_addresses(row.get("reply_to"))
    external = {}
    for address in found:
        if address.lower() not in own:
            external.setdefault(address.lower(), address)
    return list(external.values()) or addresses(row)


def unanswerable(row, own=frozenset(), former=()) -> str | None:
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
    recipients = reply_recipients(row, own.union(former))
    if not recipients or (recipients == addresses(row) and len(found) != 1):
        return "source_sender_unusable"
    return "source_own_address" if all(address.lower() in own for address in recipients) else None


def usable_references(row) -> list:
    """The row's References that are RFC identifiers, root first, within a bound.

    One malformed or endless header of somebody's mail program must not stop
    an answer; what cannot be named is left out of the reply's own header.
    """
    found = []
    for part in read_identifiers(row.get("references")):
        try:
            found.append(thread(part))
        except AssignmentError:
            continue
    found = list(dict.fromkeys(found))
    return found if len(found) <= MAX_REFERENCES else [found[0], *found[1 - MAX_REFERENCES:]]


def conversation_root(row):
    identifiers = read_identifiers(row.get("thread_id")) or read_identifiers(row.get("references"))
    return identifiers[0] if identifiers and "@" not in identifiers[0] else source_root(row)


def source_root(row) -> str:
    """The row's usable stored root or its own threading headers."""
    try:
        return thread(first_identifier(row.get("thread_id")))
    except AssignmentError:
        references = usable_references(row)
        return references[0] if references else next((name for name in read_identifiers(row.get("in_reply_to"))
                                                      if strict_identifier(name)), reply_target(row))


def from_row(mailbox: str, row, *, draft=None) -> PersonRequest:
    """The identity of one stored source row, or a refusal that names its cause.

    ``draft`` is the draft the person already has and asks to send: who the
    stored sender was no longer matters, only which message it answers. Its
    own headers must be established by the stored source and its copies.
    """
    if (
        not isinstance(row, dict)
        or not isinstance(row.get("id"), str)
        or not row["id"]
        or not isinstance(row.get("mailbox_id"), str)
        or not row["mailbox_id"]
        or not isinstance(row.get("thread_id"), str)
    ):
        raise AssignmentError("exact_source_required")
    refused = unanswerable(row) if draft is None else certified_refusal(row)
    if refused in {"certified_receipt", "certified_original_unavailable"}:
        raise AssignmentError(refused)
    target = reply_target(row)
    if not _MESSAGE_ID.fullmatch(target):
        raise AssignmentError("exact_source_required")
    root, references = source_root(row), tuple(usable_references(row))
    if draft is not None:
        identity = mail_identity(row)
        copies = [copy for copy in source_rows(mailbox, target)
                  if copy["id"] == row["id"] or identity is not None and mail_identity(copy) == identity]
        known = {target}
        for copy in copies:
            known.update((source_root(copy), *usable_references(copy)))
        if draft.get("thread_id") in known:
            root = draft["thread_id"]
        references = tuple(sorted(known))
    return PersonRequest(
        mailbox=mailbox.strip().lower(),
        mailbox_id=row["mailbox_id"],
        root=root,
        source_id=row["id"],
        target=target,
        references=references,
        thread_id=row["thread_id"],
        reply_to=row.get("reply_to"),
    )


def matches_row(request: PersonRequest, row) -> bool:
    """Whether a stored row is still the message the person named."""
    return (
        isinstance(row, dict)
        and row.get("id") == request.source_id
        and row.get("mailbox_id") == request.mailbox_id
        and row.get("thread_id") == (request.root if request.thread_id is None else request.thread_id)
        and reply_target(row) == request.target
        and (row.get("reply_to") is None or row.get("reply_to") == request.reply_to)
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
