---
status: draft — awaiting review
---

# Brief and plan — stopped mail analysis starts again by itself

## Brief
Intent: a mail analysis ("preparation") stopped by the AI budget or the provider starts again with no person.
Acceptance: (1) a daily-budget stop ends when the budget has room; cap and batch size unchanged;
(2) a provider stop (billing, credits, credentials) is retried at a bounded pace and ends on success;
(3) a person's pause stays until a person ends it; (4) the saved state holds cause and time;
(5) a stop saved by an earlier release does not end at the first start of the new one.
Out of scope: notifications (the operator's watch and `cs` read the new fields), caps, models, filters.

## What happens today (paths under `engine/zylch/`)
The only hard stop is `preparation_state.paused=1`.
- Set: only by `services/preparation.py:168-174` (`preparation.pause`, RPC `rpc/preparation.py:54`;
  Desktop button `app/src/renderer/src/components/PreparationPanel.tsx:142`).
- Read: `services/preparation.py:123` refuses every non-explicit run, so each daemon tick
  (`rpc/server_ws.py:297,336`; 5 minutes on Café 124) is refused.
- Ended: **nowhere**. No product code writes `paused=0`. `preparation.resume` runs one batch and
  keeps the flag (`rpc/preparation.py:60`). Only SQL, or the M10 acceptance script, clears it.
  This is why the pause never ended.

Budget and provider stops set no flag; they write `stop_reason` (`services/preparation.py:356-358`),
which the next run blanks (line 134). The same text `_BUDGET_STOP` (line 16) is written for:
daily budget (`llm/budget.py:198`), provider HTTP error (`llm/openrouter_client.py:28`), spent
credit (`llm/openrouter_client.py:183,195`, `llm/bounded_proxy.py:240`), sign-in (`bounded_proxy.py:156`),
bad settings, unavailable ledger, and also **a pause or batch limit hit mid-run**, because
`PreparationStopped` subclasses `BudgetError` (line 23). So the pause overwrites "Paused by user."

Café 124 (profile Gn9I…, read 2026-12-24): `paused=1`, reason = the budget text, last run started
2026-10-21 17:05 UTC with 3 admitted, 1 done, 1 failed. Spend that day was USD 7.93 of a USD 20 cap.
`paused=1` comes only from a pause call or direct SQL, so the evidence is **a pause during a running
batch, not the budget**; its caller is unrecorded (no logs for that day). The text is not evidence.

Can budget and provider be told apart? Yes, by type and status at dispatch, not at `bounded_item`.
Budget: `DailyBudgetExceeded` (but the pre-check, `services/process_pipeline.py:343`, raises a plain
`BudgetError`). Provider: status 401/402/403/429 on `OpenRouterHTTPError` or `anthropic.APIStatusError`,
MrCall auth/credit errors, and the plain `BudgetError`s above, which need their own class.
Also: direct-Anthropic refusals are not `BudgetError`, so they fail item after item; a refused OpenRouter
call counts as an item failure (3 suspend it); the free pre-flight (`process_pipeline.py:376-382`) saves nothing.

## Change
1. `preparation_state` gains `stop_cause` (`person|budget|provider|''`), `stopped_at`, `retry_at`,
   added with the `PRAGMA table_info`/`ALTER TABLE` pattern already used for `dispatched`.
   `status()` returns them; a row with `paused=1` and no cause reads `person`, time unknown.
2. `bounded_item` handles `PreparationStopped` before `BudgetError`: no overwrite.
3. New `ProviderStopped(BudgetError)` and one classifier beside `provider_rejection` in
   `llm/client.py`. Inside a preparation run the dispatch `except` (line 400) converts a
   classified refusal into it, so the batch ends; the item is not charged a failure.
   Credit/sign-in raises and the pre-flight use it. 5xx and timeouts keep today's item backoff.
4. Budget: no flag, `cause=budget`, also from the pre-check. The next tick asks again, which is free.
5. Provider: `cause=provider`, `retry_at=now+60 min`; `preparation_run` refuses non-explicit runs
   until then (at most 24 attempts a day). A person's explicit run ignores it.
6. A settled paid call, or an unpaused tick with nothing pending, clears cause, time and `retry_at`.
   `stopped_at` keeps the first time of a cause. A run never overwrites or clears a person's cause.
7. New `preparation.unpause()` (RPC, preload, a "Resume automatic analysis" button shown when
   paused; `cs rpc` reaches it, the autonomous operator's allowlist does not include it).
8. No migration writes `paused`. Existing paused rows, Café included, stay paused (acceptance 5).
9. Update `engine/docs/features/bounded-preparation.md` and `daily-llm-budget.md`.
One milestone, one owner. No dependency change.

## Tests that fail today (`engine/tests/services/test_preparation.py`, real SQLite, fake transport)
- Pause during an admitted item: reason stays the person's (today: budget text).
- Daily budget exhausted, then room: `status` shows `budget` and a time; next non-explicit run works
  and clears it (today: no cause or time).
- 402 from OpenRouter and 401 from direct Anthropic: one request, `provider`, no item failure; a run
  before `retry_at` sends nothing; after it, success clears (today: failures counted, no pacing).
- `unpause` lets an automatic run start (today: no such method).
- A paused row in the old schema stays paused after upgrade and reads `person`.
## Proof on a real engine, and rollback
On a non-Café hosted OpenRouter profile, through the daemon tick only: set the daily budget near
today's spend, see `cause=budget`, restore it, see the next tick analyze and clear the cause. Then an
invalid key: `provider`, one attempt per hour; restore the key, see it clear. On Café 124, read-only:
`paused=true`, `cause=person`, no new preparation rows in `llm_usage`. Unpausing it is the operator's
spending decision. Rollback: return the units to the previous release, which ignores the new columns.

## Cost of the Café 124 backlog
1,787 mails lack task analysis: 616 sent by us, 479 automatic, at most 692 written by people in 459
conversations (1,826 lack memory analysis). What today's code sends to the paid model:
- Automatic: **yes**, one memory analysis per mail, and one task call per conversation it ends.
- People: **yes**, the same.
- Ours: no memory call (`workers/memory.py:470`); a task call only for mail addressed to ourselves.
  A conversation we answered last is closed free (`workers/task_creation_email.py:153-245`).

Unit costs from `llm_usage`, 10-07 to 10-21, `kimi-k3`: memory (extract, merge, dedup) USD 53.58 over
324 mails not ours = **0.165 a mail**; task detection USD 11.59 over 373 calls = **0.031 a call**.

| Scope | Memory mails | Task calls | Cost, USD | Days at USD 20 |
|---|---|---|---|---|
| Everything sent today | 1,176 | 841 | about 220 (170-265) | about 14 (11 with no new mail) |
| Written by people only | up to 692 | up to 459 | up to 130 (100-155) | about 8 (7 with no new mail) |

Row 1 replays the code's rules on the database: of 1,826 memory-pending mails 650 are ours; the engine's
own automatic flag marks only 300 of the other 1,176. New mail adds about USD 4 a day (row 2: 2.5).
Range: low counts extract calls (434) not mails; high adds 20% for re-analysis and untagged calls.
Replies and chat share the cap; today's model table may price differently.
Not proposed here: skipping automatic mail before the paid calls would save about USD 90 of 220.
