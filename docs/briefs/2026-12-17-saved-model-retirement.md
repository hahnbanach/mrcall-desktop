# A retired saved model never blocks a profile

## Intent

A profile keeps running when a model saved in its `.env` leaves the price
snapshot. Today a saved model string outranks the protected role table and is
never checked against the snapshot. When the provider retires that model,
every request for it is refused at the pricing check ("model pricing is not
configured for this model") and stays refused until someone edits the file by
hand. Support has been failing this way since late November on
`claude-sonnet-4-5`: its log holds over a hundred such refusals from memory
processing and the merge gate. The same class of failure has recurred for
months because every hand-written model outlives its catalogue entry.

The daily job that reads OpenRouter's catalogue and endpoints already publishes
the role table and price snapshot, and every engine already downloads them.
This work makes a saved model that can no longer run give way to that table on
every path that chooses a model, and removes the hand-written model overrides
from the hosted profiles so the table decides.

## Scope

1. **One model policy for every path** (`engine/zylch/llm/model_policy.py`).
   A saved model counts only while it can run on the profile's provider, by the
   test `llm.models` already applies to saved models: on a personal key a
   snapshot price on that key's transport, on MrCall credits a snapshot price on
   either transport. A saved role model (`MODEL_<ROLE>`) that cannot run is
   skipped and the role resolves as if nothing were saved: under its preset,
   and under `economy` for `custom`. A saved custom base model
   (`ANTHROPIC_MODEL`, `OPENROUTER_MODEL`, `MRCALL_CREDITS_MODEL`, then
   `DEFAULT_MODEL`) that cannot run is skipped the same way. Each skip logs a
   warning naming the key and the model, never a secret. The predicate moves
   from `rpc/usage_queries.py` into `model_policy` so both callers share one
   definition.
2. **Chat turns use the same policy** (`engine/zylch/assistant/models.py`,
   `engine/zylch/tools/factory.py`). `ModelSelector` today returns
   `DEFAULT_MODEL` from the profile settings for every chat turn under every
   preset and provider, bypassing the policy. It stops reading
   `DEFAULT_MODEL` and always returns the CHAT role as `resolve_model`
   resolves it, apart from an explicit per-turn `force_model`. `DEFAULT_MODEL`
   then matters only as the documented last custom base model, gated by item 1.
3. **Hosted profile cleanup** on `desktop.mrcall.ai`, for the three live
   profiles under `/home/mrcalld/.zylch/profiles/` whose engine holds the role
   table (Support, Production and Mario's Café profile, on `dev79`). The four
   profiles on `dev16` are not cleaned here: that release has no role table,
   so without saved models it falls back to hard-coded ids, and its chat to a
   hard-coded dated id. They are cleaned with the same tool when their engine
   moves to a release that holds the table, which is a separate promotion. Every `MODEL_<ROLE>`,
   `ANTHROPIC_MODEL`, `OPENROUTER_MODEL`, `MRCALL_CREDITS_MODEL` and
   `DEFAULT_MODEL` line is removed. The billing provider never changes: each
   profile's `LLM_PROVIDER` is written as the value it resolves to today. The
   preset is chosen per profile by one rule:
   - a profile that saved `economy` or `balanced` keeps it;
   - a `custom` profile, saved or implicit, moves to `economy` unless `economy`
     pauses a role on its provider that `balanced` serves; then it moves to
     `balanced`.
   Credentials, budgets, owner, mailbox and every other key stay unchanged.
   Each file keeps its owner, group and mode, and a byte-exact backup is kept
   outside the profile.

## Constraints

- No provider fallback and no billing change: the fix changes models only.
- A saved model that still has a price keeps outranking the table under its
  preset; deliberate Settings choices keep working.
- A role whose table has no eligible model still pauses with its existing
  explicit message. The cleanup adds no such pause to any profile.
- The policy fingerprint already covers resolved models, so a long-lived client
  refuses dispatch when a skip changes its model; this stays true.
- The inert September preflight copy under `/home/mrcalld/preflight-cafe124-*`
  is not a running profile and is left untouched.
- No secret is printed; the cleanup reports key names, providers, presets and
  model ids only.
- Out of scope: a model the snapshot still prices but the provider has already
  withdrawn fails with the provider's error. The snapshot is refreshed daily
  from the catalogue, so this window is at most a day.

## Acceptance

- Unit tests: a saved role model and a saved custom base model without a price
  resolve to the table's pick on each provider; a priced saved model still
  wins; the warning is logged; `llm.models` still lists runnable saved models;
  a chat turn with `DEFAULT_MODEL` set to an unpriced id, and one with a priced
  id under `economy`, both run the CHAT role's resolved model. The engine test
  suite passes.
- Before and after the cleanup, for each profile, the resolved model and pause
  reason of every role are computed against that profile's own downloaded
  table and snapshot. After the cleanup no role resolves to a model that
  cannot run, and no role pauses that did not pause before, except a role
  whose previous model could not run.
- On the host, each cleaned profile's `.env` contains none of the removed keys
  and the stated provider and preset; ownership and mode match the backup.
- Support, through its running daemon: after the cleanup a memory processing
  run and the merge gate complete with real paid requests, and `zylch.log`
  records no new "model pricing is not configured" refusal.
- After the engine release, one real chat turn on Support runs the CHAT role's
  table model, as its log and usage receipt show.

## Assumptions

- The running engines already download the table and snapshot and re-read the
  profile `.env` on each call, so the cleanup alone unblocks Support before the
  engine fix is released.
- No current code writes `DEFAULT_MODEL`; its lines are legacy.
- On a personal Anthropic key the economy table has no Anthropic model for
  `NARRATION`. Profiles that saved `economy` already live with that pause; it
  is a property of the published table and is reported, not changed here.
