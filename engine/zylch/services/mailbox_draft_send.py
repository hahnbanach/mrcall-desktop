"""Single SMTP dispatch, exact Sent reconciliation and recoverable draft retirement."""

from datetime import timezone
from email.utils import getaddresses, parsedate_to_datetime

from zylch.utils.msgid import threading_policy
from .mailbox_draft_mime import MailboxDraftError, build, native_id, parse, sending_raw


def confirm(service, receipt, *, retire=False):
    """Observe Sent; only an explicit original send may finish its cleanup."""
    if receipt["stage"] in {"reserved", "not_dispatched"}:
        return receipt["result"] or service._outcome(receipt, cause="send_not_dispatched")
    metadata = {name: receipt["result"][name] for name in ("draft_identity", "draft_cleanup")
                if name in (receipt.get("result") or {})}
    try:
        with service.provider() as client:
            matches = client.sent(receipt["message_id"])
            if len(matches) != 1:
                raise MailboxDraftError("sent_not_yet_confirmed" if not matches else "sent_identity_ambiguous")
            result = service._outcome(receipt, ok=True, state="sent", sent={
                "id": matches[0]["message_id"], "message_id": receipt["message_id"],
            }, **metadata)
            identity = metadata.get("draft_identity")
            # Imported legacy sends never had an IMAP draft to retire. The
            # original generated Message-ID remains their only delivery claim.
            if receipt["kind"] != "send" or not isinstance(identity, dict):
                service.operations.advance(receipt, None, "completed", result=result)
                return result
            cleanup = metadata.get("draft_cleanup") or {}
            if cleanup.get("state") == "completed":
                service.operations.advance(receipt, None, "completed", result=result)
                return result
            result.update(ok=False, cause="draft_retirement_unconfirmed", effect_certainty="verified",
                          draft_cleanup={"state": "pending"})
            receipt = service.operations.advance(receipt, None, "completed", result=result)
            if not retire:
                return result
            try:
                proof = client.retire_sent_draft(native_id(service.owner, receipt["target"]),
                                                  expected_identity=identity)
                if not proof.get("ok"):
                    raise MailboxDraftError("draft_retirement_unconfirmed")
            except Exception as error:
                result["retirement_cause"] = service._cause(error)
                service.operations.advance(receipt, None, "completed", result=result)
                return result
            result.update(ok=True, draft_cleanup={"state": "completed", "proof": proof})
            result.pop("cause", None)
            result.pop("retirement_cause", None)
            service.operations.advance(receipt, None, "completed", result=result)
            return result
    except Exception as error:
        result = service._outcome(receipt, state="unconfirmed", cause=service._cause(error), **metadata)
        if receipt["stage"] == "dispatch_possible":
            service.operations.advance(receipt, None, "unconfirmed", result=result)
        return result


def send_status(service, draft_id, request_key):
    """Read an existing send operation; absence cannot admit a provider mutation."""
    native_id(service.owner, draft_id)
    previous = service.operation(request_key)
    if previous is not None:
        if previous["kind"] != "send" or previous["target"] != draft_id:
            raise MailboxDraftError("request_key_payload_conflict")
    if previous is None:
        return {"ok": False, "state": "not_found", "cause": "named_send_operation_not_found",
                "draft_id": draft_id, "request_key": request_key, "effect_certainty": "not-dispatched"}
    return confirm(service, previous)


def send(service, draft_id, request_key):
    from .operator_reply_origin import is_scheduled
    if is_scheduled():
        raise MailboxDraftError("scheduled_existing_draft_preserved", draft_id=draft_id)
    identifier = native_id(service.owner, draft_id)
    previous = service.operation(request_key)
    if previous is not None:
        if previous["kind"] != "send" or previous["target"] != draft_id:
            raise MailboxDraftError("request_key_payload_conflict")
        service._updates_safe(draft_id)
        return confirm(service, previous, retire=True)
    previous = service.operations.for_draft(service.owner, draft_id)
    if previous is not None:
        previous = service._bind_recovery(request_key, previous, draft_id)
        service._updates_safe(draft_id)
        return confirm(service, previous, retire=True)
    service._updates_safe(draft_id)
    # The current exact IMAP message is read before claiming the operation so
    # every send path shares the exact RFC inbound identity in its durable fence.
    with service.provider() as client:
        current = client.get_draft(identifier)
    if current is None:
        previous = service.operations.for_draft(service.owner, draft_id)
        if previous is not None:
            previous = service._bind_recovery(request_key, previous, draft_id)
            return confirm(service, previous, retire=True)
        provenance = service.operations.provenance(service.owner, draft_id)
        receipt, token = service._reserve(request_key, "send", draft_id,
                                          provenance["source"] if provenance else "", [draft_id])
        if token is None:
            return confirm(service, receipt, retire=True)
        return service._failure(receipt, token, MailboxDraftError("named_draft_not_found"), dispatched=False)
    draft = service.present(current)
    receipt, token = service._reserve(request_key, "send", draft_id,
                                      draft.get("in_reply_to") or "", [draft_id])
    if token is None:
        return confirm(service, receipt, retire=True)
    dispatched = False
    try:
        with service.provider() as client:
            current = client.get_draft(identifier)
            if current is None:
                raise MailboxDraftError("named_draft_not_found", draft_id=draft_id)
            draft = service.present(current)
            if (draft.get("in_reply_to") or "") != receipt["source"]:
                raise MailboxDraftError("draft_source_changed_before_send")
            raw = sending_raw(service.owner, current["raw"], receipt["message_id"])
            identity = service.identity(current)
            receipt = service.operations.advance(receipt, token, "dispatch_possible",
                result=service._outcome(receipt, state="unconfirmed", draft_identity=identity,
                                       draft_cleanup={"state": "pending"}))
            with service._policy(draft, client=client):
                # SMTP does not consume a draft. The exact snapshot is checked
                # again by the transport; retirement follows Sent proof only.
                dispatched = True
                client.send_draft(identifier, raw, expected_identity=identity)
        return confirm(service, receipt, retire=True)
    except Exception as error:
        result = service._failure(receipt, token, error, dispatched=dispatched)
        return confirm(service, service.operation(receipt["request_key"]), retire=True) if dispatched and not getattr(error, "non_dispatch", False) else result


def send_message(service, to, subject, body, *, request_key, cc=None, bcc=None,
                 in_reply_to=None, references=None, thread_id=None, source_id=None,
                 body_format="plain", **kwargs):
    if kwargs.get("attachment_paths"):
        raise MailboxDraftError("draft_attachments_not_supported")
    fields = dict(to=to, subject=subject, body=body, cc=cc, bcc=bcc,
                  in_reply_to=in_reply_to, references=references, thread_id=thread_id,
                  source_id=source_id, body_format=body_format)
    receipt, token = service._reserve(request_key, "send_message", thread_id or "",
                                      in_reply_to or source_id or "", fields)
    if token is None:
        return confirm(service, receipt)
    dispatched = False
    try:
        raw = build(service.owner, message_id=receipt["message_id"], **fields)
        msg = parse(raw)
        from .operator_reply_origin import is_scheduled
        if is_scheduled():
            msg["Auto-Submitted"] = "auto-replied"
        raw = sending_raw(service.owner, msg.as_bytes(policy=threading_policy(msg.policy)), receipt["message_id"])
        with service.provider() as client:
            if in_reply_to:
                existing = service.existing_for_source(in_reply_to, thread_id)
                if existing:
                    result = service._outcome(receipt, state="draft_exists",
                                               cause="existing_draft_preserved",
                                               draft_id=existing[0]["id"])
                    service.operations.advance(receipt, token, "not_dispatched", result=result)
                    return result
            receipt = service.operations.advance(receipt, token, "dispatch_possible")
            with service._policy(fields, client=client):
                dispatched = True
                client.send_message(raw)
        return confirm(service, receipt)
    except Exception as error:
        result = service._failure(receipt, token, error, dispatched=dispatched)
        return confirm(service, service.operation(receipt["request_key"])) if dispatched and not getattr(error, "non_dispatch", False) else result


def _date(message):
    try:
        result = parsedate_to_datetime(str(message.get("Date") or ""))
    except (ValueError, TypeError, IndexError, OverflowError):
        raise MailboxDraftError("conversation_date_unavailable") from None
    if result is None:
        raise MailboxDraftError("conversation_date_unavailable")
    return result.replace(tzinfo=result.tzinfo or timezone.utc).astimezone(timezone.utc)


def answered(service, source, *, client=None):
    """Observe current Sent in the mailbox conversation before composing.

    Company-member answers outside this mailbox still pass through the existing
    assignment projection, which owns trusted member identity and coverage.
    """
    from .operator_reply_origin import checked_colleague_roster
    from zylch.email.mailbox_errors import MailboxProviderError, MailboxSourceMissing
    from zylch.email.imap_absence import observe_absence
    checked_colleague_roster()
    target = source.get("message_id_header") or source.get("in_reply_to")
    if not target:
        raise MailboxDraftError("exact_source_headers_required")
    if client is not None:
        try:
            values = client.conversation(target)
        except MailboxSourceMissing as error:
            raise MailboxProviderError(error.reason) from None
    else:
        missing = None
        with observe_absence(service.missing_source_hold), service.provider() as client:
            try:
                values = client.conversation(target)
            except MailboxSourceMissing as error:
                if not service.missing_source_hold:
                    raise MailboxProviderError(error.reason) from None
                client.require_clean_close()
                missing = error
        if missing is not None:
            raise missing
    colleagues = checked_colleague_roster()
    messages = [(value, parse(value["raw"])) for value in values]
    selected = []
    for value, msg in messages:
        headers = msg.get_all("Message-ID", [])
        # Match the provider's singleton-header normalization on full MIME too.
        if (len(headers) == 1 and not getattr(headers[0], "defects", [])
                and str(headers[0]).strip() == target):
            selected.append((value, msg))
    if len(selected) != 1:
        raise MailboxDraftError("mailbox_source_unavailable")
    if "reply_to" in source and source["reply_to"] is None:
        from zylch.email.identity import declared_aliases, mailbox_addresses
        from .person_request import addresses, reply_recipients
        from .operator_reply_operations import ReplyRefusal

        observed = {**source, "reply_to": ", ".join(str(value) for name, value in selected[0][1].raw_items()
                                                    if name.lower() == "reply-to")}
        own = declared_aliases() | mailbox_addresses(service.owner, include_removed=True) | {service.owner}
        if reply_recipients(observed, own) != addresses(source):
            raise ReplyRefusal("scheduled_reply_to_review")
    from zylch.utils.auto_reply_detector import detect_auto_reply
    from zylch.utils.msgid import read_identifiers

    observed_source = selected[0][1]
    customer = [address.lower() for _, address in getaddresses(observed_source.get_all("From", []))] if colleagues else []
    source_refs = read_identifiers(observed_source.get("References")) if colleagues else []
    source_reply = read_identifiers(observed_source.get("In-Reply-To")) if colleagues else []
    root = (source_refs or source_reply or [target])[0]
    source_ancestry_clear = (len(source_reply) <= 1 and len(observed_source.get_all("References", [])) <= 1
                             and len(observed_source.get_all("In-Reply-To", [])) <= 1
                             and target not in source_refs + source_reply and len(set(source_refs)) == len(source_refs)
                             and (not source_refs or not source_reply or source_refs[-1:] == source_reply))
    source_date = _date(observed_source)
    colleague_answers, customer_is_latest = [], True
    newer_sent = []
    newer_inbound = []
    for value, msg in messages:
        labels = set(value.get("labels") or [])
        if labels & {"DRAFT", "TRASH", "SPAM"}:
            continue
        sender = [address.lower() for _, address in getaddresses([str(msg.get("From") or "")])]
        when = _date(msg)
        if (colleagues and msg is not observed_source and when >= source_date
                and any(a.lower() in customer for _, a in getaddresses(msg.get_all("From", [])))):
            customer_is_latest = False
        if len(sender) == 1 and sender[0] in colleagues:
            refs = read_identifiers(msg.get("References"))
            if (len(customer) == 1 and customer[0] and len(observed_source.get_all("From", [])) == 1
                    and len(msg.get_all("From", [])) == 1 and len(msg.get_all("Message-ID", [])) == 1
                    and len(read_identifiers(msg.get("Message-ID"))) == 1 and read_identifiers(msg.get("Message-ID")) != [target]
                    and len(msg.get_all("In-Reply-To", [])) == 1 and read_identifiers(msg.get("In-Reply-To")) == [target]
                    and len(msg.get_all("References", [])) <= 1
                    and ((not msg.get("References") and target == root) or (refs and refs[0] == root and refs[-1] == target))
                    and not {flag.lower() for flag in value.get("flags") or []} & {"\\draft", "\\deleted"}
                    and all(str(v).strip().lower() == "no" for v in msg.get_all("Auto-Submitted", []))
                    and not detect_auto_reply(dict(msg.items()), sender[0])
                    and customer[0] in {a.lower() for _, a in getaddresses(msg.get_all("To", []) + msg.get_all("Cc", []))}):
                colleague_answers.append(when)
            continue
        if "SENT" in labels and when >= source_date:
            newer_sent.append((when, value))
        elif sender != [service.owner] and when > source_date:
            newer_inbound.append(when)
    if source_ancestry_clear and customer_is_latest and colleague_answers and max(colleague_answers) > source_date:
        return True
    if not newer_sent:
        return False
    latest = max(when for when, _ in newer_sent)
    return not any(when > latest for when in newer_inbound)
