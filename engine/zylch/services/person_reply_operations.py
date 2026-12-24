"""The person's mode of ``ReplyOperations``: one row makes one request key repeatable.

The row, its paid-dispatch reservation and the checks under the company writer
are the shared ones. A person's reply never compares the other mail of the
thread, text they wrote themselves reads no instructions, and an answer of the
model without a text allows one second paid request.
"""

from __future__ import annotations

import hashlib
import json
import time
from contextlib import contextmanager
from dataclasses import asdict
from uuid import uuid4

from sqlalchemy import select, update

from zylch.storage.mailbox_operations import RECEIPTS
from zylch.storage.models import LlmReservation

from . import operator_reply_operations as shared
from .operator_reply_operations import (
    ReplyOperations, ReplyRefusal, _active, _hash, _json, _operations, _transaction, _where)
from .person_reply_request import fingerprint
from .person_reply_result import Refusal

_FINISHED = "completed"
_STOPPED = "failed_before_dispatch"


class PersonOperations(ReplyOperations):
    def __init__(self, revalidate):
        super().__init__(revalidate=revalidate, context_reader=lambda *_: None)
        self._second_dispatch = False

    def allow_second_dispatch(self) -> None:
        """The model answered without a usable text, so this request may ask it once more."""
        self._second_dispatch = True

    def may_dispatch_again(self, conn, reservations) -> bool:
        """One second request, only after :meth:`allow_second_dispatch` and only when the first
        one is settled: an operation never holds two open costs, and a third request never starts."""
        return (self._second_dispatch and len(reservations) == 1 and conn.execute(
            select(LlmReservation.settled_at).where(LlmReservation.id == reservations[0])).scalar_one_or_none()
            is not None)

    def known(self, actor, ask) -> dict | None:
        """The row of this key, when it belongs to the same request."""
        found = self.admitted_request(actor, ask.key)
        if found is None:
            return None
        with _transaction() as conn:
            row = dict(conn.execute(select(_operations).where(
                _operations.c.id == found["id"], *_where(actor))).mappings().one())
        row["payload"], prior = found["payload"], found["payload"]
        row["result"] = json.loads(row["result"]) if row["result"] else None
        if (json.loads(row["attribution"]).get("client_id") != actor.client_id
                or prior.get("mode", "draft") != "draft" or prior["request"] != ask.request
                or not self._same_mail(actor, ask, prior)
                or prior.get("arguments", fingerprint()) != ask.arguments
                or ask.versions is not None and ask.versions != prior["instructions"]):
            raise Refusal("request_key_conflict", "request_key_payload_conflict")
        return row

    @staticmethod
    def _same_mail(actor, ask, prior) -> bool:
        """Whether a repeated request is about the mail that was answered. It may name another copy
        of that mail, and the thread ID under which another mailbox keeps it."""
        from zylch.storage.storage import Storage

        from .person_request import conversation, mail_identity

        owner, answered = actor.mailbox_address, mail_identity(prior["context"]["source"])
        if ask.source_id not in (None, prior["source"]["source_email_id"]):
            named = Storage.get_instance().get_email_by_supabase_id(owner, ask.source_id)
            if not answered or not named or mail_identity(named) != answered:
                return False
        return ask.thread == prior["source"]["thread_key"] or bool(answered) and answered in {
            mail_identity(row) for row in conversation(owner, ask.thread, source_id=ask.source_id or prior["source"]["source_email_id"])}

    def begin(self, actor, request_key, payload) -> str | None:
        """Claim the key for this request, or return None when another request holds it already."""
        self._check(actor)
        operation, now = str(uuid4()), time.time()
        with _transaction() as conn:
            if conn.execute(select(_operations.c.id).where(
                    *_where(actor), _operations.c.request_key == request_key)).first():
                return None
            conn.execute(_operations.insert().values(
                id=operation, owner=actor.profile_uid, company=actor.company_space_id, mailbox=actor.mailbox_id,
                request_key=request_key, payload_hash=_hash(payload), payload=_json(payload),
                attribution=_json(asdict(actor)), state="running", executor=shared._process(), result=None,
                reservation_ids="[]", created_at=now, updated_at=now))
        return operation

    @contextmanager
    def running(self, actor, operation, source, documents):
        """Bind the paid dispatch and the mailbox write to this operation."""
        token = _active.set((self, actor, operation, [False], source, documents, None))
        try:
            yield
        finally:
            _active.reset(token)

    def note(self, actor, operation, notes) -> None:
        """Keep what a repeated key must show, before the write that could be interrupted."""
        with _transaction() as conn:
            where = (_operations.c.id == operation, *_where(actor))
            payload = json.loads(conn.execute(select(_operations.c.payload).where(*where)).scalar_one())
            conn.execute(update(_operations).where(*where).values(payload=_json({**payload, "notes": notes})))

    def finish(self, actor, operation, draft_id, body=None, *, replaced=None) -> None:
        result = {"draft_id": draft_id, "created": replaced is None, "replaced": replaced,
                  "mailbox_operation": "prepare:" + operation}
        if body is not None:
            result["body_sha256"] = hashlib.sha256(body.encode()).hexdigest()
        self._move(actor, operation, _FINISHED, result)

    def stop(self, actor, operation, stop: Refusal) -> None:
        """Record why the request ended. An uncertain write stays open, so the key can recover it."""
        if stop.open:
            self._move(actor, operation, "uncertain", None)
        else:
            self._move(actor, operation, _STOPPED, self._stopped(stop))

    def abandon(self, actor, operation, stop: Refusal) -> bool:
        """Close an operation whose engine is gone, unless it has reserved its mailbox write.

        A slow engine may still be alive. It reserves its write first and asks
        :meth:`check_open` afterwards, and both sides use the same database: either the
        receipt is found here, or the slow engine finds its row closed and writes nothing.
        """
        with _transaction() as conn:
            if conn.execute(select(RECEIPTS.c.id).where(
                    RECEIPTS.c.owner == actor.mailbox_address,
                    RECEIPTS.c.request_key == "prepare:" + operation)).first():
                return False
            return self._close(conn, actor, operation, _STOPPED, self._stopped(stop))

    def check_open(self, actor, operation) -> None:
        from zylch.storage.database import get_engine

        with get_engine().connect() as conn:
            row = conn.execute(select(_operations.c.state, _operations.c.result).where(
                _operations.c.id == operation, *_where(actor))).one_or_none()
        if row is None or row.state != "running" or row.result is not None:
            raise ReplyRefusal("operation_not_claimed_or_already_completed")

    @staticmethod
    def _stopped(stop) -> dict:
        return {"cause": stop.cause, "detail": stop.detail, "effect_certainty": stop.certainty}

    def _move(self, actor, operation, state, result) -> None:
        with _transaction() as conn:
            self._close(conn, actor, operation, state, result)

    @staticmethod
    def _close(conn, actor, operation, state, result) -> bool:
        return conn.execute(update(_operations).where(
            _operations.c.id == operation, *_where(actor), _operations.c.state.in_(("running", "uncertain")),
            _operations.c.result.is_(None),
        ).values(state=state, result=None if result is None else _json(result), updated_at=time.time())).rowcount == 1

    @staticmethod
    def elsewhere(row) -> bool:
        """Whether the engine process that ran this operation is gone, or another one."""
        return row["executor"] != shared._process()
