"""The ``external`` transport: a job outside the engine answers the model requests.

An external run (``services/external_analysis.py``) holds an :class:`ExternalRun`.
Inside it every model request is offered to the job through ``external_next`` and
answered through ``external_answer``; no other transport can be built or used.
The run is bound to a context variable, so chat and every other thread keep the
paid path. One request is offered or handed out at a time; the others wait for
the slot, and their waiting counts for nothing.
"""

from __future__ import annotations

import contextvars
import json
import logging
import threading
import time
import uuid
from types import SimpleNamespace

from zylch.memory.response_validation import MemoryResponseError, strict_json_object
from zylch.services import preparation

logger = logging.getLogger(__name__)

PROVIDER = "claude-subscription"
# A request no ``external_next`` fetches within this time ends the batch.
FETCH_SECONDS = 60
# Counted from the moment the request is handed out.
ANSWER_SECONDS = 300
FAILURES = ("timeout", "quota", "login", "isolation", "error")
USAGE_KEYS = (
    "input_tokens",
    "output_tokens",
    "cache_creation_input_tokens",
    "cache_read_input_tokens",
)

_run = contextvars.ContextVar("external_run", default=None)


class AgentStopped(preparation.PreparationStopped):
    """The external agent cannot go on: the batch ends and no mail pays for it."""


class AgentAnswerFailed(RuntimeError):
    """This request got a timeout: its item fails and the batch goes on."""


def current():
    """The external run of this context, or ``None``."""
    return _run.get()


def bind(run):
    return _run.set(run)


def require_transport(transport: str) -> None:
    """Refuse a paid transport inside an external run, and ``external`` outside one."""
    inside = _run.get() is not None
    if inside != (transport == "external"):
        raise preparation.PreparationStopped(
            "Paid AI is refused during a subscription analysis run."
            if inside
            else "The external transport exists only inside a subscription analysis run."
        )


class ExternalRun:
    """One batch and the hand-over of its requests between two threads."""

    def __init__(self, owner, since, until=None, limit=None, max_seconds=600, clock=time.monotonic):
        self.owner = owner
        self.since = since
        self.until = until
        self.limit = limit
        self.clock = clock
        self.ends = clock() + max_seconds
        self.stopped = None  # AgentStopped once the agent cannot go on
        self.yielded = False  # a backlog batch that made way for new mail
        self.admitted = threading.Event()  # the run holds its admission
        self.finished = threading.Event()
        self._slot = threading.Lock()
        self._changed = threading.Condition()
        self._offered = None  # the request nobody has fetched yet
        self._handed = None  # (request_id, deadline)
        self._reply = None

    def time_over(self) -> bool:
        return self.clock() >= self.ends

    def stop(self, code, reason):
        """End the batch. ``code`` is the agent's stop code; ``None`` blames nothing."""
        if self.stopped is None:
            self.stopped = AgentStopped(reason)
            preparation.agent_stopped(self.owner, code, reason)
        return self.stopped

    def ask(self, system: str, prompt: str, max_tokens: int):
        """Offer one request and wait for its answer: ``(answer, failure, usage)``."""
        with self._slot:
            if self.stopped:
                raise self.stopped
            with self._changed:
                self._offered = {
                    "request_id": uuid.uuid4().hex,
                    "system": system,
                    "prompt": prompt,
                    "max_tokens": max_tokens,
                }
                self._reply = None
                since = self.clock()
                while self._reply is None:
                    now = self.clock()
                    if self._offered is not None and now - since >= FETCH_SECONDS:
                        self._offered = None
                        raise self.stop(None, "No job fetched the request; the batch ended.")
                    if self._handed is not None and now >= self._handed[1]:
                        self._handed = None
                        raise self.stop("deadline", "A request got no answer in time.")
                    self._changed.wait(0.05)
                return self._reply

    def take(self):
        """Hand out the offered request, or ``None``."""
        with self._changed:
            request, self._offered = self._offered, None
            if request:
                self._handed = (request["request_id"], self.clock() + ANSWER_SECONDS)
            return request

    def answer(self, request_id, answer=None, failure=None, usage=None) -> bool:
        """Accept the reply to the outstanding request, once and in time."""
        with self._changed:
            handed = self._handed
            if handed is None or handed[0] != request_id or self.clock() >= handed[1]:
                return False
            self._handed = None
            self._reply = (answer, failure, usage)
            self._changed.notify_all()
            return True


def _text(content) -> str:
    """The text of a system value or a message; anything else cannot be sent."""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    parts = []
    for block in content:
        if not isinstance(block, dict) or block.get("type") != "text":
            raise preparation.PreparationStopped(
                "A subscription analysis request can carry text only."
            )
        parts.append(block["text"])
    return "\n\n".join(parts)


def _prompt(messages) -> str:
    if len(messages) == 1:
        return _text(messages[0]["content"])
    return "\n\n".join(f"[{m['role']}]\n{_text(m['content'])}" for m in messages)


_TYPES = {
    "object": dict,
    "array": list,
    "string": str,
    "boolean": bool,
    "integer": int,
    "number": (int, float),
    "null": type(None),
}


def matches(value, schema) -> bool:
    """The part of JSON Schema the pipeline's tools use: type, enum, required, items."""
    kinds = schema.get("type")
    if kinds:
        kinds = [kinds] if isinstance(kinds, str) else kinds
        if not any(
            isinstance(value, _TYPES[k]) and not (k in ("integer", "number") and value is True)
            for k in kinds
        ):
            return False
    if "enum" in schema and value not in schema["enum"]:
        return False
    if isinstance(value, dict):
        if any(key not in value for key in schema.get("required", ())):
            return False
        properties = schema.get("properties", {})
        return all(matches(v, properties[k]) for k, v in value.items() if k in properties)
    if isinstance(value, list) and "items" in schema:
        return all(matches(item, schema["items"]) for item in value)
    return True


def unusable_answer():
    """The engine could not read an answer that has no schema: the form was wrong."""
    item = preparation.external_item()
    if item and item["asked"]:
        item["wrong"] = item["wrong"] or "format"


def dispatch(request: dict):
    """Send one Messages-API request to the job; return an Anthropic-shaped answer."""
    from zylch.memory.mnemonic.authorization import note_dispatch

    run = _run.get()
    item = preparation.external_item()
    if item is None and (run.yielded or run.time_over()):
        raise preparation.PreparationStopped("The batch is over.")
    if item is not None and item["wrong"] == "timeout":
        raise AgentAnswerFailed("The agent already timed out on this item.")

    system, prompt = _text(request.get("system")), _prompt(request["messages"])
    tool, schema = None, None
    tools = request.get("tools")
    if tools:
        if len(tools) != 1:
            raise preparation.PreparationStopped("A subscription analysis request takes one tool.")
        tool, schema = tools[0], tools[0]["input_schema"]
        prompt += (
            f"\n\nYou cannot call tools. Answer with the arguments of `{tool['name']}` "
            f"({tool.get('description', '')}) as one JSON object and nothing else, "
            f"matching this JSON Schema:\n{json.dumps(schema)}"
        )
    else:
        formatted = (request.get("output_config") or {}).get("format")
        if formatted:
            schema = formatted["schema"]
            prompt += (
                "\n\nAnswer with one JSON object and nothing else, matching this JSON "
                f"Schema:\n{json.dumps(schema)}"
            )

    if item is not None:
        item["asked"] = True
    answer, failure, usage = run.ask(system, prompt, request["max_tokens"])
    if failure == "timeout":
        if item is not None:
            item["wrong"] = "timeout"
        raise AgentAnswerFailed("The agent timed out.")
    if failure:
        raise run.stop(failure, f"The external agent stopped: {failure}.")
    usage = {key: int((usage or {}).get(key) or 0) for key in USAGE_KEYS}
    _record_usage(run.owner, usage)

    content = [SimpleNamespace(type="text", text=answer)]
    stop_reason = "end_turn"
    right = bool(answer.strip())
    if right and schema is not None:
        try:
            payload = strict_json_object(answer)
            right = matches(payload, schema)
        except MemoryResponseError:
            right = False
        if right and tool:
            content = [
                SimpleNamespace(
                    type="tool_use", id=uuid.uuid4().hex, name=tool["name"], input=payload
                )
            ]
            stop_reason = "tool_use"
        elif right:
            content[0].text = json.dumps(payload)
    if right:
        note_dispatch()  # the memory allowance pays for an answer, not for a request
        if item is None:
            preparation.agent_right(run.owner, None)
    elif item is not None:
        item["wrong"] = "format"
    return SimpleNamespace(content=content, stop_reason=stop_reason, usage=SimpleNamespace(**usage))


def _record_usage(owner, usage) -> None:
    from zylch.llm.usage import current_call_site
    from zylch.storage.database import get_session
    from zylch.storage.models import LlmUsage

    with get_session() as session:
        session.add(
            LlmUsage(
                owner_id=owner,
                call_site=current_call_site(),
                transport=PROVIDER,
                model=PROVIDER,
                est_cost_usd=0.0,
                **usage,
            )
        )
