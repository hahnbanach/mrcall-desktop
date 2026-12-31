---
status: completed
brief: ../briefs/2026-12-17-saved-model-retirement.md
---

# Execution plan — a retired saved model never blocks a profile

## Dependencies and ownership

- Owner: the lead session in `mrcall-desktop` (engine code, docs, host work).
- The cleanup depends on the protected role table and price snapshot that a
  `dev79` engine downloads into `<profile>/model-table/`. The `dev16` release
  has no role table: its `model_policy` falls back to hard-coded model ids and
  its chat to `DEFAULT_MODEL` or a hard-coded dated id. A `dev16` profile is
  therefore cleaned only together with its move to a release that holds the
  table. That move is a release promotion outside this brief and is not part
  of this plan; the four `dev16` `.env` files stay unchanged here.
- No StarChat, billing-server or app change. `usage.today` already reports the
  effective role models and `llm.models` already marks a saved model that
  cannot run as unavailable.
- Tool: one script, kept with the evidence, evaluates and applies the cleanup
  (`~/.local/state/codex-evidence/saved-model-retirement-20261217/model_cleanup.py`).
  It resolves every role before and after against the profile's own downloaded
  table and snapshot. `apply` takes explicit profile ids, refuses a profile
  whose backup already exists or whose evaluation shows a regression, records
  each file's uid, gid and mode before rewriting it, keeps the backup with the
  original owner, and writes its JSON record after every profile. For the MrCall credits profile it assumes the billing
  server serves every ranked model, because no signed-in session is available
  to read the served set; the evaluation records that assumption.

## Per-profile cleanup (evaluated 2026-12-17, read-only)

| Profile | Engine | Provider (unchanged) | Preset before → after | Model lines removed | Roles that cannot run, before → after |
|---|---|---|---|---|---|
| Support `9nXe…` | dev79 | anthropic | unset custom → balanced | six `MODEL_*` and `ANTHROPIC_MODEL` = `claude-sonnet-4-5`; `DEFAULT_MODEL`, `OPENROUTER_MODEL`, `MRCALL_CREDITS_MODEL` | all 16 → none |
| the Café 124 operator mailbox `C06x…` | dev79 | anthropic | economy → economy | `ANTHROPIC_MODEL`, `DEFAULT_MODEL` (`claude-opus-5`) | NARRATION → NARRATION (pre-existing table gap) |
| Production `Gn9I…` | dev79 | openrouter | custom → economy | six `MODEL_*`, `OPENROUTER_MODEL`, `MRCALL_CREDITS_MODEL` (`moonshotai/kimi-k3`, still priced); `ANTHROPIC_MODEL`, `DEFAULT_MODEL` | none → none |
| the personal Gmail profile `HxiZ…` | dev16 | mrcall | unset custom → economy | `ANTHROPIC_MODEL`, `DEFAULT_MODEL` | not cleaned here (dev16) |
| the MrCall staff mailbox `x59G…` | dev16 | anthropic | unset custom → balanced | `MODEL_MEMORY_EXTRACT` (`claude-sonnet-5`, still priced), `ANTHROPIC_MODEL`, `DEFAULT_MODEL` | not cleaned here (dev16) |
| Riccardo `YZNI…` | dev16 | anthropic | economy → economy | `ANTHROPIC_MODEL`, `DEFAULT_MODEL` | not cleaned here (dev16) |
| Ivan `ZwpL…` | dev16 | anthropic | economy → economy | `ANTHROPIC_MODEL`, `DEFAULT_MODEL` | not cleaned here (dev16) |

The dev16 rows record the files' current model lines only: those profiles
have no downloaded table, so their evaluation is not meaningful until their
engine holds one. Among the three cleaned profiles none gains a role that
cannot run; Support moves to `balanced` because `economy` has no Anthropic
model for NARRATION.

## Milestones

### M1 — clean the three dev79 profiles (unblocks Support now)

1. Back up each `.env` byte for byte to the evidence directory (mode 700).
2. Apply the script with the explicit ids of Support, the Café 124 operator mailbox and
   Production: drop the model
   lines, write `LLM_PROVIDER` and `LLM_MODEL_PRESET`, keep owner, group and
   mode, write through a temporary file and `os.replace`. The script refuses a
   profile whose evaluation shows a regression.
3. Verify: re-read each file (key names, provider and preset only); compare
   uid, gid and mode with the values the record took before the rewrite; re-run the evaluation and require zero
   roles that cannot run, except NARRATION on the Café 124 operator mailbox.
4. Support acceptance through its running daemon: trigger the daemon's own
   update cycle (or wait for its next tick), then require new memory
   processing and merge-gate requests that settle as paid usage, and no new
   "model pricing is not configured" line in Support's `zylch.log` after the
   cleanup time.
5. Rollback: copy the backups back with the uid, gid and mode in the record.

### M2 — engine: one policy for every path

1. `model_policy.runs_on(model, provider)`: on `anthropic` a `direct` snapshot
   price, on `openrouter` an `openrouter` price, on `mrcall` a price on either
   transport. `rpc/usage_queries._saved_models` uses it.
2. `_choice` uses a saved role model or custom base model only when `runs_on`
   holds; otherwise it logs a warning with the key and model and resolves as
   if nothing were saved.
3. `ModelSelector.select_model` returns `force_model` when given, else
   `resolve_model("MODEL_CHAT")`; it no longer holds `DEFAULT_MODEL`.
   `ToolFactory.create_model_selector` and `ToolConfig.default_model` stop
   passing it.
4. Tests: unpriced saved role and base models fall to the table pick on each
   provider; a priced saved model still wins; the warning is logged; existing
   cases with placeholder ids that mean "a saved model wins" use priced fixture
   ids; a chat turn with `DEFAULT_MODEL` unpriced, and with a priced
   `DEFAULT_MODEL` under `economy`, both use the CHAT role's model.
   The policy fingerprint changes when a skip changes a role's model. Run
   `pytest tests/llm`, the full engine suite, `black --check` and `ruff check`.
5. Milestone review by a fresh reviewer.

### M3 — release to the dev79 profiles and installed verification

1. Commit and push to `origin/main`; tag the next `hosted-engine-0.1.57.devN`.
2. Build the immutable release under `/home/mrcalld/releases/` the way
   `dev79` was built (hardlinked copy of the previous release, `engine/zylch`
   replaced from `git archive` of the tag, byte comparison recorded).
3. Point the Support, Production and the Café 124 operator mailbox drop-ins at it, keeping
   Production's `--operator-config`; daemon reload; restart; confirm
   `active (running)` and the startup log.
4. Final-user checks: one real chat turn on Support runs the CHAT role's
   table model (log line and usage receipt); Support memory processing still
   settles without pricing refusals.
5. Rollback: point the drop-ins back at `dev79` and restart.

### M4 — closure

`doc-end`: `engine/docs/features/daily-llm-budget.md` ("Explicit model
policy"), `engine/CLAUDE.md` credits section, `docs/cross-cutting-contracts.md`,
both active contexts, and the hosted release record. The active contexts
record that the four `dev16` profiles keep their saved models until their
promotion. Final review through the
final-user path.

## Verification evidence

Evidence directory (outside Git, mode 700):
`~/.local/state/codex-evidence/saved-model-retirement-20261217/`.

### M1 — 2026-12-17, applied 14:47:40 UTC

- `apply.json` records the three profiles applied with no regression; the
  backups under `backups/<uid>/.env` keep the original owner and mode 600.
  Each cleaned file holds no `MODEL_*`, `ANTHROPIC_MODEL`, `OPENROUTER_MODEL`,
  `MRCALL_CREDITS_MODEL` or `DEFAULT_MODEL` line; every other line is
  identical to its backup; uid, gid and mode match the record.
- Through each running engine (`usage.today` `model_policy`): Support
  `anthropic`/`balanced`, 12 roles on `claude-sonnet-5-5` and 4 on
  `claude-opus-5-5`, none paused. Production `openrouter`/`economy`, every role
  on its economy table pick, chat `anthropic/claude-sonnet-5.5`, none paused.
  the Café 124 operator mailbox `anthropic`/`economy`, chat `claude-sonnet-5-5`, NARRATION paused
  as before.
- Support has automatic processing off, so one explicit bounded run
  (`preparation.resume`, 25 items) went through its daemon
  (`support-preparation-resume.json`): 21 completed, 3 failed, 43 paid
  requests on `claude-opus-5-5` (memory extraction, mnemonic decisions, source
  fidelity, canary) for USD 1.38, consolidation merges committed, and no
  "model pricing is not configured" line in the unit journal since the
  cleanup. Support's previous paid request was on 2026-11-30.
- Of the three failed items, one is a source-fidelity response that "did not
  finish normally" at its 3,072-token request limit, and two ended as
  `review_needed`; the task stage stopped at the run's 25-item batch limit.
  None is a pricing refusal.
- The run's summary also showed `'NoneType' object has no attribute 'strip'`.
  Its cause was 14 open Support tasks with a NULL `suggested_action` (created
  July–November), which the task listing could not render. The listing fix is
  part of M2.

### M2 — engine change, commit `5c5ffe7b`

- `model_policy.runs_on` gates every saved role, custom base and
  `DEFAULT_MODEL` value; `ModelSelector` resolves the CHAT role; `llm.models`
  shares the predicate. The task listing tolerates NULL
  `suggested_action`/`reason`. The measurement capture harnesses accept their
  own deliberately saved placeholder models inside their throwaway profiles,
  so the committed requests stay unchanged.
- Focused tests: 311 passed across the policy, routing, chain, call-site,
  sync, company-notes, listing and catalogue files; `tests/measurement` 340
  passed. The full suite under xdist was rerun for its failing set on the
  working tree and on `git archive d246d688`: the only working-tree-only
  failure is the cs-kernel caller audit, which reads the sibling cs-kernel
  checkout and fails on its current `cs/cli.py`, independent of this change.
- Milestone review: REVISE (eight tests still saved placeholder ids), then
  APPROVED after the repair by the same reviewer. The reviewed commit was
  rebased onto the peer session's dev80 commits as `5c5ffe7b` without change.

### M3 — release `hosted-engine-0.1.57.dev81-5c5ffe7b2ccf`, 2026-12-17

- Built on top of the session that shipped dev80 (`memory.list`, commit
  `5638b1d4`): a hardlinked copy of dev80 with only the `zylch` package
  replaced by a wheel from `git archive 5c5ffe7b engine`, without bytecode.
  The dev80 tree digest is identical before and after the build, and the
  installed package matches the archive. Tag `hosted-engine-0.1.57.dev81`.
- Each unit has one new drop-in,
  `<dev80 memory-list drop-in>.saved-model-20261217.conf`, which sorts last;
  removing it returns the unit to dev80. Restarts (UTC): Support 17:53:31,
  the Café 124 operator mailbox 17:55:54, Production 17:56:18 (with `--operator-config`). All
  three are `active (running)` and answer `usage.today` with the policies
  recorded under M1.
- Final-user check: a real Support chat turn through the `mrcall-cs` client
  (`cs --account support ask`) answered from Support's documents. Its usage
  receipts are on `claude-sonnet-5-5`, the CHAT pick of the balanced table on
  a personal Anthropic key. Support's unit journal has no "model pricing is
  not configured" line since the restart.
- Rollback: remove the `*.saved-model-20261217.conf` drop-in, reload systemd
  and restart the unit.
