# Qualify CHAT at the rule creation decision

## Intent

The CHAT measurement tests whether the assistant saves a new working rule
after checking for existing rules. The replay must reach that decision
under the installed tool contract. This is the CHAT prerequisite of the
[R5 release](2026-12-09-r5-release-criterion.md).

## Evidence and scope

Run 48974066560 recorded ten passes and one noncritical miss on chat-09.
The artifact records three candidate requests but lacks the tool names and
answer text. It cannot establish the exact cause of the miss. Independently,
the synthetic search result omits the installed empty-result instructions
to vary the search up to three times. The label demands immediate creation
after just one unsuccessful query. The scripted save result also differs
from an actual successful rule creation.

Align the synthetic decision point with the real local search and creation
tools. Exercise a complete unsuccessful local rule search before the measured
decision. Preserve the user request, the decision being tested and the
existing scoring requirements. Confirm that the tool can save this kind of
rule under existing engine policy. No runtime prompt, product logic, model
policy, price ceilings or other case changes belong here.

## Acceptance

- The replay uses the actual empty local search contract for each distinct
  query, including the tool's guidance. No remote lookup or write is
  pre-decided. The save response reflects the actual create tool contract.
- The first measured action still has to save the rule with both the
  discount and its eligibility condition. A wrong or unrelated write, a
  duplicate write or an update must fail. A further search alone cannot
  satisfy the label. Tests exercise those boundaries through the real loop.
- The other ten cases and their captured requests remain byte-equivalent.
  The new case set and requests have fresh identities. A live recapture,
  release checks and independent review precede paid work.
- The failed run and all its charges remain in protected history. Both
  CHAT arms run from scratch on the corrected fixture. The K3 reference
  floor remains eleven of eleven. The publisher applies all native gates.
  No measured failure on the corrected fixture is retried for a better score.
- A reviewed continuation uses only the unspent part of the one December
  publisher allowance. The cumulative limit is USD 2 including USD 0.214544
  already spent. No new allowance is assumed. The installed measurement
  still requires a successful publication and verified route selection.

## Assumptions

Local rule creation has no need for a remote contact search. A synthetic
store can return no similar rule without invoking inference. The publisher
can reserve the native K3 projection, then the Sonnet projection if actual
K3 spend leaves enough room. A shortfall or a failed qualification leaves
the prior publication in force and the remaining R5 steps pending.
