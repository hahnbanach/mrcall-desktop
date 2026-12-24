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
([email archive](features/email-archive.md#key-features)); 1,750 drafts that earlier releases
stored are in `quarantined_draft_rows`, outside every reader of `emails`. The
[paused R5 measurement](../../docs/execution-plans/2026-12-15-r5-evidence-coverage.md)
owns its spending windows. IMAP and SMTP use
existing app passwords. Firebase and Calendar OAuth remain separate.

Actual legacy retirement discards 175 internal draft rows, clears 47 campaign
contacts and preserves 32 journal rows across seven databases. Exact Sent finds 93
of 118 original send identities; 25 remain uncertain with their original fences.
The migration publishes, deletes and sends zero provider messages. Both repeated
migration and exact writer/schedule fences pass. Saved models, daily limits,
profile configuration and parked voice are preserved.

The [mailbox delivery plan](../../docs/execution-plans/2026-11-23-mailbox-drafts.md)
retains the exact saved-body, Gmail A/B/C, replay and restart evidence.
The ordinary sent reply has no independent recipient observation. The
uninterrupted Gmail recipient edit through SMTP is unverified. The public
v0.1.57 Mac installer has signature and artifact evidence. The Apple
agreement prevents notarization.

The original 17-target instruction is complete conditionally: none is present
at the first new-route execution, zero messages move and the unrelated later
draft is preserved. Exact read-only reconciliation locates 14 originals in
recoverable Trash; three are not located. Their earlier disappearance has no
established actor or cause.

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

The two ordinary Café examinations retain one byte-identical draft and zero
sends. Ordinary support delivery retains one received/Sent reply, zero drafts
and unchanged same-key recovery and accounting. Both scheduled hold controls
pass without generation or dispatch. Strict provider structured output and
separate generation recovery are installed. The old failed support generation
remains fenced. The [memory plan](../../docs/execution-plans/2026-12-03-memory-quality.md)
owns gateway, free quote and ordinary operator evidence.

A retired saved model gives way to the role table, chat included
([model policy](features/daily-llm-budget.md#explicit-model-policy)). Support, Café 124
production and Mario's Café profile hold no hand-written models.

## Unresolved

- The profiles `YZNI…`, `ZwpL…`, `x59G…` and `HxiZ…` keep hand-written models in
  `.env`. Anthropic economy ranks no NARRATION model. One Support opus-5-5 source
  audit hit its 3,072-token output cap and is retried.

- 1,175 more stored rows of ours are in no mailbox and still count as our replies. Such a
  row can close a customer's open task and keep the customer's mail from ever becoming
  one. 1,008 of them are drafts; the second run of the
  [repair](../../docs/execution-plans/2026-12-24-draft-not-sent.md) moves these, and five
  more that alone make a conversation look answered. The rows of `ZwpL…` are not
  repaired, because its mailbox refuses the login. A paid call
  on Support was refused once with "budget ledger is unavailable"; the cause is
  unknown. A draft whose headers the server never delivers blocks a person's
  replies in that mailbox. `drafts.list` and scheduled preparation download the
  body of every draft. The [backlog](harness-backlog.md) holds the four.

- Kernel FULL and both public-tag installations pass. Gmail A/B/C terminal
  checks pass with the stated fixture, recipient and browser qualifications.
  Public installer asset verification passes; the primary delivery plan and
  external closure receipts retain completion/review state. The extra dev16 518 case
  fails; the separately verified ordinary reply does not change that outcome.
  Three older controlled messages retain exact recoverable Trash proof with
  unknown cause. The original-17 result remains zero moves, fourteen located
  and three unlocated.
- Main's broad test tree and RPC contract checks have recorded pre-existing
  failures, including Qonto finance rules that no hosted unit runs. Candidate
  focused checks do not claim that broad baseline is repaired.
- Six unit drop-ins sort after `tenant.conf`; reconcile returns 3. Profile
  changes, a base-checkout advance or an unattended system-library upgrade can
  restart the fleet without checking for a telephone call. DEBUG journal records include addresses.
- Kernel selection retains two conversations per tick and ordinary holds. The
  second Café tick identifies the same original and exact draft in bound review
  and its final explanation, with zero workset selections. Its incomplete
  Sent-body comparison does not establish clean existing-draft suppression.
- One Café intake has a retained 177-second observation against a 180-second
  caller wait. Three support assignment projections remain unknown. Those
  historical causes are not established by this delivery.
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
