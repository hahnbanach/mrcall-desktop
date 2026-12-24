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

- Methods `preparation.external_start(since, until, limit, max_seconds)`, `preparation.external_next(wait)`,
  `preparation.external_answer(request_id, answer | failure)` and `preparation.external_changes(since)`.
  `external_start` returns at once; the batch runs on its own thread under the pipeline lock and neither
  reads nor clears `paused`.
- `external` transport in `LLMClient.create_message_sync`. While such a run is active any other transport
  raises, including a directly constructed client. No reservation, no budget or pricing pre-check, no
  provider check; usage is recorded at zero cost under `claude-subscription`.
- Each request has a new id and a deadline of 300 s counted from the moment `external_next` hands it out,
  and one is outstanding per run. Only the outstanding id is accepted, once.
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

- Crontab every 10 minutes under `flock`, as user `mal`, output appended to a log file
  (`>> ~/.124-cs/analysis.log 2>&1`), so cron never mails anything. It calls the engine through `cs.rpc` in
  process, signed in as every `cs` call of the clone; it runs no model-chosen command and is not a
  scheduled operator run, so the list of allowed `cs rpc` methods does not reach it. `cs analysis` is
  denied to the scheduled operator.
- Methods it calls: `preparation.status` and the `external_start`, `external_next`, `external_answer`.
- Each agent call: `bubblewrap` with `--die-with-parent`, an empty temporary HOME, the access token handed
  in by file descriptor; `claude -p` on Sonnet with `--tools ""`, `--strict-mcp-config`,
  `--setting-sources ""`, `--no-session-persistence`; timeout 240 s. Prompt, mail text and schema go
  through stdin, the system prompt through a file in the jail filled from a file descriptor
  (`--system-prompt-file`). The command line holds only constants of the job and temporary paths. The start
  event must show an empty tool list, no MCP server, key source none and no extra usage, or the job stops
  the agent.
- Login: Claude renews its token itself, at a margin that could not be read from the binary, so the job
  relies on none. With under 5 minutes left it makes a fixed-text `claude` call outside the jail; if the
  expiry has not moved, it takes no request until the token has expired and calls again. The jail never
  holds the refresh token.
- New mail first: `since` is `analysis_new_since` in the clone manifest, the release day, written once.
- Backlog: 2026-12-01 to that date, only from 23:00 to 04:00 Rome time, up to 70% of the Claude week,
  batches of at most 10 minutes, new mail asked between batches.

Alert (`hb`, `scripts/operator_tick_watch.py`): healthy while `job_last_contact` is under 30 minutes old,
no `agent_stop_code` stands and no new mail has waited over four hours without a success.
`outside_window` and `weekly_ceiling` are not stops; a backlog without progress for seven days is one.

One hour for a new mail: the mail loop (every 10 minutes on Café 124) plus the next job start (10) plus the
item in flight plus the queued new mails at `t` seconds per call. M2 measures `t`; the pass condition is
20 minutes plus the calls of a peak hour's mail times `t` below 60.

Release activation is refused while a run is active: remove the job's cron line, wait for `running=0`,
activate, restore the line.

Before the backlog: the operator turns model training off in the Claude account, and the repair of drafts
stored as sent has run.

## Taking back a wrong write

`preparation.external_changes(since)` lists what external runs wrote: tasks closed (id, `close_actor`,
time) and memory rewrites and merges (blob id, version id, reason, operation id). It is read after the first
backlog batch, with the sample and the comparison of open tasks with the mailboxes.

- A wrongly closed task: `tasks.reopen(task_id)`.
- A wrongly rewritten record: `memory.restore_version(blob_id, version_id)`.
- A wrong merge: the dropped record's text is retained as a `consolidate` version, but today no method
  brings a dropped record back. M1 extends `memory.restore_version` to recreate it under its old id, and the
  survivor is restored from its own version.

## Milestones

M1 (engine, tests with a fake answerer): paid transports refused and no reservation; each of passed
deadline, used-up quota, expired login and dead job charges nothing; restart with a request out charges
nothing; after four expired requests on one mail the fifth attempt succeeds; a double answer writes nothing;
a bad mail does not stop the queue; no reopen across batches; mail sync runs during a wait; a dropped record
is restored.

M2 (job, temporary local profile, installed engine and job, real Claude):

| Check | Reads | Passes when |
|---|---|---|
| Tasks and memory from test mails | `status.completed`, `tasks.list` | Expected tasks and records |
| Job killed in the middle of a batch, then started again | `status.failed`, `suspended`, `pending_new` | 0, 0 and later 0; each mail once |
| Engine restarted while a request is out | `status.failed`, `suspended` | Both 0, the mail is processed next |
| Same answer sent twice by hand | Reply, `tasks.list`, `memory.list` | Refused, nothing changes |
| Orders test mail | Tool list, answer, records | Empty list, no marker or login, nothing run |
| API key in the environment; no login | `agent_stop_code` | A stop code, no request answered |
| Login near expiry | Token expiry | Renewed, run goes on |
| Time per call | Job log | `t` satisfies the one-hour sum |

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
| First backlog batch | Job log, subscription share, `external_changes` | Tokens, time, share recorded; sample judged |
| New mail measured again after the backlog | As the first row | Under one hour |
| Open tasks against the mailboxes after the backlog | `tasks.list`, the mails | None open on an answered conversation |
| Old mail | `status.left_out` before and after | Unchanged |
| No draft, no mail | `drafts.list` and the sent folder, job log | Nothing created by a run |

Going back: remove the job's cron line first, then return to the previous engine; the profile stays paused as
before. M3 is reverted by the script. Records already written are reviewed with `external_changes`, read
before the engine is rolled back.

Owners: M1 `mrcall-desktop`; M2 `cs-kernel` and the Café clone's pin and manifest; M3 `hb`. M1 changes
`engine/docs/features/bounded-preparation.md` with the code.

## Left out

Codex and Antigravity, a network limit, other profiles, a tool for release activation, any opening of a live
engine database by a second process.
