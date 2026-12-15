"""Byte-preserving, revisioned documents in the currently bound company store."""

import base64
import binascii
import hashlib
import re
import uuid
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
from datetime import UTC, datetime
from typing import Any, NoReturn

from sqlalchemy import Connection, Engine, and_, func, insert, select, true, update

from zylch.storage.models import ProjectDocument, ProjectRevision, ProjectSpace

D = ProjectDocument.__table__
R = ProjectRevision.__table__
S = ProjectSpace.__table__
META_COLUMNS = tuple(c for c in R.c if c.name != "content")
DEFAULT_DOCUMENT = "status.md"
MAX_BYTES = 4 * 1024 * 1024


class ProjectError(Exception):
    """Public safe protocol error: messages never contain input or SQL values."""

    def __init__(self, code: int, message: str) -> None:
        self.code = code
        super().__init__(message)


def invalid(message: str = "Invalid project parameters") -> NoReturn:
    raise ProjectError(-32602, message)


def validate_project(project: Any) -> str:
    if not isinstance(project, str) or not re.fullmatch(
        r"[a-z0-9](?:[a-z0-9-]{0,98}[a-z0-9])?", project
    ):
        invalid("Project must be a lowercase ASCII slug of at most 100 characters")
    return project


def validate_path(path: Any) -> str:
    if not isinstance(path, str):
        invalid("Invalid relative document path")
    try:
        size = len(path.encode("utf-8"))
    except UnicodeError:
        invalid("Invalid relative document path")
    if (
        not path
        or size > 512
        or "\\" in path
        or ":" in path
        or any(ord(c) < 32 for c in path)
        or any(p in ("", ".", "..") for p in path.split("/"))
    ):
        invalid("Invalid relative document path")
    return path


def decode(content: Any) -> bytes:
    if not isinstance(content, str) or len(content) > 4 * ((MAX_BYTES + 2) // 3):
        invalid("Document exceeds 4 MiB or has invalid base64")
    try:
        raw = base64.b64decode(content, validate=True)
    except (ValueError, binascii.Error):
        invalid("Invalid base64 document")
    if len(raw) > MAX_BYTES:
        invalid("Document exceeds 4 MiB")
    return raw


def integer(value: Any, minimum: int = 0) -> int:
    if type(value) is not int or value < minimum:
        invalid("Invalid integer parameter")
    return value


def page(limit: int = 50, offset: int = 0) -> tuple[int, int]:
    integer(limit, 1)
    integer(offset)
    if limit > 100:
        invalid("Page limit exceeds 100")
    return limit, offset


def ensure_space(engine: Engine) -> None:
    with engine.begin() as conn:
        conn.execute(insert(S).prefix_with("OR IGNORE").values(id=1, space_id=str(uuid.uuid4())))


@contextmanager
def connection(
    expected_space: str | None = None, write: bool = False
) -> Iterator[tuple[Connection, str]]:
    from zylch.storage.database import current_memory_engine

    engine = current_memory_engine()
    if engine is None:
        raise ProjectError(-32043, "Company memory is unavailable")
    with engine.begin() as conn:
        if write:
            # First statement takes SQLite's writer lock, before any CAS read.
            conn.execute(update(S).where(S.c.id == 1).values(space_id=S.c.space_id))
        space = conn.execute(select(S.c.space_id).where(S.c.id == 1)).scalar_one()
        if expected_space is not None and expected_space != space:
            raise ProjectError(-32041, "Working copy belongs to a different company space")
        yield conn, space


def key(project: str, path: str, table: Any = D) -> Any:
    return and_(table.c.project == project, table.c.path == path)


def metadata(row: Mapping[str, Any]) -> dict[str, Any]:
    return {
        name: row[name]
        for name in ("project", "path", "revision", "sha256", "size", "author_uid", "created_at")
    }


def current(conn: Connection, project: str, path: str) -> Mapping[str, Any] | None:
    rev = conn.execute(select(D.c.revision).where(key(project, path))).scalar_one_or_none()
    if rev is None:
        return None
    return (
        conn.execute(select(R).where(key(project, path, R), R.c.revision == rev)).mappings().one()
    )


def append(
    conn: Connection, project: str, path: str, raw: bytes, revision: int, author: str
) -> dict[str, Any]:
    values = {
        "project": project,
        "path": path,
        "revision": revision,
        "content": raw,
        "sha256": hashlib.sha256(raw).hexdigest(),
        "size": len(raw),
        "author_uid": author,
        "created_at": datetime.now(UTC).isoformat(),
    }
    conn.execute(insert(R).values(**values))
    if revision == 1:
        conn.execute(insert(D).values(project=project, path=path, revision=1))
    else:
        conn.execute(update(D).where(key(project, path)).values(revision=revision))
    return metadata(values)


def write(
    space_id: str, project: str, path: str, content_base64: str, expected_revision: int, author: str
) -> dict[str, Any]:
    validate_project(project)
    validate_path(path)
    integer(expected_revision)
    if not isinstance(space_id, str) or not space_id:
        invalid("Missing company space identity")
    raw = decode(content_base64)
    with connection(space_id, write=True) as (conn, space):
        old = current(conn, project, path)
        if old is not None and bytes(old["content"]) == raw:
            return {"space_id": space, **metadata(old)}
        if (old["revision"] if old else 0) != expected_revision:
            raise ProjectError(
                -32040, "Document revision conflict; read current revision before retrying"
            )
        return {
            "space_id": space,
            **append(conn, project, path, raw, expected_revision + 1, author),
        }



def write_in_transaction(
    conn: Connection, space_id: str, project: str, path: str, raw: bytes,
    expected_revision: int, author: str,
) -> dict[str, Any]:
    validate_project(project)
    validate_path(path)
    integer(expected_revision)
    bound_space = conn.execute(select(S.c.space_id).where(S.c.id == 1)).scalar_one()
    if bound_space != space_id:
        raise ProjectError(-32041, "Working copy belongs to a different company space")
    if not isinstance(raw, bytes) or len(raw) > MAX_BYTES:
        invalid("Invalid document bytes")
    old = current(conn, project, path)
    if (old["revision"] if old else 0) != expected_revision:
        raise ProjectError(-32040, "Document revision conflict; read current revision before retrying")
    if old is not None and bytes(old["content"]) == raw:
        return {"space_id": space_id, **metadata(old)}
    return {"space_id": space_id, **append(conn, project, path, raw, expected_revision + 1, author)}


def create(space_id: str, project: str, files: dict[str, str], author: str) -> dict[str, Any]:
    validate_project(project)
    if not isinstance(space_id, str) or not space_id:
        invalid("Missing company space identity")
    if not isinstance(files, dict) or not 1 <= len(files) <= 16:
        invalid("Scaffold must contain 1 to 16 files")
    decoded = {validate_path(path): decode(content) for path, content in files.items()}
    if sum(map(len, decoded.values())) > 1024 * 1024:
        invalid("Scaffold exceeds 1 MiB")
    with connection(space_id, write=True) as (conn, space):
        if conn.execute(select(D.c.path).where(D.c.project == project).limit(1)).first():
            raise ProjectError(-32040, "Project already exists")
        out = [append(conn, project, path, raw, 1, author) for path, raw in sorted(decoded.items())]
        return {"space_id": space, "project": project, "files": out}


def read(project: str, path: str, revision: int | None = None) -> dict[str, Any]:
    validate_project(project)
    validate_path(path)
    if revision is not None:
        integer(revision, 1)
    with connection() as (conn, space):
        row = (
            current(conn, project, path)
            if revision is None
            else conn.execute(select(R).where(key(project, path, R), R.c.revision == revision))
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise ProjectError(-32044, "Project document or revision does not exist")
        return {
            "space_id": space,
            **metadata(row),
            "content_base64": base64.b64encode(row["content"]).decode("ascii"),
        }


def listing(
    project: str | None = None, path: str | None = None, limit: int = 50, offset: int = 0
) -> dict[str, Any]:
    limit, offset = page(limit, offset)
    if project is not None:
        validate_project(project)
    if path is not None:
        validate_path(path)
    with connection() as (conn, space):
        if project is None:
            query = select(D.c.project, func.count().label("file_count")).group_by(D.c.project)
            total = conn.execute(select(func.count()).select_from(query.subquery())).scalar_one()
            rows = conn.execute(query.order_by(D.c.project).limit(limit).offset(offset)).mappings()
            items = [dict(row) for row in rows]
        else:
            if not conn.execute(select(D.c.path).where(D.c.project == project).limit(1)).first():
                raise ProjectError(-32044, "Project does not exist")
            if path is not None:
                if (
                    conn.execute(
                        select(D.c.revision).where(key(project, path))
                    ).scalar_one_or_none()
                    is None
                ):
                    raise ProjectError(-32044, "Project document does not exist")
                query = select(*META_COLUMNS).where(key(project, path, R))
                ordering = (R.c.revision.desc(),)
            else:
                query = (
                    select(*META_COLUMNS)
                    .join(
                        D,
                        and_(
                            D.c.project == R.c.project,
                            D.c.path == R.c.path,
                            D.c.revision == R.c.revision,
                        ),
                    )
                    .where(R.c.project == project)
                )
                ordering = (R.c.path,)
            total = conn.execute(select(func.count()).select_from(query.subquery())).scalar_one()
            items = [
                metadata(row)
                for row in conn.execute(
                    query.order_by(*ordering).limit(limit).offset(offset)
                ).mappings()
            ]
        return {"space_id": space, "items": items, "total": total, "limit": limit, "offset": offset}


_search_question = ContextVar("project_search_question", default="")


@contextmanager
def search_question(question: str):
    token = _search_question.set(question[:512])
    try:
        yield
    finally:
        _search_question.reset(token)


@lru_cache(maxsize=256)
def _literal_term(word):
    return re.compile(r"(?<![^\W_])"+re.escape(word)+r"(?![^\W_])")


def _project_signals(content, project, path, phrase, recover, *words):
    body = content.lower()
    project = project.encode().lower()
    path = path.encode().lower()
    frequency = 0
    if phrase:
        start = 0
        while frequency < 3:
            at = body.find(phrase, start)
            if at < 0:
                break
            frequency += 1
            start = at + len(phrase)
        if not recover and not frequency and phrase not in project and phrase not in path:
            return -1
    packed = frequency | (4 if phrase and phrase in path else 0)
    exact = bool(phrase and (frequency or phrase in project or phrase in path))
    if exact:
        packed |= 1 << 24
    searchable = ()
    if recover and not exact:
        labels=(project.decode("utf-8").casefold(),path.decode("utf-8").casefold())
        try:
            searchable=(*labels,content.decode("utf-8").casefold()) if b"\0" not in content else labels
        except UnicodeDecodeError:
            searchable=labels
    for position, word in enumerate(words):
        value = 2 if word in path else int(word in project or word in body)
        packed |= value << (3 + 2 * position)
        if searchable:
            term=word.decode("utf-8")
            if any(term in text and _literal_term(term).search(text) for text in searchable):
                packed |= 1 << (25+position)
    return packed


def _project_matches(conn, query, words, reserved_project, recovery_terms=()):
    keys = (R.c.project, R.c.path, R.c.revision)
    current_rows = R.join(D, and_(*(D.c[k.name] == k for k in keys)))
    matches = select(*META_COLUMNS).select_from(current_rows).where(D.c.project != reserved_project)
    if not (query or words):
        return matches.order_by(R.c.project, R.c.path)
    if not conn.info.get("mrcall_project_signals"):
        conn.connection.driver_connection.create_function(
            "mrcall_project_signals", -1, _project_signals, deterministic=True
        )
        conn.info["mrcall_project_signals"] = True
    signals = func.mrcall_project_signals(
        R.c.content, R.c.project, R.c.path, query.encode().lower(), bool(recovery_terms),
        *(word.encode() for word in words),
    ).label("signals")
    scored = matches.add_columns(signals).cte("scored").prefix_with("MATERIALIZED")
    candidates = select(scored).where(scored.c.signals >= 0)
    if recovery_terms:
        exact = scored.c.signals.op("&")(1 << 24)
        any_exact = select(func.max(exact)).scalar_subquery().correlate(None)
        matches_terms = [scored.c.signals.op("&")(1 << (25+words.index(word)))>0 for word in recovery_terms]
        candidates = candidates.where((exact>0) | and_(any_exact==0,*matches_terms))
    eligible = candidates.cte("eligible")
    ranked = select(*(eligible.c[c.name] for c in META_COLUMNS))
    order = [
        and_(eligible.c.project == query.lower(), eligible.c.path == DEFAULT_DOCUMENT).desc()
    ]
    packed = eligible.c.signals
    if words:
        values = [packed.op(">>")(3 + 2 * i).op("&")(3) for i in range(len(words))]
        frequencies = select(*(
            func.count(func.nullif(value, 0)).label(f"term_{i}") for i, value in enumerate(values)
        )).cte("frequencies")
        ranked = ranked.select_from(eligible.join(frequencies, true()))
        order.append(sum(v / (f + 1.0) for v, f in zip(values, frequencies.c)).desc())
    if query:
        order.extend([packed.op("&")(4).desc(), packed.op("&")(3).desc()])
    return ranked.order_by(*order, eligible.c.project, eligible.c.path)


def search_documents(query: str, limit: int, offset: int, *, exact_phrase=False) -> dict[str, Any]:
    from zylch.services.operator_instructions import PROJECT as reserved_project
    from zylch.services.source_ranking import passage, terms

    page(limit, offset)
    if not isinstance(query, str) or len(query) > 256 or limit > 20:
        invalid("Use a search phrase up to 256 characters and a page size up to 20")
    if type(exact_phrase) is not bool:
        invalid("Exact phrase must be boolean")
    query_terms = sorted(terms(query),key=lambda word:(-len(word),word))
    recovery = query_terms if not exact_phrase and 2<=len(query_terms)<=10 else []
    words = (query_terms+sorted(terms(_search_question.get())-set(query_terms),key=lambda word:(-len(word),word)))[:10]
    excerpt_terms = set(words)
    if query:
        excerpt_terms.add(query.lower())
    items = []
    next_offset = None
    with connection() as (conn, space):
        ranked = _project_matches(conn, query, words, reserved_project, recovery).limit(limit + 1).offset(offset)
        with conn.execute(ranked) as rows:
            for row in rows.mappings():
                if len(items) == limit:
                    next_offset = offset + limit
                    break
                item = metadata(row)
                if item["project"] == query.lower() and item["path"] == DEFAULT_DOCUMENT:
                    item["project_role"] = "entry_point"
                if excerpt_terms:
                    content = conn.execute(
                        select(R.c.content).where(
                            key(row["project"], row["path"], R), R.c.revision == row["revision"]
                        )
                    ).scalar_one()
                    try:
                        text = content.decode("utf-8")
                    except UnicodeDecodeError:
                        text = ""
                    if text and "\x00" not in text:
                        item["excerpt"] = passage(text, excerpt_terms)
                items.append(item)
        if items and _search_question.get() and query.strip() and not exact_phrase:
            projects = {row["project"]: row for row in reversed(items)}
            entries = (
                select(R.c.project, R.c.path, R.c.revision, R.c.sha256, R.c.size)
                .join(D, and_(D.c.project == R.c.project, D.c.path == R.c.path,
                              D.c.revision == R.c.revision))
                .where(D.c.project.in_(projects), D.c.project != reserved_project,
                       D.c.path == DEFAULT_DOCUMENT)
            )
            for entry in conn.execute(entries).mappings():
                hit = projects[entry["project"]]
                if hit.get("project_role") != "entry_point":
                    hit["project_entry"] = dict(entry)
    return {"space_id": space, "items": items, "next_offset": next_offset}
