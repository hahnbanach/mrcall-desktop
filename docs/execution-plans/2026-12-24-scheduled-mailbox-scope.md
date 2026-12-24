---
status: planned
---

# Repair scheduled draft scope

[Brief](../briefs/2026-12-24-scheduled-mailbox-scope.md). Engine release `dev92`
builds on `dev91` (main at `3cb3e0d67a3f211e866059946bda953f067be836`).
Both draft-only operators keep kernel `v0.78.1`. Paths below are relative to
`engine/zylch/`.

## Evidence

First company: 13 holds/11 roots (export positions).

| Positions | Evidence |
|---|---|
| 2, 5, 7 | Repeated root across boxes selects both; `task_assignment_mail.py` refuses ambiguous identity. |
| 1, 3, 4, 9, 10, 11 | Repeated descendants; same refusal if reached. |
| 6 | Distinct IDs across two boxes; cross-box ancestry or binding can refuse. |
| 8 | Ten unique primary rows, root absent; cause unknown. |

Synthetic `Ancestry` reproduces both refusals. The export postdates the run.
Insertion times, query closure, bindings and the exception remain unverified.

Second company: `run-is_v639m` and `run-sh9bz9gv` each show discovery 3,
operator 0 and the same three technical roots/five people.

| People | Engine evidence |
|---|---|
| 2 | Two positive primary witnesses, one unavailable; `REPLY_SOURCE_UNAVAILABLE`. |
| 2 | Primary `SOURCE_UNAVAILABLE`, three unavailable peer witnesses. Exact failure unknown. |
| 1 | Primary `SOURCE_UNAVAILABLE`, no witnesses. Exact failure unknown. |

Four answers have the lead's confirmation. The runs lack per-person proof and
exceptions. Remaining uncertainty holds.

## M1 — Scheduled discovery, reads and drafts

- In `services/task_assignment_mail.py`, group rows of different mailboxes by
  Message-ID and sender. Prefer the active primary row and its UUID. Duplicate
  IDs within one mailbox and different senders under one ID hold. Other copy
  fields do not decide identity. Keep the physical rows in storage.
- `rpc/task_assignments.py`, `rpc/reply_queries.py` and `rpc/methods.py` use the
  copy-aware component for discovery and thread reads. Only a conversation with
  primary mail belongs to scheduled work. Return each mail once.
- `services/task_assignment_projection.py` and `task_assignment_evidence.py`
  include Sent evidence from all active mailboxes. Use existing Sent searches
  and cache logic in `task_assignment_sent_index.py`. Keep assignment and peer
  holds and the existing expiry rules.
- `services/mailbox_reply.py` and `task_assignment_draft_policy.py` admit the
  primary source for scheduled draft creation. Under the existing writer lock,
  recheck component authority, active mailbox inventory and exact primary source.
  Bound all new reads. Signed operations and scheduled transmission use strict
  projection. Person requests and receipt recovery retain their checks.
  No database migration is required.
- Log a stable condition code at failures returning `SOURCE_UNAVAILABLE` or
  `REPLY_SOURCE_UNAVAILABLE`, including provider cleanup. The logging filter
  permits the code without customer or exception data. RPC codes stay stable.

## M2 — Verification and rollout

Use baseline-failing synthetic cases and existing kernel `v0.78.1` requests
with disposable providers. Cover copies across thread IDs, differing copy
fields, different senders, same-box duplicates, additional-only mail, synced
and unsynced Sent replies, assignment and peer holds, and source and mailbox
changes under the lock. Check the primary UUID and recipient, bounded locked
reads and refusal codes through the normal logging filter. Verify strict send
refusal, signed operation checks and person-request replay.

A held conversation alone does not block release. Block on a repeat draft for
an answer visible to dev91, a wrong source row or recipient, weaker signed or
transmission admission, a changed person's request, an unbounded new locked
read or customer data in a log.

Pause both companies. Compare baseline and candidate read-only discovery and
per-account projection on all 14 incident roots. Record targets, holds, codes
and WAL locks without customer effects. Rehearse draft and interrupted-receipt
rollback to dev91, preserving databases, drafts and receipts. Verify recovery
once and repeat reads. Review before deploying dev92. Resume the draft-only
operators after installed verification. No kernel release is required.
