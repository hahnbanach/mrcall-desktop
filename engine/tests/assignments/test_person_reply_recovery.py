"""A write that is refused, lost or interrupted, and a request key that is used again."""

import json
import time

import pytest

from mail_fixture import ROOT
from native_mailbox import OWNER, NativeMailbox
from person_reply_fixture import (  # noqa: F401 (fixtures)
    add_mail, journey, person, scheduled, table, text_of, the_draft)
from test_person_reply_causes import put_draft, refused, saved
from zylch.email.mailbox_errors import MailboxProviderError
from zylch.storage import database as db


def write(statement, *values):
    with db.get_engine().begin() as conn:
        conn.exec_driver_sql(statement, values)


# The write

def test_a_mailbox_that_refuses_the_draft_returns_the_text(person, monkeypatch):
    def refuse(self, raw, thread_id=None):
        raise MailboxProviderError("imap_append_refused", non_dispatch=True)
    with monkeypatch.context() as patch:
        patch.setattr(NativeMailbox, "create_draft", refuse)
        result = refused(person.ask(source_email_id=person.source), "draft_not_saved", "imap_append_refused")
    assert result["unsaved_body"] == "The requested answer." and not NativeMailbox.drafts
    assert person.ask(source_email_id=person.source)["ok"]


def unconfirmed(monkeypatch, *, saves):
    """The connection breaks while the draft is being saved."""
    create = NativeMailbox.create_draft

    def fail(self, raw, thread_id=None):
        if saves:
            create(self, raw, thread_id)
        raise MailboxProviderError("imap_append_unconfirmed")
    monkeypatch.setattr(NativeMailbox, "create_draft", fail)
    monkeypatch.setattr(NativeMailbox, "find_drafts", lambda self, message_id: [])


def test_an_unknown_effect_is_settled_by_the_same_key(person, monkeypatch):
    params = {"source_email_id": person.source, "request_key": "an-interrupted-request"}
    with monkeypatch.context() as patch:
        unconfirmed(patch, saves=True)
        result = refused(person.ask(**params), "effect_unconfirmed", "draft_creation_unconfirmed")
    assert (result["state"], result["effect_certainty"]) == ("uncertain", "unconfirmed")
    assert result["unsaved_body"] == "The requested answer." and result["operation_id"]
    again = person.ask(**params)
    assert again["ok"] and again["operation_id"] == result["operation_id"] and again["created"] is True
    assert len(person.model.calls) == 1 and NativeMailbox.creates == 1 and len(NativeMailbox.drafts) == 1


def test_a_lost_write_does_not_hold_its_mail_forever(person, monkeypatch):
    with monkeypatch.context() as patch:
        unconfirmed(patch, saves=False)
        refused(person.ask(source_email_id=person.source, body="Lost."), "effect_unconfirmed")
    held = refused(person.ask(source_email_id=person.source, body="Again."), "effect_unconfirmed", "source_create_unconfirmed")
    assert held["state"] == "uncertain" and held["operation_id"] == table("mailbox_operation_receipts")[0]["id"]
    assert refused(person.ask(source_email_id=person.source, body="Again.", check=True), "effect_unconfirmed")
    later = time.time() + 400
    monkeypatch.setattr("zylch.services.person_drafts.time.time", lambda: later)
    assert person.ask(source_email_id=person.source, body="Again.", check=True)["ok"]
    assert person.ask(source_email_id=person.source, body="Again.")["ok"] and text_of(the_draft()) == "Again."


def test_an_engine_stopped_before_the_write_does_not_hold_its_mail_forever(person, monkeypatch):
    from zylch.storage.mailbox_operations import MailboxOperations
    MailboxOperations().reserve(owner=OWNER, request_key="a-stopped-engine-key", kind="create", target=ROOT, source=ROOT,
                                payload_digest="0" * 64, message_id="<never-written@example.test>")
    refused(person.ask(source_email_id=person.source), "effect_unconfirmed")
    write("UPDATE mailbox_operation_receipts SET updated_at=updated_at-400")
    assert person.ask(source_email_id=person.source)["ok"]


# The same key

def test_the_same_key_returns_the_stored_outcome(person):
    params = {"source_email_id": person.source, "request_key": "one-key-for-one-request"}
    person.answer({"body": "Yes.", "reason": "Check the date.", "missing_facts": []})
    person.change(subject="Delivery")
    first = person.ask(**params)
    person.change(cc_email="late@example.test")
    assert person.ask(**params) == person.ask(request_key=params["request_key"]) == first
    for other in ({"request_text": "Say no."}, {"body": "No."}, {"cc": []}, {"replace_draft_id": first["draft_id"]},
                  {"source_email_id": add_mail(1)}):
        refused(person.ask(**{**params, **other}), "request_key_conflict", "request_key_payload_conflict")
    NativeMailbox.drafts.clear()
    gone = person.ask(**params)
    assert gone["ok"] and gone["current_draft"] == {"exists": False} and gone["draft_id"] == first["draft_id"]
    assert len(person.model.calls) == 1 and NativeMailbox.creates == 1


def test_a_stored_refusal_is_returned_and_a_new_key_tries_again(person):
    params = {"source_email_id": person.source, "request_key": "a-key-that-was-refused"}
    person.model.status = 500
    first = refused(person.ask(**params), "provider_error")
    person.model.status = 200
    again = person.ask(**params)
    assert len(person.model.calls) == 1 and all(
        again[key] == first[key] for key in ("state", "cause", "detail", "operation_id", "source", "review"))
    assert person.ask(source_email_id=person.source)["ok"]


def test_a_key_of_the_scheduled_operator_is_not_a_persons(person):
    key = "a-key-of-the-scheduled-operator"
    person.model.status = 500
    person.respond(source_email_id=person.source, request_key=key, operator_origin="scheduled_operator",
                   operator_origin_version=1, request_text="Answer the selected source message.")
    refused(person.ask(source_email_id=person.source, request_key=key), "request_key_conflict")


def test_an_engine_that_stops_while_the_model_writes(person):
    """The row stays `running` under a process that is gone, and no mailbox write was reserved."""
    params = {"source_email_id": person.source, "request_key": "a-key-of-a-stopped-engine"}
    assert person.ask(**params)["ok"]
    NativeMailbox.drafts.clear()
    write("DELETE FROM mailbox_operation_receipts")
    write("UPDATE operator_reply_operations SET state='running', result=NULL")
    assert refused(person.ask(**params), "effect_unconfirmed", "reply_operation_in_progress")["state"] == "uncertain"
    write("UPDATE operator_reply_operations SET executor='1:gone'")
    refused(person.ask(**params), "effect_unconfirmed", "reply_operation_without_mailbox_receipt")
    write("UPDATE operator_reply_operations SET updated_at=updated_at-1000")
    lost = refused(person.ask(**params), "draft_not_saved", "reply_operation_without_mailbox_receipt")
    assert (lost["state"], lost["effect_certainty"]) == ("refused", "not-dispatched")
    assert len(person.model.calls) == 1 and person.ask(source_email_id=person.source)["ok"]


def test_a_replacement_that_was_interrupted_is_recovered_by_its_key(person, monkeypatch):
    old = put_draft(saved())
    params = {"source_email_id": person.source, "request_key": "an-interrupted-replace", "body": "A new text.",
              "replace_draft_id": old}
    update = NativeMailbox.update_draft

    def fail(self, identifier, raw, **kwargs):
        update(self, identifier, raw, **kwargs)
        error = MailboxProviderError("imap_append_unconfirmed")
        error.progress = {"old_draft_retired": True}
        raise error
    with monkeypatch.context() as patch:
        patch.setattr(NativeMailbox, "update_draft", fail)
        patch.setattr(NativeMailbox, "find_drafts", lambda self, message_id: [])
        assert refused(person.ask(**params), "effect_unconfirmed")["unsaved_body"] == "A new text."
    again = person.ask(**params)
    assert again["ok"] and (again["created"], again["replaced"]) == (False, old) and NativeMailbox.updates == 1


def test_a_session_renewed_during_the_generation_is_the_same_person(person, monkeypatch):
    from zylch.auth import get_session, set_session
    from zylch.rpc import firebase_auth
    session = get_session()
    monkeypatch.setattr(firebase_auth, "verify_firebase_id_token", lambda token: {
        "sub": token.removeprefix("fixture:").partition("#")[0], "exp": int(time.time()) + 3600})
    person.during(lambda: set_session(session.uid, OWNER, session.id_token + "#renewed",
                                      int(time.time() * 1000) + 7_200_000))
    result = person.ask(source_email_id=person.source)
    assert get_session().id_token.endswith("#renewed") and result["ok"], result


def test_a_folder_that_moves_while_it_is_read_is_read_again(person, monkeypatch):
    listed, calls = NativeMailbox.draft_headers, []

    def moving(self, *, partial=False):
        calls.append(1)
        if len(calls) % 2:
            raise MailboxProviderError("imap_inventory_changed")
        return listed(self)
    monkeypatch.setattr(NativeMailbox, "draft_headers", moving)
    assert person.ask(source_email_id=person.source)["ok"]


def test_an_operation_of_the_previous_engine_is_still_readable(person):
    """`dev83` stored neither notes nor arguments, and could answer a person without a text."""
    params = {"source_email_id": person.source, "request_key": "a-key-of-the-old-engine", "request_text": "Say yes."}
    first = person.ask(**params)
    payload = json.loads(table("operator_reply_operations")[0]["payload"])
    for name in ("notes", "arguments"):
        del payload[name]
    write("UPDATE operator_reply_operations SET payload=?", json.dumps(payload))
    assert person.ask(**params)["draft_id"] == first["draft_id"]
    review = {"reason": "The price is missing.", "missing_facts": ["Price"]}
    write("UPDATE operator_reply_operations SET state='needs_review', result=?", json.dumps(review))
    assert refused(person.ask(**params), "generation_unusable", "needs_review")["review"] == review


# Another operation on the same mail

def other_send(stage="unconfirmed", *, target="legacy-internal:old", request_key="legacy-send:old-operation-0001"):
    """A send of an earlier engine whose delivery nobody has confirmed yet."""
    from zylch.services.mailbox_drafts import MailboxDrafts
    operations = MailboxDrafts(OWNER).operations
    receipt, token = operations.reserve(
        owner=OWNER, request_key=request_key, kind="send", target=target, source=ROOT, payload_digest="0" * 64,
        message_id="<an-old-send@example.test>")
    for step in ("dispatch_possible", stage):
        if receipt["stage"] != step:
            receipt = operations.advance(receipt, token, step, result={"ok": False})
    return receipt["id"]


def deliver():
    from zylch.services.mailbox_draft_mime import build
    NativeMailbox.delivered.append(build(OWNER, to=["customer@example.test"], subject="Old", body="Old",
                                         message_id="<an-old-send@example.test>"))


def waits_for(result, operation, detail="source_send_unconfirmed"):
    refused(result, "effect_unconfirmed", detail)
    assert (result["state"], result["effect_certainty"]) == ("uncertain", "unconfirmed")
    assert result["operation_id"] == operation
    return result


@pytest.mark.parametrize("stage", ["dispatch_possible", "unconfirmed"])
def test_a_send_nobody_confirmed_is_named_until_sent_confirms_it(person, stage):
    operation = other_send(stage)
    params = {"source_email_id": person.source, "request_key": "a-key-that-waits-here"}
    assert waits_for(person.ask(**params), operation)["unsaved_body"] is None
    waits_for(person.ask(source_email_id=person.source, check=True), operation)
    assert not person.model.calls and not table("operator_reply_operations")
    deliver()
    assert person.ask(**params)["ok"]


def test_a_send_that_starts_during_the_generation_is_named(person):
    started = []
    person.during(lambda: started.append(other_send()))
    params = {"source_email_id": person.source, "request_key": "a-key-that-is-overtaken"}
    result = waits_for(person.ask(**params), started[0])
    assert result["unsaved_body"] == "The requested answer." and not NativeMailbox.drafts
    waits_for(person.ask(**params), started[0])
    deliver()
    # The text of this operation was never saved, so only a new request can write one.
    over = refused(person.ask(**params), "draft_not_saved", "source_send_unconfirmed")
    assert (over["state"], over["effect_certainty"]) == ("refused", "not-dispatched")
    assert len(person.model.calls) == 1
    person.during(lambda: None)
    assert person.ask(source_email_id=person.source)["ok"]


def test_a_draft_already_sent_is_not_replaced_and_no_text_is_paid_for_it(person):
    draft = put_draft(saved())
    operation = other_send("completed", target=draft, request_key="the-send-of-this-draft")
    for params in ({}, {"check": True}, {"body": "A new text."}):
        waits_for(person.ask(source_email_id=person.source, replace_draft_id=draft, **params), operation,
                  "draft_send_operation_unconfirmed")
    assert not person.model.calls and len(NativeMailbox.drafts) == 1 and not NativeMailbox.updates


# An engine that is slow, not gone

def test_an_operation_closed_as_lost_never_writes_its_draft(person, monkeypatch):
    """Another engine process finds the row old and without a receipt while the model is still writing."""
    from zylch.services import operator_reply_operations as shared
    params, seen = {"source_email_id": person.source, "request_key": "a-very-slow-generation"}, []

    def elsewhere():
        write("UPDATE operator_reply_operations SET updated_at=updated_at-1000")
        with monkeypatch.context() as patch:
            patch.setattr(shared, "_process", lambda: "2:another-engine")
            seen.append(person.beside(**params))
    person.during(elsewhere)
    slow = refused(person.ask(**params), "draft_not_saved", "operation_not_claimed_or_already_completed")
    refused(seen[0], "draft_not_saved", "reply_operation_without_mailbox_receipt")
    assert not NativeMailbox.drafts and NativeMailbox.creates == 0
    assert (slow["state"], slow["unsaved_body"]) == ("refused", "The requested answer.")
    refused(person.ask(**params), "draft_not_saved", "reply_operation_without_mailbox_receipt")
    person.during(lambda: None)
    assert person.ask(source_email_id=person.source)["ok"]


def test_an_operation_that_reserved_its_write_is_not_closed_as_lost(person, monkeypatch):
    """The write is reserved between the reading of the receipt and the closing of the row."""
    from zylch.services.mailbox_drafts import MailboxDrafts
    params = {"source_email_id": person.source, "request_key": "a-write-just-reserved"}
    first = person.ask(**params)
    write("UPDATE operator_reply_operations SET state='running', result=NULL, executor='1:slow', updated_at=updated_at-1000")
    with monkeypatch.context() as patch:
        patch.setattr(MailboxDrafts, "operation", lambda self, key: None)
        late = refused(person.ask(**params), "effect_unconfirmed", "reply_operation_in_progress")
    assert (late["state"], late["effect_certainty"]) == ("uncertain", "unknown")
    assert table("operator_reply_operations")[0]["state"] == "running"
    assert person.ask(**params)["draft_id"] == first["draft_id"]
