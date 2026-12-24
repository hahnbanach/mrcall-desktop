# Bounded preparation

Preparation uses a durable per-profile SQLite ledger, separate from the dollar
ledger. `PREPARATION_BATCH_SIZE` defaults to 25 and accepts 1–100. One run shares
that allowance across memory extraction, task decisions, and ancillary paid
calls such as prompt training, merge canaries, and maintenance. A message's
memory and task stages count separately. Merge calls within an admitted source
item remain subject to the central daily dollar budget and candidate shortlist;
the batch limit is not a promise of exactly 25 provider requests.

The profile's immutable `OWNER_ID` keys the preparation ledger where available;
legacy email identities still select source rows. Changing a display email does
not reset preparation failures. SQLite transactions serialize run and item
admission across processes. A live PID blocks a competing run; an interrupted
run's unfinished items retain failure evidence. There is no automatic timeout
that assumes dispatched work was free.

A source/stage can fail three times. Failures back off for at least 60 seconds; ordinary extraction failures
increase the delay with each attempt. Restarting or clicking resume does not clear attempts.
A genuine pre-dispatch budget refusal leaves semantic attempts unchanged;
provider failures, uncertain usage, partial work and cancellation after work
starts ordinarily count as failed attempts. The central client's
`record_dispatch` marker records whether paid work began. When the merge
health check prevents an identity comparison, the worker preserves the
source's retry allowance, even if another child already committed. The source
remains pending with its extraction manifest and completed child receipts.
The next healthy run resumes the remaining work. Explicit `SKIP` is
successful memory analysis.
Task inference alone is insufficient: task checkpoint writes complete the
attempt only after the task mutation commits. An incomplete decision, truncated
output or failed persistence leaves its source pending. The update pipeline no
longer expires old pending task checkpoints merely because of their age.

## Why analysis stops and what starts it again

`preparation_state` holds the stop: `stop_reason` (the refusal's own message),
`stop_cause`, `stop_code`, `stopped_at`, `retry_at`.

| `stop_cause` | Saved for | What ends it |
|---|---|---|
| `person` | `preparation.pause` (and any saved pause with no cause, whose time is unknown) | only a person: `preparation.unpause` |
| `budget` | the daily allowance has no room (`daily_budget`) | a later run with room |
| `provider` | the provider refused the account: HTTP 401/402/403/429, spent credit, MrCall sign-in (`provider_*`) | the next paid call sent after the refusal that succeeds |
| `engine` | any other local refusal, under its own `stop_code` (`ledger_unavailable`, `settings_unreadable`, `pricing_fault`, `settlement_overrun`, `context_bound`, `output_limit`, `model_unpriced`, `refused`) | the next paid call that succeeds, or an unpaused run with nothing pending |

A run never overwrites or clears a person's cause, nor the text of the pause:
`stop_reason` of a paused profile is the pause's own text, and after an explicit
run over a pause it is that text again. A pause saved in an existing profile
stays until a person ends it.

While the cause is `provider`, an automatic run does no paid work before
`retry_at`, one hour after the refusal; mail sync goes on. The next run then
reads the account for free (the provider's key and balance records, or the model
list) and starts paid work only when that passes, one source at a time until a
paid call succeeds. A call sent before a stop was saved clears nothing, even
when it comes back and is paid. The source whose call was refused is passed over
by the next run that reaches it, so a refusal of that one request (moderation,
a per-minute limit) does not keep the others waiting. A direct Anthropic key has no free read that shows a spent
balance, so there one source an hour tries. A person's `preparation.resume` does
not wait. A provider refusal never counts against a source: neither against the
refused one, even when an earlier call for it was paid, nor against the others
the refusal interrupts. The money set aside for a refused direct call is released; a
refused OpenRouter call keeps it, so it weighs on the daily allowance for one
hour.

A request over the model's context window belongs to its source: it counts as
that source's failure, so the queue moves on. Every other local refusal is
charged to no source unless a paid request was already dispatched for it.

`preparation.unpause(since?)` ends a person's pause. `since` (ISO date or
date-time, stored as UTC in `analyze_since`) leaves older mail alone: the
pickers, the pending counts, the ETA and a memory join's unprocessed set skip it,
its processing marks stay empty, and status reports the number of source-stage
steps left out as `left_out`. A call without `since` keeps the saved date; only
`all_mail: true` removes it and takes everything, and it cannot go with `since`.
The panel shows the saved date. The date applies to mail only. From a
`<company>-cs` clone:

```
cs rpc preparation.unpause '{"since": "2026-12-01"}'
cs rpc preparation.unpause '{"all_mail": true}'
```

cs-kernel up to v0.77.1 names only `preparation.resume` in the deny list of its
cron and in `DENIED_RPC`, so the scheduled operator of a clone on those versions
can call `preparation.unpause` by itself.

## Analysis on the operator's subscription (the external transport)

An external batch is the same analysis-only pipeline, with every model request
answered by a job outside the engine instead of a paid provider. The job calls
three methods: `preparation.external_start`, `preparation.external_next` and
`preparation.external_answer`
(`zylch/services/external_analysis.py`, `zylch/llm/external.py`).

- `external_start(since, until?, limit?, max_seconds?)` starts a batch on its own
  thread and returns `{started: true}`, or `{started: false, reason: "busy"}`
  while another run holds the pipeline. `since` is a date, inclusive; `until` is
  exclusive and makes the run a backlog run. `limit` defaults to
  `PREPARATION_BATCH_SIZE`, `max_seconds` to 600.
- `external_next(wait?, backlog_state?)` waits at most 30 seconds and returns
  `{running, request}`; a request is `{request_id, system, prompt, max_tokens}`.
  A tool schema is part of `prompt`, and the engine builds the tool call itself
  from the JSON object answered. `running: false` means no batch is running.
- `external_answer(request_id, answer?, failure?, usage?)` returns `{accepted}`.
  `answer` is the reply as one string; `failure` is `timeout`, `quota`, `login`,
  `isolation` or `error`; `usage` holds the four token counts. Only the
  outstanding request is accepted, once.

Inside the run no other transport can be built or used, nothing is reserved on
the dollar ledger, and `llm_usage` gets rows of transport and model
`claude-subscription` with zero cost. The provider stop, the budget pre-check and
a person's pause are neither obeyed nor changed. Chat and other work keep the
paid path, and the mail sync loop runs during an external batch.

One request is out at a time. A request nobody fetches within 60 seconds ends the
batch; the 60 seconds start when the request is offered, not while it waits
behind another. A handed-out request has 300 seconds. A batch also ends at its
item limit or after `max_seconds`, and a backlog batch ends when new mail waits.
A mail older than one already decided in its thread gets memory extraction and no
task decision.

No item pays for the agent. A passed deadline, `quota`, `login`, `isolation`,
`error`, an unfetched request or a restart release the items in flight without a
failure; a memory event's dispatch allowance is spent only by an answer of the
right form. A `timeout` or an answer of the wrong form leaves the item pending:
after three of them on one item, and an accepted answer for another, the item is
suspended. Five different items in a row without a usable answer stop the batch
with `timeout` (if any of them timed out) or `format`. An answer is of the wrong
form when it misses its schema or the engine cannot read it. An item whose answers
are right and that the engine still leaves unsettled, such as a memory merge that
is put off, collects a failure as in a paid run and stops nothing. The next
`external_start` starts again whatever the stop code. `agent_stop_code` stands
until an answer of the right form is accepted, except `deadline`, which the next
accepted `external_start` clears.

`preparation.status` adds `mode` (`paid` or `external`), `job_last_contact`,
`job_last_success`, `agent_stop_code`, `pending_new`, `pending_backlog`,
`oldest_new_waiting`, `backlog_state`, which the job reports, and
`failed_since_success`: the number of mails, without a cap, that got no usable
result since the last accepted answer about a mail, with
`first_failure_since_success`, the time of the first of those failures (null when
the count is 0).

## RPC contract

- `preparation.status()` returns `paused`, `running`, current/last-run `attempted`,
  `completed`, `failed`, `limit`, `next_run_limit`, `stop_reason`, `suspended`,
  `retry_waiting`, up to 100 `failed_items` (stage/source/attempts/retry time), source checkpoint `pending`, `checkpoints_completed`, and a
  `channels` breakdown, plus `stop_cause`, `stop_code`, `stopped_at`,
  `retry_at`, `analyze_since` and `left_out`. Counts use source-stage units, not
  unique messages.
- `preparation.pause()` persists a pause. New dispatches in the active run stop;
  already dispatched requests may finish and are still charged/accounted.
- `preparation.unpause(since?, all_mail?)` ends the pause; `since` sets the start
  date and `all_mail: true` removes it.
- `preparation.resume()` performs one bounded **analysis-only** run, returning
  the status plus `success`, `summary`, and stage `errors`. It does not fetch
  messages or enable recurring automatic processing, and preserves saved pause.
- `preparation.reset_failures(stage, source)` explicitly resets one inactive
  item's retry history. Stage examples are `memory:email` and `task:calendar`.
- `sync.run()` remains the free synchronization operation.

`tasks.dedup_now()` and `tasks.topic_dedup_now()` retain this admission even when
called directly. Paused/busy preparation refusal crosses task dispatch as
`-32020` with a fixed privacy-safe message; inspect `preparation.status()` for
state. Unknown task exceptions remain internal/private.

Normal `update.run` and CLI update use the same bounded run. Standalone memory
batches, task refresh, trainers and maintenance RPCs also use run admission.
Legacy private paid preparation paths without an admitted scope are refused
with guidance to use bounded preparation. Interactive chat is separate and has
a maximum of ten tool rounds per user turn, in addition to the daily budget.

Semantic memory work is admitted by its own origin-bound grant rather than by
its usage label, and the two origins are different contracts: an automatic
grant must match an item admitted to a real run and then faces every check
above, while an interactive one rides the caller's own turn and leaves this
ledger untouched — pause, busy flag, batch allowance and per-source retry state
are the same before and after. The daily dollar budget and company fencing
still apply to both. See [mnemonic decisions](mnemonic-decisions.md).

## The priced corpus inside one explicit run

The milestone 9 corpus runner, `tests/memory/test_mnemonic_corpus_live.py`
(bench `corpus_live_env.py`), runs the ten incidents of
`tests/fixtures/mnemonic/incidents.json` — every case but `malformed_output` —
on one disposable profile under a scratch `$ZYLCH_HOME`. Six of them carry
`caller_class: automatic_observation`, and an automatic grant is refused
outside an admitted item of a real run (journey case 12). So the runner opens
**one explicit preparation run** on that profile (`preparation_run(owner,
explicit=True)`) and drives each automatic case as an admitted item of it: the
observation is seeded as a real, unprocessed mail row and the real
`MemoryWorker.process_email` ingests it — manifest, parent and children as
real rows, `multi_entity_source` included — through the same admission
production applies. The four interactive cases run under the interactive grant
of a real turn (`revocable_turn`), which leaves this ledger untouched. No
case's origin is overridden; the runner's `origin_check` names any case whose
recorded origin differs from the one `mnemonic_cases.build` gives it.

Why one explicit run and nothing else: automatic processing stays off, the
runner never calls `update.run` or `preparation.resume` on the profile, so
nothing but the corpus's own mail rows is ever admitted; the extraction prompt
is stored directly, so no trainer runs; the worker's memory coroutine alone is
invoked, so no task detection, maintenance or ancillary paid call joins the
run. Every dispatch sits behind a durable per-case intent and the runner's
cumulative cap ([spending protection](daily-llm-budget.md#the-corpus-runners-second-bound));
the profile's own `LLM_DAILY_BUDGET_USD=10` refuses underneath. Dry by
default on the scripted transport; `MNEMONIC_CORPUS_EXECUTE=1` with
`ANTHROPIC_API_KEY` in the process environment is the only difference of the
paid run, refused without the key before anything boots. `MNEMONIC_CORPUS_CASE`
re-runs one case (a second intent on purpose), `MNEMONIC_CORPUS_ROOT` names
the scratch home, `MNEMONIC_CORPUS_PROFILE_DIR` reopens a profile,
`MNEMONIC_CORPUS_RECORD_DIR` receives the record and
`MNEMONIC_CORPUS_STUB_EMBEDDER` keeps the bag-of-words embedder on a live run.

## Validation

`tests/services/test_preparation.py` exercises real SQLite transactions,
concurrent run refusal, shared limits, durable backoff, interrupted work,
pause/resume, saved stop causes, provider retry, the start date, uncertain dispatched failures, immutable account identity and
actual MemoryWorker/Storage checkpoint writes with fake semantic extraction.
`tests/services/test_external_analysis.py` runs external batches, the real
pipeline included, against a fake answerer and a controlled clock.
RPC contract and existing memory/task worker suites exercise integration. No
customer analysis or paid upstream call is needed by these tests.
