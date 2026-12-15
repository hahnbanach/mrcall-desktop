"""Regression tests for dual-field tokenized IDF lexical + hybrid retrieval."""

from __future__ import annotations

import pytest

from zylch.memory import BlobStorage, HybridSearchEngine
from zylch.memory.company_key import entity_namespace, facts_namespace, rule_namespaces
from zylch.memory.lexical_search import score_blobs
from zylch.storage.database import get_session

from tests.memory.mnemonic_env import COMPANY_A, COMPANY_B, OWNER_A, OWNER_B, BagOfWordsEmbedder, boot
from tests.memory.seeding import store_blob


@pytest.fixture
def embedder():
    return BagOfWordsEmbedder()


def _seed_corpus(tmp_path, monkeypatch, embedder):
    boot(monkeypatch, tmp_path, OWNER_A, COMPANY_A)
    storage = BlobStorage(get_session, embedder)
    ns_user = entity_namespace(COMPANY_A)
    ns_facts = facts_namespace(COMPANY_A)
    ns_rule_a = rule_namespaces(OWNER_A)[0]
    ns_rule_b = rule_namespaces(OWNER_B)[0]

    filler = (
        "Quarterly logistics alignment, pallet labeling, customs insurance, and standard carrier "
        "scheduling across regional hubs. "
    ) * 18

    ids = {
        "boreale": store_blob(
            storage,
            OWNER_A,
            ns_user,
            "#IDENTIFIERS\nEntity type: COMPANY\nScope: entity\nName: Boreale Srl\nEmail: ordini@boreale.invalid\n"
            "#ABOUT\nAgreed negotiated price: EUR 74/month starting from the October renewal.\n"
            "#HISTORY\nCorrected by operator.",
        )["id"],
        "acme": store_blob(
            storage,
            OWNER_A,
            ns_user,
            "#IDENTIFIERS\nEntity type: COMPANY\nScope: entity\nName: Acme Industria\nPhone: +39 02 123456\n"
            "#ABOUT\nForwarding number is +39 02 123456 (replaces +39 02 999999).\n#HISTORY\nUpdated.",
        )["id"],
        "unrelated_person": store_blob(
            storage,
            OWNER_A,
            ns_user,
            "#IDENTIFIERS\nEntity type: PERSON\nScope: entity\nName: Mario Verdi\nEmail: mario@unrelated.invalid\n"
            "#ABOUT\nHandles routine warehouse deliveries in Turin.\n#HISTORY\nActive.",
        )["id"],
        "long_tail": store_blob(
            storage,
            OWNER_A,
            ns_user,
            "#IDENTIFIERS\nEntity type: COMPANY\nScope: entity\nName: Valpadana Packaging\nEmail: sales@valpadana.invalid\n"
            f"#ABOUT\n{filler}\nCritical contract clause: maximum defect penalty is EUR 1850 and cold-storage warranty is 18 months.\n"
            "#HISTORY\nAmended late 2026.",
        )["id"],
        "fact_hours": store_blob(
            storage,
            OWNER_A,
            ns_facts,
            "#IDENTIFIERS\nEntity type: FACT\nScope: company\nCategory: opening_hours\nKey: saturday_policy\n"
            "#ABOUT\nValue: Closed every Saturday for maintenance and inventory.\n#HISTORY\nConfirmed.",
        )["id"],
        "rule_a": store_blob(
            storage,
            OWNER_A,
            ns_rule_a,
            "#IDENTIFIERS\nEntity type: STYLE\nScope: account\nCategory: tone\nKey: signoff-a\n"
            "#ABOUT\nPrivate rule ZEBRA-A-ONLY for Owner A.",
        )["id"],
        "rule_b": store_blob(
            storage,
            OWNER_B,
            ns_rule_b,
            "#IDENTIFIERS\nEntity type: STYLE\nScope: account\nCategory: tone\nKey: signoff-b\n"
            "#ABOUT\nPrivate rule FALCON-B-ONLY for Owner B.",
        )["id"],
    }

    boot(monkeypatch, tmp_path, OWNER_B, COMPANY_B)
    storage_b = BlobStorage(get_session, embedder)
    ids["foreign"] = store_blob(
        storage_b,
        OWNER_B,
        entity_namespace(COMPANY_B),
        "#IDENTIFIERS\nEntity type: COMPANY\nScope: entity\nName: Foreign Corp\nEmail: info@foreign.invalid\n"
        "#ABOUT\nSecret TITANIUM-FOREIGN-99 token.",
    )["id"]

    boot(monkeypatch, tmp_path, OWNER_A, COMPANY_A)
    return HybridSearchEngine(get_session, embedder), ids


def test_short_header_tokens_do_not_match_scaffolding_labels():
    rows = [
        ("p1", "#IDENTIFIERS\nEntity type: PERSON\nScope: entity\nName: Mario Verdi\nEmail: mario@x.invalid\n#ABOUT\nBuyer."),
        ("c1", "#IDENTIFIERS\nEntity type: COMPANY\nScope: entity\nName: Boreale Srl\n#ABOUT\nSupplier."),
    ]
    for q in ("per", "il", "di", "in", "co"):
        assert score_blobs(q, rows) == {}


def test_punctuated_and_question_queries_rank_target_first(tmp_path, monkeypatch, embedder):
    engine, ids = _seed_corpus(tmp_path, monkeypatch, embedder)
    r_boreale = engine.search(OWNER_A, "Qual è il prezzo concordato per Boreale?", limit=10, alpha=0.3)
    assert r_boreale and r_boreale[0].blob_id == ids["boreale"]

    r_acme = engine.search(OWNER_A, "Numero forwarding per (Acme)?", limit=10, alpha=0.5)
    assert r_acme and r_acme[0].blob_id == ids["acme"]


def test_long_card_tail_and_fact_topic_rank_first(tmp_path, monkeypatch, embedder):
    engine, ids = _seed_corpus(tmp_path, monkeypatch, embedder)
    r_tail = engine.search(OWNER_A, "maximum defect penalty EUR 1850 cold-storage warranty", limit=10, alpha=0.3)
    assert r_tail and r_tail[0].blob_id == ids["long_tail"]

    r_fact = engine.search(OWNER_A, "closed every Saturday maintenance inventory", limit=10, alpha=0.3)
    assert r_fact and r_fact[0].blob_id == ids["fact_hours"]


def test_exact_phone_and_reconsolidation_header_query(tmp_path, monkeypatch, embedder):
    engine, ids = _seed_corpus(tmp_path, monkeypatch, embedder)
    r_phone = engine.search(OWNER_A, "+39 02 123456", limit=10, alpha=0.3)
    assert r_phone and r_phone[0].blob_id == ids["acme"]
    assert r_phone[0].exact_score == 1.0

    recon = engine.find_for_reconsolidation(
        OWNER_A,
        "#IDENTIFIERS\nEntity type: COMPANY\nName: Boreale Srl\nEmail: ordini@boreale.invalid\n#ABOUT\nNew note.",
        entity_namespace(COMPANY_A),
    )
    assert recon is not None and recon.blob_id == ids["boreale"]
    assert recon.hybrid_score >= engine.RECONSOLIDATION_THRESHOLD


def test_company_and_private_rule_isolation_preserved(tmp_path, monkeypatch, embedder):
    engine, ids = _seed_corpus(tmp_path, monkeypatch, embedder)
    r_foreign = engine.search(OWNER_A, "TITANIUM-FOREIGN-99 Foreign Corp", limit=25, alpha=0.3)
    assert all(r.blob_id != ids["foreign"] for r in r_foreign)

    r_peer_rule = engine.search(OWNER_A, "FALCON-B-ONLY", limit=25, alpha=0.3)
    assert all(r.blob_id != ids["rule_b"] for r in r_peer_rule)

    r_own_rule = engine.search(OWNER_A, "ZEBRA-A-ONLY", limit=25, alpha=0.3)
    assert any(r.blob_id == ids["rule_a"] for r in r_own_rule)


def test_exact_match_score_does_not_concatenate_digits_across_lines(embedder):
    engine = HybridSearchEngine(get_session, embedder)
    multiline = "#IDENTIFIERS\nEntity type: PERSON\nName: Test User\nCode: 33312\nExt: 34567\n#ABOUT\nNote."
    assert engine._exact_match_score(multiline, "3331234567") == 0.0

    single_line = "#IDENTIFIERS\nEntity type: PERSON\nName: Test User\nPhone: +39 333-123-4567\n#ABOUT\nNote."
    assert engine._exact_match_score(single_line, "+393331234567") == 1.0


def test_atomic_email_and_phone_tokenization_preserves_dates():
    rows = [
        ("acme", "#IDENTIFIERS\nEntity type: COMPANY\nName: Acme\nEmail: orders@acme.test\nPhone: +39 02 123456\n#ABOUT\nMain vendor."),
        ("beta", "#IDENTIFIERS\nEntity type: COMPANY\nName: Beta\nEmail: ordini@beta.test\nPhone: +39 02 999888\n#ABOUT\nOther vendor."),
        ("dated", "#IDENTIFIERS\nEntity type: FACT\nCategory: billing\nKey: inv\n#ABOUT\nInvoice dated 2026-10-02."),
    ]
    assert set(score_blobs("orders@acme.test", rows)) == {"acme"}
    assert set(score_blobs("+39 02 123456", rows)) == {"acme"}
    assert "dated" in score_blobs("2026-10-02", rows)
