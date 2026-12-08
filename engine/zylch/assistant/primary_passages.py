"""Compose factual answers from the passages selected for each material requirement."""

from .claim_scope import identity

LABELS = {
    "en": ("Account", "Decision", "Proposal", "Observation", "Record", "Conflicting account", "Translation"),
    "it": ("Testimonianza", "Decisione", "Proposta", "Osservazione", "Documento", "Versione discordante", "Traduzione"),
    "de": ("Bericht", "Entscheidung", "Vorschlag", "Beobachtung", "Dokument", "Abweichender Bericht", "Übersetzung"),
    "fr": ("Témoignage", "Décision", "Proposition", "Observation", "Document", "Version divergente", "Traduction"),
    "es": ("Testimonio", "Decisión", "Propuesta", "Observación", "Documento", "Versión discrepante", "Traducción"),
}
ROLES = ("account", "decision", "proposal", "observation", "record", "conflict")


def passage(review, packet, selection):
    ref = {k: selection.get(k) for k in ("id", "quote")}
    if ref["quote"] == "":
        cited = [r for r in packet["claims"][selection["claim"]]["support"] if r["id"] == ref["id"]]
        if len(cited) != 1:
            return None
        ref = cited[0]
    quote = ref["quote"]
    if not isinstance(quote, str) or not quote.strip() or len(quote) > 640:
        return None
    match = review._citation(ref)
    if not match:
        return None
    handle = ref["id"]
    row = review.reads[handle]
    if quote in row["text"]:
        original = quote
    elif match.get("match") == "line_wrap":
        original = row["text"][match["start"]:match["end"]]
    else:
        return None
    visible = [packet["reads"].get(handle, {}).get("text", "")]
    for span in packet["passages"].values():
        visible.append(span["text"] if span["id"] == handle else span["adjacent"].get(handle, ""))
    if len(original) > 800 or not any(original in text for text in visible):
        return None
    return ref, original


def source_label(row, handle):
    headers = row.get("headers") or {}
    fields = (
        headers.get("from_name") or headers.get("from"), headers.get("subject"),
        row.get("project"), row.get("path"), headers.get("date") or row.get("date"),
    )
    parts = [" ".join(value.split())[:120] for value in fields if isinstance(value, str) and value.strip()]
    if row.get("revision") is not None:
        parts.append(f"rev. {row['revision']}")
    return " · ".join(parts) or handle


def render(review, packet, response, coverage, kept_handles, checks, language):
    language = language.lower() if isinstance(language, str) and language.isalpha() and len(language) in (2, 3) else review.language
    labels = LABELS.get(language)
    selected = {r["id"]: r.get("primary") for r in response["coverage"]} if coverage else {}
    output = {}
    spans = {}
    accepted = set()
    for oid in review.obligations:
        if oid not in coverage:
            continue
        obligation = coverage[oid]
        rows = selected[oid]
        resolved = set()
        if not isinstance(rows, list) or len(rows) > 8:
            rows = []
        complete = bool(rows)
        for row in rows:
            if not isinstance(row, dict):
                complete = False
                continue
            sid, role = row.get("claim"), row.get("role")
            if not isinstance(sid, str) or sid not in obligation["claims"] or role not in ROLES:
                complete = False
                continue
            evidence = passage(review, packet, row)
            check = checks.get(sid, {})
            direct_only = (
                check.get("decision") == "unsupported" and check.get("additional_support") == []
                and check.get("replacement", "") == "" and check.get("gap") == ""
                and isinstance(check.get("addresses"), str) and check["addresses"].strip()
                and check["addresses"] in review.question
            )
            if not evidence or (sid not in kept_handles and not direct_only):
                complete = False
                continue
            ref, quote = evidence
            qualifiers = checks[sid]["additional_support"]
            if any(required["id"] != ref["id"] or required["quote"] not in quote for required in qualifiers):
                complete = False
                continue
            source = review.reads[ref["id"]]
            if source.get("source_kind") == "company memory card" and role != "record":
                complete = False
                continue
            attribution = source_label(source, ref["id"])
            if labels:
                attribution = f"{labels[ROLES.index(role)]} · {attribution}"
            text = f"{attribution}\n«{quote}»"
            candidate = packet["claims"][sid]
            translation = candidate["text"].strip()
            source_language = candidate["source_language"]
            if (
                sid in kept_handles and row.get("faithful_translation") is True
                and isinstance(source_language, str) and source_language.isalpha()
                and len(source_language) in (2, 3) and source_language.lower() != language
                and candidate["support"] == [ref] and 0 < len(translation) <= 900
                and translation != quote
            ):
                marker = labels[-1] if labels else f"{source_language} → {language}"
                text += f"\n{marker}: {translation}"
            claim = {"text": text, "support": [ref]}
            key = identity(claim)
            if translation == quote or row.get("faithful_translation") is not True:
                previous = next((k for k, (h, r, value) in spans.items()
                                 if h == ref["id"] and r == role and quote in value), None)
                if previous is not None:
                    review.obligation_links[previous].append(oid)
                    resolved.add(sid)
                    continue
            if key not in output and len(output) >= 24:
                complete = False
                continue
            spans[key] = ref["id"], role, quote
            output[key] = claim
            review.obligation_links.setdefault(key, []).append(oid)
            review.approved_claims.add(key)
            resolved.add(sid)
        if obligation["state"] in ("answered", "partial") and (not complete or resolved != set(obligation["claims"])):
            obligation["state"] = "partial" if resolved else "missing"
        obligation["claims"] = sorted(resolved)
        accepted.update(resolved)
    return list(output.values()), accepted
