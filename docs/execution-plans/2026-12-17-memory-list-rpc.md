---
date: 2026-12-17
kind: execution-plan
status: active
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
  `/home/mal/worktrees/mrcall-desktop-memory-list` on branch
  `feat/memory-list-20261217`. The primary checkout belongs to the
  [saved-model retirement](2026-12-17-saved-model-retirement.md) session
  and is not touched.
- Release order: that session ships its engine change to the same three
  `dev79` units first. This plan rebases on `origin/main` after its release
  is installed and verified, and takes the next free release number.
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
  64 characters of `[A-Za-z0-9_-]` raises `ValueError` with code `-32602`.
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
   docstring above, argument validation, and a session-only reader so no
   embedding model is loaded; register it in the module's `METHODS`.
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
     `system.capabilities` containing `memory_list`.
5. Contract artifacts: `docs/ipc-contract.md` (memory table row and a method
   section) and `docs/rpc-contract-inventory.json` regenerated with
   `npm run inventory:rpc` from `app/` (`npm ci --ignore-scripts`, engine
   interpreter from this worktree, `CS_KERNEL_ROOT=../../cs-kernel`), then
   `npm run test:rpc-contracts`.
6. Checks: the new test file, `tests/memory/test_company_scope.py`,
   `tests/rpc/test_contract_boundaries.py`, `tests/rpc/test_memory_readonly.py`,
   `tests/qonto/test_join.py`, `black --check` and `ruff check` on the changed
   files, and the full engine suite compared with the same suite on the base
   commit: no test that passes on the base fails on the branch. Disk space
   is checked before each run; the host disk was full earlier today.
7. Milestone review by a fresh reviewer before any release step.

### M2 — hosted release to the three `dev79` units

1. After the saved-model release is reported installed: fetch, rebase the
   branch on `origin/main`, rerun the M1 focused checks, push to
   `origin/main` as a fast-forward.
2. Build the immutable release `/home/mrcalld/releases/
   hosted-engine-0.1.57.dev<N>-<first 12 hex of the commit>` with the
   procedure the preceding release used: hardlinked copy of the release
   the units run, `site-packages/zylch` replaced from `git archive` of the
   commit, no bytecode, root-owned, file-by-file byte comparison recorded,
   and an import check with the release interpreter.
3. Back up the three active release drop-ins (Support `9nXe…`, Production
   `Gn9I…` with its `--operator-config` preserved, Mario Café `C06x…`),
   point them at the new release, `systemctl daemon-reload`, restart the
   three units, and confirm `active (running)` and a clean startup journal.
   The four `dev16` units are not touched.
4. Final-user verification from the MrCall workspace session
   (`/home/mal/hb/mrcall-cs`, `.venv/bin/python -m cs rpc …`):
   - `system.capabilities` contains `memory_list`;
   - a full reading of the Support memory, following `next_cursor` page by
     page through `cs rpc memory.list`, returns no repeated id, as many
     records as `counts.total`, per-kind numbers equal to `counts`, and the
     same `mutation_seq` on its first and last page (otherwise the reading
     is repeated);
   - the independent count: a read-only aggregate on the live Support store
     (SQLite read-only, counts only, no row content) of the `user:` rows for
     the bound key, taken at the same moment, equals the number of records
     read plus `held_back_rules`. If this host's permission policy refuses
     the aggregate to the agent, the operator runs the one-line command
     himself;
   - `usage.today` shows no new paid request and `memory.status` the same
     `mutation_seq` before and after the reading;
   - Production: `system.capabilities` through the Café 124 workspace;
     Mario Café: unit state and startup journal.
5. Message the session preparing the outreach with the exact call.
6. **Rollback**: restore the backed-up drop-ins, `daemon-reload`, restart
   the three units. The release changes no data and no schema, so nothing
   else needs reverting.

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
