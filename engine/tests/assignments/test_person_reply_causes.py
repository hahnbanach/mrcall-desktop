"""Every reason a person may be told that no draft was created, and the drafts already in the folder."""

import pytest

from mail_fixture import ROOT
from native_mailbox import OWNER, NativeMailbox, parsed
from person_reply_fixture import (  # noqa: F401 (fixtures)
    CUSTOMER, add_mail, journey, people, person, put_draft, scheduled, table, text_of, the_draft, withdraw_instructions)
from zylch.email.mailbox_errors import MailboxProviderError
from zylch.services.mailbox_draft_mime import build, handle

OTHER = "<another-mail@example.test>"


def saved(target=ROOT, **fields):
    """The bytes of a draft that answers one mail, as Gmail or the engine leaves it."""
    return build(OWNER, **{**dict(to=[CUSTOMER], subject="Re: Saved", body="Already here", in_reply_to=target,
                                  references=[target]), **fields})


def multipart(raw=None, attachment=False):
    message = parsed(raw or saved(bcc=["boss@example.test"]))
    message.add_alternative("<p>Already here</p>", subtype="html")
    if attachment:
        message.add_attachment(b"%PDF", maintype="application", subtype="pdf", filename="offer.pdf")
    return message.as_bytes()


def malformed(target):
    """A draft whose strict reading fails: a broken recipient list and an unfinished multipart."""
    return (f"From: {OWNER}\r\nTo: broken <\r\nSubject: Mine\r\n" + (f"In-Reply-To: {target}\r\n" if target else "")
            + "Content-Type: multipart/alternative; boundary=never\r\n\r\nno parts here\r\n").encode()


def refused(result, cause, detail=None):
    assert (result["ok"], result.get("cause")) == (False, cause), result
    if detail is not None:
        assert result["detail"] == detail
    return result


# The mail

def test_a_source_outside_the_thread_offers_the_mails_that_can_be_answered(person):
    elsewhere = add_mail(1, thread="<elsewhere@example.test>")
    newest = add_mail(2)
    for source in (elsewhere, "00000000-0000-0000-0000-000000000000"):
        result = refused(person.ask(source_email_id=source), "source_unknown", "exact_source_required")
        assert [row["id"] for row in result["answerable"]] == [newest, person.source] and result["source"] is None
    assert not NativeMailbox.drafts and not person.model.calls


def test_own_mail_and_unusable_senders_offer_the_other_mails(person):
    ours = add_mail(1, sender=OWNER)
    result = refused(person.ask(source_email_id=ours), "source_own_address")
    assert [row["id"] for row in result["answerable"]] == [person.source] and result["source"]["id"] == ours
    refused(person.ask(source_email_id=person.source, own_addresses=[CUSTOMER]), "source_own_address")
    for sender in ("one@example.test, two@example.test", "", None):
        person.change(from_email=sender)
        refused(person.ask(source_email_id=person.source), "source_sender_unusable")


def test_a_thread_without_mail_from_outside(person):
    person.change(from_email=OWNER)
    assert refused(person.ask(), "no_answerable_mail")["answerable"] == []


def test_a_certified_receipt_points_to_the_mail_it_is_about(person):
    receipt = add_mail(1, sender="posta-certificata@provider.test",
                       pec_markers={"kind": "receipt", "reference_message_id": ROOT})
    result = refused(person.ask(source_email_id=receipt), "certified_receipt")
    assert result["refers_to"]["id"] == person.source and result["refers_to"]["answerable"] is True
    person.change(receipt, pec_markers={"kind": "receipt", "reference_message_id": OTHER})
    assert refused(person.ask(source_email_id=receipt), "certified_receipt")["refers_to"] is None


@pytest.mark.parametrize("values", [
    {"pec_markers": {"kind": "transport"}}, {"from_email": "posta-certificata@provider.test"},
], ids=["unwrapped-without-original", "stored-before-unwrapping"])
def test_a_certified_envelope_without_its_original(person, values):
    other = add_mail(1)
    person.change(**values)
    result = refused(person.ask(source_email_id=person.source), "certified_original_unavailable")
    assert [row["id"] for row in result["answerable"]] == [other]


def test_the_mail_being_answered_changes_meanwhile(person):
    person.during(lambda: person.change(body_plain="Rewritten"))
    result = refused(person.ask(source_email_id=person.source), "source_changed", "source_changed_before_mailbox_effect")
    assert result["unsaved_body"] == "The requested answer." and not NativeMailbox.drafts


# The parameters

@pytest.mark.parametrize("params,cause,detail", [
    ({"body": " \n"}, "text_empty", "bounded_plain_draft_body_required"),
    ({"body": "é" * 32769}, "text_too_large", "bounded_plain_draft_body_required"),
    ({"request_text": "x" * 16385}, "request_too_large", "bounded_request_required"),
    ({"cc": ["ada@example.test", "not an address"]}, "cc_invalid", "invalid_recipients_cc_2"),
    ({"cc": ["a@example.test b@example.test"]}, "cc_invalid", "invalid_recipients_cc_1"),
    ({"cc": ["", "ada@example.test", "bo@example..test"]}, "cc_invalid", "invalid_recipients_cc_3"),
    ({"request_key": "short"}, "request_key_conflict", "stable_request_key_required"),
], ids=["empty", "long-text", "long-request", "cc-words", "cc-two-in-one", "cc-empty-label", "short-key"])
def test_a_value_the_person_can_correct(person, params, cause, detail):
    refused(person.ask(source_email_id=person.source, **params), cause, detail)
    assert not person.model.calls and not NativeMailbox.drafts and not table("operator_reply_operations")


@pytest.mark.parametrize("params", [
    {"body": 7}, {"body": "x", "request_text": "y"}, {"cc": "ada@example.test"}, {"cc": [7]}, {"check": "yes"},
    {"replace_draft_id": 7}, {"replace_draft_id": " "}, {"own_addresses": ["a@example.test"] * 101},
    {"own_addresses": "a"}, {"source_email_id": 7}, {"request_text": []}, {"instruction_versions": {}},
    {"instruction_versions": [7]}, {"recover_only": 1}, {"mode": "later"}, {"thread_key": 7}, {"unknown": 1}])
def test_a_wrong_type_is_an_invalid_parameter(person, params):
    assert person.respond(**params)["error"]["code"] == -32602


@pytest.mark.parametrize("params", [
    {"body": "x"}, {"cc": []}, {"replace_draft_id": "x"}, {"check": False}, {"own_addresses": []},
    {"source_email_id": None}, {"cc": 7}])
def test_a_scheduled_request_carries_no_option_of_a_person(person, params):
    origin = {"operator_origin": "scheduled_operator", "operator_origin_version": 1}
    assert person.respond(**{"source_email_id": person.source, **origin, **params})["error"]["code"] == -32602
    assert not person.model.calls and not NativeMailbox.drafts


# The instructions, the model and the profile

def test_instructions_missing_or_changed(person):
    stale = [{"path": "procedures.md", "revision": 9, "sha256": "0" * 64}]
    refused(person.ask(source_email_id=person.source, instruction_versions=stale), "instructions_changed",
            "current_instruction_versions_required")

    def publish():
        import base64
        from zylch.services import project_store
        project_store.write(person.env.space, "operator-instructions", "procedures.md",
                            base64.b64encode(b"New rules.").decode(), 1, "fixture")

    person.during(publish)
    result = refused(person.ask(source_email_id=person.source), "instructions_changed")
    assert result["unsaved_body"] == "The requested answer."
    withdraw_instructions()
    refused(person.ask(source_email_id=person.source), "instructions_missing",
            "published_identity_and_procedures_required")
    assert len(person.model.calls) == 1 and not NativeMailbox.drafts


def test_budget_and_provider_failures(person):
    person.model.status = 500
    refused(person.ask(source_email_id=person.source), "provider_error", "reply_generation_provider_error")
    person.model.status, person.model.client.model = 200, "unpriced-fixture-model"
    refused(person.ask(source_email_id=person.source), "budget_reached", "reply_generation_budget_or_provider_refusal")
    assert not NativeMailbox.drafts


@pytest.mark.parametrize("answer,stop,cause", [
    ('{"body": "The first half of', "max_tokens", "generation_cut_off"),
    ("I cannot help.", "end_turn", "generation_unusable"),
    ('{"body": " ", "reason": "The price is missing.", "missing_facts": ["Price"]}', "end_turn", "generation_unusable"),
    ('{"body": "a", "body": "b"}', "end_turn", "generation_unusable"),
    ('{"body": "' + "x" * 65537 + '"}', "end_turn", "generation_unusable"),
], ids=["cut-off", "prose", "no-text", "two-texts", "too-long"])
def test_an_answer_without_a_usable_text(person, answer, stop, cause):
    person.answer(answer, stop_reason=stop)
    result = refused(person.ask(source_email_id=person.source), cause)
    assert not NativeMailbox.drafts
    if "price" in answer:
        assert result["review"] == {"reason": "The price is missing.", "missing_facts": ["Price"]}


def test_the_profile_is_not_the_one_of_the_mailbox(person, monkeypatch):
    from zylch.services import request_policy, task_assignment_evidence
    from zylch.services.task_assignment_types import AssignmentError
    with request_policy.policy_scope("read_only"):
        refused(person.ask(source_email_id=person.source), "profile_mismatch")

    def denied():
        raise AssignmentError("Verified profile session required")
    monkeypatch.setattr(task_assignment_evidence, "admission", denied)
    refused(person.ask(source_email_id=person.source, check=True), "profile_mismatch", "Verified profile session required")


# The drafts already there

@pytest.mark.parametrize("params", [{}, {"body": "By hand."}], ids=["generated", "own-text"])
def test_a_draft_that_answers_the_mail_is_named_and_left_alone(person, params):
    existing = put_draft(saved(cc=["ada@example.test"]))
    result = refused(person.ask(source_email_id=person.source, **params), "draft_exists")
    assert result["state"] == "draft_exists" and result["existing_draft"]["id"] == existing
    assert result["existing_draft"]["to"] == [CUSTOMER] and result["existing_draft"]["cc"] == ["ada@example.test"]
    assert result["existing_draft"]["subject"] == "Re: Saved" and result["existing_draft"]["updated_at"]
    assert not person.model.calls and NativeMailbox.creates == 0 and text_of(the_draft()) == "Already here"


def test_a_broken_draft_of_another_mail_is_skipped(person):
    unnamed = put_draft(malformed(None), "unnamed")
    put_draft(malformed(OTHER), "of-another-mail")
    result = person.ask(source_email_id=person.source)
    assert result["ok"] and NativeMailbox.creates == 1, result
    assert result["warnings"] == [{"code": "draft_unreadable", "value": unnamed}]


def test_a_broken_draft_of_this_mail_is_named(person):
    existing = put_draft(malformed(ROOT))
    result = refused(person.ask(source_email_id=person.source), "draft_exists")
    assert result["existing_draft"]["id"] == existing and result["existing_draft"]["subject"] == "Mine"
    assert not person.model.calls


def test_a_draft_that_appears_meanwhile_keeps_the_written_text(person):
    person.during(lambda: put_draft(saved()))
    result = refused(person.ask(source_email_id=person.source), "draft_exists")
    assert result["unsaved_body"] == "The requested answer."
    assert result["existing_draft"]["id"] == handle(OWNER, "draft-by-hand") and NativeMailbox.creates == 0
    replaced = person.ask(source_email_id=person.source, body=result["unsaved_body"],
                          replace_draft_id=result["existing_draft"]["id"])
    assert replaced["ok"] and text_of(the_draft()) == "The requested answer."


def test_a_folder_that_cannot_be_read(person, monkeypatch):
    def fail(self, *, partial=False):
        raise MailboxProviderError("imap_inventory_incomplete")
    monkeypatch.setattr(NativeMailbox, "draft_headers", fail)
    result = person.ask(source_email_id=person.source, check=True)
    assert result["ok"] and any("may contain a draft" in w["code"] for w in result["warnings"])
    assert not person.model.calls


# --replace

@pytest.mark.parametrize("raw", [saved(bcc=["boss@example.test"]), multipart(),
                                 malformed(ROOT).replace(b"multipart/alternative; boundary=never", b"text/plain")],
                         ids=["plain", "multipart", "malformed"])
def test_replace_writes_the_whole_text_and_keeps_the_hidden_copy(person, raw):
    old = put_draft(raw)
    person.change(cc_email="ada@example.test")
    result = person.ask(source_email_id=person.source, replace_draft_id=old, body="A new text.")
    assert result["ok"], result
    assert (result["created"], result["replaced"]) == (False, old) and result["draft_id"] != old
    message = the_draft()
    assert not message.is_multipart() and text_of(message) == "A new text." and message["In-Reply-To"] == ROOT
    assert people(message, "To") == [CUSTOMER] and people(message) == ["ada@example.test"]
    assert result["bcc"] == people(message, "Bcc") == (["boss@example.test"] if b"boss" in raw else [])
    assert list(NativeMailbox.trash) == ["draft-by-hand"]


def test_replace_refuses_attachments_another_mail_and_a_lost_handle(person):
    attached = put_draft(multipart(attachment=True))
    result = refused(person.ask(source_email_id=person.source, replace_draft_id=attached), "named_draft_has_attachments",
                     "draft_attachments_not_supported")
    assert result["existing_draft"]["id"] == attached
    foreign = put_draft(saved(OTHER), "foreign")
    result = refused(person.ask(source_email_id=person.source, replace_draft_id=foreign), "named_draft_answers_another_mail")
    assert result["existing_draft"]["id"] == attached
    del NativeMailbox.drafts["draft-by-hand"]
    for lost in (attached, "imap:" + "0" * 64 + ":foreign", "draft-1"):
        result = refused(person.ask(source_email_id=person.source, replace_draft_id=lost), "named_draft_gone")
        assert result["existing_draft"] is None
    assert not person.model.calls and list(NativeMailbox.drafts) == ["foreign"]


def test_replace_of_a_draft_edited_meanwhile_returns_the_text(person, monkeypatch):
    old = put_draft(saved())

    def refuse(self, identifier, raw, **kwargs):
        raise MailboxProviderError("imap_draft_identity_changed", non_dispatch=True)
    monkeypatch.setattr(NativeMailbox, "update_draft", refuse)
    result = refused(person.ask(source_email_id=person.source, replace_draft_id=old, body="A new text."), "draft_not_saved",
                     "imap_draft_identity_changed")
    assert result["unsaved_body"] == "A new text." and text_of(the_draft()) == "Already here"


# The closed list

def test_every_internal_cause_has_a_cause_of_the_contract():
    from zylch.services import operator_reply_operations as shared
    from zylch.services.person_reply_result import CAUSES, CONTRACT, contract_cause
    names = shared._PRE_DISPATCH_REFUSALS | set(shared._PRE_DISPATCH_STAGES.values())
    assert not names - set(CAUSES), sorted(names - set(CAUSES))
    assert set(CAUSES.values()) <= CONTRACT
    assert contract_cause("a-new-name") == "generation_unusable"
    assert contract_cause("a-new-name", written=True) == "effect_unconfirmed"


def test_an_unknown_failure_keeps_its_internal_name(person, monkeypatch):
    from zylch.services import operator_reply_generation

    async def fail(context, request):
        raise RuntimeError("customer@example.test wrote something private")
    monkeypatch.setattr(operator_reply_generation, "generate_for_person", fail)
    refused(person.ask(source_email_id=person.source), "generation_unusable", "reply_generation_failed:RuntimeError")


def test_the_engine_declares_the_contract():
    import asyncio

    from zylch.rpc.methods import METHODS
    declared = asyncio.run(METHODS["system.capabilities"]({}, None))
    assert (declared["person_reply"], declared["mailbox_reply"]) == (1, 1)
