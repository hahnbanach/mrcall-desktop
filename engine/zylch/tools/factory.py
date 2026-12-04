"""Tool factory for centralizing tool initialization."""

import logging
from typing import List, Optional

from .base import Tool
from .config import ToolConfig

# Re-export SessionState for backward compatibility:
# from zylch.tools.factory import SessionState
from .session_state import SessionState

from zylch.memory import (
    HybridSearchEngine,
    MemoryConfig,
    get_shared_engine,
)
from .web_search import WebSearchTool

# IMAP client replaces Gmail/Outlook OAuth
from zylch.email.imap_client import IMAPClient

# External service imports (non-OAuth)
from .pipedrive import PipedriveClient
from .email_archive import EmailArchiveManager
from .email_sync import EmailSyncManager
from ..assistant.models import ModelSelector

from .sms_tools import SendSMSTool
from .call_tools import InitiateCallTool, ListMrCallAssistantsTool
from .whatsapp_tools import (
    SearchWhatsAppTool,
    GetWhatsAppConversationTool,
    SendWhatsAppMessageTool,
    WhatsAppGapAnalysisTool,
    GetContactTimelineTool,
)

# Tool classes from split modules
from .gmail_tools import (
    GmailSearchTool,
    CreateDraftTool,
    ListDraftsTool,
    UpdateDraftTool,
    SendDraftTool,
    DeleteDraftTool,
)
from .email_sync_tools import (
    SyncEmailsTool,
    SearchEmailsTool,
    CloseEmailThreadTool,
    EmailStatsTool,
)
from .contact_tools import (
    GetTasksTool,
    SearchLocalMemoryTool,
    GetContactTool,
)
from .crm_tools import (
    SearchPipedrivePersonTool,
    GetPipedrivePersonDealsTool,
    ComposeEmailTool,
)
from .download_attachment_tool import DownloadAttachmentTool  # Phase A
from .read_document_tool import ReadDocumentTool  # Phase A
from .read_email_tool import ReadEmailTool
from .run_python_tool import RunPythonTool  # Phase A
from .update_memory_tool import UpdateMemoryTool  # Phase A
from .create_memory_tool import CreateMemoryTool
from .local_email_search_tool import SearchLocalEmailsTool

logger = logging.getLogger(__name__)


class ToolFactory:
    """Factory for creating and initializing tools.

    Centralizes all tool initialization logic.
    Uses IMAPClient for email (no OAuth APIs).
    """

    # Class attributes for storing service clients
    _starchat_client = None
    # purpose ("interactive" / "sync") -> the IMAPClient reused across
    # turns, and the credentials it was built for.
    _imap_clients: dict = {}
    _imap_client_keys: dict = {}
    _email_archive = None
    _session_state = None

    @staticmethod
    async def create_all_tools(
        config: ToolConfig,
        current_business_id: Optional[str] = None,
    ) -> tuple:
        """Create and initialize all Zylch AI tools.

        Args:
            config: Tool configuration
            current_business_id: Current business ID

        Returns:
            Tuple of (tools, session_state)
        """
        logger.info("Initializing Zylch AI tools...")

        session_state = SessionState(
            business_id=current_business_id,
            owner_id=config.owner_id,
        )
        ToolFactory._session_state = session_state

        try:
            from zylch.storage import Storage

            supabase_storage = Storage()

            # StarChat client - DISABLED pending OAuth2.0
            starchat = None
            logger.info("StarChat disabled" " - pending OAuth2.0 implementation")

            # Email client via IMAP. Two of them, on purpose: a single
            # shared client serializes every IMAP command on one
            # connection, so a `sync_emails` run (its own schema says
            # "~15-30 minutes") would block every chat turn's search and
            # fetch behind it. Interactive tools get one connection, the
            # archive/sync chain gets another.
            email_client = ToolFactory._create_imap_client(config, purpose="interactive")
            sync_client = ToolFactory._create_imap_client(config, purpose="sync")

            # Email archive manager (lazy auth)
            email_archive = None
            if sync_client:
                try:
                    email_archive = EmailArchiveManager(
                        gmail_client=sync_client,
                        owner_id=config.owner_id,
                        supabase_storage=(supabase_storage),
                    )
                except Exception as e:
                    logger.warning("EmailArchiveManager init" f" skipped: {e}")

            # Email sync manager — LLM transport resolved internally
            # via `try_make_llm_client()`; the manager skips analysis
            # if no transport is available.
            email_sync = None
            if email_archive:
                email_sync = EmailSyncManager(
                    email_archive=email_archive,
                    days_back=30,
                    owner_id=config.owner_id,
                    supabase_storage=supabase_storage,
                )

            # Pipedrive CRM client (optional)
            pipedrive = None
            if config.pipedrive_api_token:
                try:
                    pipedrive = PipedriveClient(api_token=(config.pipedrive_api_token))
                    logger.info("Pipedrive CRM connected")
                except Exception as e:
                    logger.warning(f"Pipedrive failed: {e}")
                    pipedrive = None

            # Initialize hybrid search engine
            from zylch.storage.database import (
                get_session,
            )

            mem_config = MemoryConfig()
            embedding_engine = get_shared_engine(mem_config)
            search_engine = HybridSearchEngine(
                get_session=get_session,
                embedding_engine=embedding_engine,
                default_alpha=0.3,
            )
            logger.info("Hybrid search engine initialized")

        except Exception as e:
            logger.error(f"Failed to init service clients: {e}")
            raise

        # Initialize tools list
        tools = []

        # Email tools - using IMAP client
        tools.extend(
            ToolFactory._create_email_tools(
                email_client,
                supabase_storage,
                email_sync,
                config.owner_id,
                config.zylch_assistant_id,
            )
        )

        # Email sync tools (4 tools)
        tools.extend(
            ToolFactory._create_email_sync_tools(
                email_sync,
                supabase_storage,
                config.owner_id,
            )
        )

        # Memory search tools
        tools.extend(
            ToolFactory._create_contact_tools(
                starchat,
                session_state,
                search_engine,
                config.owner_id,
                config.zylch_assistant_id,
            )
        )

        # Calendar tools removed (pending CalDAV)
        # TODO: Re-add when CalDAV is implemented

        # Web search tool (1 tool) — picks transport via make_llm_client
        tools.append(WebSearchTool())

        # Pipedrive tools (2 tools) - optional
        if pipedrive:
            tools.extend(ToolFactory._create_pipedrive_tools(pipedrive))

        # MrCall configuration tools removed — desktop is a consumer of
        # MrCall via StarChat, not a configurator. Configuration lives in
        # the dashboard / `mrcall-agent` repo.

        # SMS tool (1 tool) — sends via the MrCall credits proxy
        tools.append(SendSMSTool(session_state=session_state))
        logger.info("SMS tool initialized (MrCall credits proxy)")

        # Acquire current Firebase credentials at execution, not the disabled
        # legacy OAuth client. Dispatch is gated by APPROVAL_TOOLS.
        tools.append(InitiateCallTool(session_state=session_state))
        logger.info("MrCall outbound tool initialized (Firebase, approval required)")

        # List MrCall assistants (read-only). Self-authenticates from the
        # Firebase session at execute() time and degrades gracefully when
        # not signed in, so register it UNCONDITIONALLY — not gated behind
        # the legacy OAuth `starchat` client.
        tools.append(ListMrCallAssistantsTool(session_state=session_state))
        logger.info("List MrCall assistants tool initialized")

        # WhatsApp tools (4 tools) — local neonize
        tools.extend(
            [
                SearchWhatsAppTool(
                    session_state=session_state,
                ),
                GetWhatsAppConversationTool(
                    session_state=session_state,
                ),
                SendWhatsAppMessageTool(
                    session_state=session_state,
                ),
                WhatsAppGapAnalysisTool(
                    session_state=session_state,
                ),
                GetContactTimelineTool(
                    session_state=session_state,
                ),
            ]
        )
        logger.info("WhatsApp tools initialized (5)")

        # Get Tasks tool
        tools.append(GetTasksTool(session_state=session_state))
        logger.info("Get Tasks tool initialized")

        # Phase A tools (attachment, document, python, memory) + read_email
        tools.extend(
            [
                DownloadAttachmentTool(
                    storage=supabase_storage, session_state=session_state, owner_id=config.owner_id
                ),
                ReadDocumentTool(),
                ReadEmailTool(
                    storage=supabase_storage,
                    session_state=session_state,
                    owner_id=config.owner_id,
                ),
                RunPythonTool(),
                UpdateMemoryTool(session_state=session_state, owner_id=config.owner_id),
                CreateMemoryTool(session_state=session_state, owner_id=config.owner_id),
                SearchLocalEmailsTool(
                    storage=supabase_storage,
                    session_state=session_state,
                    owner_id=config.owner_id,
                ),
            ]
        )
        logger.info(
            "Phase A tools initialized (7: +read_email, +create_memory, +search_local_emails)"
        )

        # Compose Email tool
        tools.append(ComposeEmailTool(session_state=session_state))
        logger.info("Compose Email tool initialized")

        from .qonto_tools import create_qonto_tools

        tools.extend(create_qonto_tools())

        # Store service client references
        ToolFactory._starchat_client = starchat
        ToolFactory._email_archive = email_archive

        logger.info(f"Initialized {len(tools)} tools")
        return tools, session_state

    @staticmethod
    def _create_imap_client(
        config: ToolConfig,
        purpose: str = "interactive",
        mailbox=None,
    ) -> Optional[IMAPClient]:
        """Create IMAPClient from config/env, or for one mailbox row.

        Without ``mailbox``: reads EMAIL_ADDRESS, EMAIL_PASSWORD from env
        (optionally IMAP_HOST, IMAP_PORT, SMTP_HOST, SMTP_PORT) — the
        primary. With a ``MailboxInfo``: ``build_imap_client`` resolves
        that mailbox's password and hosts.

        One client is cached per purpose for the env-built primary and per
        ``(purpose, mailbox id)`` for a mailbox row, and reused for every
        later call with the same credentials, so a chat turn does not pay
        for a fresh IMAP login and two mailboxes never share a connection.
        The client is NOT connected here: every IMAP entry point goes
        through `IMAPClient._ensure_connected`, so the login happens on
        first actual use — off the turn's preamble.

        Args:
            config: Tool configuration
            purpose: Which connection to hand back. `"interactive"`
                serves chat tools (search, fetch, send); `"sync"` serves
                the archive/sync chain, whose runs are long enough to
                monopolise a connection.
            mailbox: A ``MailboxInfo``; ``None`` is the primary from env.

        Returns:
            IMAPClient or None if not configured
        """
        import os

        if mailbox is not None:
            from zylch.email.mailboxes import build_imap_client, credential_fingerprint

            slot = (purpose, mailbox.id)
            # The fingerprint hashes address, hosts and the secret ciphertext:
            # a password change rebuilds the client, the plaintext never sits
            # in a dict key.
            key = (mailbox.id, credential_fingerprint(mailbox))
            cached = ToolFactory._imap_clients.get(slot)
            if cached is not None and ToolFactory._imap_client_keys.get(slot) == key:
                logger.debug(f"[IMAP] reusing cached {purpose} client for {mailbox.address}")
                return cached
            client = build_imap_client(mailbox)
            ToolFactory._imap_clients[slot] = client
            ToolFactory._imap_client_keys[slot] = key
            logger.info(
                f"IMAP {purpose} client created for {mailbox.address} (connects on first use)"
            )
            return client

        email_addr = os.environ.get(
            "EMAIL_ADDRESS",
            config.user_email or "",
        )
        email_pass = os.environ.get("EMAIL_PASSWORD", "")

        if not email_addr or not email_pass:
            logger.warning(
                "IMAP not configured:" " EMAIL_ADDRESS or EMAIL_PASSWORD" " missing. Set in .env."
            )
            return None

        imap_host = os.environ.get("IMAP_HOST")
        imap_port_str = os.environ.get("IMAP_PORT")
        smtp_host = os.environ.get("SMTP_HOST")
        smtp_port_str = os.environ.get("SMTP_PORT")

        imap_port = int(imap_port_str) if imap_port_str else None
        smtp_port = int(smtp_port_str) if smtp_port_str else None

        # Reuse the live client when nothing about the account changed.
        # A settings edit (new mailbox, new app password, new host) makes
        # the key differ and builds a fresh client.
        key = (email_addr, email_pass, imap_host, imap_port, smtp_host, smtp_port)
        slot = purpose  # the env-built primary; mailbox rows use (purpose, mailbox id)
        cached = ToolFactory._imap_clients.get(slot)
        if cached is not None and ToolFactory._imap_client_keys.get(slot) == key:
            logger.debug(f"[IMAP] reusing cached {purpose} client for {email_addr}")
            return cached

        # A superseded client is NOT disconnected here. `disconnect()`
        # takes the client's command lock, so a sync still running on it
        # would block this call for minutes, and earlier turns'
        # `EmailArchiveManager` / `EmailSyncManager` may still be using
        # it. Drop the reference and let it die with its last owner.
        client = IMAPClient(
            email_addr=email_addr,
            password=email_pass,
            imap_host=imap_host,
            imap_port=imap_port,
            smtp_host=smtp_host,
            smtp_port=smtp_port,
        )
        ToolFactory._imap_clients[slot] = client
        ToolFactory._imap_client_keys[slot] = key
        logger.info(f"IMAP {purpose} client created for {email_addr} " f"(connects on first use)")

        return client

    @staticmethod
    def create_model_selector(
        config: ToolConfig,
    ) -> ModelSelector:
        """Create model selector with configuration.

        Args:
            config: Tool configuration

        Returns:
            Configured ModelSelector instance
        """
        return ModelSelector(
            default_model=config.default_model,
        )

    @staticmethod
    def _create_email_tools(
        imap_client,
        storage,
        email_sync_manager=None,
        owner_id: str = "owner_default",
        zylch_assistant_id: str = "default_assistant",
    ) -> List[Tool]:
        """Create email tools using IMAP client."""
        return [
            GmailSearchTool(
                imap_client,
                owner_id,
                zylch_assistant_id,
            ),
            CreateDraftTool(storage, owner_id),
            ListDraftsTool(storage, owner_id),
            UpdateDraftTool(storage, owner_id),
            SendDraftTool(imap_client, storage, owner_id),
            DeleteDraftTool(storage, owner_id),
        ]

    @staticmethod
    def _create_email_sync_tools(email_sync_manager, storage, owner_id: str) -> List[Tool]:
        """Create email sync tools."""
        return [
            SyncEmailsTool(email_sync_manager),
            SearchEmailsTool(
                email_sync_manager,
                storage,
                owner_id,
            ),
            CloseEmailThreadTool(email_sync_manager),
            EmailStatsTool(email_sync_manager),
        ]

    @staticmethod
    def _create_contact_tools(
        starchat_client,
        session_state: SessionState,
        search_engine: Optional[HybridSearchEngine] = None,
        owner_id: str = "owner_default",
        zylch_assistant_id: str = "default_assistant",
    ) -> List[Tool]:
        """Create memory search tools."""
        return [
            SearchLocalMemoryTool(
                search_engine,
                owner_id,
                zylch_assistant_id,
                session_state=session_state,
            ),
            GetContactTool(starchat_client, session_state),
        ]

    @staticmethod
    def _create_pipedrive_tools(
        pipedrive_client,
    ) -> List[Tool]:
        """Create Pipedrive CRM tools."""
        return [
            SearchPipedrivePersonTool(pipedrive_client),
            GetPipedrivePersonDealsTool(pipedrive_client),
        ]

    @staticmethod
    def _create_sharing_tools(
        owner_id: str,
        user_email: str,
        user_display_name: Optional[str] = None,
    ) -> List[Tool]:
        """Create intelligence sharing tools.

        TODO: Disabled - pending migration.
        """
        return []
