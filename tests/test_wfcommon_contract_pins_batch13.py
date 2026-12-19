"""est-k2ekt sweep-c: batch-13 direct contract pins for `wfcommon.open_rework_faces`
and `wfcommon.rework_carrier_ids` — the ONE terminal predicate both readers share
(the runner's pass in wf.py and the status read model in wfcommon) for rework-loop
faces: an open face still owes its round and is never `done` (#790 review MF3a),
and an amend that removes a carrier's `rework` key orphans its face so the run the
runner closed stays `done` instead of respawning forever (#795 review MF1).
Measured ZERO direct test references in the 219-public-callable census of
wfcommon.py vs tests/ (18 zero-ref at d4ca325, after batch-12 pinned
event_has_class + latest_gate_close_event).
Pins: rework_carrier_ids returns the ids of nodes whose `rework` value is a dict
only — no key, None, True, a string or a non-dict node entry is skipped — and an
amend that drops the key drops the carrier. open_rework_faces returns [] for a
missing run dir or no face dir (never raises), returns only `*.json` faces whose
stem is a CURRENT carrier in sorted path order, ignores amend-orphan faces the
current graph no longer declares, and ignores non-.json files.
Notice lives here, not in AGENTS.md: the docs hint-cap (test_docs_hint_cap_73c)
caps that file at 32,000 chars and any addition is born-red. Batch-12 house
shape, batch-3..12 precedent. Stdlib, serial, auto-discovered by scripts/suite.py;
zero production lines touched.
"""
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + "/..")
import wfcommon as W

fails = 0


def check(label, cond):
    global fails
    print(("PASS " if cond else "FAIL ") + label)
    fails += 0 if cond else 1


# ---- rework_carrier_ids: the carrier scope -------------------------------
nodes = [
    {"id": "review", "rework": {"max_iters": 2}},
    {"id": "fix", "rework": {}},
    {"id": "plain"},
    {"id": "flag", "rework": True},
    {"id": "none", "rework": None},
    {"id": "text", "rework": "yes"},
    "not-a-node",
    None,
]
ids = W.rework_carrier_ids(nodes)
check(
    "rework_carrier_ids: returns a set of ids for nodes whose rework value is a dict",
    isinstance(ids, set) and ids == {"review", "fix"},
)
check(
    "rework_carrier_ids: no key and non-dict rework values (True/None/string) are not carriers",
    not ({"plain", "flag", "none", "text"} & ids),
)
check(
    "rework_carrier_ids: non-dict node entries are skipped, never a raise",
    W.rework_carrier_ids(["x", None, 5]) == set(),
)
check(
    "rework_carrier_ids: an amend that removes the rework key drops the carrier (same id)",
    W.rework_carrier_ids([{"id": "review", "rework": {"max_iters": 2}}]) == {"review"}
    and W.rework_carrier_ids([{"id": "review"}]) == set(),
)

# ---- open_rework_faces: scoped to CURRENT carriers -----------------------
base = tempfile.mkdtemp(prefix="wf-batch13-")


def mkface(run_name, names=(), extra=()):
    rd = os.path.join(base, run_name)
    fd = os.path.join(rd, "rework")
    os.makedirs(fd, exist_ok=True)
    for n in names:
        with open(os.path.join(fd, n), "w", encoding="utf-8") as f:
            f.write('{"phase": "fixing"}')
    for n in extra:
        with open(os.path.join(fd, n), "w", encoding="utf-8") as f:
            f.write("x")
    return rd


check(
    "open_rework_faces: [] for a missing run dir — never a raise",
    W.open_rework_faces(os.path.join(base, "absent"), [{"id": "review", "rework": {}}]) == [],
)

rd_empty = os.path.join(base, "no-face-dir")
os.makedirs(rd_empty, exist_ok=True)
check(
    "open_rework_faces: [] when the run has no rework face dir",
    W.open_rework_faces(rd_empty, [{"id": "review", "rework": {}}]) == [],
)

rd1 = mkface("one-carrier", ("review.json",))
faces = W.open_rework_faces(rd1, [{"id": "review", "rework": {"max_iters": 1}}, {"id": "plain"}])
check(
    "open_rework_faces: returns the face path for a CURRENT carrier",
    len(faces) == 1
    and os.path.basename(str(faces[0])) == "review.json"
    and os.path.dirname(str(faces[0])) == os.path.join(rd1, "rework"),
)

rd2 = mkface("two-carriers", ("zeta.json", "alpha.json"))
faces2 = W.open_rework_faces(rd2, [
    {"id": "zeta", "rework": {}},
    {"id": "alpha", "rework": {"max_iters": 3}},
])
check(
    "open_rework_faces: sorted path order across declared carriers",
    [os.path.basename(str(fp)) for fp in faces2] == ["alpha.json", "zeta.json"],
)

check(
    "open_rework_faces: an amend-orphan face (carrier no longer declared) is NOT open work",
    W.open_rework_faces(rd1, [{"id": "review"}, {"id": "plain"}]) == []
    and W.open_rework_faces(rd1, []) == [],
)
check(
    "open_rework_faces: a non-dict rework value does not scope its face (same table as rework_carrier_ids)",
    W.open_rework_faces(rd1, [{"id": "review", "rework": True}]) == [],
)

rd3 = mkface("noise", ("review.json",), extra=("review.json.tmp", "notes.txt", "plain.json"))
check(
    "open_rework_faces: non-.json files are ignored and a face for an undeclared node is not open work",
    [os.path.basename(str(fp)) for fp in W.open_rework_faces(rd3, [{"id": "review", "rework": {}}])]
    == ["review.json"],
)

shutil.rmtree(base, ignore_errors=True)
print(f"{'FAILED' if fails else 'OK'}: {fails} failure(s)")
sys.exit(1 if fails else 0)
