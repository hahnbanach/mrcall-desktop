"""Structured subject conflicts at the mutation and consolidation boundaries."""

from dataclasses import replace

import pytest

from zylch.memory.mnemonic import contracts as c, pairs
from zylch.memory.mnemonic.proposals import Proposal, WriteTarget
from zylch.memory.mnemonic.validator import validate

from .test_mnemonic_evidence import _create_person, _person_candidate, _person_event


def update(target, content):
    return Proposal(
        c.UPDATE,
        c.PERSON,
        c.ENTITY_SCOPE,
        content,
        (WriteTarget(target.blob_id, target.updated_at),),
    )


@pytest.mark.parametrize(
    "name,email,phone",
    [
        ("Eden Cook", "eden.second@elm.example", "+12025550187"),
        ("Taylor Kane", "eden@elm.example", "+12025550189"),
        ("Eden Cook", "ed.en@elm.example", "+12025550187"),
    ],
)
def test_independent_people_keep_separate_rows_even_when_a_route_is_shared(name, email, phone):
    first = _person_candidate(
        "first", "Eden Cook", "Email: eden@elm.example", "Phone: +12025550187"
    )
    second = _person_candidate("second", name, f"Email: {email}", f"Phone: {phone}")
    event = _person_event(
        c.SubjectHint(name=name, email=email, phone=phone), "Second person's order."
    )
    create = _create_person(name, f"Email: {email}", f"Phone: {phone}")
    assert validate(event, create, [first]).ok
    assert not validate(
        event, update(first, first.content + "\nSecond person's order."), [first]
    ).ok
    records = [
        dict(id=row.blob_id, content=row.content, updated_at=row.updated_at)
        for row in (first, second)
    ]
    pair = pairs.pair_event(event.owner_id, event.company_key, *records)
    assert not pairs.has_evidence(pair, first, second)
    merge = Proposal(
        c.MERGE,
        c.PERSON,
        c.ENTITY_SCOPE,
        first.content,
        (
            WriteTarget("first", first.updated_at, "keeper"),
            WriteTarget("second", second.updated_at, "donor"),
        ),
        declared_effects=("alias:second->first",),
    )
    assert not validate(pair, merge, [first, second]).ok


def test_a_mailbox_with_two_names_requires_review_until_an_alias_is_supported():
    target = _person_candidate("first", "Eden Cook", "Email: eden@elm.example")
    event = _person_event(
        c.SubjectHint(name="Ed Cook", email="eden@elm.example"), "The offer is EUR 140."
    )
    add = _create_person("Ed Cook", "Email: eden@elm.example")
    assert not validate(event, add, [target]).ok
    assert not validate(event, update(target, target.content), [target]).ok
    annotated = replace(target, content=target.content.replace("#ABOUT", "Alias: Ed Cook\n#ABOUT"))
    assert not validate(event, add, [annotated]).ok
    assert validate(event, update(annotated, annotated.content), [annotated]).ok
    assert validate(event, update(annotated, add.content), [annotated]).ok


def test_a_contact_email_mentioned_by_another_person_is_never_their_identity():
    target = _person_candidate("first", "Eden Cook", "Email: eden@elm.example")
    target = replace(
        target, content=target.content + "\nHer colleague also uses eden.second@elm.example."
    )
    event = _person_event(
        c.SubjectHint(name="Eden Cook", email="eden.second@elm.example"), "A separate contact."
    )
    assert validate(
        event, _create_person("Eden Cook", "Email: eden.second@elm.example"), [target]
    ).ok
    assert not validate(event, update(target, target.content), [target]).ok


def test_a_missing_old_name_cannot_hide_a_contradictory_contact():
    target = _person_candidate("first", "", "Email: first@elm.example")
    event = _person_event(
        c.SubjectHint(name="Ed Cook", email="second@elm.example"), "The offer is EUR 140."
    )
    add = _create_person("Ed Cook", "Email: second@elm.example")
    assert not validate(event, update(target, add.content), [target]).ok


def test_a_documented_email_change_preserves_the_person_and_an_explicit_correction():
    original = _person_candidate("first", "Eden Cook", "Email: first@elm.example")
    event = _person_event(
        c.SubjectHint(
            name="Eden Cook",
            identifiers=(("email", "first@elm.example"), ("email", "new@elm.example")),
        ),
        "Eden has replaced the first address with a new one.",
    )
    corrected = _create_person("Eden Cook", "Email: new@elm.example")
    assert validate(event, update(original, corrected.content), [original]).ok
    assert not validate(event, corrected, [original]).ok
    human = replace(
        event,
        caller_class=c.OPERATOR_DELEGATED,
        origin=c.INTERACTIVE,
        source_kind="chat",
        subject_hint=c.SubjectHint(target_blob_id=original.blob_id),
        explicit_request=True,
    )
    assert validate(human, update(original, corrected.content), [original]).ok


def test_create_and_update_cannot_relabel_the_observed_subject_in_the_result():
    observed = _person_candidate(
        "taylor", "Taylor Kane", "Email: team@elm.example", "Phone: +12025550189"
    )
    stranger = _person_candidate(
        "eden", "Eden Cook", "Email: team@elm.example", "Phone: +12025550187"
    )
    source = _person_event(
        c.SubjectHint(name="Taylor Kane", email="team@elm.example", phone="+12025550189"),
        "Taylor requests a quote.",
    )
    source = replace(source, suggestion=observed.content)
    for result in (
        stranger.content,
        stranger.content.replace("Name: Eden Cook", "Name: Taylor Kane"),
        observed.content.replace("#ABOUT", "Alias: Eden Cook\n#ABOUT"),
        observed.content.replace("team@elm.example", "team@elm.example, stranger@elm.example"),
    ):
        create = replace(_create_person("Taylor Kane"), content=result)
        assert not validate(source, create, [stranger]).ok
        assert not validate(source, update(observed, result), [observed, stranger]).ok


def test_a_merge_cannot_replace_both_people_with_another_subject():
    first = _person_candidate("first", "Taylor Kane", "Email: taylor@elm.example")
    second = replace(first, blob_id="second")
    stranger = _person_candidate("eden", "Eden Cook", "Email: eden@elm.example")
    records = [
        dict(id=row.blob_id, content=row.content, updated_at=row.updated_at)
        for row in (first, second)
    ]
    event = pairs.pair_event("owner", "company", *records)
    merge = Proposal(
        c.MERGE,
        c.PERSON,
        c.ENTITY_SCOPE,
        first.content,
        (
            WriteTarget("first", first.updated_at, "keeper"),
            WriteTarget("second", second.updated_at, "donor"),
        ),
        declared_effects=("alias:second->first",),
    )
    assert pairs.has_evidence(event, first, second)
    assert validate(event, merge, [first, second]).ok
    assert not validate(event, replace(merge, content=stranger.content), [first, second]).ok


def test_unclassified_common_mailbox_with_conflicting_personal_contacts_cannot_merge():
    first = _person_candidate(
        "first", "Eden Cook", "Email: one@elm.example, desk@elm.example", "Phone: +12025550187"
    )
    second = _person_candidate(
        "second", "Eden Cook", "Email: two@elm.example, desk@elm.example", "Phone: +12025550199"
    )
    members = [
        dict(id=c.blob_id, content=c.content, updated_at=c.updated_at) for c in (first, second)
    ]
    event = pairs.pair_event("owner", "company", *members)
    assert not pairs.has_evidence(event, first, second)


def test_unclassified_common_number_with_other_conflicting_numbers_cannot_merge():
    first = _person_candidate("first", "Eden Cook", "Phone: +12025550180, +12025550181")
    second = _person_candidate("second", "Eden Cook", "Phone: +12025550180, +12025550182")
    members = [
        dict(id=c.blob_id, content=c.content, updated_at=c.updated_at) for c in (first, second)
    ]
    event = pairs.pair_event("owner", "company", *members)
    assert not pairs.has_evidence(event, first, second)
