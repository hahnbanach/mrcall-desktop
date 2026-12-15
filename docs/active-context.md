---
doc_baseline_commit: 3b8fdee468e312cc2145e5e48c7e30c0efc33d9f
doc_baseline_date: 2026-12-15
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

[Desktop 0.1.58](https://github.com/hahnbanach/mrcall-desktop/releases/tag/v0.1.58)
adds guided outbound calling to the Apple Silicon installer. The
[delivery plan](execution-plans/2026-12-15-guided-outbound-installer.md)
records the download verification and the Apple notarization limit.
Production StarChat serves the same guided call actions and application
image as TEST.

Hosted engine state is tracked on main. This installer branch retains the
v0.1.57 runtime base and changes only the guided outbound client contract.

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
refusal. Public installer v0.1.57 remains the rollback download. The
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
