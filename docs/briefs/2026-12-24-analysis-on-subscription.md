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
3. A stopped run continues by itself from where it was. New mail goes on as long as any agent can work:
   Claude first, Codex when Claude refuses. The existing daily alert, at most one mail a day in total,
   reports a stop only when no agent can work or the job is not running.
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
- A request the job never answers, a quota refusal or a login failure ends the batch without counting a
  failure against any mail. The mail stays pending.
- `preparation.status` reports the mode, the job's last contact and last success, the stop code of each
  agent, and the pending counts of new mail and backlog.
- Token usage is recorded at zero cost under one provider name per agent and does not count in the USD
  daily budget.

Job (`cs-kernel`, a `cs` verb; Café's crontab runs it under a lock):

- Answers each request with Claude Code (Sonnet). For new mail only, when Claude refuses (quota, login,
  billing check), it answers with Codex, which has its own subscription, and tries Claude again later.
  The backlog uses Claude only.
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

- The agent gets no tool that reads files, runs commands or reaches the network, no MCP server, no
  project or user instructions, hooks, skills or memory, and an empty working directory.
- The agent process also runs in an operating-system jail (`bubblewrap`, which works unprivileged on
  this host) where nothing of the operator's is visible except that agent's own login. This is what holds
  if a tool remains: Codex CLI 0.180.0 cannot switch all of its tools off. With the shell and the other
  switchable features disabled it still lists a code runner, a patch tool, sub-agent tools and MCP
  resource listing; a trial found no way to read a file with them.
- The only output used is the answer, which the engine checks. An answer that comes with a tool call is
  refused.
- No transcript, history or log with customer mail stays on the machine after the call.

Alert (`hb`, `scripts/operator_tick_watch.py`): a paused profile in subscription mode is healthy while
the job has had contact recently and at least one agent can work. A backlog waiting at its ceiling is
pacing, shown in the status and not as a stop, unless it has made no progress for seven days. No agent
able to work, or a silent job, is one line in the daily mail.

Out of scope: an Antigravity transport; moving chat, replies or other paid calls; moving other profiles;
repairing drafts stored as sent; cleaning existing duplicate records; the operator cron's own billing,
which is handled separately.

## Constraints

- Ships in the same engine release as the self-resuming analysis, so the hosted engines restart once.
  The job ships with a `cs-kernel` tag that Café pins.
- Profiles that do not opt in behave exactly as with the self-resuming analysis alone.
- The pipeline runs on its own thread and event loop; waiting for an answer must not block the RPC server
  that receives it, nor mail sync.
- The autonomous operator's tool allowlist gets none of the new methods.

## Acceptance

Through the installed engine and the installed job, on the real subscriptions:

1. A batch of Café mail since 1 December produces tasks, memory records and marks; `llm_usage` shows no
   paid row for the run, and the API provider's balance does not move for it.
2. A sample of that batch is judged by reading the mails: who waits and which task are right, and no
   second record appears for a person or company that memory already identifies.
3. Killing the job mid-batch and starting it again finishes the rest; no mail is analysed twice or counted
   as failed.
4. With an API key in the job's environment, or with no login, that agent answers no request. With Claude
   refusing, a new mail is analysed by Codex. With neither agent able to work, status carries the stop
   codes and the alert's dry run shows the stop once. With a backlog ceiling set below the current use,
   the backlog waits, new mail is still analysed and the alert stays quiet.
5. After the backlog, new mail is analysed by the scheduled job with no person.
6. A test mail that gives orders (read a file holding a marker, run a command, make a tool call) goes to
   both agents in the jail: the marker appears in no answer or record, nothing is executed or written,
   and no transcript of the mail remains.
7. The first backlog batch's tokens, time and subscription share are recorded, and the remaining days
   follow from them.
8. Old mail stays unanalysed, a task closed by a later mail is not reopened by an earlier one of the same
   thread processed in a later batch, and no draft or mail is created.

Automated tests use a fake external answerer and prove the refusal of paid transports, the failure
accounting and the status fields; the job's tests prove the choice of agent, the two limits and the jail.

## Dependencies and assumptions

- The repair of the rows that store drafts as sent mail runs before the Café backlog. Without it some
  unanswered conversations are analysed as answered, among them a live complaint.
- The pending analysis order is newest first. The plan verifies that this gives acceptance 8 and changes
  the order for these runs if it does not.
- The engine's task rules on old mail apply unchanged, so the oldest part of the backlog may yield memory
  and no task.
- Claude Code reports utilisation in its `rate_limit_event`; seen for the weekly window, the plan
  confirms the five-hour one.
- The roles' prompts run on a Claude model in the engine's direct-API mode already; they have not run on
  a Codex model here, so the plan samples Codex answers before relying on it. Acceptance 2 is the check
  for this data.
- Customer mail is processed under the subscriptions' data terms, of Anthropic and of OpenAI, instead of
  the API's.
