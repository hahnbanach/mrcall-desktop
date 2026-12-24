# Scheduled draft preparation across mailboxes

On 24 December a scheduled operator leaves 13 conversations (11 threads) in
human work on `SOURCE_UNAVAILABLE`. Cross-mailbox copies and ancestry can
refuse assignment projection. A second company has five technical holds across
three threads, despite confirmed member activity in one thread. Other underlying
exceptions are missing from the retained runs.

## Required behaviour

- Rows in different active mailboxes of a profile with the same Message-ID and
  sender address represent one mail. The primary mailbox's row supplies its UUID.
  The same ID with different senders or twice in one mailbox holds.
- Discovery, assignment projection, thread reads and scheduled draft admission
  use this identity, including the draft recheck under the writer lock. The thread
  reader returns each mail once. Conversations without primary mail stay outside
  the reply queue. Actual Sent evidence from every active mailbox counts, using
  the existing searches and cache logic.
- Every refusal reported as `SOURCE_UNAVAILABLE` or `REPLY_SOURCE_UNAVAILABLE`
  logs its condition with a stable reason code that survives the logging filter.
  The log contains no customer data.
- Signed operations, scheduled transmission, person requests and receipt recovery
  retain their existing checks.

## Acceptance

The engine release is `dev92`, based on `dev91` (main at `3cb3e0d67a3f211e866059946bda953f067be836`).
Both operators remain draft-only with kernel `v0.78.1`.
Synthetic cases and the existing kernel requests verify primary UUID selection,
copy conflicts, additional-only mail, Sent evidence, locked rechecks, reason
codes and strict send and person-request paths. Release requires no repeat draft
for an answer visible to dev91, no wrong source or recipient, preserved authority
and person requests, bounded new locked reads and customer-free logs.
Read-only trials with both companies paused classify the 14 incident threads and
establish remaining hold causes. Rehearse draft/interrupted-operation rollback.
No customer data enters the repository. No customer effects occur in the trial.
