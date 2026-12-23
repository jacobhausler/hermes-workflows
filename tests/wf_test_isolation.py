"""#71 (r5): the in-process door-writer isolation mechanism — a resolver-level pin.

`WF_RUNS_ROOT` alone is NOT a sandbox. The resolver's precedence (#42 — owner design
for real users, deliberately UNCHANGED here) is:

    settings.runs_root  >  WF_RUNS_ROOT env  >  <hermes_home>/workflows

`WF_RUNS_ROOT` outranks only the home-derived DEFAULT — it does NOT outrank an
owner-configured `plugins.entries.hermes-workflows.settings.runs_root`. A lane
process carries core's context-local home override (`set_hermes_home_override`,
invisible to `os.environ`), so a ctx-less door raw-reads the ESTATE profile's
config.yaml; when that file carries the owner setting, every write goes THROUGH
the env pin into the owner's real library — and the test still prints ALL PASS.

A writer is sandboxed only when BOTH doors resolve to the same scratch root:

  * `WF_RUNS_ROOT` — the env pin (already in every writer test);
  * the plugin's `settings.runs_root` — neutralised here at the RESOLVER, not the
    ctx. The door publishes its owner-settings reader (`_owner_setting_read`) into
    wfcommon via `set_owner_setting_reader`; install() wraps THAT function,
    intercepting ONLY the `runs_root` lookup: it answers the CURRENT
    `os.environ["WF_RUNS_ROOT"]` lazily at call time (so the two pins can never
    drift), and when the env pin is unset every key — `runs_root` included — rides
    through to the untouched original reader, i.e. exactly today's raw config.yaml
    fallback answer.

Why the resolver and not `door._CTX`: the door guards its ctx call sites on
truthiness (`if not _CTX: return NO_READER` in `_owner_setting_read`;
`_CTX.get_config("models", {}) if _CTX else {}` in `model_tiers`). A truthy
placeholder ctx flips EVERY ctx-less site into get_config calls and leaks the
NO_READER sentinel into model code (`'object' has no attribute 'items'`). The
resolver wrap leaves `_CTX` — and every ctx-less truthiness path — byte-identical
to an untouched door, and a later `_CTX = …` reassignment still takes full effect
(the original reader reads the module global at call time). Stdlib-only.

Usage, directly after the door module is exec'd:

    import wf_test_isolation as _iso71
    _iso71.install(door)

For a door exec'd inside a SUBPROCESS source string whose env already pins
WF_RUNS_ROOT (claim/team children, tool-bridge probes), bootstrap this file by
explicit path in the child — `importlib.util.spec_from_file_location(..., ROOT /
"tests" / "wf_test_isolation.py")` — then call `install(door)` on the child's
door. The S3 audit is text-based, so a string-embedded door counts as a writer
and its pin must live inside that string.
"""
import contextlib
import os
import sys
import time
from pathlib import Path

try:  # the suite runs tests as scripts; make the repo root importable anyway
    _root = str(Path(__file__).resolve().parents[1])
    if _root not in sys.path:
        sys.path.insert(0, _root)
except Exception:
    pass


def _wrap_resolver(inner, env_key="WF_RUNS_ROOT"):
    """Wrap the door's owner-settings reader: the `runs_root` lookup answers the
    CURRENT env pin (lazy — one root, whichever door the resolver takes); every
    other key, and `runs_root` itself when the env pin is unset, rides through to
    the untouched original reader."""
    def resolver(key):
        if key == "runs_root":
            root = os.environ.get(env_key, "")
            if root:
                return root
        return inner(key)
    resolver._iso71_pinned = True
    resolver._iso71_inner = inner
    return resolver


def install(door, env_key="WF_RUNS_ROOT"):
    """Pin the door's `settings.runs_root` to whatever `WF_RUNS_ROOT` says at call
    time — call it right after the door module is exec'd. Binds the door's OWN
    `_owner_setting_read` (which reads the door's `_CTX` at call time, so a later
    `door._CTX = …` still takes full effect) and publishes the wrapper through the
    same `set_owner_setting_reader` path the door itself uses at exec — the same
    last-writer-wins process policy an untouched exec has. The door's truthiness
    call sites and the ctx-less raw fallback stay byte-identical.
    Require a pin and verify it through the door's resolver before returning.
    Re-installing the same door rechecks the root without publishing again."""
    common = getattr(door, "_common", None)
    if common is None or getattr(common, "NO_READER", None) is None:
        raise AttributeError("door exposes no _common.NO_READER — wrong module?")
    inner = getattr(door, "_owner_setting_read", None)
    if not callable(inner):
        raise AttributeError("door exposes no _owner_setting_read — wrong module?")
    pin = os.environ.get(env_key)
    if not pin:
        raise AssertionError(f"workflow test isolation requires a non-empty {env_key}")
    expected = Path(pin).resolve()
    pinned = common._OWNER_SETTING_READER
    if not (getattr(pinned, "_iso71_pinned", False) and getattr(pinned, "_iso71_inner", None) is inner):
        pinned = _wrap_resolver(inner, env_key)
        common.set_owner_setting_reader(pinned)
    actual = door.runs_root()
    if actual != expected:
        raise AssertionError(f"workflow test isolation: door resolved {actual!s}, expected {env_key}={expected!s}")
    return pinned


class _AskedClock:
    """A module's `time` with every requested sleep written down."""
    def __init__(self, asked):
        self._asked = asked

    def sleep(self, seconds):
        self._asked.append(seconds)
        time.sleep(seconds)

    def __getattr__(self, name):
        return getattr(time, name)


@contextlib.contextmanager
def asked_sleep(module):
    """Yield the list of sleeps `module` asks for while the block runs.

    A test that times a call from outside also bills the machine: on a loaded
    core a prompt reply reads as a slow one. The seconds the code ASKED to sleep
    are its own decision and do not depend on the load."""
    asked, real = [], module.time
    module.time = _AskedClock(asked)
    try:
        yield asked
    finally:
        module.time = real


def runs_still_busy(door, timeout=120.0):
    """Wait until every run under the pinned root has its exit receipt and no
    live runner; return the names that never got there (empty = all left).

    `stop` answers before the runner is gone. A sandbox removed in between is
    removed under a process that still writes its last records."""
    deadline = time.monotonic() + timeout
    while True:
        busy = sorted(g.parent.name for g in door.runs_root().glob("*/graph.json")
                      if not (g.parent / "runner_exit.json").exists()
                      or door._common.runner_alive(g.parent))
        if not busy or time.monotonic() >= deadline:
            return busy
        time.sleep(0.05)
