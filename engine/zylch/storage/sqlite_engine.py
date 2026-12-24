"""The one way the engine builds a pooled SQLite engine.

SQLite keeps the read snapshot of a connection for as long as one of its
statements is unfinished, and pysqlite's ``rollback`` leaves statements
alone. A result kept alive past its use (by an exception's traceback, a
reference cycle, a variable) would therefore hold an old snapshot on a
pooled connection, and every later write over that connection would fail at
once with "database is locked". So a connection that returns to the pool
closes every cursor it handed out.
"""

import sqlite3
import weakref

from sqlalchemy import Engine, create_engine, event


class _TrackedConnection(sqlite3.Connection):
    """A connection that knows the cursors it created.

    Only ``cursor()`` is tracked: SQLAlchemy runs every statement through it.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._cursors: weakref.WeakSet = weakref.WeakSet()

    def cursor(self, *args, **kwargs):
        cursor = super().cursor(*args, **kwargs)
        self._cursors.add(cursor)
        return cursor

    def end_reads(self) -> None:
        for cursor in list(self._cursors):
            cursor.close()
        self._cursors.clear()


def sqlite_engine(url: str, **kwargs) -> Engine:
    """``create_engine`` for SQLite: no read survives a return to the pool."""
    connect_args = {**kwargs.pop("connect_args", {}), "factory": _TrackedConnection}
    engine = create_engine(url, connect_args=connect_args, **kwargs)

    @event.listens_for(engine, "reset")
    def _end_reads(dbapi_conn, _record, _reset_state):
        dbapi_conn.end_reads()

    return engine
