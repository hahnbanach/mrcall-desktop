# Company task assignments

## Availability and authority

The explicit company task subtype ships in Desktop `v0.1.56`. Signed operations,
RPC, provider protocol fixtures and scoped draft enforcement have executable
local acceptance under the [delivery plan](../../../docs/execution-plans/2026-10-08-explicit-task-assignment.md).
The original acceptance verified six hosted company engines with root-owned
trust, independent signing material and complete reads on the tested assignments.
Both clones used kernel `v0.51.0` for that acceptance. Café 124's four profiles share
one space. MrCall support and Mario share support's company space after the
separately authorized [fenced join](../../../docs/execution-plans/2026-10-08-mrcall-company-memory-sharing.md),
with private mailbox and task isolation. The join acceptance verified
authenticated assignment reads for both members. It used no real assignment
or customer send.

Private [ordinary tasks](task-management.md), including Qonto financial rows,
retain their own storage and visibility. Assignment records share only company
space, exact RFC thread identity, stable actor/assignee UIDs, revision, covered
inbound identities and audit. They contain no message body or company capability.
`assigned_tasks` holds the current row; `assigned_task_events` retains operations;
`assigned_task_receipts` retains exact retry acknowledgements.

## Contextual email enforcement — unreleased development

The local [contextual-email workstream](../../../docs/execution-plans/2026-10-08-contextual-email-assignment-guard.md)
extends assignment holds to engine draft creation, content updates and the final
engine email transport, including generic chat and drafts composed before assignment.
This is separate from the published scoped policy above and is not activated in
the six hosted engines or installed clones.

[Durable enrollment](assignment-enrollment.md) distinguishes never-enabled
companies from managed or ambiguous legacy stores. An empty ledger or missing
trust cannot disable a managed company's reply guard. Fresh never-enabled local
profiles keep contextual email without privileged host configuration.

A reply binds the exact owner-scoped archived original, RFC root and target.
All supplied threading identities must agree; private draft source metadata is
retained. Assigned, pending, conflicting, unknown and acknowledged closed targets
hold the write or send. Only a verified later inbound outside closed coverage can
return operator work. Unrelated threads from the same sender remain independent.
Generic tool approval never overrides company ownership.

Provider/source evidence is gathered before the company writer lock. Final
admission rechecks enrollment, identity, membership, company binding, join fence
and assignment revision under that lock. Private draft mutation checks the
current persisted row under its writer reservation. Persisted send admission
checks the current claim and exact content/binding, retaining the reservation
through provider handoff. A stale standalone snapshot cannot overwrite or send a
draft that has become a bound reply. Existing sent/uncertain claim semantics
remain applicable.

Source-free standalone composition retains ordinary approval behavior. Arbitrary
prose is not semantically classified as reply intent; known source/task context
and already-bound drafts cannot use header removal as an exemption. Fixed-template
kernel first-contact bulk delivery remains outside this engine reply policy.
Legacy task-orchestrator Gmail/Outlook modules remain unavailable; guarded call
sites do not establish working OAuth provider integration.

This policy certifies engine effects, not external mailbox actions. Under the
[mailbox contract](../../../docs/mailbox-drafts.md), the kernel delegates
composition and every draft effect to the engine. The engine commits a body-free
operation reservation before entering the company policy lock for source-bound
creation or transmission. Sparse interactive edits retain the native source
headers and use the same operation fences. Scheduled composition checks current Sent and existing native drafts
before generation. Manual edits/sends from Gmail remain outside engine enforcement.
This change does not activate the separate contextual-email enrollment candidate.

## Operator configuration

Starting with hosted dev6, a failed mailbox membership check writes
`assignment.mailbox_binding.unverified` once per rejected active mailbox to
the engine unit journal. The label shows only the first ASCII letter or digit
of the address, when available. The same `evidence_ref` is present in the
profile's private `diagnostics.events` response for the request trace. Match
it to an active row from `mailboxes.list` by taking the lowercase hexadecimal
SHA-256 of the row's UTF-8 `id`. This also distinguishes identical masked labels.
In dev6, an unrelated active mailbox could make an entire projection unavailable.
In strict projection, an unassigned thread whose archived component is
wholly in the actor's verified mailboxes can be projected even if the profile
also connects mailboxes verified to other company members. Provider reads
remain inside the actor's verified mailboxes. A complete Sent scan includes
every such mailbox, including aliases with no archived row in the thread.
Before returning a result based on this narrower scope, the engine rechecks
membership, active mailbox bindings and the thread rows. A mixed component,
an unbound active address or a source whose mailbox cannot be identified stays
held. Direct source confirmation and closure keep their existing full checks.

The marked scheduled draft admission uses the profile's active primary
mailbox. Copies with an equal RFC Message-ID and
sender address collapse to one logical mail. The primary row represents it
with its UUID. Different senders or duplicate identities within one mailbox
hold. An absent primary conversation holds, and Sent observations include all
active mailboxes. The draft writer rechecks component authority and the exact
primary source under its reservation. The bound inventory contains only active
mailboxes, with at most 20 entries and a SQLite deadline on the read. Signed
operations, scheduled sends, person requests and unmarked assignment projection
retain strict admission. Marked scheduled draft reads support copy-aware observations;
peer evidence must be complete, including Sent coverage, even when the peer has
no primary copy of the inbound message. A primary source is still required for draft
admission. Unmarked thread and reply-need reads retain their ordinary copy scope,
including the configured colleague classification.
Marked Sent observations use exact-root entries within the existing bounded cache;
independent roots can be read concurrently and each rechecks the live folder state.
The configured colleague roster excludes those senders from inbound coverage.
Sent evidence continues to require the verified member sender and provider identity.
When marked projection finds one missing exact Sent witness, it verifies the
provider identity and inserts the absent archive row once, without updating
existing mail or the sync cursor. It then repeats projection once. Concurrent
archive insertion does not replace live Sent verification. Reprojection lifts
the hold only with complete evidence for the original provider witness.
For reopened assignments, the previous covered reply carries observation-only
proof from the fresh Sent headers. Legacy omitted references are accepted when
the verified live chain matches the inherited ancestry. Live ancestry determines
whether the reply covers new inbound and therefore still holds.
Unavailable or conflicting evidence stays held.
Copy-scoped provider reads use metadata-only logging. Refusals write stable
condition codes through private RPC logging without message data or exception
contents. Marked reads retain allowlisted ancestry and authority predicate codes
in the refusal response. Sent candidates require a verified member sender. The strict task-source diagnostic identifies an unreadable stored
mail by its UUID, without exception text. An exact RFC Message-ID task source
resolves only to a unique stored message in an active mailbox of the owner and
the verified conversation component. Missing or ambiguous sources remain held.
The evidence query closes its result even when identifier parsing raises.

The engine reads public trust at the fixed path
`/etc/mrcalld/assignment-trust/<space-id>.json`. Version 1 requires exactly:

```json
{
  "version": 1,
  "issuer": "host-operator",
  "space_id": "<company ProjectSpace UUID>",
  "public_key": "<base64 raw Ed25519 public key>",
  "members": {
    "<Firebase UID>": ["person@example.com"]
  }
}
```

Aliases are unique normalized mailbox addresses. The document must match the
bound company space. The file and every parent directory must be root-owned,
non-symlinked and not group/world writable. There is no tenant-controlled path
override. Missing, malformed, revoked or unsafe trust refuses assignment access;
it never means an empty authoritative assignment ledger.

The independent signer reads
`/etc/mrcalld/assignment-signing/<issuer>.pem`. It must contain the matching
Ed25519 private key, be root-owned and exclude all group/other permissions.
The engine needs public verification material only. Creating/installing these
files and enabling real users require separately authorized host operations.
For the unreleased contextual-email candidate, use the ordered
[enrollment procedure](assignment-enrollment.md#privileged-enrollment) instead of
installing public trust directly; managed enrollment must commit first.

`engine/scripts/server/assignment_approve.py` accepts one exported intent JSON.
Run it with the engine Python environment under the independent host operator's
root authority. It displays the whole intent on stderr and requires the literal
`APPROVE` before emitting the signed grant JSON on stdout. It refuses unprivileged
execution. This is a separate OS authority, not a TTY check or chat approval;
there is no signing RPC or tenant key. Grants expire with the exact intent,
whose lifetime is at most five minutes.

## Mutation contract

Assignment, reassignment and close bind verified Firebase actor, company space,
thread/task identity, expected revision and the complete operation payload.
Source confirmation and close coverage, when present, are part of that payload.
A first-statement SQLite writer lock covers final membership/binding/revision
checks, mutation, audit and nonce consumption. Provider IO happens outside it.

An unchanged operation/grant retry returns its stored receipt, including after
intent expiry, only with current valid identity, membership and verification key.
Changed bytes, consumed nonce for another operation, stale revision, revoked
membership, wrong company or invalid signature refuse. Read-only requests cannot
commit even with a valid grant. Caller `actor`, `interactive` or approval flags
cannot replace independently signed authority.

Direct filesystem writers with company-database write access remain trusted.
The grant protects the API mutation boundary; it is not tamper-proof storage
against root or other trusted local database writers.

## Evidence and lifecycle

A nonautomatic message is not proof that a human wrote it. The engine must
validate its own scoped message against the owner's actual Sent folder, exact
RFC identity/thread/recipients and stable provider UIDVALIDITY, and reuse the
archive's automation checks. An unconfirmed member reply remains a held
candidate needing human verification. A separately signed exact-source
confirmation records supervised provenance. Manual assignment is explicit
operator authority and is labelled separately from answer confirmation.

The hold of a member's own message has a limit. `_project`
(`services/task_assignment_projection.py`) releases the thread when the
newest message from outside the company is newer than every holding member
message and older than `MEMBER_ACTIVITY_HOLD_HOURS`: the customer wrote last
and nobody answered in time. A message the archive flags automatic, such as
an out-of-office reply, is not the customer writing. The default is 72; `0`
or a negative value keeps the hold without a limit. The released projection is `normal` with reason
`MEMBER_ACTIVITY_HOLD_EXPIRED` and keeps its reply evidence. While a member
wrote last, the thread stays held. A release reads the complete Sent
membership first, so a newer member message that only the Sent folder holds
keeps the thread `unknown` until the archive stores it. A missing message
time keeps the hold. Each engine judges with its own archive and the Sent
folders of its own mailboxes: when a member answered last from their own
mailbox and the customer then wrote only to another account's mailbox, that
member's engine keeps the hold.

The holds bind the scheduled operator. A person's request through the
profile's operator MCP is admitted on every assignment state: under the
person-request marker (`services/person_request.py`, scoped to an explicit
person action and refused under a scheduled origin) the mailbox effect policy
keeps the exact source binding without applying a scheduled assignment hold.
The mailbox candidate also scopes explicit interactive composition this way.
Scheduled runs never carry the marker. Their composition and transport retain
current source, ownership and launcher restrictions.

Close requires nonempty complete fresh inbound identity coverage, including archived mail.
It rechecks source immediately before commit and rechecks private-store identities
inside the company CAS transaction. Dates are annotations, not a closure cutoff:
a later new identity with the same or older Date returns operator work without
restoring the previous assignee. Active assignment retains later inbound with
its human. Incomplete or conflicting evidence remains visible and held.

Close is scoped to the original creator/source owner's authenticated engine;
another member's empty private mailbox cannot establish closure coverage.
Company-wide assignment reads do not expose private mailbox rows. A local kernel
handled record alone cannot close ownership; only the exact engine acknowledgement
can settle it, and failed acknowledgement leaves held work visible.

## Joins and rollback

Company joins refuse source stores containing assignment state or history, and
incomplete assignment schemas, before profile/env/store changes. A separately
reviewed lossless history migration is required to lift this restriction.
Disabling trust denies access/mutations without deleting assignment history or
receipts. The unreleased enrollment candidate also preserves the stricter
classification and provenance on history-free joins, without granting destination
membership. Older builds without this join guard must not perform joins involving
assignment-bearing stores. Rollback retains all assignment tables and audit,
and the candidate enrollment latch.

Offline source/SQLite/RPC fixtures establish their observed cases. They do not
prove production key permissions, real mailbox parity/latency, installed Desktop
behavior or FULL acceptance on both maintained clones.
