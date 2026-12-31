---
date: 2026-12-17
kind: execution-plan
status: completed
brief: ../briefs/2026-12-17-memory-list-rpc.md
owner: memory listing lead session (worktree `feat/memory-list-20261217`)
---

# Execution plan — read who is in company memory

The [brief](../briefs/2026-12-17-memory-list-rpc.md) is approved. This plan
adds one free, read-only engine method that pages through the people and
companies of the profile's company memory, and ships it to the hosted
MrCall support engine, where the operator session reads it with the
kernel's generic `cs rpc` verb.

## Dependencies and ownership

- Owner: the lead session of this plan, working in the separate worktree
  `~/worktrees/mrcall-desktop-memory-list` on branch
  `feat/memory-list-20261217`. The primary checkout belongs to the
  [saved-model retirement](2026-12-17-saved-model-retirement.md) session
  and is not touched.
- Release order: both workstreams release to the same three `dev79` units,
  one build at a time, each built from the release the units run and
  rebased on `origin/main` first. The two sessions agreed that this plan
  ships first (`dev80`) and the saved-model release builds the next number
  on top of it (`dev81`).
- No kernel, clone, app, StarChat or billing change. The kernel's
  `cmd_rpc` (`cs-kernel/cs/cli.py`) passes any method through, the MrCall
  workspace allows `cs rpc:*`, and the scheduled operator grammar exposes no
  unrestricted RPC, so scheduled runs cannot reach the new method.
- Existing surfaces this builds on: `BlobReads.list_blobs`
  (`engine/zylch/memory/blob_reads.py`), which the chat `/memory list`
  command uses to show at most 50 recent visible rows of every family with
  no paging, kind filter or counts; the visibility predicate
  `memory/scope.py:blob_visible`; the bank-provenance annotation
  `qonto/provenance.py`; and the header parser
  `memory/mnemonic/candidates.py:parse_header`. The operator MCP reader
  (`operator_mcp/memory.py`) stays unchanged and out of scope.

## Contract

`memory.list(kind?, cursor?, limit?) -> {available, reason, kind, records,
next_cursor, counts, held_back_rules, mutation_seq}`

- **Population.** Rows of the entity family (`namespace` family `user`,
  `company_key` equal to the bound key) that `blob_visible(owner, key)`
  admits. Facts, `template` and `prefs` rows are never read.
- **Working rules are held back.** A row whose `#IDENTIFIERS` header states
  `Entity type: STYLE` or `Entity type: TEMPLATE`, or `Scope: account`, is a
  working rule, wherever an older store files it. It is never returned and
  is counted in `held_back_rules`. Only stated markers decide; a row that
  states nothing is never classified as a rule.
- **Kind.** From the same header (`parse_header`, case-insensitive):
  `person`, `company`, `other` (another stated type, kept verbatim in
  `stated_type`) or `unstated`. The `kind` parameter accepts `person` or
  `company`; absent or null means the full reading, which includes `other`
  and `unstated` rows.
- **Order and cursor.** Ascending immutable `Blob.id`. A page holds the
  matching rows whose id is greater than `cursor`, at most `limit`
  (default 100, 1 to 200). `next_cursor` is the last id of the page while
  matching rows remain, otherwise null.
- **Record.** `{id, kind, stated_type, content, created_at, updated_at}` plus
  the bank-provenance keys `annotation()` adds for a finance-derived row. The
  full content is returned untruncated. A row whose text contains the
  company key returns `content: null` and `withheld: "protected binding
  data"`, and is still listed and counted.
- **Counts.** `counts = {person, company, other, unstated, total}` over the
  whole population, independent of `kind` and `cursor`, read in the same
  transaction as the page, together with `held_back_rules` and the store's
  `mutation_seq`. A change of `mutation_seq` between pages tells the caller
  that memory changed during the reading.
- **Unavailable memory.** No key, or a key the host does not know:
  `available: false`, the same `reason` `memory.status` gives, no records,
  zero counts.
- **Errors.** An unknown parameter is refused by the existing parameter
  registry. A `kind` other than `person`/`company`, a `limit` that is not an
  integer from 1 to 200 (booleans included), or a `cursor` that is not 1 to
  64 characters of `[A-Za-z0-9_-]` raises `ValueError` with code `-32602`
  and a fixed message that echoes no argument. Every other failure is caught
  in the handler, logged by exception type only, and re-raised as one error
  with code `-32603` and a fixed message. The dispatcher's generic branch
  otherwise returns and logs `str(exception)`, and SQLAlchemy messages carry
  query parameters, which here include the company key.
- **No cost, no write.** No model client, no reservation, no notification,
  no commit. The database work runs in `asyncio.to_thread`.
- **Discovery.** `system.capabilities` adds `"memory_list": 1`. An engine
  without it answers JSON-RPC "method not found" to the call; callers check
  the capability first.

## Milestones

### M1 — engine method, tests and contract (no release)

1. `engine/zylch/memory/blob_reads.py`: add
   `BlobReads.list_entity_records(owner_id, kind=None, after=None,
   limit=100)` beside `list_blobs`, with a small header-classification
   helper. One read transaction streams the population ordered by id,
   classifies each row once, accumulates the counts and keeps only the
   page's rows.
2. `engine/zylch/rpc/memory_join.py` (the module that inspects company
   memory over RPC): add the `memory.list` handler with the signature
   docstring above, argument validation, the fixed-message error boundary,
   and a session-only reader so no embedding model is loaded (constructing
   `EmbeddingEngine` loads the ONNX model). The session is opened from the
   session factory and closed without a commit. Register the handler in the
   module's `METHODS`.
3. `engine/zylch/rpc/methods.py`: add `"memory_list": 1` to
   `system.capabilities`.
4. Tests, new file `engine/tests/memory/test_memory_listing.py`, on a real
   company store booted by `init_db` with two accounts:
   - **known content**: one store planted with a person (account A), a
     company (B), a legacy lower-case `person`, a headerless row, a row of
     another stated type, a finance-derived company, A's `STYLE` rule and B's
     `TEMPLATE` rule filed in `user:`, a `Scope: account` row, rules in
     `template:` and `prefs:` of both accounts, facts, and another company's
     `user:` rows in the same file. A full reading as B with `limit=2` returns
     exactly the planted people and companies (other and unstated included),
     each once, in id order; `counts` and `held_back_rules` equal the planted
     numbers; no fact, rule or other-company id appears;
   - **filters**: `person` and `company` return only their rows; `counts` is
     identical for every filter and page;
   - **change during a reading**: after the first page, a create, an update
     and a delete move `mutation_seq`; rows unchanged throughout appear
     exactly once;
   - **no write, no cost**: a complete value snapshot of the company store
     and profile database is identical before and after a full reading, and
     constructing a model client fails the test;
   - **protected text, bank annotation, unavailable memory, empty store**;
   - **through the dispatcher**: `dispatch_raw` JSON for a page, for an
     unknown parameter and for each invalid value (`-32602`), and
     `system.capabilities` containing `memory_list`;
   - **no key in errors**: a forced read failure whose exception text
     contains the company key returns `-32603` with the fixed message, and
     neither the response nor the captured log records contain the key.
5. Contract artifacts: `docs/ipc-contract.md` (memory table row and a method
   section) and `docs/rpc-contract-inventory.json` regenerated with
   `npm run inventory:rpc` from `app/` (`npm ci --ignore-scripts`, engine
   interpreter from this worktree, `CS_KERNEL_ROOT=../../cs-kernel`), then
   `npm run test:rpc-contracts`.
6. Checks, with an isolated Python 3.12 environment outside the repository
   that holds the worktree's engine in editable mode plus pytest,
   pytest-asyncio, ruff and black: the new test file,
   `tests/memory/test_company_scope.py`,
   `tests/rpc/test_contract_boundaries.py`, `tests/rpc/test_memory_readonly.py`,
   `tests/qonto/test_join.py`, `black --check` and `ruff check` on the changed
   files, and the full engine suite compared with the same suite on the base
   commit: no test that passes on the base fails on the branch. Disk space
   is checked before each run; the host disk was full earlier today.
   The committed RPC inventory already lags the base code; regenerating it
   also records that earlier drift, which the commit message states.
7. Milestone review by a fresh reviewer before any release step.

### M2 — hosted release to the three `dev79` units

1. With the release order agreed with the saved-model session: fetch,
   rebase the branch on `origin/main`, rerun the M1 focused checks, push to
   `origin/main` as a fast-forward.
2. Build the immutable release `/home/mrcalld/releases/
   hosted-engine-0.1.57.dev<N>-<first 12 hex of the commit>` with the
   procedure the preceding release used: hardlinked copy of the release
   the units run, `site-packages/zylch` replaced from `git archive` of the
   commit, no bytecode, root-owned, file-by-file byte comparison recorded,
   and an import check with the release interpreter. The copy's hardlinked
   `zylch` tree is removed and recreated from the archive, never written in
   place, because a write through a hardlink would change the running
   release too. A digest of the running release (the rollback target) taken
   before and after the build proves it unchanged.
3. One unit at a time — Support `9nXe…`, then the Café 124 operator mailbox `C06x…`, then
   Production `Gn9I…`: add one new drop-in that sorts after every existing
   one and sets `ExecStart` to the new release with the unit's current
   arguments (Production keeps `--operator-config`), `systemctl
   daemon-reload`, restart, and confirm `active (running)`, the new release
   in `ExecStart` and a clean startup journal before the next unit. Restarts
   avoid 23:30–00:15 UTC and any running tick of the unit's workspace
   operator. Production restarts only while its telephone listener stays
   parked (no `--voice-config` in its `ExecStart`), or else after it reports
   `calls_available: true`. The four `dev16` units are not touched.
4. Final-user verification from the MrCall workspace session
   (`~/hb/mrcall-cs`, `.venv/bin/python -m cs rpc …`):
   - `system.capabilities` contains `memory_list`;
   - a full reading of the Support memory, following `next_cursor` page by
     page through `cs rpc memory.list`, returns no repeated id, as many
     records as `counts.total`, per-kind numbers equal to `counts`, and the
     same `mutation_seq` on its first and last page (otherwise the reading
     is repeated);
   - the independent count, taken right after the reading as the daemon's
     own user (`mrcall-tenant names 9nXe…` prints it; a live store is never
     opened as another user, read-only included, because the `-shm` file
     it creates would block the daemon's writes): one `sqlite3` statement on
     the live store that reads the company key and `mutation_seq` from
     `memory_meta` inside SQL, so the key never appears on a command line,
     and counts the `user`-family rows of that key and of any other key. It
     passes when its `mutation_seq` equals the reading's, its count for the
     key equals the records read plus `held_back_rules`, and its count for
     other keys is reported. If this host's permission policy refuses the
     statement to the agent, the operator runs the same command himself;
   - no paid request: the M1 test that fails when a model client is
     constructed is the proof; `usage.today` read before and after the
     reading shows no change at any call site the reading could own, and any
     change elsewhere is attributed to its call site;
   - Production: `system.capabilities` through the Café 124 workspace;
     The Café 124 operator mailbox: unit state, `ExecStart` and startup journal.
5. Message the session preparing the outreach with the exact call.
6. **Rollback**: per unit, remove the drop-in this plan added,
   `daemon-reload` and restart, which returns the unit to the release it ran
   before. A later release's drop-in that sorts after it is removed first; the
   verification record names the current chain. The release changes no data
   and no schema, so nothing else needs reverting.

### M3 — closure

`doc-end` over the affected documents:
`engine/docs/features/entity-memory-system.md` (a listing section),
`docs/ipc-contract.md`, `docs/rpc-contract-inventory.json`,
`docs/cross-cutting-contracts.md` (company-memory access, checked and
changed only if it no longer describes the access paths), `docs/README.md`
(index), both active contexts (installed release), and this plan's
verification record. `doc-critic` runs over them. A separate final review
judges the installed result through the final-user path.

## Verification record

Filled in as each milestone completes, with exact commits, release names,
commands, counts and costs. Evidence that names people stays outside Git,
under `~/.local/state/codex-evidence/memory-list-20261217/` (mode 700);
this record keeps only counts and digests.

### M1 — engine method (commits `02b91fab`, `d1150117`)

- `engine/tests/memory/test_memory_listing.py`: 23 tests pass on the
  branch.
- Deliberate breakages each fail at least one of them: no rule hold-back
  (3 failures), no `user:` family filter (3), no key guard (1), the raw
  error returned (1), counts following the filter (2), and a cursor that
  does not advance, which now fails on the 50-page bound instead of
  hanging.
- The milestone review found that a key written in a card's `Entity type`
  line still reached the caller through `stated_type`, and that no planted
  rule exercised the `STYLE` marker without `Scope: account`, the shape the
  legacy trainer writes. The repair blanks `stated_type` with the content
  and plants both shapes; dropping the `STYLE` marker now fails 3 tests and
  keeping the stated type fails 1.
- Related suites `tests/memory/test_company_scope.py`,
  `tests/rpc/test_contract_boundaries.py`, `tests/rpc/test_memory_readonly.py`
  and `tests/qonto/test_join.py`: 96 pass. Two `test_company_scope.py`
  cases (`test_model_supplied_namespace_is_rescoped_never_stored`,
  `test_b_retrieves_a_entity_through_the_vector_half`) fail identically on
  the base commit `f1ef3e8e`, so they predate this change.
- `npm run test:rpc-contracts` passes with 171 engine methods; the
  regenerated inventory declares `memory.list` with `cursor`, `kind` and
  `limit` optional.
- Full engine suite on the branch (`02b91fab`): 5,934 passed, 296 failed,
  172 errors, 40 skipped. The 467 failing ids, rerun on the branch and on the
  base commit `f1ef3e8e` side by side, fail identically (464 on each side, no
  difference). The other three fail only inside the full run and pass in
  isolation on both sides; their failure depends on test order. Among the
  pre-existing failures: `tests/rpc/test_one_hosted_build.py` expects
  capabilities `main` does not declare, and the kernel-inventory audit
  compares a kernel checkout with a frozen manifest.
- `black --check` passes on the changed files except `rpc/methods.py`, which
  already failed it on the base. Ruff with this host's configuration adds
  only annotation-style findings that match the existing files' style; the
  new test file has none.

### M2 — hosted release (`dev80-5638b1d4d9ea`, 2026-12-17)

- The running `dev79` package is byte-identical to `engine/zylch` of
  `bf5fafa1`; between that commit and `5638b1d4` the only engine change is
  this listing (three files). `origin/main` advanced as a fast-forward to
  `24000521`, whose engine tree equals `5638b1d4`'s.
- Release `/home/mrcalld/releases/hosted-engine-0.1.57.dev80-5638b1d4d9ea`:
  hardlinked copy of `dev79` with `site-packages/zylch` recreated from
  `git archive 5638b1d4 engine/zylch`. Its 542 files match the archive byte
  for byte, it holds no bytecode, it is root-owned and read-only, and the
  release interpreter imports 171 methods including `memory.list`. The
  digest of `dev79`, the rollback target, is the same before and after the
  build (`6e72adba…`); the package digest is `3a3276da…`.
- Units, one at a time (UTC): Support `9nXe…` 17:45:55, the Café 124 operator mailbox `C06x…`
  17:46:35, Production `Gn9I…` 17:47:04 with `--operator-config` kept and its
  telephone listener parked. Each received one drop-in named after its
  previous last drop-in plus `.memory-list-20261217.conf`, came back
  `active`, logged no error at startup, and runs the new release in
  `ExecStart`. Production serves its sockets about 23 seconds after a start.
  The four `dev16` units are untouched.
- Final-user path, from the MrCall workspace (`cs rpc …` as
  `support@`): `system.capabilities` declares `memory_list`, as it
  does for Production through the Café 124 workspace. A full reading with
  `limit` 200 takes 8 pages and returns 1,482 records, each once, in id
  order: 766 person, 701 company, 3 other (2 `CASE ADDENDUM (dated)`, 1
  `SUPPORT FACT / PRODUCT KNOWLEDGE`) and 12 unstated, equal to `counts`; no
  working rule is held back, no record is withheld and none is
  finance-derived. `mutation_seq` is 546 on the first and the last page. The
  `person` and `company` readings return exactly 766 and 701 records.
- Independent count, right after the reading, as Support's daemon user in
  one read-only `sqlite3` statement that reads the key inside SQL:
  `mutation_seq` 546, 1,482 `user`-family rows for the bound key (the
  records read plus none held back), 0 for any other key, and 2,381 rows in
  the store. The store's `-wal` and `-shm` files keep their owner.
- Spend: Support's paid calls today are 43 before and after the first
  readings (USD 1.379805). Some later readings ran while assistant chat
  turns were active on Support; the paid calls in those windows are at the
  untagged site, and the journal ties them to the assistant core and its
  email reading and search tools, during `chat.send` turns, not to the
  reading's `memory.list`, `system.capabilities` and `usage.today` calls.
  The listing has no call site, and its M1 test fails if a model client is
  constructed.
- The [saved-model retirement](2026-12-17-saved-model-retirement.md)
  then released `dev81-5c5ffe7b2ccf` on top of `dev80` (Support 17:53:31,
  the Café 124 operator mailbox 17:55:55, Production 17:56:19 UTC, as systemd records them),
  each unit through one more
  drop-in named after this plan's plus `.saved-model-20261217.conf`. The
  readings recorded at closure ran on `dev81` and return the same 1,482
  records with `mutation_seq` 546.
- Rollback: removing a unit's `.saved-model-20261217.conf` drop-in returns
  it to `dev80`; removing that and this plan's `.memory-list-20261217.conf`
  drop-in returns it to `dev79`; `daemon-reload` and a restart follow each
  removal. Neither release changes data or schema.
