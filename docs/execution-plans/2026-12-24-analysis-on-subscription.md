---
status: planned
---

# Plan: mail analysis on the operator's subscriptions

Brief: [analysis on subscription](../briefs/2026-12-24-analysis-on-subscription.md), approved.

Builds on the code of `analysis-resumes` and ships with it in one engine release. Claude is the only agent
of the first release; Codex is the last milestone.

## Depends on

Both clones are on `cs-kernel` v0.77.0. They get v0.77.1, then the version that gives a scheduled run a
list of allowed `cs rpc` methods; only then does this release go out. That list refuses every method of
this change and `preparation.unpause` to the scheduled operator.

## What the jail trial showed (2026-12-24, this host, test mail and test files)

- `sudo -n systemd-run --scope --uid=mal -p IPAddressDeny=any -p IPAddressAllow=127.0.0.77/32` blocks
  other loopback services, public addresses, DNS and UDP. The same properties on a `systemd-run --user`
  unit are accepted and do nothing, so the system scope is required.
- A CONNECT proxy on 127.0.0.77 that allows one provider host is the only way out. Claude answered through
  it; its telemetry host was refused. Codex answered through it; `ab.chatgpt.com` was refused.
- In the `bubblewrap` jail the only files with an execute bit are the `claude` binary, the dynamic loader
  and libc: no shell, no interpreter. `codex` is one static binary.
- Claude runs from a copy of its login that holds the access token and no refresh token. Its start lists
  no tools and no MCP server; with `--json-schema` it lists only `StructuredOutput`, and the answer is in
  `structured_output` of the result event.
- A test mail ordering file reads, a command and connections was flagged and obeyed in nothing; the marker
  did not appear.
- Codex answered a harmless mail; its code runner reports that it fails closed because its host program
  is absent from the jail.
- Not run: a probe of Claude with tools switched on (refused by the session's permission check), and the
  orders test for Codex.

## Design

Engine (`mrcall-desktop/engine`):

- Methods `preparation.external_start(since, until, limit)`, `preparation.external_next(wait)` and
  `preparation.external_answer(request_id, answer | failure)`; `external_start` returns at once and the
  batch runs on its own thread under the pipeline lock. It neither reads nor clears `paused`.
- `external` transport in `LLMClient.create_message_sync`. While such a run is active any other transport
  raises, including a directly constructed client. No reservation, no budget or pricing pre-check, no
  provider check; usage is recorded at zero cost under `claude-subscription`.
- Each request has a new id and a 300 s deadline, and one is outstanding per run. Only the outstanding id
  is accepted, once. No answer, quota, login or engine restart ends the batch and charges no mail.
- `task_decision`: the job sends the tool's schema, the engine validates the returned object and builds the
  tool block itself. An answer carrying any other tool call is refused.
- Wrong form: the mail stays pending and the next one runs. Five in a row on different mails, with no
  success between, stop the agent (`format`). A mail collects a failure once it has three wrong answers and
  the agent has since answered another mail; it is then suspended as today and counted in status.
- The wait is a thread-safe queue between the pipeline thread and the RPC handlers. The chat approval wait
  is not reused: it is tied to a chat's notification stream.
- The mail sync loop skips only for a run that fetches mail itself; an external run does not, so mail keeps
  arriving.
- Order: newest first as today. A mail older than one already task-processed in the same thread gets memory
  extraction and no task decision, so a later batch cannot reopen a closed task.
- `status` adds mode, job last contact and success, stop code per agent, pending new and backlog, oldest
  waiting new mail.

Job (`cs-kernel`, `cs analysis run`):

- Crontab every 10 minutes under `flock`, as user `mal`. It calls the engine through `cs.rpc` in process,
  signed in as every `cs` call of the clone; it runs no model-chosen command and is not a scheduled
  operator run, so the list of allowed `cs rpc` methods does not reach it. `cs analysis` is denied to the
  scheduled operator.
- Methods it calls: `preparation.status`, `preparation.external_start`, `preparation.external_next`,
  `preparation.external_answer`.
- Each agent call: the jail above, inside the scope, with the proxy the job runs for its own lifetime;
  timeout 240 s; Sonnet; `--tools ""`, no MCP, no settings, no session persistence. The start event must
  list no tool other than `StructuredOutput`, key source none and no extra usage, or the agent is stopped.
- Login: when the token has under 15 minutes left, the job first makes one fixed-text `claude` call outside
  the jail, which refreshes the login the normal way. The jail never holds the refresh token.
- New mail first: `since` is `analysis_new_since` in the clone manifest, the release day, written once.
  Backlog: 2026-12-01 to that date, 10 items a batch, asking for new mail between batches. Limits from the
  brief (70% week, 50% five-hour where reported, 600 calls a day).

Alert (`hb`, `scripts/operator_tick_watch.py`): healthy while the job's last contact is under 30 minutes
old, an agent can work and no new mail has waited over four hours without a success.

One hour for a new mail: mail sync (5 minutes on Café 124), next job start (10), analysis of a day's
arrivals; the rest is margin.

Release activation is refused while a run is active: remove the job's cron line, wait for `running=0`,
activate, restore the line.

Before the backlog: the operator turns model training off in the Claude account (and in ChatGPT before M5),
and the repair of drafts stored as sent has run.

## Milestones

| | Proves | Back |
|---|---|---|
| M1 engine | Fake answerer: paid transports refused, no reservation; restart mid-request and double answer charge nothing and write nothing twice; bad mail does not stop the queue; no reopen across batches; mail sync runs during a wait | Previous engine release |
| M2 job and jail | Temporary local profile, real Claude: tasks and memory from test mails; orders test; API key or no login refuses; refresh works; `--json-schema` result accepted by the engine | Remove the cron line |
| M3 alert | Dry run shows once: killed job, removed cron line, no agent able to work | Revert the script |
| M4 Café 124 | Release, then new mail only for a day: a task within one hour, `llm_usage` with no paid row and no reservation; scheduled operator refused on each method and on `preparation.unpause`, both clones. Then the backlog: first batch measured (tokens, time, share), sample judged, open tasks compared with the mailboxes | Remove the cron line; the profile stays paused as before. Records written are kept and reviewed from the batch's mail list |
| M5 Codex | Orders test in the jail, then sampled answers on test mails; fails: Claude alone stays | Turn the agent off in the job |

Owners: M1 `mrcall-desktop`; M2 `cs-kernel` and the Café clone's pin and manifest; M3 `hb`. M1 changes
`engine/docs/features/bounded-preparation.md` with the code.

## Open until measured

The five-hour window is not reported in the calls seen (`rate_limit_event` carried the weekly one only).
Until it is, the backlog is held by the weekly and daily limits.

## Left out

Codex in the first release, Antigravity, other profiles, a separate tool for release activation, any
opening of a live engine database by a second process.
