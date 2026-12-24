---
status: planned
---

# Repair scheduled draft scope

[Brief](../briefs/2026-12-24-scheduled-mailbox-scope.md). Engine only, `dev91`
`0b5de280` (includes `a32352cf`, `bbb17be4`); kernel `v0.78.1` stays. Paths
relative to `engine/zylch/` at that base.

## Evidence

First company: 13 holds/11 roots (export positions).

| Positions | Evidence |
|---|---|
| 2, 5, 7 | Repeated root across boxes selects both; `task_assignment_mail.py:58–59` refuses. |
| 1, 3, 4, 9, 10, 11 | Repeated descendants; same refusal if reached. |
| 6 | Distinct IDs across two boxes; cross-box ancestry or binding can refuse. |
| 8 | Ten unique primary rows, root absent; cause unknown. |

Synthetic `Ancestry` reproduces both refusals. Export postdates run; obtain
insertion times, query closure (removed rows, thread IDs, RFC headers), bindings
and exception. Position 8: escaped keys, ancestry, binding, provider or cleanup.

Second company: `run-is_v639m` and latest `run-sh9bz9gv`: discovery 3, operator 0,
identical three technical roots/five people.

| People | Engine evidence | Disposition |
|---|---|---|
| 2 | Two positive primary witnesses, one unavailable; `REPLY_SOURCE_UNAVAILABLE` | Fix precedence at projection:298–307. |
| 2 | Primary `SOURCE_UNAVAILABLE`, three unavailable peer witnesses | Exact primary/peer failure unknown; hold. |
| 1 | Primary `SOURCE_UNAVAILABLE`, no witnesses | Exact failure unknown; hold. |

Lead confirms four answers; run lacks per-person proof and exceptions. Dedup
cannot resolve last two roots. Use M1 logs to repair proven defects; uncertainty holds.

## M1 — Evidence and diagnostics

- `services/task_assignment_mail.py:45–145,156–214,242–274,379–429`: extend
  bounded draft/read traversal; verify primary (`email/mailboxes.py:131–164`).
  Compare active copies/RFC aliases: ancestry, addresses, subject, dates,
  plain/HTML content, attachments (`storage/models.py:150–173`); missing content
  or attachment identity requires bounded exact MIME/decoded-part hashes or hold.
  Reject same-box duplicates/conflicts. Preserve physical rows, primary UUID,
  historical assignment aliases or hold; never open removed boxes.
  Keep signed `row_digest` (256–274). Draft proof pairs full physical-row digest
  (identity, dates, addressing, subject, body hashes, automatic flag, attachment
  metadata) with bounded decoded-part hashes and exact provider UID/UIDVALIDITY
  for MIME evidence. Retain proof digests only.
- `services/task_assignment_store.py:69–115`, `task_assignment_projection.py:190–333`:
  draft/read authority and locked rereads; signed CAS strict. Primary inbound
  excludes verified box senders/company members; peers retain evidence. Closed
  projection (`task_assignment_evidence.py:628–735`) retains signed coverage;
  compare IDs after equivalence/fresh primary proof, check Sent before release.
- `services/task_assignment_sent_index.py:89–146,307–435`,
  `task_assignment_evidence.py:193–238,260–368,441–541`: seed all active Sent scans
  with component keys. Cache at 328–334 keys by mode, root, sorted complete query
  keys and component proof digest plus provider state; strict/draft results
  separate. New alias invalidates every box search; restart on expansion within
  bounds or hold. Keep sending-box witnesses before dedup; verify live IDs, flags,
  correspondence, recipients, cross-box target. Verified box address proves own
  mail; trust attributes members. At projection:298–307,
  positive hold survives failed sibling witnesses after complete authority
  recheck. Log incomplete observations; publish proven witnesses in v0.78.1
  `needs-assignment` shape (`cs/operator_read_outcomes.py:331–366`). Incomplete
  scans prevent expiry (projection:161–187); peer failures hold.
- Log specific cause codes at rejection origin and correlated terminal refusal:
  `task_assignment_store.py:93–95`, `task_assignment_projection.py:61–68,222–248,298–333`,
  `task_assignment_evidence.py:414–424,534–540,617–624`, Sent-index incomplete branches.
  Code per predicate: duplicates/conflict, ancestry/alias, membership/routes,
  source/target, unsynced/changed Sent UID/headers, provider auth/folder/timeout,
  bounds, authority, SQLite, cleanup. Unknown error: stage/class/location. Log
  each witness failure with random correlation; replace row-ID warning
  (`task_assignment_mail.py:195–198`). No raw exception/mail data; RPC codes stable.

## M2 — Draft-only admission with existing kernel

- `rpc/task_assignments.py:83–99` uses draft/read projection, strict internal
  default. v0.78.1 unmarked reads (`cs/engine_view.py:100,190`, `cs/cli.py:238–243`):
  `emails.list_by_thread` (`rpc/methods.py:1775–1879`) deduplicates equivalent mail,
  primary UUID wins. The kernel joins automatic flags by UTC second
  (`cs/engine_view.py:116–123`): `is_auto_reply=true` only on a proven primary
  automatic row without distinct primary timestamp collision. Secondary rows
  never set it, even with no synced primary. Preserve distinct bodies for
  unmarked Desktop reads; expose `mailbox_is_auto_reply` (badge wiring in backlog).
  Stored flags unchanged. `emails.needs_reply` (`rpc/reply_queries.py:108–158`)
  judges newest primary inbound or no verdict on ambiguity. Primary Gmail
  discovery and peer merge/retry stay. `cs/interactive_draft.py:137–158` passes
  exact UUID; reject nonprimary, superseded or unproven alias targets. Explicit
  read scope, picker and exact-ID classification of unsynced primary mail go
  in engine backlog.
- `services/mailbox_reply.py:44–92`, `rpc/methods.py:870–934`: copy-aware admission
  only for draft, unique primary source. Snapshot primary correspondence across
  proven aliases (`operator_reply_context.py:15–49`, `operator_reply_operations.py:217–242`).
  Freeze proof digest before generation. At create APPEND (`mailbox_drafts.py:234`,
  `task_assignment_draft_policy.py:26–88`), refresh MIME/Sent before locks; compare
  both proof parts to frozen values. Under existing writer locks recompute full
  physical-row digest on the attached connection, match initial and refreshed
  archive digests and their bound provider proof, including unselected copies.
  Recheck inventory/routes/revision/source.
  Same scope at private review (`operator_reply_operations.py:489–515`). Keep
  request root/UUID and receipts. `_admit_operator_reply` uses strict projection
  for send; transport handoff, exact send admission, SMTP, existing-draft send,
  signed closure and legacy send guards fall out of change.

Reuse dev91 bounded lookup pattern (`storage/storage.py:761–807`) and copy
ranking/outgoing-before-dedup (`person_request.py:83–145`); strict RFC, active
boxes. Tolerant PEC/removed-mail helpers, `person_reply*.py`, copy-aware person
replay, `operator_mcp/effects.py:155–192` and sync task closure stay. No migration.

## Verification and rollback

Baseline-failing projection/Sent-index/scheduled-generation/mailbox-journey
fixtures cover brief cases and expiry. Actual v0.78.1 requests/fake providers:
secondary automatic
at primary customer's second (also unsynced primary), primary timestamp collision;
neither silences customer. Cache empty Sent, add primary alias without changing
secondary provider state; require fresh scan finding answer. Change secondary
content/date/attachment after generation, same UUID/ancestry; zero APPEND at
locked check. Test primary UUID, stale authority, new Sent, codes, strict send
refusal and person replay. Review M1 before M2.

Pause both companies; baseline/candidate read-only discovery/per-account
projection on 14 roots: targets, holds, codes, WAL locks. No customer effects.
Rehearse synthetic draft/interrupted receipt rollback to dev91/v0.78.1: keep
database/drafts/receipts, recover once, repeat reads. Reconcile docs/backlog; final review.
