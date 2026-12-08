"""Compose factual answers from the passages selected for each material requirement."""

from .claim_scope import identity

LABELS = {
    "en": ("Account", "Decision", "Proposal", "Observation", "Record", "Conflicting account", "Translation"),
    "it": ("Testimonianza", "Decisione", "Proposta", "Osservazione", "Documento", "Versione discordante", "Traduzione"),
    "de": ("Bericht", "Entscheidung", "Vorschlag", "Beobachtung", "Dokument", "Abweichender Bericht", "Übersetzung"),
    "fr": ("Témoignage", "Décision", "Proposition", "Observation", "Document", "Version divergente", "Traduction"),
    "es": ("Testimonio", "Decisión", "Propuesta", "Observación", "Documento", "Versión discrepante", "Traducción"),
}
MAIL = {
    "en": ("Message from", "Sender’s own words", "Quoted in the message", "Speaker not established by this passage"),
    "it": ("Messaggio di", "Parole del mittente", "Citazione nel messaggio", "Il passaggio non identifica con certezza chi parla"),
    "de": ("Nachricht von", "Eigene Worte des Absenders", "In der Nachricht zitiert", "Aus dieser Passage geht nicht hervor, wer spricht"),
    "fr": ("Message de", "Propos de l’expéditeur", "Citation dans le message", "Ce passage ne permet pas d’identifier la personne qui parle"),
    "es": ("Mensaje de", "Palabras del remitente", "Cita en el mensaje", "El pasaje no identifica con certeza a quien habla"),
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


def source_label(row, handle, mail_labels):
    headers = row.get("headers") or {}
    fields = (
        headers.get("subject"),
        row.get("project"), row.get("path"), headers.get("date") or row.get("date"),
    )
    parts = [" ".join(value.split())[:120] for value in fields if isinstance(value, str) and value.strip()]
    sender = headers.get("from_name") or headers.get("from")
    if row["tool"] == "read_email" and isinstance(sender, str) and sender.strip():
        parts.insert(0, f"{mail_labels[0]} {' '.join(sender.split())[:120]}")
    if row.get("revision") is not None:
        parts.append(f"rev. {row['revision']}")
    return " · ".join(parts) or handle


def mail_voice(review, packet, selection, ref, quote):
    source = review.reads[ref["id"]]
    body = source["text"]
    speaker = selection.get("speaker")
    if not isinstance(speaker, str) or not speaker.strip() or len(speaker) > 160:
        return 3, quote, [ref]
    if selection.get("voice") == "quoted":
        context = selection.get("attribution_context")
        if isinstance(context, str) and quote in context and speaker in context and (context == quote or speaker in context.replace(quote, "", 1)):
            evidence = passage(review, packet, {**selection, "quote": context})
            if evidence and body.count(context) == 1 and context.count(quote) == 1:
                return 2, context, [ref] if evidence[0] == ref else [ref, evidence[0]]
    if selection.get("voice") == "sender" and source.get("body_field") == "body_plain":
        headers = source.get("headers") or {}
        if speaker in (headers.get("from_name"), headers.get("from")) and body.count(quote) == 1:
            start = body.index(quote)
            lead = body[:start + len(quote)]
            prefix = body[:start].replace("\r\n", "\n")
            at_boundary = not prefix.strip() or prefix.endswith("\n\n") or prefix.rstrip().endswith((".", "!", "?"))
            if (
                at_boundary and len(lead) <= 4096
                and any(lead in segment for segment in [
                    packet["reads"].get(ref["id"], {}).get("text", ""),
                    *(s["text"] for s in packet["passages"].values() if s["id"] == ref["id"]),
                ])
                and all(c.isalnum() or c.isspace() or c in ".,;!?()'’-/%" for c in lead)
                and all(line.strip("- _") for line in lead.splitlines() if line.strip())
            ):
                return 1, quote, [ref]
    return 3, quote, [ref]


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
            mail_labels = MAIL.get(language, MAIL["en"])
            attribution = source_label(source, ref["id"], mail_labels)
            shown, support, voice = quote, [ref], None
            if source["tool"] == "read_email":
                voice, shown, support = mail_voice(review, packet, row, ref, quote)
                attribution += " · " + mail_labels[voice]
                if voice == 3 and row.get("speaker_required") is True:
                    complete = False
            if labels:
                attribution = f"{labels[ROLES.index(role)]} · {attribution}"
            text = f"{attribution}\n«{shown}»"
            candidate = packet["claims"][sid]
            translation = candidate["text"].strip()
            source_language = candidate["source_language"]
            if (
                sid in kept_handles and voice not in (2, 3) and row.get("faithful_translation") is True
                and isinstance(source_language, str) and source_language.isalpha()
                and len(source_language) in (2, 3) and source_language.lower() != language
                and candidate["support"] == [ref] and 0 < len(translation) <= 900
                and translation != quote
            ):
                marker = labels[-1] if labels else f"{source_language} → {language}"
                text += f"\n{marker}: {translation}"
            claim = {"text": text, "support": support}
            key = identity(claim)
            speaker_key = (voice, row.get("speaker")) if voice in (1, 2) else (voice, None)
            if translation == quote or row.get("faithful_translation") is not True:
                previous = next((k for k, (h, r, v, value) in spans.items()
                                 if h == ref["id"] and r == role and v == speaker_key and shown in value), None)
                if previous is not None:
                    review.obligation_links[previous].append(oid)
                    resolved.add(sid)
                    continue
            if key not in output and len(output) >= 24:
                complete = False
                continue
            spans[key] = ref["id"], role, speaker_key, shown
            output[key] = claim
            review.obligation_links.setdefault(key, []).append(oid)
            review.approved_claims.add(key)
            resolved.add(sid)
        if obligation["state"] in ("answered", "partial") and (not complete or resolved != set(obligation["claims"])):
            obligation["state"] = "partial" if resolved else "missing"
        obligation["claims"] = sorted(resolved)
        accepted.update(resolved)
    return list(output.values()), accepted
