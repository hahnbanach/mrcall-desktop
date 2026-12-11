---
doc_baseline_commit: 255bc5f730c37197daf25f9b9ec14fda94e0f8f2
doc_baseline_date: 2026-12-07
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

Production, Mario and Support run the R5 canary dev73 from main `5a241caf`,
whose answer chain runs on Sonnet 5.5 after discovery; rollback to `dea41953`
is proven. The other four hosted engines run dev16 from `626d303d`. Both
owners' test spending guards are closed with their audits retained; test
spend runs in short window guards. Both normal operator
clones use the public HTTPS `v0.76.1` installation. Café Production is the
routed operator MCP profile.

The [mailbox implementation](mailbox-drafts.md) uses existing primary IMAP/SMTP
app passwords. The engine owns the current mailbox draft, SMTP transmission and
exact Sent confirmation. Accepted secondary keys resolve the durable canonical
operation and Message-ID across process restarts. Strict singleton full-MIME
source headers are normalized; ambiguous sources remain held. The
[migration contract](mailbox-draft-migration.md) retains original send fences and
compatible recovery without restoring discarded internal text. All seven actual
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

The current ordinary clone controls require an exact draft without sending
for Café Production, and an exact received and Sent reply without creating a
draft for Support. The original failed Support generation stays fenced. TEST
and production gateway deployments run `8c6fc7b8`. The authenticated selected
business has a free balance and quote route. The
[memory delivery plan](execution-plans/2026-12-03-memory-quality.md) owns the
installed gateway and ordinary clone receipts.

## Unresolved

- Ordinary dev16 acceptance does not include receipt by its uncontrolled
  recipient. Later installed ordinary-clone coverage remains with the
  [memory delivery plan](execution-plans/2026-12-03-memory-quality.md).
- Native automatic bootstrap, broad RPC parity, customer reply quality and full
  Desktop packaging retain the parent operator obligations. Historical MCP helper
  pairing does not establish wider kernel CLI or installed FULL acceptance.
- Qonto packaged/provider comparison, Stripe GUI acceptance, live PEC, Windows
  imports and Intel installer acceptance retain their existing owners.
- Provisioning/membership, product chat, approval isolation, Calendar and
  broader security verification retain their existing owners.
- Broader spoken voice detail, repetition and latency, K3 funded-credit behavior
  and mnemonic corpus/model acceptance remain separate verification boundaries.

## Next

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
The private credits test needs a funded business, and the public Mac installer
needs an accepted Apple agreement. The host retains the prior packages and
the allocated rollback reserve.

1. Retain verified public artifact evidence under the primary delivery plan.
2. Preserve Gmail qualifications, absent operations, ordinary tick scopes, pauses,
   restored cron, budgets and all uncertain send identities.
