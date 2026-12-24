"""Close the tasks of a conversation as soon as mail sync has stored our reply.

The task detection closes them too, but only inside a paid run that somebody starts.
This needs no model and no run. "Answered" means the same in both places: the newest
mail of the conversation is ours and goes to somebody else. Our automatic replies do
not count.
"""

from datetime import datetime
from typing import Any, Collection, TYPE_CHECKING

from zylch.storage.models import Email

if TYPE_CHECKING:
    from zylch.storage.storage import Storage

#: ``close_actor`` of these closings. The detection writes ``detect.email.user_replied``.
ACTOR = "sync.email.user_replied"


def only_to_us(to_email: Any, ours: Collection[str]) -> bool:
    """True when every address in To is one of ours: such a mail answers nobody."""
    if isinstance(to_email, list):
        to_email = ", ".join(to_email)
    recipients = set()
    for address in (to_email or "").split(","):
        address = address.strip().lower()
        if "<" in address and ">" in address:
            address = address.split("<")[1].split(">")[0].strip()
        if address:
            recipients.add(address)
    return bool(recipients) and all(address in ours for address in recipients)


def close_answered_tasks(owner_id: str, store: "Storage", since: datetime) -> int:
    """Close the tasks of the conversations answered by mail stored since ``since`` (naive UTC).

    A reply is looked at once, when it is stored, so a task that a person reopens or
    writes down later stays open. The reply stays unread for the detection, which also
    closes the other tasks of its recipients. Returns the number of closed tasks.
    """
    from zylch.storage.database import get_session

    ours = store.user_set(owner_id)
    with get_session() as session:
        stored = session.query(Email.thread_id).filter(
            Email.owner_id == owner_id, Email.created_at >= since
        )
        threads = {row.thread_id for row in stored if row.thread_id}
    closed = 0
    for thread_id in threads:
        # At the same second the other side's mail counts as the newer one.
        moment, newest = (0, True), None
        for mail in store.get_thread_emails(owner_id, thread_id):
            from_them = (mail["from_email"] or "").lower() not in ours
            when = (mail["date_timestamp"] or 0, from_them)
            if when >= moment and (from_them or not mail["is_auto_reply"]):
                moment, newest = when, mail
        if newest is None or moment[1] or only_to_us(newest["to_email"], ours):
            continue
        why = f"our reply {newest['id']} is the newest mail of conversation {thread_id}"
        for task in store.get_tasks_by_thread(owner_id, thread_id):
            if not store.complete_task_item(owner_id, task["id"], actor=ACTOR, why=why):
                raise RuntimeError(f"answered task {task['id']} was not closed")
            closed += 1
    return closed
