"""A person asks for a reply and gets a draft, or one named cause and the next step.

``drafts.compose_reply`` hands every request without a scheduled origin to
:func:`compose`. The order is fixed: choose the mail, look for a draft that
already answers it (or verify the one to replace), build the context, stop if
this is a check, obtain the text, write. Drafts are checked before a model is paid. Holds, assignments, other senders, later mail and long threads do
not stop a person; what they should know about them is in the result.

The mail may lie in any mailbox the profile has or had, and under another
thread ID in each of them; the draft is always written in the primary one and
leaves from its address.

The operation row (``operator_reply_operations``) makes a request key
repeatable. It keeps the hash of the person's own text, never the text.
"""

from __future__ import annotations

import asyncio
import logging
from base64 import b64decode

from . import person_drafts, person_request
from . import person_reply_context as context
from . import person_reply_result as outcome
from .operator_reply_operations import ActorBinding, ReplyRefusal
from .person_reply_operations import PersonOperations
from .person_reply_request import Ask
from .person_reply_result import Refusal, contract_cause, internal_name, uncertain
from .task_assignment_types import AssignmentError

logger = logging.getLogger(__name__)

MAX_ANSWERABLE = 20


async def compose(owner, params) -> dict:
    """One result in the contract's shape; only malformed parameters raise."""
    ask = Ask.read(params)
    reply = _Reply(owner, ask)
    try:
        value = await reply.run()
    except Refusal as stop:
        value = outcome.refused(reply.result, stop)
    except Exception as error:
        # A write names its own failures, so nothing was written here.
        logger.error("[person-reply] stopped before the write\n%s", outcome.where(error))
        value = outcome.refused(reply.result, reply.failure(error, None))
    logger.info("[person-reply] state=%s cause=%s detail=%s operation=%s check=%s own_text=%s",
                value["state"], value["cause"], value["detail"], value["operation_id"], ask.check,
                ask.body is not None)
    return value


class _Reply:
    def __init__(self, owner, ask):
        self.owner, self.ask = owner.strip().lower(), ask
        self.result = outcome.blank(ask.key)
        self.rows, self.copies, self.sent = [], {}, set()
        self.source, self.documents, self.model_context = None, None, None
        self.drafts_readable = True
        self.login_refused = False

    async def run(self):
        ask = self.ask = self.ask.correct()
        await asyncio.to_thread(self.admit)
        if not ask.check:
            stored = await asyncio.to_thread(self.stored)
            if stored is not None:
                return stored
        await asyncio.to_thread(self.prepare)
        if ask.check:
            return outcome.checked(self.result)
        operation = await asyncio.to_thread(self.begin)
        if operation is None:  # Another request with this key came first.
            return await asyncio.to_thread(self.stored)
        self.result["operation_id"] = operation
        body = ask.body
        with self.operations.running(self.actor, operation, self.source, self.documents):
            if body is None:
                try:
                    await asyncio.to_thread(self.recheck)
                    body = await self.generate()
                except BaseException as error:
                    stop = error if isinstance(error, Refusal) else self.failure(
                        error, None, prefix="reply_generation_failed:")
                    await asyncio.shield(asyncio.to_thread(self.without_text, operation, stop))
                    if stop is error or not isinstance(error, Exception):
                        raise
                    logger.error("[person-reply] operation=%s generation failed\n%s", operation, outcome.where(error))
                    raise stop from error
            # The thread records its own outcome, so a caller that leaves cannot lose it.
            return await asyncio.to_thread(self.write, operation, body)

    # Who asks

    def admit(self):
        from zylch.email import mailboxes
        from zylch.email.identity import user_addresses
        from zylch.storage.mailbox_operations import RecordedOperations

        from . import task_assignment_evidence as evidence
        from .mailbox_drafts import MailboxDrafts
        from .project_store import ProjectError
        from .request_policy import ReadOnlyViolation, assert_tool_allowed

        try:
            assert_tool_allowed("create_draft")
            self.native, self.space, _ = evidence.admission()
        except (AssignmentError, ProjectError, ReadOnlyViolation) as error:
            raise Refusal("profile_mismatch", str(error)) from error
        self.box = mailboxes.primary(self.owner)
        if (self.native.mailbox != self.owner or self.box is None or self.box.removed_at is not None
                or self.box.address.strip().lower() != self.owner):
            raise Refusal("profile_mismatch", "exact_owner_mailbox_required")
        self.actor = ActorBinding(self.native.uid, self.native.uid, self.space, self.box.id, self.owner,
                                  "desktop", "native-owner")
        # Every mailbox the profile has or had, the primary one first.
        self.boxes = {box.id: box.address.strip().lower() for box in mailboxes.ranked(self.owner)}
        self.own = user_addresses(self.owner) | {self.owner} | self.ask.own
        self.former = set(self.boxes.values()) - self.own
        self.service = MailboxDrafts(self.owner, mailbox_id=self.box.id,
                                     operations=RecordedOperations() if self.ask.check else None)
        self.operations = PersonOperations(self.revalidate)

    def revalidate(self, actor):
        """The same person on the same profile. The session token may have been renewed since."""
        from . import task_assignment_identity as identity

        fresh = identity.actor()
        identity.recheck(fresh, self.space)
        if (actor != self.actor or (fresh.uid, fresh.mailbox, fresh.binding)
                != (self.native.uid, self.native.mailbox, self.native.binding)):
            raise ReplyRefusal("profile_binding_changed")

    # The same key again

    def stored(self):
        from .person_reply_replay import replay

        row = self.operations.known(self.actor, self.ask)
        if row is None:
            if self.ask.recover_only:
                raise Refusal("request_key_conflict", "reply_operation_not_found")
            return None
        return replay(self, row)

    # Everything before the text

    def prepare(self):
        self.choose()
        self.address()
        self.look()
        if self.ask.body is None:
            self.read_context()

    def thread(self) -> list:
        """The mails of the conversation in every mailbox, once each, oldest first."""
        rows = person_request.conversation(self.owner, self.ask.thread,
                                           lambda row: self.refusal(row) == "source_own_address",
                                           source_id=self.ask.source_id)
        self.copies = {row["id"]: row for row in rows}
        return self.once(rows)

    def once(self, rows) -> list:
        """One row for each mail, after noting which mails our own mailboxes sent: the copy that
        shows it may be the one that is left out."""
        self.sent |= person_request.outgoing(rows, self.boxes)
        return sorted(person_request.one_mailbox_each(rows, self.boxes), key=context.order)

    def sent_by_us(self, row) -> bool:
        """Whether a mailbox of ours sent this mail itself. That stays so when it is switched off."""
        return (person_request.mail_identity(row) in self.sent
                or self.boxes.get(row.get("mailbox_id")) in person_request.senders(row))

    def refusal(self, row) -> str | None:
        """Why this mail cannot be answered."""
        ours = person_request.senders(row) if self.sent_by_us(row) else ()
        return person_request.unanswerable(row, self.own.union(ours), self.former)

    def ours(self, source):
        """Tells which mails are our own beside the one being answered. The user of a switched-off
        mailbox counts too, unless that is who the reply goes to."""
        own = self.own | (self.former - set(person_request.senders(source)))
        return lambda row: (self.sent_by_us(row) or not own.isdisjoint(person_request.senders(row))) and all(
            address.lower() in own for address in person_request.reply_recipients(row, own | self.former))

    def newest(self) -> dict | None:
        """The mail to answer when the person names none. The user of a switched-off mailbox comes after
        everybody else: a reply must not go to a former colleague instead of the customer."""
        return max((row for row in self.rows if self.refusal(row) is None), default=None,
                   key=lambda row: (self.former.isdisjoint(
                       address.lower() for address in person_request.reply_recipients(row, self.own | self.former)),
                       context.order(row)))

    def named(self) -> dict | None:
        """The exact row the person named, including a different mailbox's copy."""
        return self.copies.get(self.ask.source_id)

    def read_reply_to(self, row):
        """One bounded lookup of a legacy mail, without changing its stored row."""
        from time import monotonic
        from zylch.email import mailboxes
        from zylch.email.imap_client import IMAPLoginRefused

        if row.get("reply_to") is not None:
            return row
        box = mailboxes.by_id(self.owner, row["mailbox_id"])
        if box is None or box.removed_at is not None or (box.id == self.box.id and self.login_refused):
            return row

        def lookup(client):
            with client.provider_deadline(monotonic() + 5):
                value = client.get_message(row["message_id_header"], exact=True)
            if (value and person_request.reply_target(value | {"message_id_header": value["message_id"]}) == person_request.reply_target(row)
                    and person_request.senders(value) == person_request.senders(row)):
                return {**row, "reply_to": value.get("reply_to")}
            return row

        try:
            client = mailboxes.build_imap_client(box)
            try:
                return lookup(client)
            finally:
                client._abort_provider()
        except Exception as error:
            if box.id == self.box.id and isinstance(error, IMAPLoginRefused):
                self.login_refused = True
            logger.info("[person-reply] legacy Reply-To unavailable: %s", internal_name(error))
            return row

    def choose(self):
        self.rows = self.thread()
        if self.ask.source_id is None and not person_request.read_identifiers(self.ask.thread):
            if len({person_request.source_root(row) for row in self.rows}) > 1:
                raise self.wrong_source("source_unknown", "ambiguous_stored_thread")
        self.source = self.newest() if self.ask.source_id is None else self.named()
        if self.source is None and self.ask.source_id is None:
            candidates = sorted((row for row in self.rows if row.get("reply_to") is None
                                 and self.refusal(row) == "source_own_address"), key=context.order, reverse=True)
            for candidate in candidates[:3]:
                resolved = self.read_reply_to(candidate)
                if self.refusal(resolved) is None:
                    self.source = resolved
                    break
        elif self.source is not None:
            self.source = self.read_reply_to(self.source)
        if self.source is None:
            raise (Refusal("no_answerable_mail") if self.ask.source_id is None
                   else self.wrong_source("source_unknown", "exact_source_required"))
        self.result["source"] = context.named(self.source)
        cause = self.refusal(self.source)
        if cause is not None:
            raise self.wrong_source(cause)
        self.request = person_request.from_row(self.owner, self.source)
        self.result["newer_messages"] = context.newer(self.rows, self.source, self.ours(self.source))
        answered = [row for row in self.result["newer_messages"] if row["own"]]
        if answered:
            self.warn("already_answered", answered[-1]["date"])
        if self.source["mailbox_id"] != self.box.id:
            came = self.boxes.get(self.source["mailbox_id"], "another mailbox")
            self.warn("other_mailbox", f"the mail came to {came}, and the reply leaves from {self.owner}")
        if self.source.get("pec_markers") or self.source.get("original_message_id"):
            self.warn("certified_source", self.result["source"]["from_email"])

    def warn(self, code, value):
        self.result["warnings"].append({"code": code, "value": value})

    def wrong_source(self, cause, detail=None) -> Refusal:
        """A refusal about the mail itself offers the other mails of the thread."""
        listed = [context.describe(row) for row in reversed(self.rows) if self.refusal(row) is None]
        fields = {"answerable": listed[:MAX_ANSWERABLE]}
        if cause == "certified_receipt":
            fields["refers_to"] = self.certified_mail()
        return Refusal(cause, detail, **fields)

    def certified_mail(self):
        """The stored mail a certified receipt is about."""
        from zylch.storage.storage import Storage

        named = (self.source.get("pec_markers") or {}).get("reference_message_id")
        if not named:
            return None
        rows = self.once([row for row in Storage.get_instance().get_emails_by_message_ids(self.owner, [named])
                          if person_request.certified_refusal(row) != "certified_receipt"])
        return {**context.named(rows[-1]), "answerable": self.refusal(rows[-1]) is None} if rows else None

    def address(self):
        """To, Cc, subject and threading, proved writable before any text exists."""
        from .mailbox_draft_mime import build, row
        from .operator_reply_generation import copied, reply_fields

        try:
            with person_request.scope(self.request):
                fields = reply_fields(self.source, self.actor, own=self.own | self.former)
            if self.ask.cc is None:
                _, unread = copied(self.source, self.owner)
                if unread:
                    self.warn(unread, " ".join((self.source.get("cc_email") or "").split()))
            else:
                fields["cc"] = self.ask.cc
            written = build(self.owner, body="-", **fields)
            row(self.owner, {"id": "-", "message_id": "-", "thread_id": "-", "raw": written})
        except (ValueError, LookupError) as error:
            name = internal_name(error)
            cause = "source_sender_unusable" if name == "invalid_recipients" else contract_cause(name)
            raise (self.wrong_source(cause, name) if cause in outcome.SOURCE_CAUSES else Refusal(cause, name)) from error
        if self.source.get("reply_to") is None:
            self.warn("Check the recipient because the mailbox did not supply Reply-To", "")
        elif {address.lower() for address in fields["to"]} != set(person_request.senders(self.source)):
            self.warn("Reply goes to Reply-To rather than the sender", ", ".join(fields["to"]))
        if person_request.reply_addresses(self.source.get("reply_to"))[1]:
            self.warn("Some unusable Reply-To entries were ignored", self.source["reply_to"])
        self.fields = fields
        self.result.update(to=fields["to"], cc=fields.get("cc") or [], subject=fields["subject"].strip())

    def read_drafts(self, *, writing=False):
        try:
            if self.login_refused:
                raise Refusal("drafts_unreadable", "imap_login_refused")
            return person_drafts.read(self.service)
        except Refusal as stop:
            if self.ask.replace is not None or (not writing and self.service.operations.pending_source(self.owner, self.request.target)):
                raise
            self.drafts_readable = False
            self.warn("Drafts could not be read and may contain a draft that answers this same mail", "")
            if stop.detail == "imap_login_refused" and not self.ask.check:
                raise Refusal("draft_not_saved", stop.detail) from stop
            return None

    def look(self):
        """The drafts that answer this mail. An unfinished earlier write counts as one."""
        drafts = self.read_drafts()
        if drafts is None:
            receipt = self.service.operations.pending_source(self.owner, self.request.target)
            if receipt is not None:
                raise outcome.waiting(receipt)
            return
        self.result["warnings"] += drafts.warnings()
        current = drafts.answering(self.request.target)
        if self.ask.replace is not None:
            named = drafts.values.get(self.ask.replace)
            if named is not None and not named["headers"]:
                raise Refusal("drafts_unreadable", "named_draft_headers_unreadable")
            if named is not None and self.request.target not in person_drafts.answered_mail(named["headers"]):
                raise Refusal("named_draft_answers_another_mail", existing_draft=current)
            raw = person_drafts.whole(self.service, self.ask.replace) if named is not None else None
            if raw is None:
                raise Refusal("named_draft_gone", "named_draft_not_found", existing_draft=current)
            if person_drafts.has_attachments(raw):
                raise Refusal("named_draft_has_attachments", "draft_attachments_not_supported",
                              existing_draft=person_drafts.outline(self.owner, named))
            self.result["bcc"] = person_drafts.people(named["headers"], "Bcc")
        elif current is not None:
            raise Refusal("draft_exists", existing_draft=current)
        held = self.held(drafts, self.request.target, read_only=self.ask.check)
        if held is not None:
            raise held

    def held(self, drafts, target, *, read_only=False, **fields) -> Refusal | None:
        """The operation on this mail, or on the draft to replace, that must end before a new write."""
        receipt = (person_drafts.fence(self.service, target, drafts, read_only=read_only)
                   or person_drafts.engaged(self.service, self.ask.replace))
        if receipt is None:
            return None
        logger.warning("[person-reply] unfinished %s receipt=%s stage=%s", receipt["kind"], receipt["id"],
                       receipt["stage"])
        return outcome.waiting(receipt, named=self.ask.replace, **fields)

    def instructions(self) -> list:
        """The published identity and procedures, exactly as the caller named them if it did."""
        from . import operator_instructions

        rows = operator_instructions.documents(self.owner)
        if len(rows) != 2:
            raise Refusal("instructions_missing", "published_identity_and_procedures_required")
        return [{"path": row["path"], "revision": row["revision"], "sha256": row["sha256"],
                 "text": b64decode(row["content_base64"], validate=True).decode("utf-8")} for row in rows]

    def read_context(self):
        self.documents = self.instructions()
        if self.ask.versions is not None and self.ask.versions != _versions(self.documents):
            raise Refusal("instructions_changed", "current_instruction_versions_required")
        self.model_context, self.result["omitted"] = context.build(
            self.rows, self.source, [{key: row[key] for key in ("path", "text")} for row in self.documents],
            self.ours(self.source))

    # The text

    def begin(self):
        kept = {"source": context.frozen(self.source), "instructions": self.documents or []}
        if self.model_context is not None:
            kept["correspondence"] = self.model_context["correspondence"]
        payload = {"source": {"thread_key": self.ask.thread, "source_email_id": self.source["id"]},
                   "instructions": _versions(self.documents or []), "request": self.ask.request, "mode": "draft",
                   "arguments": self.ask.arguments, "profile": self.actor.profile_uid,
                   "company": self.actor.company_space_id, "mailbox": self.actor.mailbox_id,
                   "mailbox_address": self.owner, "context": kept, "notes": self.notes()}
        return self.operations.begin(self.actor, self.ask.key, payload)

    def notes(self) -> dict:
        """What a repeated key shows again. Addresses and subject are read from the draft instead."""
        return {**{key: self.result[key] for key in ("omitted", "review", "warnings")}, "replaces": self.ask.replace}

    def recheck(self):
        """The mail being answered and the instructions are still the ones that were read.
        Other mail of the thread may arrive at any time."""
        from zylch.storage.storage import Storage

        stored = Storage.get_instance().get_email_by_supabase_id(self.owner, self.source["id"])
        if (stored is None or any(stored.get(key) != self.source.get(key) for key in context.IDENTITY)
                or not person_request.matches_row(self.request, stored)):
            raise self.wrong_source("source_changed", "source_changed_before_mailbox_effect")
        if self.documents is not None and _versions(self.instructions()) != _versions(self.documents):
            raise Refusal("instructions_changed", "current_instruction_versions_required")

    def without_text(self, operation, stop):
        """Close an operation that has no text; a repeated key shows the model's reason again."""
        if self.result["review"] is not None:
            self.operations.note(self.actor, operation, self.notes())
        self.operations.stop(self.actor, operation, stop)

    async def generate(self) -> str:
        """The model's text. The person decided to answer, so an answer without a text is asked once
        more; if there is still none, the refusal carries the reason the model gave."""
        from . import operator_reply_generation as generation

        written = await generation.generate_for_person(self.model_context, self.ask.request)
        self.review(written)
        if written.refused:
            logger.warning("[person-reply] operation=%s no usable text (%s), asking once more",
                           self.result["operation_id"], written.refused)
            self.operations.allow_second_dispatch()
            written = await generation.generate_for_person(self.model_context, self.ask.request, again=True)
            self.review(written)
        if written.refused:
            raise Refusal(contract_cause(written.refused), written.refused)
        return written.body

    def review(self, written):
        """The doubts about the text, or the last reason why there is no text."""
        if not written.refused or written.reason or written.missing_facts or self.result["review"] is None:
            self.result["review"] = {"reason": written.reason, "missing_facts": written.missing_facts}

    # The write

    def write(self, operation, body) -> dict:
        try:
            draft_id = self.save("prepare:" + operation, operation, body)
        except Exception as error:
            stop = error if isinstance(error, Refusal) else self.failure(error, body, default="draft_not_saved")
            stop.fields.setdefault("unsaved_body", body)
            self.operations.stop(self.actor, operation, stop)
            if stop is error:
                raise
            raise stop from error
        try:
            self.operations.finish(self.actor, operation, draft_id, body, replaced=self.ask.replace)
            self.result["newer_messages"] = context.newer(self.thread(), self.source, self.ours(self.source))
        except Exception as error:
            # The draft is saved and its mailbox receipt says so; a repeated key reads it from there.
            logger.error("[person-reply] operation=%s saved its draft, but not its own record\n%s", operation,
                         outcome.where(error))
        return outcome.completed(self.result, draft_id, created=self.ask.replace is None, replaced=self.ask.replace)

    def save(self, key, operation, body) -> str:
        """Write the draft and return its handle, or raise the refusal that says what is left."""
        if self.ask.body is None:
            self.recheck()
        self.operations.note(self.actor, operation, self.notes())
        def answering(*, retry=False):
            if retry:
                warning = {"code": "Drafts may have changed during the retry and another draft may answer this same mail", "value": ""}
                if warning not in self.result["warnings"]:
                    self.result["warnings"].append(warning)
                    self.operations.note(self.actor, operation, self.notes())
                return None
            if not self.drafts_readable:
                return None
            drafts = self.read_drafts(writing=True)
            if drafts is not None:
                self.result["warnings"] += [warning for warning in drafts.warnings() if warning not in self.result["warnings"]]
            self.operations.note(self.actor, operation, self.notes())
            return drafts.answering(self.request.target) if drafts is not None else None

        try:
            with person_request.scope(self.request):
                if self.ask.replace is None:
                    saved = self.service.create(
                        **self.fields, body=body, body_format="plain", request_key=key,
                        answering=answering)
                else:
                    reply = {name: self.fields[name] for name in ("in_reply_to", "references", "thread_id", "source_id")}
                    saved = self.service.update(
                        self.ask.replace, request_key=key, reply=reply, to=self.fields["to"],
                        cc=self.fields.get("cc") or [], subject=self.fields["subject"], body=body)
            return saved["id"]
        except Exception as error:
            return self.after_failure(key, error, body)

    def after_failure(self, key, error, body) -> str:
        """Decide from the receipt what a failed write left behind; return the draft it did save."""
        origin = error.__cause__ or error
        logger.warning("[person-reply] write failed: %s", internal_name(origin))
        receipt = self.service.operation(key)
        if receipt is None or receipt["stage"] in {"reserved", "not_dispatched"}:
            raise self.failure(origin, body, default="draft_not_saved") from error
        try:
            recovered = self.service.recover(key)
        except Exception as failure:
            raise uncertain(internal_name(failure), unsaved_body=body) from error
        if recovered.get("ok") and recovered.get("draft"):
            return recovered["draft"]["id"]
        raise uncertain(recovered.get("cause") or internal_name(origin), unsaved_body=body) from error

    def failure(self, error, body, default="generation_unusable", prefix="") -> Refusal:
        """The cause of a failure that wrote nothing. The text, if there is one, goes back to the person."""
        name = "reply_operation_cancelled" if isinstance(error, asyncio.CancelledError) else internal_name(error)
        known = name in outcome.CAUSES or name in outcome.CONTRACT
        cause = contract_cause(name) if known else default
        if cause == "effect_unconfirmed":  # Another operation's effect; this one wrote nothing.
            cause = "draft_not_saved"
            if name in outcome.OTHERS:
                held = self.held(person_drafts.read(self.service), self.request.target, unsaved_body=body)
                if held is not None:
                    return held
        if isinstance(error, AssignmentError) and not known:
            cause = "profile_mismatch"
        fields = {"existing_draft": error.details["existing"]} if cause == "draft_exists" else {}
        if cause in outcome.SOURCE_CAUSES:
            fields = self.wrong_source(cause).fields
        return Refusal(cause, name if known else prefix + name, unsaved_body=body, **fields)


def _versions(documents) -> list:
    return sorted(({key: row[key] for key in ("path", "revision", "sha256")} for row in documents),
                  key=lambda row: row["path"])
