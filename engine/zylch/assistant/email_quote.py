"""Resolve a displayed line-wrapped quote back into a unique plain-email body span."""

from bisect import bisect_left
import re


def _body_line(line):
    if not line or not line[0].isalnum() or not any(c.isalpha() for c in line):
        return False
    if line.endswith(":") or re.match(r"^\d+[.)]\s", line):
        return False
    field, colon, _ = line.partition(":")
    if colon:
        if not any(c.isspace() for c in field):
            return False
        if re.fullmatch(r"[^\W\d_][\w-]*(?:[ \t]+[^\W\d_][\w-]*){0,3}[ \t]*", field):
            return False
    return True


def wrapped_span(body, quote):
    if quote != quote.strip() or " " not in quote or len(quote.splitlines()) != 1:
        return None
    parts = []
    removed = []
    position = 0
    lines = body.splitlines(keepends=True)
    for index, line in enumerate(lines):
        if line.endswith("\n") and index + 1 < len(lines):
            content = line.removesuffix("\n").removesuffix("\r")
            following = lines[index + 1]
            if (
                _body_line(content)
                and _body_line(following.rstrip("\r\n"))
                and content[-1].isalnum()
            ):
                if line.endswith("\r\n"):
                    removed.append(position + len(content))
                line = content + " "
        parts.append(line)
        position += len(line)
    view = "".join(parts)
    start = view.find(quote)
    if start < 0 or view.find(quote, start + 1) >= 0:
        return None
    end = start + len(quote)
    return start + bisect_left(removed, start), end + bisect_left(removed, end)
