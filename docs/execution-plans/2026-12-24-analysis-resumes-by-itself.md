---
status: active
---

# Brief and plan — stopped mail analysis starts again by itself## Brief
Intent: a mail analysis ("preparation") stopped by the AI budget or the provider starts again with no person.
Acceptance: (1) a daily-budget stop ends when the budget has room (true today); cap and batch size unchanged;
(2) a provider stop (billing, credits, credentials) is retried at a bounded pace and ends on success;
(3) a person's pause stays until a person ends it; (4) the saved state holds cause and time;
(5) a stop saved by an earlier release does not end at the first start of the new one;
(6) a person ending a pause can give a date; older mail is left alone, and an earlier date brings it back.
Out of scope: notifications (the operator's watch and `cs` read the new fields), caps, models, filters.
## What happens today (paths under `engine/zylch/` unless noted)
The only hard stop is `preparation_state.paused=1`. Writers of it:
- `preparation.pause`, `services/preparation.py:168-174` (`paused=1, 'Paused by user.'`); only product caller
  `rpc/preparation.py:56` (Desktop `PreparationPanel.tsx:104`; also `cs rpc`).
- `/home/mrcalld/releases/mrcall-assignment-c638922/host-daemon-control.py:21` (release activation, 2026-10-08): SQL pause,
  reason "Paused for verified release activation.", refused while a run is active; `:25` restores the whole saved row.
- `engine/scripts/m10_acceptance_budget_controls_sql.py:75`, restore at `:100`; and SQL by hand.

What ends it: **nothing in the product** writes `paused=0`. `services/preparation.py:123` refuses every non-explicit run, so
each daemon tick (`rpc/server_ws.py:297,336`; 5 minutes on Café 124) is refused. `preparation.resume` (`rpc/preparation.py:60`)
runs one batch and keeps the flag. This is why the pause never ended.

A daily-budget stop already ends by itself: it writes only `stop_reason` (`services/preparation.py:322-328,356-358`), blanked by
the next run (`:134`). What is wrong is the saved cause: one text, `_BUDGET_STOP` (`:16`), is written for every `BudgetError`,
including `PreparationStopped` (`:23`), a pause or batch limit met mid-run.

Café 124 (profile Gn9I…), read 2026-12-24: `paused=1, running=0, item_limit=25, attempted=3, completed=1, failed=1`,
`started=2026-10-21 17:05:20 UTC`, `stop_reason='AI budget or billing unavailable; review spending status before resuming.'`
Every dispatch reserves before it sends (`llm/client.py:323,367`). The last reservation (`memory.extract`, made 17:05:34)
settled at 17:06:20 and no other followed; the run stopped at about 17:06:21. This excludes a provider refusal, the daily cap
(USD 7.93 of 20; `llm/budget.py:196-198`) and a pricing fault (later calls ran). Two readings remain, which the data cannot tell
apart:

1. a pause or SQL stop during the item, whose reason `services/preparation.py:356-358` then overwrote;
2. a local `BudgetError` before a reservation, with the pause set at another time (a later `pause()` would have replaced the
   text, so: before an explicit resume, or by SQL that left the reason alone).

Who paused is not recorded. In neither reading did the daily budget set the flag.

## Change
1. `preparation_state` gains `stop_cause` (`person|budget|provider|engine`, or empty), `stop_code`, `stopped_at`, `retry_at`,
   `analyze_since` (the `PRAGMA table_info`/`ALTER TABLE` pattern used for `dispatched`). `status()` returns them; `paused=1`
   with no cause reads `person`, time unknown.
2. **True cause of every local refusal.** `BudgetError` (`llm/budget_pricing.py:20`) gets a `code`; `bounded_item` saves that
   code and the refusal's own message, never `_BUDGET_STOP`, and leaves a `PreparationStopped` reason untouched. Covered:
   request bounds (`llm/openrouter_pricing.py:148-178`), lasting pricing fault in the pre-check
   (`services/process_pipeline.py:339-342`), unavailable ledger (`llm/budget.py:100`), unreadable `.env` (`:54,57`), settlement
   overrun (`:293-296`).
3. Only the context bound (`llm/openrouter_pricing.py:156-161`) belongs to one mail: it counts as that mail's failure even
   before its first dispatch (`services/preparation.py:292-297`), so the queue moves on. Configuration, charged to no mail: the
   output-limit refusals (`:147-153`, same for every mail of a stage), the model with no price (`:172-173`), the Sonnet 5
   sampling rule (`:174-178`).
   The refusals in `llm/k3_reasoning.py:56-69,124-186` are configuration too: charged to no mail, `cause=engine`.
4. **Provider refusal** (401/402/403/429 on `OpenRouterHTTPError` or `anthropic.APIStatusError`, MrCall auth/credit,
   spent-credit and sign-in raises, and Anthropic's 400 that names a low credit balance, code `provider_credits`): one
   classifier beside `provider_rejection`, applied at the dispatch `except`
   (`llm/client.py:400`); `cause=provider`, batch ends. It never counts against a mail: not against the refused one, even after
   a paid call for it, nor against the items the refusal interrupts. The next run that reaches the refused mail passes it
   over once, so a refusal of that one request does not hold the others. The hourly pace bounds what is paid again. The money set aside is released for a refused
   direct call (`:412-413,453-466`); an `OpenRouterHTTPError` keeps it (`:459-460`), and it weighs on the cap for one hour
   (`llm/budget.py:33`).
5. While `cause=provider`, at most once an hour (`retry_at`) run the free account check (`llm/openrouter_client.py:152-195`, via
   `check_transport`) and start paid work only when it passes. Direct Anthropic has no free check showing missing credit
   (`llm/preflight.py`): there, one item an hour tries, charged only as in change 4. A person's explicit run ignores the wait.
6. The wait gates the AI stages only, beside the pre-flight (`process_pipeline.py:366-382`), not `preparation_run`, which wraps
   the whole pipeline including mail sync (`:143-144`). Sync goes on.
7. Budget behaviour is unchanged; only `cause=budget` is saved, also by the pre-check.
8. A settled paid call that was sent after the stop was saved, or an unpaused tick with nothing pending, clears cause, code, time and `retry_at`. A run never
   overwrites or clears a person's cause.
9. New `preparation.unpause(since=None, all_mail=False)` (RPC, preload, "Resume automatic analysis" button with an optional date; `cs rpc`
   reaches it). The scheduled operator of a clone can call it too while cs-kernel's cron deny list and
   `DENIED_RPC` name only `preparation.resume` (up to v0.77.1); the next kernel version adds it. No start date exists today: `--days` and `sync.run` bound the
   fetch, the batch size a count. `since` is saved as `analyze_since`; a call without it keeps the saved date, and only `all_mail` removes it.
10. `since` bounds `Email.date` in `unprocessed_email_filters` (`storage/storage.py:433`, both pickers), in the pending counts
    and ETA (`rpc/preparation.py:28-31`, `rpc/methods.py:1300-1303`) and in `blocking_work`'s unprocessed set
    (`memory/join.py:126`), else a half-done old mail would block a memory join its drain never picks up. Older mails keep empty
    processing marks, so an earlier date brings them back; status reports how many are left out. Mail only: other channels have
    nothing pending at Café 124.
11. No migration writes `paused`: existing paused rows, Café included, stay paused (acceptance 5).
12. Same change: add the new columns to `engine/scripts/m10_acceptance_budget_controls_sql.py` (`SCHEMA`, `COLUMNS`; `:57-58`
    refuses extra ones); update `engine/docs/features/bounded-preparation.md` and `daily-llm-budget.md`. One milestone, one owner, no dependency change.

## Tests that fail today (real SQLite, fake transport; `engine/tests/services/test_preparation.py`)
- Café 124 shape: one item done, the next refused before any reservation by its context bound. Saved code and message are that
  refusal's, the item counts a failure, and the next run reaches the item after it (today: budget text, no failure, same item
  first).
- Pause during an admitted item: reason stays the person's (today: budget text).
- Ledger, `.env`, pricing fault: each saves its own code; a budget stop saves `budget` and a time.
- OpenRouter 402, then check failing: one paid call, no failure on a never-paid mail, no paid call until the check passes, at most
  one check an hour, mail sync still runs; passing check: work restarts and the cause clears.
- Direct Anthropic 401: one item per hour, not the whole batch; no mail is charged.
- `unpause` lets an automatic run start; an old-schema paused row stays paused and reads `person`.
- `unpause(since)`: only newer mail is sent, counted and waited for by a join; a call with no date keeps it, `all_mail`
  takes the older.

## Proof on a real engine, and rollback
Provider half: a temporary local profile on the real engine with a few test mails and a USD 0.10 daily cap. With an invalid key
it stops with `cause=provider` and the true code; put a valid key in its settings and, with no resume command, the next hourly
check lets analysis start and clears the cause; spend at most USD 0.10. On Café 124, after release: read `paused=true`,
`cause=person`, no new preparation rows in `llm_usage`; then run `preparation.unpause` with the date the operator chooses and
see only mail from that date analysed.

## Rollout, and return to dev88
1. Both clones run the cs-kernel version that denies `preparation.unpause` to the scheduled operator (the one after v0.77.1)
   before this engine release goes live.
2. The release script on the host, `host-daemon-control.py`, saves and restores the new `preparation_state` columns (seen
   by the reviewer on a database made by `5a298da7`). It refuses to pause a profile that is already paused, so on Café 124
   it cannot end the stop: `preparation.unpause` does.
3. Before any return to dev88, pause the analysis: dev88 ignores the new columns, so it ignores the start date and takes
   the older mail again. Then return the units to the previous release.

## Cost of the Café 124 backlog
1,787 mails lack task analysis: 616 sent by us, 479 automatic, at most 692 written by people in 459 conversations (1,826 lack
memory analysis). What today's code sends to the paid model: automatic and people's mail, one memory analysis each plus one task
call per conversation they end. Ours: no memory call (`workers/memory.py:470`), a task call only if addressed to ourselves
(`workers/task_creation_email.py:153-257`). Unit costs from `llm_usage`, 10-07 to 10-21, `kimi-k3`: memory USD 53.58 over 324
mails not ours = **0.165 a mail**; task detection USD 11.59 over 373 calls = **0.031 a call**.

| Restart from (mails stored since) | Memory / task calls | USD, everything | Days at USD 20 |
|---|---|---|---|
| 24 December (10, as of 12:56 UTC) | 6 / 6 | about 1 | same day |
| 1 December (703) | 503 / 381 | about 95 (75-115) | about 6 |
| 21 October (1,813) | 1,145 / 841 | about 215 (170-260) | about 14 |
| No date (whole backlog) | 1,176 / 841 | about 220 (170-265) | about 14 |

People only, whole backlog: up to 692 / 459, about USD 130 (100-155), about 8 days. Days include about USD 4 a day of new mail
(people only: 2.5). The engine's own automatic flag marks only 300 mails, fewer than the 479 above. Replies and chat share the
cap; today's prices may differ. Not proposed here: skipping automatic mail before the paid calls would save about USD 90 of 220.
