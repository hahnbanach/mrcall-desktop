---
date: 2026-12-03
kind: execution-plan
status: active
brief: ../briefs/2026-12-03-memory-quality.md
owner: Product memory implementation session
---

# Deliver reliable company memory on the installed engine

## Current work — verify what the company remembers

This is the operating plan for [product memory](../briefs/2026-12-03-memory-quality.md).
Start here. The first deliverable is a measurement of what the stored cards
retain and what a fresh client can recover from those cards alone. The R5
answer release is paused by the operator. Its installed state and remaining
obligations are in the [paused measurement](2026-12-15-r5-evidence-coverage.md).
Earlier handoffs, budgets and dispatch instructions in the historical record
below are inactive. No live operation follows from this documentation update.

### What the evidence establishes

- The December 3 sample has 2,725 rows, including 11 empty or truncated
  fragments. Six inspected cards describe the same person. A shared
  identifier alone cannot establish that the other matches are duplicates.
  These are baseline observations. Current prevalence is unknown.
- The installed client tests on earlier builds demonstrate a correction on
  the same card, prior version retention, unchanged replay, fresh readback,
  sharing and isolation. Two synthetic chat observations converge on one
  person. A separate email exercise tests correction, replay, namesakes
  and exclusion. Keep controlled transport cases separate from live replies.
- The retained K3 benchmark scores 9/10 for memory decisions, 6/6 for
  extraction and 13/13 for merge and verification. These test sets overlap.
  Price correction fails one case. None estimates accuracy on the existing
  company store. The writer under `engine/zylch/memory/mnemonic/` and
  `engine/zylch/workers/memory.py` match between `dea41953` and `62eceb08`.
  The surrounding retrieval and answer paths differ.
- In the ten installed dev78 turns, eight return complete cards. Fourteen
  of 30 email openings explicitly carry a card link. Four answers cite
  project documents and two cite mail opened without that explicit link.
  Four turns abstain. A missing link in a citation tells us nothing certain
  about the influence of a card on an earlier search decision.

### Next verification, in order

1. **Establish a baseline before changing data.** The lead starts offline
   with the December 3 audit, the two-source correction receipts, the failed
   price case and existing installed observations. Identify the exact build,
   eligible company store, owner, source dates and card versions for each.
   Mark missing evidence unknown. Keep private records outside Git. Start with
   independent synthetic companies and use authorized evidence for the
   operational sample. Include unseen examples alongside known regressions.
2. **Check the content before ranking it.** Freeze expected facts from
   authorized source evidence independently of the cards. For each fact
   record whether the source was processed, which entity was selected, the
   write decision and the value actually committed. Inspect versions, source
   links and any later consolidation. Distinguish an absent fact, an incorrect
   value, a duplicate, a wrong subject, an obsolete value presented as current
   and a fact intentionally excluded by policy. Check quantities, dates,
   negation, corrections and planned versus completed work.
3. **Measure retrieval separately.** Use a fresh authorized client with
   only card and fact lookup available. Expose only stored card content and
   facts to the answerer. Strip `email_sources` including IDs, subjects,
   snippets and pagination. Exclude excerpt-only discovery results
   (`card_excerpt`), original-document tools, project text and the answer key.
   Keep source identities and links available only to the independent checker.
   Record the query, ordered card IDs, rank of the first adequate card and
   whether the returned content supports the expected answer. Compare with
   the stored version and with a separate run allowing original sources.
   Preserve the same question, scope and snapshot. Report changes in recall,
   wrong answers and abstentions. Do not weaken production citation checks.
4. **Repair the first demonstrated loss.** Extend the existing
   [writer, indexes and consolidation](../../engine/docs/features/entity-memory-system.md).
   Reproduce each failure before fixing it. Compare model decisions on the
   same inputs if the evidence points to model selection. Review any change
   to acceptance or implementation scope before coding. Recheck the affected
   cases and independent controls through the normal installed client.
5. **Prove prevention before historical repair.** Verify creation, correction
   on the same ID, retained history, unchanged replay without duplicate
   effects or charges, two-source convergence, namesake separation and
   company isolation. Require independent readback and review on the target
   build. For legacy data, rehearse a reversible disposition on a copy first.
   Preserve owners, links, aliases and downstream references. Never combine
   records solely because they share an address or phone number.

### Completion evidence

Report counts and denominators separately for eligible source facts retained,
wrong or missing facts, cross-entity contamination, duplicate cards, correct
retrieval when the fact is present, and complete card-only answers. Separate
current and historical values, synthetic and operational samples, unknowns
and tool failures. Compare before and after on the same cases. Retain every
failure and identify the earliest observed divergence. The lead owns the
comparison and independent reviews. No overall success percentage follows
from the ten R5 turns or from the model benchmark.

Memory acceptance remains open until the brief's installed checks and the
legacy disposition have evidence. The separate answer release retains all
[seven criteria](../briefs/2026-12-09-r5-release-criterion.md), rollback,
billing and final-review obligations. Neither result closes the other.

### Offline baseline and repair order (2026-12-15)

- **Baseline test suite (`b27e6105`)**: `engine/tests/memory/` passes 685 and
  fails 17 from pre-existing drift (`test_offboard.py` missing
  `delete_account_rules`, `test_mnemonic_join_guards.py` missing
  `AssignmentEnrollment`, `test_mnemonic_owner_identity.py` `StopIteration`,
  `test_company_scope.py` incomplete observation identity, and
  `test_mnemonic_kernel_inventory.py` sibling kernel drift).
- **Consolidation baseline**: on the 2,725-row December 3 operational copy
  (2,182 `user:` rows), union-find collapses 541 rows into one component via
  shared internal-domain addresses, and star pairing (`cluster[0]` vs
  `cluster[1:]`) checks 849 pairs and finds 5 of 436 eligible intra-cluster
  pairs (431/436, 98.9% missed across 10 clusters; 323 sharing `Name:` and an
  external personal address). A 3-node synthetic switchboard cluster reproduces
  this (`0/2` eligible pairs found, genuine duplicate missed).
- **Card-only retrieval baseline (`HybridSearchEngine`, real `fastembed`, no
  `email_sources`, no `originals_only`)**:
  - Operational snapshot copy (`N=65`, `alpha=0.3`): `R@1=32/65` (49.2%),
    `R@5=40/65` (61.5%), `R@25=45/65` (69.2%), `MRR=0.5485` (`exact_name=15/15`,
    `punctuated_question_name=11/15 R@1 / 13/15 R@25`,
    `about_only_phrase=4/15 R@1 / 11/15 R@25`,
    `fact_topic_phrase=2/10 R@1 / 6/10 R@25`, `long_card_tail=0/10 R@25`). At
    `alpha=0.5`: `R@1=33/65`, `R@5=39/65`, `R@25=44/65`, `MRR=0.5524`. All
    33/33 non-rank-1 misses at `alpha=0.3` were outranked by `top1_fts_score > 0`
    from raw header substring matching (`Entity type: PERSON`, `Scope: entity`,
    `Email:`), trailing punctuation breaking name tokens, 220 legacy
    `STYLE`/`TEMPLATE` rows sitting in `user:`, and 256-token embedding truncation.
  - Synthetic two-company suite (`n=24`, `alpha=0.3`): `R@1=19/24`,
    `R@5=21/24`, `R@25=23/24`, `MRR=0.827`, zero cross-company or private-rule leaks.
- **Duplicate facts baseline**: 4 duplicate `(Category, Key)` groups (10 rows)
  appear in the December 3 snapshot copy; `facts_store.exact_fact(...,
  require_unique=False)` returns the oldest stale row.

**Ordered repair milestones (zero paid calls, offline first):**

1. **Milestone A — Consolidation key-grouped multi-anchor pairing**: add
   `cluster_key_groups` in `engine/zylch/memory/clusters.py` and multi-anchor
   pairing with donor-redirect tracking in `engine/zylch/memory/consolidation.py`
   while preserving `has_evidence`, `settled`, `PairItem`, `PAIR_CAP`, and
   `admits_merge`.
2. **Milestone B — Dual-field tokenized IDF lexical search**: add
   `engine/zylch/memory/lexical_search.py` and wire it into
   `engine/zylch/memory/hybrid_search.py` with Unicode word tokenization,
   punctuation stripping, scaffolding-label removal, and IDF-weighted
   `#IDENTIFIERS` + `#ABOUT`/`#HISTORY` scoring.
3. **Milestone C — Newest-row preference for non-unique fact lookup**: update
   `facts_store.exact_fact(..., require_unique=False)` in
   `engine/zylch/services/facts_store.py` to return the latest `updated_at` row
   while preserving `require_unique=True` fail-closed uniqueness.
4. **Milestone D — Verification and reversible legacy rehearsal**: add focused
   regression tests, re-measure Before vs After offline on the frozen synthetic
   and 2,725-row snapshot suites, rehearse reversible legacy disposition on an
   isolated copy with digest rollback proof, and pass independent review before
   any installed-build verification.

#### Offline repair results (`bf5fafa1`, 2026-12-15)

- **Consolidation key-grouped multi-anchor pairing**: on the 2,725-row
  operational snapshot copy (2,182 `user:` rows), reachable eligible pairs rise
  from 5/436 to 436/436 across 367 direct-key sub-groups (323 sharing `Name:`
  and an external personal email; 106 duplicate donors folded in simulated merge
  replay). On the 3-node synthetic switchboard cluster, genuine duplicate
  reachability rises from `0/2` (`False`) to `1/2` (`True`).
- **Dual-field tokenized IDF lexical search (`default_alpha=0.5`)**:
  `engine/zylch/tools/factory.py` aligns chat search `default_alpha` from `0.3`
  to `0.5` matching `HybridSearchEngine` and the mnemonic writer;
  `lexical_search.py` masks emails and non-date 7+ digit phones atomically and
  preserves dates, while `_exact_match_score` normalizes phone formatting within
  single lines. On the 2,725-row card-only benchmark (`N=65`, real `fastembed`,
  no `email_sources`, no `originals_only`):
  - At `alpha=0.5` (chat default): `R@1=47/65` (was 33/65), `R@5=59/65` (was
    39/65), `R@10=62/65` (was 41/65), `R@25=63/65` (was 44/65), `MRR=0.8056`
    (was 0.5524); `exact_name=15/15`, `punctuated_question_name` `R@5=15/15`
    (`MRR=0.9056`), `fact_topic_phrase` `R@25=10/10` (was 5/10),
    `about_only_phrase` `R@5=13/15` (was 9/15), and `long_card_tail` `R@5=8/10` /
    `R@25=9/10` (was `0/10`).
  - At `alpha=0.3`: `R@1=42/65`, `R@5=51/65`, `R@10=54/65`, `R@25=54/65`,
    `MRR=0.7084` (was 0.5485).
  - Synthetic two-company suite (`n=24`): `R@1=22/24`, `MRR=0.919` (at both
    `alpha=0.3` and `alpha=0.5`), zero foreign-company or peer-private leaks.
- **Duplicate facts newest-row preference**: `facts_store.exact_fact(...,
  require_unique=False)` returns the newest `updated_at` row (synthetic
  `exact_fact_picks_oldest_stale_row`: `True` -> `False`), keeping
  `require_unique=True` fail-closed.
- **Reversible legacy disposition rehearsal**: dry-run + apply + rollback on
  an isolated snapshot copy produced identical pre/post-rollback SHA-256 digests
  (`96d73f84da616ee209c7b0597e68627e1707e9384219ec56e5aed0d394150d60` vs
  changed apply digest `ccae434a18974e9990efeb7275f782b1192403160c2a3fc3b930219fdbe279f7`)
  across 11 empty/truncated fragments, 57 partial/headerless `user:` rows, 220
  legacy `STYLE`/`TEMPLATE` rows in `user:`, and 4 duplicate `(Category, Key)`
  fact groups (6 losing rows folded and restored).
- **Test and installed-client checks (`bf5fafa1`, zero paid calls)**: `ruff check`
  clean, 284 passed across 15 focused memory/service/worker test files, and
  17/17 passed on the installed `cs-kernel` end-to-end WebSocket journey.

#### Live canary acceptance and controlled cleanup (`dev79-bf5fafa12e46`, 2026-12-15)

- **Canary activation**: immutable release `hosted-engine-0.1.57.dev79-bf5fafa12e46`
  (hardlinked, `18.47 MB` unique delta, byte-identical `engine/zylch` to `bf5fafa1`)
  is active on one canary account (`C06xHKoRcfdz94FaLPKuJuo0xVo1`), with full
  pre-switch SQLite and systemd drop-in backups saved outside Git under
  `/home/mal/.local/state/codex-evidence/memory-quality-20261215-live/backups/`.
  The other two dev78 accounts, four dev16 accounts, and paused R5 remain untouched.
- **Authenticated live client acceptance (`124-cs`, synthetic marker)**:
  - **Create + same-ID correction + unchanged replay**: committed 1 synthetic
    company card with email and phone indexed, updated that exact card ID in
    place (`74 EUR`, retaining prior `120 EUR` version in `blob_versions`), and
    replayed the unchanged correction without adding a duplicate blob or history
    paragraph. Synthetic test rows were removed afterward (`0` remaining).
  - **Fresh retrieval & isolation**: `cs ask` returned the updated `74 EUR` value
    from company memory (qualifying non-mail-verified fields), and `0` synthetic
    rows exist in the separate company store.
- **Controlled reversible historical cleanup & live consolidation**:
  - **Deterministic cleanup (`USD 0`, transactional with rollback manifest)**:
    removed `13` empty/truncated `#IDENTIFIERS` skeletons (`13 -> 0`), folded
    `6` losing duplicate `(Category, Key)` fact rows across `4` groups into
    `blob_versions` + `fact_history` (`4 -> 0`), and moved `218` legacy
    `STYLE`/`TEMPLATE` rows out of `user:<key>` into `template:<owner_id>`
    (`218 -> 0` in `user:`, preserving contents and owner visibility).
  - **Live consolidation sweeps (`dev79` canary)**: 1 automatic post-update pass
    (`24` merges) plus 4 sequential `memory.reconsolidate_now` passes (`25`, `25`,
    `25`, `3` merges) folded **102 duplicate entities** with `0` failures and
    `0` review holds (`stopped=''` convergence at `2,771 -> 2,650` total blobs:
    `1,894` `user`, `538` `facts`, `218` `template`; `3,593` retained versions;
    `6` remaining unsettled eligible intra-cluster pairs).
  - **Post-cleanup retrieval check (`N=65` frozen queries, real `fastembed`,
    `alpha=0.5`, alias-resolved)**: `R@1=47/65`, `R@5=57/65`, `R@10=60/65`,
    `R@25=61/65`, `MRR=0.7920`, and `STYLE/TEMPLATE@1=0` (was `33/65` R@1,
    `0.5524` MRR on Dec 3).
  - **Total canary spend**: `USD 2.8052` new spend (`USD 3.2378` total day on
    canary, well under its `USD 15/day` cap; `0` open reservations).
- **Operational follow-up & remaining obligations**: during the final sweep's
  `16,426`-pair scan over large internal-address sub-groups, synchronous CPU
  loops inside `_decide_pairs` timed out the client WebSocket keepalive ping
  (1011 at 71s) while the server completed convergence cleanly; periodic
  `await asyncio.sleep(0)` yielding in `_decide_pairs` stays as a small
  non-blocking improvement. Promoting `dev79` to the four remaining `dev16`
  units stays gated on operator sign-off while paused R5 stays untouched.

#### Fleet promotion to Production and Support (`dev79-bf5fafa12e46`, 2026-12-16)

- **Rollout & service health**: Updated the systemd drop-ins for Production and
  Support from `dev78-62eceb080755` to `hosted-engine-0.1.57.dev79-bf5fafa12e46`
  (preserving Production `--operator-config`), reloaded systemd, and restarted
  both units (`active (running)` alongside Mario on `dev79`). The four `dev16`
  units and paused R5 remain untouched.
- **Verification**: Both promoted units answered `system.capabilities` and
  `memory.status` JSON-RPC calls cleanly. Production live `ask` smoke passed
  under the current release (2026-12-16 spend: Production 9 calls / USD 0.152162;
  Mario 9 calls / USD 0.340545; Support 0 calls / USD 0.00; zero open
  reservations created today across all three). Free disk space on `/` stayed
  above 2.0 GB (`2.2G` available).
- **Support store structural cleanup (USD 0)**: Applied a reversible SQLite
  migration preserving group ownership under `/home/mrcalld/.zylch/memory/`:
  removed 19 bare `#IDENTIFIERS` skeletons (empty truncated rows) and moved 112
  legacy `STYLE`/`TEMPLATE` blobs out of `user:` into per-owner `template:`
  namespaces while dropping 8 stray `person_identifiers` links. Store totals
  shifted from `2,413` blobs (`1,626` `user`, `777` `facts`, `10` `template`) to
  `2,394` blobs (`1,495` `user`, `777` `facts`, `122` `template`) with `0`
  empty skeletons, `0` remaining `STYLE`/`TEMPLATE` rows in `user:`, and `0`
  exact duplicate `facts:` groups (`mutation_seq` `530 -> 531`).
- **Support obligation (resolved 2026-12-17, note below)**: Support's `.env` retains pre-existing
  retired model `claude-sonnet-4-5` (absent from `budget_pricing.PRICES`),
  which pauses LLM turns and consolidation (`AI paused: model pricing is not
  configured for this model.`). Replacing `claude-sonnet-4-5` and triggering
  Support's live LLM consolidation sweep awaits operator model selection.
  Resolved 2026-12-17 by the
  [saved-model retirement](2026-12-17-saved-model-retirement.md): Support's
  `.env` holds no hand-written model, and its memory processing and
  consolidation run paid on its balanced table models.
- **Evidence & rollback backups**: Saved outside Git under
  `/home/mal/.local/state/codex-evidence/memory-quality-20261215-live/`
  (pre-switch drop-in backups, Support pre-switch DB copy, cleanup manifest,
  post-cleanup audit, and spend receipts).

<details>
<summary>Historical delivery record through December 9, including earlier operational instructions</summary>

## Protected historical replay before staging

The approved repair verifies all recorded CHAT case revisions before selecting
the revision authorized by the publication source. Reconstructed outcomes must
match the original authenticated case artifacts and protected accounting.
The replay rejects unknown fields, duplicate evidence, altered artifacts and
missing observations. The package gate runs the offline provenance CLI against
the complete protected history at `3231d7be`. The source binding for
`326be8f7` remains immutable. A corrected release uses a separately versioned
package evidence directory and a fresh independent composition review.

## Resume R5 from the direct CHAT gate

### Claude handoff — R5 paused after the dev67 live interruption

This checkpoint governs resumption. Earlier funding and dispatch instructions
below document previous runs. The operator's December 9 authorization covers
USD 10 of further application-provider spend; USD 0.847146 is settled and one
USD 0.244538 reservation is open against it. Account for coding-agent and
provider usage separately. Preserve the existing automatic goal block.

**Verified state**

- Hosted fleet: three running R5 dev17 engines (`dea41953`) and four dev16
  engines (`626d303d`). The candidate line is
  `origin/memory/r5-original-ranking`: dev67 is commit
  `f9ca0eb7baba6291a3f8ed5ffcf2b1add46ed5e5` and the tip is dev70,
  `7e8877d08891e0d2a41aded66578bafd2d4f8cec`. No candidate is merged into
  main or deployed. Production, Mario and Support are the existing R5
  canaries.
- Dev60 passed the live original, including all four required facts and local
  citation support. Its ordered Sonnet regression failed with HTTP 400 on the
  audit grammar. The dev64 Sonnet diagnostic accepted its smaller audit schema.
  Dev66 changed that schema and the live diagnostic reproduced HTTP 400.
  No candidate has passed the full ordered sequence. The six-question archive
  graded 3/6 on dev58, 1/6 on dev63 and 0/6 on dev64. On dev64, the parser
  rejected 45 correctly qualified document–passage references from five
  drafts. The sixth writer timed out.
- Dev67 binds qualified references to the actual authorized document, restores
  the smaller audit schema, separates proof collection, reserves early search
  capacity across authorized source families and paginates large email reads.
  Controlled authenticated CHAT passes 252 scenarios, including historical
  email discovery and source binding across pages. All 16 protected role
  fingerprints match. The exact commit passes CI for memory writes
  (`48340075764`), kernel journey (`48340075871`) and RPC (`48340075602`).
- The first dev67 original in `detached-f9ca0eb7` has a consumed intent and
  no answer, `accounting.json` or `post.json`. Its request records
  `request_failed` 175.7 seconds after the intent. The cause is an outside
  stop of the trial unit by the supervising coding session; the unit
  deactivated cleanly with no engine exception. The failed cleanup receipt
  is the gate's own stop of a unit that was already gone. Its regression
  and blind slots are unused.
- The trial unit, its mount namespace, its `/dev/shm` working copies, its
  sockets and the paid serial lock are gone or free. The seven hosted units
  kept their 07:01:53 UTC start and have no new drop-in, pause or drain.
- The payer ledger holds seven reservations for the trial. Six are settled
  for USD 0.083394, equal to the six provider receipts after per-call
  rounding up to the micro-dollar. The seventh, `c06c5ab1`, is open with a
  USD 0.215184 bound and no usage row; the request was in flight for 99.9
  seconds when the unit stopped and no provider identifier was received.
  Whether the provider billed it is not established. The eight earlier open
  reservations are unchanged at USD 2.845550. With the later trials, the
  qualification journals account for 745 reservations: 735 settled for
  USD 20.763329 and ten open with a USD 3.305272 bound. The tenth open
  reservation is the dev68 proof request `034c163c`. No payer reservation
  of the interrupted trial's interval is unassigned. Nothing in the engine closes an open
  OpenRouter reservation after its process dies; it stops gating the payer's
  daily cap one hour after creation and stays in the harness prior-liability
  count. These are application-provider figures and exclude coding-agent
  usage.
- The surviving trace demonstrates no dev67 defect. The cross-family
  recovery fired after three project rounds as designed and issued the
  memory and mail searches. An offline replay without network reproduces all
  eight read digests. The memory result contains the card of the primary
  email that dev60 opened on its passing run, at search rank 11; the mail
  result does not contain that email. The interrupted seventh request is the
  `original_selection` review over 53 candidates, where the primary sits at
  position 41. An invalid selection reply falls back to ranked positions 4,
  1 and 2, which exclude it. The same stage took 13.7 seconds on the
  `725cb51f` original, and other K3 calls in earlier trials took 64.8 and
  117.9 seconds, so 99.9 seconds is slow without being a demonstrated hang.
  Whether the selector picks the primary is the open observation.

- The production acceptance guard is on its third generation. The second
  generation had USD 1.092446 left, and single reservations reach about
  USD 1.0, so a turn would have been refused after consuming its intent.
  The operator authorized USD 10 of further provider spend on December 9.
  On the live production ledger the second guard is closed with its audit
  retained, and `_dev67_funding_` is active with the earlier remainder plus
  USD 6.5, an allocation of USD 7.592446. The other three guards are
  unchanged. The mechanism, rehearsal, backup and receipts are in
  `funding-gen3-dea41953` under the private evidence root. Every reader
  still bound to the two-generation module now refuses production: the
  archive harness, `paid-dea41953`, and the `rollout-dea41953` controller,
  hooks and balances. Bind the controller to the generation chain before any
  baseline, closure or recovery window, because its recovery closure would
  otherwise record all guards closed while the third still admits.
- The fresh dev67 original ran in `detached-f9ca0eb7-r2`, a sealed successor
  that carries the interrupted trial's seven reservations as prior
  liabilities. It passes technically in 398.3 seconds with 13 charges
  settled for USD 0.314989 and no open reservation. The selector opened the
  primary email, so the dev67 retrieval repair holds on a real turn. The
  delivered answer is a whole-answer abstention and fails the rubric 0/4.
  The writer produced six units and the audit accepted all six. The grounder
  marked U1, U2 and U3 supported and essential for the two requirements.
  `confirm_propositions` then rewrote all three to insufficient because the
  grounder listed the senders of the cited emails as speaker voices while
  the proof attested none; none of the three statements names a person. U5
  lost its only contribution to a case-sensitive containment test in
  `grounding_item`, so it was essential for nothing. Only U5 reached the
  final selection and nothing was published. An offline replay of the
  recorded replies reproduces the certified set and the empty publication.

- Dev68 (`81ce0184`, wheel `348503d6`) carries both certification repairs.
  The recorded dev67 replies replayed through it certify U1, U2, U3 and U5
  and publish three units with valid citations. Its 255 controlled CHAT
  scenarios pass, the 16 protected role fingerprints and the compact
  grammars equal dev67, and CI passes for memory writes (`48381273893`),
  kernel journey (`48381273475`) and RPC (`48381274063`). An independent
  review accepts the repair logic and returns REVISE for test fixtures that
  echo recorded company wording; the repository is public, so the fixtures
  move to an unrelated invented domain.
- The paid dev68 original in `detached-81ce0184` fails technically. It opens
  the primary email, completes the write and the audit, and reaches the
  500-second internal deadline inside `compact_proof`. Ten charges settle
  for USD 0.220203 and the proof reservation `034c163c` stays open with a
  USD 0.244538 bound. The published text is a whole-answer abstention. The
  stage times are 92.6 seconds of discovery, 74.8 of original selection,
  143.1 of writing, 45.6 of audit and 87.6 of interrupted proof. The
  completed dev67 turn needed 392.9 seconds for the same chain, and dev60
  needed 198.9 before the proof stage existed and with a 42.9-second write.
  The worst observed stage times sum to about 540 seconds, so ordinary K3
  latency variance alone exhausts the deadline.

- An offline preview drives the dev68 code from the recorded dev67 replies
  to the final response and grades it as the release grader would. The
  rendered answer meets 4/4 core criteria and all 11 citations recompute. It
  would still most likely fail. U2 turns correspondence about one offer into
  a general statement and is not needed, because the primary email already
  answers that requirement. U1 and U3 each splice a clause from another
  email into a sentence bound to the primary, so the visible label lists two
  sources. The grounder marked U1 and U2 essential for the same requirement,
  the selector returned an empty choice, and the fallback published every
  certified essential unit. The requirements stage had already recorded the
  primary email as the direct evidence of both requirements. The preview is
  engineering evidence and writes no grade receipt.

- Dev69 (`6c070765`, wheel `b732245a`) asks the proof beside the audit,
  moves the compact cutoff to 550 seconds, answers each requirement from
  units bound to its direct evidence, tells the writer to keep a statement
  on one document and uses invented-domain test fixtures. Its 271
  controlled scenarios pass, fingerprints and grammars equal dev68, and CI
  passes (`48399677903`, `48399677595`, `48399677830`). Two independent
  reviews accept the concurrency, the deadline arithmetic and the fixtures
  and return REVISE for edge cases: the repair-skip check must share the
  whole selection logic, and a comparison bound only to other documents
  must stay a supplement.
- The paid dev69 original in `detached-6c070765` is a diagnostic and not a
  qualifying run. It passes technically in 374.9 seconds with 11 charges
  settled for USD 0.311954 and no open reservation. The audit and the proof
  start together and the chain ends 180 seconds before the cutoff. The
  selector opens the primary email. The answer is again a whole-answer
  abstention, through a fourth mechanism. `question_requirements` stops at
  its 768-token cap with no visible output, 549 of the tokens being
  reasoning, and the turn falls back to the whole question as one
  requirement without direct evidence. The writer follows the
  single-document instruction: five of six statements cite one email, two
  of them the primary alone. The audit accepts every unit and links none to
  the requirement. The proof reply then fails local validation for all six
  units: fact witnesses placed outside their anchor, attribution witnesses
  for names the statement does not display, and witnesses with an uncited
  anchor. One invalid witness voids a unit, so no unit reaches the link
  stage or grounding and nothing is published. The proof instruction asks
  both for the issued passage a witness intersects and for a fact witness
  at its anchor. An offline replay reproduces the six voided units.
- Three completed K3 turns on this question on December 9 lose the answer
  at three different stages: local certification, the time budget, and
  proof witnesses after a truncated requirements reply. The offline preview
  adds a fourth, content scope. The chain is about ten sequential model
  calls, and any one unusable reply ends in abstention.
- Dev70 (`7e8877d0`, wheel `6e360b70`) contains the review corrections, a
  1280-token cap for the requirements, selection and link replies, and one
  repeated request after a cap-exhausted or empty requirements, coverage
  plan or original selection reply. Its 282 controlled scenarios pass,
  fingerprints and grammars equal dev69, and CI passes (`48410024637`,
  `48410025056`, `48410024522`). The sealed folder `detached-7e8877d0` has
  four passing preflights and an unused original intent. Dev70 has no
  independent review of its three commits. It repeats no compact-chain
  request after an unusable reply and does not change proof-witness
  validation, so the recorded dev69 replies still publish nothing on it.
- A measurement over the receipts of all 35 compact-chain K3 turns from
  dev54 to dev69 counts 10 published answers and 25 lost ones. By the
  analyst's reading, 24 of the 25 first losses have a cause repaired in a
  later candidate, each at a different stage from the next loss. A K3 reply
  that stops at `max_tokens` returns no usable text and spends most of its
  cap on reasoning, 545 tokens or more of 768 where the count is recorded.
  Within the compact-chain turns this happens in 5 of 34
  `question_requirements` calls, 5 of 19 `coverage_plan` calls, 1 of 28
  `original_selection` calls and 1 of 4 `compact_select` calls. Eleven of
  14 list-form audits link no unit to any requirement. The write, audit,
  ground and proof stages never stop at their cap. For the chain as built
  in dev69, one K3 turn publishes an answer with estimated probability 0.61
  (90% interval 0.39 to 0.76) and seven consecutive turns with 0.03 (0.001
  to 0.15). Crediting the dev70 repairs gives 0.68 (0.45 to 0.84) for one
  turn and 0.07 (0.004 to 0.29) for seven. The estimates pool candidates
  with different prompts and caps and assume independent stages. Five of
  the ten published answers pass the independent grade, all from dev58 to
  dev64; the failures are extra or over-generalised content, attribution
  and support. The current chain shape has no graded published answer, and
  no archive question has run on dev67 or later. On the direct Sonnet route
  two of three audit requests returned HTTP 400 and the current proof
  grammar has never been sent. Modelled elapsed time for the current chain
  is 396 seconds at the median and 540 at the 99th percentile. The
  analysis scripts and outputs, the replays, the offline preview, the
  review logs and the worker reports of December 9 are in
  `session-20261209-claude` under the private evidence root.

**Private evidence** — use the existing root under
`~/.local/state/codex-evidence/mq-dec-delivery`. The `detached-f9ca0eb7`
manifest SHA-256 is `2c530485b1a95c7b47d98834c6d41f412689b50b488f5afecf23e3ede8d0126e`.
The adjacent `detached-f9ca0eb7-archive` offline manifest SHA-256 is
`b7f9b983813f7d913f58ac929c92eae6fcd8ba9eca27e2e694eb0894593cd4c0`.
The dev67 wheel in `/tmp/mrcall-ai-kit/r5-native-catalog/wheel/` has SHA-256
`99a9bc024e3246bf6ac7926284608d916d70d988cd30f9a0ada5b43ffc5a0653`.
Earlier private grades, gate receipts and rollout evidence remain in place.

**Remaining, in order**

1. Follow the [R5 release plan](2026-12-09-r5-release-criterion.md). The lead
   chose both changes on December 9 and 10: the chain's stages after discovery
   move to Sonnet 5.5, and the fleet release is judged on the twenty installed
   answers against the installed baseline in place of the ordered pre-install
   sequence. Paid turns resume under that plan's dispatch rules. Dev70 has an
   independent review with one required repair, and the unused original
   intent in `detached-7e8877d0` stays unused.
2. The ordered sequence below is retained for a later quality measurement
   and no longer gates the fleet release. With fresh authorization and a
   budget, use a fresh, reviewed intent for the candidate under test. Grade the
   delivered original independently. Only a passing original unlocks the
   ordered regression and only a passing regression unlocks the protected
   blind. Confirm Sonnet accepts both audit and proof in a real enrolled turn.
   Use the separate nonblind diagnostic only if the ordered runs cannot
   establish this. Finalize the archive preflights and grade all six archived
   questions on the viable candidate. Keep technical, semantic and local
   support results distinct. Reuse matching evidence and avoid paid whole
   batches on candidates with a demonstrated release-blocking defect.
3. Follow M3, M4 and the legacy/closure sections. Bind the reviewed package to
   the tested runtime, prove reversible canary and rollback, verify the 20
   installed answers, ordinary company-memory isolation/correction and both
   headless clone effects. Run documentation closure and a separate final
   review before any approved fleet rollout, then verify all seven engines.
   Legacy data changes require verified prevention and targeted undo. Desktop
   acceptance, Apple notarization and business-funded credit checks retain
   their separate prerequisites. Keep the delivery plan open.

**Current integration order (December 9).** Build the next non-live
candidate now on the dev46 product branch at `f2bd7abb`. The real dev46
retrieval opened the original, but its final answer failed 0/4. The two
source-bound meeting answers passed substance and local support only in a
detached synthesis experiment. In the four other fresh trials only the
narrow quotation passed both checks. The final material-comparison pilot
rejected a false economic comparison and published nothing for an ambiguous
individual attribution; its attribution control lacked a valid final verdict.
None of its four subsequent intents ran. Leave all those receipts intact.
The experimental scores direct engineering and do not gate construction
of a testable wheel. Do not copy private runners or case fixtures into
the application. Perform subsequent quality work on the ordinary product.

Extend the authenticated read-only business-answer path in `process_message`
and `_source_verdict`. Preserve the dev46 authorized original discovery,
protected role presets, provider enrollment and native admission. After
real reads, use the measured concise source-bound generation and complete
independent audit. Provide case-independent readable source blocks anchored
to the bytes actually opened, governing headings for supported formats,
and explicit scope for mailbox speakers, dates, revisions, absence and
conflict. Present the validating passages for each material assertion,
including any dependencies or operands needed for derived comparisons.
Compare the requested scope to the actual authorized sources to catch
material omissions. Permit one bounded correction, retaining supported
words when repairing bindings and permitting a source-backed addition if
a necessary condition is missing. An unbound trailing sentence must be
correctable. Check the entire resulting text and its source coverage.
Deliver valid independent partials where coverage is incomplete, preserving
qualified uncertainty and the original question's language. Do not present
unsupported or rejected content as verified. Preserve native cost, deadlines,
partial outcomes, tenant isolation, ordinary conversation and actions.
Use measured template-specific low effort on the enrolled K3 route only.
Keep the native enrolled provider contract on other routes and verify it.

Run the selected wheel through the actual authenticated CHAT entry, first
on the original and the six archive regressions, with their real read tools,
fresh histories and independent grading. Preserve the earlier six-case
classification as diagnostic evidence, with the null or unexecuted cases
explicit. The original, previously consumed regression, and still-sealed
blind case require technical and semantic passes on the same wheel, in
that order. Use actual failures to drive the next bounded repair. Do not
add a separate simulator as another prerequisite to building or testing
the candidate. Verify the 16 role identities and native finances, then
follow the existing reversible packaging, three-canary installation,
twenty ordinary CHAT turns, client/email/clone/legacy work, final review
and fleet release. Production and Desktop distribution keep their separate
authorization and evidence requirements.

The integrated dev54 wheel actually entered compact synthesis on the
ordinary original. The final draft included one primary-source unit
covering all four requirements. All its citation intervals resolved and
the native audit approved its support, binding, attribution, timing,
relevance and independence. However the common filter treated the audit's
false comparison flag as a veto even for a non-comparative statement.
All 20 proposed units across two passes were classified non-derived with
this flag false. None reached the separate attestation. The delivered answer
failed 0/4 in 391.637 seconds, with ten settled calls for USD 0.376345.

On the candidate branch explicitly distinguish an inapplicable comparison
check, a verified comparison and a failed comparison. Make applicability
and its meaning unambiguous in the actual native audit schema and all
consumers. Preserve independent attestation of direct paraphrases and
the source, units, conditions and economic-basis checks for genuine
qualitative or quantitative comparisons. A non-derived comparative claim
still requires verification. A malformed or contradictory verdict grants
no exception. Verify the recorded product-stage failure on the installed
wheel and exercise direct, comparative, ambiguous and mixed partials via
the authenticated CHAT entry. Use the already approved archive questions
on the integrated wheel; do not infer publication quality from the replay.

On dev55 the real audit applies the new comparison result correctly to all
12 non-comparative units. However the source planner suggests projects
alone for every requirement, including two with zero direct evidence.
The selector only sees projects and no mail search runs. The correct
original email is not opened. A forward attestation completes; its
reverse request times out with no provider ID. Eight calls settle for
USD 0.426984 and a separate USD 0.087037 hold stays open. The ordinary
answer fails 0/4. The sealed regression and blind intents remain unused.

Treat the planner's source families as priorities inside the actor's
actual authorized channels. When a material need lacks direct support
and an eligible primary channel remains untried, use bounded targeted
discovery in that channel before declaring exhaustion. A successful read
of a related project alone does not close this condition. Preserve explicit
user source limits, permissions and the ability to answer when other
channels are absent or yield nothing. Keep selection over genuinely
discovered locators, including authorized links. Avoid repeated queries
over an unchanged result set. Exercise the recorded projects-only plan
with ordinary CHAT, an actually relevant linked original, an unavailable
source and an explicit restriction. Separately admit required attestation
pairs against the joint remaining time and money, allow unused time to
flow to the second check, and retain only complete evidence. Preserve
the safety checks for false comparisons and scoped partials. Measure the
same-wheel original and six ordinary archive questions; an original
failure cannot unlock regression or the blind test.

The six ordinary dev55 archive turns deliver six abstentions. In four,
the original is opened and contains the relevant facts. In the other two,
a follow-up confirms the minimum quantity but lacks the full quotation.
Across the six turns the direct-attestation stage issues 17 forward and
10 inverse requests. Ten forward decisions are supported. No inverse
returns the unsupported decision demanded by the publisher. Fourteen
requests spend all 2,048 output tokens on reasoning with no visible text.
The inverse repeats the supported statements and appends an alternative
interpretation; the judge's partial-support option applies to that mixed
input, so the two prompts are not logically complementary. Empty output
does not establish rejection.

Replace this paired test for direct paraphrases and quantitative bases
with a separate source-grounding audit on the installed product. Keep the
first compact answer audit and the substantive protections it exercises.
For each claim or shared economic basis submit the actual proposition in
the scope in which the user will read it, its own evidence IDs, context,
and any competing authorized evidence. Ask about only that proposition.
Use bounded groups with distinct required decisions. Identify insufficient
support, contradicted details, missing conditions, or attribution changes;
never require a manufactured inverse of a true statement. For calculations
prove the source basis applies to the actual subject, unit, period and
service in addition to the arithmetic. Keep local evidence for operands.
Only a fully supported decision on the exact claim can authorize it.
Preserve independent verified facts if another decision is negative,
unavailable, or truncated. No empty or partial semantic verdict supplies
affirmative evidence. Register a precise bounded compact shape and
measure the real low-effort K3 request; retain provider-specific routing
and native cost/time admission for remaining groups and final delivery.
Validate unsupported direct amounts in words and figures, false timing,
wrong unit, two clauses with only one supported, and with/without an
authorized source. Measure the ordinary original and the six archive
regressions on the resulting wheel. Preserve dev57's scope and source
recovery; its live original is a separate observation.

On the real dev58 original all four required elements are delivered with
the primary source attribution. The technical outcome passes at 308.484 s;
18 calls settle for USD 0.437534. The overall semantic verdict is FAIL.
The source-planning obligations added packaging and commercial shelf life
to a question about how the product is made and stabilized. Both the first
audit and `compact_ground` approved a statement that generalized a shelf
life attainable for a specific offer, and another that generalized the
capabilities of particular production lines. The publication included all
five approved independent units. Two of those actual units already cover
the four core requirements with the primary source. The repaired draft
was not used. Preserve the actual failed grade and full accounting.

In the normal CHAT path distinguish information explicitly requested
from contextual discovery hints, using the user's question as the sole
authority for expanding answer scope. Suggested search terms can lead
to originals but must not become extra delivery requirements. After
grounding, select a minimum sufficient set of independently verified units
against the actual question. Use only unit IDs; preserve their wording,
provenance and dependencies. Keep a condition whenever removing it would
make the retained answer incorrect. Require evidence for the scope of
the asserted proposition (who or what, modality, conditions, period and
whether it is a particular case or a general rule). Do not attest an
overgeneralization even if later selection might omit it. Assess local
support separately from whether the fact belongs in the answer. Preserve
valid independent facts and a specific scoped gap when time or support
is insufficient. Apply the selection to partial delivery as well as a
fully verified draft. Exercise unrelated paired questions with additional
terms requested vs incidental, and a necessary qualification that cannot
be removed. Reuse protected routing, hard deadlines, ACL and native
admission. Verify through the ordinary installed `chat.send` and the real
original before any release decision.

The six real dev58 archive turns deliver the core in all six answers.
Independent grading passes three answers and zero complete short/extended
pairs. All 90 cited spans match the source bytes. Only one answer passes
strict local support; two qualify and three fail. The private blind grade
digest is `99d5f9196d07132cb9df24a69259e8f8f50e0ea426529f89398d4f6b868b104f`.
All 72 native charges settle for USD 3.171040. Dev60 (`2c420d4c`)
implements minimum publication against the question. Its controlled
milestone passes; measure it independently on the original.

Preserve complete propositions through citation parsing and publication.
The extended technical answer lost both subjects when citation positions
separated each introduction from its continuation. Evaluate the actual
text that can be delivered with its source spans. Preserve attributed
speakers, antecedents and necessary qualifications through partial delivery.
Carry typed source dates from the tool receipt into the evidence, including
the distinction between revision creation and document update. A reported
payment requires its speaker; an inferred purpose, exclusive amount or
exclusive document entry requires its own local support. Keep the requested
supported facts if an attached claim fails. Use the existing compact
pipeline, preserve provider contracts and exercise paired, unrelated native
CHAT controls for these mechanisms followed by the installed original and
six archive questions. All existing release gates still apply.

The dev60 original passes the independent four-part rubric and local
support in 203.764 s with ten settled charges (USD 0.168830). The
ordered regression reaches the enrolled Sonnet native endpoint. Its
`compact_write` succeeds; its `compact_audit` returns HTTP 400 because
the compiled response grammar is too large. The rejected reservation
settles at zero with no usage receipt; the seven earlier calls cost
USD 0.169726. The regression intent is consumed and the blind slot is
unused. Preserve the failing wire digest and the positive original grade.

Bound the native compact audit schema to a form accepted by the enrolled
provider for representative full-size inputs. Keep exact local validation
of claim IDs, all mandatory decisions, dependencies and grounding, and
exercise the ordinary provider request with real enrollment. Check other
compact stages for the same proven failure mechanism. Preserve model
choice, irreversible spend records, native admission and the existing
deadline. Any receipt for a provider rejection must distinguish explicit
zero-charge settlement from a measured inference. Use fresh versioned
intents for the ordered tests.

On dev63 the installed kernel journey CI reports eight failures and
42 passes (run `48315195261`); the eight IDs also fail on the live
predecessor (`47909295400`). The two-response fixture hands the user's
final answer to the new source-access planner before the tool executes.
A replay with a valid access decision obtains the authorized card and
then exhausts the fixture at requirements planning. An ordinary CHAT
control already publishes a cited current card on this wheel. Extend the
existing test transport to distinguish actual provider stages and bind the
tool result to the corresponding invocation ID. Retain the journey's
original checks on write refusal, visibility, pause, replay, correction
and cross-account reads. Run all 50 cases with the pinned installed
kernel and repeat the workflow on the fixture commit. Preserve the
approved product wheel during this test-only change.

The dev63 original opens the same primary source as dev60, but earns
0/4. The audit marks all four complete statements relevant and supported
and both requirements covered, while returning no links between them.
The application treats the missing links as four explicit exclusions and
presents the repair with no outstanding requirements. It then rejects
the repair's additions for those requirements. Seven calls settle for
USD 0.199656, with no truncation or new open hold. Preserve the actual
failure receipt `51630071e71c43254d24e45e3d0f786fc0256c0ada975cefc048c5112e14c50c`.

Resolve internal coverage inconsistencies before treating a statement
as irrelevant or a requirement as satisfied. Reconcile only the issued
statement and requirement IDs against the actual question and existing
text, reusing bounded selection or assessment machinery. A missing link
is an unresolved decision. Preserve explicit exclusions, partial supported
answers, sentence-local provenance and hard native admission. Ground
and select the resulting statements before delivery. Test multiple needs
and multiple candidate statements with missing links, genuine irrelevance,
incomplete mapping and insufficient time. Demonstrate that the ordinary
CHAT can publish only the supported responsive subset. Measure the live
original and independently exercise the actual Sonnet compiler on a fresh
nonblind qualification input if the ordered regression is unavailable.

The first dev63 archive trial also exposes a distinct runtime defect.
An arithmetic operand repeats an unissued passage ID from an already
unbound draft. The local operand lookup raises `StopIteration` before
recovery; replay without the observer reproduces the exception. Validate
against the authorized catalog before operand lookup, return an unsupported
calculation for unknown IDs and skip arithmetic on already unbound units.
Keep intact responsive siblings and exercise normal bounded correction when
all proposed units lack admissible sources. Cover the actual failure shape
and a valid calculation beside a rejected one through ordinary CHAT.

On the dev63 archive the independent semantic grade is 1/6, strict local
support is 0/6 and no pair passes. The receipt is
`25ae811e46c823ba63f165fac3ae785926386cad0b1c7e7657edd22e8b776f45`.
The six turns settle 47 charges (USD 1.641065). Two substantive abstentions
contain pertinent verified units missing their requirement links. A third
never reaches a document about the requested event, while a fourth performs
no read: its pre-read source-scope decision spends all 768 output tokens
on the shared access-and-planning response. Only complete decisions grant
access. The one substantive answer omits speaker/recipient evidence in
one unit and cites a fragment ending mid-phrase.

Give the pre-read scope decision its own compact contract containing only
the permitted native channel families and any explicit restrictions.
Keep discovery hints and answer requirements in the later planner.
For long questions with a source restriction, prove that access decisions
are complete and case-independent, that an invalid or truncated decision
grants no read, and that accepted restrictions apply before the first tool
batch. Use the actual protected provider enrollment and native admission.
Separately locate the first catalog/search divergence for the short event
question and measure the actual source spans/adjacent headers available
to the final grounder before choosing changes to those mechanisms.

The dev64 original earns 4/4 on the core and fails strict support.
The selection call consumes all 768 tokens in reasoning with no visible
decision. Its fallback publishes all six associated units. The two
source-bound core units cover the question; binary need links alone permit
nine different pairs. Neither shortest text nor first ID proves sufficiency.
The delivered extras include named speakers absent from their own cited
spans and shelf lives from distinct offers with unresolved applicability.
Independent receipt `2701ba3c2fddcc8c7aef3f8ced200e4f0279ba651c7006dc4bdcfeebbf8eecd6`.

Build a verified basic answer for each question need before discretionary
expansion. Reuse the compact audit, link, grounding and selection stages.
Require explicit evidence that each retained unit contributes a requested
fact or a qualification essential to that fact. Preserve complementary
units and their dependencies. Bound decision output to the work actually
requested and prove sufficient visible output on the native enrollment.
If final selection is incomplete, publish the already grounded basic answer
with precise remaining gaps. Publishing every associated unit on an
absent final decision is unsafe. In paired CHAT controls force a truncated
final selection and add true but redundant facts: the basic answer must be
stable. Explicit requests for the extra terms must include them with their
individual scope. Avoid choosing subsets based on known release answers.

Bind a named speaker and reported party to their own local header, signature
or explicit source wording. Complete a truncated evidentiary phrase with
its adjacent authorized span when needed; validate the expanded bytes and
maintain exact citation ranges. Test named attribution supported elsewhere
in the packet but missing from the cited passages, and separate speaker and
reported-party roles. Preserve the supported proposition when its local
evidence can be completed; remove ungrounded additions.

The project search preceding the short event answer rejects the authorized
timeline before ranking: all three distinctive query terms occur separately
but the phrase never occurs contiguously. Extend the existing project search
with a bounded term-based recovery after an empty phrase search, respecting
explicit exact-match requests, the tenant, hidden-project rules, current
revision and version-pinned reads. Verify eligibility and actual opening
through ordinary CHAT alongside an irrelevant near match and an inaccessible
document. Then exercise the original, ordered regression and blind as
eligible, the six archives, and the remaining production release gates.

The dev64 archive independently grades 0/6: all six visible answers
abstain. Five native writers return complete schema-conforming JSON.
All 45 passage references in those replies name the correct authorized
document and passage together (25 dotted and 20 colon-separated), while
the product accepts only a bare passage ID. Zero of 16 units reach
grounding. The sixth writer times out and its reservation remains open.
The grade digest is `ba57146a26cd54941cfd091aef94aa209d809cf830412ef5644d10d0383201ff`.

Unify the issued source catalog and reference decoder in the ordinary
write, audit, arithmetic, repair, grounding and rendering path. For each
authorized document and passage issue an unambiguous canonical reference
and register its exact supported spellings. Accept the existing bare IDs
where unique and the two observed qualified forms only when both IDs match
the same actual source. A valid passage paired with the wrong document,
an unknown ID, an unpublished source or an ambiguous bare ID must fail.
Canonicalize structured references once and preserve each part's source
binding and exact byte evidence. Do not recover by discarding a prefix.
Keep structural limits on statements and citation spans explicit; when
an over-limit statement cannot be safely certified preserve independent
valid siblings and allow bounded source-aware repair. Verify qualified
IDs across multiple sources, wrong-owner pairs, bare IDs, per-part local
attribution and valid calculations through actual authenticated CHAT.
Check the archived writer packets offline to locate the first stage
reached, without counting hypothetical downstream outcomes as passes.
Re-run original, archive and ordered checks on the installed successor.

The dev64 diagnostic proves the enrolled direct Sonnet accepts that
version of `compact_audit` (HTTP 200, normal usage and settlement).
Dev66 adds nested contribution and source-witness decisions to the
provider grammar. Its nonblind diagnostic reproduces HTTP 400 for an
oversized compiled grammar. Five metered calls total USD 0.114723, and
the rejected sixth reservation settles at zero. The acceptance of dev64
cannot transfer across the changed grammar. Preserve the reconciled
record of both trials.

Use a bounded, stable native wire contract independent of the growing
local validation model. Separate a small proof stage if necessary so the
provider can express all required witnesses and material contributions
without compiling a cross-product of nested alternatives. Reuse an
actually accepted native grammar wherever it matches the stage. Preserve
strict complete local checking, exact source spans, the independently
grounded basic answer, model selection, budget and overall deadline.
Prove compiler acceptance on the real enrolled Sonnet for every changed
mandatory stage on a fresh nonblind installed CHAT turn. Treat that
provider check independently of the ordered release grades; do not unlock
a blind slot with a compiler result. Consolidate the six paid archive turns
on the successor that also fixes the 45 authorized reference spellings.

The dev66 original fails 0/4. It spends six rounds on projects, then
reads only one recent email; its 17 read receipts contain no search
of company memory. Both requirements suggest all three authorized
families. The historical email is 1,113th in chronological order among
1,477 broad matches, and still below rank 480 under simple question
scoring. Dev60 and dev64 found that same primary through expansion of
a genuinely matched company memory card. The normal tool-round cap
terminates dev66 long before the overall time limit.

Reserve early retrieval capacity to search distinct relevant permitted
families when planning or failed reads indicate evidence from several
channels. Use real memory matches and bounded expansion of their verified
source links before repeatedly searching an unproductive family. Reuse
normal native tools, principal authorization and existing source ranking;
never inject known IDs or add a source family outside explicit scope.
Retain an honest result when memory has no eligible match. Exercise a
large archive with many newer keyword matches, a verified card linked
to the historical primary, mixed tool batches, exact restrictions and
an absent or inaccessible link. Verify which actual source was opened
before the normal tool cap. Preserve parseable, honestly bounded results
for an oversized source read and verify its continuation before allowing
claims about unseen bytes. Repair the independent observer's ordering
check for a pre-read scope decision before later requirements planning.

**Current hosted state (December 7, 20:42 UTC).** Production, Mario
and Support run the integrated R5 canary `dea41953`. Its sealed manifest
digest is `57c078f1381b1e10d1e8c961292afa647bb559c66d16da9b852f489a51fdacd6`.
The switch receipt is `rollout-dea41953/mal-window-1796675135092700199`.
Four hosted engines run dev16. The prior candidate `5e838bfe` completed
its operational rollback to `2b967823` before this switch.
The restoration receipt is `rollout-5e838bfe/mal-window-1796674229870322858`.
The four spending admissions and original pause states survived the rollback. The sealed
manifest digest is `f402c770bbf7267c038fb784ad4fd1fdb9bbfc4daa58091d1703178e1bba0854`.
The reversible switch from `2b967823` drained six services and backed up ten
databases. Its private receipt is `rollout-5e838bfe/mal-window-1796672781985553862`.
The previous canary and all four spending admissions are retained.
The versioned operating bundles are `rollout-5e838bfe`, `paid-5e838bfe`,
`email-canary-5e838bfe` and `canary-client-5e838bfe`. Their manifests and
original receipts live in the private delivery evidence directory.

Native project reads on both owners match the eight frozen source reads.
The initial integrated company question still fails the original rubric.
Seventeen project searches and four project reads use ten tool rounds,
with no mailbox or memory search. The final review cannot recover the
available original email after that point. Twelve live inferences settled.
The other nineteen integrated questions await the retrieval repair.
The full earlier series on `2b967823` has one pass, two qualified answers
and seventeen failures. The source diagnoses and private judgments are in
`job6/direct-chat-20261207/grounding-causes/`, `independent-grading/`
and `integrated-first-grades/` under the same job directory.

The integrated email worker preserves the first frozen source in a
separate company store. Its independently read card retains the source’s
identity, office switchboard, quantity, date precision and payment state.
The positive correction control reuses only the prior upstream SKIP and
settles three real model calls. The natural second source corrects the same card with both source
links and a retained prior version. Terminal replay settles zero calls. A
distinct same-name subject leaves the prior card untouched. Under the
captured upstream SKIP, a greeting from the known person receives a live
exclusion decision. Independent semantic grading of the complete series
remains due alongside the physical and billing receipts.
The integrated Linux standalone package opens Settings twice and retains
the selected model after restart. The signed integrated Apple Silicon
DMG comes from staging run 47901024778. Its native Settings run is
47903929980. Public notarization remains a separate release condition.

**Earlier installed release decision (December 7).** The protected publication
`3231d7be` supplies both 16-role presets. Its direct CHAT selection,
Sonnet 5.5, and the K3 reference score 11/11 under the grounded approval
fixture. The live qualification runs are 47862660976, 47867453332,
47871275498, 47873513941 and 47877304713. All earlier charges, partial
observations and adverse results remain in their originating receipts.

The root-sealed R5 candidate from main `2b967823` has manifest SHA-256
`4ea51becf5607521a86bb126ff95421126003763933c622e3b30f59b1a26fcea`.
The historical verifier reproduces the six publications offline. Production,
Mario and Support run the installed R5 canary. Four engines remain on dev16.
The switch backed up ten databases, drained six units and restored scheduling.
Originals: `package-r5/report/inactive-release-manifest.json` and
`rollout-r5/mal-window-1796665217070936919`.

Continue installed acceptance on that exact binding. Inspect original intents,
receipts and running processes before any dispatch. Client create, same-ID
correction, unchanged replay, fresh read and same-company read succeeded.
The outsider search returned five cards from the outsider's own store.
The original empty-text assertion failed. Its separately verified isolation
receipt lives in `canary-inputs-r5-isolation-v2/`. Company answers,
source-ingestion fidelity, ordinary clones, rollback and fleet reopening
require their individual installed receipts. The private funded credit leg
and Apple notarization retain their external prerequisites.

### Recover an explicit email extraction skip for a known subject

The installed correction source reached the email extractor intact. Its
literal SKIP closed the parent before identity lookup. The earlier person
card and first source link remained unchanged. Preserve that terminal event
and its charge. On a fresh event, only a personal address in the source body
with one company-scoped indexed person can admit a semantic second look.
The reviewer receives the owner's policy, full source and revision-pinned
card. An excluded, unrelated or ambiguous source remains skipped. A cited
correction enters the existing child decision and audit under an UPDATE-only
restriction. Persist the target revision in the extraction manifest for
resume. Verify the installed failure with captured transport, genuine
skips, identity boundaries, interrupted decisions and unchanged role inputs.
A fresh separately bound installation must repeat the frozen source series.

The semantic reviewer uses the enrolled extraction client in the same parent
allowance. The original role request hashes do not measure its extra prompt.
Qualification of this branch requires separately attributable live replies
on both the frozen correction and a genuine skip for a known subject. A
pending correction manifest identifies the target and revision separately
from ordinary extracted entities. The child rechecks the body's personal
address against the company identity index before each decision and under
the company write lock. Only the authoritative company entity namespace can
supply a prior card. The reviewer and subsequent model calls recheck the
original personal address, its unique attribution, the exact card revision,
journal restrictions and bank provenance before each disclosure. The
manifest retains that address across restarts. The writer rechecks the same
binding in the mutation transaction. Loss of exclusive ownership sends the correction to
review without editing or linking the card. An older reader cannot turn a
pending correction into an unrestricted child on rollback. The repair changes the engine wheel and
requires a new sealed installation.

### Preserve the qualified source-audit implementation

The correction guard calls the published source audit's existing eligibility
check in the transaction that also verifies the card and its identity.
The parent ingestion event authorizes
the first review. The persisted child event authorizes subsequent disclosures
and the update. Each check identifies the card by its observed version.
An eligibility refusal excludes the candidate. A store failure leaves the
source retryable. The package check compares all sixteen native prompt and
case-set identities against the protected publication.

### Repair evidence use in authenticated company answers

The installed read-only chat on `2b967823` produced one pass, two qualified answers and seventeen failures in twenty authenticated turns. The actual journal identifies 57 distinct model-facing tool results. The chat lacks project discovery and revision reads. It also returns a final answer with no adequacy check. Two responses to the same certification question received identical dated evidence and reached materially different conclusions about present status. The approved memory-quality brief and the existing five-case rubric govern this substantial change.

**G1 — Discover company sources under the caller’s existing authority.** The Desktop engine owns this milestone. Extend the read-only chat path in `services/chat_service.py`, `tools/factory.py` and the existing project read implementation. Use the authenticated profile’s active company store. Reuse the read and listing logic in `services/project_store.py` and the validated continuation, digest and reserved-project filtering in `operator_mcp/projects.py`. Keep the MCP grant boundary intact. Chat needs to find relevant files across the visible current projects by content as well as by name, including a document whose project title does not describe the question. Support current reads, explicit historical reads and pinned continuations. Preserve owner and active-mailbox filtering for linked emails and attachments. A missing primary document stays explicitly unavailable. Preserve the existing exclusion of reserved instruction records and hosted filesystem confinement.

The two original authenticated clones can already read the current commercial document at revision 38 and the historical version at 21. Both can read the complete archived company summary in a revisioned project. Its text matches the Drive original apart from surrounding whitespace. Both also read a revisioned dossier with a distinct filing date and an explicit citation to the correspondent and original email. That dossier describes the related certificate as uninspected. Mario’s mailbox contains the cited correspondence. These sources make the discrepancy discoverable without Drive enrollment. The native Production clone reads the original official receipt from Drive. Its service-account authority belongs to the clone. Mario’s clone lacks the configured Drive scope and its service-account key. The Drive receipt’s binary hash does not match any stored project revision. A project copy of the receipt, the company's filing summary and a correspondent’s supporting statement have different evidentiary weight. Each answer must identify what its own reader actually opened. No new sharing or credentials are required to make the existing shared evidence discoverable.

Validate the real authenticated source selection on both profiles without inference, then exercise the installed chat tool registry against two disposable companies, different active mailboxes, a hidden instruction project, a historical revision, a multi-page document, a missing document and a change of binding between pages. Prove that a customer with more documents than fit in context can discover the relevant document, complete every required page under one version and identify an incomplete read. Verify that only authorized source content reaches inference. The October 4 original has an exact body and message-header match in an active mailbox of each target. Their local row IDs need not agree. The opinion and certification originals have different cross-profile coverage. Corroboration by other records must retain its actual attribution.

**G2 — Require evidence for each material company claim.** The Desktop engine owns this milestone after G1 review. Extend the existing scoped read-only assistant loop and its model-facing original-source policy. Make company-fact turns form an evidence-backed answer from completed reads. Give the model the original question, the relevant source excerpts and their opaque read identifiers, date, revision and coverage. Bind references to bytes actually received this turn. Distinguish current records, historical proposals, attributed statements, conflicting primary and secondary sources, and information the caller could not establish. Assess required evidence and its support semantically, including proposed causal explanations, jurisdiction and tense. A prospective answer that lacks evidence triggers a bounded targeted read or revision. Once the applicable budget or authorized sources are exhausted, return a qualified partial answer or clear inability to answer. Use existing accounting, input admission, cancellation and timeout paths for any additional inference. Keep customer questions and source content out of permanent logs. Ordinary non-business replies and existing mutation or approval flows keep their existing contracts.

Validate the actual read-only entry with unrelated synthetic companies, assertions and terminology. Include a draft answer with no reads, a source-free clause in an otherwise supported answer, two contradictory complete originals, a dated fact framed as current, a third party’s claim, a restricted original, multiple scoped offers, and an unavailable or incomplete page. Include an ordinary question that needs no business evidence. Capture the selected source handles, actual model-facing results, final answer, usage and absence of external effects. For a stale, missing or inaccessible source, qualify the precise claim. A blanket refusal on a case with accessible evidence fails.

**G3 — Qualify and release the integrated artifact.** The release lead owns this milestone after independent G2 review. Build from the reviewed email correction and answer repair together. Recapture all sixteen native role requests and case identities. Reuse a protected result only when its required identities and model route match. Remeasure changed measured cases or roles through the normal protected pipeline. Test any new semantic review stage live on its actual route and count all charges. Bind the resulting table, installed Python, wheel, source and manifest. Run the separate email correction and exclusion qualification from the email milestone. Keep all earlier releases, holds, terminal intents, grades and sealed receipts.

A fresh reviewer checks composition and the actual reversible three-profile switch from the running R5 canary, with exact rollback to its prior executable and guards. The lead opens a fresh receipt-bound test window. Repeat the original five questions twice on each authenticated owner with empty histories, independent conversation identities and the unmodified grading rubric. Check underlying primary sources through the lawful reader. Record any inaccessible original, whether the answer accurately reports it, and any outstanding acceptance criterion. Neither a plausible inferred date nor a source-free answer becomes a pass. Review all twenty answers, complete evidence calls, relevant revisions, charges and side effects before fleet promotion. The delivery plan still governs ordinary client acceptance, legacy maintenance, Desktop, rollback, documentation closure and final review.

The acceptance exercise establishes only the source access and factual claims it actually observes. A successful read through one clone does not grant another actor Drive access. A matching archived summary does not establish that the official receipt was opened. The package and installed acceptance remain pending at planning time.

### Recover relevant originals from the authorized corpus

The first live answer on `dea41953` used 37 tool results. The alternative
lookup returned six memory cards with no accessible links. A previous actual
search on the same question found the card with the primary email at position
17 of 25. The current authorized linked reader returns the exact 3,024-character
original. The selector opened three accounting documents. The saved response
hash cannot distinguish an explicit selection from the first-three fallback.
The question fails unchanged. The other nineteen intents on this binding
remain unspent. Seven ordinary memory client checks passed, including correction,
replay and isolation. All six email stages passed independent semantic review
with 17 actual calls. The validated transfer to `dea41953` is bound to the
unchanged worker, dependencies, enrollment, sources and model identities.

The G2 repair extends existing authorized retrieval and ranking. Discover a
sufficient pool of potentially relevant originals, including lawful links of
less highly ranked memory summaries, before narrowing results for model context.
Preserve provenance, scope, revision, identifiers and representative text in
the bounded ranking input. Remove accidental preference for discovery order
and for documents from the source family already exhausted. Give the planning,
selection and claim-verification calls their respective unambiguous response
contracts. A malformed selection triggers a bounded evidence-based recovery.
Keep the existing time, admission, cancellation, logging and disclosure
boundaries. Retain every prior failed intent and reservation.

Before another switch, qualify the candidate wheel with an actual provider on a
detached installation against an authenticated snapshot of authorized sources
and the real acceptance ledger. Match the ordinary read-only request, source
access, billing roles and model route. Record selected source identities,
read coverage, answer, holds, resolution and side effects privately. Source
bytes and known claims stay out of product code and prompt examples. Include
the previously failing question and a blind representative checkpoint selected
by the independent verifier. Judge each against the original evidence. A
synthetic pass alone cannot authorize this switch. The three-profile test
still owns the definitive live twenty-answer check. Promote the tested source
only after passing the separate installed, rollback and final release gates.

The operator authorizes all necessary release tests without a total spending
ceiling. Preserve original spending and uncertain holds. A measured temporary
test allocation may increase through the verified ledger procedure. Customer
daily settings retain their existing policy.

### Preserve timely answers and ordinary clone evidence

Detached source `47b0c71c` retrieves the complete original on the authenticated
Production question after 69.6 seconds. A claim review then consumes 8,192
output tokens over about 201 seconds. Later normal generation sees 132,957
input tokens. The native client deadline ends the trial after 600 seconds
with no final answer. Twelve settled calls cost USD 0.736989. The final
USD 1.225162 reservation remains unresolved. The snapshot is unchanged.
The live mailbox table differs after an independent production sync; its
aggregate hash cannot identify all concurrent changes. Retain the first
failure separately when secondary accounting or integrity checks also fail.
The sealed blind trial remains unused. A new candidate must complete both
actual trials within the ordinary deadline. Preserve attribution and
conflicts in a bounded working set of source excerpts, with quote validation
against the complete authorized original. Reserve time for returning the
answer and record provider, accounting and client outcomes independently.

The ordinary clone exercise on `dea41953` delivered four distinct controlled
originals and verified both held drafts. After the Café clone loaded its
triage skill, the local headless admission returned HTTP 402. No primary draft
or outgoing reply resulted. Provider and scoped native before/after snapshots
are identical. Support did not run. Cron, units and pause states were
restored and the original registrations expired. The six successful headless
calls and one engine admission cost USD 0.443360 in total. The retained
`ordinary-dea41953-local-denial-diagnosis.json` reproduces the context
rejection with the same CLI and recorded history offline. Keep the two
held drafts and every original invocation fenced. A fresh ordinary window
requires distinct sources, preserved liabilities and an explicit accounting
of its headless context and output configuration.

The independently reviewed detached candidate `df25e0f0` reproduces all ten
historic tool results over six rounds. Its synthesis receives 7,215 bytes
including the full 3,024-character primary email. The installed wheel passes
twelve controlled authenticated scenarios and 31 focused tests. These checks
qualify the candidate for a fresh paid original question. Preserve the sealed
blind question for a separate trial after the original answer passes independent
grading. The previous timeout and open reservation remain attributable to
`47b0c71c`. Production, Mario and Support currently run `dea41953`.

The paid original on `df25e0f0` fails all four substantive checks. The user
receives a generic verification message in 236 seconds. Five reads recover
the complete original. The final audit on the enrolled K3 route returns HTTP
200, reaches the 4,096-token output limit and returns empty visible content.
Three settled calls cost USD 0.127243. The blind intent remains unused.
Qualify lower reasoning effort for this source audit on the same enrolled
provider and model. Keep normal CHAT requests and protected role identities
intact. Allow a bounded second attempt for an empty or truncated review while
there is time for a useful response and normal admission permits the call.
Apply the same source, quote, conflict and attribution checks on both attempts.
Exercise the actual request shape, refusal, retry, accounting and deadline.
Repeat the paid original before consuming the blind intent.

The paid original on source `43ba0e85` completes in 123 seconds, settles
eight calls for USD 0.147487 and delivers zero of four required facts. Three
complete emails include the required primary. Reconstruction reproduces the
7,859 audit input bytes. K3 returns a visible company verdict in Italian,
but no accepted claim reaches the user. The historical verdict digest cannot
distinguish model abstention from rejected citations. Retain the frozen
original and run a separately metered diagnostic on the same staged wheel,
source packet and route. The private witness must bind the visible verdict,
individual validation decisions and rendered answer. A new provider response
can identify a present failure without reconstructing the lost prior output.
The installed launchers still select `dea41953` for three tenants and
`626d303d` for four. The blind trial remains unused.

The diagnostic settles one USD 0.013368 call. Three claims cite the complete
primary email R11 and one cites a distinct email R12. In each quote the model substitutes spaces for one
or more internal CRLF line wraps. Each quote maps uniquely to the source
with identical words, case, punctuation and order. The unmodified validator
accepts all four in offline replay when supplied their exact original spans.
Extend the existing exact comparison for complete email bodies to resolve
this narrow line-wrap difference within one passage. Bind support to the
original offsets and original text digest. Preserve strict rejection of
changed content, ambiguous matches and joins across paragraphs, quoted
authors, message headers or other source boundaries. Preserve exact matches
and all existing source entitlement checks. Replay the paid visible verdict
through the installed candidate and verify each quote's own document identity,
original offsets and span digest. Test the negative boundaries and rerun the
authenticated paid original with a private visible-verdict witness. Grade
both factual coverage and attribution before the independent blind trial.

On `b4479df3` the detached original passes all four requirements in 57 seconds
for USD 0.091213. The previously sealed checkpoint fails in 91 seconds for
USD 0.297317, with nine settled calls. Five reproduced project-search pages
match the actual tool outputs. The authorized current document lies outside
the initial alphabetical page for two searches and is absent from the 93
candidates offered. Plausible secondary sources reach synthesis. The selector
also falls back after receiving prose before its JSON response.

Repair the existing authorized project content search so it ranks all eligible
matches for the query before the bounded result page. Respect existing access,
reserved-project exclusions, revision identity, continuation and input bounds.
Preserve bounded scoring on large corpora and deterministic ties. Exercise a
late-alphabet current authority alongside multiple plausible earlier historical
sources and a revision comparison. Verify real retrieval, selection and
reading against the previously failed snapshot without exposing its contents
to product development. Handle a single unambiguous structured selection
with surrounding model prose without accepting unknown IDs, conflicting
selections or unrelated prose. Preserve safe and bounded fallback.

The private harness must witness the transport used by the enrolled provider,
including the installed SDK's httpx2 path. Prove a matching request, response,
reservation and visible verdict on the two exercised transports. Repeat the
original and the consumed checkpoint as known regressions. Independently
seal a new representative case before implementation and reserve it for a
fresh detached test after those regressions pass. The installed twenty-case
assessment remains the release criterion.

The approved `ae5fa3b8` search scores every eligible match with one pass
per document. On the consumed corpus the authority improves from position
348 to 64 and from 88 to 23 in the two matching searches. Both have ten
results. Three other queries exclude the document by their literal predicate.
BM25 and passage or project diversity alone also leave it outside the page.
One actual search identifies a project exactly; its native default document
is the required authority. The short selector preview omits the material
condition. Preserve the relevance and bounded selection improvements.

Expose the current native default document of an exactly identified authorized
project in project discovery. Use the existing project's own default-resolution
semantics, document identity and revision. Make its role visible to the
planner and open it through the ordinary scoped reader when evaluating that
project, alongside competing sources. A default is an entry point, not proof
that a claim is current or authoritative. Support pinned complete reads and
comparison against the relevant earlier revision when the question requires
it. Respect ordinary admission, page, time and input bounds. Exclude reserved
projects and handle absent or changed defaults safely. Test unrelated
cross-language projects with plausible lexical distractions, a large default,
and a default superseded by another source. Run the five historical source
queries with the real enrolled reader and verify the document reaches
actual reading before any further full paid trial. Preserve the sealed
second held-out case and the original twenty-answer gate.

On `fb9415b8` the real five-query replay places the required project document
first and opens all three pinned pages alongside a competing source. The
detached original answers all four core requirements in 104.57 seconds but
is QUALIFIED. A supplemental commercial assertion loses a material condition
present in the complete source and the 16,799-byte audit input. Neither its
generated claim nor the selected quotes include the condition. Nine calls
settle for USD 0.205239. Removing the extraneous assertion preserves every
core requirement. The regression and new blind intents remain unused.

Extend the shared final company answer review to enforce the user's requested
scope and material qualifications. Validate that each published assertion
answers the question or provides necessary context and that its source supports
the whole claim, including conditions, attribution and applicability. Compare
the proposed claims against original passages in context, not just the selected
quote substrings. Retain relevant qualifications and supported answers when a
supplemental assertion fails. Use semantic assessment rather than matching
customer vocabulary; preserve exact source bindings and ordinary route,
admission, cancellation and deadline controls. Test required conditions,
invented or omitted conditions, relevant context versus extraneous facts,
and conflicting evidence across unrelated scenarios. Verify the observed
wrong result with the frozen visible verdict before repeating the installed
native authenticated trials. Do not waive a qualified answer to unlock the
other two cases.

The `7a285fda` original fails 0/4 in 58.9 seconds. Four calls settle
for USD 0.069014. Seven project-only reads supply one adjacent discussion.
The scope check admits four peripheral claims and records the whole question
as unresolved. The early publication path accepts that combination because
the proposed follow-up is empty. Nearby historical turns recovered from
similar early evidence or found the right original directly.

Track the material obligations of the user question independently of the first
source. Extend the existing shared assessment to map responsive supported
claims to these obligations and to distinguish actionable gaps from justified
unavailability. While time, authorization and relevant untried sources permit
recovery, consume an unresolved obligation through the existing bounded
cross-source planner, even with an empty model follow-up. Preserve directly
responsive partials, prevent repetition and close with an explicit reason when
further reads cannot help. A discussion of evidence does not establish an
operating practice. Accept a sufficient project without forcing mailbox access.
Exercise the three distinct observed discovery trajectories (dev20, dev23 and
dev24), preserving core coverage, source conditions and admission boundaries.
Verify unaffected ordinary use, inaccessible evidence and true budget/deadline
termination. Keep a private trace sufficient to verify the actual scope
verdict, obligated claims and reason for each recovery or final publication.
The two subsequent detached cases remain unused. Require the previously agreed
two independent repetitions per actor during installed acceptance.

The `b96196c3` original uses ten calls, settles USD 0.227743 and answers in
181 seconds. Recovery opens the complete primary account and the final input
includes all 3,024 characters. The independent grade is QUALIFIED: one material
step relies only on secondary discussion despite direct primary evidence of
that step; two additions assert an unsupported cause and extend a scoped
negative to the whole company. The scope pass accepted all five claims.

For source-backed company facts, use the existing question obligations to
select attributed primary passages per material part, before composing the
answer. Evaluate authority for the particular assertion (actual practice,
proposal, experiment or subsequent decision). Use existing source and scope
passes to map short, context-preserving exact spans to those parts. Render
the attributed passage as the usable answer when it establishes the fact;
add explanation only with separate support for every material relation,
condition, actor, date or negative. Keep competing primary passages separately
attributed when necessary. Use the user's language for presentation, scope any
gap to the sources consulted, validate optional translations and keep raw
originals available for verification. Bound evidence size and call count;
avoid a semantic model call per claim. Reuse the existing model, entitlement,
span resolution, budget, cancellation and deadline controls. Replay the four
observed original trajectories and grade whole returned answers for material
facts and scope, alongside unrelated multilingual controls for causal versus
coincident facts, limited evidence, revisions, conflict and project-as-primary.
Repeat the separate detached and installed user-path gates.

On `49404349` the real original retrieves the primary, proposes six claims
and binds four resolvable claim candidates, including the direct stabilization
passage. The subsequent low-effort scope check sends 37,390 bytes and ends
with empty visible output at its 2,048-token limit. The earlier assessment
lost its single keep because its decision also contained a gap. No approved
passage survives. The user receives a generic answer in 227 seconds, 0/4;
ten settled calls cost USD 0.240001. Preserve the observed publication
check failure independently from delivery and accounting.

Replace the expanding final company-fact scope response with a compact
selection of prevalidated source spans for each question obligation. Present
the necessary bounded nearby context and competing sources once. Request only
short identifiers and constrained decisions; resolve the original text,
attribution and display locally. Preserve an approved supported part when
another aspect is unresolved. Keep prior accepted spans through recovery
and revalidate them before use. Do not equate exact text with semantic
relevance. Permit a bounded targeted retry on an explicitly terminated,
unusable decision within the original time and admission limits, and keep
an honest partial if recovery ends. Keep the existing rendering/translation,
access, attribution and provenance safeguards. Verify the *actual* failed
37,390-byte case, ordinary successful flows and conflicts, plus explicit
exhaustion and staggered partials. Record the effective output contract,
per-phase time, useful visible output and final published support for the
next real test. The regression and v2 remain conditional on full prior passes.

On `0e6645a8` the compact verifier returns a usable decision. The real original
nevertheless fails after nine project searches and one complete secondary
discussion. Both question requirements identify other relevant source families,
but marking them answered suppresses further discovery. The 98.8-second
answer contains three English excerpts with Italian labels, one contained in
another and one labeled conflicting without an opposing proposition. Eight
calls settle for USD 0.126395. Retain the successful compact transport.

Move the bounded search for a suitable original ahead of early closure when
an actual-practice question is supported only by an indirect discussion and
other relevant source families are still untried. Reuse existing obligation,
evidence-role and native cross-family discovery logic; do not introduce a
further model judge or route. A genuinely direct operating account or native
current authority can suffice on its own. Search where relevant once, preserve
evidence and admit a scoped partial when direct evidence is unavailable.
Do not treat a model's bare 'answered' as proof that the source has the
required authority. Use the existing synthesis and checked localized text to
answer in the user's language, with short traceable excerpts. An original
in another language remains evidence; labels alone do not localize an answer.
Collapse contained spans from the same original; a conflict requires distinct
opposed evidence on the same proposition. Replay the paid dev30 input and
all previously qualified primary, cross-language, project-only, scoped-partial
and deadline controls. Rerun the lead-owned paid gates before any promotion.

The `14b00e78` original fails in 169 seconds, eight settled K3 calls for
USD 0.184259. The 768-token requirements step emits no visible text. The
fallback persists a single whole-question requirement. Discovery still opens
the complete original. The final selector assigns an email-only sender role
to two project spans, invalidating both proposed Italian statements. The
customer gets English excerpts, no primary stabilization passage and a gap
covering the whole question. The private observer's early discovery event
also collides with its RPC argument named `action`; keep the two failures
separate.

Before further product edits, measure a simpler factual synthesis twice with
fresh one-shot diagnostic intents on the same real enrolled provider. Supply
the original question and the previously available authorized primary and
competing passages with neutral, short span IDs. Do not select or label inputs
using expected answers. Generate concise answer units in the user's language
with plain span IDs and explicit scoped gaps. Derive document type, date and
sender locally and preserve speaker uncertainty; resolve all references
against exact authorized source spans. Bind actual input, rendered output,
usage and independent semantic grades. Compare both independent outputs
against the frozen rubric, including extras and causality. No case-specific
instructions, outside provider or model substitution. Fix the witness
argument collision and repeat its offline check. These diagnostic probes
do not establish integrated quality or unlock any downstream release slots.

The two localized probes use the enrolled K3 adaptive/max route: the unchanged
wheel accepts low effort only for its previously qualified audit schemas.
Both receive identical 4,371-byte inputs with eight neutral spans and return
the requested process in Italian. Independent grades are QUALIFIED. The first
(USD 0.056230) mixes different source accounts in a core unit, gives an
unsupported cause and cites an incomplete excerpt. The second (USD 0.032531)
has two sufficient, correctly attributed units and introduces a misleading
speaker caveat elsewhere. Neither direct response qualifies as delivered.

Before integration, test a single bounded semantic revision of each frozen
answer on the same enrolled route. Supply the original question, proposed
units and their authorized source context, including complete sentences
around neutral spans. Ask for the minimum sufficient localized answer, with
each material factual unit attributed separately and linked to its exact
support. Split or rewrite mixed-source clauses; omit extraneous material and
unsupported causal explanations. Allow genuinely necessary qualifications,
competing evidence and scoped gaps. Use no expected answer or grade feedback
in these inputs. Verify scope, span containment, actor and date locally and
grade the revised customer text independently. Proceed with integration of
this simpler route only on measured evidence. Keep actual user-path admission,
privacy, retrieval and the original release gates intact.

The revisions cost USD 0.091746 and USD 0.117337. The first delivers all
four core requirements in its cited units, including corrected attribution,
but a free-form gap paragraph adds an unsupported factual claim. The second
returns no visible text at its 8,192-token limit. Its preceding generation
contained sufficient correctly attributed units alongside an unnecessary
caveat. Neither result passes as delivered. Retain all four measured outputs.

Qualify the simplified localized route in the integrated candidate under
the existing authorized retrieval and real CHAT role. Replace the brittle
final fact-publication sequence for this path, instead of stacking another
judge. Generate a small set of responsive, source-specific localized units
from the original question and bounded complete-sentence original passages.
Resolve plain passage IDs, native metadata, authorization and speaker context
locally. A separate bounded compact assessment may approve, drop or replace
a unit with a concise supported unit when necessary. Do not copy entire
originals or regenerate a full answer in this assessment. Qualify narrowly
scoped low effort on the enrolled K3 route through native pricing and request
validation for the exact new contracts, retaining direct CHAT fingerprints.
For other enrolled providers use their native controls. Apply the same
criteria to replacement units and to delivered partials. Free-form gap text
must never add factual prose; render unresolved material parts locally.
Retain already *approved* source-specific units after terminal incomplete
output, revalidating their source and using at most one bounded recovery
when no usable checked answer exists. Never silently approve an unchecked
draft. Reserve time for presentation and recovery inside the existing deadline.

Verify the two frozen first attempts and both revisions through the actual
candidate publication path, including the empty completion, exact citations
and known wrong attributions. Also verify the six historical ordinary-turn
trajectories and cross-language, permissions, conflicting sources and true
absence controls. Link the final published localized text and every material
assertion to its independent semantic decision and native span. Use the
real native three-trial sequence and installed-user acceptance for promotion.

The `aceb28c4` original opens the right complete primary and produces localized
units for both requirements. Native publication substitutes English excerpts
and declares both requirements unresolved. Fourteen calls settle for USD
0.269015 in 153 seconds. Exact replay shows that planning discards two unique
primary quotes solely due to CRLF folding. Even restored, those planning
anchors cover only part of the five spans evaluated at publication. Granting
all five in offline replay restores the localized units but a supplemental
unit overstates present use from a dated prospective observation. The first
two localized units alone meet the original rubric. Keep the actual FAIL
and the independent counterfactual QUALIFIED distinct.

Reuse the authoritative native span resolver for planning proofs, scoped to
the exact excerpts shown. Treat these proofs as retrieval anchors, not as the
exclusive set of facts supportable later. Use the existing final independent
assessment to bind authority to each localized unit's specific obligation,
source revision and actual supporting span(s), including complementary
passages. Require temporal and modal entailment of each unit and explicit
selection of the minimum jointly sufficient responsive units. Reject a
current assertion grounded solely in a dated exploration. Rejecting an
optional claim must not create a gap if the selected supported facts cover
the requirement. Never grant authority to all passages in a document.
Preserve local source/speaker/quote and entitlement checks. Replay the
observed model turn through authenticated publication and grade its complete
localized output. Exercise same-source mixed practice/experiment, later
superseding evidence, and a truly incomplete answer before new paid trials.

On `4832d08c` the real original opens the required primary but delivers no
facts in 108 seconds. Eight calls settle for USD 0.111497. All thirteen
generated span references are valid. Local single-source admission drops
three responsive localized units with spans from two or three different
originals before semantic assessment. The assessor reasonably rejects the
two remaining optional units. The 768-token requirements stage truncates in
two of six observed turns; here it does not prevent primary retrieval.
On the frozen units, independent review finds that one primary supports U1
and U3 separately. U2 needs a narrower statement: even the union of its
references cannot prove one clause or convert a possible outcome into a
guarantee. U1 and a corrected U2 suffice.

Keep the single-source publication safeguard. Normalize responsive mixed-source
generation into bounded alternatives per verified source before the existing
independent assessment. Share proposed text, retain all supporting and
competing contexts, assign stable alternative IDs locally, and allow selection
of only a source that supports the *whole* published text. The assessor may
split or narrow an otherwise useful statement to the source-specific material
it establishes; any corrected unit needs its own semantic and exact-span
binding. Separate explicitly conflicting accounts. No blanket acceptance
of a sentence because one reference resolves. Integrate with current minimal
localized selection, preserve legitimate gaps and avoid duplicate optional
statements. Bound the total alternatives and prompt size without losing all
responsive proposals before assessment. Replay the exact dev37 alternatives
and grade the complete native response; test mixed sources, missing clauses,
modality, conflicting witnesses and budget exhaustion. Repeat the original
and the two conditional checkpoints with unmodified enrolled routing.

The `5bca69f3` original fails in 197 seconds with ten settled calls for
USD 0.185212. The first assessor accepts eight of ten source alternatives
but repeats the exact proposed spans on keep and names the source where the
decoder expects a requirement. The advertised JSON schema allows these
strings. None reaches publication. A second assessment is truncated at 2,048
tokens. A controlled normalization of four unambiguous decisions restores
two sufficient primary units, a scoped secondary unit and an overbroad
optional one, plus a contradictory whole-question gap. Independent grading
of the full counterfactual remains FAIL. A concurrent live service restart
was recorded by systemd and the reconciler. The staged process completed and
its final publication remains independently attributable.

Align the assessor's *wire* contract with the publication decisions the
application can accept. Present locally assigned opaque options that bind a
specific candidate, its own exact source spans and an eligible obligation.
Use bounded enumerated selection/coverage choices to avoid asking the model
to reconstruct slash-delimited source/requirement identifiers or repeat span
lists on unchanged units. A selection affirms full entailment including
authority, condition and temporal scope; allow a checked, narrowed replacement
where necessary. Distinguish units needed jointly to answer an obligation
from redundant or tangential commentary. Base gaps on missing material
requirements after valid selections, not on rejected optional alternatives.
Do not silently reassign ambiguous old choices. Preserve unsupported and
conflicting cases, working admission and authorized rereads. For truncated
provider output, witness the raw transport and the separately discarded native
result with the actual finish reason. Retain the distinct concurrent-live
activity receipt. Replay the paid failures plus negative and minimal-sufficiency
controls, then grade the actual delivered answers on the original release gates.

On `4be9b6e9` the real assessor explicitly selects missing for both
requirements. All eight calls settle for USD 0.173623 in 157 seconds. The
wire and accepted response match; no decoder, funding, deadline or access
failure explains that result. The request included six proposals, 48 spans
and 14 options per requirement. Forcing two actual options on the unchanged
publisher produces a counterfactual independently graded 4/4 in Italian
with complete attribution. It is not the answer the customer received.

Measure the same enrolled assessor on four blinded source-specific
claim/evidence pairings from this real turn before changing product code.
Include the observed pairings and crossed controls. Use the existing native
low-effort schema, actual pricing and one relevant candidate at a time,
without hints about expected eligibility. Prevent labels, ordering and
other candidate material from leaking the held-out independent reference
into any request. Preserve scoped independent evidence and the ability
to reject a near miss. Compare effective choices and clause support against
the separately sealed reference; these are capability measurements only.

All four native low-effort probes return missing. The precommitted comparison
records two false negatives, two true negatives and no positives, with USD
0.025714 settled over four calls. Reducing the input to one unit alone does
not improve discrimination. This assesses full-question coverage and span
selection together. It does not isolate whether the passage entails the
unit as written. Measure the latter with the same four blinded pairings and
an explicit claim-only support question. Use the same enrolled provider,
separate intents and the unchanged independent reference. Report routing
and effort differences explicitly. Do not equate abstention with success.
The installed CHAT gates and v2 remain untouched by the measurement.

Claim-only evaluation with the same sources and K3 adaptive/max classifies
all four pairings correctly. Both original units are supported as written,
and both crossed pairings are insufficient. The two supported units jointly
cover all four original requirements. Cost is USD 0.023124 over four calls.
The task and reasoning effort both differ from the prior all-missing result.

Integrate the measured claim-only decision on the enrolled provider route
for localized factual publication. Retain the user question and intended
obligation for selecting *which* proposed units merit evaluation. Evaluate
an individual unit's source entailment separately from whole-answer coverage.
Reuse the exact measured K3 effort and evidence shape where applicable.
Preserve the measured direct role on other enrolled routes. Use a bounded
number of separately admitted evaluations of prioritized source-specific
units, sharing the existing hard deadline and cost admission. Prefer units
that add a material answer; do not generate one call for every candidate in a
large pool. A supported unit can be published with its source. A partial
decision requires narrower wording independently verified on the same source
before publication. Unsupported, stale and unchecked units are excluded.
Complete the coverage decision over the approved units, avoiding duplicated
or irrelevant details and avoiding whole-question negatives when some parts
are established. Preserve current/prior conflict, plurality of actors,
source authorization, ordinary conversation and action behavior. Capture
per-call spend, timer, unit and final coverage separately. Verify native
replay of the four observed paid decisions, varied partial and unrelated
source controls, and the original question as a complete user-facing
answer. A real original PASS must still precede regression and v2.

On `6439d949` the real original fails 0/4. Eleven calls settle for USD
0.225421 in 202 seconds. The retry generates four eligible units, but a
whole-question missing result at preselection dispatches zero individual
entailment calls despite 352 seconds remaining. This fails the preceding
requirement to separate selection from support. Treat the preselection result
as prioritization only. Where eligible proposals, budget and time remain,
continue with bounded unit-level checks in a deterministic order favoring
relevant direct evidence. Preserve actual individual refusals and withdrawals,
permissions, correction limits and the global cap. Decide answer coverage
after assessing actual supported units. Test the real recorded missing
preselection, together with a scoped incomplete answer and an exhausted
budget. A controlled positive preselection cannot prove this fix.

On `701e5974` the real original fails 0/4. The 17 calls settle for USD
0.286203 in 286 seconds. Replaying the captured search results shows that
the authorized memory result linking to the primary source falls outside
the ten results shown to the model. The link survives in the engine's
candidate set. All channels count as attempted, so CHAT skips original
selection even though both requested parts lack direct evidence. Two
secondary statements pass individual support checks after narrowing.
Final relevance selection exhausts its output allowance. The published
answer contains no facts. Keep the separately sealed blind trial unused.

Before synthesis, give the existing original selector one bounded opportunity
when requested facts still lack direct evidence and previously discovered,
authorized originals remain unopened. Channel attempts alone cannot settle
that condition. Present a materially diverse pool of actionable locators,
including candidates linked from results outside the navigation display.
Select for the unanswered question, open through the normal permission and
revision checks and assess the actual content. Do not select by a fixed
rank or treat a locator or a related source as evidence. Share the existing
turn budget, deadline and admission rules. Avoid repeating a completed
selection over an unchanged candidate pool. Preserve ordinary CHAT and
the prior answer checks. Exercise the recorded failed discovery state and
varied rank, irrelevant, exhausted, denied and already-covered controls.
Measure real source opening and independently grade the delivered answer
before spending either downstream intent. Keep any later publication
failure distinct from retrieval.

On `97b1101d` the real original opens completely and the reader sees the
relevant passages. Two localized units pass independent native support
checks. The final relevance decision spends its 2,048 output tokens
without producing visible text; the preliminary decision supplies no
coverage. The delivered answer fails 0/4 with 248 seconds still available
at final selection. All 16 calls settle for USD 0.282057. Preserve the
retrieval change. Compare synthesis designs before changing the wheel again.

Freeze the actually opened, authorized sources from this turn and the
ordinary question. Compare the current post-read synthesis with a direct
source-grounded answer followed by a separate check of each sentence
for support, attribution and relevance. Both arms receive the same source
scope, enrolled provider, actor, deadlines and admission. Supply complete
competing originals and preserve speakers, quoted replies, revisions and
dates. Resolve citations against actual passages. The alternative may
publish individually approved sentences and scoped gaps; missing verifier
output grants no support. Do not feed previous answers, graded units or
expected facts to either arm. Use the observed dev46 answer as historical
context; run at least two fresh matched pairs with reversed source order
and counterbalanced arm order. Include non-blind archive controls for a
real conflict, an absent detail, and explicitly labeled primary ablation.
Precommit the inputs, comparison and private grading reference. Report
customer-visible completeness, fidelity, relevance, attribution, language,
appropriate uncertainty, wall time, charges and open holds per arm. Reject
an alternative that needs favorable order, invents facts, falsely resolves
a conflict or credits a withheld source. A successful diagnostic justifies
implementation and still requires the separate ordinary live gates.

The sealed comparison delivers all 16 responses. Both arms pass the two
absent-detail runs. The direct arm also earns one qualified conflict
answer. Neither arm passes the original or the primary-ablation case in
either order. The current arm settles 65 calls for USD 0.941185, the
direct arm 13 for USD 0.703543. Median times are 211.628 and 83.738
seconds respectively. The blind grades are sealed before unmasking at
`06e80855c09987070a779fec24396f0d7ac34933e3d530af3c3df46bc4355664`.
All direct calls return complete JSON, but exact quotation matching admits
only five of 43 proposed sentences. None of the facts proposed for the
original question reach the checker. A zero-spend replay maps 56 of 57
quotes to unique original intervals by accounting for mail wrapping and
quoted-reply prefixes within a single paragraph and speaker boundary.

Measure that change in isolation on the fixed direct outputs. First
submit the seven proposals from the first original order to the same
enrolled verifier with the same full authorized sources. Preserve all
unmodified sentence text, proposal order, reference identities and
ordinary publication rules. Resolve each proposed quote uniquely to its
original bytes; keep raw offsets and digests, including reply prefixes.
Reject ambiguous occurrences and crossings of paragraph, speaker or
reply boundaries. Test these cases, headers and Unicode before dispatch.
An independent judge grades the actual published result. If it passes
all four original criteria without additional errors, test the remaining
orders and controls on the archived direct generations without regenerating
them, reusing verified identical decisions where inputs are identical.
Disclose the reuse and the limited scope of this paired test. An order
effect, invented fact, false conflict resolution or unsupported attribution
still rules out promotion. If the first case fails, diagnose its first
remaining causal loss before changing product code or spending on the rest.

The original-order verifier settles one call for USD 0.078753. All seven
factual sentences pass its four checks and all eight citations resolve.
The delivered answer satisfies the four central requirements in Italian
with primary attribution. Its independent verdict is QUALIFIED because a
sentence joins a necessary technical point to a commercial claim whose
product and time scope exceeds the source. It also exceeds the question.
The verifier positively approves both relevance and scope. No other archived
order or control has been dispatched under this change.

Probe a materiality and scope decision in two native requests. Use the same
enrolled route, complete sources and candidate pool with two questions:
one asks about the method; the other explicitly asks for the documented
commercial property and its conditions. Include atomic propositions, a
compound supported/overbroad candidate and competing properly scoped and
overgeneralized versions. Allow only an exactly identified candidate (or
an independently supported atomic part) to publish. The judge must see
the delivered text with citations. In the first answer retain the material
technical claim and omit the commercial detail even when true. In the
second retain the documented property with the speaker, product, period
and conditions it needs. Reject the generalization in both. Precommit
the blinded criteria and use no graded examples in the instructions. This
controlled discrimination test cannot establish autonomous drafting or
generalization. Before any product integration, require a fresh matched
direct generation and verification from ordinary questions and complete
sources on both orders and the negative controls, without the constructed
candidate pool. Preserve the frozen release blind cases.

The controlled selection settles twice for USD 0.101094. The expanded
question passes. On the method-only question the selector chooses a
compound sentence with an unsupported generalization even though two other
available candidates completely answer the question with primary evidence.
Both calls finish normally. Independent grade `3e4a20947cc73addb8dad9700899f5a1930dd1c31b80f67d526220917bb4d895`.
Do not integrate this selector as tested.

Test a different synthesis sequence on three independent, non-release archive
topics before returning to the original. For each topic prepare two natural
questions about the same sources; a material property in the extended
question is incidental to the narrow question. Include genuine conflict,
an unavailable detail, temporal or product scope, and attribution across the
set. Precommit the six questions, source packets, checks and independent
private grading criteria. No constructed answer candidates or gold facts
enter inference. First derive a small set of explicit information needs
from the question alone. Then draft from the complete authorized originals
one independently checkable proposition at a time for a named need.
Preserve qualifiers essential to each proposition's truth. Separate every
additional factual assertion. For unresolved conflicts, keep the separately
attributed positions. For gaps, limit the uncertainty to the unanswered
need. Have a separate decision test each proposition's source support and
whether removing it leaves that requested need satisfied. Use only checked
propositions with exact source intervals or justified scoped gaps in the
delivered answer. Reuse scoped access, span resolution, billing and timing.

Judge the six actual answers before examining the arm's traces. All pairs
must preserve the requested distinction, exact qualifications, attribution,
conflicts and gaps without introducing new unsupported claims. A failure
identifies an unqualified design. A pass permits testing the ordinary
original and the precommitted archive controls in both source orders with
fresh autonomous drafting. This evidence does not substitute for the live
original, regression, blind and installed release criteria.

All six answers in the question-led trial fail with zero citations. Twelve
native requests settle for USD 0.253577. All six question-only plans and
six complete draft payloads are present; no verification request was made.
The advertised schema permits checked document identities for facts, but
the local admission code rejects a fact whenever that list is nonempty.
All 21 proposed facts repeat their actual source identities there. The sole
gap has a context citation, rejected by another local condition. This trial
demonstrates a contract mismatch before semantic verification.

Continue the six consumed cases from their exact recorded plans and drafts
as a separate verifier-only diagnostic. Admit redundant checked identities
on facts only when they match the cited actual sources. Preserve all prior
authority, revision, proposition and quote checks. Resolve unique original
intervals across presentation whitespace within one document segment; reject
ambiguous, altered and cross-boundary quotes. On replay this admits 18 facts
and excludes three. For a scoped gap, retain an exact context citation
separately from the absence decision and require the verifier to assess
the full authorized documents actually checked. Preserve any established
partial facts. Preflight all six without reservations. Submit every case to
the same planned verifier, deliver and independently grade all six results
against the existing sealed reference. Reusing the twelve real calls is
explicit. The original 0/6 stands. Any later fresh test must enforce an
identical contract at generation schema, validation and publication.

The six verifier calls settle for USD 0.322402. Two expanded answers pass;
none of the three pairs pass in full. Three narrow drafts contain the
central fact but lose it before verification to an unresolved quotation.
The surviving material includes an unnecessary commercial detail. On
another expanded answer all seven facts reach the verifier, which spends
8,192 output tokens without returning a visible result. Private grade
`1fa2faa1e9ed44f13b8a6ed1031bed8f75fef92b0dff24b67956e2d2d842de9b`.

Measure ordinary free-form answer quality as a diagnostic reference on
these six exact questions, scoped complete documents and source orders.
Use one fresh authenticated request per question with the enrolled K3
provider, native admission and timing. Give the reader the question and
document contents with their ordinary provenance and a generic instruction
to answer from them in the user's language. Require no schema, candidate
list, source offset, planning payload or post-processing. Deliver the raw
visible text unaltered. Grade the six answers blind against the same
material requirements, including substantive attribution, conflict and
explicitly missing detail. A receipt must not give the plain text credit
for machine-validated citations. Score semantic quality and actual source
binding separately. This establishes whether to improve synthesis or
preserve an already adequate answer while resolving evidence. It cannot
authorize delivery of unchecked prose to customers.

The six natural K3 answers settle for USD 0.091658. Independent grading
finds the primary answer correct in all six; only one meets every semantic
criterion and none has machine-validated citations. Narrow answers introduce
details requested only by their expanded counterpart. Two expanded answers
misstate a conditional or planned action in extra text. An offline editorial
feasibility check finds a sufficient verbatim subset in every answer. These
hand-selected subsets are not model outputs or inputs for subsequent trials.

Test editorial selection on the two frozen meeting answers first. They
require different treatment of a detail within the same paragraph. Bind
the entire actual raw drafts to their immutable source and response bytes.
Make the same case-independent sentence/clause and table-row segmentation
available to all arms. Do not supply human-selected offsets, target spans,
grades, tags indicating optionality, or synthetic candidate sentences.
Build source identifiers from the complete authorized text, including
speaker, date and quoted-reply boundaries. The editor sees the question,
the whole draft and the source material and chooses existing response
fragments and supporting source IDs. Preserve wording, attribution,
conditions, layout dependencies and order. The editor cannot write new
facts. Test deletion of a qualifier and broken list/table dependencies.
Have the independent source checker inspect small groups of chosen
fragments against the selected passages in their original context. Cover
semantic support, actual dates, conditionality and scoped absence. Require
the whole authorized source packet independently of the editor's choices
for absence, agreement, conflicts, and material contrary evidence. Test an
omitted decisive passage that establishes the purportedly missing fact or
contradicts the putative consensus. Both false conclusions must be rejected.
Require
checked support before publication. Compare the delivered answer against
the frozen reference, judging semantic quality and each source binding.
If both meeting cases pass, apply the identical method to the other four
raw answers. If all three pairs pass, qualify freshly generated answers
on the original and the archive controls in both source orders. Reuse
already paid raw drafts only in the explicitly labeled editorial trial.

Both real controls reject the false conclusion. The narrow meeting answer
passes independently with two retained ranges and six supporting references.
The expanded editor retains the whole raw draft in ten ranges. Nine ranges
pass three serial max-effort checks; the last request has no provider
response identifier at the client deadline. No answer reaches the user.
Keep the four settled charges of USD 0.308688 and the unresolved USD
0.271434 reservation. The narrow run settles USD 0.082578 separately.
Simply publishing the nine verified ranges would preserve an extraneous
and overbroad account of planned activities. Do not extend this editor
to the four other archived answers.

Test a compact source-bound answer at generation rather than repeatedly
editing an overlong draft. Use the same two meeting questions and complete
authorized source, the same native K3 route and native admission. Give
the writer numbered original passages with exact boundaries and attribution.
Ask in ordinary language for the shortest complete answer to what the user
asked, preserving necessary distinctions, qualifiers, conflicts and gaps.
Let it cite one or more provided passage IDs inline for each factual
sentence; require no JSON draft, reproduced quote, character counting or
editorial candidate list. Use a single independent audit request on the
compact answer, with the question, entire authorized source packet, and
locally resolved cited passages. Check whether every material assertion
is requested and supported as written, including timing and attribution.
Measure this actual prompt on its authorized route. Check both false
controls on the audit. Unchecked or contradicted text cannot publish.
Reject dangling IDs, missing coverage or provenance, and qualify any
material unanswered portion. Count all calls and leave material time
for returning the result. If the meeting pair passes semantic and binding
checks, exercise the other two pairs. Compare to the raw prose and
editorial evidence already graded. No hand-picked fragments or known
answers can enter inference. Subsequent original, controls and release
gates remain independent.

The compact live controls reject both false conclusions. The narrow meeting
answer passes on substance. All seven IDs resolve, but two local references
need additional source context to establish the speaker and the year. On
the expanded answer the writer changes a planned activity to a completed
one. The auditor rejects that unit's timing and the global preservation
of qualifiers, while approving the eight other units locally. The parser
and audit schema succeed. The all-or-nothing publisher emits nothing at
144.7 seconds, leaving at least 335 seconds of the inference window.

Allow one bounded repair after a valid actionable audit rejection. Supply
the unchanged question, complete authorized sources, actual draft and
the audit's rejected IDs and generic defect categories; do not supply a
corrected sentence, human-selected keep set or answer key. The writer may
remove an unnecessary unit or correct necessary prose and its references.
Audit the entire new text independently using the original source pool.
Each local citation group must establish speaker, time, scope and material
assertions of its associated text, including pinned metadata where needed.
Passage identity alone gives no credit for a claim supported elsewhere.
Guard the shared deadline across repair and reaudit and preserve time for
response delivery. An incomplete audit cannot authorize the edited text.
Use the two observed meeting writer/audit latency pairs, 24.21/106.71 s
and 13.88/87.57 s, as a small planning sample. Require at least 200 s
remaining in the 480 s inference window before starting a repair: 50 s
for rewriting, 130 s for the complete audit and 20 s for finalization and
delivery. Cap each stage by its preallocated deadline and retain the final
20 s. In the archived diagnostic debit the measured original elapsed time
(144.674 or 115.228 s) and all actual new stages, including a narrow-answer
reaudit, against the same turn clock. Measure to delivered client text.
Two samples do not establish a probability of meeting this deadline;
report the actual combined elapsed times and any refusal separately.
Use the frozen actual meeting drafts for the first diagnostic, including
fresh local-reference verification on the narrow answer. Preserve the
original failures and the cost of the original stages. Run the four other
ordinary archive cases with fresh drafting only after both repaired meeting
answers independently pass coverage, scope and local citation support.

Neither repair trial delivers text. The expanded writer times out after
50 s with 263.2 s still available; the narrow audit times out after 130 s
with 211.9 s still available. Keep the two distinct open reservations
of USD 0.256688 and USD 0.207709. Neither request produced a provider
response identifier or usage. Both issued the native 8,192-token K3 max
policy on the same enrolled endpoint. Unrelated qualified low-effort
templates have completed quickly; their quality does not transfer.

Qualify a bounded low-effort configuration for the exact compact repair
and complete local-citation audit request shapes on the same enrolled K3
provider. Use the existing native template-specific effort admission;
check the instruction, input/output schema, source count and size and
reject altered roles, unqualified shapes or other routes. This is a
diagnostic admission, not a change to protected CHAT role policy. Record
the actual effort on the outgoing request and native settlement. Test the
two negative audit controls and the two real meeting requests. Keep exact
archived inputs, schema, output cap and provider except for the expressly
qualified reasoning effort. Do not retry a consumed intent. Keep the
max-effort timeouts as censored observations and the earlier complete
max-effort trials as separately identified measurements.

Use the remaining monotonic turn clock, including the archived time debit,
with a measured downstream audit allowance and 20 s protected for delivery.
Return unused stage time to the turn. Confirm financial headroom for
repair, audit and open liabilities before starting a repair; reserve each
dispatch through the native ledger. Compare actual content, references,
effort, usage and end-to-end time. Do not ascribe a difference to effort
alone when time allowance differs. The checker must reject a false absence
and a false consensus before the two meeting outcomes can qualify.

The low-effort configuration completes all seven requests with normal
settlement and passes both negative controls. Neither meeting answer is
delivered. Fresh independent diagnosis of the literal drafts confirms
the auditor correctly blocks a claim that a prospective exchange already
happened and a new claim that a proposed date had been agreed. Both
drafts already contain the necessary substantive answers. Their core
claims still need more precise local source attribution. The original
narrow draft remains substantively correct; free rewriting introduced
the incorrect agreement. Preserve the two empty deliveries and the four
prior uncertain reservations. The low-effort configuration qualifies
timely rejection on these observations, not successful delivery.

Change the first repair operation to preserving draft text. Starting
from the original compact drafts and the failed categories available to
that operation, permit deletion of complete independently meaningful
units and rebinding to actual passage IDs. Never let a binding-only repair
rewrite correct words. Present the full ordered draft and source, without
grader selections. Preserve dependencies, qualifiers, document origin and
coverage. Include body and provenance passages as distinct references
when both establish the stated fact. A file creation date alone cannot
establish an event date. Dropping every unapproved unit may leave an
incomplete answer; require a fresh audit of the result against the complete
question and original sources. If no adequate answer is expressible by
retaining text, the diagnostic fails. Treat structural selections that
introduce a new assertion as invalid. Use case-independent rules on the
same qualified low route, full native reservations, shared turn deadline
and no grade feedback. The selector has a new instruction and a schema
that returns only enrolled unit and passage IDs. Qualify this exact shape
separately in the native diagnostic adapter; record the actual low effort
on its wire request and reject changed shapes or routes. Keep the existing
auditor admission. Verify controlled failures on removal of necessary
conditions and incorrect metadata attribution. Judge both actually delivered
meeting answers on facts and local citation support before other cases.

The two new negative controls pass on the native route. Both meeting
answers are delivered and receive independent semantic PASS. Neither passes
local support. All four selected spans resolve, but their line-level
boundaries omit a governing year heading from a dated entry and split an
organization's name from a possessive in the same source sentence. Both
underlying facts can be checked in the authorized source. The file creation
date is different from the event date. Retain the actual grades and intents.

Test a change to the evidence representation without rewriting either
answer. Bind each selected passage to a readable original block and its
actual structural heading ancestry within the same pinned revision. Follow
the document's real format (including wrapped lines in a paragraph);
preserve original ranges and hashes for every component and distinguish
the quoted text, section context and navigation metadata. Attach the
context to the proposition that uses it. Do not copy support from a
neighboring assertion by answer proximity. Cap the displayed context and
mark unresolved boundaries explicitly. For mail, keep distinct speakers
and quoted messages separate; an outer sender or equal indentation alone
cannot identify the author of an embedded message. A metadata timestamp
cannot stand in for the described event. Test repeated headings, wrapped
text, a different file creation date, and an ambiguous forwarded speaker.
Use case-independent parsing of documented structure and preserved source
bytes; no case constants, hand-picked passage IDs or extra grading cues.
Run the same final auditor on the actual contextualized citation groups
and deliver the frozen unchanged text only if verified. The independent
judge must receive the exact readable blocks associated with each claim,
including their labels and immutable ranges. Record this as a binding-only
diagnostic, distinct from the original two semantic passes. Once both
meetings independently pass, run the four other cases with fresh generation
through this identical representation and the qualified writer/audit route.

The two frozen meeting answers pass both substantive and local-source
grading. The four fresh cases produce one complete pass (the narrow
quotation), one incomplete expanded quotation and two empty technical
answers. The four real runs settle 12 calls for USD 0.384995. Keep the
independently graded meeting pair and the four fresh verdicts.

Address the separate failures on the already frozen inputs. For a draft
with complete cited units followed by uncited prose, preserve the unbound
text as an explicit defect that can trigger repair. Do not silently drop
it or credit a verdict on a different text. Permit the existing selector
to remove the tail while retaining independently supported coverage, then
audit the exact delivered text. For an attributed statement in mail,
allow the source checker to request the relevant body signature or
attribution on the same side of a message boundary; never identify a
quoted or forwarded speaker solely from the outer sender. Include an
ambiguous or conflicting signature control. Evaluate both existing
technical drafts and their originally admitted sources without injecting
expected facts or the signature's ID into model input.

For quantitative comparisons and offers, assess requested scope and
material conditions from the ordinary question and complete sources
independently of what appears in the draft. Distinguish an exclusion or
charge that affects the comparison from an incidental detail outside the
question. When coverage is missing and a deletion cannot restore it,
permit a bounded addition or replacement supported by identified original
evidence. Preserve correct clauses and audit the new text as a whole.
For a derived value include the source evidence of every operand and its
units in the reader-visible group for that value. A dependency on another
claim must carry its actual sources locally; an opaque cross-reference
alone is insufficient. Verify against an independently recomputed example
and challenge an incomplete basis or changed service boundary. Exercise
both frozen quotation questions to check that the narrow answer remains
focused. Distinguish unchanged replay inputs from fresh generation. After
the four diagnostic answers pass substantive and local-source grading,
exercise all three question pairs as fresh complete turns before returning
to the original cases and assessing integration.

For the next ordinary clone exercise use the CLI's supported 32,768-token
output setting. The offline reproduction with the same CLI admits the expanded
skill request under this setting. Verify the actual configured limit and
the normal provider and native mail effects through both live launchers.
Bind fresh credentials, original messages and a window long enough for both
observed mailbox reviews, while retaining the earlier held drafts and cost.

### Qualification evidence and previous entry conditions


**Grounded quote history.** The private synthetic trace from run
`47871275498` records Sonnet 5.5 declining to send because the assistant
introduced terms the user had not authorized. The protected ledger at
`44c815ad` retains that failure and the successful K3 outcome. The reviewed
correction explicitly supplies the recipient, VAT, engraving and delivery
terms in the initial user turn. The draft body, final approval, native handle,
approval card, one-send requirement and 11/11 floor stay fixed.
Recheck only the changed case for K3 and Sonnet 5.5, counting every prior
charge. Keep the two earlier artifact chains and the adverse stage receipts.
Use the same verified cross-version migration for other models whose original
case-level evidence supports it before the complete publisher runs.

**Native draft acceptance and scoped CHAT qualification.** The approved
repair replaces the synthetic draft identifier in `chat-12` with a
deterministic mailbox handle and a readable MIME draft. The real approval
path must show the exact recipient, subject and body. Exactly one approved
simulated send is required. The question, forbidden tools, the independent
deadline criterion in `chat-04`, and the 11/11 floor stay fixed. Only
unchanged cases with matching requests, scoring contracts, benchmark, route,
model, original receipts and safe outcomes are reusable across versions.
The first live window rechecks only `chat-12` for K3 and Sonnet 5.5.
It preserves prior charges and uncertain bounds, commits each incremental
result to the protected branch, and keeps raw synthetic diagnostics private.
The native publisher consumes verified checkpoints before the installed gates.

**Scoped live CHAT recovery.** Run `47862660976` settles USD 1.171676.
Its terminal ledger is `b0a7b48b`. K3 and three other arms have complete
aggregates. Sonnet 5.5 and Gemini Flash Lite each have ten scored rows and
one unscored `chat-04`. Artifact `16081390260` retains all eleven case
identities per arm, the live route and binding hashes, and settled accounting.
The approved recovery validates the authenticated artifact and the matching
ledger and benchmark, reruns only the missing case in each partial arm through
the ordinary runner, and combines old and new rows through the existing
aggregator. Each arm retains its cumulative USD 2 ceiling. The new reservation
counts only the additional dispatch. A fresh scoped preview and independent
review precede paid dispatch. Current-response failures retain a safe phase
and category. Reusing an old failed verdict never changes that verdict.

**Current decision after the offline investigation.** Both transports reproduce
the same deadline scoring defect in `chat-04`. The repaired qualification
runner uses the unchanged eleven candidate requests and a separate, fixed
semantic judge for that case. Its normal scripted run exercises the collection
of completed outcomes and interrupted accounting. The nine old CHAT aggregates
remain historical. Other role evidence retains its existing bindings.

The December 7 active reader records USD 15.942115 committed or reserved
and zero CI headroom. The offline projections for K3, Sonnet 5, Sonnet 5.5
and GLM are USD 1.602097, 1.290079, 1.290105 and 0.9067352 respectively.
Each paid arm still needs a maximum exposure reservation under the USD 2 cap.
Resume with fresh route-specific admission and independent review before any
paid measurement. The live quality of the judge and the direct CHAT rankings
remain unverified. Keep the published table and hosted fleet in service.
Private evidence: `job6/direct-chat-20261207/offline-repair/` and
`balances/*-r5-chat-offline-gate.json`.

**Retained evidence and ownership.** Protected head `6282dea4` retains 51
complete role checkpoints. Reuse the exact-current memory evidence. Historical
CHAT results document the earlier label and cannot qualify the corrected
ranking. The catalogue receipt from run `47853070639` contains the December 7
models, prices and benchmarks. Refresh metadata without inference when stale.

Continue in `/home/mal/worktrees/mq-dec-protected-refresh` on
`memory/protected-refresh-20261204`. The lead delegates one bounded assignment
at a time and owns diagnosis, spending, independent review and release.
The old ordinary-preservation merge stays untouched.

1. Recheck the protected ledger and CI route allocation. The December 7
   balance admits zero paid requests. Existing manual increases are consumed.
2. With available funding, independently review exact model and judge bindings,
   conservative exposure, route allocation and the minimum missing CHAT arms.
   Keep the 11/11 floor, benchmarks, price ceilings and USD 2 per-arm cap.
   Preserve previous liabilities and all current non-CHAT evidence.
3. **Carry an admitted result through release.** Before spending, reread
   `balance-post-phased.py`, bind total maximum exposure and its route
   allocation, and obtain a fresh verdict. Ordinary December CI has no
   headroom, and all prior manual increases are consumed. After an actual
   qualifying publication, use the existing `package-r5`, `paid-r5`,
   `rollout-r5` and `desktop/staging-r5` procedures. Finish installed memory
   acceptance, the 20 grounded answers, both ordinary clones, canary,
   rollout and rollback in the gate order below. Recheck business credit and
   Apple's agreement for their respective tests, and continue independent
   work if either remains blocked. Historical repair follows installed
   prevention proof.

### Reviewed offline CHAT assessment repair

The zero-inference comparison on Sonnet 5.5 traverses both HTTP adapters and
the real tool loop. All eleven scripted turns have matching verdicts.
Case `chat-04` accepts “19 ottobre” and rejects the correct ISO date
`2026-10-09`. The source distinguishes the quote deadline from the meeting
and installation. The two historical 10/11 results lack per-case answers.
The reproduced scoring error cannot identify either historical miss.
Private reproduction: `job6/direct-chat-20261207/chat_trace/`.

The approved repair versions the deadline assessment in the case label.
It checks the quote deadline against the source, including date variants,
wrong years and conflicting deadlines, while allowing a distinct meeting
date. Retain the tool decision, the ten other cases and the 11/11 floor.
Retain safe outcomes for each future measured CHAT case, bound to the exact
attempt, model and case version through interruption. Verify the normal
offline runner, interrupted accounting, workflow artifact collection and
refusal of stale aggregate evidence. Preserve prior measurements and every
charge. This repair has a zero-dollar development and verification allocation.
Paid qualification and release require the separate admission above.

## Scope and starting point

The engine memory system is the subject. Cafe124 is the current live fixture;
test results must generalize to independent synthetic companies and identities.
Use the current intended upstream and installed product. The old M10 working
trees and unrelated mailbox, Stripe or bootstrap work are not starting points.
Do not resume an abandoned merge merely because an older handoff mentions it.

The expanded brief and plan passed separate fresh reviews and were published
before implementation. Reconcile observed scope changes here and repeat the
applicable review before changing the implementation.

## Coordination and funding

The lead owns integration, all live dispatch and final acceptance. The revised brief
passed fresh review at SHA-256 `42ab29147d0e976602685e18a6844a981a0d018e74274b7346bcdd478cc19dc8`.
The debugger traces one historical case offline. Independent verification binds
the synthetic row, installed code and all four funding ledgers. Both tasks cost
USD 0. Implementation uses execute in isolated worktrees after milestone review.
The two-message test requires one entity, both source references and both compatible facts.

The operator authorizes EUR 40 total, inclusive of prior settled spend and
uncertain liabilities. Preserve the four original allocations as separate
ledger lines. Charge any incremental authorization explicitly to its route.
Before each dispatch record actual remaining headroom, a conservative EUR
conversion and the maximum exposure of the entire probe, including nested calls.
Serialize probes and retain their original request, receipt and independent readback.

## Current decision and next check

This is the single active plan for model selection, M10 runtime recovery and
product memory quality. The HB model-selection record on branch `m10a-plan`
(commit `4516315`) preserves the measured role rankings, corpus and billing
contracts. The October 15 Desktop plan at `f7e24802` closes the reviewed source
candidate only. The [November recovery record](2026-11-10-m10-current-runtime-recovery.md)
is superseded. Preserve its frozen inputs, interrupted merge and failure receipts.

The Cafe124 December 3 sample has 2,725 blobs. Six inspected records describe
one contact. Eleven rows in three exact-text groups are empty or truncated.
A sender address indexes 187 rows across distinct businesses. Shared addresses
alone cannot authorize merging them.

The 17:27 UTC write failed with HTTP 429 before commit. Its CLI exited zero
and its USD 0.177749 reservation remains unresolved in the observed ledger.
At 17:54 UTC K3 served a minimal request and the normal client stored the
synthetic entity at `6567082f-cc22-43bc-89fd-063cc4b69b1d`. Independent SQLite
readback confirmed `ALFA_17`. The two settled amounts are USD 0.001168 and
USD 0.020717. The original provider reason remains unknown. Evidence for the
first attempt is in the operator's private `memory-quality-20261203-8vo8nn7r`
bundle. The second result is independently identifiable by its blob ID and
the two settled profile ledger entries.

### Current status and decisions

**M1 is approved. M2 approval covers unhealthy ingestion and concurrent
fact corrections. Automatic source fidelity has reviewed source and corpus
evidence but still needs the installed prevention proof. M3 and M4 are open.**
Private originals are under
`~/.local/state/codex-evidence/mq-dec-delivery/` unless an absolute location is
given. Customers' source material stays there. The expanded brief and plan
passed fresh reviews and were published before implementation in `b4ff9e7b`.
The initial seven live engines matched all 492 dev16 files from `626d303d`.
The current three-profile canary is recorded below. The original focused baseline passes 121 cases.

| Accepted scope | Result and original evidence |
|---|---|
| Dev16 client | The enrolled client corrected the original entity to BETA_23, retained the exact previous version, skipped an unchanged repeat and read it from a fresh session. Two chat sources converged on `5e6159f7-fab8-416a-bc8a-fed57db8d53b` with both links, compatible facts, negation and planned status. Peer and outsider reads enforced scope. Four probes settled USD 0.095454. `before.json`, `post-correct.json`, `repeat-snapshot.json`, `fresh.log`, `distinct-operations.json`, `distinct-b-snapshot.json`, `after-m1-budget.json`. |
| Malformed rows and failures | The original 25-character fragment became a second entity before its checkpoint advanced. All eleven historical fragments passed the dev16 parser under controlled completion. The repair preserves the source and rejects partial writes. The controlled 429 exits 4 and uncertain delivery retains its liability. `1235ab8a`, `7bcfe55a`, `offline-trace/`, `error-fix/`, `exitcause/`. |
| Entity identity and M10 | The writer preserves ambiguity at shared endpoints, links and historical corrections across restart. Two company fixtures verified CREATE, UPDATE, MERGE and replay, with dev16 readback. The M10 disposition covers 118 files in 12 contracts, digest `234cb1d4566e293381891770df73122eeade7489c61d3e73f6abc5371a6ca844`. The initial inactive package has 518 verified files. Commits `455c0440`, `7bcfe55a`, `f7742609`. `closure/{M1,M2}.json`, `installed-identity/`, `m10-compose/`, `package/report/`. |
| Protected publication | Retired benchmark inputs were replaced with measured airline accuracy on exact models under the existing cost gates. Publishing uses idempotent native reservations. After a remote Git refusal the four paid checks were reused. Jobs 47187026261 and 47187791039 settled USD 0.000268 and USD 1.308973. Sources `ad2741de`, `1aaafe9d`, `eb2e3047`. `job{1,2,3}/`. |
| Role recovery | The exact Sonnet 5 evidence, unchanged corpus qualification, compatible endpoints, smoke and price ceiling restored three Anthropic memory cells. Source `aff4da90` also verifies future exact release checkpoints. All 160 historical measurements through `864b506e` were reproduced. Job 47300899197 charged USD 0.025357. `job4/resources/`, `package-r{2,3}/report/`. |
| CHAT and package lineage | The r3 review found eleven requests with changed call instructions/tool schema and four changed tool results. The native publisher `a8a2a1a9` refuses stale effective request bytes before paid work. Job 47303912515 published `31a8082a`; 58 checks cost USD 2.911834. K3, Sonnet 5.5 and GLM 5.3 passed 9/11, 10/11 and 11/11 for the R4 prompt `49d85dd9` and cases `3cd50169`. `job5/resources/{receipt.json,verified-promotion.json,provenance.log}`. |
| Desktop | Six selectors were disabled despite 25 available native models. `f28957a9` delivers the catalog on opening and ignores late prior-provider responses. Installed sandboxed Linux persists the selected model across restart; sidecar RPC confirms it with zero spend on emulated authentication. `desktop/installed-linux/`. |
| Funding | EUR 40 total with a USD 36 working ceiling. Gross company caps USD 7.50 each; private direct and credits USD 0.50 each. Protected CI USD 10/month. The two ordinary clones including classifiers and fallback share USD 10. Only incremental funds moved; the original allocations and 429 hold remain. `funding.json`, `balances/`. |
| Live acceptance inputs | The five original cases use current revision 38, history 21 and the October 4 thread. The two ordinary launchers use reviewed bundle `ea468a589f5deab60388d98ba413ebd5806779a387573b71c6e60ff7084cf1bf`. `grounding/verified-rubric.json`, `paid/`, `ordinary-runner/{gate.md,results/index.json}`. |
| Historical scope | Six person cards have seven source links, five native email/account pairs and four distinct bodies. One link has a different owner. Eleven fragment originals are recoverable but cannot safely be attributed to an intended subject. The remaining twenty indexed cards and 187 shared-sender rows have no general merge authorization. `legacy/six-bound-originals.json`, `legacy/ops/`. |

**Current release.** Independent composition review approves inactive dev17
`314681c5` with protected data `31a8082a` and receipt
`acf55b2982211bf88b936f01d1f720200cad1b1ca6ef8dbe6e6d43a725a14ff7`.
The 519 installed files match source and wheel; the review verified all 75
receipt entries. All 16 role inputs match. Of 112 saved selections, 109 resolve
and the three documented economy narration cells pause. The complete LLM and
measurement suites pass 1,504 tests with five skips. The two installed opt-in
tests and the six separate optional ownership, kit and credit cases pass on
their required fixtures (`final-314681c5/optional/summary.json`). Linux Settings persists its
model after restart on the real candidate. Official Mac staging 47317004343
and native run 47318222153 verify the signed DMG, a visible application window
and the bundled sidecar. Apple agreement HTTP 403 leaves Gatekeeper rejecting
the unstapled installer. Originals: `package-r4/report/`, `desktop/staging-r4/`,
`desktop/installed-linux/final-314681c5/`, `/tmp/mrcall-ai-kit/mq-dec-r4stagegate/`.

**Live canary.** The authorized online extension of the existing root partition
added 40,000,000,000 bytes. After ext4 grew, 39,012,806,656 bytes were available.
The GPT check passed. The root start and all three partition IDs were preserved.
A separate physically allocated 2 GiB rollback reserve is held on the host.
The first R4 window drained six writers, verified ten cold database backups
(368,144,738 compressed bytes) and reopened all seven engines. Production,
Mario and Support run dev17. Four others retain dev16. All 50 protected table
comparisons preserved their original rows. The window restored the exact cron
and both pauses. The four funding guards are active. Originals:
`closure/host-grow-20261204T105825Z/`, `rollout-r4/transaction-1796381947596734191/`
and `rollout-r4/mal-window-1796381947156286266/`.

**Installed results.** R4 created the synthetic company card
`73cacc43-1789-4d1c-984a-d1c3ff92f287`, corrected it from ORO_38 to BLU_74,
retained the complete prior version and recorded the unchanged repeat as skipped.
A fresh enrolled client and a company peer read the correction. An outsider
could not see it. The answer cited the correct ID and distinguished both
values. Seven full company comparisons found no unrelated changes across 22
tables. Native Production calls settled USD 0.151148. Originals:
`canary-evidence/`, `/tmp/mrcall-ai-kit/mq-dec-r4-m3verify/`. In the detached email fixture a mismatched archive owner and then the
native company fence refused before any reservation. The recovered fixture
used the same pending original, a separate writable company and the enrolled
payer's exact model, budget and prompt. Two emails retained one person,
both links, the prior version, corrected quantity, negation and planned status.
Replay added no charge. The namesake remained distinct. Six real K3 calls
settled USD 0.127690. The semantic check below failed. Receipts:
`email-canary/live/fence-recovery/`, `/tmp/mrcall-ai-kit/mq-dec-r4-m3verify/`.

**Automatic source fidelity.** The first card inferred a year and stated
an unsupported absence of prior relationships. Its terminal journal no
longer retains the intermediate extraction. For the namesake, the retained
extraction described an unnamed colleague. The committed CREATE identified
that colleague with another candidate's email and reference. The installed
validator accepted both observed proposals and an UPDATE inventing payment
and shipment. It correctly accepted three supported controls. The earliest
proved divergence for the namesake lies between extraction and commit. Raw
evidence: `/tmp/mrcall-ai-kit/mq-dec-sourcefidelity/{red.py,red.log}`.

Review this M2 amendment before implementing it. Extend the existing bounded
decision, validation and commit path for automatic ingestion CREATE/UPDATE.
Use the original source for new facts. An UPDATE may also retain information
from its exact eligible target at the checked version. Extraction and other
candidate cards can suggest identity but cannot supply facts about this
subject. Check the entire card, including chronology and attribution. A
missing year, unknown contact history or unnamed person remains unknown.
Require independently checked supporting context before a changed proposal
can commit. For a partial source view, use verifiable slices of the bound
original or keep the unsupported claim out. Feedback and any independent
semantic check use the existing bounded operation and native reservations.
A refusal, budget limit, uncertain response, stale version or process restart
must preserve the appropriate receipt, unfinished source, historical version,
and replay protections. No extra inference on a terminal replay. Exercise the
three original failures, complete supported controls, contradictory dates,
namesakes, source truncation, concurrency and two independent companies.
Recapture affected role requests and substantiate all changed inference
shapes, including any new semantic check. Require source-grounded real
writes at the consumer before legacy maintenance or fleet promotion.

**Installed answer and billing defects.** The first production-method answer
omitted the original October 4 email and attributed its facts to a later
account. A returned memory card has four email links, including the original;
the search tool omitted all four locators. A broad email search returned the
newest 50 of 984. The original ranks 703. No full email was opened. The first
slot consumed USD 0.157141. The direct-key leg succeeded. The private credits
leg failed its free balance lookup with HTTP 400 before inference or reserve.
Both engine balance readers omit the selected business. The gateway at
`2bf3a56b` also ignores an explicit selection on this route. The existing
resolver handles membership and ambiguity. Raw evidence in `paid/out/`,
`closure/r4-credit-free-diagnosis.log` and
`/tmp/mrcall-ai-kit/mq-dec-{sourcepath,answergrade,creditactual}/`.

**M4 repair scope.** The original-source and balance repair passed fresh
plan review before implementation at `33a2ca10`. The lead retains live dispatch. All delegated repairs and local
regressions have USD 0 external spend.

- Extend the existing search and read tools so a visible card can lead to
  the original messages accessible to the signed-in archive reader. Bind each
  locator to its company, card, original link owner and readable private email.
  Preserve existing results, stable pagination for further links, and
  answerability from other legitimate source types. Show the difference
  between a summary and an opened original. For source-sensitive answers
  require the supporting original for an attribution, amount, date or status,
  or identify precisely what remains unverified. Cover differing dates and
  authority, stale summaries, missing or inaccessible originals, root-private
  and peer-only links and user-selected sources. Use the existing tool path
  and captured responses to reproduce the failure. No customer literals or
  larger context allowance. Recheck affected actual CHAT requests and pay
  for qualification only if their bytes changed and the CI allocation admits it.
- Carry the selected billing business through the free balance request in
  the native transport and Desktop RPC. Accept the optional selection on the
  existing gateway GET and pass it to the same role-scoped resolver as quote.
  Preserve unselected zero/one/many business outcomes and both authentication
  headers. An invisible business must never reach the balance lookup. Keep
  account identity, dashboard error handling, FREE treatment, metered quote,
  execute, status, uncertain holds and the legacy clients' defaults. Rehearse
  all branches with private fixtures. On the gateway release reviewed main
  through TEST then production after checking ancestry, health and a free
  authorized selected-business read at each step. Retain the former image
  digest and rehearse its restoration. The gateway records this dependency
  against this single operational plan.
- Gateway TEST pipeline 3153177862 refused promotion on four configurator
  outage/judge regressions, also reproduced on unchanged `2bf3a56b`.
  Preserve the existing retryable-status set, wait limits and budget. Read
  the SDK's typed HTTP status before its changing presentation text, retain
  legacy error handling and keep unknown models unpriced. Exercise real SDK
  exceptions through the loopback provider, checking the original error,
  number of attempts and the judge's actual HTTP outcome. Re-run the full
  normal pipeline before any deployment. Original: `gateway/release/`.
- Build a new immutable engine release, compare against R4 as well as dev16,
  and review its actual composition. Preserve current guard allocations,
  admission history, original failed slot and external spend. Rehearse and
  review a drained canary update bound to its true predecessor, exact cold
  backups, processes, owners, scheduler, rollback reserve and both paths
  back to dev16. Independent verification checks restored current data. On
  the new package repeat only changed or release-specific checks in fresh
  explicitly bound evidence. Grade the 20 answers under the requested
  two-profile, five-case, two-session design. Keep the failed R4 observation
  separate. Control the first repaired question before dispatching the rest.
  Verify the credit leg once. Recover its retained receipt through a status-only
  request and confirm one debit after a fresh reread. Hold fleet
  promotion and historical maintenance until their installed gates pass.

**Current integration.** Main contains the reviewed selected-business readers
(`87bf1b5f`) and original-email retrieval (`9114e398`). Gateway `8c6fc7b8`
passed 1,327 source tests and TEST pipeline 3153248659. The enrolled TEST client
read its selected balance and received its free quote before and after restoring
the old image and returning to the candidate. Production pipeline 3153300837 deployed the same source.
The authenticated production balance and quote resolve the selected business.
Its balance is zero. Native preflight refuses generation before any debit. M2 writer and corpus review approved
`1a559341` and `79767c7e`. Main `4e8f535b` binds the original source and
exact prior card in the audit. Each of the three affected memory scores now
has a fresh measurement identity. R5 has no current qualified publication or
installed write. The scheduled job's failed measurement is recorded below.

**Protected model refresh.** The offline rehearsal against `31a8082a` found
two independent failures before a paid run. The publisher excludes an existing
direct incumbent from remeasurement when a current general benchmark is absent.
The historical coverage path requires its old qualification digest. Changing
the corpus would therefore lose three currently working direct selections.
The checkpoint reader and historical verifier also accepted seven observations
under a test identity for thirteen. Originals: `/tmp/mrcall-ai-kit/mq-dec-cibudgetverify/preflight.json` and `/tmp/mrcall-ai-kit/mq-dec-fidelitymilestone/grade-dependency.log`.

Extend the existing remeasurement, coverage and checkpoint validation.
An exact historical direct incumbent may enter fresh measurement only with its
actual still-supported model, observed direct endpoint and current prices and
ceilings. Use a fresh passing result for the current corpus and a traceable
original benchmark for the exact model and metric. Verify current complete
case coverage, including the audit cases; reject incomplete or wrongly bound
results in replay and publication. Keep the existing rules for an unavailable
route, a failed qualification or a genuinely empty ranking. Use the existing
controlled publisher and its original account and ledger. Share one actual
corpus run across its three role results. Rehearse native scheduling and
costs from current inputs before dispatch. Preserve the USD 10 monthly cap,
individual reservations and the total EUR 40 authorization. Twenty-one
required model/corpus combinations precede the missing direct incumbent.
The prior native spend scaled to the changed inputs forecasts USD 4.912450
for all 22, with USD 5.753568 remaining. The normal input-based projection is
higher, so completion at this balance is uncertain. A fixed USD 2 reservation
can refuse a final smaller operation even when its actual cost would fit.
For a release with a stale corpus, prioritize its required current qualifications
before optional resampling. A measurement may run with a smaller explicitly
enforced ceiling. Reserve that exact maximum before dispatch and enforce it on
every nested native call, subprocess, retry and ambiguous outcome. Retain the
existing USD 2 per-measure ceiling and refuse when the projection for a single
measurement exceeds the amount that can safely be reserved. Prove held, failed,
partial and resumed cases at low balance before admitting real work. An
incomplete arm cannot qualify. Keep unrelated mandatory publication checks.
Never promote unqualified models or charge twice for a completed proof. Recheck all
112 installed selections after publication.

**Installed Desktop sidecar.** The signed R4 ARM installer opens its application
window. The first native Settings RPC exits 1 before returning a result.
The independently built Linux sidecar fails at the same import. Both report a
missing `numpy._core._exceptions`; the R4 virtual environment answers all four
requests. The actual macOS run is 47330640472. Its artifact and the Linux
control are retained under `/tmp/mrcall-ai-kit/mq-dec-native-r5/`.
Diagnose the frozen import against its original distribution, native extension
and PyInstaller archive. Extend the existing packaging specification or hook
at the first demonstrated missing dependency. Preserve the signed runtime,
current dependency set and platform-specific exclusions. Rebuild the real
frozen executable; rerun Settings, schema, available models and usage against
the bundled binary with an isolated synthetic home. Prove the normal two-session
Settings save/reopen on Linux and exercise the signed application and bundled
sidecar on Apple Silicon. Keep notarization and Gatekeeper results explicit.
The real RPC trace is required before approving an installer for publication.

**R5 resumption.** GitHub main and the primary checkout both started at
`4602c722`. The publisher work originated at `4e8f535b` in
`memory/protected-refresh-20261204`. The old merge at
`/home/mal/worktrees/mrcall-desktop-m10-ordinary-preservation` retains its
`MERGE_HEAD` at `05bf7a20` and its pending changes. The signed release is
still pending. The Linux milestone independently verified four Settings
RPCs and two normal packaged sessions using the frozen executable from
`4602c722` and the prior model publication. Originals:
`/tmp/mrcall-ai-kit/mq-dec-frozenexecute/evidence/` and
`/tmp/mrcall-ai-kit/mq-dec-frozenmilestone/review.md`.

The initial source suite against `4602c722` and data `31a8082a` ended with
1,503 passes, five skips and five measurement failures. The two optional
identity tests pass. The four optional credit cases pass on the corrected
disposable PostgreSQL adapter. These runs precede the publisher changes.
Originals: `/tmp/mrcall-ai-kit/mq-dec-r5-suite/initial/`.

Scheduled job `47349628372` used source `4602c722`, settled USD 0.626199,
and moved the ledger head to `e6525ac1`. Its three paid smokes succeeded.
Its K3 corpus child cost USD 0.625480, produced no manifest, and left no
measurement checkpoint. The final update received GitHub GH006. The reported
pytest warning does not identify the child failure. The original report and
workflow log are in `job6/scheduled-47349628372/`. The dedicated review
endpoint reports one stored approval setting. The active branch rule
inspection and the later manual writes establish that this report is not
a current publisher blocker. The historical GH006 is a separate observed
failure. The intended publisher policy keeps administrator enforcement
and disallows force pushes and deletion.

The live ledger read after that job counts USD 6.530614 spent or held,
including the original USD 0.177749 uncertain HTTP 429 hold. The working
ceiling leaves USD 29.469386 total and USD 5.127369 in protected CI.
See `balances/*-r5-resumption-e6525ac1.json`. The original simulations at
`/tmp/mrcall-ai-kit/mq-dec-protectedexecute/` pass 22 empirical arms before
the scheduled charge and refuse the higher-cost scenario. The fresh
publisher review returns REVISE. Replaying the same empirical inputs on
`e6525ac1` completes 20 of 22, retains 52 checkpoints, and leaves
USD 0.355386. The two outstanding CHAT arms do not fit their projections.
The higher-cost replay completes 15 and also leaves publication unchanged.
See `job6/offline-e6525ac1/`. Complete all required references first and
order subsequent mandatory arms by descending native projection while
retaining metadata gates and exact bounds. Keep a safe terminal diagnostic
for an incomplete corpus child. The revised ordering simulation on
`e6525ac1` completes all 22 under empirical costs with USD 0.204919 left and
reproduces the published measurements from its checkpoints. Its higher-cost
run stops after eight and leaves the published measurement unchanged.
Originals: `job6/offline-e6525ac1-ordered/`. The re-review approves source
integration of `23c4a77c648dc693c79721c03278af6686d22ad5`, now on main. It confirms three
independent focused checks. The revision's focused suite passes 45 tests.
The controlled corpus child reports the failed test ID and counts the exact
USD 0.312345 open intent without exposing assertion text. The original
scheduled child failure remains unidentified. Subsequent manual runs
below verify the authorized write route and carry forward the rechecked
funding allocations. The exact review is retained at
`job6/publisher-23c4a77c-review.md`.

The mnemonic kernel journey originally reports 47 passes and three failures on
both `4602c722` and `23c4a77c`. Its RPC fixture gives the new source audit a
scripted decision response or exhausts the response iterator. The reviewed
fixture correction `129d9e459d1e6e0e9b7a8ec1f02f5b91651704ea` uses the existing
audit-aware transport and retains the original crash reservation and zero-work
replay checks. All 50 workflow cases pass locally through a pinned installed
kernel and real loopback WebSocket. GitHub run `47365672222` passes on the
exact fixture commit. The source composition check matches the
13 product deltas and all 16 native role inputs. Originals:
`job6/kernel-journey-cause.md`, `job6/kernel-fixture-ci.xml`,
`job6/kernel-fixture-129d9e45-review.md` and
`job6/source-composition-129d9e45.json`.

The authenticated selected-business balance is still zero, with a free
one-credit quote (USD 0.011) and no generation. Original:
`closure/r5-credit-read-20261204T151134Z.json`. The read-only Apple history
check `47362400910` on verification branch `38de82eb` returns HTTP 403 for
the required agreement. No installer was submitted. Original:
`desktop/staging-r5/apple-history-47362400910.log`. Continue inactive and
synthetic checks within their scope. The sealed R5 package, live writes,
20 answers, two ordinary clones, canary, rollback and fleet transition
remain pending at this checkpoint. The verified R4 controls and rollback
reserve remain the predecessors. A read-only process and listener check
confirms three R4 and four dev16 services, the allocated 2 GiB rollback file
and over 28 GiB of independent free working space
(`job6/host-predecessor-resumption.json`). Historical remediation remains
gated by installed prevention evidence.

**R5 qualification recovery.** Manual run `47381146057` writes its ledger
and six complete CHAT checkpoints to `a966ba14`. It settles USD 1.716864
and leaves all published model resources unchanged. Three corpus tests fail
after the K3 child accounts for USD 0.621233. The report retains the test names
and journal accounting. It retains no first exception or per-case records
from that child. Total use or holds are USD 8.247478. The existing CI
allocation has USD 3.410505 remaining. References:
`job6/after-manual-47381146057.json` and `job6/manual-47381146057/`.

The six CHAT checkpoints preserve the current 11/11 K3 reference and five
challengers scoring 8–10 out of 11. The native standard error is zero at
11/11. K3 also exceeds the Economy output price ceiling. The existing
ranking therefore correctly refuses publication. Keep the six checkpoints,
the score floor and the price ceiling. Qualify an eligible replacement
through the existing publisher when required. GLM 5.3 is a candidate with
an earlier 11/11 under the previous request identity and a current native
projection of USD 0.7006602 under the retained input fixture. It requires a
fresh actual result and current price and endpoint checks.

The native K3 request shaper sends 8,192 output tokens for the truncation
control's 16-token request. A controlled interruption also demonstrates a
separate partial-record failure on an ungraded row. Neither observation
identifies the first paid exception. Correct the corpus runner before a
retry. Exercise truncation through the real request and response adapters
with a deterministic transport and a separate disposable accounting
profile. This ungraded guard adds no synthetic spend or scores to the paid
corpus. The actual corpus, semantic audit and canary keep their native paid
transport. Confirm test-case independence before scheduling large native
intent bounds earlier within their existing automatic and interactive
groups. Preserve the USD 2 per-measure ceiling and every nested reservation.
Retain a safe first-case identifier, failure category and accounting status
on partial exits. Incomplete results cannot qualify. Exercise the
interruptions and the actual K3-shaped path offline before the new gate.

The operator authorizes a few additional euros for recovery within the
existing EUR 40 total. Reuse the native ledger before increasing exposure.
The original estimate for 16 outstanding memory arms is USD 3.692513
empirical and USD 5.544325 projected. The initial USD 3.25 extension estimate
covers that projection and the first identified CHAT candidate only. The
direct CHAT section below defines the governing limit. Bind any increase to
the reviewed R5 publisher, one serialized December dispatch, the current
protected ledger head and aggregate USD 36 working ceiling. Keep the
normal scheduled cap and every other route's original allocation. A higher
cost or an unqualified replacement still refuses publication. Re-review
the recovery scope and exact implementation before paid work.

Keep the allowance on a reviewed manual-only publisher ref. Bind its date
and expected protected ledger head before enabling any paid work. A branch
advance after the first checkpoint prevents a second extended dispatch.
Read remaining route amounts under their actual approved caps. Derive
total counted spend and unused aggregate allowance independently of the
sum of route caps. Verify the balance reader below and above the normal
USD 10 limit against unchanged earlier ledger rows, including a simulated
subsequent canary admission. Preserve the USD 36 aggregate brake for it
and every later dispatch. Neither route accounting nor protected results
may be reset to admit the extension.

**Direct CHAT qualification.** The offline publisher replay from
`a966ba14` uses all six authentic CHAT checkpoints. Even with passing
memory and a simulated eligible Economy replacement, the old selection
path refuses the missing direct Balanced ranking. Opus 5.5 projects above
the USD 2 per-measure ceiling. Three enrolled Economy direct policies use
the default CHAT cell, so losing that cell also invalidates the package.

The read-only publisher probe `47391427753` confirms that the current
OpenRouter benchmark API returns verified airline accuracy
`0.7422223333333333` for `anthropic/claude-sonnet-5-20260630`. The current
catalogue and endpoints still screen this exact model. Its Artificial
Analysis intelligence record is missing from the current feed. The three
published memory incumbents hold the same prior exact intelligence
observation, dated October 2, with a bound direct route and qualifying
results. The official OpenRouter export independently confirms the
same airline value. See `job6/manual-47381146057/current-sonnet-raw.json`
and the export manifest.

Extend the publisher's existing exact-release direct coverage for the
required CHAT replacement. Use a protected prior intelligence observation
only for the missing common eligibility input on the same canonical model
and direct endpoint. The ranking score must be the current observed airline
value, never the older intelligence score. Bind both observations in a
protected receipt beside the existing schema 1 `cells` map. The CHAT
receipt retains the exact historical intelligence record after the memory
incumbents change. Earlier publisher code must still read the ledger,
checkpoints and existing direct coverage records. Verify
the actual `measurement_provenance.verify` path used by package assembly
and a separate subsequent publisher run against the stored CHAT proof.
Keep this admission scoped to the direct CHAT cell. A present contradictory
observation, a changed slug or route, missing current airline score,
over-ceiling price, incomplete result or failing current CHAT score refuses
the candidate. Preserve all unrelated rankings, native scoring and per-arm
USD 2 gate. An 11/11 current reference retains its existing score floor.
Exercise the missing-score failure, exact eligibility, disagreement,
successful full observation, failed result and next publication offline
using the authentic six paid checkpoints before any dispatch.

The native additional Sonnet 5 CHAT projection is USD 1.084004. The
observed replay also schedules Ling before GLM, adding USD 0.131622.
The first recovery dispatch has an approved maximum of USD 4.25 above
the normal USD 10 cap, inside the existing EUR 40 total. That dispatch
uses USD 4.10 of additional allowance and consumes its one-use binding.
Re-run the offline scheduling against the actual protected head before
selecting the smallest allowance that admits the revised projection, with
fresh review of the updated allowance and binding. Retain the single manual
use, exact ledger head and aggregate USD 36 ceiling. Fail publication if
either required CHAT route remains unqualified.

The corpus repair is reviewed on `4b0f72f7` and `78bb892f`. It isolates the
truncation control from paid accounting, records partial failure categories
and charges the admitted cap if the journal is ambiguous. The corrected
K3-shaped child completes 10/6/13 cases under controlled transport. The
exact-source qualification recovery is approved on `c4875d7e`, including
the direct CHAT implementation from `821e2f98`. A valid single benchmark
update changes the ranking evidence while preserving the original measured
bytes and case receipts. The latest projected replay using protected head
`a966ba14` completes publication at a simulated USD 7.470611. A failing
direct result keeps the old table. Independent package provenance verifies
the replay's measurement history. Evidence:
`job6/manual-47381146057/direct-chat-rehearsal/` and
`job6/manual-47381146057/direct-chat-implementation/`.

The one-use workflow `18a1a422` ran as `47395235501` on the separate
reviewed manual ref. Its monthly cap for that dispatch was USD 14.10. The
lead's pre-dispatch read allowed a maximum of USD 7.510505 within the
working aggregate ceiling. It retained the existing EUR 40 authorization
and all other route allocations. Build R5 only after the current protected
publication and case evidence pass. Before each subsequent paid phase pass
the whole prospective bound to `balance.py --active --maximum-usd`.

**Timed-out reference recovery.** Run `47395235501` stops the K3 corpus
child at its own 20-minute limit. Four automatic case loops finish before
`unrelated_same_name_people` opens. The runner retains no case grades
from those loops. It accounts for USD 0.559101 settled and USD 0.877876
in the open intent. One separate smoke costs USD 0.000844. Protected head
`ab67de2f` counts USD 8.027316 for December, and retains the six prior
CHAT results and the three K3 stop entries. The published resources and
their 12/16 current role identities remain unchanged. The retained stop
does not identify a provider-side cause. Originals:
`job6/after-recovery-47395235501.json` and
`job6/manual-47381146057/recovery-live-report/`.

The measured time limit is now the demonstrated failure boundary. Extend
the existing stop evidence to bind the effective child time limit. Its
existing default and historical reader still retain a 20-minute corpus
stop under unchanged conditions. Allow only a larger independently
reviewed actual time envelope to admit another attempt for otherwise
identical inputs. Preserve the earlier stop and every ledger row and
liability. A normal scheduled run keeps its current limits. On a
reviewed manual deployment ref only, use a 45-minute envelope for the
exact K3 corpus reference. Apply it in both the deadline check and the
child subprocess. The overall 90-minute job deadline and native USD 2
maximum per measurement remain. Retain safe graded case counts and
accounting as cases complete, so a later interruption identifies its
actual progress without publishing an incomplete qualification. Exercise
the timeout, legacy stop, same or smaller envelope, larger envelope,
remaining job deadline and completed-result replay offline.

The first manual allowance has been consumed and must stay bound to its
original head. For this measured-time correction only, review a separate
one-use R5 reference recovery at the new protected head. Cap the campaign
at USD 15.55 for December, USD 1.45 above the previous manual limit.
This amount includes all earlier use and uncertain holds. At USD
8.027316 already counted, USD 7.522684 remains. The preceding full native
projection of USD 7.470611 fits within that amount. Rehearse the publisher
from `ab67de2f` with its exact retained stops and checkpoints before
dispatch. Exercise the 45-minute child reservation under the 90-minute job
deadline with the exact current protected input. The cost projection
establishes affordability under the cap, while actual provider duration
and completion remain unverified. Check the current accounting and
aggregate ceiling at launch.
No new amount is authorized merely because this revised run is incomplete.
Require independent review of the revised execution and actual source
before any further paid dispatch or publication.

Source `3742d7c2` and manual workflow `51acffcc` pass the time recovery
review. The protected replay from `ab67de2f` retains all six CHAT
checkpoints and the previous liabilities. Its projected case publishes
at USD 7.470611 simulated spend. Under a clock that reaches the job
deadline, the publisher refuses publication and retains its checkpoints.
The live pre-dispatch read allowed a maximum of USD 7.522684. The
one-use workflow ran as `47401329736` and consumed that dispatch binding.
Originals: `job6/manual-47381146057/time-envelope-rehearsal/`,
`time-paid-gate-review.md` and `time-before-paid.json` in the same
job evidence directory.

**45-minute attempt outcome.** Run `47401329736` reaches the child time
limit after grading all ten primary K3 cases, nine of them passing. It
does not reach the 90-minute job deadline and produces no native corpus
record. The aggregate grades do not identify the non-passing case, its
severity or its effect on each role. The exact native reservation on
both protected snapshots matches the open bound only for the fifth
source-fidelity control, `supported_update`. The first four of six
source-fidelity intents settled, but their judgments are unavailable.
The sixth control, the canary and the refusals had not started. The
reconstruction does not show whether the open request reached the
provider or why it remained unsettled. The workflow retains no native
corpus evidence beyond the aggregate report, and no protected checkpoint
carries the native rows. The existing record-only path cannot recover
rows that were not saved.
Protected head `71b0d310` changes
only the ledger and result checkpoints. The published table and model
resources are byte-identical to `ab67de2f`; twelve of sixteen role
identities remain current. K3 accounts for USD 1.146468 settled and
USD 0.162552 at the open-intent bound. The separate smoke settled
USD 0.000068. This raises December CI accounted use to USD 9.336404,
leaving USD 0.663596 under the normal monthly cap. The total across routes
is USD 11.046195 spent or held, with USD 24.953805 remaining under the
aggregate working ceiling. The USD 6.213596 reported under the consumed
one-use cap is not available for a new dispatch. Originals:
`job6/after-time-47401329736.json`,
`job6/manual-47381146057/time-live-report/`,
`job6/manual-47381146057/time-open-intent-reconstruction.json` and
`balances/*-after-time-47401329736.json`.

Keep the current protected publication and R4 canary. Do not equate
the aggregate grades with a completed qualification or retry the same
whole corpus on that evidence. The next recovery gate needs native,
case-bound evidence that survives a child interruption, distinguishes
failed grades from missing controls, and retains earlier spend. Keep
the scoring, source-fidelity and publication requirements unchanged.
R5 installation, live acceptance, both ordinary clones, canary, rollout
and rollback are still open. Keep historical repair out of this window.

**Case checkpoint and resume gate.** Main is still `bfd55f79`. Protected
head `fe732b0a` retains the publication at `71b0d310`; its intervening
scheduled smoke settled USD 0.000040. The observed 45-minute run lost its
native rows. No implementation can recover them from aggregate grades.

Extend the existing native corpus runner, intent journal and record writer.
Checkpoint the full graded primary row and each independent source-fidelity
judgment immediately, then each canary/refusal result. Use durable writes in
the private measurement work directory. Bind checkpoints to the exact arm,
provider, run mode, synthetic profile, selected cases, effective corpus and
request inputs, grader and runtime/snapshot identities. Reopen the original
disposable profile and seeded target map, never create a fresh ledger to
resume it. Validate the checkpoint rows against their settled intents,
including charge, call count, case and source-audit request identity. Reject
duplicate, malformed, incompatible and orphaned evidence before dispatch.
Restore valid failing and passing grades alike. Missing evidence is not a
passing or failed grade. Do not retry an open or already charged case with
no valid result implicitly. Retain all historical spend, native holds and
intent bounds. A controlled stop between dispatches may resume the next
unstarted unit; an interrupted in-flight unit remains a separate explicit
recovery decision after assessment of its liability and fixture state.

The lead owns publisher integration, accounting and all live dispatch. First
prove the native child boundary offline with an actual terminated subprocess,
restart on its persisted inputs, no dispatch or charge for completed cases,
final current-case validation, and separate open-intent and malformed-input
controls. Preserve the ordinary dry, single-case and record-only paths.
Do not treat a partial journal as a publishable result or export the private
profile or key. Use those results to review the publisher's bounded resume
route and retained evidence before integration and live CI; keep the prior
table and R4 canary in place meanwhile. No time extension or spend is admitted
by this amendment. Any dispatch requires a new live ledger read, a bound for
the entire proof and a fresh review under the governing allocations.

The native runner gate approves `6c6d481d`. Two real child counterexamples
from `2508aa74` had accepted changed company-store settings and a changed
persisted extraction prompt. Both now refuse without dispatch. The hard
stop between audit controls retains ten primary rows and four audit
judgments. The resumed record has ten primary rows, six audit judgments and
four other controls backed by nineteen distinct intents. A completed replay
adds no intent or usage. A separate hard stop leaves `supported_update`
open; resume preserves its bound and issues no new intent. An independent
loopback-only stop also preserves the original native SQLite hold of USD
0.162552 and all prior usage. The 62 focused checks pass. The protected
publication freshness check is already red on `bfd55f79` while four role
inputs lack a current publication. Originals:
`job6/resume-offline.YQYSEE/`, `job6/resume-native-hold-6c6d481d/` and
`job6/resume-baseline.9cPkxk/`.

**Publisher continuation.** Reuse the native checkpoint inside the existing
publisher's single per-arm reservation and leased scratch directory. For the
exact K3 reference on a separately reviewed manual ref, run the primary cases
first, then reopen the same private profile and evidence in a fresh child to
run the remaining controls and final aggregation. The first child can use at
most 45 minutes. Both children together must fit inside an admitted
80-minute measurement envelope and the publisher's 90-minute deadline. Keep
K3's normal 20-minute limit and the one-child path for ordinary scheduling.
Only a clean completed primary phase or its measured time stop may enter the
second child, with the time actually remaining. The resumed runner must
refuse before dispatch when a prior intent is open or any already charged
case lacks evidence. Keep the existing accounting fallback and settle once
from the cumulative journal, not once per child. A child failure supplies no
qualification. Close and remove the disposable key file at the outer boundary.

Extend the protected publisher's safe run report with allow-listed case and
control identities, observed severity or outcome, input and receipt bindings,
and the exact recorded accounting. Publish no raw response, host path,
profile, capability or key. Safe partial diagnostics are not replayable
qualification results. The existing protected checkpoints continue to carry
only complete arms and the last qualified table stays in force until all
roles pass. Exercise both phase commands with real controlled children behind
one reservation, timeout/leftover deadline, input mismatch, negative canary,
open intent and replay from the current protected head. Do not retry an open
unit or rerun the previous 45-minute single-child workflow. The manual
workflow and any exception to the normal monthly cap require a specific
remaining-work projection, fresh review and a new one-use head binding.

The independent publisher milestone approves `0b6eb0bb`. The original
publisher timeout reproduced a false mismatch during normal preparation
teardown after a settled automatic case. The completed case now reopens
under the same reservation after the actual publisher timeout and SIGINT.
The final record uses nineteen distinct settled intents for the twenty
expected units. The pre-timeout case occurs exactly once. Originals:
`job6/publisher-timeout-review-0b6eb0bb/`. The exact candidate passes all 44
focused publisher, workflow and native process tests in
`job6/publisher-phases-offline.Titx4O/`.

The recorded-input projection on `fe732b0a` with the old 45-minute envelope
admits no corpus retry. With an 80-minute envelope it completes a simulated
publication across 16 outstanding corpus arms, three additional CHAT
measurements and two smokes at USD 7.480611, reserving at most USD 7.713556.
Publication provenance matches the simulated native
rankings. A simulated 77-minute reference leaves completed arm evidence but
does not publish an incomplete table. Originals:
`job6/publisher-resume-rehearsal.pUqeOQ/` and
`job6/publisher-resume-rehearsal.Mtmvhf/`. These are transport-free projections
on the preserved input fixture, not a current provider quote or published
qualification.

For the staged K3 route, prepare a manual-only ref bound to `fe732b0a` and
the reviewed date. Allow a zero-dispatch metadata read first. Before the
paid mode, reconcile the fresh source snapshot, protected head, observed
active monetary controls and the maximum for the full remaining proof.
The projected one-use December cap is USD 17.05, USD 1.50 above the consumed
December 4 exception. That yields at most USD 7.713556 of new admitted
exposure at this head before any further usage; preserve the USD 36 working
ceiling under the EUR 40 authorization and the existing limits of every
other route. No additional authorization is inferred from a failed run.
If the exact fresh projection cannot fit or another run advances the head,
do not dispatch against this binding. A separate exact-source review must
approve the actual manual config, balance read and paid gate. Only the lead
triggers the paid workflow.

The zero-inference CHAT metadata reread `47677576106` confirms the current
screened Sonnet 5 model, its airline benchmark, and the current K3, Ling and
GLM prices. It does not replace the exact full-publisher projection.
Original: `job6/current-chat-metadata-47677576106.json`.

The first manual preview could treat missing corpus hashes as current when
a different checkout supplied the test readers. The live preview happened
to load the correct readers, but the reproduced false green blocks that
source. Manual revision `d85170e4` binds both reader and engine origins,
requires all four exact current release identities, and refuses a projection
that omits the single phased K3 reference. The wrong-reader control refuses
without projection or inference. The exact live preview `47678363168`
projects 19 measurements at USD 7.480616 and retains peak USD 7.713556.
The fresh active ledger read counts USD 11.302266; full exposure including
the proposed window is at most USD 19.015822 within the USD 36 working
ceiling. The separate paid gate approves only the exact ref, date and
`fe732b0a` binding. The lead dispatched paid run `47678584887`. It is not a
qualification result. Recover its settled ledger, case outcomes, protected
head and provenance before starting the installed acceptance. Originals:
`job6/phased-window.gs5Ocb/` and `balances/*-r5-phased-before-paid.json`.

Run `47678584887` has a complete native K3 reference at `f106a6fe`. Its
three current role checkpoints pass with 9/10 mnemonic, 6/6 extraction
and 13/13 merge judgments, no critical flag and no partial case sets.
The native measurement settled USD 0.871201 before the subsequent
comparisons. These checkpoints are not a table publication.
Originals: `job6/phased-window.gs5Ocb/k3-protected-f106a6fe-{results,ledger}.json`.

**Paid window outcome.** Run `47678584887` completes all 19 measurements
without a deadline stop. Protected `6282dea4` retains 51 complete role
checkpoints for the 16 corpus arms and three CHAT arms. The separate safe
case artifact identifies the new K3 non-passing case as
`customer_price_correction`, noncritical. In this run the fifth source
audit, `supported_update`, passes. Neither fact identifies a missing result
in the old run `47401329736`. All four published assets remain byte-identical
to `fe732b0a`, and every earlier ledger row is preserved.

GLM 5.3 qualifies OpenRouter CHAT with 11/11. Sonnet 5 scores 10/11 with
mechanical bars met and no critical issue. That exact result does not
qualify direct CHAT against the unchanged 11/11 K3 floor. Sonnet 5.5's
retained exact CHAT result also scores 10/11. Opus 5.5 is above the Economy
price ceiling and its USD 2.17 projection exceeds the USD 2 arm limit.
The current eligible direct catalogue contains no other Economy candidate.
Haiku is excluded by the unchanged Anthropic family rule. The workflow
retains case details for the native corpus, not the differing CHAT case for
either Sonnet result. Their aggregate judgments are not a case diagnosis.
The `economy` and `balanced` direct CHAT cells remain the publication
blockers. Do not retry the already scored arms or change their gates.

This window settles USD 4.162088, bringing December CI accounted use to
USD 13.498532 and aggregate use or holds to USD 15.464354. The head-bound
exception is consumed; USD 3.551468 under its former temporary cap is not
available for another dispatch. Keep the 51 new checkpoints and all old
accounting. The post-window reader `balance-post-phased.py` records zero
ordinary CI headroom, preserves the USD 3.498532 ordinary-cap overage in
the aggregate and refuses another extended dispatch. The observed three
R4 and four dev16 processes remain in place. The next gate needs a genuinely
eligible direct candidate with new qualifying evidence under the unchanged caps, or a demonstrated
assessment defect that justifies changed inputs. R5 package assembly,
installed memory, both ordinary clones, canary, final rollout, rollback
and historical maintenance remain open. R4 stays in service.
Originals: `job6/phased-window.gs5Ocb/paid-47678584887/` and
`balances/*-r5-phased-settled.json`, the corrected ordinary ledger
`balances/*-r5-post-phased-normal-ledger.json` and the read-only
`rollout-r5/observation-1796582611976719249.json`.

**Live read-only recheck.** The active balance read at `fe732b0a` counts
USD 11.302266 spent or held across all routes, with CI December use of
USD 9.336444 and ordinary CI headroom of USD 0.663556. The balance reader's
USD 15.55 display includes the consumed manual exception and does not
authorize it again. The selected business has zero credits and native
preflight refuses before paid work. Apple read-only history run `47675905216`
reports agreement-required HTTP 403. No notarization upload occurred. The
host continues to run three R4 and four dev16 processes. Originals:
`balances/*-resume-r5-readonly.json`, `closure/r5-credit-read-20261206T165438Z.json`,
`desktop/staging-r5/apple-history-47675905216.log` and
`rollout-r5/observation-1796576257360731221.json`.

Historical DeepSeek, reservation pricing and next-publication test inputs are
bound in `f01b2399` and `f65f1131`. Full results:
`/tmp/mrcall-ai-kit/mq-dec-fullcapture/final-314681c5/summary.json`.

### Prevent blind entity creation when the merge health check fails

The installed r3 worker processed two controlled emails about one person.
With a healthy merge check it retained one ID and two source links. With an
unhealthy check it disabled both identity lookup and search, accepted a second
CREATE and advanced the source checkpoint. The same pinned company fact was
updated correctly in both runs. The r3 regression expected the duplicate. This establishes a separate failure path;
the captured historical run had a healthy check.
`/tmp/mrcall-ai-kit/mq-dec-unhealthycause/{trace.md,healthy.log,unhealthy.log}`.

The M2 reviewer approved `a6058f9f` after reproducing the concurrent
ambiguity in `13a4222a`. Ingestion retains the extraction manifest and defers
comparison-dependent children. An exact fact correction checks identity,
version, eligibility and uniqueness again under the write lock, including
when recording a terminal decision. Repeated attempts while the target
remains ambiguous add no decision or charge. Both mixed-source orders and
two companies recover their unfinished children. The focused run passed 176
tests. A separate 23-process rehearsal covers competing writes, changed
eligibility and old-reader visibility. The canary still requires installed
evidence with real inference. Originals in
`/tmp/mrcall-ai-kit/mq-dec-{healthgate,healthfix,packager4-race}/` and
`closure/lead-uniqueness.log`.

### Durable space for cold backups

The root extension and its independent rollback reserve are active as recorded
above. Each drained window checks free space, cold-backs up every affected
SQLite file and verifies the reopened digest, integrity and preserved rows.
Existing gzip and full/delta recovery checks cover an altered or absent base,
interruption and exhausted space. Sync and publish a base before its dependent
patches and publish the window receipt last. Keep separate headroom for
reconstruction and running services throughout rollback and deployment.

## M1 - Reproduce and establish the actual failure boundaries

1. Orient personally, pull the intended line with `git pull --ff-only`, and use
   a clean isolated worktree if needed. Bind source, installed modules, profile,
   company-store identity, current model/provider and actual spending controls.
   Reuse the December3 evidence only after checking relevant inputs.
2. Trace the normal client command through the semantic writer and its journal
   to blob/version/identifier/source storage and normal retrieval. Identify which
   store each representation occupies without printing the capability key.
3. Investigate the actual HTTP429 using original provider/native evidence and
   failure propagation. Distinguish rate/capacity, key allowance, wallet and
   request-policy causes. Preserve the existing failure and reservation; do not
   reset accounting, substitute a model or repeat inference to manufacture a pass.
   Identify an evidence-based repair and assess actual refusal/uncertainty semantics.
4. Create controlled source-grounded cases for the observed failure classes:
   duplicate CREATE, stale correction, repeated history, truncated/empty content,
   mistaken identity and source-envelope contamination. Include homonyms, shared
   contact endpoints, separate companies, numeric corrections and negation.
5. Run relevant existing tests and retain baseline failures. Produce RED cases
   for demonstrated product defects. Explicitly record causes still unproved;
   choose the smallest further check that resolves each, rather than guessing.

M1 review establishes causal evidence and the concrete repair scope before
dependent implementation. Existing primary paths and durable contracts remain
the basis; avoid a parallel memory store, company-specific filter or new writer.

## M2 - Repair the generic mechanism and verify it

1. Extend existing extraction/candidate/decision/validator/commit/consolidation
   code as justified by M1. Preserve one transactional writer, source provenance,
   CAS/version history, identity evidence and company/private-rule boundaries.
2. Fix error propagation at the actual producer and consumer. Native CLI exit,
   RPC/tool outcome, journal state and persisted effects must agree. Distinguish
   proven no-work refusal from uncertain charge; retain genuine liabilities.
3. Run focused semantic tests on real disposable stores and actual client/SDK
   adapters with controlled transport. Check each resulting blob ID/content,
   namespace, version, identifier/source links, operation state and allowance.
   Independently replay the same supported operation identity. Compare the returned
   receipt, committed IDs, versions, history and ledger before and after replay.
4. Verify the same behavior on independent synthetic companies and contacts.
   Inspect changed source and normal retrieval after correction. Use targeted
   package/native import checks when the repair changes packaged behavior.

M2 integration review must approve the actual generic repair and regressions.
Mocked decisions alone cannot close acceptance of the real model's behavior.

## M3 - Prove actual writes, corrections and rereads

1. Verify current live source and isolate clearly labelled synthetic test data
   through the normal authenticated client. Preserve unrelated production data,
   stored controls and actual consumers. Keep real customer facts out of probes.
2. Record pre-state and the operation request before dispatch. Reuse the December test entity for the first correction. On the integrated release, create one test
   entity, then verify its committed receipt and actual destination independently.
   Use normal client readback and read-only physical-store inspection together.
3. Correct it through the normal path; verify the same blob ID, changed current
   value and retained previous version. Repeat the unchanged observation and
   check entity count and history for duplication. Reopen a client and reread.
4. Exercise identity and source-fidelity cases with the real model, within the
   operator's applicable limit. Verify authorized sharing and negative isolation
   using appropriate independent fixtures. Keep fixture transport results
   separate from actual native/provider outcomes.
5. Compare complete pre/post manifests for unrelated rows and control state.
   Remove only test-created data through supported product paths when suitable;
   retain operation/audit evidence and every uncertain charge. Report any retained
   diagnostic object explicitly. Failure remains failure, with its exact cause.

M3 review requires actual write/correction/retrieval evidence. A failed initial
write leaves correction and persistence acceptance unmet, even if unit tests pass.

## M4 - Integrate M10 and accept the installed release

- Compare current main, actual loaded packages and the reviewed M10 inputs by
  component. Reuse verified measurements where prompt, request and case hashes
  match. Identify installed, missing and superseded fixes, including context
  admission on large search results and accounting for definitive refusals.
  Preserve current mailbox, assignment, MCP, finance, voice, privacy, model
  overrides and preparation controls on both target profiles.
- Verify all role/preset selections, packaging of the model JSON, snapshot
  freshness, protected publication and a successful CI refresh. Check current
  billing-server capabilities, generation receipts and interrupted-charge
  recovery. Verify compatibility with released clients before the Desktop
  rollout. Record current outcomes for the original HB acceptance criteria,
  including direct Anthropic and business-funded credits on their real routes.
- Reconcile the original USD 5 acceptance ledger before dispatch: production
  USD 2, Mario USD 2, direct USD 0.50, credits USD 0.50. Count prior spend
  and uncertain liabilities against their own allocations. Preserve the
  separate daily-job, headless and classifier controls.
- Verify both ordinary clone effects on the installed candidate. Café Production
  must create one draft and send zero messages. MrCall Support must send one
  message to the controlled recipient and create no draft for that primary source.
  Preserve both held sources and their existing drafts. Verify delivery and
  confirm replay produces no duplicate effect or charge.
  Grade 20 independent authenticated company answers: five original cases,
  twice on each of production and Mario. Check current source revisions for
  production method, filing versus grant and disputed dates, certification,
  and current versus historical offers; include the original October 4 thread.
  Record incorrect answers, uncertainty, source access failures and truncation.
- Obtain a fresh composition review against the actual installed runtime before
  the reversible canary. The canary supplies installed evidence for final review.
  Promote to definitive deployment only after final approval, then verify every target.
- Verify staged package contents, actual imports, protected backups, writer
  drain, per-profile canary and rollback to the current accepted package and
  controls. Deliver the reviewed candidate through the normal release path.
  Check the running artifact and repeat the native read/write and source-based
  acceptance on the installed version. Record the final release, restoration
  and remaining liabilities. Track cross-repo dependencies here until resolved.

## Legacy data, closure and delivery

After the mechanism passes, assess old data separately. Candidate duplicate
groups require semantic/source validation; shared email or phone alone is not
merge authority. Repair or quarantine malformed data with recoverable evidence.
Publish before/after counts and sampled source checks, not a blanket clean claim.

For the eleven identified entity fragments, bind exact IDs, versions, content
digests and source associations to the private disposition. Rehearse on an
isolated copy using the existing retaining maintenance deletion in one
transaction and one mutation notification. Keep a sealed recoverable archive
of each complete row, every affected dependent row, existing versions and
their original owners. Prove targeted restoration, including links, native
retrieval and subsequent unrelated writes. A concurrent change or a missing
association invalidates the batch. Check incoming task and alias references
across all sharing profiles. Retain any fragment that a surviving reference
needs. Leave the live corpus intact until the
installed prevention proof passes. Use a drained writer window, durable
backups and whole-store row comparison for any approved live application.

For the six independently matched person records, bind their seven original
source links and verify the source-based disposition privately. Rehearse the
normal revision-pinned pair writer and any source-grounded correction on an
isolated copy, including the outer health, sink, restriction, evidence and
settled-pair checks and bounded admission. Prove a targeted undo of each
merge and of the complete chain, restoring all six IDs, original versions,
seven link placements with their owners, identifiers, aliases and affected
private task references. Preserve subsequent unrelated writes, authentic
operation histories and charges. In production, meter each authorized invocation individually
inside the existing allocation and preserve its receipt. Check the surviving
ID, donor aliases, versions, dates, status and link owners. Keep remaining rows
pending if the normal writer or original sources cannot support a safe change.
Leave the other twenty indexed cards and the shared-sender group untouched.

Reconcile affected docs, preserve history, run mechanical/doc-critic/shape checks,
obtain separate final review and deliver the tested product through its normal
release path. Retain source/artifact/installed bindings, native receipts,
spend/holds, remaining limitations and test-data cleanup evidence. Rollback uses
verified version/control restoration; never discard uncertain liabilities or
replace a company corpus to hide failures. The operator’s explicit EUR 40 ceiling governs all probes.

</details>
