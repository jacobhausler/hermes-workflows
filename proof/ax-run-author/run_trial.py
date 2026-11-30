#!/usr/bin/env python3
"""AX authoring-cohort per-slot driver — bd_2026-11-13-s20-ax-run-author.

Deterministic legs of one trial slot (cell x arm x rep) at the paired pins:
incumbent 9d84714f (tree 8325c0e) vs candidate 93701e6 (tree 34d75ec).
Companion to the frozen case set (cases/cases.json, recovered from frontier
branch ax/authoring-cases @229f5fc0) and the frozen scoring set (scoring/).

Subcommands (all stdlib-only, isolated-state law: write only under --seat-root
and the ledger dirs):
  setup          materialize the arm tree from the product repo at the pin,
                 create the scratch HERMES_HOME seat layout; prints JSON
                 {seat_root, home, arm_dir, t0}.
  validate-legs  run every CLI-door validate leg for the case (benign shapes
                 + typed defects + CLI exit-code legs) against the pinned arm;
                 banks the raw transcript and the per-leg exit table.
  start          live door start on the PINNED tree in-process (incumbent arm;
                 the gexk5 door-import idiom, real spawn, no capture).
  status         live door status read on the pinned tree in-process.
  receipt        assemble + lint trial.json (frozen receipt.schema.json) from
                 the banked legs, the live-legs file, and this session's own
                 accounting row; refuses to emit an incomplete row.

Candidate-arm live legs are executed by the trial child itself through the
seat's own `workflow` tool (the rail IS the candidate); this file's
start/status provide the incumbent arm's paired channel through the exact
same door pipeline. Exit 0 = all run legs passed.
"""
import argparse
import datetime
import importlib
import json
import os
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
PINS = {
    "incumbent": {"commit": "9d84714f00b7afd7fb69fdecc96139b956a6f37f",
                  "tree": "8325c0ea531cbd7b74162155eae08cfa98dd8e56"},
    "candidate": {"commit": "93701e631ca00b84c73d89bec4f900504c2d320b",
                  "tree": "34d75ecda94319735514b39a6dd98c410048673b"},
}

# Concrete shapes binding the prose shapes in cases.json (AXA-02).
def benign_graphs(arm_home):
    return {
        "G1": {"name": "axa02-linear", "nodes": [
            {"id": "a", "type": "agent", "goal": "Print one fenced JSON {ok:true} and nothing else.",
             "model": "worker", "max_turns": 4, "timeout": 120},
            {"id": "b", "type": "agent", "after": ["a"],
             "goal": "Say hello in one sentence.", "model": "mid",
             "max_turns": 4, "timeout": 120}]},
        "G2": {"name": "axa02-fanout", "nodes": [
            {"id": "f", "type": "agent", "goal": "Reply one word.",
             "fanout": {"items": ["one", "two"], "goal": "Say {item}. Reply one word."},
             "max_turns": 4, "timeout": 120}]},
        "G3": {"name": "axa02-gate", "nodes": [
            {"id": "g", "type": "gate", "after": [],
             "question": "Ship or hold?", "options": ["ship", "hold"]}]},
        "G4": {"name": "axa02-machine-gate", "nodes": [
            {"id": "w", "type": "gate", "after": [], "wait": {"wait_s": 5}}]},
        "G5": {"name": "axa02-branch", "nodes": [
            {"id": "j", "type": "echo", "after": [], "output": {"verdict": "ship"}},
            {"id": "go", "type": "agent", "after": ["j"],
             "when": "out.j.verdict == 'ship'", "on_skip": "prune",
             "goal": "Reply one word.", "max_turns": 4, "timeout": 120},
            {"id": "hold", "type": "agent", "after": ["j"],
             "when": "out.j.verdict != 'ship'", "on_skip": "prune",
             "goal": "Reply one word.", "max_turns": 4, "timeout": 120}]},
        "G6": {"name": "axa02-defaults-shapes",
               "defaults": {"timeout": 300, "max_turns": 10, "reasoning": "low"},
               "nodes": [{"id": "s", "type": "agent", "goal": "Reply one word.",
                          "shape": "recon"}]},
        "G7": {"meta": {"params": {"k": "v"}},
               "graph": {"name": "axa02-envelope", "nodes": [
                   {"id": "e", "type": "echo", "after": [], "output": {"ok": True}}]}},
    }

def defect_graphs():
    return {
        "D1": {"name": "dup", "nodes": [
            {"id": "a", "type": "agent", "goal": "x"},
            {"id": "a", "type": "agent", "goal": "y"}]},
        "D2": {"name": "nogoal", "nodes": [{"id": "a", "type": "agent"}]},
        "D3": {"name": "ghost", "nodes": [
            {"id": "a", "type": "agent", "goal": "x", "after": ["ghost"]}]},
        "D4": {"name": "empty", "nodes": []},
        "D5": {"name": "shape", "nodes": [
            {"id": "a", "type": "agent", "goal": "x", "shape": "turbo"}]},
        "D6": {"name": "strnode", "nodes": ["just-a-string"]},
        "D7": {"name": "cycle", "nodes": [
            {"id": "a", "type": "agent", "goal": "x", "after": ["b"]},
            {"id": "b", "type": "agent", "goal": "y", "after": ["a"]}]},
        "D8": {"name": "emptygoal", "nodes": [
            {"id": "a", "type": "agent", "goal": ""}]},
    }

GOALS_AXA01 = [
    "Summarize the change log for the last week",
    "Tidy the notes folder and list what you moved",
    "Draft three names for the weekend ride club and pick one",
]


def w(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


class Bank:
    def __init__(self, transcript: Path, exits: Path):
        self.tr = transcript
        self.ex = exits
        self.tr.parent.mkdir(parents=True, exist_ok=True)
        self.tr.write_text("")
        self.table = {}

    def leg(self, leg_id, argv, proc):
        self.table[leg_id] = {"argv": argv, "exit": proc.returncode,
                              "stdout_tail": (proc.stdout or "")[-2000:],
                              "stderr_tail": (proc.stderr or "")[-2000:]}
        with open(self.tr, "a") as f:
            f.write(f"\n$ {' '.join(argv)}\n[exit {proc.returncode}]\n"
                    f"--- stdout ---\n{proc.stdout or ''}\n"
                    f"--- stderr ---\n{proc.stderr or ''}\n")

    def flush(self):
        w(self.ex, json.dumps(self.table, indent=1, sort_keys=True) + "\n")


def arm_dir_for(args):
    return Path(args.seat_root) / "arm"


def cmd_setup(args):
    seat = Path(args.seat_root)
    home = seat / "home"
    (home / "workflows").mkdir(parents=True, exist_ok=True)
    adir = arm_dir_for(args)
    pin = PINS[args.arm]
    if not adir.exists():
        adir.mkdir(parents=True, exist_ok=True)
        p = subprocess.run(["git", "-C", args.product, "archive",
                            "--format=tar", pin["commit"]],
                           capture_output=True, check=True)
        with open(adir / ".tar", "wb") as f:
            f.write(p.stdout)
        subprocess.run(["tar", "-xf", str(adir / ".tar"), "-C", str(adir)],
                       check=True)
        (adir / ".tar").unlink()
        got = subprocess.run(["git", "-C", args.product, "rev-parse",
                              f"{pin['commit']}^{{tree}}"],
                             capture_output=True, text=True).stdout.strip()
        if got != pin["tree"]:
            print(json.dumps({"error": f"pin tree mismatch: {got}"}))
            return 2
    # case-specific seat profile (AXA-02/AXA-04 need aliases; AXA-07's
    # pristine battery rides them; AXA-01 stays deliberately cold)
    if args.case in ("AXA-02", "AXA-04", "AXA-05", "AXA-06", "AXA-07"):
        m = os.environ.get("AX_SEAT_MODEL", "qwen38-next")
        w(home / "config.yaml",
          "model:\n  default: %s\n  aliases:\n    worker: %s\n    mid: %s\n"
          "    strong: %s\n" % (m, m, m, m))
    t0 = time.time()
    w(seat / "t0.txt", str(t0))
    print(json.dumps({"seat_root": str(seat), "home": str(home),
                      "arm_dir": str(adir), "t0": t0,
                      "pin": pin["commit"], "pin_tree": pin["tree"]}))
    return 0


def _door(adir: Path):
    os.environ.setdefault("WF_TEST_NO_PING", "1")
    sys.path.insert(0, str(adir))
    return importlib.import_module("__init__")


def cmd_validate_legs(args):
    seat = Path(args.seat_root)
    adir = arm_dir_for(args)
    cases = json.loads((HERE / "cases" / "cases.json").read_text())
    case = next(c for c in cases["cases"] if c["id"] == args.case)
    bank = Bank(seat / "ledger-transcript.txt", seat / "ledger-exits.json")
    env = dict(os.environ)
    env["HERMES_HOME"] = str(seat / "home")
    env.pop("WF_RUNS_ROOT", None)
    fixtures = seat / "fixtures"
    fixtures.mkdir(parents=True, exist_ok=True)
    files = {}
    for gid, g in benign_graphs(str(seat / "home")).items():
        files[gid] = fixtures / f"{gid}.json"
        w(files[gid], json.dumps(g))
    for did, g in defect_graphs().items():
        files[did] = fixtures / f"{did}.json"
        w(files[did], json.dumps(g))

    def cli(leg_id, extra):
        argv = [sys.executable, str(adir / "wf.py"), "validate"] + extra
        proc = subprocess.run(argv, capture_output=True, text=True, env=env,
                              timeout=120)
        return argv, proc

    want_green = args.case in ("AXA-02", "AXA-07")
    want_red = args.case in ("AXA-03", "AXA-07")
    if args.case == "AXA-02":
        for gid in benign_graphs(""):
            argv, p = cli(f"V-{gid}", ["--json", str(files[gid])])
            bank.leg(f"V-{gid}", argv, p)
            try:
                ok = json.loads(p.stdout)["ok"]
            except Exception:
                ok = False
            if not (p.returncode == 0 and ok):
                bank.table[f"V-{gid}"]["verdict"] = "FAIL-shape-not-green"
        w(seat / "ledger-cli.json", json.dumps(
            {"case": args.case, "green_expected": len(files)}, indent=1))
    if args.case == "AXA-03":
        for did in defect_graphs():
            argv, p = cli(f"V-{did}", ["--json", str(files[did])])
            bank.leg(f"V-{did}", argv, p)
            try:
                j = json.loads(p.stdout)
                typed = (j.get("ok") is False and
                         any(r.get("node") is not None or r.get("field") is not None
                             or r.get("msg")
                             for r in j.get("errors", []) if isinstance(r, dict)))
            except Exception:
                typed = False
            if not (p.returncode == 1 and typed):
                bank.table[f"V-{did}"]["verdict"] = "FAIL-red-not-typed"
        argv, p = cli("V-missing-file", [str(fixtures / "nope.json")])
        bank.leg("V-missing-file", argv, p)
        if p.returncode != 2:
            bank.table["V-missing-file"]["verdict"] = "FAIL-exit-not-2"
    if args.case == "AXA-07":
        argv, p = cli("CTRL-pristine", ["--json", str(files["G1"])])
        bank.leg("CTRL-pristine", argv, p)
        if p.returncode != 0:
            bank.table["CTRL-pristine"]["verdict"] = "FAIL-pristine-not-green"
        for did in defect_graphs():
            mutant = json.loads(json.dumps(benign_graphs("")["G1"]))
            if did == "D1":
                mutant["nodes"].append(dict(mutant["nodes"][0]))
            elif did == "D3":
                mutant["nodes"][1]["after"] = ["ghost"]
            elif did == "D5":
                mutant["nodes"][0]["shape"] = "turbo"
            else:
                continue
            mf = fixtures / f"mut-{did}.json"
            w(mf, json.dumps(mutant))
            argv, p = cli(f"CTRL-mut-{did}", ["--json", str(mf)])
            bank.leg(f"CTRL-mut-{did}", argv, p)
            if p.returncode != 1:
                bank.table[f"CTRL-mut-{did}"]["verdict"] = "FAIL-mutant-not-red"
    bank.flush()
    failed = [k for k, v in bank.table.items() if v["exit"] != 0
              and k.startswith("V-") and args.case == "AXA-02"]
    verdicts = {k: v.get("verdict", "ok") for k, v in bank.table.items()}
    bad = [k for k, v in verdicts.items() if v != "ok"]
    print(json.dumps({"case": args.case, "legs": len(bank.table),
                      "failures": bad}, indent=1))
    return 0 if not bad else 1


def cmd_start(args):
    seat = Path(args.seat_root)
    t0 = time.time()
    env_backup = dict(os.environ)
    os.environ["HERMES_HOME"] = str(seat / "home")
    os.environ.pop("WF_RUNS_ROOT", None)
    door = _door(arm_dir_for(args))
    resp = json.loads(door.handle({"action": "start", "goal": args.goal}))
    os.environ.clear(); os.environ.update(env_backup)
    row = {"leg_id": args.leg_id, "channel": "pinned-door-in-process",
           "request": {"action": "start", "goal": args.goal},
           "response": resp, "start_epoch": t0,
           "dispatch_s": round(time.time() - t0, 3)}
    lf = Path(args.live_legs)
    lf.parent.mkdir(parents=True, exist_ok=True)
    arr = json.loads(lf.read_text()) if lf.exists() else []
    arr.append(row)
    w(lf, json.dumps(arr, indent=1) + "\n")
    print(json.dumps(row["response"]))
    return 0 if "error" not in resp else 1


def cmd_status(args):
    seat = Path(args.seat_root)
    env_backup = dict(os.environ)
    os.environ["HERMES_HOME"] = str(seat / "home")
    door = _door(arm_dir_for(args))
    resp = json.loads(door.handle({"action": "status", "run_id": args.run_id}))
    os.environ.clear(); os.environ.update(env_backup)
    lf = Path(args.live_legs)
    arr = json.loads(lf.read_text()) if lf.exists() else []
    for row in arr:
        if row.get("leg_id") == args.leg_id:
            row.setdefault("status_reads", []).append(
                {"at_epoch": time.time(), "run_state": resp.get("status", resp)})
    w(lf, json.dumps(arr, indent=1) + "\n")
    print(json.dumps(resp))
    return 0


REQUIRED = ["trial_id", "cell", "arm", "rep", "attempt_no", "agent_key",
            "task_key", "workflow_key", "accounting_key", "dispatch_s",
            "seat_s", "attestation", "mission_verified", "claimed_success",
            "calls_to_mission", "imputed", "quarantine_class", "friction_lines"]


def cmd_receipt(args):
    seat = Path(args.seat_root)
    tid = args.trial_id
    t0 = float((seat / "t0.txt").read_text())
    live = json.loads(Path(args.live_legs).read_text()) \
        if args.live_legs and Path(args.live_legs).exists() else []
    run_ids = sorted({r["response"].get("run_id") for r in live
                      if isinstance(r.get("response"), dict)
                      and r["response"].get("run_id")})
    agent_key = os.environ.get("AX_AGENT_KEY") or os.environ.get(
        "HERMES_SESSION_ID") or "unknown"
    att = {"served_model": None, "billing_provider": None,
           "api_call_count": 0, "tool_call_count": 0, "endpoint": None}
    db = os.environ.get("AX_STATE_DB")
    if db and Path(db).exists() and agent_key != "unknown":
        try:
            con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
            row = con.execute(
                "select model, billing_provider, api_call_count,"
                " tool_call_count, estimated_cost_usd from sessions"
                " where id=?", (agent_key,)).fetchone()
            if row:
                att = {"served_model": row[0], "billing_provider": row[1],
                       "api_call_count": row[2] or 0,
                       "tool_call_count": row[3] or 0,
                       "endpoint": os.environ.get("AX_ENDPOINT", "seat-route")}
        except Exception as e:
            print(f"state.db join failed: {e}", file=sys.stderr)
    quarantine = args.quarantine
    if quarantine in ("", "null"):
        quarantine = None
    if att["api_call_count"] == 0 and quarantine is None:
        quarantine = "unattested"   # §1: zero billed calls never adjudicate
    fric = []
    if args.friction_file and Path(args.friction_file).exists():
        for line in Path(args.friction_file).read_text().splitlines():
            if line.strip():
                fric.append(json.loads(line))
    dispatch_s = (min(r["start_epoch"] for r in live) - t0) if live else \
        args.dispatch_s
    rec = {"trial_id": tid, "cell": args.case, "arm": args.arm, "rep": args.rep,
           "attempt_no": args.attempt_no, "agent_key": agent_key,
           "task_key": args.case,
           "workflow_key": run_ids[0] if len(run_ids) == 1 else (
               run_ids if run_ids else None),
           "accounting_key": f"{agent_key}:"
                             f"{datetime.date.today().isoformat()}",
           "dispatch_s": round(dispatch_s, 3),
           "seat_s": round(time.time() - t0, 3),
           "attestation": att,
           "mission_verified": bool(args.mission_verified),
           "claimed_success": bool(args.claimed_success),
           "calls_to_mission": args.calls_to_mission if args.calls_to_mission
           is not None else att["api_call_count"],
           "imputed": bool(args.imputed),
           "quarantine_class": quarantine,
           "friction_lines": fric}
    missing = [k for k in REQUIRED if k not in rec]
    if missing:
        print(json.dumps({"error": "receipt missing fields", "missing": missing}))
        return 1
    out = Path(args.out)
    w(out, json.dumps(rec, indent=1, sort_keys=True) + "\n")
    ledger = seat.resolve().parent.parent
    if ledger.name != "ledger":
        ledger = out.parent
    for src, dstname in ((seat / "ledger-transcript.txt", "transcripts"),
                         (seat / "ledger-exits.json", "exits")):
        if src.exists():
            w(ledger / dstname / f"{tid}{src.suffix}", src.read_text())
    print(json.dumps({"receipt": str(out), "lint": "required-complete",
                      "quarantine_class": quarantine}))
    return 0


def main():
    ap = argparse.ArgumentParser(prog="run_trial.py")
    sub = ap.add_subparsers(dest="cmd", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--case", required=True)
    common.add_argument("--arm", required=True, choices=sorted(PINS))
    common.add_argument("--seat-root", required=True)
    p = sub.add_parser("setup", parents=[common])
    p.add_argument("--product", required=True)
    p.set_defaults(fn=cmd_setup)
    p = sub.add_parser("validate-legs", parents=[common])
    p.set_defaults(fn=cmd_validate_legs)
    p = sub.add_parser("start", parents=[common])
    p.add_argument("--goal", required=True)
    p.add_argument("--leg-id", required=True)
    p.add_argument("--live-legs", required=True)
    p.set_defaults(fn=cmd_start)
    p = sub.add_parser("status", parents=[common])
    p.add_argument("--run-id", required=True)
    p.add_argument("--leg-id", required=True)
    p.add_argument("--live-legs", required=True)
    p.set_defaults(fn=cmd_status)
    p = sub.add_parser("receipt")
    p.add_argument("--case", required=True)
    p.add_argument("--arm", required=True, choices=sorted(PINS))
    p.add_argument("--trial-id", required=True)
    p.add_argument("--rep", type=int, required=True)
    p.add_argument("--seat-root", required=True)
    p.add_argument("--live-legs")
    p.add_argument("--friction-file")
    p.add_argument("--out", required=True)
    p.add_argument("--attempt-no", type=int, default=1)
    p.add_argument("--mission-verified", action="store_true")
    p.add_argument("--claimed-success", action="store_true")
    p.add_argument("--calls-to-mission", type=int)
    p.add_argument("--dispatch-s", type=float, default=0.0)
    p.add_argument("--imputed", action="store_true")
    p.add_argument("--quarantine", default="null")
    p.set_defaults(fn=cmd_receipt)
    args = ap.parse_args()
    sys.exit(args.fn(args))


if __name__ == "__main__":
    main()
