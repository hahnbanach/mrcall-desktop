# Release guided outbound calling in MrCall Desktop

Publish an Apple Silicon Desktop patch with the already accepted guided
outbound call flow. The installed v0.1.57 engine offers ordinary outbound
calling. Production StarChat already serves the same guided call image and
scoped decision-table actions as TEST. The public installer needs the matching
client contract.

Use the public v0.1.57 tag as the base and bring over the two reviewed guided
outbound client changes. This isolates the release from unrelated main-branch
work and leaves the hosted engine fleet and StarChat deployment in place.
Preserve existing authentication, approval, ordinary calls and one-dispatch
behavior on uncertain outcomes. Match the Apple Silicon platform of v0.1.57.

Acceptance requires the exact backport to pass the outbound tool and approval
checks, build the release installer and publish its downloadable artifact.
Check that the packaged client exposes the guided contract and that a rejected
approval sends zero requests. Any native, carrier or notarization checks that
cannot run must be reported with their exact scope.
