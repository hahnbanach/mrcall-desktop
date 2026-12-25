"""Upgrade and rollback preserve the exact archive deduplication identity."""

import os
from pathlib import Path
import subprocess
import sys

import pytest


SCRIPT = r"""
import asyncio, json, os, sys
from datetime import datetime, timezone
# import the workspace's fake IMAP package without shadowing the selected engine
sys.path.remove("")
sys.path.insert(0, os.getcwd())
import tests
sys.path.pop(0)
from tests.email.fake_imap import FakeFolder, build_raw_message, make_client
from zylch.email import mailboxes
from zylch.services.sync_service import SyncService
from zylch.storage import database as db
from zylch.storage.storage import Storage
from zylch.storage.models import Email
import zylch.storage.storage as sm
import zylch

owner = "rollback@example.test"
db.init_db()
sm._generate_email_embedding = lambda _: None
folder = FakeFolder()
headers = ["<a@client.test>,", "<a@client.test>,<b@client.test>", "<a@client.test>\r\n <b@client.test>",
           "&lt;a@client.test&gt;", "=?utf-8?b?PGFAY2xpZW50LnRlc3Q+?=", "(gateway) <a@client.test>"]
for i, references in enumerate(headers, 1):
    mid = f"<{i}@client.test> (gateway)"
    raw = build_raw_message(mid, date=datetime.now(timezone.utc), to_addr=owner)
    raw = raw.replace(b"Subject:", f"References: {references}\r\nReply-To: customer@example.test\r\nSubject:".encode())
    folder.add(i, raw)
mailboxes.build_imap_client = lambda box: make_client({"INBOX": folder}, email_addr=box.address)
result = asyncio.run(SyncService(owner_id=owner, supabase_storage=Storage()).sync_emails(days_back=30))
assert result["success"] and not result["errors"], result
with db.get_session() as session:
    rows = sorted((row.id, row.gmail_id, row.message_id_header) for row in session.query(Email).all())
assert len(rows) == len(headers)
print(zylch.__file__, result["new_messages"], json.dumps(rows))
if sys.argv[1] == "old":
    assert result["new_messages"] == len(headers)
    with open(os.environ["ROLLBACK_ROWS"], "w") as stream:
        json.dump(rows, stream)
else:
    with open(os.environ["ROLLBACK_ROWS"]) as stream:
        assert json.load(stream) == [list(row) for row in rows]
    assert result["new_messages"] == 0
"""


def test_reply_header_upgrade_and_rollback(tmp_path):
    baseline = os.environ.get("DEV92_SITE_PACKAGES")
    if not baseline:
        pytest.skip("Set DEV92_SITE_PACKAGES to the retained dev92 package.")
    assert (Path(baseline) / "zylch" / "__init__.py").is_file()
    engine = Path(__file__).resolve().parents[2]
    profile = tmp_path / "profile"
    profile.mkdir()
    env = {**os.environ, "ZYLCH_DB_PATH": str(profile / "zylch.db"), "ZYLCH_PROFILE_DIR": str(profile),
           "MEMORY_DB_DIR": str(profile / "memory"), "EMAIL_ADDRESS": "rollback@example.test",
           "EMAIL_PASSWORD": "fixture-only", "MEMORY_KEY": "", "ROLLBACK_ROWS": str(profile / "rows.json")}
    for package, stage in ((baseline, "old"), (str(engine), "new"), (baseline, "back")):
        env["PYTHONPATH"] = os.pathsep.join((package, str(engine), os.environ.get("PYTHONPATH", "")))
        result = subprocess.run([sys.executable, "-c", SCRIPT, stage], cwd=engine, env=env,
                                capture_output=True, text=True, timeout=60)
        assert result.returncode == 0, result.stdout + result.stderr
        assert str(Path(package) / "zylch" / "__init__.py") in result.stdout
