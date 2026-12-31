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

This table is the only place that names the release of each engine. `dev96` is
`hosted-engine-0.1.57.dev96-9262a788ef11`, built from the tag
`hosted-engine-0.1.57.dev96` at commit `9262a788ef1166880cbf8487096f082610339899`.
The main merge is `600463eb3fbaf79103779f88de75b49c78b8a662`; only the root instruction file differs from the build.
A person's reply answers mail of every mailbox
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

| Engine | Profile | Release | Running since (UTC) | Historical rollback target |
|---|---|---|---|---|
| `9nXe…` | Support mailbox | `dev96` | 2026-12-30 19:45:53 | `dev95-4a4346b151c2` |
| `Gn9I…` | Production mailbox | `dev96` | 2026-12-30 19:45:33 | `dev95-4a4346b151c2` |
| `C06x…` | Company mailbox | `dev96` | 2026-12-30 19:29:52 | `dev95-4a4346b151c2` |
| `YZNI…` | Staff mailbox | `dev96` | 2026-12-30 20:18:30 | `dev94-cfcb2b4d30fc` |
| `ZwpL…` | Staff mailbox | `dev96` | 2026-12-30 20:18:47 | `dev94-cfcb2b4d30fc` |
| `x59G…` | Company mailbox | `dev96` | 2026-12-30 19:29:32 | `dev95-4a4346b151c2` |
| `HxiZ…` | Personal mailbox | `dev96` | 2026-12-30 20:19:06 | `dev94-cfcb2b4d30fc` |

Both rollback targets pass on a disposable engine. Each switched engine has a clean
15-minute observation with no locked database or read open over 45 seconds.
Both clones pass short acceptance on dev96 with kernel v0.80.0 at 20:18 UTC.
The FULL pre-tag checks for kernel v0.81.0 pass on dev96 with empty colleague rosters.
Both installed identity/check-only tests pass in that configuration.
Both clones now run in draft mode with four conversations per workset.
The operator clone that runs on a Claude subscription has an active roster, mirrored on both its engines. The other clone's roster is empty.
Release and rollback evidence: `first96.resumed.log`, `accept96.resumed.log`,
`rest96.resumed.log`, `way-back-94.txt`, `way-back-95.txt` and `checks-main.txt`.
The fleet rollout finishes at 20:34:34 UTC. The lead accepts dev96 operationally
on 31 December. The separate final review verifies all 554 installed package-file
hashes and the complete dev94 and dev95 directory digests. All five post-release
scheduled runs exit 0, with three drafts confirmed by mailbox readback and no
demonstrated release-induced failure. The 11:20 UTC fleet sample reports seven
active engines and zero restarts. Continuous long-read observation is unavailable.
The subscription-analysis loop predates dev96. The final review returns REVISE
for documentation corrections and both deliveries retain open acceptance
conditions. Dev96 is the predecessor and rollback target for the next engine
release. Dev95 is no longer required and can be reclaimed from 2 January 04:30 UTC.
Evidence: `final-review-1.md`, `fleet-status-20261231-1130.txt` and
`runs.20261231{,b,c}.md`.

### Capabilities and boundaries

A person's reply returns one mailbox draft or one named cause ([mailbox drafts](mailbox-drafts.md#public-paths),
capability `person_reply: 1` from `dev84`). It skips quoted-text comparison. The
Drafts lookup reads headers and retries on fresh connections. An unavailable inventory
warns a person preparing a new reply; replacement, interrupted requests and scheduled
replies require the inventory. Reply-To recipients and warnings are returned. The engine
retries a model answer without text once. Both operator clones require the capability
([rollback order](remote-backend.md#engine-release-and-operator-kernel)). Each clone
lists its kernel version in `requirements.txt`. Its brief and plan are
`2026-12-23-person-reply-never-refused.md` in `cs-kernel`.

The engines carry [company memory](execution-plans/2026-12-03-memory-quality.md) and
free, read-only, paged [memory listing](execution-plans/2026-12-17-memory-list-rpc.md)
via `cs rpc memory.list` outside Desktop. A [retired saved model](execution-plans/2026-12-17-saved-model-retirement.md)
gives way to the role table when absent from the price snapshot. Three profiles
(`9nXe…`, `Gn9I…`, `C06x…`) have no hand-written models in `.env`; the other four do. [R5](execution-plans/2026-12-15-r5-evidence-coverage.md) remains paused.
Owner test windows are closed, with original daily limits in force. The production
mailbox is the routed operator MCP profile.

The [mailbox implementation](mailbox-drafts.md) uses existing primary IMAP/SMTP app
passwords. The engine owns the mailbox draft, SMTP transmission and exact Sent
confirmation. Accepted secondary keys resolve the canonical operation and Message-ID
across restarts. Strict singleton full-MIME source headers are normalized. Ambiguous
sources remain held. The [migration contract](mailbox-draft-migration.md) preserves
original send fences and compatible recovery without restoring discarded internal text.

The [mailbox delivery plan](execution-plans/2026-11-23-mailbox-drafts.md) owns
Linux 0.1.57 and staging 0.1.58 acceptance, Gmail and public installer receipts.
Of the 17 original cleanup targets, none remain in Drafts, 14 are in recoverable
Trash and three remain unlocated ([evidence](active-context-archive.md#2026-12-25--mailbox-migration-and-acceptance-evidence)).

Realtime ends a call at its goal and Vonage enforces the deadline for GPT-Live
([guided outbound acceptance](execution-plans/2026-12-03-guided-outbound-fixes.md)).

Desktop configures accounts, services and client access. Daily operator work
uses the remote MCP. Ordinary opted-in rule changes are direct revisioned chat
writes; privileged legacy management retains verified-owner admission. Source
checks do not establish a new installed configurator or provider acceptance.
The [data flow](operator-data-flows.md) owns these boundaries.

Hosted profiles retain separate private stores and company-memory capabilities
([runtime contract](cross-cutting-contracts.md)). Self-serve provisioning remains closed.
The [assignment](execution-plans/2026-10-08-explicit-task-assignment.md) and
[fenced-join](execution-plans/2026-10-08-mrcall-company-memory-sharing.md) plans own their
acceptance. The separate contextual-email enrollment candidate remains unreleased.

The Stripe prerelease and hosted verification remain with the
[installer](execution-plans/2026-10-16-stripe-test-installer.md) and
[startup](execution-plans/2026-10-16-stripe-startup-recovery.md) plans. Qonto typed
credentials, packaged GUI and provider comparison remain with the
[banking plan](execution-plans/2026-10-04-qonto-connection.md). No new banking or
payment effect follows from the mailbox candidate.

Production voice and revisioned company instructions retain their [source](execution-plans/2026-10-01-telephone-notes-source-is-phone-md.md)
and [knowledge](execution-plans/2026-09-28-voice-company-knowledge.md) owners. [Settings](operator-setup.md#ai-execution-and-controls)
keeps engine provider, model, budget and preparation controls separate from headless
operator and direct kernel classifier controls.

Ordinary scheduled clone controls require an exact draft without sending for both mailboxes.
The original failed support generation stays fenced. TEST and production gateways run `8c6fc7b8`. The
authenticated selected business has a free balance and quote route ([memory delivery plan](execution-plans/2026-12-03-memory-quality.md)).

## Unresolved

- Ordinary dev16 recipient delivery remains unobserved ([memory delivery plan](execution-plans/2026-12-03-memory-quality.md)).
- Native automatic bootstrap, broad RPC parity, customer reply quality and full
  Desktop packaging retain the parent operator obligations. Historical MCP helper
  pairing does not establish wider kernel CLI acceptance for unrelated work.
- Five ordinary runs on kernel v0.81.0 and dev96 exit 0. Three drafts are confirmed by readback, two on the roster-enabled clone and one on the empty-roster clone.
  The [scheduled delivery plan](execution-plans/2026-12-24-scheduled-mailbox-scope.md)
  records the outstanding acceptance and the [engine snapshot](../engine/docs/active-context.md)
  names the remaining preparation holds.
- Qonto packaged/provider comparison, Stripe GUI acceptance, live PEC, Windows
  imports and Intel installer acceptance retain their existing owners.
- Provisioning/membership, product chat, approval isolation, Calendar and
  broader security verification retain their existing owners.
- Broader spoken voice detail, repetition and latency, K3 funded-credit behavior
  and mnemonic corpus/model acceptance remain separate verification boundaries.

## Next

The support mailbox's memory backlog continues under the [memory plan](execution-plans/2026-12-03-memory-quality.md).
The credits unit retains its route check after the first post-switch chat
reservation with account-holder agreement.
The private credits test needs a funded business, and the public Mac installer
needs an accepted Apple agreement. Verify the retained rollback packages and
the allocated rollback reserve before release changes.

1. Retain verified public artifact evidence under the primary delivery plan.
2. Preserve Gmail qualifications, absent operations, ordinary tick scopes, pauses,
   restored cron, budgets and all uncertain send identities.
