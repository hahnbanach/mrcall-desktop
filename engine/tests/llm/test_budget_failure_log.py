"""A refused budget reservation names its cause in the log, never to the caller."""

import logging
import sqlite3
from contextlib import nullcontext

import pytest
from sqlalchemy import create_engine, text

from zylch.llm import budget
from zylch.llm.budget_pricing import BudgetError
from zylch.qonto.logging import private_scope
from zylch.storage import database


@pytest.mark.parametrize("scope", [nullcontext, private_scope], ids=["plain", "inside a model request"])
def test_locked_ledger_logs_sqlite_code_and_hides_details(tmp_path, monkeypatch, caplog, scope):
    path = tmp_path / "private-profile.db"
    engine = create_engine(f"sqlite:///{path}", connect_args={"timeout": 0})
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE llm_usage (id TEXT)"))
        conn.execute(text("CREATE TABLE llm_reservations (id TEXT)"))
    monkeypatch.setattr(database, "get_engine", lambda: engine)
    holder = sqlite3.connect(path, isolation_level=None)
    holder.execute("BEGIN IMMEDIATE")
    try:
        with caplog.at_level(logging.ERROR, logger="zylch.llm.budget"):
            with scope(), pytest.raises(BudgetError) as refusal:
                with budget._transaction():
                    pytest.fail("a locked ledger admitted a transaction")
    finally:
        holder.close()
        engine.dispose()
    record = next(r for r in caplog.records if r.name == "zylch.llm.budget")
    assert "error=OperationalError sqlite=SQLITE_BUSY" in record.getMessage()
    assert "private-profile" not in record.getMessage() and record.exc_info is None
    assert "SQLITE" not in str(refusal.value) and "private-profile" not in str(refusal.value)
