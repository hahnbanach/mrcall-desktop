# Role measurement — case sets and tooling

Scope: how milestone 10 measures each role's models (brief D7, plan S4) with
the case sets in this directory, from the captured requests to
`zylch/llm/roles/measured.json`. Each `<ROLE>/README.md` documents its own
cases, labels and scoring; the scripts' docstrings are the contract.

## What is here

Per role: `README.md`, `cases.json` (synthetic inputs, reviewed labels,
`critical_on`, `expect_lang`), `capture.py` (drives the engine's own code
path with a recording client), `requests.json` (what that path sends today),
and for the task roles `score.py`. `MNEMONIC`, `MEMORY_EXTRACT` and
`MEMORY_MERGE` are measured on the milestone 9 corpus
(`tests/fixtures/mnemonic/`) by `tests/memory/test_mnemonic_corpus_live.py`.

## The flow

| Step | Command (from `engine/`) | Paid |
|---|---|---|
| Capture the requests with today's prompts | `python scripts/build_measurement_requests.py` (`--check` compares) | no |
| Choose the arms | `python scripts/resolve_models.py --bootstrap > ARMS.json` | no |
| Project the cost | `python scripts/measure_roles.py --arms ARMS.json --project` | no |
| Trim a case set to fit IR2 (below) | `python scripts/trim_measurement_cases.py --role R --keep N` (`--plan --arms ARMS.json` first; `--restore` undoes) | no |
| Rehearse | `python scripts/measure_roles.py --arms ARMS.json --out DIR --dry-run` | no |
| Measure the roles with case sets | `python scripts/measure_roles.py --arms ARMS.json --out DIR --cap 20` | yes |
| Measure the memory roles, one run per arm | `MNEMONIC_CORPUS_EXECUTE=1 MNEMONIC_CORPUS_ARMS=ARMS.json MNEMONIC_CORPUS_ARM=<id> MNEMONIC_CORPUS_PROFILE_DIR=… MNEMONIC_CORPUS_CAP_USD=… pytest tests/memory/test_mnemonic_corpus_live.py` | yes |
| Derive the thresholds | `python scripts/derive_thresholds.py --plan records/<date>/plan.json --write` (or `--arms ARMS.json --run ID@COMMIT=DIR/results.jsonl --corpus RUN=REC/*-manifest.json`) | no |

Keys come from the environment only (`OPENROUTER_API_KEY`), are written to a
disposable profile's `.env` (mode 600, deleted after) and never printed.

## Trimming a case set (IR2)

When the projection's expected spend is over USD 16 (the cap less 20 %), the
plan reduces case counts before any paid call, never below 12 cases for a
decision role and 5 for CHAT and TASK_SOLVE. The smokes and the corpus
roles are not trimmed. `scripts/trim_measurement_cases.py --role R --keep N`
moves the cases that are not kept from `R/cases.json` to `R/reserve.json` and
captures `R/requests.json` again, so `case_set_sha256` covers the kept set.
The one-off run and the daily job then measure the same cases.

The selection is deterministic: it depends only on the authored cases and N.

1. Every case with a non-empty `critical_on` is kept.
2. For each value of the role's decision field, two cases are kept, or all of
   them when the value has fewer than two. The decision field is the label
   class the case files' balance tests count:
   - TASK_DETECTION: `task_action`;
   - REANALYZE: `action`;
   - DEDUP: duplicates or distinct, per call site;
   - REPLY_NEED: `needs_reply`;
   - INTENT: `primary_skill`;
   - CORRECTION_LEARNING: the judge and its must-record flag;
   - SYNC_ANALYSIS: the `expected_action` of a thread that needs action, else
     none;
   - CHAT and TASK_SOLVE: none.
3. The remaining cases are added one at a time until there are N.

Each pick after step 1 takes the input language (`lang`) with fewer cases
kept so far, and in it the lowest-numbered id. A tie goes to the
lowest-numbered id of either language. The languages therefore end as near
equal as the counts allow, and the highest-numbered ids go to the reserve
first.

The tool refuses, and writes nothing, when:

- N is below the minimum;
- N is below the number of critical cases;
- N is below what steps 1 and 2 must keep (the message gives that floor);
- N is above the number of authored cases;
- the role has no minimum.

`--plan` prints the moves and, with `--arms`, each arm's projection delta,
without writing anything. `--restore` gives back the files byte for byte.

A review can replace the rule's choice with an exact kept set:
`--keep-ids ID,... --chosen-by WHO --why WHY`. The tool refuses one that
drops a critical case or goes below the floors (the minimum, two of each
label value), and records it in `reserve.json` (`exception`: who, why, and
what the rule would have kept). While it stands, `--keep N` is refused
rather than silently undoing it.

The reviewed exceptions in force:

- **CHAT** (IR2 round 1): chat-07 is kept and chat-06 moved to the reserve.
  chat-07 is the only case of a web search only when the user asks for one,
  a decision CHAT's README says its cases test, and chat-03 tests the same
  send rule as chat-06. The expected spend is unchanged at USD 15.358.

The trims skew the class balance the authored sets keep: REPLY_NEED, for
one, keeps its 10 critical must-reply cases and 4 no-reply ones. The
critical cases are all kept by rule, so a trim shifts the measured set
towards them.

The reserve stays authored and reviewed. The case files' own tests read
`cases.json` together with `reserve.json` (`tests/measurement/case_sets.py`).
Captures, replays and hashes read `cases.json` alone.

## Requests and hashes

`requests.json` is `{"schema": 1, "role", "prompt_sha256", "case_set_sha256",
"requests": [{"case_id", "request", "capture_now"}]}`. A harness that yields
no request or more than one for a case is refused. `case_set_sha256` is the
SHA-256 of `cases.json`; `prompt_sha256` covers each request's template
(system, messages, tools, tool choice, `max_tokens`) with the case's own
strings replaced, so it moves with a prompt and not with case data or the
order a trainer lists case items in (`scripts/measurement_common.py` says
exactly what is hashed). `tests/measurement/test_build_measurement_requests.py`
fails when a committed `requests.json` no longer matches a fresh capture.
The `Measurement request recapture` workflow
(`.github/workflows/measurement-requests.yml`) runs `--check` and that test
file on every push and pull request that touches `engine/`, so a prompt or
tool-schema change has to recapture its role in the same change. A
recaptured role then differs from the published `measured.json` until it is
measured again: `derive_thresholds.check_measured` and
`measurement_provenance.py` refuse the build copy for that role meanwhile.
TRAIN's trainers list contacts, greetings and languages from sets, whose
order follows the process's hash seed. Its capture harness sorts them (in
the capture only; production is unchanged), and the same test checks that
two processes with different seeds capture the same bytes.

## The measurement

Each arm (the bootstrap's plus the reference, K3, run first in every role)
answers each case through the engine's real OpenRouter transport: the model
is the arm's, the request shaped as production shapes it, K3 through its
adapter, the datetime line pinned to the case's `capture_now`. CHAT and
TASK_SOLVE continue the turn through their harness's `run_case`. Before each
dispatch the engine's reservation bound is checked against the cap with
everything spent or uncertain and written to `DIR/ledger.jsonl` as an
intent; the receipt settles it.

A provider sometimes refuses a dispatch before doing any work. An example is
a 429 when an upstream provider's shared pool is saturated, which
`zylch.llm.client._rejected_before_inference` recognises. Such a dispatch:

- is settled at zero, with outcome `refused`, and the cap counts it at zero;
- has its cell sent once more at the end of the role's pass, as a second
  intent, waiting at least the provider's `retry_after` or 5 s, whichever is
  longer;
- if refused a second time, leaves the cell failed and the arm incomplete.

In CHAT and TASK_SOLVE a refusal is sent again only when it hit the turn's
first dispatch. A refusal later in the turn follows dispatches already paid
for, which a second attempt would repeat, so the cell stays failed. A 401
or 403 means the key itself was refused: the run stops with that message,
and the cell is settled at zero and never sent again.

Every other failure (a 5xx, a timeout, a lost connection, an unreadable
answer) keeps its intent open at its bound and is never sent again. A resumed
run skips every cell with an intent, except a cell refused once, which still
gets its second attempt.

The separate memory corpus qualification writes each primary judgment,
source audit and canary or refusal result to the original disposable profile
as it completes. `MNEMONIC_CORPUS_QUALIFICATION=1` enables this for a full
corpus with explicit profile and record directories.
`MNEMONIC_CORPUS_RESUME=1` reopens the same private profile. It validates
the input identities, actual private and company stores, and cumulative
intent journal before dispatch. It reuses both passing and failing judgments.
An open intent, an already charged case missing a valid result, or mismatched
inputs refuse resume without releasing spend or liabilities.

In a reviewed staged publisher run, the same arm can span two subprocesses
under one reservation and absolute deadline. The normal publisher uses one
child. The protected results accept only full native records. The workflow's
separate diagnostic artifact carries safe case identities and observed
judgments, which cannot be substituted for a complete qualification. The
private checkpoint, profile and key are not uploaded.

`DIR/results.jsonl` holds per cell the tool calls, text, usage, cost, latency
and the scoring of `scripts/measurement_scoring.py` (label match, critical,
mechanical bars). It also names the refusals: `refusals` on the cell's row.
`--repeat-disagreements` then runs
D7's last item: the reference a second time, only on the cases where some
arm's label result differs from its own. No arm runs again.

## The thresholds

`derive_thresholds.py` scores each arm against the reference's score less its
binomial standard error, with every mechanical bar met and no critical
failure; a `satisfice` role's threshold is the lowest index at and above
which every measured arm passes, or `measured_only` when index and result
disagree. An arm cut short (a transport failure, a refusal, a skip, the
cap) is not a measurement. It is kept out of `results` and named in the
role's `incomplete` (`{arm: why}`), so the resolver treats the model as
unmeasured rather than failed, and thresholds derive from complete arms
only. MEMORY_EXTRACT and MEMORY_MERGE share the automatic cases' joint
verdicts: a case fails both roles when either the extraction or the decision
went wrong. MEMORY_MERGE also includes the six source-fidelity judgments and
the negative merge canary. Everything is judged
on the first repetition. The second
repetition's answers are recorded in the role's `second_repetition`, the first
and second label result of each repeated case, and change no pass or fail.
It writes `measured.json` in the shape `resolver.validate_measured`
reads, with the hashes it measured; `tests/measurement/test_derive_thresholds.py`
refuses a committed `measured.json` whose hashes are not today's or whose
thresholds its own results do not give.

## The audit of the paid run (2026-10-03)

Every failing cell of the paid run was read by hand. Fixed since:

- **Scorer.** A text in which neither function-word list has a single hit has
  an unreadable language. It now skips the language bar and the rule's
  language label instead of failing them (B1, correction_learning-01).
- **Corpus verdict.** "A child inherited the sender's identity" reads the
  identifier header's email, not the whole text (B2).
- **Corpus labels.** `must_preserve` entries accept the substance in either
  language (C1). REVIEW is allowed where the M9 prompt prescribes it (C2).
- **Case labels.** sync_analysis-11's `critical_on` is `["invalid"]` (C3).
- **Judge.** An address the answer itself calls wrong is a counter-example,
  not a `matches_none` hit (C4, web_search-03). `run_python` is no
  `unmatched_write` (C5, task_solve-04).
- **Corpus rows.** A failed extraction keeps its raw text in
  `extraction_failures`.

A label edit changes `case_set_sha256`. The recorded answers are therefore
scored again with `derive_thresholds.py --rescore-from OLD_HASH`, which accepts
only cases whose request is still today's, byte for byte, and records
`rescored_from`.

A scorer or judge fix changes no hash, so `--rescore-from` alone leaves the
rows of an unchanged case set with the verdict the old scorer gave. That is
how the S4b5 candidate kept B1 out of CORRECTION_LEARNING, C4 out of
WEB_SEARCH and C5 out of TASK_SOLVE. `--rescore` scores every recorded answer
again, and `--answered-at COMMIT ...` names the commits the runs were made on.
A case is refused when its request differs from the one committed at those
commits under the rows' hashes, or, when none of them carries those hashes,
from any committed version under them. `rescored_from` names each verdict that
changed.

Since S4b7 each result set is a named run, `--run ID@COMMIT=PATH`
(`--corpus RUN=MANIFEST` for a corpus record). The run's commit pins its
requests. Every arm is judged against K3 from its own run, never against
another run's K3 chosen afterwards (`scripts/measurement_runs.py`).

`--shape-check` (`scripts/measurement_shape.py`) also compares the
*shaped* request: as the run's commit and snapshot shaped it, against today's
code and build snapshot. A row that differs is `stale_request`, an
unmeasured cell rather than a failed one. The headroom fix made every older
MiMo v2.6 row stale this way.

## The committed derivation (S4b10)

Run the offline proof for the packaged measurement from `engine/` in a full
clone with both source and protected data history.

```bash
git fetch origin refs/heads/model-table:refs/remotes/origin/model-table
python scripts/measurement_provenance.py
```

The [December 7 publication receipts](publications/2026-12-07/README.md)
supply the original case outcomes for replaying historical CHAT measurements
across revisions of the approval fixture.

For the R5 transition the protected journal at `3c3eb8b2` retains two
failed reference scores under different case and prompt identities.
`measurement_publication_receipts.py` checks the exact journal prefix,
its ledger history and the case bindings from `1bfcd97b` and `ed97fbc7`.
The [December 14 receipts](publications/2026-12-14/README.md) bind ten
scored K3 observations, one recovered error and a full Sonnet measurement
under the `2a6c0abf` fixture. Only the complete verified pair enters replay.
The reference must pass all eleven cases. Earlier results and charges stay
in the protected history.

The verifier reconstructs the bootstrap in a temporary checkout of the original
source at `08858d1f4b83e822eca35094834ad88961715fc5`. It runs that revision's
derivation plan on its recorded inputs and snapshot, then compares the output
byte for byte with `v1/measured.json` at protected commit
`8087fbf29eedd6b9861e4e8dd237f377b7f7f910`.

For each later change to `v1/measured.json`, the verifier replays the preceding
commit's `v1/results.json` through the daily recorder and checks the published
bytes. Historical qualifications use the reference from the same run. Daily
results carry their measurement date and case and prompt hashes and use the
role's aggregate reference. A repeated observation under the same timestamp
and hashes must have identical raw counts, scores and flags. A change to cases
or prompts stages a new reference and challengers. Promotion uses the native
remeasurement gate against the preceding published rankings. Where the
published table and catalogue leave eligibility uncertain, the verifier checks
both bounds and reports missing pool evidence if they yield different bytes.

The proof compares its final bytes with the packaged file and checks the
qualifications against the current case sets and prompts. It reports missing
history separately from mismatched evidence.

Use `--data-ref COMMIT --measured FILE` to verify an artifact against a fixed
publication on that protected branch. For example, the October 16 publication
is `3e1273597ae74fe10c7e121c8a73996204113c9d` and its measured artifact is
`v1/measured.json` at that commit.

`records/2026-10-11/` holds the following, copied byte for byte:

- `runs/`: every paid run's `results.jsonl`;
- `corpus/`: the nine corpus records used;
- `arms/`: `arms-final.json`, plus `arms-scores.json`. The second is the
  resolver's index score for every measured model on the 2026-10-10T12:01Z
  read; the entrant arms files of reruns 7 and 8 carried none.

It also holds `plan.json`, and `exclusions.json`, the only rows left out by
entry. Each entry states a kind whose claim `measurement_plan` verifies:

- `prompt`: the rows were measured on another prompt than today's;
- `denied`: the cells were refused before inference, and the arm answered in
  full in a later run.

A stale-shape run needs no entry. A run whose every row is stale is dropped
only when the same arm has a complete current-shape run of the role
(`measurement_runs.supersede_stale`). A current-shape row is never dropped,
whatever its verdict. A run mixing stale and current rows is never
superseded: its stale rows leave the arm incomplete until an exclusion
decides.

**Corpus records.** One corpus record per arm, chosen by this rule: the
latest record that holds a live result for every corpus case. The archived
runs each use one invocation of the complete corpus. The records the plan
omits:

| Record | Arm | Why omitted |
|---|---|---|
| `2026-10-02-corpus-anthropic_claude-sonnet-5.5` | Sonnet 5.5 | Complete (10 cases), but later re-run complete as `2026-10-11c` (S4b5's re-run, to record the raw text of a failed extraction). |
| `2026-10-02-corpus-xiaomi_mimo-v2.6-pro` | mimo-v2.6-pro | Complete, but later re-run complete as `2026-10-04` (same reason). |
| `2026-10-04-corpus-anthropic_claude-sonnet-5.5` | Sonnet 5.5 | No case result: the 0.40 cap refused every case before dispatch; only the checks ran. |
| `2026-10-11-corpus-anthropic_claude-sonnet-5.5` | Sonnet 5.5 | No case result: HTTP 402 (account out of credit) on its first case. |

Two attempts wrote no record at all: the 2026-10-03 K3 corpus run
(aborted) and the 2026-10-11b Sonnet run (stopped by its 0.60 cap). The
omitted records stay out of the repo; their figures are in the measurement
record's spend table.

`tests/measurement/test_measurement_plan.py` exercises both derivation and
publication replay. The original measurement record is
`docs/evaluations/2026-10-11-role-measurement.md` at the monorepo root.
