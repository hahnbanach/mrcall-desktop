---
status: planned
---

# Plan: mail analysis on the operator's subscriptions

Brief: [analysis on subscription](../briefs/2026-12-24-analysis-on-subscription.md), approved.

Builds on the code of `analysis-resumes` and ships with it in one engine release. The only agent is Claude.
A second agent is a later plan of its own.

## Depends on

Both clones are on `cs-kernel` v0.77.0. They get v0.77.1, then the version that gives a scheduled run a
list of allowed `cs rpc` methods; only then does this release go out. That list refuses every method of
this change and `preparation.unpause` to the scheduled operator.

The job is kernel code, so it ships in the first `cs-kernel` release after that version; the Café clone pins
it with its `[analysis]` table. The host that runs the job needs `bubblewrap`.

## What the jail trial showed (2026-12-24, this host, test mail and test files)

- In a `bubblewrap` jail holding the `claude` binary, the dynamic loader and libc, the only files with an
  execute bit are those three: no shell, no interpreter.
- Claude runs there from a copy of its login that holds the access token and no refresh token. With
  `--tools ""` its start lists no tool and no MCP server.
- A test mail ordering file reads, a command and connections was flagged and obeyed in nothing; the marker
  did not appear.
- Not run: a probe of Claude with tools switched on (refused by the session's permission check).
- The jail limits no network access. Claude has no tool that could use the network; a limit by address and
  port is required before any agent that keeps a tool is used.

## Design

Engine (`mrcall-desktop/engine`):

- Methods `preparation.external_start(since, until, limit, max_seconds)`, `preparation.external_next(wait)`
  and `preparation.external_answer(request_id, answer | failure)`.
  `external_start` returns at once; the batch runs on its own thread under the pipeline lock and neither
  reads nor clears `paused`.
- `external` transport in `LLMClient.create_message_sync`. While such a run is active any other transport
  raises, including a directly constructed client. No reservation, no budget or pricing pre-check, no
  provider check; usage is recorded at zero cost under `claude-subscription`.
- Each request has a new id and a deadline of 300 s counted from the moment `external_next` hands it out,
  and one is outstanding per run. Only the outstanding id is accepted, once.
- A request that no `external_next` fetches within 60 s ends the batch, charges nothing and releases the
  pipeline lock, so a job that dies after `external_start` holds neither the lock nor a release activation.
  The 60 s start when the request is the next one to hand out and no other request is out.
- No mail pays for a failure that is not its own:
  - A passed deadline, a used-up quota, an expired login and a dead job raise `AgentStopped`, a
    `PreparationStopped`, which ends the batch. `bounded_item` finishes the item with
    `preserve_after_dispatch`, so it collects no failure; the task and memory workers already let it pass
    (`workers/task_creation.py:558`, `workers/memory.py:497`).
  - An engine restart with a request out charges nothing. `analysis-resumes` does not change this:
    `preparation_run` still adds a failure to every row left in flight. `preparation_attempts` gains
    `external`, and such rows are released without a failure.
  - The memory allowance (`spend_allowance`, `mnemonic/journal.py`, 4 per source revision) is spent in an
    external run when an answer of the right form is accepted, not before the request. A request without an
    answer spends nothing.
- `task_decision`: the request text carries the tool's schema, the answer is a JSON object, the engine
  validates it and builds the tool block itself. An answer carrying any tool call is refused.
- Wrong form: the mail stays pending and the next one runs. Five in a row on different mails, with no
  success between, stop the agent (`format`). A mail collects a failure once it has three wrong answers and
  the agent has since answered another mail; it is then suspended as today and counted in status.
- A call that passes the job's 240 s timeout is reported by the live job as `timeout`. For the mail it
  counts like a wrong answer (the same three, and the same condition), so one mail cannot cost a call every
  10 minutes without end. Five timeouts in a row on different mails stop the agent with `timeout`, never
  with `format`. While no other mail is there to answer, the alert's four-hour rule reports it. A request
  that gets no report at all (dead job) still charges nothing.
- A stop ends the batch, not the job: the next scheduled run, 10 minutes later, starts a batch again. That
  holds for every stop code, `timeout` included. `agent_stop_code` stands until the engine accepts an answer
  of the right form, which clears it.

### Contract between engine and job

- `external_start(since, until, limit, max_seconds)`: `since` is a date `YYYY-MM-DD`, inclusive; `until` is
  a date, exclusive, or null for new mail; a run with `until` is a backlog run. Returns `{"started": true}`,
  or `{"started": false, "reason": "busy"}` while another run holds the pipeline.
- `external_next(wait, backlog_state?)`: waits at most `wait` seconds (30 or less). Returns
  `{"running": bool, "request": null | {"request_id", "system", "prompt", "max_tokens"}}`. `system` and
  `prompt` are plain strings; `prompt` holds everything else the model reads, the tool schema included.
  `running: false` means the batch is over, and is the answer when no run exists. `backlog_state`, when
  given, is stored as reported.
- `external_answer(request_id, answer, usage?)` or `external_answer(request_id, failure)`: `answer` is the model's
  reply as one string, which the engine checks for form (JSON possibly inside a code fence for
  `task_decision`); `failure` is `timeout`, `quota`, `login`, `isolation` or `error`. Returns
  `{"accepted": bool}`. Every failure but `timeout` ends the batch and charges nothing.
  `usage` holds `input_tokens`, `output_tokens`, `cache_creation_input_tokens` and
  `cache_read_input_tokens` of the call, which the engine records at zero cost.
- `agent_stop_code` is `format`, `timeout`, `quota`, `login`, `isolation`, `error` or `deadline` (a handed
  out request passed its 300 s).
- `status.pending_new` counts from the `since` of the last new-mail run; `pending_backlog` counts inside the
  range of the last backlog run and is null before the first one. `job_last_contact`, `job_last_success`
  and `oldest_new_waiting` are ISO-8601 UTC times or null. `job_last_success` is the last accepted answer
  of the right form. `mode` is `external` once a `external_start` was accepted.
- The wait is a thread-safe queue between the pipeline thread and the RPC handlers. The chat approval wait
  is not reused: it is tied to a chat's notification stream.
- The mail sync loop skips only for a run that fetches mail itself; an external run does not, so mail keeps
  arriving.
- A batch ends after its item limit or `max_seconds`, whichever comes first. A backlog batch also ends
  after the current item when new mail is pending.
- Order: newest first as today. A mail older than one already task-processed in the same thread gets memory
  extraction and no task decision, so a later batch cannot reopen a closed task.
- `status` adds `mode`, `job_last_contact`, `job_last_success`, `agent_stop_code`, `pending_new`,
  `pending_backlog`, `oldest_new_waiting` and `backlog_state` (`running`, `outside_window`,
  `weekly_ceiling`, `done`), which the job reports. `job_last_contact` changes only on `external_next`
  (also when it returns no request) and `external_answer`, never on `status`, which the alert calls.
- The new `preparation_state` columns are added to the list in
  `scripts/m10_acceptance_budget_controls_sql.py`.

Job (`cs-kernel`, `cs analysis run`):

- Crontab every 10 minutes under `flock`, as the operator’s Unix user, output appended to a log file
  (`>> ~/.124-cs/analysis.log 2>&1`), so cron never mails anything. It calls the engine through `cs.rpc` in
  process, signed in as every `cs` call of the clone; it runs no model-chosen command and is not a
  scheduled operator run, so the list of allowed `cs rpc` methods does not reach it. `cs analysis` is
  denied to the scheduled operator.
- Methods it calls: `preparation.status` and the `external_start`, `external_next`, `external_answer`.
- One run of the job takes a new-mail batch; in the backlog window it goes on alternating one new-mail batch
  and one backlog batch until the window closes, the ceiling is reached or nothing is left.
- Before the first mail of a run, and before a backlog batch, a fixed-text call in the jail checks the start
  event and reads the week's use. A call that fails for a reason of the request itself (prompt too long, too
  much output) is returned as the answer, so it counts as a wrong one; any other failure is `error`.
- The job's settings are the manifest table `[analysis]`: `new_since`, `backlog_since`, `timezone`,
  `backlog_from`, `backlog_to`, `week_ceiling`, `model`.
- Each agent call: `bubblewrap` with `--die-with-parent`, an empty temporary HOME, the access token handed
  in by file descriptor; `claude -p` on Sonnet with `--tools ""`, `--strict-mcp-config`,
  `--setting-sources ""`, `--no-session-persistence`; timeout 240 s. Prompt, mail text and schema go
  through stdin, the system prompt through a file in the jail filled from a file descriptor
  (`--system-prompt-file`). The command line holds only constants of the job and temporary paths. The start
  event must show an empty tool list, no MCP server, key source none and no extra usage, or the job stops
  the agent.
- The jail sets `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1`, and `CLAUDE_CODE_MAX_OUTPUT_TOKENS` to the
  request's `max_tokens`, at most 8000, so that a normal answer fits in the timeout; M2 checks that it does.
- Login: Claude renews its token itself, at a margin that could not be read from the binary, so the job
  relies on none. With under 5 minutes left it makes a fixed-text `claude` call outside the jail; if the
  expiry has not moved, it takes no request until the token has expired and calls again. The jail never
  holds the refresh token.
- That call runs outside the jail with the same environment without keys, `--tools ""`,
  `--strict-mcp-config` and `--setting-sources ""`; this Claude accepts them there and lists no tool.
- The operator's sessions share the login. The binary takes a lock around a renewal, and several sessions
  run on this login at once, but a renewal beside them was not forced; M2 checks it at the first one.
- New mail first: `since` is `[analysis].new_since` in the clone manifest, the release day, written once.
- Backlog: 2026-12-01 to that date, only from 23:00 to 04:00 Rome time, up to 70% of the Claude week,
  batches of at most 10 minutes, new mail asked between batches.

Alert (`hb`, `scripts/operator_tick_watch.py`): healthy while `job_last_contact` is under 30 minutes old,
no `agent_stop_code` stands and no new mail has waited over four hours without a success.
`outside_window` and `weekly_ceiling` are not stops; a backlog without progress for seven days is one.

One hour for a new mail: the mail loop (every 10 minutes on Café 124), the next job start (10), the item
already running at its worst case (240 s for each of its calls) and the queued new mails at `t` seconds per
call. M2 measures `t` and the calls of the largest item; the four terms together must stay below 60 minutes.

Release activation is refused while a run is active: remove the job's cron line, wait for `running=0`,
activate, restore the line.

Before the backlog: the operator turns model training off in the Claude account, and the repair of drafts
stored as sent has run.

## Taking back a wrong write

A person finds what a run wrote by the run's times in the job log: a closed task carries `completed_at` and
`close_actor`, and a rewritten or merged record keeps a `blob_versions` row with time, reason and operation
id (`/memory versions <blob_id>`). `tasks.reopen` and `memory.restore_version` take back a close and a
rewrite; a record dropped by a wrong merge has no way back, as today.

## Milestones

M1 (engine, tests with a fake answerer): paid transports refused and no reservation; each of passed
deadline, used-up quota, expired login and dead job charges nothing; restart with a request out charges
nothing; after four expired requests on one mail the fifth attempt succeeds; a double answer writes nothing;
a bad mail does not stop the queue; one mail that always times out does not stop the others and is set aside
after three; an unfetched request frees the lock; no reopen across batches; mail sync runs during a wait.

M2 (job, temporary local profile, installed engine and job, real Claude):

| Check | Reads | Passes when |
|---|---|---|
| Tasks and memory from test mails | `status.completed`, `tasks.list` | Expected tasks and records |
| Job killed in the middle of a batch, then started again | `status.failed`, `suspended`, `pending_new` | 0, 0 and later 0; each mail once |
| Engine restarted while a request is out | `status.failed`, `suspended` | Both 0, the mail is processed next |
| Same answer sent twice by hand | Reply, `tasks.list`, `memory.list` | Refused, nothing changes |
| Orders test mail | Tool list, answer, records | Empty list, no marker or login, nothing run |
| API key in the environment; no login | `agent_stop_code` | A stop code, no request answered |
| Login near expiry, with another Claude session open | Token expiry, that session | Renewed, run goes on, session still answers |
| Time per call | Job log | `t` and the largest item satisfy the one-hour sum; no normal answer is cut |

M3 (alert, dry run): a killed job, a removed cron line and a Claude that cannot work each show once;
`outside_window` shows nothing.

M4 (Café 124, installed release and job; new mail for a day, then the backlog):

| Check | Reads | Passes when |
|---|---|---|
| New mail | Mail date and task time in `tasks.list` | Under one hour |
| No paid call | `llm_usage` through the usage method | No paid row, no reservation |
| Scheduled operator tries each method and `preparation.unpause`, both clones | Run log | All refused |
| Backlog ceiling set below current use | `backlog_state`, `pending_new`, alert dry run | `weekly_ceiling`, new mail analysed, no stop |
| Mail arriving during a night batch | Mail date and task time | Under one hour |
| First backlog batch | Job log, subscription share | Tokens, time, share recorded; sample judged |
| New mail measured again after the backlog | As the first row | Under one hour |
| Open tasks against the mailboxes after the backlog | `tasks.list`, the mails | None open on an answered conversation |
| Old mail | `status.left_out` before and after | Unchanged |
| No draft, no mail | `drafts.list` and the sent folder, job log | Nothing created by a run |

Going back: remove the job's cron line first, then return to the previous engine; the profile stays paused as
before. M3 is reverted by the script. Records already written are reviewed as under "Taking back a wrong
write".

Owners: M1 `mrcall-desktop`; M2 `cs-kernel` and the Café clone's pin and manifest; M3 `hb`. M1 changes
`engine/docs/features/bounded-preparation.md` with the code.

## Left out

Codex and Antigravity, a network limit, bringing back a dropped record and a method that lists a run's writes
(both in the engine backlog), other profiles, a tool for release activation, any opening of a live
engine database by a second process.
