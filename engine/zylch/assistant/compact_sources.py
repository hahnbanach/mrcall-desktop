"""Numbered, complete originals and locally reproducible citation groups."""

import hashlib
import re
from pathlib import PurePosixPath

from markdown_it import MarkdownIt

from .localized_answer import pinned_pages


SOURCE_BYTES = 110000
SOURCE_DOCUMENTS = 16


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def names_person(text, name):
    text,name=text.casefold(),name.casefold()
    start=text.find(name)
    while start>=0:
        end=start+len(name)
        if (start==0 or not text[start-1].isalnum()) and (end==len(text) or not text[end].isalnum()):
            return True
        start=text.find(name,start+1)
    return False


def displays_person(statement, name):
    """Whether the displayed statement names this person.

    The whole name counts wherever it stands. A single word of the name counts only where the
    statement writes it as a name: a whole word of at least three letters with a leading capital.
    A lower-case prose word and a two-letter particle (di, de, la) therefore name nobody, while a
    first name or a family name standing alone still does. A capitalised word that opens a
    sentence stays a name, so the doubt resolves towards requiring the witness.
    """
    if names_person(statement, name):
        return True
    shown = {w.casefold() for w in re.findall(r"\w+", statement) if len(w) > 2 and w[0].isupper()}
    return any(w.casefold() in shown for w in re.findall(r"\w+", name))


def witness_span(rows,locations,bodies,cited,statement,proof):
    anchor,pid,quote=proof["anchor"],proof["at"],proof["quote"]
    role,name=proof["role"],proof["name"]
    if (anchor not in cited or anchor not in locations or pid not in locations or not isinstance(quote,str)
            or not quote.strip() or len(quote)>1200 or locations[anchor][0]!=locations[pid][0]):
        return None
    if role=="fact":
        if name or (pid!=anchor and pid not in rows[anchor].get("headings",[])):
            return None
    elif (role not in ("speaker","recipient","reported_party") or not isinstance(name,str) or not name.strip()
            or not names_person(quote,name) or not names_person(statement,name)):
        return None
    owner,a,b=locations[pid]
    field=rows[pid]["field"]
    if role!="fact" and field!="body" and field not in {"speaker":{"from","from_name"},"recipient":{"to","cc"},"reported_party":set()}[role]:
        return None
    body=bodies[owner][0] if field=="body" else rows[pid]["text"]
    start=max(0,a-len(quote)+1)
    end=min(len(body),b+len(quote)-1)
    at=body.find(quote,start,end)
    if (at<0 or not body[max(at,a):min(at+len(quote),b)].strip() or body.find(quote,at+1,end)>=0
            or (at and body[at-1].isalnum() and quote[0].isalnum())
            or (at+len(quote)<len(body) and body[at+len(quote)].isalnum() and quote[-1].isalnum())):
        return None
    return owner,field,at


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


class PassageCatalog:
    def __init__(self, documents):
        self.aliases = {}
        for document in documents:
            for pid in document["passages"]:
                for key in (pid, f"{document['id']}.{pid}", f"{document['id']}:{pid}"):
                    self.aliases[key] = pid if key not in self.aliases else "ambiguous passage"

    def normalize(self, value):
        if isinstance(value, list):
            return [self.normalize(item) for item in value]
        if not isinstance(value, dict):
            return value
        result = {}
        for key, item in value.items():
            if key == "passages" and isinstance(item, list):
                result[key] = [self.aliases.get(ref, ref) if isinstance(ref,str) else ref for ref in item]
            elif key in ("passage", "anchor", "at") and isinstance(item, str):
                result[key] = self.aliases.get(item, item)
            else:
                result[key] = self.normalize(item)
        return result


class Originals:
    def __init__(self, review):
        self.documents = []
        self.rows = {}
        self.refs = {}
        self.context = {}
        self.locations = {}
        self.bodies = {}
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
                if not pages or pages[0] in handled:
                    continue
            else:
                pages = {0: handle}
            handle = pages[0]
            read = review.reads[handle]
            handled.update(pages.values())
            body = "".join(review.reads[h]["text"] for _, h in sorted(pages.items()))
            total += len(body.encode())
            if total > SOURCE_BYTES or len(self.documents) >= SOURCE_DOCUMENTS:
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
            self.bodies[handle] = (body,pages)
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
                    self.locations[ids[-1]] = (handle,start,stop)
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
        self.locations[p] = (document["id"],0,len(text))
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

    def witnesses(self, review, row, evidence, losses=None):
        def reject(reason):
            if losses is not None:
                losses.append(reason)
            return []

        if not evidence or len(evidence)>24:
            return reject("witness_count")
        bound = set()
        voices = set()
        receipts = []
        for proof in evidence:
            span=witness_span(self.rows,self.locations,self.bodies,row["passages"],row["text"],proof)
            if span is None:
                return reject("invalid_fact_span" if proof["role"]=="fact" else "invalid_voice_span")
            owner,field,at=span
            quote=proof["quote"]
            body,pages=self.bodies[owner] if field=="body" else (self.rows[proof["at"]]["text"],{0:owner})
            if proof["role"] != "fact":
                voice = proof["role"], proof["name"].casefold()
                if voice in voices:
                    return reject("duplicate_voice_witness")
                voices.add(voice)
            elif field == "body" and proof["at"] == proof["anchor"]:
                _, start, end = self.locations[proof["at"]]
                local = body[start:end].strip()
                if local != quote and quote in local:
                    expanded = {**proof, "quote": local}
                    context = witness_span(self.rows, self.locations, self.bodies, row["passages"], row["text"], expanded)
                    if context is not None:
                        owner, field, at = context
                        proof["quote"] = quote = local
            for offset,h in pages.items():
                source=review.reads[h]["text"] if field=="body" else body
                left=max(0,at-offset)
                right=min(len(source),at+len(quote)-offset)
                if left>=right:
                    continue
                ref={"id":h,"field":field,"start":left,"end":right,"quote":source[left:right],
                     "source_sha256":digest(source),"byte_start":len(source[:left].encode()),
                     "byte_end":len(source[:right].encode())}
                if not review._citation(ref):
                    return reject("invalid_citation")
                if ref not in receipts:
                    receipts.append(ref)
            if proof["role"] == "fact" and proof["at"] == proof["anchor"]:
                bound.add(proof["anchor"])
        if bound!=set(row["passages"]):
            return reject("missing_fact_witness")
        return receipts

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
