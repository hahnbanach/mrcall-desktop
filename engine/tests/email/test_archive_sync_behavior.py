"""End-to-end behaviour of the cursor-driven archive sync.

Real EmailArchiveManager, real IMAPClient, real SQLite storage, fake
IMAP server. Each test is one unit of behaviour the July 2026 gap
needed and did not have.

The shape being reproduced: the archive holds a NEWER message, an OLDER
message was never ingested, and the daemon runs every five minutes. The
old floor (`newest stored - 1 day`, day granularity) sat above the
missed message, so every run reported success and found nothing.
"""

import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from tests.email.fake_imap import FakeFolder, build_raw_message, make_client
from zylch.email import sync_cursor

OWNER = "support@example.com"


@pytest.fixture
def storage(tmp_path, monkeypatch):
    db_path = tmp_path / "archive_sync.db"
    monkeypatch.setenv("ZYLCH_DB_PATH", str(db_path))

    from zylch.storage import database as db_mod

    db_mod.dispose_engine()
    db_mod.init_db()

    # Embeddings are irrelevant here and would make every store a model
    # call; the sync path under test never looks at them.
    import zylch.storage.storage as storage_mod

    monkeypatch.setattr(storage_mod, "_generate_email_embedding", lambda email: None)

    from zylch.storage.storage import Storage

    yield Storage()
    db_mod.dispose_engine()


def _archive_row(message_id: str, when: datetime, subject: str = "Already stored"):
    return {
        "id": message_id,
        "thread_id": message_id,
        "from_email": "customer@example.com",
        "from_name": "Customer",
        "to_email": OWNER,
        "cc_email": "",
        "subject": subject,
        "date": when.isoformat(),
        "date_timestamp": int(when.timestamp()),
        "snippet": subject,
        "body_plain": subject,
        "body_html": "",
        "labels": [],
        "message_id_header": message_id,
        "in_reply_to": "",
        "references": "",
    }


def _manager(client, storage):
    from zylch.tools.email_archive import EmailArchiveManager

    return EmailArchiveManager(gmail_client=client, owner_id=OWNER, supabase_storage=storage)


def _cursor(folder="INBOX"):
    """The owner's cursor for the mailbox the manager syncs (its primary)."""
    from zylch.email.mailboxes import default_mailbox_id

    return sync_cursor.get_cursor(OWNER, folder, default_mailbox_id(OWNER))


def _stored_ids(storage):
    return {e["gmail_id"] for e in storage.get_emails(OWNER, limit=500)}


def _criteria_issued(client, folder="INBOX"):
    """The SEARCH criteria the client actually sent for a folder."""
    issued = []
    selected = None
    for command in client._conn.commands:
        if command[0] == "SELECT":
            selected = command[1]
        elif command[0] == "UID" and command[1] == "SEARCH" and selected == folder:
            issued.append(command[-1])
    return issued


# ---------------------------------------------------------------------
# The July shape
# ---------------------------------------------------------------------


def test_older_missed_message_is_found_despite_a_newer_stored_one(storage):
    """The regression, reproduced: newer stored message + older hole.

    Old behaviour: floor = newest stored - 1 day, so a message three
    days older than the newest row was outside every subsequent search.
    New behaviour: the floor is the overlap window (7 days by default)
    and, from the second run onwards, a UID cursor.
    """
    now = datetime.now(timezone.utc)
    newest_stored = now - timedelta(days=1)
    missed = now - timedelta(days=4)
    oldest_stored = now - timedelta(days=100)

    # The hole is unreachable under the old floor by construction.
    assert missed < newest_stored - timedelta(days=1)

    storage.store_emails_batch(
        OWNER,
        [
            _archive_row("<old@example.com>", oldest_stored),
            _archive_row("<newest@example.com>", newest_stored),
        ],
    )

    inbox = FakeFolder(uidvalidity=101)
    inbox.add(41, build_raw_message("<missed@example.com>", subject="Never ingested", date=missed))
    inbox.add(42, build_raw_message("<newest@example.com>", date=newest_stored))
    client = make_client({"INBOX": inbox})

    result = _manager(client, storage).incremental_sync()

    assert result["success"] is True
    assert "<missed@example.com>" in _stored_ids(storage)
    assert result["messages_added"] == 1

    # The floor really was the overlap window, not `newest - 1 day`.
    criteria = _criteria_issued(client)[0]
    floor_used = datetime.strptime(criteria.split('"')[1], "%d-%b-%Y").replace(tzinfo=timezone.utc)
    assert floor_used <= missed
    assert floor_used < newest_stored - timedelta(days=1)


def test_second_run_is_cursor_driven_and_idempotent(storage):
    now = datetime.now(timezone.utc)
    inbox = FakeFolder(uidvalidity=101)
    inbox.add(41, build_raw_message("<a@example.com>", date=now - timedelta(days=2)))
    inbox.add(42, build_raw_message("<b@example.com>", date=now - timedelta(days=1)))
    client = make_client({"INBOX": inbox})
    manager = _manager(client, storage)

    first = manager.incremental_sync()
    assert first["messages_added"] == 2
    assert _cursor().last_uid == 42

    second = manager.incremental_sync()
    assert second["messages_added"] == 0
    assert second["folders"]["INBOX"]["missing"] == 0
    assert "(OR UID 43:*" in _criteria_issued(client)[1]


def test_cursor_catches_a_new_message_whose_date_is_outside_the_window(storage):
    """UID range, not dates, is what makes the sync gap-proof.

    A message can enter a folder with a Date far in the past (a late
    delivery, a message moved in from another mailbox). The date window
    would never see it; the UID cursor does.
    """
    now = datetime.now(timezone.utc)
    inbox = FakeFolder(uidvalidity=101)
    inbox.add(41, build_raw_message("<a@example.com>", date=now - timedelta(days=1)))
    client = make_client({"INBOX": inbox})
    manager = _manager(client, storage)

    manager.incremental_sync()
    assert _cursor().last_uid == 41

    inbox.add(
        42,
        build_raw_message("<late@example.com>", date=now - timedelta(days=60)),
    )
    result = manager.incremental_sync()

    assert "<late@example.com>" in _stored_ids(storage)
    assert result["messages_added"] == 1


# ---------------------------------------------------------------------
# Folder scope
# ---------------------------------------------------------------------


def test_message_that_never_touched_inbox_is_ingested_from_all_mail(storage):
    """Archived/filtered mail was invisible forever under INBOX+Sent."""
    now = datetime.now(timezone.utc)
    inbox = FakeFolder(uidvalidity=101)
    inbox.add(10, build_raw_message("<inboxed@example.com>", date=now - timedelta(hours=2)))

    archive = FakeFolder(uidvalidity=303)
    archive.add(90, build_raw_message("<inboxed@example.com>", date=now - timedelta(hours=2)))
    archive.add(
        91,
        build_raw_message("<filtered@example.com>", subject="Filtered", date=now),
    )
    client = make_client({"INBOX": inbox, '"[Gmail]/All Mail"': archive})

    result = _manager(client, storage).incremental_sync()

    assert "<filtered@example.com>" in _stored_ids(storage)
    assert result["success"] is True


def test_same_message_in_two_folders_is_stored_once(storage):
    """Dedup is by Message-ID, the archive's own key."""
    now = datetime.now(timezone.utc)
    raw = build_raw_message("<shared@example.com>", date=now)
    inbox = FakeFolder(uidvalidity=101, messages={10: raw})
    archive = FakeFolder(uidvalidity=303, messages={90: raw})
    client = make_client({"INBOX": inbox, '"[Gmail]/All Mail"': archive})

    result = _manager(client, storage).incremental_sync()

    rows = [
        e for e in storage.get_emails(OWNER, limit=50) if e["gmail_id"] == "<shared@example.com>"
    ]
    assert len(rows) == 1
    assert result["folders"]['"[Gmail]/All Mail"']["missing"] == 0


ALL_MAIL = '"[Gmail]/All Mail"'
SENT = '"[Gmail]/Sent Mail"'


def _gmail(inbox=None, sent=None, archive=None):
    return make_client(
        {
            "INBOX": inbox or FakeFolder(uidvalidity=101),
            SENT: sent or FakeFolder(uidvalidity=202),
            ALL_MAIL: archive or FakeFolder(uidvalidity=303),
        },
        gmail=True,
    )


def _own(message_id, body="Our reply", days_ago=0.0):
    when = datetime.now(timezone.utc) - timedelta(days=days_ago)
    return build_raw_message(message_id, from_addr=OWNER, body=body, date=when)


def test_flagged_drafts_are_not_ingested_where_the_server_has_no_labels(storage):
    now = datetime.now(timezone.utc)
    archive = FakeFolder(uidvalidity=303)
    archive.add(90, build_raw_message("<real@example.com>", date=now))
    archive.add(91, build_raw_message("<draft@example.com>", subject="Draft reply", date=now))
    archive.drafts = {91}
    client = make_client({"INBOX": FakeFolder(uidvalidity=101), ALL_MAIL: archive})

    result = _manager(client, storage).incremental_sync()

    assert result["folder_errors"] == []
    assert _stored_ids(storage) == {"<real@example.com>"}
    assert "X-GM-LABELS" not in "".join(_criteria_issued(client, ALL_MAIL))


def test_a_draft_gmail_labels_but_does_not_flag_is_not_ingested(storage):
    """An unsent draft must never read as a reply we sent."""
    archive = FakeFolder(uidvalidity=303)
    archive.add(90, build_raw_message("<customer@example.com>", date=datetime.now(timezone.utc)))
    archive.add(91, _own("<draft@example.com>"))
    archive.labels = {91: {"\\Draft"}}
    manager = _manager(_gmail(archive=archive), storage)

    seeded = manager.incremental_sync()
    # The next run searches from the cursor, and the draft was saved again.
    archive.add(92, _own("<draft-saved-again@example.com>"))
    archive.labels[92] = {"\\Draft"}
    by_cursor = manager.incremental_sync()

    assert seeded["folder_errors"] == by_cursor["folder_errors"] == []
    assert _stored_ids(storage) == {"<customer@example.com>"}


@pytest.mark.parametrize("sent_id", ["<sent@example.com>", "<draft@example.com>"])
@pytest.mark.parametrize("days_ago", [0, 60])
def test_a_draft_seen_before_is_stored_once_it_is_sent(storage, sent_id, days_ago):
    """Sending makes a new message, usually under a new Message-ID.

    Sixty days back only the UID cursor can find it; today the dates can too.
    """
    sent, archive = FakeFolder(uidvalidity=202), FakeFolder(uidvalidity=303)
    sent.add(10, _own("<earlier@example.com>", days_ago=1))
    archive.add(91, _own("<draft@example.com>", body="Unfinished"))
    archive.labels = {91: {"\\Draft"}}
    manager = _manager(_gmail(sent=sent, archive=archive), storage)
    manager.incremental_sync()
    assert _stored_ids(storage) == {"<earlier@example.com>"}

    del archive.messages[91], archive.labels[91]
    for folder, uid in ((sent, 11), (archive, 92)):
        folder.add(uid, _own(sent_id, body="Finished", days_ago=days_ago))
        folder.labels[uid] = {"\\Sent"}
    manager.incremental_sync()

    stored = {e["gmail_id"]: e["body_plain"].strip() for e in storage.get_emails(OWNER, limit=50)}
    assert stored == {"<earlier@example.com>": "Our reply", sent_id: "Finished"}


def test_a_sent_mail_that_carries_the_draft_label_is_stored(storage):
    """A message in Sent was sent, whatever other labels it carries."""
    sent, archive = FakeFolder(uidvalidity=202), FakeFolder(uidvalidity=303)
    for folder, uid in ((sent, 10), (archive, 90)):
        folder.add(uid, _own("<sent-draft@example.com>"))
        folder.labels = {uid: {"\\Draft", "\\Sent"}}

    result = _manager(_gmail(sent=sent, archive=archive), storage).incremental_sync()

    assert result["folder_errors"] == []
    assert _stored_ids(storage) == {"<sent-draft@example.com>"}


@pytest.mark.parametrize("refusal", ["capability_fails", "label_search_fails"])
def test_a_label_refusal_holds_all_mail_alone(storage, refusal):
    """All Mail waits and is reported; INBOX and Sent keep syncing."""
    inbox, sent, archive = (FakeFolder(uidvalidity=v) for v in (101, 202, 303))
    inbox.add(40, build_raw_message("<customer@example.com>", date=datetime.now(timezone.utc)))
    sent.add(10, _own("<sent@example.com>"))
    archive.add(91, _own("<draft@example.com>"))
    archive.labels = {91: {"\\Draft"}}
    client = _gmail(inbox=inbox, sent=sent, archive=archive)
    manager = _manager(client, storage)
    manager.incremental_sync()
    before = _cursor(ALL_MAIL).last_uid
    archive.add(92, _own("<draft-saved-again@example.com>"))
    archive.labels[92] = {"\\Draft"}
    setattr(client._conn, refusal, True)

    for uid in (41, 42):
        inbox.add(uid, build_raw_message(f"<later-{uid}@example.com>", date=datetime.now(timezone.utc)))
        sent.add(uid, _own(f"<sent-{uid}@example.com>"))
        result = manager.incremental_sync()

        assert result["success"] is True
        assert [e["folder"] for e in result["folder_errors"]] == [ALL_MAIL]
        assert _cursor(ALL_MAIL).last_uid == before
        assert {f"<later-{uid}@example.com>", f"<sent-{uid}@example.com>"} <= _stored_ids(storage)

    assert not any("draft" in stored for stored in _stored_ids(storage))


def test_inbox_and_sent_ask_nothing_about_labels(storage):
    client = make_client({"INBOX": FakeFolder(uidvalidity=101), SENT: FakeFolder(uidvalidity=202)}, gmail=True)

    assert _manager(client, storage).incremental_sync()["success"] is True
    assert ("CAPABILITY",) not in client._conn.commands


# ---------------------------------------------------------------------
# Loud failures
# ---------------------------------------------------------------------


def test_failed_search_does_not_advance_the_cursor_and_logs_error(storage, caplog):
    now = datetime.now(timezone.utc)
    inbox = FakeFolder(uidvalidity=101)
    inbox.add(41, build_raw_message("<a@example.com>", date=now - timedelta(days=1)))
    client = make_client({"INBOX": inbox})
    manager = _manager(client, storage)

    manager.incremental_sync()
    assert _cursor().last_uid == 41

    inbox.add(42, build_raw_message("<b@example.com>", date=now))
    inbox.search_fails = True

    with caplog.at_level("ERROR"):
        result = manager.incremental_sync()

    assert result["success"] is False
    assert result["folder_errors"][0]["folder"] == "INBOX"
    assert _cursor().last_uid == 41
    assert "<b@example.com>" not in _stored_ids(storage)
    assert any("cursor NOT advanced" in r.message for r in caplog.records)

    # ...and the very next healthy run picks the message up.
    inbox.search_fails = False
    assert manager.incremental_sync()["messages_added"] == 1


def test_partial_fetch_failure_is_counted_and_holds_the_cursor(storage, caplog):
    now = datetime.now(timezone.utc)
    inbox = FakeFolder(uidvalidity=101)
    inbox.add(41, build_raw_message("<a@example.com>", date=now - timedelta(days=2)))
    inbox.add(42, build_raw_message("<broken@example.com>", date=now - timedelta(days=1)))
    inbox.add(43, build_raw_message("<c@example.com>", date=now))
    inbox.fetch_errors = {42}
    client = make_client({"INBOX": inbox})
    manager = _manager(client, storage)

    with caplog.at_level("ERROR"):
        result = manager.incremental_sync()

    folder_result = result["folders"]["INBOX"]
    assert folder_result["failures"] == 1
    assert 42 in (folder_result["fetch_failed_uids"] + folder_result["unresolved_uids"])
    # The cursor stops below the failure even though uid 43 was stored.
    assert _cursor().last_uid == 41
    assert any("holding the cursor at 41" in r.message for r in caplog.records)

    inbox.fetch_errors = set()
    manager.incremental_sync()
    assert "<broken@example.com>" in _stored_ids(storage)
    assert _cursor().last_uid == 43


def test_store_failure_holds_the_cursor(storage, caplog, monkeypatch):
    """A batch that fails to persist must not be treated as ingested."""
    now = datetime.now(timezone.utc)
    inbox = FakeFolder(uidvalidity=101)
    inbox.add(41, build_raw_message("<a@example.com>", date=now))
    client = make_client({"INBOX": inbox})
    manager = _manager(client, storage)

    def explode(*args, **kwargs):
        raise RuntimeError("database is locked")

    monkeypatch.setattr(storage, "store_emails_batch", explode)
    with caplog.at_level("ERROR"):
        result = manager.incremental_sync()

    assert result["folders"]["INBOX"]["failures"] == 1
    assert _cursor().last_uid == 40
    assert any("cursor will not advance past uid 41" in r.message for r in caplog.records)


def test_secondary_folder_failure_does_not_fail_the_whole_sync(storage, caplog):
    """Losing All Mail degrades coverage; losing INBOX is a failure."""
    now = datetime.now(timezone.utc)
    inbox = FakeFolder(uidvalidity=101)
    inbox.add(10, build_raw_message("<a@example.com>", date=now))
    archive = FakeFolder(uidvalidity=303)
    archive.select_fails = True
    client = make_client({"INBOX": inbox, '"[Gmail]/All Mail"': archive})

    with caplog.at_level("ERROR"):
        result = _manager(client, storage).incremental_sync()

    assert result["success"] is True
    assert result["messages_added"] == 1
    assert [e["folder"] for e in result["folder_errors"]] == ['"[Gmail]/All Mail"']


# ---------------------------------------------------------------------
# UIDVALIDITY
# ---------------------------------------------------------------------


def test_uidvalidity_change_resets_the_cursor_loudly(storage, caplog):
    """Renumbering makes every stored UID meaningless — say so, re-seed."""
    now = datetime.now(timezone.utc)
    inbox = FakeFolder(uidvalidity=101)
    inbox.add(41, build_raw_message("<a@example.com>", date=now - timedelta(days=1)))
    client = make_client({"INBOX": inbox})
    manager = _manager(client, storage)

    manager.incremental_sync()
    assert _cursor().uidvalidity == 101

    # The server renumbers: same messages, brand new UID space.
    inbox.uidvalidity = 999
    inbox.messages = {
        7: build_raw_message("<a@example.com>", date=now - timedelta(days=1)),
        8: build_raw_message("<after-renumber@example.com>", date=now),
    }

    with caplog.at_level("ERROR"):
        result = manager.incremental_sync()

    assert any("UIDVALIDITY CHANGED" in r.message for r in caplog.records)
    cursor = _cursor()
    assert cursor.uidvalidity == 999
    assert cursor.last_uid == 8
    assert "<after-renumber@example.com>" in _stored_ids(storage)
    assert result["messages_added"] == 1


def test_empty_folder_anchors_the_cursor_at_uidnext(storage):
    """A seed run that matches nothing still records a position."""
    client = make_client({"INBOX": FakeFolder(uidvalidity=101)})
    result = _manager(client, storage).incremental_sync()

    assert result["success"] is True
    cursor = _cursor()
    assert cursor is not None
    assert cursor.last_uid == 0


# ─── A stored reply closes the task of its conversation ──────────────────

CUSTOMER = "<customer@example.com>"


def _in_conversation(message_id, sender=OWNER, to="customer@example.com", hours_ago=0.0, header=""):
    when = datetime.now(timezone.utc) - timedelta(hours=hours_ago)
    raw = build_raw_message(message_id, from_addr=sender, to_addr=to, date=when)
    return raw.replace(b"Subject:", f"References: {CUSTOMER}\r\n{header}Subject:".encode(), 1)


def _sync(client, storage):
    from zylch.services.sync_service import SyncService

    service = SyncService(
        email_archive=_manager(client, storage), owner_id=OWNER, supabase_storage=storage
    )
    assert asyncio.run(service.sync_emails())["success"]


@pytest.fixture
def waiting(storage, monkeypatch):
    """A customer's stored mail, its mailbox, and the task made from it two hours ago."""
    from zylch.storage.database import get_session
    from zylch.storage.models import TaskItem

    monkeypatch.setenv("EMAIL_ADDRESS", OWNER)
    archive, sent = FakeFolder(uidvalidity=303), FakeFolder(uidvalidity=202)
    archive.add(90, _in_conversation(CUSTOMER, "customer@example.com", OWNER, hours_ago=3))
    client = _gmail(archive=archive, sent=sent)
    _sync(client, storage)
    (mail,) = storage.get_thread_emails(OWNER, CUSTOMER)
    task = {
        "event_type": "email",
        "event_id": mail["id"],
        "contact_email": mail["from_email"],
        "title": "Answer the customer",
        "action_required": True,
        "sources": {"emails": [mail["id"]], "thread_id": mail["thread_id"]},
    }
    assert storage.store_task_item(OWNER, task)
    made = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=2)
    with get_session() as session:
        session.query(TaskItem).update({"created_at": made})

    def closed_by():
        (stored,) = storage.get_tasks_by_thread(OWNER, mail["thread_id"], open_only=False)
        return stored["id"], stored["completed_at"] and stored["close_actor"]

    return client, archive, sent, closed_by


def test_a_draft_keeps_the_task_open_and_the_sent_reply_closes_it(storage, waiting):
    """The sync alone does it: no detection runs and no model is configured."""
    client, archive, sent, closed_by = waiting
    archive.add(91, _in_conversation("<draft@example.com>"))
    archive.labels = {91: {"\\Draft"}}
    _sync(client, storage)
    task_id, actor = closed_by()
    assert actor is None

    sent.add(7, _in_conversation("<sent@example.com>"))
    _sync(client, storage)
    assert closed_by() == (task_id, "sync.email.user_replied")

    storage.reopen_task_item(OWNER, task_id)
    _sync(client, storage)
    assert closed_by() == (task_id, None)


@pytest.mark.parametrize(
    "last",
    [
        {"sender": "customer@example.com", "to": OWNER},
        {"header": "Auto-Submitted: auto-replied\r\n"},
        {"to": f"Support <{OWNER}>"},
    ],
    ids=["the customer wrote again", "our automatic reply", "a mail to ourselves"],
)
def test_a_mail_that_answers_nobody_keeps_the_task_open(storage, waiting, last):
    client, archive, sent, closed_by = waiting
    if "sender" in last:
        sent.add(7, _in_conversation("<sent@example.com>", hours_ago=1))
    archive.add(92, _in_conversation("<last@example.com>", **last))
    _sync(client, storage)
    assert "<last@example.com>" in _stored_ids(storage)
    assert closed_by()[1] is None


def test_a_task_waits_while_a_folder_cannot_be_read(storage, waiting):
    client, archive, sent, closed_by = waiting
    archive.search_fails = True
    sent.add(7, _in_conversation("<sent@example.com>"))
    _sync(client, storage)
    assert "<sent@example.com>" in _stored_ids(storage)
    assert closed_by()[1] is None

    archive.search_fails = False
    _sync(client, storage)
    assert closed_by()[1] == "sync.email.user_replied"


def test_a_closing_that_fails_stops_nothing_and_is_repeated(storage, waiting, monkeypatch, caplog):
    client, _archive, sent, _closed_by = waiting
    second = {"event_type": "manual", "event_id": "second", "title": "Send the contract"}
    second |= {"action_required": True, "sources": {"thread_id": CUSTOMER}}
    assert storage.store_task_item(OWNER, second)
    from zylch.storage.database import get_session
    from zylch.storage.models import TaskItem

    with get_session() as session:
        session.query(TaskItem).filter_by(event_id="second").update({
            "created_at": datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=1.5)
        })
    close, asked = storage.complete_task_item, []

    def refuse_the_first(owner_id, task_id, **why):
        asked.append(task_id)
        return len(asked) > 1 and close(owner_id, task_id, **why)

    monkeypatch.setattr(storage, "complete_task_item", refuse_the_first)
    sent.add(7, _in_conversation("<sent@example.com>", hours_ago=1))
    _sync(client, storage)
    assert "could not close the tasks of answered conversations" in caplog.text
    (left,) = storage.get_tasks_by_thread(OWNER, CUSTOMER, open_only=True)
    assert asked[0] == left["id"] and len(asked) == 2

    _sync(client, storage)
    assert storage.get_tasks_by_thread(OWNER, CUSTOMER, open_only=True) == []


def test_sync_closes_task_after_legacy_encoded_long_reply(storage, monkeypatch):
    from email import policy
    from email.message import EmailMessage
    from zylch.storage.database import get_session
    from zylch.storage.models import TaskItem

    monkeypatch.setenv("EMAIL_ADDRESS", OWNER)
    ids = [f"<{index:02d}" + "x" * 230 + "@example.test>" for index in range(19)]
    root, target = ids[0], ids[-1]
    archive, sent = FakeFolder(uidvalidity=303), FakeFolder(uidvalidity=202)
    raw = build_raw_message(target, from_addr="customer@example.com", to_addr=OWNER,
                            date=datetime.now(timezone.utc) - timedelta(hours=3))
    raw = raw.replace(b"Subject:", b"References: " + b"\r\n ".join(mid.encode() for mid in ids[:-1])
                      + b"\r\nSubject:", 1)
    archive.add(90, raw)
    client = _gmail(archive=archive, sent=sent)
    _sync(client, storage)
    (mail,) = storage.get_thread_emails(OWNER, root)
    assert storage.store_task_item(OWNER, {"event_type": "email", "event_id": mail["id"],
        "contact_email": mail["from_email"], "title": "Answer the customer",
        "action_required": True, "sources": {"emails": [mail["id"]], "thread_id": root}})
    with get_session() as session:
        session.query(TaskItem).update({"created_at": datetime.now(timezone.utc).replace(tzinfo=None)
                                        - timedelta(hours=2)})
    reply = EmailMessage(policy=policy.SMTP)
    reply["From"], reply["To"] = OWNER, "customer@example.com"
    reply["Date"] = datetime.now(timezone.utc)
    reply["Message-ID"] = "<long-sent@example.test>"
    reply["In-Reply-To"], reply["References"] = target, " ".join(ids)
    reply.set_content("Already answered")
    legacy = reply.as_bytes()
    assert b"=?utf-8?" in legacy
    sent.add(7, legacy)
    _sync(client, storage)
    (task,) = storage.get_tasks_by_thread(OWNER, root, open_only=False)
    assert task["completed_at"] and task["close_actor"] == "sync.email.user_replied"
