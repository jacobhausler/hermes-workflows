#!/usr/bin/env python3
"""est-sy342.123 FU2 (heavy half): the skip-ledger cross-name pin over every
shipped example arm — THIS file is the heavy (release/review) half; see
test_skip_ledger_examples_light_sy342_123.py for the basics/build half. (the #927 re-review: the committed dynamic leg drove
only submit-pr's happy path, so a wrong cross-name on the other four
examples or on submit-pr's halt/red arm passed every leg).

For every examples/**/*.json that carries ledger declarations
(`alternate_validation` / `skip_ok`): every arm drive (fake-child answers
chosen so each declared pair is driven from both sides) must close
WORKFLOW_DONE with only PAID rows on the run.done line — and every arm that
ever appears as a PAID row gets one MUTATION drive: its justification is
replaced by a wrong cross-name (a node that provably never goes green in
that drive — a cascade-dead member of the pruned arm; when the drive has
none, the key is simply removed), and the drive must go RED skip_unvalidated
naming exactly the mutated arms. The coverage leg pins every declared arm of
every file was mutated at least once, so an example that gains an arm (or a
new example gains declarations) without a drive goes red HERE, not silently.

Engine-driven on tests/fake; gates keep their `when` (1 s wait gates where
live — no release is performed); operator/machine gates WITHOUT a `when` are
never ledger subjects and become echo commits (the only speed change; the
ledger reads topology + states only).

Run: python3 tests/test_skip_ledger_examples_heavy_sy342_123.py  (exit code is the verdict)
"""
import ast, json, os, shutil, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PLUGIN = HERE.parent
sys.path.insert(0, str(PLUGIN))
import wfcommon  # noqa: E402

_SIBLING = HERE / "test_skip_ledger_examples_light_sy342_123.py"

HOME = Path(tempfile.mkdtemp(prefix="wf-sy342-123-hv-"))
RUNS = HOME / "workflows"
RUNS.mkdir()
FAKE = HERE / "fake"
ENV = {**os.environ, "HERMES_HOME": str(HOME), "WF_RUNS_ROOT": str(RUNS),
       "WF_HERMES_BIN": str(FAKE),
       "PATH": f"{FAKE.parent}:{os.environ.get('PATH', '')}"}
PY = sys.executable
FAILS = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail and not cond else ""))
    if not cond:
        FAILS.append(name)


def fresh(run_id, nodes):
    r = RUNS / run_id
    shutil.rmtree(r, ignore_errors=True)
    for d in ("nodes", "gates", "logs"):
        (r / d).mkdir(parents=True)
    (r / "graph.json").write_text(json.dumps({"name": "t", "nodes": nodes}))
    (r / "run.json").write_text(json.dumps({"name": "t", "hermes_bin": str(FAKE),
                                            "concurrency": 4, "node_timeout": 30,
                                            "retry_backoff": [0.05, 0.05],
                                            "started": "2026-12-10T00:00:00+00:00",
                                            "owner": "test"}))
    return r


def run_runner(r, timeout=120):
    return subprocess.run([PY, str(PLUGIN / "wf.py"), "run", r.name], env=ENV,
                          capture_output=True, text=True, timeout=timeout).stdout.strip()


def events(r):
    p = r / "events.jsonl"
    if not p.exists():
        return []
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()]


def blocked(r):
    return [e for e in events(r)
            if e.get("event") == "run.blocked" and e.get("error_class") == "skip_unvalidated"]


def done_line(r):
    return [e for e in events(r) if e.get("event") == "run.done"]


def status(r):
    return wfcommon.run_state(r, telemetry=False)


def rec(r, nid):
    p = r / "nodes" / f"{nid}.json"
    return json.loads(p.read_text()) if p.exists() else {}


# ---- discovery: every shipped example that carries ledger declarations ----
_EX = {}
for _rel in sorted(str(p.relative_to(PLUGIN)) for p in (PLUGIN / "examples").rglob("*.json")):
    try:
        g = json.loads((PLUGIN / _rel).read_text())
    except (OSError, ValueError):
        continue
    ns = g.get("nodes") if isinstance(g, dict) else None
    if isinstance(ns, list) and any(
            isinstance(n, dict) and ("alternate_validation" in n or "skip_ok" in n)
            for n in ns):
        _EX[_rel] = ns

# (rel, tag, answers) — per-agent-id JSON answers; every other agent answers
# {"ok": true}. Each declared pair is driven from both sides of its predicate,
# so every arm appears as a pruned (paid) row in at least one drive.
DRIVES = [
    ("examples/release/issue-to-pr.workflow.json", "i2p-work-clean",
     {"intake": {"actionable": True}, "verify": {"verdict": "clean"}}),
    ("examples/release/issue-to-pr.workflow.json", "i2p-work-regressed",
     {"intake": {"actionable": True}, "verify": {"verdict": "regressed"}}),
    ("examples/release/issue-to-pr.workflow.json", "i2p-halt",
     {"intake": {"actionable": False}}),
    ("examples/release/release-lifecycle.workflow.json", "rls-go-consistent",
     {"preflight": {"proceed": True}, "verify": {"verdict": "verified"}}),
    ("examples/release/release-lifecycle.workflow.json", "rls-go-drift",
     {"preflight": {"proceed": True}, "verify": {"verdict": "drift"}}),
    ("examples/release/release-lifecycle.workflow.json", "rls-halt",
     {"preflight": {"proceed": False}}),
    ("examples/release/submit-pr.workflow.json", "spr-ok-green",
     {"preflight": {"ok": True}, "validate": {"verdict": "green"}}),
    ("examples/release/submit-pr.workflow.json", "spr-halt",
     {"preflight": {"ok": False}}),
    ("examples/release/submit-pr.workflow.json", "spr-red",
     {"preflight": {"ok": True}, "validate": {"verdict": "red"}}),
    ("examples/review/escalation-ladder.workflow.json", "esc-verified",
     {"verify": {"verdict": "verified"}}),
    ("examples/review/escalation-ladder.workflow.json", "esc-failed",
     {"verify": {"verdict": "failed"}}),
]

def variant(src_nodes, ans):
    """The reviewer probe's transformation, as a loop body: topology, `when`,
    `on_skip`, `after_partial`, `order_only`, echo outputs and the two ledger keys verbatim
    (`order_only` and agent `schema` dropped — ordering/shape, not reach); agent goals become fake-child JSON answers; WHEN-carrying
    gates become 1 s wait gates (a live arm must close, never answer);
    gates without a `when` are never ledger subjects -> echo commits (speed,
    not shape: the ledger reads topology + states). Live when-arms get a 0.2 s
    timer release (the r2 probe's shape with a shorter fuse: the suite stays
    well inside the CI per-file hang bound)."""
    nodes = []
    for n in src_nodes:
        m = {k: v for k, v in n.items()
             if k in ("id", "type", "after", "when", "on_skip", "after_partial",
                      "output", "alternate_validation", "skip_ok")}
        if n["type"] == "agent":
            m["goal"] = "JSON:" + json.dumps(ans.get(n["id"], {"ok": True}))
            m["timeout"] = 60
        elif n["type"] == "gate":
            if n.get("when") is None:
                m.update(type="echo")
                m.setdefault("output", {"gate": "auto"})
            else:
                m["wait"] = {"wait_s": 0.2}
        nodes.append(m)
    return nodes


covered = set()
for _rel, _tag, _ans in DRIVES:
    _base = variant(_EX[_rel], _ans)
    r = fresh(f"fu2-{_tag}", _base)
    out = run_runner(r)
    _d = done_line(r)
    rows = [x for x in ((_d[0].get("skip_ledger") or []) if _d else [])]
    check(f"FU2 drive {_tag}: shipped example closes WORKFLOW_DONE with only PAID rows",
          out.startswith("WORKFLOW_DONE") and all(x.get("ok") for x in rows)
          and not blocked(r) and status(r)["status"] == "done",
          out[-160:] + str(rows)[:200])
    if not out.startswith("WORKFLOW_DONE"):
        continue
    st = status(r)
    dead = sorted(nid for nid, v in st["nodes"].items()
                  if v["status"] == "skipped"
                  and (rec(r, nid).get("output") or {}).get("skipped") == "all deps pruned")
    new_rows = [x for x in rows if (_rel, x["pruned"]) not in covered]
    for x in new_rows:
        covered.add((_rel, x["pruned"]))
    if not new_rows:
        continue
    _mut = variant(_EX[_rel], _ans)
    _why = {}
    for x in new_rows:
        node = next(n for n in _mut if n["id"] == x["pruned"])
        cand = [c for c in dead if c != x["pruned"]]
        node.pop("alternate_validation", None)
        node.pop("skip_ok", None)
        if cand:
            node["alternate_validation"] = cand[0]
            _why[x["pruned"]] = f"cross-named to `{cand[0]}`"
        else:
            _why[x["pruned"]] = "declaration removed"
    r2 = fresh(f"fu2-{_tag}-mut", _mut)
    out2 = run_runner(r2)
    b2 = blocked(r2)
    got = {x.get("pruned"): x for x in ((b2[0].get("skip_ledger") or []) if b2 else [])}
    for x in new_rows:
        check(f"FU2 mutation {_tag}/{x['pruned']}: wrong justification ({_why[x['pruned']]}) "
              "goes RED skip_unvalidated naming it",
              out2.startswith("WORKFLOW_FAILED") and x["pruned"] in got
              and not got[x["pruned"]].get("ok"), out2[-160:] + str(got)[:240])

_ours = {rel for rel, _t, _a in DRIVES}
expected = {(_rel, n["id"]) for _rel, ns in _EX.items() if _rel in _ours for n in ns
            if isinstance(n, dict) and ("alternate_validation" in n or "skip_ok" in n)}
missing = sorted(f"{a}#{b}" for (a, b) in (expected - covered))
check("FU2 coverage: every declared arm of every shipped example appeared as a PAID row and was mutated",
      not missing, ",".join(missing))
check("FU2 discovery: every driven file carries ledger declarations, and every declared "
      f"arm of OUR six files is mutated by this or its sibling file.",
      _ours <= set(_EX), str(sorted(_ours - set(_EX))))

# ---- est-sy342.131 FU-4: the sibling's drives, read by AST (importing it would
# RUN it), so coverage is pinned against BOTH halves at once. The leg above
# scopes `expected` to this file's own drives, so an example that gained ledger
# declarations without any drive grew `_EX` silently and every leg stayed green.
_DRIVEN_KEYS = "DRIVES"


def _driven_by(path):
    try:
        body = ast.parse(path.read_text()).body
    except (OSError, ValueError):
        return set()
    for node in body:
        if isinstance(node, ast.Assign) and any(
                getattr(t, "id", None) == _DRIVEN_KEYS for t in node.targets):
            return {row[0] for row in ast.literal_eval(node.value)}
    return set()


_UNION = _ours | _driven_by(_SIBLING)
check("FU-4 coverage: set(_EX) EQUALS the union of the light and heavy driven sets — an "
      "example that gains ledger declarations cannot join the declared set undriven, and no "
      "drive may name a file that carries no declarations",
      set(_EX) == _UNION,
      f"undriven={sorted(set(_EX) - _UNION)} undeclared={sorted(_UNION - set(_EX))}")

# ---- est-sy342.142 item 3: the docstring drift the review found (the split left
# both halves quoting the pre-split file, and the heavy file calling itself the
# light (basics+build) halves). The leg reads this file's OWN docstring, so the
# wording cannot drift again without a red line.
_self = Path(__file__).name
_doc = Path(__file__).read_text(encoding="utf-8").split(chr(34) * 3)[1]
check("FU-3 docstring: the Run: line of this file's own docstring names this file, and "
      "the half it claims is the half this file IS (never the pre-split file, never the "
      "other half)",
      f"Run: python3 tests/{_self}" in _doc and "heavy (release/review) half" in _doc
      and "test_skip_ledger_examples_sy342_123.py" not in _doc,
      f"file={_self} run_line={[l for l in _doc.splitlines() if l.startswith('Run:')][0]}")

# ---- est-sy342.142 item 1 (from #958's FU-6 face): the scratch this test makes,
# this test un-makes. FU-6 fixed only the file it named, so a green run of this
# one still left wf-sy342-123-hv-* in TMPDIR forever, one tree per run, on every machine
# that runs the suite. The leg runs AFTER the removal, so a file that stops
# cleaning reds HERE - the fan42 pattern from that PR, at the acceptance the
# bead asks for.
shutil.rmtree(HOME, ignore_errors=True)
check("FU-6 hygiene: the test's own wf-sy342-123-hv-* scratch is gone at exit",
      not HOME.exists(), str(HOME))

print(f"TOTAL {len(FAILS)} FAILS {len(FAILS)}")
sys.exit(1 if FAILS else 0)
