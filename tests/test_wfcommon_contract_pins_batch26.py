#!/usr/bin/env python3
"""est-tfe47 sweep-c batch-26: direct contract pins for the six one-ref
wfcommon helpers at 4ebe74c6: `wfcommon.meta_ref_value`,
`wfcommon.save_turn_cancel_follow`, `wfcommon.end_command_sweep`,
`wfcommon.open_seat_waits`, `wfcommon.live_managed_spawn_targets` and
`wfcommon.steer_states`.

Measured in the 292-public-function census of wfcommon.py vs tests/ at 4ebe74c6
(0 zero-ref, after batch-25 pinned the five one-ref helpers at 078ac936): these
six are the lowest-count public functions, each with exactly ONE mention in
tests/ — the thinnest witness a sweep-c sweep can find.

Pins: meta_ref_value splits the author's ref string on dots and needs at least
three parts (short refs answer `missing`), then delegates to meta_read with
nid = parts[1] and key_path = parts[2:], carrying `missing` through; a served
meta key on a committed record resolves by dotted walk, an unknown/unserved
key, an unknown node and a stale-efp record all answer `missing`.
save_turn_cancel_follow is the ONE writer of `<run>/turn_cancel_follow.json`:
writes the JSON of `doc` (ensure_ascii=False, default=str for odd values),
returns True, overwrites, and returns False without raising when the write
fails. end_command_sweep answers `{"called": [], "phases": {}}`; scans
`<root>/<run>/end_command/*.json` for where=None (runs_root_list, deduped) or
exactly `where` for a run dir; considers only pending/started claims whose
(state, at) matches the run's committed verdict; off setting or a malformed
setting (argv, err) calls nothing; a held claim lock calls nothing; each
pending claim is settled through end_command_call(argv=...) in claim-name
order; `called` collects str(path) for finished/failed phases only; phases
maps the claim filename to its phase; an exception is swallowed and the
partial answer returned. open_seat_waits merges events.jsonl and
spawn-ledger.jsonl in (epoch, event-then-ledger) order: seat.wait on a node
records {since, cap, spawn} under (node, index); a child spawn-ledger row
pops that (node, index); node-level closers clear every wait of the node;
item.* closers clear only the named index (or all when index is None);
run.started/resumed/stopped/redriven clear everything; equal timestamps put
the wait before its spawn; unparseable timestamps, malformed rows, missing
event names/nodes and unreadable files are honest absence; events_text
overrides events.jsonl. live_managed_spawn_targets walks the node record plus
its fan item records (`<nid>.<decimal>.json` only, a dotted id owned by
fan_item_record_id), keeping only dict records with status == running,
managed is True (strict) and a non-null pid; identity comes from
_spawn_rec_identity; the attempt is parsed from _launched_title's `#a<digits>`
tail (a title without a numeric tail is skipped); index is int for decimal
item names and None for the node record; answers
[{index, attempt, pid, skey, title, path}]. steer_states answers per name
from ONE inbox read and ONE steer-dir listing: queued counts addressed inbox
lines (node str, text not None, cmd != kill), baked counts the latest
`<name>.a<k>.jsonl` (max integer k) and consumed its clamped cursor (bad
cursor -> 0), receipts pass through with copied rows, receipts_total and a
sanitised attempt_history (id/stage/attempt/graph_revision only, attribution
only when non-empty), _INBOX_ABSENT skips the inbox read, a name with no
queued/baked/receipts is None, and tool-boundary delivered events attach
delivered/followed/unfollowed (followed = the line id named in NOTES.md or
the node's committed answer); _steer_state's single-name answer equals
steer_states' entry.

Notice lives here, not in AGENTS.md: the docs hint-cap (test_docs_hint_cap_73c)
caps that file at 32,000 chars and any addition is born-red. Batch-25 house
shape, batch-3..25 precedent. Stdlib, serial, auto-discovered by
scripts/suite.py; zero production lines touched.
"""
import json
import os
import shutil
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


_TMP = tempfile.mkdtemp(prefix="wfb26-")

try:
    # ---- meta_ref_value ------------------------------------------------------
    mr = Path(_TMP) / "meta-run"
    (mr / "nodes").mkdir(parents=True)
    mnode = {"id": "worker", "type": "agent"}
    mbyid = {"worker": mnode}
    mrec = {"status": "done", "efp": W.efp(mbyid, mnode),
            "fp_rule_version": W.FP_RULE_VERSION,
            "metrics": {"tokens": 5, "nested": {"k": "v"}},
            "served_model": "m1", "attempts": 2}
    (mr / "nodes" / "worker.json").write_text(json.dumps(mrec))
    check("meta_ref_value: refs with fewer than three dot parts answer missing",
          W.meta_ref_value(mr, mbyid, "meta.worker", missing="MISS") == "MISS"
          and W.meta_ref_value(mr, mbyid, "plain", missing="MISS") == "MISS"
          and W.meta_ref_value(mr, mbyid, "", missing="MISS") == "MISS"
          and W.meta_ref_value(mr, mbyid, None, missing="MISS") == "MISS")
    check("meta_ref_value: a served key resolves by dotted walk, one or more segments",
          W.meta_ref_value(mr, mbyid, "meta.worker.served_model") == "m1"
          and W.meta_ref_value(mr, mbyid, "meta.worker.metrics.tokens") == 5
          and W.meta_ref_value(mr, mbyid, "meta.worker.metrics.nested.k") == "v")
    check("meta_ref_value: an absent, unserved key or unknown node answers missing (default None)",
          W.meta_ref_value(mr, mbyid, "meta.worker.error_class") is None
          and W.meta_ref_value(mr, mbyid, "meta.worker.output") is None
          and W.meta_ref_value(mr, mbyid, "meta.ghost.served_model") is None
          and W.meta_ref_value(mr, mbyid, "meta.worker.metrics.gone", missing="X") == "X")
    (mr / "nodes" / "stale.json").write_text(json.dumps(
        {"status": "done", "efp": "deadbeef", "fp_rule_version": W.FP_RULE_VERSION,
         "served_model": "m9"}))
    check("meta_ref_value: an efp-stale record answers the missing default",
          W.meta_ref_value(mr, {"worker": mnode, "stale": {"id": "stale", "type": "agent"}},
                           "meta.stale.served_model", missing="STALE") == "STALE")
    _seen = []
    _orig_meta_read = W.meta_read

    def _cap_meta_read(r, byid, nid, key_path, missing=None):
        _seen.append((str(r), byid, nid, list(key_path), missing))
        return "CAPTURED"

    try:
        W.meta_read = _cap_meta_read
        _got = W.meta_ref_value(mr, mbyid, "meta.worker.metrics.nested.k", missing="M")
    finally:
        W.meta_read = _orig_meta_read
    check("meta_ref_value: it delegates to meta_read with nid=parts[1], key_path=parts[2:] and missing",
          _got == "CAPTURED" and len(_seen) == 1
          and _seen[0][2] == "worker" and _seen[0][3] == ["metrics", "nested", "k"]
          and _seen[0][4] == "M", _seen)

    # ---- save_turn_cancel_follow ---------------------------------------------
    tr = Path(_TMP) / "tc-run"
    tr.mkdir()
    doc = {"version": 1, "at": "2027-01-02T00:00:00Z", "state": "stopped",
           "where": Path("/x/y"), "label": "café"}
    ok = W.save_turn_cancel_follow(tr, doc)
    tf = tr / "turn_cancel_follow.json"
    check("save_turn_cancel_follow: writes <run>/turn_cancel_follow.json and answers True",
          ok is True and tf.is_file())
    raw = tf.read_text(encoding="utf-8")
    check("save_turn_cancel_follow: the JSON keeps unicode and stringifies odd values (default=str)",
          "café" in raw and json.loads(raw)
          == {"version": 1, "at": "2027-01-02T00:00:00Z", "state": "stopped",
              "where": "/x/y", "label": "café"}, raw[:200])
    check("save_turn_cancel_follow: a second write overwrites the record",
          W.save_turn_cancel_follow(tr, {"version": 2}) is True
          and json.loads(tf.read_text(encoding="utf-8")) == {"version": 2})
    blocker = Path(_TMP) / "tc-not-a-dir"
    blocker.write_text("x")
    check("save_turn_cancel_follow: a failed write answers False and never raises",
          W.save_turn_cancel_follow(blocker, {"a": 1}) is False)

    # ---- end_command_sweep ---------------------------------------------------
    ec = Path(_TMP) / "ec-sweep"
    run_a = ec / "runA"
    (run_a / W.END_COMMAND_DIR).mkdir(parents=True)

    def _claim(run, name, rec):
        p = run / W.END_COMMAND_DIR / name
        p.write_text(json.dumps(rec))
        return p

    p1 = _claim(run_a, "c1.json", {"phase": "pending", "facts": {"state": "done", "at": "T1"}})
    p2 = _claim(run_a, "c2.json", {"phase": "started", "facts": {"state": "failed", "at": "T2"}})
    p3 = _claim(run_a, "c3.json", {"phase": "finished", "facts": {"state": "done", "at": "T3"}})
    p4 = _claim(run_a, "c4.json", {"phase": "pending", "facts": {"state": "stale", "at": "T4"}})
    (run_a / W.END_COMMAND_DIR / "notes.txt").write_text("not a claim")
    check("end_command_sweep: a dir with no end_command claims answers the empty shape",
          W.end_command_sweep(where=Path(_TMP) / "ec-empty") == {"called": [], "phases": {}})

    _saved = (W.end_command_argv, W.end_command_claim_is_verdict, W.end_command_call,
              W._end_command_lock, W.end_command_claims, W.runs_root_list)
    try:
        _calls = []

        def _argv_ok():
            return ["/bin/true"], None

        def _is_verdict(run, facts):
            return facts.get("state") in ("done", "failed") and facts.get("at") in ("T1", "T2")

        def _call(run, claim_path, argv=None):
            _calls.append((str(claim_path), tuple(argv)))
            return "finished" if claim_path.name == "c1.json" else "failed"

        def _lock(run):
            return open(Path(run) / W.END_COMMAND_DIR / ".testlock", "a+")

        W.end_command_argv = _argv_ok
        W.end_command_claim_is_verdict = _is_verdict
        W.end_command_call = _call
        W._end_command_lock = _lock
        out = W.end_command_sweep(where=run_a)
        check("end_command_sweep: only verdict-matching pending/started claims are settled, in name order",
              [c[0] for c in _calls] == [str(p1), str(p2)], _calls)
        check("end_command_sweep: argv is passed through to end_command_call",
              all(c[1] == ("/bin/true",) for c in _calls))
        check("end_command_sweep: called lists str(path) for finished/failed and phases maps the filename",
              out == {"called": [str(p1), str(p2)],
                      "phases": {"c1.json": "finished", "c2.json": "failed"}}, out)

        _calls[:] = []
        W.end_command_call = lambda run, claim_path, argv=None: "off"
        out = W.end_command_sweep(where=run_a)
        check("end_command_sweep: an 'off' phase is recorded in phases but not in called",
              out == {"called": [], "phases": {"c1.json": "off", "c2.json": "off"}}, out)

        _calls[:] = []
        W.end_command_call = _call
        W.end_command_argv = lambda: (None, None)
        check("end_command_sweep: an off setting calls nothing",
              W.end_command_sweep(where=run_a) == {"called": [], "phases": {}} and not _calls)
        W.end_command_argv = lambda: (None, "bad setting")
        check("end_command_sweep: a malformed setting calls nothing",
              W.end_command_sweep(where=run_a) == {"called": [], "phases": {}} and not _calls)
        W.end_command_argv = _argv_ok
        W._end_command_lock = lambda run: None
        check("end_command_sweep: a run whose claim lock another process holds is left alone",
              W.end_command_sweep(where=run_a) == {"called": [], "phases": {}} and not _calls)
        W._end_command_lock = _lock

        def _boom(run):
            raise RuntimeError("claim scan fault")

        W.end_command_claims = _boom
        out = W.end_command_sweep(where=run_a)
        check("end_command_sweep: an exception is swallowed and the partial answer returned",
              out == {"called": [], "phases": {}}, out)

        # where=None scans runs_root_list for <root>/*/end_command/*.json
        W.end_command_claims = _saved[4]
        root = Path(_TMP) / "ec-root"
        (root / "r1" / W.END_COMMAND_DIR).mkdir(parents=True)
        (root / "r2" / W.END_COMMAND_DIR).mkdir(parents=True)
        (root / "r1" / W.END_COMMAND_DIR / "a.json").write_text(
            json.dumps({"phase": "pending", "facts": {"state": "done", "at": "T1"}}))
        (root / "r2" / W.END_COMMAND_DIR / "b.json").write_text(
            json.dumps({"phase": "pending", "facts": {"state": "done", "at": "T1"}}))
        W.runs_root_list = lambda resolved=None: [root, root]
        W.end_command_call = lambda run, claim_path, argv=None: "finished"
        out = W.end_command_sweep()
        check("end_command_sweep: where=None scans every runs root once and settles each claim",
              sorted(out["phases"]) == ["a.json", "b.json"]
              and len(out["called"]) == 2, out)
    finally:
        (W.end_command_argv, W.end_command_claim_is_verdict, W.end_command_call,
         W._end_command_lock, W.end_command_claims, W.runs_root_list) = _saved

    # ---- open_seat_waits -----------------------------------------------------
    def _ws_dir(name):
        d = Path(_TMP) / name
        d.mkdir(parents=True)
        return d

    def _write_jsonl(path, rows):
        path.write_text("".join(json.dumps(r) + "\n" for r in rows))

    T = "2027-01-02T00:00:00+00:00"
    T1 = "2027-01-02T00:00:01+00:00"
    T2 = "2027-01-02T00:00:02+00:00"
    wd = _ws_dir("ws-basic")
    _write_jsonl(wd / "events.jsonl", [
        {"ts": T, "event": "seat.wait", "node": "n1", "index": "0", "cap": 2, "spawn": 1},
        {"ts": T, "event": "seat.wait", "node": "n1", "index": "1", "cap": 3, "spawn": 2},
        {"ts": T1, "event": "seat.wait", "node": "n2", "index": None, "cap": 1, "spawn": 0},
    ])
    check("open_seat_waits: seat.wait rows answer {node: {index: {since, cap, spawn}}}",
          W.open_seat_waits(wd) == {
              "n1": {"0": {"since": T, "cap": 2, "spawn": 1},
                     "1": {"since": T, "cap": 3, "spawn": 2}},
              "n2": {None: {"since": T1, "cap": 1, "spawn": 0}}})

    wd = _ws_dir("ws-spawn")
    _write_jsonl(wd / "events.jsonl", [
        {"ts": T, "event": "seat.wait", "node": "n1", "index": "0"},
        {"ts": T, "event": "seat.wait", "node": "n1", "index": "1"}])
    _write_jsonl(wd / "spawn-ledger.jsonl", [
        {"ts": T, "role": "child", "node": "n1", "index": "0"},
        {"ts": T, "role": "runner", "node": "n1", "index": "1"},
        {"ts": T, "role": "child", "node": "n1"}])
    check("open_seat_waits: a child spawn clears its own (node,index) and equal timestamps put the wait first",
          W.open_seat_waits(wd) == {"n1": {"1": {"since": T, "cap": None, "spawn": None}}})

    wd = _ws_dir("ws-closers")
    _write_jsonl(wd / "events.jsonl", [
        {"ts": T, "event": "seat.wait", "node": "n1", "index": "0"},
        {"ts": T, "event": "seat.wait", "node": "n1", "index": "1"},
        {"ts": T, "event": "seat.wait", "node": "n2", "index": "0"},
        {"ts": T1, "event": "item.finished", "node": "n1", "index": "0"}])
    check("open_seat_waits: an item.* closer clears only its own index",
          W.open_seat_waits(wd) == {
              "n1": {"1": {"since": T, "cap": None, "spawn": None}},
              "n2": {"0": {"since": T, "cap": None, "spawn": None}}})
    _write_jsonl(wd / "events.jsonl", [
        {"ts": T, "event": "seat.wait", "node": "n1", "index": "0"},
        {"ts": T, "event": "seat.wait", "node": "n1", "index": "1"},
        {"ts": T, "event": "seat.wait", "node": "n2", "index": "0"},
        {"ts": T1, "event": "item.adopted", "node": "n1", "index": None}])
    check("open_seat_waits: an item.* closer with no index clears every wait of that node",
          W.open_seat_waits(wd) == {"n2": {"0": {"since": T, "cap": None, "spawn": None}}})
    _write_jsonl(wd / "events.jsonl", [
        {"ts": T, "event": "seat.wait", "node": "n1", "index": "0"},
        {"ts": T, "event": "seat.wait", "node": "n2", "index": "1"},
        {"ts": T1, "event": "node.done", "node": "n1"}])
    check("open_seat_waits: a node-level closer clears every wait of that node only",
          W.open_seat_waits(wd) == {"n2": {"1": {"since": T, "cap": None, "spawn": None}}})
    for _ev in sorted(W._SEAT_WAIT_CLOSERS - {e for e in W._SEAT_WAIT_CLOSERS if e.startswith("item.")}):
        _write_jsonl(wd / "events.jsonl", [
            {"ts": T, "event": "seat.wait", "node": "n1", "index": "0"},
            {"ts": T1, "event": _ev, "node": "n1"}])
        check("open_seat_waits: the node-level closer %s clears the node's waits" % _ev,
              W.open_seat_waits(wd) == {})
    for _ev in ("run.started", "run.resumed", "run.stopped", "run.redriven"):
        _write_jsonl(wd / "events.jsonl", [
            {"ts": T, "event": "seat.wait", "node": "n1", "index": "0"},
            {"ts": T, "event": "seat.wait", "node": "n2", "index": "1"},
            {"ts": T1, "event": _ev}])
        check("open_seat_waits: %s clears every wait" % _ev, W.open_seat_waits(wd) == {})
    _write_jsonl(wd / "events.jsonl", [
        {"ts": T, "event": "seat.wait", "node": "n1", "index": "0"},
        {"ts": "not-a-time", "event": "node.done", "node": "n1"},
        {"ts": T, "event": "seat.wait"},
        {"ts": T, "event": "seat.wait", "node": ""},
        {"ts": T, "event": 5},
        {"ts": T},
    ])
    (wd / "events.jsonl").write_text(
        (wd / "events.jsonl").read_text() + "not json\n[1, 2]\n")
    check("open_seat_waits: malformed rows and bad timestamps are honest absence",
          W.open_seat_waits(wd) == {"n1": {"0": {"since": T, "cap": None, "spawn": None}}})
    wd2 = _ws_dir("ws-text")
    _write_jsonl(wd2 / "events.jsonl", [{"ts": T1, "event": "run.started"}])
    _txt = json.dumps({"ts": T, "event": "seat.wait", "node": "nx", "index": "0",
                       "cap": 4, "spawn": 3}) + "\n"
    check("open_seat_waits: events_text overrides events.jsonl",
          W.open_seat_waits(wd2, events_text=_txt)
          == {"nx": {"0": {"since": T, "cap": 4, "spawn": 3}}})
    wd3 = _ws_dir("ws-missing")
    (wd3 / "events.jsonl").mkdir()
    check("open_seat_waits: missing or unreadable ledgers answer {} (never a raise)",
          W.open_seat_waits(wd3) == {} and W.open_seat_waits(Path(_TMP) / "ws-nope") == {})

    # ---- live_managed_spawn_targets ------------------------------------------
    lm = Path(_TMP) / "lm-run"
    (lm / "nodes").mkdir(parents=True)
    _lm_calls = []

    def _fake_identity(rec):
        _lm_calls.append(rec.get("path_marker"))
        if rec.get("pid") == 5555:
            return None
        return {"pid": rec.get("pid"), "skey": W._launched_title(rec)}

    def _lm_rec(name, **kw):
        rec = {"status": "running", "managed": True, "pid": 4242,
               "skey": "wf:skey", "attempt": 0}
        rec.update(kw)
        (lm / "nodes" / name).write_text(json.dumps(rec))
        return rec

    _orig_identity = W._spawn_rec_identity
    try:
        W._spawn_rec_identity = _fake_identity
        _lm_rec("n1.json")
        _lm_rec("n1.0.json", skey="wf:skey", attempt=3,
                spawn_cmd="hermes chat --continue wf:skey#a7 --oneshot")
        _lm_rec("n1.1.json", skey="abc#a4", attempt=1)
        _lm_rec("n1.2.json", status="done")
        _lm_rec("n1.3.json", managed="true")
        _lm_rec("n1.4.json", managed=False)
        _lm_rec("n1.5.json", pid=None)
        _lm_rec("n1.6.json", pid=5555)
        _lm_rec("n1.7.json", skey="plain", attempt=None)
        _lm_rec("n1.8.json", skey="x#aZ", attempt=0)
        (lm / "nodes" / "n1.9.json").write_text("{not json")
        _lm_rec("n1.10report.json", skey="wf:skey", attempt=0)
        _lm_rec("fan.7.json", skey="wf:fan", attempt=0)
        _lm_rec("fan.7.0.json", skey="wf:fanitem", attempt=2)
        _lm_rec("fan.7.7report.json", skey="wf:decoy", attempt=0)

        out = W.live_managed_spawn_targets(lm, "n1")
        by_path = {Path(e["path"]).name: e for e in out}
        check("live_managed_spawn_targets: pins the node record and every confirmed fan item record",
              sorted(by_path) == ["n1.0.json", "n1.1.json", "n1.json"], sorted(by_path))
        check("live_managed_spawn_targets: the entry shape is exactly {index, attempt, pid, skey, title, path}",
              by_path["n1.json"].keys() == {"index", "attempt", "pid", "skey", "title", "path"}
              and by_path["n1.json"]["index"] is None
              and by_path["n1.json"]["attempt"] == 0
              and by_path["n1.json"]["title"] == "wf:skey#a0", by_path.get("n1.json"))
        check("live_managed_spawn_targets: a decimal item name becomes an int index",
              by_path["n1.0.json"]["index"] == 0 and by_path["n1.1.json"]["index"] == 1)
        check("live_managed_spawn_targets: spawn_cmd --continue title wins and its #a tail is the attempt",
              by_path["n1.0.json"]["attempt"] == 7
              and by_path["n1.0.json"]["title"] == "wf:skey#a7", by_path.get("n1.0.json"))
        check("live_managed_spawn_targets: a title already carrying #a keeps it as-is",
              by_path["n1.1.json"]["attempt"] == 4
              and by_path["n1.1.json"]["title"] == "abc#a4", by_path.get("n1.1.json"))
        check("live_managed_spawn_targets: a pre-Popen pid-null record is skipped before identity",
              "n1.5.json" not in by_path and 5555 not in _lm_calls)
        check("live_managed_spawn_targets: status, strict managed and identity gates skip records",
              not any(k in by_path for k in ("n1.2.json", "n1.3.json", "n1.4.json",
                                             "n1.6.json", "n1.7.json", "n1.8.json", "n1.9.json")))
        check("live_managed_spawn_targets: a decoy file that is not this node's item record is not scanned",
              "n1.10report.json" not in by_path)
        _fan = W.live_managed_spawn_targets(lm, "fan.7")
        _fby = {Path(e["path"]).name: e for e in _fan}
        check("live_managed_spawn_targets: a dotted node id owns only its own decimal item records",
              sorted(_fby) == ["fan.7.0.json", "fan.7.json"]
              and _fby["fan.7.0.json"]["index"] == 0
              and _fby["fan.7.0.json"]["attempt"] == 2, sorted(_fby))
        check("live_managed_spawn_targets: a run dir with no nodes dir answers []",
              W.live_managed_spawn_targets(Path(_TMP) / "lm-nope", "n1") == [])
    finally:
        W._spawn_rec_identity = _orig_identity

    # ---- steer_states --------------------------------------------------------
    def _mk_steer(name):
        d = Path(_TMP) / name
        (d / "steer").mkdir(parents=True)
        (d / "work").mkdir()
        (d / "nodes").mkdir()
        return d

    sr = _mk_steer("st-basic")
    _msgs = [
        {"node": "n1", "text": "a"},
        {"node": "n1", "text": "b"},
        {"node": "n1", "text": None},
        {"node": "n1", "text": "c", "cmd": "kill"},
        {"node": 5, "text": "x"},
        "not-a-dict",
        {"node": "n2", "text": "y"},
    ]
    out = W.steer_states(sr, ["n1", "n2", "n3"], inbox_msgs=_msgs, events_text="")
    check("steer_states: queued counts only addressed, text-bearing, non-kill lines",
          out["n1"] == {"queued": 2, "baked": 0, "consumed": 0}
          and out["n2"] == {"queued": 1, "baked": 0, "consumed": 0}
          and out["n3"] is None, out)
    check("steer_states: an empty name list answers {}",
          W.steer_states(sr, [], inbox_msgs=_msgs, events_text="") == {})
    (sr / "inbox.jsonl").write_text(json.dumps({"node": "nf", "text": "t"}) + "\nbad\n")
    check("steer_states: inbox_msgs=None reads inbox.jsonl once per call (malformed lines skipped)",
          W.steer_states(sr, ["nf", "none"], events_text="")
          == {"nf": {"queued": 1, "baked": 0, "consumed": 0}, "none": None})
    (sr / "inbox.jsonl").write_text(json.dumps({"node": "nf", "text": "t"}) + "\n")
    check("steer_states: _INBOX_ABSENT skips the inbox read entirely",
          W.steer_states(sr, ["nf"], inbox_msgs=W._INBOX_ABSENT, events_text="") == {"nf": None})
    check("steer_states: a missing inbox file answers None entries (standalone read)",
          W.steer_states(_mk_steer("st-noinbox"), ["nf"], events_text="") == {"nf": None})

    sb = _mk_steer("st-baked")
    (sb / "steer" / "n1.a0.jsonl").write_text('{"l": 1}\n{"l": 2}\n')
    (sb / "steer" / "n1.a1.jsonl").write_text('{"l": 1}\n{"l": 2}\n{"l": 3}\n')
    (sb / "steer" / "n1.a9.jsonl").write_text('{"l": 1}\n{"l": 2}\n{"l": 3}\n{"l": 4}\n')
    (sb / "steer" / "n1.a1.cursor").write_text("2\n")
    (sb / "steer" / "n1.a9.cursor").write_text("2\n")
    (sb / "steer" / "other.a1.jsonl").write_text('{"l": 1}\n')
    (sb / "steer" / "junk.jsonl").write_text('{"l": 1}\n')
    out = W.steer_states(sb, ["n1"], inbox_msgs=[], events_text="")
    check("steer_states: baked counts the latest <name>.a<k> file and consumed reads its cursor",
          out == {"n1": {"queued": 0, "baked": 4, "consumed": 2}}, out)
    (sb / "steer" / "n1.a9.cursor").write_text("99\n")
    check("steer_states: a cursor past baked is clamped to baked",
          W.steer_states(sb, ["n1"], inbox_msgs=[], events_text="")["n1"]["consumed"] == 4)
    (sb / "steer" / "n1.a9.cursor").write_text("oops\n")
    check("steer_states: a bad cursor reads consumed 0",
          W.steer_states(sb, ["n1"], inbox_msgs=[], events_text="")["n1"]["consumed"] == 0)
    (sb / "steer" / "n1.a9.cursor").unlink()
    check("steer_states: a baked-only node shows honest zero queued and consumed 0",
          W.steer_states(sb, ["n1"], inbox_msgs=[], events_text="")
          == {"n1": {"queued": 0, "baked": 4, "consumed": 0}})

    srec = _mk_steer("st-receipts")
    rc_rows = [{"line": "x", "n": 1}]
    _receipts = {"n1": {
        "rows": rc_rows, "total": 7,
        "attempt_history": [
            {"id": "a1", "stage": "pending", "attempt": 2, "graph_revision": "r1", "secret": "no"},
            {"id": "a2", "stage": "settled", "attempt": 0},
            {"id": "a3", "attempt": True, "stage": 5},
            {"id": 4, "stage": "x"},
            "not-a-dict",
        ]}}
    out = W.steer_states(srec, ["n1", "n2"], inbox_msgs=W._INBOX_ABSENT,
                         receipts=_receipts, events_text="")
    exp_rc = {"receipts": [{"line": "x", "n": 1}], "receipts_total": 7,
              "attempt_history": [{"id": "a1", "stage": "pending", "attempt": 2,
                                   "graph_revision": "r1"},
                                  {"id": "a2", "stage": "settled"},
                                  {"id": "a3"}]}
    check("steer_states: with no inbox a receipt-only name answers the receipts shape alone",
          out == {"n1": exp_rc, "n2": None}, out)
    check("steer_states: receipt rows are copies, not the caller's dicts",
          out["n1"]["receipts"][0] is not rc_rows[0])
    out2 = W.steer_states(srec, ["n1"], inbox_msgs=[{"node": "n1", "text": "a"},
                                                    {"node": "n1", "text": "b"}],
                          receipts=_receipts, events_text="")
    check("steer_states: with an inbox the receipt fields ride beside queued/baked/consumed",
          out2["n1"] == {"queued": 2, "baked": 0, "consumed": 0, **exp_rc}, out2)
    check("steer_states: a receipt without an attempt_history keeps none",
          W.steer_states(srec, ["n1"], inbox_msgs=W._INBOX_ABSENT,
                         receipts={"n1": {"rows": [], "total": 1}}, events_text="")
          == {"n1": {"receipts": [], "receipts_total": 1}})

    stb = _mk_steer("st-tb")
    lid_ok = "0123456789abcdef0123456789abcdef"
    lid_other = "fedcba9876543210fedcba9876543210"
    _ev_text = "\n".join([
        json.dumps({"event": "steer.delivered", "mechanism": "tool-boundary",
                    "node": "n1", "steer_line_id": lid_ok}),
        json.dumps({"event": "steer.delivered", "mechanism": "tool-boundary",
                    "node": "n1", "steer_line_id": lid_ok}),
        json.dumps({"event": "steer.delivered", "mechanism": "gateway",
                    "node": "n1", "steer_line_id": lid_other}),
        json.dumps({"event": "steer.delivered", "mechanism": "tool-boundary",
                    "node": "n1", "steer_line_id": "short"}),
        "not json",
    ]) + "\n"
    out = W.steer_states(stb, ["n1"], inbox_msgs=[], events_text=_ev_text)
    check("steer_states: tool-boundary delivered events attach delivered/followed/unfollowed",
          out == {"n1": {"delivered": 1, "followed": 0, "unfollowed": [lid_ok]}}, out)
    (stb / "work" / "n1").mkdir()
    (stb / "work" / "n1" / "NOTES.md").write_text("handled " + lid_ok + "\n")
    out = W.steer_states(stb, ["n1"], inbox_msgs=[], events_text=_ev_text)
    check("steer_states: a line id named in NOTES.md counts as followed and drops unfollowed",
          out == {"n1": {"delivered": 1, "followed": 1}}, out)
    (stb / "nodes" / "n1.json").write_text(json.dumps({"status": "done", "output": {
        "note": "answer names " + lid_ok}}))
    (stb / "work" / "n1" / "NOTES.md").write_text("nothing here\n")
    out = W.steer_states(stb, ["n1"], inbox_msgs=[], events_text=_ev_text)
    check("steer_states: a line id in the node's committed answer output also counts as followed",
          out == {"n1": {"delivered": 1, "followed": 1}}, out)
    (stb / "nodes" / "n1.json").unlink()
    (stb / "events.jsonl").write_text(_ev_text)
    out = W.steer_states(stb, ["n1"], inbox_msgs=[], events_text=None)
    check("steer_states: with events_text=None the events.jsonl read gives the same projection",
          out == {"n1": {"delivered": 1, "followed": 0, "unfollowed": [lid_ok]}}, out)

    eq = _mk_steer("st-eq")
    (eq / "steer" / "n1.a0.jsonl").write_text('{"l": 1}\n')
    _eq_msgs = [{"node": "n1", "text": "hi"}]
    check("steer_states: _steer_state's single-name answer equals steer_states' entry",
          W._steer_state(eq, "n1", inbox_msgs=_eq_msgs)
          == W.steer_states(eq, ["n1"], inbox_msgs=_eq_msgs, events_text="")["n1"])
finally:
    shutil.rmtree(_TMP, ignore_errors=True)

print("OK: %d failure(s)" % fails)
sys.exit(1 if fails else 0)
