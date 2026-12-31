# Running the backend on another machine

By default MrCall Desktop runs its engine **locally**, on the same machine as
the app — you don't have to do anything. This guide is for the optional setup
where you run the engine on a separate, always-on machine (a server / VPS) so it
keeps syncing and answering even with your laptop closed, and the app reaches it
over the network.

It's the same `zylch` engine either way; "remote" just means the app talks to it
over a WebSocket instead of spawning it locally. Auth is unchanged: the app sends
your Firebase ID token on the connection, and the engine only serves the profile
whose `OWNER_ID` matches your account (a token for any other account is rejected
with `403`).

Two ways to run it remotely:

- **[A] Quick (one profile, no domain)** — a loopback TCP WebSocket reached
  through an SSH tunnel. Good for trying it out.
- **[B] Production (many profiles, one public URL)** — a dedicated `mrcalld`
  service user runs one daemon per profile on a per-uid **Unix socket**, behind
  **Caddy** (TLS + Let's Encrypt). Every profile shares one URL
  `wss://<host>`; the app appends `/ws/<uid>` itself. This is what runs on the
  Scaleway VPS today.

Your `<uid>` is the Firebase UID shown next to your email in the app's
IdentityBanner — it is also the profile directory name.

**Automated provisioning (implemented; self-serve rollout remains closed).** A
vendor-side service, `zylch-provisiond`, provides the alternative to by-hand rsync
step in B.2 below with a POST from the desktop app itself, authenticated
with the same Firebase ID token the app already carries — see
[`../engine/scripts/server/README-provisiond.md`](../engine/scripts/server/README-provisiond.md)
for what it does, the install steps, and curl examples for both routes.
Desktop wires provisioning and its status view. B.2 remains an operator-run
manual path; client wiring does not open hosted self-serve enrollment.

---

## A · Quick: one profile over an SSH tunnel

A Linux box with **Python 3.11+** and outbound internet (for IMAP / the LLM):

```bash
# the engine code is public (MIT) — clone it, no credentials, install into a venv
git clone https://github.com/hahnbanach/mrcall-desktop.git
cd mrcall-desktop/engine && python3 -m venv venv && ./venv/bin/pip install -e .
```

Copy your profile (private data, **not** in git):

```bash
rsync -az ~/.zylch/profiles/<uid>/ user@server:.zylch/profiles/<uid>/
```

Run it on loopback and tunnel from your Mac:

```bash
# on the server (foreground; for a daemon use option B's systemd unit)
zylch -p <uid> serve --ws 127.0.0.1:5174
# on your Mac — keep this open
ssh -L 5174:127.0.0.1:5174 user@server
```

In the app: **Settings → Backend location → Remote**, URL `ws://127.0.0.1:5174`,
**Test connection**, **Apply & reconnect**.

---

## B · Production: many profiles behind one URL (`mrcalld` + Caddy)

The model:

- A dedicated **system user `mrcalld`** owns the engine checkout and the venv
  (the **deploy identity**) and runs provisiond and every **unmigrated**
  daemon (system-level systemd — no per-human `systemctl --user` / linger).
- **One Unix user per profile** (since plan
  [toward-sandbox](execution-plans/2026-09-29-toward-sandbox.md) M2): a
  migrated profile's daemon runs as `mc-<sha256(uid)[:12]>`,
  owns only its profile directory, is a member of its company's group
  `mc-c-<sha256(key)[:12]>` for the shared memory store, and runs inside a
  systemd sandbox (read-only checkout, `ProtectHome=tmpfs`, private `/tmp`,
  no capabilities) written as a per-instance drop-in by
  `mrcall-tenant create <uid>`. Names never carry the uid or the key. The
  template `zylch-server@.service` stays transitional (an unmigrated
  instance behaves exactly as before) until every profile is migrated.
- One daemon per profile on a **per-uid Unix socket**: migrated
  `/run/mrcalld/<uid>/ws.sock`, unmigrated `/run/mrcalld/<uid>.sock`
  (`serve --unix …`). No TCP ports to assign or remember, no collisions.
- **Caddy** routes `/ws/<uid>` → `/run/mrcalld/<uid>.sock` with one
  **static** rule (`path_regexp`, a single upstream), so adding/removing or
  migrating profiles never touches Caddy: a migrated profile's tmpfiles
  fragment makes that flat name a link to `<uid>/ws.sock`. Every user
  shares `wss://<host>`; the app already appends `/ws/<uid>`.
- A daemon **pinned** to a release (a drop-in with
  `Environment=PYTHONPATH=` naming a tree under `/home/mrcalld/releases`)
  stays pinned when migrated and when rolled back: the sandbox binds that
  tree read-only and `mrcall-tenant unmigrate` leaves the operator's
  drop-ins alone. `mrcall-tenant create` refuses a pin it cannot vouch
  for — outside the checkout and the releases tree, through a symbolic
  link or `..`, unreadable by the tenant, or set by an `EnvironmentFile` —
  and any other drop-in that sets `ExecStart`: a unit `create` accepts runs
  `tenant.conf`'s command line only. It also refuses a drop-in that loads
  an `EnvironmentFile` other than a declared unit's voice file (a migrated
  unit reads only its key file and, when declared, its voice copy), a first
  migration of a unit that is not stopped, and a result whose user,
  `ProtectHome` or environment files are not `tenant.conf`'s.
- **On a unit `create` accepts, operator drop-ins sort before
  `tenant.conf`.** `create` refuses a unit
  with an applied drop-in whose name sorts after it, so a pin named
  `zz-<name>.conf` is refused. Name a pin meant to apply after every other
  operator drop-in `t0-<name>.conf`: that still sorts before
  `tenant.conf`, and the order among the others is kept. A source pin
  carries `Environment=PYTHONPATH=` and may preserve
  `Environment=PYTHONDONTWRITEBYTECODE=1`. Put additional permissions in an
  earlier, separate operator drop-in; production's Qonto write permission
  uses `90-qonto-identity-paths.conf`, with its identity Environment setting
  in `t0-qonto-identity.conf`. A different command line goes in the
  `tenant-exec` declaration below. A reconcile in which any `create` is
  refused exits 3, naming the profiles, so `zylch-reconcile.service` ends
  `ActiveState=failed`, `Result=exit-code`, `ExecMainStatus=3`; the units
  keep their previous `tenant.conf`.
- **Leaving hands the leaver's company files to root and removes its
  egress.** Before `mrcall-tenant delete` removes a user, it gives every
  file that user owns in any company directory, plus any file of no
  existing user, to `root:<that directory's group>`:
  - this covers the store, `-wal`, `-shm`, `backups/` and lock files;
  - modes are unchanged;
  - remaining members keep their group access;
  - if anything is left, `delete` stops before removing anything else.

  It also removes the tenant's egress units, nftables table and
  `/etc/mrcalld/egress/<user>`. Both are keyed on the numeric uid, which
  a later user may be given.
- A unit that needs **its own interpreter or the production voice
  listener** is declared by the operator in `/etc/mrcalld/tenant-exec/<uid>`
  (`0600 root`): `INTERPRETER=<release>/venv/bin/zylch` and/or
  `VOICE_CONFIG=<root-owned voice env file>`, nothing else. `create` then
  writes that command itself (the operator's command drop-ins stay and
  are what `unmigrate` returns the unit to), copies the voice file to
  `<uid>.voice.env` beside the declaration (`0640 root:<tenant>`) and
  passes the copy as `--voice-config` and `EnvironmentFile`; the voice
  file may hold only `VOICE_*`, `OPENAI_*`, `VONAGE_*` and
  `FIREBASE_WEB_API_KEY` lines. A change to the voice file is `create`
  again, then a restart. What the scratch VM proved of it, what it could
  not, and the steps for the one unit that uses it:
  [tenant-exec probe](execution-plans/2026-09-29-toward-sandbox.md#m2-record--tenant-exec-probe-2026-10-02).
- Security over the network is the per-daemon Firebase-JWT gate
  (`token.uid == OWNER_ID`); a mis-route just fails `403`, so the routing is
  a hint, not the boundary. Security **on the host**, once a profile is
  migrated, is its Unix user: another company's daemon cannot read or write
  this profile's files; and the engine's own tools are confined to the
  profile's `downloads/` and `scratch/` folders on a hosted engine (M1, on
  `main` since `c2b3ca5`). All seven existing profiles run as `mc-…`, use
  derived company-store paths and have their own
  egress enforcement. The release each engine runs is in
  [the active context](active-context.md#hosted-engines).
  Six units, production voice included, retain command-line drop-ins that sort
  after `tenant.conf`, set `ExecStart` to the release interpreter and unset
  `PYTHONPATH`; `create` refuses such a unit, so reconcile exits 3 for them.
  The personal mailbox unit takes its interpreter from a tenant-exec declaration
  and passes `create`.
  The production voice unit runs without `--voice-config`, so without its
  telephone listener: with it the daemon exits at start while the voice
  admission is not ready.
  Newly provisioned profiles still use
  the transitional shared-key template until explicit tenant migration.
  Self-serve provisioning stays closed.
  The plan's VPS rollout record is the authority.
- One idempotent **`sudo update-daemons.sh`** is the operational entry-point:
  pull code, discover profiles, re-apply the identity of already-migrated
  profiles, ensure one daemon each, prune orphans. It never migrates a
  profile by itself: migration is the operator's explicit `mrcall-tenant
  create <uid>`, per the plan's runbook (one profile per day as planned;
  the plan's decision of 2026-10-02 puts this rollout's profiles in one
  window, each accepted before the next).

### B.1 · One-time server setup

```bash
SVC=mrcalld
# 1. service user (no login)
sudo useradd --system --create-home --home-dir /home/$SVC --shell /usr/sbin/nologin $SVC
# 2. engine checkout + venv, owned by the service user
sudo -u $SVC git clone https://github.com/hahnbanach/mrcall-desktop.git /home/$SVC/mrcall-desktop
sudo -u $SVC /usr/bin/python3 -m venv /home/$SVC/mrcall-desktop/engine/venv
sudo -u $SVC /home/$SVC/mrcall-desktop/engine/venv/bin/pip install -e /home/$SVC/mrcall-desktop/engine
ENG=/home/$SVC/mrcall-desktop/engine
# 3. runtime dir for the sockets (creates /run/mrcalld, group = Caddy's group)
sudo install -m 644 "$ENG/scripts/tmpfiles.d/mrcalld.conf" /etc/tmpfiles.d/
sudo systemd-tmpfiles --create /etc/tmpfiles.d/mrcalld.conf
# 4. systemd template
sudo install -m 644 "$ENG/scripts/systemd/zylch-server@.service" /etc/systemd/system/
sudo systemctl daemon-reload
# 5. Caddy site (static path_regexp) — EDIT the hostname inside first
sudo install -m 644 "$ENG/scripts/caddy/desktop.Caddyfile" /etc/caddy/Caddyfile
sudo caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile && sudo systemctl reload caddy
```

> **Confirm two assumptions for your box.** The unit template hard-codes user
> `mrcalld` and `/home/mrcalld/mrcall-desktop/engine`. The tmpfiles entry
> (`d /run/mrcalld 2751 mrcalld caddy -`; the other-execute bit lets a
> migrated profile's user traverse to its own socket dir) assumes **Caddy's group is `caddy`**
> — check with `id caddy`; if it differs (e.g. `www-data`), edit
> `scripts/tmpfiles.d/mrcalld.conf` before installing. The setgid dir + the
> daemon's `chmod(0o660)` on its socket are what let Caddy connect.

**Working as `mrcalld`.** It is a **nologin service account** by design, so
`su - mrcalld` / SSH login is refused (`This account is currently not
available`) — that's expected, not a misconfiguration. You never need to log in
as it; operate through `sudo`:

```bash
sudo -u mrcalld git -C /home/mrcalld/mrcall-desktop pull   # run one command as mrcalld
sudo -u mrcalld -H bash                                    # interactive shell as mrcalld
sudo su -s /bin/bash - mrcalld                             # su-style (-s overrides the nologin shell)
```

Day-to-day you don't even need that — admin runs as root: `sudo update-daemons.sh`,
`sudo systemctl {status,restart} zylch-server@<uid>`, `journalctl -u zylch-server@<uid>`.

### B.2 · Per profile: bring the data, then run the updater

> Desktop also wires `zylch-provisiond`; see the note above. This manual
> operator flow remains documented while self-serve enrollment is closed.

The engine **discovers** profiles; it does not create them. Copy **only the
profiles you want to run remotely** (not necessarily all of them), one dir per
uid, under the service user — it's private data, not in git. Keep one
authoritative local or remote copy. The fcntl lock serializes processes using
the same filesystem; it cannot coordinate copies on different hosts.
There is **no two-way sync** — once a profile is served from
the server, the server copy is the source of truth; don't keep running that same
profile locally against the old Mac copy, the two SQLite DBs would diverge.
Then run the updater:

```bash
# from your Mac: profile data -> server (rsync to /tmp, then move as root)
rsync -az ~/.zylch/profiles/<uid>/ user@server:/tmp/<uid>/
ssh user@server 'sudo mkdir -p /home/mrcalld/.zylch/profiles \
  && sudo mv /tmp/<uid> /home/mrcalld/.zylch/profiles/ \
  && sudo chown -R mrcalld:mrcalld /home/mrcalld/.zylch/profiles/<uid>'   # only this dir: never -R the whole tree on a host with migrated profiles (`mrcall-tenant list`)
# discover + start every profile
ssh user@server 'sudo /home/mrcalld/mrcall-desktop/engine/scripts/server/update-daemons.sh'
```

`update-daemons.sh` (idempotent, run as root):

1. `git pull`, then `pip install -e .` **only** if `engine/pyproject.toml`
   changed (an editable install already tracks code edits).
2. ensures the systemd template + tmpfiles are current.
3. discovers every profile dir whose `.env` sets `OWNER_ID`, and enables +
   (re)starts one `zylch-server@<uid>` daemon for each.
4. with `--prune`, disables daemons whose profile dir is gone (orphans).

Flags: `--dry-run` (print actions, change nothing), `--restart-all` (restart
every daemon even with no new commits — default restarts only when `git pull`
brought new commits, so a no-op run doesn't drop live WebSocket connections),
`--prune` (**off by default**: only pass it when every profile you still want is
present under the discovery dir, or it will stop the missing ones).

**Several profiles at once.** Stage them under a disk dir you own, move them in,
then a single updater run picks them all up (use real disk, not `/tmp` if it's
`tmpfs` — the email DBs can be hundreds of MB each):

```bash
# from your Mac — rsync the profiles you want remote (exclude any already on the
# server) into a staging dir under your own home, then move + chown as root:
rsync -az --exclude='<uid-already-on-server>' ~/.zylch/profiles/ user@server:_stage/profiles/
# chown only the dirs just moved — never the whole tree once `mrcall-tenant list` is non-empty
ssh user@server 'for d in ~/_stage/profiles/*/; do u=$(basename "$d"); sudo mv "$d" /home/mrcalld/.zylch/profiles/ \
  && sudo chown -R mrcalld:mrcalld "/home/mrcalld/.zylch/profiles/$u"; done \
  && sudo /home/mrcalld/mrcall-desktop/engine/scripts/server/update-daemons.sh \
  && rm -rf ~/_stage'
```

`update-daemons.sh` enables + starts one daemon per discovered profile;
already-running ones with no new commits are left alone (live connections kept).

### B.3 · Point the app at it

**Settings → Backend location → Remote**, URL `wss://<host>` (base URL only — no
path; the app appends `/ws/<your-uid>`), **Test connection**, **Apply &
reconnect**. To switch back, choose **Local**. The choice is stored per-machine
in `~/.zylch/backend-config.json`; a fresh install always runs local.

### B.4 · Updating later

```bash
sudo /home/mrcalld/mrcall-desktop/engine/scripts/server/update-daemons.sh           # pull + restart changed
sudo /home/mrcalld/mrcall-desktop/engine/scripts/server/update-daemons.sh --prune   # + remove orphans
```

### Engine release and operator kernel

A clone's `cs draft-reply` needs `person_reply: 1` from the engine it composes with:
engine releases from `hosted-engine-0.1.57.dev84` on, and kernel `v0.77.0` or newer on
the clone. The installed kernel version of each clone is in its `requirements.txt`.
Upgrade the engine first. To return an engine to a release before `dev84`, first
return its clone to `v0.76.1`, the last kernel that does not ask for the capability;
a newer one refuses a person's request there.

`dev84`, `dev85` and `dev86` stay on disk. `dev85` refuses every reply in a mailbox
that holds a draft whose size Gmail reports wrongly, and `dev86` can end a person's
request without a text. Return to `dev86` before the other two.

Every release before `dev89` can lose the lock on its own `zylch.db`
([Caveats](#caveats)) and carries `neonize` 0.5.2, which WhatsApp refuses.

Every release before `dev90` can refuse its own writes with `database is locked`.
`tasks.list` over a conversation with an unreadable reference leaves a read open on a
pooled connection, and SQLite then refuses each write over that connection as soon as
another connection has written. It ends by itself after some minutes, or with a restart.

The current hosted bindings and historical rollback targets are in the [fleet table](active-context.md#hosted-engines). Dev96 has operational acceptance on 31 December and is the predecessor to retain for the next engine release. Dev95 is no longer a required rollback artifact and may be reclaimed from 2 January 04:30 UTC.
For a reversal of the dev96 rollout, the retained per-engine scripts identify its historical predecessor bindings. For the six drop-in-based units,
the switch rewrites `z~~engine-release.conf` and verifies its final sort position and effective
command. The remaining unit switches its tenant INTERPRETER declaration. The rollback
rewrites the same binding. The release evidence contains one
`release96/go/rollback-<engine>.sh` per engine. Both dev94 and dev95 pass the
disposable-engine rollback test from dev96.
The older dev92 ignores the extra stored Reply-To column.
Both dev92 and dev93 passed rollback tests from dev94.
To activate colleague answers, pause and drain scheduled callers. Upgrade every
configured engine to dev96 or a compatible later release before re-pinning the
clone to kernel v0.81.0 or a compatible later release and running `cs update`.
Verify `scheduled_colleague_answers: 1` from `system.capabilities` on each
configured engine account. Set `[knobs].colleague_addresses` in the clone's
`manifest.toml` to the exact comma-separated roster. Set `COLLEAGUE_ADDRESSES`
through `settings.update` on every configured engine. Read back the manifest
and engine settings and compare the normalized address sets before resuming.
An empty roster retains the ordinary sweep. An active roster requires the
capability and binds new scheduled requests to its normalized SHA-256 digest.
The engine refuses a mismatch at admission or a roster change before the
mailbox effect ([mailbox contract](mailbox-drafts.md#public-paths)).

For rollback, pause and drain the scheduled callers. For the dev97 / kernel
v0.82.0 release, retain the exact clone roster and every matching engine setting
when restoring dev96 and kernel v0.81.0. Both predecessors support colleague
answers. Only for a target pair that predates roster support (an engine before
dev96 or a kernel before v0.81.0), clear the clone roster and every matching
engine setting before reversing the upgrade. Roll back the kernel first and
then the engines. Verify the restored roster, settings and capabilities before
resuming, and retain the original reply keys, operation receipts and pending effects.
A daily disk-reclaim job runs at 04:30 UTC with a seven-day age limit. It can
remove release folders that nothing references. Check the rollback package
remains available before changing an engine.

Every release before `dev93` ignores Reply-To in person replies and can misread comments
beside identifiers or miss an answer with HTML-escaped threading headers. dev93 leaves a
bounded header lookup's timeout on the connection; dev94 restores it and retries Drafts on
new connections. The [mailbox contract](mailbox-drafts.md) defines the warning and refusal boundaries.

Every release before `dev92` writes identifiers of 78 characters and more in
`In-Reply-To` and `References` as encoded words, which mail programs do not read.

Every release before `dev91` refuses a person's reply to mail that arrived in an
additional mailbox, finds no mail for an analysis on a subscription, and closes the
task of an answered conversation only inside a paid analysis. It leaves the tasks
closed that a newer release has closed (`close_actor` is `sync.email.user_replied`);
`tasks.reopen` opens one of them again.

To return an engine to a release before `dev90`, first remove the clone's
subscription job (`cs analysis uninstall`), then pause the mail analysis
(`preparation.pause`), then change the release. An older release ignores the start date
and the mode that newer releases store. Without the pause, its first automatic run, 60 seconds
after its socket opens, analyses the older mail with paid calls. If the engine does not
answer before the change, pause the analysis within that minute.

---

## Caveats

- **This host is multi-tenant, and the boundary between tenants is the
  per-profile Unix user.** Every hosted profile is migrated (2026-10). A
  newly provisioned profile starts as `mrcalld`, under the shared key the
  template still loads, until `mrcall-tenant create` migrates it; until
  then only the M1 tool confinement separates it from the others. The
  threat model, the evidence and the acceptance criteria are in
  [the toward-sandbox brief](briefs/2026-09-29-toward-sandbox.md); the
  migration runbook (M2.7) and its rollback (`mrcall-tenant unmigrate`)
  in [the plan](execution-plans/2026-09-29-toward-sandbox.md). Root
  executes, from the `mrcalld`-writable checkout, the unit and tmpfiles
  files `update-daemons.sh` installs and the helper it copies to
  `/usr/local/sbin` (`install -m 750`, the only path a sudoers rule may
  name). `/etc/logrotate.d/mrcalld` is generated by that helper
  (`mrcall-tenant logrotate`, re-run by `create`, `unmigrate`, `delete` and
  every `update-daemons.sh`): unmigrated logs rotate as `mrcalld`, each
  migrated profile's log as its own user. Do not edit it by hand.
- **Outbound traffic is per-tenant allow-listed (M3).** Each migrated
  daemon reaches only the hosts in its policy: an nftables table keyed on
  its Unix user, and a dedicated dnsmasq that refuses every other name
  (compiler `engine/scripts/server/egress_policy.py`; installed files under
  `/etc/mrcalld/egress/mc-<tag>/`). A host the code needs but the policy
  lacks fails as a DNS refusal, not as a denied packet. List both with
  `egress_refused.py dns` (the DNS unit's journal) and
  `egress_refused.py deny <tag>` (kernel log). To add a host: edit the
  manifest policy, recompile, install, restart only the tenant's DNS unit
  with `--job-mode=ignore-dependencies`. The generated firewall unit has
  no `ExecReload`; reload its table with the same lock-protected loader
  used by the unit (replace `<tag>` with the tenant tag):

  ```bash
  sudo flock -x "/etc/mrcalld/egress/mc-<tag>/observe.lock" \
    nft -f "/etc/mrcalld/egress/mc-<tag>/firewall.nft"
  ```

  A provider switch in Settings needs no change: every policy carries all
  three LLM providers.
- **WhatsApp is per profile.** The neonize session lives at
  `<profile>/whatsapp.db`; the global `~/.zylch/whatsapp.db` is a legacy
  fallback the daemons never use (`ZYLCH_PROFILE_DIR` is always set).
- **Server clock must be ~correct.** Firebase ID-token verification checks
  `exp`; a skewed clock rejects valid tokens. `timedatectl` should report
  synchronized.
- **A commit on `main` restarts every unit that night.**
  `zylch-reconcile.timer` runs `update-daemons.sh` at 00:00 UTC. When the
  pull brings a commit, documentation included, it restarts every daemon,
  with no check for a telephone call in progress. A unit pinned by a drop-in
  comes back on that drop-in.
- **A pull of the base checkout by hand leaves its packages behind.**
  `update-daemons.sh` runs `pip install -e` only when its own pull brings a change
  of `engine/pyproject.toml`. After a pull by hand that brings one, run it by hand:

  ```bash
  sudo -u mrcalld -H /home/mrcalld/mrcall-desktop/engine/venv/bin/pip install -e /home/mrcalld/mrcall-desktop/engine
  ```

  `zylch-provisiond.service` runs from that environment, and so does the engine of
  a newly provisioned profile until a drop-in pins it.
- **A change to the profiles directory runs the same reconcile at once.**
  `zylch-reconcile.path` watches `/home/mrcalld/.zylch/profiles`, and
  `mrcall-tenant create` changes it. With a commit on `main` that the base
  checkout has not pulled, every daemon then restarts at that moment.
- **An unattended system upgrade can restart every unit.** When
  `apt-daily-upgrade.service` replaces a library the daemons use, such as `libc6`,
  the host restarts them all within seconds, with no check for a telephone call or
  for a release move in progress. Compare `ActiveEnterTimestamp` with
  `/var/log/dpkg.log` before blaming a release for a restart.
- **Never open a live profile DB or company store as any user but the
  daemon's — not even read-only.** `sqlite3 'file:.../zylch.db?mode=ro'` run
  as your login user (or as root, or as `mrcalld` on a migrated profile)
  creates a `zylch.db-shm` owned by *you*; the daemon then can't write the
  WAL and every write dies with `attempt to write a readonly database` (the
  `.db` itself looks fine — check the `-wal`/`-shm` owners). The daemon's user
  is `mrcalld` unmigrated and `mc-…` migrated; `mrcall-tenant names <uid>`
  prints it. Every store-touching operator command runs as the tenant with
  `umask 007` (the helper's `as_tenant`, `join-company.sh`); `rekey` is the one
  root step, followed by `mrcall-tenant create` to re-own what root created.
  Recovery: `chown <daemon user>` the `-wal`/`-shm` (safe when `-wal` is
  0 bytes = nothing pending) and `systemctl restart` the unit.
- **For diagnostics, ask the running daemon or read its journal.** A read-only
  RPC call answers most questions. If only the file can answer, open it as the
  daemon's user with `mode=ro`, or stop the daemon first. A read-write
  connection is a risk even if it only reads (`PRAGMA query_only` included):
  when the daemon has lost the lock on its database, that connection deletes the
  daemon's log as it closes. Such a daemon looks healthy, but what it writes from
  then on is lost. Releases before `hosted-engine-0.1.57.dev89` can lose the lock
  by themselves. Before a stop, check that the daemon holds its lock and its log:
  `docs/known-issues/2026-12-24-engine-loses-database-lock.md` in the parent
  repository `hb` says how, and how to recover. Do not copy the file of a live
  database: without its `-wal` the copy is stale, and it holds customers' data.
  `?immutable=1` ignores the WAL too.

## Agent runbook — exact commands

For an agent or script bringing up / updating the backend.

### First: are you ON the server, or remote?

**Deploying from the server itself** (hostname `desktop`, user `mrcalld` exists,
`/run/mrcalld/` has sockets) — NO SSH needed, run directly:

```bash
sudo /home/mrcalld/mrcall-desktop/engine/scripts/server/update-daemons.sh   # pull + restart changed daemons
```

If `sudo` needs a password you don't have, or you're on another machine, use SSH
below. The script is idempotent: run it repeatedly, it only restarts daemons
when `git pull` brought new commits (pass `--restart-all` to force).

### Remote (from your Mac or a checkout elsewhere)

Set `SSH=<user@host>` or use an SSH configuration alias for the production host.
Use a variable like `PROF`, **not** `UID` — `UID` is a
read-only shell variable, so the assignment silently fails and you target the
wrong path.

```bash
SSH=<user@host>; PROF=<firebase-uid>

# one-time: service user + engine + runtime dir + units + Caddy (idempotent)
ssh "$SSH" 'set -e
  id mrcalld >/dev/null 2>&1 || sudo useradd --system --create-home --home-dir /home/mrcalld --shell /usr/sbin/nologin mrcalld
  [ -d /home/mrcalld/mrcall-desktop/.git ] || sudo -u mrcalld git clone https://github.com/hahnbanach/mrcall-desktop.git /home/mrcalld/mrcall-desktop
  ENG=/home/mrcalld/mrcall-desktop/engine
  [ -d "$ENG/venv" ] || sudo -u mrcalld /usr/bin/python3 -m venv "$ENG/venv"
  sudo -u mrcalld "$ENG/venv/bin/pip" install -e "$ENG" -q
  sudo install -m 644 "$ENG/scripts/tmpfiles.d/mrcalld.conf" /etc/tmpfiles.d/
  sudo systemd-tmpfiles --create /etc/tmpfiles.d/mrcalld.conf
  sudo install -m 644 "$ENG/scripts/systemd/zylch-server@.service" /etc/systemd/system/
  sudo install -m 644 "$ENG/scripts/caddy/desktop.Caddyfile" /etc/caddy/Caddyfile   # EDIT hostname
  sudo systemctl daemon-reload
  sudo caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile && sudo systemctl reload caddy'

# per profile: PRIVATE data up (rsync, not git), then discover + start
rsync -az ~/.zylch/profiles/"$PROF"/ "$SSH:/tmp/$PROF/"
# chown only this profile dir — never the whole tree once `mrcall-tenant list` is non-empty
ssh "$SSH" "sudo mkdir -p /home/mrcalld/.zylch/profiles \
  && sudo rm -rf /home/mrcalld/.zylch/profiles/$PROF \
  && sudo mv /tmp/$PROF /home/mrcalld/.zylch/profiles/ \
  && sudo chown -R mrcalld:mrcalld /home/mrcalld/.zylch/profiles/$PROF \
  && sudo /home/mrcalld/mrcall-desktop/engine/scripts/server/update-daemons.sh"

# verify
ssh "$SSH" "systemctl is-active zylch-server@$PROF; sudo ls -l /run/mrcalld/$PROF.sock /run/mrcalld/$PROF/ws.sock 2>/dev/null"   # flat = unmigrated, <uid>/ws.sock = migrated
curl -s -o /dev/null -w 'gate %{http_code}\n' https://<host>/ws/$PROF   # expect 401 (no token)
```

**Traps (still apply):**

- **`pkill -f "serve …"` over SSH kills its own shell** — the remote command line
  *contains* that string. Stop by unit instead: `sudo systemctl stop zylch-server@<uid>`.
- **The "[ws] serving" line is INFO**, which lands in
  `~mrcalld/.zylch/profiles/<uid>/zylch.log`, not the console. An empty console
  after start is normal — check `systemctl is-active zylch-server@<uid>` and
  `sudo ls -l /run/mrcalld/<uid>.sock` (expect `srw-rw---- mrcalld caddy`;
  a migrated profile has `/run/mrcalld/<uid>/ws.sock`, `srw-rw---- mc-… caddy`).
- **`/run/mrcalld` is on tmpfs** → recreated at boot by `systemd-tmpfiles`; the
  daemons re-bind their sockets on start, so a reboot self-heals.
- **The server clock must be roughly correct** (token `exp` check); `timedatectl`
  should report synchronized.

## Shared company memory on the host (since 2026-09)

Separate daemon users share memory through their supplementary company
group and a writable bind of only that company's directory. Their private
profile directories remain separate. See the
[sharing and isolation contract](cross-cutting-contracts.md#separate-profiles-shared-company-memory)
for permissions, SQLite coordination, application-level rule visibility
and offboarding limits.

The six original entity-memory tables no longer live in a profile's `zylch.db`: each
company has one SQLite store under `~mrcalld/.zylch/memory/`, and every
profile holding that key shares it. Its file is named after a hash of the
key, in a per-company subdirectory owned by the company group
(`mc-c-<sha256(key)[:12]>/<sha256(key)[:32]>.db`; directory mode `2770`); stores
created before the toward-sandbox plan still carry the legacy name
`<MEMORY_KEY>.db` until the operator relocates them (`zylch -p <uid>
memory-relocate-store`, with **all** of the company's daemons stopped —
plan step 2a), and the engine opens whichever exists, never creating a
second one. `zylch -p <uid> memory-names` prints the derived names; the
legacy path is never printed because it is the key. The key is a 128-bit
capability in the profile `.env` (`MEMORY_KEY`, with `MEMORY_KEY_SOURCE`
saying how it was obtained: `mint`, `provision`, `join`). The company store
also owns its metadata/history tables and the three authored-project tables;
see [written project memory](../engine/docs/features/project-memory.md).

**First boot after the deploy that ships it.** Each daemon runs two
migration steps under its own lock: `0001_company_key` mints a key (the
profile has none), backs up `zylch.db` to `<profile>/backups/`, stamps every
memory row; `0002_memory_split` copies the six tables into a new
`memory/<key>.db` and drops them from `zylch.db`. Five daemons therefore
start with five separate memories — exactly what they had, now keyed.

**Converging profiles of one company.** Joining is a merge (facts converge
one row per key, entities are all kept, rules stay personal) and the old
store file is left on disk. From the host, as root:

```bash
engine/scripts/server/join-company.sh table                  # uid, email, key, store size per profile
engine/scripts/server/join-company.sh <uid> <MEMORY_KEY>     # stop the daemon, echo, confirm, join, start it
```

The second form runs `zylch -p <uid> memory-join -- <key>` as the profile's
tenant user. The option delimiter protects keys starting with a dash. The preview echo
(self-notion, size, contributors) precedes a confirmation
prompt, then the merge and the switch (`--yes` as a third argument skips
the prompt, for scripts). **There is no company check**: the key is the
capability, so joining a profile from one company to another company's key
merges its memory into the other company's store — read the echo before confirming. A join is refused
while the profile's own memory work in its current company is unsettled;
the refusal lists each operation and the command that settles it
(`zylch -p <uid> memory-join --drain -- <key>`, which first runs one memory pass
and may pay, or `zylch -p <uid> memory-reviews --retry|--dismiss <id>`).
A join also refuses a source store containing assignment state or retained
assignment history, and refuses unsupported assignment schema, until a lossless
history migration is available. See the [assignment contract](../engine/docs/features/task-assignment.md).
The local unreleased contextual-email candidate also retains stricter enrollment
on history-free joins. For future activation, follow its ordered
[enrollment procedure](../engine/docs/features/assignment-enrollment.md) before
publishing trust; direct file installation does not serialize with email effects.
This candidate is not installed by the current hosted release.
While a join runs, the source company's memory writes are refused for every
profile on it; a join that stopped is finished or undone by its profile's
next boot, or `memory-join --release-fence` releases it
([contract](../engine/docs/features/company-memory-join.md)). A hosted
`memory.join` RPC refuses with `operator_action`: changing the company also
requires Unix group and sandbox updates, so the operator uses
this host workflow. Settings → Company memory provides preview and local
join controls; the local join applies only to a store on that engine host.

**New profiles (provisiond).** `provisiond` injects the company key from
the host's map, `PROVISIOND_COMPANY_MAP` (default
`/etc/mrcalld/company-map.json`, a JSON object of `"<uid>": "<MEMORY_KEY>"`
pairs, operator-maintained). A uid the map does not name is **refused**
(403) rather than given a default key: this host is multi-tenant, and a
fallback is how two tenants end up in one memory. A `MEMORY_KEY` in the
provision request body is refused too.

**Duplicates after a join.** Both memories' entities are kept, so a person
both knew exists twice until consolidation folds the two — when both
headers state the same identity. The daemon runs consolidation after every
update whenever the store changed since the last sweep (a join, a merge, a
new entity, a new identifier on an entity), once per company (the other
daemons see "another engine is sweeping"); the desktop Settings →
Maintenance → Reconsolidate button and `zylch -p <uid> memory-sweep` run it
on demand. Each pair decision is one to three LLM calls, each pair an
admitted preparation item, at most 50 per run and never more than the
preparation batch (re-run to continue). Every run also prunes old memory
versions and reports the sinks — memories kept whole until their owner
restores a version.

**Memory unavailable** (no key, an unknown typed key, a missing store) is
never a unit failure: the daemon serves mail sync, `memory.status` says why
memory is off, and the memory worker leaves mail unprocessed — no LLM call
is spent — until the store exists. `zylch -p <uid> memory-status` shows the
same from the host.

**LLM credential and daily budget.** A profile provisioned by hand has no
desktop app pushing a Firebase token, so the MrCall-credits mode has no
session there: mail syncs, but the memory and task stages skip until the
profile `.env` carries a BYOK key (`LLM_PROVIDER=anthropic` +
`ANTHROPIC_API_KEY=…`), and the daemon reads `.env` only at start
(`systemctl restart zylch-server@<uid>`). Spend is capped per profile and
per UTC day by `LLM_DAILY_BUDGET_USD` (default 10; `0` refuses paid work; the
`[llm-budget]` line of the tick names the numbers); consolidation spends
from the budget of the profile whose tick runs it. A large
backlog is analysed in daily instalments at the cap — raise it for a day
with a line in `.env` and a restart.

**Upgrading to the mnemonic harness (milestones 5–9).** Design and milestone
acceptance are tracked in the cross-repository harness plan
`2026-09-20-mnemonic-harness.md`, which is not included in this repository.
Current engine contracts are in [mnemonic decisions](../engine/docs/features/mnemonic-decisions.md);
the [engine snapshot](../engine/docs/active-context.md) owns current state.
The hb plan at `docs/execution-plans/2026-09-30-mnemonic-rollout.md` is present
as historical planned work. Refresh its host/source pins and prerequisites and
review the current plan before any future live upgrade; its historical commands
are not current deployment instructions. Accepted source activation does not
establish mnemonic product/corpus acceptance. Host prerequisites to refresh:

- *The per-unit pin.* This guide documents one checkout that
  `update-daemons.sh` pulls and one `ExecStart` for every instance, so before
  anything else read what actually serves each unit (`git rev-parse` in the
  checkout, `systemctl show -p FragmentPath,DropInPaths,ExecStart
  zylch-server@<uid>` per profile) and record it here. If no per-unit pin
  exists, the plan's proposal is a second checkout with its own venv and a
  systemd drop-in `zylch-server@<uid>.service.d/release.conf` that resets
  `ExecStart=` to that venv — a host change the CTO authorizes.
- *The rehearsal on a copy.* Before the first live unit, copy the profile's
  `zylch.db`, its `.env` and the company store through the SQLite backup API
  (see Caveats: never open a live DB as another user) under a scratch root,
  and boot the new engine on the copy twice with `ZYLCH_HOME` and
  `MEMORY_DB_DIR` pointing at it: the first boot runs the store steps (the
  destructive one is preceded by a backup under `<store dir>/backups/`), the
  second is a no-op. A store the new build migrates cannot be opened by a
  milestone 5–7 build; the hosted engines never ran one.
- *The order per unit:* pause saved (preparation paused, `AUTO_UPDATE_ENABLED`
  not `Yes`, the clone's operator paused with `CS_PAUSE`) → restart the unit
  on the new commit → `zylch -p <uid> memory-status` and `memory-reviews`
  clean → one bounded run and one supervised correction → soak on the plan's
  measures → resume only on the CTO's yes.

The milestone's paid corpus never runs on a host profile: it runs on a
disposable profile under a scratch root, the provider key enters only as
`ANTHROPIC_API_KEY` in the process environment — never on argv, in a log or
in the record — is copied once into that profile's `.env` (mode 600), and the
profile directory is deleted once the record is extracted.

## Additional mailboxes on the host (migration `0003_emails_mailbox`)

A release carrying the `mailboxes` table runs the destructive profile step
`0003_emails_mailbox` on each daemon's first boot: it backs up `zylch.db`
to `<profile>/backups/zylch.db.<pending-destructive-step-ids>.<stamp>.bak` through
the SQLite backup API, then rebuilds `emails` with a `mailbox_id` on every
row. Contract and data-loss window:
[additional mailboxes](../engine/docs/features/mailboxes.md).

The six company tenants now have verified primary-mailbox migration on the
released source; the personal mailbox unit runs the same release. For future
tenants, stage rollout using the current sandbox and release-pin runbook above;
retain the tenant Unix user, encryption key, filesystem restrictions and
egress policy. Rehearse the migration and a second boot on a disposable
SQLite backup before changing a live unit. Do not repoint a sandboxed unit
to a shared-user invocation or restart all tenants together.

After an authorized rollout, verify `mailboxes.list` returns the primary
mailbox and run one bounded sync. Additional passwords use the profile's
private `MAILBOX_SECRET_KEY`; it is never provisioned or shared with company
memory. Permit the configured IMAP hostname through that tenant's egress
policy before testing the provider.

Before mailbox-draft retirement, rollback of `0003_emails_mailbox` requires
stopping the affected unit, restoring its pre-migration profile backup through
`restore_sqlite`, and restoring its previous release pin while retaining the
sandbox. Post-backup local tasks and mail flags are lost; server mail can sync
again. Company memory is separate and is not rolled back with the profile.

After mailbox-draft retirement, never overwrite the current profile database
with that pre-migration backup. Follow the
[mailbox migration contract](mailbox-draft-migration.md#compatible-rollback):
preserve canonical send receipts, request aliases, uncertain generation IDs,
reservations and usage. Retain dev15 or a verified forward reader and writer
that supports the current policy-only review state.
Discarded drafts stay discarded and uncertain inference or sending is not
repeated.
