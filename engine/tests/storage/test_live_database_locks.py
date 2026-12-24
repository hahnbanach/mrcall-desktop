"""A live database is never opened as a plain file (docs/ARCHITECTURE.md).

In each test this process is the engine: it holds a database, runs one of its
own paths over it, and a second process then opens and closes the database.
When the engine has lost its locks, that second process takes itself for the
last user and deletes the write-ahead log the engine is still writing into.
"""

import ctypes
import shutil
import sqlite3
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine

pytestmark = pytest.mark.skipif(
    not sys.platform.startswith("linux"), reason="reads /proc to find the loaded SQLite"
)

VISIT = """
import sqlite3, sys
connection = sqlite3.connect(sys.argv[1], timeout=2)
print(connection.execute("SELECT count(*) FROM " + sys.argv[2]).fetchone()[0])
connection.close()
"""


def other_process_count(db: Path, table: str) -> int:
    done = subprocess.run(
        [sys.executable, "-I", "-c", VISIT, str(db), table],
        capture_output=True,
        text=True,
        check=True,
    )
    return int(done.stdout)


def assert_log_kept(db: Path, table: str, write, rows: int) -> None:
    """``rows`` committed so far; ``write`` commits one more on the held handle."""
    log = Path(f"{db}-wal")
    held = log.stat().st_ino
    assert other_process_count(db, table) == rows
    assert log.exists() and log.stat().st_ino == held, "a second process deleted the live log"
    write()
    assert other_process_count(db, table) == rows + 1, "the engine writes into a deleted file"


@contextmanager
def held_database(db: Path):
    """``zylch.db`` as the engine holds it: WAL, one pooled connection, written to."""
    engine = create_engine(f"sqlite:///{db}")
    with engine.connect() as connection:
        connection.exec_driver_sql("PRAGMA journal_mode=WAL")
        connection.exec_driver_sql(
            "CREATE TABLE emails (id TEXT, owner_id TEXT, mailbox_id TEXT, message_id_header TEXT)"
        )
        connection.commit()

        def write():
            connection.exec_driver_sql("INSERT INTO emails VALUES ('a', 'o', 'b', '<m@x>')")
            connection.commit()

        write()
        try:
            yield engine, write
        finally:
            engine.dispose()


def test_assignment_diagnostic_keeps_the_log(tmp_path, monkeypatch):
    from zylch.services.task_assignment_sent_index import _archive_matches
    from zylch.storage import database

    db = tmp_path / "zylch.db"
    with held_database(db) as (engine, write):
        monkeypatch.setattr(database, "_engine", engine)
        for _ in range(20):  # the diagnostic gives up after 50 ms on a slow host
            found = _archive_matches(
                SimpleNamespace(mailbox="o"),
                SimpleNamespace(id="b"),
                "<m@x>",
                time.monotonic() + 5,
            )
            if found is not None:
                break
        assert found == 1
        assert_log_kept(db, "emails", write, 1)


def test_engine_database_is_refused_as_an_attachment(tmp_path, monkeypatch):
    from zylch.email.imap_client import IMAPClient
    from zylch.utils.safe_paths import PathRefused

    profile = tmp_path / "profiles" / "uid"
    (profile / "downloads").mkdir(parents=True)
    monkeypatch.setenv("ZYLCH_HOME", str(tmp_path))
    monkeypatch.setenv("ZYLCH_PROFILE_DIR", str(profile))
    client = IMAPClient.__new__(IMAPClient)
    client.email_addr = "me@example.com"

    def attach(path):
        return client.prepare_message(
            "you@example.com", "s", "b", attachment_paths=[str(path)]
        )

    db = profile / "zylch.db"
    with held_database(db) as (_, write):
        for name in (db, Path(f"{db}-wal")):
            with pytest.raises(PathRefused):
                attach(name)
        assert_log_kept(db, "emails", write, 1)

    document = profile / "downloads" / "export.db"
    document.write_bytes(b"a file someone mailed us")
    attach(document)


def test_second_transcript_binding_keeps_the_lock(tmp_path):
    from zylch.services.voice.sessions import CallSessions

    profile = tmp_path / "owner"
    profile.mkdir()
    (profile / "zylch.db").touch()
    first = CallSessions(profile, "owner", "business", "+390000000000")
    first.db.execute("BEGIN IMMEDIATE")
    second = CallSessions(profile, "owner", "business", "+390000000000")
    try:
        done = subprocess.run(
            [
                sys.executable,
                "-I",
                "-c",
                "import sqlite3, sys; sqlite3.connect(sys.argv[1], timeout=0.2)"
                ".execute('BEGIN IMMEDIATE')",
                str(first.path),
            ],
            capture_output=True,
            text=True,
        )
        assert "database is locked" in done.stderr, "the engine's write lock was dropped"
    finally:
        second.db.close()
        first.db.rollback()
        first.db.close()


@contextmanager
def held_by_second_sqlite(db: Path, tmp_path: Path):
    """``whatsapp.db`` as neonize holds it: by a SQLite library of its own.

    A private copy of the system library keeps its own lock bookkeeping, like
    the one compiled into neonize.
    """
    import _sqlite3  # noqa: F401  - loads libsqlite3 so /proc names it

    loaded = next(
        line.split()[-1]
        for line in Path("/proc/self/maps").read_text().splitlines()
        if "libsqlite3.so" in line
    )
    library = ctypes.CDLL(shutil.copy(loaded, tmp_path / "second-sqlite.so"))
    handle = ctypes.c_void_p()
    assert library.sqlite3_open(str(db).encode(), ctypes.byref(handle)) == 0

    def run(sql):
        assert library.sqlite3_exec(handle, sql.encode(), None, None, None) == 0, sql

    run("PRAGMA journal_mode=WAL")
    run("CREATE TABLE whatsmeow_chat_settings (chat_jid TEXT, archived BOOLEAN)")
    run("CREATE TABLE whatsmeow_lid_map (lid TEXT, pn TEXT)")
    run(
        "CREATE TABLE whatsmeow_contacts (their_jid TEXT, full_name TEXT, "
        "first_name TEXT, push_name TEXT, business_name TEXT)"
    )
    run("INSERT INTO whatsmeow_chat_settings VALUES ('1@g.us', 1)")
    run("INSERT INTO whatsmeow_contacts VALUES ('7@lid', 'Anna', '', '', '')")
    try:
        yield lambda: run("INSERT INTO whatsmeow_chat_settings VALUES ('2@g.us', 1)")
    finally:
        library.sqlite3_close(handle)


def test_archived_chats_read_keeps_the_whatsapp_log(tmp_path, monkeypatch):
    from zylch.whatsapp.sync import get_archived_chat_jids

    db = tmp_path / "whatsapp.db"
    monkeypatch.setattr("zylch.whatsapp.client._default_wa_db", lambda: str(db))
    with held_by_second_sqlite(db, tmp_path) as write:
        assert get_archived_chat_jids() == {"1@g.us"}
        assert_log_kept(db, "whatsmeow_chat_settings", write, 1)


def test_lid_contact_sync_keeps_the_whatsapp_log(tmp_path, monkeypatch):
    from zylch.whatsapp import sync

    stored = []

    class Query:
        def __init__(self, entities):
            self.entities = entities

        def filter(self, *criteria, **values):
            return self

        filter_by = filter

        def all(self):
            return [("7@lid", None)] if len(self.entities) == 2 else []

        def first(self):
            return None

        one_or_none = first

    class Session:
        def query(self, *entities):
            return Query(entities)

        def add(self, row):
            stored.append(row)

        def flush(self):
            pass

        commit = flush

    @contextmanager
    def session():
        yield Session()

    db = tmp_path / "whatsapp.db"
    monkeypatch.setattr("zylch.whatsapp.client._default_wa_db", lambda: str(db))
    monkeypatch.setattr(sync, "get_session", session)
    service = sync.WhatsAppSyncService.__new__(sync.WhatsAppSyncService)
    service.owner_id = "owner"
    service._db_lock = __import__("threading").RLock()
    with held_by_second_sqlite(db, tmp_path) as write:
        assert service.sync_lid_contacts() == 1
        assert [row.name for row in stored] == ["Anna"]
        assert_log_kept(db, "whatsmeow_chat_settings", write, 1)
