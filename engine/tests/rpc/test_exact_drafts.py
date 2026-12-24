"""Registered dispatcher over the synthetic mailbox, retired private routes, hostile Sent fixtures."""

import asyncio
import contextlib
import json
from datetime import datetime
from email.message import EmailMessage
from types import SimpleNamespace
from concurrent.futures import ThreadPoolExecutor
import threading
import time
import pytest
from tests.assignments.native_mailbox import NativeMailbox, install
from zylch.services.mailbox_draft_mime import build, handle
from zylch.storage import database as db
from zylch.storage.models import Draft
from zylch.rpc import exact_drafts as rpc
from zylch.services import exact_draft_delivery as evidence
from zylch.services.request_policy import policy_scope

OWNER = "alice@example.test"
UID = "owner-uid"
ID = "12345678-1234-1234-1234-123456789abc"
MID = "<sent@example.test>"


def legacy_row():
    """A private draft an older engine kept: retained evidence, never an editable draft."""
    return Draft(id=ID, owner_id=OWNER, to_addresses=["customer@example.test"], subject="Quote",
                 body="Hello", body_format="plain", status="draft")


@pytest.fixture
def row(tmp_path, monkeypatch):
    from zylch.auth import set_session, clear_session

    clear_session()
    set_session(UID, OWNER, "fixture-token", int((time.time() + 3600) * 1000))
    db.dispose_engine()
    monkeypatch.setenv("ZYLCH_DB_PATH", str(tmp_path / "private.sqlite"))
    monkeypatch.setenv("EMAIL_ADDRESS", OWNER)
    monkeypatch.setenv("OWNER_ID", UID)
    db.Base.metadata.create_all(db.get_engine(), tables=db.profile_tables())
    with db.get_session() as current:
        current.add(legacy_row())
    install(monkeypatch)
    yield {"id": ID, "to_addresses": ["customer@example.test"], "subject": "Quote", "body": "Hello",
           "body_format": "plain"}
    clear_session()
    db.dispose_engine()


def mailbox_draft(**changes):
    fields = {"to": ["customer@example.test"], "subject": "Quote", "body": "Hello", **changes}
    return NativeMailbox(OWNER).create_draft(build(OWNER, **fields))["id"]


def untouched(before):
    with db.get_session() as current:
        legacy = current.query(Draft).one()
        assert (legacy.id, legacy.status, legacy.body) == (ID, "draft", "Hello")
    assert NativeMailbox.drafts == before and not NativeMailbox.trash and not NativeMailbox.delivered


def call(method, **params):
    from zylch.rpc.dispatch import dispatch_raw

    response = asyncio.run(
        dispatch_raw(
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}),
            lambda *args: None,
        )
    )
    assert "error" not in response, response
    return response["result"]


def raw(row, **headers):
    message = EmailMessage()
    for name, value in {
        "Message-ID": MID,
        "X-CS-Engine-Draft-ID": ID,
        "X-CS-Engine-Owner-UID": UID,
        "From": OWNER,
        "To": "customer@example.test",
        "Subject": "Quote",
        "Date": "Tue, 13 Oct 2026 12:00:00 +0200",
        **headers,
    }.items():
        message[name] = value
    message.set_content("Hello")
    return message.as_bytes()


@pytest.fixture
def provider(monkeypatch):
    from zylch.email import mailboxes

    state = SimpleNamespace(payloads=[], commands=[], disconnected=False)

    class Client:
        def _ensure_connected(self):
            return self

        def _find_sent_folder(self):
            return '"Sent Mail"'

        def select(self, folder, readonly=False):
            assert folder == '"Sent Mail"' and readonly
            return "OK", []

        def uid(self, command, *args):
            state.commands.append((command, args))
            if command == "SEARCH":
                return "OK", [b" ".join(str(i).encode() for i in range(len(state.payloads)))]
            assert command == "FETCH" and args[1] == "(BODY.PEEK[])"
            return "OK", [(b"RFC822", state.payloads[int(args[0])])]

        def disconnect(self):
            state.disconnected = True

    monkeypatch.setattr(mailboxes, "primary", lambda owner: SimpleNamespace(address=owner))
    monkeypatch.setattr(mailboxes, "build_imap_client", lambda mailbox: Client())
    return state


def test_inspect_reads_the_current_mailbox_draft_and_never_the_private_row(row):
    assert call("drafts.inspect", draft_id=ID)["cause"] == "draft_mailbox_mismatch"
    native = mailbox_draft()
    identifier = handle(OWNER, native)
    first = call("drafts.inspect", draft_id=identifier)
    assert first["ok"] and first["draft"]["owner_id"] == OWNER
    assert first["draft"]["body"].strip() == "Hello" and first["draft"]["to"] == ["customer@example.test"]
    NativeMailbox.drafts[native]["raw"] = build(OWNER, to=["customer@example.test"], subject="Quote", body="Changed")
    assert call("drafts.inspect", draft_id=identifier)["draft"]["body"].strip() == "Changed"
    NativeMailbox.drafts.clear()
    gone = call("drafts.inspect", draft_id=identifier)
    assert not gone["ok"] and gone["draft"] is None and gone["cause"] == "draft_not_found"


def test_a_handle_of_another_owner_or_a_shortened_one_is_not_read(row):
    native = mailbox_draft()
    foreign = handle("other@example.test", native)
    for identifier in (foreign, handle(OWNER, native)[:-2], native):
        answer = call("drafts.inspect", draft_id=identifier)
        assert not answer["ok"] and "draft" not in answer or answer["draft"] is None, answer


RETIRED = {
    "drafts.discard_exact": {"draft_id": ID, "expected_snapshot": "x"},
    "drafts.reconcile_external": {"draft_id": ID, "sent_message_id": MID},
    "drafts.publish_review": {"draft_id": ID, "expected_snapshot": "x"},
    "drafts.retire_sent_mirror": {"draft_id": ID, "expected_snapshot": "x", "commit": True},
    "drafts.operator_send_inspect": {"draft_id": ID},
    "drafts.send_operator": {"draft_id": ID, "expected_snapshot": "x", "operation_id": "o"},
}


@pytest.mark.parametrize("mode", ["read_only", None])
@pytest.mark.parametrize("method", sorted(RETIRED))
def test_retired_private_routes_refuse_and_change_nothing(row, provider, method, mode):
    mailbox_draft()
    before = dict(NativeMailbox.drafts)
    with policy_scope(mode) if mode else contextlib.nullcontext():
        answer = asyncio.run(rpc.METHODS[method](RETIRED[method], None))
    assert answer["ok"] is False and answer["cause"] == "legacy_private_draft_route_retired"
    assert answer["effect_certainty"] == "not-dispatched"
    assert answer["next_action"] == "use-mailbox-draft-operations"
    assert not provider.commands
    untouched(before)


def verify(row):
    return evidence.verify_sent(OWNER, row, MID)


def test_exact_sent_evidence_returns_the_actual_date(row, provider):
    provider.payloads = [raw(row)]
    assert verify(row) == datetime(2026, 10, 13, 10) and provider.disconnected


def test_gmail_subject_fold_preserves_exact_sent_identity(row, provider):
    provider.payloads = [raw(row).replace(b"Subject: Quote\n", b"Subject:\n Quote\n")]
    assert verify(row) == datetime(2026, 10, 13, 10)


@pytest.mark.parametrize(
    "header,value,reason",
    [
        ("X-CS-Engine-Draft-ID", ID[:8], "mirror_identity_mismatch"),
        ("X-CS-Engine-Owner-UID", "other", "mirror_identity_mismatch"),
        ("From", "other@example.test", "sender_mismatch"),
        ("To", "other@example.test", "recipients_mismatch"),
        ("In-Reply-To", "<foreign@example.test>", "thread_mismatch"),
    ],
)
def test_hostile_evidence(row, provider, header, value, reason):
    provider.payloads = [raw(row, **{header: value})]
    with pytest.raises(evidence.EvidenceRefusal, match="^" + reason + "$"):
        verify(row)
    assert provider.disconnected


def test_substring_ambiguity_and_changed_body(row, provider):
    for payloads, changed, reason in (
        ([raw(row, **{"Message-ID": "<prefixsent@example.test>"})], {}, "sent_message_not_found"),
        ([raw(row), raw(row)], {}, "ambiguous_sent_evidence"),
        ([raw(row)], {"body": "Changed"}, "body_mismatch"),
    ):
        provider.payloads = payloads
        with pytest.raises(evidence.EvidenceRefusal, match="^" + reason + "$"):
            verify({**row, **changed})


def test_writer_reservation(row):
    """A held private row keeps every other writer out until its transaction ends."""
    from zylch.services.exact_draft_transaction import locked_row, session

    with db.get_session() as current:
        stored = current.query(Draft).one().to_dict()
    started = threading.Event()

    def claim():
        started.set()
        with db.get_session() as current:
            return current.query(Draft).filter_by(id=ID, status="draft").update({"status": "sending"})

    with ThreadPoolExecutor(max_workers=1) as pool:
        with locked_row(OWNER, ID, stored):
            future = pool.submit(claim)
            assert started.wait(2) and not future.done()
            with session() as current:
                current.delete(current.query(Draft).filter_by(id=ID).one())
        assert future.result(timeout=5) == 0


def test_authenticated_owner_mismatch(row):
    from zylch.auth import set_session

    assert call("drafts.operation_status", operation_id="unknown") == {"ok": False, "operation": None}
    set_session("foreign-uid", OWNER, "fixture-token", int((time.time() + 3600) * 1000))
    answer = call("drafts.operation_status", operation_id="unknown")
    assert answer["cause"] == "owner_profile_mismatch" and answer["operation"] is None


@pytest.mark.parametrize(
    "html",
    ["<p>Entirely different edited proposal.</p>", '<a href="https://foreign.example">Hello</a>'],
)
def test_alternative_cannot_hide_material_change(row, provider, html):
    from email.parser import BytesParser
    from email import policy

    message = BytesParser(policy=policy.default).parsebytes(raw(row))
    message.add_alternative(html, subtype="html")
    provider.payloads = [message.as_bytes()]
    with pytest.raises(evidence.EvidenceRefusal, match="^ambiguous_body$"):
        verify(row)


def test_simple_consistent_alternative_accepted(row, provider):
    from email.parser import BytesParser
    from email import policy

    message = BytesParser(policy=policy.default).parsebytes(raw(row))
    message.add_alternative("<p>Hello</p>", subtype="html")
    provider.payloads = [message.as_bytes()]
    assert verify(row) == datetime(2026, 10, 13, 10)
