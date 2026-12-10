"""The one request shape (milestone 10, brief D3): decided by metadata, never by name.

Every request leaves ``LLMClient`` in one shape on every transport (direct,
OpenRouter, MrCall credits), set from the model's published metadata
(``roles/catalogue.metadata``: the snapshot of OpenRouter's catalogue):

- no sampling field (``temperature``, ``top_p``, ``top_k``), at the top level
  or in ``extra_body`` — Opus 4.7 and later refuse any of them;
- ``tool_choice`` never forced: ``any`` / ``tool`` from any caller is sent as
  ``auto`` and logged. The call sites name their tool in the instruction, and
  when a model answers without calling it their existing error path runs;
- reasoning from the metadata: where the model publishes efforts, adaptive
  reasoning at the lowest of them (never ``disabled``, which Opus 5.5 and
  Sonnet 5.5 refuse); where it publishes none, ``disabled`` if reasoning is
  optional and on by default, nothing otherwise; mandatory without efforts,
  nothing (the provider's default); no metadata at all, nothing. Only the
  request vocabulary counts as a published effort (``EFFORTS``: ``low``,
  ``medium``, ``high``, ``xhigh``, ``max``, the values the Messages API
  accepts on every transport): a catalogue's ``minimal`` or ``none`` is never
  sent, so a model publishing ``minimal`` and ``low`` gets ``low``, and one
  publishing only values outside the vocabulary publishes none;
- ``strict`` on a tool whose schema already closes every object and requires
  every property, when the model supports structured outputs;
- ``REASONING_HEADROOM`` tokens added to ``max_tokens`` whenever reasoning is
  on, so a short-output role still has room for its answer — and whenever
  the model may reason without the shape turning it on (:func:`may_reason`:
  mandatory, any published effort, ``default_enabled`` true (``null`` is
  not), or ``reasoning`` / ``include_reasoning`` among its parameters), unless the
  shape sent ``thinking: disabled``. A model that reasons by default with no
  field to set (MiMo v2.6 on a 60-token NARRATION request) otherwise spends
  the whole output on thinking. A model the snapshot does not know gets no
  headroom (today's behaviour): nothing is known about it, so its request
  keeps the size the caller gave it.

The shape owns ``thinking``, ``output_config.effort`` and ``strict``: what a
caller set there is replaced, with one exception. A formatted request (one
with ``output_config.format``) carries no reasoning field from the metadata;
it keeps a caller's explicit ``thinking: {"type": "adaptive"}`` with an
``output_config.effort`` the model publishes, and nothing else. That is the
answer chain's per-stage control (``assistant/stage_reasoning.py``): its caller
sizes ``max_tokens`` for reasoning plus reply, so no headroom is added.
Adapter models (K3, ``k3_reasoning.py``) are
returned untouched — their adapter decides the whole request. The client
shapes before admission, so the dict the budget reserves is the dict a
transport sends; the shape only removes fields, relaxes a forced choice and
adds reasoning that ``max_tokens`` bounds, so the reservation stays a bound.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, Iterable, Optional

logger = logging.getLogger(__name__)

SAMPLING_KEYS = ("temperature", "top_p", "top_k")
FORCED = ("any", "tool")
AUTO = {"type": "auto"}
# The effort vocabulary of the catalogue's `supported_efforts`, lowest first:
# the values a request's `output_config.effort` may carry — Anthropic's, and
# OpenRouter's Messages schema (`AnthropicOutputEffort`: low..max, with
# `additionalProperties: false` on `output_config`). Lists arrive in any order
# and may carry values outside it (`minimal`, `none`), which never count as an
# effort; admission (`budget_pricing.py`) refuses any other value.
EFFORTS = ("low", "medium", "high", "xhigh", "max")
REASONING_HEADROOM = 1024


def _metadata(model_id: Optional[str]) -> Optional[dict]:
    """The snapshot's request metadata for ``model_id``, or ``None``.

    The one seam to the catalogue reader (``roles/catalogue.py``): tests
    replace it. ``None`` means only that the snapshot does not list the
    model; a reader that cannot be imported or read raises, so a broken
    catalogue fails loudly instead of sending every request without its
    reasoning controls.
    """
    from .roles.catalogue import metadata

    return metadata(model_id) if model_id else None


def is_adapter(model: Optional[str]) -> bool:
    """True for a model whose protocol adapter decides its whole request."""
    from .k3_reasoning import MODEL as K3

    return model == K3


def lowest_effort(efforts: Optional[Iterable[str]]) -> Optional[str]:
    """The lowest effort of the vocabulary that ``efforts`` publishes, or ``None``.

    ``None`` also when ``efforts`` holds only values outside the vocabulary
    (``minimal``, ``none``): such a model is shaped as publishing no effort.
    """
    published = set(efforts or ())
    return next((effort for effort in EFFORTS if effort in published), None)


def tool_instruction(name: str) -> str:
    """The sentence that replaces a forced ``tool_choice`` at a call site."""
    return f"Answer by calling the {name} tool exactly once; do not answer in plain text."


def shaped(request: Dict[str, Any]) -> Dict[str, Any]:
    """:func:`shape` with the metadata of the request's own model."""
    return shape(request, _metadata(request.get("model")))


def shape(request: Dict[str, Any], meta: Optional[dict]) -> Dict[str, Any]:
    """Return ``request`` in the one shape for a model described by ``meta``.

    Pure: the caller's dict, its tools and its ``extra_body`` are never
    mutated. An adapter model's request comes back as the same object.
    """
    if is_adapter(request.get("model")):
        return request
    out = dict(request)
    for key in SAMPLING_KEYS:
        out.pop(key, None)
    if isinstance(out.get("extra_body"), dict):
        extra = {k: v for k, v in out["extra_body"].items() if k not in SAMPLING_KEYS}
        if extra:
            out["extra_body"] = extra
        else:
            out.pop("extra_body")
    choice = out.get("tool_choice")
    if isinstance(choice, dict) and choice.get("type") in FORCED:
        logger.warning(f"[shape] model={out.get('model')} forced tool_choice={choice} sent as auto")
        out["tool_choice"] = dict(AUTO)
    stated = out.pop("thinking", None)
    requested = out.pop("output_config", None) or {}
    config = {k: v for k, v in requested.items() if k != "effort"}
    text_only = "format" in config
    if text_only:
        _stated_reasoning(out, config, stated, requested.get("effort"), meta)
        reasoning = False
    else:
        reasoning = _reasoning(out, config, meta)
    if config:
        out["output_config"] = config
    if isinstance(out.get("tools"), list):
        structured = bool(meta and meta.get("structured_outputs"))
        out["tools"] = [_strict(tool, structured) for tool in out["tools"]]
    headroom = reasoning or (out.get("thinking") != {"type": "disabled"} and may_reason(meta))
    if headroom and not text_only and type(out.get("max_tokens")) is int:
        out["max_tokens"] += REASONING_HEADROOM
    logger.debug(
        f"[shape] model={out.get('model')} meta={'present' if meta else 'absent'} "
        f"thinking={out.get('thinking')} effort={config.get('effort')} reasoning={reasoning} "
        f"headroom={headroom}"
    )
    return out


REASONING_PARAMETERS = ("reasoning", "include_reasoning")


def may_reason(meta: Optional[dict]) -> bool:
    """True when the model described by ``meta`` may spend output on reasoning.

    Any of: reasoning is mandatory; it publishes an effort (any value, in the
    vocabulary or not); ``default_enabled`` is true; ``reasoning`` or
    ``include_reasoning`` is among its parameters (MiMo v2.6 publishes no
    effort and ``default_enabled: null``, yet reasons by default: its
    parameters say it may). ``default_enabled: null`` alone does not count:
    on the 2026-10 snapshot it marks 128 plain chat models (GPT-4o, Llama,
    Mistral) that publish no reasoning switch. ``None`` (a model no
    snapshot holds) is False: today's behaviour, no headroom.
    """
    if meta is None:
        return False
    published = meta.get("reasoning") or {}
    return bool(
        published.get("mandatory")
        or published.get("efforts")
        or published.get("default_enabled") is True
        or set(meta.get("parameters") or ()) & set(REASONING_PARAMETERS)
    )


def _reasoning(out: Dict[str, Any], config: Dict[str, Any], meta: Optional[dict]) -> bool:
    """Set the reasoning fields from ``meta``; True when reasoning will be on."""
    if meta is None:
        return False
    published = meta.get("reasoning") or {}
    effort = lowest_effort(published.get("efforts"))
    if effort is not None:
        out["thinking"] = {"type": "adaptive"}
        config["effort"] = effort
        return True
    if published.get("mandatory"):
        return True
    if published.get("default_enabled") is True:
        out["thinking"] = {"type": "disabled"}
    return False


def _stated_reasoning(
    out: Dict[str, Any],
    config: Dict[str, Any],
    thinking: Any,
    effort: Any,
    meta: Optional[dict],
) -> None:
    """Keep a formatted request's explicit adaptive reasoning at an effort the model publishes."""
    published = set(((meta or {}).get("reasoning") or {}).get("efforts") or ())
    if thinking == {"type": "adaptive"} and effort in EFFORTS and effort in published:
        out["thinking"] = {"type": "adaptive"}
        config["effort"] = effort


def _strict(tool: Any, structured: bool) -> Any:
    """``tool`` with ``strict`` set only where its schema is already strict-ready."""
    if not isinstance(tool, dict):
        return tool
    ready = structured and _closed(tool.get("input_schema"))
    if (ready and tool.get("strict") is True) or (not ready and "strict" not in tool):
        return tool
    out = {k: v for k, v in tool.items() if k != "strict"}
    if ready:
        out["strict"] = True
    return out


def _closed(schema: Any) -> bool:
    """True when every object in ``schema`` forbids extra properties and requires
    all it declares — the schemas strict mode accepts without a rewrite."""
    if not isinstance(schema, dict) or schema.get("type") != "object":
        return False
    return _nested_closed(schema)


def _nested_closed(schema: Any) -> bool:
    if not isinstance(schema, dict):
        return True
    if schema.get("type") == "object" or "properties" in schema:
        properties = schema.get("properties") or {}
        if not isinstance(properties, dict) or schema.get("additionalProperties") is not False:
            return False
        if set(schema.get("required") or ()) != set(properties):
            return False
        return all(_nested_closed(value) for value in properties.values())
    if "items" in schema:
        return _nested_closed(schema["items"])
    for key in ("anyOf", "oneOf", "allOf"):
        if isinstance(schema.get(key), list):
            return all(_nested_closed(option) for option in schema[key])
    return True
