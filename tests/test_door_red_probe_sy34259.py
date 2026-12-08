#!/usr/bin/env python3
"""est-sy342.59 — the red admission door must not launder its own stale arm
into a terminal death for every retried create.

Defect shape (field runs 20261207-032010-hw-burndown-refix and
20261207-025043-hw-burndown-door-b): three nodes of one run died
session_create_failed in the same second; each retry parked the full
_DOOR_PARK_MAX_S (120 s), re-read the door once, and died `door_wait` —
because the park is shorter than DOOR_STORM_WINDOW_S (180 s) and the rows
that arm the red are the parked nodes' OWN, seconds old. A parked broker
records nothing new, so while the parked nodes are the only ones trying the
door can never turn green inside the park: the refusal was deterministic
whatever the retry budget. The amber branch already reasons this way; the
red branch now acts on it.

The law this file pins (operator ruling R1/R2):

  (A) after a red park, a re-read that is still red decides by whether a NEW
      storm outcome landed DURING the park — by the ledger's own newest
      storm-outcome time (`door_view` gains exactly one field,
      `storm_newest_ts`);
  (B) no new outcome: the red is only the old outcomes aging, so the spawn
      passes as a PROBE (one `door.probe` event beside the `door.park`
      fields, same keys) instead of a typed refusal — and consecutive probe
      passes of one runner process are spaced so a run's retried creates
      never share a start second;
  (C) a storm outcome that lands during the park (the gateway IS still
      failing) keeps the typed `door_wait` refusal, verbatim as before;
  (D) a probe whose spacing cannot fit inside the remaining node wall (same
      15 % respawn reserve the park check keeps) gets the honest typed
      refusal now, never an open-ended wait;
  (E) everything else is untouched bytes: the wall-too-short refusal fires
      before any park, and amber is still ONE bounded pause then
      spawn-anyway;
  (F) END TO END against the fake child: three simultaneous create deaths
      with default retries, then an answering gateway — every item gets a
      real second create (6 spawns, 3 create_failed + 3 accepted ledger
      rows), the three second creates start in different seconds, and no
      node ends `door_wait`;
  (G) a gateway that keeps failing still ends each node in a TYPED death
      once its ladder is spent — bounded spawns, bounded attempts, bounded
      wall, never an endless probe loop.

Legs A-E drive the real `_door_gate_wait` in-process on short injected
parks (`_DOOR_PARK_MAX_S` patched down — the park law recomputes from it
verbatim); legs F-G are real runner launches against `tests/fake` with a
short backoff schedule. The file runs in seconds; nothing sleeps a real
120 s park.

Run: python3 tests/test_door_red_probe_sy34259.py
"""
import datetime
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
HOME = HERE / "home_dp59"
RUNS = HOME / "workflows"
SEATS_GATE = HOME / "seats-gate"
FAKE = str(HERE / "fake")
os.environ["HERMES_HOME"] = str(HOME)
os.environ["WF_RUNS_ROOT"] = str(RUNS)
os.environ["WF_SEATS_DIR"] = str(SEATS_GATE)
os.environ.pop("WORKFLOW_DOOR", None)
sys.path.insert(0, str(BUILD))
import wf as wfmod  # noqa: E402
import wfcommon as wfc  # noqa: E402

fails = total = 0
def check(label, cond, detail=""):
    global fails, total
    total += 1
    print(("PASS " if cond else "FAIL ") + label
          + ("" if cond or not detail else f"  {detail[:300]}"), flush=True)
    if not cond:
        fails += 1

def line(ts, outcome="create_failed", runner="hand"):
    return json.dumps({"ts": ts, "runner": runner, "outcome": outcome},
                      separators=(",", ":"))

LED = SEATS_GATE / wfc.DOOR_FILE_NAME
def seed(rows):
    LED.parent.mkdir(parents=True, exist_ok=True)
    LED.write_text("".join(l + "\n" for l in rows))

RUN_DIR = RUNS / "gate-probe"
NODE = {"id": "probe"}

def evs_of(run_dir):
    try:
        return [json.loads(l)
                for l in (Path(run_dir) / "events.jsonl").read_text().splitlines()]
    except FileNotFoundError:
        return []

def iso(ts):
    return datetime.datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()

shutil.rmtree(HOME, ignore_errors=True)
HOME.mkdir(parents=True)
RUNS.mkdir()
RUN_DIR.mkdir()

# ============ (0) the ONE new door_view field (pure, fake clock) ============
NOW = 1_000_000.0
est = wfc.door_estimate([line(NOW - 50, "convoy"), line(NOW - 30, "create_failed"),
                         line(NOW - 10, "create_failed"), line(NOW - 20, "accepted")],
                        NOW)
check("(0a) door_estimate exposes storm_newest_ts = the NEWEST in-window storm "
      "(convoy|create_failed) outcome's ts — accepted rows do not move it",
      "storm_newest_ts" in est and est.get("storm_newest_ts") == NOW - 10
      and est["signal"] == "red", str(est))
est = wfc.door_estimate([line(NOW, "accepted"), line(NOW - 5, "other")], NOW)
check("(0b) no storm rows => storm_newest_ts is honest absence (None), not a "
      "fabricated zero", "storm_newest_ts" in est
      and est.get("storm_newest_ts") is None, str(est))
led0 = HOME / "fixture0"
led0.mkdir()
(led0 / "door.jsonl").write_text(line(NOW - 30, "create_failed") + "\n")
v = wfc.door_view(led0 / "door.jsonl", now=NOW)
check("(0c) door_view carries the field through", "storm_newest_ts" in v
      and v.get("storm_newest_ts") == NOW - 30, str(v))
v = wfc.door_view(HOME / "nope" / "door.jsonl", now=NOW)
check("(0d) the unknown path carries it as null (never absent, never invented)",
      "storm_newest_ts" in v and v.get("storm_newest_ts") is None
      and v["signal"] == "unknown", str(v))

# ============ in-process gate legs on injected short parks =================
_ABSENT = object()      # main has no probe state at all: legs must FAIL per
                        # assertion there, never die on an AttributeError
_saved = (wfmod._DOOR_PARK_MAX_S,
          getattr(wfmod, "_DOOR_PROBE_SPACING_S", _ABSENT),
          getattr(wfmod, "_DOOR_PROBE_PASS_S", _ABSENT))
try:
    wfmod._DOOR_PARK_MAX_S = 0.5          # injected short park (the law reads
                                          # the constant verbatim at call time)

    # ---- (A) red with NO new storm outcome during the park => PROBE -------
    RUN_DIR.joinpath("events.jsonl").unlink(missing_ok=True)
    t_now = time.time()
    seed([line(t_now - 5, "create_failed"), line(t_now - 4, "create_failed"),
          line(t_now - 3, "create_failed")])
    t0 = time.time()
    r = wfmod._door_gate_wait(RUN_DIR, NODE, 0, 1, 6, lambda: False)
    dt = time.time() - t0
    evs = evs_of(RUN_DIR)
    probes = [e for e in evs if e.get("event") == "door.probe"]
    parks = [e for e in evs if e.get("event") == "door.park"
             and e.get("signal") == "red"]
    check("(A) a red park re-read that saw no NEW storm outcome passes the spawn "
          "through as a probe: NO refusal, and the park itself still rode "
          "door.park signal=red",
          r is None and len(parks) == 1 and 0.4 < dt < 3.0,
          f"dt={dt:.2f} r={r} evs={evs}")
    check("(A2) the pass logs door.probe with the door.park field set (park_s, "
          "node, index, spawn, signal, convoy_recent, create_recent, "
          "ewma_per_min) and the armed counts verbatim",
          len(probes) == 1
          and {"park_s", "node", "index", "spawn", "signal", "convoy_recent",
               "create_recent", "ewma_per_min"} <= set(probes[0])
          and probes[0]["signal"] == "red" and probes[0]["create_recent"] == 3
          and probes[0]["node"] == "probe", str(probes))
    check("(A3) the probe pass stamped the LEDGER nothing (a parked/passing gate "
          "records no outcome — only spawns do)",
          LED.read_text().count("\n") == 3)

    # ---- (B) consecutive probes never share a start second ----------------
    RUN_DIR.joinpath("events.jsonl").unlink(missing_ok=True)
    seed([line(t_now - 5, "create_failed"), line(t_now - 4, "create_failed"),
          line(t_now - 3, "create_failed")])
    t0 = time.time()
    r2 = wfmod._door_gate_wait(RUN_DIR, NODE, 1, 1, 6, lambda: False)
    dt2 = time.time() - t0
    probes2 = [e for e in evs_of(RUN_DIR) if e.get("event") == "door.probe"]
    spaced = [e for e in evs_of(RUN_DIR) if e.get("event") == "door.park"
              and e.get("signal") == "probe_spacing"]
    gap = iso(probes2[0]["ts"]) - iso(probes[0]["ts"]) if len(probes2) == 1 else -1
    check("(B) the second probe of the SAME runner process is spaced behind the "
          "first (>= the shipped _DOOR_PROBE_SPACING_S, > 1 s so retried "
          "creates of one run cannot share a start second): the wait itself "
          "is loud (door.park signal=probe_spacing)",
          r2 is None and len(probes2) == 1 and len(spaced) == 1
          and dt2 >= 1.0 and abs(gap) >= 1.0,
          f"dt2={dt2:.2f} gap={gap:.2f} evs={evs_of(RUN_DIR)}")
    check("(B2) the shipped spacing constant guarantees different seconds "
          "(>= 1.0 s between consecutive probe passes of one process)",
          getattr(wfmod, "_DOOR_PROBE_SPACING_S", 0.0) >= 1.0)

    # ---- (C) a storm outcome that lands DURING the park keeps the refusal -
    RUN_DIR.joinpath("events.jsonl").unlink(missing_ok=True)
    seed([line(t_now - 5, "create_failed"), line(t_now - 4, "create_failed"),
          line(t_now - 3, "create_failed")])
    def _mid_park_stamp():
        time.sleep(0.4)                   # inside the 1.5 s injected park
        for _ in range(3):                # burst through the re-read: the
                                          # pass/refuse cut is the park-start
                                          # ts, and a burst can never straddle
                                          # it empty-handed
            with open(LED, "a") as f:
                f.write(line(time.time(), "create_failed",
                             runner="midpark") + "\n")
            time.sleep(0.35)
    th = threading.Thread(target=_mid_park_stamp, daemon=True)
    th.start()
    wfmod._DOOR_PARK_MAX_S = 1.5
    r3 = wfmod._door_gate_wait(RUN_DIR, NODE, 2, 1, 6, lambda: False)
    wfmod._DOOR_PARK_MAX_S = 0.5
    th.join(timeout=5)
    evs = evs_of(RUN_DIR)
    check("(C) a red re-read after a NEW storm outcome landed during the park is "
          "still the typed door_wait refusal (the gateway IS still failing) — "
          "no door.probe rode this leg",
          r3 is not None and r3.get("error_class") == "door_wait"
          and "still red after" in r3.get("error", "")
          and not [e for e in evs if e.get("event") == "door.probe"],
          f"r={r3}")
    check("(C2) the refusal carries the pre-park door snapshot on `door` and "
          "names the escape hatch, as before",
          r3.get("door", {}).get("signal") == "red"
          and "WORKFLOW_DOOR=off" in r3.get("error", ""))

    # ---- (D) a probe that cannot fit the wall gets the honest refusal now -
    RUN_DIR.joinpath("events.jsonl").unlink(missing_ok=True)
    seed([line(t_now - 5, "create_failed"), line(t_now - 4, "create_failed"),
          line(t_now - 3, "create_failed")])
    wfmod._DOOR_PROBE_SPACING_S = 3.0
    wfmod._DOOR_PROBE_PASS_S = time.monotonic()   # a probe just passed
    t0 = time.time()
    r4 = wfmod._door_gate_wait(RUN_DIR, NODE, 3, 1, 1.2, lambda: False)
    dt4 = time.time() - t0
    check("(D) spacing that no longer fits the remaining wall (same 15 % respawn "
          "reserve law) refuses typed door_wait naming the probe spacing — "
          "bounded, never an open-ended wait",
          r4 is not None and r4.get("error_class") == "door_wait"
          and "probe spacing" in r4.get("error", "")
          and 0.4 < dt4 < 1.2,   # rode the park, refused at the spacing gate
          f"dt={dt4:.2f} r={r4}")
    wfmod._DOOR_PROBE_SPACING_S = _saved[1]
    wfmod._DOOR_PROBE_PASS_S = None

    # ---- (E) untouched branches: zero-park refusal + amber pause ----------
    RUN_DIR.joinpath("events.jsonl").unlink(missing_ok=True)
    seed([line(t_now - 5, "create_failed"), line(t_now - 4, "create_failed"),
          line(t_now - 3, "create_failed")])
    t0 = time.time()
    r5 = wfmod._door_gate_wait(RUN_DIR, NODE, 4, 1, 0.4, lambda: False)
    dt5 = time.time() - t0
    check("(E1) a red door with a wall that cannot afford a park dies the "
          "immediate typed refusal BEFORE any park, no events, no sleep (main's "
          "bytes)",
          r5 is not None and r5.get("error_class") == "door_wait"
          and "cannot afford a bounded park" in r5.get("error", "")
          and dt5 < 0.15 and not evs_of(RUN_DIR),
          f"dt={dt5:.2f} r={r5}")
    RUN_DIR.joinpath("events.jsonl").unlink(missing_ok=True)
    seed([line(t_now - 2, "create_failed")])
    t0 = time.time()
    r6 = wfmod._door_gate_wait(RUN_DIR, NODE, 5, 1, 0.4, lambda: False)
    dt6 = time.time() - t0
    evs = evs_of(RUN_DIR)
    check("(E2) amber is still ONE bounded pause then spawn-anyway (main's bytes)",
          r6 is None and 0.05 < dt6 < 1.5
          and any(e.get("event") == "door.park" and e.get("signal") == "amber"
                  for e in evs),
          f"dt={dt6:.2f} r={r6}")
finally:
    (wfmod._DOOR_PARK_MAX_S, wfmod._DOOR_PROBE_SPACING_S,
     wfmod._DOOR_PROBE_PASS_S) = _saved

# ============ e2e legs against the real runner + fake child =================
SCHEMA = {"type": "object", "properties": {"result": {"type": "string"}},
          "required": ["result"]}

def mk_run(name, nodes, seats_dir, **meta):
    r = RUNS / name
    shutil.rmtree(r, ignore_errors=True)
    (r / "nodes").mkdir(parents=True)
    (r / "gates").mkdir()
    Path(seats_dir).mkdir(parents=True, exist_ok=True)
    (r / "graph.json").write_text(json.dumps({"name": name, "nodes": nodes}))
    m = {"hermes_bin": FAKE, "concurrency": 4,
         "retry_backoff": [1.0, 2.0], "retry_budget": 60}
    m.update(meta)
    (r / "run.json").write_text(json.dumps(m))
    return r

def wf_run(name, extra_env, timeout):
    env = dict(os.environ, HERMES_HOME=str(HOME), WF_RUNS_ROOT=str(RUNS),
               FAKE_LOG=str(HOME / "fake.log"), **extra_env)
    try:
        subprocess.run([sys.executable, str(BUILD / "wf.py"), "run", name],
                       env=env, capture_output=True, text=True, timeout=timeout)
        return True
    except subprocess.TimeoutExpired:
        return False

def rec_of(r, nid):
    return json.loads((r / "nodes" / f"{nid}.json").read_text())

def spawns_of(r):
    lg = r / "logs"
    return len(list(lg.glob("*.log"))) if lg.exists() else 0

# ---- (F) the bead's incident, end to end: three simultaneous create deaths,
# default retries, gateway then answers. Main: every retry parks and dies
# door_wait (2 of the ladder spent, zero real second creates). Fixed: every
# item gets a real second create, the starts are spaced, nobody dies
# door_wait, and the ledger ends 3 create_failed + 3 accepted. The window
# carries ONE third-party row (runner "prior"): a red at the gate instant
# must not depend on which sibling death stamps first (a third-party row is
# ordinary ledger life; the probe decision reads storm ts, never runner).
seats_f = HOME / "seats-f"
shutil.rmtree(seats_f, ignore_errors=True)
seats_f.mkdir(parents=True)
(t_now := time.time())
(seats_f / wfc.DOOR_FILE_NAME).write_text(line(t_now - 10, "create_failed",
                                               runner="prior") + "\n")
r_f = mk_run("dp59-fan", [{
    "id": "f", "type": "agent", "goal": "REVIEW dp59 base", "timeout": 12,
    "schema": SCHEMA,
    "fanout": {"items": [{"q": f"dp{i}"} for i in range(3)],
               "quorum": 3,
               "goal": "REVIEW dp59 {q}"},
}], seats_f, item_concurrency=3)
finished = wf_run("dp59-fan", {"WF_SEATS_DIR": str(seats_f),
                               "FAKE_MODE": "create_fail",
                               "FAKE_CREATE_FAILS": "3",
                               "FAKE_CREATE_SHARED": "1",
                               "FAKE_ATTEMPT_DIR": str(HOME / "att-f")},
                  timeout=120)
rec_f = rec_of(r_f, "f")
items_f = rec_f.get("output", {}).get("all_results") or []
evs_f = evs_of(r_f)
probe_ts = sorted(e["ts"] for e in evs_f if e.get("event") == "door.probe")
led_f = [json.loads(l) for l in
         (seats_f / wfc.DOOR_FILE_NAME).read_text().splitlines()]
own_f = [x for x in led_f if x.get("runner") == "dp59-fan"]
by_q = {str((x.get("item") or {}).get("q")): x for x in items_f}
check("(F) ACCEPT(1)+(3): three simultaneous create deaths with DEFAULT retries "
      "and an answering gateway — the fan still completes: every item DONE at "
      "attempts=2 (a real second create each; main dies door_wait at attempts=2 "
      "having created nothing), six spawns total, and NO door_wait anywhere on "
      "the run (finished={})".format(finished),
      finished and rec_f["status"] == "done" and len(by_q) == 3
      and all(by_q[f"dp{i}"]["status"] == "done"
              and by_q[f"dp{i}"].get("attempts") == 2 for i in range(3))
      and spawns_of(r_f) == 6
      and not [e for e in evs_f if e.get("error_class") == "door_wait"]
      and not [x for x in items_f if x.get("error_class") == "door_wait"],
      json.dumps({"rec": {k: rec_f.get(k) for k in ("status", "error_class")},
                  "items": {k: (v.get("status"), v.get("attempts"),
                                v.get("error_class")) for k, v in by_q.items()},
                  "spawns": spawns_of(r_f)})[:400])
check("(F2) ACCEPT(3): the three probe passes exist and no two share an ISO "
      "second — the retried creates of one run start in different seconds "
      "(pairwise >= 1.0 s apart)",
      len(probe_ts) == 3
      and len({t[:19] for t in probe_ts}) == 3
      and min(iso(b) - iso(a) for a, b in zip(probe_ts, probe_ts[1:])) >= 1.0,
      str(probe_ts))
check("(F3) the ledger tells the whole story: this run stamped exactly 3 "
      "create_failed (the burst) + 3 accepted (the probed second creates) — "
      "the seeded third-party row excluded",
      len(own_f) == 6
      and sum(1 for x in own_f if x.get("outcome") == "create_failed") == 3
      and sum(1 for x in own_f if x.get("outcome") == "accepted") == 3,
      str(led_f)[:300])

# ---- (G) a gateway that keeps failing stays BOUNDED: seeded red + every
# create dying. Both shapes end in a typed death once the ladder is spent —
# door_wait (main) or the create death itself (fixed, probed attempts) — with
# <= the default transient ladder's spawns. Never an endless probe loop.
seats_g = HOME / "seats-g"
shutil.rmtree(seats_g, ignore_errors=True)
seats_g.mkdir()
t_seed = time.time()
(seats_g / wfc.DOOR_FILE_NAME).write_text("".join(
    line(t_seed - off, "create_failed", runner="prior") + "\n"
    for off in (30, 40, 50)))
r_g = mk_run("dp59-storm", [{"id": "solo", "type": "agent",
                             "goal": "REVIEW dp59 storm", "timeout": 8}],
             seats_g)
finished_g = wf_run("dp59-storm", {"WF_SEATS_DIR": str(seats_g),
                                   "FAKE_MODE": "create_fail",
                                   "FAKE_ATTEMPT_DIR": str(HOME / "att-g")},
                    timeout=120)
rec_g = rec_of(r_g, "solo")
check("(G) a red door and a gateway that keeps failing still ends the node in a "
      "TYPED death within its ladder (door_wait or session_create_failed), with "
      "<= 3 spawns and a bounded wall — probes ride the ladder, they do not "
      "replace it (finished={})".format(finished_g),
      finished_g and rec_g["status"] == "failed"
      and rec_g.get("error_class") in ("door_wait", "session_create_failed",
                                       "transport_exhausted")
      and int(rec_g.get("attempts") or 0) <= 3
      and spawns_of(r_g) <= 3,
      json.dumps({k: rec_g.get(k) for k in ("status", "error_class", "attempts")})
      + f" spawns={spawns_of(r_g)}")
check("(G2) the storm leg parked at the door (door.park events exist) — the "
      "bounded behavior is the door's own, not an accident of the backoff",
      any(e.get("event") == "door.park" for e in evs_of(r_g)))

# ---- (H) the docs the change touches say the new truth ---------------------
dt_ext = (BUILD / "references" / "death-table.md").read_text()
row = next((l for l in dt_ext.splitlines() if l.startswith("| `door_wait`")), "")
check("(H1) the death table's door_wait row names the probe rule (a red that is "
      "only the old outcomes aging passes as door.probe; refusal rides NEW "
      "outcomes / unaffordable parks)",
      "door.probe" in row and "park" in row.lower() and len(row) > 0,
      row[:300])
ops = (BUILD / "references" / "operations.md").read_text()
_ops_flat = " ".join(ops.split())
check("(H2) operations.md no longer says red-after-the-park is flatly terminal: "
      "the red sentence decides by NEW storm outcomes during the park, carries "
      "the spacing law, and the seats:true payload enumeration carries the new "
      "field",
      "still red, or a wall that cannot afford the park, dies typed"
      not in _ops_flat
      and "storm_newest_ts" in ops and "door.probe" in ops
      and "probe_spacing" in ops)

print(f"TOTAL {total - fails} PASS {fails} FAIL", flush=True)
raise SystemExit(1 if fails else 0)
