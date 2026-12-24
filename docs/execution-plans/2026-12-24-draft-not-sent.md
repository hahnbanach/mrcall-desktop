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
5. **The 1,175 rows that the first run leaves**, settled with the whole mailbox (Trash and Spam too), the engine's log
   of the folder each row came from, the other hosted mailboxes and the text of the mails around each row:

   | Profile | Rows | Draft | Sent | Undecided | Conversations that look answered only because of an undecided row |
   |---|---|---|---|---|---|
   | Support (9nXe) | 89 | 16 | 72 | 1 | 1 |
   | Café 124 (Gn9I) | 180 | 101 | 61 | 18 | 1 |
   | C06x | 36 | 35 | 0 | 1 | 0 |
   | YZNI | 320 | 310 | 1 | 9 | 1 (two rows) |
   | x59G | 538 | 537 | 0 | 1 | 0 |
   | HxiZ | 12 | 9 | 0 | 3 | 1 |
   | **Total** | **1,175** | **1,008** | **134** | **33** | **4 (five rows)** |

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

- The four are `5b4abf8d`, `814146b4`, `66f40443` and `a8a2d103`. Only the last one still waits. After the customer's
  mail, colleagues wrote to the contact of `5b4abf8d` and of `66f40443` from their own addresses. The profile received
  copies of those mails, but does not know the addresses as ours. `814146b4` is an automatic request to sign a document,
  and the signature service wrote on the same day that everybody had signed.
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
- **Sent is never filtered by label.** Every message in that folder was sent, so the scan stores it whatever labels it
  carries. A draft that the engine sends leaves as a new message: `sending_raw` (`services/mailbox_draft_mime.py`)
  gives it the Message-ID of the send operation.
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
the engine's own resolver. It needs dev88 for the label question, but no further release. Commands:
`preview` (counts, IDs, digest), `apply DIGEST`, `restore DIGEST`, `tasks ID…` (check only), `reopen ID…`.
It considers only our own rows stored since 1 August. It **never** moves a row whose Message-ID:

- is in the mailbox without the draft label (All Mail, Sent, Trash);
- is named in `In-Reply-To` or `References` of a stored mail from someone else;
- belongs to a send in our operation ledger, whatever its stage.

It moves the others only if one of these holds:

- **label:** the live mailbox shows the message with the draft label;
- **ledger:** our operation ledger created it as a draft;
- **twin:** the Message-ID has Gmail's web form (`<CA…@mail.gmail.com>`), and a stored mail that is in Sent has the
  same mailbox, recipient, subject, opening and `In-Reply-To`, dated from 2 minutes before to 14 days after it;
- **named:** it is `8ac41c38`, `487b69b9`, `24f159c8`, `d6c43a41`, `37fd4628` or `e490bc28`.

`apply` reads the live mailbox again. The rest is one transaction under `BEGIN IMMEDIATE`: it selects the rows, refuses
if their digest is not the one of the preview, writes a backup file (mode 600), copies the full rows to
`quarantined_draft_rows` and deletes them from `emails`. A run that is killed leaves the database as it was, and the
next one replaces its backup file. `restore` puts the rows back unless their Message-ID is stored again. ZwpL waits for
a working login.

**The engine is stopped for every command,** also for `preview` and `tasks`, unless it runs
`hosted-engine-0.1.57.dev89` or newer (step 4 in section 5). An older one can lose its lock on `zylch.db`. The next
process that closes the database then deletes the log into which the engine writes, even if that process only reads. So
for each stop:

- check from `/proc`, without SQLite, that the log which the engine has open is `zylch.db-wal` on disk: the same inode,
  and not deleted. If it is not, do not stop the engine:
  `docs/known-issues/2026-12-24-engine-loses-database-lock.md` in the parent repository `hb` says what to do. A lost
  lock with an intact log is no reason to wait: a stop loses nothing then;
- stop it at once after the check, with `systemctl stop`, because systemd starts a killed engine again after 3 seconds;
- after the repair, start the engine and check its lock and its log again.

The tasks are checked last, because a detection run that had read a draft row before the move could still close one.

**Backup files** are `draft-rows-<first 16 digits of the digest>.db` in the profile folder. They hold customers' mail,
so they are deleted after the final review of this delivery. `restore` does not need them: it reads
`quarantined_draft_rows`.

**The second run** (`preview --second`, `apply --second DIGEST`) settles the rows that the first one leaves. It has its
own digest and backup, uses the same table and `restore`, and refuses while a row of the first run is still in place.

**The review settled a list of rows and proofs for each profile. A profile is applied only if its preview, made in the
same stop, equals that list or is a subset of it with the same proofs.** With one additional row or one changed proof
the profile waits, whatever the explanation: these mailboxes do lose their copies of sent mails, and a row whose copy has
disappeared since the review is no longer protected by the first guard. A row that only drops out is fine.

The three guards hold here too. The second run moves a row if one of these holds:

- **form:** the Message-ID has Gmail's web form, the message had no text part (the stored text is its converted HTML),
  and none of at least 50 mails really sent from that mailbox begins with the same HTML tag, attribute values aside;
- **series:** it belongs to a batch of at least five mails with Gmail's web form in one mailbox, and not one mail of the
  batch is in the mailbox as sent. That is the proof. The pace, each at most 60 seconds after the one before, only says
  which mails belong to one batch: batches that were really sent are as fast;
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

`70455572` never moves and counts as a sent mail in every rule, because the log shows it in Sent.

### 3. Tasks and marks

- `reopen` checks each named task again: closed as `user_replied`, and after the customer's mail nothing in the Sent
  folder of any mailbox of the profile, in its conversation or to its sender, and nothing in All Mail from someone else
  to that sender. Only then does it call `reopen_task_item`. A colleague's mail gives `written_by_someone_else`.
- **To reopen: `a8a2d103`,** after the first run.
- **Not to reopen: `814146b4`, `66f40443` and `5b4abf8d`,** which the paragraph on the harm explains. The row under
  `814146b4`, `dc542b38`, is a draft by its form and moves in the second run. The row under `5b4abf8d`, `5499f91e`, moves
  as `undecided`: it is in no folder, and its text equals a draft of the engine. A newer task, `d1be7232`, is open for
  that customer.
- The second run uncovered twelve conversations: two on Support, five on Café 124, one on C06x, two on YZNI and two on
  HxiZ. `emails.needs_reply` counts those on Support and Café 124 as unanswered again. All twelve were checked, one by
  one: no customer is waiting there who was not known before.
- Of the four conversations behind an undecided row, three contacts were written to later in another conversation. The
  one on Support, row `418d01a7`, was not. Its whole conversation is gone from the mailbox, also our first answer, which
  certainly left, so the absence of the row says nothing. The operator decides.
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
- **Repair, on copies:** each proof moves its row; each guard keeps it; a changed digest refuses; a run that was killed
  can be repeated; `restore` is exact.
- **Second run:** each rule moves its row and stops at each of its limits; the guards hold; it refuses before the first
  run and counts what that run moved; the first run's selection does not change; a colleague's mail stops `reopen`.

### 5. Order, proof, rollback

1. dev88 on all seven engines: done on 24 December.
2. After two sync rounds, repeat the comparison: no draft stored since the release, and **every mail in Sent since the
   release stored**. Done in the stops of the second run: all 16 mails in Sent since the release are stored, and none of
   the 321 drafts in the six mailboxes was stored since then. Three older rows still carry the draft label: `97fad77c` on
   x59G, `7ba14acc` and `0cd34fa6` on Café 124. Their sender is an address of ours that the profile does not know as its
   own. So the repair does not consider them, and the engine does not take them for our reply.
3. First run on Support and Café 124, then on the others: done on 24 December, 1,750 rows. Reopen `a8a2d103`: done.

   | Profile | Rows | `restore` digest |
   |---|---|---|
   | Support (9nXe) | 11 | `a189d3d6fc0260ef0b2619edc74b2d24451c0cf098871f7d2093b39948a49cf3` |
   | Café 124 (Gn9I) | 154 | `316fcc8818c4aafaa3856d10681f9cfbadec01d0f1f5139ad400232861987467` |
   | C06x | 19 | `81e8d3955b6e33ba1a19e2103514ac3eed6c636434537a6e5120c4e840f0fcdc` |
   | x59G | 224 | `1799b08712df23500b44b1097b65fa68a24b234acf54e7fc2271a863f47ac99f` |
   | YZNI | 1,337 | `a78cb55dc12a319231dce449c650ebfba07586e4733783f6338622efda701369` |
   | HxiZ | 5 | `603c14f94fcad061cc975895ec9f8d035dcbf0d8d12f896c4a6ebabdaf920e37` |

4. **The engine keeps its lock on `zylch.db`:** release `hosted-engine-0.1.57.dev89`, on all seven engines since 18:09
   UTC on 24 December. The first run had shown the defect. To check a conversation's assignment, the engine opened the
   live database outside SQLite, and closing that file dropped its locks (`_archive_binding`,
   `services/task_assignment_sent_index.py`). When another process then closed the database, it deleted the log.
   **Accepted when** all seven engines still hold their lock and their log after such a check and after a read of the
   WhatsApp contacts. HxiZ has read the contacts on dev89, and at 18:10 UTC all seven engines held both. The check of
   an assignment is still to be run: it is part of step 6.
5. Second run: done on 24 December, 1,013 rows, five of them `undecided`. The script ran as reviewed (commit `6cd9c654`);
   after the review only the driver outside the repository changed. In every stop the preview named exactly the rows of
   the settled list with the same proofs, also on HxiZ, where the accepted change to `named` was not needed.

   | Profile | Rows | `restore` digest |
   |---|---|---|
   | Support (9nXe) | 17 | `4c75a602d86ce21ee99acd59769d98be9bbc2c75ccb938b1f4baccd694e45b91` |
   | x59G | 537 | `b93723316d9e03e2129a9efcd9fb7333fa5f38208bdb5dc8ccb97f66d3f68566` |
   | Café 124 (Gn9I) | 102 | `7c60b36b5ae016c1aa0d2501b988920ddd485482f7bd8d27b52a7802eba7c359` |
   | C06x | 35 | `6b108559f6420cdc70b11a845e8eb6a3c51ad5ec146f64057886603721082999` |
   | YZNI | 312 | `8bbc91e343d7637880ed51987511c66125f8f30b7afa20bbbf56c76cb22f1c53` |
   | HxiZ | 10 | `c4ffed806e20bcf96c194e0b23753f755e707374d09919283b58d37527020aec` |

   Each time `quick_check` was clean, no task changed, and the engine started with its lock and its log. The sync rounds
   after it put no moved row back.
6. Final proof, only on a conversation between our own addresses, on the versions that stay in production: cs-kernel
   `v0.78.1` and the engine release with section 6, `hosted-engine-0.1.57.dev91`.
   - The mail to answer has the Outlook format, with the quoted conversation below the new text. `cs draft-reply`
     writes the answer as a draft.
   - With the draft in place and after a sync, `emails.needs_reply` still names the mail, and the task is open.
   - `cs draft-send` sends the draft. The next sync stores the sent mail and closes the task (section 6).
   - Between the sending and that sync, an assignment check of the conversation leaves the engine's lock and log in
     place (step 4).
   - No model reads the task. The hosted engines refuse `tasks.reanalyze`, and `cs catchup` would pay for up to 25 other
     mails.
   - The clone counts the test address among our own, so `cs draft-reply` rightly refuses a mail from it. The commands of
     the proof run with a `SELF_EMAILS` that leaves this address out. No file of the clone changes.

   A first attempt on dev89, from 18:31 to 18:36 UTC on 24 December, wrote the first draft. Its sending failed with
   `database is locked`, and the mail did not leave. A `tasks.list` had left a read open on one of the engine's
   connections, and that connection could no longer write. Commit `8be2bb3a` closes such reads, and the proof waits for
   the release that carries it.

### 6. The task of an answered conversation closes at the next mail sync

The proof of step 6 showed that a sent reply closes no task on Support. The task detection closes the tasks of a
conversation when it reads our reply (`workers/task_creation_email.py`, `user_reply`). It asks no model for that, but it
runs only inside a paid run, and it reads the replies after the conversations that need the model.

- On Support, no reply has closed a task since 28 September. The memory stage uses up the 25 attempts of a run. The
  engine then refuses every conversation for the model, the detection counts each refusal as a failure of the model, and
  after three it stops before the first reply (journal of 17 December, 14:59:38 UTC).
- Where preparation is paused or nobody starts it, nothing closes at all.

**Accepted when** on every profile the first mail sync after our reply closes the task of that conversation, no matter
whether the reply left through the engine or from Gmail; no model call and no person is needed for it, and a pause of
preparation does not stop it; an unsent draft closes nothing; used-up attempts no longer stop the detection.

**Design.** `workers/task_answered.py` holds one rule for two places: the end of `SyncService.sync_emails`, which every
sync goes through, and the paid detection.

- **A mail of ours answers a task** when it goes to somebody else and is later than everything that opened the task: its
  creation, its last reopening, and the last mail of its conversation that comes from the other side or that we wrote
  only to ourselves. Our automatic replies do not count. So a task that a person reopens or writes down after the reply
  stays open, also when an old mail of that conversation arrives later through an added mailbox.
- **A conversation** is every mail joined by a thread ID or by In-Reply-To. The copies of one mail in two mailboxes can
  carry different thread IDs, and a reply names only one of them. An ID stored in the escaped form of September counts as
  the plain one, also in `get_tasks_by_thread`.
- **Every sync judges all open tasks,** with one query for the tasks and one for the mails (0.14 to 0.33 seconds per
  profile). There is no mark of what was looked at before: the next sync repeats a closing that has failed, and a failure
  does not stop the other closings.
- **A conversation waits** while a mailbox that holds a part of it was not read without a failure, because a newer mail
  of the customer can be missing there. A mailbox that never held the conversation does not hold it back. Otherwise one
  mail that can never be fetched would stop the closings of the whole profile.
- The closing goes through `complete_task_item` with the actor `sync.email.user_replied`. Its reason names the reply, so
  that the closings can be found and undone with `tasks.reopen`.
- **The paid detection** applies the decisions of the model first and reads our mails last. A task that the same run has
  made counts from the date of its mail, because the model saw only that thread. A mail of ours that answers nothing (no
  In-Reply-To and no References) also closes the first task of each recipient that is older than the mail. A reply closes
  only tasks of its own conversation, even when that has none.
- The number of closed tasks and a failure are recorded as the event `answered-tasks`. A failure never fails the sync.
- The detection of mail and of WhatsApp goes on after conversations without a decision. All calls are made before the
  first decision is applied, so stopping only threw paid answers away.

**Tests.** From the mailbox to the task, without any LLM client: a draft and one sync leave the task open, the sent reply
and one sync close it, and a task reopened afterwards stays open, also after an old mail from another mailbox. A newer
mail of the customer, our automatic reply, a mail to ourselves and a task made after the reply close nothing. A folder or
a mail that cannot be read holds the closing back until a complete sync, a failed closing is repeated, and the other
tasks still close. `tests/workers/test_task_answered.py` checks the rule itself: the forms of an ID, one mail under two
thread IDs beside an unrelated task of the same customer, and the fallback to the recipient. With refused calls for four
conversations, both detections apply the paid decision, and the mail detection closes the answered conversation.

**First pass:** the first sync closes nine tasks that we answered after they were made (read-only count, 24 December,
21:34 UTC: Support 4, Café 124 3, x59G 1, HxiZ 1). A tenth, on Support, stays open: it was made two days after our reply.

**Not in this release:** `tasks.reanalyze`, which the hosted engines refuse, and a share of the attempts reserved for the
task detection. Both concern the protection of the spending and stand in `engine/docs/harness-backlog.md`.

**Rollback:** previous release, then `restore`. **Documents:** `engine/docs/features/email-archive.md`,
`docs/mailbox-drafts.md`, and the open entry in `engine/docs/harness-backlog.md` that arrives with branch `person-reply`.
