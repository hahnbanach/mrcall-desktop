"""Public caller integration: one provider object, native edits and durable replay."""
import asyncio
from types import SimpleNamespace
import pytest
from mail_fixture import ROOT
from native_mailbox import NativeMailbox, install, parsed
from test_draft_policy import mail as mail_fixture
from test_operator_mcp_prepare import Port, Verifier, SCOPES
from zylch.operator_mcp.effects import GrantedEffects
from zylch.services import operator_reply_generation as generation
from zylch.services.mailbox_draft_mime import build
from zylch.storage import database as db
from zylch.storage.models import Draft
from zylch.storage.storage import Storage
from tests.email.test_imap_mailbox import Wire, provider as wire_provider
OWNER = "alice@example.test"


@pytest.fixture
def journey(env, monkeypatch):
    mail = mail_fixture.__wrapped__(env, monkeypatch)
    install(monkeypatch)
    calls = []
    async def generate(context, request):
        calls.append(request)
        return "A synthetic response for review."
    monkeypatch.setattr(generation, "generate", generate)
    effects = GrantedEffects(Verifier(SCOPES, mail.box, env.space), Port(mail.box, env.space))
    return SimpleNamespace(mail=mail, calls=calls, effects=effects)


def prepare(journey):
    return asyncio.run(journey.effects.prepare("token", "mailbox-prepare-key-0001", ROOT,
        journey.mail.root_id, [], "answer kindly"))


def test_mcp_native_edit_send_replay_and_no_private_draft(journey):
    result = prepare(journey)
    draft_id = result["result"]["draft_id"]
    native = next(iter(NativeMailbox.drafts.values()))
    edited_raw = build(OWNER, to=["edited-recipient@example.test"], subject="Edited subject",
        body="Saved by the person in Gmail.", in_reply_to=ROOT,
        references=[ROOT], message_id="<native-web-save@example.test>")
    NativeMailbox(OWNER).external_replace(native["id"], edited_raw)
    current = Storage.get_instance().list_drafts(OWNER)
    assert len(current) == 1 and current[0]["id"] != draft_id
    draft_id = current[0]["id"]
    outcome = asyncio.run(journey.effects.send("token", "mailbox-send-key-0000001", draft_id))
    assert outcome["ok"] and outcome["state"] == "sent"
    received = parsed(NativeMailbox.delivered[0])
    assert str(received["To"]) == "edited-recipient@example.test"
    assert str(received["Subject"]) == "Edited subject"
    assert received.get_content().strip() == "Saved by the person in Gmail."
    assert str(received["Message-ID"]) == outcome["message_id"]
    again = asyncio.run(journey.effects.send("token", "mailbox-send-key-0000001", draft_id))
    assert again["message_id"] == outcome["message_id"]
    assert NativeMailbox.transmissions == 1 and not NativeMailbox.drafts
    with db.get_session() as session:
        assert session.query(Draft).count() == 0
    replay = prepare(journey)
    assert replay["result"]["draft_id"] == result["result"]["draft_id"]
    assert replay["current_draft"] == {"exists": False}
    assert len(journey.calls) == 1 and NativeMailbox.creates == 1


def test_mcp_trash_then_prepare_replay_never_recreates(journey):
    result = prepare(journey)
    draft_id = result["result"]["draft_id"]
    outcome = asyncio.run(journey.effects.delete("token", "mailbox-trash-key-00001", draft_id))
    assert outcome["ok"] and NativeMailbox.trash and not NativeMailbox.drafts
    replay = prepare(journey)
    assert replay["current_draft"] == {"exists": False}
    assert NativeMailbox.creates == 1 and NativeMailbox.transmissions == 0


def set_source(journey, **values):
    from zylch.storage.models import Email
    with db.get_session() as session:
        session.query(Email).filter(Email.id == journey.mail.root_id).update(values)


def add_own_mailbox(address):
    from zylch.storage.models import Mailbox
    with db.get_session() as session:
        session.add(Mailbox(owner_id=OWNER, address=address, is_primary=False))


def copied_people():
    return [address.addr_spec for value in parsed(next(iter(NativeMailbox.drafts.values()))["raw"]).get_all("Cc", [])
            for address in value.addresses]


def test_mcp_draft_keeps_the_people_the_customer_copied(journey, monkeypatch):
    monkeypatch.setenv("EMAIL_ALIASES", "alias@example.test")
    set_source(journey, cc_email='"Rossi, Ada" <ada@example.test>, customer@example.test, alias@example.test, '
                                 'Alice@example.test, ADA@example.test')
    assert prepare(journey)["state"] == "completed"
    assert copied_people() == ["ada@example.test"]


def test_mcp_draft_never_copies_another_mailbox_of_the_profile(journey):
    add_own_mailbox("second@other-domain.test")
    set_source(journey, cc_email="ada@example.test, Second@other-domain.test")
    assert prepare(journey)["state"] == "completed"
    assert copied_people() == ["ada@example.test"]


def test_mcp_draft_reads_a_semicolon_list_and_a_folded_subject(journey):
    set_source(journey, cc_email="Ada <ada@example.test>; Bo <bo@example.test>", subject="A long subject\r\n folded")
    assert prepare(journey)["state"] == "completed"
    assert copied_people() == ["ada@example.test", "bo@example.test"]
    assert str(parsed(next(iter(NativeMailbox.drafts.values()))["raw"])["Subject"]) == "Re: A long subject folded"


def test_mcp_draft_leaves_out_a_copied_address_no_header_can_carry(journey):
    set_source(journey, cc_email="Ada <ada@example.test>, Bo <bo@example..test>")
    assert prepare(journey)["state"] == "completed"
    assert copied_people() == ["ada@example.test"]


def test_mcp_keeps_its_own_refusal_of_certified_mail_and_sends_a_draft_that_answers_one(journey):
    original = "<original@customer.test>"
    set_source(journey, original_message_id=original, pec_markers={"kind": "transport"})
    with pytest.raises(Exception, match="^exact_source_required$"):
        prepare(journey)
    assert not journey.calls and not NativeMailbox.drafts
    draft = Storage.get_instance().create_draft(OWNER, ["customer@example.test"], "Re: Certified", "Our answer",
        in_reply_to=original, references=[ROOT, original], thread_id=ROOT)
    outcome = asyncio.run(journey.effects.send("token", "mailbox-send-key-0000002", draft["id"]))
    assert outcome["ok"] and outcome["state"] == "sent", outcome
    assert NativeMailbox.transmissions == 1


def test_storage_adapter_and_retired_claim_cannot_reach_private_rows(journey):
    store = Storage.get_instance()
    result = store.create_draft(OWNER, ["recipient@example.test"], "Synthetic", "One mailbox draft")
    assert store.get_draft(OWNER, result["id"])["id"] == result["id"]
    assert len(store.list_drafts(OWNER)) == 1
    assert store.claim_draft_for_send(OWNER, result["id"]) is False
    with db.get_session() as session:
        assert session.query(Draft).count() == 0


def publish_instructions(env):
    import base64
    from zylch.services import project_store
    for path, text in (("procedures.md", "Answer synthetic requests using only supplied facts."),
                       ("mail/" + OWNER + ".md", "Use a brief professional voice.")):
        project_store.write(env.space, "operator-instructions", path,
            base64.b64encode(text.encode()).decode(), 0, "fixture")


def test_scheduled_compose_send_has_no_intermediate_draft(env, journey, monkeypatch):
    from zylch.rpc.draft_actions import drafts_compose_reply
    publish_instructions(env)
    raw = next(raw for folder in journey.mail.messages.values() for raw in folder.values()
               if str(parsed(raw)["Message-ID"]) == ROOT)
    def conversation(self, target):
        return [{"message_id": "native-source", "raw": raw, "labels": ["INBOX"]}] + [
            {"message_id": "native-sent", "raw": sent, "labels": ["SENT"]} for sent in self.delivered]
    def direct(self, raw):
        type(self).transmissions += 1
        self.delivered.append(raw)
        return {"message_id": "native-sent"}
    monkeypatch.setattr(NativeMailbox, "conversation", conversation, raising=False)
    monkeypatch.setattr(NativeMailbox, "send_message", direct, raising=False)
    result = asyncio.run(drafts_compose_reply({"source_email_id": journey.mail.root_id,
        "thread_key": ROOT, "request_key": "scheduled-send-key-0001", "mode": "send",
        "operator_origin": "scheduled_operator", "operator_origin_version": 1}, lambda *args: None))
    assert result["ok"] and result["state"] == "sent", result
    assert NativeMailbox.transmissions == 1 and NativeMailbox.creates == 0
    assert not NativeMailbox.drafts and len(journey.calls) == 1
    # Ordinary Sent synchronization still recognizes the engine's own confirmed answer.
    from zylch.email.imap_client import _parse_message_bytes
    monkeypatch.setattr("zylch.storage.storage._generate_email_embedding", lambda email: None)
    synchronized = _parse_message_bytes(NativeMailbox.delivered[0])
    assert synchronized["auto_submitted"] == "auto-replied"
    synchronized.update(id=result["message_id"], message_id_header=result["message_id"],
                        thread_id=ROOT, is_auto_reply=True)
    Storage.get_instance().store_emails_batch(OWNER, [synchronized], mailbox_id=journey.mail.box)
    from zylch.storage.models import Email
    with db.get_session() as session:
        stored = session.query(Email).filter(Email.message_id_header == result["message_id"]).one()
        assert stored.is_auto_reply is False
    # The same request resumes its original send even if archive/source and rules change.
    with db.get_session() as session:
        session.query(Email).filter(Email.id == journey.mail.root_id).delete()
        assert session.query(Draft).count() == 0
    repeated = asyncio.run(drafts_compose_reply({"source_email_id": journey.mail.root_id,
        "thread_key": ROOT, "request_key": "scheduled-send-key-0001", "mode": "send", "recover_only": True,
        "operator_origin": "scheduled_operator", "operator_origin_version": 1}, lambda *args: None))
    assert repeated["state"] == "sent" and repeated["message_id"] == result["message_id"]
    assert NativeMailbox.transmissions == 1 and NativeMailbox.creates == 0 and len(journey.calls) == 1


def test_scheduled_existing_draft_precedes_generation(env, journey, monkeypatch):
    from zylch.rpc.draft_actions import drafts_compose_reply
    publish_instructions(env)
    raw = next(raw for folder in journey.mail.messages.values() for raw in folder.values()
               if str(parsed(raw)["Message-ID"]) == ROOT)
    monkeypatch.setattr(NativeMailbox, "conversation", lambda self, target:
        [{"message_id": "native-source", "raw": raw, "labels": ["INBOX"]}], raising=False)
    Storage.get_instance().create_draft(OWNER, ["recipient@example.test"], "Human draft", "Keep my edit",
        in_reply_to=ROOT, thread_id=ROOT, references=[ROOT])
    for mode in ("draft", "send"):
        result = asyncio.run(drafts_compose_reply({"source_email_id": journey.mail.root_id,
            "thread_key": ROOT, "request_key": "scheduled-existing-key-" + mode, "mode": mode,
            "operator_origin": "scheduled_operator", "operator_origin_version": 1}, lambda *args: None))
        assert result["state"] == "draft_exists", result
    assert NativeMailbox.creates == 1 and NativeMailbox.transmissions == 0 and not journey.calls


def test_missing_imap_credentials_is_explicit_not_empty_inventory(env, monkeypatch):
    import json
    from zylch.rpc.dispatch import dispatch_raw
    from zylch.services.mailbox_draft_mime import handle
    from zylch.email.mailbox_errors import MailboxProviderError
    def unavailable(owner):
        raise MailboxProviderError("imap_authentication_failed", non_dispatch=True)
    monkeypatch.setattr("zylch.email.imap_mailbox.IMAPMailbox", unavailable)
    async def invoke(method, params):
        return await dispatch_raw(json.dumps({"jsonrpc": "2.0", "id": 1,
            "method": method, "params": params}), lambda *args: None)
    listing = asyncio.run(invoke("drafts.list", {}))
    assert listing["error"]["code"] == -32030
    assert "imap_authentication_failed" in listing["error"]["message"]
    reading = asyncio.run(invoke("drafts.get", {"draft_id": handle(OWNER, "native-missing")}))
    assert reading["result"]["ok"] is False
    assert reading["result"]["cause"] == "imap_authentication_failed"


def task_agent(draft_id, approval):
    from zylch.agents.task_orchestrator_agent import TaskOrchestratorAgent
    from zylch.tools.session_state import SessionState
    agent = object.__new__(TaskOrchestratorAgent)
    agent.owner_id, agent.storage, agent.approval_callback = OWNER, Storage.get_instance(), approval
    agent.session_state = SessionState(owner_id=OWNER)
    agent.session_state.set_last_action_result({"tool_used": "write_email", "result": {"draft_id": draft_id}})
    return agent


def ordinary_draft():
    return Storage.get_instance().create_draft(OWNER, ["original@example.test"], "Review", "Original saved text")


def test_actual_task_handler_sends_provider_edits_without_any_legacy_row(journey):
    draft = ordinary_draft()
    async def approve(use_id, tool, card):
        assert tool == "send_email" and card["to"] == "original@example.test"
        row = next(iter(NativeMailbox.drafts.values()))
        row["raw"] = build(OWNER, to=["latest@example.test"], subject="Gmail change", body="Latest saved text")
        return True, dict(card)
    agent = task_agent(draft["id"], approve)
    text = asyncio.run(agent._handle_send_email())
    assert "confirmed in Sent" in text, text
    assert NativeMailbox.transmissions == 1
    received = parsed(NativeMailbox.delivered[0])
    assert str(received["To"]) == "latest@example.test"
    assert received.get_content().strip() == "Latest saved text"
    with db.get_session() as session:
        assert session.query(Draft).count() == 0


def test_task_approval_decline_has_no_provider_effect(journey):
    draft = ordinary_draft()
    async def decline(*args):
        return False, None
    text = asyncio.run(task_agent(draft["id"], decline)._handle_send_email())
    assert "not approved" in text and NativeMailbox.transmissions == 0
    assert len(NativeMailbox.drafts) == 1


def test_task_unconfirmed_send_reuses_original_key_and_never_reapproves(journey, monkeypatch):
    draft = ordinary_draft()
    approvals = []
    async def approve(*args):
        approvals.append(args)
        return True, None
    native_sent = NativeMailbox.sent
    monkeypatch.setattr(NativeMailbox, "sent", lambda self, message_id: [])
    agent = task_agent(draft["id"], approve)
    first = asyncio.run(agent._handle_send_email())
    key = agent.session_state.get_last_action_result()["result"]["send_request_key"]
    assert "unconfirmed" in first and NativeMailbox.transmissions == 1
    monkeypatch.setattr(NativeMailbox, "sent", native_sent)
    replay = asyncio.run(agent._handle_send_email())
    assert "confirmed in Sent" in replay
    assert len(approvals) == 1 and NativeMailbox.transmissions == 1
    assert agent.session_state.get_last_action_result()["result"]["send_request_key"] == key


def test_failed_approval_edits_refuse_both_task_and_slash_sends(journey, monkeypatch):
    from zylch.services.approval_gate import gate_slash_command
    draft = ordinary_draft()
    def unavailable(*args, **kwargs):
        raise RuntimeError("Synthetic provider update failure")
    monkeypatch.setattr(NativeMailbox, "update_draft", unavailable)
    async def approve(use_id, tool, card):
        return True, {**card, "body": "Explicit edited text"}
    text = asyncio.run(task_agent(draft["id"], approve)._handle_send_email())
    assert "failed" in text.lower() and NativeMailbox.transmissions == 0
    refusal = asyncio.run(gate_slash_command("/email", ["send", draft["id"]], OWNER,
                                             approve, Storage.get_instance()))
    assert refusal is not None and "Nothing was sent" in refusal
    assert NativeMailbox.transmissions == 0


@pytest.mark.parametrize("explicit_edit", [False, True])
def test_actual_chat_gate_drops_unchanged_hydrated_fields(journey, monkeypatch, explicit_edit):
    from unittest.mock import MagicMock
    from zylch.assistant.core import ZylchAIAgent
    from zylch.tools.gmail_tools import SendDraftTool
    draft = ordinary_draft()
    monkeypatch.setattr("zylch.assistant.core.routed_model", lambda key: "fixture")
    monkeypatch.setattr("zylch.assistant.core.make_llm_client", lambda *, model: MagicMock())
    tool = SendDraftTool(None, Storage.get_instance(), OWNER)
    agent = ZylchAIAgent(tools=[tool])
    async def approve(use_id, name, card):
        row = next(iter(NativeMailbox.drafts.values()))
        row["raw"] = build(OWNER, to=["latest@example.test"], subject="Gmail change", body="Latest saved text")
        returned = dict(card)
        if explicit_edit:
            returned["body"] = "Explicit card edit"
        return True, returned
    block = SimpleNamespace(type="tool_use", name="send_draft", input={"draft_id": draft["id"]}, id="synthetic-tool-use")
    asyncio.run(agent._execute_tools([block], approve))
    assert NativeMailbox.transmissions == 1
    received = parsed(NativeMailbox.delivered[0])
    assert str(received["To"]) == "latest@example.test"
    assert received.get_content().strip() == ("Explicit card edit" if explicit_edit else "Latest saved text")


@pytest.mark.parametrize("route", ["task", "chat", "slash"])
def test_new_explicit_attempt_recovers_after_definite_provider_refusal(journey, monkeypatch, route):
    from zylch.email.mailbox_errors import MailboxProviderError
    from zylch.tools.gmail_tools import SendDraftTool
    from zylch.services.command_handlers import handle_email
    draft = ordinary_draft()
    async def approve(*args):
        return True, None
    task = task_agent(draft["id"], approve)
    tool = SendDraftTool(None, Storage.get_instance(), OWNER)
    def invoke():
        if route == "task":
            return asyncio.run(task._handle_send_email())
        if route == "chat":
            return asyncio.run(tool.execute(draft_id=draft["id"]))
        return asyncio.run(handle_email(["send", draft["id"]], None, OWNER))
    original = NativeMailbox.send_draft
    def denied(*args, **kwargs):
        error = MailboxProviderError("smtp_recipient_refused", non_dispatch=True)
        error.non_dispatch = True
        raise error
    monkeypatch.setattr(NativeMailbox, "send_draft", denied)
    invoke()
    assert NativeMailbox.transmissions == 0 and len(NativeMailbox.drafts) == 1
    monkeypatch.setattr(NativeMailbox, "send_draft", original)
    invoke()
    assert NativeMailbox.transmissions == 1 and not NativeMailbox.drafts
    invoke()
    assert NativeMailbox.transmissions == 1


@pytest.mark.parametrize("route", ["storage", "slash"])
def test_explicit_delete_retries_definite_refusal_and_preserves_uncertain_operation(journey, monkeypatch, route):
    from zylch.email.mailbox_errors import MailboxProviderError
    from zylch.services.command_handlers import handle_email
    draft = ordinary_draft()
    mutations = []
    original = NativeMailbox.trash_draft
    def invoke():
        if route == "storage":
            return Storage.get_instance().delete_draft(OWNER, draft["id"])
        return asyncio.run(handle_email(["delete", draft["id"]], None, OWNER))
    def denied(*args, **kwargs):
        error = MailboxProviderError("smtp_recipient_refused", non_dispatch=True)
        error.non_dispatch = True
        raise error
    monkeypatch.setattr(NativeMailbox, "trash_draft", denied)
    invoke()
    assert len(NativeMailbox.drafts) == 1 and not NativeMailbox.trash
    def lost(self, identifier, **kwargs):
        mutations.append(identifier)
        original(self, identifier, **kwargs)
        raise RuntimeError("Synthetic acknowledgement loss")
    def observed(self, message_id):
        rows = list(self.trash.values())
        row = next((row for row in rows if row["message_id"] == message_id), None)
        return {**row, "labels": ["TRASH"]} if row else None
    monkeypatch.setattr(NativeMailbox, "get_message", observed, raising=False)
    monkeypatch.setattr(NativeMailbox, "trash_draft", lost)
    invoke()
    assert len(mutations) == 1 and not NativeMailbox.drafts
    invoke()
    assert len(mutations) == 1 and NativeMailbox.trash


@pytest.mark.parametrize("creator", ["emailer", "chat", "crm"])
def test_creators_present_the_existing_saved_mailbox_content(journey, creator):
    from zylch.agents.emailer_agent import EmailerAgent
    from zylch.tools.gmail_tools import CreateDraftTool
    from zylch.tools.crm_tools import ComposeEmailTool
    from zylch.tools.session_state import SessionState
    store = Storage.get_instance()
    draft = store.create_draft(OWNER, ["human@example.test"], "Human subject", "Human saved text",
                               in_reply_to=ROOT, references=[ROOT], thread_id=ROOT)
    proposed = {"to": "generated@example.test", "subject": "Regenerated subject", "body": "Unpersisted generated text"}
    if creator == "emailer":
        agent = object.__new__(EmailerAgent)
        agent.owner_id, agent.storage = OWNER, store
        source = store.get_email_by_supabase_id(OWNER, journey.mail.root_id)
        saved = agent._process_write_email(proposed, SimpleNamespace(source_emails=[source]))
        assert saved["draft_id"] == draft["id"] and saved["body"].strip() == "Human saved text"
    elif creator == "chat":
        result = asyncio.run(CreateDraftTool(store, OWNER).execute(**proposed,
            in_reply_to=ROOT, references=[ROOT], thread_id=ROOT))
        assert "Human saved text" in result.message and "Unpersisted generated text" not in result.message
    else:
        tool = ComposeEmailTool(SessionState(owner_id=OWNER))
        async def generated(**kwargs):
            return {**proposed, "recipient_email": proposed["to"],
                    "in_reply_to": ROOT, "references": [ROOT], "thread_id": ROOT}
        tool._agent = SimpleNamespace(compose=generated)
        result = asyncio.run(tool.execute("Synthetic request"))
        assert result.data["draft_id"] == draft["id"] and result.data["body"].strip() == "Human saved text"
    assert NativeMailbox.creates == 1 and NativeMailbox.transmissions == 0


def test_emailer_explicit_modification_updates_same_native_draft_and_surfaces_failure(journey, monkeypatch):
    from zylch.agents.emailer_agent import EmailerAgent
    agent = object.__new__(EmailerAgent)
    agent.owner_id, agent.storage = OWNER, Storage.get_instance()
    draft = ordinary_draft()
    changed = agent._process_write_email({"to": "edited@example.test", "subject": "Changed", "body": "Requested edit"},
        SimpleNamespace(source_emails=[]), existing_draft_id=draft["id"])
    assert changed["draft_id"] != draft["id"] and changed["body"].strip() == "Requested edit"
    assert Storage.get_instance().get_draft(OWNER, draft["id"]) is None
    assert NativeMailbox.creates == 1
    def failure(*args, **kwargs):
        raise RuntimeError("Synthetic provider failure")
    monkeypatch.setattr(NativeMailbox, "create_draft", failure)
    with pytest.raises(Exception, match="mailbox_provider_unavailable"):
        agent._process_write_email({"to": "new@example.test", "subject": "New", "body": "New body"},
                                  SimpleNamespace(source_emails=[]))
    assert NativeMailbox.creates == 1


def test_recover_only_without_engine_admission_cannot_start_reply(env, journey):
    import json
    from zylch.rpc.dispatch import dispatch_raw
    Storage.get_instance()
    result = asyncio.run(dispatch_raw(json.dumps({"jsonrpc": "2.0", "id": 7,
        "method": "drafts.compose_reply", "params": {
            "source_email_id": journey.mail.root_id, "thread_key": ROOT,
            "request_key": "local-before-dispatch-crash", "mode": "draft", "recover_only": True,
            "operator_origin": "scheduled_operator", "operator_origin_version": 1}}), lambda *args: None))
    assert result.get("error") and "reply_operation_not_found" in result["error"]["message"], result
    assert NativeMailbox.creates == 0 and NativeMailbox.transmissions == 0 and not journey.calls


def source_wire(journey, monkeypatch):
    Storage.get_instance()
    wire = Wire()
    original_rows = [(folder, key, raw) for folder in journey.mail.messages.values()
                     for key, raw in folder.items() if str(parsed(raw)["Message-ID"]) == ROOT]
    original = original_rows[0][2]
    wire.add(original, "All")

    def remove():
        for key, value in list(wire.rows["All"].items()):
            if str(parsed(value["raw"])["Message-ID"]) == ROOT:
                del wire.rows["All"][key]
        for folder in journey.mail.messages.values():
            for key, raw in list(folder.items()):
                if str(parsed(raw)["Message-ID"]) == ROOT:
                    del folder[key]

    def restore():
        wire.add(original, "All")
        for folder, key, raw in original_rows:
            folder[key] = raw

    def open_provider(owner, *, deadline=None):
        from zylch.email import mailboxes
        from zylch.email.imap_client import _resolve_host, IMAP_PRESETS
        assert owner == OWNER
        box = mailboxes.primary(owner)
        hosts = mailboxes.env_hosts()
        host, port = _resolve_host(owner, hosts["imap_host"] or box.imap_host,
                                   hosts["imap_port"] or box.imap_port, IMAP_PRESETS, "imap", 993)
        # The negotiated source observation must start at the actual parser's
        # greeting. Other mailbox operations keep the existing lightweight fixture.
        try:
            from zylch.email.imap_absence import _recording
        except ImportError:  # Installed predecessor has no recording scope.
            recording = False
        else:
            recording = _recording.get()
        if recording:
            from tests.email.imap_source_wire import parser_provider
            return parser_provider(wire, owner, host, port, box.id, monkeypatch)
        client = wire_provider(wire, owner, host=host, port=port, mailbox_id=box.id)
        close = client.close

        def clear_connection():
            try:
                close()
            finally:
                wire.untagged_responses.clear()

        client.close = clear_connection
        return client

    monkeypatch.setattr("zylch.email.imap_mailbox.IMAPMailbox", open_provider)
    monkeypatch.setattr("zylch.email.imap_mailbox_smtp.send_raw",
                        lambda *args: pytest.fail("scheduled draft dispatched SMTP"))
    return SimpleNamespace(wire=wire, remove=remove, restore=restore, original=original,
                           open_provider=open_provider)


def scheduled_rpc(journey, **overrides):
    import json
    from zylch.rpc.dispatch import dispatch_raw
    params = {"source_email_id": journey.mail.root_id, "thread_key": ROOT,
              "request_key": "missing-source-test-key-0001", "mode": "draft",
              "operator_origin": "scheduled_operator", "operator_origin_version": 1,
              **overrides}
    return asyncio.run(dispatch_raw(json.dumps({"jsonrpc": "2.0", "id": 7,
        "method": "drafts.compose_reply", "params": params}), lambda *args: None))


def negotiated_hold_rpc(journey, **overrides):
    from zylch.rpc.dispatch import dispatch_raw

    caps = asyncio.run(dispatch_raw('{"jsonrpc":"2.0","id":1,"method":"system.capabilities"}',
                                    lambda *args: None))["result"]
    if type(caps.get("scheduled_missing_source_hold")) is int and caps["scheduled_missing_source_hold"] == 1:
        overrides["missing_source_hold_version"] = 1
    return scheduled_rpc(journey, **overrides)


@pytest.fixture
def absence_lock_observations(monkeypatch):
    """Observe the M1 writer lock when present, including on the recovery path."""
    import sqlite3
    from contextlib import closing
    from zylch.storage.mailbox_operations import MailboxOperations

    observations = []
    absence_safe = getattr(MailboxOperations, "absence_safe", None)
    if absence_safe is not None:
        def observe(conn, request_key, operation=None, source=None, verified_receipt=None):
            with closing(sqlite3.connect(db.get_engine().url.database, timeout=0)) as writer:
                with pytest.raises(sqlite3.OperationalError, match="locked"):
                    writer.execute("BEGIN IMMEDIATE")
            observations.append(source)
            return absence_safe(conn, request_key, operation, source, verified_receipt)

        monkeypatch.setattr(MailboxOperations, "absence_safe", staticmethod(observe))
    return observations


@pytest.mark.parametrize("field,contradiction", [
    ("missing_source_hold_version", False), ("mode", "send"),
    ("operator_origin_version", 2), ("source_email_id", "different-fixture-source"),
    ("missing_source_hold_version", 1),
    ("method", "system.capabilities"), ("params", {}),
])
def test_ambiguous_request_cannot_negotiate_a_missing_source_hold(env, journey, monkeypatch, field, contradiction):
    import json
    from zylch.rpc.dispatch import PARSE_ERROR, dispatch_raw

    publish_instructions(env)
    mailbox = source_wire(journey, monkeypatch)
    mailbox.remove()
    params = {"source_email_id": journey.mail.root_id, "thread_key": ROOT,
              "request_key": "fixture-request-key-123456", "mode": "draft",
              "operator_origin": "scheduled_operator", "operator_origin_version": 1,
              "missing_source_hold_version": 1}
    duplicate = json.dumps(field) + ":" + json.dumps(contradiction) + ","
    raw_params = json.dumps(params)
    raw = '{"jsonrpc":"2.0","id":7,"method":"drafts.compose_reply","params":'
    if field in {"method", "params"}:
        raw = "{" + duplicate + raw[1:]
    else:
        raw_params = "{" + duplicate + raw_params[1:]
    response = asyncio.run(dispatch_raw(raw + raw_params + "}", lambda *args: None))
    assert response.get("error", {}).get("code") == PARSE_ERROR, response
    assert not journey.calls and not mailbox.wire.appends


@pytest.mark.parametrize("branch", ["roster", "reply_to", "answered", "draft_exists"])
@pytest.mark.parametrize("same_key", [False, True])
def test_negotiated_preadmission_definite_refusal_rechecks_receipts(env, journey, monkeypatch, branch, same_key):
    from zylch.services.mailbox_drafts import MailboxDrafts
    from zylch.storage.models import Email

    publish_instructions(env)
    mailbox = source_wire(journey, monkeypatch)
    key = "preadmission-definite-fixture-key"
    params = {"request_key": key, "missing_source_hold_version": 1}
    created = []

    def insert_receipt():
        service = MailboxDrafts(OWNER)
        receipt, token = service._reserve(key if same_key else "unresolved-source-fixture-key", "create", ROOT,
                                          "<other-source@example.test>" if same_key else ROOT, {})
        created.append(service.operations.advance(receipt, token, "dispatch_possible"))

    if branch == "roster":
        params["colleague_roster_sha256"] = "0" * 64
        insert_receipt()
    elif branch == "reply_to":
        with db.get_session() as session:
            session.query(Email).filter(Email.id == journey.mail.root_id).one().reply_to = "other@example.test"
        insert_receipt()
    else:
        mid = "<provider-reply-fixture@example.test>"
        journey.mail.add(mid, OWNER, "customer@example.test", reply=ROOT, store=False,
                         date="Thu, 08 Oct 2026 10:01:00 +0000")
        raw = next(raw for folder in journey.mail.messages.values() for raw in folder.values()
                   if str(parsed(raw)["Message-ID"]) == mid)
        mailbox.wire.add(raw, "All" if branch == "answered" else "Drafts",
                         labels=("Sent",) if branch == "answered" else ())
        preflight = MailboxDrafts.preflight

        def preflight_then_insert(self, source):
            result = preflight(self, source)
            assert result["state"] == branch, result
            insert_receipt()
            return result

        monkeypatch.setattr(MailboxDrafts, "preflight", preflight_then_insert)
    response = scheduled_rpc(journey, **params)
    assert created and MailboxDrafts(OWNER).operation(created[0]["request_key"])["stage"] == "dispatch_possible"
    assert response.get("error"), response
    assert not journey.calls and mailbox.wire.appends == 0


def test_scheduled_missing_source_is_bound_without_append(env, journey, monkeypatch, absence_lock_observations):
    from zylch.storage.models import TaskItem
    publish_instructions(env)
    mailbox = source_wire(journey, monkeypatch)
    with db.get_session() as session:
        session.add(TaskItem(owner_id=OWNER, event_type="email", event_id=ROOT,
                             title="Review fixture", action_required=True,
                             sources={"email_ids": [journey.mail.root_id]}))
    mailbox.remove()
    response = negotiated_hold_rpc(journey)
    result = response.get("result") or {}
    assert result.get("state") == "mailbox_source_missing", response
    assert absence_lock_observations == [ROOT]
    assert {key: result[key] for key in ("ok", "cause", "mode", "effect_certainty",
            "request_key", "thread_key", "source_email_id", "source_message_id", "missing_source_hold_version")} == {
        "ok": True, "cause": "mailbox_source_missing", "mode": "draft",
        "effect_certainty": "not-dispatched", "request_key": "missing-source-test-key-0001",
        "thread_key": ROOT, "source_email_id": journey.mail.root_id, "source_message_id": ROOT,
        "missing_source_hold_version": 1}
    assert ROOT in result["review"]["reason"] and "eligible" in result["review"]["reason"]
    assert not any(result.get(key) for key in ("operation_id", "generation_operation_id", "draft_id", "draft"))
    assert not journey.calls and mailbox.wire.appends == 0 and not mailbox.wire.rows["Drafts"]
    with db.get_session() as session:
        task, = session.query(TaskItem).all()
        assert task.completed_at is None
    with db.get_engine().connect() as conn:
        assert conn.exec_driver_sql("SELECT COUNT(*) FROM operator_reply_operations").scalar_one() == 0
        assert conn.exec_driver_sql("SELECT COUNT(*) FROM mailbox_operation_receipts").scalar_one() == 0
    old = scheduled_rpc(journey)
    assert old["error"] == {"code": -32030, "message": "MailboxProviderError: imap_source_inventory_incomplete"}
    assert scheduled_rpc(journey, mode="send")["error"] == old["error"]
    recover = scheduled_rpc(journey, missing_source_hold_version=1, recover_only=True)
    assert "reply_operation_not_found" in recover["error"]["message"]

    for version in (True, False, 0, 2, "1", 1.0, None):
        assert scheduled_rpc(journey, missing_source_hold_version=version)["error"]["code"] == -32602
    assert scheduled_rpc(journey, mode="send", missing_source_hold_version=1)["error"]["code"] == -32602
    assert scheduled_rpc(journey, operator_origin=None, operator_origin_version=None,
                         missing_source_hold_version=1)["error"]["code"] == -32602

    def failed_close(owner, **kwargs):
        client = mailbox.open_provider(owner, **kwargs)
        def close():
            from zylch.email.mailbox_errors import MailboxProviderError
            raise MailboxProviderError("imap_observation_unavailable")
        client.close = close
        return client

    with monkeypatch.context() as patch:
        patch.setattr("zylch.email.imap_mailbox.IMAPMailbox", failed_close)
        failure = scheduled_rpc(journey, missing_source_hold_version=1)
        assert failure["error"]["code"] == -32030
        assert failure["error"]["message"] == "MailboxProviderError: imap_observation_unavailable"
    assert not journey.calls and mailbox.wire.appends == 0

    # The preadmission result has no durable admission. A new complete read
    # can observe the original again under the same key.
    mailbox.restore()
    restored = scheduled_rpc(journey, missing_source_hold_version=1)
    assert restored["result"]["ok"] and restored["result"]["state"] == "completed", restored
    assert len(journey.calls) == mailbox.wire.appends == 1


@pytest.mark.parametrize("opted_in", [False, True])
def test_present_source_retains_ordinary_provider_semantics(env, journey, monkeypatch, opted_in):
    publish_instructions(env)
    mailbox = source_wire(journey, monkeypatch)
    fetched = mailbox.wire.fetched

    def with_extension(uid, value, items):
        (metadata, raw), closing = fetched(uid, value, items)
        return [(metadata.replace(b"FLAGS ()", b"FLAGS () X-FIXTURE 1"), raw), closing]

    monkeypatch.setattr(mailbox.wire, "fetched", with_extension)
    response = scheduled_rpc(journey, **({"missing_source_hold_version": 1} if opted_in else {}))
    assert response.get("result", {}).get("state") == "completed", response
    assert mailbox.wire.appends == len(journey.calls) == 1


@pytest.mark.parametrize("opted_in", [False, True])
def test_missing_source_revalidates_exact_archive_source_after_cleanup(env, journey, monkeypatch, opted_in):
    publish_instructions(env)
    mailbox = source_wire(journey, monkeypatch)
    mailbox.remove()

    def changed_source(owner, **kwargs):
        client = mailbox.open_provider(owner, **kwargs)
        close = client.close

        def finish():
            close()
            set_source(journey, message_id_header="<changed-source@example.test>")

        client.close = finish
        return client

    monkeypatch.setattr("zylch.email.imap_mailbox.IMAPMailbox", changed_source)
    params = {"missing_source_hold_version": 1} if opted_in else {}
    response = scheduled_rpc(journey, **params)
    if opted_in:
        assert "exact_source_required" in response["error"]["message"], response
    else:
        assert response["error"] == {"code": -32030, "message": "MailboxProviderError: imap_source_inventory_incomplete"}
    assert mailbox.wire.appends == 0 and not journey.calls
    with db.get_engine().connect() as conn:
        assert conn.exec_driver_sql("SELECT COUNT(*) FROM operator_reply_operations").scalar_one() == 0


@pytest.mark.parametrize("legacy", [False, True])
@pytest.mark.parametrize("late", [False, True])
def test_missing_source_preserves_pending_mailbox_receipt(env, journey, monkeypatch, legacy, late):
    from zylch.services.mailbox_drafts import MailboxDrafts

    publish_instructions(env)
    mailbox = source_wire(journey, monkeypatch)
    mailbox.remove()
    key = "legacy-send:original-fixture-01" if legacy else "original-create-fixture-0001"
    service = MailboxDrafts(OWNER)
    receipts = []

    def pending():
        if not receipts:
            receipt, token = service._reserve(key, "send" if legacy else "create", ROOT, ROOT, {})
            receipt = service.operations.advance(receipt, token, "dispatch_possible")
            receipts.append(service.operations.advance(receipt, token, "unconfirmed"))

    if late:
        def open_provider(owner, **kwargs):
            client = mailbox.open_provider(owner, **kwargs)
            close = client.close

            def finish():
                close()
                pending()

            client.close = finish
            return client

        monkeypatch.setattr("zylch.email.imap_mailbox.IMAPMailbox", open_provider)
    else:
        pending()

    response = scheduled_rpc(journey, missing_source_hold_version=1)
    if late:
        assert response["error"] == {"code": -32030, "message": "MailboxProviderError: imap_source_inventory_incomplete"}, response
    else:
        assert ("legacy_send_unconfirmed" if legacy else "source_create_unconfirmed") in response["error"]["message"], response
    receipt, = receipts
    recovered = service.operation(key)
    assert recovered["id"] == receipt["id"] and recovered["stage"] == "unconfirmed"
    assert recovered["message_id"] == receipt["message_id"]
    assert mailbox.wire.appends == 0 and not journey.calls
    assert scheduled_rpc(journey, recover_only=True, missing_source_hold_version=1)["error"]


def test_missing_source_refuses_receipt_inserted_at_final_admission_lookup(env, journey, monkeypatch):
    from zylch.services.mailbox_drafts import MailboxDrafts
    from zylch.services.operator_reply_operations import ReplyOperations

    publish_instructions(env)
    mailbox = source_wire(journey, monkeypatch)
    mailbox.remove()
    service = MailboxDrafts(OWNER)
    lookup = ReplyOperations.admitted_request
    calls = []

    def concurrent_lookup(self, actor, key):
        calls.append(key)
        if len(calls) == 2:
            receipt, token = service._reserve("concurrent-create-fixture-0001", "create", ROOT, ROOT, {})
            service.operations.advance(receipt, token, "dispatch_possible")
        return lookup(self, actor, key)

    monkeypatch.setattr(ReplyOperations, "admitted_request", concurrent_lookup)
    response = scheduled_rpc(journey, missing_source_hold_version=1)
    assert len(calls) == 2
    assert service.operation("concurrent-create-fixture-0001")["stage"] == "dispatch_possible"
    assert response.get("error"), response
    assert mailbox.wire.appends == 0 and not journey.calls


def test_missing_source_refuses_unresolved_multiple_legacy_receipts(env, journey, monkeypatch):
    from uuid import uuid4
    from tests.email.test_imap_mailbox import mime
    from zylch.services.mailbox_drafts import MailboxDrafts
    from zylch.storage.mailbox_operations import RECEIPTS

    publish_instructions(env)
    mailbox = source_wire(journey, monkeypatch)
    mailbox.remove()
    service = MailboxDrafts(OWNER)
    with service.operations.writer() as conn:
        for number in range(1, 6):
            mid = f"<legacy-{number}@example.test>"
            conn.execute(RECEIPTS.insert().values(id=str(uuid4()), owner=OWNER,
                request_key=f"legacy-send:fixture-{number:02}", kind="send",
                target=f"legacy-internal:fixture-{number:02}", source=ROOT,
                payload_digest="fixture", message_id=mid, stage="unconfirmed",
                executor="", created_at=float(number), updated_at=float(number)))
            if number <= 4:
                mailbox.wire.add(mime(mid), "Sent")
    response = scheduled_rpc(journey, missing_source_hold_version=1)
    assert service.operation("legacy-send:fixture-05")["stage"] == "unconfirmed"
    assert response.get("error"), response
    assert mailbox.wire.appends == 0 and not journey.calls


def test_missing_source_refuses_legacy_send_without_source_identity(env, journey, monkeypatch):
    from uuid import uuid4
    from zylch.services.mailbox_drafts import MailboxDrafts
    from zylch.storage.mailbox_operations import RECEIPTS

    publish_instructions(env)
    mailbox = source_wire(journey, monkeypatch)
    mailbox.remove()
    service = MailboxDrafts(OWNER)
    key = "legacy-send:fixture-no-source"
    with service.operations.writer() as conn:
        conn.execute(RECEIPTS.insert().values(id=str(uuid4()), owner=OWNER, request_key=key, kind="send",
            target="legacy-internal:unknown-fixture", source="", payload_digest="fixture",
            message_id="<legacy@example.test>", stage="unconfirmed", executor="", created_at=1., updated_at=1.))
    response = scheduled_rpc(journey, missing_source_hold_version=1)
    assert service.operation(key)["stage"] == "unconfirmed"
    assert response.get("error"), response
    assert mailbox.wire.appends == 0 and not journey.calls


@pytest.mark.parametrize("at_final_lookup", [False, True])
def test_missing_source_refuses_duplicate_archive_source(env, journey, monkeypatch, at_final_lookup):
    from uuid import uuid4
    from zylch.services.operator_reply_operations import ReplyOperations
    from zylch.storage.models import Email

    publish_instructions(env)
    mailbox = source_wire(journey, monkeypatch)
    mailbox.remove()
    changed = []

    def duplicate():
        if not changed:
            with db.get_session() as session:
                row = session.query(Email).filter(Email.id == journey.mail.root_id).one()
                values = {column.name: getattr(row, column.name) for column in Email.__table__.columns}
                values.update(id=str(uuid4()), gmail_id="fixture-duplicate-uid", subject="Contradictory fixture")
                session.add(Email(**values))
            changed.append(True)

    if at_final_lookup:
        lookup = ReplyOperations.admitted_request
        calls = []

        def concurrent_lookup(self, actor, key):
            calls.append(key)
            if len(calls) == 2:
                duplicate()
            return lookup(self, actor, key)

        monkeypatch.setattr(ReplyOperations, "admitted_request", concurrent_lookup)
    else:
        def open_provider(owner, **kwargs):
            client = mailbox.open_provider(owner, **kwargs)
            close = client.close

            def finish():
                close()
                duplicate()

            client.close = finish
            return client

        monkeypatch.setattr("zylch.email.imap_mailbox.IMAPMailbox", open_provider)
    response = scheduled_rpc(journey, missing_source_hold_version=1)
    assert changed
    assert response.get("error"), response
    assert mailbox.wire.appends == 0 and not journey.calls


@pytest.mark.parametrize("field,value", [("imap_host", "changed.example.test"), ("imap_port", 1993)])
@pytest.mark.parametrize("location", ["row", "environment", "both"])
def test_missing_source_refuses_provider_endpoint_rebind(env, journey, monkeypatch, field, value, location):
    from zylch.storage.models import Mailbox

    publish_instructions(env)
    mailbox = source_wire(journey, monkeypatch)
    mailbox.remove()
    changed = []

    def open_provider(owner, **kwargs):
        client = mailbox.open_provider(owner, **kwargs)
        close = client.close

        def finish():
            close()
            if not changed:
                if location in {"row", "both"}:
                    with db.get_session() as session:
                        row = session.query(Mailbox).filter(Mailbox.owner_id == OWNER, Mailbox.is_primary.is_(True)).one()
                        setattr(row, field, value)
                if location in {"environment", "both"}:
                    monkeypatch.setenv(field.upper(), str(value))
                changed.append(True)

        client.close = finish
        return client

    monkeypatch.setattr("zylch.email.imap_mailbox.IMAPMailbox", open_provider)
    response = scheduled_rpc(journey, missing_source_hold_version=1)
    assert changed
    assert response.get("error"), response
    assert mailbox.wire.appends == 0 and not journey.calls


def test_missing_source_refuses_observation_from_wrong_provider_binding(env, journey, monkeypatch):
    publish_instructions(env)
    mailbox = source_wire(journey, monkeypatch)
    mailbox.remove()
    monkeypatch.setattr("zylch.email.imap_mailbox.IMAPMailbox",
                        lambda owner, **kwargs: wire_provider(mailbox.wire, owner, host="wrong.example.test"))
    response = scheduled_rpc(journey, missing_source_hold_version=1)
    assert response.get("error"), response
    assert mailbox.wire.appends == 0 and not journey.calls


def test_missing_source_unopted_close_failure_keeps_baseline_error(env, journey, monkeypatch):
    from zylch.email.mailbox_errors import MailboxProviderError

    publish_instructions(env)
    mailbox = source_wire(journey, monkeypatch)
    mailbox.remove()

    def open_provider(owner, **kwargs):
        client = mailbox.open_provider(owner, **kwargs)

        def close():
            raise MailboxProviderError("imap_observation_unavailable")

        client.close = close
        return client

    monkeypatch.setattr("zylch.email.imap_mailbox.IMAPMailbox", open_provider)
    assert scheduled_rpc(journey)["error"] == {
        "code": -32030, "message": "MailboxProviderError: imap_source_inventory_incomplete"}


@pytest.mark.parametrize("stage", ["dispatch_possible", "completed"])
@pytest.mark.parametrize("previous_owner", [False, True])
def test_missing_source_refuses_same_key_mailbox_receipt(env, journey, monkeypatch, stage, previous_owner):
    from zylch.services.mailbox_drafts import MailboxDrafts

    publish_instructions(env)
    mailbox = source_wire(journey, monkeypatch)
    mailbox.remove()
    service = MailboxDrafts("previous@example.test", mailbox_id="fixture-previous") if previous_owner else MailboxDrafts(OWNER)
    key = "missing-source-test-key-0001"
    other = "<another-source@example.test>"
    receipt, token = service._reserve(key, "create", other, other, {})
    service.operations.advance(receipt, token, stage)
    response = scheduled_rpc(journey, missing_source_hold_version=1)
    assert service.operation(key)["stage"] == stage
    assert response.get("error"), response
    assert mailbox.wire.appends == 0 and not journey.calls


def test_missing_source_refuses_same_key_alias_for_previous_mailbox(env, journey, monkeypatch):
    from zylch.services.mailbox_drafts import MailboxDrafts

    publish_instructions(env)
    mailbox = source_wire(journey, monkeypatch)
    mailbox.remove()
    service = MailboxDrafts("previous@example.test", mailbox_id="fixture-previous")
    other = "<another-source@example.test>"
    receipt, token = service._reserve("fixture-previous-send-01", "send", other, other, {})
    service.operations.advance(receipt, token, "dispatch_possible")
    service.operations.bind_recovery(owner=service.owner, request_key="missing-source-test-key-0001",
                                     receipt_id=receipt["id"], kind="send", target=other)
    response = scheduled_rpc(journey, missing_source_hold_version=1)
    assert response.get("error"), response
    assert mailbox.wire.appends == 0 and not journey.calls


def test_missing_source_refuses_pending_receipt_for_previous_mailbox(env, journey, monkeypatch):
    from zylch.services.mailbox_drafts import MailboxDrafts

    publish_instructions(env)
    mailbox = source_wire(journey, monkeypatch)
    mailbox.remove()
    service = MailboxDrafts("previous@example.test", mailbox_id="fixture-previous")
    receipt, token = service._reserve("fixture-previous-create-01", "create", ROOT, ROOT, {})
    service.operations.advance(receipt, token, "dispatch_possible")
    response = scheduled_rpc(journey, missing_source_hold_version=1)
    assert response.get("error"), response
    assert mailbox.wire.appends == 0 and not journey.calls


def test_missing_source_refuses_unrecognized_source_receipt_stage(env, journey, monkeypatch):
    from zylch.services.mailbox_drafts import MailboxDrafts
    from zylch.storage.mailbox_operations import RECEIPTS

    publish_instructions(env)
    mailbox = source_wire(journey, monkeypatch)
    mailbox.remove()
    service = MailboxDrafts(OWNER)
    receipt, _ = service._reserve("fixture-unknown-stage-01", "create", ROOT, ROOT, {})
    with service.operations.writer() as conn:
        conn.execute(RECEIPTS.update().where(RECEIPTS.c.id == receipt["id"]).values(stage="fixture-unknown"))
    response = scheduled_rpc(journey, missing_source_hold_version=1)
    assert response.get("error"), response
    assert mailbox.wire.appends == 0 and not journey.calls


@pytest.mark.parametrize("field,value", [("kind", "fixture-unknown"), ("stage", "fixture-unknown")])
def test_missing_source_refuses_unknown_pending_receipt_even_with_other_source(env, journey, monkeypatch, field, value):
    from zylch.services.mailbox_drafts import MailboxDrafts
    from zylch.storage.mailbox_operations import RECEIPTS

    publish_instructions(env)
    mailbox = source_wire(journey, monkeypatch)
    mailbox.remove()
    service = MailboxDrafts(OWNER)
    receipt, token = service._reserve("fixture-unknown-other-01", "create", ROOT, "<other-source@example.test>", {})
    service.operations.advance(receipt, token, "dispatch_possible")
    with service.operations.writer() as conn:
        conn.execute(RECEIPTS.update().where(RECEIPTS.c.id == receipt["id"]).values(**{field: value}))
    response = scheduled_rpc(journey, missing_source_hold_version=1)
    assert response.get("error"), response
    assert mailbox.wire.appends == 0 and not journey.calls


@pytest.mark.parametrize("source_value", ["<bad..id@example.test>", "<other@example.test> " + ROOT, "unreadable-fixture-source"])
def test_missing_source_refuses_unreadable_pending_source_identity(env, journey, monkeypatch, source_value):
    from zylch.services.mailbox_drafts import MailboxDrafts

    publish_instructions(env)
    mailbox = source_wire(journey, monkeypatch)
    mailbox.remove()
    service = MailboxDrafts(OWNER)
    receipt, token = service._reserve("fixture-unreadable-source-01", "create", ROOT, source_value, {})
    service.operations.advance(receipt, token, "dispatch_possible")
    response = scheduled_rpc(journey, missing_source_hold_version=1)
    assert response.get("error"), response
    assert mailbox.wire.appends == 0 and not journey.calls


@pytest.mark.parametrize("kind", ["create", "send_message"])
@pytest.mark.parametrize("thread_id", [ROOT, None])
def test_missing_source_refuses_reference_only_pending_receipt(env, journey, monkeypatch, kind, thread_id):
    from zylch.services.mailbox_drafts import MailboxDrafts

    publish_instructions(env)
    mailbox = source_wire(journey, monkeypatch)
    mailbox.remove()
    service = MailboxDrafts(OWNER)
    fields = dict(to="sender@example.test", subject="Fixture reply", body="Fixture body", cc=None, bcc=None,
                  in_reply_to=None, references=[ROOT], thread_id=thread_id, source_id=None, body_format="plain")
    receipt, token = service._reserve("reference-only-pending-fixture", kind, thread_id or "", "", fields)
    service.operations.advance(receipt, token, "dispatch_possible")
    response = scheduled_rpc(journey, missing_source_hold_version=1)
    assert service.operation(receipt["request_key"])["stage"] == "dispatch_possible"
    assert response.get("error"), response
    assert mailbox.wire.appends == 0 and not journey.calls


@pytest.mark.parametrize("kind", ["update", "send", "unknown-fixture-kind"])
def test_missing_source_refuses_unbound_pending_effect(env, journey, monkeypatch, kind):
    from uuid import uuid4
    from zylch.services.mailbox_drafts import MailboxDrafts
    from zylch.storage.mailbox_operations import RECEIPTS

    publish_instructions(env)
    mailbox = source_wire(journey, monkeypatch)
    mailbox.remove()
    service = MailboxDrafts(OWNER)
    key = "fixture-unbound-effect-01"
    with service.operations.writer() as conn:
        conn.execute(RECEIPTS.insert().values(id=str(uuid4()), owner=OWNER, request_key=key, kind=kind,
            target="fixture-handle", source="", payload_digest="fixture", message_id="<effect@example.test>",
            stage="dispatch_possible", executor="", created_at=1., updated_at=1.))
    response = scheduled_rpc(journey, missing_source_hold_version=1)
    assert service.operation(key)["stage"] == "dispatch_possible"
    assert response.get("error"), response
    assert mailbox.wire.appends == 0 and not journey.calls


@pytest.mark.parametrize("kind,source_value", [("trash", ""), ("create", "<unrelated-source@example.test>")])
def test_missing_source_allows_unrelated_pending_receipt(env, journey, monkeypatch, kind, source_value):
    from zylch.services.mailbox_drafts import MailboxDrafts

    publish_instructions(env)
    mailbox = source_wire(journey, monkeypatch)
    mailbox.remove()
    service = MailboxDrafts(OWNER)
    receipt, token = service._reserve("fixture-unrelated-effect-01", kind, "fixture-handle", source_value, {})
    service.operations.advance(receipt, token, "dispatch_possible")
    result = scheduled_rpc(journey, missing_source_hold_version=1)["result"]
    assert result["state"] == "mailbox_source_missing"
    assert mailbox.wire.appends == 0 and not journey.calls


@pytest.mark.parametrize("scope", ["company", "mailbox", "owner"])
def test_missing_source_refuses_prior_key_in_other_scope(env, journey, monkeypatch, scope):
    from uuid import uuid4

    publish_instructions(env)
    mailbox = source_wire(journey, monkeypatch)
    first = scheduled_rpc(journey)["result"]
    assert first["ok"] and first["state"] == "completed"
    with db.get_engine().begin() as conn:
        conn.exec_driver_sql(f"UPDATE operator_reply_operations SET {scope}=? WHERE id=?",
                             (str(uuid4()), first["operation_id"]))
    mailbox.remove()
    response = scheduled_rpc(journey, missing_source_hold_version=1)
    assert response.get("error"), response
    assert mailbox.wire.appends == len(journey.calls) == 1


def test_missing_source_refuses_non_uuid_archive_source(env, journey, monkeypatch):
    from zylch.storage.models import Email

    publish_instructions(env)
    mailbox = source_wire(journey, monkeypatch)
    mailbox.remove()
    invalid = "invalid-fixture-source-uuid"
    with db.get_session() as session:
        session.query(Email).filter(Email.id == journey.mail.root_id).update({"id": invalid})
    response = scheduled_rpc(journey, source_email_id=invalid, missing_source_hold_version=1)
    assert response.get("error"), response
    assert mailbox.wire.appends == 0 and not journey.calls


@pytest.mark.parametrize("bad_root", ["<bad..root@example.test>", "<bad,root@example.test>"])
def test_missing_source_refuses_malformed_component_root(env, journey, monkeypatch, bad_root):
    publish_instructions(env)
    mailbox = source_wire(journey, monkeypatch)
    mid = "<valid-source@example.test>"
    source_id = journey.mail.add(mid, "sender@example.test", OWNER,
                                 headers={"References": bad_root, "In-Reply-To": bad_root},
                                 date="Thu, 08 Oct 2026 12:00:00 +0000")
    for folder in journey.mail.messages.values():
        for uid, raw in list(folder.items()):
            if str(parsed(raw)["Message-ID"]) == mid:
                del folder[uid]
    response = scheduled_rpc(journey, thread_key=bad_root, source_email_id=source_id, missing_source_hold_version=1)
    assert response.get("error"), response
    assert mailbox.wire.appends == 0 and not journey.calls


@pytest.mark.parametrize("conflict", [False, True])
@pytest.mark.parametrize("confirmed", [True, False])
def test_missing_source_rechecks_admission_before_bound_result(env, journey, monkeypatch, conflict, confirmed):
    from zylch.email.mailbox_errors import MailboxProviderError
    from zylch.rpc.draft_actions import drafts_compose_reply
    from zylch.services.mailbox_draft_mime import MailboxDraftError
    from zylch.services.operator_reply_operations import ReplyOperations, ReplyRefusal

    publish_instructions(env)
    mailbox = source_wire(journey, monkeypatch)
    mailbox.remove()
    context = ReplyOperations._context
    admitted = []

    async def concurrent(self, *args):
        try:
            return await context(self, *args)
        except (MailboxProviderError, ReplyRefusal):
            if not admitted:
                mailbox.restore()
                try:
                    params = {
                        "source_email_id": journey.mail.root_id, "thread_key": ROOT,
                        "request_key": "missing-source-test-key-0001", "mode": "draft",
                        "operator_origin": "scheduled_operator", "operator_origin_version": 1,
                        "request_text": "Different fixture request." if conflict else "Fixture request."}
                    if confirmed:
                        prior = await drafts_compose_reply(params, lambda *args: None)
                        assert prior["ok"] and prior["state"] == "completed", prior
                    else:
                        append = mailbox.wire.append

                        def lost(*args):
                            append(*args)
                            mailbox.wire.rows["Drafts"].clear()
                            raise OSError("Fixture response lost")

                        with monkeypatch.context() as patch:
                            patch.setattr(mailbox.wire, "append", lost)
                            with pytest.raises(MailboxDraftError):
                                await drafts_compose_reply(params, lambda *args: None)
                        prior = await drafts_compose_reply({**params, "recover_only": True}, lambda *args: None)
                        assert not prior["ok"] and prior["state"] == "uncertain", prior
                    admitted.append(prior)
                finally:
                    mailbox.remove()
            raise

    monkeypatch.setattr(ReplyOperations, "_context", concurrent)
    response = scheduled_rpc(journey, request_text="Fixture request.", missing_source_hold_version=1)
    if conflict:
        assert "request_key_payload_conflict" in response["error"]["message"], response
    else:
        assert response["result"] == admitted[0]
    assert len(journey.calls) == mailbox.wire.appends == 1
    assert len(mailbox.wire.rows["Drafts"]) == int(confirmed)


def test_interactive_compose_cannot_bypass_named_draft_send(env, journey):
    import json
    from zylch.rpc.dispatch import dispatch_raw
    response = asyncio.run(dispatch_raw(json.dumps({"jsonrpc": "2.0", "id": 8,
        "method": "drafts.compose_reply", "params": {"source_email_id": journey.mail.root_id,
            "thread_key": ROOT, "request_key": "interactive-direct-send-key", "mode": "send"}}), lambda *args: None))
    assert response.get("error") and "scheduled_direct_send_required" in response["error"]["message"], response
    assert NativeMailbox.creates == 0 and NativeMailbox.transmissions == 0 and not journey.calls
    from sqlalchemy import inspect
    with db.get_engine().connect() as conn:
        for table in ("operator_reply_operations", "mailbox_operation_receipts"):
            if inspect(conn).has_table(table):
                assert conn.exec_driver_sql("SELECT COUNT(*) FROM " + table).scalar() == 0
