#!/usr/bin/env python3
"""Move unsent drafts that mail sync stored as sent mail out of `emails`, reversibly.

Before hosted-engine-0.1.57.dev88 mail sync stored Gmail's drafts under our
address, and every reader of `emails` takes such a row for our reply. This moves
the rows proven to be drafts to `quarantined_draft_rows` and reopens tasks that
such a row closed. The mailbox is only read.

    preview           what would move and why, with a digest
    apply DIGEST      move exactly that, after a backup file
    restore DIGEST    put one run's rows back
    tasks TASK ...    was the customer answered since? changes nothing
    reopen TASK ...   the same, and reopen the tasks without an answer

`preview --second` and `apply --second DIGEST` come after that run. They move the
rows it left: drafts recognised by their form, by the series they were written in
or by a later version, and, marked `undecided`, the rows without any proof that
make a conversation look answered.

TASK is an ID or its first eight or more characters. Until the engine runs the
release that keeps the lock on its database, stop it first, also for `preview` and
`tasks`: it can lose that lock, and then the next process that closes the database
deletes the engine's log, even one that only reads.
docs/execution-plans/2026-12-24-draft-not-sent.md says what to check before the
stop. Use the Python of the engine's release (dev88 or later: an older sync stores
the current drafts again), its own user and its own resolver:

    sudo systemd-run --quiet --pipe --wait --collect --uid=$USER_OF_PROFILE \\
      -p BindReadOnlyPaths=/etc/mrcalld/egress/$USER_OF_PROFILE/resolv.conf:/etc/resolv.conf \\
      $RELEASE/venv/bin/python -P - --profile-dir $PROFILE_DIR preview < repair_draft_rows.py

`apply` and `restore` are one transaction each, so a run that was killed can be
repeated. `preview` and `tasks` cannot write.
"""

from __future__ import annotations

import argparse
import hashlib
import imaplib
import json
import os
import re
import sqlite3
import sys
import time
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

# The first release that synced All Mail, where Gmail shows its drafts.
STORED_SINCE = "2026-08-01"
DRAFT_LABEL = r'X-GM-LABELS "\\Draft"'
QUARANTINE = "quarantined_draft_rows"
# A twin was sent from two minutes before to fourteen days after its draft was saved.
TWIN_BEFORE, TWIN_AFTER = 120, 14 * 86400
# The drafts that docs/execution-plans/2026-12-24-draft-not-sent.md names, because nothing else proves them.
NAMED = frozenset({
    "8ac41c38-311f-4c66-a047-eabbca46a836", "487b69b9-0da3-416e-a859-5ecec622d801",
    "24f159c8-8535-4e40-90d8-164db752949b", "d6c43a41-a6ee-4533-b07d-889e65d7e668",
    "37fd4628-1319-408b-83b8-11cbd2aeb56b", "e490bc28-e2c3-4032-a57a-6188b4ff8b30",
})
# The second run. A form counts as a draft's only against this many mails really sent from the mailbox.
SENT_TO_COMPARE = 50
# A program saves one draft after another; nobody sends that many mails by hand at this pace.
SERIES_GAP, SERIES_SIZE = 60, 5
# Share of a draft's three-word runs that its later version repeats.
SAME_TEXT = 0.8
# Drafts whose evidence this script cannot read, such as the engine's log; the same plan names it for each.
NAMED_SECOND = frozenset({
    "ae45b244-8021-4599-aa9b-f323b852be43", "567e39d7-684d-4d73-99c6-1237bca6f88a",
    "ccb5e3d4-0393-4f25-9d95-829c07351d25", "e56f2677-849f-48d9-9a91-b51caa7abf7c",
    "695e7d86-b6e9-417f-bee9-88fda833149e", "858d2759-6941-4983-94d5-445fe698f684",
    "594b0d16-6a99-4e54-8e30-21e0c397c83f", "61c337fd-c47f-4bbe-b189-b26267daa7ec",
    "ca7cc021-7599-426b-8f7e-1605fd15eea7", "2c06a385-4ce9-4918-93bf-5defa3ab1a05",
    "17e53600-a19f-4f02-85b8-f9e38527c2b9", "919ed484-baa2-4517-92ac-4a47dbea71ed",
    "3ffb42f8-9ef0-494d-afcc-78f01e742a5b", "929c2dad-0ef0-4d6f-bc5e-ecec925b9b79",
    "fd0f5897-6146-4413-b4ec-2f38907a4104", "bcd71b38-a169-4403-bfde-d59eed929674",
    "769a1f8e-d1ed-4dc3-8abf-3714f6906273", "604d799b-ff6a-4d23-a427-29e6709be09c",
    "b98c2ecb-cd8f-4e47-bc83-d5c1bbcd9cd8", "d5fb1ae0-de69-451c-a01a-c861fb8367cc",
    "ad2c693c-f607-49e2-ada9-e2b6b1d22ef0", "ca3c3b11-64d7-4df8-8c29-9f189dee3faa",
    "f7c0f01d-cd14-49fc-8e4e-4629ec10994b", "071af1a0-4dcc-4c0e-8afe-5a9d8d15ab53",
    "c462d8e5-9f28-4df1-945b-e940a67ab13b", "c1838ea3-cc8b-4fcd-91be-fe6e4c8c9c66",
    "ee44cf83-b839-42ca-92e1-f36839b82468", "40336885-9a9f-496a-bf73-8e4f883add7b",
    "bd67c332-9b6a-480c-83a3-3d32c680c875", "71ff8659-b9f5-4a39-9a4d-31af19e02350",
})
# In no mailbox today, but the engine's log shows that sync read it from the Sent folder; same plan.
SEEN_IN_SENT = frozenset({"70455572-dd82-4650-9a05-a66875af2347"})
REALLY_SENT = {"in_a_mailbox_as_mail", "answered_by_someone_else", "send_in_our_ledger", "read_from_sent"}
# Gmail breaks this line in the drafts it stores as HTML only.
_BROKEN_QUOTE_LINE = re.compile(r"^(?:On|Il) (?:(?!\n\s*\n).){6,260}?(?:wrote|ha scritto):", re.M | re.S)
_WEB_ID = re.compile(r"<CA[^<>\s]*@mail\.gmail\.com>")
_REPLY_PREFIX = re.compile(r"^((re|fwd?|r|i)\s*:\s*)+")


class RepairRefusal(ValueError):
    """The repair cannot prove what it would do, so it does nothing."""


@dataclass(frozen=True)
class MailboxState:
    """Message-IDs a live mailbox holds."""

    drafts: frozenset  # carrying Gmail's draft label
    sent: frozenset  # in the Sent folder
    mail: frozenset  # in Sent, or in All Mail or Trash without the draft label


@dataclass(frozen=True)
class Selection:
    move: dict  # row ID -> the proof that it is a draft
    keep: dict  # reason -> how many of our rows stay
    digest: str


# The live mailbox


def _trash_folder(client):
    status, lines = client._ensure_connected().list()
    names = [line.decode("utf-8", "replace") for line in lines or [] if status == "OK" and line]
    return next((f'"{name.rsplit(chr(34), 2)[-2]}"' for name in names if "\\Trash" in name), None)


def read_mailbox(client):
    """Which Message-IDs are drafts and which are mail. None: no Gmail labels, so no such rows."""
    if not client.has_gmail_labels():
        return None
    drafts, mail = set(), set()
    # Sent comes last, so a draft sent during the read is found there and its row stays.
    for folder in (client.find_archive_folder(), _trash_folder(client), sent := client._find_sent_folder()):
        if not folder:
            raise RepairRefusal("mailbox_folder_unavailable")
        labelled = set() if folder == sent else set(client.uid_search(folder, DRAFT_LABEL))
        scan = client.scan_folder(folder, lambda state: "ALL")
        if scan.unresolved_uids:
            raise RepairRefusal("mailbox_message_unreadable")
        found = {uid: message_id for uid, message_id in scan.message_ids.items() if message_id}
        drafts.update(message_id for uid, message_id in found.items() if uid in labelled)
        mail.update(message_id for uid, message_id in found.items() if uid not in labelled)
    return MailboxState(frozenset(drafts), frozenset(found.values()), frozenset(mail))


def _found(client, folder, criteria) -> list:
    """(server time, conversation) of the messages that match."""
    if not folder:
        raise RepairRefusal("mailbox_folder_unavailable")
    uids = client.uid_search(folder, criteria)
    if not uids:
        return []
    status, data = client._ensure_connected().uid("FETCH", ",".join(map(str, uids)), "(X-GM-THRID INTERNALDATE)")
    lines = [entry for entry in data or [] if isinstance(entry, bytes) and b"INTERNALDATE" in entry]
    if status != "OK" or len(lines) != len(uids):
        raise RepairRefusal("mailbox_message_unreadable")
    return [(time.mktime(imaplib.Internaldate2tuple(line)), re.search(rb"X-GM-THRID (\d+)", line).group(1).decode())
            for line in lines]


def after_the_mail(clients, mailbox_id, message_id, addresses) -> str:
    """`answered` by one of these mailboxes, `written_by_someone_else` (a colleague's own mailbox) or `waiting`."""
    from zylch.email.imap_client import format_imap_date

    if not message_id or any(set('"\\\r\n') & set(value) for value in (message_id, *addresses)):
        raise RepairRefusal("customer_mail_not_searchable")
    # Each mailbox that holds the mail has its own number for the conversation.
    copies = {box: _found(client, client.find_archive_folder(), f'HEADER Message-ID "{message_id}"')
              for box, client in clients.items()}
    if len(copies[mailbox_id]) != 1:
        raise RepairRefusal("customer_mail_not_in_mailbox")
    received = copies[mailbox_id][0][0]
    since = format_imap_date(datetime.fromtimestamp(received, timezone.utc) - timedelta(days=1))
    for box, client in clients.items():
        searches = [f"X-GM-THRID {conversation}" for _, conversation in copies[box]]
        searches += [f'(OR TO "{address}" CC "{address}" SINCE "{since}")' for address in addresses]
        sent = client._find_sent_folder()
        if any(when > received for search in searches for when, _ in _found(client, sent, search)):
            return "answered"
    for client in clients.values():
        for address in addresses:
            search = f'(OR TO "{address}" CC "{address}" SINCE "{since}" NOT FROM "{address}" NOT {DRAFT_LABEL})'
            if any(when > received for when, _ in _found(client, client.find_archive_folder(), search)):
                return "written_by_someone_else"
    return "waiting"


# The stored rows


def _ids(*headers) -> set:
    return {found for header in headers for found in re.findall(r"[^<>\s,]+@[^<>\s,]+", header or "")}


def _bare(message_id) -> str:
    return (message_id or "").strip().strip("<>")


def _content(row):
    """Mailbox, recipient, subject, answered mail and opening; None when there is no recipient or no text."""
    from zylch.workers.thread_presenter import strip_quoted

    recipients = ",".join(sorted(filter(None, (part.strip().lower() for part in (row.to_email or "").split(",")))))
    opening = re.sub(r"\W+", "", strip_quoted(row.body_plain or "").lower())[:60]
    subject = _REPLY_PREFIX.sub("", (row.subject or "").strip().lower())
    return (row.mailbox_id, recipients, subject, _bare(row.in_reply_to), opening) if recipients and opening else None


def _text_runs(body) -> frozenset:
    """The three-word runs of what the writer typed, without the quoted mail."""
    from zylch.workers.thread_presenter import strip_quoted

    joined = _BROKEN_QUOTE_LINE.sub(lambda line: " ".join(line.group().split()), (body or "").replace("\r", ""))
    words = re.findall(r"\w+", strip_quoted(joined).lower())
    return frozenset(tuple(words[at:at + 3]) for at in range(max(len(words) - 2, min(len(words), 1))))


def _html_form(row):
    """How the HTML of a message without a text part begins: its first tag, attribute names without values."""
    from bs4 import BeautifulSoup

    # Without a text part, sync stores this conversion of the HTML as the text.
    if not row.body_html or row.body_plain != BeautifulSoup(row.body_html, "html.parser").get_text(
            separator="\n", strip=True):
        return None
    tag = re.search(r"<[^>]*>", row.body_html)
    return tag and re.sub(r'="[^"]*"', "=", tag.group())


def _resolve(prefixes, ids) -> set:
    resolved = set()
    for prefix in prefixes:
        matches = [found for found in ids if len(prefix) >= 8 and found.startswith(prefix)]
        if len(matches) != 1:
            raise RepairRefusal(f"named_id_not_found: {prefix}")
        resolved.add(matches[0])
    return resolved


class DraftRowRepair:
    """`mailboxes()` gives a fresh {mailbox ID: MailboxState}; `own` holds the addresses we write from."""

    def __init__(self, engine, *, owner, own, mailboxes, second=False):
        self.engine, self.owner, self.mailboxes, self.second = engine, owner, mailboxes, second
        self.own = sorted({address.strip().lower() for address in own if address.strip()})
        if not self.own:
            raise RepairRefusal("own_addresses_required")

    def _select(self, conn, states) -> Selection:
        ours, scope = self._ours(), (self.owner, *self.own)
        rows = self._own_rows(conn, "emails")
        answered = set()
        for headers in conn.exec_driver_sql(
                f'SELECT in_reply_to, "references" FROM emails WHERE owner_id = ? AND NOT {ours}', scope):
            answered |= _ids(*headers)
        ledger = defaultdict(set)
        for kind, message_id in conn.exec_driver_sql("SELECT kind, message_id FROM mailbox_operation_receipts"):
            ledger["send" if kind.startswith("send") else kind].add(_bare(message_id))
        drafted = ledger["create"] | ledger["update"]
        twins = defaultdict(list)
        for row in rows:
            state, content = states.get(row.mailbox_id), _content(row)
            if state and content and row.mid in state.sent and row.date_timestamp is not None:
                twins[content].append(row.date_timestamp)
        # One of our mailboxes holding it as mail is enough: a draft reaches another mailbox only by being sent.
        as_mail = frozenset().union(*(state.mail for state in states.values() if state))

        def proof(row, state):
            if row.mid in state.drafts:
                return "label"
            if _bare(row.mid) in drafted:
                return "ledger"
            if _WEB_ID.fullmatch(row.mid) and row.date_timestamp is not None and any(
                    -TWIN_BEFORE <= sent - row.date_timestamp <= TWIN_AFTER for sent in twins.get(_content(row), ())):
                return "twin"
            return "named" if row.id in NAMED else None

        def guard(row, state):
            if row.mid in as_mail:
                return "in_a_mailbox_as_mail"
            if state is None or not row.mid:
                return "mailbox_or_identity_unknown"
            if _bare(row.mid) in answered:
                return "answered_by_someone_else"
            return "send_in_our_ledger" if _bare(row.mid) in ledger["send"] else None

        move, kept = {}, {}
        for row in rows:
            state = states.get(row.mailbox_id)
            if reason := guard(row, state):
                kept[row.id] = reason
            elif str(row.created_at or "") >= STORED_SINCE:
                if found := proof(row, state):
                    move[row.id] = found
                else:
                    kept[row.id] = "not_proven"
        if self.second:
            move, kept = self._second(conn, rows, move, kept)
        recent = {row.id for row in rows if str(row.created_at or "") >= STORED_SINCE}
        keep = Counter(reason for row_id, reason in kept.items() if row_id in recent)
        content = [[row_id, move[row_id], hashlib.sha256(repr(tuple(self._row(conn, row_id))).encode()).hexdigest()]
                   for row_id in sorted(move)]
        return Selection(move, dict(keep), hashlib.sha256(json.dumps(content).encode()).hexdigest())

    def _ours(self):
        return f"lower(trim(coalesce(from_email, ''))) IN ({','.join('?' * len(self.own))})"

    def _own_rows(self, conn, table):
        return conn.exec_driver_sql(
            "SELECT id, mailbox_id, thread_id, to_email, cc_email, subject, body_plain, body_html, is_auto_reply, "
            "in_reply_to, trim(coalesce(message_id_header, gmail_id)) AS mid, date_timestamp, created_at "
            f"FROM {table} WHERE owner_id = ? AND {self._ours()}", (self.owner, *self.own)).all()

    def _second(self, conn, rows, first, kept):
        """What the first run left. The drafts it already moved still count as part of a series."""
        moved = self._own_rows(conn, QUARANTINE) if self._columns(conn, QUARANTINE) else []
        kept = kept | dict.fromkeys(SEEN_IN_SENT, "read_from_sent")
        sent = [row for row in rows if kept.get(row.id) in REALLY_SENT]
        left = [row for row in rows if kept.get(row.id) == "not_proven"]
        drafts = moved + [row for row in rows if row.id in first]

        forms = {row.id: _html_form(row) for row in (*sent, *left)}
        sent_forms = {(row.mailbox_id, forms[row.id]) for row in sent}
        sent_count = Counter(row.mailbox_id for row in sent)

        series, sent_ids = set(), {row.id for row in sent}
        web = sorted((row for row in (*sent, *left, *drafts) if _WEB_ID.fullmatch(row.mid) and row.date_timestamp),
                     key=lambda row: (row.mailbox_id, row.date_timestamp))
        run = []
        for row in (*web, None):
            if run and (row is None or row.mailbox_id != run[-1].mailbox_id
                        or row.date_timestamp - run[-1].date_timestamp > SERIES_GAP):
                if len(run) >= SERIES_SIZE and not sent_ids & {one.id for one in run}:
                    series |= {one.id for one in run}
                run = []
            run.append(row)

        by_thread, by_recipient, last_answer = defaultdict(list), defaultdict(list), defaultdict(int)
        for row in sent:
            if row.date_timestamp is not None:
                if not row.is_auto_reply:
                    last_answer[row.thread_id] = max(last_answer[row.thread_id], row.date_timestamp)
                later = (row.date_timestamp, _text_runs(row.body_plain))
                by_thread[row.thread_id].append(later)
                for key in self._addressed(row):
                    by_recipient[key].append(later)

        def has_later_version(row):
            typed = _text_runs(row.body_plain)
            places = [by_thread[row.thread_id], *(by_recipient[key] for key in self._addressed(row) if len(typed) > 2)]
            return row.date_timestamp is not None and typed and any(
                -TWIN_BEFORE <= at - row.date_timestamp <= TWIN_AFTER and len(typed & text) >= SAME_TEXT * len(typed)
                for place in places for at, text in place)

        last_from_others = dict(conn.exec_driver_sql(
            "SELECT thread_id, max(date_timestamp) FROM emails WHERE owner_id = ? AND NOT coalesce(is_auto_reply, 0) "
            f"AND NOT {self._ours()} GROUP BY thread_id", (self.owner, *self.own)).all())

        def hides_a_customer(row):
            last = last_from_others.get(row.thread_id)
            return (last is not None and (row.date_timestamp or 0) > last >= last_answer[row.thread_id]
                    and not row.is_auto_reply)

        move, kept = {}, dict(kept, **dict.fromkeys(first, "first_run_pending"))
        for row in left:
            if (_WEB_ID.fullmatch(row.mid) and forms[row.id] and sent_count[row.mailbox_id] >= SENT_TO_COMPARE
                    and (row.mailbox_id, forms[row.id]) not in sent_forms):
                move[row.id] = "form"
            elif row.id in series:
                move[row.id] = "series"
            elif has_later_version(row):
                move[row.id] = "version"
            elif row.id in NAMED_SECOND:
                move[row.id] = "named"
            elif hides_a_customer(row):
                move[row.id] = "undecided"
            else:
                continue
            del kept[row.id]
        return move, kept

    def _addressed(self, row):
        """The conversations this mail could belong to outside its thread: each outside recipient with the subject."""
        subject = _REPLY_PREFIX.sub("", (row.subject or "").strip().lower())
        found = {address.strip(".").lower() for address in _ids(row.to_email, row.cc_email)}
        return [(address, subject) for address in found - set(self.own)]

    @staticmethod
    def _row(conn, row_id):
        return conn.exec_driver_sql("SELECT * FROM emails WHERE id = ?", (row_id,)).one()

    @staticmethod
    def _columns(conn, table):
        return [row[1] for row in conn.exec_driver_sql(f'PRAGMA table_info("{table}")')]

    def preview(self):
        states = self.mailboxes()
        with self.engine.connect() as conn:
            found = self._select(conn, states)
        return {"digest": found.digest, "move": dict(Counter(found.move.values())), "keep": found.keep,
                "rows": found.move}

    def apply(self, digest, backup):
        from zylch.storage.mailbox_operations import MailboxOperations

        states, backup = self.mailboxes(), Path(backup)
        # Everything under the write lock: nobody changes a row, or repeats this run, between its steps.
        with MailboxOperations(self.engine).writer() as conn:
            found = self._select(conn, states)
            if found.digest != digest:
                raise RepairRefusal("selection_changed")
            if not found.move:
                raise RepairRefusal("nothing_to_move")
            if found.keep.get("first_run_pending"):
                raise RepairRefusal("first_run_pending")
            try:
                self._write_backup(conn, found.move, backup)
                self._move(conn, found.move, digest)
            except BaseException:
                backup.unlink(missing_ok=True)
                raise
        return {"digest": digest, "moved": dict(Counter(found.move.values())), "backup": str(backup)}

    def _write_backup(self, conn, move, path):
        # A file of this digest holds these rows, or a part of them if its run was killed.
        path.unlink(missing_ok=True)
        os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        schema = conn.exec_driver_sql(
            "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'emails'").scalar_one()
        copy = sqlite3.connect(path)
        try:
            copy.execute(schema)
            for row_id in move:
                row = tuple(self._row(conn, row_id))
                copy.execute(f"INSERT INTO emails VALUES ({','.join('?' * len(row))})", row)
            copy.commit()
        finally:
            copy.close()

    def _move(self, conn, move, digest):
        columns = self._columns(conn, "emails")
        conn.exec_driver_sql(f"CREATE TABLE IF NOT EXISTS {QUARANTINE} AS "
                             "SELECT *, '' AS repair_proof, '' AS repair_digest, 0.0 AS repair_at FROM emails WHERE 0")
        for added in [name for name in columns if name not in self._columns(conn, QUARANTINE)]:
            conn.exec_driver_sql(f'ALTER TABLE {QUARANTINE} ADD COLUMN "{added}"')
        names = ", ".join(f'"{name}"' for name in columns)
        for row_id, proof in move.items():
            copied = conn.exec_driver_sql(
                f"INSERT INTO {QUARANTINE} ({names}, repair_proof, repair_digest, repair_at) "
                f"SELECT {names}, ?, ?, ? FROM emails WHERE id = ?", (proof, digest, time.time(), row_id)).rowcount
            if copied != 1 or conn.exec_driver_sql("DELETE FROM emails WHERE id = ?", (row_id,)).rowcount != 1:
                raise RepairRefusal("row_not_moved")

    def restore(self, digest):
        """Put one run's rows back. A row whose Message-ID was stored again stays in quarantine."""
        from zylch.storage.mailbox_operations import MailboxOperations

        with MailboxOperations(self.engine).writer() as conn:
            held = self._columns(conn, QUARANTINE)
            count = conn.exec_driver_sql(
                f"SELECT count(*) FROM {QUARANTINE} WHERE repair_digest = ?", (digest,)).scalar_one() if held else 0
            if not count:
                raise RepairRefusal("nothing_to_restore")
            names = ", ".join(f'"{name}"' for name in self._columns(conn, "emails") if name in held)
            restored = conn.exec_driver_sql(
                f"INSERT INTO emails ({names}) SELECT {names} FROM {QUARANTINE} AS held WHERE repair_digest = ? "
                "AND NOT EXISTS (SELECT 1 FROM emails AS again WHERE again.owner_id = held.owner_id "
                "AND again.mailbox_id = held.mailbox_id AND again.gmail_id = held.gmail_id)", (digest,)).rowcount
            conn.exec_driver_sql(
                f"DELETE FROM {QUARANTINE} WHERE repair_digest = ? AND id IN (SELECT id FROM emails)", (digest,))
        return {"digest": digest, "restored": restored, "stored_again": count - restored}


# The tasks such a row closed


def check_tasks(engine, owner, clients, prefixes, *, reopen=False) -> dict:
    """What became of each named task. Only one that is still `waiting` is reopened."""
    from zylch.storage.storage import Storage

    with engine.connect() as conn:
        rows = {row.id: row for row in conn.exec_driver_sql(
            "SELECT t.id, t.completed_at, t.close_actor, t.contact_email, e.mailbox_id, e.message_id_header AS mid, "
            "e.from_email FROM task_items t LEFT JOIN emails e ON e.id = t.event_id AND e.owner_id = t.owner_id "
            "WHERE t.owner_id = ?", (owner,))}
    result = {}
    for task_id in sorted(_resolve(prefixes, rows)):
        row = rows[task_id]
        if row.completed_at is None:
            result[task_id] = "open_already"
        elif row.close_actor != "detect.email.user_replied" or row.mailbox_id not in clients:
            result[task_id] = "not_closed_by_a_stored_reply"
        elif (state := after_the_mail(
                clients, row.mailbox_id, (row.mid or "").strip(),
                {address.strip().lower() for address in (row.from_email, row.contact_email) if address})) != "waiting":
            result[task_id] = state
        elif not reopen:
            result[task_id] = "waiting"
        # Storage() would run the migrations and attach the company store in a second process.
        elif Storage.__new__(Storage).reopen_task_item(owner, task_id):
            result[task_id] = "reopened"
        else:
            raise RepairRefusal(f"task_not_reopened: {task_id}")
    return result


# The command


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="repair_draft_rows", description=__doc__.splitlines()[0])
    parser.add_argument("--profile-dir", required=True, type=Path)
    commands = parser.add_subparsers(dest="command", required=True)
    runs = [commands.add_parser(name) for name in ("preview", "apply", "restore")]
    for run in runs[1:]:
        run.add_argument("digest")
    for run in runs[:2]:
        run.add_argument("--second", action="store_true", help="the rows that the first run left")
    for name in ("tasks", "reopen"):
        commands.add_parser(name).add_argument("task", nargs="+")
    options = parser.parse_args(argv)

    from dotenv import load_dotenv

    if not load_dotenv(options.profile_dir / ".env", override=True):
        parser.error("the profile has no .env")
    os.environ["ZYLCH_PROFILE_DIR"] = str(options.profile_dir)
    os.environ["ZYLCH_DB_PATH"] = str(options.profile_dir / "zylch.db")

    from sqlalchemy import event

    from zylch.email import mailboxes
    from zylch.email.identity import user_addresses
    from zylch.storage.database import get_engine

    engine, owner = get_engine(), os.environ["EMAIL_ADDRESS"]
    if options.command in ("preview", "tasks"):
        event.listen(engine, "connect", lambda connection, record: connection.execute("PRAGMA query_only=ON"))
    clients = {}
    try:
        if options.command != "restore":
            clients = {box.id: mailboxes.build_imap_client(box) for box in mailboxes.for_owner(owner)}
        if options.command in ("tasks", "reopen"):
            result = check_tasks(engine, owner, clients, options.task, reopen=options.command == "reopen")
        else:
            repair = DraftRowRepair(engine, owner=owner, own=user_addresses(owner),
                                    second=getattr(options, "second", False),
                                    mailboxes=lambda: {box: read_mailbox(client) for box, client in clients.items()})
            if options.command == "preview":
                result = repair.preview()
            elif options.command == "apply":
                backup = options.profile_dir / f"draft-rows-{options.digest[:16]}.db"
                result = repair.apply(options.digest, backup)
            else:
                result = repair.restore(options.digest)
    except RepairRefusal as refusal:
        print(f"refused: {refusal}", file=sys.stderr)
        return 1
    finally:
        for client in clients.values():
            client.disconnect()
    print(json.dumps(result, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
