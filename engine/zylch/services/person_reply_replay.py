"""The stored outcome of a request key a person repeats. Nothing is generated or written again."""

from __future__ import annotations

import logging
import time

from . import person_drafts
from . import person_reply_result as outcome
from .person_reply_result import Refusal, contract_cause, internal_name, uncertain

logger = logging.getLogger(__name__)

# An operation of another engine process without a mailbox receipt is taken for lost after this
# time. If that engine was only slow, it finds its row closed and writes nothing.
LOST_AFTER = 900


def replay(reply, row) -> dict:
    from . import person_reply_context as context

    payload, saved = row["payload"], row["result"] or {}
    notes, source = payload.get("notes") or {}, payload["context"]["source"]
    result = reply.result
    result.update(operation_id=row["id"], source=context.named(source),
                  **{key: notes[key] for key in ("omitted", "review", "warnings") if notes.get(key) is not None})
    if row["state"] == "needs_review":
        # Stored by an engine that could answer a person without a text.
        result["review"] = {key: saved.get(key) for key in ("reason", "missing_facts")}
        raise Refusal("generation_unusable", "needs_review")
    if row["state"] in {"running", "uncertain"}:
        return _recovered(reply, row, notes)
    if not saved.get("draft_id"):
        raise _stopped(reply, saved, source)
    return _completed(reply, saved, source)


def _stopped(reply, saved, source) -> Refusal:
    cause = contract_cause(saved.get("cause"))
    fields = {}
    if cause == "effect_unconfirmed":
        # It waited for another operation and wrote nothing. Its text is gone, so when that
        # operation has ended the person asks again.
        held = reply.held(person_drafts.read(reply.service), _target(source))
        return held or Refusal("draft_not_saved", saved.get("detail"))
    if cause == "draft_exists":
        fields["existing_draft"] = person_drafts.read(reply.service).answering(_target(source))
    return Refusal(cause, saved.get("detail") or saved.get("cause"), **fields)


def _target(source) -> str:
    from .person_request import reply_target

    return reply_target(source)


def _completed(reply, saved, source) -> dict:
    """The draft as it is now: the person may have edited, sent or deleted it."""
    from . import person_reply_context as context

    draft_id = saved["draft_id"]
    try:
        drafts = person_drafts.read(reply.service)
        value = drafts.values.get(draft_id)
    except Refusal as stop:
        raise Refusal(stop.cause, stop.detail, state="uncertain", certainty="unknown") from stop
    reply.result["warnings"] += [warning for warning in drafts.warnings() if warning not in reply.result["warnings"]]
    if value is not None:
        if not value["headers"]:
            raise Refusal("drafts_unreadable", "named_draft_headers_unreadable", state="uncertain", certainty="unknown")
        current = person_drafts.outline(reply.owner, value)
        reply.result.update(to=current["to"], cc=current["cc"], subject=current["subject"],
                            bcc=person_drafts.people(value["headers"], "Bcc"))
    reply.result["newer_messages"] = context.newer(
        [row for row in reply.thread() if row["id"] != source["id"]], source, reply.ours(source))
    return outcome.completed(reply.result, draft_id, created=saved.get("created", True),
                             replaced=saved.get("replaced"), exists=value is not None)


def _recovered(reply, row, notes) -> dict:
    """An operation without an outcome: its mailbox receipt says what happened."""
    key, source = "prepare:" + row["id"], row["payload"]["context"]["source"]
    receipt = reply.service.operation(key)
    if receipt is None:
        if not reply.operations.elsewhere(row):
            raise uncertain("reply_operation_in_progress", certainty="unknown")
        if time.time() - row["updated_at"] < LOST_AFTER:
            raise uncertain("reply_operation_without_mailbox_receipt", certainty="unknown")
        stop = Refusal("draft_not_saved", "reply_operation_without_mailbox_receipt")
        if not reply.operations.abandon(reply.actor, row["id"], stop):
            raise uncertain("reply_operation_in_progress", certainty="unknown")
        raise stop
    if receipt["stage"] in {"dispatch_possible", "unconfirmed", "completed"}:
        try:
            recovered = reply.service.recover(key)
        except Exception as error:
            raise uncertain(internal_name(error)) from error
        if recovered.get("ok") and recovered.get("draft"):
            saved = {"draft_id": recovered["draft"]["id"], "created": receipt["kind"] == "create",
                     "replaced": notes.get("replaces")}
            reply.operations.finish(reply.actor, row["id"], saved["draft_id"], replaced=saved["replaced"])
            return _completed(reply, saved, source)
        if receipt["stage"] == "completed" and receipt["draft_id"]:  # Saved, then sent, moved or deleted.
            saved = {"draft_id": receipt["draft_id"], "created": receipt["kind"] == "create",
                     "replaced": notes.get("replaces")}
            reply.operations.finish(reply.actor, row["id"], saved["draft_id"], replaced=saved["replaced"])
            return _completed(reply, saved, source)
    if receipt["stage"] in {"reserved", "dispatch_possible", "unconfirmed"}:
        if not person_drafts.settle(reply.service, receipt, person_drafts.read(reply.service)):
            raise uncertain("mailbox_operation_reserved" if receipt["stage"] == "reserved"
                            else f"draft_{'creation' if receipt['kind'] == 'create' else 'update'}_unconfirmed")
    raise _close(reply, row, (reply.service.operation(key)["result"] or {}).get("cause") or "draft_not_saved")


def _close(reply, row, detail) -> Refusal:
    """The write never reached Drafts, and it cannot any more: the person may ask again."""
    stop = Refusal("draft_not_saved", detail)
    reply.operations.stop(reply.actor, row["id"], stop)
    return stop
