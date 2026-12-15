---
status: completed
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
3. Tag exactly the reviewed release commit and promote the inspected
   artifact-only build to GitHub Releases. Prove that the artifact's runtime
   source and app manifests match the tagged commit. If the tag also dispatches
   a redundant installer workflow, cancel that owned run before its publication
   job can replace the verified asset. Download the public DMG and compare its
   digest with the accepted candidate. Check signing and notarization separately.
   Record any unavailable production telephone check. Production StarChat and
   hosted engine deployments stay in place.
4. Keep v0.1.57 downloadable as the rollback installer. If the patch has
   a production defect, withdraw the v0.1.58 installer without rewriting a
   published tag and restore the previous download recommendation.

## Source acceptance

The v0.1.57 baseline is `50ee8316`. The client candidate is `1ae4ed08`.
The eight scoped engine runtime, test and guide files match the reviewed
guided outbound source. The app package version is 0.1.58. The existing
Apple Silicon workflow is unchanged.

All 40 outbound tests pass. The actual chat approval boundary sends zero
requests after a denied approval and one authenticated HTTP POST after an
approved assignment. The real loopback receiver confirms the guided path,
all four fields and the returned conversation identifier. An adjacent run
has 96 passes and nine failures. The same nine tests fail on v0.1.57
with the same environment, in the mailbox fixture and Qonto task authority
suites. No adjacent test that passes on v0.1.57 fails on this candidate.

The production service reports all three nodes current for both guided
actions. TEST and production have identical action bodies and use the same
image digest. No public installer claim follows from source acceptance.

## Installer build status

Artifact-only run [49616854890](https://github.com/hahnbanach/mrcall-desktop/actions/runs/49616854890)
targets macOS 15 and the client candidate. GitHub cancelled its arm64 sidecar
job after fifteen minutes because a hosted runner could not acquire it.
No product build step started. The isolated verification branch changes only
the runner label to macOS 26. Its artifact-only run
[49619948764](https://github.com/hahnbanach/mrcall-desktop/actions/runs/49619948764)
tests the same engine and app source. The public tag and final publication
remain pending on a verified package and final review.

The alternate run compiled the ARM64 PyInstaller sidecar. Its archived source
and compiled wire fields match the backport. The real loopback check also
passes with the outbound modules loaded from the packaged sidecar. The first
installer job on the alternate run was cancelled before it acquired a runner.
The installer job alone is retried in that same run, retaining the completed
sidecar artifact.

## Signing recovery

Attempt 2 compiled and packaged the Electron app but could not sign it.
Electron Builder 24.13.3 passes the certificate export password to
`set-key-partition-list`, which expects the temporary keychain password.
Use the upstream fix on the artifact-only workflow without changing
application dependencies. Apply its narrow argument change to the pinned
packager, reuse the retained ARM64 sidecar from run 49619948764, and verify
the native signed app before artifact upload. The package source must still
match the release branch. The signing secret and certificate stay unchanged.

[Recovery run 49629197066](https://github.com/hahnbanach/mrcall-desktop/actions/runs/49629197066)
built and signed the app. A verification command supplied Apple's `lipo` input
in the wrong position and prevented upload. The corrected verification run
[49631344099](https://github.com/hahnbanach/mrcall-desktop/actions/runs/49631344099)
passed strict native code signature verification, the arm64 check, and the
packaged sidecar's native startup command. Apple returned HTTP 403 because its
agreement is missing or expired. This is a Developer ID signed build without
notarization, the established installer fallback.

The artifact is a 248,036,417-byte Apple Silicon DMG. Its SHA-256 is
`c00fe300fe915a23b65b1dfa6454036e9b3600b04b7aff449f74e95dd013bc9f`.
Inspection confirms the Developer ID signatures, app version 0.1.58, six exact
runtime source blobs and the guided contract in frozen code. The loopback check
passes with the modules extracted from the installer. No production telephone
call is part of this candidate check.

## Public release

[Desktop v0.1.58](https://github.com/hahnbanach/mrcall-desktop/releases/tag/v0.1.58)
is the latest public release. The tag points to `3b8fdee4`. The
automatic duplicate build was cancelled before publishing the inspected DMG.
The uploaded draft and the published download both match the accepted SHA-256.
The previous installer remains available for rollback.
