"""``memory.list`` — reading who is in company memory, page by page.

One company store, two accounts (A and B), planted with known content: the
people and companies a reading must return, and everything it must never
return — company facts, working rules in their own families, legacy working
rules still filed among people and companies, and another company's rows in
the same file. Criteria from the brief, proven here:

- a full reading returns exactly the planted people and companies, each once,
  in id order, with counts that match what was planted;
- ``person`` / ``company`` narrow the page, never the counts;
- a change during the reading shows in ``mutation_seq``, and records that
  stayed unchanged still appear exactly once;
- the reading writes nothing and never constructs a model client;
- the dispatcher enforces the parameter contract, the capability is declared,
  and an unexpected failure never returns or logs the company key.
"""

from __future__ import annotations

import json
import sqlite3

import pytest

from tests.memory import seeding
from zylch.memory.blob_storage import BlobStorage
from zylch.memory.company_key import (
    current_company_key,
    entity_namespace,
    facts_namespace,
    rule_namespaces,
)
from zylch.storage import database as dbm
from zylch.storage.database import get_session
from zylch.storage.models import Blob, MemoryOperation

A = "alice@company.test"
B = "bob@company.test"
OTHER_KEY = "another-company-key-0001"

PERSON = (
    "#IDENTIFIERS\nEntity type: PERSON\nName: Giulia Verdi\nEmail: giulia@cliente.test\n"
    "#ABOUT\nRuns procurement for the Milan warehouse.\n#HISTORY\n- ordered in March"
)
COMPANY = (
    "#IDENTIFIERS\nEntity type: COMPANY\nName: Verdi Logistica\n"
    "#ABOUT\nWarehouse operator.\n#HISTORY\n- renewed the contract"
)
LEGACY_PERSON = (
    "#IDENTIFIERS\nEntity type: person\nName: Marco Neri\n"
    "#ABOUT\nA friend who used the trial.\n#HISTORY\n- trial in 2025"
)
HEADERLESS = "The accountant prepared the 2025 balance sheet and sent it in May."
OTHER_KIND = (
    "#IDENTIFIERS\nEntity type: Case addendum (dated)\nName: Ticket 42\n"
    "#ABOUT\nFollow-up on a refund.\n#HISTORY\n- 2026-11-02"
)
BANK_COMPANY = (
    "#IDENTIFIERS\nEntity type: COMPANY\nName: Studio Contabile Rossi\n"
    "#ABOUT\nPaid monthly for bookkeeping.\n#HISTORY\n- invoice in October"
)
STYLE_IN_USER = (
    "#IDENTIFIERS\nEntity type: STYLE\nScope: account\n"
    "#ABOUT\nAlice signs every mail with her first name.\n#HISTORY\n- taught"
)
TEMPLATE_IN_USER = (
    "#IDENTIFIERS\nEntity type: template\n"
    "#ABOUT\nBob's refund reply always quotes the order number.\n#HISTORY\n- taught"
)
LEGACY_STYLE_IN_USER = (
    "#IDENTIFIERS\nEntity type: STYLE\n"
    "#ABOUT\nAlice opens every reply with a thank-you line.\n#HISTORY\n- trained"
)
ACCOUNT_SCOPE_IN_USER = (
    "#IDENTIFIERS\nScope: account\nName: Private reminder\n"
    "#ABOUT\nOnly for Alice.\n#HISTORY\n- taught"
)


@pytest.fixture
def store(company_db, embedder):
    return BlobStorage(get_session, embedder)


@pytest.fixture
def as_b(monkeypatch):
    monkeypatch.setenv("EMAIL_ADDRESS", B)
    return B


def _plant(store, owner, namespace, text):
    return seeding.store_blob(store, owner, namespace, text, "planted")["id"]


def _foreign(namespace, text):
    """A row of another company, written straight into this company's file."""
    with get_session() as session:
        row = Blob(owner_id=A, company_key=OTHER_KEY, namespace=namespace, content=text)
        session.add(row)
        session.flush()
        return str(row.id)


def _mark_bank_derived(blob_id):
    """What a committed Qonto publication leaves behind for ``blob_id``."""
    with get_session() as session:
        session.add(
            MemoryOperation(
                event_id="qonto-publication-1",
                owner_id=A,
                input_digest="digest",
                source_ref="qonto:transaction-1@1",
                origin="interactive",
                caller_class="verified_human_correction",
                target_family="user",
                state="committed",
                result={"committed_ids": [[blob_id, "version-1"]]},
            )
        )


@pytest.fixture
def planted(store):
    key = current_company_key()
    entity = entity_namespace(key)
    listed = {
        "person": _plant(store, A, entity, PERSON),
        "company": _plant(store, B, entity, COMPANY),
        "legacy_person": _plant(store, A, entity, LEGACY_PERSON),
        "unstated": _plant(store, B, entity, HEADERLESS),
        "other": _plant(store, A, entity, OTHER_KIND),
        "bank_company": _plant(store, A, entity, BANK_COMPANY),
        "protected": _plant(
            store,
            A,
            entity,
            "#IDENTIFIERS\nEntity type: PERSON\nName: Leaky Card\n"
            f"#ABOUT\nCopied the binding {key} into a note.\n#HISTORY\n- pasted",
        ),
    }
    listed["protected_header"] = _plant(
        store,
        B,
        entity,
        f"#IDENTIFIERS\nEntity type: note {key}\n#ABOUT\nA pasted binding.\n#HISTORY\n- pasted",
    )
    _mark_bank_derived(listed["bank_company"])
    hidden = {
        "style_in_user": _plant(store, A, entity, STYLE_IN_USER),
        "legacy_style_in_user": _plant(store, A, entity, LEGACY_STYLE_IN_USER),
        "template_in_user": _plant(store, B, entity, TEMPLATE_IN_USER),
        "account_scope_in_user": _plant(store, A, entity, ACCOUNT_SCOPE_IN_USER),
        "fact": _plant(
            store, A, facts_namespace(key), "Category: hours\nKey: opening\nValue: Nine."
        ),
        "a_template": _plant(store, A, rule_namespaces(A)[0], "Never promise a callback time."),
        "a_prefs": _plant(store, A, rule_namespaces(A)[1], "Prefers short replies."),
        "b_template": _plant(store, B, rule_namespaces(B)[0], "Sign with the warehouse phone."),
        "foreign_person": _foreign(entity_namespace(OTHER_KEY), PERSON),
        "foreign_in_our_namespace": _foreign(entity, COMPANY),
    }
    return listed, hidden


def _reader():
    from zylch.rpc.memory_join import _reader

    return _reader()


#: More pages than any planted store needs: a cursor that does not advance fails fast.
MAX_PAGES = 50


def _read_all(owner, kind=None, limit=2):
    pages, cursor = [], None
    for _ in range(MAX_PAGES):
        page = _reader().list_entity_records(owner, kind, cursor, limit)
        pages.append(page)
        cursor = page["next_cursor"]
        if cursor is None:
            return pages
    pytest.fail("the reading never reached its last page")


# ─── the full reading ─────────────────────────────────────────


def test_a_full_reading_returns_exactly_the_planted_people_and_companies(planted):
    listed, hidden = planted
    pages = _read_all(B)
    ids = [record["id"] for page in pages for record in page["records"]]
    assert sorted(ids) == ids, "pages are in ascending id order"
    assert len(ids) == len(set(ids)), "no record appears twice"
    assert set(ids) == set(listed.values())
    assert not set(ids) & set(hidden.values())
    assert all(len(page["records"]) <= 2 for page in pages)
    first = pages[0]
    assert first["counts"] == {
        "person": 3,
        "company": 2,
        "other": 2,
        "unstated": 1,
        "total": 8,
    }
    assert first["held_back_rules"] == 4
    assert len(ids) == first["counts"]["total"]
    for page in pages:
        assert page["counts"] == first["counts"]
        assert page["held_back_rules"] == 4
        assert page["mutation_seq"] == first["mutation_seq"]


def test_each_record_carries_its_stated_kind_and_full_text(planted):
    listed, _ = planted
    records = {r["id"]: r for page in _read_all(B, limit=50) for r in page["records"]}
    assert records[listed["person"]]["kind"] == "person"
    assert records[listed["person"]]["content"] == PERSON
    assert records[listed["legacy_person"]]["kind"] == "person"
    assert records[listed["legacy_person"]]["stated_type"] == "person"
    assert records[listed["company"]]["kind"] == "company"
    assert records[listed["unstated"]]["kind"] == "unstated"
    assert records[listed["unstated"]]["stated_type"] == ""
    assert records[listed["other"]]["kind"] == "other"
    assert records[listed["other"]]["stated_type"] == "Case addendum (dated)"
    assert records[listed["person"]]["updated_at"]
    assert "source_available" not in records[listed["person"]]


def test_a_finance_derived_record_is_listed_with_its_bank_annotation(planted):
    listed, _ = planted
    records = {r["id"]: r for page in _read_all(B, limit=50) for r in page["records"]}
    bank = records[listed["bank_company"]]
    assert bank["historical_finance_snapshot"] is True
    assert bank["source_available"] is False
    assert bank["content"] == BANK_COMPANY


def test_a_record_holding_the_company_key_is_listed_without_its_text(planted):
    listed, _ = planted
    key = current_company_key()
    pages = _read_all(B, limit=50)
    records = {r["id"]: r for page in pages for r in page["records"]}
    protected = records[listed["protected"]]
    assert protected["content"] is None
    assert protected["withheld"] == "protected binding data"
    in_header = records[listed["protected_header"]]
    assert in_header["kind"] == "other"
    assert in_header["content"] is None and in_header["stated_type"] == ""
    assert in_header["withheld"] == "protected binding data"
    assert key not in json.dumps(pages)


def test_the_other_account_reads_the_same_people_and_no_rule(planted):
    listed, hidden = planted
    from_a = {r["id"] for page in _read_all(A) for r in page["records"]}
    assert from_a == set(listed.values())
    assert not from_a & set(hidden.values())


# ─── filters ──────────────────────────────────────────────────


def test_person_and_company_narrow_the_page_never_the_counts(planted):
    listed, _ = planted
    people = _read_all(B, kind="person")
    companies = _read_all(B, kind="company")
    assert {r["id"] for p in people for r in p["records"]} == {
        listed["person"],
        listed["legacy_person"],
        listed["protected"],
    }
    assert {r["id"] for p in companies for r in p["records"]} == {
        listed["company"],
        listed["bank_company"],
    }
    full = _read_all(B)[0]["counts"]
    assert all(p["counts"] == full for p in people + companies)


# ─── change during a reading ──────────────────────────────────


def test_a_change_during_the_reading_shows_and_unchanged_records_appear_once(planted, store):
    listed, _ = planted
    first = _reader().list_entity_records(B, None, None, 2)
    seen = [r["id"] for r in first["records"]]
    unread = sorted(set(listed.values()) - set(seen))
    deleted, updated = unread[0], unread[1]
    assert store.delete_blob(deleted, B)
    seeding.update_blob(store, updated, B, COMPANY + "\n- moved to net-60 terms")
    created = _plant(store, B, entity_namespace(current_company_key()), PERSON)

    cursor, later = first["next_cursor"], []
    for _ in range(MAX_PAGES):
        if cursor is None:
            break
        page = _reader().list_entity_records(B, None, cursor, 2)
        later.append(page)
        cursor = page["next_cursor"]
    else:
        pytest.fail("the reading never reached its last page")
    after = [r["id"] for page in later for r in page["records"]]
    assert all(page["mutation_seq"] != first["mutation_seq"] for page in later)
    every = seen + after
    assert len(every) == len(set(every))
    unchanged = set(listed.values()) - {deleted, updated}
    assert unchanged <= set(every)
    assert deleted not in every
    assert (created in every) == (created > seen[-1])


# ─── no write, no cost ────────────────────────────────────────


def _snapshot(path):
    with sqlite3.connect(path) as conn:
        tables = [
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            )
        ]
        return {
            name: conn.execute(f'SELECT * FROM "{name}" ORDER BY rowid').fetchall()
            for name in tables
        }


def test_a_full_reading_writes_nothing_and_constructs_no_model_client(planted, monkeypatch):
    import zylch.llm.client as llm_client

    def refuse(*args, **kwargs):
        raise AssertionError("memory.list must never construct a model client")

    monkeypatch.setattr(llm_client.LLMClient, "__init__", refuse)
    company_path = dbm.current_memory_engine().url.database
    profile_path = dbm.get_engine().url.database
    before = (_snapshot(company_path), _snapshot(profile_path))
    _read_all(B, limit=1)
    assert (_snapshot(company_path), _snapshot(profile_path)) == before


def test_an_empty_memory_reads_as_empty(store):
    page = _reader().list_entity_records(B, None, None, 100)
    assert page["records"] == [] and page["next_cursor"] is None
    assert page["counts"]["total"] == 0 and page["held_back_rules"] == 0


# ─── through the dispatcher ───────────────────────────────────


async def _call(method, params=None):
    from zylch.rpc.dispatch import dispatch_raw

    frame = {"jsonrpc": "2.0", "id": 7, "method": method}
    if params is not None:
        frame["params"] = params
    return await dispatch_raw(json.dumps(frame), lambda *args: None)


@pytest.mark.asyncio
async def test_the_dispatcher_serves_a_page_and_its_capability(planted, as_b):
    response = await _call("memory.list", {"kind": "company", "limit": 1})
    result = response["result"]
    assert result["available"] is True and result["kind"] == "company"
    assert len(result["records"]) == 1 and result["next_cursor"] is not None
    assert result["counts"]["total"] == 8
    capabilities = (await _call("system.capabilities"))["result"]
    assert capabilities["memory_list"] == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "params",
    [
        {"kind": "style"},
        {"kind": ""},
        {"limit": 0},
        {"limit": 201},
        {"limit": True},
        {"limit": "5"},
        {"cursor": ""},
        {"cursor": "x" * 65},
        {"cursor": "a/../b"},
        {"cursor": 5},
        {"unknown": 1},
    ],
)
async def test_the_dispatcher_refuses_invalid_arguments(planted, as_b, params):
    response = await _call("memory.list", params)
    assert response["error"]["code"] == -32602


@pytest.mark.asyncio
async def test_an_unexpected_failure_never_returns_or_logs_the_key(
    planted, as_b, monkeypatch, caplog
):
    from zylch.memory.blob_reads import BlobReads

    key = current_company_key()

    def fail(*args, **kwargs):
        raise RuntimeError(f"(sqlite3.OperationalError) disk I/O error [parameters: ('{key}',)]")

    monkeypatch.setattr(BlobReads, "list_entity_records", fail)
    caplog.set_level("DEBUG")
    response = await _call("memory.list", {})
    assert response["error"]["code"] == -32603
    assert key not in json.dumps(response)
    assert key not in caplog.text


@pytest.mark.asyncio
async def test_unavailable_memory_answers_instead_of_failing(company_db, as_b, monkeypatch):
    reason = "no company memory store exists for this key on this host"
    monkeypatch.setattr(dbm, "memory_unavailable_reason", lambda: reason)
    result = (await _call("memory.list", {}))["result"]
    assert result["available"] is False and result["reason"] == reason
    assert result["records"] == [] and result["counts"]["total"] == 0
