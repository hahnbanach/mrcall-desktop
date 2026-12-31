---
status: active
---

# Repair scheduled draft scope

[Brief](../briefs/2026-12-24-scheduled-mailbox-scope.md). The 24 December baseline follows. The approved engine
part is on branch `scheduled-two-mailbox`. It waits for the kernel changes. Kernel v0.79.0 still holds duplicate copies under either
the same or different thread IDs.

The first company's 13 holds cover 11 roots. Export positions 1–5, 7 and 9–11
have repeated RFC identities; position 6 has cross-mailbox ancestry or binding
uncertainty and position 8 has an unknown cause. The second company has five
technical holds across three roots, including confirmed member activity. Live
dispositions remain unverified.

## M1 — Approved engine part

`task_assignment_mail.py` groups equal Message-ID and sender across active
mailboxes, with the primary UUID as representative. Marked draft admission
and its locked recheck use this component, active inventory and all profile
Sent sources. Legacy shared reads, person requests, signed operations,
scheduled transmission and recovery retain dev94 behavior, including the dev93
Reply-To and identifier handling and dev94 Drafts recovery. The new refusal
codes and bounded inventory reads are in place. No database migration is needed.

## M2 — Scheduled read provenance

At the 24 December baseline, kernel v0.79.0 runs the following path. The cron starts with `cs review --json`
and then `cs unanswered --days 14 --json --all-buckets`. Discovery finds RFC
roots directly in Gmail inbound and Sent. Sync, ordinary task and draft
inventory, instructions and Gmail history/contact checks keep their contracts.

| Order and kernel location | Engine call and missing sign |
|---|---|
| 1. Review existing drafts (`review._gather`, `draft_state.reconcile`) | `emails.needs_reply(thread_ids)` through `engine_view.settled`, if there are draft roots. Missing. |
| 2. Review sweep, then canonical unanswered sweep (`unanswered.sweep`, `engine_view.classify`) | `emails.list_by_thread(thread_id)` for automatic-reply classification. Missing. |
| 3. Both sweeps (`engine_view.settled`) | `emails.needs_reply(thread_ids)` for the latest inbound verdict. Missing. |
| 4. Both sweeps (`task_assignment.projections`, `rpc_reads.read_many`) | `tasks.assignment.project(thread_key)` on the owner and peers, including canonical-key retries. Missing. |
| 5. Reserved-root `assignment status --selected` (`assignment_cli.run`, `task_assignment.project`), then `dossier` (`cli.cmd_dossier`, batch projections) | `tasks.assignment.project(thread_key)` again on each account and alias retry. Missing. |
| 6. Read selected mail bodies (`cli.cmd_rpc`, also `cmd_thread --full` when used) | `emails.list_by_thread(thread_id)` for exact source UUID and content, including repeated selected-root reads. Missing. |
| 7. `draft-reply` (`interactive_draft._scheduled_reply`, `task_assignment.guard`) | `tasks.assignment.project(thread_key)` before composition, including peers and retries. Missing. |
| 8. `interactive_draft._scheduled_reply`, `operator_dossier.require_local_effect_allowed` | `system.capabilities`, then for a fresh selected operation `emails.list_by_thread(thread_id)` to check the exact source sender against reserved contacts and current local ownership/suppression. The read origin is missing. Recovery skips this local guard. |
| 9. `interactive_draft._scheduled_reply` | `drafts.compose_reply` with exact root, source UUID, request key and mode. The origin pair already exists; the engine rechecks and writes the draft. |

Use the existing pair `operator_origin="scheduled_operator"` and
`operator_origin_version=1` on the three read methods in a scheduled
**draft** run. Derive it from launcher context and mode, retaining selected-root
checks for deep reads; caller-supplied raw RPC arguments cannot choose the scope.
Propagate it through the batch worker, peer/alias retries,
status, dossier and final guard. Interactive raw RPC, Desktop, signed operations
and scheduled send reads stay unmarked.

The engine release of this plan needs read dispatch in `rpc/task_assignments.py`,
`rpc/methods.py` and `rpc/reply_queries.py`. Validate the complete pair with the existing strict
origin validator; incomplete/invalid pairs refuse. Enter request-local
copy-aware evidence for marked projection, return each logical mail once with
primary UUID precedence for marked thread reads, and judge newest primary
inbound for marked reply need. Use primary inbound automatic flags for the
sweep's timestamp join. Keep Sent, authority and refusal checks.
Advertise a new `system.capabilities` entry `scheduled_copy_reads: 1` only
when all three read handlers support it. Unmarked calls use dev94 behavior.

Check that capability before the first scoped read on every participating
engine. A new kernel with an older engine uses the existing unmarked path
and holds; mixed peers retain every incomplete or positive hold. A failed
marked read stays held. An old kernel with the new engine sends unmarked
reads and retains the current holds. A fully updated pair enables the marked
reads and existing marked composition.

## M3 — Review, verification and rollout

Implement the kernel part and corresponding marked read dispatch. Review the
combined call path before release. Exercise both copy arrangements through the
actual scheduled path, including every repeated guard, primary UUID and
recipient, duplicate prevention, conflicting copies, missing primary mail,
Sent replies, assignments and mixed versions. Verify shared-read equivalence
(rows, order, errors), person requests, signed/send fences, locked rechecks,
diagnostics and interrupted receipt recovery against dev94, including dev93 addressing and threading and dev94 Drafts retries.

After 30 December 2026, pause preparation, install the engine release
that holds this part and the new kernel together at the pilot company, and verify the actual scheduled run creates drafts for
eligible conversations held solely by two-mailbox evidence. Other dispositions
stay the same. Resume and extend the same pair to the remaining companies
only after pilot-company acceptance. Preserve databases, drafts and receipts for
joint rollback; no transmission or customer data in test artifacts.

## Delivery evidence — 30–31 December 2026

Dev95 and kernel v0.80.0 deliver copy-aware scheduled origin and read admission.
Dev96 and kernel v0.81.0 add the bounded independent exact-root reads and
colleague answer checks. A capable engine advertises both `scheduled_copy_reads: 1`
and `scheduled_projection_parallelism: 4`. The kernel permits up to four independent
projections per capable engine and eight globally. Legacy accounts retain one
projection per account and share a limit of four. Accounts awaiting a token
refresh run serially. Unresolved workers consume capacity until their completion
is established, and incomplete evidence retains its hold.

The recorded rollout departs from the pilot gate in M3. All seven engines switch
to dev96 by 20:34 UTC on 30 December, before a successful ordinary scheduled draft
is established. The preceding short acceptance uses kernel v0.80.0. Both v0.81.0
candidate FULL checks subsequently exit 0 on dev96 with empty colleague rosters.
Both FULL runs verify no new Sent or Drafts identities and retain the qualified
`cs unanswered` exit 3 with incomplete assignment evidence. Both installed
v0.81.0 identity and check-only tests exit 0 with empty rosters. These checks do not
exercise an active roster. The roster becomes active after installation on the
operator clone that runs on a Claude subscription and on both its engines. The
other clone and both its engines retain empty rosters. The [fleet table](../active-context.md#hosted-engines) owns release bindings.

The first ordinary runs on the installed pair (31 December at 06:00 and 06:50 UTC)
finish in 26m40s and 13m08s respectively. Review and unanswered preparation take
529/347s and 144/57s, compared with 2,336/1,255s and 1,522/491s on the preceding pair.
Both runs examine four conversations and create zero drafts. Both `cs unanswered`
calls exit 3 with incomplete assignment evidence. The roster-enabled run recognises
one colleague answer in discovery and moves one conversation to colleague review.
The recognised answer postdates that customer's latest recorded inbound.
Later mail from a different correspondent on the answered root stays open.
All 30 previously open tasks and six identical ready drafts remain, with two new
tasks. Neither roster address is selected as a customer or reply recipient.
The four older original roots lack attributed answers in the retained run records.
Replay of those roots remains unverified.
Review of the recognised answer lacks its author and date. Same-sender reopening
and the final reply-source guard remain unexercised. The empty-roster comparison
shows no change attributable to the roster. The watch state records daily and
held mail for 31 December, without retained mail content or a delivery receipt.

Three subsequent ordinary runs on 31 December at 08:00, 10:00 and 10:50 UTC
exit 0. The active-roster clone creates two drafts at 08:00 and the empty-roster
clone creates one at 10:50. Actual mailbox readback confirms all three.
The retained comparison shows all 30 earlier tasks and six identical drafts
on the active-roster clone, plus two tasks and two drafts. The empty-roster
clone retains all 45 earlier tasks and nine identical drafts, plus one draft.
Its complete primary Sent inventory is identical before and after the 10:50 run
(4,322 rows); the active-roster clone lacks an equivalent paired inventory.
Ordinary roster-enabled drafting is demonstrated. Final-effect refusal, final
reply-source refusal and scheduled draft creation for both exact copy
arrangements remain open. Clean existing-draft suppression across those
arrangements is unverified.
The installed checks and timing gains do not satisfy the pilot gate. The plan
remains active.
