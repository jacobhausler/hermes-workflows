#!/usr/bin/env python3
"""est-kuzx6 sweep-c batch-25: direct contract pins for five one-ref wfcommon
helpers at 078ac936: `wfcommon.require_route_effective`,
`wfcommon.graph_revision_for_snapshot`, `wfcommon.read_held_face`,
`wfcommon.runner_lock_held` and `wfcommon.fan_replay_roster`.

Measured in the 292-public-function census of wfcommon.py vs tests/ at 078ac936
(0 zero-ref, after batch-24 pinned the last eight): these five are the
lowest-count public functions whose single mention in tests/ is a comment (zero
behavioral witness).

Pins: require_route_effective reads the route-precedence grammar: the node's own
`require_route` key wins in both directions, else graph `defaults.require_route`,
else True only when the node pins an explicit `model` (a node that pins nothing
has nothing to hold); values are bool-coerced; graph None, absent defaults or
None defaults fall back to the model rule. graph_revision_for_snapshot answers
`<rows>:<sha16>` (sha16 = sha256 of the exact bytes, 16 hex) for a runner-loadable
graph snapshot: a missing, empty or blank-only amends.jsonl answers
`0:<sha16>`; non-bytes data answers None; rows is the count of NON-EMPTY lines
and only the LAST line decides — a legacy row with a dict `new` lands when the
bytes parse to that graph (the content comparison, so another encoding of the
same graph still lands and a different graph answers None), a delta-v1 row lands
only when fmt == "delta-v1" and its string new_sha equals graph_content_sha of
the bytes; malformed JSON, a non-dict last row, an unlanded row, a delta row
without the fmt (or a non-string digest), bytes that do not parse on the delta
path and an OSError reading the ledger all answer None. read_held_face answers
the held face {since, _def = efp(byid, gate), fp_rule_version} only when
gates/<id>.held.json carries an efp-valid `_def` (current fp_rule_version or a
legacy unstamped record) and a non-negative finite real `since` (bool, negative,
str and inf answer None); absent file, malformed JSON and a stale `_def` (the
gate def moved) answer None; the pass-through legs: `watch` is kept only for a
dict whose blocked_since is a valid epoch, strikes an int >= 0 (bool rejected,
absent -> 0) and not settled; `expired` is True only for JSON true. runner_lock_held
is the bool view of runner_lock_state: False only for free or wedged, True for
busy and eacces; a missing runner.lock and a present-unheld lock read False (and
the read creates no file — no-litter), a real live flock holder reads True, and
the lock reads free again once the holder exits. fan_replay_roster answers a
static `fanout.items` list as-is; `items_from` resolves only a non-empty string
ref whose root names a node in byid, reads the producer through node_rec and
answers the dotted path via resolve_ref only when the producer is committed
(done or partial) and the resolved answer is a list; absent/non-dict fanout, a
missing or non-str/empty ref, an unknown root, a missing/running/failed/skipped/
stale-efp record, and a missing or non-list answer all answer None.

Notice lives here, not in AGENTS.md: the docs hint-cap (test_docs_hint_cap_73c)
caps that file at 32,000 chars and any addition is born-red. Batch-24 house
shape, batch-3..24 precedent. Stdlib, serial, auto-discovered by
scripts/suite.py; zero production lines touched.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + "/..")
import wfcommon as W

fails = 0


def check(label, cond, *_diagnostic):
    global fails
    print(("PASS " if cond else "FAIL ") + label)
    if not cond and _diagnostic:
        print("    diag:", repr(_diagnostic)[:400])
    fails += 0 if cond else 1


_TMP = tempfile.mkdtemp(prefix="wfb25-")

try:
    # ---- require_route_effective --------------------------------------------
    R = W.require_route_effective
    check("require_route_effective: a node pinning an explicit model defaults True",
          R({"id": "n", "model": "m"}) is True)
    check("require_route_effective: a node pinning nothing has nothing to hold -> False",
          R({"id": "n"}) is False and R({}) is False and R({"model": ""}) is False)
    check("require_route_effective: the node key wins in both directions",
          R({"model": "m", "require_route": False}) is False
          and R({"require_route": True}) is True)
    check("require_route_effective: a node key also beats the graph default",
          R({"model": "m", "require_route": False},
            {"defaults": {"require_route": True}}) is False
          and R({"require_route": True},
                {"defaults": {"require_route": False}}) is True)
    check("require_route_effective: the graph default applies when the node sets no key",
          R({"model": "m"}, {"defaults": {"require_route": False}}) is False
          and R({}, {"defaults": {"require_route": True}}) is True)
    check("require_route_effective: absent/None defaults fall back to the model rule",
          R({"model": "m"}, {"defaults": {}}) is True
          and R({"model": "m"}, {"defaults": None}) is True
          and R({"model": "m"}, {}) is True
          and R({}, {"defaults": {}}) is False)
    check("require_route_effective: values are bool-coerced",
          R({"require_route": 1}) is True
          and R({"require_route": 0}) is False
          and R({"require_route": "yes"}) is True)

    # ---- graph_revision_for_snapshot ----------------------------------------
    def _sha16(data):
        return hashlib.sha256(data).hexdigest()[:16]

    def _rev_dir(name, graph=None, rows=None, raw=None):
        rd = Path(_TMP) / name
        rd.mkdir(parents=True)
        if graph is not None:
            (rd / "graph.json").write_text(json.dumps(graph))
        if raw is not None:
            (rd / "amends.jsonl").write_bytes(raw)
        elif rows is not None:
            (rd / "amends.jsonl").write_text(
                "".join(json.dumps(r) + "\n" for r in rows))
        return rd

    g0 = {"name": "g", "nodes": []}
    g1 = {"name": "g", "nodes": [{"id": "a", "type": "agent"}]}
    data = json.dumps(g0, indent=2).encode()
    other_enc = json.dumps(g0, separators=(",", ":")).encode()

    nd = _rev_dir("rev-noledger", graph=g0)
    check("graph_revision_for_snapshot: a missing ledger answers 0:<sha16 of the exact bytes>",
          W.graph_revision_for_snapshot(nd, data) == "0:" + _sha16(data),
          W.graph_revision_for_snapshot(nd, data))
    check("graph_revision_for_snapshot: non-bytes data answers None whatever the ledger",
          W.graph_revision_for_snapshot(nd, "not-bytes") is None
          and W.graph_revision_for_snapshot(nd, None) is None)
    check("graph_revision_for_snapshot: an empty or blank-only ledger answers 0:<sha16>",
          W.graph_revision_for_snapshot(_rev_dir("rev-empty", raw=b""), data)
          == "0:" + _sha16(data)
          and W.graph_revision_for_snapshot(_rev_dir("rev-blank", raw=b"\n \t\n"), data)
          == "0:" + _sha16(data))
    check("graph_revision_for_snapshot: a malformed or non-dict last row answers None",
          W.graph_revision_for_snapshot(_rev_dir("rev-badjson", raw=b"{bad\n"), data)
          is None
          and W.graph_revision_for_snapshot(_rev_dir("rev-strrow", raw=b'"row"\n'), data)
          is None)
    check("graph_revision_for_snapshot: a legacy row lands on the GRAPH, not the encoding",
          W.graph_revision_for_snapshot(
              _rev_dir("rev-legacy", rows=[{"at": "t", "old": {}, "new": g0}]), data)
          == "1:" + _sha16(data)
          and W.graph_revision_for_snapshot(
              _rev_dir("rev-legacy-enc", rows=[{"at": "t", "old": {}, "new": g0}]),
              other_enc) == "1:" + _sha16(other_enc))
    check("graph_revision_for_snapshot: a legacy row naming another graph answers None",
          W.graph_revision_for_snapshot(
              _rev_dir("rev-legacy-miss", rows=[{"at": "t", "old": {}, "new": g1}]), data)
          is None)
    nsha = W.graph_content_sha(g0)
    check("graph_revision_for_snapshot: a delta-v1 row lands on new_sha == graph_content_sha of the bytes",
          W.graph_revision_for_snapshot(
              _rev_dir("rev-delta", rows=[{"at": "t", "fmt": "delta-v1", "new_sha": nsha}]),
              data) == "1:" + _sha16(data))
    check("graph_revision_for_snapshot: a delta row with another digest, a non-string digest or without the fmt answers None",
          W.graph_revision_for_snapshot(
              _rev_dir("rev-delta-miss",
                       rows=[{"at": "t", "fmt": "delta-v1", "new_sha": "0" * 16}]), data)
          is None
          and W.graph_revision_for_snapshot(
              _rev_dir("rev-delta-int",
                       rows=[{"at": "t", "fmt": "delta-v1", "new_sha": 5}]), data) is None
          and W.graph_revision_for_snapshot(
              _rev_dir("rev-delta-nofmt", rows=[{"at": "t", "new_sha": nsha}]), data)
          is None)
    check("graph_revision_for_snapshot: rows counts non-empty lines and the LAST row decides",
          W.graph_revision_for_snapshot(
              _rev_dir("rev-2rows", rows=[{"at": "a", "old": {}},
                                          {"at": "b", "old": {}, "new": g0}]), data)
          == "2:" + _sha16(data)
          and W.graph_revision_for_snapshot(
              _rev_dir("rev-2rows-miss", rows=[{"at": "a", "old": {}, "new": g0},
                                               {"at": "b", "old": {}}]), data) is None)
    rd_os = Path(_TMP) / "rev-oserr"
    rd_os.mkdir(parents=True)
    (rd_os / "amends.jsonl").mkdir()
    check("graph_revision_for_snapshot: unparsable bytes on the delta path and an OSError ledger answer None",
          W.graph_revision_for_snapshot(
              _rev_dir("rev-delta-bytes",
                       rows=[{"at": "t", "fmt": "delta-v1", "new_sha": nsha}]),
              b"\xff\xfe") is None
          and W.graph_revision_for_snapshot(rd_os, data) is None)

    # ---- read_held_face -----------------------------------------------------
    hr = Path(_TMP) / "held-run"
    (hr / "gates").mkdir(parents=True)
    gate = {"id": "g1", "type": "gate", "question": "q"}
    byid = {"g1": gate}
    hfile = hr / "gates" / "g1.held.json"
    def_efp = W.efp(byid, gate)

    def _put(**kw):
        doc = {"since": 1700000000.5, "_def": def_efp,
               "fp_rule_version": W.FP_RULE_VERSION}
        doc.update(kw)
        hfile.write_text(json.dumps(doc))

    def _plain_face(**kw):
        face = {"since": 1700000000.5, "_def": def_efp,
                "fp_rule_version": W.FP_RULE_VERSION}
        face.update(kw)
        return face

    check("read_held_face: no held file answers None",
          W.read_held_face(hr, gate, byid) is None)
    _put()
    check("read_held_face: a current-efp face answers the held face",
          W.read_held_face(hr, gate, byid) == _plain_face())
    hfile.write_text(json.dumps({"since": 1700000000.5, "_def": def_efp}))
    check("read_held_face: a legacy face without fp_rule_version is accepted and stamped with the current rule",
          W.read_held_face(hr, gate, byid) == _plain_face())
    _put(since=0)
    check("read_held_face: since 0 is a valid epoch",
          W.read_held_face(hr, gate, byid) == _plain_face(since=0))
    for _bad in (-1, True, "1700000000", float("inf"), -0.5):
        _put(since=_bad)
        check("read_held_face: a non-epoch since answers None (%r)" % (_bad,),
              W.read_held_face(hr, gate, byid) is None)
    _put(_def="deadbeef")
    check("read_held_face: a stale _def answers None",
          W.read_held_face(hr, gate, byid) is None)
    _put()
    moved = {**gate, "question": "q2"}
    check("read_held_face: the same held file answers the gate def it names, and None once the def moves",
          W.read_held_face(hr, gate, {"g1": gate}) == _plain_face()
          and W.read_held_face(hr, moved, {"g1": moved}) is None)
    _put(watch={"blocked_since": 1699999999.0, "strikes": 2})
    check("read_held_face: a valid watch block passes through",
          W.read_held_face(hr, gate, byid)
          == _plain_face(watch={"blocked_since": 1699999999.0, "strikes": 2}))
    _put(watch={"blocked_since": 1699999999.0})
    check("read_held_face: an absent strikes count defaults to 0",
          W.read_held_face(hr, gate, byid)
          == _plain_face(watch={"blocked_since": 1699999999.0, "strikes": 0}))
    for _w in ({"blocked_since": 1699999999.0, "strikes": 2, "settled": True},
               {"blocked_since": "bad", "strikes": 2},
               {"blocked_since": 1699999999.0, "strikes": -1},
               {"blocked_since": 1699999999.0, "strikes": True},
               {"blocked_since": -1, "strikes": 2},
               "not-a-dict"):
        _put(watch=_w)
        check("read_held_face: an invalid or settled watch block is dropped (%r)" % (_w,),
              W.read_held_face(hr, gate, byid) == _plain_face())
    _put(expired=True)
    check("read_held_face: expired passes through only for JSON true",
          W.read_held_face(hr, gate, byid) == _plain_face(expired=True))
    _put(expired="yes")
    check("read_held_face: a truthy non-boolean expired is dropped",
          W.read_held_face(hr, gate, byid) == _plain_face())
    _put()
    check("read_held_face: a memo argument does not change the answer",
          W.read_held_face(hr, gate, byid, memo={}) == _plain_face())
    hfile.write_text("{not json")
    check("read_held_face: a malformed held file answers None (never raises)",
          W.read_held_face(hr, gate, byid) is None)

    # ---- runner_lock_held ---------------------------------------------------
    lr = Path(_TMP) / "lock-run"
    lr.mkdir(parents=True)
    check("runner_lock_held: a missing lock file is free (no holder) and the read creates no file",
          W.runner_lock_held(lr) is False and not (lr / "runner.lock").exists())
    (lr / "runner.lock").touch()
    check("runner_lock_held: a present, unheld lock is free",
          W.runner_lock_held(lr) is False)
    _holder_src = (
        "import fcntl, sys\n"
        "f = open(sys.argv[1], 'a+b')\n"
        "fcntl.flock(f, fcntl.LOCK_EX)\n"
        "print('held', flush=True)\n"
        "sys.stdin.readline()\n")
    _hp = subprocess.Popen([sys.executable, "-c", _holder_src,
                            str(lr / "runner.lock")],
                           stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        _ready = _hp.stdout.readline().strip()
        check("runner_lock_held: a real live flock holder reads busy -> True",
              _ready == "held" and W.runner_lock_held(lr) is True, _ready)
    finally:
        _hp.stdin.write("release\n")
        _hp.stdin.flush()
        _hp.wait(timeout=15)
    check("runner_lock_held: after the holder exits the lock reads free again",
          W.runner_lock_held(lr) is False)
    _orig_state = W.runner_lock_state
    _mapping = {}
    try:
        for _st in ("free", "wedged", "busy", "eacces"):
            W.runner_lock_state = lambda r, _s=_st: (_s, {"probe": "x"})
            _mapping[_st] = W.runner_lock_held(lr)
    finally:
        W.runner_lock_state = _orig_state
    check("runner_lock_held: the bool view is False only for free/wedged and True for busy/eacces",
          _mapping == {"free": False, "wedged": False, "busy": True, "eacces": True},
          _mapping)

    # ---- fan_replay_roster --------------------------------------------------
    fr = Path(_TMP) / "fan-run"
    (fr / "nodes").mkdir(parents=True)
    producer = {"id": "producer", "type": "agent"}
    fbyid = {"producer": producer}
    fnode = {"id": "f1", "type": "agent", "fanout": {"items_from": "producer.items"}}
    _prec_efp = W.efp(fbyid, producer)

    def _prec(status, **kw):
        rec = {"status": status, "efp": _prec_efp,
               "fp_rule_version": W.FP_RULE_VERSION, "output": {"items": [1, 2]}}
        rec.update(kw)
        (fr / "nodes" / "producer.json").write_text(json.dumps(rec))
        return rec

    _items = [{"a": 1}]
    check("fan_replay_roster: a static fanout.items list answers as-is",
          W.fan_replay_roster(fr, fbyid, {"id": "f0", "fanout": {"items": _items}})
          is _items)
    check("fan_replay_roster: absent/non-dict fanout and a missing, non-str or empty ref answer None",
          W.fan_replay_roster(fr, fbyid, {"id": "f2"}) is None
          and W.fan_replay_roster(fr, fbyid, {"id": "f3", "fanout": {}}) is None
          and W.fan_replay_roster(fr, fbyid,
                                  {"id": "f4", "fanout": {"items_from": ""}}) is None
          and W.fan_replay_roster(fr, fbyid,
                                  {"id": "f5", "fanout": {"items_from": 5}}) is None
          and W.fan_replay_roster(fr, fbyid,
                                  {"id": "f6", "fanout": {"items": "nope"}}) is None)
    check("fan_replay_roster: a ref whose root names no node in byid answers None",
          W.fan_replay_roster(fr, fbyid,
                              {"id": "f7", "fanout": {"items_from": "ghost.items"}})
          is None)
    check("fan_replay_roster: a missing producer record answers None",
          W.fan_replay_roster(fr, fbyid, fnode) is None)
    _prec("done")
    check("fan_replay_roster: a committed done producer answers the resolved list",
          W.fan_replay_roster(fr, fbyid, fnode) == [1, 2])
    _prec("partial")
    check("fan_replay_roster: a committed partial producer answers the resolved list",
          W.fan_replay_roster(fr, fbyid, fnode) == [1, 2])
    _prec("failed")
    check("fan_replay_roster: a failed producer answers None",
          W.fan_replay_roster(fr, fbyid, fnode) is None)
    _prec("skipped")
    check("fan_replay_roster: a skipped producer answers None",
          W.fan_replay_roster(fr, fbyid, fnode) is None)
    _prec("running")
    check("fan_replay_roster: a running producer answers None",
          W.fan_replay_roster(fr, fbyid, fnode) is None)
    _prec("done", efp="deadbeef")
    check("fan_replay_roster: a stale-efp producer answers None",
          W.fan_replay_roster(fr, fbyid, fnode) is None)
    _prec("done", output={"items": {"not": "a list"}})
    check("fan_replay_roster: a non-list answer at the ref answers None",
          W.fan_replay_roster(fr, fbyid, fnode) is None)
    _prec("done", output={"meta": {"vals": [7, 8]}})
    check("fan_replay_roster: a nested dotted path resolves, a missing path answers None",
          W.fan_replay_roster(
              fr, fbyid, {"id": "f8", "fanout": {"items_from": "producer.meta.vals"}})
          == [7, 8]
          and W.fan_replay_roster(
              fr, fbyid, {"id": "f9", "fanout": {"items_from": "producer.gone"}})
          is None)
finally:
    shutil.rmtree(_TMP, ignore_errors=True)

print("OK: %d failure(s)" % fails)
sys.exit(1 if fails else 0)
