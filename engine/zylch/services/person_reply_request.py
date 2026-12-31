"""The parameters of a person's reply request, read once.

A wrong type is an invalid-parameter error, for this route and for the
scheduled one. A value the person can correct (an empty text, an unusable
address, an instruction that is too long) is a refusal with its cause.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field, replace
from email.utils import getaddresses

from .operator_reply_generation import complete_address
from .person_reply_result import Refusal
from .task_assignment_types import AssignmentError

DEFAULT_REQUEST = "Answer the selected source message."
MAX_REQUEST = 16384
MAX_TEXT = 65536
MAX_OWN = 100

# Parameters only a person may use.
PERSON_ONLY = ("body", "cc", "replace_draft_id", "check", "own_addresses")
_TEXT = ("source_email_id", "request_text", "body", "replace_draft_id")
_LISTS = ("cc", "own_addresses")
_FLAGS = ("recover_only", "check")


def invalid(message) -> AssignmentError:
    return AssignmentError(message, -32602)


def validate_types(params) -> None:
    """The invalid-parameter errors every caller of ``drafts.compose_reply`` gets."""
    for name in ("thread_key", "request_key"):
        if not isinstance(params.get(name), str) or not params[name].strip():
            raise invalid(f"{name} is required")
    if params.get("mode", "draft") not in ("draft", "send"):
        raise invalid("mode must be draft or send")
    if "missing_source_hold_version" in params:
        version = params["missing_source_hold_version"]
        if (type(version) is not int or version != 1
                or params.get("mode", "draft") != "draft"
                or params.get("operator_origin") != "scheduled_operator"
                or type(params.get("operator_origin_version")) is not int or params["operator_origin_version"] != 1):
            raise invalid("missing_source_hold_version requires scheduled draft version 1")
    if "colleague_roster_sha256" in params:
        value = params["colleague_roster_sha256"]
        if params.get("operator_origin") != "scheduled_operator":
            raise invalid("colleague_roster_sha256 requires a scheduled request")
        if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
            raise invalid("colleague_roster_sha256 must be a lowercase SHA-256 digest")
    for names, check, kind in (
        (_TEXT, lambda value: isinstance(value, str), "a string"),
        (_FLAGS, lambda value: isinstance(value, bool), "boolean"),
        (_LISTS, lambda value: isinstance(value, list) and all(isinstance(v, str) for v in value),
         "an array of strings"),
    ):
        for name in names:
            if params.get(name) is not None and not check(params[name]):
                raise invalid(f"{name} must be {kind}")
    versions = params.get("instruction_versions")
    if versions is not None and not isinstance(versions, list):
        raise invalid("instruction_versions must be an array")
    if len(params.get("own_addresses") or []) > MAX_OWN:
        raise invalid(f"own_addresses must hold at most {MAX_OWN} addresses")


def fingerprint(body=None, cc=None, replace=None) -> str:
    """The person's own arguments as the operation keeps them: a hash, never the text."""
    return hashlib.sha256(json.dumps([body, cc, replace], ensure_ascii=True).encode()).hexdigest()


@dataclass(frozen=True)
class Ask:
    key: str
    thread: str
    source_id: str | None
    request: str
    body: str | None = field(repr=False)
    cc: list | None
    replace: str | None
    check: bool
    recover_only: bool
    own: frozenset
    versions: list | None

    @property
    def arguments(self) -> str:
        return fingerprint(self.body, self.cc, self.replace)

    @classmethod
    def read(cls, params) -> "Ask":
        """The request as asked. What a person can correct is judged by :meth:`correct`."""
        body, request = params.get("body"), params.get("request_text")
        request = request if request and request.strip() else None
        if body is not None and request is not None:
            raise invalid("body and request_text exclude each other")
        source_id, named = params.get("source_email_id"), params.get("replace_draft_id")
        for name, value in (("source_email_id", source_id), ("replace_draft_id", named)):
            if value is not None and not value.strip():
                raise invalid(f"{name} must not be blank")
        versions = params.get("instruction_versions")
        if versions is not None:
            if any(not isinstance(row, dict) or not isinstance(row.get("path"), str) for row in versions):
                raise invalid("instruction_versions must hold path, revision and sha256")
            versions = sorted(({key: row.get(key) for key in ("path", "revision", "sha256")} for row in versions),
                              key=lambda row: row["path"])
        cc = params.get("cc")
        return cls(
            key=params["request_key"], thread=params["thread_key"], source_id=source_id,
            request="" if body is not None else request or DEFAULT_REQUEST, body=body,
            cc=cc, replace=named,
            check=params.get("check") is True, recover_only=params.get("recover_only") is True,
            own=frozenset(value.strip().lower() for value in params.get("own_addresses") or [] if value.strip()),
            versions=versions)

    def correct(self) -> "Ask":
        """Judge the values a person can correct; return the request with its addresses read."""
        if not re.fullmatch(r"[A-Za-z0-9_.:-]{16,128}", self.key):
            raise Refusal("request_key_conflict", "stable_request_key_required")
        if self.body is not None:
            if not self.body.strip():
                raise Refusal("text_empty", "bounded_plain_draft_body_required")
            if _bytes(self.body) > MAX_TEXT:
                raise Refusal("text_too_large", "bounded_plain_draft_body_required")
        elif _bytes(self.request) > MAX_REQUEST:
            raise Refusal("request_too_large", "bounded_request_required")
        if self.cc is None:
            return self
        people = []
        for position, value in enumerate(self.cc, 1):
            if not value.strip():
                continue
            found = [complete_address(address) for _, address in getaddresses([value])]
            if not found or not all(found):
                # The position, because an address must not reach the log.
                raise Refusal("cc_invalid", f"invalid_recipients_cc_{position}")
            people += [address for address in found if address.lower() not in {known.lower() for known in people}]
        return replace(self, cc=people)


def _bytes(value) -> int:
    # A lone surrogate has no UTF-8 form; counting it as replaced keeps the limit exact enough.
    return len(value.encode("utf-8", "replace"))
