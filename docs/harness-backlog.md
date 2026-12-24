# Harness Backlog — Cross-cutting

Cross-cutting enforcement gaps that span engine ↔ app. Engine-only and
app-only gaps live in `engine/docs/harness-backlog.md` and (when it
materialises) `app/docs/harness-backlog.md`.

## Open

- [ ] **Desktop installers take the latest neonize without qualification (discovered 2026-12-24).**
  `.github/workflows/release.yml` upgrades neonize and fails if the installed version differs from the latest on PyPI.
  A new untested release can break the build or ship unchanged.
  Recommendation: qualify the current version with a connection-and-exit smoke check. Install that exact version for the
  entire build and repeat qualification when a newer version is due.

- [ ] **The daily Model table job fails and leaves the published snapshot stale (since 2026-12-16).**
  GitHub Actions run 49840924680 of `.github/workflows/model-resolution.yml` reports USD 17.329202 already spent
  against its USD 10 monthly cap, blocking required smokes (`engine/scripts/model_table_records.py`).
  Run 51331871617 on 23 December fails on a catalogue endpoint that returns HTTP 404 (`engine/scripts/resolve_models.py`).
  The local `origin/model-table` ends at `58b538fd` on 14 December. `.github/workflows/release.yml` refuses a snapshot older than 14 days.
  Recommendation: reconcile the spend ledger, reserve room for mandatory smokes within the cap and exclude unavailable
  endpoints with an explicit reason while retaining publication gates. Verify that a scheduled run publishes a fresh snapshot.

- [ ] **The release of a hosted engine is chosen by a file name that grows with
  every release.**
  Discovered: 2026-12-24. Six of the seven units take their command line from the
  last drop-in in the sort order. Each rollout adds one drop-in named after the
  last one plus the release, such as `….dev88.dev89.conf`, and a rollback adds
  another. The file system allows 255 bytes for a name. On the Café 124 unit the
  name has 238 with `dev91`; `dev92` is the last release for which the name of its
  own rollback still fits. Beyond that the switch stops before it changes the
  unit, so the engine keeps running, but it can move neither forward nor back.
  Recommendation: one release drop-in with a fixed name that sorts last, rewritten
  by each switch and rollback, and removal of the older drop-ins that set
  `ExecStart`, after a check that the unit's effective command and environment
  stay the same.

- [ ] **A process that connected to WhatsApp may not exit by itself.**
  Discovered: 2026-12-24. With neonize 0.12.4, a Python process that started a
  WhatsApp connection and then ends normally stays alive on a non-daemon thread
  of the library (named after the session file). A hosted engine is stopped by
  signal and is not affected; a command-line run or the desktop sidecar may be.
  Recommendation: run a connecting CLI command and quit the desktop app with
  WhatsApp connected, and end the thread on disconnect if the process stays.

- [ ] **A hosted build keeps the package record of an old `zylch`.**
  Discovered: 2026-12-24. A release environment is a copy of the previous one with
  the `zylch` files replaced, so its `zylch-*.dist-info` is still the one of dev78.
  `uv pip check` therefore reads old requirements and does not see a limit added
  since, such as `neonize>=0.12.4`.
  Recommendation: the hosted build installs the wheel so that the package record is
  refreshed, and `uv pip check` then enforces the limits of `pyproject.toml`.

- [ ] **The cs-kernel caller audit no longer matches the kernel checkout.**
  Discovered: 2026-12-17.
  `engine/tests/memory/test_mnemonic_kernel_inventory.py::test_kernel_rpc_chat_callers_and_transport_match_the_frozen_audit`
  reads the sibling `cs-kernel` checkout. It fails because `cs/cli.py` no
  longer has the frozen `cmd_draft_reply` and `cmd_draft_send` callers. The
  test skips when the sibling is absent, so an archive copy hides the drift.
  Recommendation: re-freeze the audit against the pinned kernel tag, not
  whatever checkout sits beside the engine.

- [ ] **The source-fidelity audit's output limit is not sized per model.**
  Discovered: 2026-12-17. Support's balanced preset runs memory roles on
  `claude-opus-5-5`. One of eight source-fidelity audits stopped at its
  3,072-token request limit: `MNEMONIC_MAX_TOKENS` (2,048) plus the fixed
  1,024-token reasoning headroom of `llm/request_shape.py`. Its item stays
  pending and is retried. Nothing sizes that headroom per model or effort.
  Recommendation: size memory output limits per model and effort, as the CHAT
  chain already does for its reasoning stages.

- [ ] **A failing UI fixture assertion can exhaust host memory.**
  Discovered: 2026-10-09. On Node 22 a failing
  `assert.equal(<react-test-renderer instance>, undefined)` formats the instance
  for its failure message and allocates without bound; one such run exhausted
  the memory of the VPS that also serves the hosted engines. No assertion of
  that form remains under `app/scripts`: absence is asserted with
  `assert.ok(!instance)`, which reports in under a second. Nothing prevents the
  form from returning, and the documented commands set no heap limit.
  Recommendation: a check over `app/scripts` that rejects equality assertions
  on test instances, and `--max-old-space-size` in the documented commands.

- [ ] **No workflow runs the Qonto engine suite or a Qonto UI script.**
  Discovered: 2026-10-09. `rpc-contracts.yml`, `memory-boundary.yml` and
  `mnemonic-journey.yml` run their own named test files and `release.yml` runs
  no test. `engine/tests/qonto` and the six `app/scripts/test-qonto*.mjs`
  scripts run only on a developer machine; of Qonto, the workflows check the
  RPC parameter declarations only.
  Recommendation: a workflow for the engine Qonto suite and the Qonto scripts
  that need no browser.

- [ ] **The RPC contract check ignores result shapes and inventory currency.**
  Discovered: 2026-10-09. `npm run test:rpc-contracts` passed while the client
  types still declared two removed Qonto result fields as required. Nothing
  fails when `docs/rpc-contract-inventory.json` is stale. The current local
  inventory checks 170 engine methods, 92 preload calls, 120 renderer methods
  and 91 kernel call candidates, with 44 unresolved. The reproducible source
  ref is recorded in the [IPC contract](ipc-contract.md#parameter-contract--what-the-dispatcher-refuses).
  `rpc-contracts.yml` checks its own cs-kernel pin, `ba79cc13`.
  Recommendation: compare declared client result fields with engine results
  for the methods that have fixtures, regenerate the inventory in the workflow
  and fail on a diff, and record one kernel revision for both.

- [ ] **Qonto results differ from the client types, and Test returns balances before authority is confirmed.**
  Discovered: 2026-10-09. The preload type of `qonto.status` omits `sync`,
  which the engine returns when connected and the card reads.
  `app/src/renderer/src/finance.ts` declares `last_sync_at`, which no engine
  returns, so its card line never renders. The `qonto.test` result is
  `Organization.public()`: each account carries `balance` and
  `authorized_balance`, which the client types do not declare and the card
  does not render. The HTTP fixture that the native journey runs through
  returns the values at Test; the in-process `FixtureProvider` leaves them
  empty. They reach the renderer before account selection and authority
  confirmation.
  Recommendation: type the preload status call with the renderer's status
  type; drop `last_sync_at` or return it from the engine; return from Test
  only what the confirmation step shows.

- [ ] **Deployed server gzip/SSE contract lacks automated acceptance.**
  Offline Desktop parser/transport regression exists in
  `engine/tests/llm/test_proxy_boundaries.py` and passes locally. This remaining
  item concerns the deployed server boundary, owned by mrcall-agent.
  Discovered: 2026-05-31 (the "credits never decrease" investigation).
  Impact: the production proxy was forwarding `httpx.aiter_raw()` bytes
  with `Content-Encoding` stripped, so a gzipped SSE body landed at the
  desktop as a parseable-as-text-stream that the SSE parser silently
  dropped — `events=0 stop_reason=end_turn` with no useful error. The
  desktop also had no diagnostic for "200 OK SSE, body empty" until we
  added byte-preview + event-count logging in `proxy_client`. Same
  class of gap as the IPC contract test below, but at the HTTP
  boundary.
  Recommendation: a tiny contract test that POSTs a hello-world payload
  to `https://zylch.mrcall.ai/api/desktop/llm/proxy` and asserts the
  raw first chunk starts with `event:` (text), not `\x1f\x8b` (gzip).
  Can live in `mrcall-agent` since it's a server invariant; the
  desktop's `_wrap_gzip_iter` keeps a defensive fallback either way.

- [ ] **No CI check that mrcall-agent's pricing YAML stays aligned with Anthropic's published prices.**
  Discovered: 2026-05-31 (Opus 4.7 priced at $15/$75, the Opus 4.1
  price; Mario was overcharged for weeks).
  Impact: `mrcall-agent/config/llm_pricing.yaml` is hand-maintained.
  Anthropic's docs page lists current pricing per model ID. A drift
  here either overcharges (user pain) or undercharges (revenue leak)
  silently. Same class of gap as the model allowlist: Haiku 4.5's
  dated ID `claude-haiku-4-5-20251001` was missing entirely until the
  desktop hit "unknown_model".
  Recommendation: a scheduled (weekly?) CI job in `mrcall-agent` that
  fetches `https://platform.claude.com/docs/en/about-claude/models/overview`,
  parses the latest comparison table, and asserts each model in the
  YAML matches the published `input` / `output` price. New models
  not in YAML → warn, don't fail (we may not be ready to bill them).
  This is a `mrcall-agent` harness gap technically, listed here for
  cross-cutting visibility.

- [ ] **faster-whisper packaging (ctranslate2 + av) unverified in a packaged build; no test for the live WhatsApp download path.**
  Discovered: 2026-05-20 (WhatsApp voice-note transcription landing —
  dev-verified only).
  Impact: the feature pulls `faster-whisper` → ctranslate2 + av (PyAV,
  bundling ffmpeg libs). `engine/zylch.spec` now ships `collect_all` hooks
  for both, but nothing yet confirms the DMG/EXE actually loads them
  at runtime — the same class of silent break that bit the Win-x64 sidecar
  (see the PyInstaller item below). Installer grows ~50–100 MB; the `small`
  model downloads at runtime (not bundled), like fastembed. Separately,
  no automated test exercises the live neonize `download_any` path
  (downloading real voice-note bytes from a connected WhatsApp).
  Recommendation: a `v*` CI smoke build that imports the engine, loads the
  faster-whisper backend, and transcribes a tiny bundled ogg in the
  packaged sidecar — folded into the per-arch installer gate (a) below so
  one job covers "installer exists AND its sidecar can transcribe".
  See [`../engine/docs/execution-plans/whatsapp-voice-transcription.md`](../engine/docs/execution-plans/whatsapp-voice-transcription.md).

- [ ] **Release workflow installs PyInstaller unpinned + the GitHub Release ships even when the Windows sidecar build fails.**
  Discovered: 2026-05-12 (after silent Win-x64 breakage across v0.1.31,
  v0.1.31-intel, and v0.1.32 went unnoticed for a week — the macOS arm64
  build kept succeeding so the GitHub Release looked fine until someone
  tried to download an EXE).
  Impact: an upstream PyInstaller release can break the Windows sidecar
  build without notice. v0.1.31..v0.1.32 hit `PyInstaller==6.20.0`
  which segfaults with `ACCESS_VIOLATION` (0xC0000005) inside the
  isolated subprocess while enumerating neonize's submodules in
  `engine/zylch.spec:13`. Same risk applies to any other unpinned
  build-time tool.
  Mitigation in place: `.github/workflows/release.yml` now pins
  `pyinstaller==6.13.0` (commit `362e1cda`).
  Outstanding harness work:
  (a) make `release.yml` FAIL the Release-attach job when any declared
      arch is missing its installer. Today the Mac job ships its DMG
      to the GitHub Release even when the Windows job exits non-zero,
      which is the load-bearing reason this regression was invisible.
      Even a "Release attached at least one installer per declared
      arch" gate would have caught it on v0.1.31 instead of v0.1.32.
  (b) consider a `requirements-build.txt` (or equivalent in the
      workflow) covering pyinstaller + electron-builder + any future
      codegen tool, with pins bumped deliberately rather than picked
      up opportunistically each run.
  (c) a scheduled smoke-build on `main` (weekly?) would catch upstream
      regressions decoupled from the tag-release cadence, so a broken
      runner isn't discovered the day Mario tries to ship.

- [ ] **No E2E test for multi-window Firebase auth flows.**
  Discovered: 2026-05-12 (during the pre-Firebase legacy-code sweep)
  Impact: two distinct identity bugs in two months — IndexedDB cross-window
  bleed (2026-05-08: legacy window inherited the proper window's
  `auth.currentUser`) and the "no identity at all" state in legacy
  windows post-rollback (2026-05-12). Both were caught only by Mario
  manually opening two BrowserWindows and visually checking the
  IdentityBanner. The current renderer uses refresh-only IndexedDB in
  partitioned Chromium and binds profiles by UID. The focused
  `app/scripts/test-auth-persistence.mjs` tests separate partitions and
  identity restoration after a full Chromium restart using synthetic provider
  responses. Full multi-window Electron sign-in, navigation and binding
  remain untested together.
  Recommendation: a Playwright/Spectron Electron integration test
  that boots the app, signs in as user A in window 1, opens a second
  window via "Other profiles" → user B, signs in as user B, and
  asserts that each window's `IdentityBanner` shows the right
  identity and that `profile.current()` returns the matching directory ID.

- [ ] **No CI gate prevents committing the OAuth Client secret.**
  Discovered: 2026-05-02
  Impact: GitHub Secret Scanning catches the `GOCSPX-` prefix on push
  and triggers Google to auto-revoke within minutes. The damage is
  recoverable (re-issue the secret) but it WILL break signin in any
  in-flight build. The current defence is `app/.gitignore:15` plus the
  postinstall+CI scripts that route the value around source. A
  pre-commit hook (or repo-side server-hook) that hard-blocks any diff
  containing `GOCSPX-[A-Za-z0-9]` would catch a slip.
  Recommendation: a tiny pre-commit hook in `.git/hooks/pre-commit` or
  a `gitleaks`-style action in CI on PRs, configured to fail on any
  match against the Google client_secret regex.

- [ ] **Runtime RPC value/response schemas and dynamic kernel calls remain unproved.**
  Owner: Desktop/kernel contract tooling. The 2026-10-07 inventory and CI check
  parameter names and TypeScript argument/declared-return assignability. Engine
  value/return validation has no shared schema; `any`/`unknown` may mask drift.
  Forty-four of 91 current kernel call candidates have computed method names or variable payloads,
  and aliases outside the AST candidate names are not resolved. Extending this
  requires reviewed schema/dataflow coverage; the bounded hardening umbrella
  does not assert it complete. Inventory: `docs/rpc-contract-inventory.json`.

- [ ] **No CI for `engine/make lint`.**
  Discovered: 2026-05-02
  Impact: lint/typecheck violations slip through until the next
  session's manual run. Tonight a Black-reformat issue and a TS
  arity error were both caught only because /doc-startsession ran
  the smoke check.
  App typecheck is wired in `rpc-contracts.yml`; engine lint remains open.

- [ ] **The full engine pytest suite has no CI gate.**
  The 17 December 2026 full run has thousands of passing tests and hundreds of pre-existing failures
  ([results](execution-plans/2026-12-17-memory-list-rpc.md)). Focused suites run in `rpc-contracts.yml`
  and other dedicated workflows. The full suite's failures remain outside the release gate.
  Recommendation: restore the full suite to a clean baseline and run it in CI on every release.

## Oversized docs — reviewed

The mechanical gate names documents past `doc_max_lines` as an advisory. Each
one gets a verdict here once, and is never asked about again. `split` means
"cut it up and delete what no longer deserves to exist" and is work, so it
also gets an `Open` entry; `keep whole` carries its reason on the same line
and is a decision, not a deferral. The rule that decides: **split logs, never
split indexes.**

| doc | lines at review | verdict | date |
|---|---|---|---|
| docs/execution-plans/2026-12-03-memory-quality.md | 929 | keep whole — one operational plan for the shared qualification, installed acceptance and rollback | 2026-12-06 |
| docs/execution-plans/2026-11-20-main-is-the-hosted-line.md | 492 | keep whole — one hosted-line delivery and compatible recovery contract, read by milestone | 2026-11-24 |
| docs/execution-plans/2026-11-18-engine-owned-mail-sync.md | 429 | keep whole — one engine mail-sync delivery contract and acceptance, read by milestone | 2026-11-24 |
| docs/ipc-contract.md | 1218 | keep whole — it is the method index, retrieved by traversal; splitting it buys more reads, not fewer | 2026-08-26 |
| docs/execution-plans/proactive-task-open.md | 575 | keep whole — one workstream's argument, read end to end | 2026-08-26 |
| docs/execution-plans/cross-machine-transport.md | 428 | keep whole — one workstream's argument, read end to end | 2026-08-26 |
| docs/execution-plans/2026-09-30-pec-net-mailbox-integration.md | 410 | keep whole — one bounded mailbox rollout and its acceptance, read by section | 2026-10-08 |
| docs/execution-plans/2026-09-29-toward-sandbox.md | 3947 | split — prune obsolete rollout narrative and separate distinct operational subjects deliberately | 2026-10-04 |
| docs/remote-backend.md | 511 | keep whole — host operations index, read by section | 2026-10-04 |
| docs/execution-plans/2026-09-30-pec-net-mailbox-integration.md | 410 | keep whole — one mailbox-integration workstream and its acceptance record, read by section | 2026-10-07 |
| docs/sessions/60548d5d-5dd8-47d2-bdf0-0e2f21dce821-archive-mailboxes.md | 509 | keep whole — single historical work record, retrieved by section | 2026-11-30 |
| docs/execution-plans/2026-11-23-mailbox-drafts.md | 480 | keep whole — single historical work record, retrieved by section | 2026-11-30 |


| docs/briefs/2026-09-08-shared-company-memory-implementation.md | 598 | keep whole — one company-memory design argument, read by section | 2026-09-10 |
| docs/execution-plans/2026-09-23-gpt-live-engine-integration.md | 449 | keep whole — one bounded four-milestone plan and its acceptance evidence, read by section | 2026-09-24 |
| docs/execution-plans/2026-09-27-cafe124-voice-daemon.md | 430 | keep whole — one supervised deployment and acceptance record, read by section | 2026-09-27 |

| docs/sessions/60548d5d-5dd8-47d2-bdf0-0e2f21dce821.md | 503 | split — prune obsolete session-log material through the owning reconciliation workflow | 2026-10-01 |

- **OPEN (2026-10-01):** The oversized session record above needs deliberate
  pruning by its owning workflow; this documentation close records the gate's
  size advisory and does not edit or inspect that session's content.

- **OPEN (2026-10-04):** The sandbox plan above needs deliberate narrative
  pruning and subject-level separation; recording its size verdict does not
  begin that separate workstream.

## Resolved

- RPC signature enforcement includes `llm.models(provider?)` (2026-10-07).
- RPC secret-redaction/registry checks, task transport contracts, app typecheck
  and bounded payload/type inventory are wired in `rpc-contracts.yml`
  (2026-10-07). Local commands pass; remote CI execution is not certified here.

## OpenRouter catalog recovery

- **OPEN (2026-09-13):** ModelPolicy invalidates its catalog on a connection event,
  but an in-place Settings reload with identical values does not retrigger its
  fetch effect. Reopening Settings recovers. Add an explicit reload generation
  and a component regression for identical-value refresh; retain stale-catalog
  rejection during disconnect/account changes.

## RPC catalog parameter declaration

- **RESOLVED (2026-10-07):** `llm.models(provider?)` is declared in
  `usage_queries.py`. The registry-wide boundary gate passes with zero open
  methods; unknown catalog keys receive `-32602`.
