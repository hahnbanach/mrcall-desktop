"""Authenticated interactive person writes use a separately attributed source."""

import asyncio
import json

import pytest

from zylch.assistant.turn_context import set_turn_observation
from zylch.memory.mnemonic import submit
from zylch.rpc import methods
from zylch.services import solve_memory
from zylch.services.solve_context import SolveContext, solve_scope
from zylch.storage import database
from zylch.storage.models import LlmReservation, LlmUsage
from zylch.tools import memory_events
from zylch.tools.create_memory_tool import CreateMemoryTool
from zylch.tools.update_memory_tool import UpdateMemoryTool

from tests.memory.mnemonic_env import (
    COMPANY_A,
    OWNER_A,
    BagOfWordsEmbedder,
    boot,
    clear_process_state,
    client,
    stub_embedder,
    text_response,
    with_client,
)
from tests.services.test_memory_verb_events import blobs, decision, rows, seed, versions

EDEN = (
    "#IDENTIFIERS\nEntity type: PERSON\nScope: entity\nName: Eden Cook\n"
    "Email: team@elm.example\nPhone: +1 202 555 0187\n#ABOUT\nEden supplies red crates."
)
SOURCE = (
    "Taylor Kane, a different person from Eden Cook, also uses team@elm.example. "
    "Taylor requests 810 yellow crates, reachable directly on +1 202 555 0189."
)
WRONG = EDEN + "\nEden requests 810 yellow crates."
TAYLOR = dict(
    name="Taylor Kane",
    personal=[["phone", "+1 202 555 0189"]],
    shared=[["email", "team@elm.example"]],
    replacement=[],
    target_id=None,
)


@pytest.fixture
def profile(tmp_path, monkeypatch):
    em = BagOfWordsEmbedder()
    stub_embedder(monkeypatch, em)
    boot(monkeypatch, tmp_path, OWNER_A, COMPANY_A)
    monkeypatch.setattr(methods, "_owner_id", lambda: OWNER_A)
    yield em
    database.dispose_engine()
    clear_process_state()


def proposal(text, action, target=None, version=None):
    value = json.loads(decision(text, action, target, version))
    value["entity_type"] = "PERSON"
    return json.dumps(value)


def rpc_store(wording):
    def notify(method, params):
        if method == "chat.pending_approval":
            asyncio.create_task(
                methods.chat_approve({"tool_use_id": params["tool_use_id"], "mode": "once"}, notify)
            )

    return asyncio.run(methods.chat_send({"message": "/memory store " + wording}, notify))


def money():
    with database.get_session() as session:
        reservations = session.query(LlmReservation).all()
        usage = session.query(LlmUsage).all()
        return {r.id for r in reservations}, {(u.id, u.call_site) for u in usage}


@pytest.mark.parametrize("route", ["command", "update_tool", "create_tool", "task"])
def test_other_person_keeps_their_own_order(profile, monkeypatch, route):
    key, version = seed(EDEN, profile)
    llm = with_client(
        monkeypatch, client(proposal(WRONG, "UPDATE", key, version), json.dumps(TAYLOR))
    )
    if route == "command":
        rpc_store(SOURCE)
    elif route == "create_tool":
        set_turn_observation(SOURCE)
        asyncio.run(CreateMemoryTool(owner_id=OWNER_A).execute(content=WRONG))
    elif route == "update_tool":
        set_turn_observation(SOURCE)
        asyncio.run(UpdateMemoryTool(owner_id=OWNER_A).execute(blob_id=key, new_content=WRONG))
    else:
        with solve_scope(SolveContext(task_id="test", task_text=SOURCE)):
            solve_memory.update_memory({"query": "Eden", "new_content": WRONG}, None, OWNER_A)
    assert blobs() == {key: EDEN} and versions(key) == []
    assert [r["state"] for r in rows()] == ["review"]
    calls = llm._client.messages.create.call_args_list
    assert len(calls) == 2
    source_messages = calls[1].kwargs["messages"]
    assert len(source_messages) == 1 and SOURCE in source_messages[0]["content"]
    assert key not in str(source_messages) and WRONG not in str(source_messages)
    reserved, used = money()
    assert len(reserved) == len(used) == 2 and {x[0] for x in used} == reserved
    assert any(site == "memory.mnemonic.person_identity" for _, site in used)


def test_same_person_changes_email_and_completed_event_replays_free(profile, monkeypatch):
    key, version = seed(EDEN, profile)
    new = EDEN.replace("team@elm.example", "eden@elm.example")
    said = "Eden Cook, direct phone +1 202 555 0187, now uses eden@elm.example."
    who = dict(
        name="Eden Cook",
        personal=[["phone", "+1 202 555 0187"]],
        replacement=[["email", "eden@elm.example"]],
        shared=[],
        target_id=None,
    )
    llm = client(proposal(new, "UPDATE", key, version), json.dumps(who))
    event = memory_events.update_event(
        owner_id=OWNER_A,
        company_key=COMPANY_A,
        blob_id=key,
        new_content=new,
        observation=said,
        source_id="turn:stable",
    )
    initial = submit(event, client=llm)
    before = money()
    replay = submit(event, client=llm)
    assert initial.outcome == replay.outcome == "committed"
    assert initial.committed_ids == replay.committed_ids
    assert blobs() == {key: new} and versions(key) == [EDEN]
    assert money() == before and llm._client.messages.create.call_count == 2


def test_source_designated_id_can_correct_old_contact_without_repeating_it(profile, monkeypatch):
    key, version = seed(EDEN, profile)
    new = EDEN.replace("team@elm.example", "new@elm.example")
    who = dict(
        name=None, personal=[], replacement=[["email", "new@elm.example"]], shared=[], target_id=key
    )
    with_client(monkeypatch, client(proposal(new, "UPDATE", key, version), json.dumps(who)))
    answer = rpc_store(f"Update memory {key}: its new address is new@elm.example.")
    assert "Memory updated" in answer["response"]
    assert blobs() == {key: new} and versions(key) == [EDEN]


def test_an_independently_identified_person_can_be_created(profile, monkeypatch):
    key, _ = seed(EDEN, profile)
    new = (
        EDEN.replace("Eden Cook", "Taylor Kane")
        .replace("0187", "0189")
        .replace("Eden supplies red crates.", "Taylor requests 810 yellow crates.")
    )
    with_client(monkeypatch, client(proposal(new, "CREATE"), json.dumps(TAYLOR)))
    answer = rpc_store(SOURCE)
    assert "Memory stored" in answer["response"]
    assert len(blobs()) == 2 and blobs()[key] == EDEN and new in blobs().values()


@pytest.mark.parametrize("extraction", [{"ambiguous": True}, {**TAYLOR, "name": "Invented Name"}])
def test_unresolved_or_unstated_person_has_a_reviewable_receipt(profile, monkeypatch, extraction):
    key, version = seed(EDEN, profile)
    with_client(
        monkeypatch, client(proposal(WRONG, "UPDATE", key, version), json.dumps(extraction))
    )
    rpc_store(SOURCE)
    assert blobs() == {key: EDEN} and [r["state"] for r in rows()] == ["review"]


def test_truncated_identity_consumes_its_dispatch_and_leaves_retryable_receipt(
    profile, monkeypatch
):
    key, version = seed(EDEN, profile)
    llm = with_client(monkeypatch, client())
    llm._client.messages.create.side_effect = [
        text_response(proposal(WRONG, "UPDATE", key, version)),
        text_response(json.dumps(TAYLOR), stop_reason="max_tokens"),
    ]
    rpc_store(SOURCE)
    assert blobs() == {key: EDEN} and versions(key) == []
    assert [r["state"] for r in rows()] == ["failed"]
    reserved, used = money()
    assert len(used) == 2 and reserved == {r for r, _ in used}


def test_already_documented_alias_and_personal_phone_support_the_update(profile, monkeypatch):
    earlier = EDEN.replace("Name: Eden Cook", "Name: Eden Cook\nAliases: Eden Baker")
    key, version = seed(earlier, profile)
    new = earlier + "\nEden requests 810 yellow crates."
    said = "Eden Baker, direct phone +1 202 555 0187, requests 810 yellow crates."
    who = dict(
        name="Eden Baker",
        personal=[["phone", "+1 202 555 0187"]],
        shared=[],
        replacement=[],
        target_id=None,
    )
    with_client(monkeypatch, client(proposal(new, "UPDATE", key, version), json.dumps(who)))
    answer = rpc_store(said)
    assert "Memory updated" in answer["response"]
    assert blobs() == {key: new} and versions(key) == [earlier]


def test_shared_team_mailbox_cannot_turn_distinct_namesakes_into_duplicates(profile, monkeypatch):
    earlier = EDEN.replace("Email: team@elm.example", "Email: first@elm.example, team@elm.example")
    key, _ = seed(earlier, profile)
    new = earlier.replace("first@elm.example", "second@elm.example").replace("0187", "0199")
    said = "Another Eden Cook uses second@elm.example and +1 202 555 0199 personally. Both use the shared team@elm.example."
    who = dict(
        name="Eden Cook",
        personal=[["email", "second@elm.example"], ["phone", "+1 202 555 0199"]],
        shared=[["email", "team@elm.example"]],
        replacement=[],
        target_id=None,
    )
    with_client(monkeypatch, client(proposal(new, "CREATE"), json.dumps(who)))
    answer = rpc_store(said)
    assert "Memory stored" in answer["response"]
    assert len(blobs()) == 2 and blobs()[key] == earlier and new in blobs().values()
