"""What a blob storage reads, kept apart from what it writes.

Every method here opens a session, filters through the one visibility
predicate (:func:`zylch.memory.scope.blob_visible`) and returns rows or
dictionaries. None of them writes, none of them needs a permit, and none of
them is a transaction boundary a caller has to respect — which is exactly why
they can live apart from :class:`~zylch.memory.blob_storage.BlobStorage`'s
writers without changing what any caller sees: ``BlobStorage`` inherits them.

The split is the engine's 500-line rule, applied by responsibility: milestone 5
made every writer retain the text it replaces, and the file that owns the
writers is the file that grew.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from zylch.storage.models import Blob, BlobSentence

from .company_key import require_company_key
from .scope import blob_visible, sentences_in_scope

#: The kinds a listed entity record can have, in the order counts report them.
ENTITY_KINDS = ("person", "company", "other", "unstated")
#: Stated types that make an entity-family row a working rule, not a record.
RULE_TYPES = frozenset({"STYLE", "TEMPLATE"})
_STATED_KINDS = {"PERSON": "person", "COMPANY": "company"}


class BlobReads:
    """Read-only queries over one owner's view of a company store.

    Expects ``self._get_session`` from the concrete storage class.
    """

    def visible_target(self, session: Session, blob_id: str, owner_id: str) -> Optional[Blob]:
        """The live ORM row for a visible blob, inside the caller's transaction.

        The semantic commit re-reads its target here AFTER taking the write
        lock, so the version it compares against is the version it writes over
        — not the one it read seconds ago while a model was thinking.
        """
        key = require_company_key()
        return (
            session.query(Blob)
            .filter(Blob.id == blob_id, blob_visible(owner_id, key))
            .one_or_none()
        )

    def get_blob(self, blob_id: str, owner_id: str) -> Optional[Dict[str, Any]]:
        """Get a blob by id, if this owner may see it."""
        key = require_company_key()
        with self._get_session() as session:
            blob = (
                session.query(Blob)
                .filter(Blob.id == blob_id, blob_visible(owner_id, key))
                .one_or_none()
            )
            from zylch.qonto.provenance import annotate

            return annotate(session, key, blob.to_dict()) if blob else None

    def list_blobs(
        self,
        owner_id: str,
        limit: int = 10,
    ) -> List[Dict[str, Any]]:
        """Recent blobs visible to this owner, newest update first."""
        key = require_company_key()
        with self._get_session() as session:
            rows = (
                session.query(Blob)
                .filter(blob_visible(owner_id, key))
                .order_by(Blob.updated_at.desc())
                .limit(limit)
                .all()
            )
            from zylch.qonto.provenance import annotate, excluded_blob_ids

            excluded = excluded_blob_ids(session, key)
            return [annotate(session, key, r.to_dict(), excluded=excluded) for r in rows]

    def list_entity_records(
        self,
        owner_id: str,
        kind: Optional[str] = None,
        after: Optional[str] = None,
        limit: int = 100,
    ) -> Dict[str, Any]:
        """One page of the people and companies this owner may see, with counts.

        The population is the entity family (``user:``) of the bound company
        that :func:`blob_visible` admits. A row whose header states a working
        rule (``Entity type: STYLE`` or ``TEMPLATE``, or ``Scope: account``) is
        held back and only counted: older stores still file rules there, and
        a colleague's rule is not this owner's to read. Every other row is
        listed in ascending id order with its stated kind — ``person``,
        ``company``, ``other`` (``stated_type`` keeps the text) or
        ``unstated`` — and its full content. ``kind`` narrows the page to
        people or companies; the counts always cover the whole population.
        One read transaction yields the page, the counts and the store's
        ``mutation_seq`` from the same snapshot, so a caller comparing
        ``mutation_seq`` across pages learns whether memory changed during
        its reading. Reads only: no model, no write.
        """
        from zylch.memory.mnemonic.candidates import parse_header
        from zylch.qonto.provenance import annotation, excluded_blob_ids
        from zylch.storage.models import MemoryMeta

        key = require_company_key()
        counts = {name: 0 for name in ENTITY_KINDS}
        held_back = 0
        records: List[Dict[str, Any]] = []
        more = False
        with self._get_session() as session:
            seq = session.query(MemoryMeta.mutation_seq).filter(MemoryMeta.id == 1).scalar()
            excluded = excluded_blob_ids(session, key)
            rows = (
                session.query(Blob.id, Blob.content, Blob.created_at, Blob.updated_at)
                .filter(blob_visible(owner_id, key), Blob.namespace.like("user:%"))
                .order_by(Blob.id)
                .yield_per(500)
            )
            for row in rows:
                content = row.content or ""
                header = parse_header(content)
                stated = (header.get("entity type") or "").strip()
                if (
                    stated.upper() in RULE_TYPES
                    or (header.get("scope") or "").strip().lower() == "account"
                ):
                    held_back += 1
                    continue
                row_kind = _STATED_KINDS.get(stated.upper(), "other" if stated else "unstated")
                counts[row_kind] += 1
                blob_id = str(row.id)
                if after is not None and blob_id <= after:
                    continue
                if kind is not None and row_kind != kind:
                    continue
                if len(records) == limit:
                    more = True
                    continue
                record: Dict[str, Any] = {
                    "id": blob_id,
                    "kind": row_kind,
                    "stated_type": stated,
                    "content": content,
                    "created_at": row.created_at.isoformat() if row.created_at else None,
                    "updated_at": row.updated_at.isoformat() if row.updated_at else None,
                }
                if key in content:
                    # Every field derived from the text goes, the stated type too.
                    record["content"] = None
                    record["stated_type"] = ""
                    record["withheld"] = "protected binding data"
                record.update(annotation(blob_id, excluded))
                records.append(record)
        return {
            "records": records,
            "next_cursor": records[-1]["id"] if more else None,
            "counts": {**counts, "total": sum(counts.values())},
            "held_back_rules": held_back,
            "mutation_seq": int(seq or 0),
        }

    def other_owners_present(self, owner_id: str) -> bool:
        """Has any OTHER account contributed to this company's memory?

        Decides what a per-account reset may remove: a store with a single
        contributor is that account's own company, and the account is its
        key holder.
        """
        key = require_company_key()
        with self._get_session() as session:
            other = (
                session.query(Blob.owner_id)
                .filter(Blob.company_key == key, Blob.owner_id != owner_id)
                .limit(1)
                .first()
            )
            return other is not None

    def get_stats(self, owner_id: str) -> Dict[str, Any]:
        """Memory statistics over what this owner may see."""
        key = require_company_key()
        with self._get_session() as session:
            blobs = (
                session.query(Blob.id, Blob.namespace, Blob.content)
                .filter(blob_visible(owner_id, key))
                .all()
            )
            visible_ids = [str(b.id) for b in blobs]
            sentence_count = (
                session.query(func.count(BlobSentence.id))
                .filter(sentences_in_scope(key), BlobSentence.blob_id.in_(visible_ids))
                .scalar()
                if visible_ids
                else 0
            ) or 0

            namespaces = list(set(b.namespace for b in blobs))
            avg_sentences = sentence_count / len(blobs) if blobs else 0

            return {
                "total_blobs": len(blobs),
                "total_sentences": sentence_count,
                "namespaces": namespaces,
                "avg_blob_size": round(avg_sentences, 2),
            }
