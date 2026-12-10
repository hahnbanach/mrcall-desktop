"""Bound the evidence sent for synthesis without changing the original read receipts."""

import hashlib

from zylch.services.source_ranking import passage, ranked_positions, terms


def excerpt(text, question, limit):
    if len(text) <= limit:
        return text
    windows = [text[i : i + 768] for i in range(0, len(text), 768)]
    order = ranked_positions(question, windows)
    selected = sorted(order[: max(1, (limit - 16) // 774)])
    return "\n[…]\n".join(windows[i] for i in selected)


def packet(reads, question):
    originals, cards, statuses = [], [], []
    seen = set()
    for handle, row in reads.items():
        key = (row["tool"], row["sha256"], row.get("blob_id"))
        if row.get("blob_id") and row.get("complete"):
            links = (row.get("linked_originals") or {}).get("messages") or []
            key = (
                row["tool"],
                row["blob_id"],
                hashlib.sha256(row["text"].encode()).digest(),
                tuple(link.get("email_id") for link in links),
            )
        if key in seen:
            continue
        seen.add(key)
        info = {
            k: row[k][:512] if isinstance(row[k], str) else row[k]
            for k in (
                "tool",
                "outcome",
                "complete",
                "date",
                "project",
                "path",
                "offset",
                "revision",
                "requested_revision",
                "revision_created_at",
                "email_id",
                "blob_id",
                "source_kind",
                "source_linked",
            )
            if k in row
        }
        links = (row.get("linked_originals") or {}).get("messages") or []
        if links:
            info["linked_email_ids"] = [
                r["email_id"][:256] for r in links[:4] if isinstance(r.get("email_id"), str)
            ]
        headers = row.get("headers") or {}
        if headers:
            info["headers"] = {
                k: headers[k][:240]
                for k in ("from", "from_name", "subject", "date", "to")
                if isinstance(headers.get(k), str)
            }
        if row.get("complete") and row.get("text"):
            group = cards if row.get("source_kind") == "company memory card" else originals
            group.append((handle, info, row["text"]))
        else:
            statuses.append((handle, info))
    output = {}
    counts = {}
    for name, group, maximum, budget in (
        ("originals", originals, 12, 18000),
        ("cards", cards, 5, 2400),
    ):
        order = ranked_positions(question, [text for _, _, text in group])
        chosen = [group[i] for i in order[:maximum]]
        counts[name] = {"available": len(group), "shown": len(chosen)}
        for index, (handle, info, text) in enumerate(chosen):
            limit = min(4096, budget // (len(chosen) - index))
            segment = (
                excerpt(text, question, limit)
                if limit >= 800
                else passage(text, terms(question), limit)
            )
            budget -= len(segment)
            output[handle] = {
                **info,
                "text": segment,
                "source_chars": len(text),
                "excerpted": text != segment,
            }
    for handle, info in statuses[-16:]:
        output[handle] = info
    counts["other_reads"] = {"available": len(statuses), "shown": min(16, len(statuses))}
    return output, counts
