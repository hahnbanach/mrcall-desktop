"""SQLAlchemy ORM models for Zylch standalone (SQLite).

SQLite-compatible column types only.
"""

import uuid as _uuid
from datetime import datetime, date
from typing import Any, Dict, Set

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    text,
)

from .database import Base, EMAIL_IDENTIFIER_COLUMNS, odd_identifier_sql
from zylch.utils.msgid import canonical_draft_thread_id

# -------------------------------------------------------------------
# DictMixin — shared to_dict() for all models
# -------------------------------------------------------------------


class DictMixin:
    """Mixin providing to_dict() serialization.

    By default, skips large columns (embedding) unless
    include_vectors=True is passed.
    """

    _EXCLUDE_FROM_DICT: Set[str] = {"embedding"}

    def to_dict(self, include_vectors: bool = False) -> Dict[str, Any]:
        d: Dict[str, Any] = {}
        for col in self.__table__.columns:
            if not include_vectors and col.name in self._EXCLUDE_FROM_DICT:
                continue
            val = getattr(self, col.name)
            # Serialize types that aren't JSON-native
            if isinstance(val, datetime):
                d[col.name] = val.isoformat()
            elif isinstance(val, date):
                d[col.name] = val.isoformat()
            elif isinstance(val, _uuid.UUID):
                d[col.name] = str(val)
            elif isinstance(val, bytes):
                # Skip raw embedding bytes in dict output
                continue
            else:
                d[col.name] = val
        return d


def _new_uuid() -> str:
    """Generate a new UUID4 string for primary keys."""
    return str(_uuid.uuid4())


def _utcnow() -> datetime:
    """Return current UTC datetime for column defaults."""
    return datetime.utcnow()


# -------------------------------------------------------------------
# MAILBOXES
# -------------------------------------------------------------------


class Mailbox(DictMixin, Base):
    """One IMAP mailbox of a profile; every ``emails`` row belongs to one.

    The primary row is the sign-up mailbox: its address is the profile's
    ``owner_id`` and its password stays in the ``.env`` ``EMAIL_PASSWORD``,
    so ``secret`` is NULL there. Additional mailboxes keep their password
    in ``secret``, Fernet-encrypted under the profile's
    ``MAILBOX_SECRET_KEY`` (see ``zylch.email.mailbox_secrets``); the
    column never holds plaintext. ``removed_at`` hides a mailbox and its
    rows without deleting them.
    """

    __tablename__ = "mailboxes"
    _EXCLUDE_FROM_DICT: Set[str] = {"secret"}

    id = Column(String(36), primary_key=True, default=_new_uuid)
    owner_id = Column(Text, nullable=False, index=True)
    address = Column(Text, nullable=False)
    imap_host = Column(Text)
    imap_port = Column(Integer)
    smtp_host = Column(Text)
    smtp_port = Column(Integer)
    preset = Column(Text)
    is_primary = Column(Boolean, nullable=False, default=False)
    secret = Column(Text)
    created_at = Column(DateTime, default=_utcnow)
    last_sync_at = Column(DateTime)
    last_error = Column(Text)
    removed_at = Column(DateTime)

    __table_args__ = (
        UniqueConstraint("owner_id", "address", name="mailboxes_owner_address_unique"),
    )


def _default_mailbox_id(context) -> str:
    """Column default for ``Email.mailbox_id`` when a writer passes none.

    Resolves the owner's mailbox on the connection running the INSERT
    (same transaction, no second writer on the SQLite file): the primary
    row, materialised from the profile ``.env`` when the owner is its
    address, otherwise the owner-keyed row. The sync always names its
    mailbox; the send mirrors rely on this default (sent mail is the
    primary's).
    """
    from zylch.email.mailboxes import resolve_default_mailbox_id

    params = context.get_current_parameters()
    return resolve_default_mailbox_id(context.connection, params["owner_id"])


# -------------------------------------------------------------------
# EMAILS
# -------------------------------------------------------------------


class Email(DictMixin, Base):
    __tablename__ = "emails"

    id = Column(
        String(36),
        primary_key=True,
        default=_new_uuid,
    )
    owner_id = Column(Text, nullable=False, index=True)
    # The mailbox this copy was fetched from (``mailboxes.id``). NOT NULL:
    # a NULL would be distinct in the unique constraint below and let two
    # copies of one Message-ID collide or not by accident.
    mailbox_id = Column(String(36), nullable=False, index=True, default=_default_mailbox_id)
    gmail_id = Column(Text, nullable=False)
    thread_id = Column(Text, nullable=False)
    from_email = Column(Text)
    from_name = Column(Text)
    to_email = Column(Text)
    cc_email = Column(Text)
    subject = Column(Text)
    date = Column(DateTime, nullable=False)
    date_timestamp = Column(Integer)
    snippet = Column(Text)
    body_plain = Column(Text)
    body_html = Column(Text)
    labels = Column(Text)
    message_id_header = Column(Text)
    in_reply_to = Column(Text)
    references = Column(Text)
    created_at = Column(DateTime, default=_utcnow)
    updated_at = Column(DateTime, default=_utcnow)
    read_events = Column(JSON, default=list)
    memory_processed_at = Column(DateTime)
    embedding = Column(LargeBinary)
    task_processed_at = Column(DateTime)
    is_auto_reply = Column(Boolean, default=False)
    has_attachments = Column(Boolean, default=False, nullable=False, index=True)
    attachment_filenames = Column(JSON, default=list)
    # 2026-04-17: per-row pin/read flags backing the desktop Email tab.
    # `pinned_at` is non-NULL when the thread is pinned by the user; the
    # `emails.pin` RPC sets/clears it on ALL rows of a thread at once.
    # `read_at` is a lightweight "opened in UI" marker (fire-and-forget
    # from the renderer). Both have indexes so thread-grouped queries can
    # filter/sort efficiently.
    pinned_at = Column(DateTime, nullable=True, index=True)
    read_at = Column(DateTime, nullable=True, index=True)
    # 2026-04-21: thread-level archive / local soft-delete flags backing the
    # desktop Inbox "Archive" and "Delete" buttons.
    #   archived_at: non-NULL once the user archived the thread. The RPC
    #     additionally performs an IMAP MOVE to the provider's archive folder.
    #   deleted_at: non-NULL once the user soft-deleted locally. Unlike
    #     archive, delete NEVER touches IMAP — the server copy is preserved
    #     so task provenance / linked references survive.
    # Both hide the row from inbox/sent list views. Per-row (not per-thread)
    # so an archive of thread X doesn't mask a brand-new reply that arrives
    # after the fact; list queries apply the filter at the row level before
    # thread grouping.
    archived_at = Column(DateTime, nullable=True, index=True)
    deleted_at = Column(DateTime, nullable=True, index=True)
    # PEC envelope (D4): ``gmail_id`` / ``message_id_header`` stay the
    # envelope's Message-ID (the server finds the message by it); the
    # wrapped original's Message-ID and the transport markers land here.
    # NULL on every non-PEC row.
    original_message_id = Column(Text, nullable=True)
    pec_markers = Column(JSON(none_as_null=True), nullable=True)  # SQL NULL on ordinary mail
    reply_to = Column(Text, nullable=True)  # NULL if sync has not read the header

    __table_args__ = (
        UniqueConstraint(
            "owner_id",
            "mailbox_id",
            "gmail_id",
            name="emails_owner_mailbox_gmail_unique",
        ),
        # The first-copy rule (D2) correlates rows on the Message-ID header;
        # without this index the pickers and the ETA are quadratic.
        *(Index(f"ix_emails_owner_{column}", "owner_id", column) for column in EMAIL_IDENTIFIER_COLUMNS),
        *(Index(f"ix_emails_odd_{column}", "owner_id", column, sqlite_where=text(odd_identifier_sql(column)))
          for column in EMAIL_IDENTIFIER_COLUMNS),
    )


# -------------------------------------------------------------------
# CALENDAR EVENTS
# -------------------------------------------------------------------


class CalendarEvent(DictMixin, Base):
    __tablename__ = "calendar_events"

    id = Column(
        String(36),
        primary_key=True,
        default=_new_uuid,
    )
    owner_id = Column(Text, nullable=False, index=True)
    google_event_id = Column(Text, nullable=False)
    summary = Column(Text)
    description = Column(Text)
    start_time = Column(DateTime)
    end_time = Column(DateTime)
    location = Column(Text)
    attendees = Column(JSON)
    organizer_email = Column(Text)
    is_external = Column(Boolean, default=False)
    meet_link = Column(Text)
    calendar_id = Column(Text, default="primary")
    created_at = Column(DateTime, default=_utcnow)
    updated_at = Column(DateTime, default=_utcnow)
    memory_processed_at = Column(DateTime)
    task_processed_at = Column(DateTime)

    __table_args__ = (
        UniqueConstraint(
            "owner_id",
            "google_event_id",
            name="calendar_events_owner_gid_unique",
        ),
    )


# -------------------------------------------------------------------
# BLOBS (entity memory)
# -------------------------------------------------------------------


def _current_company_key():
    """Column default: the writing profile's company key, read at insert time.

    Every memory row carries the key of the company it belongs to. A Python
    default (not a server default) so it follows a rebind at runtime; lazy
    import because the memory package imports these models.
    """
    from zylch.memory.company_key import current_company_key

    return current_company_key()


class VoiceAgentConfig(Base):
    """One owner/company-bound voice configuration in the profile database."""

    __tablename__ = "voice_agent_config"
    id = Column(Integer, primary_key=True)
    owner_uid = Column(Text, nullable=False)
    space_id = Column(Text, nullable=False)
    revision = Column(Integer, nullable=False)
    config = Column(JSON, nullable=False)
    sentence_pins = Column(JSON, nullable=False)


class Blob(DictMixin, Base):
    __tablename__ = "blobs"

    id = Column(
        String(36),
        primary_key=True,
        default=_new_uuid,
    )
    owner_id = Column(Text, nullable=False, index=True)
    company_key = Column(Text, nullable=True, index=True, default=_current_company_key)
    namespace = Column(Text, nullable=False)
    content = Column(Text, nullable=False)
    embedding = Column(LargeBinary)
    events = Column(JSON, default=list)
    created_at = Column(DateTime, default=_utcnow)
    updated_at = Column(DateTime, default=_utcnow)


class BlobSentence(DictMixin, Base):
    __tablename__ = "blob_sentences"

    id = Column(
        String(36),
        primary_key=True,
        default=_new_uuid,
    )
    blob_id = Column(
        String(36),
        ForeignKey("blobs.id", ondelete="CASCADE"),
        nullable=False,
    )
    owner_id = Column(Text, nullable=False, index=True)
    company_key = Column(Text, nullable=True, index=True, default=_current_company_key)
    sentence_text = Column(Text, nullable=False)
    embedding = Column(LargeBinary, nullable=False)
    created_at = Column(DateTime, default=_utcnow)


# -------------------------------------------------------------------
# EMAIL ↔ BLOB / CALENDAR ↔ BLOB ASSOCIATION TABLES
# -------------------------------------------------------------------
#
# 2026-05-06 (Fase 3.1): replace the F7 hybrid_search bridge with a
# deterministic index of "which blobs were extracted from which
# email/event". The memory worker writes these on every successful
# upsert. The task worker reads them in _collect to find topical
# siblings without similarity search — exact lookup, no thresholds,
# no notification-anchor noise.
#
# The pair (email_id, blob_id) is the natural key; same for
# (event_id, blob_id). A single blob may be linked to many emails
# (the canonical "John Smith PERSON" blob is referenced by
# every email Smith wrote) and vice-versa (one email can extract
# multiple entities).


class EmailBlob(Base):
    __tablename__ = "email_blobs"

    # `email_id` is a plain id, not a ForeignKey: since 2026-09 this table
    # lives in the company memory store and `emails` in the profile file,
    # and SQLite cannot enforce a foreign key across two files. A deleted
    # email may leave its link row behind; readers key on the blob side.
    email_id = Column(String(36), primary_key=True)
    blob_id = Column(
        String(36),
        ForeignKey("blobs.id", ondelete="CASCADE"),
        primary_key=True,
        index=True,
    )
    owner_id = Column(Text, nullable=False, index=True)
    company_key = Column(Text, nullable=True, index=True, default=_current_company_key)
    created_at = Column(DateTime, default=_utcnow)


class CalendarBlob(Base):
    __tablename__ = "calendar_blobs"

    # plain id, not a ForeignKey — see EmailBlob
    event_id = Column(String(36), primary_key=True)
    blob_id = Column(
        String(36),
        ForeignKey("blobs.id", ondelete="CASCADE"),
        primary_key=True,
        index=True,
    )
    owner_id = Column(Text, nullable=False, index=True)
    company_key = Column(Text, nullable=True, index=True, default=_current_company_key)
    created_at = Column(DateTime, default=_utcnow)


class WhatsAppBlob(Base):
    __tablename__ = "whatsapp_blobs"

    # plain id, not a ForeignKey — see EmailBlob
    whatsapp_message_id = Column(String(36), primary_key=True)
    blob_id = Column(
        String(36),
        ForeignKey("blobs.id", ondelete="CASCADE"),
        primary_key=True,
        index=True,
    )
    owner_id = Column(Text, nullable=False, index=True)
    company_key = Column(Text, nullable=True, index=True, default=_current_company_key)
    created_at = Column(DateTime, default=_utcnow)


# -------------------------------------------------------------------
# PERSON IDENTIFIERS — cross-channel identity index
# -------------------------------------------------------------------
#
# 2026-05-07 (whatsapp-pipeline-parity, Phase 1a): structured index of
# identifiers (email / phone / lid) extracted from each PERSON-blob's
# `#IDENTIFIERS` block. Queried by future cross-channel match logic so
# a WhatsApp message from +393331... merges into the same blob already
# carrying that phone from a prior email signature.
#
# Phase 1a is additive only: rows are written by the memory worker on
# every successful upsert; nothing reads them yet. Phase 1b switches
# `_upsert_entity` to query this index before falling back to cosine.
#
# kind ∈ {'email', 'phone', 'lid'}. Names are NOT indexed here in v1
# (false-merge risk on common names: two distinct "Mario Rossi"). Names
# may be added later as a weak-confidence kind requiring embedding
# co-confirmation.


class PersonIdentifier(Base):
    __tablename__ = "person_identifiers"

    id = Column(
        String(36),
        primary_key=True,
        default=_new_uuid,
    )
    owner_id = Column(Text, nullable=False, index=True)
    company_key = Column(Text, nullable=True, index=True, default=_current_company_key)
    blob_id = Column(
        String(36),
        ForeignKey("blobs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    kind = Column(Text, nullable=False)
    value = Column(Text, nullable=False)
    created_at = Column(DateTime, default=_utcnow)

    # Unique per COMPANY (2026-09, shared memory): the index belongs to the
    # store, and one identifier on one blob is one row however many accounts
    # indexed it. Existing stores are rebuilt by the memory-side step
    # `0001_identifiers_company_unique`.
    __table_args__ = (
        UniqueConstraint(
            "company_key",
            "kind",
            "value",
            "blob_id",
            name="person_identifiers_company_kind_value_blob_unique",
        ),
    )


# -------------------------------------------------------------------
# COMPANY MEMORY STORE — its own row, merge history, merged-blob aliases
# -------------------------------------------------------------------
#
# 2026-09 (shared company memory, M2): these live in the company store
# beside the six memory tables. They carry no owner_id: the store IS the
# company.


class MemoryMeta(DictMixin, Base):
    """Exactly one row (id=1) per store: the company's self-notion and the
    mutation sequence every process compares its vector index against."""

    __tablename__ = "memory_meta"

    id = Column(Integer, primary_key=True)
    company_key = Column(Text, nullable=False)
    # One explicit self-notion for the whole company, injected into every
    # sharing profile's extraction prompt. NULL means "nobody set it" —
    # never the empty string, so "unset" and "set to nothing" stay distinct.
    self_notion = Column(Text, nullable=True)
    mutation_seq = Column(Integer, nullable=False, default=0)
    # The mutation_seq the last reconsolidation sweep started from: the
    # daemon sweeps after an update only when something changed since.
    last_sweep_seq = Column(Integer, nullable=False, default=0)
    created_by_source = Column(Text, nullable=True)  # mint | migration | provision
    created_at = Column(DateTime, default=_utcnow)


class FactHistory(DictMixin, Base):
    """The value that did not win when two facts converged on one
    (category, key). Kept with the losing row's owner_id so a rollback can
    still return it to the profile it came from."""

    __tablename__ = "fact_history"

    id = Column(String(36), primary_key=True, default=_new_uuid)
    company_key = Column(Text, nullable=False, index=True, default=_current_company_key)
    category = Column(Text, nullable=False)
    fact_key = Column(Text, nullable=False)
    losing_value = Column(Text, nullable=False)
    losing_owner_id = Column(Text, nullable=False)
    losing_blob_id = Column(String(36), nullable=True)
    winning_blob_id = Column(String(36), nullable=True)
    reason = Column(Text, nullable=True)  # join | sweep
    merged_at = Column(DateTime, default=_utcnow)


class BlobAlias(DictMixin, Base):
    """merged_id -> keeper_id, written by the consolidation MERGE commit.

    A blob merged away by one account leaves ids in OTHER profiles' task
    ledgers (`task_items.sources.blobs`, a JSON list in a file the merge
    cannot open). Readers resolve a stale id through this table, chains too."""

    __tablename__ = "blob_aliases"

    merged_id = Column(String(36), primary_key=True)
    keeper_id = Column(String(36), nullable=False, index=True)
    company_key = Column(Text, nullable=False, index=True, default=_current_company_key)
    created_at = Column(DateTime, default=_utcnow)


class BlobVersion(DictMixin, Base):
    """The text a blob held before a rewrite replaced it, or before a removal.

    Written by `BlobStorage._rewrite` before it touches `blobs.content`, and by
    the consolidation sweep before it drops a donor — in the same transaction
    as the write it precedes, so the version exists exactly when the text it
    preserves is gone. A wrong write is therefore a recoverable wrong belief,
    not a lost fact; `reason` says which write produced it — `append` for an
    ordinary rewrite, `consolidate` for consolidation's own, `restore` for the
    owner's — so the count of `append` versions after a blob's latest restore
    is a signal: the June 2026 sink absorbed hundreds of contacts into one row,
    and every one of those absorptions would have left a version here.

    `blob_id` is indexed and deliberately NOT a foreign key with a cascade:
    foreign keys are enforced on this store, and a cascade would delete a
    dropped donor's retained text in the very transaction that retains it.
    The consequence is owned where it arises — `delete_blob(retain=False)`
    and `delete_all_blobs` prune a blob's versions explicitly, so an owner's
    delete and reset stay authoritative over retained prose. `owner_id` is
    the writer's provenance, not the blob's owner: on a shared store the two
    often differ, which is why no prune may ever filter on it."""

    __tablename__ = "blob_versions"

    id = Column(String(36), primary_key=True, default=_new_uuid)
    blob_id = Column(String(36), nullable=False, index=True)
    company_key = Column(Text, nullable=False, index=True, default=_current_company_key)
    owner_id = Column(Text, nullable=False)
    namespace = Column(Text, nullable=False)
    content = Column(Text, nullable=False)
    reason = Column(Text, nullable=False)  # append | consolidate | restore | join
    operation_id = Column(String(64), nullable=True)  # the journal event, when there is one
    superseded_at = Column(DateTime, default=_utcnow, index=True)


# -------------------------------------------------------------------
# MEMORY OPERATIONS — the semantic write path's durable state
# -------------------------------------------------------------------
#
# 2026-09 (mnemonic harness, M3): one row per submitted memory event, in
# the COMPANY store beside the blobs it writes — so the commit and its
# receipt land in one transaction on one file, and so a second process on
# the same company sees what the first already did.
#
# `WorkerState` cannot do this job: it is profile-local, so two profiles
# sharing a company store would each keep their own idea of what was
# committed. `Blob.events` cannot either: a donor's receipts vanish with
# the donor. Preparation keeps owning admission, retry and backoff; this
# table owns idempotency, the durable dispatch allowance and the payload a
# resumable operation needs.


class MemoryOperation(DictMixin, Base):
    """One semantic memory operation, from submitted event to final result.

    ``event_id`` is the idempotency key: a replayed event returns its
    recorded terminal result, and the same id arriving with a different
    ``input_digest`` is refused rather than silently re-decided.

    ``target_family`` is what keeps an account rule's payload private on a
    shared store. A company-family operation is readable by every account
    holding the key; a ``template:`` / ``prefs:`` one only by its owner —
    the same wall :func:`zylch.memory.scope.blob_visible` puts around the
    rule blob itself. Without it the rule text would be world-readable
    inside this table while being private one table over.
    """

    __tablename__ = "memory_operations"

    event_id = Column(String(64), primary_key=True)
    company_key = Column(Text, nullable=False, index=True, default=_current_company_key)
    owner_id = Column(Text, nullable=False, index=True)
    # Set when an extraction fans one source out into several child events.
    parent_event_id = Column(String(64), nullable=True, index=True)
    protocol_version = Column(Integer, nullable=False, default=1)
    # Digest of the event's model-sealed fields. Same id + different digest
    # is a refusal: an id may be replayed, never re-pointed.
    input_digest = Column(Text, nullable=False)
    proposal_digest = Column(Text, nullable=True)
    source_ref = Column(Text, nullable=False)  # kind:id@revision
    origin = Column(Text, nullable=False)  # interactive | automatic
    caller_class = Column(Text, nullable=False)
    target_family = Column(Text, nullable=True)  # user | facts | template | prefs
    state = Column(Text, nullable=False, default="pending", index=True)
    # Paid calls still owed to this EVENT. The in-process table in
    # mnemonic/authorization.py is a cache over this column; this is what
    # survives a restart, so a crashed event resumes with what is left
    # instead of buying itself a fresh budget.
    allowance = Column(Integer, nullable=False, default=0)
    attempts = Column(Integer, nullable=False, default=0)
    # Fenced hand-off between concurrent attempts. A claim takes the lease;
    # the commit re-checks that it still holds it inside its own transaction,
    # so a superseded attempt finds out instead of overwriting the winner.
    lease = Column(Text, nullable=True)
    # Bounded: the proposal, its write set, the original instruction when no
    # durable source can be referenced, and a parent's extraction manifest.
    # Pruned on terminal completion; a parent in review keeps its manifest.
    payload = Column(JSON, nullable=True)
    # How a committed proposal departed from what the caller asked for —
    # flags, the requested baseline, the proposed shape — or NULL when it did
    # what was asked. Written by `journal.receipt` inside the commit
    # transaction, so the rewrite and the record of its departure cannot
    # disagree.
    departure = Column(JSON, nullable=True)
    result = Column(JSON, nullable=True)
    pending_effects = Column(JSON, default=list)
    # Read restrictions recorded against an exact blob identity/version.
    # Written by a review's receipt (`journal.receipt`) and read, whatever the
    # row's state, by `memory/eligibility.restricted_ids`; it stays through a
    # rollback because dropping it would make quarantined memory globally usable.
    restrictions = Column(JSON, default=list)
    created_at = Column(DateTime, default=_utcnow)
    updated_at = Column(DateTime, default=_utcnow, onupdate=_utcnow)

    __table_args__ = (
        Index("ix_memory_operations_company_state", "company_key", "state"),
        Index("ix_memory_operations_company_source", "company_key", "source_ref"),
    )


# -------------------------------------------------------------------
# OAUTH TOKENS
# -------------------------------------------------------------------


class OAuthToken(DictMixin, Base):
    __tablename__ = "oauth_tokens"

    id = Column(
        String(36),
        primary_key=True,
        default=_new_uuid,
    )
    owner_id = Column(Text, nullable=False)
    provider = Column(Text, nullable=False)
    email = Column(Text, nullable=False)
    scopes = Column(Text)
    created_at = Column(DateTime, default=_utcnow)
    updated_at = Column(DateTime, default=_utcnow)
    connection_status = Column(Text, default="connected")
    last_sync = Column(DateTime)
    error_message = Column(Text)
    display_name = Column(Text)
    credentials = Column(JSON)

    __table_args__ = (
        UniqueConstraint(
            "owner_id",
            "provider",
            name="oauth_tokens_owner_provider_unique",
        ),
    )


# -------------------------------------------------------------------
# DRAFTS
# -------------------------------------------------------------------


class Draft(DictMixin, Base):
    __tablename__ = "drafts"

    id = Column(
        String(36),
        primary_key=True,
        default=_new_uuid,
    )
    owner_id = Column(Text, nullable=False, index=True)
    to_addresses = Column(JSON, default=list)
    cc_addresses = Column(JSON, default=list)
    bcc_addresses = Column(JSON, default=list)
    subject = Column(Text)
    body = Column(Text)
    body_format = Column(Text, default="html")
    in_reply_to = Column(Text)
    references = Column("references", JSON)
    thread_id = Column(Text)
    original_message_id = Column(Text)
    status = Column(Text, default="draft")
    provider = Column(Text)
    sent_at = Column(DateTime)
    sent_message_id = Column(Text)
    error_message = Column(Text)
    attachment_paths = Column(JSON, default=list)
    created_at = Column(DateTime, default=_utcnow)
    updated_at = Column(DateTime, default=_utcnow)

    __table_args__ = (
        CheckConstraint(
            "body_format IN ('html', 'plain')",
            name="drafts_body_format_check",
        ),
        CheckConstraint(
            "status IN ('draft', 'sending', 'sent', 'failed')",
            name="drafts_status_check",
        ),
        CheckConstraint(
            "provider IN ('google', 'microsoft')",
            name="drafts_provider_check",
        ),
    )


    def to_dict(self, include_vectors: bool = False) -> Dict[str, Any]:
        result = super().to_dict(include_vectors=include_vectors)
        result["thread_id"] = canonical_draft_thread_id(result.get("thread_id"))
        return result


# -------------------------------------------------------------------
# TASK ITEMS
# -------------------------------------------------------------------


class TaskItem(DictMixin, Base):
    __tablename__ = "task_items"

    id = Column(
        String(36),
        primary_key=True,
        default=_new_uuid,
    )
    owner_id = Column(Text, nullable=False, index=True)
    event_type = Column(Text, nullable=False)
    event_id = Column(Text, nullable=False)
    contact_email = Column(Text)
    # 2026-05-13 (whatsapp-pipeline-parity Fase 3a): phone identifier for
    # tasks whose trigger channel is WhatsApp. For email tasks this is
    # NULL; for WhatsApp tasks contact_email is "" and contact_phone
    # carries the resolved phone (or LID if the LID never resolved via
    # whatsapp_contacts). F8 dedup clusters on contact_email OR
    # contact_phone; F4 reanalyze falls back to it when contact_email is
    # empty. Indexed because the F8 cluster query scans by value.
    contact_phone = Column(Text, index=True)
    contact_name = Column(Text)
    # 2026-05-20: short action-oriented title produced by the task
    # detector (TASK_DECISION_TOOL). Names the real subject/person, not
    # the email-sender envelope — e.g. for an MrCall call-notification
    # task, the caller's name rather than "MrCall Notification". NULL on
    # tasks created before this column existed; the renderer falls back
    # to contact_name / contact_email for those.
    title = Column(Text)
    action_required = Column(Boolean, default=False)
    urgency = Column(Text)
    reason = Column(Text)
    suggested_action = Column(Text)
    created_at = Column(DateTime, default=_utcnow)
    analyzed_at = Column(DateTime)
    completed_at = Column(DateTime)
    close_note = Column(Text)
    # 2026-08-01: WHO closed this task. A stable machine token, not
    # prose — "human" for a user action, otherwise the code path
    # ("f4.reanalyze", "detect.email.llm_close", "dedup.topic", …).
    # `close_note` stays the DISPLAY field the Closed view renders;
    # this column is the audit trail that answers "was it me or the
    # machine?" without parsing free text. NULL on tasks closed before
    # the column existed.
    close_actor = Column(Text)
    sources = Column(JSON, default=dict)
    pinned = Column(Boolean, default=False, nullable=False, index=True)
    # 2026-05-06: epoch-seconds (UTC) until which the dedup sweep should
    # ignore this task. Set to now+7d when the user reopens a task, so a
    # subsequent dedup sweep does not immediately re-close it. Compared
    # against time.time() — NULL means no skip. Worker:
    # zylch.workers.task_dedup_sweep.
    dedup_skip_until = Column(BigInteger)
    # 2026-08-01: epoch-seconds (UTC, REAL) at which this task becomes
    # actionable again — the "call me back in N days" primitive. Distinct
    # from `dedup_skip_until`, which is SUPPRESS-UNTIL (don't let the
    # dedup sweep touch this) and says nothing about when to act:
    # `due_at` is ACT-AT. NULL (the default, and the value on every task
    # created before this column) means "actionable now", which is
    # exactly the pre-column behaviour.
    #
    # Who honours it: `tasks.list(due_filter="due_now")` hides tasks
    # parked in the future, the F4 gating/reanalyze sweep skips them
    # (deliberately parked ≠ neglected), and the phone age-close refuses
    # to expire one. Written only by `Storage.snooze_task_item`
    # (`tasks.snooze` RPC).
    due_at = Column(Float, nullable=True)
    # 2026-05-06 (Fase 3.2): semantic channel the task originated
    # from. Distinct from event_type — `event_type` is the technical
    # event we built the task off (always "email" or "calendar"
    # today), while `channel` is the conceptual surface ("phone" for
    # missed-call notifications routed via email,
    # "whatsapp" once the WA pipeline writes tasks). NULL = unknown,
    # treated as 'email' by the UI filter for backward compat. Index
    # used by the renderer's channel filter and by the age-based
    # auto-close (3.3) which only sweeps `channel='phone'`.
    channel = Column(Text, index=True)

    __table_args__ = (
        UniqueConstraint(
            "owner_id",
            "event_type",
            "event_id",
            name="task_items_owner_event_unique",
        ),
    )


# -------------------------------------------------------------------
# BACKGROUND JOBS
# -------------------------------------------------------------------


class BackgroundJob(DictMixin, Base):
    __tablename__ = "background_jobs"

    id = Column(
        String(36),
        primary_key=True,
        default=_new_uuid,
    )
    owner_id = Column(Text, nullable=False, index=True)
    business_id = Column(Text, nullable=True, index=True)
    job_type = Column(Text, nullable=False)
    channel = Column(Text)
    status = Column(Text, nullable=False, default="pending")
    progress_pct = Column(Integer, default=0)
    items_processed = Column(Integer, default=0)
    total_items = Column(Integer)
    status_message = Column(Text)
    created_at = Column(DateTime, default=_utcnow)
    started_at = Column(DateTime)
    completed_at = Column(DateTime)
    last_error = Column(Text)
    retry_count = Column(Integer, default=0)
    result = Column(JSON, default=dict)
    params = Column(JSON, default=dict)


# -------------------------------------------------------------------
# AGENT PROMPTS
# -------------------------------------------------------------------


class AgentPrompt(DictMixin, Base):
    __tablename__ = "agent_prompts"

    id = Column(
        String(36),
        primary_key=True,
        default=_new_uuid,
    )
    owner_id = Column(Text, nullable=False)
    agent_type = Column(Text, nullable=False)
    agent_prompt = Column(Text, nullable=False)
    metadata_ = Column("metadata", JSON, default=dict)
    created_at = Column(DateTime, default=_utcnow)
    updated_at = Column(DateTime, default=_utcnow)

    __table_args__ = (
        UniqueConstraint(
            "owner_id",
            "agent_type",
            name="agent_prompts_owner_type_unique",
        ),
    )


# -------------------------------------------------------------------
# USER NOTIFICATIONS
# -------------------------------------------------------------------


class UserNotification(DictMixin, Base):
    __tablename__ = "user_notifications"

    id = Column(
        String(36),
        primary_key=True,
        default=_new_uuid,
    )
    owner_id = Column(Text, nullable=False, index=True)
    message = Column(Text, nullable=False)
    notification_type = Column(Text, default="warning")
    read = Column(Boolean, default=False)
    created_at = Column(DateTime, default=_utcnow)


# -------------------------------------------------------------------
# MRCALL CONVERSATIONS
# -------------------------------------------------------------------


class MrcallConversation(DictMixin, Base):
    __tablename__ = "mrcall_conversations"

    # NOTE: TEXT PK, not UUID
    id = Column(Text, primary_key=True)
    owner_id = Column(Text, nullable=False, index=True)
    business_id = Column(Text, nullable=False)
    contact_phone = Column(Text)
    contact_name = Column(Text)
    call_duration_ms = Column(Integer)
    call_started_at = Column(DateTime)
    subject = Column(Text)
    body = Column(JSON)
    custom_values = Column(JSON)
    memory_processed_at = Column(DateTime)
    raw_data = Column(JSON)
    created_at = Column(DateTime, default=_utcnow)
    updated_at = Column(DateTime, default=_utcnow)


# -------------------------------------------------------------------
# SYNC STATE
# -------------------------------------------------------------------


class SyncState(DictMixin, Base):
    __tablename__ = "sync_state"

    id = Column(
        String(36),
        primary_key=True,
        default=_new_uuid,
    )
    owner_id = Column(Text, nullable=False, unique=True)
    history_id = Column(Text)
    last_sync = Column(DateTime)
    full_sync_completed = Column(DateTime)
    last_dream_at = Column(DateTime)
    created_at = Column(DateTime, default=_utcnow)
    updated_at = Column(DateTime, default=_utcnow)


# -------------------------------------------------------------------
# CONTACTS
# -------------------------------------------------------------------


class Contact(DictMixin, Base):
    __tablename__ = "contacts"

    id = Column(
        String(36),
        primary_key=True,
        default=_new_uuid,
    )
    owner_id = Column(Text, nullable=False, index=True)
    email = Column(Text)
    name = Column(Text)
    phone = Column(Text)
    metadata_ = Column("metadata", JSON, default=dict)
    created_at = Column(DateTime, default=_utcnow)
    updated_at = Column(DateTime, default=_utcnow)


# -------------------------------------------------------------------
# WHATSAPP MESSAGES (neonize / whatsmeow)
# -------------------------------------------------------------------


class WhatsAppMessage(DictMixin, Base):
    __tablename__ = "whatsapp_messages"
    __table_args__ = (
        UniqueConstraint(
            "owner_id",
            "message_id",
            name="uq_wa_owner_message",
        ),
    )

    id = Column(
        String(36),
        primary_key=True,
        default=_new_uuid,
    )
    owner_id = Column(Text, nullable=False, index=True)
    message_id = Column(Text, nullable=False)
    chat_jid = Column(Text, nullable=False, index=True)
    sender_jid = Column(Text, nullable=False)
    sender_name = Column(Text)
    text = Column(Text)
    timestamp = Column(
        DateTime,
        nullable=False,
        index=True,
    )
    is_from_me = Column(Boolean, default=False)
    is_group = Column(Boolean, default=False)
    media_type = Column(Text)
    # 2026-05-20: WhatsApp voice-note transcription. `media_path` is the
    # local file the audio bytes were written to at event time;
    # `transcription` is the faster-whisper output filled later in batch
    # during the update pipeline. Both NULL on non-audio rows.
    transcription = Column(Text)
    media_path = Column(Text)
    status = Column(Text)
    created_at = Column(DateTime, default=_utcnow)
    memory_processed_at = Column(DateTime)
    task_processed_at = Column(DateTime)


# -------------------------------------------------------------------
# WHATSAPP CONTACTS (neonize / whatsmeow)
# -------------------------------------------------------------------


class WhatsAppContact(DictMixin, Base):
    __tablename__ = "whatsapp_contacts"
    __table_args__ = (
        UniqueConstraint(
            "owner_id",
            "jid",
            name="wa_contact_owner_jid_unique",
        ),
    )

    id = Column(
        String(36),
        primary_key=True,
        default=_new_uuid,
    )
    owner_id = Column(Text, nullable=False, index=True)
    jid = Column(Text, nullable=False)
    phone_number = Column(Text)
    name = Column(Text)
    push_name = Column(Text)
    last_message_at = Column(DateTime)
    synced_at = Column(DateTime, default=_utcnow)


# -------------------------------------------------------------------
# CAMPAIGNS (outreach driven by mrcall-cs / support sessions)
# -------------------------------------------------------------------


class Campaign(DictMixin, Base):
    """One outreach campaign: a brief + a set of contacts with state.

    Lives in the engine DB (not in any satellite repo's SQLite) so the
    state survives across sessions and is visible to every consumer of
    this profile. Written via the `campaign.*` RPC methods.
    """

    __tablename__ = "campaigns"

    id = Column(
        String(36),
        primary_key=True,
        default=_new_uuid,
    )
    owner_id = Column(Text, nullable=False, index=True)
    name = Column(Text, nullable=False)
    brief = Column(Text)  # the campaign instructions, verbatim
    status = Column(Text, default="open")  # open | closed
    created_at = Column(DateTime, default=_utcnow)


class CampaignContact(DictMixin, Base):
    """One recipient inside a campaign, with full audit trail.

    `state` lifecycle: drafted -> approved -> sent -> replied / bounced.
    `skipped` (with `verdict` carrying the reason) for contacts the
    legitimacy filter excluded. `dossier` stores the research snapshot
    (threads / CRM / web findings) the draft was based on.
    """

    __tablename__ = "campaign_contacts"
    __table_args__ = (
        UniqueConstraint(
            "campaign_id",
            "email",
            name="campaign_contact_unique",
        ),
    )

    id = Column(
        String(36),
        primary_key=True,
        default=_new_uuid,
    )
    owner_id = Column(Text, nullable=False, index=True)
    campaign_id = Column(String(36), nullable=False, index=True)
    email = Column(Text, nullable=False)
    uid = Column(Text)  # firebase uid, when known
    stratum = Column(Text)  # active | ex | test_only | stalled | ...
    verdict = Column(Text)  # legit | skip:<reason>
    language = Column(Text)
    dossier = Column(JSON, default=dict)
    draft_subject = Column(Text)
    draft_body = Column(Text)
    state = Column(Text, default="drafted", index=True)
    message_id = Column(Text)  # outbound Message-ID once sent
    sent_at = Column(DateTime)
    created_at = Column(DateTime, default=_utcnow)
    updated_at = Column(DateTime, default=_utcnow, onupdate=_utcnow)


# -------------------------------------------------------------------
# LLM USAGE — spend metering + the daily hard cap
# -------------------------------------------------------------------
#
# 2026-07-05 (support-llm-cost-fix, T1/P1): one row per SUCCESSFUL LLM
# call, written by `zylch.llm.usage.record` at the single LLMClient
# chokepoint (`create_message_sync`). Records the calling worker
# (`call_site`), transport, model, token counts, and an estimated USD
# cost. It powers two things the engine never had before:
#   - the per-profile daily spend cap (`LLM_DAILY_BUDGET_USD`): the
#     background pipeline sums today's `est_cost_usd` and refuses AI
#     stages once it reaches the cap;
#   - the `usage.today` RPC: today's spend in one query instead of a
#     multi-day log reconstruction.
# New table — `init_db`'s create_all provisions it; no column migration
# is needed (nothing to ALTER onto an existing table).


class LlmUsage(DictMixin, Base):
    __tablename__ = "llm_usage"

    id = Column(
        String(36),
        primary_key=True,
        default=_new_uuid,
    )
    owner_id = Column(Text, nullable=False, index=True)
    ts = Column(DateTime, default=_utcnow, index=True)
    call_site = Column(Text)
    transport = Column(Text)
    model = Column(Text)
    input_tokens = Column(Integer)
    output_tokens = Column(Integer)
    cache_creation_input_tokens = Column(Integer)
    cache_read_input_tokens = Column(Integer)
    est_cost_usd = Column(Float)


# -------------------------------------------------------------------
# WORKER STATE — per-owner KV for pipeline event-gating
# -------------------------------------------------------------------
#
# 2026-07-05 (support-llm-cost-fix, T3/P3): tiny key-value store the
# event-gating logic (`zylch.workers.task_gating`) uses to remember
# state across ticks: the open-task fingerprint behind the F8/F9 dedup
# gate ('dedup_fingerprint'), the daily full-sweep stamp
# ('last_full_sweep_at'), and the merge-canary verdict
# ('merge_canary_at' / 'merge_canary_healthy'). Accessed only through
# `zylch.storage.worker_state.get_state/set_state`. New table —
# `init_db`'s create_all provisions it; no column migration needed.


class WorkerState(DictMixin, Base):
    __tablename__ = "worker_state"

    owner_id = Column(Text, primary_key=True)
    key = Column(Text, primary_key=True)
    value = Column(Text)
    updated_at = Column(DateTime, default=_utcnow, onupdate=_utcnow)


class ProjectSpace(Base):
    """Opaque identity of the shared written-document store."""

    __tablename__ = "project_space"
    id = Column(Integer, primary_key=True)
    space_id = Column(String(36), nullable=False, unique=True)


class ProjectDocument(Base):
    __tablename__ = "project_documents"
    project = Column(String(100), primary_key=True)
    path = Column(String(512), primary_key=True)
    revision = Column(Integer, nullable=False)


class ProjectRevision(Base):
    __tablename__ = "project_revisions"
    project = Column(String(100), primary_key=True)
    path = Column(String(512), primary_key=True)
    revision = Column(Integer, primary_key=True)
    content = Column(LargeBinary, nullable=False)
    sha256 = Column(String(64), nullable=False)
    size = Column(Integer, nullable=False)
    author_uid = Column(String, nullable=False)
    created_at = Column(String, nullable=False)


class LlmReservation(Base):
    """Durable admission holds; unresolved requests never expire automatically."""

    __tablename__ = "llm_reservations"
    id = Column(String(36), primary_key=True)
    owner_id = Column(Text, nullable=False, index=True)
    created_at = Column(DateTime, nullable=False)
    model = Column(Text, nullable=False)
    transport = Column(Text, nullable=False)
    call_site = Column(Text, nullable=False)
    reserved_micro_usd = Column(Integer, nullable=False)
    settled_at = Column(DateTime, nullable=True)


class LlmBillingAuthorization(Base):
    """Durable credit quote/receipt metadata, never prompts or credentials."""

    __tablename__ = "llm_billing_authorizations"
    reservation_id = Column(String(36), primary_key=True)
    quote = Column(JSON, nullable=False)
    receipt = Column(JSON, nullable=True)


from .join_fence_model import MemoryJoinFence  # noqa: E402,F401
