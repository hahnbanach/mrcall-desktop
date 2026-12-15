"""Core Zylch AI agent using LLM abstraction layer."""

import asyncio
import atexit
import contextvars
import hashlib
import json
import logging
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Any, Awaitable, Callable, Dict, List, Optional, Tuple

from ..llm import LLMClient, make_llm_client, routed_model
from ..llm.budget_pricing import DailyBudgetExceeded
from ..llm.client import RunClock
from ..llm.exceptions import LLMPromptTooLargeError
from ..llm.response import assistant_blocks, without_reasoning
from zylch.qonto import history as finance_history
from zylch.qonto.logging import install as install_finance_logging, tool_event

from .budget import PROMPT_TOKEN_BUDGET, TOOL_RESULT_MAX_CHARS
from .budget import bound_tool_result, check_prompt_budget
from .source_coverage import ROUND_LIMIT, object_reply
from .source_review import (ASKED_AGAIN, READ_POLICY, RECORD_AFTER, REVIEW_POLICY, ProviderRejected, SourceDeadline,
                            SourceReview)
from .memory_lookup import MemoryLookup
from .models import ModelSelector
from .prompts import get_system_prompt_base
from .transcript import turn_context, user_turn, with_history_cache
from .turn_context import new_turn_id, get_turn_id
from ..tools.base import Tool, ToolResult, ToolStatus
from ..agents.base import BaseConversationalAgent
from ..services.solve_constants import get_personal_data_section
from ..services.channel_status import get_channel_status_block
from ..services.task_executor import APPROVAL_TOOLS

# Type alias for approval callback:
#   (tool_use_id, tool_name, input_dict) -> (approved, edited_input | None)
# `edited_input`, when present, replaces the tool input — it carries the
# user's edits made in the approval card (e.g. a corrected WhatsApp /
# email body) before the tool actually runs.
ApprovalCallback = Callable[
    [str, str, Dict[str, Any]], Awaitable[Tuple[bool, Optional[Dict[str, Any]]]]
]

install_finance_logging()
logger = logging.getLogger(__name__)


# ─── Where a tool runs ────────────────────────────────────────────────
#
# Two properties are in tension.
#
# *Responsiveness*: a tool that blocks the event loop — imaplib, smtplib,
# a subprocess, an ONNX encode — stops the WebSocket keepalive, every
# other RPC, and the loop's ability to act on a cancellation, for as long
# as it runs. Those belong in a thread.
#
# *Interruptibility*: `run_in_executor` cannot stop a thread that has
# started. A turn cancelled while such a tool runs still finishes it and
# still commits its side effect. A tool that spends its time on `await`
# instead is genuinely interruptible, and moving it to a thread would
# THROW THAT AWAY. `compose_email` is the case that matters: it awaits an
# LLM call and then writes a draft, so on the loop a cancelled turn
# writes nothing, and in a thread it writes the orphaned draft this whole
# fix exists to prevent.
#
# So the offload is an explicit list of the tools that genuinely block,
# not a blanket rule. Forgetting to add a blocking tool costs latency;
# adding an interruptible one costs correctness — the list errs toward
# the loop on purpose.
_PROJECT_READ_TOOLS = frozenset({"search_company_projects", "company_project_history", "read_company_project"})


_BLOCKING_TOOLS = frozenset(
    {
        # IMAP / SMTP
        "search_provider_emails",
        "send_draft",
        "sync_emails",
        "search_emails",
        "close_email_threads",
        "email_stats",
        "download_attachment",
        # Subprocess
        "run_python",
        # Local files
        "read_document",
        # Embedding (ONNX) + full-corpus SQLite scans
        "search_local_memory",
        "search_local_emails",
        *_PROJECT_READ_TOOLS,
        "update_memory",
        "create_memory",
        # neonize (synchronous Go bindings) + WhatsApp SQLite
        "search_whatsapp",
        "get_whatsapp_conversation",
        "send_whatsapp_message",
        "whatsapp_gap_analysis",
        "get_contact_timeline",
        "get_whatsapp_contacts",
        # Synchronous httpx client
        "search_pipedrive_person",
        "get_pipedrive_deals",
    }
)

# The pool blocking tools run in. NOT `job_executor`'s pool: that one has
# four workers shared with multi-minute email syncs, so an interactive
# turn submitted there can queue behind four of them.
_INTERACTIVE_TOOL_WORKERS = max(2, int(os.environ.get("ZYLCH_TOOL_WORKERS", "8") or 8))
_tool_executor: Optional[ThreadPoolExecutor] = None


def get_tool_executor() -> ThreadPoolExecutor:
    """The thread pool blocking tool calls run in (created on first use)."""
    global _tool_executor
    if _tool_executor is None:
        _tool_executor = ThreadPoolExecutor(
            max_workers=_INTERACTIVE_TOOL_WORKERS,
            thread_name_prefix="zylch-tool",
        )
        # Do not let a stuck tool thread hold the interpreter open at
        # exit: `concurrent.futures` joins its threads via atexit.
        atexit.register(_shutdown_tool_executor)
        logger.info(f"[tools] blocking-tool executor started ({_INTERACTIVE_TOOL_WORKERS} workers)")
    return _tool_executor


def _shutdown_tool_executor() -> None:
    """Stop accepting work and stop waiting for what is still running."""
    global _tool_executor
    executor, _tool_executor = _tool_executor, None
    if executor is not None:
        executor.shutdown(wait=False, cancel_futures=True)


class ZylchAIAgent(BaseConversationalAgent):
    """Main conversational agent for Zylch AI.

    Single-agent architecture with native function calling via Anthropic SDK.
    """

    customer_service_instructions: Optional[str] = None
    unlimited_voice: bool = False

    def __init__(
        self,
        tools: List[Tool],
        model_selector: Optional[ModelSelector] = None,
        max_tokens: int = 4096,
        triggered_instructions: Optional[List[str]] = None,
        customer_service_instructions: Optional[str] = None,
        client: Optional[LLMClient] = None,
    ):
        """Initialize Zylch AI agent.

        Args:
            tools: List of available tools
            model_selector: Model selection logic (optional)
            max_tokens: Maximum tokens for response
            triggered_instructions: List of triggered instructions (optional, for prompt injection)
        """
        if customer_service_instructions is not None:
            from ..services.voice.caller_memory import CallerMemory
            from ..services.voice.current_time import CurrentTime

            if any(not isinstance(tool, (CallerMemory, CurrentTime)) for tool in tools):
                raise ValueError("Customer service permits only selected memory and clock tools")
        self.customer_service_instructions = customer_service_instructions
        from ..llm.model_policy import isolated_voice_unlimited

        self.unlimited_voice = (
            customer_service_instructions is not None and isolated_voice_unlimited()
        )
        self.client: LLMClient = (
            client if client is not None else make_llm_client(model=routed_model("MODEL_CHAT"))
        )
        self.tools = tools
        self.tool_map = {tool.name: tool for tool in tools}
        self.model_selector = model_selector or ModelSelector()
        self.max_tokens = max_tokens
        self.triggered_instructions = triggered_instructions or []
        self.conversation_history: List[Dict[str, Any]] = []
        self.message_count = 0
        self.last_source_review = None
        # Usage dict from the most recent LLM call — exposed for tests
        # and observability. Reset at the start of each process_message.
        self.last_usage: Dict[str, int] = {}
        # Tool results cut for size in the most recent turn — see
        # `budget.bound_tool_result`. `chat.send` surfaces them.
        self.last_truncations: List[Dict[str, Any]] = []

        logger.info(
            f"Initialized Zylch AI agent with {len(tools)} tools, transport={self.client.transport}{f' and {len(self.triggered_instructions)} triggered instructions' if self.triggered_instructions else ''}"
        )

    def _get_tool_schemas(self) -> List[Dict[str, Any]]:
        """Get Anthropic tool schemas for all registered tools.

        Returns:
            List of tool schemas
        """
        schemas = [
            tool.get_schema()
            for tool in self.tools
            if not tool.name.startswith("qonto_")
            or (self.customer_service_instructions is None and finance_history.is_managed())
        ]
        tool_names = [s["name"] for s in schemas]
        logger.info(f"Tools available to Claude: {tool_names}")
        return schemas

    async def process_message(
        self,
        user_message: str,
        context: Optional[Dict[str, Any]] = None,
        approval_callback: Optional[ApprovalCallback] = None,
        *,
        action_failures: Optional[List[Dict[str, str]]] = None,
    ) -> str:
        """Process user message with tool use.

        Args:
            user_message: User's message
            context: Optional context (e.g., contact info, settings)

        Returns:
            Agent's response
        """
        # Install a turn id for log correlation across LLM calls, tool loop,
        # and the tools themselves (which read it from a ContextVar).
        turn_id = new_turn_id()
        logger.debug(
            f"[chat turn={turn_id}] process_message start" f" user_message_len={len(user_message)}"
        )

        finance_history.check_before_disclosure()
        from ..services.request_policy import is_read_only
        from ..services.task_assignment_draft_policy import current as assignment_policy

        scoped = (is_read_only() and self.customer_service_instructions is None
                  and not finance_history.is_managed() and assignment_policy() is None)
        review = SourceReview(user_message) if scoped else None
        self.last_source_review = None
        self.last_truncations = []

        # A new turn (brief D3): the earlier turns' reasoning goes, this turn's
        # loop keeps its own. One clock and the volatile context stored in the
        # user turn keep every request of the loop on one prefix.
        self.conversation_history = without_reasoning(self.conversation_history)
        clock = RunClock()
        status = get_channel_status_block() if self.customer_service_instructions is None else ""
        context_now = turn_context(datetime.now(), status)
        self.conversation_history.append(user_turn(user_message, context_now))

        # Select appropriate model (check for forced model in context)
        force_model = context.get("force_model") if context else None
        model = self.model_selector.select_model(user_message, context, force_model=force_model)
        logger.info(f"[chat turn={turn_id}] Using model: {model}")

        # Build system prompt with context.
        # We use ``get_system_prompt_base()`` only (no datetime header) so
        # the cached prefix stays byte-identical across turns within the
        # same day/hour. The current date/time rides in the user turn above
        # (``turn_context``), stored with it, so minute-granular time updates
        # never edit an earlier message or the cached system block.
        if self.customer_service_instructions is not None:
            system_prompt = self.customer_service_instructions
        else:
            system_prompt = get_system_prompt_base()
            if context and context.get("current_business_id"):
                system_prompt += f"\n\n**CURRENT SESSION:**\n✅ Selected MrCall Assistant: {context['current_business_id']}\nYou CAN save contacts directly to this assistant."

            # Inject user personal data / notes / secret instructions into the
            # cached system block (Deliverable 2). These live in the profile
            # .env and change rarely, so placing them inside the cached prefix
            # keeps the cache valid across turns while still letting them
            # steer every chat response.
            owner_id_for_prefs = context.get("user_id") if context else None
            personal_section = get_personal_data_section(owner_id=owner_id_for_prefs)
            if personal_section:
                system_prompt += f"\n\n**USER CONTEXT:**{personal_section}"

            # Inject triggered instructions (for prompt awareness - NOT for execution)
            # Note: Trigger execution happens elsewhere (e.g., ChatService.execute_session_start_triggers)
            # This just makes the AI aware of the triggers in case they're relevant during conversation
            if self.triggered_instructions:
                instructions_text = "\n".join(f"- {instr}" for instr in self.triggered_instructions)
                system_prompt += f"\n\n**TRIGGERED INSTRUCTIONS (event-driven, for reference):**\n{instructions_text}"
                logger.info(
                    f"Injected {len(self.triggered_instructions)} triggered instructions into system prompt"
                )

        # Wrap system as a single cached text block. Anthropic caches the
        # full prefix (tools + system) up to this marker, and the history
        # breakpoint below extends caching through the latest turn.
        if review:
            system_prompt += "\n\n" + READ_POLICY

        system_blocks = [
            {
                "type": "text",
                "text": system_prompt,
                "cache_control": {"type": "ephemeral"},
            }
        ]

        # Create message with tool support (with current date/time)
        # Note: model selection is now handled by LLMClient based on provider
        initial_completed = False
        try:
            response = await self._create_message_within_budget(
                system_blocks=system_blocks,
                run_clock=clock,
                turn_id=turn_id,
                step=0, review=review,
            )
            initial_completed = True
            try:
                u = response.usage
                self.last_usage = dict(u)
                logger.debug(
                    f"[chat turn={turn_id}] usage "
                    f"input={u.get('input_tokens', 0)} "
                    f"output={u.get('output_tokens', 0)} "
                    f"cache_read={u.get('cache_read_input_tokens', 0)} "
                    f"cache_create={u.get('cache_creation_input_tokens', 0)}"
                )
            except Exception:
                pass

            assistant_message = await self._finish_turn(
                response, review, system_blocks, clock, turn_id, approval_callback, action_failures
            )
        except SourceDeadline as error:
            review.coverage_checks.append({"decision":"deadline","stage":str(error)})
            review.recheck_partial = True
            assistant_message = review.partial or (review.unresolved() + " " + review.question)
            if error.args not in (("answer",), ("question_requirements",), ("localized_generate",), ("localized_assess",), ("unit_entailment",)) and review.has_original() and time.monotonic() - review.started < review.final_seconds - 20:
                try:
                    audit = await self._source_verdict(review, "", True, clock, turn_id)
                    assistant_message, _ = review.evaluate(audit, "", True)
                except (SourceDeadline, DailyBudgetExceeded, LLMPromptTooLargeError, ProviderRejected) as final_error:
                    review.review_calls.append({"purpose": "finalization", "stop": type(final_error).__name__})
        except (DailyBudgetExceeded, LLMPromptTooLargeError) as error:
            if not review or not initial_completed:
                raise
            review.coverage_checks.append({"decision":"admission_limit","reason":type(error).__name__})
            review.recheck_partial = True
            assistant_message = (review.partial or review.unresolved()) + "\n\n" + str(error)
        except ProviderRejected as error:
            # A provider refused a review stage: the turn abstains instead of reporting the provider's error, and
            # publishes only what an earlier complete check of this turn certified, as after a deadline.
            if not review:
                raise
            review.coverage_checks.append({"decision": "provider_rejected", "stage": error.stage,
                                           "status": error.rejection["status"]})
            review.recheck_partial = True
            assistant_message = review.partial or (review.unresolved() + " " + review.question)
        if review:
            review.check_session()
            if review.recheck_partial and review.support:
                unavailable = set()
                revalidated = await self._recheck_partial_sources(review, unavailable)
                if unavailable:
                    assistant_message = review.retain_revalidated(unavailable)
                if review.coverage_checks:
                    review.coverage_checks[-1]["revalidated_source_calls"] = revalidated
            source_tool = self.tool_map.get("read_company_project")
            if source_tool:
                source_tool.check_disclosure()
            review.check_session()
            self.last_source_review = review.receipt()

        finance_history.check_before_disclosure()
        # Add final response to history
        self.conversation_history.append({"role": "assistant", "content": assistant_message})

        self.message_count += 1

        return assistant_message

    async def _ensure_source_access(self, review, clock):
        if not review.session or review.source_access_checked:
            return
        from . import answer_coverage

        plan = await self._review_json(
            review, {"question": review.question},
            answer_coverage.ACCESS, clock, "source_access",
        )
        from .compact_answer import conforms, parse
        from ..llm.k3_source_audit import access_format
        decision = parse(plan)
        answer_coverage.apply_source_scope(review, decision if conforms(decision,access_format()["schema"]) else None)
        review.source_access_checked = True

    async def _finish_turn(
        self, response, review, system_blocks, clock, turn_id, approval_callback, action_failures,
    ):
        lookup = MemoryLookup() if (
            review is None and not self.unlimited_voice and self.customer_service_instructions is None
        ) else None
        step = 0
        direct_draft = None
        while True:
            if direct_draft is not None or response.stop_reason != "tool_use" or (review and step >= ROUND_LIMIT):
                draft = direct_draft or "".join(b.text for b in response.content if hasattr(b, "text"))
                direct_draft = None
                if not review:
                    return draft
                final = review.checks >= 2 or step >= ROUND_LIMIT
                audit = await self._source_verdict(review, draft, final, clock, turn_id)
                assistant_message, guidance = review.evaluate(audit, draft, final)
                if review.wanted_families:
                    limit = review.recovery_limit()
                    if not limit:
                        return await review.coverage.recover(self, review, None, clock, turn_id,
                            guidance or "Resolve the remaining material requirements.")
                    review.coverage_checks[-1]["decision"] = limit
                    return assistant_message or review.partial or (review.unresolved() + " " + review.question)
                if guidance is None:
                    return assistant_message
                if not object_reply(audit) or (review.has_original() and not review.follow_up):
                    return review.partial or (review.unresolved() + " " + review.question)
                self.conversation_history.extend([
                    {"role": "assistant", "content": draft or "I need more evidence."},
                    {"role": "user", "content": "Evidence review requests further verification: " + guidance},
                ])
                response = await self._create_message_within_budget(
                    system_blocks=system_blocks, run_clock=clock, turn_id=turn_id, step=step, review=review,
                )
                continue
            if step >= ROUND_LIMIT and not self.unlimited_voice:
                raise RuntimeError(
                    "Chat stopped after 10 tool rounds. Review progress before continuing."
                )
            if review:
                await self._ensure_source_access(review, clock)
                if review.explicit_scope and not review.source_scope:
                    return review.partial or (review.unresolved() + " " + review.question)
                stalled = ("projects" if review.coverage.neglected_after_projects(review,self.tool_map) else
                           review.coverage.stalled_family(response.content))
                if stalled:
                    return await review.coverage.recover(self, review, stalled, clock, turn_id)
            step += 1
            logger.debug(
                f"[chat turn={turn_id} step={step}] tool_use stop_reason"
                f" — entering tool loop iteration"
            )
            # The assistant turn as plain dicts, every block in order, its
            # reasoning blocks included and unchanged: within the loop the
            # provider needs them back exactly as sent, and plain dicts keep
            # conversation_history JSON-serializable across turns.
            assistant_content = assistant_blocks(response)

            # Extract tool calls from response
            def read_tools():
                return self._execute_tools(
                    response.content, approval_callback, turn_id=turn_id, step=step,
                    action_failures=action_failures, retain_direct_result=review is not None, source_review=review, lookup=lookup,
                )

            tool_results, direct_response = await review.read_tools(read_tools) if review else await read_tools()

            if review:
                review.observe(response.content, tool_results)
                if review.mail_continuations:
                    await review.coverage.open_pages(self,review,list(review.mail_continuations.values()),turn_id)
                await review.coverage.open_project_entries(self, review, turn_id)
                step = len(review.coverage.rounds)

            # Check for direct response tools (e.g., get_tasks)
            # These tools return pre-formatted output that should be returned as-is
            if direct_response and not review:
                logger.info("Direct response from tool, skipping second LLM call")
                # Add assistant's tool use to history
                self.conversation_history.append(
                    {"role": "assistant", "content": assistant_content}
                )
                # Add the direct response as assistant message
                finance_history.check_before_disclosure()
                return direct_response

            # Add assistant's tool use to history
            self.conversation_history.append({"role": "assistant", "content": assistant_content})

            # Add tool results to history
            visible_results = review.navigation_results(response.content, tool_results) if review else tool_results
            self.conversation_history.append({"role": "user", "content": visible_results})
            if review and review.has_original() and not review.coverage.continuations and any(
                block.type == "tool_use" and block.name in {"read_email", "read_document", "read_company_project"}
                and (step >= 2 or any(block.input.get(k) for k in ("email_id", "path", "filename")))
                for block in response.content
            ):
                audit = await self._source_verdict(review, "", False, clock, turn_id)
                answer, guidance = review.evaluate(audit, "", False)
                if answer is not None:
                    return answer
                if review.wanted_families and (limit := review.recovery_limit()):
                    review.coverage_checks[-1]["decision"] = limit
                    return review.partial or (review.unresolved() + " " + review.question)
                if not audit or not review.follow_up or step >= ROUND_LIMIT:
                    return review.partial or (review.unresolved() + " " + review.question)
                return await review.coverage.recover(self, review, None, clock, turn_id, guidance)

            if direct_response and review:
                direct_draft = direct_response
                continue

            # Continue conversation with tool results (with current date/time)
            response = await self._create_message_within_budget(
                system_blocks=system_blocks,  # Same cached system prompt
                run_clock=clock,  # Same datetime line: one prefix per turn
                turn_id=turn_id,
                step=step, review=review, lookup=lookup,
            )
            try:
                u = response.usage
                self.last_usage = dict(u)
                logger.debug(
                    f"[chat turn={turn_id} step={step}] usage "
                    f"input={u.get('input_tokens', 0)} "
                    f"output={u.get('output_tokens', 0)} "
                    f"cache_read={u.get('cache_read_input_tokens', 0)} "
                    f"cache_create={u.get('cache_creation_input_tokens', 0)}"
                )
            except Exception:
                pass

    async def _recheck_partial_sources(self, review, unavailable=None):
        from zylch.services.preparation import RetrievalDeferred

        from .claim_scope import identity

        count = 0
        for name, params, digest in review.supporting_calls():
            result = await self._call_tool(name, params)
            wire = self._format_tool_result(result)
            if result.status != ToolStatus.SUCCESS or hashlib.sha256(wire.encode()).hexdigest() != digest:
                if unavailable is None:
                    raise RetrievalDeferred("A previously reviewed source changed or became inaccessible.")
                unavailable.add(identity((name, params, digest)))
            else:
                count += 1
        return count

    async def _source_verdict(self, review, draft, final, clock, turn_id):
        from .source_coverage import DISCOVERY, FAMILY

        used = {FAMILY.get(r["tool"]) for group in review.coverage.rounds for r in group}
        untried = [f for f, name in DISCOVERY.items() if name in self.tool_map and f not in used]
        remaining = review.discovery_seconds - (time.monotonic() - review.started)
        if not final and review.has_original() and untried and len(review.coverage.rounds) < ROUND_LIMIT - 1 and remaining > 10:
            review.audit_until = review.discovery_seconds - min(60, remaining / 3)
        try:
            return await self._assess_sources(review, draft, final, clock, turn_id)
        except SourceDeadline:
            if review.audit_until is None or time.monotonic() - review.started >= review.discovery_seconds:
                raise
            if review.source_scope is not None:
                untried = [f for f in untried if f in review.source_scope]
                if not untried:
                    raise
            review.wanted_families = untried
            review.coverage_checks.append({"decision": "time_reserved_for_untried_sources", "untried":untried})
            return json.dumps({"kind":"company","language":review.language,"claims":[],
                               "gaps":[review.question],"follow_up":"Check the relevant remaining sources."})
        finally:
            review.audit_until = None

    async def _assess_sources(self, review, draft, final, clock, turn_id):
        from . import answer_coverage, claim_scope

        async def initialize_requirements():
            fields = answer_coverage.inputs(review)
            requirements = await self._review_json(
                review, fields, answer_coverage.plan(await self._chain_model(review)), clock,
                "question_requirements"
            )
            answer_coverage.initialize(review, object_reply(requirements), fields["originals"])

        review.approved_claims.clear()
        can_open_originals = bool(review.coverage.candidates) and not review.recovery_limit()
        if not review.obligations and (
            review.has_source_text() or can_open_originals
            or (review.coverage.can_reformulate() and not review.recovery_limit())
        ):
            await initialize_requirements()
        if discovery := answer_coverage.preflight(review, self.tool_map):
            return json.dumps(discovery, ensure_ascii=False)
        if can_open_originals and not review.coverage.gap_selection_attempted:
            missing = {oid: review.discovery_hints.get(oid, row["target"]) for oid, row in review.obligations.items()
                       if answer_coverage.discovery_needed(review, oid)
                       and answer_coverage.eligible_families(review, row)}
            if missing:
                families = {f for oid in missing for f in answer_coverage.eligible_families(review, review.obligations[oid])}
                await review.coverage.select_originals(
                    self, review, None, clock, turn_id, families, missing, missing
                )
        review.assessments.clear()
        review.narrowed_gaps.clear()
        review.obligation_links.clear()
        if review.requires_compact():
            from . import compact_answer
            from .compact_sources import Originals

            review.compact_started = True
            originals = Originals(review)
            if not originals.documents:
                review.discard_previous_answer()
                review.stages.append({"stage": "compact_admission", "stop": "incomplete_context"})
                return json.dumps(answer_coverage.finish(review, {"kind":"company","language":review.language,
                    "claims":[],"gaps":[],"follow_up":""}, self.tool_map, final))
            else:
                review.audit_until = None
                async def compact_call(fields, policy, purpose):
                    return await self._review_json(review, fields, policy, clock, purpose)

                chain = await self._chain_model(review)
                from ..llm.openrouter_pricing import pinned

                async def decision_bound(stage, fields, policy=None):
                    cap, controls = self._compact_decision_controls(stage, fields, chain)
                    # Bound for the body the stage sends: the same model and the same endpoint pin.
                    with pinned(self._chain_endpoint(chain)):
                        return await asyncio.to_thread(self.client.message_cost_bound,
                            messages=[{"role":"user","content":json.dumps(fields,ensure_ascii=False)}],
                            system=policy or {"compact_select": compact_answer.SELECT, "compact_link": compact_answer.LINK}[stage],
                            run_clock=clock, max_tokens=cap,
                            model=chain, **controls, **self._source_policy(review))

                checked, coverage = await compact_answer.answer(review, originals, compact_call, self.client, decision_bound)
                claims = []
                for claim, links in checked:
                    if all(review._citation(ref) for ref in claim["support"]):
                        labels = []
                        for ref in claim["support"]:
                            source = review.reads[ref["id"]]
                            title = source.get("path") or (source.get("headers") or {}).get("subject") or ref["id"]
                            title = " ".join(str(title).split())[:256]
                            if source.get("revision") is not None:
                                title += f" (rev. {source['revision']})"
                            if title not in labels:
                                labels.append(title)
                        claim = {**claim,"text":claim["text"]+"\n"+" · ".join(labels)}
                        key = claim_scope.identity(claim)
                        review.approved_claims.add(key)
                        review.obligation_links[key] = links
                        claims.append(claim)
                for oid, result in coverage.items():
                    state = result["state"]
                    review.assessments[oid] = {"state":"answered" if state=="covered" else state,
                                               "reason":"Independent compact answer audit."}
                    if state == "partial":
                        gap = result["gap"]
                        review.narrowed_gaps[oid] = gap if gap and gap in review.obligations[oid]["phrase"] else None
                review.recheck_partial = bool(claims)
                audit = {"kind":"company","claims":claims,"language":review.language,"follow_up":"","gaps":[]}
                return json.dumps(answer_coverage.finish(review, audit, self.tool_map, final), ensure_ascii=False)
        superseded = set()
        excluded_links = {}
        if review.has_source_text():
            from . import localized_answer as local

            catalog = local.catalog(review)
            packet = local.fields(review, catalog)
            audited = {
                "kind": "company",
                "language": review.language,
                "claims": [],
                "gaps": [],
                "follow_up": "",
            }
            basis = claim_scope.identity(packet)
            if catalog.spans and basis not in review.localized_attempted:
                review.localized_attempted.add(basis)
                candidates = {}
                try:
                    for attempt in range(2):
                        until = review.audit_until
                        latest = min(review.final_seconds, until or review.final_seconds)
                        remaining = latest - (time.monotonic() - review.started)
                        previous = review.review_calls[-1]["duration_seconds"] if attempt else 0
                        retry_time = max(30 if candidates else 60, previous * 1.1 + (5 if candidates else 30))
                        if remaining < (retry_time if attempt else 12):
                            break
                        if attempt:
                            if (
                                review.scope_retried
                                or review.prior_selections
                                or review.review_calls[-1]["stop"] not in ("end_turn", "max_tokens")
                            ):
                                break
                            review.scope_retried = True
                        suffix = "\n" + local.RETRY if attempt else ""
                        if not candidates:
                            review.audit_until = latest - min(65, remaining * 0.4)
                            try:
                                raw = await self._review_json(
                                    review,
                                    packet,
                                    local.GENERATE + suffix,
                                    clock,
                                    "localized_generate",
                                )
                            finally:
                                review.audit_until = until
                            candidates = local.units(review, catalog, object_reply(raw))
                        prior = local.include_prior(review, catalog, candidates)
                        if candidates:
                            checked_catalog = local.assessment_catalog(catalog, candidates)
                            assessment = local.assessment_packet(review, checked_catalog, candidates, prior)
                            raw = await self._review_json(
                                review, assessment, local.ASSESS + suffix, clock, "localized_assess"
                            )
                            truncated = review.review_calls[-1]
                            left = latest - (time.monotonic() - review.started)
                            # Not again when the stage was already asked once more at its lower effort (`attempt`).
                            if (truncated["stop"] == "max_tokens" and not attempt and not review.scope_retried
                                    and "attempt" not in truncated
                                    and not review.prior_selections and left >= max(45, 1.1 * truncated["duration_seconds"] + 20)):
                                review.scope_retried = True
                                review.audit_until = latest - min(60, left * .4)
                                try:
                                    raw = await self._review_json(review, assessment, local.ASSESS + "\n" + local.RETRY, clock, "localized_assess")
                                except (SourceDeadline, DailyBudgetExceeded, LLMPromptTooLargeError) as error:
                                    review.stages.append({"stage": "localized_selection_retry", "stop": type(error).__name__})
                                finally:
                                    review.audit_until = until
                            response = object_reply(raw)
                            from . import unit_entailment

                            async def evaluate(unit):
                                return await self._review_json(review, unit, unit_entailment.POLICY, clock, "unit_entailment")

                            async def check_coverage(fields):
                                return await self._review_json(review, fields, unit_entailment.COVERAGE_POLICY, clock, "narrowed_coverage")

                            async def select_verified(fields):
                                from . import unit_recovery
                                return await self._review_json(review, fields, unit_recovery.POLICY, clock, "verified_selection")

                            selected_call = review.review_calls[-1]
                            checked = await unit_entailment.verify(review, checked_catalog, candidates, assessment, response, evaluate, check_coverage, select_verified, prior=prior, excluded_links=excluded_links)
                            previous_decisions = len(review.scope_decisions)
                            audited["claims"] = local.publish(
                                review, checked_catalog, candidates, response, checked, prior, superseded
                            )
                            selected_call["accepted_units"] = len(audited["claims"])
                            if audited["claims"] or (len(review.scope_decisions)>previous_decisions and review.scope_decisions[-1]["decision_complete"]):
                                break
                except (SourceDeadline, DailyBudgetExceeded, LLMPromptTooLargeError) as error:
                    review.review_calls.append(
                        {"purpose": "localized_admission", "stop": type(error).__name__}
                    )
                audited["language"] = review.language
        else:
            text = await self._review_message(
                review, review.request(draft, final), REVIEW_POLICY, clock
            )
            verdict = object_reply(text)
            if verdict.get("kind") != "company":
                return text
            if not review.obligations:
                await initialize_requirements()
            audited = {**verdict, "claims": []}
        for previous, links in review.prior_selections:
            previous_key = claim_scope.identity(previous)
            if previous_key in superseded:
                continue
            unresolved = []
            for oid in links:
                if oid in excluded_links.get(previous_key, ()):
                    continue
                assessment = review.assessments.get(oid, {})
                if not assessment.get("withdrawn") and (
                    assessment.get("state") in (None, "missing")
                    or assessment.get("invalid_companion")
                ):
                    unresolved.append(oid)
            if unresolved and all(review._citation(ref) for ref in previous["support"]):
                key = claim_scope.identity(previous)
                if key not in review.approved_claims:
                    audited["claims"].append(previous)
                review.approved_claims.add(key)
                for oid in unresolved:
                    if oid in review.assessments:
                        review.assessments[oid]["state"] = "partial"
                review.obligation_links.setdefault(key, []).extend(unresolved)
                review.recheck_partial = True
        earlier_sources = {
            r["id"] for claim, _ in review.prior_selections for r in claim["support"]
        }
        if any(
            ref["id"] in earlier_sources for claim in audited["claims"] for ref in claim["support"]
        ):
            review.recheck_partial = True
        for oid in {o for links in review.obligation_links.values() for o in links}:
            review.assessments.setdefault(
                oid,
                {
                    "state": "partial",
                    "reason": "Previously approved source; subsequent assessment incomplete.",
                },
            )
        return json.dumps(
            answer_coverage.finish(review, audited, self.tool_map, final), ensure_ascii=False
        )

    def _entailment_controls(self, model):
        from ..llm.k3_reasoning import MODEL as K3
        from . import unit_entailment
        controls = {"output_config":{"format":unit_entailment.output_format()}}
        if model == K3:
            controls["thinking"] = {"type":"adaptive"}
            controls["output_config"]["effort"] = "max"
        return min(self.max_tokens,unit_entailment.CAP), controls

    def _compact_decision_controls(self, stage, fields, model):
        from ..llm.k3_reasoning import MODEL as K3
        from . import compact_answer

        controls = {"output_config":{"format":compact_answer.schema(stage, fields)}}
        if model == K3:
            controls["thinking"] = {"type":"adaptive"}
            controls["output_config"]["effort"] = "low"
        return self._stage_reasoning(stage, compact_answer.decision_cap(stage,fields), controls, model)

    def _stage_reasoning(self, stage, cap, controls, model, repeat=False):
        """The stage's cap and request fields: its per-stage reasoning control on a reasoning chain model
        (`stage_reasoning.py`), else as given."""
        from . import stage_reasoning

        output_format = (controls.get("output_config") or {}).get("format")
        if stage not in stage_reasoning.CAPS or output_format is None or not stage_reasoning.applies(
                model, self.client.transport):
            return cap, controls
        return stage_reasoning.controls(stage, output_format, cap=cap, repeat=repeat)

    async def _chain_model(self, review):
        """The model of every review stage of this turn after the discovery tool loop, resolved once per turn.

        The tool loop runs the client's model, the profile's CHAT model. The later stages run the model
        `model_policy.chain_model` names on the client's own provider: Sonnet 5.5 where the table in force
        picks it for CHAT there, else the client's model. Each request names its model, so its shape, its
        reservation and its settlement follow it."""
        if review.chain_model is None:
            from ..llm.model_policy import TRANSPORT_PROVIDERS, chain_model

            chat = self.client.model
            provider = TRANSPORT_PROVIDERS.get(self.client.transport)
            review.chain_model = await asyncio.to_thread(chain_model, chat, provider) if provider else chat
            if review.chain_model != chat:
                logger.info(f"[chat] answer chain model={review.chain_model} tool-loop model={chat}")
        return review.chain_model

    def _chain_endpoint(self, model):
        """The OpenRouter endpoint a review request for `model` is pinned to, or None.

        The stages after the discovery tool loop send source content: on OpenRouter an Anthropic model is served
        by Anthropic's own endpoint alone, with no fallback (`openrouter_pricing.chain_endpoint`)."""
        from ..llm.openrouter_pricing import chain_endpoint

        return chain_endpoint(model) if self.client.transport == "openrouter" else None

    def _served_endpoint(self, model, pin, response):
        """The receipt's record of the endpoint that served a review request.

        The endpoint OpenRouter reports when it reports one; else the only endpoint the request could reach: its
        pin, K3's adapter endpoint, or Anthropic's own API on the direct transport. Nothing when none is known."""
        from ..llm.k3_reasoning import ENDPOINT as K3_ENDPOINT, MODEL as K3

        reported = getattr(response, "served_by", None)
        if reported:
            return {"endpoint": reported, "endpoint_source": "reported"}
        if pin:
            return {"endpoint": pin, "endpoint_source": "pinned"}
        if self.client.transport == "openrouter" and model == K3:
            return {"endpoint": K3_ENDPOINT, "endpoint_source": "pinned"}
        if self.client.transport == "direct":
            return {"endpoint": "anthropic", "endpoint_source": "direct"}
        return {}

    async def _review_json(self, review, fields, instruction, clock, purpose):
        messages = [{"role": "user", "content": json.dumps(fields, ensure_ascii=False)}]
        return await self._review_message(review, messages, instruction, clock, purpose)

    async def _review_message(self, review, messages, policy, clock, purpose="answer"):
        check_prompt_budget(system=policy, messages=messages, tools=[])
        guard = self._source_policy(review)
        from ..llm.k3_reasoning import MODEL as K3

        # The stage's own model: K3's reasoning controls and enrolled formats apply only when it is K3.
        model = await self._chain_model(review)
        controls = {}
        if model == K3:
            controls = {"thinking": {"type": "adaptive"}, "output_config": {"effort": "max"}}
        answer = purpose == "answer"
        cap = min(self.max_tokens, 4096 if answer else 2048)
        if purpose == "source_access":
            from .answer_coverage import ACCESS_CAP
            from ..llm.k3_source_audit import access_format
            cap = min(cap, ACCESS_CAP)
            controls.setdefault("output_config", {})["format"] = access_format()
            if model == K3:
                controls["output_config"]["effort"]="low"
        if purpose == "question_requirements" and model == K3:
            from ..llm.k3_source_audit import requirements_format
            from .answer_coverage import PLAN_CAP

            cap = min(cap, PLAN_CAP)
            controls["output_config"] = {"effort":"low","format":requirements_format()}
        localized = purpose in ("localized_generate","localized_assess")
        if localized:
            from . import localized_answer as local
            from ..llm.k3_source_audit import localized_format
            cap = min(self.max_tokens, local.GEN_CAP if purpose=="localized_generate" else local.CHECK_CAP)
            if purpose=="localized_assess" or model == K3:
                form=localized_format(purpose, json.loads(messages[0]["content"]))
                controls["output_config"] = {"format":form}
                if model == K3:
                    controls["output_config"]["effort"]="low"
        from . import compact_answer
        compact = purpose in ("compact_write", "compact_audit", "compact_proof", "compact_repair", "compact_ground", "compact_select", "compact_link")
        check = {"check": "status" if policy == compact_answer.STATUS else "grounding"} if purpose == "compact_ground" else {}
        if purpose in ("compact_ground", "compact_select", "compact_link"):
            cap, controls = self._compact_decision_controls(purpose, json.loads(messages[0]["content"]), model)
        elif compact:
            cap = compact_answer.CAP
            controls.setdefault("output_config", {})["format"] = compact_answer.schema(
                purpose, json.loads(messages[0]["content"])
            )
            if purpose != "compact_write" and model == K3:
                controls["output_config"]["effort"] = "low"
        entailment = purpose in ("unit_entailment", "narrowed_coverage","verified_selection")
        if purpose=="unit_entailment":
            cap, controls = self._entailment_controls(model)
        elif entailment:
            from . import unit_entailment
            cap = min(self.max_tokens, unit_entailment.CAP)
            format_ = (unit_entailment.coverage_format(json.loads(messages[0]["content"])["approved_coverage"])
                       if purpose == "narrowed_coverage" else unit_entailment.output_format())
            if purpose=="verified_selection":
                from . import unit_recovery
                format_=unit_recovery.output_format(json.loads(messages[0]["content"]))
            controls.setdefault("output_config", {})["format"] = format_
        final = answer or localized or compact or entailment or purpose == "question_requirements"
        from ..llm.openrouter_pricing import pinned

        pin = self._chain_endpoint(model)
        from . import stage_reasoning

        # A formatted stage on a reasoning chain model names its reasoning and its cap (`stage_reasoning.py`).
        reasoned = (purpose in stage_reasoning.REPEATED and "format" in (controls.get("output_config") or {})
                    and stage_reasoning.applies(model, self.client.transport))
        cap, controls = self._stage_reasoning(purpose, cap, controls, model)
        # This stage's own deadline: a request issued beside it may set the shared one while it runs.
        own_until = review.audit_until
        # A reply that reaches its cap, or is empty, is not a decision: these stages are asked once more when
        # the time left before their deadline covers another reply as long as the first. A formatted stage on a
        # reasoning chain model is asked once more only when it stopped at its cap, at the lower effort and the
        # larger cap of `stage_reasoning`.
        for attempt in (0, 1):
            started = time.monotonic()
            try:
                with pinned(pin):
                    response = await review.dispatch(lambda: self.client.create_message(
                        messages=messages, system=policy, max_tokens=cap, run_clock=clock,
                        model=model, **guard, **controls,
                    ), purpose, final=final, input_bytes=len(messages[0]["content"].encode()))
            except (SourceDeadline, DailyBudgetExceeded, LLMPromptTooLargeError):
                if not attempt:
                    raise
                # Asked again and refused or out of time: the stage keeps the fallback of an unusable reply.
                return ""
            except Exception as error:
                # A provider's refusal of the stage ends the chain in an abstention; every other failure, the
                # budget fail-safes that keep a reservation included, propagates as before.
                from ..llm.client import provider_rejection

                rejection = provider_rejection(error)
                if rejection is None:
                    raise
                review.reject(purpose, rejection, model=model, **check, **({"endpoint_pin": pin} if pin else {}))
                raise ProviderRejected(purpose, rejection) from error
            finished = time.monotonic()
            earlier = RECORD_AFTER.get()
            if earlier is not None:
                await earlier()
            self.last_usage = dict(response.usage)
            text = "".join(b.text for b in response.content if hasattr(b, "text"))
            if (localized or compact or entailment) and response.stop_reason != "end_turn":
                text = ""
            review.record_check(messages[0]["content"], text, self.last_usage, purpose, response.stop_reason, started)
            review.review_calls[-1].update(model=model, **check, **({"endpoint_pin": pin} if pin else {}),
                                           **self._served_endpoint(model, pin, response))
            if earlier is not None:
                review.review_calls[-1]["duration_seconds"] = round(finished - started, 3)
            record = review.review_calls[-1]
            # Every stage receipt: its stop, its output tokens, and what the reply spent reasoning where the
            # provider says so (the reasoning tokens it reports, its reasoning blocks and their returned text).
            sent = getattr(response, "sent_reasoning", None) or {}
            record.update(output_tokens=self.last_usage.get("output_tokens"), thinking=sent.get("thinking"),
                          **(getattr(response, "reasoning_receipt", None) or {}))
            if attempt:
                record["attempt"] = attempt + 1
            if localized or compact or entailment:
                record.update(getattr(response, "visible_transport_receipt", {}) or {})
                k3_effort = ("max" if entailment or purpose == "compact_write" else "low") if model == K3 else None
                record.update(effort=k3_effort or sent.get("effort") or "provider_default",
                              settled_micro_usd=getattr(response, "settled_micro_usd", None), output_cap=cap, visible_chars=len(text),
                              remaining_seconds=round(max(0, review.final_seconds - (time.monotonic() - review.started)), 3))
                reasoning = getattr(response, "reported_reasoning_tokens", None)
                if reasoning is not None:
                    record["reasoning_tokens"] = reasoning
            elif sent.get("effort"):
                record.update(effort=sent["effort"], output_cap=sent.get("max_tokens"))
            limit = review.final_seconds if final else review.discovery_seconds
            if reasoned:
                if attempt or response.stop_reason != "max_tokens":
                    break
                # Stopped at its cap: the reply carries no usable decision. Its hold settled when it returned
                # (`LLMClient.create_message_sync`), or was found settled; the repeat reserves its own.
                settled = getattr(response, "settled_micro_usd", None)
                record["hold"] = "settled" if settled is not None else "found_settled"
                left = min(limit, own_until if own_until is not None else limit) - (time.monotonic() - review.started)
                if left < finished - started:
                    review.stages.append({"stage": purpose, "stop": "not_asked_again_deadline"})
                    break
                record["asked_again"] = "output_cap"
                cap, controls = self._stage_reasoning(purpose, cap, controls, model, repeat=True)
                review.audit_until = own_until
                continue
            if purpose not in ASKED_AGAIN or attempt or (response.stop_reason != "max_tokens" and text.strip()):
                break
            left = min(limit, review.audit_until if review.audit_until is not None else limit) - (time.monotonic() - review.started)
            if left < finished - started:
                review.stages.append({"stage": purpose, "stop": "not_asked_again_deadline"})
                break
        return text if response.stop_reason == "end_turn" else ""

    def _source_policy(self, review):
        source_tool = self.tool_map.get("read_company_project")
        if review is None and source_tool is None:
            return {}

        def check():
            if review:
                review.check_session()
            if source_tool:
                source_tool.check_disclosure()

        return {"before_source_disclosure": check}

    async def _create_message_within_budget(
        self,
        *,
        system_blocks: List[Dict[str, Any]],
        run_clock: RunClock,
        turn_id: str,
        step: int,
        review=None,
        lookup: Optional[MemoryLookup] = None,
    ) -> Any:
        """Assemble the wire prompt, refuse it if over budget, else send it.

        Every dispatch goes through here, so the check covers the first
        call and each tool-loop iteration — the iteration that appends tool
        results is the one that grows. A refused prompt raises
        `LLMPromptTooLargeError` with the numbers; nothing is sent.
        """
        finance_history.check_before_disclosure()
        messages = with_history_cache(self.conversation_history)
        tools = self._get_tool_schemas()
        if lookup and lookup.exhausted:
            tools = [schema for tool in tools if (schema := lookup.originals_only(tool)) is not None]
        if review and review.explicit_scope:
            tools = [tool for tool in tools if review.permits_source(tool["name"])]
        try:
            if self.unlimited_voice:
                from .budget import estimate_tokens

                estimated = estimate_tokens(system_blocks, tools, messages)
            else:
                estimated = check_prompt_budget(
                    system=system_blocks, tools=tools, messages=messages
                )
        except LLMPromptTooLargeError as e:
            logger.error(f"[chat turn={turn_id} step={step}] prompt refused before dispatch: {e}")
            raise
        logger.debug(
            f"[chat turn={turn_id} step={step}] prompt estimate={estimated} tokens"
            f" budget={PROMPT_TOKEN_BUDGET}"
        )
        source_policy = self._source_policy(review)

        def generate():
            return self.client.create_message(
                messages=messages,
                system=system_blocks,
                tools=tools,
                max_tokens=self.max_tokens,
                run_clock=run_clock,
                **source_policy,
            )

        if review:
            size = len(json.dumps([system_blocks, tools, messages], ensure_ascii=False).encode())
            return await review.dispatch(generate, "discovery", input_bytes=size)
        return await generate()

    # Tools that return pre-formatted output and should bypass the second LLM call
    DIRECT_RESPONSE_TOOLS = {"get_tasks"}

    async def _execute_tools(
        self,
        content: List[Any],
        approval_callback: Optional[ApprovalCallback] = None,
        turn_id: Optional[str] = None,
        step: int = 0,
        *,
        action_failures: Optional[List[Dict[str, str]]] = None,
        retain_direct_result: bool = False,
        source_review=None,
        lookup: Optional[MemoryLookup] = None,
    ) -> tuple[List[Dict[str, Any]], str | None]:
        """Execute tool calls from response.

        Args:
            content: Response content blocks
            approval_callback: Optional approval gate
            turn_id: Chat-turn id used for log correlation
            step: Current tool-loop iteration (1-based)

        Returns:
            Tuple of (tool_results for Anthropic API, direct_response if applicable)
            If direct_response is not None, skip the second LLM call and return it directly.
        """
        results = []
        direct_response = None
        tid = turn_id or get_turn_id()
        tool_result = None

        for block_index, block in enumerate(content):
            if block.type == "tool_use":
                tool_name = block.name
                if lookup and tool_name == "search_local_memory" and lookup.refuses(block.input or {}):
                    results.append({
                        "type": "tool_result", "tool_use_id": block.id,
                        "content": "Local memory queries exhausted. Choose another action or answer.",
                        "is_error": True,
                    })
                    continue
                if source_review is not None and not source_review.permits_source(tool_name):
                    results.append({"type": "tool_result", "tool_use_id": block.id,
                                    "content": "This tool is outside the permitted sources for this question."})
                    continue
                tool_input = block.input
                try:
                    input_keys = list((tool_input or {}).keys())
                except Exception:
                    input_keys = []

                from ..services.request_policy import is_read_only

                source_private = is_read_only() and tool_name in {
                    "search_local_memory", "search_local_emails", "read_email", "read_document",
                }
                log_payload = (
                    not source_private and
                    self.customer_service_instructions is None
                    and not finance_history.is_managed()
                    and tool_name not in _PROJECT_READ_TOOLS
                )
                logger.info(
                    f"[chat turn={tid} step={step}] tool={tool_name}"
                    f" input_keys={input_keys} status=executing"
                )
                if log_payload:
                    logger.debug(
                        f"[chat turn={tid} step={step}] tool={tool_name}"
                        f" full_input={tool_input}"
                    )

                # Origin policy wins before an approval request. A previous
                # approval, or a client willing to approve now, cannot widen a
                # read-only turn.
                from ..services.request_policy import ReadOnlyViolation, assert_tool_allowed

                try:
                    assert_tool_allowed(tool_name)
                except ReadOnlyViolation as exc:
                    results.append(
                        {
                            "type": "tool_result",
                            "tool_use_id": block.id,
                            "content": str(exc),
                        }
                    )
                    continue

                # Approval gate for destructive tools.
                #
                # The condition is on the TOOL, not on whether a gate happens
                # to be wired: `approval_callback is not None and ...` meant a
                # caller that supplied no gate got every approval-listed tool
                # executed without one, which is the opposite of what a gate is
                # for. No callback means there is nobody to ask, and nobody to
                # ask means refuse.
                if tool_name in APPROVAL_TOOLS:
                    if approval_callback is None:
                        logger.warning(
                            f"[chat turn={tid} step={step}] tool={tool_name}"
                            " status=refused reason=no_approval_channel"
                        )
                        results.append(
                            {
                                "type": "tool_result",
                                "tool_use_id": block.id,
                                "content": (
                                    f"{tool_name} needs approval and this client offers"
                                    " no approval channel, so it was not run. Tell the"
                                    " user to complete the action from a surface that"
                                    " can confirm it."
                                ),
                            }
                        )
                        continue
                    approved = False
                    edited_input: Optional[Dict[str, Any]] = None
                    # The card shows/edits the tool's `approval_input`, not
                    # the raw model input. For most tools these are equal;
                    # for reference-style tools (send_draft carries only a
                    # draft_id) the override hydrates the editable content
                    # (To / Subject / Body) so the widget has something to
                    # edit. `execute` accepts the hydrated fields back.
                    gate_tool = self.tool_map.get(tool_name)
                    if gate_tool is not None:
                        card_input = gate_tool.approval_input(dict(tool_input or {}))
                    else:
                        card_input = dict(tool_input or {})
                    approval_baseline = dict(card_input)
                    try:
                        decision = await approval_callback(block.id, tool_name, card_input)
                        # New shape: (approved, edited_input). Tolerate a
                        # bare bool for any older callback.
                        if isinstance(decision, tuple):
                            approved = bool(decision[0])
                            edited_input = decision[1] if len(decision) > 1 else None
                        else:
                            approved = bool(decision)
                    except Exception as e:
                        logger.warning(
                            f"[approval] callback raised for tool={tool_name}: {e}; treating as declined"
                        )
                        approved = False
                    try:
                        input_keys = list((tool_input or {}).keys())
                    except Exception:
                        input_keys = []
                    logger.debug(
                        f"[approval] tool={tool_name} approved={approved} keys={input_keys}"
                    )
                    if not approved:
                        results.append(
                            {
                                "type": "tool_result",
                                "tool_use_id": block.id,
                                "content": "User declined this action.",
                            }
                        )
                        continue
                    # The user may have edited the draft in the approval
                    # card (corrected recipient / body). Swap the edited
                    # input in before the tool runs.
                    if tool_name == "send_draft":
                        # Hydrated fields are a preview. Only deliberate card changes
                        # override the current saved mailbox content at dispatch.
                        from ..services.approval_gate import draft_updates_from_card
                        updates = draft_updates_from_card(edited_input, original=approval_baseline)
                        aliases = {"to_addresses": "to", "cc_addresses": "cc", "bcc_addresses": "bcc"}
                        tool_input = {"draft_id": approval_baseline.get("draft_id"),
                                      **{aliases.get(key, key): value for key, value in updates.items()}}
                    elif isinstance(edited_input, dict) and edited_input:
                        logger.info(
                            f"[approval] tool={tool_name} using edited input "
                            f"keys={list(edited_input.keys())}"
                        )
                        tool_input = edited_input

                # Execute tool
                finance_history.check_before_disclosure()
                tool_result = await self._call_tool(tool_name, tool_input)
                if (
                    action_failures is not None
                    and len(action_failures) < 16
                    and tool_name in {"create_draft", "update_draft", "send_draft"}
                    and tool_result.status == ToolStatus.ERROR
                ):
                    attempt = f"{tid}:{step}:{block_index}:{block.id}"
                    action_failures.append({
                        "tool": tool_name,
                        "attempt_id": "attempt_" + hashlib.sha256(attempt.encode()).hexdigest()[:16],
                        "failure_kind": "tool_error",
                        "delivery_certainty": "unknown",
                    })
                finance_history.check_before_disclosure()
                if finance_history.is_managed():
                    tool_event(
                        logger,
                        name=tool_name,
                        status=tool_result.status.value,
                        step=step,
                        count=1,
                        registered=tool_name in self.tool_map,
                    )

                # Log tool result details for debugging
                logger.info(
                    f"[chat turn={tid} step={step}] tool={tool_name}"
                    f" input_keys={input_keys} status={tool_result.status.value}"
                )
                if tool_result.message and not source_private and not finance_history.is_managed():
                    logger.info(
                        f"[chat turn={tid} step={step}] tool={tool_name}"
                        f" message={tool_result.message}"
                    )
                    # Special logging for freshness check
                    if "fresh contact" in tool_result.message.lower():
                        logger.warning(
                            f"[chat turn={tid} step={step}] FRESH CONTACT DETECTED"
                            " — agent should NOT call Gmail/web search!"
                        )

                # Check if this is a direct response tool (bypass second LLM call)
                if (
                    tool_name in self.DIRECT_RESPONSE_TOOLS
                    and tool_result.status == ToolStatus.SUCCESS
                ):
                    logger.info(
                        f"Tool {tool_name} is a direct response tool - will skip second LLM call"
                    )
                    direct_response = tool_result.message
                    if not retain_direct_result:
                        continue

                # Format result for Anthropic, within the per-result budget.
                formatted_result = self._format_tool_result(tool_result)
                cut = None
                if not self.unlimited_voice:
                    formatted_result, cut = bound_tool_result(tool_name, formatted_result)
                if cut:
                    logger.warning(
                        f"[chat turn={tid} step={step}] tool={tool_name} result truncated:"
                        f" {cut['original_chars']} chars -> {cut['shown_chars']}"
                        f" (budget {TOOL_RESULT_MAX_CHARS})"
                    )
                    self.last_truncations.append(cut)
                if log_payload:
                    logger.debug(f"Formatted tool result sent to agent:\n{formatted_result}")

                results.append(
                    {"type": "tool_result", "tool_use_id": block.id, "content": formatted_result}
                )

        if lookup:
            lookup.observe([block for block in content if block.type == "tool_use"], tool_result)
        return results, direct_response

    async def _call_tool(self, name: str, input_data: Dict[str, Any]) -> ToolResult:
        """Call a registered tool.

        Args:
            name: Tool name
            input_data: Tool input parameters

        Returns:
            Tool execution result
        """
        from ..services.request_policy import ReadOnlyViolation, assert_tool_allowed

        try:
            assert_tool_allowed(name)
        except ReadOnlyViolation as exc:
            logger.warning(f"[tools] tool={name} status=refused reason=read_only_origin")
            return ToolResult(status=ToolStatus.ERROR, data=None, error=str(exc))

        finance_history.check_before_disclosure()
        if name.startswith("qonto_"):
            finance_history.require_managed()
        if name not in self.tool_map:
            return ToolResult(status=ToolStatus.ERROR, data=None, error=f"Unknown tool: {name}")

        tool = self.tool_map[name]

        try:
            if name in _BLOCKING_TOOLS:
                result = await self._execute_off_loop(tool, input_data)
            else:
                # Stays on the loop, where a cancellation reaches it.
                result = await tool.execute(**input_data)
            return result
        except finance_history.HistoryAuthorizationError:
            raise
        except Exception as e:
            finance_history.check_before_disclosure()
            if finance_history.is_managed():
                logger.error("Finance tool failed")
                return ToolResult(status=ToolStatus.ERROR, data=None, error="Tool execution failed")
            logger.error(f"Tool execution failed: {name} - {e}")
            return ToolResult(status=ToolStatus.ERROR, data=None, error=str(e))

    async def _execute_off_loop(self, tool: Tool, input_data: Dict[str, Any]) -> ToolResult:
        """Run a blocking tool's coroutine in the worker pool.

        Only tools in `_BLOCKING_TOOLS` come here: their work would
        otherwise freeze the event loop, and they have no `await` for a
        cancellation to land on anyway.

        Cancelling the caller returns immediately, and a thread that has
        already started keeps running — which at least keeps a tool's
        side effect and its bookkeeping on the same side of the
        interruption. A tool that has NOT started does not start: the
        executor future is cancellable while the work item is queued, and
        the flag below closes the sliver between "the worker picked the
        item up" and "the tool body began".

        The turn's context is carried across explicitly: a worker thread
        starts with an empty one, which would lose the turn id tools put
        in their log lines and the call-site tag LLM spend is attributed
        by. Each call copies its own context, so two concurrent turns
        never enter the same one.

        Args:
            tool: The tool to run.
            input_data: Keyword arguments for `tool.execute`.

        Returns:
            Whatever `tool.execute` returns.
        """
        loop = asyncio.get_running_loop()
        ctx = contextvars.copy_context()
        cancelled = threading.Event()

        def _runner() -> ToolResult:
            if cancelled.is_set():
                return ToolResult(
                    status=ToolStatus.ERROR,
                    data=None,
                    error=f"{tool.name} was not run - the turn was cancelled first",
                )
            return ctx.run(lambda: asyncio.run(tool.execute(**input_data)))

        try:
            return await loop.run_in_executor(get_tool_executor(), _runner)
        except asyncio.CancelledError:
            cancelled.set()
            logger.info(f"[tools] turn cancelled during blocking tool={tool.name}")
            raise

    def _format_tool_result(self, result: ToolResult) -> str:
        """Format tool result for Anthropic.

        Args:
            result: Tool execution result

        Returns:
            Formatted string for Anthropic
        """
        import json

        formatted = {
            "status": result.status.value,
            "data": result.data,
        }

        if result.message:
            formatted["message"] = result.message
        if result.error:
            formatted["error"] = result.error

        # Keep every value while avoiding JSON whitespace and ASCII expansion
        # in the next request. Escape lone surrogates as JSON escapes so the
        # resulting text remains valid UTF-8 without replacing evidence.
        return (
            json.dumps(formatted, ensure_ascii=False, separators=(",", ":"), default=str)
            .encode("utf-8", errors="backslashreplace")
            .decode("utf-8")
        )

    def clear_history(self) -> None:
        """Clear conversation history."""
        self.conversation_history = []
        logger.info("Cleared conversation history")

    def set_history(self, history: List[Dict[str, Any]]) -> None:
        """Restore conversation history from previous session.

        Args:
            history: List of conversation turns in Anthropic format:
                [{"role": "user", "content": "..."}, {"role": "assistant", "content": "..."}]
        """
        self.conversation_history = history.copy()
        logger.info(f"Restored conversation history with {len(history)} messages")

    def get_history(self) -> List[Dict[str, Any]]:
        """Get conversation history.

        Returns:
            List of conversation turns
        """
        return self.conversation_history.copy()
