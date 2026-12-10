"""The reasoning control and output cap of each formatted answer-chain stage on a reasoning model.

Thinking counts against ``max_tokens``. A formatted stage sent with no reasoning field runs at the
provider's default effort, ``high`` on Claude Sonnet 5.5, and can spend its whole cap thinking: the
December 10 trial audit stopped at ``max_tokens`` after 8,192 of 8,192 output tokens with no visible
text, and the turn abstained. Every formatted stage of the company-answer chain therefore names its
reasoning on the wire and an output cap sized for reasoning plus reply.

Which models (:func:`applies`): a model the engine shapes (never the K3 adapter, whose adapter decides
its whole request) that publishes both efforts below and reasons on a formatted request unasked: its
reasoning is mandatory, or on by default on a transport that leaves it on. OpenRouter sends a
formatted request to a model whose reasoning is optional with thinking disabled
(``openrouter_client.messages_request``), so such a model gets none of this there.

First attempt: adaptive thinking at effort ``high``. It is the Messages API default for Claude Sonnet
5.5 (Anthropic's Sonnet 5.5 migration notes) and the effort every formatted stage ran at in the
December 10 stage replays, whose 15 replies all stopped at ``end_turn`` and passed local validation;
the request now states it. OpenRouter's Messages schema accepts ``thinking: {"type": "adaptive"}``
with ``output_config.effort`` beside ``output_config.format``.

Repeat (:data:`REPEATED`): a formatted stage whose reply stops at its cap carries no usable decision.
It is asked once more at effort ``low``, where the model keeps its thinking short, with the larger cap
below, only when the time left before the stage's deadline covers the first attempt's duration. The
repeat is an ordinary request: it reserves and settles through normal admission, after the first
reply settled its own hold (``core._review_message``).

Caps in output tokens (reasoning plus visible reply), first attempt / repeat, with the usage recorded
at effort ``high`` (``in`` is input tokens):

- ``source_access`` 1,024 / 2,048 (was 384): 29 out on the trial original.
- ``compact_write`` 8,192 / 16,384: 1,544 out at 19,945 in on the trial original.
- ``compact_audit`` 16,384 / 24,576 (was 8,192): 6,471 out direct and 3,851 through OpenRouter at
  17,004 in; more than 8,192 at 27,400 in on the trial original. The largest measured ratio, 0.38 of
  input, gives about 10,400 at that size.
- ``compact_proof`` 12,288 / 16,384 (was 8,192): 2,661 to 4,240 out at 11,317 to 14,154 in; 4,968 at
  24,550 in. The largest ratio, 0.30, gives about 7,400 at the trial size.
- ``compact_repair`` 8,192 / 16,384: no Sonnet record; sized as the writer, whose reply it rewrites.
- ``compact_ground`` 6,144 / 8,192 (was 2,048): 1,585 out at 12,576 in, 77% of the old cap; the
  same ratio gives about 3,400 at the trial size.
- ``compact_select`` its decision cap, 1,280 to 2,048 / 4,096: 67 out.
- ``compact_link`` 1,280 / 4,096: 50 out.
- ``localized_assess``, ``unit_entailment``, ``narrowed_coverage``, ``verified_selection`` 4,096 /
  8,192 (were 2,048): no Sonnet record; judgments over a few passages, sized as the grounding.

The unformatted chain stages (requirements, coverage plan, original selection, the localized
generation, the review answer) are left to the one request shape, which sends adaptive thinking at
the lowest published effort, ``low``, with its reasoning headroom; they are asked again on an
unusable reply as before (``source_review.ASKED_AGAIN``).

A larger cap raises the stage's reservation bound with it: the bound prices every output token of the
cap. The audit and the proof asked beside it hold their reservations at once, so the turn's
concurrent bound is the audit's plus the proof's; with a repeat it is the repeated audit's plus the
proof's.
"""

from __future__ import annotations

from typing import Optional

EFFORT = "high"
REPEAT_EFFORT = "low"

# stage: (first cap, repeat cap). A cap of None takes the stage's own decision cap.
CAPS = {
    "source_access": (1024, 2048),
    "compact_write": (8192, 16384),
    "compact_audit": (16384, 24576),
    "compact_proof": (12288, 16384),
    "compact_repair": (8192, 16384),
    "compact_ground": (6144, 8192),
    "compact_select": (None, 4096),
    "compact_link": (1280, 4096),
    "localized_assess": (4096, 8192),
    "unit_entailment": (4096, 8192),
    "narrowed_coverage": (4096, 8192),
    "verified_selection": (4096, 8192),
}
# The stages asked once more, at REPEAT_EFFORT and the repeat cap, when a reply stops at its cap.
REPEATED = frozenset(CAPS)


def applies(model: Optional[str], transport: Optional[str]) -> bool:
    """Whether ``model`` on ``transport`` gets the per-stage reasoning control and caps."""
    from zylch.llm.request_shape import _metadata, is_adapter

    if not model or is_adapter(model):
        return False
    meta = _metadata(model) or {}
    published = meta.get("reasoning") or {}
    efforts = set(published.get("efforts") or ())
    if not {EFFORT, REPEAT_EFFORT} <= efforts:
        return False
    if published.get("mandatory"):
        return True
    return published.get("default_enabled") is True and transport != "openrouter"


def controls(stage: str, output_format: dict, cap: Optional[int] = None, repeat: bool = False):
    """``(max_tokens, request fields)`` of ``stage``'s formatted request.

    ``cap`` is the stage's own decision cap, used where the table names none (the selection).
    """
    first, again = CAPS[stage]
    tokens = again if repeat else (first if first is not None else cap)
    effort = REPEAT_EFFORT if repeat else EFFORT
    fields = {
        "thinking": {"type": "adaptive"},
        "output_config": {"effort": effort, "format": output_format},
    }
    return tokens, fields
