# Guided outbound corrections

An operator can submit one bounded telephone assignment through Desktop. Only a
compatible calling voice may conduct the call. A known refusal before origination
must leave the recipient's phone silent. A carrier denial must be distinguishable
from a submission whose outcome requires reconciliation. Every prepared call must
reach terminal local state if the carrier reports a terminal event. Operational
logs must retain useful correlation without call credentials, callback URLs,
telephone numbers or arbitrary request bodies.

The five findings and their acceptance criteria are in the
[StarChat review](https://github.com/hahnbanach/starchat/blob/9f7db2d1d/docs/execution-plans/2026-12-03-guided-outbound-review.md).
The scope covers the originating atom, carrier answers, media admission, terminal
handling, submission outcomes and available credit. Preserve ordinary calls and
the Desktop approval contract. Treat the previously published guided version as
a distinct predecessor during rollout. Keep existing TEST calls and original
evidence intact. Confirm the new image and table together on TEST through team
calls with both supported originating voice backends and distinct assignments.
Reconcile conversation and terminal evidence, including natural and timed
closure. Production promotion and credential rotation are separate operational
actions from this TEST correction.

Review the brief, the implementation plan, each single correction, the integrated
candidate, and the final real calls separately. Each step needs independent
approval before the next begins. Preserve the reviewed plan in a published
commit before code changes.

Desktop owns the client-facing portion of submission outcomes. An operator must
see a local failure before dispatch, a definitive carrier refusal, or an
uncertain result with available identifiers. Keep the existing approval and
single-submission behavior. Consume only known result codes and keep arbitrary
provider error text out of chat. The other four fixes belong to StarChat.
