#!/usr/bin/env python3
"""est-aice1: a lock loser touches nothing; an accepted graph boots in any profile.

Two regressions from the 2026-12-25 gateway restart (two runners for one run,
one started by another profile's watchdog):

  A  wf.py main() validated the graph and wrote runner_exit.json / run.failed
     BEFORE it held runner.lock. A second runner losing the flock reported a
     healthy run as "crashed: graph invalid". Now a lock loser ends quietly
     with WORKFLOW_BUSY, writes nothing in the run folder and sends no notice,
     while the lock holder with a really broken graph still reports it.
  B  wfcommon.stable_argv_roots() read the starter process's HERMES_HOME. The
     run records its accepting home in run.json launch_root; boot validation
     uses that home, so the door-accepted graph boots under every profile of
     the same seat. The check stays at door strength: a graph.json edited on
     disk after acceptance to point at another profile's script is still
     refused at boot.
  C  Two runners started at the same moment from two homes: one holder, one
     quiet WORKFLOW_BUSY loser, no graph-invalid / run.failed from either.

Run: WF_RUNS_ROOT=$(mktemp -d) /opt/hermes/.venv/bin/python tests/test_runner_lock_home_aice1.py
"""
import fcntl
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("WF_TEST_BUILD") or HERE.parent).resolve()
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

failures = 0


def check(label, ok, detail=""):
    global failures
    print(("PASS " if ok else "FAIL ") + label
          + ("" if ok else "  ::  " + str(detail)[:700]))
    failures += 0 if ok else 1


def jload(p):
    try:
        return json.loads(Path(p).read_text())
    except Exception:
        return {}


def snap(r):
    out = {}
    for p in sorted(Path(r).rglob("*")):
        rel = str(p.relative_to(r))
        st = p.stat()
        if p.is_dir():
            out[rel] = ("dir",)
        else:
            out[rel] = (st.st_size, st.st_mtime_ns,
                        hashlib.sha256(p.read_bytes()).hexdigest())
    return out


TMP = Path(tempfile.mkdtemp(prefix="wf-aice1-"))
upstream_env = {k: v for k, v in os.environ.items() if not k.startswith(("HERMES_", "WF_"))}
upstream_env.update(HOME=str(TMP / "home"), WORKFLOW_CHILD_MANAGED="0",
                    WORKFLOW_SPAWN_SPACING_S="0", WORKFLOW_MAX_SEATS="0",
                    WF_PARK_WATCHDOG="off")
(TMP / "home").mkdir(parents=True, exist_ok=True)

seat = TMP / "seat"
root = seat
runs = root / "workflows"
(root / "scripts").mkdir(parents=True)
for prof in ("alpha", "beta", "gamma"):
    (root / "profiles" / prof / "scripts").mkdir(parents=True)
probe = root / "scripts" / "aice1-probe.sh"
probe.write_text("#!/bin/sh\nexit 0\n")
probe.chmod(0o755)
tamper = root / "profiles" / "beta" / "scripts" / "aice1-tamper.sh"
tamper.write_text("#!/bin/sh\nexit 0\n")
tamper.chmod(0o755)
probe_hold = root / "scripts" / "aice1-hold.sh"
probe_hold.write_text("#!/bin/sh\nexit 1\n")
probe_hold.chmod(0o755)
runs.mkdir(parents=True)
FAKE = str(ROOT / "tests" / "fake")


def env_for(home, sink_port=None):
    e = dict(upstream_env)
    e.update(HERMES_HOME=str(home), WF_RUNS_ROOT=str(runs),
             HERMES_WF_HERMES_BIN=FAKE)
    if sink_port is not None:
        e["WF_WAKE_SINK_PORT"] = str(sink_port)
    return e


def mkrun(rid, graph, owner=None):
    r = runs / rid
    (r / "nodes").mkdir(parents=True)
    (r / "gates").mkdir()
    (r / "graph.json").write_text(json.dumps(graph))
    meta = {"name": graph.get("name", rid), "hermes_bin": FAKE,
            "concurrency": 1, "node_timeout": 30,
            "launch_root": str(runs)}
    if owner is not None:
        meta["owner"] = owner
    (r / "run.json").write_text(json.dumps(meta))
    return r


posts = []


class _Sink(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
        posts.append(body)
        self.send_response(202)
        self.end_headers()
        self.wfile.write(b"{}")

    def log_message(self, *args):
        pass


srv = ThreadingHTTPServer(("127.0.0.1", 0), _Sink)
threading.Thread(target=srv.serve_forever, daemon=True).start()

try:
    # ---------- A: lock loser writes nothing / holder still reports broken ----------
    bad_graph = {"name": "aice1-bad", "nodes": [{"id": "a", "type": "agent"}]}
    r_lose = mkrun("aice1-lock-loser", bad_graph,
                   owner={"session_id": "aice1-owner", "platform": "test"})
    lk = os.open(r_lose / "runner.lock", os.O_CREAT | os.O_RDWR, 0o644)
    fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
    before = snap(r_lose)
    posts_before = len(posts)
    try:
        p = subprocess.run(
            [sys.executable, str(ROOT / "wf.py"), "run", r_lose.name],
            env=env_for(root, sink_port=srv.server_port),
            capture_output=True, text=True, timeout=60)
    finally:
        fcntl.flock(lk, fcntl.LOCK_UN)
        os.close(lk)
    out = (p.stdout or "") + (p.stderr or "")
    check("A lock loser exits 0 with the known WORKFLOW_BUSY line",
          p.returncode == 0 and "WORKFLOW_BUSY" in out, (p.returncode, out[-400:]))
    check("A lock loser neither validates nor notifies",
          "WORKFLOW_FAILED" not in out and "graph invalid" not in out
          and "WORKFLOW_NOTICE" not in out, out[-500:])
    check("A lock loser sends no notice to the owner wake sink",
          len(posts) == posts_before, posts[posts_before:])
    check("A lock loser changes nothing in the run folder (no runner_exit.json)",
          snap(r_lose) == before, sorted(set(snap(r_lose)) ^ set(before)))

    r_win = mkrun("aice1-lock-winner", bad_graph, owner={})
    p = subprocess.run(
        [sys.executable, str(ROOT / "wf.py"), "run", r_win.name],
        env=env_for(root), capture_output=True, text=True, timeout=60)
    out = (p.stdout or "") + (p.stderr or "")
    rec = jload(r_win / "runner_exit.json")
    check("A lock holder with a really broken graph still reports graph invalid",
          "WORKFLOW_FAILED" in out and "graph invalid" in out
          and rec.get("reason") == "crashed: graph invalid"
          and "no goal" in (rec.get("detail") or ""),
          (out[-400:], rec))

    # ---------- B: door-accepted graph boots under another profile ----------
    os.environ.update(HERMES_HOME=str(root), WF_RUNS_ROOT=str(runs),
                      WF_TEST_SCRATCH="1", HERMES_WF_HERMES_BIN=FAKE,
                      WF_OWNER_SESSION="")
    for k in ("WF_ARGV_STABLE_ROOTS", "HERMES_PROFILE", "HERMES_WF_RUN_DIR"):
        os.environ.pop(k, None)
    import wf_caller_scrub  # noqa: E402  caller-scrub: fresh top-level test family
    wf_caller_scrub.scrub_caller_identity()
    spec = importlib.util.spec_from_file_location("aice1_door", ROOT / "__init__.py")
    door = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(door)
    import wf_test_isolation  # noqa: E402
    wf_test_isolation.install(door)
    door._spawn_runner = lambda r: None

    def accept(name, script):
        g = {"name": name, "nodes": [
            {"id": "probe", "type": "gate",
             "wait": {"until_argv": [str(script)], "every_s": 0.1, "timeout_s": 15}}]}
        out = door.act_run({"graph": g, "name": name})
        assert out.get("run_id"), out
        return out["run_id"], g

    rid, graph = accept("aice1-accepted", probe)
    meta = jload(runs / rid / "run.json")
    check("B setup: door recorded the runs root as launch_root",
          meta.get("launch_root") == str(runs), meta)
    p = subprocess.run(
        [sys.executable, str(ROOT / "wf.py"), "run", rid],
        env=env_for(root / "profiles" / "beta"),
        capture_output=True, text=True, timeout=60)
    out = (p.stdout or "") + (p.stderr or "")
    rec = jload(runs / rid / "runner_exit.json")
    events = [json.loads(x) for x in (runs / rid / "events.jsonl").read_text().splitlines()
              if x.strip()] if (runs / rid / "events.jsonl").exists() else []
    check("B door-accepted graph boots under another profile (no graph invalid)",
          "graph invalid" not in out and "WORKFLOW_FAILED" not in out
          and rec.get("reason") == "done"
          and any(e.get("event") == "gate.released" for e in events),
          (out[-500:], rec, [e.get("event") for e in events]))

    rid2, graph2 = accept("aice1-tampered", probe)
    tampered = {"name": "aice1-tampered", "nodes": [
        {"id": "probe", "type": "gate",
         "wait": {"until_argv": [str(tamper)], "every_s": 0.1, "timeout_s": 15}}]}
    (runs / rid2 / "graph.json").write_text(json.dumps(tampered))
    p = subprocess.run(
        [sys.executable, str(ROOT / "wf.py"), "run", rid2],
        env=env_for(root / "profiles" / "beta"),
        capture_output=True, text=True, timeout=60)
    out = (p.stdout or "") + (p.stderr or "")
    rec2 = jload(runs / rid2 / "runner_exit.json")
    check("B graph edited after acceptance to another profile's script is refused",
          "WORKFLOW_FAILED" in out and "graph invalid" in out
          and rec2.get("reason") == "crashed: graph invalid",
          (out[-500:], rec2))

    # ---------- C: two runners at the same moment from two homes ----------
    # The failing, slow check gate keeps the winner alive across the loser's
    # boot AND carries a script from the accepting home, so the profile-home
    # runner would fail boot validation pre-fix while the winner still lives.
    hold_graph = {"name": "aice1-race", "nodes": [
        {"id": "probe", "type": "gate",
         "wait": {"until_argv": [str(probe_hold)], "every_s": 0.2, "timeout_s": 20}}]}
    r_race = mkrun("aice1-race", hold_graph, owner={})
    l1, l2 = TMP / "race-root.log", TMP / "race-beta.log"
    with open(l1, "w") as f1, open(l2, "w") as f2:
        p1 = subprocess.Popen([sys.executable, str(ROOT / "wf.py"), "run", r_race.name],
                              env=env_for(root), stdout=f1, stderr=subprocess.STDOUT)
        p2 = subprocess.Popen([sys.executable, str(ROOT / "wf.py"), "run", r_race.name],
                              env=env_for(root / "profiles" / "beta"),
                              stdout=f2, stderr=subprocess.STDOUT)
        deadline = time.time() + 30
        while time.time() < deadline:
            t1, t2 = l1.read_text(), l2.read_text()
            if ((r_race / "wf.pid").exists() or (r_race / "runner.lease").exists()) \
                    and ("WORKFLOW_BUSY" in t1 or "WORKFLOW_BUSY" in t2):
                break
            time.sleep(0.1)
        # The losing runner prints WORKFLOW_BUSY and then exits; give that exit
        # a bounded window so the alive count is not read mid-teardown.
        exit_deadline = time.time() + 5
        while time.time() < exit_deadline:
            if sum(1 for p in (p1, p2) if p.poll() is None) <= 1:
                break
            time.sleep(0.05)
        t1, t2 = l1.read_text(), l2.read_text()
        alive = [p for p in (p1, p2) if p.poll() is None]
        check("C two homes race: exactly one WORKFLOW_BUSY loser",
              (t1 + t2).count("WORKFLOW_BUSY") == 1, (t1[-300:], t2[-300:]))
        check("C two homes race: healthy holder alive, loser exited quietly",
              len(alive) == 1 and sorted(p.returncode for p in (p1, p2)
                                         if p.poll() is not None) == [0],
              ([(p.pid, p.poll()) for p in (p1, p2)],))
        check("C two homes race: neither reports graph invalid or run.failed",
              "graph invalid" not in (t1 + t2) and "WORKFLOW_FAILED" not in (t1 + t2),
              (t1[-500:], t2[-500:]))
        recr = jload(r_race / "runner_exit.json")
        check("C two homes race: no crashed verdict written for the healthy run",
              not str(recr.get("reason", "")).startswith("crashed:"), recr)
        # Stop the surviving runner cooperatively (its stop boundary kills the
        # SLEEP child) so the cleanup leaves no process behind.
        try:
            (r_race / "stop.request").write_text("1")
        except OSError:
            pass
        for p in (p1, p2):
            if p.poll() is None:
                try:
                    p.wait(timeout=12)
                except subprocess.TimeoutExpired:
                    p.terminate()
        for p in (p1, p2):
            if p.poll() is None:
                try:
                    p.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    p.kill()
                    p.wait(timeout=3)
finally:
    srv.shutdown()
    shutil.rmtree(TMP, ignore_errors=True)

print(f"{'FAILED' if failures else 'OK'}: {failures} failure(s)")
sys.exit(1 if failures else 0)
