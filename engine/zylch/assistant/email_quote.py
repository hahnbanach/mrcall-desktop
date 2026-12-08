"""Resolve a displayed line-wrapped quote back into a unique plain-email body span."""

from bisect import bisect_left
import re


def _prose(line):
    stripped = line.strip()
    return bool(stripped) and not (
        stripped.startswith((">", "|", "--", "__", "====", "<", "#", "- ", "+ ", "* ", "• "))
        or stripped.endswith(":")
        or re.match(r"^\d+[.)]\s", stripped)
        or re.match(r"^[^\W\d_][\w-]*(?:[ \t]+[^\W\d_][\w-]*){0,3}[ \t]*:", stripped)
    )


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
                _prose(content)
                and _prose(following)
                and not content[-1].isspace()
                and not following[0].isspace()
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
