---
date: 2026-12-24
kind: execution-plan
status: active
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
   - Not proven, 1,325: these stay, except six named below. At least 91 were really sent: a stored mail from
     someone else replies to them. None of the proven drafts has such a reply.
     Our ledger calls 24 others `unconfirmed` sends.
5. **The 1,174 rows that the first run leaves**, settled with the whole mailbox (Trash and Spam too), the engine's log
   of the folder each row came from, the other hosted mailboxes and the text of the mails around each row:

   | Profile | Rows | Draft | Sent | Undecided | Conversations that look answered only because of an undecided row |
   |---|---|---|---|---|---|
   | Support (9nXe) | 89 | 16 | 72 | 1 | 1 |
   | Café 124 (Gn9I) | 180 | 101 | 61 | 18 | 1 |
   | C06x | 36 | 35 | 0 | 1 | 0 |
   | YZNI | 319 | 309 | 1 | 9 | 1 (two rows) |
   | x59G | 538 | 537 | 0 | 1 | 0 |
   | HxiZ | 12 | 9 | 0 | 3 | 1 |
   | **Total** | **1,174** | **1,007** | **134** | **33** | **4 (five rows)** |

   - Sent: 130 are addressed only to ourselves (reports, calendar notices), three were received in another hosted
     mailbox, and the log shows that sync read `70455572` from the Sent folder.
   - The other 28 undecided rows hide nobody: with or without them, the same conversations count as answered.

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

- The four are `5b4abf8d`, `814146b4`, `66f40443` and `a8a2d103`. Two of them did get an answer: after the customer's
  mail, colleagues wrote to the contact of `5b4abf8d` and of `66f40443` from their own addresses. The profile received
  copies of those mails, but does not know the addresses as ours.
- Four customer mails were marked processed: three were answered later, one is gone from the server.
- **Next in line:** 31 unprocessed customer mails sit under such a row. 16 of them, all on Café 124, have no answer.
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

### 1. Exclusion at sync — release dev88, this rule and its tests only

- Where the server advertises `X-GM-EXT-1`, the archive search adds `NOT X-GM-LABELS "\\Draft"`. Run on five
  profiles with the real All Mail criteria, it removed exactly the labelled drafts.
- **Sent is never filtered by label.** The engine sends a draft over SMTP with the draft's own Message-ID, so for a
  moment one message can carry both labels. It was sent, and the Sent scan stores it.
- **INBOX is not filtered either.** It holds no drafts, and a label problem must not stop the mailbox.
- If the server refuses the capability question or the label search, the archive folder alone fails: it is reported and
  its cursor stays. INBOX and Sent are stored as usual.
- Other servers keep `NOT DRAFT`, which is right there: their drafts carry the flag.
- **Many saves** are labelled drafts, so none is stored. **A draft later sent** has a new UID above the Sent cursor and
  inside the seven-day window, so either route finds it. An excluded draft never enters `existing_ids`, so an equal
  Message-ID cannot hide the sent mail.
- **Scheduled mail** is stored as before. The one seen, `5839bf46`, carried no draft label, and skipping such mail would
  invite a second answer before it leaves.

### 2. Rows already stored — a separate change, after dev88 and two sync rounds

`engine/scripts/repair_draft_rows.py` is fed to the Python of the installed release, as the engine's own user and with
the engine's own resolver. It needs dev88 for the label question, but no further release and no restart. Commands:
`preview` (counts, IDs, digest), `apply DIGEST`, `restore DIGEST`, `tasks ID…` (check only), `reopen ID…`.
It considers only our own rows stored since 1 August. It **never** moves a row whose Message-ID:

- is in the mailbox without the draft label (All Mail, Sent, Trash);
- is named in `In-Reply-To` or `References` of a stored mail from someone else;
- belongs to a send in our operation ledger, whatever its stage.

It moves the others only if one of these holds:

- **label:** the live mailbox shows the message with the draft label;
- **ledger:** our operation ledger created it as a draft;
- **twin:** the Message-ID has Gmail's web form (`<CA…@mail.gmail.com>`), and a stored mail that is in Sent has the
  same mailbox, recipient, subject and opening, dated from 2 minutes before to 14 days after it;
- **named:** it is `8ac41c38`, `487b69b9`, `24f159c8`, `d6c43a41`, `37fd4628` or `e490bc28`.

`apply` reads the live mailbox again and writes a backup file (mode 600). Inside `BEGIN IMMEDIATE` it recomputes the
digest over the selected rows and refuses if anything changed; then it copies the full rows to
`quarantined_draft_rows` and deletes them from `emails`. `restore` puts them back unless their Message-ID is stored
again. ZwpL waits for a working login.

**Safe while the engine writes.** `BEGIN IMMEDIATE` holds SQLite's single write lock: the engine reads on, and its own
writes wait for the short transaction. `preview` and `tasks` open the database with `query_only`. If a draft is sent
under its own Message-ID in the meantime, the next sync finds it in Sent through the seven-day window and stores it.
A detection run that read a draft row before the move can still close a task, so the tasks are checked last.

**The second run** (`preview --second`, `apply --second DIGEST`) settles the rows that the first one leaves. It has its
own digest and backup, uses the same table and `restore`, and refuses while a row of the first run is still in place.
The three guards hold here too. It moves a row if one of these holds:

- **form:** the Message-ID has Gmail's web form, the message had no text part (the stored text is its converted HTML),
  and none of at least 50 mails really sent from that mailbox begins with the same HTML tag, attribute values aside;
- **series:** it is one of at least five mails with Gmail's web form in one mailbox, each at most 60 seconds after the
  one before, and none of them was sent. A program saved them;
- **version:** a mail in Sent, or one that a guard proves sent, repeats at least 80% of the typed text's three-word
  runs, in the same conversation or to the same outside recipient with the same subject, within the time limits of the
  twin. The row is an earlier version of that mail;
- **named:** it is one of the rows below;
- **undecided:** nothing proves it either way, and without it the last word in the conversation is the other side's. This
  is not a proof, and the row carries `undecided` in the table. It moves because a customer nobody answers costs more
  than a conversation checked twice. The conversation counts as unanswered again, and a person looks at it.

Every other row stays. Absence from the mailbox alone proves nothing: 115 mails that were really sent are missing there
too, two of them stored before August. With the reply or ledger entry that proves them sent hidden from the script, the
first three rules still take none of the 115; 66 of them have Gmail's web form.

Named for the second run, because the script cannot read their evidence:

| Profile | Rows | Evidence |
|---|---|---|
| Gn9I | `695e7d86` `858d2759` `594b0d16` `61c337fd` | the engine's log: stored from All Mail, while a sent mail comes from the Sent or INBOX scan |
| C06x | `919ed484` `3ffb42f8` `929c2dad` `fd0f5897` `bcd71b38` `769a1f8e` `604d799b` `b98c2ecb` `d5fb1ae0` `ad2c693c` `ca3c3b11` | the same |
| YZNI | `f7c0f01d` `071af1a0` `c462d8e5` | the same |
| YZNI | `c1838ea3` `ee44cf83` `40336885` | a mail sent within 2 minutes 5 seconds repeats at least 80% of the words, just under the script's measure |
| Gn9I | `ca7cc021` `2c06a385` `17e53600` | a later row of ours repeats 99% or more of the words, so they are earlier versions of it, whether or not it was sent |
| Support | `ae45b244` `567e39d7` `ccb5e3d4` `e56f2677` | saved by a phone's mail program in a form that no sent mail of the mailbox has; two are repeated by a later mail, one is empty |
| HxiZ | `bd67c332` `71ff8659` | another mail program, in a form that no sent mail of the mailbox has |

`70455572` never moves, because the log shows it in Sent.

### 3. Tasks and marks

- `reopen` checks each named task again: closed as `user_replied`, and after the customer's mail nothing in the Sent
  folder of any mailbox of the profile, in its conversation or to its sender, and nothing in All Mail from someone else
  to that sender. Only then does it call `reopen_task_item`. A colleague's mail gives `written_by_someone_else`.
- **To reopen: `a8a2d103` after the first run, `814146b4` after the second.** The row under `814146b4`, `dc542b38`, is a
  draft by its form, so nothing closes the task again.
- **Not to reopen: `66f40443` and `5b4abf8d`,** which colleagues answered. The row under `5b4abf8d`, `5499f91e`, stays
  undecided: it is in no folder, and its text equals a draft of the engine. A newer task, `d1be7232`, is open for that
  customer.
- `7ffa3c96` and `45ceb908` sit under rows that the second run proves to be drafts, `38212e2f` and `da217246`. After it
  they count as unanswered.
- Of the four conversations behind an undecided row, three contacts were written to later in another conversation. The
  one on Support, row `418d01a7`, was not: a person looks at it.
- **Cost:** a reopening triggers one paid dedup sweep. The paid daily reanalysis runs only where preparation runs.
  The Café 124 operator reads open tasks even under `CS_PAUSE`, so it sees the reopened one.
- Clear no `task_processed_at`: no marked mail is both present and unanswered.
- Normal detection reads the waiting mails within the daily budget, at most 31 of them. **Preparation on Café 124 stays
  paused until its repair is done.**

### 4. Tests

- **Sync, dev88:** `tests/email/fake_imap.py` sets the flag Gmail does not set, so the draft test passes on dev87. Teach
  it `X-GM-EXT-1` and labels without the flag. Cover a labelled draft; three saves; a draft sent under a new and under
  the same Message-ID, found by cursor and by date; a message with both labels; a refused capability question; a
  refused label search; a server without the extension.
- **Repair, on copies:** each proof moves its row; each guard keeps it; a changed digest refuses; `restore` is exact.
- **Second run:** each rule moves its row and stops at each of its limits; the guards hold; it refuses before the first
  run and counts what that run moved; the first run's selection does not change; a colleague's mail stops `reopen`.

### 5. Order, proof, rollback

1. dev88 on all seven engines. HxiZ and YZNI were still on dev16 on 24 December at 10:20 UTC.
2. After two sync rounds, repeat the comparison: no draft stored since the release, and **every mail in Sent since the
   release stored**.
3. First run on Support and Café 124, then on the others; the second run in the same order; reopen the two tasks;
   repeat the comparison.
4. Final proof, only on a conversation between our own addresses. A draft leaves the task open and the mail in
   `emails.needs_reply` after a sync. Then the draft is sent to our own address; after the next sync the sent mail is
   stored and the task closed.

**Rollback:** previous release, then `restore`. **Documents:** `engine/docs/features/email-archive.md`,
`docs/mailbox-drafts.md`, and the open entry in `engine/docs/harness-backlog.md` that arrives with branch `person-reply`.
