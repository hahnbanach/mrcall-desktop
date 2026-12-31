# Mailbox draft contract

This contract describes shared mailbox draft operations. See the
[Desktop delivery plan](execution-plans/2026-11-23-mailbox-drafts.md) for
installed evidence and remaining acceptance.

## Identity and ownership

The engine's `services/mailbox_drafts.py:MailboxDrafts` is the shared draft
surface for Desktop, chat, MCP and kernel RPC callers. Editable content lives
in the authenticated primary mailbox, accessed with its existing IMAP app password.
Additional IMAP/PEC archive sources continue to sync; draft mutations are scoped
to the primary mailbox, also when the mail being answered lies in another one.
The engine's `mailbox_operation_receipts` contains immutable effect
identity and hashes, without editable message bodies.

An opaque `imap:` handle binds the owner, exact primary mailbox/server, Drafts
folder, UIDVALIDITY and UID. A saved external edit can replace the message and
therefore its handle. Clients list and read current drafts before an explicit
mutation. A missing old handle refuses without heuristic rebinding by thread,
subject, body or recipient. Conversation headers find existing work before
composition; they never adopt another message for an old operation.

The adapter is `email/imap_mailbox.py:IMAPMailbox`, extending the existing primary
mailbox selection, IMAP client, complete ReviewMailbox inventories and exact
RetirementMailbox MOVE/COPYUID helpers. Each facade owns a separate connection
and a bounded lock/deadline scope. Folder reads require complete observations except the reported partial or unavailable
header inventory of a person’s new reply.
Quoted and atom Gmail labels are parsed as structured IMAP attributes; reserved
Sent and Draft/Drafts labels retain their meaning. Malformed metadata refuses.
Trash uses exact UID and UIDVALIDITY proof plus recoverable destination evidence;
COPY/global EXPUNGE is never a fallback.

A message is complete when its bytes match the length announced for that
transfer. `RFC822.SIZE` is no proof: Gmail reports another size for some drafts
whose body arrives whole. One session lasts at most 120 seconds, so it transfers
the body of a named draft once: a later look at the same message, in Drafts or
in Trash after the move, compares headers, reported size and Gmail identity, and
reads the body again only when they differ. Gmail folds the long lines of
`BODY[HEADER]` differently from those of the whole message, so the comparison
ignores folding.

Existing drafts with attachments remain visible and recoverably deletable;
unsupported editing or sending refuses before dispatch. Sparse header changes
preserve omitted MIME alternatives. An edit moves the exact old message to
recoverable Trash before one replacement APPEND. It uses a distinct generated
Message-ID and an operation marker, verifies content and returns a new handle.
A lost APPEND acknowledgement is reconciled without another APPEND. Body-free
progress proof and source reservations retain uncertainty through an empty-Drafts
gap. Desktop, task/chat approval and campaigns adopt the returned new handle.

## Drafts and the mail archive

A draft lives in the mailbox.
[Sync leaves drafts out](../engine/docs/features/email-archive.md#key-features) of
`emails`, the archive whose readers take every row for sent or received mail. Sending a
draft creates a new message with its own UID, and sync stores that one like any sent mail.

Releases before `hosted-engine-0.1.57.dev88` stored Gmail's drafts as mail that our side had
sent. `engine/scripts/repair_draft_rows.py` moves such rows to the table
`quarantined_draft_rows` of the profile database, which no reader of `emails` sees. Each row
is complete there, with its proof and the digest of the run that moved it, and the script
puts a run back by that digest. Its [plan](execution-plans/2026-12-24-draft-not-sent.md)
holds the proofs, the digests and the rows that remain in `emails`.

## Public paths

| Surface | Operations |
| --- | --- |
| Native RPC | `drafts.list`, `drafts.get`, `drafts.create`, `drafts.update`, `drafts.trash`, `drafts.send`, `drafts.send_status`, `drafts.compose_reply` |
| MCP | `list_drafts`, `prepare_reply`, `recover_reply`, `send_reply`, `delete_draft` |
| Desktop | Email → Drafts; current content, sparse edits, send, Trash and pending-operation recovery |
| Existing tools | Storage draft adapters, chat, task approval and slash commands call the same engine service |

`drafts.list` returns the complete current draft array or JSON-RPC error
`-32030` with a safe cause when the inventory fails. `drafts.get` returns
`{ok, draft, cause, draft_id}` on a successful lookup or an absent draft.
Get and mutation handlers return safe refusal or receipt results for mailbox
service failures. Mutations use opaque full draft IDs and stable request keys.
The MCP verifies its grant and exact mailbox on every effect. A person's
explicit request keeps the binding to the mail it answers, while scheduled
callers retain assignment and eligibility holds. An explicit reply target wins over a shared
conversation root: a draft for an older inbound remains untouched and does not
replace a reply to a newer inbound.

`drafts.compose_reply` serves two callers. A person's request is a call without
`operator_origin`; `services/person_reply.py` answers it with one draft or one
named cause, in the result that the
[RPC contract](ipc-contract.md#a-persons-reply) specifies. The person may name
the mail, bring the text, replace the Cc or a draft, or check without writing.
The order is fixed: choose the mail, look for a draft that already answers it,
build the context, obtain the text, write. Drafts are checked before a model is paid. After the text exists the engine
compares the mail being answered
and the instructions again, not the rest of the thread. The person's own text
needs neither a model nor instructions.

For a person the Drafts folder is read by headers alone
(`IMAPMailbox.draft_headers`, `services/person_drafts.py`): one request for the
whole folder, whatever its drafts weigh. The reading is complete when a search
names no draft whose headers are missing; a draft saved meanwhile is read in one
more round. The engine retries missing headers once. If some drafts still cannot be read,
it reports their count and warns that one may answer the same mail. A named
replacement must be readable. An interrupted write stays uncertain while an
unreadable draft could be its result. A successful individual UID fetch that
returns NIL or no header counts as an inventory observation, even if it is the
only draft in the folder. A failed folder reading is retried on fresh connections, at most twice more within
about 15 seconds. Temporary login response codes are retried, while credential
rejection stops retries. If the inventory is still
unavailable, an ordinary new reply proceeds with a warning that a draft answering
the same mail may already exist. Replacements and interrupted operations still
require reliable inventory. The final inventory contributes its warnings to the saved
reply. A temporary failure proven to precede APPEND, or a tagged temporary NO
that explicitly rejects APPEND, is retried on fresh connections within the same
receipt and a 15-second preparation deadline. Before retrying, the engine saves
a warning that another draft may have arrived after the inventory was read.
APPEND and readback
retain their usual deadline. A failed write is reported as a write failure. The only whole
drafts transferred are the one named by `replace_draft_id` and the one the
request wrote. `drafts.list`, `drafts.get`, scheduled and MCP preparation read
whole messages and present them strictly.

Direct `mode=send` requires a scheduled origin; interactive sending names an
existing draft.

Scheduled calls carry `operator_origin: "scheduled_operator"` and
`operator_origin_version: 1`. The engine checks current conversation, Sent,
existing drafts and assignment eligibility before generation. Existing drafts
remain for human review in either mode. Draft mode creates one mailbox draft;
send mode composes and dispatches without creating a draft resource.
The marked scheduled draft admission groups archived copies by RFC Message-ID and sender address,
using the active primary row as its exact source. Other active mailboxes
contribute Sent evidence. Scheduled transmission retains strict archive admission.
The `scheduled_copy_reads: 1` capability permits the marked scheduled draft caller to
use the same copy-aware scope for discovery and source reads. Unmarked callers
retain strict behavior and can hold a conversation before draft admission.
Configured colleague addresses are excluded as scheduled reply sources.
An active caller roster requires `scheduled_colleague_answers: 1` and supplies
`colleague_roster_sha256`, the digest of the normalized roster specified by the
[RPC contract](ipc-contract.md). The engine verifies a supplied digest at admission
and pins the roster for preparation. The provider observation checks for a later
nonautomatic reply from a roster address that answers the exact latest message
from that customer on the same RFC root. The reply must address the customer in
To or Cc and have consistent threading headers. Draft, deleted, Spam and Trash
messages do not count. A newer or equally recent message from the same customer
prevents that colleague answer from settling the selected source. With a roster,
the provider answer check runs again inside the final mailbox-effect policy.
A newly established answer holds the effect with `scheduled_answered`.
A digest mismatch or a changed pinned roster refuses with `colleague_roster_mismatch`.
Both causes preserve a not-dispatched effect outcome. Recovery of an already
admitted operation retains its receipt and does not require the current roster to match.
Full-MIME source matching normalizes surrounding header whitespace and requires
one nondefective Message-ID header on exactly one source message. Ambiguous or
incomplete source identity refuses before generation. A complete, stable Gmail
or IMAP inventory with zero exact source matches can establish absence from the
eligible source inventory. Every candidate must have a valid header block,
exact Message-ID and byte count consistent with its literal length. Gmail's
reported `RFC822.SIZE` can differ as in the ordinary full-message reader.
Other providers require size agreement. Gmail native message identities must be
distinct. Both selections require a unique selectable folder, fresh valid
UIDVALIDITY, a stable message count and valid UID lists.
For a negotiated absence observation, the reader retains every provider line
and literal from the greeting through peer closure after LOGOUT. One
recognizer qualifies the record after closure. It requires the authenticated
capability observations, both LIST and read-only EXAMINE observations, both
SEARCH results and every requested FETCH to agree, with recognized responses
and successful tagged completions throughout. Both searches must name the
requested source, and each returned candidate must match a searched header
substring. UIDNEXT exceeds the observed UIDs and message count. Each requested
UID requires one complete FETCH with
unambiguous literal boundaries, sequence identity, valid flags and bare decimal
numeric metadata. Candidate ancestry must pass the existing RFC ancestry checker.
LOGOUT requires BYE followed by tagged OK and peer EOF within the deadline.
Any unrecognized, contradictory or incomplete response refuses through a finite,
content-free observation cause
in the existing failure path. For an admitted context failure, the stored
result keeps `reply_context_check_failed`; private operation attribution retains
the finite `observation_reason` alongside the original actor binding. The path
with an exact source present discards the record without replaying it.

A scheduled draft caller that negotiates `scheduled_missing_source_hold: 1`
and supplies `missing_source_hold_version: 1` can receive `mailbox_source_missing`
with `effect_certainty: not-dispatched`. Before admission, the hold reports the
exact request, root, source UUID and RFC Message-ID, without an operation ID.
The final database observation binds the current owner, provider endpoint,
unique archived source and component, checks outstanding mailbox receipts, and
resolves admission under the original key. The same final key and pending-source
check applies to other negotiated pre-admission no-effect dispositions. A
matching admitted operation is recovered instead.
A later fresh attempt requires fresh source evidence. If the source disappears
during pre-dispatch revalidation of an admitted operation, the same receipt and
binding checks accompany its stored `failed_before_dispatch` state with
stage `context` and cause `mailbox_source_missing`; the opted-in response adds
the bound hold and retains the original operation and reservation identities.
The final admitted no-effect observation checks the original bound payload,
operation and paid identities, actual mailbox receipt and all applicable pending
source receipts under the same writer lock. The authoritative source Message-ID
and requested root obey the admission limit of 998 UTF-8 bytes. The stored
thread alias retains its existing Message-ID validation, including historical
aliases longer than the admission limit.
Contradictory or incomplete proof prevents presentation of a definite no-effect
outcome on recovery.
Without opt-in, callers receive the existing RPC refusal or admitted failure
shape. Possible mailbox writes retain their original reconciliation boundary.

A person's reply goes to every usable external address in the source's
`Reply-To`, or to the sender when no usable external address is present. Unquoted display
names do not discard usable addresses. This includes contact forms sent from our own mailbox. The
result names the actual recipients and warns when they differ from the sender
or any Reply-To entry cannot be used.
The engine stores the header at sync, including the original inside certified
mail. For an older row with no stored header it attempts one bounded read from
the source mailbox. This connection is closed before reading Drafts. If the lookup
fails, it asks the person to check the recipient.
When no mail is named and no other mail is answerable, it checks at most the
three newest legacy own-sender candidates, stopping at the first answerable one.
It retains the source's Cc addresses, excluding its sender, the reply recipients,
our aliases and current and former mailboxes. A malformed Cc keeps readable
addresses and reports the rest. A scheduled reply to a different Reply-To
address is held for review with a cause; other scheduled replies go to the
sender alone. For a legacy row, scheduled preflight checks Reply-To in the
exact live source already read for Sent coverage. Member-reply evidence checks the live source's Reply-To when
the sent answer addresses another recipient.

`services/person_reply.py` answers mail of every mailbox the profile has or had;
[the reply contract](ipc-contract.md#a-persons-reply) says which copy counts and
whose addresses are the company's. After sending, sync can close the task of an
active mailbox. An answered task of a switched-off mailbox stays open.
Scheduled replies and MCP preparation answer mail of the primary mailbox only.

The MCP sends the draft a person names, whoever wrote it. The stored mail it
answers is found by `In-Reply-To` in any mailbox and under any stored thread ID.
The completed mailbox receipt of a reply request identifies the source row
while it exists. Completed ordinary edits retain that binding through their
update receipts when In-Reply-To remains the same. A receipt that reuses an
existing draft does not establish its source; the native draft's Message-ID
identifies the receipt that wrote it. The original prepared receipt supplies
the source even if an ordinary edit inherited an incorrect or missing source ID.
Otherwise, different senders sharing that Message-ID make the source ambiguous. The draft's thread and references must be established by the source
and its copies. The MCP refuses an absent or ambiguous source with
`exact_reply_source_unavailable`; `drafts.send` is the person's direct sending route.

A person's reply to certified mail answers the original inside the envelope:
its Message-ID is the reply target of `In-Reply-To`, `References`, the draft
lookup and the source fence. Receipts, and envelopes whose original is not
stored, are refused with their own cause. Scheduled and MCP preparation refuse
certified mail.

One conversation can be stored under `<ID>` and under the HTML-escaped form of
the same ID, `&lt;ID&gt;`, because replies that the engine sent in September 2026
carried escaped threading headers and the customers' programs copied them.
`Storage.get_thread_emails` returns both halves for either form, so the source,
the history, later mail and an earlier answer are read from the whole
conversation. `thread_id_forms` in `zylch/utils/msgid.py` matches the plain ID
and its exact HTML-escaped forms. The lookup also matches legacy thread text
whose first identifier agrees with a stored References, In-Reply-To or
Message-ID identifier, and nonstandard thread keys whose References starts
with the requested identifier. New rows store `<ID>`; stored rows keep the
form they have. The result names the plain ID, and
`In-Reply-To` and `References` of the draft carry identifiers read from the
headers, ignoring surrounding comments, commas and words. A bracketed
identifier without an @ can be the stored conversation root. Only writable
identifiers appear in the reply headers. References keeps
the root, answered mail and newest intervening identifiers within 100 IDs and
16,384 characters including separators. The sync identity is the original
Message-ID text, so existing rows and operation receipts stay usable. A draft in the
folder whose own threading headers are escaped still counts as an answer to its
mail. `In-Reply-To` and `References` are folded only between complete
identifiers, at up to 998 characters a line, so that no identifier is ever
written as an encoded word. Body encoding and other headers keep their ordinary
MIME policy, and control bytes are excluded from threading identifiers. The
engine reads the encoded identifiers that releases before `dev92` wrote, also
where the space between two of them is missing; such a draft leaves with plain
identifiers once it is edited or sent. After a way back to `dev91`, sending a
draft that `dev92` or later wrote with long identifiers can end as
`imap_draft_changed_before_send`; `cs draft-reply --replace` writes it again.

## Reply generation and recovery

For a person, generation always asks for a text. The answer is one JSON object
with `body`, `reason` and `missing_facts`, accepted inside a code fence; doubts
and missing facts are returned next to the draft. The request states adaptive
reasoning with effort `low` and one limit of 16,384 tokens for reasoning and
text, and carries the schema where the model's published metadata supports it. An
adapter model decides its own request. An answer cut off by the limit is a named
cause and writes nothing.

Whether the mail needs a reply is the person's decision, already made. The
prompt says so for every kind of mail, published instructions not to reply
included; the model's opinion goes in `reason`. An answer without a usable body
is asked once more with a statement of the omission. The second request reserves
its own maximum in the daily budget and starts only after the first one is
settled (`PersonOperations.may_dispatch_again`); a third never starts, and
scheduled and MCP operations keep one paid request. If there is still no text,
the refusal carries the model's reason in `review`, also when its key is repeated.

The rest of this section describes scheduled and MCP generation. It requests one
closed strict JSON-schema object with exactly four required fields: `decision`,
`body`, `reason` and `missing_facts`.
`decision` selects `draft` or `needs_review`. A draft requires a nonblank plain-
text body of at most 65,536 UTF-8 bytes and an empty facts array. Its internal
explanation may be empty or nonblank within 4,096 UTF-8 bytes. Only the body
reaches the mailbox writer; the auxiliary explanation is discarded. Review
requires the literal empty body and retains the existing private review result.
Duplicate or extra fields, invalid Unicode, contradictory values, incomplete
output, tools and refusal fail before mailbox effects. The
[private decision brief](briefs/2026-11-25-flat-reply-decisions.md) and
[verification plan](execution-plans/2026-11-25-flat-reply-decisions.md) own the
candidate's scoped evidence. The full schema is included in bounded pricing and
provider capability checks.
The existing provider selection remains authoritative. MrCall bounded quotes
refuse missing format capability before inference. Personal-provider paths send
the strict format to the selected provider, which can refuse it remotely;
OpenRouter requires the parameters and disables fallback. No route silently
drops the format or selects another provider. A generation refusal precedes
any mailbox draft or SMTP effect.

The provider enforces the structural schema. Local review validation requires
a nonblank reason of at most 4,096 UTF-8 bytes and up to 20 genuine missing facts,
each nonblank and at most 1,024 UTF-8 bytes. A policy escalation may have zero
missing facts. The prompt states these bounds; malformed values remain held
with fixed field/constraint causes and no generated text in the failure record.
Generation usage can already be settled when a local validation fails.
`failed_before_dispatch` and its `not-dispatched` certainty describe mailbox
effects, not the absence of a billed model call. Recovery preserves both facts
and never repeats that original generation. See the
[compatible reader requirement](mailbox-draft-migration.md#compatible-rollback).

The generation receipt and mailbox effect have distinct identities. Composition
returns `generation_operation_id` for generation. A completed direct send exposes
the mailbox receipt as `operation_id`. A completed draft exposes `draft_id` and
`mailbox_operation`; its top-level `operation_id` remains the generation ID.
New pre-mailbox generation failures use `failed_before_dispatch`. A retained
older `uncertain` generation without a mailbox receipt recovers that same outcome
without requiring a nonexistent receipt or calling the model again. Existing
generation, budget reservation and mailbox send identities stay bound to their
original request across restart.

## Campaign preparation

`campaign.add_contact` and `campaign.update_contact` preserve ordinary campaign
metadata. A non-null `draft_subject`, `draft_body`, `draft_body_format` or
`draft_cc` requests a mailbox mutation, including when format or Cc is the
only draft field supplied. This requires a stable `draft_request_key` of
16–128 characters. A contact without a native draft creates one. A contact
with `dossier.mailbox_draft_id` patches only the supplied fields of that exact
message and adopts the returned replacement handle. An externally sent or
deleted container is never recreated. Null legacy fields only clear internal
housekeeping values.

The old `CampaignContact.draft_subject` and `draft_body` fields stay null.
The dossier holds the current opaque handle and protected, body-free replacement lineage plus a
`mailbox_draft_request` record with the request key, receipt key, input digest,
operation kind and recovery state. Clients cannot replace those bindings.
The profile writer reserves each contact's preparation before releasing the
transaction for provider I/O. Concurrent calls and a crash after provider receipt
completion recover that original operation before another effect. Repeating a
completed key reads the current mailbox object without overwriting later Gmail
edits. Replaying an older create or edit key preserves a later contact claim
and does not block a fresh subsequent edit. Provider authorization failures remain explicit and retain no generated
text in the contact. Closed campaigns refuse new draft preparation.

Campaign sends use `drafts.send` with the named native handle. The fixed-template
bulk sender remains a separate existing path and does not adopt a draft store.

Fixed-template campaign queueing uses the same producer with explicit
`draft_body_format=html` and `draft_cc`, preserving the rendered MIME and copy
recipients. The engine writes its protected native handle; a caller cannot adopt
an arbitrary draft through dossier replacement. Fixed-template direct SMTP sends
remain separate and unchanged.

## Sending and replay

A send reads the current named draft, including saved recipient and body changes.
`email/imap_mailbox_smtp.py` submits its raw MIME with an engine-generated
Message-ID through the existing mailbox SMTP credentials and timeout. MIME
alternatives remain intact; Bcc recipients are envelope-only. Every recipient
must be accepted before DATA. The transaction never retries DATA. A draft
externally sent or deleted is not recreated. Direct scheduled replies use the
same raw SMTP path without any intermediate APPEND.

SMTP does not consume the draft. Only exact Sent confirmation permits retiring
the original sent UID and snapshot. Receipt progress survives restart. A changed
or missing original never authorizes moving a newer draft. `drafts.send_status`
is read-only toward the mailbox, including after Sent confirmation. If cleanup
remains pending, Desktop offers Remove sent draft. That explicit action repeats
the original send key to finish retirement without another SMTP submission.

The engine commits dispatch-possible state before the provider mutation. A
network timeout, lost acknowledgement, unavailable Sent or empty search leaves
the operation unconfirmed. Recovery only observes Sent for the original
Message-ID; it never retransmits. A canonical mailbox plus exact RFC source
fence spans preparation, named-draft sends and direct sends while delivery is
unconfirmed. Confirmation ends that fence, while the original request key
permanently identifies its original operation and message.

Authoritative provider rejections establish non-dispatch only when the failed
mailbox mutation itself is rejected, or authorization fails before it starts.
A failed readback after a successful mutation remains uncertain. A new explicit
attempt after definite non-dispatch receives a new key. Approval cards apply
only explicit changes, so unchanged hydrated fields cannot replace later Gmail
edits. A failed update prevents the subsequent send. Atomic native-handle reservations
exclude simultaneous send/update and update/update effects while an operation is
reserved, dispatch-possible or unconfirmed. Elapsed time alone never releases that
fence. A person's reply to the same mail settles an interrupted create or update
five minutes after its last recorded step, from one complete reading of Drafts:
the write can no longer arrive, so the folder says whether it did. A send stays
fenced until Sent confirms it.
A saved update can settle through a read-only check of its distinct replacement
Message-ID, unique per-update MIME marker and normalized requested-field digest. Matching old content alone is insufficient. Missing proof stays fenced;
no update is repeated. These receipts contain hashes and field names, never text.

Accepted send and Trash keys are durably bound to the exact operation. When a
new key resolves to an existing named send or in-flight Trash, the engine
binds it before recovery or cleanup in the same serialized writer that checks
for conflicting identity. The body-free `mailbox_operation_request_aliases`
table binds the owner and secondary key to the original receipt. Canonical
keys and aliases share one namespace per owner. A key bound to a different
draft or operation refuses. Recovery and status return the canonical operation,
Message-ID and original `request_key`, including when looked up by an alias.

`drafts.send_status` resolves the supplied key and exact named handle, observes
Sent when applicable, and may record the observation in the existing receipt.
It creates no new reservation or alias and performs no mailbox mutation. An
absent request returns `named_send_operation_not_found` without a provider
draft read. MCP can recover with the original key or an accepted alias. A new,
unbound key presented to MCP for an already retired handle fails the current
draft lookup with `draft_not_found` before any binding.

## Authorization and migration

Primary mailbox access uses the existing IMAP/SMTP app password from the
profile's `EMAIL_PASSWORD`. Additional IMAP mailboxes decrypt their stored
secrets for synchronization. The six `mailboxes.*` management methods and
owner-only `settings.get_secret` have their own
[credential contracts](ipc-contract.md#historical-method-index). Draft RPCs
accept and return no credentials. Firebase authenticates Desktop and remote
engine sessions. Google Calendar uses its own read-only OAuth grant. Drafts
require no Gmail OAuth client, scope or consent. There are no `google.gmail.*`
RPCs. Public draft failure reasons exclude provider exception text and message
content.

The [migration contract](mailbox-draft-migration.md) discards legacy internal
rows and editable reply snapshots without provider mutations. Original uncertain
send identities remain fenced and recoverable from Sent. Unsafe old-writer
rollback is refused. Existing mailbox drafts remain separate from that cleanup.
Receipt and alias tables use `CREATE TABLE IF NOT EXISTS` so concurrent first
opens of an existing profile can create the missing schema safely. Legacy
imports check the shared key namespace inside the same serialized transaction
as draft deletion. An alias collision rolls back the import and deletions.

## Verification boundary

Synthetic provider-wire, public MCP/RPC, task/approval, subprocess-restart,
migration and Chromium UI checks exercise the source. Installed evidence covers
a saved Gmail IMAP edit, MCP send and lookup of the same send after an actual
pilot service restart with the original key and an alias accepted through RPC.
Packaged Linux Desktop restores authentication after restart and has historical
opening proof for the first ordinary pilot draft. That old object is now absent;
its earlier observations retain their time/version scope. The two normal public
kernel installations and their scoped FULL judgment pass. Installed dev16
prepares a controlled personal-K3 draft with an approved body. Its later absent
handle recovers the original operation without recreation. A distinct explicit
RPC fixture supplies current Desktop opening and Gmail/MCP tests. Current
ordinary direct-send proof has one Sent, zero drafts and stable same-key
accounting; its recipient is unobserved and the earlier controlled recipient
proof remains separately scoped. Gmail C external-send/no-recreation passes.
Gmail A/B, publication and final review retain their actual dispositions in the
[Desktop delivery plan](execution-plans/2026-11-23-mailbox-drafts.md).
The governing HB plan separates component publication from mandatory parent
Gmail verification. A historical sent message moved to Trash does not authorize
a second transmission: current recovery can report `unconfirmed` while retaining
the original completed receipt and message identity. Such a current observation
is distinct from the earlier confirmed Sent proof.
