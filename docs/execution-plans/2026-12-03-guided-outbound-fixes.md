---
status: completed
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

## Verified results

The reviewed plan is published in `3ac612b6`. The client revision
`12e39606` passes 40 outbound tool cases. A loopback HTTP server confirms
zero requests after denial and one POST per approved guided submission for
each classified result.

Two calls from the authenticated Desktop engine on December 3 reached the
team's TEST numbers. Each had one explicit approval. The Realtime caller
confirmed the requested name and hung up after 32.844 seconds. In the reverse
direction the GPT-Live caller received answers to two questions. Vonage
reported `LENGTH_TIMER` after 45.239 seconds for the 45-second assignment.
Both pairs of transcripts and all four closed sessions were verified. The
[StarChat acceptance record](https://github.com/hahnbanach/starchat/blob/9.34/docs/execution-plans/2026-12-03-guided-outbound-fixes.md)
identifies the calls, TEST deployment and limitations. The temporary chat
profile used Sonnet 4.6. The evidence covers the engine source through its
stdio chat and approval entry points. Hosted-engine and installer versions
are tracked separately.
