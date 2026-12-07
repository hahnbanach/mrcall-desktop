import base64
import hashlib

from zylch.services import project_store as store


def validate_continuation(revision, offset, sha256, encoding):
    if (
        type(offset) is not int
        or offset < 0
        or encoding not in ("utf8", "base64")
        or offset
        and (revision is None or sha256 is None)
    ):
        store.invalid("Invalid project continuation; supply exact revision and sha256")


def document_page(result, project, path, revision, offset, sha256, encoding):
    try:
        raw = store.decode(result["content_base64"])
        if (
            type(result["size"]) is not int
            or len(raw) != result["size"]
            or hashlib.sha256(raw).hexdigest() != result["sha256"]
            or type(result["revision"]) is not int
            or result["revision"] < 1
            or result["project"] != project
            or result["path"] != path
            or revision is not None
            and result["revision"] != revision
            or sha256 is not None
            and sha256 != result["sha256"]
        ):
            raise ValueError()
    except (KeyError, ValueError, store.ProjectError):
        raise store.ProjectError(
            -32044, "Project document integrity or continuation mismatch"
        ) from None
    out = {k: v for k, v in result.items() if k != "content_base64"}
    continuation = {
        "project": project,
        "path": path,
        "revision": result["revision"],
        "sha256": result["sha256"],
        "encoding": encoding,
    }
    if encoding == "utf8":
        try:
            payload = raw.decode("utf-8")
        except UnicodeError:
            return {
                **out,
                "status": "binary",
                "complete": False,
                "next_read": {**continuation, "encoding": "base64", "offset": 0},
            }
    else:
        payload = raw
    if offset > len(payload):
        store.invalid("Invalid project offset")
    end = min(len(payload), offset + 8192)
    page = payload[offset:end]
    return {
        **out,
        "status": "available",
        "encoding": encoding,
        "offset": offset,
        "offset_unit": "characters" if encoding == "utf8" else "bytes",
        "text" if encoding == "utf8" else "content_base64": page
        if encoding == "utf8"
        else base64.b64encode(page).decode("ascii"),
        "returned_units": end - offset,
        "total_units": len(payload),
        "complete": end == len(payload),
        "next_read": None if end == len(payload) else {**continuation, "offset": end},
    }
