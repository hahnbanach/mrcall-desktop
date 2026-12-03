"""Identity evidence: what lets two memories be called the same subject.

Checked against the actual inputs, never against a proposal's own claim of
confidence or evidence. What counts depends on the family, because the same
overlap means different things:

- a PERSON uses contact identifiers from the structured subject and each
  candidate's own header. Conflicting personal addresses override a shared
  phone. A common mailbox with conflicting names cannot establish identity.
  Where the interpretation is ambiguous, a new duplicate also needs review.
- a COMPANY or FACT may rely on any shared structured identifier — the
  retrieval tokens, names included: a name, a domain or a switchboard
  genuinely does identify the company, and that is what keeps the
  duplicate-CREATE gate live for an extracted company that states a name and
  no address.

The count the role was shown (``shared_identifiers``) is retrieval-side
information for every family; the verdict is this module's, and a PERSON
candidate sharing only a name shows a count of one and is not corroborated.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import Enum
from typing import Iterable, List, Optional

from .candidates import event_identifiers, lid_token, parse_header, parse_identifiers
from .contracts import (
    COMPANY,
    CREATE,
    MERGE,
    PERSON,
    REQUIRED_FAMILY,
    UPDATE,
    Candidate,
    MemoryEvent,
)
from .wiring import parse_identifiers_block, typed_identifiers


class PersonMatch(Enum):
    SAME = "same"
    NO_MATCH = "no_match"
    AMBIGUOUS = "ambiguous"


@dataclass(frozen=True)
class PersonIdentity:
    names: frozenset[str]
    emails: frozenset[str]
    numbers: frozenset[tuple[str, str]]
    shared: frozenset[tuple[str, str]] = frozenset()

    @classmethod
    def from_fields(
        cls, names: Iterable[Optional[str]], identifiers: Iterable[tuple[str, str]]
    ) -> PersonIdentity:
        from zylch.workers.memory import _normalise_phone

        emails = set()
        numbers = set()
        shared = set()
        for typed_kind, value in identifiers:
            kind = typed_kind.removeprefix("shared_")
            if kind == "email":
                normal = value.strip().casefold()
                emails.add(normal)
            elif kind in ("lid", "phone"):
                normal = lid_token(value) if kind == "lid" else _normalise_phone(value)
                if not normal:
                    continue
                numbers.add((kind, normal))
            else:
                continue
            if typed_kind != kind:
                shared.add((kind, normal))
        return cls(
            frozenset(" ".join(n.casefold().split()) for n in names if n and n.strip()),
            frozenset(emails),
            frozenset(numbers),
            frozenset(shared),
        )

    @classmethod
    def from_content(cls, content: str) -> PersonIdentity:
        header = parse_header(content)
        aliases = (header.get("aliases") or header.get("alias") or "").split(",")
        return cls.from_fields([header.get("name"), *aliases], parse_identifiers_block(content))

    @classmethod
    def from_event(cls, event: MemoryEvent) -> PersonIdentity:
        name = event.subject_hint.name if event.subject_hint else None
        return cls.from_fields([name], typed_identifiers(event))

    @property
    def contacts(self):
        return self.numbers | {("email", address) for address in self.emails}

    def combined(self, other: PersonIdentity) -> PersonIdentity:
        return PersonIdentity(
            self.names | other.names,
            self.emails | other.emails,
            self.numbers | other.numbers,
            self.shared | other.shared,
        )

    def supports_result(self, result: PersonIdentity, *, complete: bool) -> bool:
        for supported, proposed in (
            (self.names, result.names),
            (self.emails, result.emails),
            (self.numbers, result.numbers),
        ):
            if (complete or supported) and not proposed <= supported:
                return False
            if complete and supported and not proposed:
                return False
        return True

    def compare(self, other: PersonIdentity) -> PersonMatch:
        same_name = bool(self.names & other.names)
        excluded = self.shared | other.shared
        excluded_emails = {value for kind, value in excluded if kind == "email"}
        left_emails, right_emails = self.emails - excluded_emails, other.emails - excluded_emails
        left_numbers, right_numbers = self.numbers - excluded, other.numbers - excluded
        shared_number = bool(left_numbers & right_numbers)
        shared_email = bool(left_emails & right_emails)
        number_kinds = {k for k, _ in left_numbers} & {k for k, _ in right_numbers}
        if shared_email:
            if self.names and other.names and not same_name:
                if number_kinds and not shared_number:
                    return PersonMatch.NO_MATCH
                return PersonMatch.AMBIGUOUS
            if not shared_number and (
                number_kinds or (left_emails - right_emails and right_emails - left_emails)
            ):
                return PersonMatch.AMBIGUOUS
            return PersonMatch.SAME
        if shared_number and same_name and not (left_emails and right_emails):
            left_extra = {kind for kind, _ in left_numbers - right_numbers}
            right_extra = {kind for kind, _ in right_numbers - left_numbers}
            return PersonMatch.AMBIGUOUS if left_extra & right_extra else PersonMatch.SAME
        common_group = (self.emails & other.emails & excluded_emails) or (
            self.numbers & other.numbers & excluded
        )
        if common_group and not (left_emails and right_emails) and not number_kinds:
            return PersonMatch.AMBIGUOUS
        return PersonMatch.NO_MATCH


def retain_attribution(event, proposal, candidates, observed):
    if proposal.entity_type != PERSON or proposal.action not in (CREATE, UPDATE, MERGE):
        return proposal
    from zylch.workers.memory import retain_shared_contacts

    source = observed.supported_header if observed else PersonIdentity.from_event(event)
    required = set(source.shared)
    shared = set(required)
    replaced = set()
    if observed and observed.replacement:
        replacement_kinds = {kind for kind, _ in observed.replacement}
        previous = PersonIdentity.from_fields([], observed.personal)
        replaced = {(kind, value) for kind, value in previous.contacts if kind in replacement_kinds}
    targets = {target.blob_id for target in proposal.write_set}
    for candidate in candidates:
        prior = PersonIdentity.from_content(candidate.content).shared
        shared.update(prior)
        if candidate.blob_id in targets:
            required.update(prior - replaced)
    shared.update(PersonIdentity.from_content(proposal.content).shared)
    content = retain_shared_contacts(proposal.content, shared, required)
    return replace(proposal, content=content) if content != proposal.content else proposal


def person_match(event: MemoryEvent, candidate: Candidate) -> PersonMatch:
    return PersonIdentity.from_event(event).compare(PersonIdentity.from_content(candidate.content))


def same_person_pair(first: Candidate, second: Candidate) -> bool:
    left = PersonIdentity.from_content(first.content)
    right = PersonIdentity.from_content(second.content)
    return left.compare(right) is PersonMatch.SAME


def corroborates(event: MemoryEvent, candidate: Candidate, entity_type: Optional[str]) -> bool:
    """Is there real identity evidence between this observation and this row?"""
    if entity_type == PERSON:
        return person_match(event, candidate) is PersonMatch.SAME
    shared = event_identifiers(event) & parse_identifiers(candidate.content)
    return bool(shared)


def conflicting_creates(
    event: MemoryEvent, proposal, candidates: Iterable[Candidate]
) -> List[tuple[Candidate, PersonMatch]]:
    """Existing entities for which a second row would be duplicate or ambiguous."""
    if proposal.entity_type not in (PERSON, COMPANY):
        return []
    family = REQUIRED_FAMILY[proposal.entity_type]
    found = []
    for candidate in candidates:
        same_family = candidate.namespace.split(":", 1)[0].strip().lower() == family
        stated = (candidate.entity_type or "").strip().upper()
        if not same_family or (stated and stated != proposal.entity_type):
            continue
        if proposal.entity_type == PERSON:
            match = person_match(event, candidate)
            if match in (PersonMatch.SAME, PersonMatch.AMBIGUOUS):
                found.append((candidate, match))
        elif corroborates(event, candidate, proposal.entity_type):
            found.append((candidate, PersonMatch.SAME))
    return found


def duplicate_candidates(
    event: MemoryEvent, proposal, candidates: Iterable[Candidate]
) -> List[Candidate]:
    return [
        candidate
        for candidate, match in conflicting_creates(event, proposal, candidates)
        if match is PersonMatch.SAME
    ]


__all__ = [
    "PersonIdentity",
    "PersonMatch",
    "corroborates",
    "conflicting_creates",
    "duplicate_candidates",
    "same_person_pair",
]
