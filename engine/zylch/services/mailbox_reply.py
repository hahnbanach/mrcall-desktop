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


def _missing_source_hold(request_key, thread_key, source_email_id, source_message_id):
    return {"ok": True, "state": "mailbox_source_missing", "cause": "mailbox_source_missing",
            "mode": "draft", "request_key": request_key, "thread_key": thread_key,
            "source_email_id": source_email_id, "source_message_id": source_message_id,
            "missing_source_hold_version": 1, "effect_certainty": "not-dispatched",
            "review": {"reason": f"Source {source_message_id} is missing from the eligible source inventory."}}


def _outcome(operation, mode, missing_source_hold_version=None):
    identity = operation.pop("_missing_source_identity", None)
    if identity is not None and missing_source_hold_version == 1 and mode == "draft":
        return {**_missing_source_hold(operation["request_key"], **identity),
                "operation_id": operation["operation_id"], "generation_operation_id": operation["operation_id"],
                "result": operation["result"], "reservation_ids": operation["reservation_ids"]}
    result = operation.get("result") or {}
    ok = operation["state"] in {"completed", "needs_review", "answered", "draft_exists"}
    if (operation["state"] == "mailbox_source_missing" or result.get("state") == "mailbox_source_missing"
            or "missing_source_hold_version" in result
            or result.get("cause") == "mailbox_source_missing" and (ok or result.get("ok") is True)):
        raise ReplyRefusal("current_source_provenance_changed")
    return {**operation, "ok": ok, "mode": mode, **result, "generation_operation_id": operation["operation_id"]}


async def compose(owner, params, notify):
    from zylch.email import mailboxes
    from zylch.email.identity import colleague_addresses
    from zylch.email.mailbox_errors import MailboxProviderError, MailboxSourceMissing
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
    missing_source_hold_version = params.get("missing_source_hold_version")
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
    mailbox = MailboxDrafts(owner, missing_source_hold=missing_source_hold_version == 1)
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

    bound_source = None
    hosts = mailboxes.env_hosts() if missing_source_hold_version == 1 else {}
    bound_hosts = hosts.get("imap_host"), hosts.get("imap_port")

    def locked_target(conn):
        from sqlalchemy.orm import Session
        from zylch.storage.models import Email
        from zylch.utils.msgid import is_message_id
        from .task_assignment_types import identifier, thread

        identifier(source_id)
        primary = assignment_mail.primary_id(owner, connection=conn)
        if primary != box.id or not is_message_id(thread(root)):
            raise ReplyRefusal("exact_source_required")
        with Session(bind=conn) as session:
            target = (bound_source["message_id_header"] if bound_source is not None else
                      session.query(Email.message_id_header).filter(Email.owner_id == owner, Email.mailbox_id == primary,
                                                                   Email.id == source_id).scalar())
            if not is_message_id(thread(target)):
                raise ReplyRefusal("exact_source_required")
            rows = session.query(Email).filter(Email.owner_id == owner, Email.mailbox_id == primary,
                                               Email.message_id_header == target).limit(2).all()
            if (len(rows) != 1 or rows[0].id != source_id or rows[0].original_message_id or rows[0].pec_markers
                    or bound_source is not None and rows[0].to_dict() != bound_source):
                raise ReplyRefusal("exact_source_required")
        return target

    def check_absence(conn, target, proof, binding):
        from sqlalchemy.orm import Session
        from zylch.storage.models import Mailbox
        from zylch.email.imap_client import _resolve_host, IMAP_PRESETS
        from zylch.email.imap_mailbox import provider_binding

        if target != locked_target(conn):
            raise ReplyRefusal("exact_source_required")
        with Session(bind=conn) as session:
            locked_box = session.query(Mailbox).filter(Mailbox.id == box.id, Mailbox.owner_id == owner).one()
            hosts = mailboxes.env_hosts()
            host, port = _resolve_host(owner, hosts["imap_host"] or locked_box.imap_host,
                                       hosts["imap_port"] or locked_box.imap_port, IMAP_PRESETS, "imap", 993)
            if ((hosts["imap_host"], hosts["imap_port"]) != bound_hosts
                    or (locked_box.imap_host, locked_box.imap_port) != (box.imap_host, box.imap_port)
                    or binding != provider_binding(owner, box.id, host, port)):
                raise ReplyRefusal("exact_source_required")
        keys, authoritative, known = assignment_mail.component(native, root, connection=conn)
        members = [assignment_mail.row_identity(item) for item in known if item["id"] == source_id]
        if (members != [proof["source"]] or keys != proof["component_thread_keys"]
                or authoritative != proof["authoritative_thread_key"]):
            raise ReplyRefusal("exact_source_required")
        origin.checked_colleague_roster()

    async def context_reader(exact, versions, current):
        nonlocal bound_source
        await revalidate(current)
        if exact != {"thread_key": root, "source_email_id": source_id}:
            raise ReplyRefusal("exact_source_required")
        row = await asyncio.to_thread(source)
        if bound_source is None:
            bound_source = row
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
        admission = await _admit_operator_reply(owner, {"thread_id": root,
            "in_reply_to": row["message_id_header"],
            "references": list(dict.fromkeys([root, row["message_id_header"]]))}, notify)
        try:
            preflight = await asyncio.to_thread(mailbox.preflight, row)
        except MailboxSourceMissing as error:
            if missing_source_hold_version != 1 or row != bound_source:
                raise MailboxProviderError(error.reason) from None
            target, proof, binding = error.source_message_id, admission["_assignment"], error.binding
            await revalidate(actor)
            service.missing_source_observation = (target, lambda conn: check_absence(conn, target, proof, binding))
            raise ReplyRefusal("mailbox_source_missing") from error
        origin.checked_colleague_roster()
        if preflight["state"] != "eligible":
            raise ReplyRefusal("scheduled_" + preflight["state"])
        history = await asyncio.to_thread(store.get_thread_emails, owner, row["thread_id"])
        history = [item for item in history if item.get("mailbox_id") == box.id]
        return {"source": row, "instructions": docs, "correspondence": snapshot(history, actor, row["thread_id"])}

    service = ReplyOperations(revalidate=revalidate, context_reader=context_reader, mode=mode,
                              missing_source_hold_version=missing_source_hold_version)
    request = params.get("request_text") or "Answer the exact latest unanswered customer message using the current published instructions."
    async def recover_admitted(admitted):
        prior = admitted["payload"]
        if (prior["source"] != {"thread_key": root, "source_email_id": source_id}
                or prior["request"] != request or prior.get("mode", "draft") != mode
                or params.get("instruction_versions") is not None
                and prior["instructions"] != params["instruction_versions"]):
            raise ReplyRefusal("request_key_payload_conflict")
        result = await service.recover(actor_binding=actor, operation_id=admitted["id"], expected=(params["request_key"], prior))
        return _outcome(result, mode, missing_source_hold_version)

    async def preadmission_outcome(value):
        if missing_source_hold_version == 1:
            if service.missing_source_observation is not None:
                admitted = await asyncio.to_thread(service.admitted_request, actor, params["request_key"])
            else:
                admitted = await asyncio.to_thread(service.admitted_request, actor, params["request_key"], locked_target)
            if admitted is not None:
                return await recover_admitted(admitted)
        return value

    admitted = await asyncio.to_thread(service.admitted_request, actor, params["request_key"])
    if admitted is not None:
        return await recover_admitted(admitted)
    if params.get("recover_only") is True:
        raise ReplyRefusal("reply_operation_not_found")
    roster = colleague_addresses()
    supplied_digest = params.get("colleague_roster_sha256")
    actual_digest = hashlib.sha256(json.dumps(sorted(roster), separators=(",", ":"), ensure_ascii=True).encode("utf-8")).hexdigest()

    def roster_refusal():
        return {"ok": False, "state": "refused", "cause": "colleague_roster_mismatch",
                "request_key": params["request_key"], "effect_certainty": "not-dispatched"}

    if supplied_digest is not None and supplied_digest != actual_digest:
        return await preadmission_outcome(roster_refusal())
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
            if (cause == "mailbox_source_missing" and isinstance(error.__cause__, MailboxSourceMissing)
                    and service.missing_source_observation is not None):
                return await preadmission_outcome(_missing_source_hold(params["request_key"], root, source_id,
                                                                       error.__cause__.source_message_id))
            if cause == "colleague_roster_mismatch":
                return await preadmission_outcome(roster_refusal())
            if cause == "scheduled_reply_to_review":
                return await preadmission_outcome({"ok": True, "state": "needs_review", "cause": "reply_to_requires_review",
                        "review": {"reason": "The customer asks for a reply at another address."},
                        "request_key": params["request_key"], "effect_certainty": "not-dispatched"})
            if cause.startswith("scheduled_"):
                return await preadmission_outcome({"ok": True, "state": cause.removeprefix("scheduled_"),
                        "request_key": params["request_key"], "effect_certainty": "not-dispatched"})
            raise
    return _outcome(result, mode, missing_source_hold_version)
