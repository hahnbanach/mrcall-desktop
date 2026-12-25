"""What a person's reply request returns: one shape, and a closed list of causes.

The kernel words each cause and its next step, so a cause is part of the
interface and an internal name is not. ``detail`` always carries the internal
name. A name nobody mapped becomes ``generation_unusable`` while nothing has
been written, and ``effect_unconfirmed`` once a write may have happened.
"""

from __future__ import annotations

import traceback

from .mailbox_draft_mime import MailboxDraftError
from .operator_reply_operations import ReplyRefusal
from .task_assignment_types import AssignmentError

# The causes the engine names. ``engine_unreachable`` and ``engine_too_old`` are the kernel's.
CONTRACT = frozenset({
    "source_unknown", "source_changed", "source_own_address", "source_sender_unusable", "no_answerable_mail",
    "certified_receipt", "certified_original_unavailable", "draft_exists", "named_draft_gone",
    "named_draft_answers_another_mail", "named_draft_has_attachments", "drafts_unreadable", "text_empty",
    "text_too_large", "request_too_large", "cc_invalid", "instructions_missing", "instructions_changed",
    "budget_reached", "provider_error", "generation_cut_off", "generation_unusable", "draft_not_saved",
    "effect_unconfirmed", "request_key_conflict", "profile_mismatch",
})

# Causes that offer the other mails of the thread.
SOURCE_CAUSES = frozenset({
    "source_unknown", "source_changed", "source_own_address", "source_sender_unusable", "no_answerable_mail",
    "certified_receipt", "certified_original_unavailable",
})

# Internal name -> cause of the contract.
CAUSES = {
    **{name: "source_unknown" for name in (
        "exact_source_required", "exact_source_headers_required", "source_mailbox_mismatch")},
    **{name: "source_changed" for name in (
        "source_changed_before_mailbox_effect", "exact_source_changed_before_private_write",
        "Person request source changed before mailbox effect",
        "Person request must retain the exact requested source",
        # A person's reply never compares the other mail of the thread; the names stay readable.
        "authorized_context_changed", "correspondence_changed_before_private_commit",
        "correspondence_changed_before_mailbox_effect", "native_review_source_scope_held")},
    "one_external_source_sender_required": "source_sender_unusable",
    "scheduled_draft_exists": "draft_exists",
    **{name: "named_draft_gone" for name in (
        "named_draft_not_found", "draft_mailbox_mismatch", "invalid_native_draft_id",
        "imap_uidvalidity_or_folder_changed", "draft_no_longer_available")},
    "draft_source_changed_before_update": "named_draft_answers_another_mail",
    "draft_attachments_not_supported": "named_draft_has_attachments",
    "bounded_request_required": "request_too_large",
    "invalid_recipients": "cc_invalid",
    **{name: "instructions_missing" for name in (
        "published_identity_and_procedures_required", "bounded_published_instruction_bundle_required",
        "instruction_content_integrity", "instruction_revision_identity_required", "duplicate_instruction_path",
        "locked_company_instruction_accessor_required")},
    **{name: "instructions_changed" for name in (
        "current_instruction_versions_required", "instructions_changed_before_private_commit",
        "instructions_changed_before_mailbox_effect")},
    "reply_generation_budget_or_provider_refusal": "budget_reached",
    "reply_generation_provider_error": "provider_error",
    **{name: "generation_unusable" for name in (
        "structured_draft_required", "structured_reply_decision_required", "incomplete_or_tool_generation_refused",
        "generation_response_too_large", "bounded_plain_draft_body_required", "bounded_internal_review_required",
        "review_reason_not_string", "review_reason_blank", "review_reason_invalid_utf8", "review_reason_too_large",
        "review_missing_facts_not_array", "review_missing_facts_too_many", "review_fact_not_string",
        "review_fact_blank", "review_fact_invalid_utf8", "review_fact_too_large", "one_paid_dispatch_per_operation",
        "reservation_operation_mismatch", "reply_generation_has_no_external_tools", "reply_generation_failed",
        "reply_operation_cancelled", "needs_review",
        # Limits and holds of the scheduled and MCP routes, which a person's reply does not have.
        "scheduled_answered", "colleague_roster_mismatch", "reply_context_check_failed", "reply_review_recording_failed",
        "exact_authorized_context_required", "generation_context_too_large",
        "bounded_thread_correspondence_required", "exact_ordinary_thread_correspondence_required")},
    **{name: "draft_not_saved" for name in (
        "imap_append_refused", "imap_message_id_already_exists", "mailbox_provider_unavailable",
        "mailbox_connection_unavailable", "draft_update_not_dispatched",
        "reply_addressing_failed")},
    **{name: "effect_unconfirmed" for name in (
        "draft_creation_unconfirmed", "draft_update_unconfirmed", "legacy_send_unconfirmed",
        "source_create_unconfirmed", "source_update_unconfirmed", "source_send_unconfirmed",
        "source_operation_unconfirmed", "draft_send_operation_unconfirmed", "draft_update_operation_unconfirmed",
        "mailbox_operation_reserved", "reply_operation_without_mailbox_receipt", "reply_operation_in_progress",
        "operation_not_claimed_or_already_completed")},
    **{name: "request_key_conflict" for name in (
        "request_key_payload_conflict", "stable_request_key_required", "reply_operation_not_found")},
    **{name: "profile_mismatch" for name in (
        "exact_owner_mailbox_required", "exact_authorized_mailbox_required", "profile_binding_changed",
        "current_profile_mismatch", "native_review_profile_mismatch", "locked_instruction_company_mismatch",
        "current_source_provenance_changed", "current_instruction_provenance_changed", "mailbox_reply_owner_changed",
        "trusted_actor_binding_required", "Profile identity changed or expired")},
}

# Refusals of a write because of an earlier operation on the same mail or draft.
OTHERS = frozenset({
    "legacy_send_unconfirmed", "source_create_unconfirmed", "source_update_unconfirmed", "source_send_unconfirmed",
    "source_operation_unconfirmed", "draft_send_operation_unconfirmed", "draft_update_operation_unconfirmed"})


class Refusal(Exception):
    """The request stops here, with a cause of the contract and what the person needs to go on.

    ``state`` and ``certainty`` differ from their defaults only when a write
    may have happened. ``fields`` go into the result as they are.
    """

    def __init__(self, cause, detail=None, *, state="refused", certainty="not-dispatched", **fields):
        super().__init__(cause)
        self.cause, self.detail = cause, detail or cause
        self.state, self.certainty, self.fields = state, certainty, fields

    @property
    def open(self) -> bool:
        """Whether this request's own write may have happened. Waiting for another operation writes nothing."""
        return self.state == "uncertain" and "operation_id" not in self.fields


def uncertain(detail, *, certainty="unconfirmed", **fields) -> Refusal:
    return Refusal("effect_unconfirmed", detail, state="uncertain", certainty=certainty, **fields)


def waiting(receipt, *, named=None, **fields) -> Refusal:
    """This request wrote nothing: an earlier operation on the same mail, or on the draft ``named``,
    has no known outcome. ``operation_id`` names that operation, not this request."""
    kind = "send" if receipt["kind"] in {"send", "send_message"} else receipt["kind"]
    detail = f"draft_{kind}_operation_unconfirmed" if named and receipt["target"] == named else f"source_{kind}_unconfirmed"
    return uncertain(detail, operation_id=receipt["id"], **fields)


def contract_cause(name, *, written=False) -> str:
    """The contract's cause for one internal name, or the default for a name nobody mapped."""
    if name in CONTRACT:
        return name
    return CAUSES.get(name) or ("effect_unconfirmed" if written else "generation_unusable")


def internal_name(error) -> str:
    """The internal name of a failure. An unexpected exception gives its type, never its text:
    a library's message can quote an address or a subject."""
    for field in ("cause", "reason"):
        name = getattr(error, field, None)
        if isinstance(name, str) and name:
            return name
    if isinstance(error, (ReplyRefusal, AssignmentError, MailboxDraftError)):
        return str(error)
    return type(error).__name__


def where(error) -> str:
    """The type and the stack of a failure, without its text: a database error quotes the mail it stored."""
    return "".join([*traceback.format_tb(error.__traceback__), type(error).__name__])


def blank(request_key) -> dict:
    """Every field of the contract, with nothing known yet."""
    return {
        "ok": False, "state": "refused", "mode": "draft", "cause": None, "detail": None,
        "effect_certainty": "not-dispatched", "request_key": request_key, "operation_id": None,
        "draft_id": None, "created": None, "replaced": None, "current_draft": None, "source": None,
        "to": [], "cc": [], "bcc": [], "subject": None, "newer_messages": [],
        "omitted": {"older": 0, "certified": 0, "source_text_cut": False}, "review": None, "warnings": [],
        "answerable": [], "existing_draft": None, "unsaved_body": None, "refers_to": None,
    }


def refused(result, stop: Refusal) -> dict:
    state = "draft_exists" if stop.cause == "draft_exists" and stop.state == "refused" else stop.state
    return {**result, "ok": False, "state": state, "cause": stop.cause, "detail": stop.detail,
            "effect_certainty": stop.certainty, "draft_id": None, "created": None, "replaced": None,
            **stop.fields}


def checked(result) -> dict:
    return {**result, "ok": True, "state": "checked"}


def completed(result, draft_id, *, created, replaced=None, exists=True) -> dict:
    return {**result, "ok": True, "state": "completed", "effect_certainty": "verified", "draft_id": draft_id,
            "created": created, "replaced": replaced, "current_draft": {"exists": exists}}
