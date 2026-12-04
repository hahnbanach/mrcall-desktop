# The model table contract, schema 1

Scope: the two documents the engine's resolver produces and every consumer
reads — the decision record `table.json` and the price and metadata
`snapshot.json` — their encoding, their `version`, the static gates every
consumer applies, and where they are published. The credits protocol that
names them is in [`protocol-v2.md`](protocol-v2.md). Design:
`docs/briefs/2026-10-01-model-selection-by-requirements.md` (hb, D1–D9) and
its plan `docs/execution-plans/2026-10-02-model-selection-m10.md` ("The
published contract").

| File | What |
|---|---|
| `table.schema.json` | JSON Schema (draft 2020-12) of `table.json` |
| `snapshot.schema.json` | JSON Schema (draft 2020-12) of `snapshot.json` |
| `table.example.json`, `snapshot.example.json` | small valid documents; they pass every gate below against the requirements `{presets: economy 10, balanced 20; roles: CHAT, MNEMONIC; excluded_families: anthropic + haiku}`, and the standalone table gate (the snapshot example is cut from the 2026-10-02 read, its endpoint lists trimmed) |
| `protocol-v2.md` | the credits protocol `mrcall-bounded-v2` |
| `../gates.py` | the static gates as one pure function per document, plus the standalone table gate for a consumer without `requirements.json`: the reference implementation of the rules below |

## Who writes, who reads, where

- `engine/scripts/resolve_models.py --apply` writes the build copies
  `engine/zylch/llm/roles/snapshot.json` (always) and `table.json` (only
  when `roles/measured.json` covers every role).
- `engine/scripts/model_table_refresh.py --data-checkout DIR --preview DIR`
  reads the complete live sources through the existing resolver reader and
  writes a private candidate, source payloads, one-file diff and hashed receipt.
  It holds the existing data-branch lock, requires clean source and data checkouts
  with the data HEAD matching its actual remote, preserves provider policy and
  checks the unchanged table against the candidate. Requirements come only from
  the source checkout's canonical `engine/zylch/llm/roles/requirements.json`;
  its exact bytes must match the clean source HEAD before reads and publication.
  The command accepts no alternate requirements path. It never ranks, measures,
  smokes or invokes a model. After source and data review and compatible consumer
  deployment, the same command with `--execute --approved-receipt-sha256 HASH`
  publishes the exact reviewed snapshot through `DataBranch.push`. It rechecks
  the receipt, source, base HEAD, all tracked data bytes, raw-source hashes,
  candidate and gates before writing; it does not reread providers on execution.
  A failed push requires remote-state reconciliation before any further attempt.
- The daily job (`engine/scripts/model_table_job.py`) publishes on the
  orphan branch `model-table` of `hahnbanach/mrcall-desktop`, under `v1/`:
  `table.json`, `snapshot.json`, `measured.json` and `ledger.json`. It
  stamps `table.json` again only when a decision changes (a pick or a
  ranking order) and republishes `snapshot.json` on every run that
  publishes, so a copy's age is its snapshot's `read_at`. `measured.json`
  (the measurement the job ranks by; each result it adds carries its own
  `case_set_sha256`, `prompt_sha256` and `measured_at` and is judged against
  the reference's recorded result; a role whose hashes changed is measured
  again whole, its new results waiting under a top-level `remeasure` until
  every one is in, which the resolver does not read), `ledger.json`
  (its spend by month, a run's reservation and calls pushed check by check)
  and `results.json` (each measurement result paid for and not yet in
  `measured.json`; each smoke's outcome, by model and request-metadata
  fingerprint; each measurement stopped at its time limit; every entry pushed
  as its check ends) are the job's own
  records: no engine or server reads them
  (`engine/scripts/model_table_records.py`, `model_table_measured.py`,
  `model_table_results.py`, `model_table_outcomes.py`).
- The daily job also publishes `direct-coverage.json` for its own next run.
  Each entry binds a direct pick in a particular preset and role to the
  published table version, the exact dated catalogue permaslug, its original
  Artificial Analysis record and observation date, and the SHA-256 of its
  passing corpus result. A new measurement of a direct candidate records the unique dated
  catalogue permaslug associated with its dispatched model before its result
  is checkpointed. Journal replay retains that release. A new release behind
  the same model ID needs its own measurement before the job can retain its
  score. The first recovery of the December regression reads
  the immediate predecessor of protected decision `ce4dea13` and the
  checksum-verified October catalogue and benchmark capture. The protected
  checkout includes history so intervening spend checkpoints preserve access
  to that decision. Later runs use the incumbent evidence published alongside
  the table. Removing or replacing a pick removes its previous evidence.
- Run-time URL, engine and billing server alike:
  `https://raw.githubusercontent.com/hahnbanach/mrcall-desktop/model-table/v1/<file>`.
- The M10 engine on this source line downloads `table.json` and `snapshot.json` at start and every
  24 hours (ETag), applies the gates, caches them in the profile directory,
  and falls back to the last good copy, then to the build copy. The billing
  server loads them daily, keeps the current and the previous snapshot, and
  falls back to the copy taken at image build. `release.yml` refuses a copy
  older than 14 days (its snapshot read more than 14 days ago) or failing
  the gates (`engine/scripts/model_table_release.py`). This describes this source
  line, not the installed hosted mailbox engine; current deployment is recorded
  in the repository's `docs/active-context.md` and HB's mailbox plan.

## Encoding

- UTF-8 JSON. Timestamps are UTC, `YYYY-MM-DDTHH:MM:SSZ`.
- **Prices** are decimal strings in US dollars per million tokens, in
  canonical form: digits with at most one `.`, no sign, no exponent, no
  leading zero (`0.25`, not `.25` or `00.25`), no trailing fractional zero
  (`20`, not `20.0`; `0.02625`). `null` where the source has none (absent, or
  a variable price, which the catalogue writes as `-1`). Never read a price
  through a binary float.
- **`version`** is the lowercase hex SHA-256 of the canonical JSON of the
  document without its `version`: keys sorted by code point, separators `,`
  and `:` with no whitespace, non-ASCII characters written as themselves
  (no `\u` escapes), encoded as UTF-8. In Python:
  `sha256(json.dumps({k: v for k, v in doc.items() if k != "version"},
  sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()`
  (`gates.version_of`). The file's own line layout (`gates.dump`: sorted
  keys, a line per model in the snapshot, a line per role in the table) is
  not part of it.
- `v1/` holds `schema: 1` documents only; a document with another `schema`
  fails the gates.

## `table.json`: the decision record

`schema`, `version`, `resolved_at`, `catalogue_read_at`,
`requirements_sha256` and `measured_sha256` (SHA-256 of the bytes of the
`requirements.json` and `measured.json` it was resolved from), and
`presets`: per preset its `ceiling` (the highest catalogue output price a
ranked model may have) and per role two lists of at most five entries
`{id, direct_id}`, best first:

- `ranking` — over every vendor. Its first entry is the pick. A
  `maximise` role ranks the models that passed its measurement by its
  configured benchmark. CHAT and TASK_SOLVE use observed OpenRouter
  `tau_bench_verified_airline` accuracy (0–1), joined by canonical model slug.
  Missing, invalid and conflicting measurements exclude the model from these
  roles. Other roles use Artificial Analysis intelligence. New daily measurement
  results identify their own index. Older results retain their original
  role-level index and their per-case pass/fail qualifications. A
  `satisfice` role ranks, cheapest first, the models at or above its
  measured threshold (or, where the role accepts measured models only,
  those that passed).
- `anthropic_ranking` — the same rule over the `anthropic/*` models with a
  direct id: what a personal Anthropic key runs. It may be empty (no
  measured Anthropic model passes that role); a profile on a personal
  Anthropic key then pauses on that role with an explicit message.

When a direct ranking would otherwise be empty because the current benchmark
feed has lost its incumbent's Artificial Analysis record, the daily publisher
can retain that pick. The catalogue must uniquely identify the same dated
release. Its recorded role result must still pass under the current prompt,
cases and threshold. Both the reference and direct prices must fit the
preset, and the native direct tool endpoint must still be admitted. A current
successful smoke for the request metadata is required. When one is due, it
precedes optional challengers and uses the existing per-check reservation and
settlement. A deferred smoke holds publication. A failed smoke excludes the
pick. The job reports the source, date, release and score behind each retained
slot. General rankings continue to use the current benchmark feed.

`id` is the OpenRouter catalogue id; `direct_id` is Anthropic's own id
(the part after `anthropic/`, every `.` written `-`) when the snapshot
prices the model under `direct`, else `null`. No price, score or metadata:
those are the snapshot's, so a refresh of prices moves no record.

## `snapshot.json`: prices and request metadata

`schema`, `version`, `read_at` (when the catalogue was read), and:

- `policy` — the provider policy the endpoints were admitted under:
  `margin`, `quantizations`, `excluded_endpoint_variants`; and
  `excluded_families` (`[{vendor, token}]`, as `requirements.json` holds
  them), which a consumer without `requirements.json` applies to a table.
- `models` — every catalogue entry (aliases, `:free`/`:batch` variants and
  excluded families included, so a model a profile saved explicitly keeps a
  price), keyed by catalogue id:
  - `pricing`: the model's reference price, `input`, `output`,
    `cache_read`, `cache_write` (below): the model-level catalogue price,
    except for a model with a fixed model-level price whose endpoints were
    read with one eligible and fewer than half of them priced within it ×
    `policy.margin` — then its
    reference endpoint's price (its cache prices where it publishes them,
    else the model-level ones).
  - `metadata`: `reasoning` (`mandatory`; `efforts`, the published
    `supported_efforts` in the catalogue's order, highest first;
    `default_enabled`, `null` when unpublished), `parameters` (sorted: the
    intersection of the admitted endpoints' `supported_parameters` when the
    endpoints were read and one is admitted, the model-level list
    otherwise), `forced_tool` (true only when an admitted endpoint accepts a
    forced named tool choice and lists `tool_choice` in its
    `supported_parameters`, the endpoint `require_parameters` lets OpenRouter
    route a forced choice to), `structured_outputs` (`structured_outputs` is
    one of the parameters), `context_length`, `expiration_date`.
  - `endpoints`: for the models whose endpoints were read (tools, the
    minimum context, no variant, no alias), the admitted ones as `{tag,
    quantization, pricing}` with optional `supported_parameters`, sorted by tag
    (a model's pinned endpoint among them whenever it is eligible, whatever its
    price: below); `null` for the others.
    `supported_parameters` is the sorted distinct list from that exact admitted
    endpoint record. Missing or malformed source lists leave the field absent;
    an empty list stays empty. No capability is inferred from the global
    intersection, model-level metadata or another endpoint. The optional field
    participates in `version`; old snapshots without it remain valid. Consumers
    must accept this optional property before it is published at the existing
    version-1 URL, since older schemas reject extra endpoint properties. A pinned
    formatted request requires exactly one matching admitted endpoint to advertise both
    `response_format` and `structured_outputs`; missing or ambiguous evidence refuses it.
- `direct` — keyed by Anthropic's direct id: `{catalogue_id, pricing,
  metadata}` from the endpoint tagged `anthropic` (Anthropic's list price,
  that endpoint's parameters, forced tool choice and context; reasoning and
  expiry from the catalogue entry).

An endpoint is **eligible** when it is up (status 0), its declared
quantization is in `policy.quantizations` (an endpoint that declares none is
`unknown`), it supports tools, no segment of its tag after the provider is
in `policy.excluded_endpoint_variants` (`<provider>/flex`,
`<provider>/<region>/flex`), and it has a fixed input and output price. A
model's **reference price** is its model-level catalogue price, cache prices
included, when at least half its eligible endpoints (⌈n / 2⌉ of n) have
input and output prices at or under it × `policy.margin`. The model-level
price stays the anchor whenever it does because it is the list price
OpenRouter shows, and a median of the endpoints flips with the count of
regional premiums (Opus 5.5 on 2026-10-02: five endpoints at Anthropic's
list price, five regional ones 10% above it; one more region would move the
median to the premium). A list price that admits only a minority of the
endpoints the policy accepts is not the price the model is mainly offered
at: OpenRouter computes the model-level price over every endpoint, those the
policy excludes included, so an fp4 endpoint can set it below every
eligible one, or below all but a few oddly priced ones (K3 on 2026-10-10:
0.64/13.5, which two of its twelve eligible endpoints fit). Then the
reference price is the **reference
endpoint**'s: the lower median, index (n − 1) // 2, of the eligible
endpoints ordered by Artificial Analysis's blended price, (3 × input +
output) / 4, a tie by output, then input, then tag; its cache prices where
it publishes them, else the model-level ones. The fallback applies only to
a model with a fixed model-level input and output price: one whose
model-level price is absent or variable (`-1`) keeps it (`pricing` null),
has no cap and admits no endpoint, since OpenRouter itself cannot price it
(OpenRouter's auto router and the like route to a model of their choosing). An
eligible endpoint is **admitted** when its input and output prices are at
or under the reference price × `policy.margin`, so a model with a fixed
model-level price and an eligible endpoint always admits one. A model's
**pinned endpoint** (K3's `digitalocean`; `requirements.json`
`provider_policy.pinned_endpoints`, not published in `policy`) is admitted
whenever it is eligible, whatever its price, so a pinned model's cap
(below) never falls back while its pin is up. A model with no eligible
endpoint (every one fp4, say) or whose endpoints were not read keeps the
model-level price and admits no endpoint. The screen still requires a fixed
model-level price of any model it ranks.

**Prices in use.** Ceilings compare `models[id].pricing.output`, the
reference price. On OpenRouter, `max_price` and the reservation (engine) and
the pre-authorisation (billing server) use the reference price × the margin;
K3's cap is its pinned `digitalocean` endpoint's price × the margin, read
from its `endpoints`, which carry the pin whenever it is eligible (status 0,
an allowed quantization, tools, no excluded tier), however its price
compares with the reference price; on a day that endpoint is
not eligible (degraded, so absent from `endpoints`), an unformatted K3 request's cap falls back
to its reference price × the margin — K3 stays priced, and a request
that cannot be routed to its pin fails at the provider as it would today.
A formatted pinned request instead refuses before admission without exactly one
capable matching endpoint. A direct id is priced from `direct`. A dated direct
id `<alias>-YYYYMMDD` is priced and shaped as its alias, and a response
naming a dated snapshot of the requested alias settles as the alias.
OpenRouter may fall back between endpoints only within `provider.only`,
the admitted endpoints, so still under `max_price` and the quantizations
(`allow_fallbacks` true with `only`, false without it; K3, pinned to one
endpoint, never falls back), so that a rate-limited cheapest endpoint, a
429 from its shared pool, does not fail every request while price sorting
keeps choosing it.

## The static gates

Every consumer applies them after each read, and uses a document only if it
passes all of them (`gates.check_snapshot`, then `gates.check_table` or,
without `requirements.json`, `gates.check_table_standalone`). A failure
names every rule broken; the schema is checked first and alone.

Snapshot:

1. `snapshot.schema.json` validates.
2. `version` equals the SHA-256 of the canonical JSON above.
3. Every `direct` entry's `catalogue_id` is a key of `models`, and the
   entry's key is that id's direct id.

Table, against the requirements in force and a snapshot that passed:

1. `table.schema.json` validates.
2. `version` equals the SHA-256 of the canonical JSON above.
3. Coverage: every preset × role of the requirements in force has a
   non-empty `ranking`. An empty `anthropic_ranking` is allowed. Presets or
   roles beyond the requirements are checked by the rules below but not
   required (a newer roster stays readable).
4. No preset's `ceiling` is above the requirements' ceiling for it (a raised
   ceiling is never published).
5. No ranked entry, in either ranking, is an alias (an id starting with
   `~`), of an excluded family (`{vendor, token}`: the id's part before the
   first `/` is the vendor and the token occurs in the part after it,
   case-insensitively) or has an announced expiry (its snapshot
   `metadata.expiration_date` is not `null`).
6. Every ranked `id` is a key of the snapshot's `models` with positive
   `input` and `output` prices and an `output` price at or under its
   preset's ceiling.
7. A ranked entry's `direct_id` is `null` or the direct id of its `id`; when
   not `null` it is a key of the snapshot's `direct`, whose price passes
   rule 6. Every `anthropic_ranking` entry is an `anthropic/*` id with a
   non-null `direct_id`.
8. No id appears twice in one ranking.

"The requirements in force" are three keys of the engine's
`zylch/llm/roles/requirements.json`: `presets` (each `ceiling`), `roles`
(the roster) and `excluded_families`. The job and the engines hold them
(`gates.check_table`). The resolver also matches the excluded families on
an entry's `canonical_slug` and an alias's target, which the snapshot does
not carry; the gate checks the published ids.

**A consumer without `requirements.json`** (the billing server) takes the
roster and the ceilings from the table, and the excluded families, the
margin, the quantizations and the excluded endpoint variants from the
snapshot's `policy`; it applies `gates.check_table_standalone(table,
snapshot)`, which is the table rules above with these changes:

- rule 3 reads: the table ranks at least one role, and every preset of the
  table has a non-empty `ranking` for every role any preset of the table
  ranks (the roster is the union of the presets' roles);
- rule 4 does not apply (the table's own ceilings are the only ones known,
  so a raised ceiling cannot be told; the job's and the engines'
  `check_table` refuse it before and after publication);
- rule 5 matches the families of `policy.excluded_families`, and rules 6
  and 7 compare with each preset's own `ceiling`.
