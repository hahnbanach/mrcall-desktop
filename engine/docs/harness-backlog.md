# Harness Backlog

Enforcement gaps, missing tooling, and documentation debt.

## Open

- [ ] **Automatic open-task reanalysis has no persistent consecutive-failure limit (2026-12-31).**
  The activity filter in `zylch/workers/task_gating.py` selects open actionable
  tasks with activity newer than `analyzed_at`. An unusable response in
  `zylch/workers/task_reanalyze.py` leaves that timestamp unchanged.
  `zylch/services/process_pipeline.py` only stops repeated provider overload
  and does not apply the preparation attempt ledger to this path.
  Two tasks can therefore trigger the same roughly 100,000-token requests each
  ten-minute external analysis run. The pattern predates dev96 and continues
  after installation. On 31 December through 11:40 UTC, 163 of 409 logged calls
  exceed 90,000 input tokens, consuming 36.7 of 39.8 million recorded input tokens.
  Of those large calls, 160 end at 2,000 output tokens; the reason for that exact
  limit remains unproved. Input counts include cache tokens. The external
  analysis schedule is suspended; mail sync and reply-driven task closure
  continue while memory extraction and automatic new task creation wait.
  Action: use a bounded persistent reanalysis attempt count per task, preserve
  the true successful-analysis timestamp and keep the open obligation visible
  after failures. Define how relevant new activity or a deliberate request
  re-enables attempts. Review this change independently.

- [ ] **Incomplete mailbox source inventory can fail a scheduled reply before operation creation (2026-12-30).**
  Two draft attempts for the same task fail with `MailboxProviderError: imap_source_inventory_incomplete`.
  The scheduled run exits 1 with no confirmed draft. Source preflight precedes new operation creation. The scheduled reply context calls
  `MailboxDrafts.preflight`, then `mailbox_draft_send.answered`, which calls
  `IMAPMailbox.conversation`. The Gmail All Mail lookup requires exactly one exact source
  Message-ID match and a consistent thread inventory. Zero matches, multiple matches or
  inconsistent thread inventory raise the same provider error. The retained failure
  record does not identify which condition occurs. Dev96 retains this path.
  A person's reply takes a separate path.
  The reviewed dev97 source distinguishes proven absence with the negotiated
  `scheduled_missing_source_hold: 1` capability and `missing_source_hold_version: 1`
  on scheduled draft requests. A complete, stable provider observation through
  connection closure must establish the exact missing Message-ID. The result
  `mailbox_source_missing` binds the request, root and source with
  `effect_certainty: not-dispatched`. Incomplete or contradictory observations
  retain the existing failure and a finite, content-free diagnostic cause.
  An admitted hold preserves the original operation and reservation identities.
  A pre-admission hold creates no operation, and exact-key recovery of an absent
  admission returns `reply_operation_not_found`. A later attempt needs fresh
  source evidence. The isolated package matrix verifies continuation with kernel
  v0.82.0, including rollback recovery, with no duplicate draft or send.
  Action: release and verify the paired packages on the real hosted provider
  routes. Independently verify the original key's recovery-only disposition and
  corroborate it with complete Drafts and primary Sent inventories. On natural ticks
  of both operator clones, require the exact source mailbox and missing Message-ID,
  a named hold with definite zero mailbox effect and continued progress on
  independent eligible work when the missing-source case is selected. The original
  task must remain open. Verify preservation of the four-place workset, roster
  and protective holds, with no duplicate draft or operator send. The first
  natural missing-source observation on a real provider must validate the
  recognizer. Synthetic IMAP and Gmail observations leave this unverified.
  Keep this item open until live acceptance and independent review are complete.
  This differs from a failure to resolve the root of a stored task.

- [ ] **Hosted engine shutdown can exceed the service stop timeout (reported 2026-12-24).** Systemd then kills the process.
  `zylch/cli/main.py` catches KeyboardInterrupt but has no SIGTERM-driven cancellation.
  `zylch/rpc/server_ws.py` awaits cancelled background jobs without a deadline. The runtime cause remains unverified.
  Action: wire SIGTERM to bounded graceful shutdown and verify that an isolated daemon exits within the timeout with work in flight.

- [ ] **A provider refusal of one mail can pause analysis of the whole account for an hour.**
  `zylch/llm/client.py` classifies the refusal and `zylch/services/preparation.py` sets an account-wide pause.
  `zylch/services/process_pipeline.py` observes it. The item's failure count stays unchanged, so repeated refusals can repeat the pause.
  Action: suspend items with permanent individual refusals while retaining the account pause for credential, credit or rate-limit refusals.

- [ ] **Draft form recognition cannot use evidence from another mailbox (discovered 2026-12-24).**
  `scripts/repair_draft_rows.py` compares each remaining draft candidate with sent forms and at least 50 proven sent mails
  of its own mailbox. A mailbox with little sent history yields no form verdict.
  Action: validate comparable forms and sent-mail samples across the profile's mailboxes. Keep ambiguous rows for review.

- [ ] **Drafts saved by hand in additional mailboxes are absent from the draft inventory and a person's reply check (discovered 2026-12-24).**
  `zylch/rpc/draft_queries.py` lists primary drafts before filtering. `zylch/services/person_reply.py` also reads the primary's drafts
  when the selected mail is elsewhere. Action: read drafts from each relevant active mailbox, identify their mailbox and preserve
  that binding for named draft actions.

- [ ] **A person's reply can omit distinct correspondence under the same Message-ID and sender (accepted limit of dev91).**
  `zylch/services/person_request.py` groups such rows without comparing their content. The selected row still supplies the exact
  reply source. `zylch/services/person_reply_context.py` orders correspondence by stored dates without checking provider dates.
  Action: retain differing correspondence under the same identity and verify ordering against provider dates when stored dates are suspect.

- [ ] **No mail on Support has become a task since 21 November (discovered 2026-12-24).** The memory stage runs first and
  uses up the 25 attempts of a run (`PREPARATION_BATCH_SIZE`), so the task detection gets none while more than 25 mails
  wait for the memory. On 24 December 927 mails waited for the memory and 1,064 for the detection; the run of 17 December
  spent 25 attempts and USD 1.38, all on the memory. A share of the attempts reserved for the detection would end it. It
  touches the protection of the spending, so it needs its own plan and review.
- [ ] **`tasks.reanalyze` is always refused in the hosted engines (discovered 2026-12-24).** Since 11 September
  `check_dispatch` in `zylch/services/preparation.py` allows paid `task.` calls only inside a preparation run, and this RPC
  opens none, unlike `tasks.dedup_now` with its `@bounded_operation`. The answer is "Use bounded preparation to run paid
  analysis or maintenance."; the analysis after `tasks.solve` calls the same function. Same reason for a review of its own.
- [ ] **The warnings on unreadable sources of a task cannot be read in the journal (discovered 2026-12-24).** The lines
  `[assignment-mail]` and `[task-roots]` appear there only as `[finance] … event=processing`, without the ID.
- [ ] **The closing of answered tasks has gaps (discovered 2026-12-24).** They concern `zylch/workers/task_answered.py`:
  - A task never closes by itself when the mail it was made from is no longer stored, although its thread is known. On
    25 December that holds for 7 of the 17 open mail tasks on one mailbox and for 1 of 18 on the other. Two more on the
    first mailbox, answered in October, were closed by hand that day.
  - A reply that leaves while the analysis is making the task is older than the task, so that task stays open.
  - A mail that the server never hands over holds back the closings of all conversations in its mailbox. Nothing gives
    up on such a mail.
  - The Desktop app shows a closing only after its next refresh (`app/src/renderer/src/views/Update.tsx`).
  - Unusable dates, missing stored source rows and failed mailbox syncs leave answered tasks open. The step
    after sync excludes rows of switched-off mailboxes. It also holds conversations with different senders
    under one Message-ID, including conflicts in switched-off mailboxes. See `zylch/workers/task_answered.py`.
    Retrieve missing evidence and validate dates from the provider. Define a closure rule for unavailable
    mailboxes before retrying.
- [ ] **An engine error after a request can be reported as a wrong answer.** Discovered: 2026-12-24.
  In a subscription analysis run, a `ValueError` raised by the engine's own code
  while it extracts memory, after the agent was asked, counts as `format`.
  Impact: a defect in the engine can stop the batch and name the agent as its cause.

- [ ] **A `deadline` stop code stands while the job waits for a login renewal.** Discovered: 2026-12-24.
  Only an accepted `external_start` or an answer of the right form clears it.
  Impact: the status keeps naming a passed deadline when the job is alive and
  waits for its login.

- [ ] **A mail over the model's context window is tried three times before it is suspended.** Discovered: 2026-12-24.
  `ContextBoundExceeded` counts one failure per run (`zylch/services/preparation.py`), though the same mail cannot fit
  on a later try. Recommendation: suspend it at the first refusal, and clear that when the model changes.

- [ ] **A memory join reads one owner's analysis start date for all owners.** Discovered: 2026-12-24.
  `zylch/memory/join.py` `_unprocessed` takes the first start date among the profile's current owners, sorted, and
  applies it to every owner's mail. Recommendation: apply each owner's own date to that owner's rows.

- [ ] **The engine does not notice that the log it has open is gone (discovered 2026-12-24).**
  - Wanted: at each sync round the engine checks that the `-wal` file it holds open for
    each of its databases still exists on disk under the same inode. If it does not, the
    engine ends at once without an ordinary close, so that no checkpoint writes old pages
    into the good database. The service then starts again on the good file, and the
    operator is told.
  - It is a second line of defence for the rule that a live database is never opened as a
    plain file ([ARCHITECTURE.md](ARCHITECTURE.md)).

- [ ] **A failed write of a mailbox's sync time leaves no cause in the journal (discovered 2026-12-24).**
  - After each mail sync `record_sync_result` in `zylch/email/mailboxes.py` writes
    `last_sync_at`. On 24 December at 17:49:20 UTC this write failed once on Support
    (`9nXe…`). The mail of that sync was stored, and the next sync wrote the time ten
    minutes later.
  - The likely cause is a read that stayed open on a pooled connection, which
    `zylch/storage/sqlite_engine.py` prevents ([ARCHITECTURE.md](ARCHITECTURE.md)). A
    `tasks.list` had run 24 seconds earlier, and SQLite refused the write within 3 ms, as
    it does over such a connection. From 18:36 UTC the same engine was in that state for
    ten minutes, and the open query was found in the running process.
  - The journal does not name the cause because mail sync runs in the private scope of
    `zylch/qonto/logging.py`. That scope replaces every message by
    `[finance] logger=… level=… event=processing` and removes the exception.
  - Action: pass the exception to the logger, and let the scope keep its class and SQLite's
    error name (`sqlite_errorname`), which hold no customer data.

- [ ] **Deleting an account's memory can fail when another engine writes at that moment (discovered 2026-12-24).**
  - `delete_all_blobs` in `zylch/memory/blob_storage.py` reads the ids and then deletes the
    rows, in a session of the company store that does not take the store's write lock first.
    When another engine of the same company writes between the two steps, SQLite refuses the
    deletion at once with `database is locked`, and nothing is deleted.
  - Action: take the lock as the first statement (`take_write_lock` in
    `zylch/memory/store.py`), as `company_transaction(write=True)` in
    `zylch/memory/mnemonic/session.py` does.

- [ ] **The repair of the lost database lock leaves five points open (discovered 2026-12-24).**
  The rule behind them is in [ARCHITECTURE.md](ARCHITECTURE.md): no process that has a
  database open may open and close the same file by hand.
  - `_connection` in `zylch/operator_mcp/broker_store.py` opens the store of the grants with
    `os.open` and closes that descriptor after the SQLite connection. Any other connection
    of the same process to that store then loses its locks. Take the owner and mode with
    `os.stat`, and let SQLite alone open the file.
  - `refuse_live_database` in `zylch/utils/safe_paths.py` recognises a database by its real
    path and its name. A hard link, or a database under another name, passes. Compare device
    and inode with the databases that the engine has open.
  - `whatsapp.connect` calls `sync_lid_contacts` directly in the event loop
    (`zylch/rpc/whatsapp_actions.py`). That call waits for a child process, for up to 60
    seconds, and the engine answers nobody meanwhile. `whatsapp.sync` runs the same step in
    an executor; do the same here.
  - `snapshot` in `zylch/whatsapp/session_db.py` starts the child process also when
    `whatsapp.db` does not exist. Check that first and skip the child.
  - A packaged Desktop starts that child as `--read-whatsapp-session`
    (`zylch/cli/main.py`). No packaged build has run it yet: open the WhatsApp contacts in
    one before the next Desktop release.

- [ ] **`tasks.list` with completed tasks fails on a mailbox with many tasks (discovered 2026-12-24).**
  - `enrich` in `zylch/services/task_source_roots.py` finds the conversation of every task
    that comes from mail. It has 10 seconds for the whole list, and it also refuses more than
    200 tasks or 1,000 source mails. Past any of these limits the whole call fails with
    -32060 "Task source authority is unavailable", which does not name the cause.
  - Measured on 24 December on `dev88`. One mailbox: 140 tasks take 10.1 seconds, and 150 are
    refused. The other: 100 tasks take 8.5 seconds, and 120 are refused. That is 70 to 85 ms
    per task. The default limit of the method is 200, so both mailboxes fail with it.
  - Impact: the Desktop's Tasks view shows an error under the filter for closed tasks, open
    conversations do not get back their link to a closed task, and `cs tasks --all` fails
    unless `--limit` is about 100. Lists of open tasks work: 49 on the first mailbox, 21 on the second.
  - Where the time goes: for each conversation `component` in
    `zylch/services/task_assignment_mail.py` runs twice, once directly and once in
    `authority`. Each run searches `references` for a substring in all stored mail.
  - Action: read the mail identities once and resolve all tasks of the list from them. When
    the time runs out, return the remaining tasks as `unresolved`, as the method already
    does for a task whose source is incomplete.

- [ ] **Mail that somebody puts in the mailbox's trash is still analysed (discovered 2026-12-24).**
  - The store does not know that such a mail is in the trash or gone. The sync only adds
    mail, so what is trashed after it was stored gets its paid calls as usual, and can
    become a memory or a task.
  - `deleted_at` does not say it. Only "Delete (local)" in the app's Email tab sets it
    (`emails.delete`): it hides the conversation from the app's lists, and the mail stays
    in the mailbox. On the seven hosted profiles 17 rows have it, the newest from June
    2026, and none of them waits for an analysis. The selection of mail
    (`unprocessed_email_filters` in `zylch/storage/storage.py`) ignores the column, so a
    conversation hidden before its analysis is analysed too.
  - Mail that was archived in the app has a column of its own, `archived_at`. Mail that
    was filed, archived or moved in the mailbox has no mark. All of it must still be
    analysed.
  - Action: leave out only mail whose copy the mailbox holds in the trash, or no longer
    holds. The engine has to ask the mailbox for this before it analyses a mail.
  - Our own answers stay in the selection for tasks, also in a trashed or hidden
    conversation: they close its task (`detect.email.user_replied`).
  - The counts must follow the same rule, or an alert counts mail that nobody will
    analyse. None of them uses that selection today: the plain count in
    `zylch/rpc/preparation.py` (`pending`, `channels`), `_pending_email_counts` in
    `zylch/rpc/methods.py` and, from release dev90, `pending_mail` in
    `zylch/storage/storage.py` (`pending_new`, `pending_backlog` and `oldest_new_waiting`
    in `preparation.status`). `suspended`, `retry_waiting` and `failed_items` come from
    `preparation_attempts`, which knows nothing about the mail itself.

- [ ] **Stored rows of ours that no mailbox holds still count as our replies (discovered 2026-12-24).**
  - In All Mail, Gmail marks an unsent draft with the label `\Draft` and without the
    IMAP flag. Before `hosted-engine-0.1.57.dev88` mail sync tested only the flag and
    stored such drafts as mail our side sent. It now
    [excludes the label](features/email-archive.md#key-features).
  - On the six profiles whose mailbox answers, 2,763 stored rows are in
    `quarantined_draft_rows` of the same database and no longer in `emails`. 2,758 of them
    are drafts. Nothing settles the other five, which alone made a conversation look
    answered. `restore DIGEST` of `scripts/repair_draft_rows.py` puts them back, with the
    digests in the [plan](../../docs/execution-plans/2026-12-24-draft-not-sent.md).
  - Still in `emails`: 162 rows of ours stored since 1 August that are in none of All
    Mail, Sent and Trash. By the evidence in the plan 134 of them were sent, and 28 cannot
    be told apart. With or without those 28 the same conversations count as answered.
  - Not repaired: `ZwpL…`, because its mailbox refuses the login; and drafts written under
    an address of ours that the profile does not know as its own. Three of these carry the
    draft label today: one on a company mailbox and two on the production mailbox. The engine
    takes them for mail from someone else. They close no task, but
    `emails.needs_reply` judges the draft instead of the customer's mail before it.
  - The Desktop app up to `v0.1.58` still stores unsent drafts. Its next release brings the
    rule for new mail, but the rows already stored on a user's computer stay in `emails`:
    the repair script is not part of the app.
  - Impact: when such a row is newer than the customer's mail,
    `zylch/workers/task_answered.py` takes it for our reply and completes the open tasks
    of the conversation that are older than the row. The task detection also marks the
    mails of the thread as processed, and `unprocessed_email_filters` in
    `zylch/storage/storage.py` never offers them again.
  - Smaller effects: the warning `already_answered` of a person's reply can be false, and
    does not refuse it; `emails.needs_reply` can take the row for an earlier answer of
    ours; the reply model reads the row as an outbound mail; the writing-style trainer
    (`zylch/agents/trainers/emailer.py`) can learn from unsent text.
  - Not affected: `cs unanswered`, the answered check of a scheduled reply and the
    evidence behind an assignment read the live Sent folder. Memory extraction
    skips our own mail.
  - Action: before the step after sync closes a task on a stored reply, confirm that the mailbox
    holds that Message-ID as mail. Repair `ZwpL…` when its mailbox accepts the login, and
    the three drafts once the engine knows their sender address (next entry).
  - Diagnosis, read-only: `repair_draft_rows.py preview --second` lists the rows that
    would move and counts the others as `not_proven`. `tasks ID` says whether a closed task
    was answered since. The head of the script shows how to run it on a hosted profile.

- [ ] **Colleague answers need task-closure and memory treatment (discovered 2026-12-24).**
  - Dev96 excludes configured colleague senders from `emails.needs_reply` and
    scheduled inbound coverage. Kernel v0.81.0 recognises provider-confirmed
    answers to the latest customer mail on the exact root. Scheduled mailbox
    preflight and the final effect check enforce that coverage
    ([identity](features/mailboxes.md#identity-who-the-user-is)). The first roster-enabled
    discovery recognises one colleague answer and leaves later customer mail open.
  - The sync-driven task closure still uses the user's address set and stored
    mail (`zylch/workers/task_answered.py`). A colleague outside that set can
    answer a customer without closing the associated task.
  - The roster grants no sending identity. `EMAIL_ALIASES` is excluded from
    verified reply-need identity. Adding a colleague as an alias also causes
    the memory worker to mark that sender's mail processed without extracting
    its content (`zylch/workers/memory.py`). The separate colleague roster
    does not implement a dedicated memory treatment for such correspondence.
  - Action: establish verified colleague-answer task closure and preserve the
    knowledge in colleague correspondence. Verify the cases independently of
    the scheduled reply coverage acceptance.

- [ ] **The engine releases install a kernel package that matches no commit (discovered 2026-12-23).**
  - Their `cs_kernel 0.51.0` is a local build. Its `cs/operator_read.py`, which
    the operator MCP imports, differs from every committed version: kernel
    `main` and commit `3e393c4`, which CI installs, hold a later one that also
    bounds mail snippets. No kernel tag contains the module, and a new engine
    release copies the installed package byte for byte.
  - `cs/operator_import.py` is missing from the installed package and present at
    `3e393c4`, so the import in `zylch/services/operator_rule_proposals.py`
    fails on an installed engine and works in CI.
  - Action: tag a kernel that contains both modules, install that tag in the
    engine releases and in `.github/workflows/reply-generation.yml`, and run the
    operator MCP suites against it before a deployment.

- [ ] **Two certified envelopes of the production mailbox are stored without their original (discovered 2026-12-23).**
  - They were synchronized before `email/pec.py` unwrapped envelopes: the sender
    is the provider and there are no `pec_markers`. A reply to them is refused
    with `certified_original_unavailable`.
  - Action: read those two messages again from the server and store them
    unwrapped. No existing path repairs a row that is already stored.

- [ ] **One draft can still slow or stop the readers of whole drafts (discovered 2026-12-24).**
  - `drafts.list`, `MailboxDrafts.preflight` (scheduled replies) and `create`
    without the person's lookup go through `MailboxDrafts.list`, which transfers
    every body and presents each draft strictly. One draft of 24.5 MB makes each
    list take 40 seconds, and one malformed draft fails the whole list. A person's
    reply uses `draft_headers` and is not affected.
  - On a server without Gmail's identifiers, moving a draft without a readable
    Message-ID to Trash ends as `imap_trash_identity_unavailable` after the move.
  - Action: let these readers find a draft by headers and transfer only the
    bodies they show, and use COPYUID as the Trash identity where Gmail's is missing.

- [ ] **A paid call was refused with "budget ledger is unavailable" and the cause is unknown (discovered 2026-12-24).**
  - Seen once: Support, 05:36:56 UTC, 41 seconds after its start on `dev84`, in the
    classification behind `emails.needs_reply`. `dev84` logged no cause. The refusal
    came in the same second as the request, so the call did not wait for a lock.
  - Later releases log `[budget] ledger transaction failed error=… sqlite=…`
    (`zylch/llm/budget.py`), and no such line had appeared on either operator mailbox
    production by 09:36 UTC that day.
  - Lead, not verified: the connect hook in `zylch/storage/database.py` sets
    `journal_mode=WAL` before `busy_timeout`.
  - Action: when the line appears, read its SQLite code first. Then reproduce the
    code with several connections opened at start, and repair what it names.

- [ ] **A person's reply without a text can leave its operation open (discovered 2026-12-24):** `_Reply.without_text` in `zylch/services/person_reply.py` skips `stop` when `note` fails; close the operation also then.
- [ ] **A paid request that the operation does not allow is shown as `budget_reached` (discovered 2026-12-24):** the refusal `one_paid_dispatch_per_operation` is reported like an exhausted budget; give it its own cause.
- [ ] **Parts of Desktop still read a conversation stored under two forms of its ID as two (discovered 2026-12-24):**
  `Storage.get_thread_emails` reads identifiers in legacy keys and threading headers. The thread lists, search,
  pin, read, archive, delete, `thread_presenter` and `task_gating` compare `Email.thread_id` as stored.
  Use the shared reader there too, so that a list and the actions on its entries agree.
- [ ] **Mail stored before `dev92` with a MIME-encoded `References` lies in a conversation of its own (discovered 2026-12-24):**
  `dev92` decodes the header when it reads a mail. Rows stored earlier keep the first encoded word as their thread ID.
  The lists show such a mail apart from its conversation, and a scheduled reply to it ends with "Exact RFC thread root
  Message-ID required". A person's reply takes the root from the mail's own headers and works. 4 rows of the Support
  store have this form. Thread lists and scheduled admission still need to read these stored keys.
- [ ] **`tests/server/test_qonto_egress_policy.py` errors at setup under pytest (discovered 2026-10-09).**
  - The root `tests/conftest.py` has an autouse `cleanup_test_data` fixture
    that requests `storage`, whose setup reads `settings.supabase_url`:
    `AttributeError: 'Settings' object has no attribute 'supabase_url'`.
    Every other directory with test files overrides that fixture in its own
    conftest; `tests/server` has none. Both tests of the file pass under
    `python -m unittest`. The same error occurs at `434f325`.
  - Action: give `tests/server` the same overriding conftest, or remove the
    `storage` and `cleanup_test_data` fixtures from the root conftest.

- [ ] **No cold-import smoke for the daemon's load chain (discovered 2026-06-16).**
  - `tools/factory.py` carried `from .sms_tools import SendSMSTool` while
    `sms_tools.py` was untracked/deleted — a broken import on `main` that only
    surfaced when a deploy's `git clean` removed the stray copy, then
    crash-looped **all 6 prod daemons** (`ModuleNotFoundError` at `serve`
    startup). Nothing in CI imports the `serve` chain (`rpc.server_ws` →
    `rpc.methods` → `tools.factory` → …), so a missing/renamed module sails to
    prod.
  - Action: a CI step that runs `python -c "import zylch.rpc.server_ws,
    zylch.rpc.methods, zylch.tools.factory, zylch.services.solve_tools"` (cold
    import) on every push; pairs with the existing "no CI for engine
    lint/pytest" gap. A `git ls-files`-vs-imports check would also catch
    importing an untracked module.

- [ ] **No test for the secret-redactor `rpc/dispatch._redact_params` (discovered 2026-06-05).**
  - It masks `id_token` / `api_key` / etc. out of the DEBUG `[rpc] method=…
    params=…` line (stderr → renderer narration → Anthropic request logs). A
    regression here silently re-opens the Firebase-JWT leak the operator caught, and
    `_SECRET_PARAM_KEYS_*` must be kept in sync by hand whenever a new RPC takes
    a secret param. No unit test asserts the mask.
  - Worse: this very fix sat **uncommitted in the worktree for the whole
    session** (HEAD's `dispatch.py` still logged `params={params}` raw); it only
    landed on `main` in `2657b873` (2026-06-05). A dirty-tree gate before a
    "done" claim — and CI on the FULL suite — would each have caught it.
  - Action: add `tests/rpc/test_redact.py` (mask each per-method + global secret
    key; pass innocent fields through); add a pre-claim `git status` check.

- [ ] **`humanize_error` only wired into `update.run` (discovered 2026-05-26).**
  - The `services/error_messages.humanize_error` classifier (added on
    `feat/session-may-26`) is currently consumed only by
    `rpc/methods.update_run`. Other RPC handlers that hit the network
    still raise raw `httpx`/`imaplib` errors and the dispatcher logs
    the full traceback: `rpc/account.py:account_balance` (the
    "DNS flaky" case an operator encountered on a hotspot), `rpc/email_actions.py`
    test-connection, chat tools, solve tools. The classifier already
    walks `__cause__` so the wrapped `httpx.ConnectError` →
    `socket.gaierror` chain classifies as `dns` — just needs each
    handler to `try/except` and humanise.
  - Action: catch at each transport-touching RPC handler, call
    `humanize_error(exc, stage=<name>)`, and return a clean
    `{error: {...}}` envelope (or log + raise with the humanised
    title) so the renderer/log stop showing the full traceback.

- [ ] **Behavioral_rule routing guard depends on the model declaring `entry_type` (discovered 2026-05-26).**
  - `update_memory` blocks `entry_type="behavioral_rule"` writes onto
    a `user:` contact blob (the structural guard added on
    `feat/session-may-26`), but the gate only fires when the model
    sets `entry_type`. A misbehaving model that omits the field can
    still pollute a contact blob with a behavioral rule. The approval
    card on `update_memory` is the human backstop (it already let
    the operator decline an inappropriate contact-blob write).
  - Action options: (a) require `entry_type` (reject calls without
    it); (b) add an LLM content-classification step on contact-targeted
    update_memory calls (heavier, but airtight); (c) accept the
    residual risk and rely on the approval card. Deferred — current
    prompt routing + approval gate are an acceptable defence in depth.

- [ ] **`sandbox_service` dangling import (discovered 2026-05-20).**
  - `engine/zylch/services/command_handlers.py:171` and
    `engine/zylch/services/chat_service.py:399` do
    `from zylch.services.sandbox_service import …`, but that module does
    not exist (absent on `main` too — the sandbox feature was dismantled,
    leaving the imports). They're lazy local imports inside command
    branches, so there's no boot/import error; the branch crashes at
    runtime if reached. `SessionState.sandbox_mode` is a related orphan
    field. Cleanup: remove the dead `/sandbox` branch + the import + the
    field. Low-risk, low-urgency (the branch is unlikely to be hit).
  - A grep gate for `from zylch.services.<x> import` where `<x>` has no
    matching module would catch this class of dangling lazy import.

- [ ] **faster-whisper packaging unverified in a packaged build + no test for the live WhatsApp download/revoke paths (2026-05-20/22).**
  - The WA voice-note transcription feature pulls `faster-whisper` →
    ctranslate2 + av (PyAV, which bundles ffmpeg libs). `engine/zylch.spec`
    now ships `collect_all` hooks for both, but this is **unverified in a
    packaged DMG/EXE** — only dev-verified. Needs a `v*` CI smoke build.
    Installer grows ~50–100 MB (the `small` model itself downloads at
    runtime like fastembed, not bundled).
  - No automated test exercises the **live neonize `download_any`** path
    (downloading real voice-note bytes from a connected WhatsApp session).
    The on-device STT pass is tested against real ogg/opus, but the
    download step is only covered by the confirmed signature
    `download_any(message, path=None) -> Optional[bytes]`, not an end-to-end run.
  - Same gap for the **revoke** (delete-for-everyone) path and the
    **archived-chat** filter: covered by unit tests with synthetic
    events / temp session DBs, but the live round-trip (delete or archive
    a real chat on the phone → confirm the engine reacts) is unverified.
  - See [`execution-plans/whatsapp-voice-transcription.md`](execution-plans/whatsapp-voice-transcription.md).

- [ ] **`tests/storage/test_data_backfills.py::test_init_db_invokes_channel_backfill_when_thread_id_backfill_is_noop` broken at HEAD (2026-05-12).**
  - Setup fails with `sqlite3.IntegrityError: NOT NULL constraint failed: task_items.pinned` when the fixture inserts a synthetic task row that omits the `pinned` column. The schema gained a `NOT NULL` on `pinned` (probably with a column-add migration that lacked a default) some time after this test was written; the test fixture never got updated.
  - Pre-existing on `c5c1922d` (HEAD before the whatsapp-pipeline-parity Phase 2 landing). Confirmed via `git stash; pytest …`.
  - The sibling test in the same file (`test_apply_data_backfills_calls_every_step`) is green, so the dispatcher-orchestration regression check still runs — only the integrity check via a real init_db is broken.
  - Fix: add `pinned=0` to the test INSERT, OR change the model to have `default=False`. Latter is the cleaner fix because production callers that insert via the ORM rely on the default being false; bare-SQL callers in tests are the exception.

- [ ] **`_normalise_phone` doesn't split on `/`-separated phones (Phase 1a era, surfaced during Phase 2 live verification).**
  - Observed in live data: a blob `#IDENTIFIERS` block containing `Phone: <number A> / <number B>` is parsed as a single value. `_normalise_phone` strips spaces/dots/dashes/parens/slashes BUT does not treat ` / ` as a value separator, so the two phones get concatenated into one value, indexed in `person_identifiers` as `kind='phone'`. False-match risk if any unrelated entity has this concatenation as a substring.
  - `_parse_identifiers_block` splits multi-value lines on `,` only. Add ` / ` (slash with whitespace) as an additional split delimiter; bare `/` mid-number must stay valid (e.g. `+39/02-…` formatting). 14 such rows visible on the gmail profile before the Phase 2 cleanup; after the cleanup the count reverts to whatever the cosine-fallback / future re-extractions produce.

- [ ] **`LID:` kind never indexed on profiles that haven't retrained the memory agent.**
  - Phase 2b added the `memory_message` storage key + channel-aware META_PROMPT that explicitly instructs the LLM to emit `LID:` lines for WhatsApp messages. The worker reads `memory_message` first and falls back to legacy `memory_email` (`engine/zylch/workers/memory.py:_get_extraction_prompt`), so an existing profile keeps booting fine — but the legacy prompt has no `LID:` instruction, so `person_identifiers.kind='lid'` rows never get written.
  - Cross-channel match works anyway via `Phone:` (resolved from `whatsapp_contacts`), so this is a *future-proofing* gap, not a current functional break. The gap closes either when the user retrains (`/agent memory train email` or the Settings → Maintenance button if one ever exists) or when a future schema-change migration force-invalidates the legacy key.
  - Recommendation: add a one-shot auto-retrain prompt on startup if `get_agent_prompt('memory_message')` is None but `get_agent_prompt('memory_email')` is not None, OR document the "retrain after upgrade" step in a release-notes file users can read.

- [ ] **`tests/workers/test_task_worker_bugs.py` DELETED 2026-06-04 — coverage gap.** The whole file (14 cases) was removed: broken since 2026-05-04 and the mocks were unsalvageable without a rewrite (detail below). Consequence: the invariants it guarded — `_is_user_email` exact-match (no same-domain-colleague false-positive), user-reply-closes-task across single/multi/CC recipients, `get_tasks(refresh=True)` doesn't delete tasks — are now **untested**. Re-add against the current API (plural `get_tasks_by_contact`, lazy `LLMClient`/`EmbeddingEngine`/`HybridSearchEngine`, dedup'd `existing_tasks_all`) if the task-worker area churns. Historical drift detail:
  - Already broken by the 2026-05-04 transport refactor (mocks removed
    `LLMClient` attribute on `task_creation`).
  - Fase 1.1 (`3473348`) widened the gap further — `_collect` now calls
    `get_tasks_by_contact` (plural) instead of `get_task_by_contact`
    (singular). 8 mock setups in this test file still stub the singular.
    Even if the LLMClient mock is restored, contact-task assertions
    will not match the new shape until they're rewritten against the
    plural API and the new dedup'd `existing_tasks_all`.
  - Fase 1.5 (`89c9398`) and Fase 1.3 (`d2aca2a`) further changed the
    shape of `existing_task_context` (notification-class threshold,
    calendar create→update conversion). Any mock relying on the
    old skip-or-include rule will mis-assert.
  - Recommended: rewrite this file as a harness pass, against a real
    Storage backend (in-memory SQLite is fine) instead of MagicMock —
    the LLMClient is the only piece worth mocking.

- [ ] **A record dropped by a wrong merge cannot be brought back (discovered 2026-12-24):** its text is retained as
  a `consolidate` version, but `memory.restore_version` needs a live record. Let it recreate the record under its
  old ID.
- [ ] **No method lists what a run wrote (discovered 2026-12-24):** a person reconstructs it from the run's times,
  the closed tasks and the retained versions. A read method that lists a run's closed tasks, rewrites and merges
  would answer it.

## Resolved

- [x] **Conversation lookup without indexes and header identity errors (dev93).**
  Owner-and-identifier indexes and partial indexes for legacy header forms are
  installed by `ensure_email_lookup_indexes` in `zylch/storage/database.py`.
  Person reply targeting uses Reply-To and reports recipients and warnings.
  The Sent evidence reader recognizes HTML-escaped threading headers, and
  `read_identifiers` ignores surrounding comments. Individual unreadable draft headers
  become a warning on a new person reply.
- [x] **A short header lookup deadline persists on the connection (dev94).**
  `provider_deadline` restores the outer socket budget and discards an interrupted
  connection. Drafts are read up to three times on fresh connections; a new person
  reply can proceed with an inventory warning while replacement, recovery and scheduled
  paths still require readable Drafts. A temporary proven APPEND rejection is
  retried within the same receipt. A controlled live probe has 80 of 80 good reads
  compared with 76 of 80 on dev93.

- [x] `tools/factory.py` exceeds 500-line limit → split into 6 modules (2026-04-01)
- [x] `SupabaseStorage` misleading name → renamed to `Storage` (2026-04-01)
- [x] `ScheduledJob` and `ThreadAnalysis` unused models → removed in SQLite migration (2026-04-01)
- [x] `integration_providers` SQL migrations redundant → removed with Alembic (2026-04-01)
- [x] ONNX_WEIGHTS_NAME import error → resolved by switching to fastembed (2026-04-01)

## Open

- [ ] **Two functions claim to resolve `owner_id` and disagree.**
  Discovered: 2026-05-06 (during the WhatsApp-empty-list bug investigation)
  - ``cli/utils.get_owner_id()`` returns ``EMAIL_ADDRESS`` (fallback
    ``"local-user"``). Used by all RPC handlers, ``process_pipeline``,
    ``WhatsAppSyncService``.
  - ``config.settings.owner_id`` is a Pydantic field that reads the
    ``OWNER_ID`` env var (fallback ``"owner_default"``). Used to live
    in three call-sites: ``telegram/bot.py:_get_owner_id`` (fixed),
    ``api/token_storage.py:_owner`` (fixed), and
    ``tools/config.py:ToolConfig.from_settings`` (still divergent).
  Impact: rows written under the EMAIL_ADDRESS key are invisible to
  any caller that resolves owner_id via ``settings.owner_id`` — and
  vice versa. The WhatsApp tab showed zero conversations on Firebase
  profiles because of exactly this; same shape would silently hit
  the Telegram bot and any tool constructed via
  ``ToolConfig.from_settings`` (no per-owner wiring).
  Recommendation: collapse to one canonical function. The cleanest
  is to delete ``settings.owner_id`` entirely (and the
  ``"owner_default"`` fallback string with it) so there is only ONE
  way to resolve owner_id. Alternative: keep the field but make
  ``get_owner_id()`` consult it as a fallback when EMAIL_ADDRESS is
  unset, then audit every call-site once. Tracked here because the
  ``ToolConfig`` rewrite touches many tool factories and warrants
  its own PR.

- [ ] No linter or CI check enforcing the 500-line file limit
  Discovered: 2026-03-17
  Impact: Large files accumulate silently (command_handlers.py now 5137 lines, gmail_tools.py 988)
  Update: black + ruff installed in venv/ (2026-04-03) but no CI pipeline yet

- [ ] `oauth_tokens.last_sync` field is never written by any code path
  Discovered: 2026-04-03
  Impact: Dashboard works around it using newest email date; `chat_service.py` auto-sync check may be broken

- [x] `/process` pipeline was fire-and-forget (used background jobs) → rewritten to run synchronously (2026-04-04)

- [x] `blob_storage.py` passed `uuid.UUID()` objects to SQLite (only accepts strings) → fixed (2026-04-04)

- [x] Auth errors (401) swallowed at 3 levels (worker, job_executor, handler) → re-raise at all levels (2026-04-04)

- [ ] Memory extraction is slow (~2 emails/min) due to sequential LLM calls
  Discovered: 2026-04-04 QA
  Impact: `/process` on 190 emails takes ~90 minutes; consider parallel LLM calls or batching

- [ ] **The engine test suite has hundreds of pre-existing failures.** The full run of 17 December 2026 has
  5,934 passes, 296 failures and 172 errors ([results](../../docs/execution-plans/2026-12-17-memory-list-rpc.md)).
  The failures include stale capability expectations, checkout-dependent kernel inventory tests and
  order-dependent fixtures. They obscure regressions in later releases.
  Action: update fixtures and expectations, isolate machine-dependent tests and establish a clean full-suite baseline.

- [ ] No end-to-end test for `zylch init` → `zylch sync` → `zylch tasks`
  Discovered: 2026-04-01 standalone transformation
  Impact: Full flow untested with real IMAP + LLM

- [ ] No test for incremental task prompt generation
  Discovered: 2026-04-01 QA session
  Impact: Prompt reconsolidation logic untested

- [ ] No test for notification dedup in storage.create_notification()
  Discovered: 2026-04-01 QA session
  Impact: Duplicate banners could return if dedup logic regresses

- [ ] No test for auto-sync trigger in chat_service.py
  Discovered: 2026-04-01 QA session
  Impact: Auto-sync could fail silently or trigger every message

- [ ] Stale modules: `zylch/intelligence/`, `zylch/ml/`, `zylch/router/`, `zylch/webhook/`
  Discovered: 2026-04-01 standalone transformation
  Impact: Dead code, confusing for new contributors

- [ ] `command_handlers.py` still has SaaS-era `/connect` stubs
  Discovered: 2026-04-01 standalone transformation
  Impact: User sees broken UI for provider connections

- [ ] `chat_service.py` still references MrCall routing paths
  Discovered: 2026-04-01 standalone transformation
  Impact: Dead code paths, potential runtime errors

- [x] `docs/` has many stale files referencing old SaaS architecture → cleaned up (2026-04-01)

- [ ] neonize Go runtime prints "Press Ctrl+C to exit" to stdout — not suppressible from Python
  Discovered: 2026-04-04
  Impact: Cosmetic noise in CLI output during WhatsApp connect

- [ ] neonize `get_all_contacts()` API does not exist — contacts derived from messages instead
  Discovered: 2026-04-04
  Impact: Contact sync depends on having messages first; no standalone contact fetch

- [ ] WhatsApp session DB (`~/.zylch/whatsapp.db`) is global, not per-profile
  Discovered: 2026-04-04
  Impact: Multi-profile with different WA accounts not supported
  Update 2026-06-05: now a LIVE hazard — the cross-machine `mrcalld` deploy runs
  N profiles under one Linux user sharing one `~/.zylch/whatsapp.db`; two
  WhatsApp profiles conflict (`<conflict type="replaced"/>`, wrong-account data).
  Safe only with <=1 WhatsApp profile until whatsapp.db is per-profile. See
  docs/remote-backend.md (Caveats) + execution-plans/multi-profile-routing.md (R2).
  19 SaaS-only files deleted, 8 files rewritten for standalone, README index rebuilt
