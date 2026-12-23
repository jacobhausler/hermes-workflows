# Manual installation and rollback — Hermes Workflows 2.9.2

Version literals are hand-maintained at release preparation: the literals
below name the release this guide documents, and a release ZIP ships these
bytes verbatim. The machine-readable truth is `install.json.version` inside
the release ZIP — the published v2.4.1 ZIP predates this wording and still
carried `X.Y.Z` placeholders in its bundled copy of this file, so verify the
version from `install.json`, not from a heading. This document was rehearsed
on a disposable prefix (a throwaway
`HERMES_HOME` and staging directory) — it certifies the procedure, not any
production machine. Per-target verification after installation is rollout
work and belongs on host receipts.

The catalog path (`hermes plugins install hermes-workflows`) is the recommended
install; see [README.md](README.md). This file covers installing from a release
zip and the upgrade and rollback lanes. Backend and desktop app may be on
different machines. On each machine, `HERMES_HOME` is the active profile home
(the default is `$HOME/.hermes`; a named profile is that profile's home — every
command below honors the variable and nothing here is host-specific). Do not
copy state or workflow runs into the package, and do not copy one machine's
`HERMES_HOME` layout onto another's app.

## Requirements (both machines)

- Hermes Agent v2026.9.21 or newer (package version >=0.21.4) is required for
  the measured stock quiet one-shot and turn-report contract. `plugin.yaml`
  declares this floor. Bundled tests use a fake child CLI; they do not run
  Hermes 0.21.4 or verify its plugin admission.
- The process that SERVES the plugin API must be able to resolve the `hermes`
  CLI on its own. Supervised units (launchd plists, systemd units) and
  Desktop-app launches carry their own `PATH` and `HOME` and never inherit your
  terminal's, so the plugin resolves the child launcher in this order:
  `settings.hermes_bin` → `HERMES_WF_HERMES_BIN` → the serving process's
  `PATH` → known install locations (`~/.local/bin`, the runs root's sibling
  `.local/bin`, `/usr/local/bin`, `/opt/homebrew/bin`, `/opt/hermes/bin`) →
  the bare `hermes`. When nothing resolves, every node dies typed `spawn`
  naming the launcher it tried — the reliable fix is `settings.hermes_bin`
  with the absolute CLI path (note a root-owned unit resolves `~` to the
  unit's `HOME`, not the user's).
- `python3` (or an explicit Python 3 interpreter path); `unzip` or `bsdtar` when
  available (the unpack block below has a stdlib Python + chmod-restore fallback
  for hosts without either); on macOS `shasum -a 256` substitutes for `sha256sum`.
- Node.js is needed only to run the desktop-half syntax gate and the suite.

## Verify and unpack on each machine that needs a component

Place the ZIP and `.zip.sha256` sidecar together in `$HOME`. The sidecar carries
two rows and they verify at different stages: row 1 is the ZIP itself and resolves
before extraction; row 2 is `install.json`, which lives inside the archive and
therefore cannot resolve until after it. A single `sha256sum -c <sidecar>` before
extraction exits 1 by design — verify the ZIP first, then the contents.

    cd "$HOME"
    # 1. Pre-extract: the ZIP bytes only (row 1).
    if command -v sha256sum >/dev/null; then head -n 1 hermes-workflows-2.9.2.zip.sha256 | sha256sum -c -; else head -n 1 hermes-workflows-2.9.2.zip.sha256 | shasum -a 256 -c -; fi
    PACKAGE_STAGE="$(mktemp -d "$HOME/hermes-workflows.XXXXXX")"
    if command -v unzip >/dev/null; then
      unzip -q "$HOME/hermes-workflows-2.9.2.zip" -d "$PACKAGE_STAGE"
    elif command -v bsdtar >/dev/null; then
      bsdtar -xf "$HOME/hermes-workflows-2.9.2.zip" -C "$PACKAGE_STAGE"
    else
      python3 - "$HOME/hermes-workflows-2.9.2.zip" "$PACKAGE_STAGE" <<'PY'
import os, stat, sys, zipfile
zip_path, dest = sys.argv[1], sys.argv[2]
with zipfile.ZipFile(zip_path) as zf:
    zf.extractall(dest)
    for info in zf.infolist():
        mode = (info.external_attr >> 16) & 0o777
        if not mode or info.is_dir():
            continue
        path = os.path.join(dest, info.filename)
        if os.path.isfile(path):
            os.chmod(path, stat.S_IMODE(mode))
PY
    fi
    PACKAGE_DIR="$PACKAGE_STAGE/hermes-workflows-2.9.2"
    # 2. Post-extract: every shipped source file ...
    (cd "$PACKAGE_DIR" && if command -v sha256sum >/dev/null; then sha256sum -c SHA256SUMS; else shasum -a 256 -c SHA256SUMS; fi)
    # 3. Post-extract: the install.json row (row 2), whose sidecar path is
    #    archive-relative — rebind it to the file this directory now holds.
    (cd "$PACKAGE_DIR" && tail -n 1 "$HOME/hermes-workflows-2.9.2.zip.sha256" | sed 's#  hermes-workflows-2.9.2/install.json#  install.json#' | if command -v sha256sum >/dev/null; then sha256sum -c -; else shasum -a 256 -c -; fi)

The archive stores executable modes (the git index's, not a hand list), and plain
Python `ZipFile.extractall` discards them. The block above prefers `unzip`, then
`bsdtar`, and falls back to Python extraction plus a chmod-restore of every
member's stored mode — so the suite-at-unpacked-root leg has a working path on
hosts without `unzip`. In particular, `tests/fake` — the fake Hermes
launcher the hermetic tests use in place of a real install — must stay
executable. Keep the staging tree until verification completes. The in-package
`SHA256SUMS` covers every shipped source file — by design the ledger itself
carries no self-referential row, and the pack-stamped `install.json` is covered
by the sidecar's second row instead — including `desktop/plugin.js`, so the app
half's provenance rides the same verification step.

## Backend host — fresh install

Set `HERMES_HOME` to the active backend profile home. If an older plugin
directory already exists, do not overlay it — use the upgrade lane below.

    HERMES_HOME="${HERMES_HOME:-$HOME/.hermes}"
    test ! -e "$HERMES_HOME/plugins/hermes-workflows"
    mkdir -p "$HERMES_HOME/plugins"
    cp -R "$PACKAGE_DIR" "$HERMES_HOME/plugins/hermes-workflows"
    hermes plugins validate "$HERMES_HOME/plugins/hermes-workflows"
    hermes plugins enable hermes-workflows

The package root's `install.json` — the one sidecar schema `pack.py` stamps at
build time (`version`, `source_commit`, `packaged_at`, `source_repo`) — rides
the copy, so the plugin directory records its origin in the same step as the
code — one copy, no separate write step (the documented step is `test ! -e` +
`cp -R`, not an atomic write); the door's `doctor_version` reads that origin
back in one pass. A plugin directory installed before `source_repo` existed
keeps working: the field reads `null`, never an invented origin.
`source_commit` is DERIVED, not asserted (w2N-05): the pack refuses to write a
ZIP when git reports the declared pack surface dirty against HEAD
(`git status --porcelain` over the include paths and patterns returns
non-empty), and passes when git proves the surface clean or cannot answer at
all — a non-git extracted tree; where the surface is clean, the packed bytes
are the stamped commit's tree. A lane that deliberately
packs a dirtied surface sets `HERMES_WF_PACK_ALLOW_DIRTY=1` and the stamp is
then asserted; byte-identity across repeated builds evidences determinism,
never provenance.

The bundled skill is registered by the plugin as `hermes-workflows:workflow`;
that registration is the skill's single source of truth. For direct CLI
discovery outside plugin registration, link the INSTALLED plugin directory's
skill into the active profile so it tracks every plugin update — do NOT
maintain a copied fork (a copy silently freezes at the plugin version it was
taken from and trains stale grammar), and do not link the temporary
`$PACKAGE_DIR` staging tree (it vanishes when unpacked, leaving a dangling
link):

    test ! -e "$HERMES_HOME/skills/workflow"
    mkdir -p "$HERMES_HOME/skills"
    ln -s "$HERMES_HOME/plugins/hermes-workflows" "$HERMES_HOME/skills/workflow"

If a symlink is impossible on the host, copy instead — but then re-copy after
every plugin update, and treat drift as a bug. If a copied or hand-edited skill
already exists where the link would go, stop and reconcile it with the package
before linking; never silently discard local edits, upstream them (issue on the
plugin repo) so the package can carry them.

Enablement and copied source are not proof the running gateway loaded them.
Restart the process that hosts `hermes serve` after applying the verified
plugin (on rigs with separate systemd units, that is the serve/dashboard unit
— `hermes plugins enable` hot-loads gateway commands only), then run the
Verification section below in the new process. Dashboard registration is
API-only with a hidden tab.

## Backend host — upgrade (an install already exists)

An existing plugin directory may carry local hotpatches, so its bytes can match
neither the previous release nor the tracked pin. Never overlay; back up first
— that backup is the rollback point.

    HERMES_HOME="${HERMES_HOME:-$HOME/.hermes}"
    hermes plugins list --json | python3 -c 'import json,sys; print([ (p.get("name"), p.get("version")) for p in json.load(sys.stdin) if "workflow" in str(p) ]) '
    BACKUP="$HERMES_HOME/plugins/hermes-workflows.pre-$(date +%Y%m%dT%H%M%S)"
    mv "$HERMES_HOME/plugins/hermes-workflows" "$BACKUP"
    cp -R "$PACKAGE_DIR" "$HERMES_HOME/plugins/hermes-workflows"
    hermes plugins validate "$HERMES_HOME/plugins/hermes-workflows"
    hermes plugins enable hermes-workflows

Before the `mv`, call `workflow {"action":"list"}` and stop every live run with
`workflow {"action":"stop","run_id":"<id>"}` — detached runners survive session
end, restart, and disable. If this host keeps the optional skill link, refresh
it after the swap (it points at the directory, so `ln -sfn` re-points nothing;
verify with `readlink`). Restart the process hosting `hermes serve`, then run
Verification below — the version must read `2.9.2`, and the `BACKUP` path
belongs on the host receipt.

A tracked install may alternatively run `hermes plugins update
hermes-workflows` (add `--force` when the security scan returns a caution
verdict; a dangerous verdict still blocks): it reinstalls from the recorded
update URL. On any hand-touched tree, take the `mv` backup anyway — an update
is not a backup.

## Desktop app machine

Verify/unpack the same archive locally as above. Use that machine's
`HERMES_HOME`, not the backend machine's. The app-level plugin is one file —
`desktop/plugin.js` is the app half's ONLY runtime asset — the repo carries no
other desktop source to install.

    HERMES_HOME="${HERMES_HOME:-$HOME/.hermes}"
    mkdir -p "$HERMES_HOME/desktop-plugins/hermes-workflows"
    cp "$PACKAGE_DIR/desktop/plugin.js" "$HERMES_HOME/desktop-plugins/hermes-workflows/plugin.js"

Upgrade: stamp the previous file first, then copy over it.

    cd "$HERMES_HOME/desktop-plugins/hermes-workflows"
    test ! -e plugin.js || mv plugin.js "plugin.js.pre-$(date +%Y%m%dT%H%M%S)"
    cp "$PACKAGE_DIR/desktop/plugin.js" plugin.js

For native Desktop, enable the plugin on the machine running the app. For
Hermes 1.0.4 **Webapp**, put the same file under `desktop-plugins` in the
home serving the Webapp, not on the browser's computer. The legacy dashboard
does not render this page. Check plugin enablement in each browser profile:
the Webapp remembers your choice locally. After upgrading, use **Reload
desktop plugins** in the command palette or refresh the page. The Webapp
does not watch edits to an already loaded file.

Two surfaces are opt-in on a fresh app: the live-run tray renders only
when the plugin's `tray` setting reads true (config key
`plugins.entries.hermes-workflows.settings.tray`; an unanswered or unreachable
settings read keeps it hidden — the under-composer pill strip is always on),
and a Desktop gate answer is record-only: it writes through the backend's
answer door with `_ui` provenance and never auto-resumes the run — the owning
agent drives it.

## Verification (after fresh install, upgrade, or rollback)

1. **Admission.** In the restarted serving process's log
   (`$HERMES_HOME/logs/gui.log`) a `Mounted plugin API routes:
   /api/plugins/hermes-workflows/` line NEWER than the restart must appear.
   A `401` on `/api/plugins/hermes-workflows/runs` is *not* proof — the auth
   layer answers 401 for any path, mounted or not.
2. **Version truth.** `hermes plugins list --enabled` shows the plugin;
   `hermes plugins list --json` carries its version. Then ask the door:
   `workflow {"action":"doctor_version"}` returns `{live_version,
   newest_packaged, source_commit, source_repo, drift}` read-only, no
   network. After an upgrade or rollback to this release, `live_version` and
   `newest_packaged` must equal the release version and `source_commit` the
   release commit; `drift` reports a mismatch between the declared
   `plugin.yaml` version and the `install.json` provenance actually on disk
   — that half is a version/provenance comparison over the declared fields.
   The same read answers the deployment question the version strings alone
   could not: `door_version` is the version constant THIS process holds in
   memory, `reload_note` fires when the file version THIS reply reports
   (`live_version`, from the manifest under `plugin_dir`, read at call time)
   and the loaded version are both known and split (restart/reload the
   serving process), and `door_matches_disk` reports `live_version ==
   door_version` — true or false only when both versions are known, `null`
   when the selected manifest carries no version (an unknown is never
   answered by borrowing the serving install's version; est-sy342.43). The
   limit, stated honestly: equal version strings do not PROVE equal code.
   main between releases keeps one version across many commits and a dev
   tree carries no `install.json`, so a same-version dev-tree edit is
   invisible to this verb — it puts two version readings side by side (disk
   and memory); it is not a byte-integrity check of the running code.
3. **Tool + skill registration.** The `workflow` tool answers in a fresh
   session on this profile; the skill is served by the plugin registration
   (no separate install step).
4. **One live smoke.** Configure a working model in Hermes, then run
   `examples/basics/smoke.json` without extra model or provider flags. Verify
   that `one`, both items of `fan`, and `two` finish and return actual results.
   On stock Hermes 1.0.4, per-node explicit `model`/`provider` pins are refused
   when the child resumes a titled session (`route_inexpressible`). Use a
   `profile:` node per route, or apply the optional create-policy patch; a node
   carrying both `profile` and a pin still fails. See `docs/patched-core.md`.
   Check actual model usage before relying on a pin.
5. **Watchdog.** The first accepted launch arms one self-terminating core
   cron job, `hermes-workflows-tick` (`no_agent`, default cadence `every 2m`,
   tunable via `WF_TICK_SCHEDULE` or config `workflows.tick_schedule`); it
   revives dead runners and deletes itself once no run stays active — between
   runs there is no job and nothing fires.
6. **Desktop half.** The installed app file's SHA-256 equals the
   `desktop/plugin.js` row of the release `SHA256SUMS`, and the Workflows page
   renders — a **Workflows** row in the left rail on Hermes Desktop 1.0.4
   (also ⌘K → Workflows), or the WORKFLOWS strip on older shells (Settings →
   Plugins toggle, then Reload desktop plugins if it is missing).

## Rollback

Rollback restores code, never state: workflow runs, the library, `state.db`,
logs, profile data and archives are forward-only and stay in place. Stop
newer-version runs BEFORE rolling back the plugin — an older runner makes no
promise about parsing receipts written by a newer one.

1. `workflow {"action":"list"}`, then `workflow {"action":"stop",
   "run_id":"<id>"}` for every live run.
2. `hermes plugins disable hermes-workflows`. Disablement persists in the
   profile's plugin-selection state — the enabled allow-list and disabled
   list are written by the same admission transaction the Desktop toggle
   uses — so it survives swapping the files under `plugins/` and it survives
   a restart. A rollback that stops at "the files are back" leaves the
   plugin disabled.
3. Backend: move the current directory aside and restore the backup taken in
   the upgrade lane:

       mv "$HERMES_HOME/plugins/hermes-workflows" "$HERMES_HOME/plugins/hermes-workflows.rolledback-$(date +%Y%m%dT%H%M%S)"
       mv "$BACKUP" "$HERMES_HOME/plugins/hermes-workflows"

4. Re-enable through the persisted law: the restored files do not undo step
   2 — the supported command does.

       hermes plugins enable hermes-workflows

   `hermes plugins list --enabled` must name the plugin again before the
   restart below.
5. Desktop or Webapp: `mv` the stamped `plugin.js.pre-<ts>` back into place
   on the relevant host. Use **Reload desktop plugins** or refresh the Webapp.
6. Restart the process hosting `hermes serve`.
7. Re-run the Verification section: admission line fresh, `doctor_version`
   `live_version` reading the PRIOR release, one live smoke green.
   `doctor_version`'s file truth compares the restored `plugin.yaml`
   declared version against the `install.json` provenance on disk: a manual
   hotpatch carried inside the backup is invisible to `drift`, which reports
   version/provenance mismatch only. Verify the LOADED version too, when the
   restored door reports one: `door_version` and `door_matches_disk` exist
   only on doors from the process-channel release onward, and a rollback can
   restore a door that predates them. If the restored door carries the
   process channel, after this restart its loaded `door_version` should
   equal the restored manifest's version and `door_matches_disk` should read
   true; if it predates the process channel, the reply carries the file-truth
   fields only — a missing `door_matches_disk` there is the restored door's
   own version, not a failed check, and the live smoke is your load proof.
   Either way equal version strings do not PROVE equal code: a hotpatch that
   kept the version string stays invisible to this verb. If the backup may
   carry local edits, reconcile it against your host receipt notes and the
   release `SHA256SUMS`; that check is rollback work on the host, not
   something this release detects for you.

If there is no backup (rolling back a fresh install), disable and remove the
paths listed in Removal instead.

## Source-tree verification

Use the active host's Python 3 and Node.js, not a hard-coded installation
path. Run in a disposable extracted checkout; the suite harness sandboxes
`HERMES_HOME` itself, and the hermetic tests drive the bundled fake Hermes
launcher (`tests/fake`, executable) instead of a real Hermes install.

The one canonical suite entry is the command CI runs sharded — locally
`python3 scripts/suite.py . ci-out` executes every Python and Node test
serially. CI uses `--shard i/8` and combines the shard ledgers with `--merge`.
The source checkout supplies the timing manifest and its generator. When the
manifest is absent, invalid, or stale, the suite runner splits the sorted list
by position instead. The runner bounds each test by its timeout, sandboxes
`HERMES_HOME`, and writes a pass/fail ledger and per-test logs:

    cd "$PACKAGE_DIR"
    test -x tests/fake
    node --check desktop/plugin.js
    python3 scripts/suite.py . ci-out

`node --check desktop/plugin.js` is the quick syntax gate for the desktop
half; `python3 scripts/suite.py . ci-out` is the full verification. Check
`ci-out/exits.json` for the result: any non-zero exit row means a failing
test, and its log file sits beside it.

## Removal

Before disabling, call `workflow {"action":"list"}` and stop every live run
with `workflow {"action":"stop","run_id":"<id>"}`. Detached runners can
survive session end, gateway restart and plugin disable; disable is not a stop
command. Then disable the plugin, remove only its source directory and
app-level plugin file, then restart the backend and reload desktop plugins.
Remove the optional skill link (or copied skill, if this host could not
symlink) only if you installed it. Workflow runs, the library, state.db, logs,
existing profile data and archives are preserved, not uninstalled.

    hermes plugins disable hermes-workflows
    printf '%s\n' "$HERMES_HOME/plugins/hermes-workflows" "$HERMES_HOME/desktop-plugins/hermes-workflows" "$HERMES_HOME/skills/workflow"

After checking these paths, remove selected source directories manually. This
candidate does not execute deletion, restart, publication or installation.
