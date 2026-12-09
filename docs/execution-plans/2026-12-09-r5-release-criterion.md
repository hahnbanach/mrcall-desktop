---
date: 2026-12-09
kind: execution-plan
status: active
brief: ../briefs/2026-12-09-r5-release-criterion.md
owner: R5 release lead session
---

# Move the answer chain to a reliable model and release R5 on measured answers

This plan delivers the [approved brief](../briefs/2026-12-09-r5-release-criterion.md).
It amends step 1 of the "Remaining, in order" list in the
[memory delivery plan](2026-12-03-memory-quality.md): paid turns resume under
the dispatch rules below. Every other obligation of that plan keeps its owner.

## Established starting point

- The candidate line is `origin/memory/r5-original-ranking`, tip dev70
  `7e8877d0`. Its independent review returns REVISE for one defect: after the
  audit hold is refused, `certify` in `engine/zylch/assistant/compact_answer.py`
  catches every exception of the advance proof and sends a second paid proof,
  including after a fail-safe stop that keeps a reservation. The rest of dev70
  is accepted.
- One client serves every stage of a turn. The model comes from the profile's
  CHAT selection and the transport from `LLM_PROVIDER` alone. `create_message`
  already accepts a model per call; the chain's controls read the client's
  model, which is what ties every stage to one model today.
- CHAT route per hosted unit, resolved from installed configuration:

  | Unit | Provider | CHAT model |
  |---|---|---|
  | Production (canary) | OpenRouter | `moonshotai/kimi-k3` |
  | Mario (canary) | Anthropic direct | `claude-sonnet-5-5` |
  | Support (canary) | Anthropic direct | `claude-sonnet-4-5` |
  | Two economy units | Anthropic direct | `claude-haiku-4-5` now, `claude-sonnet-5-5` under the candidate's table |
  | One legacy unit | Anthropic direct | `claude-opus-5` |
  | One legacy unit | MrCall credits | `claude-opus-5` |

  Only Production runs the chain on K3. Half of the twenty measurement turns
  run on direct Sonnet 5.5 whatever this plan chooses.
- Sonnet 5.5 is the first-ranked CHAT model of the protected publication
  `3231d7be` on both presets. In three direct chain turns every accepted Sonnet
  call returned a usable reply. Its write stage takes about 8 seconds where K3
  takes 126 to 140. The dev70 audit schema is byte-identical to the one direct
  Sonnet accepted on dev64; the two HTTP 400 rejections were larger schemas.
  All seven dev70 wire schemas are static. The proof schema has never been
  sent to Sonnet, and no Sonnet answer of the current chain shape is graded.
- The OpenRouter client adds disabled thinking to every formatted request,
  which Sonnet 5.5 refuses by the engine's own request-shape notes. Sonnet 5.5
  with a response grammar through OpenRouter has never run.
- A provider rejection inside a chain stage reaches the user as raw error text.
- Funding: the production acceptance guard has USD 6.500696 left and the Mario
  guard USD 1.931932. The rollout controller, its hooks and the paid runner
  still read the two-generation funding module and refuse production. The
  operator's authorization has USD 8.908316 uncommitted.

## Decisions

1. **Stage map.** The discovery tool loop stays on the profile's CHAT model.
   Every later stage of the chain runs on Sonnet 5.5 through the profile's own
   provider: source access, requirements, coverage plan, original selection,
   write, repair, audit, proof, link, ground and select. The writer moves with
   the judges because its K3 latency is what exhausts the deadline, and because
   the Mario turns use the Sonnet writer already, so a K3 writer on Production
   would pool two different chains in one measurement.
2. **Model selection.** The chain model is the published CHAT pick of the
   protected table when it ranks Sonnet 5.5 for CHAT, resolved in
   `model_policy`, otherwise the profile's CHAT model. No profile is edited and
   none of the sixteen role fingerprints changes, so no republication is due.
   A dedicated judging role with its own case set is later work: the December
   publisher ledger is above its normal cap.
3. **Upstream provider.** Production's chain stages send source content to
   Anthropic through OpenRouter, restricted to the `anthropic` endpoint.
   Anthropic already receives the same company's CHAT content from the Mario
   owner profile and is the upstream of five other units. The other two
   endpoints that advertise structured output are excluded.
4. **Grader.** Each answer is graded by a fresh verification worker on a
   Claude model other than Sonnet 5.5. The receipt records the model id. The
   grader sees the rubric, the answer and the opened sources, not the chain's
   own verdicts.
5. **K3 hardening.** The contradictory proof instruction is a prompt defect and
   is fixed. The repeat after an unusable compact-stage reply is dropped: no
   compact stage stays on K3. The repeat after a proof that voids every unit is
   decided by the replay in M2.

## Milestones

**M1 — Successor wheel (dev71).** Owner: engine implementer; review: fresh
reviewer on the full diff from `6c070765`.
- Repair the dev70 proof retry: only a named non-billing deadline may repeat
  the advance proof; every other budget error propagates.
- Resolve the chain model once per turn and pass it per call; replace the
  client-model tests in `core.py` and `compact_answer.py`; give
  `funded_calls` the model.
- OpenRouter: no disabled thinking on a formatted request to a model with
  mandatory reasoning; formatted Anthropic requests go to the `anthropic`
  endpoint only.
- A provider rejection inside a chain stage becomes an explicit abstention and
  the receipt keeps the rejection.
- Fix the proof instruction. Pin the hash of every wire schema in a test.
- Verification: the controlled CHAT scenarios, the sixteen fingerprints equal
  to dev70, the three CI workflows on the exact commit, no company-derived
  wording. `docs/cross-cutting-contracts.md` states that the answer chain may
  run on another model of the same provider.

**M2 — Stage replay on the real routes.** Owner: lead dispatches; harness by a
worker in a new versioned evidence folder. Recorded December 9 stage inputs run
as single-stage requests through the engine's own client and admission: on
direct Sonnet 5.5 the audit, three proofs and the ground; through OpenRouter on
the dev71 wheel the audit, the proof and the select. Expected spend USD 0.37,
at most USD 0.63 with the extended set; one reservation held at a time, bounds
up to USD 1.1 each. It establishes provider acceptance of each grammar on both
routes and whether Sonnet proofs survive local validation on the input where
K3 voided six of six. A rejected grammar or voided proofs return to M1 before
any whole turn is paid.

**M3 — Release tooling on the third funding generation.** Owner: release
worker; all changes are new versioned folders, never edits in place.
- A controller, hooks, balances and paid runner bound to the pinned
  generation-3 funding module, closing through the bound guard.
- A sealed trial folder for dev71 derived from `detached-7e8877d0`.
- The twenty-answer installed harness with fresh intents and conversation
  identities that include the slot.
- A funding transfer from the production guard to the Mario guard sized to the
  owner split in the table below, rehearsed on a database copy first.
- A record of which rubric sources each owner profile can read. One owner
  lacks the Drive scope for one referenced source; the record states it and
  the turn is judged on the sources that owner can open.

**M4 — Trial original.** One original-question turn on dev71 in the sealed
trial, on Production's route, graded under criteria 1 and 3.

**M5 — Canary.** Fresh composition review of the package built from the
reviewed candidate merged to main. Reversible install on the three canaries
inside a drained window outside 23:30–00:15 UTC. Rollback to `dea41953` and its
guards is proven on the canary before M7.

**M6 — Installed measurement.** Twenty turns: five rubric cases, twice on
Production and twice on Mario. Ten Production turns exercise the OpenRouter
route and ten Mario turns the direct route with every mandatory stage sent, so
they also serve criterion 2 for those two routes. Grading per decision 4.
Criteria 3 to 6 are evaluated on these turns alone.

**M7 — Fleet.** Switch the remaining four units, then verify criterion 7 on all
seven. Support and the legacy direct unit keep their own tool-loop model and
run the chain on direct Sonnet 5.5, the route M6 measured. The MrCall credits
unit has no funded business; its chain is not exercised by a paid turn and the
report says so. Funding that business is the operator's payment.

**M8 — Closure.** Parent plan and active context reconciled, mechanical gate,
documentation critic, separate final review through the installed path.

## Spend and exposure

| Dispatch | Payer | Expected USD | Guard needed |
|---|---|---|---|
| M2 direct replays | Mario | 0.25–0.47 | 1.2 |
| M2 OpenRouter replays | Production | 0.12–0.16 | 1.2 |
| M4 trial original | Production | 0.30 | 1.4 |
| M6 ten turns | Production | 3.0 | 4.1 |
| M6 ten turns | Mario | 3.4 | 4.5 |

Expected total USD 7.1 to 7.4 against USD 8.908316. The estimates anchor on one
direct Sonnet turn of USD 0.3106; at their upper bound the plan is short by
about USD 2. Before each dispatch the lead records both guard balances, the
daily-cap headroom and the maximum bound of the dispatch. The measurement stops
when the next turn's bound no longer fits, and the report gives the figures.
The authorization does not cover a repeat of M6 on a successor wheel.

## Rollback

M1 to M4 change no hosted unit. M5 and M7 use the controller's reversible
switch with protected backups and the allocated rollback reserve; the previous
packages `dea41953` and `626d303d` stay installed. A failed criterion 3 on any
installed turn restores the canaries to `dea41953` in the same window.

## Risks

- OpenRouter may refuse or ignore the response grammar for Sonnet 5.5. M2 finds
  this for about USD 0.16. Production then keeps K3 for the chain with all
  three hardening items, and the measurement splits by route in the report.
- The audit schema sits close to the direct compiler's undocumented limit. The
  schema pin test keeps it from growing unnoticed.
- The midnight reconcile restarts the units when main has new commits. No
  window or paid turn overlaps it.
