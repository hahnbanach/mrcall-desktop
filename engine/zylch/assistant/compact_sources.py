"""Numbered, complete originals and locally reproducible citation groups."""

import hashlib
from pathlib import PurePosixPath

from markdown_it import MarkdownIt

from .localized_answer import pinned_pages


SOURCE_BYTES = 110000


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def sections(body, path):
    lines = body.splitlines(keepends=True)
    offsets = [0]
    for line in lines:
        offsets.append(offsets[-1] + len(line))
    blocks = {}
    if PurePosixPath(path).suffix.lower() in {".md", ".markdown"}:
        front = 0
        if lines and lines[0].strip() == "---":
            front = next(
                (i + 1 for i, line in enumerate(lines[1:], 1) if line.strip() in {"---", "..."}),
                len(lines),
            )
            role = "front_matter" if front > 1 and lines[front-1].strip() in {"---", "..."} else "navigation"
            blocks[0] = (front, role, ())
        headings = []
        for token in MarkdownIt("commonmark").parse("".join(lines[front:])):
            if not token.map or token.level or token.type not in {"heading_open", "paragraph_open"}:
                continue
            start, end = [n + front for n in token.map]
            role = "paragraph"
            if token.type == "heading_open":
                level = int(token.tag[1:])
                headings = [(n, a) for n, a in headings if n < level]
                role = "heading"
            blocks[start] = (end, role, tuple(a for _, a in headings))
            if role == "heading":
                headings.append((level, start))
    i = 0
    while i < len(lines):
        end, role, headings = blocks.get(i, (i + 1, "line", ()))
        yield i, offsets[i], offsets[end], role, headings
        i = end


class Originals:
    def __init__(self, review):
        self.documents = []
        self.rows = {}
        self.refs = {}
        self.context = {}
        handled = set()
        total = 0
        for handle, read in review.reads.items():
            if handle in handled or not read.get("complete") or not read.get("text"):
                continue
            tool = read["tool"]
            if not review.permits_source(tool):
                continue
            if tool not in {"read_document", "read_company_project", "read_email"}:
                continue
            if tool == "read_company_project":
                key = tuple(read[k] for k in ("project", "path", "revision", "project_sha256"))
                pages = pinned_pages(review, key)
                if not pages:
                    continue
            else:
                pages = {0: handle}
            handle = pages[0]
            read = review.reads[handle]
            handled.update(pages.values())
            body = "".join(review.reads[h]["text"] for _, h in sorted(pages.items()))
            total += len(body.encode())
            if total > SOURCE_BYTES or len(self.documents) >= 16:
                self.documents.clear()
                return
            source = {
                k: read[k]
                for k in ("project", "path", "revision", "project_sha256", "revision_created_at", "date", "email_id")
                if k in read
            }
            if tool == "read_company_project":
                source.pop("date", None)
                if len({review.reads[h].get("revision_created_at") for h in pages.values()}) != 1:
                    source.pop("revision_created_at", None)
            fields = (read.get("headers") or {}) if tool == "read_email" else source
            meta = {
                k: v
                for k, v in fields.items()
                if isinstance(v, (str, int)) and v and len(str(v)) <= 512
            }
            document = {"id": handle, "tool": tool, "origin": source, "passages": {}}
            self.documents.append(document)
            for field, value in meta.items():
                if field == "revision_created_at" and tool != "read_company_project":
                    continue
                if field in {"email_id", "project_sha256"}:
                    continue
                text = str(value)
                self._add(
                    document,
                    field,
                    "metadata",
                    text,
                    [],
                    [
                        {
                            "id": handle,
                            "field": field,
                            "start": 0,
                            "end": len(text),
                            "source_sha256": digest(text),
                            "quote": text,
                        }
                    ],
                )
            line_ids = {}
            for line, a, end, role, headings in sections(body, read.get("path") or ""):
                governing = [p for h in headings for p in line_ids[h]]
                ids = []
                for start in range(a, end, 1000):
                    stop = min(start + 1000, end)
                    quote = body[start:stop]
                    refs = []
                    for offset, h in sorted(pages.items()):
                        raw = review.reads[h]["text"]
                        left, right = max(0, start - offset), min(len(raw), stop - offset)
                        if left < right:
                            refs.append(
                                {
                                    "id": h,
                                    "field": "body",
                                    "start": left,
                                    "end": right,
                                    "quote": raw[left:right],
                                    "source_sha256": digest(raw),
                                    "byte_start": len(raw[:left].encode()),
                                    "byte_end": len(raw[:right].encode()),
                                }
                            )
                    ids.append(self._add(document, "body", role, quote, governing, refs))
                line_ids[line] = ids
                for p in ids:
                    self.rows[p]["block"] = ids[0]
                    self.context[p] = (
                        governing + ids
                        if sum(len(self.rows[i]["text"]) for i in governing + ids) <= 4000
                        else []
                    )
            if len(self.rows) > 1600:
                self.documents.clear()
                return

    def _add(self, document, field, role, text, governing, refs):
        p = f"P{len(self.rows) + 1}"
        row = {"field": field, "role": role, "text": text}
        if governing:
            row["headings"] = governing
        document["passages"][p] = self.rows[p] = row
        self.refs[p] = refs
        self.context[p] = [p]
        return p

    def group(self, ids):
        return {p: {i: self.rows[i] for i in self.context[p]} for p in ids if p in self.rows}

    def operand_scope(self, pid):
        row = self.rows[pid]
        if row["field"] != "body" or row["role"] in {"navigation", "heading", "front_matter"}:
            return ""
        if row["role"] != "line":
            return "".join(
                self.rows[k]["text"]
                for k in self.context[pid]
                if self.rows[k].get("block") == row["block"]
            )
        for doc in self.documents:
            if pid not in doc["passages"]:
                continue
            sequence = list(doc["passages"])
            nonblank_lines = {
                part["block"]
                for part in doc["passages"].values()
                if part["role"] == "line" and part["text"].strip()
            }
            start = end = sequence.index(pid)
            while start and self.rows[sequence[start - 1]].get("block") in nonblank_lines:
                start -= 1
            while (
                end + 1 < len(sequence)
                and self.rows[sequence[end + 1]].get("block") in nonblank_lines
            ):
                end += 1
            return "".join(self.rows[k]["text"] for k in sequence[start : end + 1])
        return ""

    def resolve(self, review, ids):
        if not ids or any(p not in self.rows or not self.context[p] for p in ids):
            return []
        if not any(
            (self.rows[p]["role"] not in {"metadata", "navigation"} or self.rows[p]["field"] == "revision_created_at") and self.rows[p]["text"].strip()
            for p in ids
        ):
            return []
        refs = []
        for p in dict.fromkeys(i for p in ids for i in self.context[p]):
            for ref in self.refs[p]:
                if not ref["quote"].strip():
                    continue
                if not review._citation(ref):
                    return []
                if ref not in refs:
                    refs.append(ref)
        return refs
