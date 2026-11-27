#!/usr/bin/env python3
"""s20-label-child: the runner carries a node's display-only `display_title` to
the child session argv — creation-only, and never a second label law.

Red at baseline 647d5b0 (raw exits banked in the lane logs): the door rejected
the node key (`unknown key; allowed: [...]` with no display_title) and
run_child built the child argv without ever consulting it.

Contracts proved here (private temp HOME, a capture bin this test starts and
owns; no shared board, no live gateway, no listeners):
  A. a node with display_title spawns argv carrying
     --display-title <label> VERBATIM immediately after --create-if-missing;
  B. a node WITHOUT the key spawns byte-identical argv to the baseline shape
     (ordinary children, old cores: no new pair at all);
  C. the pair is not route state and survives the frozen-route funnel
     (strip consumes only _FROZEN_ROUTE_FLAGS pairs — the label pair rides);
  D. the door ADMITS the key (validate clean) and refuses non-string, blank
     and >100-char values naming the field (the gateway title law caps 100 —
     failing at the door names the node instead of dying at the child's create);
  E. a later attempt keys #a3 and carries the same pair — the FRESH-ONLY law
     lives at the gateway seam (the create call resolves the existing session
     and never re-stamps; proved app-side in tests/hermes_cli/
     test_gateway_chat_display_title.py), so the argv may repeat the bytes.
"""
import importlib.util
import json
import os
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location("runner_lc", ROOT / "wf.py")
wf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wf)
import wfcommon  # noqa: E402

FAILED = []


def check(ok, msg, detail=""):
    print(("PASS " if ok else "FAIL ") + msg + (("  " + str(detail)[:300]) if detail and not ok else ""))
    if not ok:
        FAILED.append(msg)


LABEL = "Review the title carrier"


def drive(node, attempt=0, model_override=None):
    """One run_child spawn through a capture bin; returns the full argv list."""
    tmp = Path(tempfile.mkdtemp(prefix="wf-label-child-"))
    home = tmp / "home"
    home.mkdir()
    run = home / "workflows" / "r1"
    (run / "nodes").mkdir(parents=True)
    (run / "gates").mkdir()
    (run / "graph.json").write_text(json.dumps({"nodes": [node]}))
    (run / "run.json").write_text(json.dumps({"name": "r1", "node_timeout": 10,
                                              "started": "2099-01-01T00:00:00+00:00"}))
    cap = tmp / "argv.ndjson"
    binp = tmp / "capture-bin"
    binp.write_text("#!/usr/bin/env python3\n"
                    "import json, os, sys\n"
                    "with open(os.environ['LC_ARGV_LOG'], 'a') as f:\n"
                    "    f.write(json.dumps(sys.argv[1:]) + chr(10))\n"
                    "print('```json' + chr(10) + '{\"result\": \"ok\"}' + chr(10) + '```')\n")
    binp.chmod(0o755)
    meta = {"_run": run, "hermes_bin": str(binp), "_spawn_n": {},
            "_procs_lock": threading.Lock(), "_procs": {},
            "_stop": threading.Event(), "node_timeout": 10}
    with open(cap, "w"):
        pass
    os.environ["LC_ARGV_LOG"] = str(cap)
    old_home = os.environ.get("HERMES_HOME")
    os.environ["HERMES_HOME"] = str(home)
    try:
        r = wf.run_child(meta, node, {node["id"]: node}, "goal", "", None,
                         attempt=attempt, skey="wf:r1:" + node["id"],
                         model_override=model_override)
    finally:
        os.environ.pop("LC_ARGV_LOG", None)
        if old_home is not None:
            os.environ["HERMES_HOME"] = old_home
    check(r.get("status") == "done", f"spawn done (node={node['id']}, attempt={attempt})", r)
    lines = cap.read_text().splitlines()
    check(len(lines) == 1, "exactly one spawn captured", lines)
    return json.loads(lines[0])


def norm(argv):
    """Replace the run-specific prompt path so shapes compare."""
    out, skip = [], False
    for a in argv:
        if skip:
            out.append("@PROMPT")
            skip = False
            continue
        if a == "--query-file":
            out.append(a)
            skip = True
            continue
        out.append(a)
    return out


def base(key="wf:r1:n1#a0"):
    return ["chat", "--query-file", "@PROMPT", "--oneshot", "-Q", "--source", "workflow",
            "--continue", key, "--create-if-missing"]


# A — the label rides verbatim right after the create shape
argv_a = norm(drive({"id": "n1", "type": "agent", "goal": "g", "display_title": LABEL}))
check(argv_a == base() + ["--display-title", LABEL],
      "A: --display-title <label> verbatim, immediately after --create-if-missing", argv_a)

# B — no key: byte-identical baseline argv (red control for ordinary children)
argv_b = norm(drive({"id": "n1", "type": "agent", "goal": "g"}))
check(argv_b == base(), "B: no display_title -> byte-identical baseline argv (no new pair)", argv_b)

# C — not route state: a frozen-route ladder pair follows and is stripped by
# the funnel (that is baseline law for -m), while the display pair rides on.
argv_c = norm(drive({"id": "n1", "type": "agent", "goal": "g", "display_title": LABEL},
                    model_override="some-model"))
check(argv_c == base() + ["--display-title", LABEL],
      "C: display pair survives the frozen-route funnel (only route pairs are consumed)",
      argv_c)

# E — a later attempt keeps the create pair (fresh-only law lives at the gateway seam)
argv_e = norm(drive({"id": "n1", "type": "agent", "goal": "g", "display_title": LABEL}, attempt=3))
check(argv_e == base("wf:r1:n1#a3") + ["--display-title", LABEL],
      "E: attempt a3 keys the create shape and still carries the label pair", argv_e)

# D — the door
check(wfcommon.validate_graph_errors([{"id": "x", "type": "agent", "goal": "g",
                                       "display_title": LABEL}]) == [],
      "D1: door admits display_title (no errors)")
for bad, why in [(42, "non-string"), ("   ", "blank"), ("t" * 101, ">100 chars")]:
    errs = wfcommon.validate_graph_errors([{"id": "x", "type": "agent", "goal": "g",
                                            "display_title": bad}])
    check(any("display_title" in (e.get("field") or "") + (e.get("msg") or "")
              and e.get("node") == "x" for e in errs),
          f"D: door refuses a {why} label naming display_title on node x", errs)

print("RESULT", "FAILED " + json.dumps(FAILED) if FAILED else "ok")
sys.exit(1 if FAILED else 0)
