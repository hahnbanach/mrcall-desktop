# Cross-cutting runtime contracts

<!-- doc-scope:start -->
Scope: identity, company-memory access, hosted tenant isolation and LLM billing
contracts shared by the engine and Desktop. Operating rules belong to AGENTS.md;
rollout state belongs to the living contexts and owning execution plans.
<!-- doc-scope:end -->

## Identity (Firebase) — added 2026-05-02

The Electron renderer now gates the entire UI behind a Firebase Auth sign-in (same `talkmeapp-e696c` project the dashboard uses, so the account is shared).
The renderer sends the ID token to Electron main through `account:pushToken`.
Main forwards it to local engine `account.set_firebase_token`; remote mode uses
it for the WebSocket handshake and `auth.refresh`. Both engine session RPCs
verify signed identity, selected profile owner and effective token expiry. The
ID token stays in memory and supplies the `auth:` header for StarChat. An
optional Firebase refresh token is persisted for headless renewal through
`utils/encryption.py`: Fernet when a key is configured, with local no-key
plaintext passthrough. Hosted startup requires an environment encryption key.
ID tokens and refresh tokens have different persistence contracts.
The renderer uses the official SDK with `refreshOnlyPersistence.ts`: IndexedDB
retains the refresh credential and required account metadata, excluding cached
ID/access tokens. Reading a legacy account row removes those token fields in an
atomic transaction. SDK restoration obtains a fresh ID token; main and per-window
engine sessions keep it in memory. Explicit logout removes the durable account
and invalidates late refresh results.

Profiles created post-Firebase are keyed by the immutable Firebase
UID (`~/.zylch/profiles/<firebase_uid>/`), not the email — emails can
change. The profile's `.env` carries its mailbox identity and owner configuration.
Directory identity and authenticated actors use the immutable Firebase UID.
Private storage predicates remain domain-specific: ordinary tasks and mail use
legacy mailbox-email owner IDs. These values are not company-task assignees.
Company [assignments](../engine/docs/features/task-assignment.md) use verified
actor/assignee UIDs and independently trusted company membership.

Google Calendar is a *separate* OAuth — PKCE flow on
`127.0.0.1:19275`, scope `calendar.readonly`, tokens stored through the encryption helper (Fernet with a configured key; local no-key plaintext passthrough)
in the existing `OAuthToken` table with `provider='google_calendar'`.
The Calendar OAuth is incremental: Firebase signin doesn't ask for it,
the user clicks "Connect Google Calendar" in Settings to grant it
later. `GOOGLE_CALENDAR_CLIENT_ID` overrides the packaged build-time
`GOOGLE_CALENDAR_CLIENT_ID_DEFAULT`. An optional client secret is sent when
configured: `GOOGLE_CALENDAR_CLIENT_SECRET` overrides the build-time
`GOOGLE_CALENDAR_CLIENT_SECRET_DEFAULT`. Connection refuses when no client ID
is available.

MrCall's StarChat client (`tools/mrcall/starchat_firebase.py`) uses Firebase
identity from the Desktop sign-in. Google Calendar uses the separate read-only
grant above.

## Shared company memory (since 2026-09)

Memory is per company, not per account. A profile carries `MEMORY_KEY`
(`secrets.token_urlsafe(16)`, 22 chars) in its `.env`, and every profile on
the same engine host holding that key reads and writes one SQLite store
under `~/.zylch/memory/` (`MEMORY_DB_DIR` overrides the directory; `ZYLCH_HOME`
overrides `~/.zylch` everywhere): on a local engine `<MEMORY_KEY>.db`, on a
hosted one `mc-c-<sha256(key)[:12]>/<sha256(key)[:32]>.db` so the file name
never carries the key (legacy-named stores are still opened, never shadowed);
the profile's `zylch.db` keeps mail, tasks, tokens and sync cursors.
Company families (`user:<key>`, `facts:<key>`) are visible to every key
holder; rule families (`template:<owner>`, `prefs:<owner>`) only to their
owner; `owner_id` on a company row is provenance, not a wall — the one
predicate is `engine/zylch/memory/scope.py:blob_visible`. The key is a
capability: `memory.join` is its controlled join path (`settings.update` refuses
it), a key the host does not know is refused rather than turned into an
empty store. The sweep after an update considers duplicates left by a join.
It merges a pair when the two records corroborate the same identity. Design:
[`docs/briefs/2026-09-08-shared-company-memory-implementation.md`](briefs/2026-09-08-shared-company-memory-implementation.md);
engine detail in [`engine/docs/features/entity-memory-system.md`](../engine/docs/features/entity-memory-system.md)
("Scope"); host operations in [`docs/remote-backend.md`](remote-backend.md)
("Shared company memory on the host"); app surface in [`app/CLAUDE.md`](../app/CLAUDE.md).

The local unreleased contextual-email candidate adds durable assignment
[enrollment](../engine/docs/features/assignment-enrollment.md). History-free joins
preserve the stricter company classification and its provenance; knowing a memory
key does not grant trusted assignment membership. Ordinary mail/tasks remain in
the private profile store.

### Separate profiles, shared company memory

The hosted boundary has two levels: **private profile files** and an
**explicitly shared company store**. Separate Unix users do not require
separate company databases: Linux grants access through a supplementary
company group.

| Resource | Access on the migrated host |
|---|---|
| Profile directory, mail database, credentials and downloaded files | The profile's own Unix user; sibling profiles do not gain access by sharing a company. |
| Company memory database and its SQLite sidecars | The Unix users enrolled in that company's group. |
| Another company's memory directory | Not exposed in the daemon's sandbox; its group permissions also deny access. |

`mrcall-tenant create` derives the company group from the memory key, adds
the profile user to it, and writes `SupplementaryGroups` in the unit.
The company directory has mode `2770`: its members can access it, others
cannot, and setgid makes new entries inherit the company group. The daemon
uses `UMask=0007`; its sandbox exposes its own profile directory and the
bound company directory as writable. Company files need group read/write
permissions, including the database, `-wal`, `-shm` and coordination files.

Two authorized daemons therefore open **the same SQLite file**, using the
same company capability and distinct Unix identities. WAL allows concurrent
readers; SQLite transactions and the engine's write locks coordinate writes.
This is sharing on one engine host, not replication between computers.

**Rule privacy within a company is enforced by the engine, not by Linux.**
Company facts and entity memory are shared. `memory/scope.py:blob_visible`
restricts personal template/preference rows to their owner during engine
reads and writes. Those rules are stored in the shared database; company
members have filesystem access to that database. This is not an OS-level
secrecy boundary between coworkers. Trusted company-task membership also
has its own authorization contract; knowing the memory key alone does not
grant assignment authority.

Hosted joins require the operator's `join-company.sh` workflow to update
group membership and the sandbox; `memory.join` refuses a hosted RPC join.
A local join can open an existing store on that host after preview and
confirmation. The key alone cannot bypass hosted Unix permissions.

When a hosted profile leaves, the helper removes its email- and UID-owned
personal rules while company facts remain for the other holders. It hands
off company files owned by the departing user to root with the company
group and unchanged modes, so the surviving daemons keep write access.
Deleting the last holder removes the company directory and group.
Migration backups may retain removed personal rows until that final
company-directory deletion; first-holder offboarding does not scrub them.
Host procedures are in the [remote guide](remote-backend.md#shared-company-memory-on-the-host-since-2026-09);
accepted runtime evidence and retained limits are in the
[sandbox rollout plan](execution-plans/2026-09-29-toward-sandbox.md).

## Hosted engines: one Unix user per profile (since 2026-10)

A hosted engine (`zylch serve`) is multi-tenant on one host, and the
boundary between tenants is the operating system, not the model. All seven
hosted profiles, production voice included, run as their own users, and each
has an enforced outbound allow-list (state in the plan).
Each migrated profile's daemon runs as its own Unix user `mc-<sha256(uid)[:12]>`
inside a systemd sandbox, with the engine checkout read-only and its own
root-only `ENCRYPTION_KEY`; its tools read and write only the profile's
`downloads/` and `scratch/` folders, `run_python` is refused, and
`DOCUMENT_PATHS`/`DOWNLOADS_DIR` are ignored (`settings.get` reports them
under `ignored`). Its outbound connections are limited to the hosts in its
egress policy: a per-tenant nftables table keyed on its Unix user, filled
by a dedicated resolver that refuses every other name
(`engine/scripts/server/egress_policy.py`; refusals are listed by
`egress_refused.py`). On a local engine only the profile root is refused as a
write target and attachment filenames are reduced to a basename. Threat model and criteria:
[`docs/briefs/2026-09-29-toward-sandbox.md`](briefs/2026-09-29-toward-sandbox.md);
rollout state and runbook:
[`docs/execution-plans/2026-09-29-toward-sandbox.md`](execution-plans/2026-09-29-toward-sandbox.md);
host operations: [`docs/remote-backend.md`](remote-backend.md).

## LLM billing and spending controls

Saved `LLM_PROVIDER` explicitly selects `anthropic`, `mrcall`, or `openrouter`.
Anthropic and OpenRouter use the corresponding personal API key. MrCall credits
use Firebase authentication and the shared StarChat `CALLCREDIT` pool; top-up
opens `https://dashboard.mrcall.ai/plan`. Switching providers preserves keys
and never falls back to another provider. Legacy profiles without a provider
use their saved Anthropic key when present, otherwise MrCall credits.

One CHAT turn of the company-answer chain may name two models on that one
provider. The discovery tool loop runs the profile's CHAT model. The chain
stages after it may run the CHAT pick of the protected role table instead
(`model_policy.chain_model`), always on the profile's own provider. Each
request names its model and reserves and settles for that model. On a chain
model that reasons on every request, each formatted stage states its reasoning
effort and an output cap sized for reasoning plus reply, so its reservation
bound covers both. A stage whose reply stops at that cap is asked once more at
a lower effort with a larger cap, when the time left covers the first reply,
as an ordinary reserved request. On the MrCall
credits path the pick must be a model the billing server serves, and the
billing server decides which upstream runs each request.

The engine reserves each request's maximum cost against the saved daily USD
budget before dispatch. Uncertain requests retain their holds across restarts
and UTC midnight. MrCall calls use the versioned bounded quote/execute/status
contract; an older server without that contract refuses paid work. OpenRouter
uses the validated model snapshot with endpoint and price restrictions,
through either personal keys or MrCall credits. Payment and model selection
are separate; `llm.models` discovers available models. Economy, balanced and
custom presets expose effective role models; a saved model the snapshot no
longer prices is skipped and its role follows the table; a small synthetic comparison
does not certify production quality. Automatic preparation is off by default and explicit runs have
a saved batch limit (default 25 steps).

Engine contracts: [`engine/docs/features/daily-llm-budget.md`](../engine/docs/features/daily-llm-budget.md)
and [`engine/docs/features/bounded-preparation.md`](../engine/docs/features/bounded-preparation.md).
`MRCALL_PROXY_URL` selects the billing server (default `https://zylch.mrcall.ai`).
App behavior: [`app/docs/bounded-preparation.md`](../app/docs/bounded-preparation.md).
