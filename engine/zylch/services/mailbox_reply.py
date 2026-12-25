"""The one entry of ``drafts.compose_reply``: a person's draft, or one bounded scheduled reply.

A request without a scheduled origin belongs to ``person_reply``. What follows
here is the unattended operator's operation: a mailbox draft or a direct
confirmed send, with every hold and correspondence check.
"""
import asyncio
import base64
import hashlib
import json

from .operator_reply_operations import ActorBinding, ReplyOperations, ReplyRefusal
from . import operator_reply_origin as origin


def _outcome(operation, mode):
    return {**operation, "ok": operation["state"] in {"completed", "needs_review", "answered", "draft_exists"}, "mode": mode,
            **(operation.get("result") or {}), "generation_operation_id": operation["operation_id"]}


async def compose(owner, params, notify):
    from zylch.email import mailboxes
    from zylch.email.identity import colleague_addresses
    from zylch.storage.storage import Storage
    from . import task_assignment_evidence as evidence
    from . import task_assignment_identity as identity
    from . import task_assignment_mail as assignment_mail
    from . import operator_instructions
    from . import person_reply
    from .person_reply_request import PERSON_ONLY, invalid, validate_types
    from .operator_reply_context import snapshot
    from .mailbox_drafts import MailboxDrafts
    from .request_policy import assert_tool_allowed

    validate_types(params)
    mode = params.get("mode", "draft")
    if not origin.validate(params):
        if mode == "send":
            raise invalid("scheduled_direct_send_required")
        # A person's request has its own flow, checks and result.
        return await person_reply.compose(owner, params)
    assert_tool_allowed("create_draft" if mode == "draft" else "send_draft")
    refused = [name for name in PERSON_ONLY if name in params]
    if refused:
        raise invalid(f"a scheduled request cannot carry {', '.join(refused)}")
    if not isinstance(params.get("source_email_id"), str) or not params["source_email_id"].strip():
        raise invalid("source_email_id is required")
    native, space, _ = await asyncio.to_thread(evidence.admission)
    box = await asyncio.to_thread(mailboxes.primary, owner)
    if native.mailbox != owner or box is None or box.address != owner or box.removed_at is not None:
        raise ReplyRefusal("exact_owner_mailbox_required")
    actor = ActorBinding(native.uid, native.uid, space, box.id, owner, "scheduled", "native-owner")
    root, source_id = params["thread_key"], params["source_email_id"]
    mailbox = MailboxDrafts(owner)
    store = Storage.get_instance()

    def source():
        row = store.get_email_by_supabase_id(owner, source_id)
        if (not isinstance(row, dict) or mode != "draft" and row.get("thread_id") != root
                or row.get("mailbox_id") != box.id or not row.get("message_id_header")
                or row.get("original_message_id") or row.get("pec_markers")
                or (row.get("from_email") or "").strip().lower() in origin.checked_colleague_roster()):
            raise ReplyRefusal("exact_source_required")
        return row

    def documents():
        rows = operator_instructions.documents(owner)
        if len(rows) != 2:
            raise ReplyRefusal("published_identity_and_procedures_required")
        return [{"path": row["path"], "revision": row["revision"], "sha256": row["sha256"],
                 "text": base64.b64decode(row["content_base64"], validate=True).decode("utf-8")}
                for row in rows]

    async def revalidate(current):
        await asyncio.to_thread(identity.recheck, native, space)
        if current != actor:
            raise ReplyRefusal("profile_binding_changed")

    async def context_reader(exact, versions, current):
        await revalidate(current)
        if exact != {"thread_key": root, "source_email_id": source_id}:
            raise ReplyRefusal("exact_source_required")
        row = await asyncio.to_thread(source)
        docs = await asyncio.to_thread(documents)
        expected = [{key: doc[key] for key in ("path", "revision", "sha256")} for doc in docs]
        if sorted(versions, key=lambda doc: doc["path"]) != sorted(expected, key=lambda doc: doc["path"]):
            raise ReplyRefusal("current_instruction_versions_required")
        from .person_request import reply_recipients, addresses
        from zylch.email.identity import user_addresses, mailbox_addresses
        own = user_addresses(owner) | mailbox_addresses(owner, include_removed=True) | {owner}
        if reply_recipients(row, own) != addresses(row):
            raise ReplyRefusal("scheduled_reply_to_review")
        from zylch.rpc.methods import _admit_operator_reply
        await _admit_operator_reply(owner, {"thread_id": root,
            "in_reply_to": row["message_id_header"],
            "references": list(dict.fromkeys([root, row["message_id_header"]]))}, notify)
        preflight = await asyncio.to_thread(mailbox.preflight, row)
        origin.checked_colleague_roster()
        if preflight["state"] != "eligible":
            raise ReplyRefusal("scheduled_" + preflight["state"])
        history = await asyncio.to_thread(store.get_thread_emails, owner, row["thread_id"])
        history = [item for item in history if item.get("mailbox_id") == box.id]
        return {"source": row, "instructions": docs, "correspondence": snapshot(history, actor, row["thread_id"])}

    service = ReplyOperations(revalidate=revalidate, context_reader=context_reader, mode=mode)
    request = params.get("request_text") or "Answer the exact latest unanswered customer message using the current published instructions."
    admitted = await asyncio.to_thread(service.admitted_request, actor, params["request_key"])
    if admitted is not None:
        prior = admitted["payload"]
        if (prior["source"] != {"thread_key": root, "source_email_id": source_id}
                or prior["request"] != request or prior.get("mode", "draft") != mode
                or params.get("instruction_versions") is not None
                and prior["instructions"] != params["instruction_versions"]):
            raise ReplyRefusal("request_key_payload_conflict")
        result = await service.recover(actor_binding=actor, operation_id=admitted["id"])
        return _outcome(result, mode)
    if params.get("recover_only") is True:
        raise ReplyRefusal("reply_operation_not_found")
    roster = colleague_addresses()
    supplied_digest = params.get("colleague_roster_sha256")
    actual_digest = hashlib.sha256(json.dumps(sorted(roster), separators=(",", ":"), ensure_ascii=True).encode("utf-8")).hexdigest()

    def roster_refusal():
        return {"ok": False, "state": "refused", "cause": "colleague_roster_mismatch",
                "request_key": params["request_key"], "effect_certainty": "not-dispatched"}

    if supplied_digest is not None and supplied_digest != actual_digest:
        return roster_refusal()
    docs = await asyncio.to_thread(documents)
    versions = params.get("instruction_versions")
    if versions is None:
        versions = [{key: doc[key] for key in ("path", "revision", "sha256")} for doc in docs]
    if not isinstance(versions, list):
        raise ValueError("instruction_versions must be an array")
    pinned_roster = roster if supplied_digest is not None or roster else None
    with origin.scope(lambda *args: None, colleague_roster=pinned_roster), assignment_mail.copy_scope(mode == "draft"):
        try:
            await asyncio.to_thread(source)
            result = await service.prepare(params["request_key"],
                {"thread_key": root, "source_email_id": source_id}, versions, request, actor)
        except ReplyRefusal as error:
            cause = str(error)
            if cause == "colleague_roster_mismatch":
                return roster_refusal()
            if cause == "scheduled_reply_to_review":
                return {"ok": True, "state": "needs_review", "cause": "reply_to_requires_review",
                        "review": {"reason": "The customer asks for a reply at another address."},
                        "request_key": params["request_key"], "effect_certainty": "not-dispatched"}
            if cause.startswith("scheduled_"):
                return {"ok": True, "state": cause.removeprefix("scheduled_"),
                        "request_key": params["request_key"], "effect_certainty": "not-dispatched"}
            raise
    return _outcome(result, mode)
