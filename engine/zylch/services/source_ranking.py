import math
import re
from collections import Counter


def terms(text):
    return {word for word in re.findall(r"[^\W_]+", text.casefold()) if len(word) >= 3}


def passage(text, query_terms, size=384):
    text = text or ""
    if len(text) <= size:
        return text
    folded = text.lower()
    starts = {max(0, folded.find(word) - size // 4) for word in query_terms}
    start = max(
        sorted(starts or {0}), key=lambda pos: len(terms(text[pos : pos + size]) & query_terms)
    )
    return text[start : start + size]


def ranked_positions(query, texts):
    query_terms = terms(query)
    matches = [terms(text) & query_terms for text in texts]
    frequencies = Counter(term for match in matches for term in match)
    weights = {term: math.log1p(len(matches) / count) for term, count in frequencies.items()}
    return sorted(
        range(len(texts)),
        key=lambda index: -sum(weights[term] for term in sorted(matches[index])),
    )
