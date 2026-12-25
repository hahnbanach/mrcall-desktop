# Active Context — Engine

<!-- doc-scope:start -->
Scope: current engine capabilities, verified deployment and unresolved work.
Durable references are routed by [README.md](README.md); historical snapshots
are preserved verbatim in [active-context-archive.md](active-context-archive.md).
<!-- doc-scope:end -->

## State now

The [mailbox draft implementation](../../docs/mailbox-drafts.md) runs on
all seven engines; [one table](../../docs/active-context.md#hosted-engines) names the
release of each. A [person's reply](../../docs/mailbox-drafts.md#public-paths)
(`services/person_reply.py`, capability `person_reply: 1`) returns one draft or
one named cause: certified mail, later mail, long threads and other drafts do not
stop it, the model's opinion that no reply is needed is returned beside the text,
and scheduled replies keep their checks. The read-only `memory.list`
([entity memory](features/entity-memory-system.md#listing-the-people-and-companies)) and the
[saved-model retirement](../../docs/execution-plans/2026-12-17-saved-model-retirement.md)
are in the same source. Mail sync stores no unsent Gmail draft
([email archive](features/email-archive.md#key-features)); 2,763 rows that earlier releases
stored, all but five of them proven drafts, are in `quarantined_draft_rows`, outside every
reader of `emails`. The
[paused R5 measurement](../../docs/execution-plans/2026-12-15-r5-evidence-coverage.md)
owns its spending windows. IMAP and SMTP use
existing app passwords. Firebase and Calendar OAuth remain separate.

Legacy draft retirement is complete across seven databases, with 25 uncertain
send identities retaining their original fences ([migration evidence](active-context-archive.md#2026-12-24--migration-mailbox-and-operator-acceptance-evidence)).

The ordinary dev16 recipient delivery and uninterrupted Gmail recipient edit
through SMTP remain unverified, and the Apple agreement blocks notarization ([mailbox delivery plan](../../docs/execution-plans/2026-11-23-mailbox-drafts.md)).

Of the 17 cleanup targets, none remain in Drafts, 14 are in recoverable Trash,
and three are unlocated with no established actor or cause ([evidence](active-context-archive.md#2026-12-24--migration-mailbox-and-operator-acceptance-evidence)).

Company assignments retain published Desktop v0.1.56 acceptance. Six company
profiles have trusted membership, root-owned verification trust and tenant-
inaccessible signing keys. Café shares one company store; MrCall support and
its peer share support's memory and projects. Ordinary mail, tasks and Qonto
remain private. No real task assignment is established by these source checks.
The contextual email/enrollment and typed Qonto candidates remain outside main;
`main-before-hosted-line-20261120` retains them.

All seven profiles use separate Unix users and enforced outbound allowlists.
Company stores use hashed paths and company groups. Self-serve provisioning
remains closed. Profile configuration, budgets and preparation controls
remain preserved. Support retains authenticated Qonto banking and
managed-answer acceptance; packaged GUI, provider comparison and live PEC
acceptance remain with their own plans.

Production telephone service remains parked without `--voice-config`; enabling
that listener fails admission and prevents the whole daemon from starting.
The retained telephone candidate reads revisioned `phone.md`, with handset and
archive evidence. Broader dialogue, repetition and latency acceptance remain
open. The configured test endpoint reaches production. The peer account has no
own operator schedule and its standing-instruction writes remain denied.

The hosted mail loop performs free email-only intake on its configured interval.
Read-only chat policy version 1 refuses mutations. Revisioned written projects,
shared entity memory and mailbox-specific encrypted secrets retain their
contracts. Mnemonic source is active on six company profiles, while M10 quality
and corpus acceptance remain separate. K3 personal-key acceptance passes;
funded credit acceptance and an isolated uncertain hold remain open.

Engine budgets cover engine API requests; clone Claude reasoning and kernel
classifiers have independent controls. Production's budget is USD 20/day and
its preparation is paused by an explicit pause;
Mario's Café profile (USD 15/day) and the two staff profiles (USD 5/day) keep
enabled, unpaused preparation.
No release check authorizes backlog generation. Support outbound calls retain
approval and prior authenticated conversation requirements.

Strict provider structured output and separate generation recovery are installed,
and the old failed Support generation remains fenced
([memory plan](../../docs/execution-plans/2026-12-03-memory-quality.md)).

A retired saved model gives way to the role table, chat included
([model policy](features/daily-llm-budget.md#explicit-model-policy)). Support, Café 124
production and Mario's Café profile hold no hand-written models.

## Unresolved

- The profiles `YZNI…`, `ZwpL…`, `x59G…` and `HxiZ…` keep hand-written models in
  `.env`. Anthropic economy ranks no NARRATION model. A Support opus-5-5 source audit is in retry
  after reaching its 3,072-token output cap.

- The closing step after mail sync relies on a qualifying stored reply without
  asking the mailbox whether it holds the reply ([mailboxes](features/mailboxes.md#sync-per-mailbox)).
  The stored-draft [repair](../../docs/execution-plans/2026-12-24-draft-not-sent.md) covers six profiles. `ZwpL…` remains unrepaired because its mailbox refuses login.
  The cause of one paid Support call refusal, "budget ledger is unavailable", remains
  unknown. The deployed dev92 engine still refuses a person's reply if one draft's
  headers are unavailable. The candidate engine allows a partial header inventory
  with a warning and preserves uncertain operations; release verification remains open.
  `drafts.list` and scheduled preparation download the body of every draft.
  The [backlog](harness-backlog.md) holds the remaining gaps.

- The extra dev16 518 case remains failed, and three older controlled messages
  have recoverable Trash proof with unknown cause ([mailbox delivery plan](../../docs/execution-plans/2026-11-23-mailbox-drafts.md)).
- Main's broad test tree and RPC contract checks have recorded pre-existing
  failures, including Qonto finance rules that no hosted unit runs. Candidate
  focused checks do not claim that broad baseline is repaired.
- Six unit drop-ins sort after `tenant.conf`; reconcile returns 3. Profile
  changes, a base-checkout advance or an unattended system-library upgrade can
  restart the fleet without checking for a telephone call. DEBUG journal records include addresses.
- Kernel selection allows two conversations per tick and retains ordinary holds,
  with clean existing-draft suppression unverified ([examination](active-context-archive.md#2026-12-24--migration-mailbox-and-operator-acceptance-evidence)).
- The cause of the 177-second Café intake against a 180-second caller wait and
  three Support assignment projections remain unknown ([evidence](active-context-archive.md#2026-12-24--migration-mailbox-and-operator-acceptance-evidence)).
- Native Sent search differs from Gmail's full Sent semantics. Superhuman
  reminders are classified as outside-person mail. Two staff profiles have
  recurrent reanalysis budget-window refusals; one staff IMAP login fails.
- The production voice-admission cause remains unknown. Wider voice detail,
  adverse cases, caller-history uniqueness and measured latency remain open.
- R5 is paused after ten installed observations. The owner windows are
  closed. The [memory plan](../../docs/execution-plans/2026-12-03-memory-quality.md)
  owns card accuracy, retrieval, prevention and historical maintenance.
- Fresh-account installed Desktop and Windows, Calendar, WhatsApp isolation,
  product chat and broad security review remain separate obligations. Refused
  company joins still show only the reason, without settling detail in the app.

## Next

1. Keep Gmail A/B/C terminal evidence and absent original operations
   preserved.
2. Retain verified public installer evidence under the primary delivery plan.
   Keep historical service pull receipts separate from current bindings.
3. Preserve saved budgets and pending receipt state. Compatible rollback
   preserves uncertain send identities and discarded drafts stay discarded.
4. Continue unrelated Qonto, PEC, mnemonic, billing and voice work only under
   its existing owner and acceptance boundary.
