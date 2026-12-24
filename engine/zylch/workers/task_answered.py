"""Which open tasks has our mail answered? One rule for every mail sync and for the paid detection.

A mail of ours answers a task when it goes to somebody else and is later than everything that
opened the task: its creation, its last reopening, and the last mail of its conversation that
asks something. That is a mail from the other side, or one that we wrote only to ourselves. Our
automatic replies do not count.

A conversation is every mail joined by a thread ID or by In-Reply-To. The copies of one mail in
two mailboxes can carry different thread IDs, and a reply names only one of them.
"""

import math
from collections import defaultdict
from datetime import timezone
from typing import Any, Collection, Dict, FrozenSet, List, Mapping, NamedTuple, Optional, Set, Tuple
from typing import TYPE_CHECKING

from zylch.storage.models import Email, TaskItem
from zylch.utils.msgid import is_message_id, unescape_ids

if TYPE_CHECKING:
    from zylch.storage.storage import Storage

#: ``close_actor`` of the closings after a sync. The detection writes ``detect.email.user_replied``.
ACTOR = "sync.email.user_replied"


class OpenTask(NamedTuple):
    id: str
    contact: str
    opened: float  # a mail of ours answers the task only when it is later than this
    reply: Optional[str]  # our mail that answers it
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
    return unescape_ids(str(identifier or "")).strip()


def _opened(task: Any, made_from: Mapping[str, float]) -> float:
    """The task's creation or its last reopening, whichever is later."""
    from zylch.storage.storage import REOPEN_DEDUP_SKIP_DAYS

    created = made_from.get(task.event_id)
    if created is None and task.created_at:
        created = task.created_at.replace(tzinfo=timezone.utc).timestamp()
    # A reopening is stored only as the end of the protection that it starts.
    reopened = (task.dedup_skip_until or 0) - REOPEN_DEDUP_SKIP_DAYS * 24 * 3600
    return max(math.inf if created is None else created, reopened)


def open_tasks(
    owner_id: str, ours: Collection[str], made_from: Optional[Mapping[str, float]] = None
) -> List[OpenTask]:
    """The open tasks, oldest first, each with the mail of ours that has answered it.

    ``made_from`` holds the mails that a detection run has just turned into tasks, with their
    dates. The model saw only the thread of such a mail, so its task counts from that date.
    """
    from zylch.qonto.task_access import ordinary_tasks
    from zylch.storage.database import get_session
    from zylch.storage.storage import Storage

    with get_session() as session:
        tasks = (
            session.query(
                TaskItem.id,
                TaskItem.event_id,
                TaskItem.contact_email,
                TaskItem.created_at,
                TaskItem.dedup_skip_until,
                TaskItem.sources,
            )
            .filter(ordinary_tasks(owner_id), TaskItem.completed_at.is_(None))
            .order_by(TaskItem.created_at, TaskItem.id)
            .all()
        )
        if not tasks:
            return []
        mails = (
            session.query(
                Email.id,
                Email.mailbox_id,
                Email.thread_id,
                Email.message_id_header,
                Email.original_message_id,
                Email.in_reply_to,
                Email.from_email,
                Email.to_email,
                Email.date_timestamp,
                Email.is_auto_reply,
            )
            .filter(Email.owner_id == owner_id, Storage.active_mailbox_filter(owner_id))
            .order_by(Email.created_at, Email.id)  # of two copies, the first stored one answers
            .all()
        )

    parent: Dict[str, str] = {}

    def conversation(name: str) -> str:
        parent.setdefault(name, name)
        while parent[name] != name:
            parent[name] = name = parent[parent[name]]
        return name

    threads: Dict[str, str] = {}
    for mail in mails:
        threads[str(mail.id)] = thread = _plain(mail.thread_id) or str(mail.id)
        for header in (mail.message_id_header, mail.original_message_id, mail.in_reply_to):
            name = _plain(header)
            if is_message_id(name):  # free text would join strangers
                parent[conversation(name)] = conversation(thread)

    asked: Dict[str, float] = {}
    replied: Dict[str, Tuple[float, str]] = {}
    held: Dict[str, Set[str]] = defaultdict(set)
    for mail in mails:
        place, when = conversation(threads[str(mail.id)]), mail.date_timestamp or 0
        held[place].add(mail.mailbox_id)
        from_us = (mail.from_email or "").lower() in ours
        if from_us and mail.is_auto_reply:
            continue
        if not from_us or only_to_us(mail.to_email, ours):
            asked[place] = max(asked.get(place, 0), when)
        elif when > replied.get(place, (0, ""))[0]:
            replied[place] = (when, str(mail.id))

    judged = []
    for task in tasks:
        sources = task.sources or {}
        names = [_plain(sources.get("thread_id"))]
        names += [threads.get(str(mail_id), "") for mail_id in sources.get("emails") or []]
        places = {conversation(name) for name in names if name}
        opened = max([_opened(task, made_from or {}), *(asked.get(place, 0) for place in places)])
        when, reply = max((replied[place] for place in places if place in replied), default=(0, ""))
        judged.append(
            OpenTask(
                id=str(task.id),
                contact=(task.contact_email or "").lower(),
                opened=opened,
                reply=reply if when > opened else None,
                mailboxes=frozenset().union(*(held.get(place, ()) for place in places)),
            )
        )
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
    closed = failed = 0
    for task in open_tasks(owner_id, store.user_set(owner_id)):
        if task.reply is None or (complete is not None and not task.mailboxes <= set(complete)):
            continue
        why = f"our reply {task.reply} is the newest mail of the task's conversation"
        if store.complete_task_item(owner_id, task.id, actor=ACTOR, why=why):
            closed += 1
        else:
            failed += 1
    return closed, failed
