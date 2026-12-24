"""Which open tasks has our mail answered (``zylch/workers/task_answered.py``)?

Storage is real, on one SQLite file per test. Only the model's answers are made up.
"""

import time
from datetime import datetime, timedelta, timezone

import pytest

from tests.workers.test_task_hygiene import (  # noqa: F401  (fresh_db is a fixture)
    _decision,
    _insert_email,
    _make_email_worker,
    _task_processed_at,
    fresh_db,
)
from zylch.storage import Storage
from zylch.storage.database import get_session
from zylch.storage.models import Email, TaskItem
from zylch.workers.task_answered import close_answered_tasks
from zylch.workers.task_creation_email import analyze_recent_email_events

OWNER, US, CUSTOMER = "owner", "alice@example.com", "a@client.test"


@pytest.fixture
def store(fresh_db, monkeypatch):  # noqa: F811
    from zylch.config import settings

    monkeypatch.setenv("EMAIL_ADDRESS", US)
    # Settings are built once, with the address that the first test of the process had set.
    monkeypatch.setattr(settings, "email_address", US)
    return Storage()


def _mail(name, hours_ago, ours=False, **columns):
    """Store `<name@test>`. The detection has already read the customer's mails."""
    columns = {
        "from_email": US if ours else CUSTOMER,
        "to_email": CUSTOMER if ours else US,
        "message_id_header": f"<{name}@test>",
        "thread_id": f"<{name}@test>",
        "task_processed_at": None if ours else datetime.now(timezone.utc),
        **columns,
    }
    _insert_email(OWNER, email_id=name, age_days=hours_ago / 24, **columns)


def _task(mail, hours_ago, **sources):
    """An open task that was made from a stored mail so many hours ago. Returns its ID."""
    task = {"event_type": "email", "event_id": mail, "contact_email": CUSTOMER, "title": mail}
    task |= {"action_required": True, "sources": {"emails": [mail], **sources}}
    assert Storage().store_task_item(OWNER, task)
    created = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=hours_ago)
    with get_session() as session:
        stored = session.query(TaskItem).filter(TaskItem.event_id == mail).one()
        stored.created_at = created
        return str(stored.id)


def _tasks():
    """The mail of every task, with the actor that closed the task or None."""
    with get_session() as session:
        rows = session.query(TaskItem.event_id, TaskItem.completed_at, TaskItem.close_actor)
        return {mail: closed and actor for mail, closed, actor in rows}


async def _detect(*decisions):
    await analyze_recent_email_events(_make_email_worker(OWNER, US, list(decisions)))


SYNC, DETECTION = "sync.email.user_replied", "detect.email.user_replied"


@pytest.mark.parametrize(
    "reply, actor",
    [
        ({"thread_id": "<first@test>"}, SYNC),
        ({"thread_id": "&lt;first@test&gt;"}, SYNC),
        ({"thread_id": "<asked@test>"}, SYNC),
        ({"in_reply_to": "<asked@test>"}, SYNC),
        ({"in_reply_to": "&lt;asked@test&gt;"}, SYNC),
        ({"in_reply_to": "Your message"}, None),
    ],
    ids=["its thread", "its thread, escaped", "its mail", "In-Reply-To", "escaped", "free text"],
)
def test_a_reply_answers_the_conversation_it_belongs_to(store, reply, actor):
    _mail("asked", 5, thread_id="<first@test>", in_reply_to="Your message")
    _task("asked", 4)
    _mail("reply", 3, ours=True, **reply)
    assert close_answered_tasks(OWNER, store) == (int(actor is not None), 0)
    assert _tasks() == {"asked": actor}


def test_a_reply_does_not_answer_a_task_that_was_made_after_it(store):
    _mail("asked", 5)
    _task("asked", 2)
    _mail("reply", 3, ours=True, thread_id="<asked@test>")
    assert close_answered_tasks(OWNER, store) == (0, 0)


def test_of_two_mails_in_one_second_the_customers_counts_as_the_later_one(store):
    _mail("asked", 5)
    _task("asked", 4)
    _mail("reply", 3, ours=True, thread_id="<asked@test>")
    with get_session() as session:
        session.query(Email).update({"date_timestamp": int(time.time())})
    assert close_answered_tasks(OWNER, store) == (0, 0)


@pytest.mark.asyncio
@pytest.mark.parametrize("actor", [SYNC, DETECTION])
async def test_one_mail_under_two_thread_ids_is_one_conversation(store, actor):
    """The task hangs on one copy and our reply on the other one. The older question of the
    same customer has no answer yet."""
    _mail("other", 9)
    _task("other", 8)
    _mail("asked", 5, thread_id="<first@test>")
    _task("asked", 4, thread_id="<first@test>")
    _mail("copy", 5, message_id_header="<asked@test>", thread_id="<asked@test>")
    answers = {"thread_id": "<asked@test>", "in_reply_to": "<asked@test>"}
    _mail("reply", 3, ours=True, references="<asked@test>", **answers)
    if actor == SYNC:
        assert close_answered_tasks(OWNER, store) == (1, 0)
    else:
        await _detect()
    assert _tasks() == {"other": None, "asked": SYNC if actor == SYNC else None}


@pytest.mark.asyncio
async def test_the_detection_does_not_close_a_reopened_task_with_the_same_reply(store):
    _mail("asked", 5)
    task_id = _task("asked", 4)
    _mail("reply", 3, ours=True, thread_id="<asked@test>")
    assert close_answered_tasks(OWNER, store) == (1, 0)
    store.reopen_task_item(OWNER, task_id)

    await _detect()

    assert _task_processed_at(OWNER, "reply") is not None
    assert _tasks() == {"asked": None}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "hours_ago, columns, actor",
    [
        (3, {}, DETECTION),
        (3, {"to_email": "boss@client.test", "cc_email": f"A <{CUSTOMER}>"}, DETECTION),
        (6, {}, DETECTION),
        (3, {"thread_id": "<settled@test>", "in_reply_to": "<settled@test>"}, None),
        (3, {"thread_id": "<settled@test>", "references": "<settled@test>"}, None),
        (3, {"thread_id": "<settled@test>"}, None),
    ],
    ids=["later", "later, in Cc", "earlier", "answers another mail", "references another mail", "same thread"],
)
async def test_only_a_standalone_mail_closes_the_task_of_its_recipient(
    store, hours_ago, columns, actor
):
    _mail("settled", 9)
    _mail("asked", 5)
    _task("asked", 4)
    _mail("ours", hours_ago, ours=True, **columns)
    assert close_answered_tasks(OWNER, store) == (0, 0)  # the sync knows only conversations

    await _detect()

    assert _tasks() == {"asked": actor}


@pytest.mark.asyncio
async def test_our_later_mail_closes_a_task_that_the_same_run_has_made(store):
    """The model saw only the thread of the customer's mail."""
    _mail("asked", 5, task_processed_at=None)
    _mail("ours", 3, ours=True)
    await _detect(_decision())
    assert _tasks() == {"asked": DETECTION}


@pytest.mark.parametrize("known_by", ["its mail", "its sources"])
def test_a_task_is_found_under_every_form_of_its_thread_id(store, known_by):
    escaped = {"thread_id": "&lt;first@test&gt;"}
    _mail("asked", 5, **(escaped if known_by == "its mail" else {}))
    task_id = _task("asked", 4, **(escaped if known_by == "its sources" else {}))
    found = store.get_tasks_by_thread(OWNER, "<first@test>", open_only=True)
    assert [task["id"] for task in found] == [task_id]


@pytest.mark.parametrize("columns", [{}, {"ours": True}, {"ours": True, "is_auto_reply": True}])
def test_any_undated_mail_in_conversation_defers_closure(store, columns):
    _mail("asked", 5)
    _task("asked", 4)
    _mail("reply", 3, ours=True, thread_id="<asked@test>")
    _mail("undated", 1, thread_id="<asked@test>", with_timestamp=False, **columns)
    assert close_answered_tasks(OWNER, store) == (0, 0)


@pytest.mark.parametrize("field, value", [("thread_id", "Re:"), ("thread_id", "<x@@test>"),
                                          ("in_reply_to", "<x@@test>")])
def test_malformed_ids_do_not_join_unrelated_mail(store, field, value):
    _mail("asked", 5, **{field: value})
    _task("asked", 4)
    _mail("reply", 3, ours=True, **{field: value})
    assert close_answered_tasks(OWNER, store) == (0, 0)


@pytest.mark.parametrize("change", ["reopen", "created", "completed", "new_mail", "sources"])
def test_closure_requires_the_same_open_task_at_write(store, monkeypatch, change):
    _mail("asked", 5)
    task_id = _task("asked", 4)
    _mail("reply", 3, ours=True, thread_id="<asked@test>")
    if change == "sources":
        _mail("other", 1)
    complete = store.complete_task_item

    def change_first(*args, **kwargs):
        if change == "reopen":
            assert store.reopen_task_item(OWNER, task_id)
        elif change == "completed":
            assert complete(OWNER, task_id, actor="human", why="Done")
        elif change == "new_mail":
            _mail("newer", 1, thread_id="<asked@test>")
        elif change == "sources":
            with get_session() as session:
                session.query(TaskItem).filter_by(id=task_id).update({
                    "sources": {"emails": ["asked", "other"]}
                })
        else:
            with get_session() as session:
                session.query(TaskItem).filter_by(id=task_id).update({
                    "created_at": datetime.now(timezone.utc).replace(tzinfo=None)
                })
        return complete(*args, **kwargs)

    monkeypatch.setattr(store, "complete_task_item", change_first)
    assert close_answered_tasks(OWNER, store)[0] == 0
    assert _tasks() == {"asked": "human" if change == "completed" else None}



def test_self_addressed_cc_without_to_cannot_close_a_task(store):
    _mail("asked", 5)
    _task("asked", 4)
    _mail("ours", 3, ours=True, to_email="", cc_email=US, thread_id="<asked@test>")
    assert close_answered_tasks(OWNER, store) == (0, 0)


def test_own_closures_do_not_invalidate_other_judged_tasks(store):
    for name in ("one", "two"):
        _mail(name, 5)
        _task(name, 4)
        _mail(f"reply-{name}", 3, ours=True, thread_id=f"<{name}@test>")
    assert close_answered_tasks(OWNER, store) == (2, 0)


@pytest.mark.parametrize("sender", [CUSTOMER, "b@client.test"])
@pytest.mark.parametrize("removed", [False, True])
def test_shared_message_id_only_closes_for_copies_of_the_same_sender(store, sender, removed):
    from zylch.storage.models import Mailbox

    with get_session() as session:
        session.add(Mailbox(id="second", owner_id=OWNER, address="second@example.com",
                            removed_at=datetime.now(timezone.utc) if removed else None))
    _mail("first", 5, message_id_header="<shared@test>", thread_id="<first@test>")
    _mail("second", 5, mailbox_id="second", from_email=sender,
          message_id_header="<shared@test>", thread_id="<second@test>")
    _task("first", 4)
    _task("second", 4)
    with get_session() as session:
        session.query(TaskItem).filter_by(event_id="second").update({"contact_email": sender})
    _mail("reply", 3, ours=True, thread_id="<second@test>" if removed else "<first@test>",
          in_reply_to="<shared@test>", to_email=sender if removed else CUSTOMER)
    store.user_set(OWNER)  # initialize the lazy identity lookup before taking the snapshot
    expected = SYNC if sender == CUSTOMER else None
    assert close_answered_tasks(OWNER, store) == ((1 if removed else 2) if expected else 0, 0)
    assert _tasks() == {"first": expected, "second": None if removed else expected}


def test_collision_in_removed_mailbox_defers_subsequent_active_conversation(store):
    from zylch.storage.models import Mailbox

    with get_session() as session:
        session.add(Mailbox(id="former", owner_id=OWNER, address="former@example.com",
                            removed_at=datetime.now(timezone.utc)))
    _mail("former", 8, mailbox_id="former", message_id_header="<shared@test>",
          thread_id="<former-root@test>")
    _mail("other", 7, from_email="b@client.test", message_id_header="<shared@test>")
    _mail("later", 5, thread_id="<former-root@test>")
    _task("later", 4)
    _mail("reply", 3, ours=True, thread_id="<former-root@test>", in_reply_to="<later@test>")
    assert close_answered_tasks(OWNER, store) == (0, 0)
    assert _tasks() == {"later": None}
