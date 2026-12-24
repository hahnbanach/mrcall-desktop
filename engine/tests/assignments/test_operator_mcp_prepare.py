"""prepare_reply on a person's request: one mailbox draft, recovery without a second generation."""

import asyncio
import time
from types import SimpleNamespace

import pytest
from test_draft_policy import mail as mail_fixture
from test_evidence_rpc import assign
from mail_fixture import ROOT, REPLY
from native_mailbox import NativeMailbox, install, parsed
from cs.operator_read import ReadGrant
from zylch.operator_mcp.effects import GrantedEffects
from zylch.operator_mcp.read_port import ProfileBinding
from zylch.services import operator_reply_generation as generation
from zylch.services import operator_reply_operations as replies
from zylch.services import task_assignment_projection as projection
from zylch.services.mailbox_draft_mime import MailboxDraftError, build, handle
from zylch.services.mailbox_drafts import MailboxDrafts
from zylch.services.operator_reply_operations import ReplyRefusal, ReviewRequired
from zylch.storage import database as db
from zylch.storage.models import Draft
from zylch.storage.storage import Storage
from zylch.workers.thread_presenter import strip_quoted

OWNER, UID = "alice@example.test", "alice"
BODY = "Hello,\n\nthank you for writing.\nBest regards"
SCOPES = frozenset({"operator.read", "email.read", "draft.read", "instructions.read", "draft.prepare", "operator.use"})


@pytest.fixture
def mail(env, monkeypatch):
    return mail_fixture.__wrapped__(env, monkeypatch)


def ancestry_conflict_rows(mail):
    """A stored reply whose References join two stored roots: the RFC conflict projection."""
    mail.add("<other-root@example.test>", "someone@example.test", OWNER)
    mail.add("<crossed@example.test>", "customer@example.test", OWNER, reply=ROOT)
    with db.get_session() as session:
        from zylch.storage.models import Email

        row = session.query(Email).filter(Email.message_id_header == "<crossed@example.test>").one()
        row.references = f"<other-root@example.test> {ROOT}"


class Verifier:
    def __init__(self, scopes, mailbox_id, space):
        self.scopes, self.mailbox_id, self.space = scopes, mailbox_id, space
        self.expires_at = int(time.time()) + 300

    async def verify_token(self, token):
        return SimpleNamespace(claims={"token": token})

    def grant(self, claims):
        return ReadGrant(UID, UID, self.space, "client", "https://operator.example/operator/alice/mcp",
                         self.expires_at, self.scopes, frozenset({"mail", "drafts", "instructions"}),
                         frozenset({self.mailbox_id}), "grant")


class Port:
    def __init__(self, mailbox_id, space):
        self.binding = ProfileBinding(UID, OWNER, space, frozenset({mailbox_id}), True)

    def context_binding(self, grant):
        return self.binding

    async def thread(self, grant, thread_key):
        rows = Storage.get_instance().get_thread_emails(OWNER, thread_key)
        return {"emails": [{**row, "body_plain": strip_quoted(row.get("body_plain") or "", cap=None),
                            "body_html": row.get("body_html") or "", "subject": row.get("subject") or "",
                            "from_email": (row.get("from_email") or "").strip()} for row in rows]}

    async def instructions(self, grant):
        return {"status": "available", "documents": [], "missing_paths": []}


@pytest.fixture
def mcp(env, mail, monkeypatch):
    install(monkeypatch)
    calls = []

    async def generate(context, request_text):
        calls.append(request_text)
        if request_text == "review":
            return ReviewRequired("needs a fact", ["price"])
        return BODY if request_text == "answer kindly" else f"{BODY}\n{request_text}"

    monkeypatch.setattr(generation, "generate", generate)
    effects = GrantedEffects(Verifier(SCOPES, mail.box, env.space), Port(mail.box, env.space))
    return SimpleNamespace(effects=effects, calls=calls, mail=mail)


def prepare(mcp, key="person-request-key-0001", text="answer kindly"):
    return asyncio.run(mcp.effects.prepare("token", key, ROOT, mcp.mail.root_id, [], text))


def recover(mcp, key="person-request-key-0001"):
    return asyncio.run(mcp.effects.recover("token", request_key=key))


def saved():
    """The mailbox's drafts as every caller reads them; the engine keeps no private row."""
    with db.get_session() as session:
        assert session.query(Draft).count() == 0
    return MailboxDrafts(OWNER).list()


def test_prepare_writes_one_plain_mailbox_draft(mcp):
    result = prepare(mcp)
    assert result["state"] == "completed", result
    rows = saved()
    assert len(rows) == 1 and NativeMailbox.creates == 1
    draft = rows[0]
    assert result["result"]["draft_id"] == draft["id"] and result["current_draft"] == {"exists": True}
    assert draft["body"].replace("\r\n", "\n").rstrip("\n") == BODY and draft["body_format"] == "plain"
    assert draft["thread_id"] == ROOT and draft["in_reply_to"] == ROOT and draft["references"] == [ROOT]
    message = parsed(next(iter(NativeMailbox.drafts.values()))["raw"])
    assert message.get_content_type() == "text/plain" and str(message["To"]) == "customer@example.test"
    assert mcp.calls == ["answer kindly"]


def test_same_key_returns_the_saved_result_without_a_second_draft(mcp):
    first = prepare(mcp)
    again = prepare(mcp)
    assert again["operation_id"] == first["operation_id"]
    assert again["result"]["draft_id"] == first["result"]["draft_id"]
    assert NativeMailbox.creates == 1 and len(mcp.calls) == 1 and len(saved()) == 1


def test_prepare_on_a_held_thread_and_on_an_assigned_thread(mcp, env):
    mcp.mail.add(REPLY, OWNER, "customer@example.test", folder='"Sent"', reply=ROOT)
    assert projection.project(ROOT)["state"] == "needs-assignment"
    assert prepare(mcp)["state"] == "completed" and len(saved()) == 1
    NativeMailbox.drafts.clear()
    assign(env)
    assert projection.project(ROOT)["state"] == "assigned"
    second = prepare(mcp, key="person-request-key-0002", text="answer again")
    assert second["state"] == "completed", second
    assert len(saved()) == 1 and NativeMailbox.creates == 2 and len(mcp.calls) == 2


def test_needs_review_records_on_an_assigned_thread(mcp, env):
    assign(env)
    result = prepare(mcp, text="review")
    assert result["state"] == "needs_review" and result["review"]["reason"] == "needs a fact"
    assert result["result"] is None and not saved()


def test_a_draft_on_the_root_refuses_before_generating(mcp):
    raw = build(OWNER, to=["customer@example.test"], subject="Re: earlier", body="earlier text",
                in_reply_to=ROOT, references=[ROOT])
    native = NativeMailbox(OWNER).create_draft(raw)
    # The MCP server maps ReplyRefusal to the tool's ReadError with the same text.
    with pytest.raises(ReplyRefusal) as refusal:
        prepare(mcp)
    assert str(refusal.value) == "review_copy_exists_on_thread:Drafts/native/" + handle(OWNER, native["id"])
    assert not mcp.calls and len(saved()) == NativeMailbox.creates == 1


def test_an_unreadable_drafts_folder_names_its_cause_before_generating(mcp, monkeypatch):
    from zylch.services.exact_draft_delivery import EvidenceRefusal

    for error, cause in ((EvidenceRefusal("inventory_byte_limit"), "inventory_byte_limit"),
                         (OSError("connection reset"), "provider_observation_unavailable")):
        def unreadable(self, error=error):
            raise error

        with monkeypatch.context() as patch:
            patch.setattr(NativeMailbox, "list_drafts", unreadable)
            with pytest.raises(ReplyRefusal, match="^drafts_inventory_unavailable:" + cause + "$"):
                prepare(mcp)
        assert not mcp.calls and not saved()


def test_a_failure_before_the_append_is_recovered_as_not_dispatched(mcp, monkeypatch):
    def unreachable(self, target):
        raise RuntimeError("process ended")

    with monkeypatch.context() as patch:
        patch.setattr(NativeMailbox, "thread_for_message", unreachable)
        with pytest.raises(MailboxDraftError, match="mailbox_provider_unavailable"):
            prepare(mcp)
    for _ in range(2):
        recovered = recover(mcp)
        assert recovered["result"]["effect_certainty"] == "not-dispatched", recovered
        assert NativeMailbox.creates == 0 and len(mcp.calls) == 1 and not saved()


def test_recover_reports_an_attempt_still_running(mcp, monkeypatch):
    observed = []

    async def generate(context, request_text):
        # The operation row is committed as running before the model is called.
        observed.append(await mcp.effects.recover("token", request_key="person-request-key-0001"))
        return BODY

    monkeypatch.setattr(generation, "generate", generate)
    assert prepare(mcp)["state"] == "completed"
    assert observed[0]["state"] == "running"
    assert observed[0]["result"] == {"cause": "reply_operation_in_progress", "effect_certainty": "unknown"}
    assert NativeMailbox.creates == 1


def test_recover_confirms_a_dispatched_draft_without_a_second_append(mcp, monkeypatch):
    append = NativeMailbox.create_draft

    def silent(self, raw, thread_id=None):
        append(self, raw, thread_id)
        raise TimeoutError("acknowledgment lost")

    with monkeypatch.context() as patch:
        patch.setattr(NativeMailbox, "create_draft", silent)
        with pytest.raises(MailboxDraftError, match="mailbox_provider_unavailable"):
            prepare(mcp)
    recovered = recover(mcp)
    assert recovered["state"] == "completed" and recovered["current_draft"] == {"exists": True}, recovered
    assert recovered["result"]["draft_id"] == saved()[0]["id"]
    assert NativeMailbox.creates == 1 and len(mcp.calls) == 1


def test_recover_after_a_lost_process_never_repeats_the_append(mcp, monkeypatch):
    def lost(self, raw, thread_id=None):
        raise SystemExit("process ended")

    with monkeypatch.context() as patch:
        patch.setattr(NativeMailbox, "create_draft", lost)
        with pytest.raises(SystemExit):
            prepare(mcp)
    monkeypatch.setattr(replies, "_START", "another-process")
    for _ in range(2):
        recovered = recover(mcp)
        assert recovered["state"] == "uncertain", recovered
        assert recovered["result"]["cause"] == "draft_creation_unconfirmed"
        assert recovered["result"]["effect_certainty"] == "unconfirmed"
        assert NativeMailbox.creates == 0 and len(mcp.calls) == 1 and not saved()


def test_in_reply_to_only_source_is_answered_on_its_stored_anchor(mcp):
    import uuid
    from datetime import datetime
    from zylch.storage.models import Email

    parent, child = "<parent@example.test>", "<child@example.test>"
    mcp.mail.add(parent, "customer@example.test", OWNER)
    source_id = str(uuid.uuid4())
    with db.get_session() as session:
        session.add(Email(id=source_id, owner_id=OWNER, mailbox_id=mcp.mail.box, gmail_id=child, thread_id=parent,
                          message_id_header=child, from_email="customer@example.test", to_email=OWNER,
                          references=None, in_reply_to=parent, date=datetime(2026, 10, 9, 10),
                          body_plain="Second question", subject="Question"))
    result = asyncio.run(mcp.effects.prepare("token", "person-request-key-0003", parent, source_id, [], "answer"))
    assert result["state"] == "completed", result
    draft = saved()[0]
    assert draft["references"] == [parent, child] and draft["in_reply_to"] == child and draft["thread_id"] == parent
    assert NativeMailbox.creates == 1
