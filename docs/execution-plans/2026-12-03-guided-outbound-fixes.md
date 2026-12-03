---
status: active
---

# Show the operator the outcome of guided call submission

[Client brief](../briefs/2026-12-03-guided-outbound-fixes.md).
StarChat's [implementation plan](https://github.com/hahnbanach/starchat/blob/71208b9f7/docs/execution-plans/2026-12-03-guided-outbound-fixes.md)
owns the carrier and media milestones.

1. Publish this reviewed plan on main before changing the client. Extend the
   existing guided response decoder and tool error handler. For exact known
   server status and reason pairs, show an operator-safe message and retain a
   machine-readable outcome. A local setup failure occurs before dispatch. A
   definite carrier refusal means that the carrier rejected the call. Preserve
   existing uncertain-outcome handling, available IDs, legacy semantics and
   the single POST. Treat unknown provider text as untrusted.
2. Run the existing tool suite and regression cases on the actual tool. Exercise
   approval plus a local HTTP server through the entry used by Desktop chat.
   Verify the exact outcome, operator message and request count. Have an
   independent reviewer check code, wire compatibility and evidence before the
   next StarChat milestone. Revert the isolated client commit to roll it back.
3. Reconcile the owning feature guide, check documentation against code and
   run a separate final review. The integrated company-controlled TEST calls
   verify the positive submission path for both originating voice backends.
