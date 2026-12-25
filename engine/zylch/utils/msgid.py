"""Message-ID normalisation for reply threading.

`In-Reply-To` and `References` are not free text: every entry is an RFC 5322
`msg-id`, `<id-left@id-right>`. A value that is not one is worse than an absent
header. The recipient's client cannot thread the reply, so the answer arrives
as a new conversation; and `services/solve_tools.py` looks the parent up by
`Email.message_id_header == in_reply_to`, so the sent mirror is filed under a
new thread and the conversation reads as unanswered from then on.

The threading arguments reach `storage.create_draft` as free strings chosen by
the model — `assistant/prompts.py` instructs it to copy the id out of a
`search_emails` result — and nothing between that call and the SMTP socket
inspected them. The malformation observed in the wild is HTML entity escaping,
`&lt;id@host&gt;`, emitted by the model although the search result it read
carried the plain `<id@host>`.

These helpers repair what can be repaired and drop what cannot, at the two
boundaries that matter: persisting a draft, and building the MIME message.
Dropping is the deliberate failure mode — a missing reference costs threading
on one message, an invalid one also poisons every later match on that thread.

Mail that left with such headers in September 2026 is still in the mailboxes,
and the customers' programs copied the escaped ids into their own `References`.
The rows of one conversation are therefore stored under `<ID>` and under
`&lt;ID&gt;`. A reader asks for every form (`thread_id_forms`), a new row is
stored under the plain one (`plain_thread_id`), and a header is written with the
real ids (`unescape_ids`). Stored rows keep the form they have: the assignment
evidence compares it with the header on the server.
"""

import html
import logging
import re
from email import policy
from email.errors import HeaderParseError
from email.header import decode_header
from typing import Any, List, Optional, Union

logger = logging.getLogger(__name__)

# `<id-left@id-right>`: no whitespace, no nested angle brackets, one `@` at
# minimum. Deliberately permissive about the rest — real ids in the wild carry
# `+`, `=`, `/` and dots, and rejecting a deliverable id helps nobody.
_MSGID = re.compile(r"^<[^<>\s\x00-\x1f\x7f]+@[^<>\s\x00-\x1f\x7f]+>$")
_BARE = re.compile(r"^[^<>\s\x00-\x1f\x7f]+@[^<>\s\x00-\x1f\x7f]+$")
_CONTROLS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_THREAD_HEADERS = ("in-reply-to", "references")

def read_threading(value) -> str:
    """Recover identifiers from legacy RFC 2047 headers, including adjacent IDs."""
    value = str(value or "")
    if re.search(r"(?:^|\s)=\?", value):
        try:
            value = "".join(part.decode(charset or "ascii") if isinstance(part, bytes) else part
                            for part, charset in decode_header(value))
        except (ValueError, LookupError, UnicodeError, HeaderParseError):
            return value
    return value.replace("><", "> <")


_BRACKETED = re.compile(r"<[^<>\s\x00-\x1f\x7f]+>")


def outside_comments(value, *, quoted_names=False):
    """Remove nested comments, preserving bracketed tokens and quoted address names."""
    depth = 0
    kept = []
    pattern = r'<[^<>]*>|\\.|[()]|[^<"()\\]+|[<"\\]'
    if quoted_names:
        pattern = r'"(?:\\.|[^"\\])*"|' + pattern
    for token in re.findall(pattern, value):
        if token == "(":
            depth += 1
        elif token == ")" and depth:
            depth -= 1
        elif not depth:
            kept.append(token)
    return "".join(kept)


def read_identifiers(value) -> list[str]:
    """Read bracketed identifiers, also the local IDs that cannot be written in replies."""
    value = str(value or "")
    if _BRACKETED.fullmatch(value) and "&lt;" not in value and "&gt;" not in value:
        return [value]
    text = unescape_ids(read_threading(value))
    return _BRACKETED.findall(outside_comments(text) if "(" in text else text)


def header_ids(value) -> str:
    """Canonical header text, keeping the old text when there is no identifier."""
    return " ".join(read_identifiers(value)) or read_threading(value).strip()


def first_identifier(value) -> str:
    ids = read_identifiers(value)
    return ids[0] if ids else str(value or "").strip()


def legacy_threading(message, name):
    """Only allow header defects explained by a recoverable encoded ID chain."""
    raw = next((value for key, value in message.raw_items() if key.lower() == name.lower()), "")
    text = read_threading(raw)
    return (name.lower() in _THREAD_HEADERS and "=?" in raw and not _CONTROLS.search(text)
            and bool(text.split()) and all(_MSGID.fullmatch(item) for item in text.split()))


class _ThreadingFold:
    def _threading(self, name, value):
        if name.lower() not in _THREAD_HEADERS:
            return None
        text = read_threading(value)
        ids = text.split()
        if _CONTROLS.search(text):
            ids = [item for item in re.split(r"[ \t\r\n]+", text) if item.isascii() and _MSGID.fullmatch(item)]
        elif not ids or not all(item.isascii() and _MSGID.fullmatch(item) for item in ids):
            return None
        lines = [name + ":"]
        for item in ids:
            if len(lines[-1]) + len(item) + 1 > 998:
                lines.append("")
            lines[-1] += " " + item
        return self.linesep.join(lines) + self.linesep

    def fold(self, name, value):
        original = super().fold(name, value)
        folded = self._threading(name, value) if (
            "=?" in original or "><" in original or _CONTROLS.search(original)
            or any(len(line) > 998 for line in original.splitlines())
        ) else None
        return folded if folded is not None else original

    def fold_binary(self, name, value):
        original = super().fold_binary(name, value)
        folded = self._threading(name, value) if (
            b"=?" in original or b"><" in original or _CONTROLS.search(original.decode("ascii", "ignore"))
            or any(len(line) > 998 for line in original.splitlines())
        ) else None
        return folded.encode("ascii") if folded is not None else original


class _ThreadingPolicy(_ThreadingFold, policy.EmailPolicy):
    pass


class _ThreadingCompatPolicy(_ThreadingFold, policy.Compat32):
    pass


def threading_policy(original):
    """Set only reply-header folding at serialization; retain every other policy setting."""
    cls = _ThreadingPolicy if isinstance(original, policy.EmailPolicy) else _ThreadingCompatPolicy
    return cls(**original.__dict__)


def canonical_draft_thread_id(value: Optional[str]) -> Optional[str]:
    if not isinstance(value, str):
        return value
    atom = r"[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+"
    dot_atom = rf"{atom}(?:\.{atom})*"
    if re.fullmatch(rf"{dot_atom}@{dot_atom}", value):
        return f"<{value}>"
    return value


def is_message_id(value: str) -> bool:
    """True for exactly one `<id-left@id-right>`, false for a header with free text."""
    return bool(_MSGID.fullmatch(value)) and canonical_draft_thread_id(value[1:-1]) == value


def unescape_ids(header: str) -> str:
    """A threading header with the ids as their mail programs wrote them.

    Undoes one `html.escape`, and the second pair of brackets that some servers
    put around an escaped id. An id without an escaped bracket stays as it is,
    because `&amp;` can be part of a real one.
    """
    if "&lt;" not in header and "&gt;" not in header:
        return header
    return re.sub(r"\S+", lambda found: _unescape_id(found.group()), header)


def _unescape_id(value: str) -> str:
    if "&lt;" not in value and "&gt;" not in value:
        return value
    for entity, char in (("&lt;", "<"), ("&gt;", ">"), ("&quot;", '"'), ("&#x27;", "'"), ("&amp;", "&")):
        value = value.replace(entity, char)
    return re.sub(r"<(<[^<>\s]+>)>", r"\1", value)


def _escaped_forms(message_id: str) -> List[str]:
    return [html.escape(message_id, quote=False), html.escape(message_id)]


def plain_thread_id(value: Optional[str]) -> Optional[str]:
    """`<ID>` for the exact escaped form of that same id, any other value unchanged."""
    if not isinstance(value, str):
        return value
    plain = unescape_ids(value)
    return plain if _MSGID.match(plain) and value in _escaped_forms(plain) else value


def thread_id_forms(value: Optional[str]) -> List[Optional[str]]:
    """Every form under which the rows of one conversation can be stored."""
    plain = plain_thread_id(value)
    if not isinstance(plain, str) or not _MSGID.match(plain):
        return [value]
    return list(dict.fromkeys([plain, *_escaped_forms(plain)]))


def imap_thread_terms(value: str) -> list[str]:
    """Search candidates for plain and historically escaped ancestry."""
    terms = []
    for form in thread_id_forms(value):
        quoted = form.replace("\\", "\\\\").replace('"', '\\"')
        ancestry = f'OR HEADER References "{quoted}" HEADER In-Reply-To "{quoted}"'
        terms.append(f'(OR HEADER Message-ID "{quoted}" {ancestry})' if form == value else f'({ancestry})')
    return terms


def imap_or(terms: list[str]) -> str:
    return terms[0] if len(terms) == 1 else "(" + " ".join(
        ["OR " + term for term in terms[:-1]] + terms[-1:]) + ")"


def clean_message_id(value: Optional[str]) -> Optional[str]:
    """One `msg-id`, normalised, or None when it cannot be made valid.

    Unescapes HTML entities, folds the line breaks a folded header leaves
    behind, and adds the angle brackets when a bare `local@domain` arrives.
    """
    if not value or not isinstance(value, str):
        return None
    candidate = html.unescape(read_threading(value)).strip()
    candidate = " ".join(candidate.split())
    if not candidate:
        return None
    if _BARE.match(candidate):
        candidate = f"<{candidate}>"
    if not _MSGID.match(candidate):
        logger.warning(
            "[msgid] dropping unusable threading id %r (from %r)", candidate, value
        )
        return None
    return candidate


def clean_references(
    value: Union[str, List[str], None],
) -> Union[str, List[str], None]:
    """A `References` chain, normalised, keeping the caller's shape.

    A string in gives a space-joined string back (what the header wants); a
    list in gives a list back (what the drafts table stores). Entries that
    cannot be repaired are dropped individually — one bad id in a long chain
    must not cost the whole chain.
    """
    if value is None:
        return None
    was_list = isinstance(value, (list, tuple))
    if was_list:
        raw: List[Any] = list(value)
    elif isinstance(value, str):
        raw = html.unescape(read_threading(value)).split()
    else:
        return None
    cleaned = [c for c in (clean_message_id(str(item)) for item in raw) if c]
    if not cleaned:
        return [] if was_list else None
    return cleaned if was_list else " ".join(cleaned)
