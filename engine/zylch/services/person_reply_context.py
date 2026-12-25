"""What the model reads to answer one mail for a person, within a bound that never refuses.

The mail being answered comes whole, quotes included: a bare forward is
nothing but its quote. The other mail of the thread comes without quotes, the
newest first, until the bound. What is left out is counted and reported.
``operator_reply_context.snapshot`` keeps the refusing limits of the scheduled
and MCP routes.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from html.parser import HTMLParser

from zylch.utils.msgid import plain_thread_id

from . import person_request

MAX_MESSAGES = 100
MAX_BYTES = 196608
MAX_SOURCE_TEXT = 65536

# The fields that make a stored mail the same mail (``check_mailbox_write`` compares them too).
IDENTITY = ("id", "mailbox_id", "thread_id", "message_id_header", "from_email", "subject", "body_plain", "body_html")
_KEPT = ("id", "mailbox_id", "thread_id", "message_id_header", "references", "from_email", "to_email", "cc_email",
         "subject", "date", "has_attachments", "attachment_filenames", "original_message_id", "pec_markers", "reply_to")
_SHOWN = ("id", "from_email", "to_email", "cc_email", "subject", "date", "has_attachments", "attachment_filenames")


class _Text(HTMLParser):
    """The words of an HTML mail, one line per block."""

    SILENT = {"script", "style", "head", "title"}
    BLOCKS = {"address", "article", "blockquote", "br", "dd", "div", "dt", "h1", "h2", "h3", "h4", "h5", "h6",
              "hr", "li", "p", "pre", "section", "table", "tr", "ul", "ol"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self.silent = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SILENT:
            self.silent += 1
        elif tag in self.BLOCKS or tag == "body":
            self.silent = 0  # A head that is never closed must not swallow the mail.
            self.parts.append("\n")
        elif tag in {"td", "th"}:
            self.parts.append(" ")

    def handle_startendtag(self, tag, attrs):
        if tag in self.BLOCKS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SILENT:
            self.silent = max(0, self.silent - 1)
        elif tag in self.BLOCKS:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.silent:
            self.parts.append(re.sub(r"\s+", " ", data))


def html_text(value) -> str:
    parser = _Text()
    parser.feed(value)
    parser.close()
    lines = [" ".join(line.split()) for line in "".join(parser.parts).split("\n")]
    return "\n".join(line for line, before in zip(lines, ["", *lines]) if line or before).strip()


def text(row) -> str:
    """A mail's text, from its HTML when it has nothing else."""
    plain = row.get("body_plain") or ""
    return plain if plain.strip() else html_text(row.get("body_html") or "")


def cut(value, limit) -> tuple:
    raw = value.encode("utf-8", "replace")
    if len(raw) <= limit:
        return raw.decode("utf-8"), False
    return raw[:limit].decode("utf-8", "ignore"), True


def moment(row) -> float:
    """When a stored mail was written. A mail without a readable date is the oldest."""
    value = row.get("date")
    try:
        parsed = value if isinstance(value, datetime) else datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return float("-inf")
    return (parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)).timestamp()


def order(row) -> tuple:
    return moment(row), row["id"]


def _date(row):
    value = row.get("date")
    return value.isoformat() if isinstance(value, datetime) else value


def _size(value) -> int:
    return len(json.dumps(value, ensure_ascii=False).encode("utf-8", "replace"))


def describe(row) -> dict:
    """One mail as the result names it."""
    found = person_request.addresses(row)
    return {"id": row.get("id"), "from_email": found[0] if len(found) == 1 else row.get("from_email"),
            "date": _date(row), "subject": row.get("subject")}


def named(row) -> dict:
    """A mail together with its conversation."""
    return {**describe(row), "thread_id": plain_thread_id(row["thread_id"]) or person_request.source_root(row)}


def newer(rows, source, ours) -> list:
    """The mails written after the one being answered, oldest first. Certified receipts are not mail
    somebody wrote, and another copy of the answered mail is not a later one. ``ours`` tells which
    mails are the company's."""
    answered = person_request.mail_identity(source)
    return [{"id": row["id"], "from_email": describe(row)["from_email"], "date": _date(row),
             "own": ours(row)}
            for row in sorted(rows, key=order)
            if order(row) > order(source) and person_request.mail_identity(row) != answered
            and person_request.certified_refusal(row) != "certified_receipt"]


def frozen(source) -> dict:
    """The source as the operation keeps it: no HTML, its text within the bound, a digest of both."""
    content = json.dumps([source.get("body_plain"), source.get("body_html")], ensure_ascii=False)
    return {**{key: source.get(key) for key in _KEPT}, "date": _date(source),
            "body_plain": cut(text(source), MAX_SOURCE_TEXT)[0],
            "content_sha256": hashlib.sha256(content.encode("utf-8", "replace")).hexdigest()}


def build(rows, source, instructions, ours) -> tuple:
    """The model's context and what was left out of it."""
    from zylch.workers.thread_presenter import strip_quoted

    def shown(row, body):
        return {**{key: row.get(key) for key in _SHOWN}, "date": _date(row),
                "written_by_us": ours(row), "body": body}

    body, was_cut = cut(text(source), MAX_SOURCE_TEXT)
    context = {"source": shown(source, body), "instructions": instructions,
               "correspondence": {"coverage": "partial_synced_history", "emails": []}}
    identity = person_request.mail_identity(source)
    others = [row for row in rows if row["id"] != source["id"]
              and (identity is None or person_request.mail_identity(row) != identity)]
    ordinary = [row for row in others if not (row.get("original_message_id") or row.get("pec_markers"))]
    used, kept = _size(context), []
    for row in sorted(ordinary, key=order, reverse=True):
        message = shown(row, strip_quoted(text(row), cap=None))
        used += _size(message) + 2
        if len(kept) + 2 > MAX_MESSAGES or used > MAX_BYTES:
            break
        kept.append(message)
    context["correspondence"]["emails"] = kept[::-1]
    return context, {"older": len(ordinary) - len(kept), "certified": len(others) - len(ordinary),
                     "source_text_cut": was_cut}
