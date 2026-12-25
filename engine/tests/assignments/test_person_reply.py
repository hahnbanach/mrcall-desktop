"""A person who asks for a reply gets a draft, whatever the thread, its senders and the folder look like."""

import hashlib
import json

import pytest

from mail_fixture import ROOT
from native_mailbox import OWNER, NativeMailbox
from person_reply_fixture import (  # noqa: F401 (fixtures)
    CUSTOMER, add_mail, journey, people, person, put_draft, scheduled, table, text_of, the_draft, withdraw_instructions)
from test_mailbox_caller_journey import add_own_mailbox
from zylch.email.imap_client import _parse_message_bytes
from zylch.services.mailbox_draft_mime import build
from zylch.storage import database as db

ANSWER = {"body": "The requested answer.", "reason": "", "missing_facts": []}


def codes(result):
    return [warning["code"] for warning in result["warnings"]]


# Who receives it

@pytest.mark.parametrize("header,expected,warning", [
    ("Ada <ada@example.test>, bo@example.test", ["ada@example.test", "bo@example.test"], None),
    ("undisclosed-recipients:;", [], None),
    ("ada@example.test; Bo <bo@example.test>", ["ada@example.test", "bo@example.test"], "cc_read_leniently"),
    ('"Rossi, Ada <ada@example.test>, bo@example.test', ["ada@example.test", "bo@example.test"], "cc_read_leniently"),
    ("Sales @ Shop <ada@example.test>, bo@example.test", ["ada@example.test", "bo@example.test"], "cc_read_leniently"),
    ("Ada Rossi ada@example.test, bo@example.test", ["ada@example.test", "bo@example.test"], "cc_read_leniently"),
    ("Ada <ada@>, @example", [], "cc_unreadable"),
    # Read without an error, and refused by the header of the draft.
    ("Ada <ada@example.test>, Bo <bo@example..test>", ["ada@example.test"], "cc_read_leniently"),
    ("Ada <ada@example.test>, =?utf-8?q?bo?=@example.test", ["ada@example.test"], "cc_read_leniently"),
    ("Bo <bo@.example.test>", [], "cc_unreadable"),
    ("Ada <ada@example.test.>", ["ada@example.test"], None),
], ids=["ordinary", "nobody", "semicolons", "unclosed-quote", "at-sign-in-a-name", "no-brackets", "unreadable",
        "empty-label", "encoded-word", "only-empty-label", "final-dot"])
def test_a_malformed_cc_keeps_every_readable_person(person, header, expected, warning):
    person.change(cc_email=header)
    result = person.ask(source_email_id=person.source)
    assert result["ok"], result
    assert sorted(people(the_draft())) == expected
    assert sorted(result["cc"]) == expected and result["to"] == [CUSTOMER]
    assert [row for row in result["warnings"] if row["code"].startswith("cc_")] == (
        [{"code": warning, "value": header}] if warning else [])


def test_another_mailbox_of_the_profile_is_not_copied(person):
    add_own_mailbox("second@other-domain.test")
    person.change(cc_email="ada@example.test, Second@other-domain.test")
    assert person.ask(source_email_id=person.source)["ok"]
    assert people(the_draft()) == ["ada@example.test"]


def test_two_cc_headers_are_both_stored():
    stored = _parse_message_bytes(b"Message-ID: <two@example.test>\r\nFrom: customer@example.test\r\n"
                                  b"To: alice@example.test\r\nCc: Ada <ada@example.test>\r\n"
                                  b"Cc: bo@example.test\r\nSubject: Two\r\n\r\nText\r\n")
    assert stored["cc_email"] == stored["cc"] == "Ada <ada@example.test>, bo@example.test"


def test_a_person_replaces_or_empties_the_copied_people(person):
    person.change(cc_email="ada@example.test")
    named = person.ask(source_email_id=person.source, cc=["Bo <bo@example.test>", "BO@example.test", "ed@example.test"])
    assert named["cc"] == people(the_draft()) == ["bo@example.test", "ed@example.test"]
    NativeMailbox.drafts.clear()
    nobody = person.ask(source_email_id=person.source, cc=[])
    assert nobody["ok"] and nobody["cc"] == people(the_draft()) == []


# Which mail it answers

def test_the_newest_answerable_mail_is_chosen_and_an_older_one_can_be_named(person):
    other = add_mail(1, sender="other@example.test")
    add_mail(2, sender=OWNER)
    add_mail(3, sender="partner@example.test")
    chosen = person.ask(own_addresses=["Partner@example.test"])
    assert chosen["ok"] and chosen["source"]["id"] == other and people(the_draft(), "To") == ["other@example.test"]
    assert [row["own"] for row in chosen["newer_messages"]] == [True, True] and "already_answered" in codes(chosen)
    NativeMailbox.drafts.clear()
    person.model.calls.clear()
    named = person.ask(source_email_id=person.source)
    assert named["ok"] and people(the_draft(), "To") == [CUSTOMER]
    assert [row["from_email"] for row in named["newer_messages"]][-3:] == [
        "other@example.test", OWNER, "partner@example.test"]
    assert the_draft()["In-Reply-To"] == ROOT and person.sent_context()["source"]["id"] == person.source


def test_two_mails_in_one_second_are_not_an_error(person):
    from datetime import datetime
    first = add_mail(1, date=datetime(2026, 10, 9))
    second = add_mail(2, date=datetime(2026, 10, 9))
    result = person.ask()
    assert result["ok"] and result["source"]["id"] == max(first, second)


@pytest.mark.parametrize("own_text", [False, True])
def test_certified_mail_is_answered_on_the_original_inside_its_envelope(person, own_text):
    person.change(original_message_id="<original@customer.test>", pec_markers={"kind": "transport"})
    result = person.ask(source_email_id=person.source, **({"body": "By hand."} if own_text else {}))
    assert result["ok"], result
    assert the_draft()["In-Reply-To"] == "<original@customer.test>"
    assert str(the_draft()["References"]).split()[-1] == "<original@customer.test>"
    assert {"code": "certified_source", "value": CUSTOMER} in result["warnings"]


def test_an_unusual_message_id_and_a_folded_subject_still_get_a_draft(person):
    person.change(message_id_header="<a@b@example.test>", thread_id=ROOT, subject="A long subject\r\n folded",
                  references="garbage <a@b>,<c@d>")
    result = person.ask(source_email_id=person.source)
    assert result["ok"], result
    assert the_draft()["In-Reply-To"] == "<a@b@example.test>" and str(the_draft()["References"]).split() == [ROOT, "<a@b>", "<c@d>"]
    assert result["subject"] == the_draft()["Subject"] == "Re: A long subject folded"


# What the model reads

def test_a_long_thread_gives_the_newest_mail_and_counts_the_rest(person):
    for number in range(1, 105):
        add_mail(number)
    result = person.ask(source_email_id=person.source)
    assert result["ok"], result
    emails = person.sent_context()["correspondence"]["emails"]
    assert len(emails) == 99 and emails[-1]["body"] == "Later mail 104"
    assert result["omitted"] == {"older": 5, "certified": 0, "source_text_cut": False}


def test_html_the_model_never_reads_does_not_count(person):
    person.change(body_html="<p>" + "x" * 250_000 + "</p>")
    add_mail(1, body_html="y" * 250_000)
    result = person.ask(source_email_id=person.source)
    assert result["ok"] and result["omitted"]["older"] == 0, result
    assert "xxx" not in json.dumps(person.model.calls) and "yyy" not in json.dumps(person.model.calls)


def test_a_mail_with_html_only_is_read_as_text(person):
    person.change(body_plain="", body_html="<html><head><style>p{color:red}</style><title>No</title></head><body>"
                  "<p>Can you deliver <b>ten</b> boxes&nbsp;?</p><div>Thanks</div></body></html>")
    assert person.ask(source_email_id=person.source)["ok"]
    assert "Can you deliver ten boxes ?" in json.dumps(person.model.calls)
    assert person.sent_context()["source"]["body"] == "Can you deliver ten boxes ?\n\nThanks"


def test_a_bare_forward_reaches_the_model_with_its_text(person):
    forwarded = "---------- Forwarded message ---------\nFrom: Bo <bo@example.test>\n\n> Is the hall free on Friday?\n"
    person.change(body_plain=forwarded)
    assert person.ask(source_email_id=person.source)["ok"]
    assert "Is the hall free on Friday?" in json.dumps(person.model.calls)
    assert person.sent_context()["source"]["body"] == forwarded


def test_a_source_longer_than_the_limit_is_cut_and_reported(person):
    person.change(body_plain="é" * 40_000)
    add_mail(1, body_plain="z" * 200_000)
    result = person.ask(source_email_id=person.source)
    assert result["ok"] and result["omitted"]["source_text_cut"] is True and result["omitted"]["older"] == 1
    assert person.sent_context()["source"]["body"] == "é" * 32_768


def test_certified_mail_elsewhere_in_the_thread_is_left_out_and_counted(person):
    add_mail(1, original_message_id="<other-original@example.test>", pec_markers={"kind": "transport"})
    add_mail(2, sender="posta-certificata@provider.test", pec_markers={"kind": "receipt"})
    result = person.ask(source_email_id=person.source)
    assert result["ok"] and result["omitted"]["certified"] == 2, result
    assert len(result["newer_messages"]) - sum(row["own"] for row in result["newer_messages"]) == 1


def test_mail_that_arrives_during_generation_is_reported_and_does_not_stop_the_draft(person):
    person.during(lambda: add_mail(1))
    result = person.ask(source_email_id=person.source)
    assert result["ok"] and NativeMailbox.creates == 1, result
    assert result["newer_messages"][-1]["from_email"] == "other@example.test"


# What the model writes

def test_doubts_come_back_next_to_the_draft(person):
    person.answer({"body": "We will confirm the price shortly.", "reason": "The price list is not published.",
                   "missing_facts": ["Price of ten boxes"]})
    result = person.ask(source_email_id=person.source)
    assert result["ok"] and text_of(the_draft()) == "We will confirm the price shortly.", result
    assert result["review"] == {"reason": "The price list is not published.", "missing_facts": ["Price of ten boxes"]}
    assert "price list" not in the_draft().as_string()


@pytest.mark.parametrize("answer", [
    "```json\n" + json.dumps(ANSWER) + "\n```",
    "Here is the reply:\n" + json.dumps(ANSWER),
    json.dumps({**ANSWER, "decision": "needs_review"}),
    json.dumps({"body": ANSWER["body"], "reason": None}),
    json.dumps({**ANSWER, "reason": "é" * 9000, "missing_facts": ["fact " * 900] * 40}),
], ids=["code-fence", "prose-before", "old-decision", "no-facts", "verbose-doubts"])
def test_an_answer_with_a_usable_text_becomes_a_draft(person, answer):
    person.answer(answer)
    result = person.ask(source_email_id=person.source)
    assert result["ok"] and text_of(the_draft()) == ANSWER["body"], result
    assert len(result["review"]["reason"].encode()) <= 4096 and len(result["review"]["missing_facts"]) <= 20


def test_reasoning_after_the_text_is_not_part_of_the_draft(person):
    person.answer(ANSWER)
    person.model.payload["content"].append({"type": "thinking", "thinking": "Private.", "signature": "s"})
    assert person.ask(source_email_id=person.source)["ok"] and text_of(the_draft()) == ANSWER["body"]


def test_the_request_states_its_reasoning_its_limit_and_the_mail_to_answer(person):
    assert person.ask(source_email_id=person.source)["ok"]
    call = person.model.calls[0]
    assert call["thinking"]["type"] == "adaptive" and call["max_tokens"] == 16384
    assert call["output_config"]["effort"] == "low"
    assert set(call["output_config"]["format"]["schema"]["properties"]) == {"body", "reason", "missing_facts"}
    content = json.loads(call["messages"][0]["content"])
    assert content["request"] == "Answer the selected source message."
    assert [row["path"] for row in content["context"]["instructions"]] == [f"mail/{OWNER}.md", "procedures.md"]


# The person's own text

def test_own_text_reads_no_model_and_no_instructions(person):
    withdraw_instructions()
    person.during(lambda: pytest.fail("the model was called"))
    text = "Dear customer,\n\n  exactly these words: è — 10%.\n\nRegards"
    result = person.ask(source_email_id=person.source, body=text)
    assert result["ok"] and text_of(the_draft()) == text, result
    assert not person.model.calls and result["review"] is None
    assert result["omitted"] == {"older": 0, "certified": 0, "source_text_cut": False}


def test_own_text_is_never_stored_or_logged(person, caplog):
    caplog.set_level("DEBUG")
    secret = "An unrepeatable sentence of mine."
    refusing = person.ask(source_email_id=person.source, body=secret, cc=["private-person@example.test"])
    assert refusing["ok"]
    for name in ("operator_reply_operations", "mailbox_operation_receipts"):
        assert table(name) and secret not in str(table(name)) and "private-person" not in str(table(name))
    assert secret not in caplog.text


# The kernel that is deployed today

def test_the_request_of_kernel_v0_76_1_still_reads_a_completed_draft(person):
    key = "11111111-2222-3333-4444-555555555555"
    result = person.ask(source_email_id=person.source, request_key=key, mode="draft", request_text="Say yes.")
    assert result["ok"] is True and result["request_key"] == key and result["state"] == "completed"
    assert result["draft_id"] and result["current_draft"]["exists"] is True
    assert json.loads(person.model.calls[0]["messages"][0]["content"])["request"] == "Say yes."
    again = person.ask(source_email_id=person.source, request_key="an-old-kernel-new-key", mode="draft")
    assert again["ok"] is False and again["state"] == "draft_exists" and len(person.model.calls) == 1
    lost = person.ask(source_email_id=person.source, request_key="an-old-kernel-lost-key", mode="draft", recover_only=True)
    assert (lost["cause"], lost["detail"]) == ("request_key_conflict", "reply_operation_not_found")


# A check

def stores():
    """The bytes of every database file of the profile and the company."""
    from pathlib import Path
    found = {}
    for engine in (db.get_engine(), db.current_memory_engine()):
        path = Path(engine.url.database)
        with engine.connect() as conn:
            conn.exec_driver_sql("PRAGMA wal_checkpoint(TRUNCATE)")
        found[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
        found[path.name + ":tables"] = str(sorted(engine.connect().exec_driver_sql(
            "SELECT name FROM sqlite_master").scalars()))
    return found


@pytest.mark.parametrize("params", [{}, {"body": "By hand."}], ids=["generated", "own-text"])
def test_a_check_reads_everything_and_changes_nothing(person, params):
    person.change(cc_email="ada@example.test")
    before = stores()
    result = person.ask(source_email_id=person.source, check=True, **params)
    assert result["ok"] and result["state"] == "checked", result
    assert result["to"] == [CUSTOMER] and result["cc"] == ["ada@example.test"] and result["draft_id"] is None
    assert not person.model.calls and not NativeMailbox.drafts and stores() == before
    assert not table("operator_reply_operations")


def test_a_check_reports_what_would_stop_the_draft(person):
    withdraw_instructions()
    assert person.ask(source_email_id=person.source, check=True)["cause"] == "instructions_missing"
    assert person.ask(source_email_id=person.source, check=True, body="By hand.")["ok"]
    handle = put_draft(build(OWNER, to=[CUSTOMER], subject="Re: x", body="Mine", in_reply_to=ROOT, references=[ROOT]))
    found = person.ask(source_email_id=person.source, check=True, body="By hand.")
    assert found["state"] == "draft_exists" and found["existing_draft"]["id"] == handle


def test_the_answer_of_the_company_is_named(person):
    reply = add_mail(5, sender=OWNER)
    result = person.ask(source_email_id=person.source)
    assert result["ok"] and result["newer_messages"] == [
        {"id": reply, "from_email": OWNER, "date": "2026-10-09T00:05:00", "own": True}]
    assert result["warnings"] == [{"code": "already_answered", "value": "2026-10-09T00:05:00"}]
    assert the_draft()["In-Reply-To"] == ROOT


def test_person_reply_preserves_long_ancestry_and_finds_the_saved_draft(person):
    from email import policy
    from email.parser import BytesParser

    ids = [ROOT] + [f"<{index:02d}" + "x" * 230 + "@example.test>" for index in range(18)]
    target = "<" + "t" * 235 + "@example.test>"
    source = add_mail(1, message_id_header=target, references=" ".join(ids), in_reply_to=ids[-1])
    result = person.ask(source_email_id=source, body="A person's answer.")
    assert result["ok"] and result["state"] == "completed", result
    assert str(the_draft()["In-Reply-To"]).strip() == target
    assert str(the_draft()["References"]).split() == ids + [target]
    stored = next(iter(NativeMailbox.drafts.values()))
    raw = stored["raw"]
    assert b"=?" not in raw.split(b"\r\n\r\n", 1)[0]
    # A draft saved by dev91 is still discoverable by the person's request.
    stored["raw"] = BytesParser(policy=policy.SMTP).parsebytes(raw).as_bytes()
    assert b"=?utf-8?" in stored["raw"]
    again = person.ask(source_email_id=source, body="A different answer.", request_key="long-person-repeat-0001")
    assert again["state"] == "draft_exists" and NativeMailbox.creates == 1
