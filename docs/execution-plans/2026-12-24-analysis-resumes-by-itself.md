---
status: draft — awaiting review
---

# Brief and plan — stopped mail analysis starts again by itself
## Brief
Intent: a mail analysis ("preparation") stopped by the AI budget or the provider starts again with no person.
Acceptance: (1) a daily-budget stop ends when the budget has room; cap and batch size unchanged;
(2) a provider stop (billing, credits, credentials) is retried at a bounded pace and ends on success;
(3) a person's pause stays until a person ends it; (4) the saved state holds cause and time;
(5) a stop saved by an earlier release does not end at the first start of the new one;
(6) a person ending a pause can give a date; older mail is left alone, and an earlier date brings it back.
Out of scope: notifications (the operator's watch and `cs` read the new fields), caps, models, filters.
## What happens today (paths under `engine/zylch/` unless noted)
The only hard stop is `preparation_state.paused=1`. Everything that can set it:
- `preparation.pause`, `services/preparation.py:168-174`, writing `paused=1, 'Paused by user.'`. Its only product caller is RPC
  `rpc/preparation.py:56` (Desktop: `PreparationPanel.tsx:104`; also `cs rpc`).
- SQL from outside the product: by hand, or `engine/scripts/m10_acceptance_budget_controls_sql.py:75` (acceptance run; restores at
  `:100`). No other `paused` writer exists in any release on the host.

What ends it: **nothing in the product** writes `paused=0`. `services/preparation.py:123` refuses every non-explicit run, so each daemon
tick (`rpc/server_ws.py:297,336`; 5 minutes on Café 124) is refused. `preparation.resume` (`rpc/preparation.py:60`) runs one batch and
keeps the flag. This is the cause.

Budget and provider stops write only `stop_reason` (`services/preparation.py:322-328,356-358`), blanked by the next run (`:134`). One
text, `_BUDGET_STOP` (`:16`), is written for any `BudgetError`: daily budget (`llm/budget.py:198`), provider HTTP error
(`llm/openrouter_client.py:28`), spent credit (`:183,195`, `llm/bounded_proxy.py:240`), sign-in (`bounded_proxy.py:156`), and also
`PreparationStopped`, a `BudgetError` subclass (`services/preparation.py:23`): a pause or batch limit met mid-run.

Café 124 (profile Gn9I…), stored values read 2026-12-24: `paused=1, running=0, item_limit=25, attempted=3, completed=1, failed=1`,
`started=2026-10-21 17:05:20 UTC`, `stop_reason='AI budget or billing unavailable; review spending status before resuming.'` Why that text
is wrong about 10-21:
- the day's `llm_usage` totals USD 7.93 against a cap of 20, and `reserve` raises only above the cap (`llm/budget.py:196-198`); no
  unsettled reservation exists for 16:55-17:40. Last call 17:06:20.
- a budget stop never writes `paused` (`services/preparation.py:322-328`).
- a pause on an idle engine would still read "Paused by user.". A pause during a run is overwritten: the next dispatch raises the saved
  reason as `PreparationStopped` (`:237`) and `:356-358` replaces it.
So the flag came from a pause call or SQL, not from the budget. Who and when is unrecorded (no logs). Not excluded: an earlier pause, then
an explicit resume at 17:05 that met a provider error.

Budget and provider can be told apart by type and status at dispatch, not at `bounded_item`. Budget: `DailyBudgetExceeded` (the pre-check,
`services/process_pipeline.py:343`, raises plain `BudgetError`). Provider: 401/402/403/429 on `OpenRouterHTTPError` or
`anthropic.APIStatusError`, MrCall auth/credit errors, and the plain `BudgetError`s above, which need their own class. Also:
direct-Anthropic refusals are not `BudgetError`, so they fail item after item; a refused OpenRouter call counts as an item failure (3
suspend it); the free pre-flight (`process_pipeline.py:376-382`) saves nothing.
## Change
1. `preparation_state` gains `stop_cause` (`person|budget|provider|''`), `stopped_at`, `retry_at`, added with the `PRAGMA
   table_info`/`ALTER TABLE` pattern already used for `dispatched`. `status()` returns them; a row with `paused=1` and no cause reads
   `person`, time unknown.
2. `bounded_item` handles `PreparationStopped` before `BudgetError`: no overwrite.
3. New `ProviderStopped(BudgetError)` and one classifier beside `provider_rejection` in `llm/client.py`. Inside a preparation run the
   dispatch `except` (line 400) converts a classified refusal into it, so the batch ends; the item is not charged a failure.
   Credit/sign-in raises and the pre-flight use it. 5xx and timeouts keep today's item backoff.
4. Budget: no flag, `cause=budget`, also from the pre-check. The next tick asks again, which is free.
5. Provider: `cause=provider`, `retry_at=now+60 min`; `preparation_run` refuses non-explicit runs until then (at most 24 attempts a day).
   A person's explicit run ignores it.
6. A settled paid call, or an unpaused tick with nothing pending, clears cause, time and `retry_at`. `stopped_at` keeps the first time of
   a cause. A run never overwrites or clears a person's cause.
7. New `preparation.unpause(since=None)` (RPC, preload, "Resume automatic analysis" button with an optional date, shown when paused; `cs
   rpc` reaches it, the autonomous operator's allowlist does not). No start date exists today: `--days` and `sync.run` bound the fetch,
   the batch size a count. `since` is saved as `analyze_since` and applied to `Email.date` in `unprocessed_email_filters`
   (`storage/storage.py:433`), which both pickers use. No date clears it: everything is analysed. Older mails keep empty processing marks;
   `status()` returns the date and how many are left out. It bounds mail only (other channels have nothing pending at Café 124).
8. No migration writes `paused`. Existing paused rows, Café included, stay paused (acceptance 5).
9. Update `engine/docs/features/bounded-preparation.md` and `daily-llm-budget.md`. One milestone, one owner. No dependency change.
## Tests that fail today (`engine/tests/services/test_preparation.py`, real SQLite, fake transport)
- Pause during an admitted item: reason stays the person's (today: budget text).
- Daily budget exhausted, then room: `status` shows `budget` and a time; next non-explicit run works and clears it (today: no cause or
  time).
- 402 from OpenRouter and 401 from direct Anthropic: one request, `provider`, no item failure; a run before `retry_at` sends nothing;
  after it, success clears (today: failures counted, no pacing).
- `unpause` lets an automatic run start (today: no such method).
- A paused row in the old schema stays paused after upgrade and reads `person`.
- `unpause(since)` sends only newer mail, older stays unmarked; a later call with no date takes it.

## Proof on a real engine, and rollback
On a non-Café hosted OpenRouter profile, through the daemon tick only: set the daily budget near today's spend, see `cause=budget`,
restore it, see the next tick analyze and clear the cause. Then an invalid key: `provider`, one attempt per hour; restore the key, see it
clear. On Café 124, read-only: `paused=true`, `cause=person`, no new preparation rows in `llm_usage`. Unpausing it, and from which date,
is the operator's decision. Rollback: return the units to the previous release, which ignores the new columns.
## Cost of the Café 124 backlog
1,787 mails lack task analysis: 616 sent by us, 479 automatic, at most 692 written by people in 459 conversations (1,826 lack memory
analysis). What today's code sends to the paid model: automatic and people's mail, one memory analysis each plus one task call per
conversation they end. Ours: no memory call (`workers/memory.py:470`), a task call only if addressed to ourselves
(`workers/task_creation_email.py:153-257`). Unit costs from `llm_usage`, 10-07 to 10-21, `kimi-k3`: memory USD 53.58 over 324 mails not
ours = **0.165 a mail**; task detection USD 11.59 over 373 calls = **0.031 a call**.

| Restart from (mails stored since) | Memory / task calls | USD, everything | Days at USD 20 |
|---|---|---|---|
| 24 December (10, as of 12:56 UTC) | 6 / 6 | about 1 | same day |
| 1 December (703) | 503 / 381 | about 95 (75-115) | about 6 |
| 21 October (1,813) | 1,145 / 841 | about 215 (170-260) | about 14 |
| No date (whole backlog) | 1,176 / 841 | about 220 (170-265) | about 14 |

People only, whole backlog: up to 692 / 459, about USD 130 (100-155), about 8 days. Days include about USD 4 a day of new mail (people
only: 2.5). The engine's own automatic flag marks only 300 mails, fewer than the 479 above. Replies and chat share the cap; today's prices
may differ. Not proposed here: skipping automatic mail before the paid calls would save about USD 90 of 220.
