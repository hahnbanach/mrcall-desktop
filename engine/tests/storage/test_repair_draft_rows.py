"""The repair moves rows proven to be drafts, keeps every other row, and can be undone."""

import importlib.util
import json
import re
import sqlite3
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from bs4 import BeautifulSoup
from sqlalchemy import insert

from tests.email.fake_imap import FakeFolder, build_raw_message, make_client
from zylch.storage import database as dbm
from zylch.storage.mailbox_operations import MailboxOperations, RECEIPTS
from zylch.storage.models import TaskItem

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/repair_draft_rows.py"
spec = importlib.util.spec_from_file_location("repair_draft_rows", SCRIPT)
repair = sys.modules[spec.name] = importlib.util.module_from_spec(spec)
spec.loader.exec_module(repair)

OWNER, CUSTOMER = "owner@company.test", "customer@client.test"
WEB, SENT = "<CAdraft@mail.gmail.com>", "<CAsent@mail.gmail.com>"
NOW = 1_796_000_000


@pytest.fixture
def world(tmp_path, monkeypatch):
    (tmp_path / ".env").write_text(f"EMAIL_ADDRESS={OWNER}\nEMAIL_PASSWORD=not-a-real-password\n")
    for name, value in {"ZYLCH_DB_PATH": tmp_path / "zylch.db", "ZYLCH_PROFILE_DIR": tmp_path, "EMAIL_ALIASES": "",
                        "EMAIL_ADDRESS": OWNER, "EMAIL_PASSWORD": "not-a-real-password"}.items():
        monkeypatch.setenv(name, str(value))
    dbm.dispose_engine()
    dbm.init_db()
    import zylch.storage.storage as storage_mod

    monkeypatch.setattr(storage_mod, "_generate_email_embedding", lambda email: None)
    yield World(tmp_path)
    dbm.dispose_engine()


class World:
    def __init__(self, folder):
        from zylch.email.mailboxes import default_mailbox_id
        from zylch.storage.storage import Storage

        self.folder, self.path, self.storage = folder, folder / "zylch.db", Storage()
        self.box = default_mailbox_id(OWNER)
        self.drafts, self.sent, self.mail, self.elsewhere = set(), set(), set(), set()
        MailboxOperations(dbm.get_engine())

    def add(self, message_id, *, sender=OWNER, body="Good morning, here is the offer.", at=NOW, created="2026-12-01",
            to=CUSTOMER, subject="Re: offer", box=None, **headers):
        self.storage.store_emails_batch(OWNER, [{
            "id": message_id, "thread_id": "<root@client.test>", "from_email": sender, "to_email": to,
            "subject": subject, "body_plain": body, "date": "2026-12-01T10:00:00+00:00", "date_timestamp": at,
            "message_id_header": message_id, **headers}])
        self.sql("UPDATE emails SET created_at = ?, mailbox_id = ? WHERE gmail_id = ?",
                 created and f"{created} 10:00:00.000000", box or self.box, message_id)
        return self.sql("SELECT id FROM emails WHERE gmail_id = ?", message_id)[0][0]

    def sql(self, statement, *values):
        with sqlite3.connect(self.path) as conn:
            return conn.execute(statement, values).fetchall()

    def receipt(self, kind, message_id, stage="completed"):
        with dbm.get_engine().begin() as conn:
            conn.execute(insert(RECEIPTS).values(
                id=kind + message_id, owner=OWNER, request_key=kind + message_id, kind=kind, target="t", source="",
                payload_digest="d", message_id=message_id, stage=stage, executor="", created_at=1.0, updated_at=1.0))

    def states(self):
        def state(drafts, sent, mail):
            return repair.MailboxState(frozenset(drafts), frozenset(sent), frozenset(mail | sent))

        return {self.box: state(self.drafts, self.sent, self.mail),
                "second-box": state(set(), self.sent, self.elsewhere)}

    def repair(self, **options):
        return repair.DraftRowRepair(dbm.get_engine(), owner=OWNER, own={OWNER}, mailboxes=self.states, **options)

    def second(self):
        return self.repair(second=True).preview()

    def dump(self):
        columns = [row[1] for row in self.sql("PRAGMA table_info(emails)")]
        picks = ", ".join(f'"{name}", typeof("{name}")' for name in columns)
        return sorted(self.sql(f"SELECT {picks} FROM emails"))

    def ids(self):
        return {row[0] for row in self.sql("SELECT id FROM emails")}


PROOFS = pytest.mark.parametrize("proof", ["label", "create", "update", "twin", "named"])


def make_draft(world, proof):
    """One stored draft whose only proof is the given one."""
    row = world.add(WEB)
    if proof == "label":
        world.drafts.add(WEB)
    elif proof in ("create", "update"):
        world.receipt(proof, WEB)
    elif proof == "twin":
        world.add(SENT, at=NOW + 3600, subject="offer")
        world.sent.add(SENT)
    elif proof == "named":
        world.sql("UPDATE emails SET id = ? WHERE id = ?", min(repair.NAMED), row)
        row = min(repair.NAMED)
    return row, "ledger" if proof in ("create", "update") else proof


@PROOFS
def test_a_proven_draft_moves_and_restore_is_exact(world, proof):
    customer = world.add("<root@client.test>", sender=CUSTOMER)
    row, reason = make_draft(world, proof)
    before, stored = world.dump(), world.sql("SELECT * FROM emails WHERE id = ?", row)

    seen = world.repair().preview()
    assert seen["rows"] == {row: reason} and seen["move"] == {reason: 1}
    assert world.dump() == before
    done = world.repair().apply(seen["digest"], world.folder / "backup.db")

    assert done["moved"] == {reason: 1}
    assert row not in world.ids() and customer in world.ids()
    assert row not in [mail["id"] for mail in world.storage.get_thread_emails(OWNER, "<root@client.test>")]
    assert (world.folder / "backup.db").stat().st_mode & 0o777 == 0o600
    with sqlite3.connect(world.folder / "backup.db") as copy:
        assert copy.execute("SELECT * FROM emails").fetchall() == stored
    assert world.repair().restore(seen["digest"]) == {"digest": seen["digest"], "restored": 1, "stored_again": 0}
    assert world.dump() == before
    assert world.sql("SELECT count(*) FROM quarantined_draft_rows") == [(0,)]


GUARDS = {
    "in_reply_to": "answered_by_someone_else", "references": "answered_by_someone_else",
    "send": "send_in_our_ledger", "send_message": "send_in_our_ledger", "unconfirmed": "send_in_our_ledger",
    "here": "in_a_mailbox_as_mail", "in another mailbox": "in_a_mailbox_as_mail",
}


@pytest.mark.parametrize("guard", GUARDS)
@PROOFS
def test_a_guarded_row_stays_whatever_its_proof(world, proof, guard):
    row, _ = make_draft(world, proof)
    before = world.repair().preview()["keep"]
    if guard in ("in_reply_to", "references"):
        world.add("<answer@client.test>", sender=CUSTOMER, **{guard: f"<other@client.test> {WEB}"})
    elif guard == "here":
        world.mail.add(WEB)
    elif guard == "in another mailbox":
        world.elsewhere.add(WEB)
    else:
        world.receipt("send_message" if guard == "send_message" else "send", WEB,
                      "unconfirmed" if guard == "unconfirmed" else "completed")

    seen = world.repair().preview()
    assert row not in seen["rows"]
    assert Counter(seen["keep"]) - Counter(before) == {GUARDS[guard]: 1}


@pytest.mark.parametrize("change,proven", [
    ({"at": NOW + 14 * 86400}, True), ({"at": NOW + 14 * 86400 + 1}, False), ({"at": NOW - 120}, True),
    ({"at": NOW - 121}, False), ({"to": "other@client.test"}, False), ({"subject": "Invoice"}, False),
    ({"body": "Something else entirely"}, False), ({"box": "second-box"}, False),
    ({"in_reply_to": "<another@client.test>"}, False), ({"in_reply_to": None}, False)], ids=str)
def test_only_the_measured_twin_is_a_proof(world, change, proven):
    row = world.add(WEB, in_reply_to="<root@client.test>")
    world.add(SENT, **{"at": NOW + 3600, "in_reply_to": "<root@client.test>", **change})
    assert world.repair().preview()["keep"] == {"not_proven": 2}, "a twin counts only when it is in Sent"
    world.sent.add(SENT)
    seen = world.repair().preview()
    assert seen["rows"] == ({row: "twin"} if proven else {})
    assert seen["keep"] == {"in_a_mailbox_as_mail": 1, **({} if proven else {"not_proven": 1})}


@pytest.mark.parametrize("message_id,fields", [
    ("<1790000000@company.test>", {}), (WEB, {"body": "\nOn 1 December 2026 the client wrote:\n> Hello"}),
    (WEB, {"to": ""})], ids=["the ID of another tool", "only a quote", "no recipient"])
def test_a_twin_needs_an_id_of_gmail_a_text_and_a_recipient(world, message_id, fields):
    world.add(message_id, **fields)
    world.add(SENT, at=NOW + 60, **fields)
    world.sent.add(SENT)
    assert world.repair().preview()["keep"] == {"in_a_mailbox_as_mail": 1, "not_proven": 1}


@pytest.mark.parametrize("row", [{"created": "2026-07-31"}, {"created": None}, {"sender": CUSTOMER}], ids=str)
def test_older_rows_and_other_senders_are_not_considered(world, row):
    world.add(WEB, **row)
    world.drafts.add(WEB)
    seen = world.repair().preview()
    assert seen["rows"] == {} and seen["keep"] == {}
    with pytest.raises(repair.RepairRefusal, match="nothing_to_move"):
        world.repair().apply(seen["digest"], world.folder / "backup.db")


@pytest.mark.parametrize("unknown", ["mailbox", "Message-ID"])
def test_a_row_of_an_unknown_mailbox_or_without_an_id_stays(world, unknown):
    world.add(WEB, box="closed-box" if unknown == "mailbox" else None)
    if unknown == "Message-ID":
        world.sql("UPDATE emails SET message_id_header = ''")
    world.receipt("create", WEB if unknown == "mailbox" else "")
    assert world.repair().preview()["keep"] == {"mailbox_or_identity_unknown": 1}


@pytest.mark.parametrize("change", ["the draft was sent", "its row was written", "the customer answered it"])
def test_a_change_since_the_preview_refuses(world, change):
    make_draft(world, "label")
    digest = world.repair().preview()["digest"]
    if change == "the draft was sent":
        world.sent.add(WEB)
    elif change == "its row was written":
        world.sql("UPDATE emails SET read_at = '2026-12-24'")
    else:
        world.add("<answer@client.test>", sender=CUSTOMER, in_reply_to=WEB)
    before = world.dump()
    with pytest.raises(repair.RepairRefusal, match="selection_changed"):
        world.repair().apply(digest, world.folder / "backup.db")
    assert world.dump() == before and not (world.folder / "backup.db").exists()


def test_a_run_that_was_killed_can_be_repeated(world):
    row, _ = make_draft(world, "label")
    seen, backup = world.repair().preview(), world.folder / "backup.db"
    # Killed after its backup was written: the database rolled back, the file stayed.
    backup.write_bytes(b"a part of the file")
    backup.chmod(0o644)
    with pytest.raises(repair.RepairRefusal, match="selection_changed"):
        world.repair().apply("another-run", backup)
    assert backup.read_bytes() == b"a part of the file", "a refusal leaves the file of another run"

    assert world.repair().apply(seen["digest"], backup)["moved"] == {"label": 1}
    assert backup.stat().st_mode & 0o777 == 0o600 and world.ids() == set()
    with sqlite3.connect(backup) as copy:
        assert copy.execute("SELECT id FROM emails").fetchall() == [(row,)]


def test_a_run_that_fails_changes_nothing_and_leaves_no_file(world, monkeypatch):
    make_draft(world, "label")
    before, job, backup = world.dump(), world.repair(), world.folder / "backup.db"
    move = job._move

    def move_then_fail(*args):
        assert backup.exists()
        move(*args)
        raise OSError("the disk is full")

    monkeypatch.setattr(job, "_move", move_then_fail)
    with pytest.raises(OSError, match="the disk is full"):
        job.apply(job.preview()["digest"], backup)
    assert world.dump() == before and list(world.folder.glob("backup.db*")) == []


def test_the_check_runs_under_the_write_lock(world, monkeypatch):
    make_draft(world, "label")
    digest, job, engine_writes = world.repair().preview()["digest"], world.repair(), []
    select = job._select

    def select_while_the_engine_writes(*args):
        with sqlite3.connect(world.path, timeout=0) as engine:
            try:
                engine.execute("UPDATE emails SET subject = subject")
                engine_writes.append("done")
            except sqlite3.OperationalError as error:
                engine_writes.append(str(error))
        return select(*args)

    monkeypatch.setattr(job, "_select", select_while_the_engine_writes)
    job.apply(digest, world.folder / "backup.db")
    assert engine_writes == ["database is locked"]


def test_restore_never_overwrites_a_mail_stored_again(world):
    row, _ = make_draft(world, "label")
    digest = world.repair().preview()["digest"]
    world.repair().apply(digest, world.folder / "backup.db")
    again = world.add(WEB, body="The mail that was sent")
    assert world.repair().restore(digest) == {"digest": digest, "restored": 0, "stored_again": 1}
    assert world.ids() == {again} and world.sql("SELECT id FROM quarantined_draft_rows") == [(row,)]
    with pytest.raises(repair.RepairRefusal, match="nothing_to_restore"):
        world.repair().restore("another-run")


def test_restore_puts_back_only_its_own_run(world):
    first, _ = make_draft(world, "label")
    one = world.repair().preview()["digest"]
    world.repair().apply(one, world.folder / "one.db")

    world.sql("ALTER TABLE emails ADD COLUMN added_by_a_later_release TEXT")
    second = world.add(SENT)
    world.sql("UPDATE emails SET added_by_a_later_release = 'kept'")
    world.drafts.add(SENT)
    before, two = world.dump(), world.repair().preview()["digest"]
    world.repair().apply(two, world.folder / "two.db")

    assert world.repair().restore(two)["restored"] == 1
    assert world.dump() == before and world.sql("SELECT id FROM quarantined_draft_rows") == [(first,)]
    assert world.repair().restore(one)["restored"] == 1 and world.ids() == {first, second}


# The second run: what the first one left


TEXT = "We can deliver forty cartons to your warehouse before the end of the month"
THREAD = {"thread_id": "<another@client.test>", "to": "other@client.test", "subject": "Another matter"}


def html_only(world, message_id, html, **fields):
    """A stored message that had no text part: sync stores its converted HTML as the text."""
    row = world.add(message_id, body="converted", **fields)
    text = BeautifulSoup(html, "html.parser").get_text(separator="\n", strip=True)
    world.sql("UPDATE emails SET body_html = ?, body_plain = ? WHERE id = ?", html, text, row)
    return row


def form_world(world, sent=2, sent_html="<p>A sent mail</p>", html=f'<div class="b">{TEXT}</div>', message_id=WEB,
               box=None, **sent_fields):
    """A mailbox with `sent` sent mails, each in a conversation of its own, and one more row."""
    for number in range(sent):
        world.sent.add(f"<CAreal{number}@mail.gmail.com>")
        html_only(world, f"<CAreal{number}@mail.gmail.com>", sent_html, at=NOW - (20 + number) * 86400,
                  **THREAD, **sent_fields)
    return html_only(world, message_id, html, box=box)


@pytest.fixture
def two_sent_mails_are_enough(monkeypatch):
    monkeypatch.setattr(repair, "SENT_TO_COMPARE", 2)


@pytest.mark.usefixtures("two_sent_mails_are_enough")
@pytest.mark.parametrize("created,kept", [("2026-12-01", {"in_a_mailbox_as_mail": 2}), ("2026-07-31", {})])
def test_a_form_that_only_drafts_have_is_a_proof(world, created, kept):
    row = form_world(world, created=created)
    seen = world.second()
    assert seen["rows"] == {row: "form"} and seen["keep"] == kept


@pytest.mark.usefixtures("two_sent_mails_are_enough")
@pytest.mark.parametrize("change", [
    {"sent": 1}, {"sent_html": '<div class="c">Sent</div>'}, {"html": TEXT}, {"box": "second-box"},
    {"message_id": "<1790000000@company.test>"}],
    ids=["too few sent mails", "sent mails have it", "no tag", "sent from another mailbox", "the ID of another tool"])
def test_a_form_is_no_proof_otherwise(world, change):
    row = form_world(world, **change)
    assert row not in world.second()["rows"]


@pytest.mark.usefixtures("two_sent_mails_are_enough")
def test_a_message_with_its_own_text_part_has_no_form(world):
    row = form_world(world)
    world.sql("UPDATE emails SET body_plain = 'We wrote this part apart' WHERE id = ?", row)
    assert row not in world.second()["rows"]


@pytest.mark.usefixtures("two_sent_mails_are_enough")
def test_a_row_that_sync_read_from_sent_never_moves(world, monkeypatch):
    row = form_world(world)
    assert world.second()["rows"] == {row: "form"}
    monkeypatch.setattr(repair, "SEEN_IN_SENT", frozenset({row}))
    seen = world.second()
    assert seen["rows"] == {} and seen["keep"] == {"in_a_mailbox_as_mail": 2, "read_from_sent": 1}


def series(world, size=5, step=60, message_id="<CAseries{}@mail.gmail.com>", box=None):
    return [world.add(message_id.format(number), at=NOW + number * step, box=box, body=f"{TEXT} {number}",
                      thread_id=f"<{number}@client.test>", to=f"client{number}@client.test") for number in range(size)]


def test_mails_saved_one_after_another_by_a_program_are_drafts(world):
    rows = series(world)
    assert world.second()["rows"] == dict.fromkeys(rows, "series")


@pytest.mark.parametrize("change", [{"size": 4}, {"step": 61}, {"message_id": "<{}@company.test>"}], ids=str)
def test_a_short_or_slow_series_is_no_proof(world, change):
    series(world, **change)
    assert world.second()["rows"] == {}


@pytest.mark.parametrize("sent", ["in Sent", "answered", "in our ledger"])
def test_one_mail_really_sent_clears_the_whole_series(world, sent):
    # Without the sent one, five rows at most 60 seconds apart would remain.
    series(world, size=6, step=30)
    if sent == "in Sent":
        world.sent.add("<CAseries2@mail.gmail.com>")
    elif sent == "answered":
        world.add("<answer@client.test>", sender=CUSTOMER, in_reply_to="<CAseries2@mail.gmail.com>", **THREAD_ID)
    else:
        world.receipt("send", "<CAseries2@mail.gmail.com>")
    assert world.second()["rows"] == {}


def test_two_mailboxes_do_not_make_one_series(world):
    series(world, size=3)
    series(world, size=3, message_id="<CAother{}@mail.gmail.com>", box="second-box")
    assert world.second()["rows"] == {}


THREAD_ID = {"thread_id": "<elsewhere@client.test>"}


def version(world, text=TEXT, **fields):
    """A draft and a mail sent an hour later; the subjects differ, so only the text can connect them."""
    row = world.add(WEB, body=text, subject="Offer")
    world.add(SENT, **{"body": f"Dear client. {text}. Regards", "at": NOW + 3600, "subject": "Delivery", **fields})
    world.sent.add(SENT)
    return row


@pytest.mark.parametrize("fields", [
    {}, {"at": NOW + 14 * 86400}, {"at": NOW - 120}, {"to": "colleague@client.test"},
    {"body": TEXT.removesuffix(" the month")}, {"text": "Yes, thank you"}, {**THREAD_ID, "subject": "Re: offer"}],
    ids=str)
def test_a_later_mail_with_the_same_text_proves_an_old_version(world, fields):
    row = version(world, **fields)
    assert world.second()["rows"] == {row: "version"}


@pytest.mark.parametrize("fields", [
    {"at": NOW + 14 * 86400 + 1}, {"at": NOW - 121}, {"body": TEXT.removesuffix(" of the month")}, THREAD_ID,
    {**THREAD_ID, "subject": "Re: offer", "to": "other@client.test"},
    {**THREAD_ID, "subject": "Re: offer", "text": "Yes, thank you"}], ids=str)
def test_another_time_text_or_conversation_proves_nothing(world, fields):
    row = version(world, **fields)
    assert world.second()["rows"] == {}
    assert row in world.ids()


def test_a_later_mail_that_is_not_in_sent_proves_nothing(world):
    version(world)
    world.sent.clear()
    assert world.second()["rows"] == {}


@pytest.mark.parametrize("quote", ["On Tue, 1 Dec 2026 at 10:00 A Client <{}> wrote:",
                                   "On Tue, 1 Dec 2026 at 10:00 A Client <\n{}\n> wrote:",
                                   "Il giorno mar 1 dic 2026 alle 10:00 A Client <\n{}\n> ha scritto:"])
@pytest.mark.parametrize("typed", ["No, sorry", ""])
def test_the_quoted_mail_is_not_the_writers_text(world, quote, typed):
    quoted = f"\n\n{quote.format(CUSTOMER)}\nWhen could you deliver the forty cartons that we ordered from you in May"
    world.add(WEB, body=typed + quoted, subject="Offer")
    world.add(SENT, body="Yes, next week" + quoted, at=NOW + 3600)
    world.sent.add(SENT)
    assert world.second()["rows"] == {}


def test_a_row_named_for_the_second_run_moves_only_there(world, monkeypatch):
    row = world.add(WEB)
    monkeypatch.setattr(repair, "NAMED_SECOND", frozenset({row}))
    assert world.repair().preview()["rows"] == {}
    assert world.second()["rows"] == {row: "named"}


def waiting_customer(world, **fields):
    world.add("<root@client.test>", sender=CUSTOMER, at=NOW - 3600)
    return world.add(WEB, **fields)


def test_an_unproven_row_that_hides_a_customer_is_undecided(world):
    row = waiting_customer(world)
    seen = world.second()
    assert seen["rows"] == {row: "undecided"} and seen["move"] == {"undecided": 1}


@pytest.mark.parametrize("change", ["no mail from the customer", "the customer wrote later", "sent after the customer",
                                    "an automatic answer", "an automatic mail from the customer"])
def test_an_unproven_row_that_hides_nobody_stays(world, change):
    if change == "no mail from the customer":
        world.add(WEB)
    else:
        waiting_customer(world)
    if change == "the customer wrote later":
        world.add("<later@client.test>", sender=CUSTOMER, at=NOW + 60)
    elif change == "sent after the customer":
        world.add(SENT, at=NOW - 60, body="Something else")
        world.sent.add(SENT)
    elif change.startswith("an automatic"):
        world.sql("UPDATE emails SET is_auto_reply = 1 WHERE from_email = ?",
                  OWNER if change == "an automatic answer" else CUSTOMER)
    assert world.second() | {"digest": ""} == {
        "digest": "", "move": {}, "rows": {},
        "keep": {"not_proven": 1, **({"in_a_mailbox_as_mail": 1} if change == "sent after the customer" else {})}}


def test_a_row_that_sync_read_from_sent_is_our_answer(world, monkeypatch):
    row = waiting_customer(world)
    answer = world.add("<CAanswer@mail.gmail.com>", at=NOW - 60, body="Something else")
    assert world.second()["rows"] == {row: "undecided", answer: "undecided"}
    monkeypatch.setattr(repair, "SEEN_IN_SENT", frozenset({answer}))
    assert world.second()["rows"] == {}


@pytest.mark.parametrize("at,automatic", [(NOW - 7200, 0), (NOW - 60, 1)], ids=["older", "automatic"])
def test_an_older_or_automatic_sent_mail_is_no_answer(world, at, automatic):
    row = waiting_customer(world)
    world.add(SENT, at=at, body="Something else")
    world.sql("UPDATE emails SET is_auto_reply = ? WHERE message_id_header = ?", automatic, SENT)
    world.sent.add(SENT)
    assert world.second()["rows"] == {row: "undecided"}


@pytest.mark.parametrize("guard", [name for name in GUARDS if name != "references"])
def test_the_guards_hold_in_the_second_run(world, guard):
    row = waiting_customer(world)
    assert world.second()["rows"] == {row: "undecided"}
    if guard == "in_reply_to":
        world.add("<answer@client.test>", sender=CUSTOMER, at=NOW - 60, in_reply_to=WEB)
    elif guard == "here":
        world.mail.add(WEB)
    elif guard == "in another mailbox":
        world.elsewhere.add(WEB)
    else:
        world.receipt("send_message" if guard == "send_message" else "send", WEB,
                      "unconfirmed" if guard == "unconfirmed" else "completed")
    assert world.second()["rows"] == {} and world.second()["keep"] == {GUARDS[guard]: 1}


@pytest.mark.usefixtures("two_sent_mails_are_enough")
def test_the_second_run_waits_for_the_first_and_learns_from_what_it_moved(world):
    row = form_world(world)
    rest = series(world)
    world.drafts.update(f"<CAseries{number}@mail.gmail.com>" for number in range(1, 5))
    expected = {row: "form", rest[0]: "series"}
    early = world.second()
    assert early["rows"] == expected and early["keep"]["first_run_pending"] == 4
    with pytest.raises(repair.RepairRefusal, match="first_run_pending"):
        world.repair(second=True).apply(early["digest"], world.folder / "early.db")
    assert not (world.folder / "early.db").exists()

    world.repair().apply(world.repair().preview()["digest"], world.folder / "first.db")
    before, seen = world.dump(), world.second()
    assert seen["rows"] == expected and "first_run_pending" not in seen["keep"]
    done = world.repair(second=True).apply(seen["digest"], world.folder / "second.db")
    assert done["moved"] == {"form": 1, "series": 1} and not {row, rest[0]} & world.ids()
    assert set(world.sql("SELECT id, repair_proof FROM quarantined_draft_rows WHERE repair_digest = ?",
                         seen["digest"])) == set(expected.items())
    assert world.repair().restore(seen["digest"])["restored"] == 2 and world.dump() == before


# The live mailbox, through the real client


def gmail(**changes):
    folders = {name: FakeFolder(uidvalidity=number) for number, name in enumerate(
        ("INBOX", '"[Gmail]/Sent Mail"', '"[Gmail]/All Mail"', '"[Gmail]/Trash"'), 1)}
    _, sent, archive, trash = folders.values()
    for folder, uid, message_id, labels in (
            (sent, 1, "<sent@x.test>", {"\\Sent", "\\Draft"}), (archive, 1, "<sent@x.test>", {"\\Sent", "\\Draft"}),
            (archive, 2, WEB, {"\\Draft"}), (archive, 3, "<customer@x.test>", {"\\Inbox"}),
            (trash, 1, "<old-draft@x.test>", {"\\Draft"}), (trash, 2, "<deleted@x.test>", {"\\Sent"})):
        folder.add(uid, build_raw_message(message_id))
        folder.labels[uid] = labels
    return make_client(folders, email_addr=OWNER, **{"gmail": True, **changes}), sent, archive


def test_the_mailbox_tells_drafts_from_mail():
    state = repair.read_mailbox(gmail()[0])
    assert state.drafts == {"<sent@x.test>", WEB, "<old-draft@x.test>"}
    assert state.sent == {"<sent@x.test>"}
    assert state.mail == {"<sent@x.test>", "<customer@x.test>", "<deleted@x.test>"}
    assert repair.read_mailbox(gmail(gmail=False)[0]) is None


def test_a_draft_sent_during_the_read_is_mail(monkeypatch):
    client, sent, archive = gmail()
    scan = client.scan_folder

    def send_after_the_first_folder(*args):
        found = scan(*args)
        if archive.messages.pop(2, None):
            sent.add(2, build_raw_message(WEB))
        return found

    monkeypatch.setattr(client, "scan_folder", send_after_the_first_folder)
    assert WEB in repair.read_mailbox(client).mail


def test_an_unreadable_message_refuses():
    client, _, archive = gmail()
    archive.fetch_errors = {3}
    with pytest.raises(repair.RepairRefusal, match="mailbox_message_unreadable"):
        repair.read_mailbox(client)


def command(world, monkeypatch, capsys):
    """Run the script's command line on this profile, with a mailbox that answers."""
    monkeypatch.setattr("zylch.email.mailboxes.build_imap_client", lambda box: gmail()[0])

    def run(*arguments):
        dbm.dispose_engine()
        code = repair.main(["--profile-dir", str(world.folder), *arguments])
        out = capsys.readouterr()
        return code, json.loads(out.out) if code == 0 else out.err

    return run


def assert_read_only():
    with pytest.raises(Exception, match="readonly database"), dbm.get_engine().begin() as conn:
        conn.exec_driver_sql("DELETE FROM emails")


def test_the_command_previews_without_writing_then_applies_and_restores(world, monkeypatch, capsys):
    row, _ = make_draft(world, "label")
    before, run = world.dump(), command(world, monkeypatch, capsys)
    assert run("preview", "--second")[1]["keep"] == {"first_run_pending": 1}

    code, seen = run("preview")
    assert code == 0 and seen["rows"] == {row: "label"}
    assert_read_only()
    assert run("apply", "stale-digest") == (1, "refused: selection_changed\n") and world.dump() == before
    code, done = run("apply", seen["digest"])
    assert code == 0 and world.ids() == set() and Path(done["backup"]).stat().st_mode & 0o777 == 0o600
    assert run("restore", seen["digest"])[1]["restored"] == 1 and world.dump() == before
    assert run("apply", seen["digest"]) == (0, done) and world.ids() == set()


# The tasks


class SentClient:
    """The searches and fetches that decide whether the customer was answered: (uid, folder, time, conversation, to)."""

    def __init__(self, *messages):
        self.messages, self.folder = {message[0]: message for message in messages}, None

    def find_archive_folder(self):
        return "All"

    def _find_sent_folder(self):
        return "Sent"

    def uid_search(self, folder, criteria):
        self.folder = folder
        key = re.search(r"X-GM-THRID (\d+)", criteria) or re.search(r'(?:TO|Message-ID) "([^"]+)"', criteria)
        assert key, criteria
        # Outside Sent only someone else's mail counts, and no draft.
        assert folder == "Sent" or "Message-ID" in criteria or (
            f'NOT FROM "{key.group(1)}"' in criteria and criteria.endswith(f"NOT {repair.DRAFT_LABEL})"))
        return [uid for uid, where, _, *keys in self.messages.values() if where == folder and key.group(1) in keys]

    def _ensure_connected(self):
        return SimpleNamespace(uid=self.fetch)

    def fetch(self, command, uids, items):
        rows = [self.messages[int(uid)] for uid in uids.split(",")]
        return "OK", [f'{uid} (X-GM-THRID {thread} UID {uid} INTERNALDATE "{when} +0000")'.encode()
                      for uid, _, when, thread, *_ in rows]


RECEIVED = (1, "All", "10-Dec-2026 10:00:00", "77", "<root@client.test>")
RECEIVED_THERE_TOO = (1, "All", "10-Dec-2026 10:00:01", "55", "<root@client.test>")
TO_THE_SENDER = (2, "Sent", "11-Dec-2026 09:00:00", "88", CUSTOMER)


@pytest.mark.parametrize("home,second,state", [
    ((), (), "waiting"),
    (((2, "Sent", "10-Dec-2026 09:00:00", "77", CUSTOMER),), (), "waiting"),
    (((2, "Sent", "10-Dec-2026 11:00:00", "77", "colleague@client.test"),), (), "answered"),
    ((TO_THE_SENDER,), (), "answered"),
    ((), (TO_THE_SENDER,), "answered"),
    ((), (RECEIVED_THERE_TOO, (2, "Sent", "10-Dec-2026 11:00:00", "55", "colleague@client.test")), "answered"),
    ((), (RECEIVED_THERE_TOO, (2, "Sent", "10-Dec-2026 11:00:00", "77", "colleague@client.test")), "waiting"),
    (((3, "All", "10-Dec-2026 11:00:00", "99", CUSTOMER),), (), "written_by_someone_else"),
    ((), ((3, "All", "10-Dec-2026 11:00:00", "99", CUSTOMER),), "written_by_someone_else"),
    (((3, "All", "10-Dec-2026 09:00:00", "99", CUSTOMER),), (), "waiting"),
    ((TO_THE_SENDER, (3, "All", "10-Dec-2026 11:00:00", "99", CUSTOMER)), (), "answered"),
], ids=["nothing", "sent-before", "in-the-conversation", "to-the-sender", "to-the-sender-from-another-mailbox",
        "in-the-conversation-of-another-mailbox", "another-conversation-of-another-mailbox",
        "a-colleague-wrote", "a-colleague-wrote-seen-by-another-mailbox", "a-colleague-wrote-before", "both"])
def test_a_task_is_reopened_only_without_an_answer(world, home, second, state):
    task = closed_task(world)
    clients = {world.box: SentClient(RECEIVED, *home), "second-box": SentClient(*second)}

    def check(**options):
        return repair.check_tasks(dbm.get_engine(), OWNER, clients, [task[:8]], **options)

    assert check() == {task: state}
    assert world.sql("SELECT completed_at IS NULL FROM task_items") == [(0,)]
    assert check(reopen=True) == {task: "reopened" if state == "waiting" else state}
    assert world.sql("SELECT completed_at IS NULL FROM task_items") == [(int(state == "waiting"),)]
    if state == "waiting":
        assert check(reopen=True) == {task: "open_already"}


@pytest.mark.parametrize("home", [(), (RECEIVED, (2, *RECEIVED[1:]))], ids=["none", "two"])
def test_without_exactly_one_copy_of_the_customers_mail_the_check_refuses(world, home):
    with pytest.raises(repair.RepairRefusal, match="customer_mail_not_in_mailbox"):
        repair.check_tasks(dbm.get_engine(), OWNER, {world.box: SentClient(*home)}, [closed_task(world)], reopen=True)
    assert world.sql("SELECT completed_at IS NULL FROM task_items") == [(0,)]


@pytest.mark.parametrize("change", ["message_id_header = NULL", "from_email = 'a\"b@client.test'"])
def test_a_mail_that_cannot_be_searched_refuses(world, change):
    task = closed_task(world)
    world.sql(f"UPDATE emails SET {change}")
    with pytest.raises(repair.RepairRefusal, match="customer_mail_not_searchable"):
        repair.check_tasks(dbm.get_engine(), OWNER, {world.box: SentClient(RECEIVED)}, [task], reopen=True)


def test_the_command_checks_a_task_without_writing_then_reopens_it(world, monkeypatch, capsys):
    task, run = closed_task(world), command(world, monkeypatch, capsys)
    monkeypatch.setattr(repair, "after_the_mail", lambda clients, box, message_id, addresses: "waiting")
    assert run("tasks", task[:8]) == (0, {task: "waiting"})
    assert_read_only()
    assert run("reopen", task[:8]) == (0, {task: "reopened"})
    assert run("tasks", "no-such-task") == (1, "refused: named_id_not_found: no-such-task\n")


@pytest.mark.parametrize("named,tasks", [("1111111", 1), ("11111111", 2)], ids=["too short", "fits two tasks"])
def test_a_task_that_is_not_clearly_named_refuses(world, named, tasks):
    closed_task(world)
    if tasks == 2:
        closed_task(world, task="11111111-2222-3333-4444-666666666666", mail="<other@client.test>")
    with pytest.raises(repair.RepairRefusal, match="named_id_not_found"):
        repair.check_tasks(dbm.get_engine(), OWNER, {world.box: SentClient(RECEIVED)}, [named], reopen=True)
    assert world.sql("SELECT count(*), count(completed_at) FROM task_items") == [(tasks, tasks)]


def test_a_task_closed_by_a_person_is_left_alone(world):
    task = closed_task(world, actor="human")
    assert repair.check_tasks(dbm.get_engine(), OWNER, {world.box: SentClient(RECEIVED)}, [task], reopen=True) == {
        task: "not_closed_by_a_stored_reply"}
    assert world.sql("SELECT completed_at IS NULL FROM task_items") == [(0,)]


def closed_task(world, actor="detect.email.user_replied", task="11111111-2222-3333-4444-555555555555",
                mail="<root@client.test>"):
    mail = world.add(mail, sender=CUSTOMER)
    with dbm.get_session() as session:
        session.add(TaskItem(id=task, owner_id=OWNER, event_type="email", event_id=mail, contact_email=CUSTOMER,
                             action_required=True, completed_at=datetime(2026, 12, 11), close_actor=actor))
    return task
