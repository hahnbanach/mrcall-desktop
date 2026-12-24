# Brief: mail analysis runs on the operator's subscription

Date: 2026-12-24 · Owner repo: `mrcall-desktop` · Status: draft, awaiting review
· Builds on [stopped mail analysis starts again by itself](../execution-plans/2026-12-24-analysis-resumes-by-itself.md)

## Intent

The hosted engine of Café 124 (profile `Gn9IcuWzYyY7DBMHkVUGB7bIiTp2`) has analysed no mail since
21 October. Through the paid API the mail since 1 December costs about USD 95, and each day of new
mail about USD 3 to 4. The operator has a Claude subscription and wants both done on it.

## Result

1. Café 124's mail is analysed with no paid call: first the mail since 1 December, then each day's new mail.
2. The outcome is what the engine writes today: tasks, customer memory and the per-mail analysed marks,
   through the engine's own checks on identity, duplicates and junk facts.
3. A stopped run continues by itself from where it was. When it cannot (quota ceiling reached or quota
   used up, login expired, an API key or other billing credential in the environment, the job not
   running), the operator is told by the existing daily alert, at most one mail a day in total.
4. The job takes a bounded share of the subscription, which the operator also works on.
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
the backlog, plus the decision calls), an estimated 6 to 10 million tokens and several hours. Both
figures are estimates the plan replaces with a measurement on the first batch. B is chosen because
result 2 holds by construction.

**Who runs `claude`.** The engine of a profile runs as its own system user with restricted network
access; the Claude login belongs to the operator's user. So the engine does not start `claude`. A job
running as the operator's user takes the engine's pending model request over the authenticated RPC,
answers it with `claude -p`, and returns the answer. No credential moves and no sandbox is opened. The
alternative, a long-lived subscription token stored in the tenant's profile, puts the operator's own
credential inside a customer's sandbox and is rejected.

## Scope

Engine (`mrcall-desktop`):

- An analysis run can be started in *subscription* mode, with an optional start date (`since`), while the
  profile's paid automatic analysis stays paused. It does not clear the pause, and `since` is settable
  without unpausing.
- Inside such a run the only admissible transport is the external one. Any attempt to build or use a
  paid transport is refused; there is no fallback. Chat, replies and drafts keep today's paid path.
- RPC to start the run, take the next request, and return an answer or a typed failure. It covers every
  call the run makes: text, multi-turn, and one forced tool/schema answer (task detection, sweeps).
- A request the job never answers, a quota stop or a login failure ends the batch without counting a
  failure against any mail. The mail stays pending.
- `preparation.status` reports the mode, the job's last contact, its last success, its stop code and the
  pending count since the start date.
- Token usage is recorded at zero cost under its own provider name and does not count in the USD daily
  budget.

Job (`cs-kernel`, a `cs` verb; Café's crontab runs it under a lock):

- Uses Claude Code with Sonnet, no tools, no MCP servers, no user or project settings, no saved session.
  Mail text is untrusted input to a model that can do nothing but answer.
- Builds its child environment without billing credentials, and before the first request of every start
  checks that the login is a claude.ai subscription, that the key source is none and that extra usage is
  not in use. Any failure is a typed stop; no request is answered.
- Reads the quota utilisation Claude Code reports with each answer and stops at a ceiling: by default
  70% of the week or 50% of the five-hour window, and at most 600 calls a day. All three are settings.
- Each start continues from the engine's marks and keeps no progress state of its own.

Alert (`hb`, `scripts/operator_tick_watch.py`): a paused profile in subscription mode is healthy while the
job reports no stop code and has had contact recently; otherwise it is one line in the daily mail.

Out of scope: Codex and Antigravity transports; moving chat, replies or other paid calls; moving other
profiles; repairing drafts stored as sent; cleaning existing duplicate records; the operator cron's own
billing, which is handled separately.

## Constraints

- Ships in the same engine release as the self-resuming analysis, so the hosted engines restart once.
  The job ships with a `cs-kernel` tag that Café pins.
- Profiles that do not opt in behave exactly as with the self-resuming analysis alone.
- The pipeline runs on its own thread and event loop; waiting for an answer must not block the RPC server
  that receives it, nor mail sync.
- The autonomous operator's tool allowlist gets none of the new methods.

## Acceptance

Through the installed engine and the installed job, on the real subscription:

1. A batch of Café mail since 1 December produces tasks, memory records and marks; `llm_usage` shows no
   paid row for the run, and the provider's balance does not move for it.
2. A sample of that batch is judged by reading the mails: who waits and which task are right, and no
   second record appears for a person or company that memory already identifies.
3. Killing the job mid-batch and starting it again finishes the rest; no mail is analysed twice or counted
   as failed.
4. With an API key in the job's environment, with no login, and with a ceiling set below the current use,
   no request is answered, status carries the matching stop code and the alert's dry run shows it once.
5. After the backlog, new mail is analysed by the scheduled job with no person.
6. Old mail stays unanalysed, a task closed by a later mail is not reopened by an earlier one of the same
   thread processed in a later batch, and no draft or mail is created.

Automated tests use a fake external answerer and prove the refusal of paid transports, the failure
accounting and the status fields.

## Dependencies and assumptions

- The repair of the rows that store drafts as sent mail runs before the Café backlog. Without it some
  unanswered conversations are analysed as answered, among them a live complaint.
- The pending analysis order is newest first. The plan verifies that this gives acceptance 6 and changes
  the order for these runs if it does not.
- The engine's task rules on old mail apply unchanged, so the oldest part of the backlog may yield memory
  and no task.
- Claude Code reports utilisation in its `rate_limit_event`; seen for the weekly window, the plan confirms
  the five-hour one.
- Quality: the roles' prompts run on a Claude model in the engine's direct-API mode already; acceptance 2
  is the check for this data.
- Customer mail is processed under the subscription's data terms instead of the API's.
