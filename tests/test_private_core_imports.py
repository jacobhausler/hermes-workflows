#!/usr/bin/env python3
"""Private core import allow-list probe (issue #456 item 1, bead est-i3d1b).

hermes-agent >= v0.22.0 added an admission lint to ``hermes plugins validate``:
the static pass in ``hermes_cli.plugin_validate_private_imports`` lists every
import this plugin performs of a PRIVATE Hermes core module. Each such import
is a coupling that can break on any core release (catalog rule 9: public
surfaces only). This test runs upstream's own ``private_import_findings()``
against this repo and compares the result against the reasoned allow-list
below:

  - a NEW private import not in the allow-list   -> FAIL, naming file:line target
  - an allow-listed row the lint no longer reports -> FAIL (delete the row)
  - an installed core without the lint (< v0.22.0, e.g. the requires_hermes
    floor) ->
    prints SKIP-reason + exit 0 (the suite must run on checkouts without it)

Keys are ``(file, target)``, never line numbers: lines drift on every refactor
(11 of 12 cites in the #456 table already moved between v0.22.2 @ d003e47 and
v0.22.5 @ main), the coupling itself is file + imported target.

Every row is soft-guarded at its call site — #456's probe called each importing
function with the target module blocked two ways (absent via
``sys.modules[m] = None`` and renamed) and every site degraded, none raised.
The per-site soft-guard test is #456 item 2 (separate PR). When adding a row:
name the guard and the observed fallback, or replace the import with a public
surface (none of these has one today — #456 checked v0.22.2's ``_PUBLIC`` set).

This file is also the canonical home of the AGENTS.md 4c rule-7 pointer
("Stdlib-only Python; host imports lazy and guarded"). The rule-7 doc line
itself could not land: AGENTS.md sits at 31,956/32,000 chars under the
repo's own hint-cap gate (tests/test_docs_hint_cap_73c.py — 44 chars of
headroom) and even a terse pointer overflowed it (probed at 32,001), so
#456's doc-line requirement collides with that cap; see the PR body. If
the cap ever gains ~200 chars of room, restore the line at 4c rule 7:
core-internal imports surviving this rule must stay pinned here — add or
delete rows with their guard + fallback, never silently.

Conventions (repo test style, same contract-probe class as
tests/test_upstream_hook_contract.py):
  - stdlib only
  - prints one PASS line per allow-list row plus summary lines
  - exit 0 = green (also green on cores without the lint: SKIP + exit 0)
  - empty or unparseable findings are RED, never a silent pass (audit #112
    lesson: empty discovery is a failure, not an absence of findings)

Run:  python3 tests/test_private_core_imports.py   (from the repo root)
"""
import importlib
import importlib.util
import re
import sys
import threading
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

# The lint reports ``<rel>:<line> <dotted.target>`` per site.
FINDING_RE = re.compile(r"^(?P<file>[^:\n]+):(?P<line>\d+) (?P<target>\S+)$")

# (file, target) -> reason the coupling is tolerated. Reasons record the
# soft guard + observed fallback verified in the #456 probe; the original
# rows plus cron_bridge.py (added by #534 after the issue's d003e47 snapshot,
# which is exactly the drift this probe exists to catch). The v0.23.3 re-pin
# retired two rows: agent.retry_utils:parse_retry_after_seconds and
# hermes_yaml:safe_load were published into the plugin API
# (hermes_cli/data/plugin_api.json), so the lint no longer reports them —
# the import sites are unchanged and keep their guards.
ALLOW_LIST = {
    # --- agent.reasoning_effort: core's route-effort tables. No public
    # plugin surface covers them (#456 checked _PUBLIC at v0.22.2).
    ("__init__.py", "agent.reasoning_effort.route_supported_efforts"):
        "_route_efforts: except Exception -> wfcommon.reasoning_levels() table fallback",
    ("__init__.py", "agent.reasoning_effort.codex_supported_efforts"):
        "_route_efforts: same guard, same fallback",
    ("__init__.py", "agent.reasoning_effort.EFFORT_LADDER"):
        "_nearest_effort: except Exception -> None (caller skips the ladder step)",
    # --- hermes_cli.model_switch: alias resolution mirrors the picker's.
    ("wfcommon.py", "hermes_cli.model_switch.DIRECT_ALIASES"):
        "alias_resolution: except Exception -> core-unavailable stage, (None, None) pair "
        "(alias treated as raw; the refusal names the defect, w2-20)",
    ("wfcommon.py", "hermes_cli.model_switch._ensure_direct_aliases"):
        "alias_resolution: same guard, same fallback",
    # --- agent.auxiliary_client: liveness pings need call_llm's route_info;
    # the public ctx.llm (agent.plugin_llm) lacks it and gates provider
    # overrides behind trust flags — switching would change the #25
    # same-route liveness law, an engine-semantics change (#456).
    ("__init__.py", "agent.auxiliary_client.call_llm"):
        "_import_call_llm raises by design; callers _ping_route_once/_ping_reachable "
        "degrade to liveness: unknown / False",
    # --- est-sy342.3: the liveness catalog leg uses the picker's own provider
    # model-listing primitive; no public plugin surface covers it (same class as
    # the model_switch rows above, which alias_provider_pair already imports).
    ("__init__.py", "hermes_cli.models.cached_provider_model_ids"):
        "_provider_listing and the ping child's catalog leg: except Exception -> "
        "None -> _alive_after_echo degrades to liveness: unknown, never dead/block",
    # --- est-av3oj W3-S1 (c′): the door ASKS core for the credential half instead of
    # keeping a second list (plan §5: the provider registry is the one place). No
    # public plugin surface covers the picker's authenticated list.
    ("__init__.py", "hermes_cli.model_switch_providers.list_authenticated_providers"):
        "_credentialed_provider_catalog: except Exception -> _CRED_CATALOG_UNAVAILABLE "
        "provenance -> _provider_door_refusal returns None (fail-open: the seat keeps "
        "today's prefix-only rule and launches), pinned by "
        "test_route_door_av3oj.test_unavailable_core_module_pins_the_fallback",
    # --- agent.models_dev: the SAME catalog read's cache gate. The picker's registry
    # read is network-allowed by default and `non_blocking_catalogs` does not cover it,
    # so the door asks core for the registry on its documented cache-only face
    # (`allow_network=False`) while the picker runs: curated/cached rows, never a
    # submit-path request. A cold host keeps the rows core can serve without I/O and
    # stays fail-open; no public plugin surface exposes the registry read.
    ("__init__.py", "agent.models_dev"):
        "`_catalogs_cache_only` swaps `fetch_models_dev` for its `allow_network=False` "
        "face around `list_authenticated_providers`, restored in `finally`; any import "
        "failure -> the caller's own `except Exception` -> _CRED_CATALOG_UNAVAILABLE",
    # --- hermes_cli.model_catalog: the SAME read's curated-row seam. `get_catalog()`
    # blocks on a manifest fetch (8 s × two URLs) when the profile has no disk copy, so
    # the submit path waited on the model-catalog mirrors too. The gate serves the disk
    # cache only ({} when absent) and restores the real reader in `finally`.
    ("__init__.py", "hermes_cli.model_catalog"):
        "`_catalogs_cache_only` swaps `get_catalog` for a disk-cache-only shim "
        "(`_read_disk_cache` + `_remember`) around the picker read; any import failure "
        "-> the caller's own `except Exception` -> _CRED_CATALOG_UNAVAILABLE",
    # --- hermes_cli.process_identity: the Darwin-side identity probe for the
    # bd_2026-11-13-kwb core-registry handoff (process_birth: the kernel start
    # psutil reports identically in every process, #140580). No public surface
    # exposes it; core's OWN checkpoint reader (gateway.status) imports the
    # same module. Soft-guarded at the call site.
    ("wf.py", "hermes_cli.process_identity.process_birth"):
        "_core_start_proof: except Exception -> None (unknown: the handoff row "
        "stays UNKNOWN, never killed, never a fake 'clean')",
    # --- est-sy342.102 H1: the owner-turn proof window must exceed the core's
    # own durable session-activity heartbeat cadence (the only witness that
    # moves during one long tool call). No public plugin surface exposes it.
    ("wf.py", "agent.session_activity.SESSION_ACTIVITY_HEARTBEAT_MIN_INTERVAL_SECONDS"):
        "_heartbeat_cadence_s: except Exception -> OWNER_TURN_HEARTBEAT_FALLBACK_S "
        "(60.0, the reviewed core's constant); a non-positive read also falls back; "
        "pinned by test_wallkill_owner_turn_sy3425.row_R13_heartbeat_park",
    # --- cron.jobs: tick-job lifecycle (landed by #534 after #456's table).
    ("cron_bridge.py", "cron.jobs"):
        "_jobs: except Exception -> None + callable surface check, never a "
        "half-bound module; tests inject a fake at this seam",
    ("wake_native.py", "hermes_cli.gateway_runtime.discover_gateway_endpoint"):
        "discover: except ImportError -> native unavailable (legacy compatibility); "
        "missing module and missing symbol exercised in test_wake_native_identity",
    ("wake_native.py", "hermes_cli.gateway_client.connect_gateway"):
        "_connect import failure is caught by deliver -> retry/transport_error, "
        "never another transport; missing module and symbol both exercised",
    # --- est-sy342.117 item 2 (HOLD 7571632201 shape (b)): the digest settle
    # rule needs core's live transform_tool_result registrant set at the tool
    # boundary; no public plugin surface lists hook registrants
    # (plugin_api.json exposes hermes_cli.plugins only as :PluginContext).
    ("notice_spool.py", "hermes_cli.plugins.iter_hook_callbacks"):
        "_competitor_present: lazy guarded import; except Exception -> False "
        "(unreadable set fails toward origin/main's settle-at-return, never "
        "the re-offerable path); pinned by test_notice_batch_i9bn0 13b + the "
        "single-registrant ONCE legs in sections 2/3",
}


def _load_door():
    """Import this repo's ``__init__.py`` under a private module name."""
    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))
    spec = importlib.util.spec_from_file_location(
        "door_cache_only_legs", REPO_ROOT / "__init__.py")
    door = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(door)
    return door


def _core_catalog_modules():
    """``(agent.models_dev, hermes_cli.model_catalog)`` or ``(None, None)``."""
    try:
        from agent import models_dev as md
        from hermes_cli import model_catalog as mc
        return md, mc
    except Exception:
        return None, None


def leg_cache_only_race():
    """Overlapping ``_catalogs_cache_only`` contexts must restore the ORIGINALS.

    Captured outside ``_CRED_CATALOG_LOCK``, the second caller saves the first
    caller's cache-only wrapper as its "original", restores that wrapper on exit,
    and the process reads cache-only catalogs until restart.
    """
    md, mc = _core_catalog_modules()
    if md is None:
        print("SKIP: cache-only race leg — core modules agent.models_dev / "
              "hermes_cli.model_catalog are not importable on this host")
        return True
    orig_fetch, orig_catalog = md.fetch_models_dev, mc.get_catalog
    door = _load_door()

    a_in, b_started = threading.Event(), threading.Event()
    errors = []

    def worker_a():
        try:
            with door._catalogs_cache_only():
                a_in.set()
                b_started.wait(30)      # B is at (or past) the lock entry now
                time.sleep(0.4)         # stay inside long enough to be captured
        except Exception as exc:
            errors.append(("A", repr(exc)))

    def worker_b():
        try:
            b_started.set()
            with door._catalogs_cache_only():
                pass
        except Exception as exc:
            errors.append(("B", repr(exc)))

    ta = threading.Thread(target=worker_a, daemon=True)
    ta.start()
    if not a_in.wait(30):
        print("FAIL: cache-only race leg — thread A never entered the context")
        return False
    tb = threading.Thread(target=worker_b, daemon=True)
    tb.start()
    ta.join(60)
    tb.join(60)

    leaked = []
    if md.fetch_models_dev is not orig_fetch:
        leaked.append("agent.models_dev.fetch_models_dev left as "
                      f"{getattr(md.fetch_models_dev, '__name__', '?')}")
    if mc.get_catalog is not orig_catalog:
        leaked.append("hermes_cli.model_catalog.get_catalog left as "
                      f"{getattr(mc.get_catalog, '__name__', '?')}")
    # Never leave a failed leg's leak behind for the rest of this process.
    md.fetch_models_dev, mc.get_catalog = orig_fetch, orig_catalog
    if errors or leaked:
        print(f"FAIL: cache-only race leg — overlapping contexts left core patched "
              f"({leaked or errors})")
        return False
    print("PASS: cache-only race leg — after overlapping contexts both core "
          "attributes are the ORIGINALS (fetch_models_dev, get_catalog)")
    return True


def leg_cache_only_shim_active():
    """Inside one context, the registry read is the cache-only face."""
    md, _mc = _core_catalog_modules()
    if md is None:
        print("SKIP: cache-only shim leg — agent.models_dev not importable on this host")
        return True
    door = _load_door()
    orig = md.fetch_models_dev
    seen = []

    def recorder(force_refresh=False, *, allow_network=True):
        seen.append(allow_network)
        return {"models": {}}

    md.fetch_models_dev = recorder
    try:
        with door._catalogs_cache_only() as active:
            shim_installed = md.fetch_models_dev is not recorder
            md.fetch_models_dev(False)
        restored = md.fetch_models_dev is recorder
    finally:
        md.fetch_models_dev = orig
    if active is not True or not shim_installed:
        print("SKIP: cache-only shim leg — no patch surface on this host "
              f"(yielded {active!r}, shim_installed={shim_installed})")
        return True
    if not seen or seen[0] is not False or not restored:
        print(f"FAIL: cache-only shim leg — recorded allow_network={seen!r} "
              f"restored={restored} (want allow_network=False recorded once)")
        return False
    print("PASS: cache-only shim leg — inside the context fetch_models_dev(False) "
          "lands with allow_network=False and the context yields True")
    return True


def load_lint():
    """Return (module, None), or (None, reason) when the core here has no lint.

    Discovery mirrors tests/test_upstream_hook_contract.py: locate the
    installed ``hermes_cli`` WITHOUT importing anything heavy, check the lint
    module's file exists (= core >= v0.22.0), and only then import it. File
    absent is the documented SKIP case; a present-but-unimportable lint is
    drift and goes RED, never silently green.
    """
    try:
        spec = importlib.util.find_spec("hermes_cli")
    except (ImportError, ValueError, ModuleNotFoundError):
        spec = None
    if spec is None or not spec.submodule_search_locations:
        return None, "hermes_cli is not importable in this environment"
    for loc in spec.submodule_search_locations:
        if (Path(loc) / "plugin_validate_private_imports.py").is_file():
            mod = importlib.import_module("hermes_cli.plugin_validate_private_imports")
            if not hasattr(mod, "private_import_findings"):
                raise RuntimeError(
                    f"{loc}/plugin_validate_private_imports.py exists but has no "
                    "private_import_findings — upstream moved the lint; update this probe"
                )
            return mod, None
    return None, "installed core predates the private-import lint (< v0.22.0; the requires_hermes floor v2026.9.21 is such a core)"


def main():
    # Shim legs first: they pin the repair4/catalog-race cure in __init__.py.
    legs_ok = leg_cache_only_race()
    legs_ok = leg_cache_only_shim_active() and legs_ok
    if not legs_ok:
        print("FAIL: _catalogs_cache_only legs red (see the FAIL lines above)")
        sys.exit(1)

    lint, skip_reason = load_lint()
    if lint is None:
        print(f"SKIP-reason: {skip_reason}; private-import contract check deferred "
              "(suite-runs-without-lint case)")
        sys.exit(0)

    findings = lint.private_import_findings(REPO_ROOT)
    if not findings:
        # Vacuity guard (audit #112): this repo is known to import private
        # core modules; zero findings means the probe harness broke, not
        # that every coupling vanished.
        print(f"FAIL: private_import_findings({REPO_ROOT}) returned nothing — "
              "empty discovery is a failure, not an absence of findings")
        sys.exit(1)

    reported = set()
    first_line = {}
    for text in findings:
        m = FINDING_RE.match(text)
        if m is None:
            print(f"FAIL: unparseable lint finding {text!r} — upstream changed "
                  "the output format; update this probe")
            sys.exit(1)
        key = (m.group("file"), m.group("target"))
        reported.add(key)
        first_line.setdefault(key, int(m.group("line")))

    bad = False
    for key in sorted(reported - set(ALLOW_LIST)):
        print(f"FAIL: new private core import {key[0]}:{first_line[key]} {key[1]} — "
              "use a public surface, or add a reasoned row to ALLOW_LIST "
              "(AGENTS.md 4c rule 7)")
        bad = True
    for key in sorted(set(ALLOW_LIST) - reported):
        print(f"FAIL: allow-listed row {key[0]} {key[1]} is no longer reported by "
              "the lint — the import is gone, delete this row")
        bad = True
    if bad:
        print(f"FAIL: private-import allow-list drifted ({len(reported)} reported, "
              f"{len(ALLOW_LIST)} allow-listed)")
        sys.exit(1)

    for key in sorted(ALLOW_LIST):
        print(f"PASS: {key[0]} -> {key[1]} allow-listed: {ALLOW_LIST[key]}")
    print(f"PASS: {len(reported)} reported private import(s) match "
          f"{len(ALLOW_LIST)} allow-listed row(s) exactly")
    sys.exit(0)


if __name__ == "__main__":
    main()
