"""A person asking for a reply through the registered RPC, on a synthetic mailbox, SQLite and the provider SDK."""

import asyncio
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from functools import partial
from pathlib import Path
from types import SimpleNamespace

import pytest

from mail_fixture import ROOT
from native_mailbox import OWNER, NativeMailbox, parsed
from test_mailbox_caller_journey import journey  # noqa: F401 (fixture)
from test_scheduled_reply_generation import scheduled  # noqa: F401 (fixture)
from zylch.storage import database as db
from zylch.storage.models import Email

CUSTOMER = "customer@example.test"
FIELDS = {
    "ok", "state", "mode", "cause", "detail", "effect_certainty", "request_key", "operation_id", "draft_id", "created",
    "replaced", "current_draft", "source", "to", "cc", "bcc", "subject", "newer_messages", "omitted", "review",
    "warnings", "answerable", "existing_draft", "unsaved_body", "refers_to"}


class During(list):
    """The provider's call log, which does something else when a call arrives."""

    def __init__(self, action):
        super().__init__()
        self.action = action

    def append(self, value):
        super().append(value)
        self.action()


def check_shape(result):
    """The contract of drafts.compose_reply for a person: one shape for every outcome."""
    assert set(result) == FIELDS, set(result) ^ FIELDS
    assert result["mode"] == "draft" and isinstance(result["request_key"], str)
    expected = {"completed": (True, {"verified"}), "checked": (True, {"not-dispatched"}),
                "refused": (False, {"not-dispatched"}), "draft_exists": (False, {"not-dispatched"}),
                "uncertain": (False, {"unknown", "unconfirmed"})}[result["state"]]
    assert result["ok"] is expected[0] and result["effect_certainty"] in expected[1], result
    if result["ok"]:
        assert result["cause"] is None and result["detail"] is None and result["unsaved_body"] is None
        assert set(result["source"]) == {"id", "thread_id", "from_email", "subject", "date"}
        gone = result["state"] == "completed" and not result["current_draft"]["exists"]
        assert gone or result["to"] and result["subject"]  # A draft that left the folder shows nothing.
    else:
        assert result["cause"] and result["detail"] and result["draft_id"] is None
    if result["state"] == "completed":
        assert result["draft_id"] and set(result["current_draft"]) == {"exists"} and result["operation_id"]
        assert result["created"] is (result["replaced"] is None)
    for row in result["newer_messages"]:
        assert set(row) == {"id", "from_email", "date", "own"}
    for row in result["answerable"]:
        assert set(row) == {"id", "from_email", "date", "subject"}
    for row in result["warnings"]:
        assert set(row) == {"code", "value"}
    assert set(result["omitted"]) == {"older", "certified", "source_text_cut"}
    if result["review"] is not None:
        assert set(result["review"]) == {"reason", "missing_facts"}
    if result["existing_draft"] is not None:
        assert set(result["existing_draft"]) == {"id", "to", "cc", "subject", "updated_at"}
    if result["refers_to"] is not None:
        assert set(result["refers_to"]) == {"id", "thread_id", "from_email", "subject", "date", "answerable"}


def keep_example(result):
    """One result per outcome for the kernel's tests, when a directory is named."""
    directory = os.environ.get("PERSON_REPLY_CONTRACT_DIR")
    if directory:
        name = result["cause"] or ("replaced" if result["replaced"] else result["state"])
        if result["cause"] == "effect_unconfirmed" and result["detail"].startswith(("source_", "draft_send_")):
            name = "effect_unconfirmed_other_operation"
        path = Path(directory) / f"{re.sub(r'[^a-z_]', '', name)}.json"
        path.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")


@pytest.fixture
def person(env, journey, scheduled):  # noqa: F811
    from zylch.rpc.dispatch import dispatch_raw

    numbers, results = iter(range(1000)), []

    def respond(**params):
        request = {"thread_key": ROOT, "request_key": f"person-reply-key-{next(numbers):04}", **params}
        return asyncio.run(dispatch_raw(json.dumps(
            {"jsonrpc": "2.0", "id": 1, "method": "drafts.compose_reply", "params": request}), lambda *a: None))

    def ask(**params):
        response = respond(**params)
        assert "error" not in response, response["error"]
        results.append(response["result"])
        return response["result"]

    def beside(**params):
        """A second request while the first one is running, as another thread of the engine serves it."""
        with ThreadPoolExecutor(1) as pool:
            return pool.submit(copy_context().run, partial(ask, **params)).result()

    def change(source_id=None, **values):
        with db.get_session() as session:
            session.query(Email).filter(Email.id == (source_id or journey.mail.root_id)).update(values)

    def during(action):
        scheduled.calls = During(action)

    def answer(value, **payload):
        scheduled.payload.update(content=[{"type": "text", "text": value if isinstance(value, str) else json.dumps(value)}],
                                 **payload)

    def sent_context():
        """What the model received on its only call."""
        assert len(scheduled.calls) == 1
        return json.loads(scheduled.calls[0]["messages"][0]["content"])["context"]

    yield SimpleNamespace(env=env, mail=journey.mail, model=scheduled, source=journey.mail.root_id, ask=ask, beside=beside,
                          respond=respond, change=change, during=during, answer=answer, sent_context=sent_context)
    for result in results:
        check_shape(result)
        keep_example(result)


def add_mail(number, *, thread=ROOT, sender="other@example.test", minutes=0, **values):
    """One more stored mail of the thread, later than the customer's."""
    from datetime import datetime, timedelta

    from zylch.storage.models import Mailbox

    with db.get_session() as session:
        box = session.query(Mailbox).filter(Mailbox.owner_id == OWNER, Mailbox.is_primary.is_(True)).one()
        row = Email(owner_id=OWNER, gmail_id=f"<added-{number}@example.test>", thread_id=thread,
                    from_email=sender, to_email=OWNER, subject="Later", snippet="",
                    **{"mailbox_id": box.id, "date": datetime(2026, 10, 9) + timedelta(minutes=minutes or number),
                       "body_plain": f"Later mail {number}",
                       "message_id_header": f"<added-{number}@example.test>", **values})
        session.add(row)
        session.flush()
        return row.id


def put_draft(raw, identifier="draft-by-hand"):
    """A draft somebody saved in the mailbox; returns the handle the engine gives it."""
    from zylch.services.mailbox_draft_mime import handle

    NativeMailbox.drafts[identifier] = {"id": identifier, "message_id": "message-" + identifier,
                                        "thread_id": "native-thread", "raw": raw}
    return handle(OWNER, identifier)


def the_draft():
    """The one draft in the mailbox, parsed."""
    assert len(NativeMailbox.drafts) == 1
    return parsed(next(iter(NativeMailbox.drafts.values()))["raw"])


def people(message, header="Cc"):
    return [address.addr_spec for value in message.get_all(header, []) for address in value.addresses]


def text_of(message):
    return message.get_content().replace("\r\n", "\n").strip()


def table(name):
    from sqlalchemy import inspect

    with db.get_engine().connect() as conn:
        if not inspect(conn).has_table(name):
            return []
        return [dict(row) for row in conn.exec_driver_sql(f"SELECT * FROM {name}").mappings()]


def withdraw_instructions():
    with db.current_memory_engine().begin() as conn:
        conn.exec_driver_sql("DELETE FROM project_documents WHERE project='operator-instructions'")
