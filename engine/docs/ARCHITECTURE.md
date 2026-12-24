---
description: |
  MrCall Desktop engine architecture: local sidecar or per-profile hosted daemon.
  SQLite storage, IMAP email, WhatsApp (neonize), Telegram bot,
  fastembed vectors, authenticated RPC and saved LLM billing controls.
---

# Architecture

The engine runs as the Desktop stdio sidecar or a per-profile hosted daemon.
Firebase identity selects an immutable UID-keyed profile. Private mail, ordinary
tasks and sync cursors stay in its SQLite database; company memory binds selected
tables to a separate company store. Hosted profiles also have separate Unix users.
See [runtime contracts](../../docs/cross-cutting-contracts.md) for identity,
company capabilities and hosted isolation.

Company task assignments are an additive company-bound task subtype, separate
from private ordinary and Qonto tasks. Their signed operations, exact inbound coverage,
closed audit and assignment-bearing join refusal are described by the
[assignment contract](features/task-assignment.md); verification belongs to the
[delivery plan](../../docs/execution-plans/2026-10-08-explicit-task-assignment.md).

The component map below retains legacy CLI names. Current paid admission,
semantic memory writes and authenticated transports are specified by the linked
feature contracts rather than the historical inline tool descriptions.

## System Map

```
zylch/
├── cli/                  # CLI entry point (click)
│   ├── main.py           # Click group: init, process, sync, dream, tasks, status, telegram
│   ├── setup.py          # zylch init wizard (LLM → Email → WA → Telegram → MrCall)
│   ├── chat.py           # Interactive REPL (slash commands + NL + dashboard)
│   ├── commands.py       # Direct command shortcuts (process, sync, tasks, status)
│   ├── profiles.py       # Multi-profile support (select, activate, lock)
│   └── utils.py          # Shared helpers (load_env, get_owner_id)
│
├── services/             # Business logic (stateless)
│   ├── chat_service.py   # Chat message processing, LLM orchestration
│   ├── chat_session.py   # Session state management
│   ├── command_handlers.py # Slash command dispatch (/sync, /tasks, /agent, etc.)
│   ├── command_matcher.py  # NL-to-command matching (fastembed)
│   ├── process_pipeline.py # /process: sync → WA → memory → tasks pipeline
│   ├── dream.py          # Dream system: background memory consolidation (4 phases)
│   ├── digest.py         # Proactive digest builder (tasks, gaps)
│   ├── sync_service.py   # Email + MrCall sync orchestration
│   ├── unified_conversation.py # Multi-channel conversation timeline
│   └── job_executor.py   # Background job runner (REPL mode)
│
├── email/                # Archived email + native mailbox operations
│   ├── imap_mailbox.py  # Primary mailbox drafts, recoverable Trash and Sent reads
│   ├── imap_mailbox_smtp.py # One raw SMTP submission using the mailbox app password
│   └── imap_client.py    # IMAP/SMTP client with auto-detect presets
│
├── whatsapp/             # WhatsApp (neonize/whatsmeow)
│   ├── client.py         # WhatsApp client (QR login, send, receive)
│   └── sync.py           # WA sync service (messages + contacts to SQLite)
│
├── telegram/             # Telegram bot interface
│   └── bot.py            # Long-polling bot, bridges to ChatService
│
├── storage/              # Data access layer (SQLite)
│   ├── database.py       # Two SQLite files per profile — zylch.db (mail, tasks, tokens) + the company memory store — bound per table
│   ├── migrations.py     # Idempotent single-owner migration runner (schema_version, backup, <db>.migrate.lock)
│   ├── step_*.py         # Steps: 0001_company_key, 0002_memory_split (profile); 0001_identifiers_company_unique (store)
│   ├── models.py         # 20+ ORM models (incl. EmailBlob, CalendarBlob, WhatsAppBlob, PersonIdentifier)
│   └── storage.py        # Storage class (CRUD, upserts, search)
│
├── tools/                # LLM tool definitions
│   ├── base.py           # Tool, ToolResult, ToolStatus base classes
│   ├── session_state.py  # SessionState (runtime context)
│   ├── factory.py        # ToolFactory (tool registry)
│   ├── gmail_tools.py    # Archived search + engine-owned native mailbox draft operations
│   ├── email_sync_tools.py # Email sync tools
│   ├── email_sync.py     # EmailSyncManager (IMAP incremental)
│   ├── email_archive.py  # Email archive manager
│   ├── contact_tools.py  # Contact/task/memory search (SearchLocalMemoryTool returns blob_id)
│   ├── create_memory_tool.py # Create NEW memory blob under user:<company key>
│   ├── update_memory_tool.py # Update EXISTING blob — requires exact blob_id + new_content
│   ├── read_email_tool.py    # Read email by id
│   ├── read_document_tool.py # Read document (platform-aware paths)
│   ├── download_attachment_tool.py # Download email attachment
│   ├── run_python_tool.py    # Execute Python in sandbox
│   ├── crm_tools.py      # CRM + compose email tools
│   ├── whatsapp_tools.py # WhatsApp LLM tools
│   ├── starchat.py       # StarChat/MrCall HTTP client (channel)
│   ├── call_tools.py     # Phone call tools (via StarChat)
│   ├── sms_tools.py      # SMS tools (via StarChat)
│   ├── calendar_sync.py  # Calendar sync (pending CalDAV)
│   ├── pipedrive.py      # Pipedrive CRM tools
│   ├── web_search.py     # Web search for enrichment
│   └── config.py         # Tool configuration

# Memory tool contract (2026-04-21): the LLM — not the tool — decides which
# blob to update. update_memory takes an exact blob_id (never searches); the
# LLM first calls SearchLocalMemoryTool, picks a blob_id, then calls either
# update_memory(blob_id, new_content) or create_memory(content). No hardcoded
# rules, no fuzzy/substring match inside the tool.
│
├── agents/               # AI agents
│   ├── base_agent.py     # Base agent class
│   ├── emailer_agent.py  # Email composition agent
│   ├── task_orchestrator_agent.py # Task detection orchestration
│   └── trainers/         # Prompt generation
│       ├── base.py       # Base trainer
│       ├── emailer.py    # Emailer prompt trainer
│       ├── task_email.py # Task prompt (incremental, auto after sync)
│       └── memory_email.py # Memory prompt (PERSON priority)
│
├── memory/               # Entity memory system — one store per company key
│   ├── company_key.py    # MEMORY_KEY mint/validate; namespace families (user/facts by key, template/prefs by owner)
│   ├── scope.py          # blob_visible — the one visibility predicate every memory path applies
│   ├── store.py          # ~/.zylch/memory/<key>.db: open/create by provenance, memory_meta (self-notion, mutation_seq, last_sweep_seq)
│   ├── join.py           # memory.join — fenced cutover of a profile into another key's store, rebind in-process
│   ├── join_import.py    # The join's import: one mechanical transaction per store, idempotent by row
│   ├── join_recover.py   # The join's crash states, at boot and at every join, under the profile's join lock
│   ├── rebuilds.py       # Identifier reindex and source-link rebuild, inside a digest guard
│   ├── blob_storage.py   # Blob CRUD (embeddings as BLOB), compare-and-swap updates
│   ├── blob_commits.py   # The permit-guarded committed writers: semantic_create / semantic_update / semantic_merge
│   ├── embeddings.py     # fastembed (ONNX, 384-dim)
│   ├── hybrid_search.py  # Hybrid search over eligible rows: index load, text search, hydration
│   ├── vector_index.py   # InMemoryVectorIndex
│   ├── eligibility.py    # Which facts-family rows an ordinary read may return
│   ├── blob_versions.py  # A retained version under every rewrite; restore; the retention policy and sink report
│   ├── mnemonic/         # The semantic write boundary: events, role, validator, commit, journal, ingestion (features/mnemonic-*.md)
│   ├── consolidation.py  # Consolidation — the one removing operation: follow-up replay, retention, pairs through the harness
│   ├── clusters.py       # The entity family clustered by identity (union-find), sinks and restricted rows left out
│   ├── llm_merge.py      # The merge-routed client pairs are decided with (decide_pair) and the merge-gate canary
│   ├── pattern_detection.py # Pattern extraction
│   ├── text_processing.py # Text normalization
│   └── config.py         # Memory configuration

# Cross-channel person identity (Phase 1, whatsapp-pipeline-parity, 2026-05-08):
# `person_identifiers(company_key, kind, value, blob_id)` — unique per
# company, `owner_id` as provenance — indexes structured identifiers
# (email/phone/lid) parsed from each blob's `#IDENTIFIERS` block.
# Ingestion (`memory/mnemonic/ingestion.py`) asks it with each extracted
# entity's own identifiers, never the sender's, and the semantic commit
# replaces a blob's rows on every UPDATE; consolidation clusters via
# union-find on these tuples (+ Name fallback). Helpers
# `_parse_identifiers_block` / `_normalise_phone` live in `workers/memory.py`.
# A MERGE commit re-creates the donor's email / calendar / WhatsApp links on
# the keeper and replaces its identifiers from the merged text; the alias
# resolves the donor's id, and a recorded follow-up re-points the committing
# profile's task_items.sources.blobs. Consolidation runs at the end of every
# update's memory stage when the store changed since the last sweep
# (`memory_meta.mutation_seq` vs `last_sweep_seq`), once per company under
# `<store>.sweep.lock`; the Settings button and `zylch memory-sweep` force it.
│
├── llm/                  # LLM client
│   ├── client.py         # LLMClient (direct Anthropic/OpenAI SDK; "mrcall" → MrCallProxyClient)
│   ├── proxy_client.py   # MrCallProxyClient — anthropic-shaped client over mrcall-agent's
│   │                     # /api/desktop/llm/proxy (Firebase JWT auth, SSE → Message reconstruct,
│   │                     # typed exceptions: MrCallInsufficientCredits/AuthError/ProxyError)
│   ├── providers.py      # Provider config (models, features, is_metered flag)
│   └── exceptions.py     # LLM error types
│
├── api/                  # Compatibility shim
│   └── token_storage.py  # Delegates to Storage methods
│
├── workers/              # Background processors
│   ├── memory.py         # Memory extraction worker
│   └── task_creation.py  # Task detection worker
│
├── utils/                # Utilities
│   ├── auto_reply_detector.py # Email auto-reply detection
│   └── encryption.py     # Fernet encryption for credentials
│
└── config.py             # Pydantic Settings (from profile ~/.zylch/.env)
```

## Mailbox drafts

The [mailbox contract](../../docs/mailbox-drafts.md) uses current IMAP draft
identities through `services/mailbox_drafts.py` and `email/imap_mailbox.py`.
Desktop, MCP, chat and kernel requests share those operations. SQLite stores
body-free request identities in `storage/mailbox_operations.py`; it stores no
editable draft copy. IMAP reads current conversations, drafts and Sent as well
as the synced archive. SMTP sends the current saved MIME with an engine-generated
Message-ID. Scheduled direct replies create no intermediate draft. Migration
discards the legacy store and preserves uncertain sends without provider writes.
Existing primary-mailbox app passwords provide authentication; Gmail OAuth is
not required. Installed versions and remaining acceptance belong to
[active context](active-context.md) and the governing delivery plan.

## Data Flow

```
User
  → zylch CLI (click) or Telegram bot
  → command_handlers.py (slash commands) or chat_service.py (LLM)
  → tools execute (IMAP, neonize, StarChat, memory search)
  → Storage (SQLite) ← → fastembed (embeddings)
  → response printed to terminal or sent to Telegram
```

### Process Pipeline (`zylch process`)
```
[1/5] Email sync (IMAP → SQLite, incremental)
[2/5] WhatsApp sync (connect → history → contacts → disconnect)
[3/5] Memory extraction (LLM → entity blobs, auto-trains on first run)
[4/5] Task detection (LLM → task items, auto-trains on first run)
[5/5] Show action items
```

## Multi-Channel Architecture

| Channel | Protocol | Implementation |
|---------|----------|---------------|
| Email | Primary IMAP/SMTP uses profile `EMAIL_PASSWORD`. Additional IMAP synchronization uses encrypted stored mailbox passwords. | `zylch/email/mailboxes.py`, `zylch/email/imap_client.py`, `zylch/email/imap_mailbox.py`; [mailbox contract](../../docs/mailbox-drafts.md) |
| WhatsApp | neonize (whatsmeow) | `zylch/whatsapp/client.py` — QR login, sync on demand |
| MrCall | StarChat HTTP with Firebase identity | `zylch/tools/mrcall/starchat_firebase.py` |
| Telegram | python-telegram-bot | `zylch/telegram/bot.py` — bot interface (long-polling) |
| Google Calendar | Separate read-only OAuth grant | `zylch/rpc/google_actions.py` wires `google.calendar.connect` and `google.calendar.status`; [identity and consent](../../docs/cross-cutting-contracts.md#identity-firebase--added-2026-05-02) |
| CalDAV calendar sync | CalDAV | Planned |

## Interfaces

| Interface | Command | How |
|-----------|---------|-----|
| CLI REPL | `zylch -p user@example.com` | Interactive chat with slash commands |
| CLI Process | `zylch -p user@example.com process` | Full pipeline (sync + AI) |
| CLI Sync | `zylch -p user@example.com sync` | Fetch only (no AI) |
| Telegram | `zylch telegram` | Bot, bridges to ChatService |

## Profile System

- Firebase profiles stored in `~/.zylch/profiles/{firebase_uid}/`
- Each profile has `.env`, `zylch.db`, `profile.lock`; the `.env` carries `MEMORY_KEY` (+ `MEMORY_KEY_SOURCE`: `mint` | `provision` | `join`), which selects the company memory store
- `create_memory`, `update_memory`, the task solve, `/memory store`, the four ingestion channels (pipeline and background job), the fact and rule stores and correction learning write company memory through the semantic commit only, and every rewrite retains the replaced text in `blob_versions`; no setting selects a writer. See [mnemonic commit](features/mnemonic-commit.md)
- CLI `-p/--profile` option for explicit selection
- Auto-selects if only one profile exists
- Exclusive locking via `flock` (write commands)
- Profile matching is exact only — no substring/fuzzy

## Storage

- **Engine**: SQLite with WAL mode, foreign keys enabled
- **Location**: `~/.zylch/profiles/<firebase_uid>/zylch.db` (mail, tasks, tokens, sync cursors) + `~/.zylch/memory/<MEMORY_KEY>.db` (the memory tables: blobs, sentences, email/calendar/whatsapp links, identifiers, meta, fact history, aliases), one store per company shared by every profile with the key; a store is created only by mint, migration or provisioning — a typed key opens an existing store or is refused
- **Models**: 20+ (Email, Blob, BlobSentence, TaskItem, OAuthToken, WhatsAppMessage, WhatsAppContact, MrcallConversation, EmailBlob/CalendarBlob/WhatsAppBlob join tables, PersonIdentifier index for cross-channel identity, etc.)
- **Embeddings**: stored as LargeBinary (BLOB), loaded into numpy for search
- **No pgvector**: cosine similarity computed in-memory via numpy
- **Migrations**: `storage/migrations.py` — idempotent steps recorded in `schema_version`, one owner at a time (`<db>.migrate.lock`), SQLite backup before a destructive step; new tables via `Base.metadata.create_all()`
- **A live database is never opened as a plain file.** This covers `zylch.db`, the company memory store, `whatsapp.db`, `sessions.db` and their `-wal`, `-shm` and `-journal` files. On Linux and macOS, closing any descriptor of a file drops every POSIX lock the process holds on it. A second process then finds no user of the database and deletes the WAL while the engine still writes into it. Copying, hashing, reading or uploading such a file counts as opening it. Use `os.stat` for existence, type and size, and the engine's SQLite library for content; snapshots go through `backup_sqlite`. `whatsapp.db` belongs to the SQLite library inside neonize, so Python's `sqlite3` is a second library there and `zylch/whatsapp/session_db.py` reads it from a child process.
- **No read outlives a pooled connection's checkout.** SQLite holds a connection's read snapshot while any of its statements is unfinished, and a write over that connection then fails at once with `database is locked` after another connection commits. Every pooled engine is built by `storage/sqlite_engine.py`, which closes a connection's cursors when it returns to the pool, so a result is read inside its connection or session.
- **WhatsApp session**: `~/.zylch/whatsapp.db` (neonize, separate from profile DB)

## Dependencies

```
click               CLI framework
sqlalchemy          ORM (SQLite backend)
fastembed           Embeddings (ONNX, no PyTorch)
numpy               Vector math
httpx               HTTP client (StarChat, APIs)
anthropic           Anthropic SDK (direct)
openai              OpenAI SDK (direct)
neonize             WhatsApp (whatsmeow wrapper)
python-telegram-bot Telegram bot interface
rich                Terminal formatting
cryptography        Fernet encryption
pydantic-settings   Configuration
beautifulsoup4      HTML parsing
python-dotenv       .env loading
apscheduler         Background scheduling
```
