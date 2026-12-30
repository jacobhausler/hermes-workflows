"""est-4zxjg sweep-c batch-23: direct contract pins for five one-ref helpers at
f8b019a2: `wfcommon.admission_broker_tail`, `wfcommon.amend_apply_delta`,
`wfcommon.amend_record_ownership_errors`, `wfcommon.amend_row_graphs` and
`wfcommon.amend_timeline_graphs`.

Measured in the 280-public-function census of wfcommon.py vs tests/: 0 zero-ref
at f8b019a2, so this batch pins five one-ref helpers from the lowest count.

Pins: admission_broker_tail reads at most the last `cap` bytes from EOF (default
ADMISSION_BROKER_SIZE_CAP = 128 KiB): a whole file within the cap is read from
the start with no line dropped, a mid-file read drops its leading (possibly
partial) line unconditionally, blank lines are filtered and newlines stripped,
invalid UTF-8 decodes with replacement, and a missing path raises OSError.
amend_apply_delta builds the new graph a delta-v1 row names: the top-level
changes replace on `n` and remove on a dict without `n`, node changes replace
on `n`, a node with only `o` is removed, an `n`-only node unknown to the old
graph is appended, `order` places named ids first then appends unnamed
kept+added nodes, no order keeps kept+added; unusable inputs and a non-dict
change return None, and the old graph is never mutated. amend_row_graphs returns
(old, new) for a legacy row whose `new` is a dict (old is None when absent or
non-dict), (None, None) for a non-dict row or any non-delta row without a dict
`new`, and for a delta-v1 row applies to prev_new when it is a dict, else the
row's embedded `old`, else (None, None). amend_timeline_graphs returns
[(at, old, new)] in line order chaining each row's new graph into the next
delta; a non-dict row yields (None, None, None) and breaks the chain; a missing
`at` is None. amend_record_ownership_errors returns [] for run_dir None, a
missing/non-dict graph.json or a graph that claims no record path; otherwise for
every existing nodes/*.json the new graph's claim must match the newest
committing revision's identity (amends.jsonl timeline then the on-disk head,
newest wins): fan-item vs aggregate in either direction refuses with ONE error
dict naming the stale record, same owner and orphans land.

Notice lives here, not in AGENTS.md: the docs hint-cap (test_docs_hint_cap_73c)
caps that file at 32,000 chars and any addition is born-red. Batch-22 house
shape, batch-3..22 precedent. Stdlib, serial, auto-discovered by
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


def check(label, cond):
    global fails
    print(("PASS " if cond else "FAIL ") + label)
    fails += 0 if cond else 1


_TMP = tempfile.mkdtemp(prefix="wfb23-")


def _fan(nid, items=("a", "b")):
    return {"id": nid, "type": "agent", "goal": "drive",
            "fanout": {"items": list(items), "goal": "process {item}"}}


def _mk_run(name, head_graph, files=()):
    r = Path(_TMP) / name
    (r / "nodes").mkdir(parents=True)
    if head_graph is not None:
        (r / "graph.json").write_text(json.dumps(head_graph))
    for fn in files:
        (r / "nodes" / fn).write_text(json.dumps({"status": "done"}))
    return r


try:
    # ---- admission_broker_tail --------------------------------------------
    p_small = os.path.join(_TMP, "small.jsonl")
    with open(p_small, "wb") as fh:
        fh.write(b"line1\n\nline2\n  \nline3\n")
    check("admission_broker_tail: small file returns every non-blank line in order",
          W.admission_broker_tail(p_small) == ["line1", "line2", "line3"]
          and W.admission_broker_tail(p_small, cap=1024) == ["line1", "line2", "line3"])
    p_edge = os.path.join(_TMP, "edge.jsonl")
    with open(p_edge, "wb") as fh:
        fh.write(b"alpha\nbeta\n")
    check("admission_broker_tail: size == cap keeps the first line (no partial drop)",
          W.admission_broker_tail(p_edge, cap=11) == ["alpha", "beta"])
    p_mid = os.path.join(_TMP, "mid.jsonl")
    with open(p_mid, "wb") as fh:
        fh.write(b"L0\nL1\nL2\n")
    check("admission_broker_tail: a mid-file window drops the leading partial line",
          W.admission_broker_tail(p_mid, cap=5) == ["L2"])
    check("admission_broker_tail: a window starting on a line boundary still drops line one",
          W.admission_broker_tail(p_edge, cap=4) == [])
    p_bad = os.path.join(_TMP, "bad.jsonl")
    with open(p_bad, "wb") as fh:
        fh.write(b"\xff\xfevalid\n")
    bad = W.admission_broker_tail(p_bad)
    check("admission_broker_tail: invalid UTF-8 decodes with replacement, never raises",
          len(bad) == 1 and "\ufffd" in bad[0] and "valid" in bad[0])
    try:
        W.admission_broker_tail(os.path.join(_TMP, "missing.jsonl"))
        raised = False
    except OSError:
        raised = True
    check("admission_broker_tail: a missing path raises OSError like the open",
          raised)
    p_big = os.path.join(_TMP, "big.jsonl")
    with open(p_big, "wb") as fh:
        fh.write(b"EARLY\n")
        for i in range(800):
            fh.write(("PAD%04d-" % i).encode() + b"x" * 200 + b"\n")
        fh.write(b"TAIL\n")
    big = W.admission_broker_tail(p_big)
    check("admission_broker_tail: ADMISSION_BROKER_SIZE_CAP is 128 KiB and bounds the read",
          W.ADMISSION_BROKER_SIZE_CAP == 128 * 1024
          and "TAIL" in big and "EARLY" not in big and len(big) < 800)
    check("admission_broker_tail: a 10-byte cap window drops its leading fragment and keeps TAIL",
          W.admission_broker_tail(p_big, cap=10) == ["TAIL"])
    check("admission_broker_tail: a cap window whose first line is the whole tail loses it too",
          W.admission_broker_tail(p_big, cap=5) == [])

    # ---- amend_apply_delta ------------------------------------------------
    G0 = {"title": "g0", "extra": 1,
          "nodes": [{"id": "a"}, {"id": "b"}, {"id": "c"}]}
    row = {"nodes": {"b": {"n": {"id": "b", "v": 2}}, "c": {"o": True}},
           "top": {"title": {"n": "g1"}, "extra": {}},
           "order": ["c", "b", "a"]}
    out = W.amend_apply_delta(G0, row)
    check("amend_apply_delta: top replace/remove and node replace/remove land",
          out.get("title") == "g1" and "extra" not in out
          and out.get("nodes") == [{"id": "b", "v": 2}, {"id": "a"}])
    check("amend_apply_delta: the old graph is never mutated",
          G0 == {"title": "g0", "extra": 1,
                 "nodes": [{"id": "a"}, {"id": "b"}, {"id": "c"}]}
          and out is not G0 and out["nodes"] is not G0["nodes"])
    check("amend_apply_delta: unusable base or row returns None",
          all(W.amend_apply_delta(v, row) is None
              for v in (None, [], {}, {"nodes": "x"}))
          and all(W.amend_apply_delta(G0, v) is None for v in (None, [], "x")))
    check("amend_apply_delta: a non-dict top change is refused as None",
          W.amend_apply_delta(G0, {"top": {"title": 5}}) is None)
    out2 = W.amend_apply_delta(G0, {})
    check("amend_apply_delta: an empty row copies the graph unchanged",
          out2 == G0 and out2 is not G0 and out2["nodes"] == G0["nodes"])
    out3 = W.amend_apply_delta(G0, {"nodes": {"d": {"n": {"id": "d"}}}})
    check("amend_apply_delta: an n-only unknown node is appended (kept order first)",
          out3["nodes"] == [{"id": "a"}, {"id": "b"}, {"id": "c"}, {"id": "d"}])
    out4 = W.amend_apply_delta(G0, {"nodes": {"d": {"n": {"id": "d"}}},
                                    "order": ["b"]})
    check("amend_apply_delta: order places named ids first, then unnamed kept+added",
          out4["nodes"] == [{"id": "b"}, {"id": "a"}, {"id": "c"}, {"id": "d"}])
    out5 = W.amend_apply_delta(G0, {"nodes": {"d": {"n": {"id": "d"}, "o": True}}})
    check("amend_apply_delta: a change carrying `o` is never appended as new",
          out5["nodes"] == [{"id": "a"}, {"id": "b"}, {"id": "c"}])
    out6 = W.amend_apply_delta(G0, {"nodes": {"a": "bogus"}})
    check("amend_apply_delta: a non-dict node change keeps the node unchanged",
          out6["nodes"] == [{"id": "a"}, {"id": "b"}, {"id": "c"}])

    # ---- amend_row_graphs -------------------------------------------------
    G1 = W.amend_apply_delta(G0, {"top": {"title": {"n": "g1"}}})
    check("amend_row_graphs: a non-dict row returns (None, None)",
          all(W.amend_row_graphs(v) == (None, None) for v in (None, "x", [1])))
    check("amend_row_graphs: a legacy row returns (old, new) as stored",
          W.amend_row_graphs({"old": G0, "new": G1}) == (G0, G1))
    check("amend_row_graphs: a legacy row's absent or non-dict old is None",
          W.amend_row_graphs({"new": G1}) == (None, G1)
          and W.amend_row_graphs({"old": "s", "new": G1}) == (None, G1))
    check("amend_row_graphs: a non-delta row without a dict new is unusable",
          W.amend_row_graphs({"old": G0, "new": 5}) == (None, None)
          and W.amend_row_graphs({"fmt": "other", "old": G0}) == (None, None))
    drow = {"fmt": "delta-v1", "top": {"title": {"n": "g2"}}}
    check("amend_row_graphs: a delta-v1 row applies to prev_new when given",
          (lambda r: r[0] == G1 and r[1]["title"] == "g2"
           and r[1]["nodes"] == G1["nodes"])(W.amend_row_graphs(drow, G1)))
    check("amend_row_graphs: a delta without prev_new falls back to embedded old",
          (lambda r: r[0] == G0 and r[1]["title"] == "g2")(
              W.amend_row_graphs(dict(drow, old=G0))))
    check("amend_row_graphs: a delta with no usable base resolves to (None, None)",
          W.amend_row_graphs(drow) == (None, None)
          and W.amend_row_graphs(dict(drow, old="s")) == (None, None))
    check("amend_row_graphs: a non-dict prev_new falls back to the embedded old",
          (lambda r: r[0] == G0 and r[1]["title"] == "g2")(
              W.amend_row_graphs(dict(drow, old=G0), "not-a-graph")))
    check("amend_row_graphs: a legacy row ignores prev_new",
          W.amend_row_graphs({"old": G0, "new": G1}, G1) == (G0, G1))

    # ---- amend_timeline_graphs --------------------------------------------
    check("amend_timeline_graphs: an empty log answers []",
          W.amend_timeline_graphs([]) == [])
    r1 = {"at": 10, "old": G0, "new": G1}
    r2 = {"at": 20, "fmt": "delta-v1", "top": {"title": {"n": "g2"}}}
    tl = W.amend_timeline_graphs([r1, r2])
    check("amend_timeline_graphs: rows chain legacy -> delta in line order",
          len(tl) == 2 and tl[0] == (10, G0, G1)
          and tl[1][0] == 20 and tl[1][1] == G1
          and tl[1][2]["title"] == "g2" and tl[1][2]["nodes"] == G1["nodes"])
    tl2 = W.amend_timeline_graphs([r1, None, dict(r2, at=30)])
    check("amend_timeline_graphs: a non-dict row yields (None, None, None) and breaks the chain",
          len(tl2) == 3 and tl2[1] == (None, None, None)
          and tl2[2] == (30, None, None))
    tl3 = W.amend_timeline_graphs([r1, None, dict(r2, at=30, old=G0)])
    check("amend_timeline_graphs: after a break a delta resolves only from embedded old",
          tl3[2][0] == 30 and tl3[2][1] == G0 and tl3[2][2]["title"] == "g2")
    tl4 = W.amend_timeline_graphs([{"fmt": "delta-v1"}])
    check("amend_timeline_graphs: a leading unresolvable delta is (None, None, None)",
          tl4 == [(None, None, None)])

    # ---- amend_record_ownership_errors ------------------------------------
    check("amend_record_ownership_errors: run_dir None and missing graph.json answer []",
          W.amend_record_ownership_errors(G0) == []
          and W.amend_record_ownership_errors({"nodes": []},
                                               _mk_run("r_nograph", None, [])) == [])
    r_badhead = _mk_run("r_badhead", ["not", "a", "dict"], [])
    check("amend_record_ownership_errors: a non-dict graph.json or non-dict graph answers []",
          W.amend_record_ownership_errors({"nodes": [{"id": "X.1"}]}, r_badhead) == []
          and W.amend_record_ownership_errors(None, r_badhead) == [])
    r_null = _mk_run("r_nullnodes", {"nodes": [{"id": "X.1"}]}, ["X.1.json"])
    check("amend_record_ownership_errors: a graph claiming no record path answers []",
          W.amend_record_ownership_errors({"nodes": []}, r_null) == []
          and W.amend_record_ownership_errors({"nodes": [{"bad": 1}]}, r_null) == [])

    r_fa = _mk_run("r_fan2agg", {"nodes": [_fan("X")]}, ["X.1.json"])
    e_fa = W.amend_record_ownership_errors({"nodes": [{"id": "X.1"}]}, r_fa)
    check("amend_record_ownership_errors: fan item -> new aggregate refuses with ONE error",
          len(e_fa) == 1 and e_fa[0]["node"] == "X.1" and e_fa[0]["field"] == "id")
    check("amend_record_ownership_errors: the fan->agg error names the stale record and claimant",
          len(e_fa) == 1
          and "amend refused: nodes/X.1.json was committed as fan item 1 of node 'X'"
          in e_fa[0]["msg"]
          and "the new graph claims the same path as the aggregate record of node 'X.1'"
          in e_fa[0]["msg"]
          and "Unlink nodes/X.1.json or choose a different node id" in e_fa[0]["msg"])

    r_af = _mk_run("r_agg2fan", {"nodes": [{"id": "X.1"}]}, ["X.1.json"])
    e_af = W.amend_record_ownership_errors({"nodes": [_fan("X")]}, r_af)
    check("amend_record_ownership_errors: aggregate -> new fan item refuses (mirror)",
          len(e_af) == 1 and e_af[0]["node"] == "X"
          and "was committed as the aggregate record of node 'X.1'" in e_af[0]["msg"]
          and "the new graph claims the same path as fan item 1 of node 'X'" in e_af[0]["msg"])

    r_same_fan = _mk_run("r_samefan", {"nodes": [_fan("X")]}, ["X.1.json"])
    check("amend_record_ownership_errors: a fan keeping its item ledger lands",
          W.amend_record_ownership_errors({"nodes": [_fan("X", ("a", "b", "c"))]},
                                          r_same_fan) == [])
    check("amend_record_ownership_errors: a node keeping its own aggregate lands",
          W.amend_record_ownership_errors({"nodes": [{"id": "X.1", "goal": "edit"}]},
                                          r_af) == [])
    r_nofanout = _mk_run("r_nofanout", {"nodes": [{"id": "X"}]}, ["X.1.json"])
    check("amend_record_ownership_errors: a prior node without a fanout claims no item path",
          W.amend_record_ownership_errors({"nodes": [{"id": "X.1"}]}, r_nofanout) == [])
    r_orphan = _mk_run("r_orphan", {"nodes": [{"id": "Y.1"}]}, ["zzz.json"])
    check("amend_record_ownership_errors: an orphan file has no prior owner and lands",
          W.amend_record_ownership_errors({"nodes": [{"id": "zzz"}]}, r_orphan) == [])
    check("amend_record_ownership_errors: a file the new graph does not claim is skipped",
          W.amend_record_ownership_errors({"nodes": [{"id": "other"}]}, r_fa) == [])

    r_multi = _mk_run("r_multi", {"nodes": [_fan("X")]},
                      ["X.1.json", "X.2.json", "notes.txt"])
    (r_multi / "nodes" / "X.9.json").mkdir()
    e_multi = W.amend_record_ownership_errors({"nodes": [{"id": "X.1"}, {"id": "X.2"}]},
                                              r_multi)
    check("amend_record_ownership_errors: every colliding record errors (dirs/non-json skipped)",
          len(e_multi) == 2 and [e["node"] for e in e_multi] == ["X.1", "X.2"])

    r_tl = _mk_run("r_timeline", {"nodes": [_fan("X")]}, ["X.1.json"])
    (r_tl / "amends.jsonl").write_text(json.dumps(
        {"at": 1, "old": {"nodes": [{"id": "X.1"}]}, "new": {"nodes": [_fan("X")]}}) + "\n")
    e_tl = W.amend_record_ownership_errors({"nodes": [{"id": "X.1"}]}, r_tl)
    check("amend_record_ownership_errors: the newest committing revision owns the record",
          len(e_tl) == 1 and "committed as fan item 1 of node 'X'" in e_tl[0]["msg"])

    r_gone = _mk_run("r_amendedaway", {"nodes": [{"id": "Y"}]}, ["X.1.json"])
    (r_gone / "amends.jsonl").write_text(json.dumps(
        {"at": 1, "old": {"nodes": [_fan("X")]}, "new": {"nodes": [{"id": "Y"}]}}) + "\n")
    e_gone = W.amend_record_ownership_errors({"nodes": [{"id": "X.1"}]}, r_gone)
    check("amend_record_ownership_errors: an amended-away fan still owns its committed item record",
          len(e_gone) == 1 and "committed as fan item 1 of node 'X'" in e_gone[0]["msg"])

    r_torn = _mk_run("r_torn", {"nodes": [{"id": "X.1"}]}, ["X.1.json"])
    (r_torn / "amends.jsonl").write_text("not json\n")
    e_torn = W.amend_record_ownership_errors({"nodes": [_fan("X")]}, r_torn)
    check("amend_record_ownership_errors: a torn amends log leaves the head governing",
          len(e_torn) == 1
          and "committed as the aggregate record of node 'X.1'" in e_torn[0]["msg"])
finally:
    shutil.rmtree(_TMP, ignore_errors=True)

print("OK: %d failure(s)" % fails)
sys.exit(1 if fails else 0)
