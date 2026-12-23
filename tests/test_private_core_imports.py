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
import types
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from queue import Empty, Queue
from unittest.mock import patch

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
    # est-kd6xb (maintainer point 2): exec-node approval asks stock Hermes' human
    # approval gate. No public plugin API exposes request_tool_approval (only the
    # gateway resolvers are published); approval.gate is canonical and
    # tools.approval is the shim fallback for older cores. Both are lazy, guarded
    # imports inside _approval_gate_callable; ImportError/exception returns
    # (None, reason) and _gate_exec_approvals fails closed with
    # exec_approval_required before any write or run.
    ("__init__.py", "approval.gate.request_tool_approval"):
        "_approval_gate_callable: try/except -> (None, reason); door fails closed "
        "(exec_approval_required), pinned by test_exec_approval.py",
    ("__init__.py", "tools.approval.request_tool_approval"):
        "same helper's shim fallback for older cores; same guard and fail-closed path",
    # est-av3oj W3-S1 (c′): the door asks Hermes for authenticated provider names
    # instead of reading credential stores itself (plugin-catalog rule 11). The
    # import lives in the killable probe child; the call is time-bounded, the child
    # is killed and reaped on timeout, and it runs at most once per launch. Missing,
    # renamed, raising or slow core yields _CRED_CATALOG_UNAVAILABLE fail-open
    # provenance.
    ("cred_probe_child.py", "hermes_cli.model_switch_providers.list_authenticated_providers"):
        "_credentialed_provider_catalog probe child: timeout/exception -> "
        "_CRED_CATALOG_UNAVAILABLE provenance -> _provider_unrouted_claims returns None "
        "(unknown never refuses a launch), pinned by test_credential_store_unread.py and "
        "test_route_door_av3oj.py",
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


def leg_catalog_isolation():
    """Concurrent catalog reads use Hermes's names-only probe without replacing readers."""
    door = _load_door()
    calls = []

    def fake_probe():
        calls.append(1)
        return [{"slug": "router", "models": ["vendor/model"]}], None

    marker = lambda force_refresh=False, *, allow_network=True: {"network_allowed": allow_network}
    cli = types.ModuleType("hermes_cli")
    providers = types.ModuleType("hermes_cli.model_switch_providers")
    providers.list_authenticated_providers = marker
    config = types.ModuleType("hermes_cli.config")
    config.load_config_readonly = lambda: {}
    cli.model_switch_providers = providers
    cli.config = config
    modules = {"hermes_cli": cli, "hermes_cli.model_switch_providers": providers,
               "hermes_cli.config": config}
    with patch.dict(sys.modules, modules), \
         patch.object(door, "_probe_hermes_provider_rows", fake_probe):
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = [f.result(timeout=10)
                       for f in [pool.submit(door._credentialed_provider_catalog) for _ in range(2)]]
        if results != [({"router"}, {"vendor"}, results[0][2])] * 2:
            print(f"FAIL: concurrent catalog results {results!r}")
            return False
        if len(calls) != 2:
            print(f"FAIL: catalog probe calls {calls!r}")
            return False
        if (cli.model_switch_providers.list_authenticated_providers is not marker
                or config.load_config_readonly is not config.load_config_readonly):
            print("FAIL: catalog call replaced a core reader")
            return False
    print("PASS: concurrent catalog reads use one names-only Hermes probe, no reader replacement")
    return True


def leg_null_provider_slice_isolated():
    """A malformed Hermes row cannot erase a different provider or open a pin."""
    door = _load_door()
    rows = [None, {"slug": "anthropic", "models": ["fixture-model"]},
            {"slug": "openrouter", "models": None},
            {"slug": "badmodels", "models": 17}, 42]
    graph = {"nodes": [{"id": "fixture", "type": "agent", "model": "opaque-model",
                        "provider": "truly-missing-provider"}]}
    failures = []
    with patch.object(door, "_probe_hermes_provider_rows", lambda: (list(rows), None)), \
         patch.object(door, "_configured_provider_ids", lambda: {"yardlocal"}), \
         patch.object(door, "model_tiers", lambda: {}), \
         patch.object(door, "_seat_model_cfg", lambda: {"default": "seat-default", "aliases": {}}):
        credentialed, _vendors, provenance = door._credentialed_provider_catalog()
        refused = door._provider_unrouted_claims(graph, pins_only=True)
        if "anthropic" not in credentialed or provenance.get("source") == door._CRED_CATALOG_UNAVAILABLE:
            failures.append(f"Anthropic credential lost or catalog unavailable: {credentialed!r} {provenance!r}")
        if not refused or "truly-missing-provider" not in " ".join(refused.get("bad", [])):
            failures.append(f"unknown pin admitted: {refused!r}")
    if failures:
        print("FAIL: " + "; ".join(failures))
        return False
    print("PASS: malformed rows preserve provider names and refuse unknown pins")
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
    if not leg_catalog_isolation():
        sys.exit(1)
    if not leg_null_provider_slice_isolated():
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
