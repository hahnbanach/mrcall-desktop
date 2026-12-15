"""Tokenized dual-field IDF lexical scoring for hybrid memory search.

Searches structured identifier *values* (never scaffolding labels such as
``Entity type: PERSON`` or ``Scope: entity``) and card body prose
(``#ABOUT`` / ``#HISTORY``) separately with Unicode word boundaries and
punctuation normalization.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from typing import Dict, Sequence, Set, Tuple

_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_DATE_RE = re.compile(r"\d{4}[-/.]\d{1,2}[-/.]\d{1,2}|\d{1,2}[-/.]\d{1,2}[-/.]\d{4}")
_PHONE_RE = re.compile(r"(?<![\w@])\+?\d[\d\s().-]{6,}\d(?![\w@])")
_CODE_RE = re.compile(r"\b[a-z0-9]+(?:-[a-z0-9]+)+\b", re.IGNORECASE)
_WORD_RE = re.compile(r"[^\W_]+")
_HEADER_LINE_RE = re.compile(r"^([A-Za-z][A-Za-z ._-]{0,40}):\s*(.*)$")

_DROPPED_HEADER_LABELS = frozenset({"entity type", "scope"})

_SCAFFOLD_TOKENS = frozenset(
    {
        "entity",
        "type",
        "scope",
        "person",
        "company",
        "fact",
        "style",
        "template",
        "name",
        "email",
        "e-mail",
        "phone",
        "mobile",
        "tel",
        "telephone",
        "website",
        "address",
        "vat",
        "lid",
        "category",
        "key",
        "value",
        "identifiers",
        "about",
        "history",
        "shared",
        "none",
    }
)

_QUESTION_STOPWORDS = frozenset(
    {
        # Italian question/function words (>= 3 chars; <3 chars already dropped unless numeric)
        "che",
        "chi",
        "come",
        "con",
        "cosa",
        "cui",
        "dai",
        "dal",
        "dalla",
        "dalle",
        "dallo",
        "degli",
        "dei",
        "del",
        "della",
        "delle",
        "dello",
        "dove",
        "ecco",
        "era",
        "gli",
        "hanno",
        "info",
        "informazioni",
        "loro",
        "mia",
        "mie",
        "miei",
        "mio",
        "negli",
        "nei",
        "nel",
        "nella",
        "nelle",
        "nello",
        "non",
        "nostra",
        "nostre",
        "nostri",
        "nostro",
        "per",
        "perché",
        "perche",
        "può",
        "puo",
        "qual",
        "quale",
        "quali",
        "quando",
        "quanto",
        "quanti",
        "quella",
        "quelle",
        "quelli",
        "quello",
        "questa",
        "queste",
        "questi",
        "questo",
        "siamo",
        "sono",
        "sopra",
        "sotto",
        "sui",
        "sul",
        "sulla",
        "sulle",
        "sullo",
        "sua",
        "sue",
        "suo",
        "suoi",
        "tra",
        "una",
        "uno",
        "abbiamo",
        # English question/function words
        "about",
        "all",
        "and",
        "are",
        "can",
        "does",
        "for",
        "from",
        "has",
        "have",
        "how",
        "not",
        "our",
        "that",
        "the",
        "their",
        "this",
        "what",
        "when",
        "where",
        "which",
        "who",
        "with",
    }
)


def identifier_values_text(content: str) -> str:
    """Return only structured identifier *values* from ``#IDENTIFIERS`` (no labels)."""
    if not content:
        return ""
    lines = content.splitlines()
    has_section = any(line.strip().upper().startswith("#IDENTIFIERS") for line in lines)
    out: list[str] = []
    if has_section:
        in_block = False
        for line in lines:
            stripped = line.strip()
            if stripped.startswith("#"):
                in_block = stripped.upper().startswith("#IDENTIFIERS")
                continue
            if not in_block or not stripped:
                continue
            clean = stripped.lstrip("-*•").strip()
            m = _HEADER_LINE_RE.match(clean)
            if m:
                label = m.group(1).strip().lower()
                if label in _DROPPED_HEADER_LABELS:
                    continue
                val = m.group(2).strip()
                if val and val.lower() not in ("(none)", "none", "n/a"):
                    out.append(val)
            else:
                out.append(clean)
        return "\n".join(out)

    # Pre-header legacy flat fact (Category/Key lines at top).
    for line in lines[:4]:
        m = _HEADER_LINE_RE.match(line.strip())
        if m and m.group(1).strip().lower() in ("category", "key"):
            val = m.group(2).strip()
            if val:
                out.append(val)
    return "\n".join(out)


def body_text(content: str) -> str:
    """Return non-header card body text (``#ABOUT`` / ``#HISTORY`` or headerless content)."""
    if not content:
        return ""
    lines = content.splitlines()
    if not any(line.strip().upper().startswith("#IDENTIFIERS") for line in lines):
        return content
    out: list[str] = []
    in_ident = False
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("#"):
            in_ident = stripped.upper().startswith("#IDENTIFIERS")
            continue
        if in_ident or not stripped:
            continue
        if stripped.lower().startswith("value:"):
            stripped = stripped.split(":", 1)[1].strip()
        if stripped:
            out.append(stripped)
    return "\n".join(out)


def tokenize(text: str, *, filter_query_noise: bool = False) -> Set[str]:
    """Tokenize text into normalized words, numbers, emails, phones, and codes."""
    if not text:
        return set()
    tokens: Set[str] = set()

    def _collect_email(match: re.Match[str]) -> str:
        tokens.add(match.group(0).strip().lower())
        return " "

    def _collect_phone(match: re.Match[str]) -> str:
        raw = match.group(0)
        if _DATE_RE.fullmatch(raw.strip()):
            return raw
        digits = re.sub(r"\D+", "", raw)
        if len(digits) >= 7:
            tokens.add(digits)
            if raw.strip().startswith("+") or digits.startswith("00"):
                norm_digits = digits[2:] if digits.startswith("00") else digits
                tokens.add("+" + norm_digits)
            return " "
        return raw

    masked = _EMAIL_RE.sub(_collect_email, text)
    masked = _PHONE_RE.sub(_collect_phone, masked)
    for match in _CODE_RE.findall(masked):
        tokens.add(match.casefold())
    for word in _WORD_RE.findall(masked.casefold()):
        if (word.isdigit() and len(word) >= 2) or len(word) >= 3:
            tokens.add(word)
    if filter_query_noise:
        tokens -= _SCAFFOLD_TOKENS
        tokens -= _QUESTION_STOPWORDS
    return tokens


def _token_matches(query_tok: str, field_toks: Set[str]) -> bool:
    if query_tok in field_toks:
        return True
    if len(query_tok) >= 4 and not query_tok.isdigit() and "@" not in query_tok:
        return any(query_tok in ft for ft in field_toks)
    return False


def score_blobs(query: str, rows: Sequence[Tuple[str, str]]) -> Dict[str, float]:
    """Score ``(blob_id, content)`` pairs using IDF-weighted identifier + body coverage."""
    if not query or not query.strip() or not rows:
        return {}
    effective_query = (
        identifier_values_text(query)
        if "#IDENTIFIERS" in query.upper()
        else query
    )
    if not effective_query.strip():
        effective_query = query

    q_tokens = tokenize(effective_query, filter_query_noise=True)
    if not q_tokens:
        q_tokens = tokenize(effective_query, filter_query_noise=False)
    if not q_tokens:
        return {}

    parsed: list[Tuple[str, Set[str], Set[str]]] = []
    doc_freq: Counter[str] = Counter()
    for blob_id, content in rows:
        id_toks = tokenize(identifier_values_text(content))
        bd_toks = tokenize(body_text(content))
        parsed.append((blob_id, id_toks, bd_toks))
        combined = id_toks | bd_toks
        for qt in q_tokens:
            if _token_matches(qt, combined):
                doc_freq[qt] += 1

    num_docs = max(len(parsed), 1)
    weights = {
        qt: math.log(1.0 + num_docs / (1.0 + doc_freq[qt]))
        for qt in q_tokens
    }
    total_weight = sum(weights.values()) or 1.0

    scores: Dict[str, float] = {}
    for blob_id, id_toks, bd_toks in parsed:
        id_w = sum(weights[qt] for qt in q_tokens if _token_matches(qt, id_toks))
        bd_w = sum(weights[qt] for qt in q_tokens if _token_matches(qt, bd_toks))
        if id_w == 0.0 and bd_w == 0.0:
            continue
        union_w = sum(
            weights[qt]
            for qt in q_tokens
            if _token_matches(qt, id_toks) or _token_matches(qt, bd_toks)
        )
        id_cov = id_w / total_weight
        bd_cov = bd_w / total_weight
        union_cov = union_w / total_weight
        score = min(1.0, max(id_cov, 0.85 * bd_cov, 0.90 * union_cov + 0.10 * id_cov))
        if score > 0.0:
            scores[blob_id] = score
    return scores
