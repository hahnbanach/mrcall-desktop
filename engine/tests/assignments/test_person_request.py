"""A person's explicit request writes and sends on the exact named source, held by nothing."""

import uuid
from datetime import datetime

import pytest
from test_draft_policy import mail as mail_fixture, payload
from test_evidence_rpc import assign
from mail_fixture import ROOT, REPLY
from native_mailbox import NativeMailbox, install
from zylch.services import exact_operator_send_admission as admission
from zylch.services import operator_reply_origin
from zylch.services import person_request
from zylch.services import task_assignment_draft_policy as policy
from zylch.services import task_assignment_projection as projection
from zylch.services.mailbox_draft_mime import MailboxDraftError
from zylch.services.mailbox_drafts import MailboxDrafts
from zylch.services.task_assignment_types import AssignmentError
from zylch.storage import database as db
from zylch.storage.models import Email
from zylch.storage.storage import Storage

OWNER, UID = "alice@example.test", "alice"
OTHER_ROOT = "<other-root@example.test>"


@pytest.fixture
def mail(env, monkeypatch):
    install(monkeypatch)
    return mail_fixture.__wrapped__(env, monkeypatch)


def source_row(source_id):
    with db.get_session() as session:
        row = session.query(Email).filter(Email.owner_id == OWNER, Email.id == source_id).one()
        return row.to_dict()


def request_for(mail):
    return person_request.from_row(OWNER, source_row(mail.root_id))


def count():
    """Drafts in the mailbox: the engine keeps no private copy."""
    return len(NativeMailbox.drafts)


def refused_before_effect(call):
    """The assignment refusal behind a mailbox call that must not reach the provider."""
    before = (NativeMailbox.creates, NativeMailbox.transmissions)
    try:
        answer = call()
    except MailboxDraftError as error:
        assert isinstance(error.__cause__, AssignmentError), repr(error.__cause__)
        refusal = str(error.__cause__)
    else:
        assert answer["ok"] is False, answer
        refusal = answer["cause"]
    assert (NativeMailbox.creates, NativeMailbox.transmissions) == before
    return refusal


def member_reply(mail):
    """A member's own reply in Sent: the thread is held for people."""
    mail.add(REPLY, OWNER, "customer@example.test", folder='"Sent"', reply=ROOT)


def ancestry_conflict(mail):
    """A stored reply whose References join two stored roots: the RFC conflict projection."""
    mail.add(OTHER_ROOT, "someone@example.test", OWNER)
    mail.add(
        "<crossed@example.test>",
        "customer@example.test",
        OWNER,
        reply=ROOT,
        headers=None,
    )
    with db.get_session() as session:
        row = session.query(Email).filter(Email.message_id_header == "<crossed@example.test>").one()
        row.references = f"{OTHER_ROOT} {ROOT}"


def send(draft_id, request_key="person-send-key-0001"):
    return MailboxDrafts(OWNER).send(draft_id, request_key)


def write_draft(mail, **changes):
    with policy.scope(ROOT):
        return Storage.get_instance().create_draft(**{**payload(), **changes})


def test_marker_identity_comes_from_the_stored_row(env, mail):
    request = request_for(mail)
    assert request.root == ROOT and request.target == ROOT and request.source_id == mail.root_id
    assert request.known_identifiers() == {ROOT}
    # Certified mail is answered on the original message inside the provider's envelope.
    wrapped = dict(source_row(mail.root_id), original_message_id="<wrapped@example.test>",
                   pec_markers={"kind": "transport"})
    bound = person_request.from_row(OWNER, wrapped)
    assert bound.target == "<wrapped@example.test>" and bound.root == ROOT
    assert person_request.matches_row(bound, wrapped)
    assert not person_request.matches_row(bound, source_row(mail.root_id))
    assert person_request.active() is None
    with person_request.scope(request):
        assert person_request.active() == request
        with pytest.raises(AssignmentError):
            with person_request.scope(request):
                pass
    assert person_request.active() is None


@pytest.mark.parametrize("changes,cause", [
    ({"pec_markers": {"kind": "receipt"}}, "certified_receipt"),
    ({"pec_markers": {"kind": "receipt"}, "original_message_id": "<sent@example.test>"}, "certified_receipt"),
    ({"pec_markers": {"kind": "transport"}}, "certified_original_unavailable"),
    ({"from_email": "posta-certificata@provider.test"}, "certified_original_unavailable"),
    ({"message_id_header": None}, "exact_source_required"),
    ({"message_id_header": "not-an-identifier"}, "exact_source_required"),
], ids=["receipt", "receipt-of-a-message", "envelope-without-original", "envelope-stored-before-unwrapping",
        "no-message-id", "malformed-message-id"])
def test_a_row_without_a_customers_message_names_its_cause(env, mail, changes, cause):
    with pytest.raises(AssignmentError, match="^" + cause + "$"):
        person_request.from_row(OWNER, {**source_row(mail.root_id), **changes})


def test_malformed_references_do_not_stop_a_person(env, mail):
    many = " ".join(f"<reference-{n}@example.test>" for n in range(900))
    row = {**source_row(mail.root_id), "references": f"{ROOT} garbage <a@b>,<c@d> {many}"}
    request = person_request.from_row(OWNER, row)
    assert request.root == request.references[0] == ROOT
    assert len(request.references) == person_request.MAX_REFERENCES
    assert request.references[-1] == "<reference-899@example.test>"
    unusable = {**row, "thread_id": "(gateway)", "references": "(gateway) " + row["references"]}
    request = person_request.from_row(OWNER, unusable)
    assert request.root == ROOT and person_request.matches_row(request, unusable)


def test_marker_refused_under_scheduled_origin(env, mail):
    request = request_for(mail)

    async def callback(*args):
        raise AssertionError("scheduled admission reached")

    with operator_reply_origin.scope(callback):
        with pytest.raises(AssignmentError, match="not_interactive"):
            with person_request.scope(request):
                pass


def test_guard_without_marker_refuses_assigned_thread(env, mail):
    assign(env)
    assert projection.project(ROOT)["state"] == "assigned"
    assert refused_before_effect(lambda: write_draft(mail)) == "Assignment scope holds this mailbox effect"
    assert count() == 0


@pytest.mark.parametrize("state", ["needs-assignment", "assigned", "conflict", "unknown"])
def test_marker_writes_the_draft_on_every_assignment_state(env, mail, state):
    if state == "needs-assignment":
        member_reply(mail)
    elif state == "assigned":
        assign(env)
    elif state == "conflict":
        ancestry_conflict(mail)
    else:
        mail.fail_search = True
    projected = projection.project(ROOT)
    assert projected["state"] == state and projected["hold_auto_reply"], projected
    assert refused_before_effect(lambda: write_draft(mail)) == "Assignment scope holds this mailbox effect"
    assert count() == 0
    with person_request.scope(request_for(mail)):
        draft = write_draft(mail)
    assert draft["created"] and count() == 1
    assert draft["thread_id"] == ROOT and draft["in_reply_to"] == ROOT


@pytest.mark.parametrize("state", ["needs-assignment", "assigned", "conflict", "unknown"])
def test_marker_sends_on_every_assignment_state(env, mail, state):
    with person_request.scope(request_for(mail)):
        draft = write_draft(mail)
    if state == "needs-assignment":
        member_reply(mail)
    elif state == "assigned":
        assign(env)
    elif state == "conflict":
        ancestry_conflict(mail)
    else:
        mail.fail_search = True
    if state != "unknown":
        assert projection.project(ROOT)["state"] == state
    # A chat scoped to the thread keeps the assignment hold on the send.
    with policy.scope(ROOT):
        refused_before_effect(lambda: send(draft["id"], "without-marker-key-1"))
    with person_request.scope(request_for(mail)):
        answer = send(draft["id"])
    assert answer["ok"] and answer["state"] == "sent", answer
    assert NativeMailbox.transmissions == 1 and count() == 0
    with person_request.scope(request_for(mail)):
        again = send(draft["id"])
    assert again["ok"] and again["message_id"] == answer["message_id"], again
    assert NativeMailbox.transmissions == 1


@pytest.mark.parametrize(
    "change",
    ["owner", "thread", "target", "references", "source_removed"],
)
def test_marker_keeps_the_exact_binding(env, mail, change):
    request = request_for(mail)
    values = {}
    if change == "owner":
        values["owner_id"] = "other@example.test"
    elif change == "thread":
        values["thread_id"] = OTHER_ROOT
    elif change == "target":
        mail.add("<later@example.test>", "customer@example.test", OWNER, reply=ROOT)
        values["in_reply_to"] = "<later@example.test>"
    elif change == "references":
        values["references"] = [ROOT, "<foreign@example.test>"]
    else:
        with db.get_session() as session:
            session.query(Email).filter(Email.id == mail.root_id).delete()
    def write():
        if change == "owner":
            # The synthetic mailbox opens only the profile's own address; the
            # refusal under test is the one around the effect, after it.
            with policy.mailbox_effect(values["owner_id"], {**payload(), **values}):
                raise AssertionError("effect admitted for another owner")
        return Storage.get_instance().create_draft(**{**payload(), **values})

    with person_request.scope(request), policy.scope(values.get("thread_id", ROOT)):
        if change == "owner":
            with pytest.raises(AssignmentError, match="profile or thread mismatch"):
                write()
        else:
            refusal = refused_before_effect(write)
            assert refusal == (
                "Person request source changed before mailbox effect"
                if change == "source_removed"
                else "Person request must retain the exact requested source"
            )
    assert count() == 0


def test_resolve_takes_the_stored_anchor_of_an_in_reply_to_only_source(env, mail):
    parent, child = "<parent@example.test>", "<child@example.test>"
    mail.add(parent, "customer@example.test", OWNER)
    source_id = str(uuid.uuid4())
    with db.get_session() as session:
        session.add(
            Email(
                id=source_id,
                owner_id=OWNER,
                mailbox_id=mail.box,
                gmail_id=child,
                thread_id=parent,
                message_id_header=child,
                from_email="customer@example.test",
                to_email=OWNER,
                references=None,
                in_reply_to=parent,
                date=datetime(2026, 10, 9, 10),
                body_plain="Second question",
            )
        )
    draft = Storage.get_instance().create_draft(
        **{**payload(parent), "in_reply_to": child, "references": [parent, child]}
    )
    bound = admission.resolve(OWNER, draft)
    assert bound["root"] == parent and bound["target"] == child
    assert send(draft["id"])["ok"] and NativeMailbox.transmissions == 1


def test_resolve_keeps_the_refusal_of_a_wrapped_source(env, mail):
    parent, child = "<parent@example.test>", "<child@example.test>"
    with db.get_session() as session:
        session.add(
            Email(
                id=str(uuid.uuid4()),
                owner_id=OWNER,
                mailbox_id=mail.box,
                gmail_id=child,
                thread_id=parent,
                message_id_header=child,
                from_email="customer@example.test",
                to_email=OWNER,
                references=None,
                in_reply_to=parent,
                original_message_id="<original@example.test>",
                date=datetime(2026, 10, 9, 10),
                body_plain="Wrapped original",
            )
        )
    draft = Storage.get_instance().create_draft(
        **{**payload(parent), "in_reply_to": child, "references": [parent, child]}
    )
    with pytest.raises(AssignmentError, match="exact_source_conflict"):
        admission.resolve(OWNER, draft)
