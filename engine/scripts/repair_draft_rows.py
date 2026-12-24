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

TASK is an ID or its first eight or more characters. Run it beside the engine
with the Python of its installed release (dev88 or later: an older sync stores
the current drafts again), its own user and its own resolver:

    sudo systemd-run --quiet --pipe --wait --collect --uid=$USER_OF_PROFILE \\
      -p BindReadOnlyPaths=/etc/mrcalld/egress/$USER_OF_PROFILE/resolv.conf:/etc/resolv.conf \\
      $RELEASE/venv/bin/python -P - --profile-dir $PROFILE_DIR preview < repair_draft_rows.py

The engine may keep running: `apply` and `restore` are one short transaction
under SQLite's write lock, and `preview` and `tasks` cannot write at all.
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


def answered_since(clients, mailbox_id, message_id, addresses) -> bool:
    """Whether any mailbox sent something after this mail, in its conversation or to its sender."""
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
            return True
    return False


# The stored rows


def _ids(*headers) -> set:
    return {found for header in headers for found in re.findall(r"[^<>\s,]+@[^<>\s,]+", header or "")}


def _bare(message_id) -> str:
    return (message_id or "").strip().strip("<>")


def _content(row):
    """Mailbox, recipient, subject and opening; None when there is no recipient or no text."""
    from zylch.workers.thread_presenter import strip_quoted

    recipients = ",".join(sorted(filter(None, (part.strip().lower() for part in (row.to_email or "").split(",")))))
    opening = re.sub(r"\W+", "", strip_quoted(row.body_plain or "").lower())[:60]
    subject = _REPLY_PREFIX.sub("", (row.subject or "").strip().lower())
    return (row.mailbox_id, recipients, subject, opening) if recipients and opening else None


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

    def __init__(self, engine, *, owner, own, mailboxes):
        self.engine, self.owner, self.mailboxes = engine, owner, mailboxes
        self.own = sorted({address.strip().lower() for address in own if address.strip()})
        if not self.own:
            raise RepairRefusal("own_addresses_required")

    def _select(self, conn, states) -> Selection:
        ours = f"lower(trim(coalesce(from_email, ''))) IN ({','.join('?' * len(self.own))})"
        scope = (self.owner, *self.own)
        rows = conn.exec_driver_sql(
            "SELECT id, mailbox_id, to_email, subject, body_plain, trim(coalesce(message_id_header, gmail_id)) AS mid, "
            f"date_timestamp, created_at FROM emails WHERE owner_id = ? AND {ours}", scope).all()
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

        move, keep = {}, Counter()
        for row in rows:
            state = states.get(row.mailbox_id)
            if str(row.created_at or "") < STORED_SINCE:
                continue
            if row.mid in as_mail:
                keep["in_a_mailbox_as_mail"] += 1
            elif state is None or not row.mid:
                keep["mailbox_or_identity_unknown"] += 1
            elif _bare(row.mid) in answered:
                keep["answered_by_someone_else"] += 1
            elif _bare(row.mid) in ledger["send"]:
                keep["send_in_our_ledger"] += 1
            elif found := proof(row, state):
                move[row.id] = found
            else:
                keep["not_proven"] += 1
        content = [[row_id, move[row_id], hashlib.sha256(repr(tuple(self._row(conn, row_id))).encode()).hexdigest()]
                   for row_id in sorted(move)]
        return Selection(move, dict(keep), hashlib.sha256(json.dumps(content).encode()).hexdigest())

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
        with self.engine.connect() as conn:
            found = self._select(conn, states)
            if found.digest != digest:
                raise RepairRefusal("selection_changed")
            if not found.move:
                raise RepairRefusal("nothing_to_move")
            self._write_backup(conn, found.move, backup)
        try:
            with MailboxOperations(self.engine).writer() as conn:
                if self._select(conn, states).digest != digest:
                    raise RepairRefusal("selection_changed")
                self._move(conn, found.move, digest)
        except BaseException:
            backup.unlink()
            raise
        return {"digest": digest, "moved": dict(Counter(found.move.values())), "backup": str(backup)}

    def _write_backup(self, conn, move, path):
        try:
            os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        except FileExistsError:
            raise RepairRefusal("backup_file_exists") from None
        schema = conn.exec_driver_sql(
            "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'emails'").scalar_one()
        copy = sqlite3.connect(path)
        try:
            copy.execute(schema)
            for row_id in move:
                row = tuple(self._row(conn, row_id))
                copy.execute(f"INSERT INTO emails VALUES ({','.join('?' * len(row))})", row)
            copy.commit()
        except BaseException:
            path.unlink()
            raise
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
    """What became of each named task: answered, waiting, reopened, or why it is not ours to touch."""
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
        elif answered_since(clients, row.mailbox_id, (row.mid or "").strip(),
                            {address.strip().lower() for address in (row.from_email, row.contact_email) if address}):
            result[task_id] = "answered"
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
    commands.add_parser("preview")
    for name in ("apply", "restore"):
        commands.add_parser(name).add_argument("digest")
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
