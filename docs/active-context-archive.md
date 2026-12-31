## 2026-12-31 — Superseded hosted-engine documentation snapshot

This table is the only place that names the release of each engine. `dev94` is
`hosted-engine-0.1.57.dev94-cfcb2b4d30fc`, built from the tag
`hosted-engine-0.1.57.dev94` at commit `cfcb2b4d30fcd8d75dac2d38f62e1e073c9fe94c`. A person's reply answers mail of every mailbox
the profile has or had ([contract](ipc-contract.md#a-persons-reply)). The reply's
headers name that mail in plain text, however long its identifier is
([mailbox drafts](mailbox-drafts.md)). A sent reply closes its task at the next mail
sync, without a model, only when the stored conversation proves the answer
([mailboxes](../engine/docs/features/mailboxes.md)).
Mail analysis refused by the provider restarts by itself and can use a Claude subscription
([bounded preparation](../engine/docs/features/bounded-preparation.md)).
Every engine keeps the lock on its own databases
([caveats](remote-backend.md#caveats)) and carries `neonize` 0.12.4, with which
WhatsApp is connected on `HxiZ…`, the only engine that uses it.

| Engine | Profile | Release | Running since (UTC) | Rollback release |
|---|---|---|---|---|
| `9nXe…` | Support mailbox | `dev94` | 2026-12-25 11:23 | `dev93-664b9c31c062` |
| `Gn9I…` | Production mailbox | `dev94` | 2026-12-25 11:23 | `dev93-664b9c31c062` |
| `C06x…` | Company mailbox | `dev94` | 2026-12-25 11:07 | `dev93-664b9c31c062` |
| `YZNI…` | Staff mailbox | `dev94` | 2026-12-25 12:01 | `dev92-a1014486bc74` |
| `ZwpL…` | Staff mailbox | `dev94` | 2026-12-25 12:01 | `dev92-a1014486bc74` |
| `x59G…` | Company mailbox | `dev94` | 2026-12-25 11:07 | `dev93-664b9c31c062` |
| `HxiZ…` | Personal mailbox | `dev94` | 2026-12-25 12:01 | `dev92-a1014486bc74` |

Both rollback releases have disposable-engine acceptance. Each hosted engine has 15 minutes of
observation without database locks or reads open over 45 seconds. Both clones pass live draft
acceptance (20 and 67 stored conversations) and a controlled Reply-To exchange on dev94.
Installed FULL collaudo passes with kernel v0.79.0; both run in draft mode with four
conversations per workset.

## 2026-12-25 — Mailbox migration and acceptance evidence

All seven actual
databases have completed internal draft retirement with zero provider mutations.

Linux Desktop 0.1.57 has hosted sign-in and restart acceptance. The
[mailbox delivery plan](execution-plans/2026-11-23-mailbox-drafts.md) owns
the native draft, Gmail and public installer receipts, including the saved-body
and recipient-edit qualifications. Linux staging 0.1.58 retains a selected
model after restart. A signed 0.1.58 staging DMG opens on Apple Silicon and
starts its sidecar. An outstanding Apple agreement prevents notarization.

The original 17-target cleanup has zero remaining targets in Drafts. Fourteen
originals are in recoverable Trash and the whereabouts of three are unknown.

The [guided outbound acceptance](execution-plans/2026-12-03-guided-outbound-fixes.md)
covers real TEST calls from both calling voices through authenticated Desktop
chat. Realtime ends the call when it achieves the goal. Vonage enforces the
deadline while the GPT-Live caller is still in conversation.

- Ordinary dev16 acceptance does not include receipt by its uncontrolled
  recipient. Later installed ordinary-clone coverage remains with the
  [memory delivery plan](execution-plans/2026-12-03-memory-quality.md).

## 2026-12-24 — Before every engine carried a person's reply

Support runs `dev83-3ba8d3b55876`, which is `dev81` plus the acceptance of the
reasoning block the reply model always returns and the customer's Cc on a reply
a person asks for. Production and Mario run
`dev81-5c5ffe7b2ccf`, where every generated operator reply still refuses with
`incomplete_or_tool_generation_refused`. `dev81` is the
[company memory plan](execution-plans/2026-12-03-memory-quality.md)'s `dev79`
plus the free, read-only [memory listing](execution-plans/2026-12-17-memory-list-rpc.md)
an operator outside Desktop pages through with `cs rpc memory.list`, and the
[saved-model retirement](execution-plans/2026-12-17-saved-model-retirement.md).
Read through the MrCall workspace, Support's memory lists 1,482 people and
company records, matching an independent count of the store. A saved model the price snapshot no longer lists gives way to the role
table, and the three profiles' `.env` files hold no hand-written models. The
[R5 candidate](execution-plans/2026-12-15-r5-evidence-coverage.md) remains paused.
The source holds the flow for a reply a person asks for
([mailbox drafts](mailbox-drafts.md#public-paths), capability `person_reply: 1`):
one draft or one named cause. No engine runs it yet; its plan and release are
`2026-12-23-person-reply-never-refused.md` in the `cs-kernel` repository.
Four engines retain dev16. The owner test windows are closed and the
original daily limits are restored. Both operator clones use public HTTPS
`v0.76.1`. Café Production is the routed operator MCP profile.

Support's memory backlog continues under the [memory plan](execution-plans/2026-12-03-memory-quality.md);
the four `dev16` engines keep their saved models until promoted.

## 2026-12-16 — Support paused on a retired saved model

Production, Mario, and Support run `dev79-bf5fafa12e46` under the
[company memory plan](execution-plans/2026-12-03-memory-quality.md); the
[R5 candidate](execution-plans/2026-12-15-r5-evidence-coverage.md) remains paused.

Support's live LLM consolidation sweep awaits replacing retired model
`claude-sonnet-4-5` under the
[company memory plan](execution-plans/2026-12-03-memory-quality.md);
paused R5 and the four `dev16` engines remain untouched.

## 2026-12-12 — Earlier hosted bindings and CHAT qualification

Production, Mario and Support run dev73 from release `5a241caf`
(same tree as `b87e793e` on current main). Sonnet 5.5 handles the chain
after discovery. Rollback to `dea41953` is proven. The other four engines
run dev16 from `626d303d`. Both owners' test guards are closed with audits
retained. Both operator clones use public HTTPS `v0.76.1`. Café Production
is the routed operator MCP profile.

The [R5 release plan](execution-plans/2026-12-09-r5-release-criterion.md)
is blocked on CHAT qualification. The dev74 candidate remains off main.
Require reliable rule creation and exact deadline evidence before a new
qualification. The USD 1.454661 publisher remainder cannot admit dev74.
The twenty installed answers and four remaining switches are pending.
Two staff profiles need authenticated reads. The credits unit retains its
route check after the first post-switch chat reservation.

## 2026-12-11 — R5 before CHAT qualification

Production, Mario and Support run the R5 canary dev73 from main `5a241caf`,
whose answer chain runs on Sonnet 5.5 after discovery; rollback to `dea41953`
is proven. The other four hosted engines run dev16 from `626d303d`. Both
owners' test spending guards are closed with their audits retained; test
spend runs in short window guards. Both normal operator
clones use the public HTTPS `v0.76.1` installation. Café Production is the
routed operator MCP profile.

The [R5 release plan](execution-plans/2026-12-09-r5-release-criterion.md)
owns the next qualification and rollout steps. The dev73 trial original passed
the rubric and the safety criterion at USD 0.97 a turn, three times the
planning estimate. The CHAT role must be remeasured before the twenty
installed answers, because dev67 changed its tool schema. On December 11 the
operator raised the test authorization to USD 30 in total and allowed a
one-time December publisher exception of at most USD 2.0 for the CHAT
remeasurement. The MrCall
credits unit will ship without route evidence; its route check is owed once
it serves a chat turn.

## 2026-12-06 — Prior canary, clone and gateway evidence

Production, Mario and Support run the dev17 canary from `314681c5`. The
other four hosted engines run dev16 from `626d303d`. The canary writer window
verified protected data, process identities, arguments and listeners.
Both normal operator clones install the actual public HTTPS `v0.76.1` tag;
164 files, complete retained dependencies and public provenance match. Café Production is the routed operator MCP profile.

The two ordinary Café examinations retain one exact draft and zero sends.
MrCall's ordinary send has one verified received/Sent reply, zero drafts and
stable same-key recovery. Separate installed controls retain a human-edited draft
and hold a human-answered source before generation. Both gateway realms run
`2bf3a56b` with the exact published endpoint snapshot; free quote checks have
zero inference. Their evidence and recorded versions remain in the delivery plan.
The old failed support generation stays fenced.

- Scoped kernel FULL and both public installations pass. Current ordinary dev16
  formatter proof has one Sent, zero drafts, semantic approval and same-key
  accounting. Its uncontrolled recipient remains unobserved; dev14's separate
  controlled recipient proof remains historical. The extra controlled 518 case
  fails and stays separate. Gmail A/B/C terminal checks pass with the stated
  composed qualification. Public artifact verification passes. The primary
  delivery plan and external closure receipts retain completion/review state.

## 2026-12-09 — Superseded R5 resumption snapshot

The [memory delivery plan](execution-plans/2026-12-03-memory-quality.md#resume-r5-from-the-direct-chat-gate)
owns R5 qualification, installed acceptance and rollout. The model table is published and three hosted engines run R5. The canary
manifest, partial acceptance and continuation procedures are in the delivery
plan. The first integrated answer misses an accessible original email. The remaining
four engines await the retrieval repair, installed acceptance, rollback and
final review. The private credits test needs a
funded business and the public Mac installer needs an accepted Apple agreement.
The host retains the prior packages and an allocated 2 GiB rollback reserve.

## 2026-12-07 — Preinstallation state

Production, Mario and Support run the dev17 canary from `314681c5`.

The protected branch holds current 11/11 CHAT checkpoints for K3 and Sonnet 5.5.
Both passed the grounded native draft approval case without a critical issue.
The release still requires full protected publication and installed acceptance.
Each paid window binds its exposure to the current ledger and preserves earlier
charges.

The host retains the R4 canary and an allocated 2 GiB rollback reserve.

## 2026-12-07 — Partial CHAT qualification

The protected
branch holds a complete K3 reference and current memory qualifications.
Direct CHAT still has no qualifying result in Economy or Balanced, so the
published table remains unchanged and R5 is not installed. The corrected CHAT assessment has live 11/11 results for K3 and DeepSeek
V4 Pro 0813. Two incomplete arms retain ten verdicts each. Their missing
deadline assessments precede the remaining challenger measurements.
The operator authorizes necessary live tests. Each window binds fresh
admission to the protected ledger and preserves earlier charges.

## 2026-12-07 — Offline CHAT review

The offline comparison reproduces a deadline scoring error on both routes.
The repaired runner exercises an independent semantic assessment for that case
with scripted transport. A live qualification requires fresh CI funding.
The historical Sonnet answers are unavailable and the CI allocation has zero headroom. Keep all valid checkpoints and the original
accounting.

## 2026-12-07 — Direct CHAT investigation

The next check
compares the OpenRouter-based qualification with native Anthropic CHAT
without paid inference.

## 2026-12-06 — R5 checkpoint before case-bound qualification

The [memory delivery plan](execution-plans/2026-12-03-memory-quality.md)
owns R5 qualification, installed acceptance and rollout. Main contains the
reviewed publisher. The protected ledger advances, but the current memory
corpus stops before writing a qualification record. Recover case-bound
evidence before another paid attempt. The private credits test needs a
funded business and the public Mac installer needs an accepted Apple agreement.
The host retains the R4 canary and an allocated 2 GiB rollback reserve.

## 2026-12-04 — R5 checkpoint before the manual publisher proved its write path

The [memory delivery plan](execution-plans/2026-12-03-memory-quality.md)
owns R5 qualification, installed acceptance and rollout. Main contains the
reviewed publisher. The protected ledger needs an authorized write route
before the paid qualification. The private credits test needs a funded
business and the public Mac installer needs an accepted Apple agreement.
The host retains the R4 canary and an allocated 2 GiB rollback reserve.

## 2026-12-04 — R4 canary before publisher integration

The [memory delivery plan](execution-plans/2026-12-03-memory-quality.md)
owns the installed dev17 candidate from `314681c5`. It includes the published
CHAT measurements and retains separate identities at shared business contacts.
The reviewed candidate is under enrolled-client and source-grounding checks.
The expanded filesystem holds the cold backups and a separate rollback reserve.

## 2026-12-04 — Memory before the protected CHAT publication

The [memory delivery plan](execution-plans/2026-12-03-memory-quality.md)
owns protected model publication, installed acceptance and rollout. Dev16
preserves the synthetic correction across a fresh client. The staged engine
retains separate identities at shared business contacts. Its live canary
depends on publication of the current CHAT qualifications.

## 2026-12-03 — Desktop and memory before installed composition review

Linux Desktop 0.1.57 has hosted sign-in and restart acceptance. The
[mailbox delivery plan](execution-plans/2026-11-23-mailbox-drafts.md) owns
the exact native draft, Gmail and publication receipts, including the saved-body
and recipient-edit qualifications. The ARM64 installer is signed. An outstanding
Apple agreement prevents notarization. Native Mac execution is unverified.
The original 17-target cleanup has zero remaining targets in Drafts. Fourteen
originals are in recoverable Trash and the whereabouts of three are unknown.

- Provisioning/membership, same-value Settings catalog reload, product chat,
  approval isolation, Calendar and broader security verification remain open with
  their existing owners. Source checks make no paid preparation call.

The [memory delivery plan](execution-plans/2026-12-03-memory-quality.md) owns the source-grounded memory release. The installed dev16 client preserves the synthetic correction across a fresh session. The staged successor still needs the shared-contact identity repair, current model resources and canary acceptance.

## 2026-12-03 — Initial memory correction pending

The [memory delivery plan](execution-plans/2026-12-03-memory-quality.md) owns M10 and blob quality through deployment. Its next check corrects the existing synthetic company entity and verifies its identity and history across a fresh client read.

## 2026-12-03 — Earlier guided outbound state

The [guided outbound call acceptance](execution-plans/2026-11-30-guided-outbound-calls.md) covers two real calls between team assistants on TEST. The operator approves each assignment in Desktop chat. The calling voice follows it, and Vonage enforces the duration after answer.

## 2026-11-30 — Snapshot before guided outbound acceptance

## State now

All seven hosted engines run immutable dev16 from source `626d303d`.
Actual process identities, arguments, listeners and all 492 package files match.
Both normal operator clones install the actual public HTTPS `v0.76.1` tag;
164 files, complete retained dependencies and public provenance match. Café Production is the routed operator MCP profile.

The [mailbox implementation](mailbox-drafts.md) uses existing primary IMAP/SMTP
app passwords. The engine owns the current mailbox draft, SMTP transmission and
exact Sent confirmation. Accepted secondary keys resolve the durable canonical
operation and Message-ID across process restarts. Strict singleton full-MIME
source headers are normalized; ambiguous sources remain held. The
[migration contract](mailbox-draft-migration.md) retains original send fences and
compatible recovery without restoring discarded internal text. All seven actual
databases have completed internal draft retirement with zero provider mutations.

Packaged Linux Desktop 0.1.57 retains hosted sign-in and full-restart proof.
Dev16's original model preparation has an approved 197-byte Italian body with
reference and total 254. Its old native handle is now absent. Read-only recovery
retains the same operation, reservation and body hash without recreation, with
changed instruction metadata. A distinct explicit RPC fixture creates one
threaded draft with that controlled text, zero inference and zero SMTP. Current
packaged Desktop opens its exact handle; lead visual review and the closed-home
ID-token scan pass. Earlier same-object MCP/Desktop proof retains its time scope.
Gmail A has one MCP send, original-key replay, one Sent/received, zero drafts
and the exact 223-byte saved body. Its operator-reported Gmail body edit is
independently read; the engine corrects the sole test recipient with one update.
An independent review approves composed recipient verification through the common
native MIME reader; the uninterrupted Gmail-recipient-edit-to-SMTP case remains
unestablished. The delivery plan retains the approved report and qualification.
B has one exact unflagged draft in recoverable Trash and zero Sent/received.
C external send has one Sent/received, zero drafts and typed old-handle refusal
without recreation. Browser actions remain operator-reported.
All cases preserve old rows and generation/accounting. The old canonical send
retains historical delivery and current exact recoverable Trash proof.
Published immutable `v0.1.57` binds release source `50ee8316`. Its publication
service pull verifies that head with all seven dev16 PIDs unchanged. Later
documentation-only main descendants are tracked by actual pull receipts. Public
tag workflow `45617312164` succeeds in all four jobs. The exact sidecar, complete
installer ZIP digest/CRC and anonymous public ARM64 DMG size/hash pass. Actual
runner signing passes; Apple agreement HTTP 403 leaves the package unnotarized.
Native Mac execution remains unverified. The
[delivery plan](execution-plans/2026-11-23-mailbox-drafts.md) binds all evidence.

The original 17-target order has zero remaining targets in Drafts at its first
new-route execution; the unrelated later draft is preserved. Exact read-only
reconciliation locates 14 originals in recoverable Trash and leaves three
unlocated. The command moves zero messages and does not establish the cause of
their earlier disappearance. The HB November 23 plan and November 24 IMAP/auth
amendments own installed acceptance and release. No Gmail OAuth grant is required.

Desktop configures accounts, services and client access. Daily operator work
uses the remote MCP. Ordinary opted-in rule changes are direct revisioned chat
writes; privileged legacy management retains verified-owner admission. Source
checks do not establish a new installed configurator or provider acceptance.
The [data flow](operator-data-flows.md) owns these boundaries.

Hosted profiles retain separate private stores and company-memory capabilities
under the [runtime contract](cross-cutting-contracts.md). The completed sandbox
work does not enable self-serve provisioning. Current task-assignment and company
sharing evidence retain their [assignment](execution-plans/2026-10-08-explicit-task-assignment.md)
and [fenced-join](execution-plans/2026-10-08-mrcall-company-memory-sharing.md) owners.
The separate contextual-email enrollment candidate remains unreleased.

The Stripe prerelease and hosted verification remain with the
[installer](execution-plans/2026-10-16-stripe-test-installer.md) and
[startup](execution-plans/2026-10-16-stripe-startup-recovery.md) plans. Qonto typed
credentials, packaged GUI and provider comparison remain with the
[banking plan](execution-plans/2026-10-04-qonto-connection.md). No new banking or
payment effect follows from the mailbox candidate.

Production voice and revisioned company instructions retain their
[source](execution-plans/2026-10-01-telephone-notes-source-is-phone-md.md) and
[knowledge](execution-plans/2026-09-28-voice-company-knowledge.md) owners. Settings
keeps engine provider, model, budget and preparation controls separate from
headless operator and direct kernel classifier controls; see
[setup](operator-setup.md#ai-execution-and-controls).

The two ordinary Café examinations retain one exact draft and zero sends.
MrCall's ordinary send has one verified received/Sent reply, zero drafts and
stable same-key recovery. Separate installed controls retain a human-edited draft
and hold a human-answered source before generation. Both gateway realms run
`2bf3a56b` with the exact published endpoint snapshot; free quote checks have
zero inference. Their evidence and recorded versions remain in the delivery plan.
The old failed support generation stays fenced.

## Unresolved

- Scoped kernel FULL and both public installations pass. Current ordinary dev16
  formatter proof has one Sent, zero drafts, semantic approval and same-key
  accounting. Its uncontrolled recipient remains unobserved; dev14's separate
  controlled recipient proof remains historical. The extra controlled 518 case
  fails and stays separate. Gmail A/B/C terminal checks pass with the stated
  composed qualification. Public artifact verification passes. The primary
  delivery plan and external closure receipts retain completion/review state.
- Native automatic bootstrap, broad RPC parity, customer reply quality and full
  Desktop packaging retain the parent operator obligations. Historical MCP helper
  pairing does not establish wider kernel CLI or installed FULL acceptance.
- Qonto packaged/provider comparison, Stripe GUI acceptance, live PEC, Windows
  imports and Intel installer acceptance retain their existing owners.
- Provisioning/membership, same-value Settings catalog reload, product chat,
  approval isolation, Calendar and broader security verification remain open with
  their existing owners. Source checks make no paid preparation call.
- Broader spoken voice detail, repetition and latency, K3 funded-credit behavior
  and mnemonic corpus/model acceptance remain separate verification boundaries.

## Next

1. Retain verified public artifact evidence under the primary delivery plan.
2. Preserve Gmail qualifications, absent operations, ordinary tick scopes, pauses,
   restored cron, budgets and all uncertain send identities.

## 2026-11-25 — Snapshot before explicit client fixture acceptance

``````markdown
---
doc_baseline_commit: f937091a1ab3834f17e60479d567e68b3b0ca49e
doc_baseline_date: 2026-11-22
---

# Active Context — Cross-cutting

<!-- doc-scope:start -->
Scope: the cross-cutting volatile state of mrcall-desktop — what spans
engine ↔ app or describes the repo as a whole (the JSON-RPC contract, the
release pipeline, the brand rename, monorepo conventions). Engine-only state
lives in [`../engine/docs/active-context.md`](../engine/docs/active-context.md),
app-only state in [`../app/docs/active-context.md`](../app/docs/active-context.md),
durable cross-cutting facts in [`../AGENTS.md`](../AGENTS.md) and the documents
[`README.md`](README.md) routes to, pruned narrative in
[`active-context-archive.md`](active-context-archive.md). A living snapshot of
what is *current*, targeting ≤ ~120 lines.
<!-- doc-scope:end -->

## State now

All seven hosted engines run immutable dev16 from source `626d303d`.
Actual process identities, arguments, listeners and all 492 package files match.
Both normal operator clones install the actual public HTTPS `v0.76.1` tag;
164 files, complete retained dependencies and public provenance match. Café Production is the routed operator MCP profile.

The [mailbox implementation](mailbox-drafts.md) uses existing primary IMAP/SMTP
app passwords. The engine owns the current mailbox draft, SMTP transmission and
exact Sent confirmation. Accepted secondary keys resolve the durable canonical
operation and Message-ID across process restarts. Strict singleton full-MIME
source headers are normalized; ambiguous sources remain held. The
[migration contract](mailbox-draft-migration.md) retains original send fences and
compatible recovery without restoring discarded internal text. All seven actual
databases have completed internal draft retirement with zero provider mutations.

Packaged Linux Desktop 0.1.57 has real hosted sign-in, full restart and
refresh-only persistence evidence. Its earlier opening of Café UID 2515 is
historical; that object is now absent. Dev16 creates a new controlled personal-
K3 draft with a lead-approved Italian body and total 254. Exact replay and the
current client journey remain open. The old confirmed MCP send has historical
one-Sent/one-received proof; its sent copy and two older controlled originals
now reside in recoverable Trash with exact original bytes and unknown cause.
The immutable original send operation remains distinct from its current
Sent visibility. The [delivery plan](execution-plans/2026-11-23-mailbox-drafts.md)
records each observation's scope. Source16 ARM64 CI and complete artifact checks
pass with runner signing and the qualified Apple agreement refusal. Public
installer v0.1.57 is not yet published.

The original 17-target order has zero remaining targets in Drafts at its first
new-route execution; the unrelated later draft is preserved. Exact read-only
reconciliation locates 14 originals in recoverable Trash and leaves three
unlocated. The command moves zero messages and does not establish the cause of
their earlier disappearance. The HB November 23 plan and November 24 IMAP/auth
amendments own installed acceptance and release. No Gmail OAuth grant is required.

Desktop configures accounts, services and client access. Daily operator work
uses the remote MCP. Ordinary opted-in rule changes are direct revisioned chat
writes; privileged legacy management retains verified-owner admission. Source
checks do not establish a new installed configurator or provider acceptance.
The [data flow](operator-data-flows.md) owns these boundaries.

Hosted profiles retain separate private stores and company-memory capabilities
under the [runtime contract](cross-cutting-contracts.md). The completed sandbox
work does not enable self-serve provisioning. Current task-assignment and company
sharing evidence retain their [assignment](execution-plans/2026-10-08-explicit-task-assignment.md)
and [fenced-join](execution-plans/2026-10-08-mrcall-company-memory-sharing.md) owners.
The separate contextual-email enrollment candidate remains unreleased.

The Stripe prerelease and hosted verification remain with the
[installer](execution-plans/2026-10-16-stripe-test-installer.md) and
[startup](execution-plans/2026-10-16-stripe-startup-recovery.md) plans. Qonto typed
credentials, packaged GUI and provider comparison remain with the
[banking plan](execution-plans/2026-10-04-qonto-connection.md). No new banking or
payment effect follows from the mailbox candidate.

Production voice and revisioned company instructions retain their
[source](execution-plans/2026-10-01-telephone-notes-source-is-phone-md.md) and
[knowledge](execution-plans/2026-09-28-voice-company-knowledge.md) owners. Settings
keeps engine provider, model, budget and preparation controls separate from
headless operator and direct kernel classifier controls; see
[setup](operator-setup.md#ai-execution-and-controls).

The two ordinary Café examinations retain one exact draft and zero sends.
MrCall's ordinary send has one verified received/Sent reply, zero drafts and
stable same-key recovery. Separate installed controls retain a human-edited draft
and hold a human-answered source before generation. Both gateway realms run
`2bf3a56b` with the exact published endpoint snapshot; free quote checks have
zero inference. Their evidence and recorded versions remain in the delivery plan.
The old failed support generation stays fenced.

## Unresolved

- Scoped kernel FULL, public publication and both normal installations pass.
  Desktop exact personal-K3 replay, current MCP/Desktop verification, public
  installer and separate final review remain open. The new ordinary MrCall
  native run exits zero; its controlled reply and restored controller state
  still require acceptance verification. Gmail is open in the operator's
  browser and the Gmail-authored test draft exists; the edit/send/Trash actions
  remain open. The parent delivery remains active.
- Native automatic bootstrap, broad RPC parity, customer reply quality and full
  Desktop packaging retain the parent operator obligations. Historical MCP helper
  pairing does not establish wider kernel CLI or installed FULL acceptance.
- Qonto packaged/provider comparison, Stripe GUI acceptance, live PEC, Windows
  imports and Intel installer acceptance retain their existing owners.
- Provisioning/membership, same-value Settings catalog reload, product chat,
  approval isolation, Calendar and broader security verification remain open with
  their existing owners. Source checks make no paid preparation call.
- Broader spoken voice detail, repetition and latency, K3 funded-credit behavior
  and mnemonic corpus/model acceptance remain separate verification boundaries.

## Next

1. Complete the existing dev16 Café operation's exact replay using the reviewed
   historical Trash qualification. Verify the terminal ordinary MrCall case,
   then current MCP/Desktop recovery and draft opening without new generation.
2. Complete the controlled Gmail actions and retain the original-17 conditional
   result. Preserve recurring pauses, restored cron and every uncertain send.
3. Complete documentation criticism, separate final component review and public
   release. Pull the actual service checkout immediately after Desktop main
   advances and verify all seven runtime bindings again.

``````

## 2026-11-25 — Snapshot before delivery takeover verification

``````markdown
---
doc_baseline_commit: f937091a1ab3834f17e60479d567e68b3b0ca49e
doc_baseline_date: 2026-11-22
---

# Active Context — Cross-cutting

<!-- doc-scope:start -->
Scope: the cross-cutting volatile state of mrcall-desktop — what spans
engine ↔ app or describes the repo as a whole (the JSON-RPC contract, the
release pipeline, the brand rename, monorepo conventions). Engine-only state
lives in [`../engine/docs/active-context.md`](../engine/docs/active-context.md),
app-only state in [`../app/docs/active-context.md`](../app/docs/active-context.md),
durable cross-cutting facts in [`../AGENTS.md`](../AGENTS.md) and the documents
[`README.md`](README.md) routes to, pruned narrative in
[`active-context-archive.md`](active-context-archive.md). A living snapshot of
what is *current*, targeting ≤ ~120 lines.
<!-- doc-scope:end -->

## State now

All seven hosted engines run immutable dev16 from source `626d303d`.
Actual process identities, arguments, listeners and all 492 package files match.
Both normal operator clones install the actual public HTTPS `v0.76.1` tag;
164 files, complete retained dependencies and public provenance match. Café Production is the routed operator MCP profile.

The [mailbox implementation](mailbox-drafts.md) uses existing primary IMAP/SMTP
app passwords. The engine owns the current mailbox draft, SMTP transmission and
exact Sent confirmation. Accepted secondary keys resolve the durable canonical
operation and Message-ID across process restarts. Strict singleton full-MIME
source headers are normalized; ambiguous sources remain held. The
[migration contract](mailbox-draft-migration.md) retains original send fences and
compatible recovery without restoring discarded internal text. All seven actual
databases have completed internal draft retirement with zero provider mutations.

Packaged Linux Desktop 0.1.57 has real hosted sign-in, full restart and
refresh-only persistence evidence. Its earlier opening of Café UID 2515 is
historical; that object is now absent. Dev16 creates a new controlled personal-
K3 draft with a lead-approved Italian body and total 254. Exact replay and the
current client journey remain open. The old confirmed MCP send has historical
one-Sent/one-received proof; its sent copy and two older controlled originals
now reside in recoverable Trash with exact original bytes and unknown cause.
The immutable original send operation remains distinct from its current
Sent visibility. The [delivery plan](execution-plans/2026-11-23-mailbox-drafts.md)
records each observation's scope. Source16 ARM64 CI and complete artifact checks
pass with runner signing and the qualified Apple agreement refusal. Public
installer v0.1.57 is not yet published.

The original 17-target order has zero remaining targets in Drafts at its first
new-route execution; the unrelated later draft is preserved. Exact read-only
reconciliation locates 14 originals in recoverable Trash and leaves three
unlocated. The command moves zero messages and does not establish the cause of
their earlier disappearance. The HB November 23 plan and November 24 IMAP/auth
amendments own installed acceptance and release. No Gmail OAuth grant is required.

Desktop configures accounts, services and client access. Daily operator work
uses the remote MCP. Ordinary opted-in rule changes are direct revisioned chat
writes; privileged legacy management retains verified-owner admission. Source
checks do not establish a new installed configurator or provider acceptance.
The [data flow](operator-data-flows.md) owns these boundaries.

Hosted profiles retain separate private stores and company-memory capabilities
under the [runtime contract](cross-cutting-contracts.md). The completed sandbox
work does not enable self-serve provisioning. Current task-assignment and company
sharing evidence retain their [assignment](execution-plans/2026-10-08-explicit-task-assignment.md)
and [fenced-join](execution-plans/2026-10-08-mrcall-company-memory-sharing.md) owners.
The separate contextual-email enrollment candidate remains unreleased.

The Stripe prerelease and hosted verification remain with the
[installer](execution-plans/2026-10-16-stripe-test-installer.md) and
[startup](execution-plans/2026-10-16-stripe-startup-recovery.md) plans. Qonto typed
credentials, packaged GUI and provider comparison remain with the
[banking plan](execution-plans/2026-10-04-qonto-connection.md). No new banking or
payment effect follows from the mailbox candidate.

Production voice and revisioned company instructions retain their
[source](execution-plans/2026-10-01-telephone-notes-source-is-phone-md.md) and
[knowledge](execution-plans/2026-09-28-voice-company-knowledge.md) owners. Settings
keeps engine provider, model, budget and preparation controls separate from
headless operator and direct kernel classifier controls; see
[setup](operator-setup.md#ai-execution-and-controls).

The two ordinary Café examinations retain one exact draft and zero sends.
MrCall's ordinary send has one verified received/Sent reply, zero drafts and
stable same-key recovery. Separate installed controls retain a human-edited draft
and hold a human-answered source before generation. Both gateway realms run
`2bf3a56b` with the exact published endpoint snapshot; free quote checks have
zero inference. Their evidence and recorded versions remain in the delivery plan.
The old failed support generation stays fenced.

## Unresolved

- Scoped kernel FULL, public publication and both normal installations pass.
  Desktop exact personal-K3 replay, the new ordinary direct-send case, current
  MCP/Desktop verification, public installer and separate final review remain
  open. Gmail is open in the operator's browser; its required client actions
  have not run. The parent delivery remains active.
- Native automatic bootstrap, broad RPC parity, customer reply quality and full
  Desktop packaging retain the parent operator obligations. Historical MCP helper
  pairing does not establish wider kernel CLI or installed FULL acceptance.
- Qonto packaged/provider comparison, Stripe GUI acceptance, live PEC, Windows
  imports and Intel installer acceptance retain their existing owners.
- Provisioning/membership, same-value Settings catalog reload, product chat,
  approval isolation, Calendar and broader security verification remain open with
  their existing owners. Source checks make no paid preparation call.
- Broader spoken voice detail, repetition and latency, K3 funded-credit behavior
  and mnemonic corpus/model acceptance remain separate verification boundaries.

## Next

1. Complete the existing dev16 Café operation's exact replay using the reviewed
   historical Trash qualification. Verify the active ordinary MrCall case,
   then current MCP/Desktop recovery and draft opening without new generation.
2. Complete the controlled Gmail actions and retain the original-17 conditional
   result. Preserve recurring pauses, restored cron and every uncertain send.
3. Complete documentation criticism, separate final component review and public
   release. Pull the actual service checkout immediately after Desktop main
   advances and verify all seven runtime bindings again.

``````

## 2026-11-25 — Snapshot before current dev16 installed verification

``````markdown
---
doc_baseline_commit: f937091a1ab3834f17e60479d567e68b3b0ca49e
doc_baseline_date: 2026-11-22
---

# Active Context — Cross-cutting

<!-- doc-scope:start -->
Scope: the cross-cutting volatile state of mrcall-desktop — what spans
engine ↔ app or describes the repo as a whole (the JSON-RPC contract, the
release pipeline, the brand rename, monorepo conventions). Engine-only state
lives in [`../engine/docs/active-context.md`](../engine/docs/active-context.md),
app-only state in [`../app/docs/active-context.md`](../app/docs/active-context.md),
durable cross-cutting facts in [`../AGENTS.md`](../AGENTS.md) and the documents
[`README.md`](README.md) routes to, pruned narrative in
[`active-context-archive.md`](active-context-archive.md). A living snapshot of
what is *current*, targeting ≤ ~120 lines.
<!-- doc-scope:end -->

## State now

All seven hosted engines run the immutable dev15 release from source
`96f02460`. Actual process identities, arguments, listeners and all 492
package files match. Both normal operator clones use the exact local
`v0.76.1` artifact. Café Production is the routed operator MCP profile.

The [mailbox implementation](mailbox-drafts.md) uses existing primary IMAP/SMTP
app passwords. The engine owns the current mailbox draft, SMTP transmission and
exact Sent confirmation. Accepted secondary keys resolve the durable canonical
operation and Message-ID across process restarts. Strict singleton full-MIME
source headers are normalized; ambiguous sources remain held. The
[migration contract](mailbox-draft-migration.md) retains original send fences and
compatible recovery without restoring discarded internal text. All seven actual
databases have completed internal draft retirement with zero provider mutations.

Packaged Linux Desktop 0.1.57 restores hosted identity with refresh-only
Firebase persistence and opens the exact first Café tick's native draft
(UID 2515) on dev15. The first ordinary tick passes on dev12 and kernel
`v0.76.1` with one exact selection, one draft and zero replies. Closed-home
scans find no persisted ID token. Independent
Gmail IMAP edits and MCP sending have one matching Sent and received message.
The original key and an accepted RPC alias recover that delivery after real
restart, with zero remaining drafts. The signed Apple Silicon 0.1.57 candidate
is unnotarized after Apple's agreement-related refusal. The
[delivery plan](execution-plans/2026-11-23-mailbox-drafts.md) records the evidence.

The original 17-target order has zero remaining targets in Drafts at its first
new-route execution; the unrelated later draft is preserved. Exact read-only
reconciliation locates 14 originals in recoverable Trash and leaves three
unlocated. The command moves zero messages and does not establish the cause of
their earlier disappearance. The HB November 23 plan and November 24 IMAP/auth
amendments own installed acceptance and release. No Gmail OAuth grant is required.

Desktop configures accounts, services and client access. Daily operator work
uses the remote MCP. Ordinary opted-in rule changes are direct revisioned chat
writes; privileged legacy management retains verified-owner admission. Source
checks do not establish a new installed configurator or provider acceptance.
The [data flow](operator-data-flows.md) owns these boundaries.

Hosted profiles retain separate private stores and company-memory capabilities
under the [runtime contract](cross-cutting-contracts.md). The completed sandbox
work does not enable self-serve provisioning. Current task-assignment and company
sharing evidence retain their [assignment](execution-plans/2026-10-08-explicit-task-assignment.md)
and [fenced-join](execution-plans/2026-10-08-mrcall-company-memory-sharing.md) owners.
The separate contextual-email enrollment candidate remains unreleased.

The Stripe prerelease and hosted verification remain with the
[installer](execution-plans/2026-10-16-stripe-test-installer.md) and
[startup](execution-plans/2026-10-16-stripe-startup-recovery.md) plans. Qonto typed
credentials, packaged GUI and provider comparison remain with the
[banking plan](execution-plans/2026-10-04-qonto-connection.md). No new banking or
payment effect follows from the mailbox candidate.

Production voice and revisioned company instructions retain their
[source](execution-plans/2026-10-01-telephone-notes-source-is-phone-md.md) and
[knowledge](execution-plans/2026-09-28-voice-company-knowledge.md) owners. Settings
keeps engine provider, model, budget and preparation controls separate from
headless operator and direct kernel classifier controls; see
[setup](operator-setup.md#ai-execution-and-controls).

The two ordinary Café examinations retain one exact draft and zero sends.
MrCall's ordinary send has one verified received/Sent reply, zero drafts and
stable same-key recovery. Separate installed controls retain a human-edited draft
and hold a human-answered source before generation. Both gateway realms run
`2bf3a56b` with the exact published endpoint snapshot; free quote checks have
zero inference. Their evidence and recorded versions remain in the delivery plan.
The old failed support generation stays fenced.

## Unresolved

- Both-clone FULL awaits the canonical Café personal-K3 preparation and final
  independent judgment. Cumulative live-read,
  independent provider oracle, fixed-template safety and paused-launcher checks
  have qualified evidence. Gmail web, public installer/kernel provenance and
  separate final review remain open.
- Native automatic bootstrap, broad RPC parity, customer reply quality and full
  Desktop packaging retain the parent operator obligations. Historical MCP helper
  pairing does not establish wider kernel CLI or installed FULL acceptance.
- Qonto packaged/provider comparison, Stripe GUI acceptance, live PEC, Windows
  imports and Intel installer acceptance retain their existing owners.
- Provisioning/membership, same-value Settings catalog reload, product chat,
  approval isolation, Calendar and broader security verification remain open with
  their existing owners. Source checks make no paid preparation call.
- Broader spoken voice detail, repetition and latency, K3 funded-credit behavior
  and mnemonic corpus/model acceptance remain separate verification boundaries.

## Next

1. Complete the canonical Café personal-K3 preparation and replay on dev15.
   Ordinary support delivery and post-upgrade MCP original/alias recovery and
   packaged Linux draft opening pass. Preserve both Café examinations and
   exact restored scheduling state.
2. Complete both-clone FULL and Gmail web acceptance. Preserve the completed
   original-17 conditional result with its three unlocated identities.
3. Complete documentation review, separate final installed review and public
   provenance under the governing HB plan. Verify the seven engines after
   the actual service checkout follows Desktop main.
``````

## 2026-11-25 — Snapshot before current acceptance shape reconciliation

````markdown
---
doc_baseline_commit: f937091a1ab3834f17e60479d567e68b3b0ca49e
doc_baseline_date: 2026-11-22
---

# Active Context — Cross-cutting

<!-- doc-scope:start -->
Scope: the cross-cutting volatile state of mrcall-desktop — what spans
engine ↔ app or describes the repo as a whole (the JSON-RPC contract, the
release pipeline, the brand rename, monorepo conventions). Engine-only state
lives in [`../engine/docs/active-context.md`](../engine/docs/active-context.md),
app-only state in [`../app/docs/active-context.md`](../app/docs/active-context.md),
durable cross-cutting facts in [`../AGENTS.md`](../AGENTS.md) and the documents
[`README.md`](README.md) routes to, pruned narrative in
[`active-context-archive.md`](active-context-archive.md). A living snapshot of
what is *current*, targeting ≤ ~120 lines.
<!-- doc-scope:end -->

## State now

All seven hosted engines run the immutable dev15 release from source
`96f02460`. Actual process identities, arguments, listeners and all 492
package files match. Both normal operator clones use the exact local
`v0.76.1` artifact. Café Production is the routed operator MCP profile.

The [mailbox implementation](mailbox-drafts.md) uses existing primary IMAP/SMTP
app passwords. The engine owns the current mailbox draft, SMTP transmission and
exact Sent confirmation. Accepted secondary keys resolve the durable canonical
operation and Message-ID across process restarts. Strict singleton full-MIME
source headers are normalized; ambiguous sources remain held. The
[migration contract](mailbox-draft-migration.md) retains original send fences and
compatible recovery without restoring discarded internal text. All seven actual
databases have completed internal draft retirement with zero provider mutations.

Packaged Linux Desktop 0.1.57 restores hosted identity with refresh-only
Firebase persistence and opens the exact first Café tick's native draft
(UID 2515) on dev15. The first ordinary tick passes on dev12 and kernel
`v0.76.1` with one exact selection, one draft and zero replies. Closed-home
scans find no persisted ID token. Independent
Gmail IMAP edits and MCP sending have one matching Sent and received message.
The original key and an accepted RPC alias recover that delivery after real
restart, with zero remaining drafts. The signed Apple Silicon 0.1.57 candidate
is unnotarized after Apple's agreement-related refusal. The
[delivery plan](execution-plans/2026-11-23-mailbox-drafts.md) records the evidence.

The original 17-target order has zero remaining targets in Drafts at its first
new-route execution; the unrelated later draft is preserved. Exact read-only
reconciliation locates 14 originals in recoverable Trash and leaves three
unlocated. The command moves zero messages and does not establish the cause of
their earlier disappearance. The HB November 23 plan and November 24 IMAP/auth
amendments own installed acceptance and release. No Gmail OAuth grant is required.

Desktop configures accounts, services and client access. Daily operator work
uses the remote MCP. Ordinary opted-in rule changes are direct revisioned chat
writes; privileged legacy management retains verified-owner admission. Source
checks do not establish a new installed configurator or provider acceptance.
The [data flow](operator-data-flows.md) owns these boundaries.

Hosted profiles retain separate private stores and company-memory capabilities
under the [runtime contract](cross-cutting-contracts.md). The completed sandbox
work does not enable self-serve provisioning. Current task-assignment and company
sharing evidence retain their [assignment](execution-plans/2026-10-08-explicit-task-assignment.md)
and [fenced-join](execution-plans/2026-10-08-mrcall-company-memory-sharing.md) owners.
The separate contextual-email enrollment candidate remains unreleased.

The Stripe prerelease and hosted verification remain with the
[installer](execution-plans/2026-10-16-stripe-test-installer.md) and
[startup](execution-plans/2026-10-16-stripe-startup-recovery.md) plans. Qonto typed
credentials, packaged GUI and provider comparison remain with the
[banking plan](execution-plans/2026-10-04-qonto-connection.md). No new banking or
payment effect follows from the mailbox candidate.

Production voice and revisioned company instructions retain their
[source](execution-plans/2026-10-01-telephone-notes-source-is-phone-md.md) and
[knowledge](execution-plans/2026-09-28-voice-company-knowledge.md) owners. Settings
keeps engine provider, model, budget and preparation controls separate from
headless operator and direct kernel classifier controls; see
[setup](operator-setup.md#ai-execution-and-controls).

## Unresolved

- Both ordinary Café ticks exit 0 and examine the same original, with one exact
  draft and zero sends. The second's incomplete Sent-body hold is separate from
  clean draft suppression. Both installed send-mode hold controls pass: edited
  draft retained and exact human answer held before generation or dispatch.
- The corrected ordinary support run `run-v3wrbl3l` succeeds on dev14 against
  the original without resubmission. One received reply and one Sent message
  share the verified reference and sum 416; no draft exists. Same-key recovery
  and recount preserve operation and accounting. The old dev13 generation remains fenced.
- Both gateway realms deploy `2bf3a56b` with 78 exact files and serve the published
  snapshot after supported restarts. Twelve authenticated free quotes per realm
  pass with zero inference. Data commit `b7e2d960` changes only the snapshot;
  the model table and other public blobs remain unchanged. Installed dev15
  preserves settings, caps, canonical receipts and accepted aliases.
- Both-clone FULL awaits the canonical Café personal-K3 preparation and final
  independent judgment. Cumulative live-read,
  independent provider oracle, fixed-template safety and paused-launcher checks
  have qualified evidence. Gmail web, public installer/kernel provenance and
  separate final review remain open.
- Native automatic bootstrap, broad RPC parity, customer reply quality and full
  Desktop packaging retain the parent operator obligations. Historical MCP helper
  pairing does not establish wider kernel CLI or installed FULL acceptance.
- Qonto packaged/provider comparison, Stripe GUI acceptance, live PEC, Windows
  imports and Intel installer acceptance retain their existing owners.
- Provisioning/membership, same-value Settings catalog reload, product chat,
  approval isolation, Calendar and broader security verification remain open with
  their existing owners. Source checks make no paid preparation call.
- Broader spoken voice detail, repetition and latency, K3 funded-credit behavior
  and mnemonic corpus/model acceptance remain separate verification boundaries.

## Next

1. Complete the canonical Café personal-K3 preparation and replay on dev15.
   Ordinary support delivery and post-upgrade MCP original/alias recovery and
   packaged Linux draft opening pass. Preserve both Café examinations and
   exact restored scheduling state.
2. Complete both-clone FULL and Gmail web acceptance. Preserve the completed
   original-17 conditional result with its three unlocated identities.
3. Complete documentation review, separate final installed review and public
   provenance under the governing HB plan. Verify the seven engines after
   the actual service checkout follows Desktop main.
````

## 2026-11-25 — Snapshot before post-dev15 acceptance reconciliation

````markdown
---
doc_baseline_commit: f937091a1ab3834f17e60479d567e68b3b0ca49e
doc_baseline_date: 2026-11-22
---

# Active Context — Cross-cutting

<!-- doc-scope:start -->
Scope: the cross-cutting volatile state of mrcall-desktop — what spans
engine ↔ app or describes the repo as a whole (the JSON-RPC contract, the
release pipeline, the brand rename, monorepo conventions). Engine-only state
lives in [`../engine/docs/active-context.md`](../engine/docs/active-context.md),
app-only state in [`../app/docs/active-context.md`](../app/docs/active-context.md),
durable cross-cutting facts in [`../AGENTS.md`](../AGENTS.md) and the documents
[`README.md`](README.md) routes to, pruned narrative in
[`active-context-archive.md`](active-context-archive.md). A living snapshot of
what is *current*, targeting ≤ ~120 lines.
<!-- doc-scope:end -->

## State now

All seven hosted engines run the immutable dev15 release from source
`96f02460`. Actual process identities, arguments, listeners and all 492
package files match. Both normal operator clones use the exact local
`v0.76.1` artifact. Café Production is the routed operator MCP profile.

The [mailbox implementation](mailbox-drafts.md) uses existing primary IMAP/SMTP
app passwords. The engine owns the current mailbox draft, SMTP transmission and
exact Sent confirmation. Accepted secondary keys resolve the durable canonical
operation and Message-ID across process restarts. Strict singleton full-MIME
source headers are normalized; ambiguous sources remain held. The
[migration contract](mailbox-draft-migration.md) retains original send fences and
compatible recovery without restoring discarded internal text. All seven actual
databases have completed internal draft retirement with zero provider mutations.

Packaged Linux Desktop 0.1.57 restores hosted identity with refresh-only
Firebase persistence and opens the exact first Café tick's native draft
(UID 2515) on dev14. The first ordinary tick passes on dev12 and kernel
`v0.76.1` with one exact selection, one draft and zero replies. Closed-home
scans find no persisted ID token. Independent
Gmail IMAP edits and MCP sending have one matching Sent and received message.
The original key and an accepted RPC alias recover that delivery after real
restart, with zero remaining drafts. The signed Apple Silicon 0.1.57 candidate
is unnotarized after Apple's agreement-related refusal. The
[delivery plan](execution-plans/2026-11-23-mailbox-drafts.md) records the evidence.

The original 17-target order has zero remaining targets in Drafts at its first
new-route execution; the unrelated later draft is preserved. Exact read-only
reconciliation locates 14 originals in recoverable Trash and leaves three
unlocated. The command moves zero messages and does not establish the cause of
their earlier disappearance. The HB November 23 plan and November 24 IMAP/auth
amendments own installed acceptance and release. No Gmail OAuth grant is required.

Desktop configures accounts, services and client access. Daily operator work
uses the remote MCP. Ordinary opted-in rule changes are direct revisioned chat
writes; privileged legacy management retains verified-owner admission. Source
checks do not establish a new installed configurator or provider acceptance.
The [data flow](operator-data-flows.md) owns these boundaries.

Hosted profiles retain separate private stores and company-memory capabilities
under the [runtime contract](cross-cutting-contracts.md). The completed sandbox
work does not enable self-serve provisioning. Current task-assignment and company
sharing evidence retain their [assignment](execution-plans/2026-10-08-explicit-task-assignment.md)
and [fenced-join](execution-plans/2026-10-08-mrcall-company-memory-sharing.md) owners.
The separate contextual-email enrollment candidate remains unreleased.

The Stripe prerelease and hosted verification remain with the
[installer](execution-plans/2026-10-16-stripe-test-installer.md) and
[startup](execution-plans/2026-10-16-stripe-startup-recovery.md) plans. Qonto typed
credentials, packaged GUI and provider comparison remain with the
[banking plan](execution-plans/2026-10-04-qonto-connection.md). No new banking or
payment effect follows from the mailbox candidate.

Production voice and revisioned company instructions retain their
[source](execution-plans/2026-10-01-telephone-notes-source-is-phone-md.md) and
[knowledge](execution-plans/2026-09-28-voice-company-knowledge.md) owners. Settings
keeps engine provider, model, budget and preparation controls separate from
headless operator and direct kernel classifier controls; see
[setup](operator-setup.md#ai-execution-and-controls).

## Unresolved

- Both ordinary Café ticks exit 0 and examine the same original, with one exact
  draft and zero sends. The second's incomplete Sent-body hold is separate from
  clean draft suppression. Both installed send-mode hold controls pass: edited
  draft retained and exact human answer held before generation or dispatch.
- The corrected ordinary support run `run-v3wrbl3l` succeeds on dev14 against
  the original without resubmission. One received reply and one Sent message
  share the verified reference and sum 416; no draft exists. Same-key recovery
  and recount preserve operation and accounting. The old dev13 generation remains fenced.
- Both gateway realms deploy `2bf3a56b` with 78 exact files and serve the published
  snapshot after supported restarts. Twelve authenticated free quotes per realm
  pass with zero inference. Data commit `b7e2d960` changes only the snapshot;
  the model table and other public blobs remain unchanged. Installed dev14
  preserves settings, caps, canonical receipts and accepted aliases.
- Both-clone FULL awaits the canonical Café personal-K3 preparation and final
  independent judgment. Cumulative live-read,
  independent provider oracle, fixed-template safety and paused-launcher checks
  have qualified evidence. Gmail web, public installer/kernel provenance and
  separate final review remain open.
- Native automatic bootstrap, broad RPC parity, customer reply quality and full
  Desktop packaging retain the parent operator obligations. Historical MCP helper
  pairing does not establish wider kernel CLI or installed FULL acceptance.
- Qonto packaged/provider comparison, Stripe GUI acceptance, live PEC, Windows
  imports and Intel installer acceptance retain their existing owners.
- Provisioning/membership, same-value Settings catalog reload, product chat,
  approval isolation, Calendar and broader security verification remain open with
  their existing owners. Source checks make no paid preparation call.
- Broader spoken voice detail, repetition and latency, K3 funded-credit behavior
  and mnemonic corpus/model acceptance remain separate verification boundaries.

## Next

1. Complete the canonical Café personal-K3 preparation and replay on dev14.
   Ordinary support delivery and post-upgrade MCP original/alias recovery and
   packaged Linux draft opening pass. Preserve both Café examinations and
   exact restored scheduling state.
2. Complete both-clone FULL and Gmail web acceptance. Preserve the completed
   original-17 conditional result with its three unlocated identities.
3. Complete documentation review, separate final installed review and public
   provenance under the governing HB plan. Verify the seven engines after
   the actual service checkout follows Desktop main.
````

## 2026-11-25 — Snapshot before the verified dev15 fleet switch

````markdown
---
doc_baseline_commit: f937091a1ab3834f17e60479d567e68b3b0ca49e
doc_baseline_date: 2026-11-22
---

# Active Context — Cross-cutting

<!-- doc-scope:start -->
Scope: the cross-cutting volatile state of mrcall-desktop — what spans
engine ↔ app or describes the repo as a whole (the JSON-RPC contract, the
release pipeline, the brand rename, monorepo conventions). Engine-only state
lives in [`../engine/docs/active-context.md`](../engine/docs/active-context.md),
app-only state in [`../app/docs/active-context.md`](../app/docs/active-context.md),
durable cross-cutting facts in [`../AGENTS.md`](../AGENTS.md) and the documents
[`README.md`](README.md) routes to, pruned narrative in
[`active-context-archive.md`](active-context-archive.md). A living snapshot of
what is *current*, targeting ≤ ~120 lines.
<!-- doc-scope:end -->

## State now

All seven hosted engines run the immutable dev14 release from source
`74f15a13`. Actual process identities, arguments, listeners and all 492
package files match. Both normal operator clones use the exact local
`v0.76.1` artifact. Café Production is the routed operator MCP profile.

The [mailbox implementation](mailbox-drafts.md) uses existing primary IMAP/SMTP
app passwords. The engine owns the current mailbox draft, SMTP transmission and
exact Sent confirmation. Accepted secondary keys resolve the durable canonical
operation and Message-ID across process restarts. Strict singleton full-MIME
source headers are normalized; ambiguous sources remain held. The
[migration contract](mailbox-draft-migration.md) retains original send fences and
compatible recovery without restoring discarded internal text. All seven actual
databases have completed internal draft retirement with zero provider mutations.

Packaged Linux Desktop 0.1.57 restores hosted identity with refresh-only
Firebase persistence and opens the exact first Café tick's native draft
(UID 2515) on dev14. The first ordinary tick passes on dev12 and kernel
`v0.76.1` with one exact selection, one draft and zero replies. Closed-home
scans find no persisted ID token. Independent
Gmail IMAP edits and MCP sending have one matching Sent and received message.
The original key and an accepted RPC alias recover that delivery after real
restart, with zero remaining drafts. The signed Apple Silicon 0.1.57 candidate
is unnotarized after Apple's agreement-related refusal. The
[delivery plan](execution-plans/2026-11-23-mailbox-drafts.md) records the evidence.

The original 17-target order has zero remaining targets in Drafts at its first
new-route execution; the unrelated later draft is preserved. Exact read-only
reconciliation locates 14 originals in recoverable Trash and leaves three
unlocated. The command moves zero messages and does not establish the cause of
their earlier disappearance. The HB November 23 plan and November 24 IMAP/auth
amendments own installed acceptance and release. No Gmail OAuth grant is required.

Desktop configures accounts, services and client access. Daily operator work
uses the remote MCP. Ordinary opted-in rule changes are direct revisioned chat
writes; privileged legacy management retains verified-owner admission. Source
checks do not establish a new installed configurator or provider acceptance.
The [data flow](operator-data-flows.md) owns these boundaries.

Hosted profiles retain separate private stores and company-memory capabilities
under the [runtime contract](cross-cutting-contracts.md). The completed sandbox
work does not enable self-serve provisioning. Current task-assignment and company
sharing evidence retain their [assignment](execution-plans/2026-10-08-explicit-task-assignment.md)
and [fenced-join](execution-plans/2026-10-08-mrcall-company-memory-sharing.md) owners.
The separate contextual-email enrollment candidate remains unreleased.

The Stripe prerelease and hosted verification remain with the
[installer](execution-plans/2026-10-16-stripe-test-installer.md) and
[startup](execution-plans/2026-10-16-stripe-startup-recovery.md) plans. Qonto typed
credentials, packaged GUI and provider comparison remain with the
[banking plan](execution-plans/2026-10-04-qonto-connection.md). No new banking or
payment effect follows from the mailbox candidate.

Production voice and revisioned company instructions retain their
[source](execution-plans/2026-10-01-telephone-notes-source-is-phone-md.md) and
[knowledge](execution-plans/2026-09-28-voice-company-knowledge.md) owners. Settings
keeps engine provider, model, budget and preparation controls separate from
headless operator and direct kernel classifier controls; see
[setup](operator-setup.md#ai-execution-and-controls).

## Unresolved

- Both ordinary Café ticks exit 0 and examine the same original, with one exact
  draft and zero sends. The second's incomplete Sent-body hold is separate from
  clean draft suppression. Both installed send-mode hold controls pass: edited
  draft retained and exact human answer held before generation or dispatch.
- The corrected ordinary support run `run-v3wrbl3l` succeeds on dev14 against
  the original without resubmission. One received reply and one Sent message
  share the verified reference and sum 416; no draft exists. Same-key recovery
  and recount preserve operation and accounting. The old dev13 generation remains fenced.
- Both gateway realms deploy `2bf3a56b` with 78 exact files and serve the published
  snapshot after supported restarts. Twelve authenticated free quotes per realm
  pass with zero inference. Data commit `b7e2d960` changes only the snapshot;
  the model table and other public blobs remain unchanged. Installed dev14
  preserves settings, caps, canonical receipts and accepted aliases.
- Both-clone FULL awaits the canonical Café personal-K3 preparation and final
  independent judgment. Cumulative live-read,
  independent provider oracle, fixed-template safety and paused-launcher checks
  have qualified evidence. Gmail web, public installer/kernel provenance and
  separate final review remain open.
- Native automatic bootstrap, broad RPC parity, customer reply quality and full
  Desktop packaging retain the parent operator obligations. Historical MCP helper
  pairing does not establish wider kernel CLI or installed FULL acceptance.
- Qonto packaged/provider comparison, Stripe GUI acceptance, live PEC, Windows
  imports and Intel installer acceptance retain their existing owners.
- Provisioning/membership, same-value Settings catalog reload, product chat,
  approval isolation, Calendar and broader security verification remain open with
  their existing owners. Source checks make no paid preparation call.
- Broader spoken voice detail, repetition and latency, K3 funded-credit behavior
  and mnemonic corpus/model acceptance remain separate verification boundaries.

## Next

1. Complete the canonical Café personal-K3 preparation and replay on dev14.
   Ordinary support delivery and post-upgrade MCP original/alias recovery and
   packaged Linux draft opening pass. Preserve both Café examinations and
   exact restored scheduling state.
2. Complete both-clone FULL and Gmail web acceptance. Preserve the completed
   original-17 conditional result with its three unlocated identities.
3. Complete documentation review, separate final installed review and public
   provenance under the governing HB plan. Verify the seven engines after
   the actual service checkout follows Desktop main.

````

## 2026-11-25 — Snapshot before completed ordinary support reconciliation

````markdown
---
doc_baseline_commit: f937091a1ab3834f17e60479d567e68b3b0ca49e
doc_baseline_date: 2026-11-22
---

# Active Context — Cross-cutting

<!-- doc-scope:start -->
Scope: the cross-cutting volatile state of mrcall-desktop — what spans
engine ↔ app or describes the repo as a whole (the JSON-RPC contract, the
release pipeline, the brand rename, monorepo conventions). Engine-only state
lives in [`../engine/docs/active-context.md`](../engine/docs/active-context.md),
app-only state in [`../app/docs/active-context.md`](../app/docs/active-context.md),
durable cross-cutting facts in [`../AGENTS.md`](../AGENTS.md) and the documents
[`README.md`](README.md) routes to, pruned narrative in
[`active-context-archive.md`](active-context-archive.md). A living snapshot of
what is *current*, targeting ≤ ~120 lines.
<!-- doc-scope:end -->

## State now

All seven hosted engines run the immutable dev14 release from source
`74f15a13`. Actual process identities, arguments, listeners and all 492
package files match. Both normal operator clones use the exact local
`v0.76.1` artifact. Café Production is the routed operator MCP profile.

The [mailbox implementation](mailbox-drafts.md) uses existing primary IMAP/SMTP
app passwords. The engine owns the current mailbox draft, SMTP transmission and
exact Sent confirmation. Accepted secondary keys resolve the durable canonical
operation and Message-ID across process restarts. Strict singleton full-MIME
source headers are normalized; ambiguous sources remain held. The
[migration contract](mailbox-draft-migration.md) retains original send fences and
compatible recovery without restoring discarded internal text. All seven actual
databases have completed internal draft retirement with zero provider mutations.

Packaged Linux Desktop 0.1.57 restores hosted identity with refresh-only
Firebase persistence and opens the exact first Café tick's native draft
(UID 2515) on dev13. The first ordinary tick passes on dev12 and kernel
`v0.76.1` with one exact selection, one draft and zero replies. Closed-home
scans find no persisted ID token. Independent
Gmail IMAP edits and MCP sending have one matching Sent and received message.
The original key and an accepted RPC alias recover that delivery after real
restart, with zero remaining drafts. The signed Apple Silicon 0.1.57 candidate
is unnotarized after Apple's agreement-related refusal. The
[delivery plan](execution-plans/2026-11-23-mailbox-drafts.md) records the evidence.

The original 17-target order has zero remaining targets in Drafts at its first
new-route execution; the unrelated later draft is preserved. Exact read-only
reconciliation locates 14 originals in recoverable Trash and leaves three
unlocated. The command moves zero messages and does not establish the cause of
their earlier disappearance. The HB November 23 plan and November 24 IMAP/auth
amendments own installed acceptance and release. No Gmail OAuth grant is required.

Desktop configures accounts, services and client access. Daily operator work
uses the remote MCP. Ordinary opted-in rule changes are direct revisioned chat
writes; privileged legacy management retains verified-owner admission. Source
checks do not establish a new installed configurator or provider acceptance.
The [data flow](operator-data-flows.md) owns these boundaries.

Hosted profiles retain separate private stores and company-memory capabilities
under the [runtime contract](cross-cutting-contracts.md). The completed sandbox
work does not enable self-serve provisioning. Current task-assignment and company
sharing evidence retain their [assignment](execution-plans/2026-10-08-explicit-task-assignment.md)
and [fenced-join](execution-plans/2026-10-08-mrcall-company-memory-sharing.md) owners.
The separate contextual-email enrollment candidate remains unreleased.

The Stripe prerelease and hosted verification remain with the
[installer](execution-plans/2026-10-16-stripe-test-installer.md) and
[startup](execution-plans/2026-10-16-stripe-startup-recovery.md) plans. Qonto typed
credentials, packaged GUI and provider comparison remain with the
[banking plan](execution-plans/2026-10-04-qonto-connection.md). No new banking or
payment effect follows from the mailbox candidate.

Production voice and revisioned company instructions retain their
[source](execution-plans/2026-10-01-telephone-notes-source-is-phone-md.md) and
[knowledge](execution-plans/2026-09-28-voice-company-knowledge.md) owners. Settings
keeps engine provider, model, budget and preparation controls separate from
headless operator and direct kernel classifier controls; see
[setup](operator-setup.md#ai-execution-and-controls).

## Unresolved

- Both ordinary Café ticks exit 0 and examine the same original, with one exact
  draft and zero sends. The second's incomplete Sent-body hold is separate from
  clean draft suppression. Both installed send-mode hold controls pass: edited
  draft retained and exact human answer held before generation or dispatch.
- The corrected ordinary support run `run-v3wrbl3l` is active on dev14 against
  the same original without resubmission. Its terminal result, semantic received
  reply, exact Sent and same-key replay remain pending. The failed dev13
  generation retains its original uncertain identity and settled reservation.
- Both gateway realms deploy `2bf3a56b` with 78 exact files and serve the published
  snapshot after supported restarts. Twelve authenticated free quotes per realm
  pass with zero inference. Data commit `b7e2d960` changes only the snapshot;
  the model table and other public blobs remain unchanged. Installed dev14
  preserves settings, caps, canonical receipts and accepted aliases.
- Both-clone FULL awaits successful ordinary MrCall. Cumulative live-read,
  independent provider oracle, fixed-template safety and paused-launcher checks
  have qualified evidence. Gmail web, public installer/kernel provenance and
  separate final review remain open.
- Native automatic bootstrap, broad RPC parity, customer reply quality and full
  Desktop packaging retain the parent operator obligations. Historical MCP helper
  pairing does not establish wider kernel CLI or installed FULL acceptance.
- Qonto packaged/provider comparison, Stripe GUI acceptance, live PEC, Windows
  imports and Intel installer acceptance retain their existing owners.
- Provisioning/membership, same-value Settings catalog reload, product chat,
  approval isolation, Calendar and broader security verification remain open with
  their existing owners. Source checks make no paid preparation call.
- Broader spoken voice detail, repetition and latency, K3 funded-credit behavior
  and mnemonic corpus/model acceptance remain separate verification boundaries.

## Next

1. Verify the active ordinary support result, semantic received reply, exact
   Sent and replay on dev14. Recheck the original MCP key, accepted alias and
   packaged Linux draft opening after the upgrade. Preserve both Café proofs
   and exact scheduling restoration.
2. Complete both-clone FULL and Gmail web acceptance. Preserve the completed
   original-17 conditional result with its three unlocated identities.
3. Complete documentation review, separate final installed review and public
   provenance under the governing HB plan. Verify the seven engines after
   the actual service checkout follows Desktop main.

````

## 2026-11-25 — Before confirmed gateway publication and installed dev14

---
doc_baseline_commit: f937091a1ab3834f17e60479d567e68b3b0ca49e
doc_baseline_date: 2026-11-22
---

# Active Context — Cross-cutting

<!-- doc-scope:start -->
Scope: the cross-cutting volatile state of mrcall-desktop — what spans
engine ↔ app or describes the repo as a whole (the JSON-RPC contract, the
release pipeline, the brand rename, monorepo conventions). Engine-only state
lives in [`../engine/docs/active-context.md`](../engine/docs/active-context.md),
app-only state in [`../app/docs/active-context.md`](../app/docs/active-context.md),
durable cross-cutting facts in [`../AGENTS.md`](../AGENTS.md) and the documents
[`README.md`](README.md) routes to, pruned narrative in
[`active-context-archive.md`](active-context-archive.md). A living snapshot of
what is *current*, targeting ≤ ~120 lines.
<!-- doc-scope:end -->

## State now

All seven hosted engines run the immutable dev13 release from source
`2e27f02e`. Actual process identities, arguments, listeners and all 492
package files match. Both normal operator clones use the exact local
`v0.76.1` artifact. Café Production is the routed operator MCP profile.

The [mailbox implementation](mailbox-drafts.md) uses existing primary IMAP/SMTP
app passwords. The engine owns the current mailbox draft, SMTP transmission and
exact Sent confirmation. Accepted secondary keys resolve the durable canonical
operation and Message-ID across process restarts. Strict singleton full-MIME
source headers are normalized; ambiguous sources remain held. The
[migration contract](mailbox-draft-migration.md) retains original send fences and
compatible recovery without restoring discarded internal text. All seven actual
databases have completed internal draft retirement with zero provider mutations.

Packaged Linux Desktop 0.1.57 restores hosted identity with refresh-only
Firebase persistence and opens the exact first Café tick's native draft
(UID 2515) on dev13. The first ordinary tick passes on dev12 and kernel
`v0.76.1` with one exact selection, one draft and zero replies. Closed-home
scans find no persisted ID token. Independent
Gmail IMAP edits and MCP sending have one matching Sent and received message.
The original key and an accepted RPC alias recover that delivery after real
restart, with zero remaining drafts. The signed Apple Silicon 0.1.57 candidate
is unnotarized after Apple's agreement-related refusal. The
[delivery plan](execution-plans/2026-11-23-mailbox-drafts.md) records the evidence.

The original 17-target order has zero remaining targets in Drafts at its first
new-route execution; the unrelated later draft is preserved. Exact read-only
reconciliation locates 14 originals in recoverable Trash and leaves three
unlocated. The command moves zero messages and does not establish the cause of
their earlier disappearance. The HB November 23 plan and November 24 IMAP/auth
amendments own installed acceptance and release. No Gmail OAuth grant is required.

Desktop configures accounts, services and client access. Daily operator work
uses the remote MCP. Ordinary opted-in rule changes are direct revisioned chat
writes; privileged legacy management retains verified-owner admission. Source
checks do not establish a new installed configurator or provider acceptance.
The [data flow](operator-data-flows.md) owns these boundaries.

Hosted profiles retain separate private stores and company-memory capabilities
under the [runtime contract](cross-cutting-contracts.md). The completed sandbox
work does not enable self-serve provisioning. Current task-assignment and company
sharing evidence retain their [assignment](execution-plans/2026-10-08-explicit-task-assignment.md)
and [fenced-join](execution-plans/2026-10-08-mrcall-company-memory-sharing.md) owners.
The separate contextual-email enrollment candidate remains unreleased.

The Stripe prerelease and hosted verification remain with the
[installer](execution-plans/2026-10-16-stripe-test-installer.md) and
[startup](execution-plans/2026-10-16-stripe-startup-recovery.md) plans. Qonto typed
credentials, packaged GUI and provider comparison remain with the
[banking plan](execution-plans/2026-10-04-qonto-connection.md). No new banking or
payment effect follows from the mailbox candidate.

Production voice and revisioned company instructions retain their
[source](execution-plans/2026-10-01-telephone-notes-source-is-phone-md.md) and
[knowledge](execution-plans/2026-09-28-voice-company-knowledge.md) owners. Settings
keeps engine provider, model, budget and preparation controls separate from
headless operator and direct kernel classifier controls; see
[setup](operator-setup.md#ai-execution-and-controls).

## Unresolved

- Both ordinary Café ticks exit 0 and examine the same original; the exact draft
  stays byte-identical with zero sends. The second's incomplete Sent-body hold
  does not prove clean existing-draft suppression. MrCall exits 1 on strict JSON
  decoding before mailbox effects. Exact cron and both pauses are restored.
- The structured-output and generation-recovery source repair has focused checks;
  installed SDK, provider/catalog compatibility, credit gateway and real corrected
  ordinary support sending remain unverified. All seven running engines stay dev13.
- Both normal-clone FULL checks still need the cumulative read-only, dedup,
  degraded CRM and remaining safety evidence. Gmail web interaction, public
  installer/kernel provenance and separate final review also remain open.
- Native automatic bootstrap, broad RPC parity, customer reply quality and full
  Desktop packaging retain the parent operator obligations. Historical MCP helper
  pairing does not establish wider kernel CLI or installed FULL acceptance.
- Qonto packaged/provider comparison, Stripe GUI acceptance, live PEC, Windows
  imports and Intel installer acceptance retain their existing owners.
- Provisioning/membership, same-value Settings catalog reload, product chat,
  approval isolation, Calendar and broader security verification remain open with
  their existing owners. Source checks make no paid preparation call.
- Broader spoken voice detail, repetition and latency, K3 funded-credit behavior
  and mnemonic corpus/model acceptance remain separate verification boundaries.

## Next

1. Finish structured generation and recovery verification, deploy its necessary
   gateway dependency and corrected engine, then repeat ordinary support sending
   on the same original. Preserve both Café observations and restored pauses.
2. Complete both-clone FULL and Gmail web acceptance. Preserve the completed
   original-17 conditional result with its three unlocated identities.
3. Complete documentation review, separate final installed review and public
   provenance under the governing HB plan. Verify the seven engines after
   the actual service checkout follows Desktop main.


## 2026-11-25 — Before ordinary acceptance terminal reconciliation

`````markdown
---
doc_baseline_commit: f937091a1ab3834f17e60479d567e68b3b0ca49e
doc_baseline_date: 2026-11-22
---

# Active Context — Cross-cutting

<!-- doc-scope:start -->
Scope: the cross-cutting volatile state of mrcall-desktop — what spans
engine ↔ app or describes the repo as a whole (the JSON-RPC contract, the
release pipeline, the brand rename, monorepo conventions). Engine-only state
lives in [`../engine/docs/active-context.md`](../engine/docs/active-context.md),
app-only state in [`../app/docs/active-context.md`](../app/docs/active-context.md),
durable cross-cutting facts in [`../AGENTS.md`](../AGENTS.md) and the documents
[`README.md`](README.md) routes to, pruned narrative in
[`active-context-archive.md`](active-context-archive.md). A living snapshot of
what is *current*, targeting ≤ ~120 lines.
<!-- doc-scope:end -->

## State now

All seven hosted engines run the immutable dev13 release from source
`2e27f02e`. Actual process identities, arguments, listeners and all 492
package files match. Both normal operator clones use the exact local
`v0.76.1` artifact. Café Production is the routed operator MCP profile.

The [mailbox implementation](mailbox-drafts.md) uses existing primary IMAP/SMTP
app passwords. The engine owns the current mailbox draft, SMTP transmission and
exact Sent confirmation. Accepted secondary keys resolve the durable canonical
operation and Message-ID across process restarts. Strict singleton full-MIME
source headers are normalized; ambiguous sources remain held. The
[migration contract](mailbox-draft-migration.md) retains original send fences and
compatible recovery without restoring discarded internal text. All seven actual
databases have completed internal draft retirement with zero provider mutations.

Packaged Linux Desktop 0.1.57 restores hosted identity with refresh-only
Firebase persistence and opens the exact first Café tick's native draft
(UID 2515) on dev13. The first ordinary tick passes on dev12 and kernel
`v0.76.1` with one exact selection, one draft and zero replies. Closed-home
scans find no persisted ID token. Independent
Gmail IMAP edits and MCP sending have one matching Sent and received message.
The original key and an accepted RPC alias recover that delivery after real
restart, with zero remaining drafts. The signed Apple Silicon 0.1.57 candidate
is unnotarized after Apple's agreement-related refusal. The
[delivery plan](execution-plans/2026-11-23-mailbox-drafts.md) records the evidence.

The original 17-target order has zero remaining targets in Drafts at its first
new-route execution; the unrelated later draft is preserved. Exact read-only
reconciliation locates 14 originals in recoverable Trash and leaves three
unlocated. The command moves zero messages and does not establish the cause of
their earlier disappearance. The HB November 23 plan and November 24 IMAP/auth
amendments own installed acceptance and release. No Gmail OAuth grant is required.

Desktop configures accounts, services and client access. Daily operator work
uses the remote MCP. Ordinary opted-in rule changes are direct revisioned chat
writes; privileged legacy management retains verified-owner admission. Source
checks do not establish a new installed configurator or provider acceptance.
The [data flow](operator-data-flows.md) owns these boundaries.

Hosted profiles retain separate private stores and company-memory capabilities
under the [runtime contract](cross-cutting-contracts.md). The completed sandbox
work does not enable self-serve provisioning. Current task-assignment and company
sharing evidence retain their [assignment](execution-plans/2026-10-08-explicit-task-assignment.md)
and [fenced-join](execution-plans/2026-10-08-mrcall-company-memory-sharing.md) owners.
The separate contextual-email enrollment candidate remains unreleased.

The Stripe prerelease and hosted verification remain with the
[installer](execution-plans/2026-10-16-stripe-test-installer.md) and
[startup](execution-plans/2026-10-16-stripe-startup-recovery.md) plans. Qonto typed
credentials, packaged GUI and provider comparison remain with the
[banking plan](execution-plans/2026-10-04-qonto-connection.md). No new banking or
payment effect follows from the mailbox candidate.

Production voice and revisioned company instructions retain their
[source](execution-plans/2026-10-01-telephone-notes-source-is-phone-md.md) and
[knowledge](execution-plans/2026-09-28-voice-company-knowledge.md) owners. Settings
keeps engine provider, model, budget and preparation controls separate from
headless operator and direct kernel classifier controls; see
[setup](operator-setup.md#ai-execution-and-controls).

## Unresolved

- The second Café tick on the same original and the first ordinary MrCall send
  run on dev13 in one shared acceptance window. Recurring cron entries are
  suppressed and the pause files are temporarily removed until both runs finish.
- Both normal-clone FULL checks still need the cumulative read-only, dedup,
  degraded CRM and remaining safety evidence. Gmail web interaction, public
  installer/kernel provenance and separate final review also remain open.
- Native automatic bootstrap, broad RPC parity, customer reply quality and full
  Desktop packaging retain the parent operator obligations. Historical MCP helper
  pairing does not establish wider kernel CLI or installed FULL acceptance.
- Qonto packaged/provider comparison, Stripe GUI acceptance, live PEC, Windows
  imports and Intel installer acceptance retain their existing owners.
- Provisioning/membership, same-value Settings catalog reload, product chat,
  approval isolation, Calendar and broader security verification remain open with
  their existing owners. Source checks make no paid preparation call.
- Broader spoken voice detail, repetition and latency, K3 funded-credit behavior
  and mnemonic corpus/model acceptance remain separate verification boundaries.

## Next

1. Verify both running launcher outcomes and provider evidence. Restore exact
   recurring cron and both pause files after both runs finish.
2. Complete both-clone FULL and Gmail web acceptance. Preserve the completed
   original-17 conditional result with its three unlocated identities.
3. Complete documentation review, separate final installed review and public
   provenance under the governing HB plan. Verify the seven engines after
   the actual service checkout follows Desktop main.

`````

## 2026-11-25 — Before installed dev13 and ordinary-run reconciliation

````markdown
---
doc_baseline_commit: f937091a1ab3834f17e60479d567e68b3b0ca49e
doc_baseline_date: 2026-11-22
---

# Active Context — Cross-cutting

<!-- doc-scope:start -->
Scope: the cross-cutting volatile state of mrcall-desktop — what spans
engine ↔ app or describes the repo as a whole (the JSON-RPC contract, the
release pipeline, the brand rename, monorepo conventions). Engine-only state
lives in [`../engine/docs/active-context.md`](../engine/docs/active-context.md),
app-only state in [`../app/docs/active-context.md`](../app/docs/active-context.md),
durable cross-cutting facts in [`../AGENTS.md`](../AGENTS.md) and the documents
[`README.md`](README.md) routes to, pruned narrative in
[`active-context-archive.md`](active-context-archive.md). A living snapshot of
what is *current*, targeting ≤ ~120 lines.
<!-- doc-scope:end -->

## State now

All seven hosted engines run the same immutable dev12 release from source
`a4b03ad5`. Actual process identities, arguments, listening sockets and all 492
package files match. Both normal operator clones use the exact local v0.76.1
artifact. Recurring schedules stay paused outside bounded acceptance windows. Café Production
is the routed operator MCP profile.

The [mailbox implementation](mailbox-drafts.md) uses existing primary IMAP/SMTP
app passwords. The engine owns the current mailbox draft, SMTP transmission and
exact Sent confirmation. Durable operation identities prevent retransmission
across caller retries and actual process restarts. Strict singleton full-MIME
source headers are normalized; ambiguous sources remain held. The
[migration contract](mailbox-draft-migration.md) retains original send fences and
compatible recovery without restoring discarded internal text. All seven actual
databases have completed internal draft retirement with zero provider mutations.

Installed packaged Linux Desktop 0.1.57 uses default refresh-only Firebase
persistence and restores hosted identity across full restart without persisted
ID tokens. Independent saved Gmail IMAP recipient/body edits and MCP sending have
one matching Sent/received message. Original-key replay retains the same operation
and message. The tick-created draft opening, both successful Café draft-mode
ticks, the MrCall direct-send tick, BOTH normal-clone FULL and public provenance
remain required. Gmail web is unverified.

The original 17-target order has zero remaining targets in Drafts at its first
new-route execution; the unrelated later draft is preserved. Exact read-only
reconciliation locates 14 originals in recoverable Trash and does not locate
three. The command performs zero moves and does not establish the cause of their
earlier disappearance. The HB November 23 plan and November 24 IMAP/auth
amendments own installed acceptance and release. No Gmail OAuth grant is required.

Desktop configures accounts, services and client access. Daily operator work
uses the remote MCP. Ordinary opted-in rule changes are direct revisioned chat
writes; privileged legacy management retains verified-owner admission. Source
checks do not establish a new installed configurator or provider acceptance.
The [data flow](operator-data-flows.md) owns these boundaries.

Hosted profiles retain separate private stores and company-memory capabilities
under the [runtime contract](cross-cutting-contracts.md). The completed sandbox
work does not enable self-serve provisioning. Current task-assignment and company
sharing evidence retain their [assignment](execution-plans/2026-10-08-explicit-task-assignment.md)
and [fenced-join](execution-plans/2026-10-08-mrcall-company-memory-sharing.md) owners.
The separate contextual-email enrollment candidate remains unreleased.

The Stripe prerelease and hosted verification remain with the
[installer](execution-plans/2026-10-16-stripe-test-installer.md) and
[startup](execution-plans/2026-10-16-stripe-startup-recovery.md) plans. Qonto typed
credentials, packaged GUI and provider comparison remain with the
[banking plan](execution-plans/2026-10-04-qonto-connection.md). No new banking or
payment effect follows from the mailbox candidate.

Production voice and revisioned company instructions retain their
[source](execution-plans/2026-10-01-telephone-notes-source-is-phone-md.md) and
[knowledge](execution-plans/2026-09-28-voice-company-knowledge.md) owners. Settings
keeps engine provider, model, budget and preparation controls separate from
headless operator and direct kernel classifier controls; see
[setup](operator-setup.md#ai-execution-and-controls).

## Unresolved

- Mailbox delivery needs both ordinary modes, BOTH normal-clone FULL,
  tick-created draft opening in installed Desktop and public release provenance.
  Gmail edits are independently exercised through IMAP; Gmail web is unverified. The exact 17-target Trash
  instruction remains separate from private-row retirement and later drafts.
- Native automatic bootstrap, broad RPC parity, customer reply quality and full
  Desktop packaging retain the parent operator obligations. Historical MCP helper
  pairing does not establish wider kernel CLI or installed FULL acceptance.
- Qonto packaged/provider comparison, Stripe GUI acceptance, live PEC, Windows
  imports and Intel installer acceptance retain their existing owners.
- Provisioning/membership, same-value Settings catalog reload, product chat,
  approval isolation, Calendar and broader security verification remain open with
  their existing owners. Source checks make no paid preparation call.
- Broader spoken voice detail, repetition and latency, K3 funded-credit behavior
  and mnemonic corpus/model acceptance remain separate verification boundaries.

## Next

1. Finish BOTH normal-clone FULL and immutable public release provenance.
2. Complete installed Desktop tick-draft opening and ordinary launcher tests;
   preserve recurring pauses, budgets and uncertain receipts.
3. Preserve the completed original-17 conditional result and its three unlocated
   identities, then complete public provenance and final installed review under
   the governing HB plan.
````

# Active Context Archive

Historical snapshots and the previously committed archive are retained with privacy substitutions for outside-party data, staff personal mailbox identifiers and full mailbox addresses. The operator’s company names, role labels, staff first names, technical provider names, deployment identifiers and links are retained.
This file is cold storage; current state is in active-context.md.

## 2026-11-24 — Before completed original-target next-step reconciliation

````markdown
---
doc_baseline_commit: f937091a1ab3834f17e60479d567e68b3b0ca49e
doc_baseline_date: 2026-11-22
---

# Active Context — Cross-cutting

<!-- doc-scope:start -->
Scope: the cross-cutting volatile state of mrcall-desktop — what spans
engine ↔ app or describes the repo as a whole (the JSON-RPC contract, the
release pipeline, the brand rename, monorepo conventions). Engine-only state
lives in [`../engine/docs/active-context.md`](../engine/docs/active-context.md),
app-only state in [`../app/docs/active-context.md`](../app/docs/active-context.md),
durable cross-cutting facts in [`../AGENTS.md`](../AGENTS.md) and the documents
[`README.md`](README.md) routes to, pruned narrative in
[`active-context-archive.md`](active-context-archive.md). A living snapshot of
what is *current*, targeting ≤ ~120 lines.
<!-- doc-scope:end -->

## State now

All seven hosted engines run the same immutable dev12 release from source
`a4b03ad5`. Actual process identities, arguments, listening sockets and all 492
package files match. Both normal operator clones use the exact local v0.76.1
artifact. Recurring schedules stay paused outside bounded acceptance windows. Café Production
is the routed operator MCP profile.

The [mailbox implementation](mailbox-drafts.md) uses existing primary IMAP/SMTP
app passwords. The engine owns the current mailbox draft, SMTP transmission and
exact Sent confirmation. Durable operation identities prevent retransmission
across caller retries and actual process restarts. Strict singleton full-MIME
source headers are normalized; ambiguous sources remain held. The
[migration contract](mailbox-draft-migration.md) retains original send fences and
compatible recovery without restoring discarded internal text. All seven actual
databases have completed internal draft retirement with zero provider mutations.

Installed packaged Linux Desktop 0.1.57 uses default refresh-only Firebase
persistence and restores hosted identity across full restart without persisted
ID tokens. Independent saved Gmail IMAP recipient/body edits and MCP sending have
one matching Sent/received message. Original-key replay retains the same operation
and message. The tick-created draft opening, both successful Café draft-mode
ticks, the MrCall direct-send tick, BOTH normal-clone FULL and public provenance
remain required. Gmail web is unverified.

The original 17-target order has zero remaining targets in Drafts at its first
new-route execution; the unrelated later draft is preserved. Exact read-only
reconciliation locates 14 originals in recoverable Trash and does not locate
three. The command performs zero moves and does not establish the cause of their
earlier disappearance. The HB November 23 plan and November 24 IMAP/auth
amendments own installed acceptance and release. No Gmail OAuth grant is required.

Desktop configures accounts, services and client access. Daily operator work
uses the remote MCP. Ordinary opted-in rule changes are direct revisioned chat
writes; privileged legacy management retains verified-owner admission. Source
checks do not establish a new installed configurator or provider acceptance.
The [data flow](operator-data-flows.md) owns these boundaries.

Hosted profiles retain separate private stores and company-memory capabilities
under the [runtime contract](cross-cutting-contracts.md). The completed sandbox
work does not enable self-serve provisioning. Current task-assignment and company
sharing evidence retain their [assignment](execution-plans/2026-10-08-explicit-task-assignment.md)
and [fenced-join](execution-plans/2026-10-08-mrcall-company-memory-sharing.md) owners.
The separate contextual-email enrollment candidate remains unreleased.

The Stripe prerelease and hosted verification remain with the
[installer](execution-plans/2026-10-16-stripe-test-installer.md) and
[startup](execution-plans/2026-10-16-stripe-startup-recovery.md) plans. Qonto typed
credentials, packaged GUI and provider comparison remain with the
[banking plan](execution-plans/2026-10-04-qonto-connection.md). No new banking or
payment effect follows from the mailbox candidate.

Production voice and revisioned company instructions retain their
[source](execution-plans/2026-10-01-telephone-notes-source-is-phone-md.md) and
[knowledge](execution-plans/2026-09-28-voice-company-knowledge.md) owners. Settings
keeps engine provider, model, budget and preparation controls separate from
headless operator and direct kernel classifier controls; see
[setup](operator-setup.md#ai-execution-and-controls).

## Unresolved

- Mailbox delivery needs both ordinary modes, BOTH normal-clone FULL,
  tick-created draft opening in installed Desktop and public release provenance.
  Gmail edits are independently exercised through IMAP; Gmail web is unverified. The exact 17-target Trash
  instruction remains separate from private-row retirement and later drafts.
- Native automatic bootstrap, broad RPC parity, customer reply quality and full
  Desktop packaging retain the parent operator obligations. Historical MCP helper
  pairing does not establish wider kernel CLI or installed FULL acceptance.
- Qonto packaged/provider comparison, Stripe GUI acceptance, live PEC, Windows
  imports and Intel installer acceptance retain their existing owners.
- Provisioning/membership, same-value Settings catalog reload, product chat,
  approval isolation, Calendar and broader security verification remain open with
  their existing owners. Source checks make no paid preparation call.
- Broader spoken voice detail, repetition and latency, K3 funded-credit behavior
  and mnemonic corpus/model acceptance remain separate verification boundaries.

## Next

1. Finish BOTH normal-clone FULL and immutable public release provenance.
2. Complete installed Desktop tick-draft opening and ordinary launcher tests;
   preserve recurring pauses, budgets and uncertain receipts.
3. Reconcile original 17 absence with exact provider evidence, then complete public
   provenance and final installed review under the governing HB plan.

````

## 2026-11-24 — Before mailbox snapshot reconciliation

````markdown
---
doc_baseline_commit: f937091a1ab3834f17e60479d567e68b3b0ca49e
doc_baseline_date: 2026-11-22
---

# Active Context — Cross-cutting

<!-- doc-scope:start -->
Scope: the cross-cutting volatile state of mrcall-desktop — what spans
engine ↔ app or describes the repo as a whole (the JSON-RPC contract, the
release pipeline, the brand rename, monorepo conventions). Engine-only state
lives in [`../engine/docs/active-context.md`](../engine/docs/active-context.md),
app-only state in [`../app/docs/active-context.md`](../app/docs/active-context.md),
durable cross-cutting facts in [`../AGENTS.md`](../AGENTS.md) and the documents
[`README.md`](README.md) routes to, pruned narrative in
[`active-context-archive.md`](active-context-archive.md). A living snapshot of
what is *current*, targeting ≤ ~120 lines.
<!-- doc-scope:end -->

## State now

All seven hosted engines run the same immutable dev12 release from source
`a4b03ad5`. Actual process identities, arguments, listening sockets and all 492
package files match. Both normal operator clones use the exact local v0.76.1
artifact. Recurring schedules stay paused outside bounded acceptance windows. Café Production
is the routed operator MCP profile.

The [mailbox implementation](mailbox-drafts.md) uses existing primary IMAP/SMTP
app passwords. Legacy retirement on all seven actual databases discards 175
internal draft rows and clears 47 campaign contacts without provider mutations.
Original 118 send identities remain: 93 have exact Sent proof and 25 stay uncertain.
The [migration contract](mailbox-draft-migration.md) retains source fences,
journals and compatible recovery. Desktop 0.1.57 uses default refresh-only
Firebase persistence. The installed Linux Electron bundle restores real hosted
identity across full restart without persisting either ID token. The controlled
Gmail IMAP edit and MCP send produce one matching Sent/received message. Replaying
the original key after the actual engine restart retires only that exact draft;
another replay retains the same operation and message. The first ordinary Café tick fails before test work: sender rollup hides the
verified original, while a separate source has a folded Message-ID. Installed
dev12 normalizes strict singleton headers. Both normal clones install the
reviewed immutable kernel selection correction. Ordinary ticks and public installer
release provenance remain required.

The first new-route original 17 check finds all originals absent and preserves
one unrelated draft. It moves zero messages. Exact read-only Trash reconciliation
locates 14 originals; three are absent from both searched folders. The HB November 23 plan and November 24 IMAP/auth amendments own current
acceptance, evidence and release. Both normal clone installations are verified; FULL and public provenance
remain in progress. No Gmail OAuth grant is required.

Desktop configures accounts, services and client access. Daily operator work
uses the remote MCP. Ordinary opted-in rule changes are direct revisioned chat
writes; privileged legacy management retains verified-owner admission. Source
checks do not establish a new installed configurator or provider acceptance.
The [data flow](operator-data-flows.md) owns these boundaries.

Hosted profiles retain separate private stores and company-memory capabilities
under the [runtime contract](cross-cutting-contracts.md). The completed sandbox
work does not enable self-serve provisioning. Current task-assignment and company
sharing evidence retain their [assignment](execution-plans/2026-10-08-explicit-task-assignment.md)
and [fenced-join](execution-plans/2026-10-08-mrcall-company-memory-sharing.md) owners.
The separate contextual-email enrollment candidate remains unreleased.

The Stripe prerelease and hosted verification remain with the
[installer](execution-plans/2026-10-16-stripe-test-installer.md) and
[startup](execution-plans/2026-10-16-stripe-startup-recovery.md) plans. Qonto typed
credentials, packaged GUI and provider comparison remain with the
[banking plan](execution-plans/2026-10-04-qonto-connection.md). No new banking or
payment effect follows from the mailbox candidate.

Production voice and revisioned company instructions retain their
[source](execution-plans/2026-10-01-telephone-notes-source-is-phone-md.md) and
[knowledge](execution-plans/2026-09-28-voice-company-knowledge.md) owners. Settings
keeps engine provider, model, budget and preparation controls separate from
headless operator and direct kernel classifier controls; see
[setup](operator-setup.md#ai-execution-and-controls).

## Unresolved

- Mailbox delivery needs both ordinary modes, BOTH normal-clone FULL,
  tick-created draft opening in installed Desktop and public release provenance.
  Gmail edits are independently exercised through IMAP; Gmail web is unverified. The exact 17-target Trash
  instruction remains separate from private-row retirement and later drafts.
- Native automatic bootstrap, broad RPC parity, customer reply quality and full
  Desktop packaging retain the parent operator obligations. Historical MCP helper
  pairing does not establish wider kernel CLI or installed FULL acceptance.
- Qonto packaged/provider comparison, Stripe GUI acceptance, live PEC, Windows
  imports and Intel installer acceptance retain their existing owners.
- Provisioning/membership, same-value Settings catalog reload, product chat,
  approval isolation, Calendar and broader security verification remain open with
  their existing owners. Source checks make no paid preparation call.
- Broader spoken voice detail, repetition and latency, K3 funded-credit behavior
  and mnemonic corpus/model acceptance remain separate verification boundaries.

## Next

1. Finish BOTH normal-clone FULL and immutable public release provenance.
2. Complete installed Desktop tick-draft opening and ordinary launcher tests;
   preserve recurring pauses, budgets and uncertain receipts.
3. Reconcile original 17 absence with exact provider evidence, then complete public
   provenance and final installed review under the governing HB plan.

````

## 2026-11-24 — Before verified v0.76.1 normal adoption

````markdown
---
doc_baseline_commit: f937091a1ab3834f17e60479d567e68b3b0ca49e
doc_baseline_date: 2026-11-22
---

# Active Context — Cross-cutting

<!-- doc-scope:start -->
Scope: the cross-cutting volatile state of mrcall-desktop — what spans
engine ↔ app or describes the repo as a whole (the JSON-RPC contract, the
release pipeline, the brand rename, monorepo conventions). Engine-only state
lives in [`../engine/docs/active-context.md`](../engine/docs/active-context.md),
app-only state in [`../app/docs/active-context.md`](../app/docs/active-context.md),
durable cross-cutting facts in [`../AGENTS.md`](../AGENTS.md) and the documents
[`README.md`](README.md) routes to, pruned narrative in
[`active-context-archive.md`](active-context-archive.md). A living snapshot of
what is *current*, targeting ≤ ~120 lines.
<!-- doc-scope:end -->

## State now

All seven hosted engines run the same immutable dev12 release from source
`a4b03ad5`. Actual process identities, arguments, listening sockets and all 492
package files match. Both normal operator clones use the exact local v0.76.0
artifact. Recurring schedules stay paused outside bounded acceptance windows. Café Production
is the routed operator MCP profile.

The [mailbox implementation](mailbox-drafts.md) uses existing primary IMAP/SMTP
app passwords. Legacy retirement on all seven actual databases discards 175
internal draft rows and clears 47 campaign contacts without provider mutations.
Original 118 send identities remain: 93 have exact Sent proof and 25 stay uncertain.
The [migration contract](mailbox-draft-migration.md) retains source fences,
journals and compatible recovery. Desktop 0.1.57 uses default refresh-only
Firebase persistence. The installed Linux Electron bundle restores real hosted
identity across full restart without persisting either ID token. The controlled
Gmail IMAP edit and MCP send produce one matching Sent/received message. Replaying
the original key after the actual engine restart retires only that exact draft;
another replay retains the same operation and message. The first ordinary Café tick fails before test work: sender rollup hides the
verified original, while a separate source has a folded Message-ID. Installed
dev12 normalizes strict singleton headers; the reviewed kernel correction
requires its forward immutable release. Ordinary ticks and public installer
release provenance remain required.

The first new-route original 17 check finds all originals absent and preserves
one unrelated draft. It moves zero messages. Exact read-only Trash reconciliation
locates 14 originals; three are absent from both searched folders. The HB November 23 plan and November 24 IMAP/auth amendments own current
acceptance, evidence and release. Both normal clone installations are verified; FULL and public provenance
remain in progress. No Gmail OAuth grant is required.

Desktop configures accounts, services and client access. Daily operator work
uses the remote MCP. Ordinary opted-in rule changes are direct revisioned chat
writes; privileged legacy management retains verified-owner admission. Source
checks do not establish a new installed configurator or provider acceptance.
The [data flow](operator-data-flows.md) owns these boundaries.

Hosted profiles retain separate private stores and company-memory capabilities
under the [runtime contract](cross-cutting-contracts.md). The completed sandbox
work does not enable self-serve provisioning. Current task-assignment and company
sharing evidence retain their [assignment](execution-plans/2026-10-08-explicit-task-assignment.md)
and [fenced-join](execution-plans/2026-10-08-mrcall-company-memory-sharing.md) owners.
The separate contextual-email enrollment candidate remains unreleased.

The Stripe prerelease and hosted verification remain with the
[installer](execution-plans/2026-10-16-stripe-test-installer.md) and
[startup](execution-plans/2026-10-16-stripe-startup-recovery.md) plans. Qonto typed
credentials, packaged GUI and provider comparison remain with the
[banking plan](execution-plans/2026-10-04-qonto-connection.md). No new banking or
payment effect follows from the mailbox candidate.

Production voice and revisioned company instructions retain their
[source](execution-plans/2026-10-01-telephone-notes-source-is-phone-md.md) and
[knowledge](execution-plans/2026-09-28-voice-company-knowledge.md) owners. Settings
keeps engine provider, model, budget and preparation controls separate from
headless operator and direct kernel classifier controls; see
[setup](operator-setup.md#ai-execution-and-controls).

## Unresolved

- Mailbox delivery needs both ordinary modes, BOTH normal-clone FULL,
  tick-created draft opening in installed Desktop and public release provenance.
  Gmail edits are independently exercised through IMAP; Gmail web is unverified. The exact 17-target Trash
  instruction remains separate from private-row retirement and later drafts.
- Native automatic bootstrap, broad RPC parity, customer reply quality and full
  Desktop packaging retain the parent operator obligations. Historical MCP helper
  pairing does not establish wider kernel CLI or installed FULL acceptance.
- Qonto packaged/provider comparison, Stripe GUI acceptance, live PEC, Windows
  imports and Intel installer acceptance retain their existing owners.
- Provisioning/membership, same-value Settings catalog reload, product chat,
  approval isolation, Calendar and broader security verification remain open with
  their existing owners. Source checks make no paid preparation call.
- Broader spoken voice detail, repetition and latency, K3 funded-credit behavior
  and mnemonic corpus/model acceptance remain separate verification boundaries.

## Next

1. Finish BOTH normal-clone FULL and immutable public release provenance.
2. Complete installed Desktop tick-draft opening and ordinary launcher tests;
   preserve recurring pauses, budgets and uncertain receipts.
3. Reconcile original 17 absence with exact provider evidence, then complete public
   provenance and final installed review under the governing HB plan.

````

## 2026-11-24 — Before dev12 installed checkpoint

````markdown
---
doc_baseline_commit: f937091a1ab3834f17e60479d567e68b3b0ca49e
doc_baseline_date: 2026-11-22
---

# Active Context — Cross-cutting

<!-- doc-scope:start -->
Scope: the cross-cutting volatile state of mrcall-desktop — what spans
engine ↔ app or describes the repo as a whole (the JSON-RPC contract, the
release pipeline, the brand rename, monorepo conventions). Engine-only state
lives in [`../engine/docs/active-context.md`](../engine/docs/active-context.md),
app-only state in [`../app/docs/active-context.md`](../app/docs/active-context.md),
durable cross-cutting facts in [`../AGENTS.md`](../AGENTS.md) and the documents
[`README.md`](README.md) routes to, pruned narrative in
[`active-context-archive.md`](active-context-archive.md). A living snapshot of
what is *current*, targeting ≤ ~120 lines.
<!-- doc-scope:end -->

## State now

All seven hosted engines run the same immutable dev11 release from source
`6a788274`. Actual process identities, arguments, listening sockets and all 492
package files match. Both normal operator clones use the exact local v0.76.0
artifact. Recurring schedules stay paused outside bounded acceptance windows. Café Production
is the routed operator MCP profile.

The [mailbox implementation](mailbox-drafts.md) uses existing primary IMAP/SMTP
app passwords. Legacy retirement on all seven actual databases discards 175
internal draft rows and clears 47 campaign contacts without provider mutations.
Original 118 send identities remain: 93 have exact Sent proof and 25 stay uncertain.
The [migration contract](mailbox-draft-migration.md) retains source fences,
journals and compatible recovery. Desktop 0.1.57 uses default refresh-only
Firebase persistence. The installed Linux Electron bundle restores real hosted
identity across full restart without persisting either ID token. The controlled
Gmail IMAP edit and MCP send produce one matching Sent/received message. Replaying
the original key after the actual engine restart retires only that exact draft;
another replay retains the same operation and message. Ordinary ticks and public
installer release provenance remain separately required.

The first new-route original 17 check finds all originals absent and preserves
one unrelated draft. It moves zero messages. Exact read-only Trash reconciliation
locates 14 originals; three are absent from both searched folders. The HB November 23 plan and November 24 IMAP/auth amendments own current
acceptance, evidence and release. Both normal clone installations are verified; FULL and public provenance
remain in progress. No Gmail OAuth grant is required.

Desktop configures accounts, services and client access. Daily operator work
uses the remote MCP. Ordinary opted-in rule changes are direct revisioned chat
writes; privileged legacy management retains verified-owner admission. Source
checks do not establish a new installed configurator or provider acceptance.
The [data flow](operator-data-flows.md) owns these boundaries.

Hosted profiles retain separate private stores and company-memory capabilities
under the [runtime contract](cross-cutting-contracts.md). The completed sandbox
work does not enable self-serve provisioning. Current task-assignment and company
sharing evidence retain their [assignment](execution-plans/2026-10-08-explicit-task-assignment.md)
and [fenced-join](execution-plans/2026-10-08-mrcall-company-memory-sharing.md) owners.
The separate contextual-email enrollment candidate remains unreleased.

The Stripe prerelease and hosted verification remain with the
[installer](execution-plans/2026-10-16-stripe-test-installer.md) and
[startup](execution-plans/2026-10-16-stripe-startup-recovery.md) plans. Qonto typed
credentials, packaged GUI and provider comparison remain with the
[banking plan](execution-plans/2026-10-04-qonto-connection.md). No new banking or
payment effect follows from the mailbox candidate.

Production voice and revisioned company instructions retain their
[source](execution-plans/2026-10-01-telephone-notes-source-is-phone-md.md) and
[knowledge](execution-plans/2026-09-28-voice-company-knowledge.md) owners. Settings
keeps engine provider, model, budget and preparation controls separate from
headless operator and direct kernel classifier controls; see
[setup](operator-setup.md#ai-execution-and-controls).

## Unresolved

- Mailbox delivery needs both ordinary modes, BOTH normal-clone FULL,
  tick-created draft opening in installed Desktop and public release provenance.
  Gmail edits are independently exercised through IMAP; Gmail web is unverified. The exact 17-target Trash
  instruction remains separate from private-row retirement and later drafts.
- Native automatic bootstrap, broad RPC parity, customer reply quality and full
  Desktop packaging retain the parent operator obligations. Historical MCP helper
  pairing does not establish wider kernel CLI or installed FULL acceptance.
- Qonto packaged/provider comparison, Stripe GUI acceptance, live PEC, Windows
  imports and Intel installer acceptance retain their existing owners.
- Provisioning/membership, same-value Settings catalog reload, product chat,
  approval isolation, Calendar and broader security verification remain open with
  their existing owners. Source checks make no paid preparation call.
- Broader spoken voice detail, repetition and latency, K3 funded-credit behavior
  and mnemonic corpus/model acceptance remain separate verification boundaries.

## Next

1. Finish BOTH normal-clone FULL and immutable public release provenance.
2. Complete installed Desktop tick-draft opening and ordinary launcher tests;
   preserve recurring pauses, budgets and uncertain receipts.
3. Reconcile original 17 absence with exact provider evidence, then complete public
   provenance and final installed review under the governing HB plan.

````


## 2026-11-24 — Pre-cutover mailbox snapshot

````markdown

---
doc_baseline_commit: f937091a1ab3834f17e60479d567e68b3b0ca49e
doc_baseline_date: 2026-11-22
---

# Active Context — Cross-cutting

<!-- doc-scope:start -->
Scope: the cross-cutting volatile state of mrcall-desktop — what spans
engine ↔ app or describes the repo as a whole (the JSON-RPC contract, the
release pipeline, the brand rename, monorepo conventions). Engine-only state
lives in [`../engine/docs/active-context.md`](../engine/docs/active-context.md),
app-only state in [`../app/docs/active-context.md`](../app/docs/active-context.md),
durable cross-cutting facts in [`../AGENTS.md`](../AGENTS.md) and the documents
[`README.md`](README.md) routes to, pruned narrative in
[`active-context-archive.md`](active-context-archive.md). A living snapshot of
what is *current*, targeting ≤ ~120 lines.
<!-- doc-scope:end -->

## State now

All seven hosted engines run dev7. Both installed operator clones use kernel
v0.74.1 and their recurring schedules are paused. Café 124 Production is the
routed operator MCP profile. The current runtime is separate from the source
candidate described below.

The [mailbox candidate](mailbox-drafts.md) uses primary-mailbox IMAP and raw SMTP
with the existing app password. Exact current-message handles replace the
unreleased API container assumption. Editable text lives only in the mailbox;
body-free receipts bind effects and replacement lineage across restart. The
[legacy migration](mailbox-draft-migration.md) discards internal rows without
publication. The IMAP source milestone and installed acceptance are tracked in
the HB November 24 amendment and governing November 23 delivery plan.

No Gmail OAuth grant is required. Production remains dev7; candidate cutover,
legacy retirement and real ordinary acceptance ticks remain unverified. The
previous dev1 paired-build recipe remains [historical source evidence](operator-source-build.md).

Desktop configures accounts, services and client access. Daily operator work
uses the remote MCP. Ordinary opted-in rule changes are direct revisioned chat
writes; privileged legacy management retains verified-owner admission. Source
checks do not establish a new installed configurator or provider acceptance.
The [data flow](operator-data-flows.md) owns these boundaries.

Hosted profiles retain separate private stores and company-memory capabilities
under the [runtime contract](cross-cutting-contracts.md). The completed sandbox
work does not enable self-serve provisioning. Current task-assignment and company
sharing evidence retain their [assignment](execution-plans/2026-10-08-explicit-task-assignment.md)
and [fenced-join](execution-plans/2026-10-08-mrcall-company-memory-sharing.md) owners.
The separate contextual-email enrollment candidate remains unreleased.

The Stripe prerelease and hosted verification remain with the
[installer](execution-plans/2026-10-16-stripe-test-installer.md) and
[startup](execution-plans/2026-10-16-stripe-startup-recovery.md) plans. Qonto typed
credentials, packaged GUI and provider comparison remain with the
[banking plan](execution-plans/2026-10-04-qonto-connection.md). No new banking or
payment effect follows from the mailbox candidate.

Production voice and revisioned company instructions retain their
[source](execution-plans/2026-10-01-telephone-notes-source-is-phone-md.md) and
[knowledge](execution-plans/2026-09-28-voice-company-knowledge.md) owners. Settings
keeps engine provider, model, budget and preparation controls separate from
headless operator and direct kernel classifier controls; see
[setup](operator-setup.md#ai-execution-and-controls).

## Unresolved

- Mailbox delivery needs final IMAP package verification and
  all installed-product acceptance checks. The replacement transport has fresh source approval. Synthetic
  browser/provider tests are source evidence only. The exact 17-target Trash
  instruction remains separate from private-row retirement and later drafts.
- Native automatic bootstrap, broad RPC parity, customer reply quality and full
  Desktop packaging retain the parent operator obligations. Historical MCP helper
  pairing does not establish wider kernel CLI or installed FULL acceptance.
- Qonto packaged/provider comparison, Stripe GUI acceptance, live PEC, Windows
  imports and Intel installer acceptance retain their existing owners.
- Provisioning/membership, same-value Settings catalog reload, product chat,
  approval isolation, Calendar and broader security verification remain open with
  their existing owners. Source checks make no paid preparation call.
- Broader spoken voice detail, repetition and latency, K3 funded-credit behavior
  and mnemonic corpus/model acceptance remain separate verification boundaries.

## Next

1. Finish immutable IMAP artifacts, migration rehearsal and documentation verification.
2. Complete reviewed cutover, exact 17-target Trash and actual Desktop/MCP and
   ordinary launcher tests; preserve recurring pauses, budgets and receipts.
3. Continue unrelated work under its existing owner and acceptance boundary.



````

## 2026-11-24 — Superseded API transport snapshot

````markdown

---
doc_baseline_commit: f937091a1ab3834f17e60479d567e68b3b0ca49e
doc_baseline_date: 2026-11-22
---

# Active Context — Cross-cutting

<!-- doc-scope:start -->
Scope: the cross-cutting volatile state of mrcall-desktop — what spans
engine ↔ app or describes the repo as a whole (the JSON-RPC contract, the
release pipeline, the brand rename, monorepo conventions). Engine-only state
lives in [`../engine/docs/active-context.md`](../engine/docs/active-context.md),
app-only state in [`../app/docs/active-context.md`](../app/docs/active-context.md),
durable cross-cutting facts in [`../AGENTS.md`](../AGENTS.md) and the documents
[`README.md`](README.md) routes to, pruned narrative in
[`active-context-archive.md`](active-context-archive.md). A living snapshot of
what is *current*, targeting ≤ ~120 lines.
<!-- doc-scope:end -->

## State now

All seven hosted engines run dev7. Both installed operator clones use kernel
v0.74.1 and their recurring schedules are paused. Café 124 Production is the
routed operator MCP profile. The current runtime is separate from the source
candidate described below.

The [mailbox candidate](mailbox-drafts.md) replaces editable private drafts with
native Gmail draft containers shared by Desktop, MCP and kernel requests. The
engine/Desktop milestone and the [legacy migration](mailbox-draft-migration.md)
have source approval. The extended campaign producer keeps native handles and
body-free recovery metadata. Migration compatibility has independent approval after seven copied-profile
rehearsals. Kernel source integration is approved and the full kernel suite exits zero. Final operational review and installed acceptance remain open under the [leaf plan](execution-plans/2026-11-23-mailbox-drafts.md)
and its governing HB plan.

Gmail authorization is absent from all seven live credential inventories. The
existing application client and service-user consent bootstrap are ready. No
candidate cutover, destructive migration or real operator acceptance tick is
established. The previous dev1 paired-build recipe remains
[historical source evidence](operator-source-build.md), with its own unchanged
publication and reconstruction obligations.

Desktop configures accounts, services and client access. Daily operator work
uses the remote MCP. Ordinary opted-in rule changes are direct revisioned chat
writes; privileged legacy management retains verified-owner admission. Source
checks do not establish a new installed configurator or provider acceptance.
The [data flow](operator-data-flows.md) owns these boundaries.

Hosted profiles retain separate private stores and company-memory capabilities
under the [runtime contract](cross-cutting-contracts.md). The completed sandbox
work does not enable self-serve provisioning. Current task-assignment and company
sharing evidence retain their [assignment](execution-plans/2026-10-08-explicit-task-assignment.md)
and [fenced-join](execution-plans/2026-10-08-mrcall-company-memory-sharing.md) owners.
The separate contextual-email enrollment candidate remains unreleased.

The Stripe prerelease and hosted verification remain with the
[installer](execution-plans/2026-10-16-stripe-test-installer.md) and
[startup](execution-plans/2026-10-16-stripe-startup-recovery.md) plans. Qonto typed
credentials, packaged GUI and provider comparison remain with the
[banking plan](execution-plans/2026-10-04-qonto-connection.md). No new banking or
payment effect follows from the mailbox candidate.

Production voice and revisioned company instructions retain their
[source](execution-plans/2026-10-01-telephone-notes-source-is-phone-md.md) and
[knowledge](execution-plans/2026-09-28-voice-company-knowledge.md) owners. Settings
keeps engine provider, model, budget and preparation controls separate from
headless operator and direct kernel classifier controls; see
[setup](operator-setup.md#ai-execution-and-controls).

## Unresolved

- Mailbox delivery needs Gmail account consent, final package verification and
  all installed-product acceptance checks. Source integration is approved. Synthetic
  browser/provider tests are source evidence only. The exact 17-target Trash
  instruction remains separate from private-row retirement and later drafts.
- Native automatic bootstrap, broad RPC parity, customer reply quality and full
  Desktop packaging retain the parent operator obligations. Historical MCP helper
  pairing does not establish wider kernel CLI or installed FULL acceptance.
- Qonto packaged/provider comparison, Stripe GUI acceptance, live PEC, Windows
  imports and Intel installer acceptance retain their existing owners.
- Provisioning/membership, same-value Settings catalog reload, product chat,
  approval isolation, Calendar and broader security verification remain open with
  their existing owners. Source checks make no paid preparation call.
- Broader spoken voice detail, repetition and latency, K3 funded-credit behavior
  and mnemonic corpus/model acceptance remain separate verification boundaries.

## Next

1. Finish release artifact and documentation verification while account consent is absent.
2. Complete Gmail consent, the reviewed cutover and actual Desktop/MCP and ordinary
   launcher tests; preserve paused recurring schedules and operation receipts.
3. Continue unrelated work under its existing plan, without treating the mailbox
   source milestone as acceptance of another installation or provider flow.



````
## 2026-11-24 — Previously committed archive body

`````markdown
## 2026-11-23 — Mailbox integration before M2 source approval

The [mailbox candidate](mailbox-drafts.md) replaces editable private drafts with
native Gmail draft containers shared by Desktop, MCP and kernel requests. The
engine/Desktop milestone and the [legacy migration](mailbox-draft-migration.md)
have source approval. The extended campaign producer keeps native handles and
body-free recovery metadata. Migration compatibility has independent approval after seven copied-profile
rehearsals. Kernel integration, final review and installed acceptance remain open under the [leaf plan](execution-plans/2026-11-23-mailbox-drafts.md)
and its governing HB plan.

- Mailbox delivery needs Gmail account consent, integrated kernel review, a
  reviewed complete package and all installed-product acceptance checks. Synthetic
  browser/provider tests are source evidence only. The exact 17-target Trash
  instruction remains separate from private-row retirement and later drafts.

1. Finish mailbox integration and source checks while account consent is absent.

## 2026-11-23 — Cross-cutting snapshot before mailbox consolidation

---
doc_baseline_commit: f937091a1ab3834f17e60479d567e68b3b0ca49e
doc_baseline_date: 2026-11-22
---

# Active Context — Cross-cutting



## State now

The [mailbox draft candidate](mailbox-drafts.md) has approved integrated
engine/Desktop and [legacy migration](mailbox-draft-migration.md) milestones.
Its [leaf plan](execution-plans/2026-11-23-mailbox-drafts.md) retains source checks
and the governing HB installed acceptance. Native Gmail authorization is absent;
application client configuration and a service-user consent bootstrap are ready.
All seven live processes remain on dev7. No candidate deployment, real operator
tick or destructive migration is established.

The [current-main operator source](execution-plans/2026-11-06-operator-mcp-main-integration.md)
combines scoped MCP reads, managed rule writing and normal-engine draft/recovery
with main's existing contextual guards. M1 admission/rule wiring and M2 guarded
causal transactions and M3 packaging are independently APPROVED. Source commit
`9ecd8aae418f71ea93b18695f9763858a6e10de4` rebuilds the same wheel hashes from
fixed Git inputs; its combined guarded/SDK collection passes 42 cases. The [paired build contract](operator-source-build.md)
binds 373 engine paths and 136 kernel paths to reviewed source, resources and guards.
Kernel source `67bf9ddc` is published under main `f8085ba`; its broader exact-publication,
sent-mirror and exact-send engine capabilities are outside this Desktop slice.
Source/package verification and publication status belong to that plan and its
completion record. Shared P5 sources and the original MCP candidates are preserved.

Desktop is the configurator for accounts, services and client access. Opted-in
ordinary rule changes use direct revisioned chat writes without per-rule Desktop
confirmation. Native legacy decision/import APIs retain owner admission and the
kernel scheduled denials. The existing operator has dated actual Codex evidence
for identity, mail/context, memory/project reads, rules and saved results; these
source packages do not establish a new native GUI or installed composition.

Published Desktop v0.1.56 assignment reads and company sharing retain their
[assignment](execution-plans/2026-10-08-explicit-task-assignment.md) and
[fenced-join](execution-plans/2026-10-08-mrcall-company-memory-sharing.md) evidence.
The new contextual guards are source-only relative to the hosted fleet. This
source work activates no enrollment, real assignment or sending authority.

The Stripe prerelease and hosted evidence remain with its
[installer](execution-plans/2026-10-16-stripe-test-installer.md) and
[startup](execution-plans/2026-10-16-stripe-startup-recovery.md) plans. Native Qonto
banking and source-grounded answers retain their own
[plan](execution-plans/2026-10-04-qonto-connection.md); typed-credential source,
packaged GUI/provider comparison and runtime adoption remain distinct gates.
No new installer, banking operation or provider comparison follows here.

Hosted separate-profile/company-store isolation retains its completed
[sandbox plan](execution-plans/2026-09-29-toward-sandbox.md) and
[contract](cross-cutting-contracts.md#separate-profiles-shared-company-memory).
Self-serve provisioning stays closed. Production voice, revisioned phone
instructions and archive acceptance retain their
[source](execution-plans/2026-10-01-telephone-notes-source-is-phone-md.md) and
[knowledge](execution-plans/2026-09-28-voice-company-knowledge.md) plans; broader
spoken detail, repetition and latency remain separate.

Settings separates API provider/models, budget and bounded preparation. Headless
operator and direct kernel classifier controls remain independent; see
[setup](operator-setup.md#ai-execution-and-controls). Existing spending/pause and
profile configuration are preserved. K3/funded-credit and mnemonic corpus/model
acceptance retain their owning engine and
[K3](execution-plans/2026-09-16-k3-production.md) gates.

## Unresolved

- Source Git-ref reconstruction, final documentation review and publication are
  governed by the integration plan; source results do not certify a new
  installation, native GUI, provider effects or complete dependency installation.
- Native automatic bootstrap, broad RPC parity, customer reply quality and full
  Desktop packaging retain the parent operator obligations. Wider kernel CLI,
  P5 operational/FULL and exact-send adoption are outside MCP-helper pairing.
- Qonto packaged/provider-UI comparison, Stripe installed GUI, live PEC and Windows
  imports/loose-file behavior retain their existing owners. Intel installer
  acceptance is separate from the old ARM release matrix.
- Provisioning/membership, same-value Settings catalog reload, product chat,
  approval isolation, Calendar, voice detail/latency and broader security review
  retain their existing owners. No paid preparation run is part of source checks.

## Next

1. Retain exact paired source/build/final receipts and publish only reviewed source.
2. Coordinate any later installed/P5 adoption under its separate authorization,
   preserving profile controls and actual-source identity.
3. Continue parent native/product gates from their existing evidence without
   repeating accepted memory, rule or recovery trials.

## 2026-11-06 — Prior current-main cross-cutting snapshot

## State now

Stripe is available on all seven hosted engines, including the support mailbox’s engine.
Support has authenticated connected/live status and one bounded invoice read.
Both maintained operators have canonical Stripe/bootstrap routing on all three
host paths using fixed RPC reads without generic finance chat. Desktop prerelease
`0.1.57-stripe.3` is signed/notarized and removes the extra checkbox.
Installed-GUI, all-host native selection and full stable/public-package acceptance
remain separate. The [fleet rollout](../../docs/execution-plans/2026-10-16-stripe-hosted-fleet.md)
and [operator adoption](../../docs/execution-plans/2026-10-16-stripe-operator-discovery.md)
own the runtime and installed-surface evidence.

Desktop `v0.1.56` and kernel `v0.51.0` are published. Six hosted company engines have verified
assignment reads and root-owned trust; both maintained clones install the release. Ordinary/Qonto
tasks remain private. Café 124 shares one space; MrCall's support and staff mailboxes share support's company
space after the authorized [fenced join](execution-plans/2026-10-08-mrcall-company-memory-sharing.md).
Both members have authenticated project and complete assignment reads; no real assignment is created. The [assignment
plan](execution-plans/2026-10-08-explicit-task-assignment.md) owns released local lifecycle
acceptance; release verification creates no real assignment.

The local [contextual-email
candidate](execution-plans/2026-10-08-contextual-email-assignment-guard.md) extends holds to
generic chat, known email-task context and final transport with durable enrollment and exact
source binding. It is unreleased and inactive in the hosted fleet and installed clones. Its
MrCall launcher patch is committed in the clone main branch and remains uninstalled.
Future candidate rollout requires separate authority.

Local Desktop/kernel reliability gates and task/RPC contract checks pass.
The August umbrella is retired; exact source-only evidence, withdrawn work and
remaining owners are in the [closure record](execution-plans/2026-10-07-desktop-kernel-hardening-closure.md).
No new release, clone upgrade, installer/fleet acceptance or live cleanup is implied.

Native Qonto code has reviewed engine and Desktop browser-fixture acceptance,
including private tasks, managed history and consented minimal company facts.
Support's isolated release has real authenticated banking acceptance: its
single account is connected, 30-day source sync completes across restart,
and independent provider balances/movements/flows agree with source reads.
A real managed assistant uses the bank tool and cites its source. Its
engine-formatted UTC retrieval strings match the accepted managed answer.
The six company daemons run the combined release source with their saved
controls restored; support Qonto connection and encryption checks pass. Packaged
GUI and provider UI acceptance remain unverified. `main` takes Qonto credentials only as typed login and key;
no published Desktop or hosted engine has that change ([removal](execution-plans/2026-10-08-qonto-bootstrap-removal.md)). Exact release, usage, rollback and remaining criteria belong
to the active [Qonto plan](execution-plans/2026-10-04-qonto-connection.md).

All seven existing hosted profiles run as separate Unix users with enforced
outbound allow-lists; the [sandbox rollout](execution-plans/2026-09-29-toward-sandbox.md)
is completed with two independent final approvals. Company groups share one
store per company while private profile files stay separate; the
[contract](cross-cutting-contracts.md#separate-profiles-shared-company-memory)
distinguishes OS isolation from engine-filtered personal rules.
Production preserves its voice interpreter/configuration and listener;
support preserves Qonto. Six company profiles retain assignment source pins,
and the staff member's personal mailbox retains its attachment pin and CTO-reported mail/attachment/
document acceptance. Seven operator pins use `t0-…`; production's Qonto
permission has a separate earlier drop-in. Reconcile succeeds with seven ready.
Self-serve provisioning stays closed; template/provisiond retain their shared
key dependency and the broader operational obligations remain separate.

Production uses GPT-Live for telephone service and the scoped company-knowledge
trial. Its pinned release reads revisioned `operator-instructions/phone.md`;
StarChat transcript upload is cancelled. Private call archives are accepted.
The source migration does not establish broader spoken-detail or latency
acceptance. Mario has no operator schedule; the 124 schedule reads his inbox,
and his project permissions deny instruction writes. Runtime/source identity
and prior acceptance belong to the
[source plan](execution-plans/2026-10-01-telephone-notes-source-is-phone-md.md)
and [knowledge plan](execution-plans/2026-09-28-voice-company-knowledge.md).

Production K3 uses its personal OpenRouter key with USD20/day; the other three
Café124 profiles preserve prior billing choices and USD5/day. Their saved host
configuration enables automatic work and has preparation unpaused; no run is
active in the release preflight. Preserve actual controls during rollout. Personal-key synthetic K3 acceptance
passes; funded credit acceptance remains open. See
[K3 adoption](execution-plans/2026-09-16-k3-production.md).

Mnemonic M9 source is active in all six company engines, including production.
The failed Haiku corpus criterion is deferred to M10 on the resolver-selected
model; source activation and sandbox acceptance do not close mnemonic
product/corpus gates. The [engine snapshot](../engine/docs/active-context.md)
owns the detailed state.

Settings separates provider/model selection, daily budgets and bounded
preparation. Setup verifies an engine and hands off a descriptor-based kernel
workspace. Engine and operator billing/pause controls are separate. Shared
written projects are revisioned company records. See
[operator setup](operator-setup.md#ai-execution-and-controls) and
[project memory](../engine/docs/features/project-memory.md).

External-client MCP is an unreleased local candidate in isolated worktrees;
the remote design selects profile-local Linux MCP endpoints, central grant
introspection and revisioned engine procedures; all are unimplemented.
[Data flows](operator-data-flows.md) separate these states and their authority boundaries.

Desktop `v0.1.56` combines Qonto, additional mailboxes/PEC and the auth/billing
fixes. Its Mac Apple Silicon DMG is published; installed Qonto GUI and live PEC
provider acceptance remain open. Six company profiles have mailbox migration,
primary registration and encryption startup checks; personal Gmail retains its
separate attachment pin. Windows imports and loose-file loading remain
unverified. Runtime contracts belong to [IPC](ipc-contract.md),
[host operations](remote-backend.md) and per-tree docs.

## Unresolved

- Qonto installed/packaged Electron and provider-UI comparison remain unverified.
  Hosted authentication, banking, restart/reconnect and source-grounded assistant
  acceptance have passed; the corrected UTC timestamp matches its source.
  Until one typed connection from an installed Desktop passes, no hosted engine
  holding a Qonto connection takes source without the bootstrap credential source.
  `main` never uses Qonto credential lines left in a profile `.env`; deleting them is operator work.
- Remaining Café124 billing choices and funded K3 credits are open. The reviewed
  comparison's 60 cases/240 outputs do not establish production equivalence.
- Shared-key provisioning and the broader operational floor retain their
  separate obligations. One handset's speech is not transcribed by the voice provider.
- Installed/fresh-account GUI acceptance is open. Windows remains opt-in and
  `continue-on-error`; Intel is outside the release matrix. Windows voice-note
  transcription is excluded.
- Remote provisioning needs UID/company membership. Settings catalog reload
  has a same-value gap; reopen after changes. Product chat, delegated sending,
  approval isolation, Calendar and broad security review retain their owners.
- Telephone knowledge needs spoken detail, repeated/adverse cases and measured
  latency; voice reserves remain provisional. Caller history requires a unique
  selected-contact match. Historical task/import paths need verification.

## Next

1. Verify the installed Qonto Desktop workflow and provider UI comparison when
   a signed-in GUI is available; preserve billing and pause controls.
2. Continue the knowledge plan's detail/repetition/latency gates without
   repeating completed archive acceptance.
3. Resolve remaining billing choices and preserve actual saved controls;
   release verification initiates no paid preparation run.
4. Exercise installed Mac/Windows GUI and add an external WhatsApp status reader.
5. Resume deferred work from its existing briefs when requested. Electron stays
   primary; the [thin-client brief](execution-plans/cross-machine-thin-clients.md)
   remains parked.


## 2026-10-17 — Stripe state before source publication

Stripe is available on all seven hosted engines, including the support mailbox’s engine.
Six exact V9 sources gained only Stripe files/RPC hooks; Gmail's existing source
and process were preserved. Owner-authenticated capability/status, company memory,
private controls and tenant-network checks pass. Canonical and installed service
templates also select Stripe for future profiles. Desktop test installer
`0.1.57-stripe.2` is signed/notarized; no reinstall is needed for this rollout.
Real-key reads, installed GUI and native-agent/full public-release acceptance
remain pending. The [fleet rollout](../../docs/execution-plans/2026-10-16-stripe-hosted-fleet.md) owns source/activation evidence.

## 2026-10-16 — Stripe before installer and remote enablement

The [Stripe connection](../../docs/execution-plans/2026-10-16-stripe-connection.md)
is a local development candidate: native Settings and engine-owned read-only
customer/payment/invoice/subscription access for the shared kernel skill. It has
no engine-model path or automatic import/publication. Provider, packaged UI and
operational acceptance remain pending; existing hosted services are unchanged.

## 2026-10-16 — Stripe before Settings startup repair

The Stripe test installer `0.1.57-stripe.1` is signed/notarized and available from
[Actions run 38878411430](https://github.com/hahnbanach/mrcall-desktop/actions/runs/38878411430).
The remote engine for a staff member's personal mailbox has independently reviewed Stripe enablement on its
preserved attachment source; authenticated status and tenant HTTPS connectivity
pass. Other hosted profiles are unchanged. Real-key reads, installed GUI and
full operational/public-release acceptance remain open.

## 2026-10-16 — Stripe before full hosted rollout

The Stripe test installer `0.1.57-stripe.2` is signed/notarized in
[Actions 38883997676](https://github.com/hahnbanach/mrcall-desktop/actions/runs/38883997676).
It repairs session startup, bounds loading and exposes retry instead of leaving
Settings at Checking. Source/fixture/typecheck/build and integration review pass;
installed-user recovery and real-key reads remain pending. The staff member's personal mailbox retains
its reviewed remote Stripe enablement; this repair did not alter hosted runtimes.
Full native-agent/operational acceptance and a stable Stripe release remain open.

## 2026-10-13 — Detailed sandbox closure snapshot

All seven hosted profiles run as separate Unix users with enforced outbound
allow-lists. Production voice preserves its interpreter/configuration and available
listener; support preserves its Qonto host binding. Six company profiles use the
reviewed assignment release source pin. Company stores use hashed hosted paths. Self-serve provisioning
remains closed; template/provisiond still use the shared key. Sandbox acceptance and its retained operational obligations are recorded in the
[rollout plan](execution-plans/2026-09-29-toward-sandbox.md).
The staff member's personal mailbox has CTO-reported installed-app acceptance for mail, attachment
transfer and document lookup/read by basename. Its attachment source pin is
separate from the service checkout. Representative dual-holder offboarding,
actual egress cleanup and fresh host isolation of the personal mailbox and support pass.
Seven operator pins use `t0-…`; production's existing Qonto write permission
has its own earlier file with identical effective configuration. Reconcile
succeeds with seven ready. The accepted app journey and dated concurrency
proof remain distinct from fresh auxiliary host probes. Final verdicts and
lifecycle status belong to the rollout plan. Provisioning stays closed and
its shared-key dependency is retained.

## 2026-10-08 — Launcher integration into clone main

The local [contextual-email
candidate](execution-plans/2026-10-08-contextual-email-assignment-guard.md) extends holds to
generic chat, known email-task context and final transport with durable enrollment and exact
source binding. It is unreleased and inactive in the hosted fleet and installed clones. Its
separate MrCall launcher patch is committed on a separate branch and remains uninstalled.
Future candidate rollout requires separate authority.

## 2026-10-13 — R5 state before the preserving repair

separate from the service checkout. R5 needs the pin comparison, successful
reconcile and runtime company-file/egress offboarding acceptance. Its latest
preflight is blocked by production's `zz-qonto-identity.conf`: the additional
`ReadWritePaths` directive is outside the CTO's permitted keys. All seven pin
files retain their original names and bytes; all seven daemons are active.
The new 42-hash reference excludes runtime state from `ExecStart`. No rename,
reload, reconcile or scratch lifecycle ran in this attempt. Prior isolation,
dual-identity rule removal and the historical failed reconcile remain in the
rollout plan. The Qonto workstream owns resolution of its pin and must use
`t0-…` names.

## 2026-10-13 — R5 state before the permitted-key preflight

separate from the service checkout. R5 still needs runtime acceptance of the
company-file handoff and egress cleanup repair; dual-identity rule removal and
isolation checks for the personal mailbox and support pass. The six assignment pins retain
`zz-…` after rollback: the attempted rename matched the 36 recorded hashes,
but one immediate-before/after `ExecStart` comparison changed.
Reconcile exits `3`: six ready, production refused because its independent
`zz-qonto-identity.conf` sorts after `tenant.conf`. All seven daemons remain
active. Both fresh final reviews are REVISE. No new scratch lifecycle has run. The rollout plan owns the remaining
gates and the unexplained pre-reload `mc-fd58d04802f1` `ExecStart` hash discrepancy.

## 2026-10-11 — R5 state before pin rename and reconcile

separate from the service checkout. R5 is blocked by scratch offboarding that
leaves company database/WAL/SHM ownership with the deleted user; dual-identity
rule removal and isolation checks for the personal mailbox and support pass. Six assignment
release pins also cause helper reapplication refusals despite reconcile wrapper
success; their units remain untouched. The rollout plan owns both blockers.

## 2026-10-08 — Before authorized MrCall company sharing

The local [contextual-email
candidate](execution-plans/2026-10-08-contextual-email-assignment-guard.md) extends holds to
generic chat, known email-task context and final transport with durable enrollment and exact
source binding. It is unreleased and inactive in the hosted fleet and installed clones. Its
separate MrCall launcher patch is an uninstalled handoff. Company sharing and future rollout
require separate authority.

## 2026-10-08 — Before authorized MrCall company sharing

Desktop `v0.1.56` and kernel `v0.51.0` are published. Six hosted company engines have verified
assignment reads and root-owned trust; both maintained clones install the release. Ordinary/Qonto
tasks remain private. Café 124 shares one space; MrCall's support and staff mailboxes retain separate spaces and
cannot assign across that boundary. The [assignment
plan](execution-plans/2026-10-08-explicit-task-assignment.md) owns released local lifecycle
acceptance; release verification creates no real assignment.

## 2026-10-08 — Superseded sandbox final-gate state

The staff member's personal mailbox has CTO-reported installed-app acceptance for mail, attachment
transfer and document lookup/read by basename. Its attachment source pin is
separate from the service checkout. R5 still requires representative scratch
lifecycle and consistent A/B isolation evidence, followed by final reviews.

## 2026-10-08 — Superseded release state

Desktop `v0.1.55` carries the auth and billing-business fixes; its tag and
`v0.1.54` contain neither Qonto nor PEC Settings. Both are now combined in
the next-release source with those fixes. No installer or hosted rollout is
part of this [integration](execution-plans/2026-10-05-mailboxes-qonto-release-integration.md);
installed Qonto and live PEC acceptance remain open. Windows neonize imports and
loose-file loading remain unverified. Runtime contracts belong to
[IPC](ipc-contract.md), [host operations](remote-backend.md) and per-tree docs.
WhatsApp's protocol can become stale; the checkout has a refresh loop,
production voice retains a release without it, and `whatsapp.status` has no
external reader. The app Refresh action only lists threads.

## 2026-10-08 — Before contextual email candidate reconciliation

Desktop `v0.1.56` is published with its Mac Apple Silicon installer. Company
assignment APIs have local signed-lifecycle and three-host workflow acceptance;
six hosted engines now expose complete assignment reads with root-owned trust.
Both maintained clones install kernel `v0.51.0`. Ordinary/Qonto tasks remain
private. Café 124 shares one company space; MrCall's support and staff mailboxes remain separate,
so cross-space assignment is unavailable. No real assignment mutation is part of
release verification. The [assignment plan](execution-plans/2026-10-08-explicit-task-assignment.md)
owns local delivery evidence.

## 2026-10-08 — Superseded mnemonic source deployment scope

Mnemonic M9 source is retained in nonproduction engines. The failed Haiku
corpus criterion is deferred to M10 on the resolver-selected model; sandbox
acceptance does not close mnemonic product/corpus gates. The
[engine snapshot](../engine/docs/active-context.md) owns the detailed state.

## 2026-10-08 — Superseded release state

Production voice preserves its pinned release; support has its
Qonto source pin.

## 2026-10-08 — Superseded release state

Six other daemons and saved controls remain unchanged. Packaged Desktop and provider UI acceptance
remain unverified.

## 2026-10-08 — Superseded release state

Company assignment APIs have local engine, CLI and native workflow acceptance
with signed approvals, retained audit and exact inbound coverage. Scoped draft
writes hold assigned or unknown threads; ordinary and Qonto tasks remain private.
Production enablement and live acceptance remain separate under the
[assignment plan](execution-plans/2026-10-08-explicit-task-assignment.md).

# Active Context — Archive (cross-cutting)

## 2026-10-08 — Saved preparation controls reconciled before release

Café124 profiles preserve prior billing choices and USD5/day. Those four retain
automatic work off and paused preparation.

3. Resolve remaining billing choices; keep the four Café124 preparations paused
   until an explicit bounded run is requested.


Historical narrative pruned out of [`active-context.md`](active-context.md).
That file is a living snapshot and carries only `State now` / `Unresolved` /
`Next`; anything chronological lands here instead. Newest section first.
Historical technical details are preserved with the privacy substitutions described above.


## 2026-10-08 — Assignment verification before final native acceptance

Company assignment APIs are implemented locally with signed approvals, retained
audit and exact inbound coverage. Scoped draft writes hold assigned or unknown
threads; ordinary and Qonto tasks remain private. Engine transport/regression
fixtures pass; kernel workflow/native acceptance is still in progress under the
[assignment plan](execution-plans/2026-10-08-explicit-task-assignment.md).


## 2026-10-05 — Qonto rollout and correction evidence before reconciliation

Historical execution record. Current authority and remaining acceptance are in
the [Qonto plan](execution-plans/2026-10-04-qonto-connection.md). Earlier blocked
prerequisites and empty-table observations below are superseded.

## Delivery state

- Brief review: APPROVED for native product integration.
- Plan review: APPROVED after disclosure/logging and legacy-chat compatibility repairs.
- M1: APPROVED after signed-session repair. Independent foundation/auth suite: 95 passed; real WS expiry-grace bypass refused; focused transport/RPC regressions: 21 passed, known baseline check deselected.
- M2: APPROVED after scheduling repair. Independent restart fixtures prove initial history decreases while refreshes/repairs progress; full Qonto suite: 147 passed.
- M3: APPROVED after live history admission, narration redaction and acknowledgement-receipt repairs. Independent source/history/client review and original bypass reproductions passed.
- M4: APPROVED after journal privacy, historical search metadata and real concurrent publication/pause repairs. Reviewer signed-WebSocket and exact reproductions: 5 passed; settlement/replay: 11 passed. Owner task/regression suite: 514 passed; affected publication suite: 93 passed.
- M5: APPROVED after company-confirmation and delayed finance-chat repairs. Actual Settings/preload/Python fixture journey and independent company-join closure checks pass. Packaged Electron and live bank UI remain unverified.
- M6: APPROVED for support-only deployment health and preservation. Real isolated CLI/socket rehearsal preserves old rows and company schema; SQLite restore and unauthenticated 401 admission pass. Authenticated RPC/live bank/UI criteria remain pending.
- Final focused engine suite: 518 passed; Ruff passes all 97 changed Python files. Independent native browser, company-join and Workspace history journeys pass. M6 and final reviews use fresh reviewers. M5 reused an existing context when fresh spawning was unavailable; its same-gate revisions retained that reviewer.
- Hosted/live M6 integration review: APPROVED after real authenticated banking and source-answer acceptance.
- Separate final review: APPROVED for native implementation, fixture user paths and support live banking/RPC acceptance, including the timestamp correction. Installed Desktop and provider-UI acceptance remain pending.
- Documentation closure: mechanical gate clean; semantic review has zero stale claims and four explicit unverified groups (authenticated RPC, bank acceptance, packaged/provider GUI, unrelated historical acceptance). A redundant verifier test rerun exhausted temporary disk and was stopped; only its attributed fixtures were removed. The original 518-test success evidence is intact.

## Existing evidence and verification limits — planning snapshot, 2026-10-04

Lead-provided host discovery identifies the support profile, tenant `mc-16d5836d57be`, its per-UID service unit and its UID-keyed profile directory. Only `QONTO_API_KEY` is present and it is not combined login:key; live provider authentication therefore awaits the organization API login. Fresh read-only host metadata now shows the serving checkout at `d30e5680f42117516c58333ed01b84050bdc3694`, matching the development base, after a concurrent external update. Earlier discovery found `d7c1e9afe884ca495a8e8f8ccde7f69626095396` with a bounded-proxy source difference. Revalidate checkout/process and unit metadata immediately before deployment; stage from the then-serving tree and preserve its billing code and all concurrent changes. Refuse a stale rollout if those fingerprints change during staging.
Planning was read-only apart from scratch evidence. Relevant source confirms the profile/company split, email-valued legacy owner, all-tool schema registration, bounded preparation run/item API, mnemonic commit reauthorization, blanket company join import and suffix-based hosted egress. App/engine documentation contains some historical identity assertions; code governs this plan.
Planning check: engine `venv/bin/python -m pytest -q --disable-warnings tests/services/test_preparation.py tests/memory/test_mnemonic_join_cutover.py tests/storage/test_migration_runner.py tests/rpc/test_contract_boundaries.py` returned **50 passed, 1 failed**; the pre-existing failure is undeclared `llm.models` parameters. Evidence: `/tmp/mrcall-ai-kit/qonto-native-plan/baseline-pytest.log`.
Planning check: `venv/bin/python -m unittest discover -s tests/server -p test_egress_policy.py` returned **11 tests, OK**. Running this unittest module through repository-wide pytest fixtures instead fails on the legacy absent `Settings.supabase_url`; use its native unittest entry. Evidence: `/tmp/mrcall-ai-kit/qonto-native-plan/baseline-egress.log`.
Planning check: `node scripts/test-preparation.mjs` passed with the isolated scratch React dependencies: old-engine refusal, bounded action, persistent errors, pause and account-switch journeys. Do not mutate the shared `node_modules`/venv symlinks. Evidence: `/tmp/mrcall-ai-kit/qonto-native-plan/baseline-app.log`. Lead separately observed baseline `make lint` Black failures on 70 files.
## Support rollout evidence and remaining acceptance

### Firebase default correction checkpoint — 2026-10-05

The stale engine default selected the old referrer-restricted public Firebase
key while Desktop already selected its replacement for the same project. The
main development checkout and Qonto worktree now use Desktop's public default;
explicit environment overrides remain supported. Three focused cross-tree
contract tests pass in each checkout, checking default project/key alignment
and override preservation; focused Ruff and Black checks pass. No Firebase
restrictions, authentication rules, encrypted keys or schema changed.

Fresh plan-amendment and implementation reviews returned APPROVED. The installed
support release was cloned with all 365 manifest hashes checked; only
`engine/zylch/config.py` changed, with corrective provenance in the manifest.
Only support's source pin changed and its daemon restarted. A real refresh with
no profile, injected-key-file or temporary public-key override verified the
signed support UID and authenticated `account.who_am_i`/`system.capabilities`.
The refresh token did not rotate; no ID token was persisted. The six other
services retained their PIDs, start times and configurations. The shared serving
checkout, billing sources, all egress policies, profile `.env`, injected key,
host identity, saved controls, preparation state and all 1,679 current reservation
rows remained unchanged. The parent release and exact prior drop-in are retained
for rollback. Evidence: `/tmp/mrcall-ai-kit/firebase-default-fix/`.
The fresh separate final correction review returned APPROVED. Live bank/Desktop criteria
remain open. The operator subsequently resumed banking tests; see live acceptance below.

Support imports `/home/mrcalld/releases/mrcall-qonto-support-20261005-utc-c5d2585d4140/engine`
through its own `90-qonto-native.conf` drop-in. All 365 source-file hashes match
the rehearsed candidate; the serving checkout and its billing source remain
unchanged. Its private installation identity is outside the profile at
`/var/lib/mrcall-qonto/mc-16d5836d57be/engine-instance`, with a writable private
parent for the lock. The support policy adds only `thirdparty.qonto.com` TCP443;
the three changed files are its firewall, DNS configuration and manifest.

Initial deployment evidence, 2026-10-04: the tenant's fixed unauthenticated HTTPS request reaches Qonto with TLS
verification and returns HTTP400. Its owning socket refuses unauthenticated
WebSocket admission with HTTP401. Eight private finance tables are empty.
The six other daemon PIDs, start times and configurations are unchanged; only
systemd's embedded ExecStart bookkeeping resets on daemon reload. Support's
provider, USD20 budget, preparation state, automatic-update configuration,
all 1,667 prior reservation rows, profile `.env`, injected key, encrypted OAuth
rows and company schema are preserved. Protected profile/config/key/policy
backups are under `/home/mrcalld/qonto-support-backups/20261004-qonto-native`.
The additional first-migration profile backup is losslessly compressed to
`backups/zylch.db.qonto-private-v1.20261004T193759922482Z.bak.gz` in support's
profile; decompression hashes were verified before removing its uncompressed
duplicate. The protected uncompressed rollout backup and older backups remain.

Authenticated hosted identity RPC now succeeds using the corrected default.
The previous HTTP403 `API_KEY_HTTP_REFERRER_BLOCKED` was caused by the engine's
stale public key; the Desktop-compatible default resolves it. This narrow
check made no bank request and started no paid work.

Both `QONTO_API_LOGIN` and `QONTO_API_KEY` are present in support's bootstrap
environment. On explicit resumption, authenticated test selected the operator's provider
organization and its single account for the existing MrCall company. Initial 30-day synchronization completed with 30 requests; subsequent
manual syncs completed with fresh coverage. The encrypted connection and source
reads persisted across a support-only restart. Disconnect and same-company
reconnect retained bootstrap credentials and fenced the old managed history
before any new paid reservation. The service is left connected.

There are 285 private imported transactions. Seven-day reads returned 79
movements with full fresh coverage; details and mechanical summaries retained
source references. Independent raw provider reads matched exact current and
authorized balances, ten sampled amount/currency/status/side/time records and
all period aggregate groups. An actual read-only managed assistant question
used `qonto_accounts`, returned the correct balance/currency and exact opaque
source citation, and persisted its finance provenance. Its inaccurate calendar
time conversion triggered the corrective checkpoint below; the first answer
is not accepted as correct timestamp presentation.

Fresh M6 hosted/live integration review returned APPROVED. The six other
services, shared serving checkout, billing sources, egress policies, unit
configuration and saved provider/budget/automatic-update/preparation controls
were preserved. All 1,679 starting reservation hashes remained unchanged.
Three new settled reservations appeared during the answer interval: two
assistant `untagged` calls and one separate `reply-need` classifier; do not
attribute the latter to finance chat. Total recorded usage for those three
rows is USD 0.09166. Reads/sync and invalid-history refusal created no paid
reservations. Finance preparation checkpoints and publication intents remain
zero. Evidence: `/tmp/mrcall-ai-kit/qonto-live-20261005/`.

Installed/packaged Desktop and Qonto-provider UI comparison remain unverified:
this environment has no display or signed-in provider UI. The plan stays active
for those positive criteria and any unresolved source-answer correction.

### Source timestamp presentation correction — 2026-10-05

Live M6 banking acceptance passed, but the assistant converted a correct Unix
retrieval timestamp to the wrong minute. Under the approved M3 source-grounding
scope, add engine-formatted `retrieved_at_utc` alongside retained numeric
`retrieved_at` fields in read responses, balances, movement detail and coverage.
Tell all finance model tools to cite the supplied UTC string literally, with
source/account/currency and coverage context; never derive calendar time from
Unix values. Exclude volatile retrieval strings from account source revisions.
Focused real RPC regression checks must prove matching numeric/UTC fields,
unknown-time preservation and stable balance revisions. Stage a clone of the
current support pin with only the reviewed source changes and updated manifest,
retain rollback, restart support only, and check one new managed answer against
its actual tool timestamp. No preparation/publication, changed billing controls,
bank mutation or other-tenant rollout. Review the plan amendment before editing,
then implementation before rollout, then resume the separate final gate.


Timestamp correction execution: fresh plan-amendment and implementation reviews
returned APPROVED. The 96 focused amount/read/assistant/history tests passed;
the stricter RPC timestamp test passed with zero relative and one-microsecond
absolute tolerance. Focused Ruff passed. The support source pin now selects
`mrcall-qonto-support-20261005-utc-c5d2585d4140`: all 365 manifest entries verify,
with exactly three reviewed source changes from the Firebase-corrected parent.
The prior pin/drop-in remain available. Only support restarted. Its encrypted
connection, manual sync and source reads remained healthy. An actual new managed
answer reports the correct balance, selected account, currency, exact source
citation, coverage and the literal UTC timestamp from its canonical tool result.
The corrected conversation remains valid and the bank remains connected.

The six other daemon identities/configurations, shared serving checkout, billing
sources, all egress policies, profile `.env`, injected key, host identity,
controls/preparation/bootstrap and all 1,684 reservations present immediately
before this source switch were preserved. Two new assistant reservations settled.
No finance preparation checkpoint or publication intent exists. Corrective live
evidence and private audits: `/tmp/mrcall-ai-kit/qonto-live-20261005/utc/`.
The resumed separate final review returned APPROVED for native implementation,
fixture paths and support live banking/RPC acceptance. Installed Desktop/provider
UI acceptance is still unverified in this environment; the plan stays active
for that remaining work. Banking/source correctness is no longer blocked on
login, Firebase or timestamp rendering. Across the full captured live window,
seven new settled reservations record USD 0.196353: four assistant calls and
three separate `reply-need` classifications. Earlier reservations and saved
controls are preserved; no finance preparation/publication was invoked.

## 2026-10-04 — Snapshot before native Qonto support rollout

## State now

Mnemonic M9 source through `19639d2` is included in the service checkout
imported by six nonproduction daemons. The recorded Haiku corpus failed AC 5;
the CTO's decision defers its re-measurement to M10 on the resolver-selected
model. The sandbox window did not perform mnemonic product/corpus acceptance
or close those rollout gates. Engine details are
in [the memory snapshot](../engine/docs/active-context.md).

Main and the Café 124 production voice release read standing instructions from
the reserved company-document project. Telephone conversion reads `phone.md`;
USER_NOTES is retired. See [standing instructions](../engine/docs/features/project-memory.md).

The three former K3-pinned Café124 engines import the service checkout;
their pins are preserved in root-only backups. Production runs
`phone-md-5ebe3fa` through its unchanged operator drop-ins and tenant-exec
declaration. The billing server is
`prod-99091c35`. Production uses K3 max through its personal OpenRouter key,
with a USD20/day limit. The other three profiles retain their previous billing
and model choices and USD5/day limits. All four have automatic processing off
and preparation paused. Adding a saved Anthropic key does not change the selected
provider or enable fallback. See [K3 adoption](execution-plans/2026-09-16-k3-production.md)
and [runtime contract](../engine/docs/features/k3-reasoning.md).

Personal-key K3 transport, reasoning and accounting have a successful synthetic
live acceptance; production identity, catalog and paused preparation checks pass.
A funded K3 credit response remains unverified. The separate failed credit smoke
has a conservative USD0.209 hold; hosted profile budgets are unaffected.

The [reviewed comparison](evaluations/2026-09-16-reviewed-model-comparison.md)
covers 60 cases and 240 outputs. Its findings do not estimate production error
rates or establish model equivalence.

Desktop's setup journey configures an engine, verifies its authenticated
connection, prepares data and hands off a descriptor-based cs-kernel workspace.
The engine owns mailbox processing and shared memory; the clone owns operator
procedures. Claude Code headless and kernel direct classifiers have separate
billing and pause controls. See [operator setup](operator-setup.md#ai-execution-and-controls).

GPT-Live is the sole telephone model. Café 124 serves its Desktop socket and
production telephone number through the existing tunnel. The binding selects the
intended business and production profile UID on the starter plan.
Voice configuration remains revision 6.
Production imports `mrcall-voice-cafe124-phone-md-5ebe3fa`, built from M1 base
`706fe2a` plus the reviewed voice/confinement patch. Conversion uses stored
`operator-instructions/phone.md` revision 1 (`cf61cd70…`), prompt/schema 8/6.
The reviewed derived view retains 270 initial characters, one complete detail
and six approved aliases. One K3 conversion settled; recovery preserved the
same selected facts at current source offsets. Production preview matches the
mailbox document and procedures; all six stored documents remain revision 1.
Health, authenticated binding and unsigned callback checks pass. Both clone
pause files are absent. Mario imports the service checkout and uses his tenant
socket; his accepted source preview is recorded in the source-migration plan.
Mario has no operator schedule; 124's scheduled operator reads his inbox without drafting.
Mario's project-local permissions deny instruction writes in twelve supported
command spellings, including raw `instructions.store`. Read access is preserved;
the same [Astra reviewer approved the P1 repair](evaluations/2026-10-01-astra-instruction-write-denial-rereview.md).
See the [source migration](execution-plans/2026-10-01-telephone-notes-source-is-phone-md.md).

The [pilot](execution-plans/2026-09-27-cafe124-voice-daemon.md) is completed;
the [knowledge plan](execution-plans/2026-09-28-voice-company-knowledge.md) remains
active. The owner accepted the October 1 handset call; independent review
approved its source-grounded direct service answer against the prior source.
That historical call does not certify the new conversion. Spoken company-detail
retrieval, broader repeated cases, later caller-history entailment and quantitative
latency remain open. Caller history requires a unique selected-contact match.
Archive acceptance remains APPROVED with nine funded private call archives;
StarChat transcript upload is cancelled. Old uncertain credit holds remain
quarantined. No further handset call was made for source migration.

The hosted engine is being isolated per tenant
([toward-sandbox](execution-plans/2026-09-29-toward-sandbox.md)): M1 (tool
path confinement, `run_python` refused when serving) and the host-independent
part of M2 (per-profile Unix user, dual-name company store, `rekey`,
`mrcall-tenant` helper, transitional unit template) are on `main` at
`c2b3ca5` and reviewed. **M1 is deployed to all seven daemons** (2026-09-30:
the three unpinned ones on the service checkout, the four Café124 ones as
backports onto their pinned releases, rollback recorded in the plan). All
four company stores are relocated. **All seven profiles run as their own
Unix users** (M2), production voice included with its release preserved, and
**all seven have an enforced egress allow-list** (M3, 2026-10-03): refused
names and packets are logged per tenant. Production voice was accepted under
enforcement with a real call from a second telephone; one handset's speech is
not transcribed by the provider, a voice-path issue outside the host. Backups
and the shared key are kept: the template and provisiond still use the key.
The final end-to-end review is pending in the plan. Self-serve provisioning
stays closed.

Settings supports independent provider/model selection, daily budgets and bounded
preparation. It remains reachable with an unavailable engine; stale connection
snapshots are invalidated. The workspace handoff exposes a path and command;
refresh credentials remain in the private descriptor outside the workspace.
Shared written projects are revisioned company-engine records separate from
entity blobs; see [project memory](../engine/docs/features/project-memory.md).

Desktop `v0.1.51-win` ships a Windows x64 installer and Apple Silicon dmg.
Neither has been installed and exercised. Windows runtime import of neonize
remains unverified; its loose-file loading through `sys._MEIPASS` is a risk.
Runtime contracts are in [IPC](ipc-contract.md),
[remote backend](remote-backend.md) and per-tree docs.

WhatsApp can silently disconnect when neonize's bundled protocol falls behind.
The current checkout defines a refresh loop; only the production voice engine
retains a release that lacks it. `whatsapp.status` still has no external reader, and the app
Refresh button only lists threads. See the archived
[channel details](active-context-archive.md).

## Unresolved

- The three other Café124 profiles await a choice between MrCall credits and
  personal OpenRouter keys. Funded K3 credit acceptance remains open.
- Packaged-app/fresh-account acceptance remains separate from source and hosted
  API checks. Windows now builds (~3 minutes) and ships an installer, but stays
  opt-in and `continue-on-error`, so a regression would publish a release with
  no Windows installer and say nothing. Intel remains outside the matrix.
  Windows has no WhatsApp voice-note transcription: the transcription stack is
  excluded there to keep it out of the module graph.
- Remote provisioning needs host UID-to-company membership; an endpoint alone
  does not establish membership. Settings catalog refresh has a known same-value
  reload gap; reopen Settings after connection changes. See [backlog](harness-backlog.md).
- Toward-sandbox: M1–M3 are deployed to all seven profiles. Open: the final
  end-to-end review (a host session); the shared key still used by the
  template and provisiond, so a newly provisioned profile starts as `mrcalld`
  until `create`; one handset whose speech the voice provider does not
  transcribe; and the brief's parked operational floor (backups, pinned
  rollout).
- Product chat, delegated sending, approval isolation and a comprehensive security
  review are deferred. Calendar integration, raw RPC errors,
  installer coverage and multi-window auth checks retain their existing owners.
- Historical task-mode/import and legacy transport issues need verification
  before their paths are restored.
- Café 124's manual pilot is approved. The broader knowledge plan still needs
  spoken detail retrieval, adverse/repetition coverage and quantitative latency
  evidence. Voice reserves remain provisional.

## Next

1. Continue the active knowledge plan from its untested company-detail and
   broader case/quantitative latency gates; do not repeat archive acceptance.
2. Resolve the remaining billing choices and funded credit acceptance. Keep
   preparation paused until the CTO explicitly requests a bounded run.
3. Verify the installed applications through their GUI: the Mac one with
   personal-key entry, and the Windows one at all — install, open, scan the
   WhatsApp QR. Until that runs, support@ keeps telling customers macOS only.
4. Give a headless caller a way to see the WhatsApp channel's state —
   `whatsapp.status` has no reader outside this repo.
5. Resume deferred product work from its existing briefs when requested.
   The [thin web/mobile client brief](execution-plans/cross-machine-thin-clients.md)
   is a parked nice-to-have, not scheduled work; remind the CTO that it already
   exists rather than analysing it again. Electron remains the primary client.

## 2026-10-01 — Before Mario instruction-write denial repair

1. Close Mario’s headless instruction-write permission gap. Continue the active
   knowledge plan from its untested company-detail and
   broader case/quantitative latency gates; do not repeat archive acceptance.

## 2026-10-01 — Before Mario instruction-write denial repair

[Astra's review](evaluations/2026-10-01-astra-company-instructions-migration-review.md)
requires denying `instructions.store` in Mario's headless wrapper before safe resume.

## 2026-10-01 — Before Astra headless and scheduling review

Health, authenticated binding and unsigned callback checks pass. Both `124-cs`
and `mario124-cs` are resumed. Mario imports the prepared `bbde719` staff M1
overlay through his unchanged executable/socket; his actual instruction preview
matches his mailbox and procedures at revision 1.

## 2026-10-01 — Before Mario instruction-reader migration

1. Resolve Mario’s separate M1 reader before lifting its clone pause. Continue
   the active knowledge plan from its untested company-detail and
   broader case/quantitative latency gates; do not repeat archive acceptance.

## 2026-10-01 — Before Mario instruction-reader migration

Health, authenticated binding and unsigned callback checks pass. `124-cs` is
resumed; `mario124-cs` remains paused pending its separate daemon's M1 reader.

## 2026-10-01 — Previous production release reference

Three Café124 engines import pinned release `8d83193`; production runs the
separate voice release `c3f95bb` (since 2026-09-30 14:16 UTC) through its
systemd drop-in. The
billing server is `prod-99091c35`.

## 2026-10-01 — Before production phone-document migration

Main's operator-instruction source is the reserved company-document project;
this voice trial retains production USER_NOTES. Main's separate source retirement
is excluded from the scoped trial. Its durable contract is
[standing instructions](../engine/docs/features/project-memory.md).
Local retirement commits and the rebased origin equivalents leave main diverged;
publication needs a merge. Retirement deployment claims require their own review.

GPT-Live is the sole telephone model. The Café 124 production daemon serves its
Desktop socket and production telephone number through the existing tunnel. Authenticated
binding remains the selected business and production profile UID on the `starter` plan.
Voice config remains revision 6.
Caller history is restricted to a uniquely matched selected contact. Archive
acceptance remains APPROVED; nine funded calls have private archive rows,
including the October 1 closed call. StarChat transcript upload is cancelled.
The [pilot](execution-plans/2026-09-27-cafe124-voice-daemon.md) is completed;
the [knowledge plan](execution-plans/2026-09-28-voice-company-knowledge.md) stays
active for its broader acceptance criteria. Source/query semantics, prompt/schema 8/6, bounded recovery and trial
readiness are independently APPROVED. The private 270-character initial view
and one detail reuse the paid K3 result. Live imports `c3f95bb-m1-53df502`,
preserving USER_NOTES and prior path-confinement hotfixes; main's separate source
retirement is excluded. Binding, health and unsigned webhook probes pass.
The owner accepts the October 1 handset call as perfect; independent final
review approves the source-grounded direct service answer. Company-detail
retrieval was not exercised; broader case repetitions, later caller-history
answer entailment and quantitative latency acceptance remain open. No company-store revision is
admitted. Known credit refusals are settled at zero; old uncertainty remains
quarantined.

## 2026-10-01 — Before owner handset acceptance

GPT-Live is the sole telephone model. The Café 124 production daemon serves its
Desktop socket and production telephone number through the existing tunnel. Authenticated
readback binds the selected business and production profile UID on the
`starter` plan. Voice config remains revision 6.
Caller history is disclosed only for a uniquely matched selected contact.
Local archive acceptance is independently APPROVED: eight private matching rows,
three legacy and five reconstructed; September 28 archive calls need no repeat.
StarChat transcript upload is cancelled. Overall acceptance remains REVISE after
invented services in the prior call; the
[pilot plan](execution-plans/2026-09-27-cafe124-voice-daemon.md) remains active.
The [voice knowledge plan](execution-plans/2026-09-28-voice-company-knowledge.md)
is active. Prompt/schema 8/6, bounded recovery and actual source/query semantics
are independently APPROVED. The private 270-character initial view and one detail
reuse an already-paid K3 response. The trial preserves USER_NOTES and excludes
main's source retirement; the live
`c3f95bb-m1-53df502` import tree preserves prior path-confinement hotfixes.
Guarded targeted activation passed health, current-source readback and unsigned
webhook probes; binding and revision 6 are retained. Spoken behavior and latency remain open. Known credit
refusals are settled at zero; old uncertainty stays quarantined. No company-store
revision is admitted. Independent trial readiness is APPROVED; the owner can now perform the supervised call.


## 2026-09-30 — Source recovery and import-pin observations

- **USER_NOTES is retired (2026-09-30, cs-kernel v0.49.0 + engine `706fe2a` on
  `origin/main`).** The prompt section builder reads the reserved
  `operator-instructions` company documents (`procedures.md`,
  `mail/<mailbox>.md`); `phone.md` is the telephone-notes source and is
  already stored for both companies (Café 124: `cf61cd70…`, the playbook
  text). The shared checkout on the daemon host runs it; the four Café 124
  daemons still run their pinned pre-M1 overlays (`k3-8d83193-m1-f342c5c`,
  `voice-cafe124-c3f95bb` with a `PYTHONPATH` overlay that does not exist +
  `evolution-pilot-340a99d`), so
  `production@` still reads `USER_NOTES` from its `.env`: its current
  release `mrcall-voice-cafe124-c3f95bb` is base `64d7cc5` plus a converter
  patch (no M1, per its `release-manifest.json`), so it needs a new voice
  release built on a commit that contains M1 (`origin/main` ≥ `706fe2a`). Local `main` on this machine carries cherry-pick copies of the M1
  commits (`f8c1301`, `95e2340`); `origin/main` has the rebased originals
  (`333c0c0`…`706fe2a`), so a push of local `main` needs a merge first.
  Contract: `engine/docs/features/project-memory.md` § Standing operator
  instructions; plan: `~/hb/docs/execution-plans/2026-09-30-retire-user-notes.md`.
  Observed 14:25 UTC: its `99-cafe124-voice.conf` sets `PYTHONPATH` to
  `releases/mrcall-voice-cafe124-c3f95bb-m1-53df502/engine`, which does not
  exist — the daemon runs without the WhatsApp-confinement hotfix overlay
  (`53df502`, itself without M1).


GPT-Live M4 is phone-accepted for the isolated fixture. The Café 124 production
daemon serves both its Desktop socket and production telephone number through the existing
Cloudflare tunnel and URL. StarChat readback binds the selected
business and production profile UID on the
`starter` plan. Pinned release `8fb21d3`
and voice config revision 6 are live; health and negative
webhook probes pass. The caller policy validates incoming numbers with
libphonenumber and allows on-demand filtered history only for a uniquely
matched selected contact. Eight funded calls have closed ledgers with
provisional exposure reconciliation. Private `sessions.db` (0600) has eight
matching rows: three historical `legacy_no_text` rows and five reconstructed
from received deltas. The two post-release calls match their private delta
sources exactly. Local archive acceptance is independently APPROVED. StarChat
transcript upload is cancelled; possible missing words before attachment are
permanently accepted. The latest call contains invented business services
without delegation or a fact lookup. Overall acceptance is REVISE and the
[pilot plan](execution-plans/2026-09-27-cafe124-voice-daemon.md) remains active.


is active. Prompt/schema 8/6 and the bounded recovery procedure have independent
code approval (77 frozen semantic tests and 39 independent notes/recovery tests).
Trial release `c3f95bb` combines base `64d7cc5` with its tracked converter patch
and preserves production USER_NOTES; main's separate document retirement is
excluded. A private candidate revalidates the already-paid K3 output, with a
270-character initial view and one detail; no additional model request was made.
Its source/query review is pending. The v8 deployment delta is conditionally
approved and pins the reviewed artifact. Production remains on `8fb21d3`, company
path off. Refusals are settled at zero; old uncertainty remains quarantined.
Spoken behavior and latency remain open. No company-store revision is admitted.


## 2026-09-30 — V7 conversion and guarded recovery

is active. Prompt/schema 7/5 corrections have independent code approval, a
129-case frozen suite before the final gap change and eight final regressions.
Trial release `ef7bb06` combines base `64d7cc5` with its tracked converter patch;
it preserves production USER_NOTES and excludes main's separate document-source
retirement. Production remains on `8fb21d3`, with the company path off. New K3
conversion is running; both prior paid selections failed source acceptance.
Known credit refusals are settled at zero; the older uncertain request remains
quarantined. The guarded activation bundle requires independent source approval
and the exact reviewed artifact hash; a fresh delta review is in progress.
Spoken behavior and latency remain open. No company-store revision is admitted.

## 2026-09-30 — V6 validation and source rejection

is active. Prompt/schema 6/4 corrections have independent code approval and
104 passing frozen-candidate tests. Trial release `5ee4171` combines base
`64d7cc5` with its tracked converter patch; it preserves the approved production
USER_NOTES reader and excludes concurrent main company-document retirement.
Production remains on `8fb21d3`, with the company path off. The new K3 result is
validation-unavailable (USD0.085587); the prior paid result (USD0.107489) was
rejected and its cache is
retained privately outside the active profile. Both credit refusals are settled
at zero; the older uncertain request remains quarantined. Trial activation needs
approval of the regenerated source result and updated exact deployment delta.
Spoken behavior and latency remain open. No company-store revision is admitted.

## 2026-09-30 — Source correction before v6 regeneration

is active. Corrected M2/M3 code in `d284414` has independent approval; prompt/schema
5/3 preserve qualified source spans and specific detail phrases. Its release and
rollback have independent approval, while production remains on `8fb21d3` with the company
path off. Real K3 conversion completed and settled at USD0.107489, but independent
source review is REVISE: instruction-bearing selections, unsupported timing
aliases, a missing exclusion gap and missed Italian paraphrases require repair.
The rejected cache is retained privately outside the active profile. Both prior
credit refusals are settled at zero; the older uncertain request remains quarantined. The owner explicitly
uses Café 124 production for handset trials after source/delta review and targeted
activation. Real-source semantics, spoken behavior and latency remain open.
No company-store revision is admitted.

## 2026-09-30 — Before the completed K3 source trial

path off. Real K3 conversion remains unavailable with no artifact. The latest
actual retry received HTTP402 with `limit_source: openrouter_credits`; its maximum
request cost exceeds provider admission credit. Both known refusals are settled
at zero; the older uncertain request remains quarantined.

## 2026-09-30 — Before the operator-requested conversion retry

path off. A real K3 conversion received HTTP 402 with no artifact; the checked
OpenRouter account balance is about USD0.21. This known refusal was reconciled
at zero; the older uncertain request remains quarantined.

## 2026-09-30 — Voice knowledge before production trial resume

The [voice knowledge plan](execution-plans/2026-09-28-voice-company-knowledge.md)
is blocked. Its `USER_NOTES` only path is built locally, but M3 detail mapping
has REVISE and the new path is absent from
the pinned production release. A real derived view failed independent source
review and was removed from the production profile. The new company path is
disabled by default, and its semantic and spoken behavior has not passed M4.
The saved isolated fixture currently routes to production and cannot support
phone trials. No company-store revision has been admitted for disclosure.

- Café 124's overall plan acceptance remains open after the local archive passed
  independent review. The changed detail mapping reopens voice knowledge M3;
  M4 needs a safe source-backed conversion, an isolated provider route,
  spoken-answer review and latency evidence.
  Eight reserves remain held with provisional exposure, not settled invoices.

1. Reconcile the uncertain note-conversion reservation, establish a separately
   routed isolated telephone fixture and restore approved source/detail mapping
   before spoken and latency trials. Keep M5 activation closed.

## 2026-09-28 — Voice knowledge planning snapshot before implementation

Three Café124 engines import pinned release `8d83193`; production runs the
separate evolution-pilot release `340a99d` through its systemd drop-in. The
billing server is `prod-99091c35`. Production uses K3 max through its personal OpenRouter key,
with a USD20/day limit. The other three profiles retain their previous billing
and model choices and USD5/day limits. All four have automatic processing off
and preparation paused. Adding a saved Anthropic key does not change the selected
provider or enable fallback. See [K3 adoption](execution-plans/2026-09-16-k3-production.md)
and [runtime contract](../engine/docs/features/k3-reasoning.md).

The [shared-knowledge brief](briefs/2026-09-28-voice-company-knowledge.md) and
its `USER_NOTES` amendment have independent approval. The revised
[execution plan](execution-plans/2026-09-28-voice-company-knowledge.md) routes
offline telephone-note extraction through `MODEL_MEMORY_EXTRACT`; implementation
and production activation remain future work. The production company store is
locally readable as `mrcalld` and contains structured facts and revisioned
projects; source authority and caller disclosure remain unverified. Initial
context and company retrieval are unimplemented.

1. On a separately authorized implementation session, inspect eligible
   production `USER_NOTES` content and any company-store sources to be used,
   then implement the reviewed voice plan. The local metadata inventory does
   not establish an approved service catalog.

## 2026-09-27 — WhatsApp channel detail pruned from living context

**WhatsApp is a linked device, and it expires.** whatsmeow's protocol version
is compiled into neonize; when it falls behind, WhatsApp answers
`<failure reason="405"/>` and closes the socket, and nothing in the product
says so. `neonize` is therefore unconstrained in `engine/pyproject.toml`, the
build installs it with `--upgrade`, and the build fails when what it installed
is not the newest on PyPI — blocking on macOS, while on Windows
`continue-on-error` turns it into a release with no Windows installer and no
red run. Messages themselves arrive by push on
that socket (`MessageEv`), exactly as they do in WhatsApp Web — nothing polls
for them. `whatsapp.sync` re-pulls what a linked device may ask for (contacts,
groups, LID) and does not fetch message history. The protocol has a request for
it — neonize builds `HISTORY_SYNC_ON_DEMAND` — but whatsmeow sends that as a
PEER message to your own JID and neonize's `send_message()` exposes no peer
flag, so it is buildable and unsendable from Python. Reaching it is a neonize
change, not ours.
`_whatsapp_refresh_loop` in `serve_ws` reattaches and re-syncs every
`WHATSAPP_REFRESH_MINUTES` (default 15), skipping silently with no session on
disk, and is its only caller — the app's Refresh button still calls
`whatsapp.list_threads`, and `whatsapp.sync` has no preload binding, so the
renderer cannot reach it yet. All seven daemons run the deployed refresh change
(`a2b0e66`). What remains is the operator's view: nothing outside this repo
reads `whatsapp.status`, so a headless caller still cannot tell a dead channel
from a quiet one.

## 2026-09-23 — WhatsApp refresh deployment observations

Deployed 2026-09-23 (`a2b0e66`), with all seven daemons restarted onto it;
a real restart reattached in one second and synced 169 contacts, 83 groups and
662 LID contacts.

`whatsapp.status` has no reader outside this repo, which is what let an
eleven-day outage pass unnoticed.




## 2026-09-16 — Snapshot before K3 session consolidation

## State now

The CTO selected K3 max. Billing server `prod-99091c35` and four pinned
Café124 engines `8d83193` are deployed. Production uses K3/custom through its personal OpenRouter
key; the other three retain their billing/model settings pending a choice
between credits and personal OpenRouter keys. See the [adoption plan](execution-plans/2026-09-16-k3-production.md)
and [runtime contract](../engine/docs/features/k3-reasoning.md).

Authenticated production identity, model catalog and preparation status checks
pass. A personal-key K3 max smoke returned OK with 68 reasoning tokens and
USD0.00137515 provider cost, settled with no remaining hold in its USD0.20 test
ledger. The earlier credit-path execute was refused with HTTP402 before provider
dispatch; its separate test ledger retains USD0.209. Funded credit acceptance
remains outstanding.
Production keeps its current USD20/day cap; the other three keep USD5/day.
Automatic processing remains off and preparation remains paused for all four.

Engine API spending controls are independent of Claude Code operator ticks and
direct kernel classifiers. See [execution/control boundaries](operator-setup.md#ai-execution-and-controls).

The 360-output [model comparison](evaluations/2026-09-15-controlled-model-quality.md)
and 180-output [reasoning comparison](evaluations/2026-09-16-k3-reasoning-quality.md)
have superseded semantic scores after confirmed reviewer errors. Neither original
nor intermediate counts establish business-decision error rates or model rankings.
The [disputed cases](evaluations/2026-09-16-disputed-case-review.md) separate task
decisions, unsupported explanations and unknown facts. Offline grading now binds
each output to complete per-label evidence and validates exact source quotations;
legacy judgments remain unassessed under that protocol. The
[complete selected review](evaluations/2026-09-16-reviewed-model-comparison.md)
covers all 60 selected cases and 240 outputs, with explicit peer adjudications;
it is post-hoc evidence, not a fresh holdout or a production error-rate estimate.
Automatic backlogs stay paused. K3 max runtime support is deployed; this does
not turn the limited comparison into a production quality guarantee.

Desktop includes the V1 Desktop → engine → operator setup journey.
Desktop opens Setup by default: configuration, authenticated remote connection,
mailbox preparation, then a copyable descriptor-based workspace command.
The engine owns mailbox processing and company memory; the cs-kernel workspace
owns operator procedures. Codex/Claude Code subscriptions remain separate from
engine LLM billing. A product chat and personal delegated sending are future work.

Setup reports owner-scoped preparation evidence, saved billing and credential
availability; unknown evidence is not readiness. The workspace handoff exposes
identity, endpoint and command without refresh credentials. Check connection
verifies the selected transport without restarting it.

Settings remains reachable when the engine is down. Reconnection invalidates
stale snapshots; unsaved settings must be explicitly discarded before loading
a different backend. Preparation actions remain user-triggered.

Desktop v0.1.49 is published for Apple Silicon from reviewed source `225f455`.
Component journeys, typecheck, build, signing and custom notarization pass in
workflow34759876569. Installation and personal-key GUI entry on the CTO's Mac
remain unverified. Other hosted accounts retain the previous checkout until the host's
normal reconciliation; the four affected accounts use pinned guarded releases.

Kernel v0.44.0 is publicly released and installed in both maintained operational
clones. The linked operator guide installs the public kernel release.
See [operator setup](operator-setup.md), the
[brief](briefs/2026-09-10-desktop-to-operator-onboarding.md), and the
[delivery plan](execution-plans/2026-09-10-desktop-to-operator-onboarding.md).

Existing source supports local stdio and Firebase-authenticated remote engines,
shared company memory through `memory.join`, headless descriptors, provisioning,
BYOK and MrCall-credit LLM routing. Contracts live in [IPC](ipc-contract.md),
[remote backend](remote-backend.md), and the per-tree documentation.
Prior deployment/package observations remain historical in the archive;
the OpenRouter rollout above is verified on 2026-09-13; project-memory
deployment evidence is from 2026-09-10.

Shared written projects are revisioned company-engine records, separate from
entity blobs, accessed through `cs project` in kernel v0.44.0. The company store contains six 124 projects
(28 documents) and four MrCall projects (23 documents), shared with other company
members. Original folders remain in the private clone Git histories
(124 `abd48c8`, MrCall `3f53462`) and are absent from working trees. This is deployed on the hosted
engine; the bundled v0.1.48 sidecar includes these RPC methods.
See the [brief](briefs/2026-09-10-shared-project-memory.md) and
[plan](execution-plans/2026-09-10-shared-project-memory.md).

## Unresolved

- Windows and Intel are outside this release's default matrix. Live fresh-account
  provisioning and a
  packaged-app acceptance pass remain separate from the CTO's development-app
  acceptance and the authenticated hosted-engine read check.
- Remote provisioning requires host UID-to-company membership. Choosing
  `wss://desktop.mrcall.ai` alone does not establish that prerequisite.
- Chat approval isolation has a separate
  [brief](briefs/2026-09-10-chat-approval-isolation.md) and is deferred.
  A comprehensive security review is also deferred by the CTO.
- Existing backlog includes CI for engine tests/lint and app typecheck,
  desktop-to-proxy transport coverage, multi-window auth tests, installer
  completeness checks and OAuth-secret detection. See [harness backlog](harness-backlog.md).
- Historical task-mode broken-import and legacy transport issues need their own
  verification before that path is restored; this work does not restore it.
- Calendar token wiring, remaining raw RPC errors, Google packaged sign-in
  configuration and phone-call memory parity remain separate workstreams.

## Next

1. Verify v0.1.49 installation and personal-key entry on the CTO's Mac.
2. Apply the controlled comparison's quality gates before any model change or
   backlog activation.
3. Continue the deferred product work from its existing briefs.

### Deferred (nice-to-have)

Low-priority roadmap — the brief is written, execution is NOT scheduled.
**If Mario asks for one of these and has forgotten it exists, remind him the
brief is already written and restart from it** — do not re-analyse from
scratch. This subsection is durable: it is not session narrative and must
not be pruned or archived.

- **Thin web/mobile client (PWA) on top of the cross-machine transport** —
  *nice-to-have.* Electron stays the primary client; web/mobile is
  emergency access from a browser or phone. Single-tenant,
  single-active-client with eviction (a new connect closes the old one);
  PWA, not native; resume re-scoped to "continue a daemon-side operation
  remotely". Full brief:
  [`execution-plans/cross-machine-thin-clients.md`](execution-plans/cross-machine-thin-clients.md).
  Builds on [`execution-plans/cross-machine-transport.md`](execution-plans/cross-machine-transport.md)
  (Phase 1–3b implementation; deployment observations are historical).


## 2026-09-15 — Superseded small-model evidence

A blinded three-case synthetic comparison found consequential Haiku errors;
Sonnet, K3 and Opus preserved operative decisions with minor caveats. This
rejects an unvalidated downgrade, without certifying any replacement model.
See [quality evidence](evaluations/2026-09-13-openrouter-models.md).

One synthetic
GLM request returned OK, billed verified cost × markup rounded to one StarChat
credit, and changed the account balance from four to three.

## 2026-09-13 — Snapshot before OpenRouter model delivery

---
doc_baseline_commit: aebc7fc54a36594ee846ebf9dc53d134ce1c36c5
doc_baseline_date: 2026-09-11
---

# Active Context — Cross-cutting

<!-- doc-scope:start -->
Scope: the cross-cutting volatile state of mrcall-desktop — what spans
engine ↔ app or describes the repo as a whole (the JSON-RPC contract, the
release pipeline, the brand rename, monorepo conventions). Engine-only state
lives in [`../engine/docs/active-context.md`](../engine/docs/active-context.md),
app-only state in [`../app/docs/active-context.md`](../app/docs/active-context.md),
durable cross-cutting facts in [`../AGENTS.md`](../AGENTS.md) and the documents
[`README.md`](README.md) routes to, pruned narrative in
[`active-context-archive.md`](active-context-archive.md). A living snapshot of
what is *current*, targeting ≤ ~120 lines.
<!-- doc-scope:end -->

## State now

Predictable spending is implemented with independent M1–M4 and final approvals.
Billing server `prod-c238edf8` is deployed with the additive PostgreSQL ledger;
authenticated free capabilities and quote return the bounded protocol. Four
Café124 engines run isolated release `83075a0`. Each retains its USD5 daily cap,
uses the explicit economy preset (Haiku), and has automatic processing disabled
and preparation paused. No paid acceptance calls have been made.
See [current delivery plan](execution-plans/2026-09-11-predictable-ai-spending.md).

Desktop includes the V1 Desktop → engine → operator setup journey.
Desktop opens Setup by default: configuration, authenticated remote connection,
mailbox preparation, then a copyable descriptor-based workspace command.
The engine owns mailbox processing and company memory; the cs-kernel workspace
owns operator procedures. Codex/Claude Code subscriptions remain separate from
engine LLM billing. A product chat and personal delegated sending are future work.

`setup.state` includes nullable owner-scoped mailbox memory-processing evidence.
Unknown evidence is not readiness; empty and partially processed mailboxes remain
incomplete. This does not certify reply quality or successful task detection.
The desktop handoff exposes selected identity, endpoint, path and command only;
refresh credentials remain in the existing private descriptor.

Setup reports the engine's saved provider and credential availability. Settings
separates saved billing from unsaved choices and keeps personal API-key entry
optional. Check connection verifies the selected transport without a restart.
The [acceptance recovery plan](execution-plans/2026-09-10-setup-billing-recovery.md)
tracks these UI corrections and their verification.

Settings remains reachable when the engine is down. Reconnection invalidates
stale snapshots; unsaved settings must be explicitly discarded before loading
a different backend. Preparation actions remain user-triggered.

Desktop v0.1.48 is the published signed/notarized Apple Silicon installer,
including spending controls and shared project RPC. Component journeys, typecheck,
build and release pipeline pass; installation on the CTO's Mac is not verified. Other hosted accounts retain the previous checkout until the host's
normal reconciliation; the four affected accounts use pinned guarded releases.

Kernel v0.44.0 is publicly released and installed in both maintained operational
clones. The linked operator guide installs the public kernel release.
See [operator setup](operator-setup.md), the
[brief](briefs/2026-09-10-desktop-to-operator-onboarding.md), and the
[delivery plan](execution-plans/2026-09-10-desktop-to-operator-onboarding.md).

Existing source supports local stdio and Firebase-authenticated remote engines,
shared company memory through `memory.join`, headless descriptors, provisioning,
BYOK and MrCall-credit LLM routing. Contracts live in [IPC](ipc-contract.md),
[remote backend](remote-backend.md), and the per-tree documentation.
Prior deployment/package observations remain historical in the archive;
the spending rollout above is verified on 2026-09-11; project-memory
deployment evidence is from 2026-09-10.

Shared written projects are revisioned company-engine records, separate from
entity blobs, accessed through `cs project` in kernel v0.44.0. The company store contains six 124 projects
(28 documents) and four MrCall projects (23 documents), shared with other company
members. Original folders remain in the private clone Git histories
(124 `abd48c8`, MrCall `3f53462`) and are absent from working trees. This is deployed on the hosted
engine; the bundled v0.1.48 sidecar includes these RPC methods.
See the [brief](briefs/2026-09-10-shared-project-memory.md) and
[plan](execution-plans/2026-09-10-shared-project-memory.md).

## Unresolved

- Windows and Intel are outside this release's default matrix. Live fresh-account
  provisioning and a
  packaged-app acceptance pass remain separate from the CTO's development-app
  acceptance and the authenticated hosted-engine read check.
- Remote provisioning requires host UID-to-company membership. Choosing
  `wss://desktop.mrcall.ai` alone does not establish that prerequisite.
- Chat approval isolation has a separate
  [brief](briefs/2026-09-10-chat-approval-isolation.md) and is deferred.
  A comprehensive security review is also deferred by the CTO.
- Existing backlog includes CI for engine tests/lint and app typecheck,
  desktop-to-proxy transport coverage, multi-window auth tests, installer
  completeness checks and OAuth-secret detection. See [harness backlog](harness-backlog.md).
- Historical task-mode broken-import and legacy transport issues need their own
  verification before that path is restored; this work does not restore it.
- Calendar token wiring, remaining raw RPC errors, Google packaged sign-in
  configuration and phone-call memory parity remain separate workstreams.

## Next

1. Verify Desktop v0.1.48 installation on the CTO's Mac.
2. Evaluate economy/GLM task quality before enabling recurring backlogs.
3. Continue the deferred product work from its existing briefs.

### Deferred (nice-to-have)

Low-priority roadmap — the brief is written, execution is NOT scheduled.
**If Mario asks for one of these and has forgotten it exists, remind him the
brief is already written and restart from it** — do not re-analyse from
scratch. This subsection is durable: it is not session narrative and must
not be pruned or archived.

- **Thin web/mobile client (PWA) on top of the cross-machine transport** —
  *nice-to-have.* Electron stays the primary client; web/mobile is
  emergency access from a browser or phone. Single-tenant,
  single-active-client with eviction (a new connect closes the old one);
  PWA, not native; resume re-scoped to "continue a daemon-side operation
  remotely". Full brief:
  [`execution-plans/cross-machine-thin-clients.md`](execution-plans/cross-machine-thin-clients.md).
  Builds on [`execution-plans/cross-machine-transport.md`](execution-plans/cross-machine-transport.md)
  (Phase 1–3b implementation; deployment observations are historical).


## 2026-09-11 — Project import verification snapshot

Six 124 projects
(28 documents) and four MrCall projects (23 documents) are imported and independently
verified by downloaded hashes. Original folders are archived in the private clone
Git histories (124 `abd48c8`, MrCall `3f53462`) and removed from working trees. A
second 124 owner sees all six shared projects.

## 2026-09-11 — Kernel installation evidence

Public-tag installation and independent lock rebuilds were verified.

## 2026-09-11 — Spending pre-rollout snapshot

Predictable-spending source is implemented on `fix/daily-llm-budget` with
independent M1–M4 and final user-path approvals. Compatible deployment is in progress.
It adds bounded MrCall receipts, explicit OpenRouter/provider/role policy,
persistent preparation batches/retries and spending controls. The billing-server
MR is [!2](https://gitlab.com/hahnbanach/mrcall-agent/-/merge_requests/2).
No paid acceptance calls have been made. Deployment statements below still refer
to the earlier scoped containment until the compatible rollout is verified.
See [current delivery plan](execution-plans/2026-09-11-predictable-ai-spending.md).


Desktop v0.1.47 remains the signed/notarized published Apple Silicon installer.
Four Café124 services run isolated guarded engine `da85537`; all auto-update is
paused. Three direct-key accounts enforce the saved USD5 cap before each request.
The fourth uses MrCall credits: paid AI refuses until a server debit-bound
contract exists; read access works. Other hosted accounts retain their previous
build and are not covered by this guard. The new spending UI is built/tested,
not packaged. See the [spending plan](execution-plans/2026-09-11-daily-llm-budget.md).

## 2026-09-10 — Hosted engine before spending containment

Desktop changes are on main and tagged `v0.1.47` at `6f0b8f8`. The hosted engine
runs `b875cb5`, including shared project memory: seven profile services,
provisiond and Caddy are active;
authenticated `setup.state` returns the new evidence fields. The CTO has accepted
the macOS Desktop test. The macOS Apple Silicon installer is published as
[v0.1.47](https://github.com/hahnbanach/mrcall-desktop/releases/tag/v0.1.47),
Developer ID signed and Apple-notarized.

## 2026-09-09 — Prior cross-cutting snapshot (historical, deployment claims not reverified)



*Snapshot as of 2026-09-09. Dated landings are in
[`active-context-archive.md`](active-context-archive.md).*

**Shared company memory — shipped 2026-09-09: pushed, released as `v0.1.46`, deployed to all daemons; Café 124 converged on one store (four accounts analysing their mailboxes into it; the post-update sweep united its first 12 duplicates at 14:03 UTC), MrCall's two identities still separate.** One
memory per company, addressed by a 128-bit capability key (`MEMORY_KEY`).
Four commits: M0 `efac9e7` (single-owner migration runner), M1 `cb3bef8` (key,
per-family scope — company families by key, rules by key AND owner — keyed
namespaces, family filters on all nine family-blind paths), M2 `0131627` (the
six memory tables move to `~/.zylch/memory/<key>.db`; creation gated by
provenance; `memory.join` as the only key write path; compare-and-swap writes;
one sweep per company; provisiond fails closed on an unmapped uid), M3 `638e721`
(onboarding key field + mint-or-join step, Settings memory card with copy and
join-with-echo, right-click edit menu); follow-up `e3b0e4b` (deployed):
the sweep runs after every update when the store changed, identifiers
unique per company, `join-company.sh` asks before merging, `zylch
memory-sweep`. Brief and plan:
[`briefs/2026-09-08-shared-company-memory-implementation.md`](briefs/2026-09-08-shared-company-memory-implementation.md),
[`execution-plans/2026-09-08-shared-company-memory-implementation.md`](execution-plans/2026-09-08-shared-company-memory-implementation.md)
(open: the host company map file `/etc/mrcalld/company-map.json`, a dev-app
run of the UI). The product-facing text is the root `README.md` ("One memory
for the whole company").

**Cross-machine backend live.** The desktop engine runs as a persistent daemon on a remote machine; the Electron app reaches it over `wss://desktop.mrcall.ai` (Caddy + Let's Encrypt) instead of spawning a local stdio sidecar. Engine: a transport-agnostic dispatch core (`rpc/dispatch.py`) feeds both stdio and the WebSocket server (`rpc/server_ws.py`, `serve --ws`/`--unix`), gated by a Firebase-JWT handshake (`uid == OWNER_ID`, RS256). App: `WebSocketRpcClient` vs `StdioRpcClient` chosen per-installation (`~/.zylch/backend-config.json`), connecting to `<base>/ws/<uid>` with the token in the handshake header. Deployed on the Scaleway VPS (alongside `mrcall-agent`): a `zylch-server@<uid>` systemd template behind Caddy, installed/updated via `git` ([`remote-backend.md`](remote-backend.md)). IPC additions: `auth.refresh`, `account:pushToken`, backend-location IPCs. Multi-profile routing is live on the same URL: a dedicated `mrcalld` service user + per-uid Unix sockets (`serve --unix`) + static Caddy `path_regexp` + idempotent `sudo update-daemons.sh`, no app change. See [`execution-plans/multi-profile-routing.md`](execution-plans/multi-profile-routing.md) + [`remote-backend.md`](remote-backend.md).

**The RPC surface is contract-gated at the dispatch boundary.** A call carrying a parameter the handler does not accept, or missing one it cannot do without, is refused with JSON-RPC `-32602` before the handler runs — previously an unknown param was silently dropped (`tasks.list(status="open")` returned every task and looked filtered). The accepted/required sets are derived from each handler's own docstring signature at import time (`rpc/param_spec.py`, built once over all 65 registered methods), so the contract cannot rot away from the code. `engine/tests/rpc/test_contract_boundaries.py` enforces it: every method must declare a checkable signature, every method must answer its documented minimal payload through the real `dispatch_raw`, required-ness is proven leave-one-out, and every `window.zylch.*` binding in `app/src/preload/index.ts` must resolve to a registered engine method. `tasks.complete` gained additive `actor?` / `why?` — defaulting to the desktop-human close, so pre-existing clients are unaffected — and the new `tasks.snooze` carries the same audit pair, letting an external operator such as `mrcall-cs` sign what it closes or parks. Deployed to the 5 vendor daemons on 2026-08-03. Full surface: [`ipc-contract.md`](ipc-contract.md).

**One approval gate on four dispatchers, and no draft sent twice** (`c341963` + `343540a`, deployed to all five `zylch-server@` units). A wrong-recipient send happened without `send_draft` ever being called: the semantic matcher rewrote the message into a bare `/email send` and dropped the draft id, and the handler picked the most recent draft. Four fail-open paths are closed — `tools/gmail_tools.py::_resolve_draft`, the `/email send` handler, `command_matcher._format_email`, `agents/task_orchestrator_agent._handle_send_email` — and `draft_id` is now `required` in the `send_draft` tool schema, so an absent or unknown id sends nothing. Separately, four dispatchers that previously bypassed `chat.pending_approval` entirely are now gated, and they share one module, `services/approval_gate.py`, so a single allow-list decision covers every route. Three of them call it directly: slash commands (`services/chat_service.py:436`) and the CLI REPL (`cli/chat.py:724`) through `gate_slash_command`, task mode through `request_approval` — and `_process_task_mode_message` now actually receives an `approval_callback`, re-pointed every turn because the orchestrator outlives the turn that built it. The fourth, the Telegram bot, is closed by the gate itself becoming **fail-closed**: `assistant/core.py:379` keys on `tool_name in APPROVAL_TOOLS` alone, and a `None` callback returns a refusal `tool_result` without calling the tool. The bot was the only caller relying on the old fail-open behaviour. The Telegram bot keeps its capability through an inline-button approval card (`_make_approval_callback` + `CallbackQueryHandler`); that card is **approve/refuse only** and cannot edit recipient or body the way the desktop card can. `send_draft` also refuses a draft already `sent`/`sending`; `failed` stays sendable on purpose, because nothing reads that status while three listers filter on `draft`, so parking a draft there would hide it from every retry path.

**The engine answers "does this message need a reply?"** (`1139da2`, merged `810d7a4`, deployed). `zylch/utils/reply_need.py` is the judgement, `zylch/rpc/reply_queries.py` exposes it as `emails.needs_reply(thread_ids)`, registered through `rpc/methods.py`. Hybrid by design: `screen()` is deterministic, structural, and **can return only *needs a reply*** — it answers `None` ("ask the adjudicator") when it has nothing to say, so no arrangement of its rules can silence a customer. It defers anything carrying a question mark, an attachment, a link, an unreadable body, over 600 visible characters, or no prior human answer of ours; the residue goes to one batched LLM call at temperature 0. Every failure path — no transport, spend cap, a 400 handed back as a response, a missing or non-boolean verdict — degrades to `needs_reply=True` and says so in `decided_by="degraded"`. Live-verified on the deployed support@ daemon (`emails.needs_reply` answers; the 200-id cap refuses with `-32603`). Contract: [`ipc-contract.md`](ipc-contract.md).

**Phase B — the headless auth path for the `cs` CLI** (spans app + engine + VPS ops; plans live in the meta-repo, `~/hb/docs/execution-plans/2026-08-13-phase-b-execution-plan.md` and `~/hb/docs/execution-plans/2026-08-14-b4-provisioning-status-execution-plan.md`). The app now writes `<profile>/cs-descriptor.json` at sign-in (`app/src/main/csDescriptor.ts`, mode 0600, atomic tmp+rename) — a frozen `version: 1` contract carrying uid, email, `engine_ws_url`, the server-side Firebase web API key and a refresh token, so a headless `cs` process mints its own session without going through the renderer. Vendor-side, the daemon set reconciles itself (`engine/scripts/systemd/zylch-reconcile.{path,timer,service}` wrapping `update-daemons.sh` — inotify on `profiles/` for new-profile creation, daily timer as the catch-all), and `engine/zylch/provisiond/` serves `POST /api/provision` + `GET /api/provision/status` over an `AF_UNIX` socket behind a static Caddy `/api/provision*` matcher, authenticated by Firebase JWT with the uid taken from `sub` only. **Provisiond is deployed** — `zylch-provisiond.service` is `enabled` + `active` on the VPS since 2026-08-17 and `/etc/caddy/Caddyfile` reverse-proxies `path /api/provision*` to `unix//run/mrcalld/provisiond.sock`. The app side is wired too: `app/src/main/provisionClient.ts` calls `POST /api/provision` and `GET /api/provision/status`, and `app/src/renderer/src/components/ProvisionStatus.tsx` renders the sidebar row. Not verified here: an end-to-end provisioning of a fresh profile through the packaged app.

**MrCall credits routing now actually consumes credits.** Five-part fix split across `mrcall-desktop` and `mrcall-agent`. Desktop side: `ANTHROPIC_API_KEY` shell-env leak closed (engine reads ONLY the profile `.env`); defensive gzip-SSE inflate in the proxy client; Firebase JWT redacted in the RPC dispatcher's DEBUG `params=` line (was being shipped to Anthropic via the renderer's narration pipeline); `LOG_LEVEL` default flipped to DEBUG; balance card self-heals via shared `ensureEngineSession`. Server side (`mrcall-agent/production` already deployed): `accept-encoding: identity` upstream + `aiter_bytes()` forward so the proxy stops leaking gzipped bytes downstream; pricing YAML aligned with Anthropic 2026-05 (Opus 4.7 mispriced at $15/$75 = Opus 4.1 pricing; Haiku 4.5 dated ID `claude-haiku-4-5-20251001` was missing from the allowlist).

**Tasks reanalyze sees WhatsApp threads + user aliases.** New `EMAIL_ALIASES` config (engine + UI Settings) lets `_is_user_email` recognise secondary identities; `build_whatsapp_thread_history` feeds the same reanalyze prompt that already handled email; deterministic urgency cap demotes medium/high to low when the last non-auto turn is the user's (proactive nudge policy, reason annotated).

**Solve loop is opt-in + self-closing.** Open from Tasks no longer auto-fires `tasks.solve`; the user clicks the lightbulb on the chat composer to trigger the agent loop with optional typed instructions. After a mutating solve the engine auto-runs `reanalyze_task` and decorates the `done` event with `auto_reanalyzed = {action, reason}`; the renderer flips the conversation to read-only on `closed` and refreshes `tasks.list`. Outbound `send_email`/`send_whatsapp` mirror their row into the local store so reanalyze sees the user's reply without waiting for IMAP-Sent / WA echo.

**A draft can be retired, and only one pipeline runs at a time — coded and unit-tested, NOT live-verified** (`11e8db5` + `9c72683`, on `main`, unpushed). Two additions to the RPC surface that an external operator needs and could not fake. `drafts.discard(draft_id)` (`engine/zylch/rpc/draft_actions.py`) retires ONE engine draft for the calling owner: it DELETES the row, because every listing filters `status == 'draft'` and a new terminal status would need a full table rebuild on every existing profile database. `sending` and `sent` are refused with `{ok: false, reason}` — an answer about the mailbox, not a transport error — matching what `send_draft` refuses; `failed` stays discardable for the same reason it stays sendable. Separately, `handle_process` admits one pipeline run at a time, so an on-demand catch-up landing on a scheduled tick can no longer analyse the same mail twice; a refused `update.run` answers `busy: true`, `success: false` and an empty diff, which a caller cannot confuse with a pass that found nothing. Contract: [`ipc-contract.md`](ipc-contract.md). Consumer: cs-kernel `v0.31.0` (tagged locally, unpushed) drives both surfaces through `cs catchup` and its draft-retire path, and degrades until this engine is deployed.

**Live verification status.** Engine path verified end-to-end via `npm run dev` against the production `mrcall-agent` proxy (real credits consumption, real reanalyze, real Solve). **The vendor daemons are behind `main`**: `/home/mrcalld/mrcall-desktop` is at `810d7a4`, which predates both `11e8db5` and `9c72683`, so neither `drafts.discard` nor the single-flight guard is reachable over the wire yet; all five `zylch-server@` units are active on that older revision. Deploying is step 1 of the cross-repo rollout plan, meta-repo `~/hb/docs/execution-plans/2026-08-27-cs-review-fresh-state.md`, and waits on Mario's go. The newest packaged build is **`v0.1.44` (2026-08-18)**, a GitHub Release carrying one asset, `MrCall.Desktop-0.1.44-arm64.dmg` — no Windows installer, which is the intended behaviour since Windows became opt-in (`3ec5d36`). The tag resolves to `f2fcfd7`, so it carries the August dispatch contract gates and Phase B, but **not** the send-approval work or `emails.needs_reply` — both post-date it (`c341963` is not an ancestor of `v0.1.44`). A DMG user therefore still gets the ungated slash-command dispatchers. Continue-with-Google signin paths, cross-channel `ThreadPanel`, and Mac packaged-bundle bring-up all still pending.

### Where stable state lives

| What | Where |
|---|---|
| JSON-RPC method surface (engine ↔ app contract), parameter contract, `-32602` rules | [`ipc-contract.md`](ipc-contract.md) |
| Phase B headless-auth path (`cs-descriptor.json`, reconciler, provisiond) | meta-repo `~/hb/docs/execution-plans/2026-08-13-phase-b-execution-plan.md` + `~/hb/docs/execution-plans/2026-08-14-b4-provisioning-status-execution-plan.md` |
| Cross-machine transport (WS engine, Caddy/TLS, VPS deploy — Phase 1–3b live) | [`execution-plans/cross-machine-transport.md`](execution-plans/cross-machine-transport.md) |
| Multi-profile routing (`mrcalld` + per-uid Unix sockets + `update-daemons.sh`) — LIVE | [`execution-plans/multi-profile-routing.md`](execution-plans/multi-profile-routing.md) |
| Remote-backend operator guide (mrcalld model, setup + runbook) | [`remote-backend.md`](remote-backend.md) |
| Firebase Auth as desktop identity | [`../AGENTS.md`](../AGENTS.md) "Identity (Firebase)" |
| LLM billing modes (BYOK ↔ MrCall credits) | [`../AGENTS.md`](../AGENTS.md) "LLM billing modes" |
| Brand / rename rollout (zylch → mrcall) | [`../AGENTS.md`](../AGENTS.md) "Naming and identifiers" |
| Release pipeline (electron-builder, signing, sidecar bundling, OAuth-secret CI step) | [`execution-plans/release-and-rename-l2.md`](execution-plans/release-and-rename-l2.md) |
| Continue-with-Google sign-in details | [`execution-plans/google-signin.md`](execution-plans/google-signin.md) |
| Engine architecture, code style, conventions | [`../engine/docs/`](../engine/docs/) |
| App architecture (lives in `app/CLAUDE.md` for now) | [`../app/CLAUDE.md`](../app/CLAUDE.md) |
| Enforcement / tooling gaps | [`harness-backlog.md`](harness-backlog.md) + per-tree backlogs |
| Dated landings, pruned narrative | [`active-context-archive.md`](active-context-archive.md) |

## Unresolved

- **One-time JWT leak in Anthropic + zylch.log historical** — pre-`_redact_params` runs shipped the full Firebase id_token through narration. Tokens expire ~1h → no rotation needed; the redactor closes the channel going forward.
- **No live end-to-end verification of any Firebase signin path** (still). The key itself is fixed: `ba81727` moved the app off a referrer-restricted Firebase web API key (an Electron renderer sends no `Referer`, so every request looked like an empty referer and was blocked) onto the API-restricted key the `cs` clones already use. That was proved by probing `accounts:signInWithPassword` — old key `Requests from referer <empty> are blocked`, new key `INVALID_LOGIN_CREDENTIALS` — which is not the same thing as a real sign-in. Follow-up worth doing: give the desktop app its **own** api-restricted key, so one restriction change cannot break the app and the clones at once.
- **Task mode is dead code that still holds a send path.** `zylch/agents/task_orchestrator_agent.py` imports `zylch.agents.mrcall_agent`, deleted in `da38647`; the module raises `ModuleNotFoundError` on import (verified), and its two transports `zylch/tools/gmail.py` / `outlook.py` do not exist either. `343540a` fixed and gated `_handle_send_email` anyway — no DB fallback, refusals decided before the `sending` write, the caller's `approval_callback` re-pointed every turn — so restoring the module does not re-arm the old defect. But nothing here is exercised, and the tests are the only thing holding it.
- **The IPC contract tests exist but nothing runs them in CI** — `engine/tests/rpc/test_contract_boundaries.py` does cover engine↔preload divergence (it parses `app/src/preload/index.ts` and cross-checks every binding against the registry) plus the minimal-payload and required-param gates. The gap is the gate, not the test: `.github/workflows/` holds only `release.yml`, so the suite runs only when someone runs it. Tracked in [`harness-backlog.md`](harness-backlog.md).
- **No contract test for desktop ↔ mrcall-agent transport** — the gzip-SSE-without-Content-Encoding regression slipped through silently. Tracked.
- **No CI for `engine/make lint` and `app/npm run typecheck`** — Tracked.
- **No CI for `pytest` on engine** — Tracked.
- **No E2E test for multi-window Firebase auth flows** — Tracked.
- **Release workflow doesn't fail when one arch's installer is missing** — Tracked.
- **No CI gate prevents committing the OAuth Client secret (`GOCSPX-`)** — Tracked.

## Next

### In flight — pending live validation

- Provision a fresh profile end-to-end through the packaged app against the live `provisiond` — the service and the Caddy route are up, but no full round trip has been observed from a DMG.
- End-to-end live verification of Firebase signin paths in `npm run dev` and packaged DMG/EXE.
- Mac validation of the 3-card Update flow + Calendar self-healing.
- Mac validation of the Solve / auto-reanalyze / outbound-mirror loop on a packaged DMG.

### Queued

1. Deploy the five `zylch-server@` daemons past `810d7a4` (`scripts/server/update-daemons.sh`) so `drafts.discard` and the single-flight guard exist over the wire, then live-verify both against the support@ daemon. Step 1 of meta-repo `~/hb/docs/execution-plans/2026-08-27-cs-review-fresh-state.md`; cs-kernel `v0.31.0` degrades until it happens. Timing is Mario's.
2. Cut a `v*` tag past `v0.1.44` so the PyInstaller-bundled sidecar carries the send-approval work (`c341963`, `343540a`), `emails.needs_reply` (`1139da2`), and the draft-retire + single-flight pair (`11e8db5`, `9c72683`). Until then a packaged client's slash-command dispatchers are still ungated, and `send_draft` there still accepts a missing `draft_id`.
3. Wire `humanize_error` into the remaining RPC surfaces that still raise raw `httpx`/`imaplib` tracebacks (`rpc/account.py:account.balance`, Settings test-connection, chat tools, solve tools).
4. Add the `GOOGLE_SIGNIN_CLIENT_SECRET` repo secret at *Settings → Secrets and variables → Actions*. Until it exists, packaged builds with Google signin fail at the materialise step.
5. Configure `GOOGLE_CALENDAR_CLIENT_ID` in profile Settings → "Connect Google Calendar" → confirm consent + token persistence + self-healing recovery path.
6. Wire `engine/zylch/tools/calendar_sync.py` to the new `provider='google_calendar'` tokens.
7. Open **MrCall pipeline parity Livello B** workstream — phone-call memory ingestion. Plan: [`execution-plans/mrcall-pipeline-parity.md`](execution-plans/mrcall-pipeline-parity.md).

### Deferred (nice-to-have)

Low-priority roadmap — the brief is written, execution is NOT scheduled.
**If Mario asks for one of these and has forgotten it exists, remind him the
brief is already written and restart from it** — do not re-analyse from
scratch. This subsection is durable: it is not session narrative and must
not be pruned or archived.

- **Thin web/mobile client (PWA) on top of the cross-machine transport** —
  *nice-to-have.* Electron stays the primary client; web/mobile is
  emergency access from a browser or phone. Single-tenant,
  single-active-client with eviction (a new connect closes the old one);
  PWA, not native; resume re-scoped to "continue a daemon-side operation
  remotely". Full brief:
  [`execution-plans/cross-machine-thin-clients.md`](execution-plans/cross-machine-thin-clients.md).
  Builds on [`execution-plans/cross-machine-transport.md`](execution-plans/cross-machine-transport.md)
  (now Phase 1–3b live).


## 2026-08-28 — Claims pruned from the living snapshot

*Relocated from `active-context.md` on 2026-08-28.*

- **"The vendor daemons run the newest code: `/home/mrcalld/mrcall-desktop` is
  at `810d7a4` and all five `zylch-server@` units are active."** Written
  2026-08-26. Superseded the moment `11e8db5` and `9c72683` landed on `main`:
  the sha and the five active units are still accurate, but they are no longer
  the newest code, and the gap is now what the entry in `Next` is about.

## 2026-08-26 — Claims pruned from the living snapshot

*Relocated from `active-context.md` on 2026-08-26. Each of these was true when
written and is false now; they are kept because a reader who remembers them
should be able to see when and why they stopped being true.*

- **"Provisiond is merged to main but NOT deployed, and the app-side call at
  'use vendor engine' time is not wired yet."** Written 2026-08-15. Superseded:
  `zylch-provisiond.service` has been `enabled` + `active` on the VPS since
  2026-08-17 with the `/api/provision*` Caddy route live, and the app side
  landed the same week (`6c06657`, `f26011c`, `81e93ad`).
- **"The newest packaged build is `v0.1.37` (2026-07-07) … Nothing from August
  is in a packaged build."** Superseded by the `v0.1.38 … v0.1.44` release run
  of 2026-08-16→18. The shape of the claim survives with new numbers: `v0.1.44`
  predates the send-approval work and `emails.needs_reply`, so a packaged
  client is still behind the daemons.
- **"Cut a `v*` tag past `v0.1.37` so the PyInstaller-bundled sidecar carries
  the August work — the dispatch contract gates and the `actor?`/`why?`
  close-audit params."** Done by `v0.1.44`.
- **"Deploy `provisiond` on the VPS and wire the app-side `POST /api/provision`
  at 'use vendor engine' time — both explicitly out of B4's build scope."**
  Done; what remains is a live round trip from a packaged build, which is now
  the entry in `Next`.

## 2026-06-15 → 2026-05-20 — Recent landings

*Relocated verbatim from `active-context.md` on 2026-08-04, during the
harness v3 bootstrap. It was the "Recent landings (last ~2 weeks)" table.*

| Date | What | Spans | Refs |
|---|---|---|---|
| 2026-06-15 | **support@ auto-responder incident + `send_sms` on MrCall credits.** Two coupled engine bugs (misclassified greeting in Italian automated replies + multi-thread urgency-cap judging the wrong turn) starved the task list. Both bugs are fixed. The backfill covers 138 rows. Recovery for an affected customer has live verification. Separately `send_sms` now bills the unified CALLCREDIT pool via `mrcall-agent`'s `/api/desktop/sms/send` (was a deleted-`sms_tools` broken import that crash-looped all 6 daemons). Engine detail in [`../engine/docs/active-context.md`](../engine/docs/active-context.md); incident in `~/hb/docs/known-issues-and-solutions.md`. | engine + ops + server | `b889eb8` `170cae7` `70172c9..d01a04f` |
| 2026-06-05 | **Multi-profile routing — LIVE.** `mrcalld` service user + per-uid Unix sockets (`serve --unix`) + static Caddy `path_regexp` + idempotent `update-daemons.sh` (discover / enable / restart / `--prune`). `<prod-uid>` migrated from a staff Unix account to `mrcalld` (data intact), multi-profile proven on one URL; `server_ws.py` socket `chmod 0o660` + stale-`unlink`; unit `ExecStopPost`. App unchanged. `remote-backend.md` rewritten. | engine + ops + docs | [multi-profile-routing.md](execution-plans/multi-profile-routing.md) |
| 2026-06-04 | **Remote-backend deploy via git + docs.** Engine deploys/updates by `git clone`/`git pull` → `~/mrcall-desktop/engine` (profile stays rsync — private); operator guide + agent runbook in `docs/remote-backend.md`; README local-first quickstart. Also: 6 stale engine tests removed (suite green). | ops + docs + engine | [`remote-backend.md`](remote-backend.md) |
| 2026-06-02 | **Cross-machine transport — Phase 1–3b live** (`wss://desktop.mrcall.ai`, no tunnel). Engine `serve --ws`/`--unix` + shared `rpc/dispatch.py` + Firebase-JWT gate (`rpc/server_ws.py`, `rpc/firebase_auth.py`, `auth.refresh`/4401); app `WebSocketRpcClient` (base URL + `/ws/<uid>`, `account:pushToken` token flow, `BackendLocationCard`); VPS deploy = `zylch-server@<uid>` systemd + Caddy/LE. (Multi-profile per-uid sockets → landed 2026-06-05.) | engine + app + IPC + ops | [cross-machine-transport.md](execution-plans/cross-machine-transport.md) |
| 2026-05-31 | **MrCall credits — leak fix, gzip SSE, secret redaction, balance self-heal, DEBUG default** + companion server-side fixes in `mrcall-agent/production` (allowlist + identity encoding + aiter_bytes). End-to-end verified: 10 230 in / 264 out / 3 303 cache_creation on a Sonnet 4.5 reanalyze actually billed. | engine + app + server | `ed6eeef8` |
| 2026-05-31 | **Solve lightbulb + auto-reanalyze + outbound mirror.** Open from Tasks idle; Lightbulb button → `tasks.solve(task_id, instructions)`. Engine emits `tasks.solve.event.done.result.auto_reanalyzed`; renderer closes conversation + refreshes Tasks. `_send_email` / `_send_whatsapp` mirror outbound into local store. | engine + app + IPC | `9be36c9b` · [`ipc-contract.md`](ipc-contract.md) §`tasks.solve.event` |
| 2026-05-31 | **Tasks reanalyze with WhatsApp history + urgency cap + EMAIL_ALIASES.** `build_whatsapp_thread_history` parity with email side; cap medium/high → low when user replied last (proactive nudge); `EMAIL_ALIASES` config recognised by `_is_user_email` + thread renderer. | engine | `109bfd99` |
| 2026-05-31 | **WhatsApp end-to-end live refresh.** `whatsapp.threads.changed` notification (renderer subscribes + 600 ms trailing debounce); `SourceWebMsg.messageTimestamp` fallback for offline catch-up; `HistorySync.Data` field name fix; `_run_whatsapp_sync` reuses persistent client (kills the per-Update `<conflict type="replaced"/>`); `_resolve_wa_sender` prefers rubric `name` over Pushname. | engine + app + IPC | `0e576197` · [`ipc-contract.md`](ipc-contract.md) §`whatsapp.threads.changed` |
| 2026-05-28 | Onboarding hub on the Update view (3 cards Sync → Train → Update with `setup.state` gating; default view `'update'`). New RPCs `sync.run` + `setup.state`. Engine trainers async to keep loop responsive during `agents.train_all`. | engine + app + IPC | `d3de37ac` · [`ipc-contract.md`](ipc-contract.md) §`sync.run` §`setup.state` |
| 2026-05-26 | WhatsApp tab gains send + search; solve attachment fix (RFC822 Message-ID + multi-folder IMAP search); Onboarding `_resolve_host` defaults to Google for unknown domains; memory `template:<owner>` namespace + `entry_type` guard; Update view surfaces structured errors via `humanize_error`. | engine + app + IPC | `ca784d0d..4e243bdb` merged via `436bb291` |
| 2026-05-26 | "Train assistant" button (`agents.train_all` RPC + `agents.train.progress` notifications); `MessageMemoryAgentTrainer` ingests WhatsApp 1-on-1 chats alongside email samples. | engine + app + IPC | `3c152cc7` |
| 2026-05-22 | Current datetime injected into EVERY LLM request (single LLMClient chokepoint + chat_compaction bypass). | engine | `5f5c73e8` |
| 2026-05-20 | MrCall channel: delegated/PKCE OAuth + `/mrcall` removed (Firebase-JWT only); MrCall tab lists + searches businesses; onboarding unblocked for MrCall-only users; in-wizard Calendar session fix. | engine + app + IPC | `770522e8..2b0a54ce` |
| 2026-05-20 | WhatsApp voice-note transcription — event-time download + deferred faster-whisper `small`/int8 pass; archived chats excluded from memory/task analysis. Live download + packaged bundling still pending. | engine + app + IPC | [`../engine/docs/execution-plans/whatsapp-voice-transcription.md`](../engine/docs/execution-plans/whatsapp-voice-transcription.md) |
`````


## Snapshot before Gmail terminal acceptance and public tag verification — 2026-11-25

````markdown
---
doc_baseline_commit: 626d303db35c41f9b189da3197a5c1476185bf4a
doc_baseline_date: 2026-11-25
---

# Active Context — Cross-cutting

<!-- doc-scope:start -->
Scope: the cross-cutting volatile state of mrcall-desktop — what spans
engine ↔ app or describes the repo as a whole (the JSON-RPC contract, the
release pipeline, the brand rename, monorepo conventions). Engine-only state
lives in [`../engine/docs/active-context.md`](../engine/docs/active-context.md),
app-only state in [`../app/docs/active-context.md`](../app/docs/active-context.md),
durable cross-cutting facts in [`../AGENTS.md`](../AGENTS.md) and the documents
[`README.md`](README.md) routes to, pruned narrative in
[`active-context-archive.md`](active-context-archive.md). A living snapshot of
what is *current*, targeting ≤ ~120 lines.
<!-- doc-scope:end -->

## State now

All seven hosted engines run immutable dev16 from source `626d303d`.
Actual process identities, arguments, listeners and all 492 package files match.
Both normal operator clones install the actual public HTTPS `v0.76.1` tag;
164 files, complete retained dependencies and public provenance match. Café Production is the routed operator MCP profile.

The [mailbox implementation](mailbox-drafts.md) uses existing primary IMAP/SMTP
app passwords. The engine owns the current mailbox draft, SMTP transmission and
exact Sent confirmation. Accepted secondary keys resolve the durable canonical
operation and Message-ID across process restarts. Strict singleton full-MIME
source headers are normalized; ambiguous sources remain held. The
[migration contract](mailbox-draft-migration.md) retains original send fences and
compatible recovery without restoring discarded internal text. All seven actual
databases have completed internal draft retirement with zero provider mutations.

Packaged Linux Desktop 0.1.57 retains hosted sign-in and full-restart proof.
Dev16's original model preparation has an approved 197-byte Italian body with
reference and total 254. Its old native handle is now absent. Read-only recovery
retains the same operation, reservation and body hash without recreation, with
changed instruction metadata. A distinct explicit RPC fixture creates one
threaded draft with that controlled text, zero inference and zero SMTP. Current
packaged Desktop opens its exact handle; lead visual review and the closed-home
ID-token scan pass. Earlier same-object MCP/Desktop proof retains its time scope.
Gmail external send C passes independent Sent/recipient and old-handle refusal.
The old canonical send retains historical Sent/received proof and current exact
recoverable Trash; its original identity is preserved. Source16 ARM64 CI and
complete artifact checks pass with signing and the qualified Apple agreement
refusal. Public installer v0.1.57 is not yet published. The
[delivery plan](execution-plans/2026-11-23-mailbox-drafts.md) binds distinct cases.

The original 17-target order has zero remaining targets in Drafts at its first
new-route execution; the unrelated later draft is preserved. Exact read-only
reconciliation locates 14 originals in recoverable Trash and leaves three
unlocated. The command moves zero messages and does not establish the cause of
their earlier disappearance. The HB November 23 plan and November 24 IMAP/auth
amendments own installed acceptance and release. No Gmail OAuth grant is required.

Desktop configures accounts, services and client access. Daily operator work
uses the remote MCP. Ordinary opted-in rule changes are direct revisioned chat
writes; privileged legacy management retains verified-owner admission. Source
checks do not establish a new installed configurator or provider acceptance.
The [data flow](operator-data-flows.md) owns these boundaries.

Hosted profiles retain separate private stores and company-memory capabilities
under the [runtime contract](cross-cutting-contracts.md). The completed sandbox
work does not enable self-serve provisioning. Current task-assignment and company
sharing evidence retain their [assignment](execution-plans/2026-10-08-explicit-task-assignment.md)
and [fenced-join](execution-plans/2026-10-08-mrcall-company-memory-sharing.md) owners.
The separate contextual-email enrollment candidate remains unreleased.

The Stripe prerelease and hosted verification remain with the
[installer](execution-plans/2026-10-16-stripe-test-installer.md) and
[startup](execution-plans/2026-10-16-stripe-startup-recovery.md) plans. Qonto typed
credentials, packaged GUI and provider comparison remain with the
[banking plan](execution-plans/2026-10-04-qonto-connection.md). No new banking or
payment effect follows from the mailbox candidate.

Production voice and revisioned company instructions retain their
[source](execution-plans/2026-10-01-telephone-notes-source-is-phone-md.md) and
[knowledge](execution-plans/2026-09-28-voice-company-knowledge.md) owners. Settings
keeps engine provider, model, budget and preparation controls separate from
headless operator and direct kernel classifier controls; see
[setup](operator-setup.md#ai-execution-and-controls).

The two ordinary Café examinations retain one exact draft and zero sends.
MrCall's ordinary send has one verified received/Sent reply, zero drafts and
stable same-key recovery. Separate installed controls retain a human-edited draft
and hold a human-answered source before generation. Both gateway realms run
`2bf3a56b` with the exact published endpoint snapshot; free quote checks have
zero inference. Their evidence and recorded versions remain in the delivery plan.
The old failed support generation stays fenced.

## Unresolved

- Scoped kernel FULL and both public installations pass. Current ordinary dev16
  formatter proof has one Sent, zero drafts, semantic approval and same-key
  accounting. Its uncontrolled recipient remains unobserved; dev14's separate
  controlled recipient proof remains historical. The extra controlled 518 case
  fails and stays separate. Gmail A saved-edit/MCP-send and B unflagged Trash,
  public Desktop release and separate final review remain open. Parent delivery
  stays active.
- Native automatic bootstrap, broad RPC parity, customer reply quality and full
  Desktop packaging retain the parent operator obligations. Historical MCP helper
  pairing does not establish wider kernel CLI or installed FULL acceptance.
- Qonto packaged/provider comparison, Stripe GUI acceptance, live PEC, Windows
  imports and Intel installer acceptance retain their existing owners.
- Provisioning/membership, same-value Settings catalog reload, product chat,
  approval isolation, Calendar and broader security verification remain open with
  their existing owners. Source checks make no paid preparation call.
- Broader spoken voice detail, repetition and latency, K3 funded-credit behavior
  and mnemonic corpus/model acceptance remain separate verification boundaries.

## Next

1. Complete Gmail A on the distinct current fixture and B on the Gmail-authored
   draft. Preserve the absent original operation and its financial identities.
2. Retain C, the original-17 result, ordinary tick scopes and current Desktop
   opening. Preserve recurring pauses, restored cron and uncertain sends.
3. Complete documentation criticism, separate final component review and public
   release. Pull the actual service checkout immediately after Desktop main
   advances and verify all seven runtime bindings again.

````
