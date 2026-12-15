---
status: active
---

# Deliver the guided outbound Desktop patch

[Release brief](../briefs/2026-12-15-guided-outbound-installer.md) ·
[Existing two-voice acceptance](https://github.com/hahnbanach/mrcall-desktop/blob/main/docs/execution-plans/2026-12-03-guided-outbound-fixes.md).

1. Use the isolated release branch based on public v0.1.57. Backport the
   client runtime and focused tests from 2aba969a and 12e39606. Inspect the
   resulting diff against the last stable installer, update the existing
   client guide and set the Electron package and lockfile version to 0.1.58.
2. Run the existing outbound tests. Verify the approved and declined paths
   through the chat tool boundary and HTTP receiver. Pass an independent
   milestone integration review before building. Dispatch the existing GitHub
   Actions workflow on the reviewed release branch for an artifact-only Apple
   Silicon candidate. Compare the package with the source and verify native
   execution if a runner is available. Perform doc-end and a separate fresh
   final review of the candidate and closure evidence before public tagging.
3. Tag exactly the reviewed commit, watch its installer build and verify
   the public release points at that commit and serves a nonempty Apple
   Silicon DMG. Check signing and notarization separately. Record any
   unavailable production telephone check without originating a call to a
   customer. Production StarChat and hosted engine deployments stay in place.
4. Keep v0.1.57 downloadable as the rollback installer. If the patch has
   a production defect, withdraw the v0.1.58 installer without rewriting a
   published tag and restore the previous download recommendation.
