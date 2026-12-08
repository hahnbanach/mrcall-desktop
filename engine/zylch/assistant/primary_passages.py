"""Compose factual answers from the passages selected for each material requirement."""

from dataclasses import dataclass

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
ROLES = ("account", "decision", "proposal", "observation", "record", "conflict", "operative")



@dataclass
class DisplayPassage:
    locator: tuple
    voice: tuple
    quote: str
    attribution: str
    translation: str = ""
    translation_label: str = ""

    def display(self, statements=()):
        quote = self.quote
        if statements and len(quote) > 160:
            quote = quote[:157].rsplit(" ", 1)[0] + "…"
        parts = [*statements, self.attribution, f"«{quote}»"]
        if self.translation and self.translation not in statements:
            parts.append(f"{self.translation_label}: {self.translation}")
        return "\n".join(parts)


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


def render(review, packet, selected, coverage, language):
    language = (
        language.lower()
        if isinstance(language, str) and language.isalpha() and len(language) in (2, 3)
        else review.language
    )
    labels = LABELS.get(language)
    output = {}
    spans = {}
    sentences = {}
    for oid in review.obligations:
        if oid not in coverage:
            continue
        obligation = coverage[oid]
        rows = selected[oid]
        resolved = set()
        if not isinstance(rows, list) or len(rows) > 8:
            rows = []
        complete = bool(rows)
        practice = review.obligations[oid].get("need") in ("practice", "unspecified")
        direct = set()
        supported = {}
        for row in rows:
            if not isinstance(row, dict):
                complete = False
                continue
            sid, role = row.get("claim"), row.get("role")
            if not isinstance(sid, str) or sid not in obligation["claims"] or role not in ROLES:
                complete = False
                continue
            evidence = passage(review, packet, row)
            if not evidence:
                complete = False
                continue
            ref, quote = evidence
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
            proofs = review.obligations[oid].get("direct", [])
            offset = source["text"].find(quote)
            stop = offset + len(quote)
            if (
                any(
                    p["id"] == ref["id"]
                    and (
                        p["start"] <= offset
                        and stop <= p["end"]
                        or offset <= p["start"]
                        and p["end"] <= stop
                    )
                    for p in proofs
                )
                or role == "operative"
                and source["tool"] in ("read_document", "read_company_project")
                or role == "account"
                and voice in (1, 2)
            ):
                direct.add(sid)
            if labels:
                attribution = f"{labels[ROLES.index('record' if role == 'operative' else role)]} · {attribution}"
            translated = marker = ""
            candidate = packet["claims"][sid]
            translation = candidate["text"].strip()
            source_language = candidate["source_language"]
            if (
                voice not in (2, 3)
                and (not practice or sid in direct)
                and row.get("faithful_translation") is True
                and isinstance(source_language, str)
                and source_language.isalpha()
                and len(source_language) in (2, 3)
                and source_language.lower() != language
                and candidate["support"] == [ref]
                and 0 < len(translation) <= 900
                and translation != quote
            ):
                marker = labels[-1] if labels else f"{source_language} → {language}"
                translated = translation
            speaker_key = (voice, row.get("speaker")) if voice in (1, 2) else (voice, None)
            locator = (
                source["tool"],
                source.get("email_id"),
                source.get("project"),
                source.get("path"),
                source.get("revision"),
                source.get("offset"),
                source["sha256"],
            )
            span = DisplayPassage(locator, speaker_key, shown, attribution, translated, marker)
            claim = {"text": span.display(), "support": support}
            key = identity(claim)
            supported[sid] = key if voice not in (2, 3) else None
            if not translated:
                previous = next(
                    (
                        k
                        for k, existing in spans.items()
                        if existing.locator == locator
                        and existing.voice == speaker_key
                        and shown in existing.quote
                    ),
                    None,
                )
                if previous is not None:
                    supported[sid] = previous if supported[sid] else None
                    review.obligation_links[previous].append(oid)
                    resolved.add(sid)
                    continue
            if key not in output and len(output) >= 24:
                complete = False
                continue
            spans[key] = span
            output[key] = claim
            review.obligation_links.setdefault(key, []).append(oid)
            review.approved_claims.add(key)
            resolved.add(sid)
        statements = obligation.pop("statements", [])
        if practice and obligation["state"] == "answered" and not direct:
            obligation["state"] = "partial" if resolved else "missing"
        for sentence, bindings in statements:
            ids = [pid for pid, _ in bindings]
            if practice:
                direct_sources = {ref["id"] for sid, ref in bindings if sid in direct}
                if any(ref["id"] not in direct_sources for _, ref in bindings):
                    continue
            if all(i in resolved and supported.get(i) for i in ids):
                keys = [supported[i] for i in ids]
                refs = [ref for _, ref in bindings]
                sentences.setdefault(sentence, ([], [], []))
                destinations, citations, links = sentences[sentence]
                destinations.extend(keys)
                citations.extend(ref for ref in refs if ref not in citations)
                links.append(oid)
        if obligation["state"] in ("answered", "partial") and (
            not complete or resolved != set(obligation["claims"])
        ):
            obligation["state"] = "partial" if resolved else "missing"
        obligation["claims"] = sorted(resolved)
    return compose(review, output, spans, sentences)


def compose(review, output, spans, sentences):
    for key, span in spans.items():
        if key not in output or span.translation:
            continue
        larger = next(
            (
                k
                for k, other in spans.items()
                if k != key
                and k in output
                and span.locator == other.locator
                and span.voice == other.voice
                and span.quote in other.quote
                and (len(span.quote) < len(other.quote) or other.translation)
            ),
            None,
        )
        if larger:
            review.obligation_links[larger].extend(review.obligation_links.pop(key))
            review.approved_claims.discard(key)
            del output[key]
            for destinations, _, _ in sentences.values():
                destinations[:] = [larger if k == key else k for k in destinations]
    by_key = {}
    for sentence, (destinations, refs, links) in sentences.items():
        key = destinations[0]
        if key in output:
            by_key.setdefault(key, []).append((sentence, refs, links))
    for key, lines in by_key.items():
        original = output[key]
        text = spans[key].display([sentence for sentence, _, _ in lines])
        support = list(original["support"])
        links = review.obligation_links.pop(key)
        for _, refs, obligations in lines:
            support.extend(ref for ref in refs if ref not in support)
            links.extend(obligations)
        claim = {"text": text, "support": support}
        output[key] = claim
        review.approved_claims.discard(key)
        review.approved_claims.add(identity(claim))
        review.obligation_links[identity(claim)] = list(dict.fromkeys(links))
    return list(output.values())
