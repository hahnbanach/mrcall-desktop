# Reliable product memory

## Goal

Make the product's memory reliably store, correct, retrieve and consolidate
knowledge without redundant blobs, invented facts or identity contamination.
This is an engine memory problem. Cafe124 is an available operational test
fixture, not the implementation scope or a company-specific repair target.

The operator wants the memory to work, including actual writes and independent
verification of where they persist. A clean company snapshot, a better company
summary or a passing mocked suite does not establish that result.

## Current evidence and its limits

The December3 read-only Cafe124 snapshot contains2,725 blobs:2,182 entity rows
and543 fact rows. Three exact-text groups contain11 empty or truncated rows.
One contact address indexes26 blobs; six complete inspected texts describe the
same person with overlapping information. Another internal sender address
indexes187 blobs, including unrelated businesses. The latter is evidence for an
identity-provenance investigation, not authority to merge those businesses.

The 121 focused regressions pass with controlled responses and disposable
stores. On December 3 at 17:27 UTC an authenticated write received HTTP 429
and exited zero. Readback for that attempt found no blob or changed content.
The journal marked it failed and retryable; observed settled usage was zero
and USD 0.177749 remained reserved. Its underlying provider cause is unknown.

At 17:54 UTC the same profile and K3 served a minimal request and then a real
memory write. SQLite readback confirmed the synthetic entity and its initial
value. Correction, replay, recognition across distinct sources and fresh-client
retrieval remain open in the [delivery plan](../execution-plans/2026-12-03-memory-quality.md).

Private evidence: `/home/mal/.local/state/codex-evidence/memory-quality-20261203-8vo8nn7r/`.
Start with `result-summary.json`, `audit-summary.json`,
`after-create-verification.json`, `create.stdout`, `provider-account-read.json`
and `regressions/result.json`. Raw company material stays private.

## Scope and existing implementation

Extend the existing normal memory path: `/memory store` in
`engine/zylch/services/command_handlers.py`, create/update memory tools,
`engine/zylch/memory/mnemonic/` candidate/decision/validator/commit/journal code,
identifier/source indexes, consolidation, retained versions and native reads.
Keep one semantic writer and use its real receipts and backing stores.

Diagnose separately: write availability and error/accounting propagation;
identity matching and CREATE-versus-UPDATE decisions; extraction fidelity;
retrieval correctness; and accumulated legacy corpus damage. Fix demonstrated
product causes. Preserve source evidence, correction history, company isolation
and private rule visibility. No company literal or contact-specific heuristic
belongs in the product implementation.

## Acceptance

- An actual normal client creates a clearly labelled test entity; independent
  readback identifies its blob, namespace, company store and operation receipt.
- A correction updates that same entity and persists the corrected current
  value. Replaced text remains auditable without presenting it as current fact.
- Repeating an unchanged observation does not add another entity blob or repeat
  the same history paragraph. Replay of a supported operation identity preserves
  its result without duplicate effects or charging for the same completed work.
- Two distinct source messages about the same person converge on one entity ID.
  Both sources remain traceable and their compatible facts survive the update.
- Homonyms, shared switchboards and source-envelope senders do not conflate
  unrelated subjects. Two independent company fixtures verify general behavior.
- Source-grounded cases retain amounts, dates, negation, uncertainty and
  planned-versus-completed status. Retrieval returns the persisted correction.
- Fresh client access verifies persistence and authorized same-company sharing;
  another company and private rule owner remain isolated.
- Refusal, provider failure, truncation and uncertain completion surface as such;
  they do not produce success claims, partial blobs or untracked liabilities.
- Cafe124 acceptance exercises the actual installed path with synthetic test
  records. General regression fixtures and current source provenance accompany
  it. Existing company duplicates alone are not a system-level pass criterion.

## Delivery boundaries

The December delivery plan owns the open M10 model-selection, runtime integration,
source-grounded answer and installed-release obligations alongside blob correctness.
Historical approvals and fixtures remain reusable at their verified scope.
The existing funding limits and uncertain reservations carry forward. The current
scope decision consolidates planning; implementation follows review of the revised
brief and plan. Legacy cleanup follows proof of prevention.
