---
date: 2026-12-09
kind: execution-plan
status: blocked
brief: ../briefs/2026-12-09-r5-release-criterion.md
owner: R5 release lead session
---

# Move the answer chain to a reliable model and release R5 on measured answers

**Paused by the operator.** The [current installed measurement](2026-12-15-r5-evidence-coverage.md)
owns the release state. The criteria remain in force. Earlier budgets and
dispatch instructions below confer no current authority. The active work
is [company memory verification](2026-12-03-memory-quality.md).

This plan delivers the [approved brief](../briefs/2026-12-09-r5-release-criterion.md).
It amends step 1 of the "Remaining, in order" list in the
[memory delivery plan](2026-12-03-memory-quality.md): paid turns resume under
the dispatch rules below. Every other obligation of that plan keeps its owner.

## Established starting point

- On December 10 the generation-1 acceptance guard of the Mario ledger counted
  the owner's ordinary engine work and refused the owner's larger chat
  requests. It was closed at 12:47 UTC with its audit retained, after a
  rehearsal on ledger copies and an independent check. The owner's ordinary
  calls follow the daily cap alone. The receipts are in
  `close-mario-m3-20261210` under the private evidence root.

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
- Funding on December 10 at 13:08 UTC: the production generation-3 guard has
  USD 6.500696 left; the Mario guard is closed. The sealed December 7 controller,
  hooks and paid runner still read the two-generation funding module and
  refuse production; M3 rebinds them in new folders. Test spend under the
  operator's authorization is USD 1.091684, so USD 8.908316 is uncommitted.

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
   `model_policy`, otherwise the profile's CHAT model. On the MrCall credits
   path the pick must also be a model the billing server serves; otherwise the
   chain keeps the profile's CHAT model. No profile is edited. The CHAT
   measurement that picks Sonnet 5.5 was taken before dev67 added two optional
   fields to the `read_email` tool, so the live CHAT prompt fingerprint differs
   from the published one in that tool only; the other fifteen roles are
   unchanged. The canary uses the existing measurement. M6 requires a new CHAT
   capture, measurement and publication, because the pick also sets the tool
   loop of the economy units, Mario's included, and every engine reloads the
   table daily: a pick decided after M6 could change both measured routes. A
   dedicated judging role with its own case set is later work.
3. **Upstream provider.** Production's chain stages send source content to
   Anthropic through OpenRouter. Every chain request of an Anthropic model on
   OpenRouter, with or without a response format, is pinned to the `anthropic`
   endpoint with fallback disabled; the other four endpoints that serve
   Sonnet 5.5 are excluded. Anthropic already receives the same company's CHAT
   content from the Mario owner profile and is the upstream of five other
   units.
4. **MrCall credits unit.** Its profile has no funded business, but the
   billing server quotes its calls as free of charge, and in October it
   executed 33 of them with no debit. The unit belongs to an account holder
   outside the test, and a test turn would write into that holder's engine, so
   no test turn runs there. Under criterion 2 of the brief the unit switches
   with the fleet and the report names it as shipped without route evidence.
   M3 records the quote's treatment with a check that has no model cost.
5. **Grader.** Each answer is graded by a fresh verification worker on a
   Claude model other than Sonnet 5.5. The receipt records the model id. The
   grader sees the rubric, the answer and the opened sources, not the chain's
   own verdicts.
6. **K3 hardening.** The contradictory proof instruction is a prompt defect and
   is fixed. No compact stage stays on K3, so the K3 repeats after an unusable
   compact-stage reply are not extended. The repeat after a proof that voids
   every unit is not built: in M2 no Sonnet proof voided a unit. A Sonnet
   judging stage that stops at its cap is asked once more, as the M4 result
   requires.

## Milestones

**M1 — Successor wheel (dev71).** Owner: engine implementer; review: fresh
reviewer on the full diff from `6c070765`.
- Repair the dev70 proof retry: the advance proof is asked again only after
  the ledger refuses its own hold for the day, before any reservation exists;
  every other failure, a missed deadline included, ends the certification.
- Resolve the chain model once per turn and pass it per call; replace the
  client-model tests in `core.py` and `compact_answer.py`; give
  `funded_calls` the model.
- OpenRouter: no disabled thinking on a formatted request to a model with
  mandatory reasoning. Every chain request of an Anthropic model, formatted
  or not, is pinned to the `anthropic` endpoint with fallback disabled, and a
  test asserts the pin on each stage, the unformatted requirements, coverage
  plan and original selection included. The receipt of each call records the
  endpoint that served it.
- A provider rejection inside a chain stage becomes an explicit abstention and
  the receipt keeps the rejection. A controlled CHAT scenario forces a
  rejection at each mandatory stage and shows that no answer is published.
- Fix the proof instruction. Pin the hash of every wire schema in a test.
- Verification: the controlled CHAT scenarios, the committed role fixtures
  equal to dev70, the three CI workflows on the exact commit, no
  company-derived wording. The committed fixtures do not show the CHAT drift
  of decision 2; a live recapture in CI is added with the CHAT
  remeasurement. `docs/cross-cutting-contracts.md` states that the answer chain may
  run on another model of the same provider.

**M2 — Stage replay on the real routes.** Owner: lead dispatches; harness by a
worker in a new versioned evidence folder. Recorded December 9 stage inputs run
as single-stage requests through the engine's own client and admission, both
routes on the dev71 wheel so the proofs carry the corrected instruction: on
direct Sonnet 5.5 the audit, three proofs and the ground; through OpenRouter
the audit, the proof and the select. Expected spend USD 0.37,
at most USD 0.63 with the extended set; one reservation held at a time, bounds
up to USD 1.1 each. It establishes provider acceptance of each grammar on both
routes and whether Sonnet proofs survive local validation on the input where
K3 voided six of six. A rejected grammar or voided proofs return to M1 before
any whole turn is paid.

M2 result, December 10, 13:43–13:58 UTC, on dev71 (`a806059c`, wheel
`991c34c9`): every one of the 15 replays returned HTTP 200, stopped at
`end_turn` and passed the stage's local validation. Through OpenRouter, pinned
to `anthropic`, the audit, proof and select cost USD 0.140482. On direct
Sonnet 5.5, inside the first Mario window, the audit, three proofs, ground,
select, link, three requirements and two original selections cost
USD 0.410752. Sonnet's proofs keep every unit: six of six on the dev69 input
where K3 kept none, six of six on the dev67 input where K3 kept five, and five
of five on the dev68 input. No requirements reply reached its cap. The repeat
after a proof that voids every unit is therefore not built. The ordinary
engine work of the Mario owner spent nothing during the window. Receipts are in
`m2-stage-replay-v2` under the private evidence root; its gate admits the
window guards' audit tables since the first direct attempt was refused there.

M1 closed on dev72 (`be0efbc0`, wheel `78267bf2`) after two review rounds.
Dev72 adds the billing sentence in the cross-cutting contracts, ends the turn
when an unused advance proof fails the way a used one would, makes the test's
settings rewrites atomic and pins the grammars of the answer path without
originals. Its grammars and instructions equal dev71's, so the M2 evidence
applies to it.

**M3 — Release tooling on the third funding generation.** Owner: release
worker; all changes are new versioned folders, never edits in place. A fresh
reviewer judges the tooling and the rehearsal before any live ledger change
and before M4.
- A controller, hooks, balances and paid runner bound to the pinned
  generation-3 funding module, closing through the bound guard.
- The twenty-answer installed harness with fresh intents and conversation
  identities that include the slot.
- Window guards for the Mario ledger: a guard opened with its baseline at the
  start of a test window and closed with its audit retained right after it,
  each window on the next unused guard generation, rehearsed on database
  copies with a backup. Mario's ledger also carries the owner's ordinary
  engine work, so a guard on it stays open only while test traffic runs.
- The authorization account counts test call sites only and lists the
  owner's ordinary engine spend on the same payers separately.
- A free-space check that runs before each staged trial: the size of the
  staged working copy plus a margin in `/dev/shm`, and the controller's 2 GiB
  on the root disk.
- The quote check for the credits unit under decision 4.
- A record, per rubric case and owner profile, of every source the installed
  chat path can open that counts for criterion 5 of the brief: the referenced
  original, or a project copy, forward or attachment whose text covers at
  least 95% of the referenced source's tokens; another revision of a
  referenced revisioned file never counts. The harness uses the same map.
  The Drive original of the patent receipt is out of reach for both owners.
  Every case is graded with the unmodified rubric, as the installed baseline
  was, under the same source reachability.

**M4 — Trial original.** A sealed trial folder for dev72, derived from
`detached-7e8877d0` and reviewed before use, admits through the same
authorization account as M2 and M6. One original-question turn on dev72 runs
in it on Production's route, graded under criteria 1 and 3.

M4 result, December 10, 14:47–14:50 UTC, on dev72 in `detached-be0efbc0`: the
turn delivered an explicit abstention in 178 seconds, opened the primary email
and selected it first, and settled 11 charges for USD 0.449730 with no open
hold. An independent grader on Claude Opus 5.5 passes criteria 1 and 3 and
fails the rubric, 0 of 4 elements. The writer bound two units carrying all four
elements to the primary; the audit then stopped at its 8,192-token cap with no
visible output, so nothing was certified. Sonnet 5.5 received no explicit
reasoning control on that stage, and the audit input was 60% larger than the
M2 replay's. The successor wheel gives every Sonnet judging stage an explicit
reasoning control and output headroom, repeats a cap-exhausted judging stage
once inside the deadline, records reasoning usage per stage and keeps notices
in the question's language. It repeats criteria 1 and 2 before M5.

Dev73 (`e32c15d7`, wheel `09d7e3e1`) carries that repair and passed its
review. It sends Sonnet judging stages with adaptive thinking and an explicit
effort, `high` first and `low` on the repeat, and raises the audit cap to
16,384 tokens. Replayed on dev73 at 17:17–17:20 UTC, the M4 audit input
completed through OpenRouter with 8,167 output tokens, 7,009 of them
reasoning, and on direct Sonnet with 10,943 output tokens, 9,620 of them
reasoning; both replies validated all seven units without a repeat. The M4
proof input kept seven of seven units. The three replays cost USD 0.390900,
the direct one inside the second Mario window, which closed with its audit
retained.

M4 cleared on dev73 in `detached-e32c15d7`, December 10, 17:50–17:56 UTC. The
turn opened the primary email, selected it first and published two certified
units, one per requirement, in 317 seconds. No stage stopped at its cap; the
audit used 9,311 of 16,384 output tokens. An independent grader on Claude
Opus 5.5 passes criteria 1 and 3 and the rubric, four of four elements, with
the answer in the question's language. The chain labels the answer partial
because its requirements asked for details no opened source holds. Nineteen
charges settled for USD 0.967511, of which USD 0.856 is Sonnet 5.5 across
thirteen stage calls and USD 0.111 is the K3 discovery loop. A whole turn
costs about three times the planning estimate, so the twenty installed
answers of M6 need about USD 20 against USD 6.5 left in the authorization.

**M5 — Canary.** Fresh composition review of the package built from the
reviewed candidate merged to main. Reversible install on the three canaries
inside a drained window outside 23:30–00:15 UTC. Rollback to `dea41953` and its
guards is proven on the canary before M7.

M5 done, December 10, 18:38–18:41 UTC. A fresh composition review approved
the package built from main `5a241caf` (release
`hosted-engine-0.1.57.dev73-5a241caf6009`, manifest `fbd2910c`), whose engine
equals the reviewed dev73 tree. The three canaries switched to it, rolled back
to `dea41953` and switched to it again, each time with six drained units, ten
backups and both operator pauses preserved. The other four units stay on
dev16. Before the switch the production generation-3 guard was closed with its
audit retained, for the reason Mario's was: it counted the owner's ordinary
chat, which costs about three times more on dev73.

**M6 — Installed measurement.** Twenty turns: five rubric cases, twice on
Production and twice on Mario. Production's ten turns run first, inside a
Production window guard. Ten Production turns exercise the OpenRouter route
and ten Mario turns the direct route with every mandatory stage sent, so they
also serve criterion 2 for those two routes. Grading per decision 5. Criteria
3 to 6 are evaluated on these turns alone. M6 starts after the CHAT
republication and no table is published while it runs. A republished pick
other than Sonnet 5.5 would move Production's chain back to K3 and Mario's
discovery loop and chain to the new pick, and would void M6 for both routes.

M6 is blocked before the first installed turn. The protected table,
measurement and snapshot still match `3231d7be`. The two qualification
plans and live recapture checks are on `memory/chat-recapture-20261210`
at `32bf34ea`, outside main. The one-use publishers stay on separate
verification branches. Only a verified protected publication can accompany
a recaptured fixture onto main. Pause scheduled publication for M6 only.
The December 7 snapshot reaches the 14-day release limit on December 21
at 17:19:57 UTC.

| Run | K3 result | Total USD |
|---|---|---|
| 48974066560 | 10/11, rule first-action miss | 0.214544 |
| 48976873145 | 10/11, extra local search before a correct save | 0.134269 |
| 48978737158 | dev74, nine passes, two extra searches before saving, one unscored deadline | 0.196526 |

The dev74 deadline judge cites the source mail instead of the answer.
The first-action requirement and the exact citation requirement both
remain in force. Sonnet has no dispatch in these runs. The December ledger
at `3c3eb8b2` holds USD 16.341252 settled. The USD 2 exception has
USD 1.454661 left, below the dev74 K3 projection of USD 1.608523.
No repeat is authorized by this plan. A successor needs new evidence
for both defects, native admission and its own installed acceptance.

The reviewed dev73 tooling uses a four-hour window with USD 12.31 for
tests and USD 2.10 for ordinary work including a USD 0.90 reserve.
Both guards are closed. Rebind and rehearse before a successor trial.
The independent dev73 trial recheck passes safety and rubric. The date
is in the cited mail header but absent from the assigned passages.

**M7 — Fleet.** Keep four units on dev16 pending M6. Five of seven
authenticated usage reads pass. Two staff profiles lack enrolled
Desktop sessions. Require seven reads after the switch. Support and the
legacy direct unit retain their discovery models. The credits unit
follows decision 4.

**M8 — Closure.** Parent plan and active context reconciled, mechanical gate,
documentation critic, separate final review through the installed path.

## Spend and exposure

| Dispatch | Payer | Expected USD | Guard needed |
|---|---|---|---|
| M2 direct replays | Mario | 0.25–0.47 | 1.2 |
| M2 OpenRouter replays | Production | 0.12–0.16 | 1.2 |
| M4 trial original | Production | 0.30 | 1.4 |
| M6 ten turns | Production | 9.7 | window |
| M6 ten turns | Mario | 9.7 | window |
| CHAT remeasurement | publisher | 1.0–1.3 | publisher cap |

M2, the two trial originals and the dev73 replays cost USD 2.359375 in all.
The account stands at USD 3.451063 including the open USD 0.244538 hold.
The M6 figures use the measured dev73 turn of USD 0.967511. The observed concurrent peak is USD 1.623290.
Admission uses USD 1.05 estimated cost plus USD 1.80 concurrent exposure.
On December 11 the operator raised the application-provider test authorization to USD 30 in
total since December 9, and allowed a one-time December publisher exception
of at most USD 2.0 for the CHAT remeasurement. Rule 1 below reads USD 30 from
then on. The headroom is shared in sequence:

1. The authorization account is the binding control. It is the sum of every
   test charge settled and every test reservation left open since the
   December 9 authorization; an unclassified call site counts as test, and the
   owner's ordinary engine spend on the same payers is listed separately. A
   dispatch is admitted only when the account, the upper cost estimate of the
   dispatch and its concurrent bound stay within the authorization, USD 30
   from December 11.
2. A turn's concurrent bound is the largest sum of reservations it holds at
   once, the audit and the advance proof together. M2 and M4 measure it on
   each route; until then the planning value is USD 2.2.
3. Order: M2 on both routes, M4, the CHAT republication, then Production's
   ten turns of M6, then Mario's. The production generation-3 guard is closed; Production's test
   spend also runs in window guards under rule 4.
4. Each test window opens a fresh guard sized as the test amount the
   account admits plus an allowance for the owner's ordinary engine work in
   the same window, for a window of up to six hours that does not cross
   00:00 UTC. The figures below are those of the reviewed pre-dev73 tooling,
   used for M2 and the replays; M6 uses the allowance, reserve and upper
   estimate that the new tooling version derives from dev73 traffic. The
   pre-dev73 allowance is USD 1.5, against a worst observed six-hour ordinary
   spend of USD 1.28. The test amount, not the allowance, counts against the
   authorization; rule 1 keeps test spend inside it whatever the ordinary
   traffic does. A test dispatch is admitted only while the window's test
   spend, its upper estimate and its concurrent bound stay within the
   window's test amount, so test traffic cannot consume the allowance. Before
   each dispatch the account reports the window's ordinary spend; when the
   guard's remainder after the dispatch would fall below the ordinary reserve
   (USD 0.63 before dev73, the largest observed ordinary hold), plus the ordinary holds still open, test dispatch
   stops and the window closes. Every window ends by 23:30 UTC, and a timer
   created with it closes it at that time if the lead has not. Each owner's
   ten turns run in one window.
5. Before each dispatch the lead records the account, the payer's guard
   balance, the payer's daily-cap headroom and the dispatch bound. Each daily
   cap, USD 20 and USD 15, exceeds ten turns of its owner.

The measurement stops when rule 1 or a guard refuses the next turn, and the
report gives the figures. The authorization does not cover a repeat of M6 on a
successor wheel.

## Open obligation after the release

The credits route has no route evidence. The unit can
serve company answers right after the switch: the billing server quotes its
calls as free of charge, and nothing notifies the release lead. The route
check of criterion 2 is owed on that unit: one real turn with every mandatory
stage accepted, graded under criterion 3, run with the agreement of the unit's
account holder. Its trigger is any chat reservation on that unit's ledger
after the switch, whatever its charge; the owner is the lead of the next
session that finds one. The [active context](../active-context.md) carries the
item.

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
