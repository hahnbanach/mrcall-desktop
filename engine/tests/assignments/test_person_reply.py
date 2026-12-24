"""A person's reply through drafts.compose_reply: the draft it gives, and every cause it may name."""

import asyncio
import json
from types import SimpleNamespace

import pytest

from mail_fixture import ROOT
from native_mailbox import NativeMailbox, parsed
from test_mailbox_caller_journey import add_own_mailbox, journey  # noqa: F401 (fixture)
from test_scheduled_reply_generation import scheduled  # noqa: F401 (fixture)
from zylch.email.imap_client import _parse_message_bytes
from zylch.storage import database as db
from zylch.storage.models import Email

OWNER = "alice@example.test"
CUSTOMER = "customer@example.test"


@pytest.fixture
def person(env, journey, scheduled):  # noqa: F811
    """A person asking through the registered RPC, with the provider SDK behind the reply model."""
    from zylch.rpc.dispatch import dispatch_raw

    counter = iter(range(1000))

    def respond(**params):
        request = {"thread_key": ROOT, "request_key": f"person-reply-key-{next(counter):04}", **params}
        return asyncio.run(dispatch_raw(json.dumps(
            {"jsonrpc": "2.0", "id": 1, "method": "drafts.compose_reply", "params": request}), lambda *a: None))

    def ask(**params):
        response = respond(**params)
        assert "error" not in response, response["error"]
        return response["result"]

    def change(source_id=None, **values):
        with db.get_session() as session:
            session.query(Email).filter(Email.id == (source_id or journey.mail.root_id)).update(values)

    return SimpleNamespace(env=env, mail=journey.mail, model=scheduled, source=journey.mail.root_id,
                           ask=ask, respond=respond, change=change)


def draft():
    """The one draft in the mailbox, parsed."""
    assert len(NativeMailbox.drafts) == 1
    return parsed(next(iter(NativeMailbox.drafts.values()))["raw"])


def people(message, header="Cc"):
    return [address.addr_spec for value in message.get_all(header, []) for address in value.addresses]


@pytest.mark.parametrize("header,expected", [
    ("Ada <ada@example.test>, bo@example.test", ["ada@example.test", "bo@example.test"]),
    ("undisclosed-recipients:;", []),
    ("ada@example.test; Bo <bo@example.test>", ["ada@example.test", "bo@example.test"]),
    ('"Rossi, Ada <ada@example.test>, bo@example.test', ["ada@example.test", "bo@example.test"]),
    ("Sales @ Shop <ada@example.test>, bo@example.test", ["ada@example.test", "bo@example.test"]),
    ("Ada Rossi ada@example.test, bo@example.test", ["ada@example.test", "bo@example.test"]),
    ("Ada <ada@>, @example", []),
], ids=["ordinary", "nobody", "semicolons", "unclosed-quote", "at-sign-in-a-name", "no-brackets", "unreadable"])
def test_a_malformed_cc_keeps_every_readable_person(person, header, expected):
    person.change(cc_email=header)
    result = person.ask(source_email_id=person.source)
    assert result["ok"], result
    assert sorted(people(draft())) == expected


def test_another_mailbox_of_the_profile_is_not_copied(person):
    add_own_mailbox("second@other-domain.test")
    person.change(cc_email="ada@example.test, Second@other-domain.test")
    assert person.ask(source_email_id=person.source)["ok"]
    assert people(draft()) == ["ada@example.test"]


def test_two_cc_headers_are_both_stored():
    stored = _parse_message_bytes(b"Message-ID: <two@example.test>\r\nFrom: customer@example.test\r\n"
                                  b"To: alice@example.test\r\nCc: Ada <ada@example.test>\r\n"
                                  b"Cc: bo@example.test\r\nSubject: Two\r\n\r\nText\r\n")
    assert stored["cc_email"] == stored["cc"] == "Ada <ada@example.test>, bo@example.test"
