"""A read left open on a pooled connection must not outlive its checkout.

SQLite keeps the read snapshot of a connection for as long as one of its
statements is unfinished. A write over that connection then fails at once
with "database is locked" as soon as any other connection has committed.
"""

import ast
import gc
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import text

from zylch.memory import store
from zylch.services import task_assignment_mail as mail
from zylch.services import task_source_roots as roots
from zylch.services.task_assignment_types import AssignmentError
from zylch.storage import database
from zylch.storage.models import Email

ENGINE_PACKAGE = Path(__file__).resolve().parents[2] / "zylch"


def _profile_engine(tmp_path, monkeypatch):
    monkeypatch.setenv("ZYLCH_DB_PATH", str(tmp_path / "zylch.db"))
    monkeypatch.setattr(database, "_engine", None)
    return database.get_engine(), tmp_path / "zylch.db"


def _company_engine(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "memory_db_path", lambda key: str(tmp_path / "memory.db"))
    monkeypatch.setattr(store, "memory_dir", lambda: str(tmp_path))
    return store.open_memory_engine("test-key", create=True), tmp_path / "memory.db"


@pytest.fixture(params=[_profile_engine, _company_engine], ids=["profile", "company"])
def shared(request, tmp_path, monkeypatch):
    engine, path = request.param(tmp_path, monkeypatch)
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE t (v INTEGER)"))
        conn.execute(text("INSERT INTO t VALUES (1), (2), (3)"))
    yield engine, path
    engine.dispose()


def _kept_by_a_traceback(engine):
    """A failure in the middle of a result, whose exception somebody keeps."""
    try:
        with engine.connect() as conn:
            result = conn.execute(text("SELECT v FROM t"))
            for _ in result:
                raise ValueError("stop")
    except ValueError as error:
        return error


def _kept_by_a_reference(engine):
    """A result read in part and still referenced after the connection closed."""
    with engine.connect() as conn:
        result = conn.execute(text("SELECT v FROM t"))
        result.fetchone()
    return result


def _commit_elsewhere(path):
    other = sqlite3.connect(path)
    with other:
        other.execute("INSERT INTO t VALUES (4)")
    other.close()


@pytest.mark.parametrize("reader", [_kept_by_a_traceback, _kept_by_a_reference])
def test_a_write_starts_from_a_fresh_view_whatever_a_reader_left(shared, reader):
    engine, path = shared
    gc.disable()
    try:
        kept = reader(engine)
        _commit_elsewhere(path)
        with engine.begin() as conn:
            conn.execute(text("INSERT INTO t VALUES (5)"))
        with engine.connect() as conn:
            assert conn.execute(text("SELECT count(*) FROM t")).scalar() == 5
        assert kept is not None
    finally:
        gc.enable()


MAIL_ID = {number: f"00000000-0000-0000-0000-00000000000{number}" for number in (1, 2)}


def _conversation_with_an_unreadable_mail(tmp_path, monkeypatch):
    engine, path = _profile_engine(tmp_path, monkeypatch)
    root = "<root@example.test>"
    Email.__table__.create(engine)
    with engine.begin() as conn:
        for number in (1, 2):
            conn.execute(
                Email.__table__.insert().values(
                    id=MAIL_ID[number],
                    owner_id="owner",
                    mailbox_id="box",
                    gmail_id=MAIL_ID[number],
                    thread_id=root,
                    message_id_header=root,
                    references="not-a-message-id",
                    from_email="a@example.test",
                    date=datetime(2026, 1, 1),
                    date_timestamp=1,
                )
            )
        conn.execute(text("CREATE TABLE t (v INTEGER)"))
    return engine, path, root


def test_mail_evidence_leaves_no_read_on_the_callers_connection(tmp_path, monkeypatch, caplog):
    """The read found open in production, on a connection the caller goes on to use."""
    engine, path, root = _conversation_with_an_unreadable_mail(tmp_path, monkeypatch)
    gc.disable()
    try:
        with engine.connect() as conn:
            with pytest.raises(AssignmentError) as kept:
                mail.rows(SimpleNamespace(mailbox="owner"), root, conn)
            _commit_elsewhere(path)
            conn.execute(text("INSERT INTO t VALUES (5)"))
            conn.commit()
        assert kept.value is not None
        assert any(f"mail id={mail_id} " in caplog.text for mail_id in MAIL_ID.values())
    finally:
        gc.enable()
        engine.dispose()


def test_a_task_whose_mail_cannot_be_read_is_listed_and_named_in_the_log(
    tmp_path, monkeypatch, caplog
):
    engine, _, _ = _conversation_with_an_unreadable_mail(tmp_path, monkeypatch)

    @contextmanager
    def company_store(write=True):
        yield None, "space"

    monkeypatch.setattr(roots.project_store, "connection", company_store)
    monkeypatch.setattr(roots.assignments, "_admit", lambda *a: None)
    monkeypatch.setattr(roots.identity, "recheck", lambda *a: None)
    task = {"id": "task-7", "event_type": "email", "event_id": MAIL_ID[1]}
    listed = roots.enrich(
        SimpleNamespace(mailbox="owner"), "owner", [task], deadline=time.monotonic() + 40
    )
    engine.dispose()
    assert listed[0]["source_root_state"] == "unresolved"
    assert "has an unreadable message identifier" in caplog.text
    assert "task id=task-7 stays unresolved" in caplog.text
    assert f"source mail ids=['{MAIL_ID[1]}']" in caplog.text


def test_every_sqlite_engine_is_built_by_the_one_factory():
    """``create_engine`` anywhere else would pool connections without the reset."""
    callers = set()
    for source in ENGINE_PACKAGE.rglob("*.py"):
        for node in ast.walk(ast.parse(source.read_text())):
            if isinstance(node, ast.Call):
                name = getattr(node.func, "id", getattr(node.func, "attr", None))
                if name == "create_engine":
                    callers.add(source.relative_to(ENGINE_PACKAGE).as_posix())
    assert callers == {"storage/sqlite_engine.py"}
