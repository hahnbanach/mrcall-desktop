"""Join real mailbox services, SQLite, IMAP responses and the raw SMTP transaction."""

from contextlib import nullcontext
import asyncio
from email import policy
from email.message import EmailMessage
from pathlib import Path

from sqlalchemy import create_engine

from tests.email.test_imap_mailbox import Wire, mime, provider
from tests.email.test_imap_mailbox_smtp import SMTPWire
from zylch.services.mailbox_draft_mime import parse
from zylch.services.mailbox_drafts import MailboxDraftError, MailboxDrafts
from zylch.storage.mailbox_operations import MailboxOperations

import pytest

@pytest.fixture(autouse=True)
def cleanup_test_data():
    """This module owns disposable SQLite/provider files, not the retired SaaS store."""
    yield


OWNER = 'owner@example.test'
SOURCE = '<source@example.test>'


def test_discard_alias_accepts_long_handle_and_preserves_explicit_key(tmp_path, monkeypatch):
    from zylch.rpc import draft_actions

    class GmailWire(Wire):
        def list(self):
            return 'OK', [b'(\\Drafts) "/" "[Gmail]/Drafts"'] + [
                f'(\\{name}) "/" "{name}"'.encode()
                for name in self.rows if name != 'Drafts']

        def select(self, folder, readonly=False):
            return super().select('"Drafts"' if folder == '"[Gmail]/Drafts"' else folder,
                                  readonly=readonly)

    wire = GmailWire()
    wire.validity['Drafts'] = '1774253561'
    wire.next_uid = 2068123456
    wire.add(mime())
    value = service(tmp_path / 'engine.db', wire)
    monkeypatch.setattr(draft_actions, '_service', lambda: value)
    draft, = value.list()
    assert len(draft['id']) > 248
    result = asyncio.run(draft_actions.drafts_discard({'draft_id': draft['id']}, None))
    assert result['ok'] and result['discarded'] and wire.moves == 1
    assert asyncio.run(draft_actions.drafts_discard({'draft_id': draft['id']}, None)) == result
    assert wire.moves == 1

    observed = []
    async def trash(params, notify):
        observed.append(params['request_key'])
        return {'ok': True}
    monkeypatch.setattr(draft_actions, 'drafts_trash', trash)
    asyncio.run(draft_actions.drafts_discard(
        {'draft_id': draft['id'], 'request_key': 'explicit-original-key'}, None))
    assert observed == ['explicit-original-key']


def service(database: Path, wire):
    value = MailboxDrafts(OWNER, operations=MailboxOperations(create_engine('sqlite:///' + str(database))),
                          provider_factory=lambda _: provider(wire), mailbox_id='primary')
    value._policy = lambda _, *, client=None: nullcontext()
    return value


def prepare(value):
    return value.create(['peer@example.test'], 'Fixture reply', 'Original fixture body',
        request_key='wire-prepare-operation-0001', in_reply_to=SOURCE, references=[SOURCE])


def smtp_delivery(monkeypatch, wire, *, lose_ack=False):
    from zylch.email import imap_mailbox_smtp
    actual_send = imap_mailbox_smtp.send_raw
    transactions = []
    def connect(*_args, **_kwargs):
        transaction = SMTPWire()
        actual_data = transaction.data
        def data(raw):
            result = actual_data(raw)
            wire.add(raw, 'Sent', labels=('Sent',))
            if lose_ack:
                raise TimeoutError('The provider accepted DATA but the acknowledgement was lost')
            return result
        transaction.data = data
        transactions.append(transaction)
        return transaction
    monkeypatch.setattr(imap_mailbox_smtp, 'send_raw', lambda client, raw:
        actual_send(client, raw, smtp_factory=connect, ssl_factory=connect))
    return transactions


def test_real_adapter_replacement_current_mime_and_sent_retirement(tmp_path, monkeypatch):
    wire = Wire()
    transactions = smtp_delivery(monkeypatch, wire)
    value = service(tmp_path / 'engine.db', wire)
    draft = prepare(value)
    changed = value.update(draft['id'], request_key='wire-update-operation-0001',
                            to=['edited@example.test'], body='Edited fixture body')
    assert changed['id'] != draft['id'] and len(wire.rows['Drafts']) == 1
    assert value.get(draft['id']) is None
    outcome = value.send(changed['id'], 'wire-send-operation-0001')
    assert outcome['ok'] and outcome['draft_cleanup']['state'] == 'completed'
    assert len(transactions) == 1 and len(transactions[0].payloads) == 1
    sent = parse(transactions[0].payloads[0])
    assert str(sent['To']) == 'edited@example.test'
    assert sent.get_content().strip() == 'Edited fixture body'
    assert str(sent['Message-ID']) == outcome['message_id']
    assert wire.rows['Drafts'] == {} and len(wire.rows['Trash']) == 2
    effects = wire.moves, wire.appends
    assert service(tmp_path / 'engine.db', wire).send(changed['id'], 'wire-send-operation-0001') == outcome
    assert len(transactions) == 1 and (wire.moves, wire.appends) == effects


def test_real_adapter_lost_smtp_ack_reopen_status_and_explicit_cleanup(tmp_path, monkeypatch):
    class DelayedSent(Wire):
        sent_visible = False
        def uid(self, command, *args):
            if self.folder == 'Sent' and command == 'SEARCH' and not self.sent_visible:
                return 'OK', [b'']
            return super().uid(command, *args)
    wire = DelayedSent()
    transactions = smtp_delivery(monkeypatch, wire, lose_ack=True)
    value = service(tmp_path / 'engine.db', wire)
    draft = prepare(value)
    outcome = value.send(draft['id'], 'wire-lost-ack-send-0001')
    assert outcome['state'] == 'unconfirmed' and len(transactions) == 1
    assert len(wire.rows['Drafts']) == 1 and wire.moves == 0
    reopened = service(tmp_path / 'engine.db', wire)
    assert not reopened.send(draft['id'], 'wire-lost-ack-send-0001')['ok']
    wire.sent_visible = True
    observed = reopened.send_status(draft['id'], 'wire-lost-ack-send-0001')
    assert observed['state'] == 'sent' and not observed['ok']
    assert wire.moves == 0 and len(transactions) == 1
    finished = reopened.send(draft['id'], 'wire-lost-ack-send-0001')
    assert finished['ok'] and finished['message_id'] == outcome['message_id']
    assert wire.moves == 1 and wire.rows['Drafts'] == {} and len(transactions) == 1


def test_real_adapter_lost_replacement_append_ack_recovers_new_uid_once(tmp_path):
    class LostAppend(Wire):
        lose_append_ack = False
        def append(self, *args):
            result = super().append(*args)
            if self.lose_append_ack:
                raise TimeoutError('Provider stored the replacement before disconnecting')
            return result
    wire = LostAppend()
    value = service(tmp_path / 'engine.db', wire)
    draft = prepare(value)
    wire.lose_append_ack = True
    with pytest.raises(MailboxDraftError):
        value.update(draft['id'], request_key='wire-lost-save-key-0001', body='Saved despite lost acknowledgement')
    assert wire.appends == 2 and wire.moves == 1 and len(wire.rows['Drafts']) == 1
    assert value.operation('wire-lost-save-key-0001')['result']['update_proof']['phase'] == 'old_retired_replacement_unconfirmed'
    reopened = service(tmp_path / 'engine.db', wire)
    changed = reopened.update(draft['id'], request_key='wire-lost-save-key-0001', body='Saved despite lost acknowledgement')
    assert changed['id'] != draft['id']
    assert changed['body'].strip() == 'Saved despite lost acknowledgement'
    assert wire.appends == 2 and wire.moves == 1


def long_ids(length, count=19):
    return [f"<{index:02d}" + "x" * (length - len("<00@example.test>")) + "@example.test>"
            for index in range(count)]


def assert_threading(raw, ids):
    import re
    head = raw.split(b"\r\n\r\n", 1)[0]
    for field in (b"In-Reply-To", b"References"):
        block = re.search(rb"(?im)^" + field + rb":[^\r\n]*(?:\r\n[ \t][^\r\n]*)*", head)
        assert block and b"=?" not in block.group()
    message = parse(raw)
    assert str(message["In-Reply-To"]).strip() == ids[-1]
    assert str(message["References"]).split() == ids


@pytest.mark.parametrize("length,count", [(77, 19), (78, 19), (100, 19), (250, 19), (997, 1)])
def test_long_reply_draft_round_trip(tmp_path, monkeypatch, length, count):
    ids = long_ids(length, count)
    wire = Wire()
    transactions = smtp_delivery(monkeypatch, wire)
    value = service(tmp_path / "engine.db", wire)
    draft = value.create(["peer@example.test"], "Long reply", "Original body",
                         request_key="long-reply-create-0001", in_reply_to=ids[-1], references=ids)
    assert draft["references"] == ids
    assert_threading(next(iter(wire.rows["Drafts"].values()))["raw"], ids)
    assert [item["id"] for item in value.existing_for_source(ids[-1])] == [draft["id"]]
    changed = value.update(draft["id"], request_key="long-reply-update-0001", body="New body")
    assert changed["references"] == ids
    assert_threading(next(iter(wire.rows["Drafts"].values()))["raw"], ids)
    outcome = value.send(changed["id"], "long-reply-send-0001")
    assert outcome["ok"] and len(transactions) == 1
    assert_threading(transactions[0].payloads[0], ids)


def test_legacy_encoded_draft_is_found_and_sent(tmp_path, monkeypatch):
    ids = long_ids(250)
    old = EmailMessage(policy=policy.SMTP)
    old["From"], old["To"] = OWNER, "peer@example.test"
    old["Subject"], old["Message-ID"] = "Long reply", "<legacy-draft@example.test>"
    old["In-Reply-To"], old["References"] = ids[-1], " ".join(ids)
    old.set_content("Legacy body")
    raw = old.as_bytes()
    assert b"=?utf-8?" in raw
    wire = Wire()
    wire.add(raw)
    transactions = smtp_delivery(monkeypatch, wire)
    value = service(tmp_path / "engine.db", wire)
    draft, = value.existing_for_source(ids[-1])
    assert draft["references"] == ids
    changed = value.update(draft["id"], request_key="legacy-long-update-001", body="Edited")
    outcome = value.send(changed["id"], "legacy-long-send-001")
    assert outcome["ok"]
    assert_threading(transactions[0].payloads[0], ids)


def test_long_direct_reply_uses_plain_ids(tmp_path, monkeypatch):
    ids = long_ids(100)
    wire = Wire()
    transactions = smtp_delivery(monkeypatch, wire)
    value = service(tmp_path / "engine.db", wire)
    outcome = value.send_message(["peer@example.test"], "Direct reply", "Direct body",
                                 request_key="direct-long-reply-001", in_reply_to=ids[-1],
                                 references=ids, thread_id=ids[0])
    assert outcome["ok"] and len(transactions) == 1
    assert_threading(transactions[0].payloads[0], ids)


def test_long_headers_leave_other_mime_bytes_unchanged(monkeypatch):
    from zylch.services import mailbox_draft_mime as mime_module

    ids = long_ids(250)
    monkeypatch.setattr(mime_module, "formatdate", lambda **_: "Tue, 24 Nov 2026 12:00:00 GMT")
    fields = dict(to=["peer@example.test"], subject="Résumé " * 20,
                  body="à é ù " * 50, message_id="<test@example.test>",
                  in_reply_to=ids[-1], references=ids)
    raw = mime_module.build(OWNER, **fields)
    old = EmailMessage(policy=policy.SMTP)
    old["From"], old["To"], old["Subject"] = OWNER, fields["to"][0], fields["subject"]
    old["Date"], old["Message-ID"] = mime_module.formatdate(), fields["message_id"]
    old["In-Reply-To"], old["References"] = ids[-1], " ".join(ids)
    old.set_content(fields["body"])
    def without_threading(blob):
        head, body = blob.split(b"\r\n\r\n", 1)
        import re
        head = re.sub(rb"(?im)^(In-Reply-To|References):[^\r\n]*(?:\r\n[ \t][^\r\n]*)*(?:\r\n|$)", b"", head)
        return head, body
    assert without_threading(raw) == without_threading(old.as_bytes())
    # Subject itself contains encoded words; inspect only the actual threading fields.
    assert_threading(raw, ids)


@pytest.mark.parametrize("control", ["\x00", "\x1b", "\x7f"])
def test_invalid_threading_control_bytes_never_reach_append_or_data(tmp_path, monkeypatch, control):
    wire = Wire()
    transactions = smtp_delivery(monkeypatch, wire)
    value = service(tmp_path / "engine.db", wire)
    draft = value.create(["peer@example.test"], "Control", "Body",
                         in_reply_to=f"<invalid{control}@example.test>", references=[SOURCE],
                         request_key="unsafe-threading-create-001")
    raw = next(iter(wire.rows["Drafts"].values()))["raw"]
    assert control.encode() not in raw
    result = value.send(draft["id"], "unsafe-threading-send-001")
    assert result["ok"] and len(transactions) == 1
    assert control.encode() not in transactions[0].payloads[0]


def test_temporary_append_rejection_keeps_the_non_person_refusal(tmp_path, monkeypatch):
    wire = Wire()
    value = service(tmp_path / "engine.db", wire)
    attempts = []
    original = wire.append

    def reject_once(*args):
        attempts.append(True)
        if len(attempts) == 1:
            return "NO", [b"[UNAVAILABLE] Try again later"]
        return original(*args)

    monkeypatch.setattr(wire, "append", reject_once)
    with pytest.raises(MailboxDraftError, match="imap_append_refused"):
        prepare(value)
    assert attempts == [True] and not wire.rows["Drafts"]
    assert value.operation("wire-prepare-operation-0001")["stage"] == "not_dispatched"
