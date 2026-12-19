#!/usr/bin/env python3
"""est-orcj9.43 — the watchdog tick must ARM inside the host's plugin namespace.

The gateway's plugin loader imports a directory plugin by path under
``hermes_plugins.<slug>`` and never puts the plugin dir on ``sys.path``
(hermes_cli/plugins_loader.py). The door hands its path-bound wfcommon to the
watchdog (``runner_watchdog.bind``) because no bare ``import wfcommon`` can
resolve there. cron_bridge's sibling lookups were bare imports, so
``ensure_tick`` raised ModuleNotFoundError inside a real gateway, the launch's
arm swallowed it, and the hermes-workflows-tick cron job was never created —
a runner killed by a gateway/container SIGTERM wave is then never respawned
(est-6226's "runners never auto-resume" half; the live cron store carries no
tick job while runs are in flight).

Law pinned here: composed the way the gateway composes it — cwd outside the
plugin dir, no plugin dir on sys.path, no top-level ``wfcommon`` importable,
common bound through ``runner_watchdog.bind`` — the tick arms, bakes its shim,
and the schedule resolves through wfcommon. Standalone, stdlib-only:

    python3 tests/test_tick_arm_host_namespace_orcj9_43.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent

CHECKS = 0
FAILS = []


def check(label, cond, detail=""):
    global CHECKS
    CHECKS += 1
    print(("PASS " if cond else "FAIL ") + label + ("" if cond else f" :: {str(detail)[:600]}"))
    if not cond:
        FAILS.append(label)


CHILD = r'''
import importlib.util, json, os, sys
from pathlib import Path

plugin = Path(os.environ["HW_TEST_PLUGIN"])
landing = sys.path[0] or os.getcwd()
assert Path(landing).resolve() != plugin.resolve(), landing


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class FakeJobs:
    def __init__(self):
        self.jobs = []
        self.calls = 0
    def create_job(self, **kw):
        self.calls += 1
        job = dict(kw); job["id"] = "fake%02d" % self.calls
        self.jobs.append(job); return job
    def list_jobs(self, include_disabled=False):
        return [dict(j) for j in self.jobs]
    def remove_job(self, job_id):
        before = len(self.jobs)
        self.jobs = [j for j in self.jobs if j.get("id") != job_id]
        return len(self.jobs) < before


out = {"wfcommon_importable": importlib.util.find_spec("wfcommon") is not None}
# The door's preamble: wfcommon bound by path, never imported by name.
common = load("_hermes_workflows_wfcommon", plugin / "wfcommon.py")
wd = load("_hermes_workflows_runner_watchdog", plugin / "runner_watchdog.py")
wd.bind(common)
fake = FakeJobs()
wd._BRIDGE._jobs = lambda: fake
try:
    out["arm"] = wd.ensure_tick()
    out["calls"] = fake.calls
    out["jobs"] = fake.jobs
    out["shim"] = str(fake.jobs[0]["script"]) if fake.jobs else ""
    out["shim_body"] = (Path(out["shim"]).read_text()
                        if out["shim"] and Path(out["shim"]).is_file() else "")
except Exception as exc:
    out["error"] = "%s: %s" % (type(exc).__name__, exc)
print("RESULT " + json.dumps(out))
'''


def main():
    with tempfile.TemporaryDirectory(prefix="tickarm-") as td:
        td = Path(td)
        plugin = td / "plugin"
        plugin.mkdir()
        # The host layout: the plugin dir is NOT on sys.path. A linked git
        # worktree is residency-refused, so the fixture root is a plain copy.
        for name in ("cron_bridge.py", "runner_watchdog.py", "wfcommon.py", "wake_native.py"):
            shutil.copy2(ROOT / name, plugin / name)
        (plugin / "wf.py").write_text("# fixture entrypoint\n")
        home = td / "hermes-home"
        home.mkdir()
        (home / "config.yaml").write_text("workflows:\n  tick_schedule: 'every 3m'\n")
        env = {k: v for k, v in os.environ.items()
               if k not in ("PYTHONPATH", "WF_ARGV_STABLE_ROOTS", "WF_TICK_SCHEDULE",
                            "WF_TICK_PYTHON")}
        env.update({
            "HERMES_HOME": str(home),
            "HW_TEST_PLUGIN": str(plugin),
            "WF_ARGV_STABLE_ROOTS": str(plugin),
        })
        r = subprocess.run([sys.executable, "-c", CHILD], cwd=str(td), env=env,
                           capture_output=True, text=True, timeout=300)
        line = next((ln for ln in r.stdout.splitlines() if ln.startswith("RESULT ")), "")
        out = json.loads(line[len("RESULT "):]) if line else {}
        check("A: the child process ran and reported", bool(out), (r.returncode, r.stderr[-500:]))
        check("A: precondition — a bare `import wfcommon` is impossible as the host loads the plugin",
              out.get("wfcommon_importable") is False, out)
        check("B: the watchdog tick arms through the bound common",
              isinstance(out.get("arm"), dict) and out["arm"].get("armed") is True,
              out.get("error") or out.get("arm"))
        check("B: exactly one tick job created, name-keyed singleton",
              out.get("calls") == 1 and (out.get("jobs") or [{}])[0].get("name") == "hermes-workflows-tick",
              out.get("jobs"))
        check("B: the job is no_agent with no prompt",
              (out.get("jobs") or [{}])[0].get("no_agent") is True
              and (out.get("jobs") or [{}])[0].get("prompt") is None, out.get("jobs"))
        check("C: the schedule came from workflows.tick_schedule (wfcommon's own resolver)",
              (out.get("jobs") or [{}])[0].get("schedule") == "every 3m", out.get("jobs"))
        shim = Path(out.get("shim") or "")
        scripts = (home / "scripts").resolve()
        check("D: shim baked under <HERMES_HOME>/scripts and executable",
              bool(out.get("shim")) and shim.is_file() and scripts in shim.resolve().parents
              and bool(shim.stat().st_mode & 0o111), out.get("shim"))
        check("D: shim execs the plugin's absolute wf.py",
              str(plugin / "wf.py") in (out.get("shim_body") or ""), out.get("shim_body"))

    print("ALL PASS" if not FAILS else f"FAILED: {FAILS}")
    raise SystemExit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
