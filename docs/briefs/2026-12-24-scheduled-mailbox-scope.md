# Scheduled draft preparation across mailboxes

On 24 December a scheduled operator leaves 13 conversations (11 threads) in
human work on `SOURCE_UNAVAILABLE`. Cross-mailbox copies and ancestry can
refuse assignment projection. A second company has five technical holds across
three threads, despite confirmed member activity in one thread. Other underlying
exceptions are missing from the retained runs.

## Required behaviour

- Scheduled work starts from the verified active primary mailbox. Additional-only
  conversations stay outside its reply queue. Unmarked reads expose automatic
  classification only when safe for the primary mailbox; a secondary message
  cannot silence a customer through a shared timestamp.
- Equivalent copies of one RFC Message-ID represent one mail, even under
  different thread IDs. Prove matching ancestry, content, dates, addressing and
  attachment identity before merging. Conflicting or ambiguous copies hold.
  The primary copy supplies the exact source UUID. Bind copy proof to generation
  and the locked draft check, including changes to nonprimary copies.
- Every connected mailbox's actual Sent evidence counts. A colleague's answer
  prevents another draft, including a reply still missing from the archive.
  A changed component invalidates all its mailbox Sent searches.
- Preserve assignments, historical aliases, signed authority and peer holds.
  Positive member activity holds despite missing sibling reply evidence; release
  requires complete evidence. Missing authority or conflicting evidence holds.
- Every source refusal, including cleanup and incomplete reply observations,
  logs a specific stable reason code and anonymous request correlation, without
  customer data.

Repair discovery, reads and draft creation on `dev91` including `a32352cf` and
its successors. Both operators run draft-only; kernel `v0.78.1` stays unchanged.
Preserve strict scheduled transmission, signed operations, explicit person
replies/sends and receipt recovery.

## Acceptance

Baseline-failing synthetic tests cover copies and aliases, conflicting content,
additional-only inbound/Sent, removed or failed boxes, same-box duplicates,
historical assignments, mixed witnesses and peer holds. Exercise v0.78.1 through
draft creation, same-second collisions, alias changes with unchanged provider
state and nonprimary copy changes after generation. Prove send refusal remains.
Read-only trials with both companies paused classify the 14 incident threads and
establish remaining hold causes. Rehearse draft/interrupted-operation rollback.
No customer data enters the repository; no customer effects occur in the trial.
