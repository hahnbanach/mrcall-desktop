import asyncio
from datetime import datetime
from types import SimpleNamespace

from tests.memory.mnemonic_env import COMPANY_A, COMPANY_B, boot
from zylch.storage import database
from zylch.storage.models import Blob, Email, EmailBlob, Mailbox
from zylch.storage.storage import Storage
from zylch.tools.contact_tools import SearchLocalMemoryTool
from zylch.tools.read_email_tool import ReadEmailTool
from zylch.tools.session_state import SessionState


def test_source_pages_reach_the_original_only_from_its_own_archive(tmp_path, monkeypatch):
    uid = "enrolled-a"
    owner = uid + "@company.test"
    peer = "enrolled-b@company.test"
    boot(monkeypatch, tmp_path, uid, COMPANY_A)
    with database.get_session() as session:
        for card, namespace, author in [
            ("shared", "user:company", peer),
            ("private", "prefs:other", peer),
        ]:
            session.add(
                Blob(id=card, namespace=namespace, owner_id=author, content="Later summary.")
            )
        session.add(
            Mailbox(
                id="retired",
                owner_id=owner,
                address="old@example.test",
                removed_at=datetime(2026, 1, 1),
            )
        )
        session.flush()
        for i in range(10):
            key = f"mail-{i}"
            if i != 5:
                email = Email(
                    id=key,
                    owner_id=peer if i == 6 else owner,
                    gmail_id=key,
                    thread_id=key,
                    date=datetime(2025, 1, i + 1),
                    subject="Archived original",
                    body_plain=f"source-{i}: scheduled 7 units, unpaid",
                )
                if i == 7:
                    email.mailbox_id = "retired"
                session.add(email)
            session.add(
                EmailBlob(
                    blob_id="shared",
                    email_id=key,
                    owner_id=peer if i == 8 else owner,
                    company_key=COMPANY_B if i == 9 else COMPANY_A,
                )
            )
        session.add(EmailBlob(blob_id="private", email_id="mail-0", owner_id=owner))
    hit = SimpleNamespace(
        blob_id="shared",
        namespace="user:company",
        content="Later summary.",
        hybrid_score=1,
        fts_score=1,
        semantic_score=1,
    )
    ranker = SimpleNamespace(search=lambda **kwargs: [hit])
    tool = SearchLocalMemoryTool(search_engine=ranker, owner_id=owner)
    try:
        result = asyncio.run(tool.execute("what is the process?"))
        card = result.data["results"][0]
        page = card["email_sources"]
        assert card["content"] == hit.content
        assert [x["email_id"] for x in page["messages"]] == ["mail-0", "mail-1", "mail-2", "mail-3"]
        assert page["next_after_email_id"] == "mail-3"
        assert "source-3:" not in str(result.data)
        next_page = asyncio.run(tool.execute(source_blob_id="shared", after_email_id="mail-3")).data
        assert [x["email_id"] for x in next_page["messages"]] == ["mail-4"]
        assert next_page["next_after_email_id"] is None
        original = asyncio.run(
            ReadEmailTool(Storage(), SessionState(owner_id=owner)).execute(
                "mail-3", source_blob_id="shared"
            )
        )
        assert original.data["body_plain"] == "source-3: scheduled 7 units, unpaid"
        assert original.data["headers"]["date"].startswith("2025-01-04")
        assert not asyncio.run(
            ReadEmailTool(Storage(), owner_id=owner).execute("mail-7", source_blob_id="shared")
        ).data
        with database.get_session() as session:
            session.add(
                Email(
                    id="replacement",
                    owner_id=owner,
                    gmail_id="mail-5",
                    thread_id="another",
                    date=datetime(2026, 2, 1),
                    subject="Different message",
                )
            )
        reader = ReadEmailTool(Storage(), owner_id=owner)
        assert not asyncio.run(reader.execute("mail-5", source_blob_id="shared")).data
        assert asyncio.run(reader.execute("mail-5")).data["id"] == "replacement"
        assert not asyncio.run(reader.execute("mail-0", source_blob_id="private")).data
        assert not asyncio.run(tool.execute("query", source_blob_id="shared")).data
        assert not asyncio.run(tool.execute(source_blob_id="private")).data["messages"]
        boot(monkeypatch, tmp_path, "enrolled-b", COMPANY_B)
        assert not asyncio.run(tool.execute(source_blob_id="shared")).data["messages"]
    finally:
        database.dispose_engine()
