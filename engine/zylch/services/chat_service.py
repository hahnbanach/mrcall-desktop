"""Chat service - business logic for conversational AI interactions."""

from typing import Awaitable, Callable, Dict, Any, Optional, List
from zylch.qonto.task_access import ordinary_tasks

import logging
import shlex
import time

from zylch.llm.exceptions import (
    LLMAuthenticationError,
    LLMRateLimitError,
    LLMConnectionError,
    LLMPromptTooLargeError,
)

from zylch.tools import ToolFactory, ToolConfig
from zylch.assistant.core import ZylchAIAgent
from zylch.assistant.turn_context import set_turn_observation
from zylch.config import settings
from zylch.services.approval_gate import gate_slash_command
from zylch.services.request_policy import (
    command_effect,
    is_read_only,
    natural_mutation_effect,
    refusal_text as read_only_refusal_text,
)
from sqlalchemy import Text as SAText, cast as sa_cast
from zylch.storage import Storage
from zylch.storage.database import get_session
from zylch.storage.models import TaskItem

logger = logging.getLogger(__name__)

# Fire-and-forget background tasks (the auto-sync job). Held here so the
# event loop keeps a strong reference — without one asyncio may garbage
# collect the task mid-run. Same pattern as `rpc.methods._bg_tasks`.
_bg_tasks: set = set()


class ChatService:
    """Service for managing conversational AI interactions.

    Uses ToolFactory to initialize agent with all tools, removing
    dependency on CLI layer.

    Also manages task mode routing - when a user enters task mode via
    /tasks open <ID>, messages are routed to TaskOrchestratorAgent instead
    of ZylchAIAgent.
    """

    # Track users who already got auto-sync this session to avoid
    # re-triggering on every message.
    _auto_sync_triggered: set = set()

    def __init__(self):
        """Initialize chat service.

        The service uses lazy initialization - the agent is only created
        when the first message is processed.
        """
        self.agent = None  # Lazy initialization
        self._initialized = False
        self.storage = Storage.get_instance()
        self._command_matcher = None  # Lazy init for semantic command matching
        self._task_orchestrator = None  # Lazy init for task mode

    async def _initialize_agent(self, owner_id: str = None):
        """Initialize the agent with all tools (lazy initialization).

        Uses ToolFactory to create tools, removing CLI dependency.
        Fetches BYOK credentials (Anthropic, Pipedrive, etc.) from Supabase.

        Args:
            owner_id: Owner ID for loading per-user credentials

        Raises:
            ValueError: If Anthropic API key is not configured for the user
        """
        if self._initialized:
            return

        logger.info("Initializing Zylch AI agent for API service...")

        # Create tool configuration with BYOK credentials from Supabase
        if owner_id:
            config = ToolConfig.from_settings_with_owner(owner_id, storage=self.storage)
        else:
            config = ToolConfig.from_settings()

        # Verify an LLM transport is available — either a BYOK
        # Anthropic key in .env or a live Firebase session for credits.
        from zylch.llm import llm_available

        if not llm_available():
            raise ValueError(
                "No LLM configured. Set ANTHROPIC_API_KEY in the profile "
                ".env, or sign in with Firebase to use MrCall credits."
            )

        # Create all tools using factory (returns tuple: tools, session_state)
        tools, session_state = await ToolFactory.create_all_tools(config, current_business_id=None)
        if is_read_only():
            from zylch.qonto import history as finance_history
            from zylch.services.task_assignment_draft_policy import current
            from zylch.tools.project_tools import project_read_tools

            if not finance_history.is_managed() and current() is None:
                tools.extend(project_read_tools(owner_id))
        logger.info(f"Created {len(tools)} tools")

        # Create model selector
        model_selector = ToolFactory.create_model_selector(config)

        # Initialize agent — picks transport via `make_llm_client()`.
        self.agent = ZylchAIAgent(
            tools=tools,
            model_selector=model_selector,
        )

        self._initialized = True
        logger.info(f"Agent initialized with {len(tools)} tools")

    def _get_command_matcher(self):
        """Lazy initialize semantic command matcher."""
        if self._command_matcher is None:
            from zylch.services.command_matcher import SemanticCommandMatcher

            self._command_matcher = SemanticCommandMatcher()
        return self._command_matcher

    def _match_semantic_command(self, user_message: str) -> Optional[str]:
        """Match user message to command semantically.

        Uses sentence embeddings to find if the user's natural language
        matches any registered command triggers.

        Args:
            user_message: The user's message

        Returns:
            Matched command (e.g., "/sync") or None if no match
        """
        # Skip if already a slash command
        if user_message.strip().startswith("/"):
            return None

        try:
            logger.debug(f"[SemanticMatch] Attempting to match: '{user_message}'")
            matcher = self._get_command_matcher()
            if matcher is None:
                logger.warning("[SemanticMatch] Matcher is None")
                return None
            result = matcher.match(user_message)
            if result:
                logger.info(f"[SemanticMatch] Matched: '{user_message}' → '{result}'")
            else:
                logger.debug(f"[SemanticMatch] No match for: '{user_message}'")
            return result
        except Exception as e:
            logger.error(f"[SemanticMatch] Error matching command: {e}", exc_info=True)
            return None

    async def process_message(
        self,
        user_message: str,
        user_id: str,
        conversation_history: Optional[List[Dict[str, str]]] = None,
        session_id: Optional[str] = None,
        context: Optional[Dict[str, Any]] = None,
        approval_callback: Optional[Callable[[str, str, Dict[str, Any]], Awaitable[bool]]] = None,
    ) -> Dict[str, Any]:
        """Process a chat message through the Zylch AI agent.

        Args:
            user_message: User's message text
            user_id: User identifier
            conversation_history: Previous messages in OpenAI format:
                [{"role": "user", "content": "..."}, {"role": "assistant", "content": "..."}]
            session_id: Optional session identifier for tracking
            context: Optional additional context (e.g., current_business_id)

        Returns:
            {
                "response": "Agent's text response",
                "tool_calls": [],  # Optional: tools that were used
                "metadata": {
                    "execution_time_ms": float,
                    "tools_available": int
                },
                "session_id": str  # Echo back session_id if provided
            }
        """
        from zylch.qonto import history as finance_history
        from zylch.services.task_assignment_draft_policy import current, process_chat

        action_failures: List[Dict[str, str]] = []
        if current() is not None:
            result = await process_chat(self, user_message, user_id, conversation_history,
                                        session_id, approval_callback, action_failures=action_failures)
            return self._with_action_failures(result, action_failures)
        if finance_history.is_managed():
            from zylch.qonto.chat import process

            logger.info("Managed finance turn received")
            return await process(
                self,
                user_message,
                user_id,
                conversation_history,
                session_id,
                context,
                approval_callback,
            )
        start_time = time.time()
        logger.info(f"process_message: user_message={repr(user_message)}, user_id={user_id}")
        # The human's words, before anything in this method rewrites them: the
        # semantic command matcher replaces the message with a slash command,
        # and a task conversation prefixes it with a TASK CONTEXT block. Both
        # are useful to the agent and neither is what was said, so the semantic
        # memory boundary binds its observation here and not downstream.
        set_turn_observation(user_message)

        def memory_refusal(effect, reason, detail):
            if effect == "memory_write":
                return {"error": f"memory_{reason}", "error_detail": detail}
            return {}

        def read_only_refusal(effect: str) -> Dict[str, Any]:
            detail = read_only_refusal_text(effect)
            return {
                "response": detail,
                "tool_calls": [],
                "metadata": {
                    "execution_time_ms": round((time.time() - start_time) * 1000, 2),
                    "blocked_by_read_only_policy": True,
                    "effect": effect,
                    "instant": True,
                },
                "session_id": session_id,
            }

        # Refuse explicit write intent before notification acknowledgement,
        # auto-sync, semantic routing, model dispatch, or deferred job creation.
        if is_read_only():
            stripped = user_message.strip()
            if stripped.startswith("/"):
                try:
                    policy_parts = shlex.split(stripped)
                except ValueError:
                    policy_parts = []
                if policy_parts:
                    effect = command_effect(policy_parts[0], policy_parts[1:])
                    if effect:
                        return read_only_refusal(effect)
            else:
                effect = natural_mutation_effect(stripped)
                if effect:
                    return read_only_refusal(effect)

        # Check for unread notifications FIRST
        notification_banner = None
        try:
            notifications = self.storage.get_unread_notifications(user_id)
            if notifications:
                notification_banner = self._format_notifications(notifications)
                if not is_read_only():
                    self.storage.mark_notifications_read(user_id, [n["id"] for n in notifications])
        except Exception as e:
            logger.warning(f"Failed to check notifications: {e}")

        # Auto-sync: if last email sync was >24h ago, trigger background
        try:
            if not is_read_only() and user_id not in ChatService._auto_sync_triggered:
                notification_banner = self._check_auto_sync(user_id, notification_banner)
        except Exception as e:
            logger.warning(f"[AUTO-SYNC] Check failed: {e}")

        try:
            # Check if we're in task mode FIRST (before semantic matching)
            is_in_task_mode = (
                ToolFactory._session_state and ToolFactory._session_state.is_task_mode()
            )

            # SEMANTIC COMMAND MATCHING - Only when NOT in task mode
            # In task mode, agents handle natural language directly
            # (e.g., "send it" should be understood as confirmation, not transformed to "/email send")
            # Short confirmation phrases that refer to the draft the LLM
            # just created. Routing these through the semantic matcher
            # bypasses the draft-preview flow (the LLM must show the
            # body and ask for confirmation before calling send_draft).
            _normalized = user_message.strip().lower().rstrip(".!?")
            confirm_phrases = {
                "send it",
                "send it.",
                "send",
                "inviala",
                "invialo",
                "invia",
                "spedisci",
                "spediscila",
                "spediscilo",
            }
            is_send_confirmation = _normalized in confirm_phrases
            # When the message comes from a task conversation (the desktop
            # Workspace passes the task_id in context), the user is acting
            # ON that task — "mandiamo un whatsapp ringraziando" means
            # "send a WhatsApp", not "/tasks". Routing it through the
            # semantic command matcher (MIN_CONFIDENCE only 0.70)
            # hijacked it to /tasks and dumped all 117 tasks. In a task
            # conversation the LLM has the task context + send tools, so
            # let natural language go straight to it.
            in_task_conversation = bool(context and context.get("task_id"))
            if not is_in_task_mode and not is_send_confirmation and not in_task_conversation:
                matched_command = self._match_semantic_command(user_message)
                if matched_command:
                    logger.info(f"Semantic match: '{user_message}' -> {matched_command}")
                    user_message = matched_command  # Rewrite as slash command
                    if is_read_only():
                        matched_parts = shlex.split(user_message.strip())
                        effect = command_effect(matched_parts[0], matched_parts[1:])
                        if effect:
                            return read_only_refusal(effect)
            else:
                logger.debug(
                    f"[TaskMode] Skipping semantic match for: '{user_message}' "
                    f"(in_task_conversation={in_task_conversation})"
                )

            # TASK DETAIL PATTERN - Match "more on #N", "details #N", "show #N", "task #N"
            import re

            task_detail_match = re.match(
                r"(?:more\s+(?:on|about)|details?|show|task)\s*#?(\d+)",
                user_message.lower().strip(),
            )
            if task_detail_match:
                task_num = int(task_detail_match.group(1))
                logger.info(f"Task detail match: '{user_message}' -> task #{task_num}")
                from zylch.services.command_handlers import handle_task_detail

                owner_id = (context.get("user_id") if context else None) or user_id
                response_text = await handle_task_detail(task_num, owner_id)
                return {
                    "response": self._prepend_notification(response_text, notification_banner),
                    "tool_calls": [],
                    "metadata": {
                        "execution_time_ms": round((time.time() - start_time) * 1000, 2),
                        "command": "task_detail",
                        "task_num": task_num,
                        "instant": True,
                    },
                    "session_id": session_id,
                }

            # TASK CLOSE PATTERN - Match "close #N", "done #N", "complete #N", "finish #N"
            task_close_match = re.match(
                r"(?:close|done|complete|finish)\s*#?(\d+)", user_message.lower().strip()
            )
            if task_close_match:
                task_num = int(task_close_match.group(1))
                logger.info(f"Task close match: '{user_message}' -> close task #{task_num}")
                from zylch.services.command_handlers import handle_task_close

                owner_id = (context.get("user_id") if context else None) or user_id
                response_text = await handle_task_close(task_num, owner_id)
                return {
                    "response": self._prepend_notification(response_text, notification_banner),
                    "tool_calls": [],
                    "metadata": {
                        "execution_time_ms": round((time.time() - start_time) * 1000, 2),
                        "command": "task_close",
                        "task_num": task_num,
                        "instant": True,
                    },
                    "session_id": session_id,
                }

            # TASK MODE COMMANDS - /tasks open <ID> and /tasks exit
            task_open_match = re.match(
                r"^/tasks\s+open\s+(\S+)", user_message.strip(), re.IGNORECASE
            )
            task_exit_match = re.match(r"^/tasks\s+exit\b", user_message.strip(), re.IGNORECASE)

            if task_exit_match:
                # Exit task mode
                if ToolFactory._session_state and ToolFactory._session_state.is_task_mode():
                    ToolFactory._session_state.exit_task_mode()
                    self._task_orchestrator = None  # Clear orchestrator
                    response_text = "✅ Exited task mode.\n\nReturning to normal chat. Use `/tasks` to see your task list."
                else:
                    response_text = (
                        "⚠️ Not currently in task mode. Use `/tasks open <ID>` to enter task mode."
                    )
                return {
                    "response": self._prepend_notification(response_text, notification_banner),
                    "tool_calls": [],
                    "metadata": {
                        "execution_time_ms": round((time.time() - start_time) * 1000, 2),
                        "command": "tasks_exit",
                        "instant": True,
                    },
                    "session_id": session_id,
                }

            if task_open_match:
                # Enter task mode
                task_id_input = task_open_match.group(1)
                owner_id = (context.get("user_id") if context else None) or user_id
                response_text = await self._enter_task_mode(task_id_input, owner_id)
                return {
                    "response": self._prepend_notification(response_text, notification_banner),
                    "tool_calls": [],
                    "metadata": {
                        "execution_time_ms": round((time.time() - start_time) * 1000, 2),
                        "command": "tasks_open",
                        "instant": True,
                    },
                    "session_id": session_id,
                }

            # TASK MODE ROUTING - If in task mode, route to TaskOrchestratorAgent
            if ToolFactory._session_state and ToolFactory._session_state.is_task_mode():
                owner_id = (context.get("user_id") if context else None) or user_id
                response_text = await self._process_task_mode_message(
                    user_message, owner_id, context, approval_callback
                )
                return {
                    "response": self._prepend_notification(response_text, notification_banner),
                    "tool_calls": [],
                    "metadata": {
                        "execution_time_ms": round((time.time() - start_time) * 1000, 2),
                        "task_mode": True,
                        "task_id": ToolFactory._session_state.get_task_id(),
                    },
                    "session_id": session_id,
                }

            # INTERCEPT SLASH COMMANDS - NEVER SEND TO ANTHROPIC
            if user_message.strip().startswith("/"):
                from zylch.services.command_handlers import COMMAND_HANDLERS, COMMAND_HELP, MemoryStoreError

                # Use shlex to properly handle quoted strings
                # e.g. /memory store "hello world" → args = ['store', 'hello world']
                try:
                    parts = shlex.split(user_message.strip())
                except ValueError as e:
                    # Return error for malformed quotes
                    return {
                        "response": f"❌ **Malformed command**: {e}\n\nCheck your quotes are properly closed.",
                        "tool_calls": [],
                        "metadata": {"error": True},
                    }

                cmd = parts[0].lower()
                args = parts[1:] if len(parts) > 1 else []
                execution_time_ms = (time.time() - start_time) * 1000

                logger.debug(
                    f"[CMD] Parsed command: cmd={cmd}, args={args}, '--help' in args={'--help' in args}, cmd in COMMAND_HELP={cmd in COMMAND_HELP}"
                )

                # Check --help first (before dispatching to handler)
                if "--help" in args and cmd in COMMAND_HELP:
                    help_info = COMMAND_HELP[cmd]
                    response_text = f"**{help_info['summary']}**\n\n**Usage:** `{help_info['usage']}`\n\n{help_info['description']}"
                    return {
                        "response": self._prepend_notification(response_text, notification_banner),
                        "tool_calls": [],
                        "metadata": {
                            "execution_time_ms": round((time.time() - start_time) * 1000, 2),
                            "command": cmd,
                            "help": True,
                            "instant": True,
                        },
                        "session_id": session_id,
                    }

                # Check if command is implemented
                if cmd in COMMAND_HANDLERS:
                    # 🛡️ SANDBOX GATE - Block execution of non-allowed commands
                    sandbox_mode = (
                        ToolFactory._session_state.sandbox_mode
                        if ToolFactory._session_state
                        else None
                    )
                    if sandbox_mode:
                        from zylch.services.sandbox_service import (
                            is_command_allowed_in_sandbox,
                            get_sandbox_blocked_response,
                        )

                        if not is_command_allowed_in_sandbox(cmd, args, sandbox_mode):
                            logger.info(f"[Sandbox:{sandbox_mode}] Blocked command: {cmd} {args}")
                            detail = get_sandbox_blocked_response(sandbox_mode)
                            return {
                                "response": detail,
                                "tool_calls": [],
                                "metadata": {
                                    "execution_time_ms": round(
                                        (time.time() - start_time) * 1000, 2
                                    ),
                                    "command": cmd,
                                    **memory_refusal(command_effect(cmd, args), "sandbox_refusal", detail),
                                    "blocked_by_sandbox": True,
                                    "sandbox_mode": sandbox_mode,
                                    "instant": True,
                                },
                                "session_id": session_id,
                            }

                    handler = COMMAND_HANDLERS[cmd]

                    # Get owner_id and email from context
                    owner_id = (context.get("user_id") if context else None) or user_id
                    user_email = context.get("email") if context else None
                    logger.info(
                        f"Command {cmd}: owner_id={owner_id}, user_email={user_email}, context={context}"
                    )

                    # 🛡️ APPROVAL GATE — a slash command that can reach a
                    # transport goes through the same gate as the equivalent
                    # LLM tool call, and is refused when there is no gate to
                    # go through. Without this a caller granting no send tool
                    # at all could still mail a customer with `/email send`.
                    refusal = await gate_slash_command(
                        cmd, args, owner_id, approval_callback, storage=self.storage
                    )
                    if refusal is not None:
                        return {
                            "response": self._prepend_notification(refusal, notification_banner),
                            "tool_calls": [],
                            "metadata": {
                                "execution_time_ms": round((time.time() - start_time) * 1000, 2),
                                "command": cmd,
                                **memory_refusal(command_effect(cmd, args), "approval_refused", refusal),
                                "blocked_by_approval": True,
                                "instant": True,
                            },
                            "session_id": session_id,
                        }

                    # Call handler based on required parameters
                    if cmd == "/sync":
                        # /sync needs config and owner_id
                        config = ToolConfig.from_settings()
                        response_text = await handler(args, config, owner_id)
                    elif cmd == "/tasks":
                        # /tasks only needs args and owner_id
                        response_text = await handler(args, owner_id)
                    elif cmd in ["/memory", "/email", "/train", "/agent"]:
                        # /memory, /email, /train, /agent need config with BYOK credentials
                        config = ToolConfig.from_settings_with_owner(owner_id)
                        if cmd == "/agent":
                            # /agent mrcall needs context + conversation history
                            if context is None:
                                context = {}
                            context["_conversation_history"] = conversation_history
                            response_text = await handler(args, config, owner_id, context)
                        else:
                            response_text = await handler(args, config, owner_id)
                    elif cmd in ["/share", "/revoke", "/connect"]:
                        # These need args, owner_id, and optionally email
                        response_text = await handler(args, owner_id, user_email)
                    elif cmd in ["/stats", "/jobs", "/reset", "/tutorial"]:
                        # These need args and owner_id
                        response_text = await handler(args, owner_id)
                    elif cmd == "/calendar":
                        # /calendar needs args, config, and owner_id
                        config = ToolConfig.from_settings_with_owner(owner_id)
                        response_text = await handler(args, config, owner_id)
                    elif cmd in ["/model", "/help", "/clear", "/echo"]:
                        # These only need args (or nothing)
                        response_text = await handler(args) if args else await handler()
                    else:
                        # Default: no args
                        response_text = await handler()

                    metadata = {
                        "execution_time_ms": round((time.time() - start_time) * 1000, 2),
                        "command": cmd,
                        "instant": True,
                    }
                    if isinstance(response_text, MemoryStoreError):
                        metadata.update(
                            error=f"memory_{response_text.outcome}", error_detail=response_text.detail
                        )
                        response_text = str(response_text)
                    # Surface any pending_changes a handler stashed in context.
                    pending_changes = context.pop("_pending_changes", None) if context else None
                    if pending_changes:
                        metadata["pending_changes"] = pending_changes

                    return {
                        "response": self._prepend_notification(response_text, notification_banner),
                        "tool_calls": [],
                        "metadata": metadata,
                        "session_id": session_id,
                    }

                # Return error for unknown commands
                error_response = (
                    f"❌ **Command not found:** `{cmd}`\n\nUse `/help` to see available commands."
                )
                return {
                    "response": self._prepend_notification(error_response, notification_banner),
                    "tool_calls": [],
                    "metadata": {
                        "execution_time_ms": round(execution_time_ms, 2),
                        "command": cmd,
                        "instant": True,
                    },
                    "session_id": session_id,
                }

            # Ensure agent is initialized with user's owner_id for per-user tools
            await self._initialize_agent(owner_id=user_id)

            # Build context for agent
            agent_context = context or {}
            if "user_id" not in agent_context:
                agent_context["user_id"] = user_id

            # Update session state with current owner_id for tools
            if ToolFactory._session_state:
                ToolFactory._session_state.set_owner_id(user_id)

            # Restore conversation history if provided
            # This allows the agent to maintain context across API calls
            if conversation_history:
                # Compact if history is over the soft token limit. Never
                # raises — on failure returns the original history.
                from zylch.services.chat_compaction import compact_if_needed

                compacted = await compact_if_needed(conversation_history)
                logger.info(
                    f"Restoring conversation history "
                    f"(input={len(conversation_history)} msgs, "
                    f"after_compaction={len(compacted)} msgs)"
                )
                self.agent.set_history(compacted)
            else:
                # Clear history for new conversation
                self.agent.clear_history()

            # TASK CONTEXT INJECTION — if caller passed task_id / email_id /
            # attachment_paths in context (e.g. desktop's "Solve" button or
            # the chat paperclip picker), inject them as an explicit prefix
            # on the user message so the LLM uses them directly with
            # read_email / download_attachment / create_draft instead of
            # guessing via search_emails. We inject into the user_message
            # (not system — the system prompt is cached) so the IDs are
            # present in this specific turn.
            task_id_ctx = agent_context.get("task_id") if isinstance(agent_context, dict) else None
            email_id_ctx = (
                agent_context.get("email_id") if isinstance(agent_context, dict) else None
            )
            attachment_paths_ctx = (
                agent_context.get("attachment_paths") if isinstance(agent_context, dict) else None
            )
            if not isinstance(attachment_paths_ctx, list):
                attachment_paths_ctx = None
            if task_id_ctx or email_id_ctx or attachment_paths_ctx:
                id_lines: List[str] = []
                if task_id_ctx:
                    id_lines.append(f"task_id={task_id_ctx}")
                if email_id_ctx:
                    id_lines.append(f"source_email_id={email_id_ctx}")
                if attachment_paths_ctx:
                    id_lines.append(f"attachment_paths={attachment_paths_ctx}")
                extra = ""
                if attachment_paths_ctx:
                    extra = (
                        " When calling create_draft, pass"
                        f" attachment_paths={attachment_paths_ctx} exactly"
                        " as provided so these files are attached on send."
                    )
                prefix = (
                    "[TASK CONTEXT: "
                    + ", ".join(id_lines)
                    + "]\n"
                    + "Use these identifiers DIRECTLY with tools like read_email "
                    + "and download_attachment (pass email_id=<source_email_id>). "
                    + "Do NOT call search_emails or search_provider_emails — "
                    + "the email is already identified."
                    + extra
                    + "\n\n"
                )
                logger.info(
                    f"[TaskContext] Injecting task_id={task_id_ctx} "
                    f"email_id={email_id_ctx} "
                    f"attachments={len(attachment_paths_ctx) if attachment_paths_ctx else 0} "
                    f"into user_message"
                )
                user_message = prefix + user_message

            # Process message through agent
            logger.info(f"Processing message for user {user_id}: {user_message}")
            response = await self.agent.process_message(
                user_message=user_message,
                context=agent_context,
                approval_callback=approval_callback,
                action_failures=action_failures,
            )

            execution_time_ms = (time.time() - start_time) * 1000

            # Build response with notification prepended if present
            result = {
                "response": self._prepend_notification(response, notification_banner),
                "tool_calls": [],  # Agent doesn't expose tool calls currently
                "metadata": {
                    "execution_time_ms": round(execution_time_ms, 2),
                    "tools_available": len(self.agent.tools),
                    **({"source_review": self.agent.last_source_review}
                       if getattr(self.agent, "last_source_review", None) else {}),
                    **self._truncation_metadata(),
                },
            }

            if session_id:
                result["session_id"] = session_id

            logger.info(f"Message processed successfully in {execution_time_ms:.0f}ms")
            return self._with_action_failures(result, action_failures)

        except ValueError as e:
            # Missing BYOK credentials (e.g., Anthropic API key)
            logger.warning(f"Missing credentials: {e}")
            execution_time_ms = (time.time() - start_time) * 1000
            error_msg = str(e)

            return {
                "response": self._prepend_notification(error_msg, notification_banner),
                "tool_calls": [],
                "metadata": {
                    "execution_time_ms": round(execution_time_ms, 2),
                    "error": "MISSING_CREDENTIALS",
                    "error_detail": str(e),
                },
                "session_id": session_id if session_id else None,
            }

        except LLMAuthenticationError as e:
            # Invalid API key
            logger.error(f"Authentication error: {e}")
            execution_time_ms = (time.time() - start_time) * 1000
            error_msg = "Authentication failed: Invalid API key. Please run `/connect <provider>` to update your API key."

            return {
                "response": self._prepend_notification(error_msg, notification_banner),
                "tool_calls": [],
                "metadata": {
                    "execution_time_ms": round(execution_time_ms, 2),
                    "error": "AUTHENTICATION_ERROR",
                    "error_detail": "Invalid API key",
                },
                "session_id": session_id if session_id else None,
            }

        except LLMRateLimitError as e:
            # Rate limit exceeded
            logger.error(f"Rate limit error: {e}")
            execution_time_ms = (time.time() - start_time) * 1000
            error_msg = "Rate limit exceeded. Please try again in a moment."

            return {
                "response": self._prepend_notification(error_msg, notification_banner),
                "tool_calls": [],
                "metadata": {
                    "execution_time_ms": round(execution_time_ms, 2),
                    "error": "RATE_LIMIT_ERROR",
                    "error_detail": str(e),
                },
                "session_id": session_id if session_id else None,
            }

        except LLMPromptTooLargeError as e:
            # The prompt was refused for size before dispatch: the grounding
            # step did not run. Structured, so a caller never mistakes this
            # for an answer.
            logger.error(f"Prompt over budget: {e}")
            execution_time_ms = (time.time() - start_time) * 1000
            error_msg = (
                "This request could not be sent: the assembled prompt is estimated"
                f" at {e.estimated_tokens:,} tokens against a budget of"
                f" {e.budget_tokens:,}. Narrow the question or search a smaller"
                " range and try again."
            )

            return {
                "response": self._prepend_notification(error_msg, notification_banner),
                "tool_calls": [],
                "metadata": {
                    "execution_time_ms": round(execution_time_ms, 2),
                    "error": "PROMPT_TOO_LARGE",
                    "error_detail": str(e),
                    "estimated_tokens": e.estimated_tokens,
                    "budget_tokens": e.budget_tokens,
                    **self._truncation_metadata(),
                },
                "session_id": session_id if session_id else None,
            }

        except LLMConnectionError as e:
            # Network/connection issues
            logger.error(f"API connection error: {e}")
            execution_time_ms = (time.time() - start_time) * 1000
            error_msg = "Unable to connect to the LLM API. Please check your internet connection and try again."

            return {
                "response": self._prepend_notification(error_msg, notification_banner),
                "tool_calls": [],
                "metadata": {
                    "execution_time_ms": round(execution_time_ms, 2),
                    "error": "CONNECTION_ERROR",
                    "error_detail": str(e),
                },
                "session_id": session_id if session_id else None,
            }

        except Exception as e:
            # Catch-all for other errors
            logger.error(f"Error processing message: {e}", exc_info=True)
            execution_time_ms = (time.time() - start_time) * 1000
            error_msg = f"I encountered an error processing your message: {str(e)}"

            return {
                "response": self._prepend_notification(error_msg, notification_banner),
                "tool_calls": [],
                "metadata": {
                    "execution_time_ms": round(execution_time_ms, 2),
                    "error": "INTERNAL_ERROR",
                    "error_detail": str(e),
                },
                "session_id": session_id if session_id else None,
            }

    def _with_action_failures(
        self, result: Dict[str, Any], action_failures: List[Dict[str, str]]
    ) -> Dict[str, Any]:
        if action_failures:
            result["metadata"]["action_failures"] = [dict(item) for item in action_failures]
            first = action_failures[0]
            result["metadata"]["error"] = (
                f"Email attempted action failed: {first['tool']} ({first['attempt_id']}); "
                "delivery unknown. Do not retry blindly; verify the action outcome first."
            )
        return result

    def _truncation_metadata(self) -> Dict[str, Any]:
        """Tool results cut for size this turn, for the response metadata.

        Empty when nothing was cut, so the key is absent rather than a
        reassuring empty list.
        """
        cuts = list(getattr(self.agent, "last_truncations", None) or [])
        return {"truncated_tool_results": cuts} if cuts else {}

    def get_agent_info(self) -> Dict[str, Any]:
        """Get information about the agent and available tools.

        Returns:
            {
                "initialized": bool,
                "tools_count": int,
                "tools": List[str],  # Tool names
                "model_info": Dict[str, Any]
            }
        """
        if not self._initialized or not self.agent:
            return {"initialized": False, "tools_count": 0, "tools": [], "model_info": {}}

        tool_names = [tool.name for tool in self.agent.tools]

        return {
            "initialized": True,
            "tools_count": len(self.agent.tools),
            "tools": tool_names,
            "model_info": {
                "default_model": settings.default_model,
            },
        }

    def _format_notifications(self, notifications: List[Dict[str, Any]]) -> str:
        """Format notifications as markdown banner.

        Args:
            notifications: List of notification records

        Returns:
            Formatted markdown string
        """
        icons = {"info": "ℹ️", "warning": "⚠️", "error": "❌"}
        lines = []
        for n in notifications:
            icon = icons.get(n.get("notification_type", "info"), "ℹ️")
            lines.append(f"{icon} {n['message']}")
        return "\n".join(lines)

    def _check_auto_sync(
        self,
        owner_id: str,
        notification_banner: Optional[str],
    ) -> Optional[str]:
        """Trigger background sync if last email sync was >24h ago.

        Marks the user so this check runs at most once per session.

        Args:
            owner_id: User identifier
            notification_banner: Current banner (may be None)

        Returns:
            Updated notification_banner (original or with sync note)
        """
        from datetime import datetime, timedelta, timezone
        from zylch.storage.models import OAuthToken

        with get_session() as session:
            token = (
                session.query(OAuthToken)
                .filter(
                    OAuthToken.owner_id == owner_id,
                    OAuthToken.provider.in_(["google", "microsoft"]),
                    OAuthToken.connection_status == "connected",
                )
                .first()
            )

        if not token:
            # No connected email provider -- nothing to sync
            ChatService._auto_sync_triggered.add(owner_id)
            return notification_banner

        threshold = datetime.now(timezone.utc) - timedelta(hours=24)
        if token.last_sync and token.last_sync >= threshold:
            # Recent enough -- skip
            ChatService._auto_sync_triggered.add(owner_id)
            return notification_banner

        # Stale or never synced -- trigger background job
        logger.info(
            f"[AUTO-SYNC] Triggering for owner_id={owner_id}, "
            f"provider={token.provider}, "
            f"last_sync={token.last_sync}"
        )

        try:
            from zylch.services.job_executor import JobExecutor
            import asyncio

            storage = Storage.get_instance()
            job = storage.create_background_job(
                owner_id=owner_id,
                job_type="sync",
                channel="all",
                params={"days_back": 30, "force": False},
            )

            if job["status"] == "pending":
                executor = JobExecutor(storage)
                bg = asyncio.create_task(executor.execute_job(job["id"], owner_id))
                _bg_tasks.add(bg)
                bg.add_done_callback(_bg_tasks.discard)
                logger.info(
                    f"[AUTO-SYNC] Background job {job['id']} " f"scheduled for owner_id={owner_id}"
                )
                sync_note = "🔄 Auto-syncing emails in the background " "(last sync was >24h ago)."
                if notification_banner:
                    notification_banner = f"{notification_banner}\n{sync_note}"
                else:
                    notification_banner = sync_note
            elif job["status"] == "running":
                logger.info(f"[AUTO-SYNC] Sync already running " f"for owner_id={owner_id}")
        except Exception as e:
            logger.warning(f"[AUTO-SYNC] Failed to create job: {e}")

        ChatService._auto_sync_triggered.add(owner_id)
        return notification_banner

    def _prepend_notification(self, response: str, notification_banner: Optional[str]) -> str:
        """Prepend notification banner to response if present.

        Args:
            response: Original response text
            notification_banner: Notification banner to prepend (or None)

        Returns:
            Response with notification prepended (if any)
        """
        if notification_banner:
            return f"{notification_banner}\n\n---\n\n{response}"
        return response

    async def _enter_task_mode(self, task_id_input: str, owner_id: str) -> str:
        """Enter task mode for a specific task.

        Args:
            task_id_input: Task ID (full or prefix match)
            owner_id: Owner ID

        Returns:
            Response message indicating success or failure
        """
        logger.debug(
            f"[/tasks open] _enter_task_mode called: task_id_input={task_id_input}, owner_id={owner_id}"
        )
        logger.debug(f"[/tasks open] ToolFactory._session_state={ToolFactory._session_state}")

        try:
            # Find task by ID (exact or prefix match)
            logger.debug("[/tasks open] Calling _get_task_by_id...")
            task = await self._get_task_by_id(task_id_input, owner_id)
            logger.debug(f"[/tasks open] _get_task_by_id returned: task={task}")

            if not task:
                logger.debug(f"[/tasks open] Task not found for id={task_id_input}")
                return f"""❌ **Task not found:** `{task_id_input}`

Use `/tasks` to see available tasks with their IDs."""

            # Enter task mode in session state
            # If session_state doesn't exist yet (agent not initialized), create a minimal one
            if not ToolFactory._session_state:
                logger.debug(
                    "[/tasks open] ToolFactory._session_state is None, creating minimal SessionState"
                )
                from zylch.tools.factory import SessionState

                ToolFactory._session_state = SessionState()

            logger.debug(f"[/tasks open] Entering task mode with task_id={task['id']}")
            ToolFactory._session_state.enter_task_mode(task["id"], task)
            logger.debug("[/tasks open] Task mode entered successfully")

            # Format task details for display
            contact = task.get("contact_name") or task.get("contact_email", "Unknown")
            action = task.get("suggested_action", "No action suggested")
            urgency = task.get("urgency", "medium")
            urgency_icon = {"high": "🔴", "medium": "🟡", "low": "🟢"}.get(urgency, "⚪")

            return f"""**🎯 Entered Task Mode**

{urgency_icon} **{contact}**
{action}

**Task ID:** `{task['id']}`

---

You're now focused on this task. I can help you:
- Draft an email reply
- Configure MrCall settings
- Get more context about this contact

**Commands:**
- `/tasks exit` - Return to normal chat

What would you like to do?"""

        except Exception as e:
            logger.error(f"Error entering task mode: {e}", exc_info=True)
            return f"❌ **Error:** {str(e)}"

    async def _get_task_by_id(self, task_id_input: str, owner_id: str) -> Optional[Dict]:
        """Find a task by ID (exact or prefix match).

        Args:
            task_id_input: Full task ID or prefix
            owner_id: Owner ID

        Returns:
            Task dict or None if not found
        """
        try:
            with get_session() as session:
                # First try exact match
                task = (
                    session.query(TaskItem)
                    .filter(ordinary_tasks(owner_id), TaskItem.id == task_id_input)
                    .first()
                )

                if task:
                    return task.to_dict()

                # Try prefix match (ID starts with input)
                task = (
                    session.query(TaskItem)
                    .filter(
                        ordinary_tasks(owner_id),
                        sa_cast(TaskItem.id, SAText).ilike(f"{task_id_input}%"),
                    )
                    .first()
                )

                if task:
                    return task.to_dict()

            return None

        except Exception as e:
            logger.error(f"Error finding task by ID: {e}")
            return None

    async def _process_task_mode_message(
        self,
        user_message: str,
        owner_id: str,
        context: Optional[Dict[str, Any]] = None,
        approval_callback: Optional[Callable[..., Awaitable[Any]]] = None,
    ) -> str:
        """Process a message while in task mode.

        Routes the message to TaskOrchestratorAgent.

        The orchestrator has its own `send_email` tool, so it gets the caller's
        `approval_callback` and gates that send exactly as the LLM tool path
        does. It is handed over even though task mode is dead code in this tree
        (`zylch.agents.mrcall_agent` no longer exists, so the orchestrator
        module cannot be imported): restoring those modules must not silently
        re-arm an ungated send path.

        Args:
            user_message: User's message
            owner_id: Owner ID
            context: Optional context dict
            approval_callback: Gate for the orchestrator's send tool; without
                one, a send is refused rather than run ungated

        Returns:
            Response from TaskOrchestratorAgent
        """
        try:
            # Lazy-create TaskOrchestratorAgent if needed
            if self._task_orchestrator is None:
                from zylch.agents.task_orchestrator_agent import TaskOrchestratorAgent

                # The orchestrator builds its own LLMClient via
                # `make_llm_client()`; if no transport is available it
                # raises and we surface a clear message.
                try:
                    self._task_orchestrator = TaskOrchestratorAgent(
                        session_state=ToolFactory._session_state,
                        owner_id=owner_id,
                        storage=self.storage,
                        starchat_client=ToolFactory._starchat_client,
                        approval_callback=approval_callback,
                    )
                except RuntimeError as exc:
                    return f"❌ {exc}"

            # The orchestrator outlives the turn that created it, but the gate
            # belongs to the CALLER of this turn. Re-point it every time, or a
            # send would be approved through a channel that has gone away — or,
            # worse, through one that never asked for this send.
            self._task_orchestrator.approval_callback = approval_callback

            # Process message through orchestrator
            response = await self._task_orchestrator.process_message(
                user_message=user_message, context=context
            )

            return response

        except Exception as e:
            logger.error(f"Error in task mode: {e}", exc_info=True)
            return f"❌ **Error:** {str(e)}\n\nUse `/tasks exit` to return to normal chat."
