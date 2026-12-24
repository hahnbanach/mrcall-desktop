"""The person's mode of ``ReplyOperations``: one row makes one request key repeatable.

The row, its paid-dispatch reservation and the checks under the company writer
are the shared ones. A person's reply never compares the other mail of the
thread, and text they wrote themselves reads no instructions.
"""

from __future__ import annotations

import hashlib
import json
import time
from contextlib import contextmanager
from dataclasses import asdict
from uuid import uuid4

from sqlalchemy import select, update

from . import operator_reply_operations as shared
from .operator_reply_operations import ReplyOperations, _active, _hash, _json, _operations, _transaction, _where
from .person_reply_request import fingerprint
from .person_reply_result import Refusal

_FINISHED = "completed"
_STOPPED = "failed_before_dispatch"


class PersonOperations(ReplyOperations):
    def __init__(self, revalidate):
        super().__init__(revalidate=revalidate, context_reader=lambda *_: None)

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
                or prior["source"]["thread_key"] != ask.thread
                or ask.source_id not in (None, prior["source"]["source_email_id"])
                or prior.get("arguments", fingerprint()) != ask.arguments
                or ask.versions is not None and ask.versions != prior["instructions"]):
            raise Refusal("request_key_conflict", "request_key_payload_conflict")
        return row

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
        if stop.state == "uncertain":
            self._move(actor, operation, "uncertain", None)
        else:
            self._move(actor, operation, _STOPPED, {
                "cause": stop.cause, "detail": stop.detail, "effect_certainty": stop.certainty})

    def _move(self, actor, operation, state, result) -> None:
        with _transaction() as conn:
            conn.execute(update(_operations).where(
                _operations.c.id == operation, *_where(actor), _operations.c.state.in_(("running", "uncertain")),
                _operations.c.result.is_(None),
            ).values(state=state, result=None if result is None else _json(result), updated_at=time.time()))

    @staticmethod
    def elsewhere(row) -> bool:
        """Whether the engine process that ran this operation is gone, or another one."""
        return row["executor"] != shared._process()
