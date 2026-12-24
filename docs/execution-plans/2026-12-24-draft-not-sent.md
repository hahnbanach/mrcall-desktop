---
date: 2026-12-24
kind: execution-plan
status: planned
owner: draft-not-sent worker (worktree `draft-not-sent`, base `hosted-engine-0.1.57.dev87`)
---

# An unsent draft is never stored as a mail we sent — brief and plan

## Brief

Mail sync scans Gmail's All Mail and keeps drafts out with the IMAP search `NOT DRAFT`
(`engine/zylch/tools/email_archive.py:318,321`). Gmail marks a draft there with its own label `\Draft` and does not
set the IMAP flag, so the draft is stored under our address and every reader takes it for our reply. The defect dates
from `da38647b` (2026-08-01), which added All Mail to the sync.

**Accepted when** no unsent draft enters the store; every sent mail does, also when its draft was seen or stored
before; draft rows are out of the readers' way and can be put back; wrongly closed tasks still without an answer are
open again. **Out of scope:** the assignment search (`task_assignment_mail.py:152`), which skips our own senders, and
rows stored before 1 August.

### Evidence (24 December, read-only, seven hosted profiles)

1. **Gmail's drafts pass.** In the six reachable profiles all 334 drafts pass `NOT DRAFT`; 248 are stored. No message
   in Sent carries the draft label. ZwpL refuses the IMAP login; its mailbox was read through Café 124, which syncs it too.
2. **A sent draft is a new message.** Each save and the final send create a new Gmail message with a new UID and
   X-GM-MSGID. The Message-ID changes too: of 4,181 sent mails stored since 1 August, one had been stored before
   sending under the same Message-ID (row `5839bf46`, a scheduled send).
3. **Sent mail is complete today.** Every mail in Sent since 1 December is stored, except one sent after the database copy.
4. **Stored rows.** 3,078 own rows since 1 August are not in Sent. No task or memory link names them.
   - Proven drafts, 1,753: 270 carry the draft label, 17 are drafts in our operation ledger, 1,466 are web saves whose
     recipient, subject and opening were sent under another Message-ID.
   - Not proven, 1,325: a sent mail that a person deleted looks the same. Our ledger calls 24 of them `unconfirmed` sends.

### Harm

Tasks closed as `user_replied` because of such a row, our test mails excluded:

| Profile | Tasks | First and last | Answered later | No answer found | Mail gone from server |
|---|---|---|---|---|---|
| Support | 2 | 7 Aug | 2 | 0 | 0 |
| Café 124 (Gn9I) | 7 | 7 Sep, 20 Oct | 5 | 1 | 1 |
| C06x | 10 | 9 Sep, 3 Dec | 9 | 1 | 0 |
| YZNI | 14 | 17 Sep, 23 Dec | 11 | 2 | 1 |
| x59G, ZwpL | 1 each | 23 Aug, 12 Oct | 2 | 0 | 0 |
| **Total** (HxiZ has none) | **35** | | **29** | **4** | **2** |

- The four are `5b4abf8d`, `814146b4`, `66f40443` and `a8a2d103`. The model closed a fifth, `8b956c5c` (Café 124),
  citing a reply where only a draft-like row exists.
- Four customer mails were marked processed: three were answered later, one is gone from the server.
- **Next in line:** 32 unprocessed customer mails sit under such a row. 16 of them, all on Café 124, have no answer.
  Preparation is paused there; when it resumes, the engine marks them as answered. Two of last night's test drafts, now
  in Trash, cover five of the 16.
- "No answer found" means no later Sent mail in the conversation or to that contact, not that one was needed.

### Readers that take the row for our reply

- **Tasks:** detection and closing (`workers/task_creation_email.py`), "USER REPLY" in the model's history
  (`workers/thread_presenter.py`), sibling threads (`storage.py:1360`), the new-activity gate (`workers/task_gating.py`).
- **Replies:** `emails.needs_reply` (`rpc/reply_queries.py`), the `already_answered` warning
  (`services/person_reply.py`), the reply model's context (`services/operator_reply_context.py`).
- **Lists and style:** inbox, sent and thread lists, search, contact timeline, trainers, the date that sets the sync window.
- **Not misled:** memory extraction skips our mail; assignments read live Sent. No calendar reader was found.

All of them read `emails`, so the repair is at the entrance and in the stored rows, not in each reader.

## Plan

### 1. Exclusion at sync

- **Gmail** (`X-GM-EXT-1` advertised): add `NOT X-GM-LABELS "\\Draft"` to both searches. Run on five profiles with the
  real criteria, it removed exactly the labelled drafts. A refused search is a folder error and holds the cursor.
- **Other servers:** keep `NOT DRAFT`. If the archive folder is `\All`, also skip the Message-IDs of the Drafts folder,
  read after the archive scan; if Drafts cannot be read, the folder fails and its cursor stays. Only tests cover this.
- **Scheduled mail:** do not store our own mail from the archive folder while its date is in the future; it arrives
  through Sent. How Gmail shows one over IMAP is not observed: none exists now.
- **Many saves:** each is a labelled draft, so none is stored.
- **A draft later sent:** its new UID is above the Sent cursor and inside the seven-day window, so either route finds
  it. An excluded draft never enters `existing_ids`, so an equal Message-ID cannot hide the sent mail.

### 2. Rows already stored

A module in the package, `zylch/storage/draft_row_repair.py`, runs as the engine's own user: `preview` (counts, IDs,
digest), `apply DIGEST`, `restore`. `apply` asks the live mailbox again. It never moves a row whose Message-ID is in
Sent, is in Trash without the draft label, or belongs to an `unconfirmed` send. It moves the others only if:

- the row carries the draft label, or our ledger created it as a draft, or its sent twin (same recipient, subject and
  opening) is stored, so the conversation keeps our reply; or
- it is one of 11 unproven rows named here, which would still hide three of the five tasks and five of the 16 mails:
  `dc542b38 5499f91e 8b4c3e35 38212e2f da217246 e490bc28 8ac41c38 487b69b9 24f159c8 d6c43a41 37fd4628`. A mistake
  shows a person one task too many; leaving them can leave a customer without an answer.

After a backup file (mode 600), one short transaction copies the full rows to `quarantined_draft_rows` and deletes them
from `emails`. `restore` puts them back unless their Message-ID is stored again. ZwpL waits for a working login.

### 3. Tasks and marks, without a burst of model calls

- Reopen the five named tasks with `reopen_task_item`, which calls no model, after checking again that no answer was sent.
- Clear no `task_processed_at`: no marked mail is both present and unanswered.
- Normal detection then reads the waiting mails within the daily budget, at most 32 of them.
  **Preparation on Café 124 stays paused until its repair is done.**

### 4. Tests that fail today

`tests/email/fake_imap.py` sets the flag Gmail does not set, so `test_unsent_drafts_are_not_ingested` passes. Teach it
labels without the flag, then test: a labelled draft; three saves; a draft sent under a new and under the same
Message-ID, found by cursor and by date; a refused label search; a non-Gmail `\All` folder; a future-dated own mail; a
detection run where the customer's task stays open. Repair: proven and named rows move, the others stay, a changed
digest refuses, `restore` is exact.

### 5. Order, proof, rollback

1. Tests and code, review, release on all seven engines. HxiZ and YZNI were still on dev16 at 10:20 UTC.
2. After two sync rounds, repeat the comparison: no draft stored since the release, and **every mail in Sent since the
   release stored**.
3. Repair Support and Café 124, then the others; reopen the tasks; repeat the comparison. The repair follows the
   release, or sync would store the drafts again.
4. On a test conversation of ours, a `cs draft-reply` draft leaves the mail in `emails.needs_reply` after a sync.

**Rollback:** previous release, then `restore`. **Documents:** `engine/docs/features/email-archive.md`,
`docs/mailbox-drafts.md`, and the open entry in `engine/docs/harness-backlog.md` that arrives with branch `person-reply`.
