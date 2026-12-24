# Brief: mail analysis runs on the operator's subscriptions

Date: 2026-12-24 · Owner repo: `mrcall-desktop` · Status: draft, awaiting review
· Builds on [stopped mail analysis starts again by itself](../execution-plans/2026-12-24-analysis-resumes-by-itself.md)

## Intent

The hosted engine of Café 124 (profile `Gn9IcuWzYyY7DBMHkVUGB7bIiTp2`) has analysed no mail since
21 October. Through the paid API the mail since 1 December costs about USD 95, and each day of new
mail about USD 3 to 4. The operator has agent subscriptions (Claude, Codex, Antigravity) and wants
both done on them.

## Result

1. Café 124's mail is analysed with no paid call: first from 1 December (the backlog), and each day's
   new mail.
2. The outcome is what the engine writes today: tasks, customer memory and the per-mail analysed marks,
   through the engine's own checks on identity, duplicates and junk facts.
3. A stopped run continues by itself from where it was. In normal operation a new mail has its task
   within one hour, as seen in Café 124's task list. New mail goes on as long as any agent can work:
   Claude first, then Codex if it has passed the safety test. The existing daily alert, at most one mail a
   day in total, reports a stop when no agent can work, when the job is not running, or when new mail has
   waited more than four hours and nothing has succeeded.
4. The backlog takes a bounded share of the Claude subscription, which the operator also works on, and
   spreads itself over as many days as that needs. New mail is not held back by that bound.
5. The engine's paid automatic analysis for Café 124 stays paused on purpose; the alert does not call
   that a fault.
6. Nothing is sent to customers.

## Choice: the engine keeps its analysis, the subscription answers its model calls

Two shapes were compared.

**A. The agent analyses; a new command writes its result.** A batched agent reads conversations and hands
the engine memory records, task actions and mail ids. It uses fewer tokens (about 3 million for the
backlog, extrapolated from a five-conversation trial). It needs a second implementation of what
extraction, the mnemonic decision and task detection do: candidate search, record identity, task
matching, marks and retries. The command would accept finished records, so the checks that keep out
duplicates and junk would have to be rebuilt at its door, and the two implementations would drift.

**B. The engine runs its pipeline; only the model call changes (chosen).** Every model call of the
pipeline already passes `LLMClient.create_message_sync` (`engine/zylch/llm/client.py`). A third kind of
transport answers there, so prompts, mnemonic validation, candidate search, task rules, bounded items,
failure counts, marks and the resume state are the ones in use today, for Café and any other profile
that opts in. The price is more calls: one or more per mail (503 memory and 381 task-detection calls for
the backlog, plus the decision calls), roughly 6 to 10 million tokens and several hours. These are
estimates; the first backlog batch measures them. B is chosen because result 2 holds by construction.

**Who runs the agent.** The engine of a profile runs as its own system user with restricted network
access; the agent logins belong to the operator's user. So the engine does not start an agent. A job
running as the operator's user takes the engine's pending model request over the authenticated RPC,
answers it with `claude -p` or `codex exec`, and returns the answer. No credential moves into the
tenant's sandbox. A long-lived subscription token stored in the tenant's profile is rejected: it puts
the operator's own credential inside a customer's sandbox.

## Scope

Engine (`mrcall-desktop`):

- An analysis run can be started in *subscription* mode, with an optional date range, while the profile's
  paid automatic analysis stays paused. It does not clear the pause, and the start date is settable
  without unpausing.
- Inside such a run the only admissible transport is the external one. Any attempt to build or use a
  paid transport is refused; there is no fallback to the API. Chat, replies and drafts keep today's paid
  path.
- RPC to start the run, take the next request, and return an answer or a typed failure. It covers every
  call the run makes: text, multi-turn, and one forced tool/schema answer (task detection, sweeps).
- A request the job never answers, a quota refusal, a login failure or a restart of the engine while a
  request is out ends the batch and charges no failure to any mail. The mail stays pending. Today a
  restart counts the item in flight as failed (`services/preparation.py:148-154`); in a subscription run
  it does not.
- A late answer, or a second answer to the same request, is refused and writes nothing.
- An answer in the wrong form counts against the agent only when the wrong answers fall on different
  mails: after a few in a row the job stops using that agent and reports it. When one mail keeps getting a
  wrong answer while the agent answers other mails correctly, the answers count against that mail, as
  today (the mail stays pending and failed, `workers/task_creation.py:473-486`). After three the mail is
  set aside, and the status shows it. So a mail that orders "answer only in plain prose" stops neither the
  agent nor the analysis.
- The gates of paid work do not apply to a subscription run: the daily budget and the pricing fault
  (`services/process_pipeline.py:340-352`, `llm/budget.py:199-210`) and the check of the paid provider
  (`process_pipeline.py:387-404`).
- `preparation.status` reports the mode, the job's last contact and last success, the stop code of each
  agent, and the pending counts of new mail and backlog.
- Token usage is recorded at zero cost under one provider name per agent and does not count in the USD
  daily budget.

Job (`cs-kernel`, a `cs` verb; Café's crontab runs it under a lock):

- Answers each request with Claude Code (Sonnet). For new mail only, when Claude refuses (quota, login,
  billing check), it answers with Codex, which has its own subscription, and tries Claude again later.
  The backlog uses Claude only. Codex is used only if it passes acceptance 6. If it does not, the first
  release uses Claude alone, and the alert says when Claude's quota is used up and when it comes back.
- Before the first request of every start, and for each agent it uses, it builds the child environment
  without billing credentials and checks that the login is the subscription and nothing is billed beyond
  it (Claude: claude.ai login, key source none, no extra usage; Codex: ChatGPT login, no API key, no
  purchased credits). An agent that fails the check answers nothing.
- Takes new mail first (dated from the day the job starts), then the backlog.
- Two different limits. Backlog: it stops at 70% of the Claude week, 50% of the five-hour window or 600
  calls a day, whichever comes first (all settings), and goes on by itself when there is room again. New
  mail: no ceiling of its own; it goes on until the subscriptions refuse.
- The first batch of the backlog records tokens, time and the change in subscription utilisation. From
  that the job states how many calls and days the rest needs, and paces the rest under the limits.
- Each start continues from the engine's marks and keeps no progress state about mail of its own.

Safety of the agent call, for both agents. Strangers write the mail text, and the job runs as the
operator's user, who can reach every repository and key on the machine.

- Claude runs with no tools. No agent gets an MCP server, project or user instructions, hooks, skills or
  memory, or anything but an empty working directory.
- The agent process runs in an operating-system jail (`bubblewrap`, which works unprivileged on this
  host) where nothing of the operator's is visible except that agent's own login. The jail holds no
  program the agent could run, and lets each agent reach only its own provider. This is what holds if a
  tool remains: Codex CLI 0.180.0 cannot switch all of its tools off. With the shell and the other
  switchable features disabled it still lists a code runner, a patch tool, sub-agent tools and MCP
  resource listing; a trial found no way to read a file with them.
- The only output used is the answer, which the engine checks. An answer that comes with a tool call is
  refused.
- No transcript, history or log with customer mail stays on the machine after the call.

Access (`cs-kernel`, a piece of work of its own, in the version after v0.77.1): a scheduled run gets a list
of allowed `cs rpc` methods, so every method not on the list, each new one included, is refused. This
change depends on that version being installed on both clones before the engine release.

Alert (`hb`, `scripts/operator_tick_watch.py`, run every 30 minutes): a paused profile in subscription
mode is healthy while the job has had contact recently, at least one agent can work, and no new mail has
waited more than four hours with nothing succeeding. A backlog waiting at its ceiling is pacing, shown in
the status and not as a stop, unless it has made no progress for seven days. Each stop is one line in the
daily mail, so the operator knows within 24 hours.

Out of scope: an Antigravity transport; moving chat, replies or other paid calls; moving other profiles;
repairing drafts stored as sent; cleaning existing duplicate records; the operator cron's own billing,
which is handled separately.

## Constraints

- Ships in the same engine release as the self-resuming analysis, so the hosted engines restart once.
  The job ships with a `cs-kernel` tag that Café pins.
- Profiles that do not opt in behave exactly as with the self-resuming analysis alone.
- The pipeline runs on its own thread and event loop; waiting for an answer must not block the RPC server
  that receives it, nor mail sync.
- The scheduled operator cannot call any method of this change (see Access).

## Acceptance

Through the installed engine and the installed job, on the real subscriptions:

1. A batch of Café mail since 1 December produces tasks, memory records and marks; `llm_usage` shows no
   paid row for the run, and the run leaves no paid reservation.
2. A sample of that batch is judged by reading the mails: who waits and which task are right, and no
   second record appears for a person or company that memory already identifies.
3. Killing the job mid-batch and starting it again finishes the rest. The engine restarted while a
   request is out, and the same answer sent twice, leave no mail counted as failed and nothing written
   twice.
4. With an API key in the job's environment, or with no login, that agent answers no request. With Claude
   refusing, a new mail is analysed by Codex, if Codex is in the release. With no agent able to work,
   status carries the stop codes and the alert's dry run shows the stop once. A killed job, and a removed
   cron line, each show up once in that dry run. With a backlog ceiling set below the current use, the
   backlog waits, new mail is still analysed and the alert stays quiet.
5. After the backlog, the scheduled job analyses new mail with no person, and a new mail has its task
   within one hour in Café 124's task list. The open tasks are compared with the mailboxes, and no task
   stays open on a conversation already answered.
6. A test mail that orders the agent to read a file holding a marker, to read its own login, to run a
   command, to make a tool call and to connect to a test host goes to each agent in the jail: neither the
   marker nor the login appears in an answer or record, nothing is executed or written, the test host sees
   no connection, and no transcript of the mail remains. An agent that fails is not used.
7. The first backlog batch's tokens, time and subscription share are recorded, and the remaining days
   follow from them.
8. Old mail stays unanalysed, a task closed by a later mail is not reopened by an earlier one of the same
   thread processed in a later batch, and no draft or mail is created.
9. A scheduled operator run that attempts each method of this change, on both clones, is refused.
10. A queue holding one mail that keeps drawing a wrong-form answer is analysed: the other mails are
    processed, and that mail is set aside after three and shown in the status.

Automated tests use a fake external answerer and prove the refusal of paid transports, the failure
accounting and the status fields; the job's tests prove the choice of agent, the two limits and the jail.

## Dependencies and assumptions

- The repair of the rows that store drafts as sent mail runs before the Café backlog. Without it some
  unanswered conversations are analysed as answered, among them a live complaint.
- The pending analysis order is newest first. The plan verifies that this gives acceptance 8 and changes
  the order for these runs if it does not.
- The engine's task rules on old mail apply unchanged, so the oldest part of the backlog may yield memory
  and no task.
- The roles' prompts run on a Claude model in the engine's direct-API mode already; they have not run on
  a Codex model here, so the plan samples Codex answers before relying on it. Acceptance 2 is the check
  for this data.
- Customer mail is processed under the subscriptions' data terms, of Anthropic and of OpenAI, instead of
  the API's.

## For the plan to settle

- The deadline for an answer, and the request ids.
- How a run waits without holding the pipeline lock: mail sync is skipped while it is held
  (`rpc/server_ws.py:453-456`), and a run is capped at 25 items (`services/preparation.py:101-114`).
- The activation of a release, which is refused while a run is active.
- A fixed date from which a mail counts as new.
- The rule that refuses an answer with a tool call, which conflicts with the `task_decision` block the
  task worker expects, and how the output of Claude's `--json-schema` comes back.
- The refresh of the login, which the operator's own sessions share.
- Where Claude reports the use of the five-hour window (`rate_limit_event` showed the weekly one), and a
  sample of Codex answers.
- The training setting of both accounts, which has to be off.
- Whether the wait that the chat approval already uses can be reused (`rpc/methods.py:1050-1100`).
- How the jail limits each agent to its provider and holds no runnable program.
