---
doc_baseline_commit: 07fc103368dd7cc1dffab17beee0fe7b42e201f7
doc_baseline_date: 2026-12-17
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

### Hosted engines

This table is the only place that names the release of each engine. `dev91` is
`hosted-engine-0.1.57.dev91-3cb3e0d67a3f`, built from the tag
`hosted-engine-0.1.57.dev91`. There a person's reply answers mail of every mailbox
the profile has or had ([contract](ipc-contract.md#a-persons-reply)), and a sent
reply closes its task at the next mail sync, without a model
([mailboxes](../engine/docs/features/mailboxes.md)). A mail analysis that the
provider refused starts again by itself, and a Claude subscription can answer the
analysis
([bounded preparation](../engine/docs/features/bounded-preparation.md)).
Every engine keeps the lock on its own databases
([caveats](remote-backend.md#caveats)) and carries `neonize` 0.12.4, with which
WhatsApp is connected on `HxiZ…`, the only engine that uses it.

| Engine | Profile | Release | Running since (UTC) | Rollback release |
|---|---|---|---|---|
| `9nXe…` | Support | `dev91` | 2026-12-25 00:16 | `dev90-8be2bb3a77ae` |
| `Gn9I…` | Café 124 production | `dev91` | 2026-12-25 00:16 | `dev90-8be2bb3a77ae` |
| `C06x…` | Mario, Café 124 | `dev91` | 2026-12-25 00:32 | `dev90-8be2bb3a77ae` |
| `YZNI…` | Café 124 staff | `dev91` | 2026-12-25 00:48 | `dev90-8be2bb3a77ae` |
| `ZwpL…` | Café 124 staff | `dev91` | 2026-12-25 00:48 | `dev90-8be2bb3a77ae` |
| `x59G…` | Mario, MrCall | `dev91` | 2026-12-25 00:32 | `dev90-8be2bb3a77ae` |
| `HxiZ…` | Mario, personal mailbox | `dev91` | 2026-12-25 01:04 | `dev90-8be2bb3a77ae` |

### Capabilities and boundaries

A reply that a person asks for returns one mailbox draft or one named cause
([mailbox drafts](mailbox-drafts.md#public-paths), capability `person_reply: 1`,
from `dev84` on). The quoted text of the customer's mail is compared with
nothing. The Drafts folder is read by headers, so a draft of another mail does
not stop the reply, and an answer of the model without a text is asked for once
more. The kernel of both operator clones needs that capability for a person's
request; [the order of a rollback](remote-backend.md#engine-release-and-operator-kernel)
follows from it. The installed kernel version of each clone is in its
`requirements.txt`. The brief and the plan are
`2026-12-23-person-reply-never-refused.md` in the `cs-kernel` repository.

The engines carry the [company memory](execution-plans/2026-12-03-memory-quality.md)
work, the free, read-only [memory listing](execution-plans/2026-12-17-memory-list-rpc.md)
an operator outside Desktop pages through with `cs rpc memory.list`, and the
[saved-model retirement](execution-plans/2026-12-17-saved-model-retirement.md):
a saved model the price snapshot no longer lists gives way to the role table.
Support, Café 124 production and Mario's Café profile hold no hand-written models
in `.env`; the other four do. The
[R5 candidate](execution-plans/2026-12-15-r5-evidence-coverage.md) remains paused.
The owner test windows are closed and the original daily limits are restored.
Café Production is the routed operator MCP profile.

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

Support's memory backlog continues under the [memory plan](execution-plans/2026-12-03-memory-quality.md).
The credits unit retains its route check after the first post-switch chat
reservation with account-holder agreement.
The private credits test needs a funded business, and the public Mac installer
needs an accepted Apple agreement. The host retains the prior packages and
the allocated rollback reserve.

1. Retain verified public artifact evidence under the primary delivery plan.
2. Preserve Gmail qualifications, absent operations, ordinary tick scopes, pauses,
   restored cron, budgets and all uncertain send identities.
