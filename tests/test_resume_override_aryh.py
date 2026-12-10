#!/usr/bin/env python3
"""bd_2026-11-13-aryh: titled re-entry must drop the creation overrides, not die rc=2.

est-2fdpl deleted the funnel strip, so every child spawn re-sends the authored
-m/--provider pair (wf.py spawn funnel, judged by the #483 door on the CREATE
face). The core freezes the launch policy at session.create
(hermes_cli/gateway_chat.py check_resume_policy + exit_on_resume_refusal): a
spawn whose titled session ALREADY EXISTS re-enters under the frozen route, and
any creation pair that does not byte-equal the frozen face — normalization
('...-5.1' vs '...-5-1'), era-skew rows without model_requested, or a create
that landed server-side after the client gave up (titled-create convoy, core
branch fix/titled-create-convoy-retry) — is refused with
"Resume retains gateway session policy; creation overrides are unsupported on
resume" at rc=2. Field-proven 2026-12-01 twice on run
20261201-185103-oaro-continuous-schedule (logs/review.a0..a5, two generations
of transport_exhausted with api_calls=0) and once on campaign rev-wp-readme:
a model-pinned node can never survive an internal re-drive.

Law pinned (the bead's prescription: keep the pairs ONLY for first creation):
  T1  CREATE face unchanged: no sessions row -> the authored pairs RIDE argv
      (est-2fdpl transit law stays byte-identical; #483 E1 keeps its meaning).
  T2  RE-ENTRY (row exists for the exact dispatched title, ZERO messages —
      the convoy-landed shape): the pairs are stripped, the child runs under
      the session's frozen route, dispatch.warn kind=resume_override_strip is
      logged. RED on base: rc=2 death, error 'child exited rc=2'.
  T3  probe helper fail-open: missing db / corrupt db / no title -> None, and
      None keeps the pairs (honest absence, never a guess).
  T4  the probe checks the EXACT title '<skey>#a<attempt>': a row for '#a0'
      must not strip the '#a1' spawn (first creation of THAT row still rides).
  T5  ordering at the funnel: the #483 door judges the FULL create face BEFORE
      the strip — a stripped re-drive never falsely dies route_inexpressible
      (provider+model pin, row exists, require_route true -> done, PIN never
      refused at the door).
  T6  an UNPINNED re-drive: byte-identical argv (nothing to drop), and NO
      resume_override_strip event — zero-drop is the law; the event names a
      real drop only.
  T7  (est-orcj9.596 cure (a)) the FAIL-CLOSED face needs runner-side proof of
      a prior dispatch: a dispatch carrying skey + pair whose probed state.db is
      PRESENT but UNREADABLE (field shape: a lock-read of a multi-GB db,
      est-rxa0z — run 20261208-060751-zap-burn-w58 died rc=2 3/3 attempts on
      exactly this face), with a prior `child` row for that skey in the run's
      spawn-ledger (a proven re-dispatch), ships WITHOUT the creation pair and
      types the skipped evidence gate (dispatch.warn
      kind=resume_override_strip_skipped reason=probe-unavailable) beside the
      drop. RED on the fail-open base: the pair rides and the wall is
      deterministic.
  T9  (cure (a), the reviewer's probe C) unreadable evidence with NO prior
      dispatch anywhere is a FIRST CREATION: the authored pair rides
      byte-identical to origin/main, the row freezes on the authored route,
      and neither strip event fires. RED at the ungated fail-closed head: the
      create ships flag-free and freezes on the seat default.
  T10 the same title re-dispatched under a real EXCLUSIVE db lock longer than
      the probe window: dispatch 1 (readable evidence) rode the pair and left a
      genuine ledger `child` row; dispatch 2 therefore fails CLOSED — pair
      dropped, event typed, the seat sees a bare re-entry of the same title.
      Dispatch 3 (hold-2 probe D): attempt=1 under a fresh lock. The dispatched
      title is '{skey}#a{attempt}', so the `child` row RECORDS the attempt and
      the vouch is per EXACT TITLE: a '#a0' row proves nothing about a '#a1'
      first creation — the pair RIDES and '#a1' freezes authored. A row without
      an attempt field proves nothing either, and the pair rides.
  T11 the bounded retry has teeth (item 2): a real EXCLUSIVE lock SHORTER than
      the probe's retry budget (0.8 s > one 0.5 s read timeout, released before
      the re-read's own expires) must not answer None — the fold returns True
      (row present) / False (no row) from the db. RED under mutation M3
      (retry replaced by pass): both legs answer None.
  T12 (hold-2 probe C) the schema-correction re-drive INSIDE run_child under a
      corrupt profile db: '#a0' answers schema-invalid and attempt=1 re-drives
      the same skey under a NEW title; the '#a0' child row must not vouch for
      it, so '#a1' keeps the pin and freezes on the authored route. RED at the
      skey-keyed gate: '#a1' ships flag-free and freezes on the seat default.
  T13 a ledger line that parses as JSON but is not an object (e.g. '[]') ends
      the prior-dispatch scan on an AttributeError today, so later valid rows
      are never read — the scan guards with isinstance(_row, dict). RED at the
      unguarded head: the scan aborts at the malformed line and the pair rides
      a proven same-title re-dispatch.
  T14 (est-sy342.101, the #900 re-review's probe F) the NO-ATTEMPT-FIELD rule
      gets its own leg: a legacy pre-#900 spawn-ledger `child` row carries no
      `attempt` key, the runner db is under a real EXCLUSIVE lock, and the
      frozen row is era-skewed. A row with no attempt field proves nothing, so
      the vouch does not fire, the pair RIDES, and the seat refuses it (the
      ledger line says REFUSED-rc2). RED under the mutation
      `_row.get("attempt", attempt) == attempt` (a legacy row vouches): the face
      fails CLOSED and the seat sees a bare re-entry. The same leg pins the
      rc=2 'Resume retains gateway session policy' refusal as
      error_class=route_inexpressible (RED at origin/main: `unknown`) and that
      the class sits outside BOTH ladders — the refusal is deterministic, so a
      re-drive burns the attempt cap on the same wall.
  T11 additionally asserts the retry's PREMISE: the first read actually timed
      out (the wrapper records each probe's answer and wall seconds; the first
      must be a None that spent the 0.5 s busy timeout). Without it the leg
      could pass on a lock that never bit and prove nothing about the retry.
  T7/T10/T2 additionally assert the strip's probe result on the attempt record
      (`resume_strip`: evidence + dropped flags), so the skip cause is not only
      an events.jsonl fact (est-sy342.101 carry).
  T15 takes that one step further on a spawn that DIES after the strip: the
      stamp reaches the attempt's ledger entry through `_attempt_counts` (the
      dict every attempts_log append site spreads), and does so ADDITIVELY —
      the same record without the stamp yields byte-identical counters, so the
      est-ij0 honest absence (never zeros) survives. RED under R-fold.

  T8  the evidence fold's three-state precedence across the candidate
      state.dbs (the estate spawn-provenance law: child session rows live in
      the profile home or the runner home — wfcommon.node_child_home): a row
      at ANY readable home is True; a MISSING db is definitive absence at that
      home, never uncertainty (first creation keeps the pair, T1 intact); only
      "no readable db answers" is None — and one present-but-unreadable db on a
      resume face is None (T7), even when another home answered no-row.

Harness: in-process run_child + a recording seat stub that ENFORCES the freeze
against a real sqlite sessions table (test_spawn_expressibility_483 shape).
Stdlib only, no network, no wide sweep.
"""
import json, os, subprocess, sys, sqlite3, tempfile, threading, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import wf  # noqa: E402

ok = True
def check(label, cond, detail=""):
    global ok
    print(("PASS " if cond else "FAIL ") + label
          + (("" if cond else "  ") + str(detail)[:400] if detail and not cond else ""))
    ok = ok and bool(cond)

HOME = Path(tempfile.mkdtemp(prefix="wf-aryh-"))
RUNS = HOME / "runs"
os.environ["HERMES_HOME"] = str(HOME)
os.environ["WF_RUNS_ROOT"] = str(RUNS)

STUB = HOME / "seat_stub.py"
STUB.write_text(
    "#!/usr/bin/env python3\n"
    # The fake seat models the core's frozen-route resume law (bd_2026-11-13-aryh):
    # `--continue <title> --create-if-missing` resolves-or-creates; re-entry into an
    # existing sessions row that carries -m/--provider dies exactly like
    # hermes_cli.gateway_chat.check_resume_policy + exit_on_resume_refusal (rc=2).
    "import sys, os, sqlite3\n"
    "a = sys.argv[1:]\n"
    "title = a[a.index('--continue') + 1]\n"
    "pin = bool('-m' in a or '--provider' in a)\n"
    "m = a[a.index('-m') + 1] if '-m' in a else ''\n"
    "p = a[a.index('--provider') + 1] if '--provider' in a else ''\n"
    "db = os.path.join(os.environ['HERMES_HOME'], 'state.db')\n"
    "c = sqlite3.connect(db); c.execute('create table if not exists sessions (title text primary key, model text, provider text)')\n"
    "row = c.execute('select model, provider from sessions where title=?', (title,)).fetchone()\n"
    "if row is None:\n"
    "    c.execute('insert into sessions values (?,?,?)', (title, m, p)); c.commit()\n"
    "    kind = 'create'\n"
    "elif pin and (row[0] != m or row[1] != p):\n"
    "    print('Error: Resume retains gateway session policy; creation overrides are unsupported on resume. "
    "-m/--model, --provider differ from this session\\'s launch: resume without them and use /model after resuming to switch.', file=sys.stderr)\n"
    "    with open(os.path.join(os.environ['HERMES_HOME'], 'spawns.ledger'), 'a') as f:\n"
    "        f.write('REFUSED-rc2|' + title + '|' + p + '/' + m + '\\n')\n"
    "    sys.exit(2)\n"
    "else:\n"
    "    kind = 'resume-bare'\n"
    "with open(os.path.join(os.environ['HERMES_HOME'], 'spawns.ledger'), 'a') as f:\n"
    "    f.write(kind + '|' + title + '|' + p + '/' + m + '\\n')\n"
    "if ':aryh-strip-die:pinned#' in title:\n"
    "    print('Error: the seat died after the strip landed'); sys.exit(1)\n"
    "if title.endswith(':aryh-schema-correct:pinned#a0'):\n"
    "    print('no fence here: prose answer, the schema-correction re-drive owns it')\n"
    "    sys.exit(0)\n"
    "if title.endswith(':aryh-schema-correct:pinned#a1'):\n"
    "    print('```json\\n{\"verdict\": \"ok\"}\\n```')\n"
    "    sys.exit(0)\n"
    "print('```json\\n{\"result\": \"ok\"}\\n```')\n"
)
STUB.chmod(0o755)
LEDGER = HOME / "spawns.ledger"
LEDGER.write_text("")

def mkrun(name):
    run = RUNS / name
    (run / "nodes").mkdir(parents=True)
    (run / "gates").mkdir()
    (run / "graph.json").write_text(json.dumps({"name": name, "nodes": []}))
    return run

META = lambda run: {"_run": run, "hermes_bin": str(STUB), "_spawn_n": {},
                    "_procs_lock": threading.Lock(), "_procs": {},
                    "_stop": threading.Event(), "node_timeout": 15}

def node(nid, **f):
    return {"id": nid, "type": "agent", "goal": "do the work", **f}

def events(run):
    try:
        return [json.loads(l) for l in (run / "events.jsonl").read_text().splitlines()]
    except OSError:
        return []

def warns(run):
    return [e for e in events(run)
            if e.get("event") == "dispatch.warn" and e.get("kind") == "resume_override_strip"]

PROV, MODEL = "example-provider", "example-model-7"

def seed_row(title, model="frozen-era-model", provider="frozen-era-provider"):
    """A sessions row that predates this spawn — and whose frozen face DIFFERS
    from the authored pin (era-skew/normalization shape), so any re-entry that
    re-sends the pair must die rc=2 on a freeze-law seat."""
    c = sqlite3.connect(str(HOME / "state.db"))
    c.execute("create table if not exists sessions (title text primary key, model text, provider text)")
    c.execute("insert or ignore into sessions values (?,?,?)", (title, model, provider))
    c.commit(); c.close()

# ---- T1: create face unchanged — the authored pair rides when the row is new ----
r1 = mkrun("aryh-create")
n1 = node("pinned", provider=PROV, model=MODEL)
res1 = wf.run_child(META(r1), n1, {"pinned": n1}, "do the work", "", None,
                    skey="wf:aryh-create:pinned")
l1 = LEDGER.read_text().splitlines()
check("T1 first creation rides the authored pairs (est-2fdpl transit intact)",
      res1.get("status") == "done" and l1 == ["create|wf:aryh-create:pinned#a0|" + PROV + "/" + MODEL],
      (res1, l1))

# ---- T2: re-entry into an existing titled row: strip, do NOT die rc=2 ----------
r2 = mkrun("aryh-resume")
n2 = node("pinned", provider=PROV, model=MODEL)
seed_row("wf:aryh-resume:pinned#a0")           # convoy-landed row, zero messages
res2 = wf.run_child(META(r2), n2, {"pinned": n2}, "do the work", "", None,
                    skey="wf:aryh-resume:pinned")
l2 = LEDGER.read_text().splitlines()[1:]
check("T2 re-entry drops the creation overrides and runs (falsification: red on base as rc=2)",
      res2.get("status") == "done",
      res2)
check("T2 the seat saw a bare re-entry, not a refused pair",
      l2 == ["resume-bare|wf:aryh-resume:pinned#a0|/"], (l2, res2))
check("T2 the drop is observable: dispatch.warn kind=resume_override_strip",
      bool(warns(r2)), events(r2)[-3:])
check("T2 the strip's probe RESULT rides the attempt record, not only events.jsonl "
      "(est-sy342.101 carry)",
      res2.get("resume_strip") == {"evidence": "row-exists",
                                   "title": "wf:aryh-resume:pinned#a0",
                                   "dropped": ["--provider", "-m"]}, res2)

# ---- T3: the probe fails open on absent evidence --------------------------------
# est-sy342.140 FU-3 (operator ruling): the one-call wrapper
# `_titled_session_row_exists` is deleted — zero production callers on fresh
# main (only these legs; the fold itself reads `_titled_session_row_read`
# directly, wf.py). The legs now go through the live helper and take [0].
bad = HOME / "bad-home"; bad.mkdir()
(bad / "state.db").write_bytes(b"not a sqlite database at all")
check("T3 corrupt db -> evidence unavailable (None), never False",
      wf._titled_session_row_read("wf:x:p#a0", home=bad)[0] is None)
ghost = HOME / "ghost-home"; ghost.mkdir()
check("T3 missing db -> None",
      wf._titled_session_row_read("wf:x:p#a0", home=ghost)[0] is None)
check("T3 empty title -> None", wf._titled_session_row_read("", home=HOME)[0] is None)
check("T3 live db, row absent -> False (creation face keeps the pairs)",
      wf._titled_session_row_read("wf:never#was#a0", home=HOME)[0] is False)

# ---- T4: the probe is EXACT-title: a '#a0' row must not strip a '#a1' creation ---
r4 = mkrun("aryh-attempt")
n4 = node("pinned", provider=PROV, model=MODEL)
seed_row("wf:aryh-attempt:pinned#a0")
res4 = wf.run_child(META(r4), n4, {"pinned": n4}, "do the work", "", None,
                    skey="wf:aryh-attempt:pinned", attempt=1)
l4 = LEDGER.read_text().splitlines()[-1]
check("T4 first creation of '#a1' rides the pair despite a '#a0' row",
      res4.get("status") == "done" and l4 == "create|wf:aryh-attempt:pinned#a1|" + PROV + "/" + MODEL,
      (res4, l4))

# ---- T5: door-first ordering: provider+model pin, existing row -> done ----------
r5 = mkrun("aryh-order")
n5 = node("pinned", provider=PROV, model=MODEL, require_route=True)
seed_row("wf:aryh-order:pinned#a0")
meta5 = META(r5)
check("T5 the #483 door admits the full create face BEFORE any strip",
      wf._spawn_expressibility_refusal({"_run": r5}, n5,
                                       ["hermes", "chat", "-m", MODEL, "--provider", PROV], 1) is None)
res5 = wf.run_child(meta5, n5, {"pinned": n5}, "do the work", "", None,
                    skey="wf:aryh-order:pinned")
check("T5 require_route re-entry neither rc=2-dies nor falsely route_inexpressibles",
      res5.get("status") == "done" and res5.get("error_class") != "route_inexpressible",
      res5)

# ---- T6: unpinned re-entry: byte-identical argv, and no phony drop event ---------
r6 = mkrun("aryh-unpinned")
n6 = node("plain")
seed_row("wf:aryh-unpinned:plain#a0", model="", provider="")
res6 = wf.run_child(META(r6), n6, {"plain": n6}, "do the work", "", None,
                    skey="wf:aryh-unpinned:plain")
check("T6 unpinned re-entry runs and logs NO resume_override_strip",
      res6.get("status") == "done" and not warns(r6), (res6, warns(r6)))

# ---- T7: the fail-closed face, gated on runner-side prior dispatch -----------
# The bead's incident shape: a re-dispatch whose row evidence cannot be read
# — the probed state.db is PRESENT but UNREADABLE (field: a locked read of a
# multi-GB db, est-rxa0z) — must NOT let the pair ride into the deterministic
# rc=2 wall (run 20261208-060751-zap-burn-w58: 3/3 identical attempts). Under
# cure (a) the face closes on the RUNNER'S OWN proof it already dispatched this
# skey: a prior `child` row in the run's spawn-ledger — the exact shape a
# re-drive, runner restart, redrive or the client-gave-up convoy leaves behind
# (T10 builds one from a real first spawn; here the row is the fixture). The
# ghost profile's corrupt db is the unreadable home; the runner home's live db
# answers no-row for the exact title, which alone must NOT rescue the pair
# (T8 law).
ph = HOME / "profiles" / "aryhghost"; ph.mkdir(parents=True)
(ph / "config.yaml").write_text("model:\n  default: example-model-7\n")   # the 'profile gone' guard
(ph / "state.db").write_bytes(b"not a sqlite database at all")
# (est-orcj9.596 hold-2: the row records the dispatched `attempt` — the vouch
# is per EXACT TITLE '{skey}#a{attempt}', and a row without the field proves
# nothing.)
r7 = mkrun("aryh-fail-closed")
(r7 / "spawn-ledger.jsonl").write_text(json.dumps(
    {"ts": "2026-12-09T00:00:00+00:00", "pid": 4242, "role": "child",
     "node": "pinned", "index": None, "skey": "wf:aryh-fail-closed:pinned",
     "purpose": "workflow-runner", "attempt": 0, "started_ns": 1}) + "\n")
n7 = node("pinned", provider=PROV, model=MODEL, profile="aryhghost")
res7 = wf.run_child(META(r7), n7, {"pinned": n7}, "do the work", "", None,
                    skey="wf:aryh-fail-closed:pinned")
l7 = LEDGER.read_text().splitlines()[-1]
check("T7 unreadable evidence ships WITHOUT the pair — fail CLOSED (red on base: pair rides)",
      res7.get("status") == "done" and l7 == "create|wf:aryh-fail-closed:pinned#a0|/",
      (res7, l7))
skip7 = [e for e in events(r7)
         if e.get("event") == "dispatch.warn" and e.get("kind") == "resume_override_strip_skipped"]
check("T7 the death is typed: kind=resume_override_strip_skipped reason=probe-unavailable",
      bool(skip7) and skip7[0].get("reason") == "probe-unavailable"
      and skip7[0].get("title") == "wf:aryh-fail-closed:pinned#a0", skip7)
w7 = warns(r7)
check("T7 the real drop stays observable with its dropped flags",
      bool(w7) and w7[0].get("dropped") == ["--provider", "-m"]
      and w7[0].get("reason") == "probe-unavailable", w7)
check("T7 the fail-closed SKIP carries its probe result on the attempt record too "
      "(est-sy342.101: the cause is not only an events.jsonl fact)",
      res7.get("resume_strip") == {"evidence": "probe-unavailable",
                                   "title": "wf:aryh-fail-closed:pinned#a0",
                                   "dropped": ["--provider", "-m"]}, res7)

# ---- T8: the evidence fold's precedence is its own contract ----------------------
check("T8 fold: unreadable-at-every-candidate-home -> None (the strip face)",
      wf._resume_face_strip_evidence("wf:x:never#a0", bad) is None)
check("T8 fold: missing db is definitive absence, NOT uncertainty (first creation rides)",
      wf._resume_face_strip_evidence("wf:x:never#a0", ghost) is False)
check("T8 fold: a row at ANY readable home is True (re-entry strips)",
      wf._resume_face_strip_evidence("wf:aryh-resume:pinned#a0", ghost) is True)
check("T8 fold: an unreadable home makes the answer None — absence at another home cannot disprove presence behind an unreadable db",
      wf._resume_face_strip_evidence("wf:x:never#a0", bad, runner_home=HOME) is None)

# ---- T9/T10: cure (a) — the closed face is gated on a prior dispatch ----------
def _hold_exclusive(home, hold_s):
    """A REAL transient EXCLUSIVE writer (the est-rxa0z field shape, shrunk): a
    SEPARATE PROCESS holds BEGIN EXCLUSIVE on this home's state.db for hold_s
    wall seconds, then rolls back. Cross-process is mandatory: an in-process
    writer answers immediate SQLITE_LOCKED without ever spending the probe's
    0.5 s busy timeout — that is not the field's lock-wait. Blocks until the
    lock is verifiably held. Returns the Popen; wait() it to join the release."""
    proc = subprocess.Popen(
        [sys.executable, "-c",
         "import sqlite3,sys,time\n"
         "c = sqlite3.connect(sys.argv[1], timeout=60, isolation_level=None)\n"
         "c.execute('begin exclusive')\n"
         "print('LOCKED', flush=True)\n"
         "time.sleep(float(sys.argv[2]))\n"
         "c.execute('rollback')\n"
         "c.close()\n",
         str(Path(home) / "state.db"), str(hold_s)],
        stdout=subprocess.PIPE, text=True)
    if proc.stdout is None or proc.stdout.readline().strip() != "LOCKED":   # held before the caller probes
        raise RuntimeError("lock-holder subprocess died")
    return proc

# T9: the reviewer's probe C — a FIRST CREATION whose probed db is unreadable
# must keep the authored pair (origin/main's face). Unreadable here = the
# ghost profile's corrupt db (T8 law: one unreadable home answers None even when
# another home answers no-row); no spawn-ledger row exists because this run never
# dispatched.
r9 = mkrun("aryh-create-unreadable")
n9 = node("pinned", provider=PROV, model=MODEL, profile="aryhghost")
res9 = wf.run_child(META(r9), n9, {"pinned": n9}, "do the work", "", None,
                    skey="wf:aryh-create-unreadable:pinned")
l9 = LEDGER.read_text().splitlines()[-1]
check("T9 first creation under unreadable evidence KEEPS the pair (red at the ungated head: flag-free create)",
      res9.get("status") == "done"
      and l9 == "create|wf:aryh-create-unreadable:pinned#a0|" + PROV + "/" + MODEL,
      (res9, l9))
_c9 = sqlite3.connect(str(HOME / "state.db"))
_f9 = _c9.execute("select model, provider from sessions where title=?",
                  ("wf:aryh-create-unreadable:pinned#a0",)).fetchone()
_c9.close()
check("T9 the created row froze on the AUTHORED route, not the seat default",
      _f9 == (MODEL, PROV), _f9)
check("T9 a first creation logs no strip and no skipped-gate event",
      not warns(r9) and not [e for e in events(r9)
                             if e.get("kind") == "resume_override_strip_skipped"],
      warns(r9))

# T10: the ruling's second case with a GENUINE prior dispatch. Dispatch 1 is a
# first creation on readable evidence: the pair rides and the production
# ledger_row() call leaves the `child` row. Dispatch 2 hits the same title with
# the runner db under a real EXCLUSIVE lock LONGER than the fold's whole probe
# window (2.0 s): the fold cannot answer, the ledger's child row proves the
# prior dispatch, the face fails CLOSED, and the seat sees a bare re-entry of
# the row dispatch 1 created.
r10 = mkrun("aryh-redispatch")
n10 = node("pinned", provider=PROV, model=MODEL)
res10a = wf.run_child(META(r10), n10, {"pinned": n10}, "do the work", "", None,
                      skey="wf:aryh-redispatch:pinned")
l10a = LEDGER.read_text().splitlines()[-1]
check("T10 dispatch 1 (first creation, readable evidence) rides the pair and leaves a real child row",
      res10a.get("status") == "done"
      and l10a == "create|wf:aryh-redispatch:pinned#a0|" + PROV + "/" + MODEL
      and any(json.loads(x).get("role") == "child"
              and json.loads(x).get("skey") == "wf:aryh-redispatch:pinned"
              for x in (r10 / "spawn-ledger.jsonl").read_text().splitlines()),
      (res10a, l10a))
_lk = _hold_exclusive(HOME, 2.0)
res10b = wf.run_child(META(r10), n10, {"pinned": n10}, "do the work", "", None,
                      skey="wf:aryh-redispatch:pinned")
_lk.wait(timeout=30)
l10b = LEDGER.read_text().splitlines()[-1]
check("T10 re-dispatch of the same title under unreadable evidence drops the pair (bare re-entry, no rc=2)",
      res10b.get("status") == "done"
      and l10b == "resume-bare|wf:aryh-redispatch:pinned#a0|/",
      (res10b, l10b))
_skip10 = [e for e in events(r10) if e.get("event") == "dispatch.warn"
           and e.get("kind") == "resume_override_strip_skipped"]
check("T10 the re-dispatch drop is typed reason=probe-unavailable",
      bool(_skip10) and _skip10[0].get("reason") == "probe-unavailable"
      and _skip10[0].get("title") == "wf:aryh-redispatch:pinned#a0", _skip10)
check("T10 the drop's probe result rides the attempt record, not only events.jsonl "
      "(est-sy342.101 carry)",
      res10b.get("resume_strip") == {"evidence": "probe-unavailable",
                                     "title": "wf:aryh-redispatch:pinned#a0",
                                     "dropped": ["--provider", "-m"]}, res10b)
# Dispatch 3 (hold-2 probe D): attempt=1 under a fresh EXCLUSIVE lock. The
# dispatched title is a NEW string, '{skey}#a1'; the ledger carries only
# '#a0' child rows (attempt 0), so a first creation of '#a1' must KEEP the
# pair and freeze on the authored route — exactly where origin/main keeps it.
# RED at the skey-keyed gate: the '#a0' row vouches, '#a1' ships flag-free.
_lk2 = _hold_exclusive(HOME, 2.0)
res10c = wf.run_child(META(r10), n10, {"pinned": n10}, "do the work", "", None,
                      skey="wf:aryh-redispatch:pinned", attempt=1)
_lk2.wait(timeout=30)
l10c = LEDGER.read_text().splitlines()[-1]
check("T10 attempt=1 under an unreadable face KEEPS the pair (red at the skey-keyed gate: probe D strips #a1)",
      res10c.get("status") == "done"
      and l10c == "create|wf:aryh-redispatch:pinned#a1|" + PROV + "/" + MODEL,
      (res10c, l10c))
_c10 = sqlite3.connect(str(HOME / "state.db"))
_f10 = _c10.execute("select model, provider from sessions where title=?",
                    ("wf:aryh-redispatch:pinned#a1",)).fetchone()
_c10.close()
check("T10 the '#a1' row froze on the AUTHORED route, not the seat default",
      _f10 == (MODEL, PROV), _f10)
check("T10 the OPEN-face dispatch carries no strip stamp at all — honest absence, "
      "not an empty dict, so a reader cannot mistake it for a drop with lost detail",
      "resume_strip" not in res10c, res10c)

# ---- T11: the bounded retry has teeth (est-orcj9.596 item 2; mutation M3) -----
# A lock SHORTER than the retry budget must be survived: 0.8 s exceeds one
# 0.5 s read timeout but ends before the re-read's own expires, so the fold
# answers from the db. Delete the retry (M3) and both legs answer None.
lh = HOME / "lock-home"; lh.mkdir()
_lc = sqlite3.connect(str(lh / "state.db"))
_lc.execute("create table sessions (title text primary key, model text, provider text)")
_lc.execute("insert into sessions values ('wf:x:locked#a0','frozen-era-model','frozen-era-provider')")
_lc.commit(); _lc.close()
# est-sy342.101 (the #900 re-review carry): the leg's PREMISE is that the first
# read TIMED OUT, not that it was refused outright — a refuse (a present-but-not-
# a-database file, a permission error) would skip the retry and still land True
# from another home, and the leg would be measuring its own luck. Wrap the probe
# and record every (answer, wall_seconds) so the retry's teeth are visible: a
# None that spent at least 0.4 s of the 0.5 s busy timeout, then an answer from
# the re-read. (M3 — delete the retry — kills the True; the timing assertion
# kills a retry that only ever fires on instant refuses.)
_probe_log = []
_real_probe = wf._titled_session_row_read
def _probe_recorder(title, home=None):
    _t0 = time.monotonic()
    try:
        r = _real_probe(title, home)
    finally:
        # est-sy342.129 (HOLD FU-2): the fold's single read now answers
        # (exists, transient_failure) — record the EXISTS part and the wall,
        # the leg's premise (a None that spent the busy timeout) unchanged.
        _probe_log.append((r[0], time.monotonic() - _t0))
    return r
wf._titled_session_row_read = _probe_recorder
try:
    _t11 = _hold_exclusive(lh, 0.8)
    _probe_log.clear()
    _ev11 = wf._resume_face_strip_evidence("wf:x:locked#a0", None, runner_home=lh)
    _t11.wait(timeout=30)
    _log11a = list(_probe_log)
    _probe_log.clear()
    _t11b = _hold_exclusive(lh, 0.8)
    _ev11b = wf._resume_face_strip_evidence("wf:x:neverlocked#a0", None, runner_home=lh)
    _t11b.wait(timeout=30)
    _log11b = list(_probe_log)
finally:
    wf._titled_session_row_read = _real_probe
check("T11 the locked read of the ROW leg ACTUALLY TIMED OUT (a None that spent "
      "≥0.4 s of the 0.5 s busy timeout — a refuse would not exercise the retry)",
      any(p[0] is None and p[1] >= 0.4 for p in _log11a), _log11a)
check("T11 the locked read of the NO-ROW leg timed out too (its False is a survived "
      "lock, not a first-pass answer)",
      any(p[0] is None and p[1] >= 0.4 for p in _log11b), _log11b)
check("T11 transient lock (inside the retry budget) answers True from the db, not None (M3 teeth)",
      _ev11 is True, _ev11)
check("T11 the same lock on a no-row title answers False, not None",
      _ev11b is False, _ev11b)

# ---- T12 (hold-2 probe C): the schema-correction re-drive inside run_child ----
# Pinned node on the corrupt-profile db; '#a0' answers without a parseable
# schema (the stub prints plain prose), so run_child re-drives itself at
# attempt=1 — a NEW title on the SAME skey. The '#a0' child row the first
# dispatch left proves the '#a0' dispatch and nothing else: fold-None on
# '#a1' must read as a first creation and the pair rides (origin/main's face).
# RED at the skey-keyed gate: '#a1' ships flag-free and freezes ('', '').
r12 = mkrun("aryh-schema-correct")
n12 = node("pinned", provider=PROV, model=MODEL, profile="aryhghost")
res12 = wf.run_child(META(r12), n12, {"pinned": n12}, "do the work", "",
                     {"type": "object", "required": ["verdict"]},
                     skey="wf:aryh-schema-correct:pinned")
l12 = [x for x in LEDGER.read_text().splitlines() if ":aryh-schema-correct:" in x]
check("T12 the schema-correction re-drive: '#a0' kept the pair (no ledger row at dispatch 1)",
      res12.get("status") == "done"
      and l12[:1] == ["create|wf:aryh-schema-correct:pinned#a0|" + PROV + "/" + MODEL],
      (res12, l12))
check("T12 '#a1' KEEPS the pair — a '#a0' row cannot vouch for a different title (red at the skey-keyed gate)",
      l12[1:] == ["create|wf:aryh-schema-correct:pinned#a1|" + PROV + "/" + MODEL], l12)
_c12 = sqlite3.connect(str(HOME / "state.db"))
_f12 = _c12.execute("select model, provider from sessions where title=?",
                    ("wf:aryh-schema-correct:pinned#a1",)).fetchone()
_c12.close()
check("T12 the '#a1' row froze on the AUTHORED route", _f12 == (MODEL, PROV), _f12)
check("T12 no strip and no skipped-gate event on a first creation",
      not warns(r12) and not [e for e in events(r12)
                              if e.get("kind") == "resume_override_strip_skipped"],
      warns(r12))

# ---- T13: a malformed ledger line must not end the prior-dispatch scan ------
# A line that parses as JSON but is not an object (e.g. '[]') raises
# AttributeError inside the scan today; the outer except stops the WHOLE scan,
# so the valid `child` row behind it is never read and a proven same-title
# re-dispatch wrongly rides the pair. The guard is isinstance(_row, dict).
# RED at the unguarded head: the pair rides.
r13 = mkrun("aryh-malformed-ledger")
(r13 / "spawn-ledger.jsonl").write_text(
    "[]\n" + json.dumps(
    {"ts": "2026-12-09T00:00:00+00:00", "pid": 4243, "role": "child",
     "node": "pinned", "index": None, "skey": "wf:aryh-malformed-ledger:pinned",
     "purpose": "workflow-runner", "attempt": 0}) + "\n")
n13 = node("pinned", provider=PROV, model=MODEL, profile="aryhghost")
res13 = wf.run_child(META(r13), n13, {"pinned": n13}, "do the work", "", None,
                     skey="wf:aryh-malformed-ledger:pinned")
l13 = LEDGER.read_text().splitlines()[-1]
check("T13 scan survives a non-object ledger line: the later child row still vouches (RED unguarded: pair rides)",
      res13.get("status") == "done" and l13 == "create|wf:aryh-malformed-ledger:pinned#a0|/",
      (res13, l13))

# ---- T14 (est-sy342.101 / probe F): a row WITHOUT the attempt field proves ----
# ---- nothing, so the creation pair RIDES the unreadable face. -----------------
# The pre-#900 ledger shape: a `child` row for this skey with no `attempt` key.
# It cannot tell a dispatch of attempt 0 from a dispatch of attempt 3, so it must
# not vouch for the closed face: the pair rides, the era-skewed frozen row
# refuses it (rc=2), and the typed death costs ONE spawn. RED under the mutation
# `_row.get("attempt", attempt) == attempt` (a legacy row vouches): the face
# fails CLOSED, the seat sees `resume-bare|...#a0|/`, and the run ends `done`
# instead of refusing. RED at origin/main on the class: the refusal was
# error_class=unknown, an unexplained crash, when it is the deterministic twin of
# the #483 CREATE-face refusal — the session already froze its route, so the
# authored pin cannot ride this argv, whatever the attempt.
r14 = mkrun("aryh-legacy-row")
n14 = node("pinned", provider=PROV, model=MODEL)
seed_row("wf:aryh-legacy-row:pinned#a0")       # frozen on an older era's route
(r14 / "spawn-ledger.jsonl").write_text(json.dumps(
    {"ts": "2026-12-09T00:00:00+00:00", "pid": 4244, "role": "child",
     "node": "pinned", "index": None, "skey": "wf:aryh-legacy-row:pinned",
     "purpose": "workflow-runner"}) + "\n")    # NO attempt key: proves nothing
_lk14 = _hold_exclusive(HOME, 2.0)             # the db is unreadable right now
res14 = wf.run_child(META(r14), n14, {"pinned": n14}, "do the work", "", None,
                     skey="wf:aryh-legacy-row:pinned")
_lk14.wait(timeout=30)
l14 = [x for x in LEDGER.read_text().splitlines() if "aryh-legacy-row" in x]
check("T14 the no-attempt-field row does NOT vouch: the pair rides into the seat's "
      "rc=2 refusal (RED under .get(\"attempt\", attempt))",
      l14 == ["REFUSED-rc2|wf:aryh-legacy-row:pinned#a0|" + PROV + "/" + MODEL],
      (res14, l14))
check("T14 the refusal is a TYPED terminal death (RED at origin/main: unknown)",
      res14.get("status") == "failed"
      and res14.get("error_class") == "route_inexpressible"
      and "Resume retains gateway session policy" in (res14.get("error") or ""),
      res14)
check("T14 one spawn, no ladder: the refusal does not change between attempts, so "
      "re-driving only burns the attempt cap on the same wall",
      len(l14) == 1 and "route_inexpressible" not in wf._RETRYABLE_CLASSES
      and "route_inexpressible" not in wf._BOUNDED_RETRY_CLASSES, (l14,))
check("T14 the open face logged no strip: the pair never left the argv",
      not any(e.get("kind") in ("resume_override_strip",
                                "resume_override_strip_skipped")
              for e in events(r14))
      and "resume_strip" not in res14, events(r14)[-3:])

# ---- T15 (est-sy342.101): a strip on a spawn that DIES reaches the dead-letter
# attempts_log entry, not just the return dict and events.jsonl. The readable face
# answers row-exists, so the pair is stripped and the seat (a freeze-law seat on a
# re-entry) dies rc=1 for its own reason. RED under R-fold (the fold line removed in
# _attempt_counts): the record and the event still carry the stamp, the ledger does
# not, and a postmortem read of run.json alone loses the reason the pair vanished.
r15 = mkrun("aryh-strip-die")
n15 = node("pinned", provider=PROV, model=MODEL)
seed_row("wf:aryh-strip-die:pinned#a0")
res15 = wf.run_child(META(r15), n15, {"pinned": n15}, "do the work", "", None,
                     skey="wf:aryh-strip-die:pinned")
check("T15 the stripped spawn dies on its own rc, so the attempt is banked",
      res15.get("status") == "failed"
      and LEDGER.read_text().splitlines()[-1]
      == "resume-bare|wf:aryh-strip-die:pinned#a0|/", res15)
# `_attempt_counts` builds the dict the ledger writes as ONE entry of the node's
# attempts_log (wf.py: every append site spreads `**_attempt_counts(run, r)`), so
# calling it on the dead record pins the fold at the same boundary the ledger reads.
_ae15 = wf._attempt_counts(r15, res15)
check("T15 the fold reaches the attempt's ledger entry: the dead attempt names the strip "
      "cause, not only the event log (RED under R-fold)",
      _ae15.get("resume_strip") == {
          "evidence": "row-exists", "title": "wf:aryh-strip-die:pinned#a0",
          "dropped": ["--provider", "-m"]}, _ae15)
_ctrl15 = wf._attempt_counts(r15, {k: v for k, v in res15.items() if k != "resume_strip"})
check("T15 the fold is ADDITIVE: the same dead record without the stamp yields exactly the "
      "counters it yields with it, so the est-ij0 honest absence (no zeros, unknown api "
      "counter stays None) is untouched by the new key",
      {k: v for k, v in _ae15.items() if k != "resume_strip"} == _ctrl15, (_ae15, _ctrl15))

# ---- C: the classifier rung, pinned at the capture level ----------------------
_c2, _m2 = wf._classify_rc_output(
    "Error: Resume retains gateway session policy; creation overrides are "
    "unsupported on resume. -m/--model, --provider differ from this session's "
    "launch: resume without them and use /model after resuming to switch.")
check("C the rc=2 refusal sentence types route_inexpressible (RED at origin/main: unknown)",
      _c2 == "route_inexpressible" and "Error:" in (_m2 or ""), (_c2, _m2))
# The refusal obeys the SAME trailing-block law as the disconnect pair (the legs
# that pin the quote-and-outrank shape live with them, in
# tests/test_viewer_disconnect_orcj9129.py).

print("EXIT " + ("0" if ok else "1"))
sys.exit(0 if ok else 1)
