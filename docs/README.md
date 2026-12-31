# MrCall Desktop — monorepo docs

<!-- doc-scope:start -->
Scope: the router for the documents under `docs/` — the ones that span
`engine/` and `app/` or describe the repository as a whole. It navigates and
nothing else: the repo's layout, roles and ownership live only in the index
file ([`../AGENTS.md`](../AGENTS.md)), and cross-cutting volatile state only in
[`active-context.md`](active-context.md).
<!-- doc-scope:end -->

This directory holds documentation that **spans the whole monorepo** —
things that touch both `engine/` and `app/`, or describe the repository
as a whole.

The repo has three parallel doc trees, mirroring the three index files. Each tree owns one concern; cross-cutting state lives here.

| If the doc is about… | It belongs in… |
|----------------------|----------------|
| The Python engine (CLI, channels, memory, storage, internal architecture, features, QA) | [`../engine/docs/`](../engine/docs/) |
| The Electron app (UI, packaging, IPC client side, electron-builder quirks, sidecar spawn from main process) | [`../app/docs/`](../app/docs/) |
| **Both** subsystems together (release process, JSON-RPC contract between sidecar and renderer, brand / rename rollout, monorepo conventions) | here, in `docs/` |

## Index

- [Mail analysis on the operator's subscription](briefs/2026-12-24-analysis-on-subscription.md) — the engine
  keeps its pipeline and a job answers its model calls with Claude Code, with no paid call.
- [Plan: analysis on subscription](execution-plans/2026-12-24-analysis-on-subscription.md) — milestones, jail trial and rollback for that brief
- [Hosted builds carry neonize 0.12.4 or newer](execution-plans/2026-12-24-whatsapp-neonize-floor.md)
  — brief and plan: WhatsApp refuses an old client version, and a refusal is reported.
- [A retired saved model never blocks a profile](briefs/2026-12-17-saved-model-retirement.md)
  — saved models give way to the role table once the price snapshot drops them,
  and the hosted profiles hold no hand-written models;
  [delivery plan](execution-plans/2026-12-17-saved-model-retirement.md).

- [Reading who is in company memory](briefs/2026-12-17-memory-list-rpc.md) — a free,
  read-only, paged listing of the people and companies an operator can read from
  outside Desktop; [delivery plan](execution-plans/2026-12-17-memory-list-rpc.md).

- [Product memory quality](briefs/2026-12-03-memory-quality.md) — start with the
  [verification and repair plan](execution-plans/2026-12-03-memory-quality.md)
  for stored knowledge, retrieval from cards alone, correction and consolidation.
  The [paused R5 measurement](execution-plans/2026-12-15-r5-evidence-coverage.md)
  covers answers that can also use original documents.
- [R5 release criterion and judging model](briefs/2026-12-09-r5-release-criterion.md) — the judging stages of the company-answer chain move to a reliable model, and the fleet release gate is no unsupported statement, primary-source retrieval and twenty installed answers measured against the installed baseline. The [release plan](execution-plans/2026-12-09-r5-release-criterion.md) names the stage models, milestones and spend.

- [CHAT rule creation after local search](briefs/2026-12-12-chat-rule-replay.md)
  and its [qualification plan](execution-plans/2026-12-12-chat-rule-replay.md)
  cover the native rule replay. The [search guidance repair](briefs/2026-12-12-chat-search-purpose.md)
  and its [delivery plan](execution-plans/2026-12-12-chat-search-purpose.md)
  separate working rules from contact searches for R5 qualification.
  The [R5 release brief](briefs/2026-12-13-r5-chat-release.md) and
  [delivery plan](execution-plans/2026-12-13-r5-chat-release.md) cover
  the query limit, deadline evidence, publication and hosted rollout.

- [Guided outbound calls](../engine/docs/features/outbound-calls.md) — approval, call-specific fields and [two-voice TEST acceptance](execution-plans/2026-12-03-guided-outbound-fixes.md).

- [Mailbox draft contract](mailbox-drafts.md) — shared engine operations, exact IMAP identity, SMTP sending and replay. The [brief](briefs/2026-11-23-mailbox-drafts.md) defines acceptance. The [mailbox delivery plan](execution-plans/2026-11-23-mailbox-drafts.md) records installed evidence and remaining acceptance. [Legacy retirement](mailbox-draft-migration.md) covers migration and rollback.

- [Flat private reply decisions](briefs/2026-11-25-flat-reply-decisions.md) and
  [installed verification](execution-plans/2026-11-25-flat-reply-decisions.md)
  — one strict private representation for mailbox drafts and direct sends.

- [Scheduled draft preparation across mailboxes](briefs/2026-12-24-scheduled-mailbox-scope.md) — [delivery and remaining scheduled acceptance](execution-plans/2026-12-24-scheduled-mailbox-scope.md).
- [Assignment reads in a multi-mailbox profile](briefs/2026-11-22-assignment-mailbox-scope.md) and their [delivery plan](execution-plans/2026-11-22-assignment-mailbox-scope.md).
- [Stripe test installer](execution-plans/2026-10-16-stripe-test-installer.md) — isolated test candidate, source checks and unverified installed acceptance; [brief](briefs/2026-10-16-stripe-test-installer.md).
- [Stripe startup recovery](execution-plans/2026-10-16-stripe-startup-recovery.md) — bounded Settings startup, session recovery and replacement test installer; [brief](briefs/2026-10-16-stripe-startup-recovery.md).

- [Cross-cutting runtime contracts](cross-cutting-contracts.md) — identity, shared company memory with separate profile users, hosted isolation and LLM billing; operating rules remain in AGENTS.md.

- [Qonto connection](briefs/2026-10-04-qonto-connection.md) — native Desktop setup and engine-owned financial source; [development plan](execution-plans/2026-10-04-qonto-connection.md), including the authorized support-only rollout.
- [Qonto IPC](qonto-ipc.md) — native bank methods, managed chat history and verification boundaries.
- [Qonto bootstrap removal](briefs/2026-10-08-qonto-bootstrap-removal.md) — typed login and key as the only Qonto credential source, and what Desktop `v0.1.56` does against it; [plan and evidence](execution-plans/2026-10-08-qonto-bootstrap-removal.md).
- [Additional mailboxes and PEC](../engine/docs/features/mailboxes.md) — multiple IMAP sources, PEC envelope extraction and Desktop Settings; [original plan](execution-plans/2026-09-30-pec-net-mailbox-integration.md).
- [PEC and Qonto next-release integration](execution-plans/2026-10-05-mailboxes-qonto-release-integration.md) — combined source, migration/auth verification and shared-main delivery; no installer or hosted rollout.
- [GPT-Live customer-service channel](brief/2026-09-23-gpt-live-engine-integration.md) — incoming calls with asynchronous company memory first; agent configured by cs-operator. [Four-milestone plan](execution-plans/2026-09-23-gpt-live-engine-integration.md); repeatable integrations and outbound support follow.
- [Desktop voice alpha UX](briefs/2026-09-25-desktop-voice-assistant-alpha-ux.md) — customer setup and preview journey; the [original pilot plan](execution-plans/2026-09-25-desktop-voice-assistant-alpha-ux.md) is superseded by the existing-business test input.
- [Production voice pilot brief](briefs/2026-09-27-cafe124-voice-daemon.md) — one-number GPT-Live alpha in the existing `production@` daemon; [execution plan](execution-plans/2026-09-27-cafe124-voice-daemon.md) completed for the scoped manual/identity/archive and source-grounded service-answer gates.
- [Shared company knowledge for GPT-Live](briefs/2026-09-28-voice-company-knowledge.md) — approved brief for shared sources, initial company context and detail retrieval; [reviewed execution plan](execution-plans/2026-09-28-voice-company-knowledge.md) with source authority and caller disclosure as its first gate.
- [Telephone source migration](briefs/2026-10-01-telephone-notes-source-is-phone-md.md) — production uses stored `phone.md`; [execution and review](execution-plans/2026-10-01-telephone-notes-source-is-phone-md.md), including the operator’s migrated reader; [initial Astra review](evaluations/2026-10-01-astra-company-instructions-migration-review.md) and [APPROVED P1 repair](evaluations/2026-10-01-astra-instruction-write-denial-rereview.md).

- [Complete selected-case review](evaluations/2026-09-16-reviewed-model-comparison.md) — all 60 selected cases / 240 outputs, concrete errors, separate uncertainty and measured costs.
- [Disputed case evidence](evaluations/2026-09-16-disputed-case-review.md) — exact source/model excerpts, equal Opus/K3 criteria and withdrawn operational-error claims.
- [Grading correction](evaluations/2026-09-16-grading-correction.md) — corrected company facts, concrete payment evidence, revised labels and withdrawn quality recommendations.
- [K3 reasoning comparison](evaluations/2026-09-16-k3-reasoning-quality.md) — controlled disabled/max reasoning quality, observed costs and deployment boundary.
- [Controlled model comparison](evaluations/2026-09-15-controlled-model-quality.md) — 360-response role-specific quality, costs, compatibility and deployment decision.

- [OpenRouter credits](briefs/2026-09-13-openrouter-credits.md) — payment/model boundaries and [delivery plan](execution-plans/2026-09-13-openrouter-credits.md).
- [Model comparison](evaluations/2026-09-13-openrouter-models.md) — blinded synthetic evidence and limitations.
- [Actual-prompt comparison](evaluations/2026-09-15-real-engine-prompts.md) — K3/GLM source-grounded checks, availability and prompt corrections.

- [Desktop setup to operator workspace](briefs/2026-09-10-desktop-to-operator-onboarding.md) — historical coding-agent delivery and remote design. See [operator data flows](operator-data-flows.md) and the [mailbox draft contract](mailbox-drafts.md) for current backend scope.
- [Desktop, MCP and daemon data flows](operator-data-flows.md) — current scoped backend flow and authority boundaries, with earlier prototype sequences kept as historical design.
- [Chat approval isolation](briefs/2026-09-10-chat-approval-isolation.md) — scoped existing cross-client approval defect and acceptance criteria.
- [`active-context.md`](active-context.md) — cross-cutting living snapshot, including hosted release and rollback bindings: `State now` / `Unresolved` / `Next`, nothing else
- [`active-context-archive.md`](active-context-archive.md) — dated narrative pruned out of the living snapshot
- [`ipc-contract.md`](ipc-contract.md) — the JSON-RPC method surface between `app/src/main/` and `engine/zylch/rpc/`
- [`remote-backend.md`](remote-backend.md) — running the engine as a remote daemon (mrcalld, per-uid sockets, Caddy/TLS), operator guide + runbook
- [`briefs/2026-09-08-shared-company-memory-implementation.md`](briefs/2026-09-08-shared-company-memory-implementation.md) — shared company memory: the key, per-family scope, one store per company, join; plan in [`execution-plans/2026-09-08-shared-company-memory-implementation.md`](execution-plans/2026-09-08-shared-company-memory-implementation.md), host operations in `remote-backend.md` ("Shared company memory on the host")
- [`harness-backlog.md`](harness-backlog.md) — cross-cutting enforcement / tooling gaps
- [`claude-agent-sdk-analysis.md`](claude-agent-sdk-analysis.md) — evaluation of the Claude Agent SDK against the engine's own agent loop
- [`briefs/`](briefs/) — the what/why half of a work trace, paired with the execution plan of the same `YYYY-MM-DD-<slug>`
- [`execution-plans/`](execution-plans/) — workstreams that span both subsystems, one file each, `status:` in the frontmatter
- `.doc-profile` — doc-harness configuration (leaf mode, `AGENTS.md` as the project index and managed v9 harness entry point)

The current installer matrix, tag/dispatch publication, signing and notarization
rules live in the [installer workflow](../.github/workflows/release.yml).
The [mailbox delivery plan](execution-plans/2026-11-23-mailbox-drafts.md) records
actual release evidence. The [April release/rename plan](execution-plans/release-and-rename-l2.md)
retains its historical matrix and naming decisions.

Engine-side and app-side counterparts (worth knowing about from
anywhere in the repo):

- [`../engine/docs/active-context.md`](../engine/docs/active-context.md) — engine-side "what's working / in-flight"
- [`../engine/docs/ARCHITECTURE.md`](../engine/docs/ARCHITECTURE.md) — engine system map
- [`../engine/docs/CONVENTIONS.md`](../engine/docs/CONVENTIONS.md) — engine code style, logging, security patterns
- [`../app/CLAUDE.md`](../app/CLAUDE.md) — app-side index (long-form until `app/docs/` fills in)

- [Coding-agent workspace setup guide](operator-setup.md) — the existing local/developer workspace installation and independent AI controls; daily remote MCP users follow the operator data-flow contract.

- [Shared written project memory](briefs/2026-09-10-shared-project-memory.md) — engine-owned project records and kernel workflows; [execution plan](execution-plans/2026-09-10-shared-project-memory.md).

- [Daily LLM budget and spend incident](briefs/2026-09-11-daily-llm-budget.md) — [implementation plan](execution-plans/2026-09-11-daily-llm-budget.md) and [engine spending contract](../engine/docs/features/daily-llm-budget.md).

- [Operator versus engine AI: models, costs and pauses](operator-setup.md#ai-execution-and-controls).

- [Desktop/kernel hardening closure](execution-plans/2026-10-07-desktop-kernel-hardening-closure.md) — local contract/gate evidence, historical dispositions and explicit remaining owners; [brief](briefs/2026-10-07-desktop-kernel-hardening-closure.md).
- [RPC call inventory](rpc-contract-inventory.json) — generated names, payload keys and declared types; limits and verification in [IPC contract](ipc-contract.md#parameter-contract--what-the-dispatcher-refuses).

- [Company task assignments](../engine/docs/features/task-assignment.md) — local implementation and approval/source boundaries; [brief](briefs/2026-10-08-explicit-task-assignment.md) and [delivery plan](execution-plans/2026-10-08-explicit-task-assignment.md).
- [Human thread-assignment gaps](../engine/docs/features/human-thread-ownership-gaps.md) — original requirements and selected mechanism; current verification status belongs to the delivery plan.

- [Contextual email assignment enforcement](execution-plans/2026-10-08-contextual-email-assignment-guard.md) — local unreleased guard, exact caller binding and verification; [brief](briefs/2026-10-08-contextual-email-assignment-guard.md).

- [MrCall company sharing](execution-plans/2026-10-08-mrcall-company-memory-sharing.md) — authorized fenced join, authenticated shared reads and private-data preservation; [brief](briefs/2026-10-08-mrcall-company-memory-sharing.md).

- [Current-main operator MCP integration](execution-plans/2026-11-06-operator-mcp-main-integration.md) — isolated guard-preserving source integration; [brief](briefs/2026-11-06-operator-mcp-main-integration.md).

- [Retained dev1 operator source build](operator-source-build.md) — fixed historical paired packages and their verification limits; the [mailbox contract](mailbox-drafts.md) owns the current candidate.

- [Engine-owned mail sync](briefs/2026-11-18-engine-owned-mail-sync.md) — a free mail loop in the hosted daemon, so a client that only reads an engine finds a current archive; [execution plan](execution-plans/2026-11-18-engine-owned-mail-sync.md).

- [One build for every hosted engine](briefs/2026-11-19-one-hosted-engine-build.md) — how the united hosted package is composed and what it changes for each unit; its [execution plan](execution-plans/2026-11-19-one-hosted-engine-build.md) is superseded and keeps the per-unit procedures.

- [Main is the hosted line](briefs/2026-11-20-main-is-the-hosted-line.md) — hosted release policy and the three-day hold on a thread a member answered by hand. The [hosted-line plan](execution-plans/2026-11-20-main-is-the-hosted-line.md) records unit bindings and rollback at that delivery. The [mailbox delivery plan](execution-plans/2026-11-23-mailbox-drafts.md) records the installed mailbox candidate.
- [An unsent draft is never stored as a mail we sent](execution-plans/2026-12-24-draft-not-sent.md) — brief and plan: evidence, exclusion at sync, repair of stored rows.
- [Assignment mailbox diagnostics](briefs/2026-11-22-assignment-mailbox-diagnostics.md) and [verification plan](execution-plans/2026-11-22-assignment-mailbox-diagnostics.md) cover mailbox identification when a profile fails its membership check.
