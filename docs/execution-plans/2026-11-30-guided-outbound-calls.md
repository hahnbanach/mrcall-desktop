---
status: completed
---

# Guided outbound calls from Desktop

[Approved brief](../briefs/2026-11-30-guided-outbound-calls.md).

1. Extend the existing authorized Desktop tool and StarChat outbound dial path.
   Use a distinct guided endpoint so an older server cannot ignore the mandate
   and place an unguided call. Keep the legacy body and path for existing calls.
   Desktop owns approval and the explicit caller. Require bounded, nonblank
   instructions, objective and ending condition plus an integer deadline.
2. StarChat owns carrier selection, caller ownership and the number checks.
   Admit only supported Vonage voice routes. Resolve the assignment at answer
   before session preparation, with authenticated call-scoped correlation,
   binding to the caller and destination, expiry and duplicate-answer safety.
   The prepared voice session receives the mandate together with its existing
   hangup tool. The carrier receives a hard duration limit at origination.
   Reuse existing session/registry and prompt assembly where suitable. Avoid
   global business edits. Verify failure before dialing on malformed input or
   unsupported routes. Exercise parallel binding and the true prompt boundary.
3. Review integrated code and tests before enabling the test route. Build from
   the published StarChat line in an isolated worktree. Verify the existing
   team test assistants, their routing, external side effects and credentials
   in the target realm. Install only the needed test candidate and decision
   tables, retaining prior image/table references for rollback. Use the
   Desktop tool's regular authenticated, approved path. Record normal
   goal/closing exchange and terminal receipts. Use a continuing exchange
   and a short system cutoff to establish timeout. Check both calls have
   ended. Preserve unrelated changes, runtime settings and released lines.
4. Update owning technical docs and record exact test and call evidence.
   Reconcile documentation and perform separate final review against the brief.
   Restore test artifacts if a rollout fails. Avoid retrying ambiguous calls
   until their provider state is known. Lead owns integration, live evidence
   and closure; Desktop and StarChat implementation can run independently
   against one wire contract.

Wire contract: POST the existing Firebase atom route with final segment
guided_outbound and flat fields toNumber, instructions, objective, endCondition,
maxDurationSeconds (integer 1–600, each text field at most 1200 characters).
The Desktop tool exposes the corresponding snake_case fields. Missing guidance
preserves the existing two-argument call. A partial guided request is invalid.


## Integration evidence

The independent brief and plan reviews approved the wire contract and live
acceptance criteria. The integration review approved Desktop approval, server
authorization, durable per-leg binding, actual Live and Realtime prompt builders
and the Vonage creation-time deadline. Desktop passes 37 focused checks and
the denial/approval HTTP exercise. StarChat passes 21 tests in three suites
compiled against the released 9.34.143 image. The runtime Scala atom compiler
accepts the new outbound worksheet. The isolated chat RPC denial reaches the
normal approval card and makes zero calls. The historical September test does
not exercise this mandate.


## Real-call acceptance on TEST

Both calls went from team assistant 875 (Realtime) to team assistant 876
(GPT-Live) through authenticated Desktop engine chat and its normal approval
card. The caller received a new assignment for each call. The two businesses
kept their saved configuration.

| Assignment | Caller conversation | Evidence from both ends and the carrier |
| --- | --- | --- |
| Ask which doctor the recipient wants, repeat the surname and end. Limit 90 seconds. | `CON-15e18725-f2c1-4c98-86e6-13bd8e6f70e6` | The caller opened with the assigned blue-sunflower phrase, asked the question, heard “Bianchi”, repeated it, said goodbye and invoked hangup. Both leg records ended at 11:45:28 UTC, after 35 seconds. |
| Use the green-lantern opening and keep asking for a name until a password arrives. Limit 25 seconds. | `CON-4b8600f1-b119-4b77-b028-97274511a951` | The receiving transcript contains the distinct opening and the question. The caller was still asking for the name. Neither assistant invoked hangup. Vonage recorded answer at 11:46:13.400 UTC and platform disconnect at 11:46:38.421 UTC. Its whole-second call detail records show 26 seconds. |

The accepted path uses Desktop engine source and the deployed TEST candidate
`sha256:464844d4917ffe5f8361b2e32c8b2c0b7c64b3c33ee62ea89480d39051c55381`
with the guided outbound worksheet. Both carrier submissions, paired transcripts,
terminal events, and call detail records are retained under the operator's private
evidence directory `2026-11-30/guided-outbound`. Public Desktop installers
and production StarChat are outside this deployment.
