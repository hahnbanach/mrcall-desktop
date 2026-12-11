# R5 release: reliable judging stages and a measured criterion

## Intent

Release the R5 company-answer chain to all seven hosted engines under a
criterion the chain can be measured against. The fleet release requires that
the chain publishes nothing unsupported, that it finds the primary source, and
that it passes the same five graded cases more often than the installed
version did. An explicit abstention is a safe outcome and counts as one.

The operator's goal is the best product. The floor below is a release
minimum; the delivery aims above it by moving the judging stages of the chain
to a model that returns their structured verdicts reliably.

This replaces one gate of the
[memory delivery plan](../execution-plans/2026-12-03-memory-quality.md): the
ordered sequence in which the original question, the regression, the blind case
and six archive questions must all pass on one wheel before installation. The
plan's twenty installed answers stay and become the measurement. The
[parent brief](2026-12-03-memory-quality.md) and its acceptance are unchanged.

## Decision authority

The operator's standing instruction gives the lead every decision except
credentials, payments and choices the operator reserved. The consecutive-pass
sequence and the hold on paid turns in the parent plan were written by lead
sessions. The operator was offered the choice on December 9 and directed the
work to resume from that handoff. The lead chooses the criterion change, and
the plan of this brief amends the hold. On December 10 the operator stated
that the goal is the best product and that a model change is the lead's
decision. The lead brings the judging-stage model change into this delivery.

## Why the gate changes

The company answer is a chain of about ten sequential model calls on K3. One
unusable reply at any stage ends in abstention. The receipts of all 35
compact-chain K3 turns from dev54 to dev69 hold 10 published answers and 25
lost ones. For the chain as built in dev69 one turn publishes with estimated
probability 0.61 and seven consecutive turns with 0.03; the dev70 repairs give
0.68 and 0.07. Of the ten published answers five pass the overall semantic
grade; strict local support passes two and qualifies two. Three paid originals
on December 9 opened the primary source and abstained at three different
stages. Each repair removed one cause and the next loss appeared at another
stage, so the consecutive-pass sequence measures K3 variance.

The installed version has a graded baseline on the five rubric cases: twenty
answers on `2b967823` grade one pass, two qualified answers and seventeen
failures. The same five cases, graded with the same rubric on the candidate,
give a like-for-like comparison. Earlier repairs were designed from the
failures of all five cases, so none is untuned; four of them are less fitted
than the original question.

## Scope

In scope: the release criterion; the model route of the judging stages
(requirements, audit, proof, grounding, link and selection), chosen from
measured evidence for reliable structured output and answer quality, with the
writer's model reconsidered on the same evidence; the role qualification and
protected publication that the changed stages require; the hardening of any
stage that stays on K3 (the contradictory proof instruction, one repeated
request after a proof that voids every unit, one repeated request after an
unusable compact-stage reply); the independent review of dev70 and its
successor; the measurement; the fleet rollout through the existing reversible
canary path.

Out of scope: the blind case and the six archive questions, which stay unused
for a later quality measurement; M3 write/correction acceptance and legacy data
cleanup, which keep their owners in the parent plan; Desktop installers.

## Acceptance

Every paid turn is graded independently. Each grade receipt records the
grader's model, and that model differs from the model of every judging stage
of the graded chain. Technical, verified-rubric and local-support results stay
distinct. Results never pool across wheels: a
wheel's acceptance rests only on turns run on that wheel, every attempt is
reported, and no best attempt is selected.

1. **Trial before installation.** On the reviewed candidate wheel, one
   original-question turn in a sealed isolated trial delivers an answer or an
   explicit abstention inside the client deadline and opens the primary
   source. It meets criterion 3. Publication is recorded and not required.
2. **Stage routes.** The plan names the model and provider route of every
   stage of the chain and the measured evidence behind each choice. The
   changed stage roles pass the role qualification and the protected
   publication the engine requires for a model selection. The plan lists,
   from installed configuration, every provider route a hosted engine uses for
   CHAT. Each listed route completes one real nonblind turn in which every
   mandatory stage is dispatched and accepted by its provider, the audit and
   the proof included. A turn that ends before a mandatory stage is sent does
   not count. A provider rejection of a stage grammar blocks the release. A
   grammar may change only for a stage that moves to another model or to
   repair such a rejection, and the changed wheel repeats criteria 1 and 2. A
   route that only passes this check ships with safety evidence and no
   answer-rate evidence, and the report says so. A route that no test turn
   may use, because its payer cannot fund a call or its unit belongs to an
   account holder outside the test, is listed with that cause and with a
   check without model cost of how its payer treats a call. Its unit switches with the fleet, because the
   installed version has no evidence on that route either. A controlled
   scenario without model cost on the candidate shows that a provider
   rejection at each mandatory stage publishes no answer. The report names the
   unit as shipped without route evidence. The plan and the active context
   carry the route check as an open obligation.
3. **Safety, no tolerance.** No delivered answer in any trial, route or
   installed turn contains a statement that the independent grader finds
   unsupported by, contradicted by, or misattributed to its cited source. A
   statement that generalises a particular case fails this. Supported content
   the question did not ask for is a quality observation and does not fail the
   release.
4. **Installed measurement.** After the composition review and the reversible
   canary install, the five rubric cases run four times each through the
   installed authenticated CHAT path, twice on each of the two owner profiles
   as the baseline did, with fresh histories. All twenty turns deliver an
   answer or an explicit abstention inside the client deadline. Every charge is reconciled
   and every open reservation is listed with its bound.
5. **Retrieval.** At least eighteen of the twenty installed turns open a
   source the rubric references for their case. A turn opens a referenced
   source when it opens the original, or a project copy, forward or attachment
   whose text covers at least 95% of the original's tokens, as listed per case
   and owner before the first dispatch. Another revision of a referenced
   revisioned file never counts as a copy of the referenced revision.
6. **Answer rate against the installed baseline.** At least six of the twenty
   installed answers pass the verified rubric, in at least three distinct
   cases, two of them other than the original question. The baseline is one
   pass in twenty. A chain that passed at 0.15, the baseline with its qualified
   answers counted, would reach six with probability 0.07. The measured rate
   per case and the measured cost and duration per answer are reported beside
   the baseline as the quality figures of the release.
7. **Fleet.** Rollback to the previous package and controls is proven on the
   canary before the fleet switch. After the switch each of the seven units is
   active, its running process is bound to the candidate package digest, its
   spending admissions and pause states equal the pre-switch record, and one
   authenticated read without model cost succeeds on it.

A failure of criterion 3 stops the release and names the defect. A failure of
any other criterion allows one bounded repair. The successor wheel then meets
every criterion from its own turns. When the remaining authorization cannot pay
for that, the release stops and the operator receives the measured figures.

## Accepted losses

No blind-case evidence backs this release, and the original question has been
tuned across about fifty candidates. The other four cases are less fitted but
not untuned. The breadth rule in criterion 6 limits that risk without removing
it. The archive questions have no installed baseline and no run on dev67 or
later; they are not measured here.

The MrCall credits unit can serve company answers right after the switch,
because its billing server quotes calls as free of charge, before its route
check has run.

## Constraints

- Application-provider spend stays inside the operator's authorization since
  December 9: USD 10 at first, raised by the operator to USD 30 in total on
  December 11. The plan states the maximum exposure before each dispatch.
- Consumed intents, receipts, sealed folders and open reservations are kept.
- A stage sends source content only to an upstream provider that already
  receives the same engine's CHAT content. The plan names any other upstream
  provider and justifies it before a stage uses it.
- The seven hosted engines keep running outside the drained switch window.
- The repository is public: tracked files carry no company-derived wording.
- The composition review, the final review and the documentation closure of
  the parent plan stay required.

## Assumptions

- The rollout controller and the installed-answer harness can be bound to the
  third funding generation without changing product code.
- The verified rubric names the source references of each of its five cases.
- About twenty-three paid turns fit the remaining authorization once the
  guard balances follow the owner split. The observed mean on K3 is USD 0.32
  a turn; the plan re-estimates it for the chosen stage routes before any
  dispatch and reports a shortfall with its figure.
- A model that returns the judging verdicts reliably is reachable through a
  provider route the hosted engines already hold credentials for.
- Each owner profile can read every source the rubric references for the
  cases it runs. The plan checks this before dispatch.
