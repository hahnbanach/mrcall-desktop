---
description: |
  JSON-RPC method surface between the Electron app (client) and the
  Python sidecar (server): method names, accepted parameters, payload
  shapes, notification streams, and the dispatch-boundary rules that
  decide what gets refused. The engine's registry is the authority; this
  file describes its principal contracts and must be re-checked against it whenever a
  method or a parameter changes.
---

# IPC Contract — Engine ↔ App

The assembled registry is the authority. The mailbox draft methods below are
installed on the seven hosted engines. They supersede the
private-row draft surface; retired publication/exact-pair methods refuse instead
of recreating a private copy. The historical index remains dated and partial.
The separately unreleased contextual-email fields described below must be checked
against the selected build; this candidate does not activate their enrollment.

## Voice agent configuration (M2)

The existing authenticated owner WebSocket exposes `voice.config.get()` and
`voice.config.update(owner_uid, space_id, expected_revision, config)` to
cs-kernel's `cs rpc` client. Responses contain the binding, revision,
`binding_valid` and settings; credentials and the company memory key are never
returned. Updates replace the complete configuration with revision checking.
`voice.status()` distinguishes `configured_enabled` from current `calls_available`.
The opt-in M3 daemon reports `runtime: "engine_listener"`; ordinary daemons report
`runtime: "not_integrated"` and cannot receive voice calls. Availability considers
current configuration, call allowance and engine budget. Configuration updates do
not reset the M1 ledger or expand its original admission limits.
Schema, errors, selected sentence permissions and operator examples:
[voice configuration contract](../engine/docs/features/voice-agent-configuration.md).
The isolated telephone runtime is described in the configuration contract.

## Company task assignments (local integration)

The new company subtype uses `tasks.assignment.*`, separately from private
ordinary/Qonto `tasks.*` rows. Local transport and kernel verification are
recorded in the [delivery plan](execution-plans/2026-10-08-explicit-task-assignment.md).

| Method | Parameters | Result |
|---|---|---|
| `tasks.assignment.list` | none | Versioned authenticated company rows with completeness. |
| `tasks.assignment.get` | `thread_key` | Current task or authoritative absence, with retained events. |
| `tasks.assignment.project` | `thread_key, operator_origin?, operator_origin_version?` | Exact-thread state, completeness, held action and source/closed audit. |
| `tasks.assignment.reply_evidence` | `source_id, thread_key` | Owner-scoped live Sent candidate/automatic/unknown metadata; no body or credentials. |
| `tasks.assignment.preview` | `operation, thread_key, expected_revision, assignee_uid?, task_id?, reason?, handled_ref?, source_id?` | Exact unsigned short-lived intent derived from verified actor/company. |
| `tasks.assignment.commit` | `intent, grant` | Exact acknowledged receipt after independent signature, membership and revision checks. |

Assignment refusals use safe typed JSON-RPC errors, including revision conflict;
lookup failure never becomes a successful empty ownership ledger. Generic chat
approval and ordinary caller audit text cannot authorize these writes. The
[assignment contract](../engine/docs/features/task-assignment.md) specifies fixed
privileged trust/signing paths, source-owner close coverage and rollback.

Scoped kernel composition negotiates `assignment_draft_policy: 1` before
`chat.send(..., assignment_thread_key, assignment_policy_version=1)`. The engine
must enforce the exact thread and fresh nonheld authority at the actual draft
write. Scoped turns refuse other mutation effects, including sends. The local
contextual-email candidate below additionally guards unscoped replies; finance
and genuinely source-free composition retain their domain policies. Local
fixture acceptance does not establish deployed-client support.

## Contextual email policy — unreleased candidate

`system.capabilities` additionally returns `contextual_email_policy: 1` in the
local candidate. This capability covers source-bound draft creation/update and
final engine transport admission; `assignment_draft_policy: 1` alone does not.
The installed mailbox candidate keeps scoped assignment admission. The operator
kernel delegates reply composition and draft effects to the engine through
`drafts.compose_reply`: a person's request needs `person_reply: 1`, a scheduled
one `mailbox_reply: 1`. Contextual-email enrollment remains unreleased.
See the [mailbox delivery plan](execution-plans/2026-11-23-mailbox-drafts.md)
for the installed engine and clone identities.

`chat.send` accepts optional `email_context` plus
`contextual_email_policy_version=1`. The context is a nonempty object with one or
more of the following nonempty identifiers; unknown keys refuse:

| Field | Meaning |
|---|---|
| `thread_key` | Exact RFC conversation root; the actual effect still requires an exact original source target. |
| `source_email_id` | Original email ID resolved in the authenticated owner's private store. |
| `target_message_id` | Exact original RFC Message-ID, resolved in that same store. |
| `draft_id` | In the separately unreleased contextual-email candidate, a persisted private draft identity. The mailbox candidate uses opaque native handles through its own methods below. |

All supplied source identities must agree. A version without context, or context
without the supported version, refuses. Explicit context cannot contradict
known `context.email_id`, task sources or another active binding. A genuinely
source-free draft remains standalone; a known reply cannot drop headers to
become standalone. This context restricts effects and grants no assignment or
send authority. Existing approval and request-read-only policies still apply.

Chat, email-backed ordinary tasks and executor hops retain known source context.
The mailbox candidate reserves operation identity before checking current company
authority under the writer guard for the provider effect. Current native MIME
provides the editable draft state; old private rows cannot authorize sending. Enrollment and source-free semantic limits are in the
[assignment contract](../engine/docs/features/task-assignment.md#contextual-email-enforcement--unreleased-development).
The source-level [RPC inventory](rpc-contract-inventory.json) records the
registry signatures and the checked preload, renderer and kernel call sites.
Its generation command and coverage limits are below.

## Transports

Transport: JSON-RPC 2.0, transport-agnostic on the engine side
(`engine/zylch/rpc/dispatch.py` parses one frame and routes it; the
read/write of bytes is the adapter's job). Two adapters:

- **Local (default)** — line-delimited over stdio. Main spawns the sidecar
  (`engine/zylch/rpc/server.py`) and bridges renderer calls through
  `ipcMain.handle('rpc:call', method, params, timeout)`. Client:
  `app/src/main/sidecar.ts` (`StdioRpcClient`).
- **Remote (cross-machine, Phase 2)** — one JSON object per WebSocket TEXT
  message, against an engine running `zylch -p <uid> serve --ws HOST:PORT`
  (loopback + SSH tunnel) or `serve --unix /run/mrcalld/<uid>.sock` — the
  production multi-profile deploy, where Caddy routes `/ws/<uid>` to the per-uid
  socket (see [`remote-backend.md`](remote-backend.md))
  (`engine/zylch/rpc/server_ws.py`). The upgrade carries `Authorization:
  Bearer <firebaseIdToken>`; the engine verifies it (RS256) and gates
  `token.sub == profile OWNER_ID`, rejecting with HTTP **401** (no/invalid
  token) or **403** (valid token, wrong owner). Token renewal via
  `auth.refresh`; expiry closes the socket with code **4401**. Client:
  `app/src/main/wsRpcClient.ts` (`WebSocketRpcClient`). The two clients
  share the `RpcClient` interface (`app/src/main/rpcClient.ts`) so main is
  transport-agnostic; the choice is per-installation
  (`~/.zylch/backend-config.json`).

The method surface, payload shapes, and notification streams below are
**identical across both transports** — only the framing differs.

- **Server**: `engine/zylch/rpc/methods.py` assembles the `METHODS` dispatch table from its local and per-domain registrations. A duplicate method name raises at import.
- **Client**: `app/src/preload/index.ts` exposes `window.zylch.*` to the renderer; `app/src/main/` brokers stdio or WebSocket.
- **Owner identity**: calls resolve profile ownership server-side. Legacy ordinary task owner IDs are mailbox emails; company assignments derive stable actor UIDs from verified Firebase identity. Neither is a caller-selected assignee field.

**Coverage.** The assembled `METHODS` registry is authoritative. The index below
is a dated reference, with later additions described in their owning sections;
it does not claim exhaustive coverage of the current registry. Re-derive live
signatures with the verification procedure below before changing a caller.

## Conventions

- Method names use dot-namespacing: `<domain>.<verb>` (`tasks.complete`, `emails.archive`, `update.run`).
- Payloads are JSON objects. Optional params are documented with `?`.
- Notifications use `<method>.<event>` (`tasks.solve.event`, `update.run.progress`).
- Errors are returned as `{ ok: false, error: string }` for "expected" failures (task not found, validation) and as JSON-RPC `error` objects for unexpected exceptions.
- Owner-scoped calls do NOT carry `owner_id` — the server resolves it from the active profile lock.

## Parameter contract — what the dispatcher refuses

Repeated JSON object keys cause a parse error (`-32700`) before dispatch.

Since 2026-08-03 the dispatch boundary validates parameters *before* the
handler runs (`engine/zylch/rpc/dispatch.py`, rules in
`engine/zylch/rpc/param_spec.py`). Two refusals, both JSON-RPC
**`-32602`** (`INVALID_PARAMS`), both raised with the offending names in
the message:

| Condition | Response |
|---|---|
| The call carries a parameter the method does not accept | `-32602 Unknown parameter(s) for <method>: <names>` |
| The call omits a parameter the method cannot do without | `-32602 Missing required parameter(s) for <method>: <names>` |

This is a **behaviour change for existing clients**. Before the gate, an
unrecognised parameter was silently dropped: `tasks.list(status="open")`
returned every task and looked like a filtered list, and a genuinely
missing required param surfaced as a `-32603` `ValueError` from inside
the handler. A client that was passing junk now gets a hard refusal.

**Where the accepted set comes from.** Not from a hand-maintained table —
from the handler's own docstring, whose first line is its signature:

```python
async def tasks_complete(params, notify):
    """tasks.complete(task_id, note?, actor?, why?) -> {ok: bool}."""
```

`param_spec.build_registry()` parses that once at import over every
registered method. A bare name is **required**; a name with `?` or a
`=default` is optional. If a signature cannot be parsed (a placeholder
like `…fields` rather than identifiers) the method is marked *open* and
no unknown-key check runs for it — a visible gap rather than a guess.
Every current registered method has a checkable declaration, including
`llm.models(provider?)`; unknown catalog parameters are refused with `-32602`.
An open method still fails the registry-wide regression gate.

**The required mark carries an obligation.** A parameter may be declared
required only where the handler genuinely cannot proceed — where it
*raises*. Where the handler can answer instead (an empty result, an
`{ok: false}` the caller can render), the parameter stays optional and
must carry `?`. Promoting such a parameter to required would turn an
answer the engine has always given into a `-32602` for every independent
consumer relying on the default.

**Enforcement.** `engine/tests/rpc/test_contract_boundaries.py` holds the
gate: every method must declare a checkable signature; required must be a
subset of accepted; every method must answer its documented minimal
payload through the real `dispatch_raw` (an internal `-32603` does not
count as an answer), except `whatsapp.connect` whose interactive/native
connection is explicitly exempt; required-ness is proven leave-one-out over
non-exempt methods; and every `window.zylch.*` binding in
`app/src/preload/index.ts` must resolve to a registered engine method.
`.github/workflows/rpc-contracts.yml` runs this suite, task lifecycle/transport
checks, app typecheck and `npm run test:rpc-contracts` on relevant pushes/PRs.
The latter uses the TypeScript checker to compare preload payload keys with
engine accepted/required names and renderer arguments/declared returns with
preload declarations. `npm run inventory:rpc` regenerates
[rpc-contract-inventory.json](rpc-contract-inventory.json). Both commands accept
`ENGINE_PYTHON` and `CS_KERNEL_ROOT`. The dev97 inventory uses the engine
registry and app caller source at `0b8ec0bd813f8d26e628a3bccfd4e5ab966302ca`
in the release worktree, and the frozen cs-kernel v0.82.0 worktree at
`48075a761f95ee22bd870ae23a5fc3b95d0b4e34` for `CS_KERNEL_ROOT`, with
TypeScript 5.9.3. The generator and its negative proofs cover 175 engine
methods, 93 preload calls, 121 renderer methods and 125 kernel call candidates.
Of the kernel calls, 67 have unresolved methods or dynamic payloads.
The inventory records dynamic kernel call sites and extraction limits.
Shared runtime value and return validation remains outside this check, along
with unresolved Python aliases/dataflow and values covered by `any`/`unknown`.
Local task transport checks exercise subprocess stdin/stdout and the production
WebSocket handler with fixture claims; they do not verify Firebase handshake,
CLI initialization, packaged sidecars or deployed profiles.

**Secret redaction.** The dispatcher's DEBUG `params=` line is recursively
redacted before it is written: exact names (`token`, `password`, `secret`,
`session`, `key`, `credential`…) plus the `*_token` / `*_key` /
`*_secret` / `*_password` compounds. This matters because stderr feeds
the renderer's narration pipeline, which forwards to the LLM proxy — an
unredacted Firebase `id_token` reached Anthropic's request logs that way
once. One asserted carve-out: `agents.get_prompt(key=…)` names a prompt,
not a secret, and stays readable at top level only.

## Methods

> **Return-shape quick reference — the wrapper key is NOT uniform.**
> Most list-style methods wrap their array under a domain key, but five
> return a **bare array** and the two email-list families use *different*
> keys (`threads` vs `emails`). Parsing the wrong key silently yields zero
> rows — it cost a debugging session on the mrcall-cs (support@) side on
> 2026-06-17. Verified against `methods.py` + `campaign_actions.py`:
>
> | Method(s) | Returns |
> |---|---|
> | `emails.search`, `emails.list_inbox`, `emails.list_sent` | `{ threads: InboxThread[] }` (thread *summaries*) |
> | `emails.list_by_thread` | `{ emails: Email[] }` (full *messages*, chronological) — **`emails`, not `threads`** |
> | `tasks.list`, `tasks.list_by_thread`, `drafts.list`, `campaign.list`, `campaign.contacts` | a **bare array** `[...]` (no wrapper object) |
> | `campaign.create`, `campaign.add_contact` | the row dict; `campaign.update_contact` → `{ ok, contact }` |
> | `mrcall.search_businesses`, `mrcall.list_my_businesses` | `{ businesses: CrmBusiness[], role }` |
> | `settings.get` | `{ values: {KEY: string} }` (secrets masked `"<set>"`); `settings.update` → `{ ok, applied, skipped_unchanged }`; `settings.schema` → `{ fields: [...] }` |
> | `account.who_am_i` | `{ signed_in, uid?, email?, expires_at_ms? }` |
> | mutations (`tasks.complete/reopen/pin/skip`, `emails.pin/mark_read`, `chat.approve`) | `{ ok: boolean, … }` |

### Historical method index

Methods recorded in this index, with the parameters it declares and the shape it
returns. `?` and `=default` mark optional parameters; everything else is
required and its absence is a `-32602`. Transcribed from the engine
registry on 2026-08-15 (65 methods), plus `emails.needs_reply` added
2026-08-26 and the six `mailboxes.*` methods added 2026-09-30 (72 methods).

**`account.*`**

| Method | Declared parameters | Returns |
|---|---|---|
| `account.balance` | — | {balance_credits, balance_micro_usd, ...} |
| `account.set_firebase_token` | `uid, id_token, expires_at_ms, email?, refresh_token?` | {ok} |
| `account.sign_out` | — | {ok} |
| `account.who_am_i` | — | {signed_in, uid?, email?, expires_at_ms?} |

**`agents.*`**

| Method | Declared parameters | Returns |
|---|---|---|
| `agents.get_prompt` | `key="task_email"` | {ok, key, prompt} |
| `agents.train_all` | — | {ok, results} |

**`auth.*`**

| Method | Declared parameters | Returns |
|---|---|---|
| `auth.refresh` | `id_token, refresh_token?` | {ok, uid, expires_at_ms} |

**`campaign.*`**

| Method | Declared parameters | Returns |
|---|---|---|
| `campaign.add_contact` | `campaign_id, email, uid?, stratum?, verdict?, language?, dossier?, draft_subject?, draft_body?, draft_body_format?, draft_cc?, draft_request_key?, state?, message_id?` | contact dict |
| `campaign.contacts` | `campaign_id, state?` | list of contact dicts |
| `campaign.create` | `name, brief?` | campaign dict |
| `campaign.list` | — | list of campaigns with contact/state counts |
| `campaign.update_contact` | `contact_id, uid?, stratum?, verdict?, language?, dossier?, draft_subject?, draft_body?, draft_body_format?, draft_cc?, draft_request_key?, state?, message_id?` | {ok, contact} |

**`chat.*`**

| Method | Declared parameters | Returns |
|---|---|---|
| `chat.approve` | `tool_use_id, mode?, approved?, edited_input?` | {ok: true} |
| `chat.send` | `message, conversation_history=[], conversation_id="general", context={}, email_context?, contextual_email_policy_version?` | ChatService result dict; candidate contextual fields described above |

**`drafts.*`**

| Method | Declared parameters | Returns |
|---|---|---|
| `drafts.discard` | `draft_id` | {ok, discarded, draft_id, reason?} |
| `drafts.list` | `status?` | list of draft dicts |

**`emails.*`**

A message is the user's (user-sent, ours) when its `from_email` equals,
case-insensitively, the primary `EMAIL_ADDRESS`, an address in
`EMAIL_ALIASES`, or the address of an active mailbox
(`engine/zylch/email/identity.py:user_addresses`); `emails.needs_reply`
and `is_user_sent` use only the primary and active mailbox addresses,
because a declared alias is not verified by a connection. A colleague on
the same domain is never the user. `COLLEAGUE_ADDRESSES` is an optional
comma-separated list of exact addresses, compared case-insensitively. It can
be set via `settings.update`. Rows from these senders expose `is_colleague: true`
in `emails.list_by_thread` and are excluded from `emails.needs_reply` and
scheduled inbound coverage. The setting does not establish a sending identity.
`scheduled_colleague_answers: 1` advertises support for the roster and its final
provider-backed answer check before a scheduled mailbox effect. A newly proved
answer returns `answered` with `effect_certainty: not-dispatched`. Activate the
roster only when the scheduled caller and every configured engine support it.
An active caller roster binds `drafts.compose_reply` to its lowercase hexadecimal
SHA-256 digest (`colleague_roster_sha256`) of the sorted normalized address set,
encoded as compact ASCII JSON and hashed as UTF-8 bytes. The engine verifies the
digest at admission and retains the roster for the final mailbox-effect check.
Disagreement or a subsequent roster change returns `colleague_roster_mismatch`
with `ok: false` and `effect_certainty: not-dispatched`. Recovery of an already
admitted operation does not require the current roster to match.

Every row belongs to one mailbox (`mailbox_id`, see `mailboxes.*`); rows
of a removed mailbox are absent from every list, search and count. A
message delivered to two mailboxes is two rows (one per mailbox).
`emails.list_by_thread` returns the physical rows matching the requested
thread ID in chronological order. Copies with different stored thread IDs
remain in their respective threads. Engines advertising `scheduled_copy_reads: 1` support
the strict scheduled origin pair on thread, reply-need and assignment projection
reads. The marked scope groups eligible copies for draft preparation, preserving
primary-source checks and positive or incomplete peer evidence. Unmarked reads
retain their copy scope and ordering, with the colleague metadata and classification
described above. `scheduled_projection_parallelism: 4`
advertises independent marked-root observation scopes. Each projection retains its current
provider and ownership verification; unmarked callers keep the existing scope.

| Method | Declared parameters | Returns |
|---|---|---|
| `emails.archive` | `thread_id` | {ok, archived, mailboxes: [{mailbox_id, attempted, moved, error}]} |
| `emails.delete` | `thread_id` | {ok, deleted} |
| `emails.list_by_thread` | `thread_id, operator_origin?, operator_origin_version?` | {"emails": [...]} — rows carry `mailbox_id`, `mailbox_address`, `original_message_id`, `pec_markers` |
| `emails.list_inbox` | `limit=50, offset=0, mailbox_id?` | {"threads": [...]} — summaries carry `mailbox_ids` |
| `emails.list_sent` | `limit=50, offset=0, mailbox_id?` | {"threads": [...]} — summaries carry `mailbox_ids` |
| `emails.mark_read` | `thread_id` | {ok, affected} |
| `emails.needs_reply` | `thread_ids, operator_origin?, operator_origin_version?` | {"threads": {tid: {...}}, asked, note} |
| `emails.pin` | `thread_id, pinned: bool` | {ok, affected} |
| `emails.search` | `query?, folder='inbox', limit=50, offset=0, mailbox_id?` | {"threads": [...]} — summaries carry `mailbox_ids` |

`mailbox_id` on the three listers restricts the rows to that mailbox (the
threads as that mailbox sees them); without it every active mailbox
contributes. `mailbox_ids` lists the mailboxes holding rows of the
thread. On `emails.list_by_thread` rows, `original_message_id` and
`pec_markers` (`{kind: transport|receipt|anomaly, receipt_type,
reference_message_id, headers}`) are non-null only on PEC rows. For a
transport envelope and for an anomaly wrapper (the "busta di anomalia"
that delivers an ordinary, non-certified message to a PEC mailbox) the
row's identity (`id`, Message-ID) is the provider's envelope, the content
(sender, subject, body, attachments, threading) is the wrapped original's,
and a reply threads on `original_message_id`; `kind: anomaly` says the
message was not certified. A receipt, and an envelope without a wrapped
original, keep the provider as sender.

**`mailboxes.*`**

The profile's IMAP mailboxes. The primary is the sign-up address configured
in Settings (`EMAIL_ADDRESS`, `EMAIL_PASSWORD`, hosts in `.env`) and is
read-only here; additional mailboxes are added, tested, changed and removed
through these methods, their passwords encrypted under the profile's
`MAILBOX_SECRET_KEY` (never a Settings key, never returned, never echoed).
Refusals are answers (`{ok: false, status, message}`), not errors.

| Method | Declared parameters | Returns |
|---|---|---|
| `mailboxes.add` | `address, password, imap_host?, imap_port?, smtp_host?, smtp_port?, preset?` | {ok, status, message?, mailbox?} |
| `mailboxes.list` | — | {mailboxes: [{id, address, imap_host, imap_port, smtp_host, smtp_port, preset, is_primary, configured, state, last_sync_at, last_error, created_at}]} |
| `mailboxes.presets` | — | {presets: [{id, label, domains, imap_host, imap_port, imap_security, smtp_host, smtp_port, smtp_security, username, password_label}]} |
| `mailboxes.remove` | `mailbox_id` | {ok, status, message?, mailbox?} |
| `mailboxes.test` | `address, password, imap_host?, imap_port?, smtp_host?, smtp_port?` | {ok, status, message} |
| `mailboxes.update` | `mailbox_id, imap_host?, imap_port?, smtp_host?, smtp_port?, password?, preset?` | {ok, status, message?, mailbox?} |

`mailboxes.list` returns every active mailbox, the primary first, without
secrets; `configured` is false for a primary whose address or
`EMAIL_PASSWORD` is empty and for an additional mailbox without a stored
password; `state` is `ok` (last sync succeeded), `error` (`last_error`
set, the message names the failure) or `never`. `mailboxes.presets` is the
engine's provider table plus `PEC.net (Register.it)` (`imap.pec-email.com:993`
SSL, `smtp.pec-email.com:465` SSL, username = full address, password label
"PEC mailbox password"). `mailboxes.test` logs in, LISTs, opens INBOX
read-only and the Sent and archive folders discovery finds (absent ones
count as absent) and answers `status` `ok`, `auth`, `unreachable`, `tls`,
`folder` (a found folder cannot be selected) or `invalid` (an address
without `@`, an unusable port); nothing is stored, and no message ever
carries the password. `mailboxes.add` runs that test first and refuses on
its failure with the same `status`, refuses an active duplicate address —
compared case-insensitively, the primary's included — with `duplicate`,
answers `secret` when the profile's key cannot be written or the password
cannot be stored, and revives a removed row with its id, rows and cursors.
`mailboxes.update` re-tests when a host, port or password changes (same
statuses as the test, plus `secret`), answers `unknown` for an id without
an active row and `primary` for the primary. `mailboxes.remove` sets
`removed_at` (rows, cursors and extracted memory are kept; the sync stops
covering it) and answers `unknown` or `primary` the same way.

Complete `status` set per method: `test` → `ok | auth | unreachable | tls |
folder | invalid`; `add` → those plus `duplicate | secret`; `update` → `ok |
auth | unreachable | tls | folder | invalid | secret | unknown | primary`;
`remove` → `ok | unknown | primary`.

**`google.*`**

| Method | Declared parameters | Returns |
|---|---|---|
| `google.calendar.cancel` | — | {cancelled} |
| `google.calendar.connect` | — | {ok, email, scope} |
| `google.calendar.disconnect` | — | {ok} |
| `google.calendar.status` | — | {connected, signed_in, email?} |

**`memory.*`**

| Method | Declared parameters | Returns |
|---|---|---|
| `memory.key_mint` | — | {key, minted} — ensure this profile has a company memory key and return it in clear (the show-once moment after account creation); `minted` is false when the engine already minted one at first boot |
| `memory.key_validate` | `key` | {well_formed, reason} — shape check (22 URL-safe base64 chars, 128 bits); never raises for a bad key |
| `memory.status` | — | {has_key, available, reason, joining?, joining_reason?, self_notion?, blob_count?, fact_count?, contributors?} — whether this profile's memory is usable and why not; sizes when it is; `joining` when a join fence holds the company (its writes are refused meanwhile), never the destination. Never a path |
| `memory.list` | `kind?, cursor?, limit?` | {available, reason, kind, records, next_cursor, counts, held_back_rules, mutation_seq} — one page of the people and companies in this profile's company memory, full text, ascending id; `kind` `person`/`company`, absent = every record; `counts` covers the whole population; working rules filed among them are held back and only counted; free and read-only. Capability `memory_list` |
| `memory.join_preview` | `key?` | {well_formed, exists, reason, self_notion?, blob_count?, fact_count?, contributors?} — the echo before a join; creates nothing, an unknown key answers `exists: false` |
| `memory.join` | `key?` | {ok, reason?, blocking?, already?, merged?, …summary} — import this profile's memory into the store the key names under a join fence, write the key, rebind the running engine. Refused with `blocking` (one `{event_id, state, source_ref, verb}` per operation, `verb` an engine CLI command) while this profile's memory work in its current company is unsettled; never drains or pays. The ONLY write path for `MEMORY_KEY` (`settings.update` refuses it) |
| `memory.reconsolidate_now` | — | the consolidation summary; `skipped: true, reason: "another engine is sweeping"` when another daemon holds the company's sweep lock |
| `memory.restore_version` | `blob_id?, version_id?` | {ok, blob?, version_id?, reason?} — bring one memory blob back to a version `blob_versions` retained for it; mechanical, no model, the text it replaces is retained first. `{ok: false, reason}` for a missing id, a version of another blob, or a blob this profile cannot see |

**`mrcall.*`**

| Method | Declared parameters | Returns |
|---|---|---|
| `mrcall.list_my_businesses` | `offset?, limit?` | {businesses, role} |
| `mrcall.search_businesses` | `businessId?, name?, surname?, companyName?, nickname?, businessPhoneNumber?, emailAddress?, vatId?, address?, countryAlpha2?, subscriptionStatus?, offset?, limit?` | {businesses, role} |

**`narration.*`**

| Method | Declared parameters | Returns |
|---|---|---|
| `narration.predict` | `message?, context=""` | {"text": str} |
| `narration.summarize` | `lines?, context=""` | {"text": str} |

**`qonto.*`**

Native bank methods and the additive managed finance-history contract are in
[Qonto IPC](qonto-ipc.md), with verification and rollout limits in its linked plan.

**`profiles.*`**

| Method | Declared parameters | Returns |
|---|---|---|
| `profiles.create` | `email, values` | {ok, profile} \| error |

**`settings.*`**

| Method | Declared parameters | Returns |
|---|---|---|
| `settings.get` | — | {values: {KEY: string}, ignored?: {KEY: reason}} — the active profile's `.env`, secrets masked; `ignored` only on a hosted engine |
| `settings.get_secret` | `key` | {key, value} — ONE secret field in clear; refuses a key that is not a secret. The desktop reads the company memory key back through this (the Settings memory card); `cs init` reads mail credentials |
| `settings.schema` | — | {fields: [...]} — field descriptors, no values |
| `settings.update` | `updates: {key: value}` | {ok, applied, skipped_unchanged} |

**`setup.*`**

| Method | Declared parameters | Returns |
|---|---|---|
| `setup.state` | — | current onboarding state |

**`sms.*`**

| Method | Declared parameters | Returns |
|---|---|---|
| `sms.get_sender` | — | {sender, business_id} \| {error: 'auth_expired'} |
| `sms.set_sender` | `sender` | {sender, business_id} \| {error: 'auth_expired'} |

**`sync.*`**

| Method | Declared parameters | Returns |
|---|---|---|
| `sync.run` | `days_back?`, `scope?` | result dict |

**`tasks.*`**

| Method | Declared parameters | Returns |
|---|---|---|
| `tasks.complete` | `task_id, note?, actor?, why?` | {ok: bool} |
| `tasks.create` | `contact_email, title, event_id, event_type="email", contact_name?, contact_phone?, urgency?, reason?, suggested_action?, action_required=True, channel?, sources?, reopen_if_closed=False` | {ok, task_id, created, reopened} \| {ok: false, closed: true, …} |
| `tasks.dedup_now` | — | summary dict |
| `tasks.get` | `task_id` | task dict \| null |
| `tasks.list` | `include_completed=False, include_skipped=False, limit=200, due_filter="all"` | list of task dicts |
| `tasks.list_by_thread` | `thread_id` | list of task dicts |
| `tasks.pin` | `task_id, pinned: bool` | {ok: bool} |
| `tasks.reanalyze` | `task_id` | {ok, action, reason, task_id} |
| `tasks.reopen` | `task_id` | {ok: bool} |
| `tasks.skip` | `task_id` | {ok: bool} |
| `tasks.snooze` | `task_id, due_at?, days?, actor?, why?` | {ok, due_at, …} |
| `tasks.solve` | `task_id, instructions=""` | streams `tasks.solve.event` notifications; pauses on tool approval (waits for tasks.solve.approve). Returns {ok, result} when done |
| `tasks.solve.approve` | `tool_use_id, approved?, edited_input=None` | {ok: bool}, or {ok: false, error: "no active solve"} |
| `tasks.solve.cancel` | `task_id?` | {ok: true, task_id} with an id; {ok: true, cancelled_pending} without; {ok: false, error} if there is nothing to cancel |
| `tasks.topic_dedup_now` | — | summary dict |

**`update.*`**

| Method | Declared parameters | Returns |
|---|---|---|
| `update.run` | — | {success, busy, summary, errors, updated_tasks} — a DIFF summary |

**`usage.*`**

| Method | Declared parameters | Returns |
|---|---|---|
| `usage.today` | — | today's spend snapshot + per-call-site breakdown |

**`whatsapp.*`**

| Method | Declared parameters | Returns |
|---|---|---|
| `whatsapp.cancel` | — | {cancelled} |
| `whatsapp.connect` | — | {ok: bool, jid?: str, reason?: str} |
| `whatsapp.disconnect` | `forget_session=False` | {ok} |
| `whatsapp.list_messages` | `chat_jid?, limit=200, offset=0` | {messages} |
| `whatsapp.list_threads` | `limit=200, offset=0` | {threads: [...]} |
| `whatsapp.search_messages` | `query?, limit=200` | {threads, query} |
| `whatsapp.send_message` | `chat_jid?, text?` | {ok, message?, error?} |
| `whatsapp.status` | — | {connected, has_session, jid?, refused?} — `refused: "client_outdated"` when WhatsApp turns this client version away (405); only an engine update reconnects |
| `whatsapp.sync` | — | {ok, contacts?, groups?, lid?, error?} — re-pulls what a linked device may ask for; never message history |

### Notification streams

Ten server→client notifications exist. They carry no `id` and expect no
response; the renderer subscribes through `rpc:notification` in the
preload bridge.

| Notification | Emitted by | When |
|---|---|---|
| `engine.ready` | `rpc/server.py` | Sidecar finished booting. **stdio only** — the WS server does not emit it; the client synthesises the ready signal when the socket reaches OPEN. |
| `sync.progress` | `rpc/setup.py` | Per-stage progress during `sync.run`. |
| `update.progress` | `rpc/methods.py` | Per-stage progress during `update.run`. |
| `agents.train.progress` | `rpc/agents.py` | Between the three trainers during `agents.train_all`. |
| `tasks.solve.event` | `rpc/methods.py` | The solve stream — see the dedicated section below. |
| `chat.context` | `rpc/methods.py` | Context the chat turn assembled, pushed mid-`chat.send`. |
| `chat.pending_approval` | `rpc/methods.py` | A destructive tool needs approval; the turn blocks until `chat.approve`. |
| `whatsapp.qr_ready` | `rpc/whatsapp_actions.py` | First QR payload of a `whatsapp.connect` (base64 PNG when `segno` is available, raw text otherwise). |
| `whatsapp.threads.changed` | `rpc/whatsapp_actions.py` | New inbound WhatsApp traffic landed — see the dedicated section below. |
| `google.calendar.auth_url_ready` | `rpc/google_actions.py` | Consent URL for an in-flight `google.calendar.connect`, published *before* the await so the renderer can `shell.openExternal` without racing. |

### `tasks.complete(task_id, note?, actor?, why?)`

| Param | Type | Required | Notes |
|-------|------|----------|-------|
| `task_id` | string | yes | TaskItem UUID |
| `note` | string \| null | no | Optional free-text closing reason. Stored on `task_items.close_note`. **Display-only — never injected into the task-detection prompt or any other LLM context.** Whitespace-only notes are stored as NULL. |
| `actor` | string \| null | no | Caller-supplied audit label, default `human`; external operator paths use `operator`. Stored in `task_items.close_actor`. It does not authenticate human presence or authorize company assignments. A non-string raises. |
| `why` | string \| null | no | The audit reason, distinct from the display `note`; falls back to `note` when omitted. A non-string raises. |

Returns `{ ok: boolean }`.

A close records caller-supplied actor and reason using the same audit convention
as `tasks.snooze`; the default actor is `human`. It can be reversed through
`tasks.reopen`. Each successful close appends note, actor and reason as a separate
entry to `sources.closes[]`; both reopen paths and conflicting `tasks.create`
upserts retain that history. These labels are audit text, not verified human
provenance.

When `note` is `None`, storage falls back to a supplied `why` for the display
close note. An automated caller's reason can therefore become display text;
`note=None` does not establish human authorship of the reason.

### `tasks.reopen(task_id)`

Returns `{ ok: boolean }`. Clears `completed_at` AND `close_note` so a
reopened task starts fresh.

### `tasks.snooze(task_id, due_at?, days?, actor?, why?)`

Park an OPEN task until a moment in the future — the "call me back in N
days" the ledger never had. Give **exactly one** of:

| Param | Type | Notes |
|---|---|---|
| `due_at` | int | Absolute epoch seconds, UTC. |
| `days` | number | Relative to now. `3` = three days out; `0` or negative makes the task actionable again immediately. |
| `actor` / `why` | string | Same audit convention as `tasks.complete`; recorded on the task's snooze history (`sources.snoozes[]`). Defaults: `human`, and a "snoozed by the user from the desktop Tasks view" reason. |

A snooze is **not** a close. The task stays open with its urgency intact;
it merely drops out of `tasks.list(due_filter="due_now")`, out of the F4
reanalyze sweep, and out of reach of the phone age-close until it comes
due. Returns `{ok, due_at, …}`, or `{ok: false, error}` for a missing or
already-closed task — reviving a closed task is `tasks.reopen`'s job.

### `tasks.get(task_id)`

One task by primary key, **open or closed**. The row is the full record:
`completed_at`, `close_note` and the `close_actor` audit column are
included, so a caller can tell an open task from a closed one and inspect the
caller-supplied close label. `due_at` (epoch seconds, NULL when the
task is actionable now) comes back too, so a parked task is
distinguishable from a pending one.

Returns `null` — not an error — when no task with that id belongs to the
owner. "Does this task still exist?" is a legitimate question with a
legitimate negative answer.

### `tasks.create(contact_email, title, event_id, …)`

Record a task the engine's own detection pipeline never created (e.g. a
mail it did not see). Wraps the same `storage.store_task_item` the
detection pipeline writes, so the task lives in the normal ledger and its
lifecycle works normally. **Idempotent**: upsert on
`(owner_id, event_type, event_id)`, so re-creating the same event is a
no-op update, never a duplicate.

Optional beyond the three required params: `event_type="email"`,
`contact_name?`, `contact_phone?`, `urgency?`, `reason?`,
`suggested_action?`, `action_required=True`, `channel?`, `sources?`,
`reopen_if_closed=False`.

**Closed targets are refused by default.** When the key already belongs
to a task somebody closed, a blind upsert would rewrite its content while
leaving it closed — the caller would get `ok: true` and nothing visible
would change. Instead:

- `reopen_if_closed` absent/false → **nothing is written**. The reply is
  `{ok: false, closed: true, task_id, completed_at, close_note, error}`,
  and `error` names the flag that revives it.
- `reopen_if_closed: true` → the task is revived (close fields cleared,
  dedup protection stamped) and refreshed with the supplied content; the
  reply carries `reopened: true`.

### `tasks.pin(task_id, pinned)` / `tasks.skip(task_id)`

`pin` toggles the flag that floats a task to the top of `tasks.list`
regardless of urgency. `skip` is non-destructive: it stores a `skipped_at`
ISO timestamp inside the existing `sources` JSON, and skipped tasks drop
out of `tasks.list` unless `include_skipped=True`. Both return
`{ok: boolean}`.

### `tasks.list_by_thread(thread_id)`

Every **open** task whose `sources.emails` references at least one email
in the given thread — what the desktop "Open from Inbox" flow calls.
Returns a bare array; an empty list is a valid answer and must not be
rendered as an error, since a thread with no tasks is the common case.

### `tasks.list(include_completed?, include_skipped?, limit?, due_filter?)`

`due_filter` decides what to do with tasks parked into the future by
`tasks.snooze`:

- `"all"` (**default**) — every task, snoozed or not. Identical to the
  behaviour before `due_at` existed, so no caller changes by accident;
  the desktop UI, which knows nothing of the field, keeps seeing exactly
  what it saw.
- `"due_now"` — only tasks actionable right now (`due_at` NULL or already
  past). The "what should I do today" list.

Returns an array of `TaskItem` dicts. Each row includes (when present):
- standard fields (id, owner_id, event_type, contact_email, …)
- `contact_phone: string | null` — populated for WhatsApp tasks; F8 dedup clusters on `contact_email OR contact_phone`
- `channel: 'email' | 'phone' | 'calendar' | 'whatsapp' | null`
- `close_note: string | null`
- `pinned: boolean`
- `sources: { emails: string[], whatsapp_messages?: string[], blobs: string[], calendar_events: string[], thread_id?: string | null, whatsapp_chat_jid?: string | null }`

`sources.whatsapp_messages` carries WhatsAppMessage row PKs; `sources.whatsapp_chat_jid` is stamped on the FIRST WA touchpoint to the task (engine: `update_task_item(whatsapp_chat_jid=…)` is idempotent — subsequent WA messages don't overwrite). Renderer uses it as the explicit pointer for the cross-channel Source-panel toggle so it doesn't have to sniff a `thread_id` suffix.

### `whatsapp.list_messages(chat_jid?, limit?, offset?)`

Returns an array of WhatsAppMessage dicts for one chat (renderer:
`whatsapp.listMessages({ chat_jid, limit })`). Each row includes (when
present):
- standard fields (id, chat_jid, `text`, `is_from_me`, timestamp, …)
- `media_type: 'voice' | 'audio' | … | null` — set when the message carried media
- `transcription: string | null` — on-device STT text for a downloaded
  voice/audio note (faster-whisper, deferred to the `update` pipeline).
  `null` until transcribed; the renderer shows `[vocale]` meanwhile and a
  🎤-marked transcript once present. Engine wires it via
  `rpc/whatsapp_actions.py`. See [`../engine/docs/execution-plans/whatsapp-voice-transcription.md`](../engine/docs/execution-plans/whatsapp-voice-transcription.md).

### `whatsapp.search_messages(query?, limit?)`

| Param | Type | Required | Notes |
|-------|------|----------|-------|
| `query` | string | yes | Free-text. Whitespace-only → `{ threads: [] }`. |
| `limit` | int | no | Default 200. Caps the number of matching chats. |

Returns `{ threads: WhatsAppThread[], query: string, error?: string }`.
Each thread row is the SAME shape as `whatsapp.list_threads` (so the
renderer reuses the thread-row component) plus an optional
`match_snippet: string | null` — the matching message text (the
transcript for a voice-note hit, never the `[voice]` placeholder).

A chat matches when any of its messages' `text` / `transcription` /
`sender_name` contains the query, OR a contact row for the chat matches
on `name` / `push_name` / `phone_number`, OR (when the query has a digit
run ≥ 4) the chat_jid or contact phone contains those digits. Results are
newest-first by latest activity. Mirrors `list_threads`' exclusion of
`@broadcast` / `@newsletter` / empty-jid rows, so search never surfaces a
chat the listing would hide. SQLite-only — no live socket required.
Implemented in `engine/zylch/services/whatsapp_search.py` (shared
`build_thread_rows` + `search_thread_jids`), exposed via
`rpc/whatsapp_actions.py`.

### `whatsapp.send_message(chat_jid?, text?)`

| Param | Type | Required | Notes |
|-------|------|----------|-------|
| `chat_jid` | string | yes | The chat to send to — `<digits>@s.whatsapp.net`, `@g.us` (group), or `@lid`. The recipient JID is rebuilt from this, server preserved. |
| `text` | string | yes | Trimmed server-side; empty → `{ ok: false, error }`. |

Returns `{ ok: boolean, message?: WhatsAppMessage, error?: string }`. On
success, `message` is the just-sent row in `whatsapp.list_messages` shape
(`is_from_me: true`) so the renderer appends it without a full reload.

Sends over the **live** persistent connection (`_active_client` kept
alive by `whatsapp.connect`) — never a throwaway client like the LLM
`send_whatsapp` tool, since two neonize clients on one session DB clash.
Requires the socket up AND logged in (else `{ ok: false, error:
"WhatsApp not connected" }`). The blocking neonize FFI send runs in a
thread executor. The outgoing row is persisted keyed on the real
`SendResponse.ID`, so if the live socket later echoes the message
(`deviceSentMessage`) the existing `_upsert_message` dedup collapses it
onto the same row. This is a direct user action (typed + sent), so it is
**not** approval-gated — unlike the LLM-initiated `send_whatsapp` inside
`tasks.solve`. Preload binding has a 30 s timeout.

### `emails.search(query?, folder?, limit?, offset?, mailbox_id?)`

| Param | Type | Required | Notes |
|-------|------|----------|-------|
| `query` | string | yes | Gmail-style query (see below). Empty/whitespace returns the same result as `emails.list_inbox` (or `…list_sent`) for the requested folder. |
| `folder` | `"inbox" \| "sent" \| "all"` | no | Default `"inbox"`. Same coarse filter the listing endpoints use; `all` searches both directions. |
| `limit` | int | no | Default 50. |
| `offset` | int | no | Default 0. Pagination is over the matching thread list, not over messages. |
| `mailbox_id` | string | no | Restricts the rows to one mailbox (the threads as that mailbox sees them); absent, every active mailbox contributes. Summaries carry `mailbox_ids`. |

Returns `{ threads: InboxThread[] }` — same dict shape as
`emails.list_inbox` / `emails.list_sent`, so the renderer reuses the
existing thread row component.

**Operator language** (parsed by `engine/zylch/services/email_search.py`):

| Operator | Matches |
|----------|---------|
| `from:foo` | substring of `from_email` or `from_name` |
| `to:foo` | substring of `to_email` |
| `cc:foo` | substring of `cc_email` |
| `subject:foo` | substring of `subject` |
| `body:foo` | substring of `body_plain` |
| `has:attachment` (also `attach`/`attachments`/`file`) | `has_attachments == True` |
| `filename:foo` | substring inside any `attachment_filenames` entry |
| `is:unread` | `read_at IS NULL` and message is not user-sent |
| `is:read` | `read_at IS NOT NULL` |
| `is:pinned` | `pinned_at IS NOT NULL` |
| `is:auto` | `is_auto_reply == True` |
| `before:YYYY-MM-DD` / `after:YYYY-MM-DD` | UTC date comparison |
| `older_than:Nd|w|m|y` / `newer_than:…` | relative cutoff against `date` |
| bare term | substring of subject / body / snippet / from |

Quote phrases with `"…"`. Prefix any predicate with `-` to negate.
Multiple predicates of the same operator OR together (Gmail-style);
different operators AND. Unknown `key:value` pairs degrade silently
to free-text terms — searches never fail because of a typo'd
operator.

A thread is included if **any** of its non-archived/non-deleted
messages matches; the thread summary still reflects the latest
message of the thread (not the matching one), mirroring
`list_inbox_threads`.

### `emails.archive(thread_id)` / `emails.delete(thread_id)` / `emails.mark_read(thread_id)` / `emails.pin(thread_id, pinned)`

Thread-level mutations, all keyed on `thread_id`, all differing in how
far they reach:

| Method | Reach | Returns |
|---|---|---|
| `emails.archive` | Per mailbox of the thread's rows: IMAP MOVE of that mailbox's Message-IDs from INBOX to its archive folder over its own client, **then** `archived_at` on the rows whose copy moved. A Message-ID not in INBOX but held by the archive or Sent folder (the user's own reply, a message archived from another client) is already where it belongs and counts as moved; a Message-ID absent from all of them is a named failure (its row stays visible), a non-OK SEARCH a protocol failure; a connection or login failure is the mailbox's `error` with nothing moved. `ok` is true only when every mailbox moved everything; `archived` counts the rows stamped. The primary's connection is never used for another mailbox's messages. | `{ok, archived, mailboxes: [{mailbox_id, attempted, moved, error}]}` |
| `emails.delete` | **Local-only soft delete** — `deleted_at = now()` on every row so the thread drops out of inbox/sent views. Deliberately does NOT touch IMAP: the server copy is preserved so any `TaskItem` pointing at these emails stays resolvable. | `{ok, deleted}` |
| `emails.mark_read` | `read_at = now()` on every row that lacks one. Idempotent; fire-and-forget from the renderer when the user opens a thread. | `{ok, affected}` |
| `emails.pin` | Thread-level flag written as `pinned_at` on every row. `affected` counts rows whose value actually changed — re-pinning an already-pinned thread returns `0`. | `{ok, affected}` |

### `emails.needs_reply(thread_ids, operator_origin?, operator_origin_version?)`

Does our side still owe an answer? Asked per conversation, answered about
the **newest inbound message** of each — the only message on a thread whose
answer can still be owed. Read-only: it writes nothing, closes nothing and
marks nothing.

```jsonc
{"threads": {"<thread-id>": {
    "message_id": "…", "date": "2026-08-26T09:10:06", "from_email": "…",
    "subject": "Re: Support",
    "needs_reply": false,
    "reason": "closing_courtesy: agrees and thanks",
    "decided_by": "screen" | "llm" | "degraded"}},
 "asked": 1, "note": null}
```

A thread the engine has never synced, or one holding only our own mail, is
**absent** from the mapping rather than present with a verdict — so a caller
can tell "nothing is owed here" from "the engine knows nothing about this
conversation". At most 200 thread ids per call; more is refused, but as
`-32603` and not `-32602` — the cap is a plain `ValueError` raised inside the
handler (`rpc/reply_queries.py`), and `dispatch.py` reserves `-32602` for the
param-spec gate that runs *before* the handler. Verified live against the
deployed engine, not read off the source. Providers
without a thread reader (`google`, `microsoft` in this build) are refused
loudly rather than answered with a blanket "nothing owed".

The judgement is `zylch/utils/reply_need.py` and its docstring is the
contract that matters: a deterministic screen that can only ever say *needs a
reply*, then one batched LLM call over what is left, and **every** failure —
no transport, spend cap, malformed answer, a verdict missing for one index —
resolves to `needs_reply: true`. Nothing in this method can produce silence
by breaking.

### Mailbox draft methods

`system.capabilities` exposes `mailbox_drafts: 1`, `mailbox_reply: 1` and
`person_reply: 1`. The dev97 candidate adds `scheduled_missing_source_hold: 1`
for the optional scheduled-draft missing-source receipt. This capability
requires dev97 or a compatible later engine. The installed dev96 predates it.
The [mailbox contract](mailbox-drafts.md) owns identity, MIME limits and certainty.
All draft identifiers are opaque handles bound to the primary IMAP mailbox. These methods
use current mailbox state and never insert an editable engine draft row.

| Method | Parameters | Result |
|---|---|---|
| `drafts.list` | `status?, mailbox_id?` | Complete bare array of current native drafts. Only `status=draft` is listed. An inventory failure returns JSON-RPC error `-32030` with a safe cause. |
| `drafts.get` | `draft_id` | `{ok, draft, cause, draft_id}`; missing native container gives `draft_not_found`. |
| `drafts.create` | `to, subject, body, request_key, cc?, bcc?, in_reply_to?, references?, thread_id?, body_format?, source_id?` | Current native draft or durable operation outcome. |
| `drafts.update` | `draft_id, request_key?, to?, cc?, bcc?, subject?, body?, body_format?` | `{ok, draft, draft_id}` or named refusal. The top-level `draft_id` echoes the old input handle. The replacement handle is `draft.id`. Only supplied fields change. |
| `drafts.send_status` | `draft_id, request_key` | Existing operation plus exact Sent lookup only. Missing operation returns `named_send_operation_not_found` without a reservation, draft read or transmission. |
| `drafts.send` | `draft_id, request_key` | Sent-confirmed delivery or unconfirmed/refused outcome. Current native MIME and recipients are used. |
| `drafts.trash` | `draft_id, request_key` | Confirmed recoverable Trash outcome or named uncertainty/refusal. |
| `drafts.discard` | `draft_id, request_key?` | Compatibility alias for native Trash, including `discarded`. It never deletes a private row. |
| `drafts.compose_reply` | `thread_key, request_key, source_email_id?, mode?, request_text?, instruction_versions?, operator_origin?, operator_origin_version?, colleague_roster_sha256?, missing_source_hold_version?, recover_only?, body?, cc?, replace_draft_id?, check?, own_addresses?` | A person's request returns the one result of [a person's reply](#a-persons-reply). With a scheduled origin: durable reply operation outcome; `mode=draft` prepares a native draft or reports a disposition, `mode=send` sends directly without creating one. |

Get and mutation handlers return a safe refusal or receipt result for mailbox
service failures. The [send and replay contract](mailbox-drafts.md#sending-and-replay)
describes the alias binding first verified on dev13 and rechecked through
public MCP on installed dev15. Recovery and status return the
canonical operation, Message-ID and original request key. Status reads the
mailbox without mutating it. MCP refuses an unbound key on an already retired
handle before creating any binding.

`mode=send` requires scheduled origin; interactive sending names an existing
draft through `drafts.send`. A scheduled call requires `source_email_id` and
refuses `body`, `cc`, `replace_draft_id`, `check` and `own_addresses`. A wrong
type is JSON-RPC error `-32602` for every caller. Scheduled calls check the live
conversation and Sent, preserve existing drafts in both modes and retain assignment
and launcher restrictions. Replays resolve the original operation before generation.
`recover_only=true` refuses a missing engine admission before generation or any
provider mutation; a local pre-dispatch record grants no new effect.
A scheduled draft caller may opt in with `missing_source_hold_version` (exact
integer 1). Proven absence from the eligible source inventory then returns
`ok: true`, `state` and `cause` both `mailbox_source_missing`,
`missing_source_hold_version: 1`, `effect_certainty: not-dispatched`,
`mode: draft`, `request_key`, `thread_key`, `source_email_id`,
`source_message_id` and a review reason. An admitted operation retains its real
operation identity and original persisted failure. A pre-admission hold has no
operation ID. Recovery uses the same optional parameter. Unmarked calls and
uncertain provider effects retain their existing refusal and recovery contracts.
A named draft sent or deleted externally is never recreated by send/recovery.
An uncertain dispatch only checks Sent, including after process restart. Empty or
failed reads never authorize another transmission. Attachments are visible and
trashable, but send refuses them. `drafts.update` leaves multipart body edits to
Gmail.

### A person's reply

`drafts.compose_reply` without `operator_origin` is a person asking for a reply.
The person gets one unsent draft. Later mail, other senders, holds, assignments,
long threads, certified mail elsewhere in the thread and unreadable drafts of
other mail do not stop it. Only a wrong type, an unknown name or a missing
`thread_key` or `request_key` is a JSON-RPC error (`-32602`); every other refusal
is a normal result with one cause.

| Parameter | Meaning for a person |
|---|---|
| `source_email_id` | The mail to answer. Absent: the newest answerable mail of the thread. |
| `request_text` | Instruction to the model, up to 16 KiB. Default: "Answer the selected source message." |
| `body` | The person's text, up to 64 KiB, used unchanged. No model, instructions or thread context is read. Exclusive with `request_text`. |
| `cc` | Addresses that replace the Cc of the mail. `[]` means none; absent keeps it. |
| `replace_draft_id` | Handle of the draft to overwrite. Its whole text becomes plain text, its Bcc stays and the old draft goes to Trash. |
| `check` | `true` runs the same admission, addressing and context code, with no model call, no write and no stored operation. |
| `own_addresses` | Up to 100 addresses that count as the company's own when a mail is chosen, beside those of the profile. They are excluded from default Cc and from Reply-To. |
| `instruction_versions` | The published instructions the caller has read. Other versions refuse with `instructions_changed`. |
| `recover_only` | `true` only returns the stored outcome of `request_key`; an unknown key gives `request_key_conflict`. |

A mail is answerable when it is in this thread, has a Message-ID and has a usable
external reply address, and is not a certified receipt or an envelope without its
original. The external addresses in Reply-To take precedence over the sender,
including when a contact form uses an own sender. A legacy row gets one bounded
mailbox lookup of its Reply-To. A failure asks the person to check the recipient.
When no source is named and no other mail can be answered, the three newest
legacy own-sender candidates are checked in order until one is answerable.
A stored thread key without an identifier that joins several conversations
requires an explicit source selection. It may lie in any mailbox the profile has or had: a customer
who wrote to an additional mailbox, or to one that was switched off later, still
gets an answer.

- The draft is written in the primary mailbox and leaves from its address. The warning `other_mailbox` then names the mailbox the mail came to.
- Copies share the Message-ID and sender address, using the original values for certified mail. Their usable stored thread IDs give one conversation. If a stored key is unusable, its threading headers can supply a valid root and join newer mail. When no source row is named, the primary's copy counts, else the copy of the mailbox added first; switched-off mailboxes come last. An explicit `source_email_id` supplies the exact source, including its sender, Cc, subject, text and threading headers. A repeated `request_key` may name another copy of that mail. A draft answering the same Message-ID counts as existing even if another sender shares that ID.
- Our own answer to a mail of the conversation is in `newer_messages`, and gives the warning `already_answered`, under whatever thread ID it is stored.
- The addresses of the profile's mailboxes and its declared aliases are the company's. What a mailbox sent itself is the company's in every copy, and stays so when the mailbox is switched off. When its former user writes to another mailbox, that mail can be answered, but it is chosen only when nobody else in the thread can be answered.
- Drafts are read in the primary mailbox only. A draft written by hand in another mailbox is not seen, and `existing_draft` never names one.

Every field is always present; an unknown value is `null` or empty.

```json
{"ok": true, "state": "completed", "mode": "draft", "cause": null, "detail": null,
 "effect_certainty": "verified", "request_key": "K", "operation_id": "O",
 "draft_id": "HANDLE", "created": true, "replaced": null, "current_draft": {"exists": true},
 "source": {"id": "S", "thread_id": "R", "from_email": "a@x", "subject": "S", "date": "ISO"},
 "to": ["a@x"], "cc": ["b@x"], "bcc": [], "subject": "Re: S",
 "newer_messages": [{"id": "N", "from_email": "c@x", "date": "ISO", "own": false}],
 "omitted": {"older": 0, "certified": 0, "source_text_cut": false},
 "review": {"reason": "", "missing_facts": []},
 "warnings": [{"code": "cc_unreadable", "value": "raw header"}],
 "answerable": [], "existing_draft": null, "unsaved_body": null, "refers_to": null}
```

| Outcome | `ok` | `state` | `effect_certainty` |
|---|---|---|---|
| Draft created, or replaced (`created: false`, `replaced` is the old handle) | true | `completed` | `verified` |
| Check passed | true | `checked` | `not-dispatched` |
| Refused | false | `refused` | `not-dispatched` |
| A draft already answers this mail | false | `draft_exists` | `not-dispatched` |
| The write may or may not have happened | false | `uncertain` | `unknown` or `unconfirmed` |

`cause` is one of `source_unknown`, `source_changed`, `source_own_address`,
`source_sender_unusable`, `no_answerable_mail`, `certified_receipt`,
`certified_original_unavailable`, `draft_exists`, `named_draft_gone`,
`named_draft_answers_another_mail`, `named_draft_has_attachments`,
`drafts_unreadable`, `text_empty`, `text_too_large`, `request_too_large`,
`cc_invalid`, `instructions_missing`, `instructions_changed`, `budget_reached`,
`provider_error`, `generation_cut_off`, `generation_unusable`, `draft_not_saved`,
`effect_unconfirmed`, `request_key_conflict` and `profile_mismatch`. `detail`
carries the engine's internal name of the failure. For `cc_invalid` it is
`invalid_recipients_cc_N`, where N is the position in `cc` of the address that no
draft can carry, counted from 1. The map is
`engine/zylch/services/person_reply_result.py`.

- `answerable` lists up to 20 `{id, from_email, date, subject}`, newest first, for a cause about the chosen mail.
- `existing_draft` is `{id, to, cc, subject, updated_at}`. `refers_to` is the stored mail a certified receipt is about, with `answerable`.
- `review` holds the model's doubts and missing facts. They never replace the text and are never in it. With `generation_unusable` after two model answers without a usable text it holds the reason the model gave, which may be empty. When the provider refuses or does not complete the first answer there is no second request and `review` is `null`.
- `unsaved_body` returns the text when it was written and no draft holds it. It is never stored or logged.
- `newer_messages` and the warning `already_answered` report mail that is later than the one being answered. The other warnings are `cc_unreadable`, `cc_read_leniently`, `certified_source`, `other_mailbox`, whose value is a sentence for the person with both addresses, and `draft_unreadable`, whose value is the handle of a draft that names no mail and whose headers cannot be presented. An unusable address in the customer's Cc is left out with one of the two `cc_` warnings; it never stops the draft. The engine also returns human-readable warnings when Reply-To changes the destination or contains unusable entries, the mailbox could not supply a legacy Reply-To, or some Drafts headers could not be read. The latter warning states how many drafts may still answer the same mail, including when every UID fetch succeeds but returns no header. A failed folder inventory or all failed header transfers are retried on fresh connections. If the inventory remains unavailable, a new reply carries a warning that a draft answering the same mail may already exist. A retry of a proven unwritten reply carries a warning that Drafts may have changed since the inventory. Replacements and interrupted operations still require a reliable inventory.
- `omitted` counts the other mail left out of the model's context, which holds at most 100 mails and 196,608 bytes. A text over 65,536 bytes of the mail being answered is cut.

The same `request_key` with the same arguments returns the stored outcome, a
stored refusal included, and generates nothing. To, Cc, Bcc and subject are then
read from the draft as it is now; `current_draft.exists` is false once it left
the folder. Other arguments give `request_key_conflict`.

An earlier operation on the same mail whose outcome is still open gives
`effect_unconfirmed`, and so does `replace_draft_id` on a draft the engine has
already sent. `operation_id` then names the mailbox operation that must end, not
this request, which wrote nothing. The model is not called and nothing is stored,
so the same key can be tried again. If that operation starts while the text is
being written, `unsaved_body` returns the text; the same key keeps naming the
operation, and gives `draft_not_saved` once it has ended.

A person's request settles an interrupted create or update from a complete
reading of Drafts five minutes after its last recorded step; a send is settled by
Sent only. A request of another engine process that has reserved no mailbox
write after 15 minutes is closed as `draft_not_saved` when its key is repeated.
If that engine was only slow, it finds its request closed and writes nothing.

### Mailbox authentication

Draft operations use the selected profile's existing primary IMAP and SMTP
connection with its app password from `EMAIL_PASSWORD`. The engine creates a
dedicated authenticated IMAP connection for each facade and reads current
capabilities after login.
Draft RPCs neither accept nor return mailbox credentials. No `google.gmail.*` OAuth
method is registered. Firebase identity and the separate Calendar OAuth retain
their own contracts. See [mailbox drafts](mailbox-drafts.md).

### `llm.models(provider?)`

Free model discovery for the requested or saved billing provider. Returns
`{provider, available, models: [{id, label, provider}], reason}`. MrCall mode
uses authenticated server capabilities; personal OpenRouter mode uses the
locally priced allowlist. Missing/older server catalogs return unavailable,
without altering saved model choices or falling back to another provider.
The renderer fetches on provider/settings reload changes and invalidates stale
catalogs on account or connection changes; reopen Settings to fetch again.
Reloading identical saved values in place does not remount the catalog.

### `account.balance()`

Forwards to `mrcall-agent`'s `GET /api/desktop/llm/balance` with the
cached Firebase ID token (`auth: <jwt>` header). The saved profile
`SMS_BUSINESS_ID` is sent as the optional `business_id` query parameter.
The gateway checks its visibility. Without a selection it uses the caller's
sole visible business or reports missing or ambiguous membership. Returns the proxy's
payload verbatim — server is the source of truth for the response shape:

```jsonc
{
  "balance_credits": 123,         // integer credits remaining (1 credit = €0.01)
  "balance_micro_usd": 1500000,   // wallet-side µUSD ledger value
  "balance_usd": 1.5,             // convenience float
  "granularity_micro_usd": 11000, // µUSD per credit unit (markup × value)
  "estimate_messages_remaining": 80
}
```

Errors:
- No Firebase session → JSON-RPC error code `-32010` (`NoActiveSession`).
- 401 from the proxy → `{ "error": "auth_expired" }` (renderer should
  trigger a Firebase token refresh and call again).
- Other transport / 5xx → JSON-RPC error.

Used by the `LLMProviderCard` in `views/Settings.tsx` (BYOK ↔ MrCall
credits toggle) on mount and on every window `focus` event so a top-up
done in another tab is reflected when the user returns. Preload binding
at `app/src/preload/index.ts` has a 15 s timeout.

### `account.set_firebase_token(uid, id_token, expires_at_ms, email?, refresh_token?)` / `account.who_am_i()` / `account.sign_out()`

The in-band session trio. Both `set_firebase_token` and `auth.refresh` verify
the signed Firebase token and bind it to the selected `OWNER_ID`; a requested
UID mismatch, invalid/expired token or hosted profile without an owner is
refused. Local onboarding may establish verified identity before a profile
owner exists. Email and effective expiry come from signed claims.
`expires_at_ms` remains a required compatibility parameter on
`set_firebase_token`, validated for shape rather than trusted as authority.
The ID token stays **in memory only**. An optional `refresh_token` is persisted
through `utils/encryption.py` for headless renewal: Fernet with a configured key,
local plaintext passthrough without one. Hosted startup requires an environment
key. Neither token is echoed.

`who_am_i` answers `{signed_in, uid?, email?, expires_at_ms?}` and
deliberately **never echoes the token back** — the renderer is the source
of truth for the token itself. It exists to answer "did the engine see my
push?" and to render the active-account label. `sign_out` drops the
session, returning `{ok}`.

Note the canonical token path from the renderer is the main-process
`account:pushToken` IPC, not this method — see "Out of scope" at the end.

### `sms.get_sender()` / `sms.set_sender(sender)`

Read/write the **SMS sender** (`SMS_FROM`, the alphanumeric "from" shown to
recipients), used by the credits-proxy `send_sms` path. It is a **per-business
StarChat variable stored server-side** — NOT the profile `.env`. Both forward
the Firebase ID token in the bare `auth:` header (same convention as
`account.balance`) to mrcall-agent, which proxies StarChat:

- `sms.get_sender()` → `GET {MRCALL_PROXY_URL}/api/desktop/sms/sender`
- `sms.set_sender(sender)` → `PUT …/api/desktop/sms/sender` with `{sender}`

| Param | Type | Required | Notes |
|-------|------|----------|-------|
| `sender` | string | yes (set) | Trimmed, truncated to **≤11 chars** server-side. Empty/whitespace → `ValueError` (JSON-RPC error). |

Both return the proxy payload verbatim — `{ "sender": string, "business_id": string }` — or `{ "error": "auth_expired" }` on a 401 (renderer refreshes the token and retries). No Firebase session → `require_session()` raises. Engine: `engine/zylch/rpc/sms_actions.py` (registered in `methods.py`). Client: `window.zylch.sms.getSender()` / `setSender(sender)` (`app/src/preload/index.ts`), backing the SMS-sender card in `views/Settings.tsx`.

**Which business is billed / configured (`SMS_BUSINESS_ID`, 2026-06-16).**
SMS send + sender read/write target a specific business. mrcall-agent's
`resolve_business_id` is now **deterministic**: it bills/uses the
`business_id` the client sends (the profile **`SMS_BUSINESS_ID`** setting,
in `engine/zylch/config.py` + `settings_schema`), validated against the
caller's visible set. If the caller can see **more than one** business (an
admin token like `support@`, or an owner with several assistants) and sends
no `business_id`, mrcall-agent returns **400 `business_id_required`** rather
than guess; a not-visible id → **403**. The engine sends `SMS_BUSINESS_ID`
in the `/api/desktop/sms/send` body (`zylch/tools/sms_send.py`); set it in
the profile for any multi-business / admin account. Background: the old
"first business from the JWT" mis-billed an arbitrary customer — see
`mrcall-agent/docs/desktop-credits-proxy.md` and
`~/hb/docs/known-issues-and-solutions.md`.

### `tasks.solve(task_id, instructions?)`

Agentic loop on a single task. Builds the SOLVE_SYSTEM_PROMPT with
the task's `build_task_context` (original email, memory blobs,
personal data section, language directive), then runs
`TaskExecutor` for up to 10 turns of LLM + tool use. Approval-gated
tools (`send_email`, `send_whatsapp`, `send_sms`, `update_memory`,
`run_python`) emit `tasks.solve.event` notifications of type
`tool_call_pending` and pause until the renderer calls
`tasks.solve.approve`. Read-only tools auto-execute and emit
`tool_use_start` + `tool_result` events.

| Param | Type | Required | Notes |
|-------|------|----------|-------|
| `task_id` | string | yes | Must reference an OPEN task. `get_task_items` here does NOT pass `include_completed=True` — solve is for active work; closed tasks return `{ok: false, error: "task not found"}`. |
| `instructions` | string | no | Optional extra user instructions appended to the LLM's user-message context. The renderer currently passes empty string. |

Returns `{ok: boolean, result?: {messages: list, cancelled?: boolean}, error?: string}` after the run completes / errors / is cancelled.

**Concurrency**: `asyncio.Lock` engine-side — a second `tasks.solve`
call while one is active raises `SolveInProgressError` (custom code).
Renderer guards by not firing solve when busy.

**10-minute timeout** on the renderer side
(`app/src/main/index.ts:'tasks.solve'`), matching the executor's
`max_turns=10`.

### `tasks.solve.approve(tool_use_id, approved?, edited_input?)`

Resolves a pending approval future inside the active solve. The
renderer's approval card in `Workspace.tsx` calls this when the
user clicks the primary button ("Invia email" / "Invia WhatsApp" /
…). The "Annulla" button instead calls `tasks.solve.cancel` —
declining with `approved=false` would cause the engine to feed
"User declined this action." back to the LLM, which then proposes
alternatives.

Returns `{ok: boolean}`. `ok=false` only when no solve is active or
the `tool_use_id` doesn't match a pending future.

### `tasks.solve.cancel(task_id?)`

With a `task_id`, cancels that specific solve — queued or active — by
cancelling its asyncio task, and answers `{ok: true, task_id}` (or
`{ok: false, error: "no solve for that task_id"}`). Solves queue on a
lock rather than being rejected, so this is how a caller pulls one out of
the queue.

Without a `task_id` it takes the legacy path below: abort whatever is
active. Sets `asyncio.CancelledError` on
every pending approval future; the executor catches it inside
`TaskExecutor.run()` and emits a clean `done` event (with
`result.cancelled: True`) — NOT an `error` event, so the renderer
doesn't show a `⚠` bubble on user-initiated abort.

Returns `{ok: boolean, cancelled_pending?: number, error?: string}`.
Best-effort: if no futures are pending (the LLM is mid-call), the
cancel only takes effect when the LLM call returns and the loop
hits the next `await fut`. The 10-minute RPC timeout is the
final backstop.

### `tasks.solve.event` (notification stream)

Emitted by the engine throughout the lifetime of a `tasks.solve`
call. The renderer's listener in `Workspace.tsx` consumes this
stream into chat bubbles + narration + approval card. Engine
guarantees one solve at a time, so events route to whichever
conversation is active at the moment.

Event union (see `app/src/renderer/src/types.ts:SolveEvent`):

```jsonc
// Model produced a text block (between tool calls or final answer)
{ "type": "thinking", "text": string }

// Read-only or approval-gated tool is about to run. UI hint to swap
// "Sto pensando…" for "Sto cercando nella memoria…" etc.
{ "type": "tool_use_start", "tool_use_id": string, "name": string }

// Approval-gated tool reached, executor paused on
// _pending[tool_use_id] future. UI must render an approval card
// and respond via tasks.solve.approve OR tasks.solve.cancel.
{
  "type": "tool_call_pending",
  "tool_use_id": string,
  "name": string,
  "input": object,
  "preview": string   // human-readable, from format_approval_preview()
}

// Tool finished. Currently not rendered as a chat bubble — the
// model's next `thinking` block is what the user reads. The
// renderer DOES clear the narration on this event so the stale
// "Sto cercando…" line doesn't outlast the actual operation.
{
  "type": "tool_result",
  "tool_use_id": string,
  "name": string,
  "output": string,
  "approved": boolean
}

// Clean completion (incl. user-cancelled). When the executor ran at
// least one mutating tool (send_email, send_whatsapp, send_sms,
// update_memory, run_python), the engine kicks off `tasks.reanalyze`
// before emitting `done` and decorates the payload with
// `auto_reanalyzed`. Renderer uses `auto_reanalyzed.action='closed'`
// to flip the conversation to read-only and refresh `tasks.list`;
// pure-research solves omit the field entirely (no extra LLM call).
{
  "type": "done",
  "result": {
    "messages": list,
    "cancelled"?: boolean,
    "auto_reanalyzed"?: {
      "action": "kept" | "closed" | "updated" | "skipped",
      "reason"?: string,
      "error"?: string
    }
  }
}

// Unexpected exception in run(). CancelledError does NOT come
// through here — it's caught and emitted as `done` with
// `result.cancelled: True`.
{ "type": "error", "message": string }
```

### `whatsapp.threads.changed` (notification, no payload)

Emitted by the engine after a successful `_on_message` (live MessageEv)
or `_on_history` (HistorySyncEv batch) stores at least one row into
`whatsapp_messages`. The renderer's `views/WhatsApp.tsx` subscribes and
debounces (~600 ms trailing) before re-fetching `whatsapp.list_threads`
+ the active chat's messages. Without this, the thread list reflected
the state at first connect and never updated — Mario reported 4-hour-old
messages still showing "6d ago" because no fresh `loadThreads()` ran.

Important nuance: the engine boot-time auto-reconnect in
`rpc/server.py:_auto_reconnect_whatsapp` must use the real
`_make_notify()` (not a no-op) for these notifications to reach the
renderer on the most common path.

### `tasks.topic_dedup_now()`

Manual trigger for the F9 cross-contact topic dedup sweep. Same
worker that runs automatically inside `update.run`; this RPC exists
so a Settings button ("Pulizia profonda") can fire it on demand.

Returns the worker summary verbatim:

```jsonc
{
  "examined": 30,                    // active open tasks sent to the LLM
  "clusters_with_dups": 2,           // clusters of size >= 2 the model returned
  "tasks_closed": 4,
  "skipped_recently_reopened": 0,    // dedup_skip_until in the future
  "skipped_too_few_tasks": false,    // < MIN_TASKS_FOR_TOPIC_DEDUP=4
  "skipped_too_many_tasks": false,   // > MAX_TASKS_FOR_TOPIC_DEDUP=120
  "no_llm": false                    // true if no Anthropic key + no Firebase session
}
```

Idempotent: a second call right after the first returns
`clusters_with_dups: 0, tasks_closed: 0`. One Opus 4.6 call per
invocation (~$0.30 list price on a 50-task profile).

The companion F8 endpoint `tasks.dedup_now()` (same-contact /
blob-overlap deterministic dedup) remains. Both are exposed; the
"Pulizia profonda" button could call either or both. F9 is the one
that catches the cross-channel "ONE problem from 3 senders" case.

### `agents.train_all()`

Runs the three personalised-agent trainers serially:

| Step | Key | Trainer | What |
|---|---|---|---|
| 1 | `memory_message` | `MessageMemoryAgentTrainer.build_memory_message_prompt` | Channel-aware entity extraction prompt. Trainer now ingests email samples **+ 1-on-1 WhatsApp chats** where the user has replied, so the prompt sees the user's voice across both registers. |
| 2 | `task_email` | `EmailTaskAgentTrainer.build_task_prompt` | Personalised task-detection prompt from email threads + memory blobs. |
| 3 | `emailer` | `EmailerAgentTrainer.build_emailer_prompt` | Writing-style prompt for email composition (greetings, sign-offs, tone, language). |

Returns:

```jsonc
{
  "ok": true,
  "results": {
    "memory_message": { "ok": true, "threads_analyzed": 20, "whatsapp_chats_analyzed": 4 },
    "task_email":     { "ok": true, "threads_analyzed": 20 },
    "emailer":        { "ok": true }
  }
}
```

`ok` is `false` if **any** step failed; per-step `results[<key>].ok` carries the granular status and `error` string. The dispatcher does not stop on a single failure — subsequent steps still run.

If no LLM is configured (no Anthropic key + no Firebase session) the method short-circuits with `{ ok: false, error: "No LLM configured…", results: {} }` and emits a single explanatory progress event.

Notification stream — `agents.train.progress`:

```jsonc
{
  "pct": 0..100,
  "step": 1..3,
  "total": 3,
  "current": "memory_message" | "task_email" | "emailer",
  "message": string
}
```

Backs the "Train assistant" card in `Update.tsx` (above the Update button). 30-minute RPC timeout in `app/src/preload/index.ts`.

### `update.run()`

The full pipeline — sync, memory extraction, task detection — with the
diff of what THIS run changed instead of a dump of every open task.

```jsonc
{
  "success": true,
  "busy": false,
  "summary": "<markdown diff>",
  "errors": [ /* humanized, non-fatal warnings when success is true */ ],
  "updated_tasks": { "created": [], "closed": [], "updated": [] }
}
```

**Only one pipeline run happens at a time per process.** The chat
`/update` command, this method, and the headless auto-update tick
(`rpc/server_ws.py`, every `AUTO_UPDATE_INTERVAL_MINUTES`) all enter
`process_pipeline.handle_process`, which admits one caller and refuses
the rest — the alternative is the same mail analysed twice, the LLM
spend paid twice, and two writers on the task ledger. The guard is a
`threading.Lock` because `update.run` runs the pipeline on its own
thread with its own event loop; it is per-process, so a separate
`zylch update` CLI invocation is outside it.

A refused call answers `busy: true`, `success: false`, an empty
`updated_tasks` and no `errors` — nothing ran and nothing failed. A
caller that treats it as a completed pass would present stale state as
fresh; the auto-update loop logs it as a skipped tick.

### `sync.run(days_back?, scope?)`

Data-fetch phase of the pipeline (IMAP email + WhatsApp). Skips memory
extraction and task detection — those still belong to `update.run`.
Backs the new **Sync** card on the Update view; the full `update.run`
button calls this implicitly as its first step.

| Param | Type | Required | Notes |
|-------|------|----------|-------|
| `days_back` | int | no | Default 60. Same semantics as the CLI `/process --days N`. On the email scope it must be an integer from 1 to 60. |
| `scope` | string | no | `all` (default: email, then WhatsApp) or `email`. Any other value is refused before any effect. |

A mailbox progress line is a log record on either scope,
`[sync] <mailbox>: <message>` at INFO, and no console line: the private log
scope of a hosted family masks it.

**Email scope.** `scope: "email"` fetches mail only: no WhatsApp, no memory
extraction, no task detection, no language model. It runs in a worker thread,
so the engine keeps answering other requests during a sync, and one intake
runs at a time per process. The answer always echoes
`scope: "email"` and carries `busy`:

- no intake in flight: the call starts one and returns its result, `busy: false`;
- an intake another RPC caller started is in flight: `busy: true`,
  `success: false`, nothing ran;
- an intake the daemon's own mail loop started is in flight: the call returns
  that run's result when it ends, `busy: false`, and starts no second run.

A caller that goes away does not stop the worker. The intake finishes and
releases its lock on its own.

**The daemon's mail loop.** A `zylch serve` daemon runs the email-scope intake
by itself, with `{scope: "email", days_back: 14}`, every
`MAIL_SYNC_INTERVAL_MINUTES` of its process environment: default 10, clamped
to 2..360, `0` disables it. It starts 90 seconds after the daemon and writes
one `[mail-sync]` log line per interval:

- `run completed new=N`, with ` warnings=K` appended when the run reports
  non-fatal errors;
- `run finished with errors: …`, with the humanized error titles;
- `skipped: disabled`, `skipped: no mail credentials`,
  `skipped: pipeline run in flight` or `skipped: intake already in flight`;
- `run crashed — will retry next interval`, with the traceback;
- `run cancelled outside the loop — will retry next interval`.

Stopping the daemon while a run is in flight writes
`cancelled — exiting loop` instead. The loop calls no paid stage;
`AUTO_UPDATE_ENABLED` keeps its own meaning. The stdio sidecar of the Desktop
app starts no such loop. Implementation: `engine/zylch/rpc/server_ws.py`,
`_mail_sync_loop`.

Returns:

```jsonc
{
  "success": true,                       // false only on a FATAL stage (email_sync)
  "summary": "12 new emails, 4 WhatsApp messages",
  "result": {
    "sync_new": 12,
    "wa_messages": 4,
    "wa_contacts": 0,
    "wa_skipped_reason": null            // string when WA wasn't configured
  },
  "errors": [                            // one entry per failed stage, humanized
    { "severity": "error"|"warning", "title": "...", "detail": "...", "action": "..." }
  ]
}
```

WhatsApp failures are non-fatal (`severity: "warning"`) and don't flip
`success`. Email-sync failure is fatal. Email credentials missing →
short-circuits with a single structured error (does NOT raise).

Notification stream — `sync.progress`:

```jsonc
{ "pct": 0..100, "message": string }
```

On the email scope the result also carries `scope: "email"` and `busy`. When
the run reaches the mailbox stage, `wa_skipped_reason` is `Email-only scope.`;
the answer for missing credentials carries no such key.

12-hour RPC timeout (same as `update.run` — a first sync on a busy
inbox is the slow part). Implementation: `engine/zylch/rpc/setup.py`
delegating to `process_pipeline.run_sync_only`.

### `setup.state()`

Read-only snapshot driving the gating of the Train + Update cards on
the Update view. Each card's enabled state derives from a different
field of this payload (Sync is always enabled).

Returns:

```jsonc
{
  "has_synced": true,                    // ≥1 email OR WA msg in this profile's DB
  "has_trained": true,                   // ≥1 agent_prompts row exists
  "emails_count": 1234,
  "whatsapp_messages_count": 0,
  "agents_trained": ["memory_message", "task_email", "emailer"],
  "emails_analyzed_count": 1200,         // this owner's rows with memory_processed_at
  "emails_pending_analysis": 34,         // this owner's rows without that marker
  "last_email_analyzed_at": "2026-09-10T08:00:00",
  "mailboxes": [                         // per active mailbox (additive)
    {"mailbox_id": "…", "address": "support@example.test",
     "emails_count": 1200, "emails_pending_analysis": 34}
  ]
}
```

Every email count covers the active mailboxes only: the rows of a removed
mailbox are not counted. `mailboxes` is empty when the breakdown cannot be
queried.

Per-profile (driven by the active SQLite DB), so a brand-new profile
starts gated even if a sibling profile on the same machine is fully
set up. Uses aggregate counts and prompt lookups — the renderer
refetches on mount, after every Sync/Train/Update completion, and on
`engine.ready` revival.

The three analysis fields are additive. Counts are `null` when that evidence
cannot be queried; an empty mailbox returns zero counts and a null timestamp.
Older engines omit the fields. Consumers must treat missing/null evidence as
unverified, not successful processing. These markers concern mailbox memory
processing only, not task-detection completion or reply quality; a colleague's
shared-memory rows do not establish processing of this profile's own mailbox.

### Desktop-only `workspace:status`

`window.zylch.workspace.status()` invokes Electron IPC, not engine JSON-RPC.
It accepts no renderer-selected profile. Main resolves the requesting window's
bound profile and checks its `OWNER_ID` against the cached sign-in UID, then
reads the local version-1 descriptor for that UID.

Success returns `{available: true, uid, email, engineWsUrl, descriptorPath,
command}`; failure returns `{available: false, reason}`. The command is
`cs init --descriptor PATH`, quoted for POSIX shells on macOS/Linux and
PowerShell on Windows. No descriptor contents, refresh tokens, API keys, or
memory keys cross this IPC. Missing/malformed descriptors, wrong UIDs, and
endpoints that differ from the selected backend are refused. The operation
does not write a descriptor or test the remote engine; the Setup view verifies
remote identity and preparation separately.

### `mrcall.list_my_businesses(offset?, limit?)`

Lists the businesses visible to the signed-in user via StarChat
`POST /mrcall/v1/{realm}/crm/business/search` with the Firebase JWT
(`auth:` header, no Bearer prefix). StarChat role-scopes the result
(`ResellerOwnerResolver`): `admin` sees all businesses cross-owner,
`owner` only their own — the desktop adds no permission logic. Returns
`{ businesses: CrmBusiness[], role: string }` (`role` from the
`x-mrcall-role` response header). Errors: no Firebase session → JSON-RPC
`-32010` (`NoActiveSession`); 401 from StarChat → same `-32010` ("Sign in
again"). Backs the MrCall tab business list.

### `mrcall.search_businesses(<filters>, offset?, limit?)`

Filtered variant for customer-service lookup — same endpoint, same
`{ businesses, role }` shape, same role-scoping and errors. Recognised
filters: `emailAddress`, `name`, `surname`, `companyName`, `nickname`,
`businessPhoneNumber`, `vatId`, `businessId`, `address`, `countryAlpha2`,
`subscriptionStatus`. Only non-empty filters are forwarded; they AND
together server-side. `owner` / `owners` are deliberately NOT accepted
(StarChat derives owner scope from the caller's role, so a client-supplied
owner is ignored). Backs the MrCall tab's search bar + status dropdown.

### `auth.refresh(id_token, refresh_token?)`

Cross-machine transport (WebSocket backend). Verifies a fresh Firebase ID
token server-side (RS256 against Google's certs), applies the same signed
identity/profile-owner admission as `account.set_firebase_token`, and replaces the
engine's in-memory session. The WebSocket client
(`app/src/main/wsRpcClient.ts`) calls this on a ~30-min timer to keep the
remote session alive well inside the token's ~1h lifetime; the engine
otherwise closes the socket with code **4401** when the token lapses, and
the client reconnects with a freshly-minted token.

| Param | Type | Required | Notes |
|-------|------|----------|-------|
| `id_token` | string | yes | A current Firebase ID token. `expires_at_ms` is derived from the token's own `exp` (not client-supplied). |

Returns `{ ok: true, uid: string, expires_at_ms: int }`. Token
verification failure → JSON-RPC error code `-32011`. **Harmless over
stdio** (the local engine simply re-installs the session); it exists for
parity so the same client code path works on both transports.

Engine: `engine/zylch/rpc/account.py::auth_refresh` (registered in
`engine/zylch/rpc/dispatch.py::METHODS`). The same notification set
(`tasks.solve.event`, `update.progress`, `chat.pending_approval`, …)
flows over WebSocket exactly as over stdio — only the framing differs (one
JSON object per WS TEXT message instead of one per stdout line). The WS
engine does NOT emit `engine.ready` (stdio-only); the client synthesises
the renderer's ready signal when the socket reaches OPEN.

### `chat.send(message, conversation_history?, conversation_id?, context?)` / `chat.approve(tool_use_id, mode?, approved?, edited_input?)`

`chat.send` runs one assistant turn and returns the `ChatService` result
dict verbatim. `conversation_id` defaults to `"general"`; `context` is a
free-form dict, and when it carries a `task_id` the engine emits a
`chat.context` notification first so the UI can confirm the turn is
scoped to that task.

**One in-flight turn per `conversation_id`.** A second `chat.send` for a
conversation whose previous turn is still awaiting approval is refused
with JSON-RPC **`-32001`** (`ChatBusyError`, "approve or decline pending
action first").

When the turn reaches a destructive tool it emits `chat.pending_approval`
(`{conversation_id, tool_use_id, name, input, preview}`) and blocks for up
to **600 s**; a timeout counts as a deny. The client answers with
`chat.approve`, whose `mode` is:

| `mode` | Effect |
|---|---|
| `"once"` (default) | Approve this single tool call. |
| `"session"` | Approve it *and* auto-approve later calls to the same tool in the same conversation. Send tools never get a session grant — the renderer's `ApprovalCard` withholds the option. |
| `"deny"` | Reject this call. |

`edited_input` carries the user's corrections from the approval card (a
fixed recipient, a rewritten body) and is applied before the tool runs;
a non-dict is ignored. Back-compat: with `mode` absent the legacy
`approved: bool` is honoured (`true` → `"once"`, `false` → `"deny"`). An
unknown `tool_use_id` or an invalid `mode` is `-32602`.

**A `chat.send` turn does not outlive its connection.** When the socket
closes, the engine **cancels** the `chat.send` handlers that were in
flight on it rather than letting them run to completion. The cancel is
scoped to `chat.send` on purpose: other methods perform an irreversible
remote action and then record it locally — `emails.archive` IMAP-MOVEs
before it sets the local flag, `whatsapp.send_message` sends before it
stores the message — so those are allowed to finish.

- Cancellation prevents further tool calls and another LLM turn.
- A tool already running in the engine's worker pool (including IMAP,
  SMTP and subprocess-backed work) can continue when the awaiting handler
  is cancelled. Provider effects and local bookkeeping are separate steps.
  An acknowledgement loss or process failure can leave the outcome
  uncertain between them. For native mailbox effects, surface the exact
  operation receipt and recover with its request key before any retry.
- A tool that spends its time on `await` is interrupted there, and what
  that means depends on what the await was covering:
  - `compose_email` is the case this design exists for. Its draft is
    written *after* the LLM returns, so a turn cancelled while the model
    is composing writes **no draft**. `web_search` is read-only and
    leaves nothing behind either way.
  - `send_sms` awaits a thread (`run_in_executor`). The HTTP call to the
    SMS proxy can finish while the disconnected client receives no result.
  - An outbound MrCall call is left **indeterminate**. Its await is the
    HTTP POST itself, so a cancel aborts the request mid-flight: the
    call may or may not have been placed, and either way the engine
    records nothing about it.

The client-visible consequence is on **reconnect**. The desktop app
reconnects automatically and its approval card survives the drop, but
the turn behind that card does not. Answering it with `chat.approve`
after a reconnect gets `-32602` because the pending approval is gone.
Check the receipt of any effect already started before requesting a
fresh approval.

### `google.calendar.connect()` / `.status()` / `.disconnect()` / `.cancel()`

`connect` runs the PKCE consent flow and **awaits up to 5 minutes** for
the user to finish in the browser, returning `{ok, email, scope}`. The
renderer learns the consent URL from the `google.calendar.auth_url_ready`
notification, which is published *before* the await precisely so the
renderer can `shell.openExternal` without racing the flow. `cancel`
aborts a pending connect → `{cancelled}`; `disconnect` drops the stored
token → `{ok}`.

`status` returns `{connected, signed_in, email?}` and **soft-fails with
no Firebase session** rather than raising: the renderer mounts the
Calendar card from Settings before the auth handover has finished pushing
the token to the sidecar, so raising would spam a stack trace on every
mount in the auth-pending window. "Not signed in" is a valid status
answer.

### `whatsapp.connect()` / `.status()` / `.disconnect(forget_session?)` / `.cancel()`

`connect` spawns a neonize client, registers QR + connected callbacks,
publishes `whatsapp.qr_ready` on the first QR payload (base64 PNG when
`segno` is available, raw text payload otherwise) and awaits the connected
event with a 5-minute soft timeout → `{ok, jid?, reason?}`.

`status` is deliberately **cheap**: it reads module state and the on-disk
session file without importing neonize, because the renderer mounts it on
every Settings visit and loading the Go runtime there would freeze the
UI. Returns `{connected, has_session, jid?}`.

`disconnect(forget_session=False)` closes the client; passing `true` also
discards the stored session, so the next connect needs a fresh QR scan.
`cancel` aborts a pending connect → `{cancelled}`.

### `narration.predict(message?, context?)` / `narration.summarize(lines?, context?)`

Two cosmetic helpers for the "what is the assistant doing right now"
line while a `chat.send` is in flight. `predict` guesses the upcoming
action from the user's message (the immediate placeholder, before
stderr-driven narration kicks in); `summarize` condenses recent sidecar
stderr lines with the configured engine model. Both **never raise** — any failure, including
the no-argument call, returns `{"text": ""}`, which is why both
parameters are optional. Output is first-person Italian.

### `usage.today()`

Today's LLM spend for the active profile, since UTC midnight:

```jsonc
{
  "spent_usd": 0.42,      // SUM(est_cost_usd)
  "budget_usd": 5.0,      // saved LLM_DAILY_BUDGET_USD (0 pauses AI)
  "exceeded": false,      // settled plus reserved >= cap, or a recorded pricing fault
  "reserved_usd": 0.10,  // includes uncertain calls from prior days
  "remaining_usd": 4.48,
  "paused": false,
  "billing_supported": true, // selected credentials and bounded transport are available
  "pricing_fault": false,
  "resets_at": "2026-09-12T00:00:00Z",
  "calls_today": 137,
  "by_site": { "<call_site>": { "calls": 12, "est_usd": 0.08 } }
}
```

`billing_reason` may provide details when a transport is unavailable. `model_policy` reports the saved
provider, preset and effective role models, including unmeasured GLM quality.
`usage.reconcile(cursor?)` checks up to ten outstanding MrCall receipts without
paid inference and returns `recovered`, `unresolved`, `message` and `next_cursor`.
See [daily spending contract](../engine/docs/features/daily-llm-budget.md).

### `preparation.status()` / `pause()` / `resume()` / `reset_failures(stage, source)`

Persistent preparation status reports the saved batch limit, channel checkpoint
counts, current progress, failed items and an actionable stop reason. Pause
prevents new paid dispatch; resume runs one explicit bounded batch and does not
enable recurring automation. Reset is an explicit per-source retry reset.
Method names all carry the `preparation.` prefix. See the
[preparation contract](../engine/docs/features/bounded-preparation.md) for exact
fields, concurrency, retry limits and checkpoint semantics. Sync-only remains
separate and free of LLM inference.

### `preparation.external_start(since, until?, limit?, max_seconds?)` / `external_next(wait?, backlog_state?)` / `external_answer(request_id, answer?, failure?, usage?)`

One analysis batch whose model requests a job outside the engine answers, on the
operator's subscription. `external_start` returns `{started}` or
`{started: false, reason: "busy"}`, `external_next` returns `{running, request}`
and `external_answer` returns `{accepted}`. Fields, deadlines, failure and stop
codes: [preparation contract](../engine/docs/features/bounded-preparation.md).

### `memory.reconsolidate_now()` / `tasks.dedup_now()`

The two manual-maintenance buttons in Settings; both return a worker
summary dict. `memory.reconsolidate_now` runs consolidation
(`zylch.memory.consolidation`): it replays this account's pending
task-reference follow-ups, applies the version-retention policy, then folds
duplicate entities — the same "John Smith PERSON" spread across several
blobs — each pair decided by the mnemonic role and committed as one MERGE. It
answers `{ok: true, ...summary}`; `{ok: false, error, ...summary}` when company
memory is unavailable or the operation journal cannot answer — before the run
starts, or at a pair's pre-check once it is under way, when the counts so far
are kept — and `error` says why; `{ok: false, error}` when it raised. It forces
the run; the daemon's own post-update run is gated on the store's change
counter. The summary always carries its whole shape:

- `skipped`, `reason` — the run did not happen: with `ok: true`, nothing
  changed since the last sweep or another engine holds the company's sweep
  lock; with `ok: false`, the failure above;
- `no_llm` — no LLM transport for this profile; retention still ran;
- `groups_examined`, `blobs_examined`, `blobs_merged`, `blobs_kept_distinct`,
  `pair_cap_hit` — what the Settings card shows;
- `aborted_overload` — two consecutive pairs failed on an overloaded provider,
  and the run stopped;
- `pairs_decided`, `pairs_settled_before`, `pairs_review`, `pairs_failed`,
  `pairs_changed`, `pairs_without_evidence`, `pairs_deferred`, `stopped` (what
  ended the loop early: a preparation or budget refusal, an exhausted batch,
  no preparation run, or a journal that stopped answering mid-run);
- `merge_suspended`, `pairs_pending_review` — the merge gate was unhealthy and
  no pair was decided;
- `references_resolved`, `references_pending` — the task-reference follow-ups;
- `versions_pruned`, `retention_refused`, `blobs_versions_max`,
  `version_sinks_total`, `version_sinks` (`[{blob_id, versions}]`, the sinks
  this account can see, largest first, at most 100).

`tasks.dedup_now` runs the F8 dedup sweep
immediately and returns counts the renderer can phrase as "Closed N tasks
across M cluster(s)"; it tolerates a profile with no LLM configured,
answering `no_llm=True` instead of failing.
Both task dedup entrypoints retain bounded-preparation admission. A paused or
busy run refuses with JSON-RPC `-32020` and a fixed safe message directing the
caller to preparation status; it does not become an internal task error or run
maintenance despite the pause. Exception details stay private.

### `memory.restore_version(blob_id?, version_id?)`

Brings one memory blob back to a version the engine retained for it — every
rewrite and every consolidation keeps the text it replaces in
`blob_versions` — and retains the current text first, so a restore is itself
reversible. Mechanical: the version's text comes back exactly and no model is
asked. Both ids are optional in the declaration because the handler answers
`{ok: false, reason}` instead of raising: a missing id, a version that
belongs to another blob, or a blob this profile cannot see. The same
operation is `/memory restore <blob_id> <version_id>` in chat, with
`/memory versions <blob_id>` listing the ids; the slash verb is gated as
`restore_memory` like every other memory mutation and a read-only turn
refuses it, and the scheduled operator's cron template denies the RPC by
name. Engine detail: [mnemonic commit](../engine/docs/features/mnemonic-commit.md)
("Retention").

### `memory.list(kind?, cursor?, limit?)`

Reads who is in the company memory, one page at a time, for an operator
outside Desktop (the kernel reaches it with `cs rpc memory.list '<json>'`).
The population is every row of the bound company's entity family (`user:`)
that the profile may see. A row whose `#IDENTIFIERS` header states
`Entity type: STYLE` or `TEMPLATE`, or `Scope: account`, is a working rule:
it is never returned and is counted in `held_back_rules`, so another
member's legacy rule filed among people and companies stays private. Every
other row comes back in ascending id order as `{id, kind, stated_type,
content, created_at, updated_at}` plus the bank-provenance keys of a
finance-derived row; `kind` is `person`, `company`, `other` (the stated
text is in `stated_type`) or `unstated`. A row whose text contains the
company key is listed and counted with `content: null`, an empty
`stated_type` and `withheld`.

`kind` (`person` or `company`) narrows the page; absent, the page holds every
kind. `cursor` is the previous page's `next_cursor`, which is null on the last
page; `limit` is 1–200 (default 100). `counts` (`person`, `company`, `other`,
`unstated`, `total`) and `held_back_rules` always describe the whole
population, read in the same transaction as the page together with the
store's `mutation_seq`: a different `mutation_seq` on a later page means
memory changed during the reading, and records unchanged throughout still
appear exactly once. Without a usable store the answer is `available:
false` with the `memory.status` reason. A bad `kind`, `limit` or `cursor` is
`-32602`; any other failure is `-32603` with a fixed message, never the
database text, which would carry the company key. No model is asked and
nothing is written. Engine detail: [entity memory](../engine/docs/features/entity-memory-system.md)
("Listing the people and companies").

### `profiles.create(email, values)`

Creates a new profile under `~/.zylch/profiles/<email>/` and writes
`values` into its `.env`. Validates the email shape, that the profile
does not already exist, that every key in `values` belongs to the
settings schema, and that the obligatory fields are present (LLM provider
+ matching API key + email address). Returns `{ok, profile}` or an error.
**Never logs values** — only key names and counts.

Note this is the *email-keyed* legacy path; profiles created through
Firebase sign-in are keyed by the immutable Firebase uid and are created
by the app's onboarding IPCs instead.

### `settings.get()` / `settings.update(updates)` / `settings.schema()`

`get` returns the active profile's `.env` as `{values: {KEY: string}}`
with every secret field (password / api_key) **always masked**: `"<set>"`
when a value is present, `""` when absent. There is no `include_secrets`
opt-out — to change a secret the user types a new value over it.

On a hosted engine (`zylch serve`) the result carries an additional
top-level sibling, `ignored: {KEY: reason}`, naming the keys the engine
accepts but does not honour there — today `DOCUMENT_PATHS` and
`DOWNLOADS_DIR`, because a hosted profile reads and writes documents only
in its own `downloads/` folder (see
[toward-sandbox](briefs/2026-09-29-toward-sandbox.md)). `values` keeps its
shape; a client that ignores unknown top-level fields is unaffected. The
field is absent on the local stdio engine.

`update` takes `{updates: {KEY: value}}`, validates every key against the
schema, and **skips any secret whose value is still the literal
`"<set>"`** — that means the UI echoed the mask back unchanged. Returns
`{ok, applied, skipped_unchanged}`. `schema` returns `{fields: [...]}` —
the field descriptors, no values.

### `campaign.*`

These methods manage outreach metadata and prepare drafts. Sending a campaign
draft uses `drafts.send`. A non-null
`draft_subject`, `draft_body`, `draft_body_format` or `draft_cc` on
`campaign.add_contact` or `campaign.update_contact` requests a native mailbox
draft mutation, even when format or Cc is the only draft field supplied. These
requests require a stable `draft_request_key` of 16–128 characters. Subject and
body are strings. Format accepts `plain` or `html`, and `draft_cc` accepts an
address list. The engine creates a contact's first draft or patches only the
supplied fields of its exact named native draft. A replay recovers before
updating and preserves later Gmail edits. A missing named draft is never
recreated. Null draft fields only affect internal housekeeping.

`draft_subject` and `draft_body` remain null in stored contacts. Engine-owned
`dossier.mailbox_draft_id` holds the opaque native handle and
`dossier.mailbox_draft_request` holds body-free recovery keys, digests and state.
Caller dossier replacement cannot erase or rebind these reserved fields. A
metadata writer claim serializes concurrent preparation without retaining a
SQLite writer across provider IO. Provider failure never persists generated text.
Other dossier content remains research context, with ordinary campaign metadata
writes unchanged. Campaign/draft RPC parameter values are redacted in DEBUG logs.

`add_contact` is idempotent on `(campaign_id, email)`; re-adding updates supplied
metadata. `update_contact` with `state="sent"` stamps `sent_at` server-side.
The [migration](mailbox-draft-migration.md) discards old campaign text without
publishing it and preserves the remaining contact/dossier metadata.

### Keeping this file honest

The registry is the authority. To re-derive the index above after a
change, read the declared signatures straight out of the engine:

```bash
cd engine && venv/bin/python -c "
import zylch.rpc.dispatch
from zylch.rpc.methods import METHODS
for n in sorted(METHODS):
    print(n, (METHODS[n].__doc__ or '').strip().split(chr(10))[0])
"
```

The client side lives in `app/src/preload/index.ts` (typed signatures)
and `app/src/renderer/src/types.ts` (the `ZylchAPI` interface);
`engine/tests/rpc/test_contract_boundaries.py` already fails when a
preload binding names a method the registry does not have.

## Out of scope: renderer-only IPCs

A separate set of IPC channels run entirely in the Electron main
process and never reach the Python sidecar. They are NOT part of this
contract and live only in `app/src/preload/index.ts` /
`app/src/renderer/src/types.ts`. As of 2026-05-02:

- Profile / window: `profile:current`, `profiles:list`,
  `window:openForProfile`, `sidecar:restart`.
- Onboarding: `onboarding:isFirstRun`, `onboarding:createProfile`,
  `onboarding:createProfileForFirebaseUser`, `onboarding:finalize`.
- Identity (Firebase signin): `signin:googleStart`,
  `signin:googleCancel`, `auth:bindProfile`.
- Filesystem dialogs / shell: `dialog:selectFiles`,
  `dialog:selectDirectories`, `shell:openExternal`.
- **Token + transport (cross-machine, Phase 2):**
  - `account:pushToken({uid, email, idToken, expiresAtMs})` — the
    CANONICAL Firebase-token path. The renderer pushes the token
    out-of-band to MAIN (not in-band over `account.set_firebase_token`)
    because main needs it to open the remote WebSocket handshake BEFORE
    any RPC channel exists. Main caches it per window; in **local** mode it
    forwards into the engine via `account.set_firebase_token` (preserving
    the pre-Phase-2 effect — the local engine needs the in-memory token
    for outbound StarChat / mrcall calls); in **remote** mode the WS
    client uses it as the `Authorization: Bearer` handshake header and for
    `auth.refresh`. The legacy in-band `account.set_firebase_token` IPC
    stays exported for back-compat. Never persisted to disk.
  - `settings:getBackendLocation()` → `{ location: 'local' | 'remote',
    url? }` and `settings:setBackendLocation(location, url?)` — the
    per-installation backend choice, persisted machine-global in
    `~/.zylch/backend-config.json` (NOT in the profile `.env` — it's a
    property of THIS machine). Read at window-creation time to choose the
    transport. Default (and fresh-install value) is `{ location: 'local'
    }`.
  - `backend:testConnection(url)` → `{ ok: true, signedIn, uid?, email? }
    | { ok: false, code, message }` — opens a TRANSIENT WS to `url` with
    the window's cached Firebase token and probes identity via
    `account.who_am_i`. Diagnostic only (the Settings "Test connection"
    button); never touches the saved config or the live client.

Document renderer IPC details in `app/CLAUDE.md` or a dedicated app contract
document. `app/docs/active-context.md` carries current state and unresolved work,
not a growing IPC method index.
