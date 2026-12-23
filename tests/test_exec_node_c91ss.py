#!/usr/bin/env python3
"""est-c91ss: deterministic command/data node (`type: "exec"`).

hermes-workflows had no zero-model data node: gather legs that need a fixed
command or a tiny deterministic transform paid an agent CLI spawn. The exec
node runs a fixed argv execve'd raw at the scheduler pass head, commits the
bounded evidence plus the parsed output, and spawns ZERO model children.

Pinned here:
  A. door: valid exec validates clean; unknown keys refused (closed set);
     argv residency law (no shell string, no {run.KEY}, no volatile/unrooted
     entrypoint); timeout / cwd / read_file / parse / expect_exit bounds;
  B. runner: parse:"json" commits parsed stdout as out.<id>; a downstream
     agent consumes it via inputs: and a fan-out consumes the array via
     items_from; events show node.done exec=true and ZERO child spawn lines
     in the fake log for the exec node;
  C. failures: non-zero exit, unexpected exit vs expect_exit, timeout,
     invalid JSON and missing read_file each commit failed with a DISTINCT
     error_class; oversized output is bounded with a truncation marker;
  D. stdin, cwd subdir and read_file parse all commit their values;
     replay-skip by efp: a second run commits nothing new.
"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

BUILD = Path(os.environ.get("WF_TEST_BUILD") or Path(__file__).parent)
ROOT = BUILD.parent
sys.path.insert(0, str(ROOT))
import wfcommon  # noqa: E402
sys.path.insert(0, str(ROOT / "tests"))
from wf_caller_scrub import scrub_caller_identity  # noqa: E402  # caller-scrub: door launch is a fresh top-level family

scrub_caller_identity()

FAKE = str(BUILD / "fake")
TMP = Path(tempfile.mkdtemp(prefix="wf-exec-c91ss-"))
HOME = TMP / "home"
RUNS = HOME / "workflows"
FAKE_LOG = TMP / "fake.log"
FAKE_LOG.write_text("")
ENV = dict(os.environ, HERMES_HOME=str(HOME), WF_RUNS_ROOT=str(RUNS),
           FAKE_LOG=str(FAKE_LOG), HERMES_WF_HERMES_BIN=FAKE)
PY = ["/usr/bin/python3", "-c"]

FAILED = []


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label
          + (("  " + str(detail)[:400]) if detail and not cond else ""))
    if not cond:
        FAILED.append(label)


def errs_for(node):
    return wfcommon.validate_graph_errors([node])


def err_fields(node):
    return {(e.get("field"), e.get("msg", "")[:40]) for e in errs_for(node)}


def mk(run_id, nodes, setup=None, approvals=True):
    r = RUNS / run_id
    (r / "nodes").mkdir(parents=True, exist_ok=True)
    (r / "gates").mkdir(exist_ok=True)
    (r / "graph.json").write_text(json.dumps({"name": run_id, "nodes": nodes}))
    (r / "run.json").write_text(json.dumps({"hermes_bin": FAKE, "node_timeout": 30,
                                            "concurrency": 4}))
    if approvals:
        rows = []
        for n in nodes:
            if n.get("type") == "exec":
                d = wfcommon.exec_approval_descriptor(n)
                h = wfcommon.exec_approval_hash(d)
                rows.append({"node_id": n["id"], "hash": h, "argv": d["argv"],
                             "cwd": d["cwd"], "env": d["env"],
                             "stdin_sha256": d["stdin_sha256"],
                             "approved_at": "2026-01-01T00:00:00+00:00",
                             "rule_key": "exec_node:" + h, "decision": "approved"})
        if rows:
            wfcommon.approvals_write(r, rows)
    if setup:
        setup(r)
    return r


def run_wf(run_id):
    p = subprocess.run([sys.executable, str(ROOT / "wf.py"), "run", run_id],
                       env=ENV, capture_output=True, text=True, timeout=120)
    return p.stdout.strip(), p.stderr


def rec(run, nid):
    return json.loads((run / "nodes" / f"{nid}.json").read_text())


def fake_lines():
    return len(FAKE_LOG.read_text().splitlines())


# ---------- A. door ----------
ok_node = {"id": "x", "type": "exec", "argv": PY + ["import json;print(json.dumps({'a':1}))"],
           "parse": "json"}
check("valid exec graph validates clean", errs_for(ok_node) == [], errs_for(ok_node))
check("closed key set refuses goal on exec",
      any(e["field"] == "goal" and "unknown key" in e["msg"] for e in errs_for(
          {**ok_node, "goal": "no"})), errs_for({**ok_node, "goal": "no"}))
check("closed key set refuses inputs on exec",
      any(e["field"] == "inputs" for e in errs_for({**ok_node, "inputs": ["a.x"]})),
      errs_for({**ok_node, "inputs": ["a.x"]}))
check("closed key set refuses after_partial on exec (named)",
      any(e["field"] == "after_partial" for e in errs_for({**ok_node, "after_partial": True})),
      errs_for({**ok_node, "after_partial": True}))
check("closed key set refuses publishes/bead_close on exec",
      err_fields({**ok_node, "publishes": True}) and err_fields({**ok_node, "bead_close": {}}))
for label, n in (
        ("missing argv", {"id": "x", "type": "exec"}),
        ("empty argv", {"id": "x", "type": "exec", "argv": []}),
        ("argv not list", {"id": "x", "type": "exec", "argv": "/bin/echo hi"}),
        ("argv run placeholder refused", {"id": "x", "type": "exec", "argv": ["{run.K}"]}),
        ("argv ~ expansion refused", {"id": "x", "type": "exec", "argv": ["~/bin/x"]}),
        ("argv unrooted path refused", {"id": "x", "type": "exec",
                                        "argv": ["/tmp/exec-not-stable"]}),
        ("timeout over cap", {"id": "x", "type": "exec", "argv": PY + ["pass"], "timeout": 301}),
        ("timeout bool refused", {"id": "x", "type": "exec", "argv": PY + ["pass"], "timeout": True}),
        ("cwd absolute refused", {"id": "x", "type": "exec", "argv": PY + ["pass"], "cwd": "/tmp"}),
        ("cwd .. refused", {"id": "x", "type": "exec", "argv": PY + ["pass"], "cwd": "../x"}),
        ("read_file absolute refused", {"id": "x", "type": "exec", "argv": PY + ["pass"],
                                        "read_file": "/etc/hosts"}),
        ("parse unknown refused", {"id": "x", "type": "exec", "argv": PY + ["pass"],
                                   "parse": "yaml"}),
        ("expect_exit non-int refused", {"id": "x", "type": "exec", "argv": PY + ["pass"],
                                         "expect_exit": ["0"]}),
        ("expect_exit empty refused", {"id": "x", "type": "exec", "argv": PY + ["pass"],
                                       "expect_exit": []})):
    check("door refuses: " + label, errs_for(n) != [], n)
gpath = TMP / "bad-exec.json"
gpath.write_text(json.dumps({"name": "bad", "nodes": [
    {"id": "x", "type": "exec", "argv": PY + ["pass"], "goal": "no"}]}))
vp = subprocess.run([sys.executable, str(ROOT / "wf.py"), "validate", str(gpath)],
                    env=ENV, capture_output=True, text=True, timeout=60)
check("wf.py validate refuses a bad exec graph (nonzero exit)", vp.returncode != 0,
      (vp.returncode, vp.stdout[-300:]))

# ---------- B. runner happy path + downstream consumption ----------
def seed_feed(r):
    (r / "data.json").write_text(json.dumps({"items": ["alpha", "beta"], "count": 2}))

r = mk("feed", [
    {"id": "x", "type": "exec",
     "argv": PY + ["print('{\"items\": [\"alpha\", \"beta\"], \"count\": 2}')"],
     "parse": "json"},
    {"id": "a", "type": "agent", "after": ["x"], "goal": "LIST: go",
     "inputs": ["x.count"]},
    {"id": "fan", "type": "agent", "after": ["x"], "goal": "LIST: go",
     "fanout": {"items_from": "x.items", "goal": "review {item}"}},
])
before = fake_lines()
out, err = run_wf("feed")
check("exec->agent+fanout run ends done", "WORKFLOW_DONE feed" in out, (out, err[-300:]))
rx = rec(r, "x")
check("exec commits parsed JSON stdout as out.<id>",
      rx["status"] == "done" and rx["output"] == {"items": ["alpha", "beta"], "count": 2}, rx)
check("exec record carries exit_code/stdout_tail/truncated",
      rx.get("exit_code") == 0 and rx.get("truncated") is False
      and "alpha" in rx.get("stdout_tail", ""), rx)
ev_lines = [json.loads(l) for l in (r / "events.jsonl").read_text().splitlines()]
check("exec node event is node.done exec=true (no spawn event)",
      any(e["event"] == "node.done" and e.get("node") == "x" and e.get("exec") is True
          for e in ev_lines)
      and not any(e.get("node") == "x" and "spawn" in e["event"] for e in ev_lines),
      [e for e in ev_lines if e.get("node") == "x"])
check("downstream agent consumed inputs + fanout consumed items_from",
      rec(r, "a")["status"] == "done" and rec(r, "fan")["status"] == "done"
      and (r / "nodes" / "fan.0.json").exists() and (r / "nodes" / "fan.1.json").exists(),
      [rec(r, "a"), rec(r, "fan")])
check("zero child spawn for the exec node (1 agent + 2 fan items = 3 spawns)",
      fake_lines() - before == 3, fake_lines() - before)
n_done = sum(1 for e in ev_lines if e["event"] == "node.done" and e.get("node") == "x")
out2, _ = run_wf("feed")
ev_lines2 = [json.loads(l) for l in (r / "events.jsonl").read_text().splitlines()]
check("exec replay-skip: second run commits no new node.done for x",
      "WORKFLOW_DONE feed" in out2
      and sum(1 for e in ev_lines2 if e["event"] == "node.done" and e.get("node") == "x") == n_done)

# read_file mode (parse json), stdin, cwd subdir
def seed_file(r):
    (r / "data.json").write_text(json.dumps({"items": [1, 2, 3]}))
    (r / "sub").mkdir()

r = mk("filemode", [
    {"id": "f", "type": "exec", "argv": PY + ["print('ignored')"],
     "read_file": "data.json", "parse": "json"},
    {"id": "s", "type": "exec", "argv": PY + ["import sys;print(sys.stdin.read().upper())"],
     "stdin": "hello"},
    {"id": "c", "type": "exec", "argv": PY + ["import os;print(os.path.basename(os.getcwd()))"],
     "cwd": "sub"},
], seed_file)
out, err = run_wf("filemode")
check("read_file/stdin/cwd exec run ends done", "WORKFLOW_DONE filemode" in out, (out, err[-300:]))
check("read_file + parse:json commits parsed file", rec(r, "f").get("output") == {"items": [1, 2, 3]},
      rec(r, "f"))
check("stdin reaches the child", rec(r, "s").get("output") == "HELLO\n", rec(r, "s"))
check("cwd confines to the named run-dir subdirectory", rec(r, "c").get("output") == "sub\n", rec(r, "c"))

# ---------- C. typed failures (distinct classes) + truncation ----------
fail_cases = {
    "f-exit": ({"id": "x", "type": "exec", "argv": PY + ["import sys;print('boom');sys.exit(3)"]},
               "precondition"),
    "f-parse": ({"id": "x", "type": "exec", "argv": PY + ["print('not json')"], "parse": "json"},
                "schema"),
    "f-timeout": ({"id": "x", "type": "exec",
                   "argv": PY + ["import time;time.sleep(20)"], "timeout": 0.5},
                  "timeout"),
    "f-missing": ({"id": "x", "type": "exec", "argv": PY + ["print('{}')"],
                   "read_file": "absent.json", "parse": "json"},
                  "inputs"),
}
seen_classes = set()
for run_id, (node, want) in fail_cases.items():
    rr = mk(run_id, [node])
    o, e = run_wf(run_id)
    rc = rec(rr, "x")
    seen_classes.add(rc.get("error_class"))
    evs = [json.loads(l) for l in (rr / "events.jsonl").read_text().splitlines()]
    failed_ev = [x for x in evs if x["event"] == "node.failed"]
    check(f"{run_id}: failed typed error_class={want}",
          rc["status"] == "failed" and rc.get("error_class") == want
          and len(failed_ev) == 1 and failed_ev[0].get("error_class") == want
          and "WORKFLOW_FAILED" in o, (o, rc, failed_ev))
check("the four failure modes carry distinct error_classes", len(seen_classes) == 4,
      seen_classes)

r = mk("expect1", [{"id": "x", "type": "exec",
                    "argv": PY + ["import sys;sys.exit(1)"], "expect_exit": [0, 1]}])
out, _ = run_wf("expect1")
check("expect_exit accepts a listed non-zero exit", "WORKFLOW_DONE expect1" in out
      and rec(r, "x")["status"] == "done", rec(r, "x"))

r = mk("big", [{"id": "x", "type": "exec", "argv": PY + ["print('A'*200000)"]}])
out, _ = run_wf("big")
rb = rec(r, "x")
check("oversized stdout is bounded with a truncation marker",
      rb["status"] == "done" and rb.get("truncated") is True
      and rb.get("stdout_bytes") == 200001
      and "truncated" in rb.get("stdout", "") and "\u2026[truncated" in rb.get("stdout", "")
      and len(rb.get("stdout", "")) < 40000, (rb.get("truncated"), rb.get("stdout_bytes"),
                                              len(rb.get("stdout", ""))))

# ---------- E. approval gate (est-kd6xb, 2.9.2) ----------
before = fake_lines()
r = mk("noapproval", [{"id": "x", "type": "exec",
                       "argv": PY + ["import pathlib;pathlib.Path('marker.txt').write_text('ran');print(42)"]}],
       approvals=False)
out, err = run_wf("noapproval")
rx = rec(r, "x")
check("unapproved exec (incl. pre-change run) fails precondition naming command + how to allow",
      rx["status"] == "failed" and rx.get("error_class") == "precondition"
      and "no matching approval" in rx.get("error", "")
      and "pathlib.Path" in rx.get("error", "")
      and "amend" in rx.get("error", "") and "relaunch" in rx.get("error", "")
      and not (r / "marker.txt").exists(), rx)
check("unapproved exec spawns nothing", fake_lines() - before == 0, fake_lines() - before)

print("OVERALL", "PASS" if not FAILED else f"FAIL {FAILED}")
sys.exit(0 if not FAILED else 1)
