# Scheduled draft preparation across mailboxes

On 24 December a scheduled operator leaves 13 conversations (11 threads) in
human work on `SOURCE_UNAVAILABLE`. Cross-mailbox copies and ancestry can
refuse assignment projection. A second company has five technical holds across
three threads, despite confirmed member activity in one thread.

## 24 December baseline and required behaviour

The approved engine part is on branch `scheduled-two-mailbox` and is unreleased. Marked scheduled draft admission treats rows in
different active mailboxes with the same Message-ID and sender as one mail,
using the primary UUID. Different senders, same-mailbox duplicates, missing
primary sources and actual answers remain held. Person, Desktop, signed
operations and scheduled transmission preserve their dev94 contracts, including
Reply-To handling, threading identifiers, and receipt recovery.

Kernel v0.79.0 sends the existing scheduled-origin pair only at composition,
after unmarked discovery and assignment guards. Those guards still hold both
copy arrangements. The remaining work extends that pair to scheduled draft
reads of `emails.list_by_thread`, `emails.needs_reply` and
`tasks.assignment.project`, including peer and canonical-key retries.
The engine needs marked-only read dispatch to the approved copy-aware evidence.
Every unmarked read keeps its dev94 rows, order and errors. A distinct read
capability gates the new path for each engine; either old component leaves the
existing read behavior and holds in force.

## Acceptance and planned release

A real scheduled run creates one draft with the correct primary source and
recipient for each otherwise eligible conversation held solely because of the
two-mailbox scope, for both same and different stored thread IDs. Existing
answers, drafts, conflicts, assignments, human requests and send behavior keep
their dispositions. Verify the bounded locked recheck, safe refusal diagnostics
and receipt recovery.

Implement and review the kernel changes and the corresponding engine read
dispatch before release. After 30 December 2026, introduce that engine release
and the new kernel together at the pilot company, verify the scheduled draft path, then roll out the
pair to the remaining companies. No customer data enters the repository.

The [delivery plan](../execution-plans/2026-12-24-scheduled-mailbox-scope.md) records the installed repair and the remaining acceptance.
