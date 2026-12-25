"""Which open tasks has our mail answered after a mail sync?

A mail of ours answers a task when it goes to somebody else and is later than everything that
opened the task: its creation, its last reopening, and the last mail of its conversation that
asks something. That is a mail from the other side, or one that we wrote only to ourselves. Our
automatic replies do not count.

Only valid Message-IDs join mails. A conversation with an unusable date cannot close a task.
"""

import math
from collections import Counter, defaultdict
from datetime import datetime, timezone
from typing import Any, Collection, Dict, FrozenSet, List, NamedTuple, Optional, Set, Tuple
from typing import TYPE_CHECKING

from zylch.storage.models import Email, TaskItem
from zylch.utils.msgid import first_identifier, is_message_id, read_identifiers

if TYPE_CHECKING:
    from zylch.storage.storage import Storage

ACTOR = "sync.email.user_replied"


class OpenTask(NamedTuple):
    id: str
    expected: tuple  # creation and last reopening
    reply: str  # our mail that answers it
    mailboxes: FrozenSet[str]  # those that hold a part of its conversation


def addresses(header: Any) -> List[str]:
    """The addresses of a stored To or Cc, in lower case."""
    if isinstance(header, list):
        header = ", ".join(header)
    found = []
    for address in (header or "").split(","):
        address = address.strip().lower()
        if "<" in address and ">" in address:
            address = address.split("<")[1].split(">")[0].strip()
        if address:
            found.append(address)
    return found


def only_to_us(to_email: Any, ours: Collection[str]) -> bool:
    """True when every address in To is one of ours: such a mail answers nobody."""
    recipients = addresses(to_email)
    return bool(recipients) and all(address in ours for address in recipients)


def _plain(identifier: Any) -> str:
    name = first_identifier(identifier)
    return name if is_message_id(name) else ""


def _conversations(owner_id: str):
    from zylch.storage.database import get_session
    from zylch.storage.storage import Storage

    with get_session() as session:
        mails = session.query(
            Email.id, Email.mailbox_id, Email.thread_id, Email.message_id_header,
            Email.original_message_id, Email.in_reply_to, Email.from_email,
            Email.to_email, Email.cc_email, Email.date_timestamp, Email.is_auto_reply, Email.reply_to, Email.references,
        ).filter(Email.owner_id == owner_id, Storage.active_mailbox_filter(owner_id)).order_by(Email.created_at, Email.id).all()
    return mails, _roots(mails)


def _roots(mails):
    parent: Dict[str, str] = {}

    def root(name: str) -> str:
        parent.setdefault(name, name)
        while parent[name] != name:
            parent[name] = name = parent[parent[name]]
        return name

    for mail in mails:
        row = f"row:{mail.id}"
        for header in (mail.thread_id, mail.message_id_header, mail.original_message_id, mail.in_reply_to, mail.references):
            for name in read_identifiers(header):
                if "@" not in name or is_message_id(name):
                    parent[root(name)] = root(row)
    return root


def standalone_mail_ids(owner_id: str) -> Set[str]:
    """Mail alone in its known conversation, for the paid recipient fallback."""
    mails, root = _conversations(owner_id)
    counts = Counter(root(f"row:{mail.id}") for mail in mails)
    return {str(mail.id) for mail in mails if counts[root(f"row:{mail.id}")] == 1
            and _plain(mail.thread_id) in {_plain(mail.message_id_header), _plain(mail.original_message_id)}
            and _plain(mail.thread_id)}


def open_tasks(owner_id: str, ours: Collection[str]) -> List[OpenTask]:
    from zylch.qonto.task_access import ordinary_tasks
    from zylch.storage.database import get_session
    from zylch.storage.storage import REOPEN_DEDUP_SKIP_DAYS

    with get_session() as session:
        tasks = session.query(TaskItem.id, TaskItem.created_at, TaskItem.dedup_skip_until,
                              TaskItem.sources).filter(ordinary_tasks(owner_id),
                              TaskItem.completed_at.is_(None)).order_by(TaskItem.created_at, TaskItem.id).all()
        if not tasks:
            return []
        identities = session.query(Email.id, Email.thread_id, Email.in_reply_to,
                                   Email.message_id_header, Email.original_message_id, Email.from_email, Email.references).filter(
            Email.owner_id == owner_id
        ).all()
    mails, root = _conversations(owner_id)
    row_ids = {str(mail.id) for mail in mails}
    now = datetime.now(timezone.utc).timestamp()
    asked: Dict[str, float] = {}
    uncertain = set()
    senders: Dict[str, str] = {}
    collisions = set()
    # Removed mailboxes supply collision evidence only, never answers.
    for mail in identities:
        sender = (mail.from_email or "").strip().lower()
        for header in (mail.message_id_header, mail.original_message_id):
            name = _plain(header)
            if name and senders.setdefault(name, sender) != sender:
                collisions.add(name)
    if collisions:
        all_root = _roots(identities)
        ambiguous = {all_root(name) for name in collisions}
        uncertain.update(root(f"row:{mail.id}") for mail in mails
                         if all_root(f"row:{mail.id}") in ambiguous)
    replied: Dict[str, Tuple[float, str]] = {}
    held: Dict[str, Set[str]] = defaultdict(set)
    for mail in mails:
        place, when = root(f"row:{mail.id}"), mail.date_timestamp
        held[place].add(mail.mailbox_id)
        if not isinstance(when, (int, float)) or not math.isfinite(when) or not 0 < when <= now:
            uncertain.add(place)
            continue
        from_us = (mail.from_email or "").lower() in ours
        if from_us and mail.reply_to:
            from zylch.services.person_request import reply_recipients
            from zylch.email.identity import mailbox_addresses
            own = set(ours) | mailbox_addresses(owner_id, include_removed=True)
            routes = reply_recipients(mail._asdict(), own)
            if any(address.lower() not in own for address in routes):
                from_us = False
        if from_us and mail.is_auto_reply:
            continue
        recipients = addresses(mail.to_email) or addresses(mail.cc_email)
        if not from_us or all(address in ours for address in recipients):
            asked[place] = max(asked.get(place, 0), when)
        elif when > replied.get(place, (0, ""))[0]:
            replied[place] = (when, str(mail.id))

    judged = []
    for task in tasks:
        sources = task.sources or {}
        names = [name for name in read_identifiers(sources.get("thread_id"))[:1]
                 if "@" not in name or is_message_id(name)]
        source_ids = sources.get("emails") or []
        if any(str(mail_id) not in row_ids for mail_id in source_ids):
            continue
        names += [f"row:{mail_id}" for mail_id in source_ids]
        places = {root(name) for name in names if name}
        if len(places) != 1 or places & uncertain or task.created_at is None:
            continue
        place = places.pop()
        opened = max(task.created_at.replace(tzinfo=timezone.utc).timestamp(),
                     (task.dedup_skip_until or 0) - REOPEN_DEDUP_SKIP_DAYS * 86400,
                     asked.get(place, 0))
        when, reply = replied.get(place, (0, ""))
        if when > opened:
            judged.append(OpenTask(str(task.id), (task.created_at, task.dedup_skip_until),
                                   reply, frozenset(held[place])))
    return judged


def close_answered_tasks(
    owner_id: str, store: "Storage", complete: Optional[Collection[str]] = None
) -> Tuple[int, int]:
    """Close the answered tasks after a mail sync. Returns how many closed and how many failed.

    ``complete`` names the mailboxes that the sync has read without a failure (None: all). A
    conversation waits while another mailbox holds a part of it, because a newer mail of the
    other side can be missing there. Every sync judges all open tasks again, so it repeats a
    closing that has failed.
    """
    from zylch.storage.database import get_engine

    closed = failed = 0
    # SQLite's data_version detects other connections' commits. Keep this
    # connection for the guarded writes so our own closes don't change it.
    with get_engine().connect() as conn:
        version = conn.exec_driver_sql("PRAGMA data_version").scalar_one()
        conn.rollback()
        for task in open_tasks(owner_id, store.user_set(owner_id)):
            if complete is not None and not task.mailboxes <= set(complete):
                continue
            why = f"our reply {task.reply} is the newest mail of the task's conversation"
            if store.complete_task_item(owner_id, task.id, actor=ACTOR, why=why,
                                        expected=task.expected, snapshot=(conn, version)):
                closed += 1
            else:
                failed += 1
                stale = conn.exec_driver_sql("PRAGMA data_version").scalar_one() != version
                conn.rollback()
                if stale:
                    break  # every remaining decision is stale too
    return closed, failed
