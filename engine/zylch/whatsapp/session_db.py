"""Read neonize's session database without opening it in the engine process.

``whatsapp.db`` is held by the SQLite library compiled into neonize. Python's
``sqlite3`` is a second library: each keeps its own account of the process's
POSIX locks, so closing a Python connection drops the locks neonize holds. A
child process has locks of its own, so it does the reading and returns rows.

This file also runs as a script in that child: standard library only.
"""

import json
import sqlite3
import subprocess
import sys
from pathlib import Path

CHILD_FLAG = "--read-whatsapp-session"
TIMEOUT_SECONDS = 60
COLUMNS = {
    "whatsmeow_lid_map": ("lid", "pn"),
    "whatsmeow_contacts": ("their_jid", "full_name", "first_name", "push_name", "business_name"),
    "whatsmeow_chat_settings": ("chat_jid", "archived"),
}


def snapshot(path: str, *tables: str) -> sqlite3.Connection:
    """An in-memory copy of ``tables``; a table the source lacks is absent."""
    command = (
        [sys.executable, CHILD_FLAG]
        if getattr(sys, "frozen", False)
        else [sys.executable, "-I", __file__]
    )
    done = subprocess.run(
        [*command, str(path), *tables], capture_output=True, timeout=TIMEOUT_SECONDS
    )
    if done.returncode != 0:
        lines = done.stderr.decode("utf-8", errors="replace").strip().splitlines()
        reason = lines[-1] if lines else f"exit {done.returncode}"
        raise RuntimeError(f"WhatsApp session read failed: {reason}")
    copy = sqlite3.connect(":memory:")
    for table, rows in json.loads(done.stdout).items():
        columns = COLUMNS[table]
        copy.execute(f"CREATE TABLE {table} ({', '.join(columns)})")
        marks = ", ".join("?" * len(columns))
        copy.executemany(f"INSERT INTO {table} VALUES ({marks})", rows)
        copy.execute(f"CREATE INDEX {table}_key ON {table} ({columns[0]})")
    return copy


def main(arguments: list[str]) -> int:
    """Child side: print the requested tables of one database as JSON."""
    path, *tables = arguments
    source = sqlite3.connect(Path(path).absolute().as_uri() + "?mode=ro", uri=True)
    try:
        present = {
            row[0] for row in source.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        result = {
            table: source.execute(f"SELECT {', '.join(COLUMNS[table])} FROM {table}").fetchall()
            for table in tables
            if table in present
        }
    finally:
        source.close()
    sys.stdout.write(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
