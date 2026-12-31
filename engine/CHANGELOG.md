# Changelog

## [0.1.57.dev97] - 2026-12-31 (unreleased)

- Scheduled draft callers can negotiate `scheduled_missing_source_hold: 1`.
  A complete, stable provider observation that proves the exact source absent
  from the eligible mailbox inventory returns `mailbox_source_missing` with
  `effect_certainty: not-dispatched`, allowing kernel v0.82.0 to hold that
  conversation and continue independent work.
- Incomplete, contradictory or unrecognized provider evidence retains the
  existing failure path and a finite diagnostic cause in private attribution.
  Recovery preserves the admitted operation and reservation identities. A
  pre-admission hold creates no operation. Direct sends and callers without
  the negotiated option retain their existing contract.

## [0.1.57.dev96] - 2026-12-30

- Independent marked assignment projections use bounded exact-root Sent observation entries.
  Supporting callers negotiate `scheduled_projection_parallelism: 4`; each root retains fresh
  provider verification and exact Sent recovery remains serialized.
- Recovery preserves the hold when a Sent witness disappears; reopened conversations preserve
  verified ancestry of a reply to covered inbound, including inherited legacy references.
- An exact `COLLEAGUE_ADDRESSES` roster excludes colleague mail from customer and scheduled
  source classification. Scheduled mailbox preflight and the final mailbox-effect check
  detect real replies to the latest customer's message. A newly proved answer leaves a
  not-dispatched receipt. Supporting engines advertise `scheduled_colleague_answers: 1`.
  Scheduled callers with active rosters bind the normalized digest; mismatch
  at admission or drift before the mailbox effect is refused without dispatch.
  The roster grants no sending identity.
- Company-memory join protects keys beginning with a dash with an option delimiter.

## [0.1.57.dev95] - 2026-12-25

- Scheduled draft callers negotiate copy-aware read scope; unmarked callers retain their
  existing read contract.
- Legacy exact Message-ID task sources resolve against owner-scoped stored mail.
- A marked projection can restore one verified missing Sent archive row without
  modifying existing mail or the sync cursor; unavailable evidence stays held.
- Scheduled evidence refusals retain bounded diagnostic causes without message contents.
- Hosted release published and installed on the four operator-reading engines on 25 December.

## [0.1.0] - 2026-04-01

### Standalone Transformation
- **Complete rewrite** from SaaS to local CLI tool
- PostgreSQL replaced with SQLite (WAL mode, 13 models)
- Gmail OAuth replaced with IMAP/SMTP (auto-detect presets)
- FastAPI/Firebase removed, Click CLI added (init, sync, tasks, status, REPL)
- pgvector replaced with fastembed (ONNX, 384-dim) + numpy cosine similarity
- Packaging via pyproject.toml for pip/pipx install
- All config via `~/.zylch/.env` (Pydantic Settings)

### Features
- Email archive with IMAP incremental sync and FTS search
- Entity-centric memory with hybrid search and LLM reconsolidation
- Task detection (4-level urgency: CRITICAL, HIGH, MEDIUM, LOW)
- Incremental task prompt auto-generated after sync
- MrCall/StarChat channel adapter (contacts, calls, SMS)
- BYOK multi-provider LLM (Anthropic, OpenAI) via aisuite
- Semantic command matching via fastembed (no LLM API calls)
- Auto-sync on first chat message if last sync >24h

### Removed (SaaS-only)
- MrCall configurator agent (moved to mrcall-agent repo)
- Firebase authentication
- FastAPI server and REST API
- PostgreSQL, Alembic migrations
- Multi-tenant architecture (owner_id isolation)
- SendGrid, Vonage, Pipedrive integrations
- Docker/K8s deployment
- Sharing system
