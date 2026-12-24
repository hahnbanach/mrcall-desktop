---
date: 2026-12-24
kind: execution-plan
status: active
owner: whatsapp worker (branch `whatsapp-neonize-floor`, base `hosted-engine-0.1.57.dev88`)
---

# Hosted builds carry neonize 0.12.4 or newer — brief and plan

## Brief

WhatsApp refuses an old web client with 405 "client outdated". The client version is
compiled into `neonize`. A hosted release environment is a copy of the previous one,
so it keeps `neonize` until somebody upgrades it: the channel died this way on
2026-09-11 (0.3.18) and again on 2026-12-21 (0.5.2), with no alarm either time.
On 2026-12-24 an unpaired client on an empty session got a QR code with 0.12.4
(PyPI 2026-11-20, the version of Desktop 0.1.58) and 405 with 0.5.2.

Intent: tonight's engine release reconnects WhatsApp, later releases cannot return
to 0.5.2, and the next refusal is visible.

Constraints: no version younger than a week (0.14.0 is from today); no new pairing;
`release.yml` is not changed tonight.

Acceptance: on the personal profile's engine, `whatsapp.status` through the normal
interface shows connected and new messages arrive; the WhatsApp tests pass.

## Plan

1. `engine/pyproject.toml`: `neonize>=0.12.4`, no ceiling. This protects a fresh
   installation and the installers, not a hosted build: that build copies the
   previous environment, whose package record for `zylch` is still the one of dev78
   and requires only `neonize`, so `uv pip check` accepts 0.5.2. The gate for a
   hosted build is a check in the release build, on the built environment: the
   installed `neonize` version meets the limit, and the compiled library itself
   (`gocode.GetVersion()` in `neonize._binder`) reports 0.12.4.
2. A refusal is logged as `[whatsapp] refused by WhatsApp: client outdated (405),
   update neonize`; `whatsapp.status` reports `refused: "client_outdated"` until a
   connection succeeds.
3. Build of tonight's release (release owner): install `neonize==0.12.4` by name,
   which adds `pycryptodome` and changes nothing else on dev88. A plain install
   would take the newest version that meets the floor. Every environment built from
   this tree gets it, and passes the check of step 1 before its engine switches to
   it; the personal profile switches first.
4. Proof after the switch: `whatsapp.status` shows connected, the journal has no
   405 after the restart, new messages arrive. A request for a new QR code means:
   return that engine to dev88 and tell the operator.

Rollback: return the engine to dev88. `whatsapp.db` goes from schema 15 to 16 on
first open, and 0.5.2 reopens the upgraded file.

`engine/pyproject.toml` also requires `protobuf>=7.36.0`. neonize 0.12.4 does not
import with an older runtime (`VersionError`, gencode 7.36.0), and its metadata
asks only for 6.32.1, so `pip check` accepts the pair. An environment upgraded in
place, as `update-daemons.sh` does with `pip install -e`, keeps its old protobuf
without this limit; a fresh installation takes the newest one. As with neonize, a
copied hosted environment keeps the old package record of `zylch`, so the release
build's check of `import neonize` (step 1) is what covers it.

Limits: the refusal handler is tested against `neonize`'s handler table, not against
a refusal from WhatsApp. `neonize` delivers events only to a paired client, so a new
pairing on a refused version ends in `timeout`.

## Result

`hosted-engine-0.1.57.dev89` carries `neonize` 0.12.4 and `protobuf` 7.36.2 and passed the
check of step 1. All seven engines run it since 24 December 2026, 18:09 UTC. With the
library missing or broken, a memory run, a task run and a chat turn of the same release
still finish.

Step 4, from the journal of the personal profile's engine: restarted at 17:21:44, connected
at 17:21:51 with the existing pairing. No 405, no request for a QR code and no
disconnection in the first 15 minutes. 421 messages of the backlog arrived by 17:22:13,
and new ones after it. The contacts were refreshed at 17:22:25 and 17:37:27.

Not shown yet: `whatsapp.status` through the app. No command-line client reaches that
profile, so this part of the acceptance needs the operator's Desktop.

Still open, after this release:

- the daily watcher of `hb` mails a refusal found in the journals;
- the watcher warns before one is due: `neonize` exports no way to read the version
  WhatsApp serves, and a compiled version lasts about three months, so it warns when
  the running `neonize` is over 45 days old and a newer one is a week old;
- `release.yml` requires the latest `neonize`, so a Desktop installer build takes a
  version of any age, and fails if a newer one appears during the build;
- `zylch.spec` names no `Crypto` module for the Windows build, which `neonize`
  0.12.4 needs through `pycryptodome` if it imports it (unverified).
