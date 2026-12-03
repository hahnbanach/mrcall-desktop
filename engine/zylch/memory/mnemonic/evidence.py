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

from dataclasses import dataclass
from enum import Enum
from typing import Iterable, List, Optional

from .candidates import event_identifiers, lid_token, parse_header, parse_identifiers
from .contracts import COMPANY, PERSON, REQUIRED_FAMILY, Candidate, MemoryEvent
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

    @classmethod
    def from_fields(
        cls, names: Iterable[Optional[str]], identifiers: Iterable[tuple[str, str]]
    ) -> PersonIdentity:
        from zylch.workers.memory import _normalise_phone

        emails = set()
        numbers = set()
        for kind, value in identifiers:
            if kind == "email":
                emails.add(value.strip().casefold())
            elif kind in ("lid", "phone"):
                normal = lid_token(value) if kind == "lid" else _normalise_phone(value)
                if normal:
                    numbers.add((kind, normal))
        return cls(
            frozenset(" ".join(n.casefold().split()) for n in names if n and n.strip()),
            frozenset(emails),
            frozenset(numbers),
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

    def combined(self, other: PersonIdentity) -> PersonIdentity:
        return PersonIdentity(
            self.names | other.names, self.emails | other.emails, self.numbers | other.numbers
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
        shared_email = bool(self.emails & other.emails)
        shared_number = bool(self.numbers & other.numbers)
        if shared_email:
            if self.names and other.names and not same_name:
                kinds = {kind for kind, _ in self.numbers} & {kind for kind, _ in other.numbers}
                if kinds and not shared_number:
                    return PersonMatch.NO_MATCH
                return PersonMatch.AMBIGUOUS
            return PersonMatch.SAME
        if shared_number and same_name and not (self.emails and other.emails):
            return PersonMatch.SAME
        return PersonMatch.NO_MATCH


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
