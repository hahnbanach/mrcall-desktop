# Distinguish rule lookups from contact searches in CHAT

## Intent

The assistant must finish a request to save a working rule once it has
checked local rules. Empty contact searches need spelling variants and
local mail evidence. A rule lookup has no reason to search mail, a CRM or
the web. Preserve the contact search behavior while removing contradictory
instructions from the shipped CHAT path.

## Evidence

[The reviewed rule replay](../execution-plans/2026-12-12-chat-rule-replay.md)
records an extra search after four unsuccessful local queries. The eventual
rule passes the independent judge. This is a first-action failure. The empty
tool result unconditionally prescribes the contact search sequence on every
miss. The system prompt both repeats that sequence and directs the assistant
to save a rule when no match exists. This conflict is real. Its contribution
to a specific model decision is uncertain.

## Scope and constraints

One bounded product repair for the [R5 release](2026-12-09-r5-release-criterion.md).
Use concise, purpose-specific guidance in the CHAT system prompt and the
native empty search response. Keep owner scope, the actual store, search
algorithm, privacy, existing-rule refinement and the distinction between
facts and rules. No special casing of a measurement, no change to the cases,
judge, label, reference floor, scoring, projections, model routing or price
limits. No retry of an unchanged product. The repair needs a new package
and installed evidence before fleet rollout.

## Acceptance

- The actual CHAT prompt and native empty result agree. A rule lookup
  checks local rules and then creates, refines or acknowledges as warranted.
  A contact lookup retains up to three variants, local mail before remote
  search, reporting the attempted queries, and the existing permission gates.
- Real-loop checks cover both purposes, including an unseen instruction.
  Only the CHAT requests change on recapture. All eleven cases and labels
  remain byte-identical. Critical mistakes remain critical.
- A fresh review and live zero-inference preview precede any dispatch.
  Native projections must fit the remaining USD 1.651187 of the one December
  exception. Both preceding failures and their full cost stay recorded.
  One qualification of the new product must pass the native publication
  gates including the 11/11 reference. No repeat on failure.
- Only a fully verified publication may accompany the change onto main.
  Each preset and provider route must be checked. The successor wheel
  repeats the applicable R5 criteria on its own evidence including the
  trial, canary, rollback, installed measurement and fleet checks.
  The USD 30 application test authorization is separate and unchanged.

## Assumptions

Removing repeated contact instructions can make the queued measurement
fit under native admission. Actual confirmation requires a fresh capture.
Any failed admission or qualification keeps the previous publication and
fleet assignments in force.
