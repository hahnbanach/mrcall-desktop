"""Complete bounded Sent components, cached only for their exact scoped identity."""

import ctypes
import os
import sqlite3
import stat
import struct
import sys
import threading
import time
from collections import Counter
from pathlib import Path
from urllib.parse import quote
from dataclasses import dataclass, field
from contextlib import ExitStack, contextmanager
from contextvars import ContextVar
from email.utils import parsedate_to_datetime

from zylch.email import mailboxes
from zylch.utils.msgid import imap_or, imap_thread_terms, read_identifiers
from . import task_assignment_mail as mail
from .task_assignment_types import report_refusal, AssignmentError


@dataclass
class Entry:
    lock: threading.RLock = field(default_factory=threading.RLock)
    folder: str = ""
    state: object = None
    headers: dict = field(default_factory=dict)
    component_key: object = None

    def invalidate(self):
        self.state = None
        self.headers = {}
        self.folder = ""
        self.component_key = None


_entries = {}
_entries_lock = threading.RLock()


def clear():
    with _entries_lock:
        for entry in _entries.values():
            with entry.lock:
                entry.invalidate()
        _entries.clear()


def _acquire(lock, deadline):
    remaining = deadline - time.monotonic()
    if remaining <= 0 or not lock.acquire(timeout=remaining):
        raise AssignmentError("Sent observation deadline exceeded")


def _entry(actor, box, scope, deadline, *, root=None):
    key = (actor.uid, actor.binding, box.id, scope)
    if root is not None:
        key += (root,)
    _acquire(_entries_lock, deadline)
    try:
        # Do not detach or tear down an entry still being used by another read.
        for old in list(_entries):
            if old[:4] != key[:4] and old[0] == actor.uid and old[2] == box.id:
                entry = _entries[old]
                _acquire(entry.lock, deadline)
                try:
                    entry.invalidate()
                    del _entries[old]
                finally:
                    entry.lock.release()
        if key not in _entries:
            if len(_entries) >= 64:
                for old, entry in list(_entries.items()):
                    if time.monotonic() >= deadline:
                        raise AssignmentError("Sent observation deadline exceeded")
                    if entry.lock.acquire(blocking=False):
                        try:
                            entry.invalidate()
                            del _entries[old]
                        finally:
                            entry.lock.release()
                        break
                else:
                    raise AssignmentError("Sent observation cache exceeds bounds")
            _entries[key] = Entry()
        return _entries[key]
    finally:
        _entries_lock.release()


def _component_headers(client, folder, scoped, root, state, deadline, *, extra_keys=()):
    keys = {root, *extra_keys}
    for row in scoped:
        keys.add(mail.thread(row["message_id_header"]))
        keys.update(mail.references(row.get("references") or ""))
        keys.update(mail.references(row.get("in_reply_to") or ""))
    searched, observed_uids, headers = set(), set(), {}
    query_bytes, requests = 0, 0
    byte_budget = [32 * 1024 * 1024]
    while True:
        if time.monotonic() >= deadline:
            raise AssignmentError("Sent observation deadline exceeded")
        if len(keys) > mail.MAX_MESSAGES:
            raise AssignmentError("Sent component exceeds identity bounds")
        pending_terms = {term for key in keys for term in imap_thread_terms(key)} - searched
        if not pending_terms:
            break
        batch, length = [], 2
        for term in sorted(pending_terms):
            if batch and (len(batch) >= 32 or length + len(term) + 5 > 16384):
                break
            batch.append(term)
            length += len(term) + 5
        query = imap_or(batch)
        query_bytes += len(query)
        requests += 1
        if requests > 128 or query_bytes > 4 * 1024 * 1024:
            raise AssignmentError("Sent component exceeds query bounds")
        found, observed = client.folder_headers(folder, deadline=deadline, criteria=query,
                                                max_messages=mail.MAX_MESSAGES,
                                                byte_budget=byte_budget)
        if observed != state:
            raise AssignmentError("Sent identity changed during component search")
        searched.update(batch)
        observed_uids.update(found)
        if len(observed_uids) > mail.MAX_MESSAGES:
            raise AssignmentError("Sent component exceeds message bounds")
        for uid, header in found.items():
            mid = header["message_id"]
            parents = read_identifiers(header.get("references")) + read_identifiers(header.get("in_reply_to"))
            if mid not in keys and not keys.intersection(parents):
                continue
            mail.thread(mid)
            refs = mail.references(header.get("references") or "")
            reply = mail.references(header.get("in_reply_to") or "")
            if uid in headers:
                before = {k: v for k, v in headers[uid].items() if k != "flags"}
                after = {k: v for k, v in header.items() if k != "flags"}
                if before != after:
                    raise AssignmentError("Sent message identity changed")
            headers[uid] = header
            keys.update([mid, *refs, *reply])
    if client.examine_existing(folder, deadline=deadline) != state:
        raise AssignmentError("Sent identity changed during component search")
    return headers




def _archive_namespace_unchanged(notification, watched, until):
    consumed = 0
    try:
        while consumed < 65536 and time.monotonic() < until:
            try:
                raw = os.read(notification, min(4096, 65536 - consumed))
            except BlockingIOError:
                return time.monotonic() < until
            if not raw:
                return False
            consumed += len(raw)
            offset = 0
            while offset < len(raw):
                if len(raw) - offset < 16:
                    return False
                watch, mask, _, length = struct.unpack_from("=iIII", raw, offset)
                end = offset + 16 + length
                if end > len(raw) or mask & 0xEC00 or watch not in watched:
                    return False
                name = raw[offset + 16:end].split(b"\0", 1)[0]
                if mask & 0x3C0 and name in watched[watch]:
                    return False
                offset = end
        return False
    except OSError:
        return False


@contextmanager
def _archive_binding(database, until):
    """Watch the path of the live database and yield the address SQLite opens.

    Only directories are ever opened. Closing any descriptor of a database
    file would drop every POSIX lock the engine holds on it, so the file
    itself is only stat'ed here and left to SQLite.
    """
    notification = None
    descriptors = []
    try:
        path = Path(database)
        if (not sys.platform.startswith("linux") or not path.is_absolute()
                or path.parts[0] != "/" or len(path.parts) < 2 or ".." in path.parts):
            raise OSError("Unsupported archive binding")
        library = ctypes.CDLL(None, use_errno=True)
        initialize = library.inotify_init1
        initialize.argtypes, initialize.restype = [ctypes.c_int], ctypes.c_int
        add = library.inotify_add_watch
        add.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_uint32]
        add.restype = ctypes.c_int
        notification = initialize(os.O_NONBLOCK | os.O_CLOEXEC)
        if notification < 0:
            notification = None
            raise OSError("Archive namespace observation unavailable")
        flags = os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW
        current = os.open("/", flags | os.O_DIRECTORY)
        descriptors.append(current)
        watched = {}
        for position, name in enumerate(path.parts[1:], start=1):
            last = position == len(path.parts) - 1
            if time.monotonic() >= until:
                raise OSError("Archive observation deadline exceeded")
            watch = add(notification, os.fsencode(f"/proc/self/fd/{current}"), 0x01002FC0)
            if watch < 0:
                raise OSError("Archive namespace observation unavailable")
            watched.setdefault(watch, set()).add(os.fsencode(name))
            if not last:
                current = os.open(name, flags | os.O_DIRECTORY, dir_fd=current)
                descriptors.append(current)
        if not stat.S_ISREG(os.stat(path.name, dir_fd=current, follow_symlinks=False).st_mode):
            raise OSError("Archive binding is not a regular file")
        if not _archive_namespace_unchanged(notification, watched, until):
            raise OSError("Archive namespace changed during acquisition")
        yield f"file:/proc/self/fd/{current}/{quote(path.name)}?mode=ro", notification, watched
    finally:
        for descriptor in reversed(descriptors):
            try:
                os.close(descriptor)
            except OSError:
                pass
        if notification is not None:
            try:
                os.close(notification)
            except OSError:
                pass


def _archive_matches(actor, box, mid, deadline):
    from zylch.storage import database as db

    engine = db._engine
    until = min(deadline, time.monotonic() + 0.05)
    try:
        if engine is None or engine.url.get_backend_name() != "sqlite":
            return None
        database = engine.url.database
        if not database or database == ":memory:":
            return None
        with ExitStack() as resources:
            address, notification, watched = resources.enter_context(_archive_binding(database, until))
            remaining = until - time.monotonic()
            if remaining <= 0 or db._engine is not engine:
                return None
            connection = sqlite3.connect(address, uri=True, timeout=min(0.05, remaining))
            resources.callback(connection.close)
            connection.execute("PRAGMA query_only=ON")
            connection.set_progress_handler(
                lambda: int(time.monotonic() >= until or db._engine is not engine), 100
            )
            if (db._engine is not engine
                    or not _archive_namespace_unchanged(notification, watched, until)):
                return None
            found = connection.execute(
                "SELECT id FROM emails WHERE owner_id = ? AND mailbox_id = ? "
                "AND message_id_header = ? LIMIT 2", (actor.mailbox, box.id, mid)
            ).fetchall()
            if (db._engine is not engine
                    or not _archive_namespace_unchanged(notification, watched, until)):
                return None
            if time.monotonic() >= until:
                return None
            return len(found)
    except Exception:
        return None


def _correspondence(actor, box, root, scoped, mid, count, deadline, folder, state, uid=None):
    try:
        from zylch import observability_producers as diagnostics

        if diagnostics.store().owner_uid != actor.uid:
            return
        count = min(2, count)
        archive = _archive_matches(actor, box, mid, deadline) if count == 0 else None
        command = ("matched" if count == 1 else "scoped_multiple" if count == 2 else
                   "archive_unknown" if archive is None else "archive_absent" if archive == 0 else
                   "archive_present_unscoped" if archive == 1 else "archive_multiple_unscoped")
        metadata = {
            "command": "assignment.sent_correspondence." + command,
            "method": "tasks.assignment.project", "root_id": root,
            "request_revision": mail.digest({"actor_uid": actor.uid, "mailbox_id": box.id,
                                             "root": root, "known": mail.row_digest(scoped)}),
            "provider_id": mail.digest({"actor_uid": actor.uid, "mailbox_id": box.id,
                                        "folder": folder, "uidvalidity": state.uidvalidity,
                                        "uid": uid, "message_id": mid}),
            "error_file": "services/task_assignment_sent_index.py",
            "error_line": sys._getframe(1).f_lineno,
            "count": count, "available": count == 1 or archive is not None,
        }
        if archive is not None:
            metadata["pending_count"] = archive
        diagnostics.observe("authority", "result" if count == 1 else "failed",
                            reason="none" if count == 1 else "incomplete-input", **metadata)
    except Exception:
        pass


_missing_witness = ContextVar("scheduled_missing_sent_witness", default=None)
_repair_lock = threading.Lock()


def recover_projection(root, project):
    """One exact repair outside the observation and assignment locks."""
    missing = []
    token = _missing_witness.set(missing)
    try:
        value = project(root)
    finally:
        _missing_witness.reset(token)
    unavailable = [item for item in value.get("reply_evidence", []) if not item["complete"]]
    if (value.get("state") != "unknown" or len(missing) != 1 or len(unavailable) != 1
            or unavailable[0]["reason"] != "SENT_REPLY_NOT_SYNCED"):
        return value
    # Independent scheduled projections can discover different missing witnesses.
    # Wait only for another repair, within the original observation deadline.
    deadline = missing[0][-1]
    if _repair_lock.acquire(timeout=max(0, deadline - time.monotonic())):
        try:
            repaired = _recover_witness(root, *missing[0])
        finally:
            _repair_lock.release()
        if repaired:
            fresh = project(root, deadline=deadline)
            if fresh.get("hold_auto_reply") is True:
                return fresh
            actor, box, _, folder, state, uid, header, _ = missing[0]
            provider = {"folder": folder, "uidvalidity": state.uidvalidity, "uid": uid}
            # A vanished Sent witness is not evidence that no reply was sent.
            for item in fresh.get("reply_evidence", []):
                source = item.get("source") or {}
                if (item.get("complete") is True and source.get("actor_uid") == actor.uid
                        and source.get("mailbox_id") == box.id and source.get("message_id") == header["message_id"]
                        and source.get("provider") == provider):
                    return fresh
    unavailable[0]["reason"] = "SENT_REPAIR_UNAVAILABLE"
    return value


def _recover_witness(root, actor, box, scope, folder, state, uid, header, deadline):
    from zylch.rpc import setup
    from zylch.services import task_assignment_evidence as evidence
    from zylch.tools.email_archive import EmailArchiveManager

    deadline = min(deadline, time.monotonic() + 10)
    if not setup._email_intake_lock.acquire(blocking=False):
        return False
    setup._email_intake_loop_run = None
    try:
        mid = header["message_id"]
        if mail.mailbox_digest(actor) != scope:
            return False
        count = _archive_matches(actor, box, mid, deadline)
        if count not in (0, 1):
            return False
        with evidence.provider_client(actor, box, root, deadline) as client:
            fresh, observed = client.folder_headers(folder, deadline=deadline, uids=[uid], proof=True)
            if (observed.uidvalidity != state.uidvalidity or (count == 0 and observed != state) or set(fresh) != {uid}
                    or any(fresh[uid].get(k) != v for k, v in header.items() if k != "flags")
                    or {"\\Draft", "\\Deleted"}.intersection(fresh[uid]["flags"]) or fresh[uid].get("pec_markers")):
                return False
            # A concurrent insertion is usable only after fresh exact Sent proof.
            if count == 1:
                return True
            messages, failed = client.fetch_messages_by_uid(folder, [uid])
            if failed or set(messages) != {uid}:
                return False
            message = messages[uid]
            proof = fresh[uid]
            if (message["message_id"] != mid or message.get("pec_markers")
                    or any(mail.addresses(message.get(k, "")) != mail.addresses(proof[k])
                           for k in ("from_email", "to", "cc", "reply_to"))
                    or any(read_identifiers(message.get(k, "")) != read_identifiers(proof[k])
                           for k in ("references", "in_reply_to"))
                    or any(message.get(k, "") != proof[k] for k in
                           ("auto_submitted", "precedence", "x_autoreply", "x_auto_response_suppress"))):
                return False
            date = parsedate_to_datetime(message["date"])
            if date.tzinfo is None or date != parsedate_to_datetime(proof["date"]) or not 0 < date.timestamp() <= time.time():
                return False
            if client.folder_headers(folder, deadline=deadline, uids=[uid], proof=True) != (fresh, state):
                return False
            archive = EmailArchiveManager(client, actor.mailbox, mailbox=box)
            row = archive._convert_message(message)
            if time.monotonic() >= deadline or mail.mailbox_digest(actor) != scope:
                return False
            return archive.supabase.store_emails_batch(actor.mailbox, [row], mailbox_id=box.id, insert_only=True) == 1
    except Exception:
        return False
    finally:
        setup._email_intake_lock.release()


def candidates(actor, current, known, root, *, deadline, mailbox_scope=None, closed_witnesses=False):
    """Fresh complete Sent membership; never publish another owner's mail content."""
    from . import task_assignment_evidence as evidence

    scope = mail.mailbox_digest(actor)
    result = []
    for box in mail.evidence_boxes(actor, current, root, mailbox_scope):
        entry = _entry(actor, box, scope, deadline, root=root if mail.copy_observation.get() else None)
        remaining = deadline - time.monotonic()
        if remaining <= 0 or not entry.lock.acquire(timeout=max(0, remaining)):
            raise AssignmentError("Sent observation deadline exceeded")
        readers = ExitStack()
        try:
            client = readers.enter_context(evidence.provider_client(actor, box, root, deadline))
            with client.provider_deadline(deadline):
                if not entry.folder:
                    entry.folder = client._find_sent_folder()
                if not entry.folder:
                    raise AssignmentError("Actual Sent folder unavailable")
                state = client.examine_existing(entry.folder, deadline=deadline)
                scoped = [row for row in known if row["mailbox_id"] == box.id]
                search = mail.preferred(known, mail.primary_id(actor.mailbox)) if mail.copy_mode.get() else scoped
                extra_keys = [alias for row in known if (alias := mail.thread_alias(row))] if mail.copy_mode.get() else []
                component_key = (root, mail.row_digest(known), tuple(sorted(set(extra_keys)))) if mail.copy_mode.get() else (root, mail.row_digest(scoped))
                if state != entry.state or component_key != entry.component_key:
                    entry.headers = {}
                    entry.state = None
                    entry.component_key = None
                    headers = _component_headers(client, entry.folder, search, root, state, deadline, extra_keys=extra_keys) if extra_keys else _component_headers(client, entry.folder, search, root, state, deadline)
                    entry.headers, entry.state, entry.component_key = headers, state, component_key
                aliases = mail.member_senders(actor, current, box)
                related = []
                scoped = [row for row in known if row["mailbox_id"] == box.id]
                ancestry = {row["message_id_header"]: row for row in scoped}
                if len(ancestry) != len(scoped):
                    duplicate = next(mid for mid, count in Counter(
                        row["message_id_header"] for row in scoped
                    ).items() if count > 1)
                    _correspondence(actor, box, root, scoped, duplicate, 2, deadline,
                                    entry.folder, state)
                    raise AssignmentError("Ambiguous scoped RFC identity")
                if mail.copy_mode.get():
                    ancestry = {row["message_id_header"]: row for row in search}
                provider_ids = set()
                duplicate_ids = set()
                for header in entry.headers.values():
                    mid = header["message_id"]
                    if mid in provider_ids:
                        duplicate_ids.add(mid)
                    provider_ids.add(mid)
                    ancestry[mid] = {**header, "mailbox_id": box.id}
                # Only purported exact-root ancestry can hold this thread. A
                # malformed unrelated historical message is not a global veto.
                children = {}
                component_ids = {root, *extra_keys}
                for row in search:
                    component_ids.add(row["message_id_header"])
                    component_ids.update(mail.references(row.get("references") or ""))
                    component_ids.update(mail.references(row.get("in_reply_to") or ""))
                relevant_ids = set(component_ids)
                for header in [*ancestry.values(), *entry.headers.values()]:
                    mid = header.get("message_id") or header.get("message_id_header")
                    parents = read_identifiers(header.get("references")) + read_identifiers(header.get("in_reply_to"))
                    if component_ids & set(parents) or mid in component_ids:
                        relevant_ids.add(mid)
                    for parent in parents:
                        children.setdefault(parent, set()).add(mid)
                pending = list(relevant_ids)
                while pending:
                    for child in children.get(pending.pop(), ()):
                        if child not in relevant_ids:
                            relevant_ids.add(child)
                            pending.append(child)
                proof_ids = set(relevant_ids)
                pending = list(proof_ids)
                while pending:
                    header = ancestry.get(pending.pop())
                    if header is None:
                        continue
                    for parent in read_identifiers(header.get("references")) + read_identifiers(header.get("in_reply_to")):
                        if parent in ancestry and parent not in proof_ids:
                            proof_ids.add(parent)
                            pending.append(parent)
                graph = mail.Ancestry(root, {mid: ancestry[mid] for mid in proof_ids if mid in ancestry}, deadline=deadline)
                if duplicate_ids & relevant_ids:
                    raise AssignmentError("Ambiguous Sent RFC identity")
                for uid, header in entry.headers.items():
                    if header["message_id"] not in relevant_ids:
                        continue
                    if time.monotonic() >= deadline:
                        raise AssignmentError("Sent observation deadline exceeded")
                    if not mail.addresses(header["from_email"]) <= aliases:
                        continue
                    if header["message_id"] == root and not (header.get("in_reply_to") or header.get("references")):
                        continue
                    if mail.copy_mode.get() or mail.belongs({**header, "mailbox_id": box.id}, root, graph):
                        related.append(uid)
                if len(related) > 20:
                    raise AssignmentError("Reply candidates exceed bounds")
                fresh, observed = (client.folder_headers(entry.folder, deadline=deadline, uids=related, max_messages=max(state.exists, mail.MAX_MESSAGES),
                                                       proof=closed_witnesses)
                                   if related else ({}, entry.state))
                if observed != entry.state:
                    raise AssignmentError("Sent identity changed during observation")
                for uid in related:
                    header = fresh[uid]
                    if header != entry.headers[uid]:
                        # Flags may change; immutable identity/header bytes may not.
                        old = {k: v for k, v in entry.headers[uid].items() if k != "flags"}
                        now = {k: v for k, v in header.items() if k != "flags"}
                        if closed_witnesses:
                            now = {k: now[k] for k in old if k in now}
                        if old != now:
                            raise AssignmentError("Sent message identity changed")
                    if "\\Draft" in header["flags"]:
                        continue
                    matches = [row for row in scoped if row["message_id_header"] == header["message_id"]]
                    _correspondence(actor, box, root, scoped, header["message_id"],
                                    len(matches), deadline, entry.folder, state, uid)
                    if len(matches) != 1:
                        reason = "SENT_REPLY_NOT_SYNCED"
                        missing = _missing_witness.get()
                        if mail.copy_observation.get():
                            archive = _archive_matches(actor, box, header["message_id"], deadline) if not matches else None
                            reason = ("SENT_SCOPED_MULTIPLE" if matches else
                                      "SENT_ARCHIVE_UNKNOWN" if archive is None else
                                      "SENT_ARCHIVE_PRESENT_UNSCOPED" if archive == 1 else
                                      "SENT_ARCHIVE_MULTIPLE_UNSCOPED" if archive > 1 else reason)
                            if (archive == 0 and missing is not None and len(mail.addresses(header["from_email"])) == 1
                                    and mail.addresses(header["from_email"]) <= aliases
                                    and mail.belongs({**header, "mailbox_id": box.id}, root, graph)):
                                missing.append((actor, box, scope, entry.folder, state, uid, header, deadline))
                        report_refusal(reason)
                        result.append({"complete": False, "judgement": "UNKNOWN",
                                       "reason": reason, "source": None})
                    else:
                        row = matches[0]
                        item = {"source_id": row["id"]}
                        if closed_witnesses:
                            # Verify legacy inherited references against the fresh
                            # exact Sent UID without another body read.
                            matched = evidence._member_ancestry(row, header, search)
                            if matched is None:
                                raise AssignmentError("Conflicting RFC source identity")
                            item["live_ancestry"], _ = matched
                            senders = mail.addresses(header["from_email"])
                            if (len(senders) == 1 and senders <= aliases and senders == mail.addresses(row["from_email"] or "")
                                    and not {"\\Draft", "\\Deleted"}.intersection(header["flags"]) and not header["pec_markers"]
                                    and mail.belongs({**header, "mailbox_id": box.id}, root, graph)):
                                item["source"] = dict(actor_uid=actor.uid, mailbox_id=box.id, message_id=header["message_id"],
                                                      thread_key=root, observation_only=True,
                                                      provider=dict(folder=entry.folder, uid=uid, uidvalidity=state.uidvalidity))
                        result.append(item)
                if client.examine_existing(entry.folder, deadline=deadline) != entry.state:
                    raise AssignmentError("Sent identity changed during observation")
        except Exception:
            entry.invalidate()
            raise
        finally:
            try:
                readers.close()
            finally:
                entry.lock.release()
    if mail.mailbox_digest(actor) != scope:
        raise AssignmentError("Mailbox scope changed during observation")
    return result
