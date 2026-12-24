#!/usr/bin/env python3
"""est-043wk part 1 — the read side: one graph load, one set of graph states,
a bounded cache between requests, delta amend rows, and the overview/detail
answer shapes.

What is pinned here:
  A. wfcommon.efp/_efp keeps EVERY un-tainted ancestor value in the memo (a
     diamond graph's ancestors are hashed once, not once per dependent); a
     tainted (cycle-cut) value never enters the memo; every value equals the
     un-memoized walk.
  B. One request shares ONE loaded graph, ONE set of graph states and their
     memos: run_state, node_facts and explain_stale inside one read_scope do
     not re-read graph.json or the amend ledger per node, and their answers are
     the same as a cold, cache-cleared walk.
  C. The between-request cache is keyed by file size+mtime: a second read of an
     unchanged run reads no record; rewriting ONE record re-reads that record
     only, and its state moves.
  D. amends.jsonl delta-v1 rows: the writer stores what changed instead of two
     whole graphs, the first row of a log keeps the whole-graph form; the
     reader resolves both forms to the same graphs, snapshots, revision token
     and commit repair; a mixed log (old rows then delta rows) reads the same
     as its all-legacy twin; malformed rows still skip.
  E. wfcommon.run_overview / node_detail / read_revision: the overview draws
     the graph (id, type, title, state, after, times, blocked_by, short
     reason), carries shared graph keys ONCE, bounds the reason, and answers a
     matching `since` token with the tiny unchanged reply; the detail answer
     carries goal/context/schema, outputs and metrics of one node.
  F. The door's act_status takes the same path: one amend-timeline build for the
     whole request (two calls -> one build), answers identical to a cold walk.
  G/H. The revision token moves when a runner's lock is released, also when the
     kernel ledger shows no row for it and only the probe knows.
  I. The ledger row reader equals json.loads on every spelling and shares equal
     node definitions.
  J. Cached timelines share one byte budget; concurrent cold requests build once.

Standalone, stdlib only: python3 tests/test_read_side_043wk.py
"""
import importlib, json, os, sys, tempfile, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
sys.path.insert(0, str(BUILD))

_tmp = tempfile.TemporaryDirectory(prefix=".tmp-043wk-", dir=HERE)
HOME = Path(_tmp.name)
os.environ["HERMES_HOME"] = str(HOME)
os.environ["WF_RUNS_ROOT"] = str(HOME / "workflows")
(HOME / "config.yaml").write_text("model:\n  default: test-model\n")
RUNS = Path(os.environ["WF_RUNS_ROOT"])
RUNS.mkdir(parents=True, exist_ok=True)

import wfcommon as c

FAILS = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail and not cond else ""))
    if not cond:
        FAILS.append(name)


def mk_node(nid, **kw):
    n = {"id": nid, "type": "agent", "goal": f"goal {nid}", "after": [], "timeout": 600}
    n.update(kw)
    return n


def graph_of(nodes, **top):
    g = {"name": "t", "nodes": nodes}
    g.update(top)
    return g


def efp_of(graph, nid, rule=c.FP_RULE_VERSION):
    byid = {n["id"]: n for n in graph["nodes"]}
    return c.efp(byid, byid[nid], rule=rule)


def rec_for(graph, nid, **kw):
    r = {"status": "done", "efp": efp_of(graph, nid), "fp_rule_version": c.FP_RULE_VERSION,
         "ms": 1000, "started": "2026-12-23T00:00:01+00:00", "output": {"ok": True}}
    r.update(kw)
    return r


def write_run(rid, graph, rows=(), records=None, gates=None):
    d = RUNS / rid
    (d / "nodes").mkdir(parents=True, exist_ok=True)
    (d / "gates").mkdir(parents=True, exist_ok=True)
    (d / "events.jsonl").write_text(json.dumps({"ts": "2026-12-23T00:00:00+00:00",
                                                "event": "run.started"}) + "\n")
    (d / "run.json").write_text(json.dumps({"run_id": rid, "name": graph.get("name", rid),
                                            "status": "running",
                                            "started": "2026-12-23T00:00:00+00:00"}))
    for row in rows:
        pass
    if rows:
        with (d / "amends.jsonl").open("a", encoding="utf-8") as fh:
            for row in rows:
                fh.write(json.dumps(row) + "\n")
    for name, rec in (records or {}).items():
        (d / "nodes" / f"{name}.json").write_text(json.dumps(rec))
    for name, ans in (gates or {}).items():
        (d / "gates" / f"{name}.json").write_text(json.dumps(ans))
    (d / "graph.json").write_text(json.dumps(graph, indent=2))
    return d


def clear_read_cache():
    c._READ_CACHE.clear()


# ---------------------------------------------------------------- A. efp memo
def diamond():
    """n0 -> (a, b, c) -> d -> e : shared ancestors several paths reach."""
    nodes = [mk_node("n0")]
    for x in ("a", "b", "c"):
        nodes.append(mk_node(x, after=["n0"]))
    nodes.append(mk_node("d", after=["a", "b", "c"]))
    nodes.append(mk_node("e", after=["d", "a"]))
    return graph_of(nodes)


def t_memo():
    g = diamond()
    byid = {n["id"]: n for n in g["nodes"]}
    plain = {n["id"]: c.efp(byid, n) for n in g["nodes"]}
    memo = {}
    got = {n["id"]: c.efp(byid, n, memo=memo) for n in g["nodes"]}
    check("A1 memoized values equal the un-memoized walk", got == plain)
    anc = {nid for nid, _rule in memo}
    check("A2 every node's value is in the memo (ancestors included)",
          anc == {"n0", "a", "b", "c", "d", "e"}, str(sorted(anc)))
    # one call on the leaf fills its whole closure
    memo2 = {}
    c.efp(byid, byid["e"], memo=memo2)
    check("A3 one leaf walk memoizes its ancestors",
          {"n0", "a", "b", "d", "e"} <= {nid for nid, _r in memo2}, str(sorted(memo2)))
    # two rules in one memo stay distinct
    memo3 = {}
    v1 = c.efp(byid, byid["e"], memo=memo3)
    memo3.clear()
    v2 = c.efp(byid, byid["e"], rule=c.FP_RULE_LEGACY, memo=memo3)
    check("A4 keys are (id, rule)", ("e", c.FP_RULE_LEGACY) in memo3 and
          ((v1 == v2) or ("e", c.FP_RULE_VERSION) not in memo3))


def t_tainted():
    # A malformed cyclic byid: the cut value must NOT be memoized.
    nodes = [mk_node("x", after=["y"]), mk_node("y", after=["x"])]
    byid = {n["id"]: n for n in nodes}
    memo = {}
    v = c.efp(byid, byid["x"], memo=memo)
    check("A5 cycle walk stores nothing tainted in the memo",
          memo == {} and isinstance(v, str) and len(v) == 16, str(memo))


# ------------------------------------------------- B. one request, one graph load
def two_state_run(rid):
    """state 0: n0, n1, n2(n2 after n1 after n0). Amend 1 changes n1's goal;
    n0 passed before, n2 committed before -> both stale after the amend."""
    g0 = graph_of([mk_node("n0"), mk_node("n1", after=["n0"]),
                   mk_node("n2", after=["n1"]), mk_node("n3", after=["n0"])],
                  defaults={"timeout": 600})
    g1 = graph_of([mk_node("n0"), mk_node("n1", after=["n0"], goal="goal n1 v2"),
                   mk_node("n2", after=["n1"]), mk_node("n3", after=["n0"])],
                  defaults={"timeout": 600})
    recs = {"n0": rec_for(g0, "n0"), "n2": rec_for(g0, "n2"),
            "n3": rec_for(g0, "n3")}
    rows = [{"at": "2026-12-23T01:00:00+00:00", "old": g0, "new": g1,
             "base_revision": None, "cas": False}]
    return write_run(rid, g1, rows, recs), recs


def t_one_request():
    d, _ = two_state_run("20990101-000101-one-request")
    clear_read_cache()
    jload = c.jload
    counts = {"graph": 0, "amends": 0}
    orig_build = c._AmendTimeline._build

    def counting_build(self, run_dir):
        counts["amends"] += 1
        return orig_build(self, run_dir)

    def counting_jload(p, *a, **k):
        p = str(p)
        if p.endswith("/graph.json"):
            counts["graph"] += 1
        return jload(p, *a, **k)

    c.jload = counting_jload
    c._AmendTimeline._build = counting_build
    try:
        with c.read_scope():
            st = c.run_state(d)
            facts = [c.node_facts(d, n) for n in ("n0", "n2", "n3")]
            reasons = [c.explain_stale(d, n) for n in ("n0", "n2", "n3", "n2")]
            ctx = c.read_ctx(d)
            efp2 = [c.efp(ctx.byid(), ctx.byid()[n], memo=ctx.memo()) for n in ("n0", "n2", "n3")]
        check("B1 one graph.json load for run_state + facts + stale reasons",
              counts["graph"] == 1, str(counts))
        check("B2 one amend-timeline build for the same request",
              counts["amends"] == 1, str(counts))
        check("B3 the stale reasons are the shared answer (n2 stale, n0/n3 current)",
              reasons[0] is None and reasons[2] is None and reasons[1] == reasons[3]
              and reasons[1].startswith("stale because n1:"), str(reasons))
        # equality with a cold walk (cache cleared, no scope)
        clear_read_cache()
        cold_st = c.run_state(d)
        cold_facts = [c.node_facts(d, n) for n in ("n0", "n2", "n3")]
        cold_reasons = [c.explain_stale(d, n) for n in ("n0", "n2", "n3")]
        check("B4 warm answers equal a cold walk",
              json.dumps(st["nodes"], sort_keys=True, default=str)
              == json.dumps(cold_st["nodes"], sort_keys=True, default=str)
              and json.dumps(facts, sort_keys=True, default=str)
              == json.dumps(cold_facts, sort_keys=True, default=str)
              and reasons[:3] == cold_reasons)
        ctx2 = c.read_ctx(d)
        check("B5 fingerprints via the shared memo equal the cold walk",
              efp2 == [c.efp(c.read_ctx(d).byid(), c.read_ctx(d).byid()[n]) for n in ("n0", "n2", "n3")]
              and ctx2.byid() is c.read_ctx(d).byid())
    finally:
        c.jload = jload
        c._AmendTimeline._build = orig_build


# ------------------------------------------------- C. bounded cache between requests
def t_between_requests():
    g = graph_of([mk_node("n0"), mk_node("n1", after=["n0"])], defaults={"timeout": 600})
    d = write_run("20990101-000102-cache", g, records={"n0": rec_for(g, "n0")})
    clear_read_cache()
    jload = c.jload
    reads = []

    def counting_jload(p, *a, **k):
        p = str(p)
        if "/nodes/" in p:
            reads.append(os.path.basename(p))
        return jload(p, *a, **k)

    c.jload = counting_jload
    try:
        ov1 = c.run_overview(d)
        first = list(reads)
        reads.clear()
        ov2 = c.run_overview(d)
        second = list(reads)
        check("C1 first overview read the node records", "n0.json" in first, str(first))
        check("C2 a refresh with nothing changed reads no record", second == [], str(second))
        check("C3 the refresh answer is the same overview", ov1 == ov2)
        # rewrite ONE record (new size + mtime): only that record is re-read
        reads.clear()
        rec = dict(json.loads((d / "nodes" / "n0.json").read_text()))
        rec["output"] = {"ok": True, "note": "changed-content"}
        (d / "nodes" / "n0.json").write_text(json.dumps(rec))
        ov3 = c.run_overview(d)
        check("C4 one changed record re-reads that record only",
              reads == ["n0.json"], str(reads))
        check("C5 the changed record moves the revision token",
              ov3["revision"] != ov2["revision"])
        check("C6 a matching since token answers the tiny unchanged reply",
              c.run_overview(d, since=ov3["revision"])
              == {"id": d.name, "revision": ov3["revision"], "unchanged": True})
        check("C7 an unknown since token answers the full overview",
              "nodes" in c.run_overview(d, since="0000000000000000"))
    finally:
        c.jload = jload


def t_same_size_rewrite():
    """est-043wk rework: a same-size rewrite that restores mtime is STILL a
    change. ext4 timestamps advance in 1 ms steps, so (size, mtime) repeats
    inside one tick; the witness digest catches it, the stamp carries
    ctime/ino too, and every cache and the revision token move."""
    g = graph_of([mk_node("n0"), mk_node("n1", after=["n0"])], defaults={"timeout": 600})
    d = write_run("20990101-000112-samesize", g,
                  records={"n0": rec_for(g, "n0", output={"v": "AAAA"})})
    clear_read_cache()
    ov1 = c.run_overview(d)
    det1 = c.node_detail(d, "n0")
    check("C7b the fixture starts with the old output",
          det1.get("facts", {}).get("output") == {"v": "AAAA"})
    p = d / "nodes" / "n0.json"
    st0 = os.stat(p)
    old = p.read_text()
    new = old.replace('"AAAA"', '"BBBB"')
    p.write_text(new)
    os.utime(p, ns=(st0.st_atime_ns, st0.st_mtime_ns))   # same size AND same mtime
    ov2 = c.run_overview(d)
    det2 = c.node_detail(d, "n0")
    check("C8a a same-size same-mtime rewrite moves the revision token",
          ov2["revision"] != ov1["revision"], str(ov1["revision"]))
    check("C8b the cached detail shows the new output, never the old",
          det2.get("facts", {}).get("output") == {"v": "BBBB"},
          str(det2.get("facts", {}).get("output")))
    check("C8c a since token from before the rewrite answers the full overview",
          "nodes" in c.run_overview(d, since=ov1["revision"]))
    clear_read_cache()
    fresh_ov = c.run_overview(d)
    fresh_det = c.node_detail(d, "n0")
    check("C8d cached overview and detail equal a fresh read after the rewrite",
          ov2 == fresh_ov and det2 == fresh_det
          and fresh_det["facts"]["output"] == {"v": "BBBB"})
    # the atomic-replace writer shape: same size, same mtime, NEW inode
    st1 = os.stat(p)
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(old)
    os.replace(tmp, p)
    os.utime(p, ns=(st1.st_atime_ns, st1.st_mtime_ns))
    ov4 = c.run_overview(d)
    det4 = c.node_detail(d, "n0")
    check("C9 a same-size same-mtime atomic replace is seen (no old output)",
          ov4["revision"] != ov2["revision"]
          and det4.get("facts", {}).get("output") == {"v": "AAAA"},
          str(det4.get("facts", {}).get("output")))
    # natural same-tick flips: every rewrite must move the token
    seen = {ov4["revision"]}
    for i in range(6):
        cur = p.read_text()
        nxt = cur.replace('"AAAA"', '"BBBB"') if '"AAAA"' in cur else cur.replace('"BBBB"', '"AAAA"')
        stx = os.stat(p)
        p.write_text(nxt)
        os.utime(p, ns=(stx.st_atime_ns, stx.st_mtime_ns))
        seen.add(c.run_overview(d)["revision"])
    check("C10 every same-tick same-size rewrite moves the revision token",
          len(seen) == 7, str(len(seen)))


def t_cold_witness_same_tick():
    """est-043wk rework 3: a witness observed INSIDE the hot window must not be
    frozen and reused if a same-tick same-size in-place rewrite landed after
    it. Fill the cache while hot; rewrite AAAA->BBBB in place inside ONE
    filesystem tick with IDENTICAL raw stat (size, mtime_ns, ctime_ns, ino);
    sleep past FS_STAMP_GRANULARITY_NS; the first cold read must recompute the
    witness: overview, detail, revision and `since` equal a fresh computation
    over the new bytes (and the token moved off the pre-rewrite one)."""
    g = graph_of([mk_node("n0"), mk_node("n1", after=["n0"])], defaults={"timeout": 600})
    d = write_run("20990101-000114-coldsame", g,
                  records={"n0": rec_for(g, "n0", output={"v": "AAAA"})})
    p = d / "nodes" / "n0.json"
    old_stubs = c._lock_probe_child, c._proc_locks_index, c._liveness_inputs
    c._lock_probe_child = lambda *a, **k: "free"
    c._proc_locks_index = lambda *a, **k: {}
    c._liveness_inputs = lambda r: ("const",)
    try:
        rec_a = p.read_text()
        rec_b = rec_a.replace('"AAAA"', '"BBBB"')
        # The bug shape is a same-size in-place rewrite inside ONE filesystem
        # tick: raw (size, mtime_ns, ctime_ns, ino) unchanged. Many CI
        # filesystems report nanosecond ctime, so two writes can never share a
        # tick there; freeze the stat view of THIS file to the pre-write raw
        # tuple instead of betting on filesystem clock granularity. The bytes
        # on disk really change (AAAA -> BBBB) and the witness must catch it.
        class FrozenStat:
            def __init__(self, base, mtime_ns, ctime_ns):
                self._base = base
                self.st_mtime_ns = mtime_ns
                self.st_ctime_ns = ctime_ns

            def __getattr__(self, name):
                return getattr(self._base, name)

        real_stat = os.stat
        frozen = {"raw": None}
        pkey = str(p)

        def stat_view(path, *a, **k):
            st = real_stat(path, *a, **k)
            raw = frozen["raw"]
            if raw is not None and str(path) == pkey:
                return FrozenStat(st, raw[1], raw[2])
            return st

        p.write_text(rec_a)
        c._READ_CACHE.clear()
        ctx = c.read_ctx(d)
        ctx.record("n0")                     # fills the record cache while HOT
        stamp_a = c._run_read_cache(d).records["n0"][0]
        st0 = real_stat(p)
        raw0 = (st0.st_size, st0.st_mtime_ns, st0.st_ctime_ns, st0.st_ino)
        p.write_text(rec_b)
        frozen["raw"] = raw0
        os.stat = stat_view
        try:
            st1 = os.stat(p)
            raw1 = (st1.st_size, st1.st_mtime_ns, st1.st_ctime_ns, st1.st_ino)
            check("C11a same-size in-place rewrite inside one tick kept the identical raw stat",
                  stamp_a is not None and raw0 == raw1 and raw1 == tuple(stamp_a[:4])
                  and p.read_text() == rec_b,
                  f"raw0={raw0} raw1={raw1} stamp={stamp_a and tuple(stamp_a[:4])}")
            if stamp_a is None or raw0 != raw1 or raw1 != tuple(stamp_a[:4]):
                return
            stamp_a = stamp_a
            time.sleep((c.FS_STAMP_GRANULARITY_NS / 1e9) + 0.25)
            # cached read after the hot window closed
            cached_ov = c.run_overview(d)
            cached_det = c.node_detail(d, "n0")
            cached_rev = c.read_revision(d)
            # the pre-rewrite token: same current stamps for every other file, the
            # saved pre-rewrite stamp (witness of AAAA) for the rewritten record
            pkey = str(p)
            real_stamp = c._fs_stamp

            def _pre_stamp(path):
                if str(path) == pkey:
                    return stamp_a
                return real_stamp(path)

            c._fs_stamp = _pre_stamp
            try:
                old_token = c.read_revision(d)
            finally:
                c._fs_stamp = real_stamp
            cached_since = c.run_overview(d, since=old_token)
            # fresh computation over the new bytes: no record cache, no frozen
            # witness (equal to a fresh process's main computation)
            c._READ_CACHE.clear()
            c._FS_STAMP_WITNESS.clear()
            fresh_ov = c.run_overview(d)
            fresh_det = c.node_detail(d, "n0")
            fresh_rev = c.read_revision(d)
            fresh_since = c.run_overview(d, since=old_token)
            check("C11b the cached detail shows the new content after the tick closed",
                  cached_det.get("facts", {}).get("output") == {"v": "BBBB"},
                  str(cached_det.get("facts", {}).get("output")))
            check("C11c cached overview, detail and revision equal a fresh computation",
                  cached_ov == fresh_ov and cached_det == fresh_det
                  and cached_rev == fresh_rev)
            check("C11d the revision token moved off the pre-rewrite token",
                  cached_rev != old_token and fresh_rev != old_token,
                  "%s == %s" % (cached_rev, old_token))
            check("C11e `since` on the pre-rewrite token answers the full overview",
                  "nodes" in cached_since and cached_since == fresh_since
                  and cached_since == fresh_ov)
        finally:
            os.stat = real_stat
            c._lock_probe_child, c._proc_locks_index, c._liveness_inputs = old_stubs
            c._FS_STAMP_WITNESS.clear()
    finally:
        c._lock_probe_child, c._proc_locks_index, c._liveness_inputs = old_stubs
        c._FS_STAMP_WITNESS.clear()


def t_liveness_revision():
    """est-043wk rework: liveness has no file witness. A held flock reads
    live/running; after its holder dies the SAME file stamps must NOT answer
    {'unchanged': true} over the live -> interrupted flip."""
    import fcntl
    g = graph_of([mk_node("a"), mk_node("b", after=["a"])], defaults={"timeout": 600})
    d = write_run("20990101-000113-live-token", g)
    lock = d / "runner.lock"
    fd = os.open(str(lock), os.O_CREAT | os.O_RDWR, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        clear_read_cache()
        ov_live = c.run_overview(d)
        check("G1 a held runner.lock reads running/live",
              ov_live["status"] == "running" and ov_live["runner_live"] is True,
              str((ov_live["status"], ov_live["runner_live"])))
        t_live = ov_live["revision"]
        check("G2 a matching since token is unchanged while the lock is held",
              c.run_overview(d, since=t_live)
              == {"id": d.name, "revision": t_live, "unchanged": True})
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)
    ov_after = c.run_overview(d, since=t_live)
    fresh = c.run_overview(d)
    check("G3 releasing the lock moves the token (no unchanged on a liveness flip)",
          isinstance(ov_after, dict) and "nodes" in ov_after
          and ov_after["revision"] != t_live, str(ov_after)[:120])
    check("G4 the post-release answer is the fresh interrupted overview",
          ov_after == fresh and fresh["status"] == "interrupted"
          and fresh["runner_live"] is False,
          str((ov_after.get("status"), fresh.get("status"))))
    t0 = fresh["revision"]
    (d / "stop.request").write_text("stop\n")
    t1 = c.read_revision(d)
    check("G5 stop.request moves the revision token", t1 != t0)
    (d / "stop.request").unlink()
    (d / "interruptions").mkdir(exist_ok=True)
    (d / "interruptions" / "a.json").write_text("{}")
    t2 = c.read_revision(d)
    check("G6 interruptions/ moves the revision token", t2 != t1)


# ------------------------------------------------- D. delta amend rows
def t_delta_shapes():
    g0 = graph_of([mk_node("a"), mk_node("b", after=["a"]), mk_node("c", after=["b"])],
                  defaults={"timeout": 600}, description="v0")
    # change b, add d, remove c, reorder, top-level description change, drop a top key
    g1 = graph_of([mk_node("d", after=["a"]), mk_node("b", after=["a"], goal="b2"),
                   mk_node("a")], defaults={"timeout": 700})
    payload = c.amend_delta_payload(g0, g1)
    check("D1 payload names changed/added/removed nodes (a is unchanged)",
          set(payload["nodes"]) == {"b", "c", "d"}
          and "o" in payload["nodes"]["c"] and "n" not in payload["nodes"]["c"]
          and "n" in payload["nodes"]["d"] and "o" not in payload["nodes"]["d"]
          and set(payload["nodes"]["b"]) == {"o", "n"},
          str({k: sorted(v) for k, v in payload["nodes"].items()}))
    check("D2 payload names changed top-level keys (description, defaults)",
          set(payload["top"]) == {"description", "defaults"}, str(sorted(payload["top"])))
    check("D3 payload carries the order only because it moved",
          payload.get("order") == ["d", "b", "a"], str(payload.get("order")))
    row = {"fmt": "delta-v1", **payload}
    back = c.amend_apply_delta(g0, row)
    check("D4 delta applied to its base is the new graph exactly", back == g1)
    # an unchanged graph makes an empty payload and no order key
    p2 = c.amend_delta_payload(g0, json.loads(json.dumps(g0)))
    check("D5 an unchanged graph is an empty delta with no order key",
          p2["nodes"] == {} and p2["top"] == {} and "order" not in p2, str(p2))
    # row body: first row whole-graph form, later row delta form
    body0 = c.amend_row_body(g0, g1, anchor="first")
    body1 = c.amend_row_body(g0, g1, anchor="anchor")
    check("D6 the first row of a log keeps old/new whole graphs",
          "old" in body0 and "new" in body0 and "fmt" not in body0)
    check("D7 a later row is a delta row with content digests and no whole graph",
          body1.get("fmt") == "delta-v1" and "old" not in body1 and "new" not in body1
          and body1["old_sha"] == c.graph_content_sha(g0)
          and body1["new_sha"] == c.graph_content_sha(g1))
    check("D8 a torn tail anchor falls back to the whole-graph form",
          "new" in c.amend_row_body(g0, g1, anchor="torn"))


def t_delta_ledger():
    """The same three-graph history as legacy rows and as one whole row + deltas."""
    g0 = graph_of([mk_node("a"), mk_node("b", after=["a"]), mk_node("c", after=["b"])],
                  defaults={"timeout": 600})
    g1 = graph_of([mk_node("a"), mk_node("b", after=["a"], goal="b v2"),
                   mk_node("c", after=["b"])], defaults={"timeout": 600})
    g2 = graph_of([mk_node("a"), mk_node("b", after=["a"], goal="b v2"),
                   mk_node("c", after=["b"], goal="c v2")], defaults={"timeout": 600})
    at = ["2026-12-23T01:00:00+00:00", "2026-12-23T02:00:00+00:00"]
    legacy = [{"at": at[0], "old": g0, "new": g1, "base_revision": None, "cas": False},
              {"at": at[1], "old": g1, "new": g2, "base_revision": None, "cas": False}]
    delta = [{"at": at[0], **c.amend_row_body(g0, g1, anchor="first"), "base_revision": None, "cas": False},
             {"at": at[1], **c.amend_row_body(g1, g2, anchor="anchor"), "base_revision": None, "cas": False}]
    recs = {"a": rec_for(g0, "a"), "b": rec_for(g0, "b"), "c": rec_for(g0, "c")}
    dl = write_run("20990101-000103-ledger-legacy", g2, legacy, recs)
    dd = write_run("20990101-000104-ledger-delta", g2, delta, recs)
    check("D9 the delta ledger is smaller than the legacy one",
          (dd / "amends.jsonl").stat().st_size < (dl / "amends.jsonl").stat().st_size)
    clear_read_cache()
    sl = c._amend_snapshots(dl)
    sd = c._amend_snapshots(dd)
    check("D10 both row forms give the same snapshots (ts, old, new)", sl == sd,
          f"{len(sl)} vs {len(sd)}")
    check("D11 the last delta row resolves to the head graph",
          c.amend_timeline_graphs(c._amend_rows(dd))[-1][2] == g2)
    rl, rd = c.graph_revision(dl), c.graph_revision(dd)
    check("D12 both ledgers name the same graph revision", rl == rd and rl.startswith("2:"),
          f"{rl} vs {rd}")
    rl_reasons = {n: c.explain_stale(dl, n) for n in ("a", "b", "c")}
    rd_reasons = {n: c.explain_stale(dd, n) for n in ("a", "b", "c")}
    check("D13 the stale reasons agree across both row forms",
          rl_reasons == rd_reasons and rl_reasons["a"] is None
          and rd_reasons["b"].startswith("stale because b:")
          and rd_reasons["c"].startswith("stale because b:"), str(rd_reasons))
    # commit repair from a delta ledger: delete graph.json, repair rewrites g2
    (dd / "graph.json").write_text(json.dumps(g0, indent=2))
    rev = c.amend_commit_repair(dd)
    check("D14 amend_commit_repair restores the head from a delta ledger",
          rev is not None and json.loads((dd / "graph.json").read_text()) == g2, str(rev))
    check("D15 a second repair is a no-op", c.amend_commit_repair(dd) is None)
    # mixed log: two legacy rows then a delta row
    g3 = graph_of([mk_node("a"), mk_node("b", after=["a"], goal="b v3"),
                   mk_node("c", after=["b"], goal="c v2")], defaults={"timeout": 600})
    mixed = legacy + [{"at": "2026-12-23T03:00:00+00:00",
                       **c.amend_row_body(g2, g3, anchor="anchor"), "base_revision": None, "cas": False}]
    all_legacy = legacy + [{"at": "2026-12-23T03:00:00+00:00", "old": g2, "new": g3,
                            "base_revision": None, "cas": False}]
    dm = write_run("20990101-000105-ledger-mixed", g3, mixed, recs)
    da = write_run("20990101-000106-ledger-alllegacy", g3, all_legacy, recs)
    check("D16 a mixed log reads the same snapshots as its all-legacy twin",
          c._amend_snapshots(dm) == c._amend_snapshots(da) and len(c._amend_snapshots(dm)) == 3)
    check("D17 a mixed log explains staleness the same way",
          {n: c.explain_stale(dm, n) for n in ("a", "b", "c")}
          == {n: c.explain_stale(da, n) for n in ("a", "b", "c")})
    # malformed row still skipped; a delta row after an unresolvable tail is skipped
    # a malformed line breaks the anchor chain: a delta row after it cannot
    # resolve against a base that skipped the torn row and is skipped; the
    # whole-graph row after it stands on its own.
    dk = write_run("20990101-000107-ledger-torn", g2, [], recs)
    (dk / "amends.jsonl").write_text(
        json.dumps({"at": at[0], **c.amend_row_body(g0, g1, anchor="first")}) + "\n"
        + "{not json\n"
        + json.dumps({"at": at[1], **c.amend_row_body(g1, g2, anchor="anchor")}) + "\n"
        + json.dumps({"at": "2026-12-23T03:00:00+00:00", "old": g2, "new": g2}) + "\n")
    snaps = c._amend_snapshots(dk)
    check("D18 a delta row after a torn line is skipped, whole-graph rows survive",
          len(snaps) == 2 and snaps[-1][2] == g2["nodes"], str(len(snaps)))
    # anchor probe
    check("D19 amend_ledger_anchor reports first / anchor for the two ledgers",
          c.amend_ledger_anchor(RUNS / "20990101-000199-absent") == "first"
          and c.amend_ledger_anchor(dd) == "anchor")


# ------------------------------------------------- E. overview + detail
def t_overview_detail():
    g0 = graph_of([mk_node("a", schema={"required": ["ok"]}, context="shared ctx"),
                   mk_node("b", after=["a"], title="Bee"),
                   mk_node("c", after=["b"]),
                   mk_node("g1", type="gate", after=["a"], question="go?")],
                  defaults={"timeout": 600}, description="the run")
    recs = {"a": rec_for(g0, "a", output={"ok": True, "big": "x" * 500}),
            "g1": {"status": "done", "efp": efp_of(g0, "g1"),
                   "fp_rule_version": c.FP_RULE_VERSION,
                   "output": {"answer": "ship", "_def": efp_of(g0, "g1"),
                              "fp_rule_version": c.FP_RULE_VERSION,
                              "at": "2026-12-23T00:30:00+00:00"}}}
    ans = {"answer": "ship", "_def": efp_of(g0, "g1"),
           "fp_rule_version": c.FP_RULE_VERSION, "at": "2026-12-23T00:30:00+00:00"}
    d = write_run("20990101-000108-overview", g0, records=recs, gates={"g1": ans})
    clear_read_cache()
    ov = c.run_overview(d)
    row = {n["id"]: n for n in ov["nodes"]}
    check("E1 overview carries run identity and counts",
          ov["id"] == d.name and ov["nodes_total"] == 4 and ov["nodes_done"] == 2, str(ov.get("counts")))
    check("E2 overview node row has id, type, title, state and edges",
          row["b"]["title"] == "Bee" and row["b"]["state"] == "pending"
          and row["b"]["after"] == ["a"] and row["a"]["type"] == "agent")
    check("E3 blocked_by rides the pending node whose parent is unsettled",
          row["c"].get("blocked_by") and row["c"]["reason"].startswith("blocked:"), str(row["c"]))
    check("E4 overview does NOT ship the node prose (goal/context/schema/output)",
          not ({"goal", "context", "schema", "output"} & set(row["a"])))
    check("E5 graph-level keys are sent once under shared",
          ov["shared"].get("defaults") == {"timeout": 600}
          and ov["shared"].get("description") == "the run")
    check("E6 gate answers ride the overview", ov.get("gates", {}).get("g1", {}).get("answer") == "ship",
          str(ov.get("gates")))
    check("E7 the revision token is present and stable", isinstance(ov["revision"], str)
          and ov["revision"] == c.read_revision(d))
    det = c.node_detail(d, "a")
    check("E8 detail carries goal, context, schema and outputs",
          det["def"]["goal"] == "goal a" and det["def"]["context"] == "shared ctx"
          and det["def"]["schema"] == {"required": ["ok"]}
          and det["facts"]["output"]["ok"] is True, str(sorted(det.get("def", {}))))
    check("E9 detail carries metrics and times", "ms" in det and det["ms"] == 1000)
    check("E10 detail of an unknown node is None", c.node_detail(d, "nope") is None)
    # stale reason lives in detail, not in the overview
    g1 = graph_of([mk_node("a", schema={"required": ["ok"]}, context="shared ctx", goal="a v2"),
                   mk_node("b", after=["a"], title="Bee"),
                   mk_node("c", after=["b"]),
                   mk_node("g1", type="gate", after=["a"], question="go?")],
                  defaults={"timeout": 600}, description="the run")
    ds = write_run("20990101-000109-overview-stale", g1,
                   [{"at": "2026-12-23T01:00:00+00:00", "old": g0, "new": g1}], recs)
    clear_read_cache()
    ovs = c.run_overview(ds)
    rows = {n["id"]: n for n in ovs["nodes"]}
    check("E11 the overview's stale reason is short and names the amend",
          rows["a"].get("reason") == "amended: definition changed", str(rows["a"]))
    dets = c.node_detail(ds, "a")
    check("E12 the detail answer carries the field-level stale verdict",
          dets["facts"].get("stale_because", "").startswith("stale because a:"),
          str(dets.get("facts", {}).get("stale_because")))
    # a long reason is bounded
    long_err = "E" * 500
    gl = graph_of([mk_node("a"), mk_node("b", after=["a"])], defaults={"timeout": 600})
    dlong = write_run("20990101-000110-overview-long", gl,
                      records={"a": rec_for(gl, "a", status="failed", error=long_err)})
    ovl = c.run_overview(dlong)
    why = {n["id"]: n for n in ovl["nodes"]}["a"].get("reason") or ""
    check("E13 a long reason is bounded to READ_REASON_MAX", len(why) <= c.READ_REASON_MAX
          and why.endswith("…"), str(len(why)))


# ------------------------------------------------- F. the door takes the same path
def t_door_act_status():
    door = importlib.import_module("__init__")
    import wf_test_isolation as _iso
    _iso.install(door)
    d, _ = two_state_run("20990101-000111-door-status")
    clear_read_cache()
    dc = door._common            # the door loads its OWN copy of wfcommon by path
    orig = dc._AmendTimeline._build
    calls = []

    def counting(self, run_dir):
        calls.append(str(run_dir))
        return orig(self, run_dir)

    dc._AmendTimeline._build = counting
    try:
        # warm the record cache first so the count is the ledger read only
        c.run_state(d)
        a1 = door.act_status({"run_id": d.name})
        first = len(calls)
        a2 = door.act_status({"run_id": d.name})
        check("F1 act_status builds the amend timeline once for a cold request",
              first == 1, str(first))
        check("F2 a second act_status builds nothing (cached by stamp)",
              len(calls) == first, str(calls))
        check("F3 act_status carries the same stale reason as explain_stale",
              a1["nodes"]["n2"].get("stale_because") == c.explain_stale(d, "n2")
              and a1["nodes"]["n2"].get("stale_because", "").startswith("stale because n1:"),
              str(a1["nodes"]["n2"].get("stale_because")))
        a1.pop("observed_at", None)
        a2.pop("observed_at", None)
        check("F4 two act_status answers agree (same revision)", a1 == a2)
    finally:
        dc._AmendTimeline._build = orig


# ------------------------------------------------- H. the liveness token's zero-row probe shape
def t_zero_row_probe():
    """est-043wk rework (review hold 1): a readable kernel ledger with ZERO rows
    for runner.lock is the ambiguous cross-namespace shape — _classify_lock_word
    resolves it with the probe word (busy + zero rows + live/absent lease =
    held). The revision witness must carry that word too, or a dead holder's
    release moves no input and `since` answers unchanged over a live ->
    interrupted flip. WF_PROC_LOCKS_PATH empty + a real held flock."""
    import fcntl
    g = graph_of([mk_node("a"), mk_node("b", after=["a"])], defaults={"timeout": 600})
    d = write_run("20990101-000114-zero-row", g)
    empty = HOME / "empty_proc_locks"
    empty.write_text("")
    lock = d / "runner.lock"
    fd = os.open(str(lock), os.O_CREAT | os.O_RDWR, 0o644)
    prev = os.environ.get("WF_PROC_LOCKS_PATH")
    os.environ["WF_PROC_LOCKS_PATH"] = str(empty)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        clear_read_cache()
        st, detail = c.runner_lock_state(d)
        check("H1 the lock state is busy from the probe alone (zero ledger rows)",
              st == "busy" and detail.get("ledger") == "zero", str((st, detail)))
        ov_live = c.run_overview(d)
        check("H2 a held flock with zero ledger rows reads running/live",
              ov_live["status"] == "running" and ov_live["runner_live"] is True,
              str((ov_live["status"], ov_live["runner_live"])))
        t_live = ov_live["revision"]
        check("H3 the token is stable while the holder lives",
              c.run_overview(d, since=t_live)
              == {"id": d.name, "revision": t_live, "unchanged": True})
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)
    after = c.run_overview(d, since=t_live)
    fresh = c.run_overview(d)
    try:
        check("H4 releasing the holder moves the token in the zero-row shape",
              isinstance(after, dict) and "nodes" in after
              and after["revision"] != t_live, str(after)[:140])
        check("H5 `since` answers the full fresh overview after the release",
              after == fresh and fresh["status"] == "interrupted"
              and fresh["runner_live"] is False,
              str((after.get("status"), fresh.get("status"))))
    finally:
        if prev is None:
            os.environ.pop("WF_PROC_LOCKS_PATH", None)
        else:
            os.environ["WF_PROC_LOCKS_PATH"] = prev


# ------------------------------------------------- I. the ledger row reader
def read_rows(d):
    """(rows through _LedgerRows, rows through json.loads, reader)."""
    import mmap
    _n, _last, bounds = c._ledger_tail_cached(d)
    with (d / "amends.jsonl").open("rb") as fh:
        mm = mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ)
    reader = c._LedgerRows(mm)
    got = [reader.row(a, b) for a, b in bounds]
    want = []
    for a, b in bounds:
        try:
            v = json.loads(mm[a:b])
        except ValueError:
            v = None
        want.append(v if isinstance(v, dict) else None)
    return got, want, reader


def t_ledger_rows():
    """_LedgerRows gives exactly json.loads' value for every spelling, shares
    equal definitions, and never takes a nested object for a node."""
    import random
    rnd = random.Random(43)
    tricky = ['q"uote', "back\\slash", "br}ace{", '{"id": "n1"}', '"nodes": [', "uml\u00e4ut", "a" * 9000]

    def rnd_node(k):
        n = mk_node(f"n{k}", goal=rnd.choice(tricky), after=[f"n{x}" for x in range(k) if rnd.random() < .3])
        if rnd.random() < .3:
            n["fanout"] = {"items": [{"id": f"n{rnd.randrange(9)}", "type": "agent", "v": rnd.choice([1, 1.5e9, None])}]}
        if rnd.random() < .1:
            n = {k2: n[k2] for k2 in reversed(list(n))}          # "id" not first
        return n

    bad = []
    for case in range(150):
        g = graph_of([rnd_node(k) for k in range(rnd.randrange(0, 9))], description=rnd.choice(tricky))
        lines = []
        for a in range(rnd.randrange(1, 6)):
            new = json.loads(json.dumps(g))
            for k in range(len(new["nodes"])):
                if rnd.random() < .3:
                    new["nodes"][k] = rnd_node(k)
            if rnd.random() < .3:
                new = {k2: new[k2] for k2 in reversed(list(new))}  # keys after "nodes"
            row = {"at": f"T{a}", "old": g, "new": new, "cas": False}
            if a and rnd.random() < .4:
                row = {"at": f"T{a}", **c.amend_row_body(g, new, anchor="anchor")}
            style = rnd.random()
            line = (json.dumps(row, separators=(",", ":")) if style < .1 else
                    json.dumps(row, ensure_ascii=False) if style < .2 else json.dumps(row))
            lines.append(line[:-7] if rnd.random() < .05 else line)
            g = new
        d = RUNS / f"20990101-0002{case:02d}-rows"
        d.mkdir()
        (d / "amends.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
        got, want, reader = read_rows(d)
        if json.dumps(got) != json.dumps(want):
            bad.append(case)
    check("I1 150 random logs read exactly as json.loads reads them", not bad, str(bad))

    g0 = graph_of([mk_node("p"), mk_node("x"), mk_node("z", after=["x"])])
    g1 = graph_of([mk_node("p", fanout={"items": [{"id": "x", "type": "agent"}]}), mk_node("z")])
    d = write_run("20990101-000115-nested", g1,
                  [{"at": "T1", "old": g0, "new": g1}], {"z": rec_for(g0, "z")})
    states = c.read_ctx(d).timeline()
    check("I2 a removed node is absent although a fan item carries its id",
          "x" in states[0].nodes and "x" not in states[1].nodes)
    check("I3 the walk names the changed node", c.explain_stale(d, "z") == "stale because z: after changed at T1",
          str(c.explain_stale(d, "z")))
    d2, _ = two_state_run("20990101-000116-shared")
    st = c.read_ctx(d2).timeline()
    check("I4 an unchanged definition is one object in both states",
          st[0].nodes["n0"] is st[1].nodes["n0"] and st[0].nodes["n1"] is not st[1].nodes["n1"])


# ------------------------------------------------- J. byte budget + single flight
def t_budget_and_flight():
    """All cached timelines share one byte budget, oldest run dropped first; a
    run over the budget alone is answered but not kept. Two concurrent cold
    requests build once."""
    import threading, time
    a, _ = two_state_run("20990101-000117-budget-a")
    b, _ = two_state_run("20990101-000118-budget-b")
    clear_read_cache()
    cached = lambda d: c._run_read_cache(d)._timeline
    want = c.explain_stale(a, "n2")
    size = cached(a).bytes
    saved = c.READ_TIMELINE_BUDGET_BYTES
    try:
        c.READ_TIMELINE_BUDGET_BYTES = size + size // 2
        c.explain_stale(b, "n2")
        check("J1 the second run evicts the first run's timeline, not its own",
              cached(a) is None and cached(b) is not None)
        check("J2 the evicted run still answers the same",
              len(c.read_ctx(a).timeline()) == 3 and c.explain_stale(a, "n2") == want)
        c.READ_TIMELINE_BUDGET_BYTES = 1
        clear_read_cache()
        check("J3 a timeline over the budget alone answers and is not kept",
              c.explain_stale(a, "n2") == want and cached(a) is None)
    finally:
        c.READ_TIMELINE_BUDGET_BYTES = saved
    clear_read_cache()
    orig, builds, out = c._AmendTimeline._build, [], []

    def slow(self, run_dir):
        builds.append(1)
        time.sleep(0.3)
        return orig(self, run_dir)

    c._AmendTimeline._build = slow
    try:
        ts = [threading.Thread(target=lambda: out.append(c.explain_stale(a, "n2"))) for _ in range(4)]
        [t.start() for t in ts]
        [t.join(10) for t in ts]
    finally:
        c._AmendTimeline._build = orig
    check("J4 four concurrent cold requests build the timeline once", len(builds) == 1, str(len(builds)))
    check("J5 and all four give the same answer", out == [want] * 4, str(out))


# ------------------------------------------- L. route resolver and fast refresh
def _load_dashboard_043wk():
    spec = importlib.util.spec_from_file_location(
        "dash_043wk_timing", BUILD / "dashboard" / "plugin_api.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def t_route_since_fast():
    rid = "20990101-000120-since-fast"
    nodes = [mk_node(f"n{i:04d}") for i in range(1000)]
    recs = {f"n{i:04d}": {"status": "pending", "ms": 1} for i in range(1000)}
    d = write_run(rid, graph_of(nodes), records=recs)
    dash = _load_dashboard_043wk()
    ac = dash._workflow_common()
    clear_read_cache()
    r0 = dash._safe_run(rid)
    token = ac.read_revision(r0)
    ov = ac.run_overview(r0, since=token)
    check("L1 unchanged overview through the real route returns the tiny reply",
          r0 == d and ov.get("unchanged") is True and ov.get("id") == rid, str(ov)[:120])
    # The route's dir resolver must not pay a full run_state derivation on the
    # single-root fast path (the unchanged refresh was ~125 ms on the 340 run).
    orig = ac.run_state
    calls = []

    def spy(*a, **k):
        calls.append(1)
        return orig(*a, **k)

    ac.run_state = spy
    try:
        r = dash._safe_run(rid)
        ov2 = ac.run_overview(r, since=token)
    finally:
        ac.run_state = orig
    check("L2 _safe_run + unchanged run_overview derive no run_state",
          not calls and r == d and ov2.get("unchanged") is True,
          f"calls={len(calls)} r={r}")
    times = []
    for _ in range(11):
        t0 = time.perf_counter()
        r = dash._safe_run(rid)
        ac.run_overview(r, since=token)
        times.append((time.perf_counter() - t0) * 1000.0)
    times.sort()
    med = times[len(times) // 2]
    check("L3 unchanged overview refresh <= 50 ms median (1000-node run)",
          med <= 50.0, f"median {med:.1f} ms, max {times[-1]:.1f} ms")
    # Two-root shape keeps the view-yield pick law through the cheap probe.
    root_two = HOME / "resolved_two"
    root_two.mkdir()
    launch = RUNS
    twin = "20990101-000121-torn-twin"
    (root_two / twin / "nodes").mkdir(parents=True)
    (root_two / twin / "run.json").write_text("{not json")
    (launch / twin / "nodes").mkdir(parents=True)
    (launch / twin / "graph.json").write_text(json.dumps(graph_of([mk_node("a")])))
    (launch / twin / "run.json").write_text(json.dumps(
        {"run_id": twin, "name": "twin", "started": "2026-12-23T00:00:00+00:00"}))
    ac.set_owner_setting_reader(lambda key: (str(root_two) if key == "runs_root" else None))
    try:
        check("L4 two-root find_run still opens the first dir that yields a view (cheap probe)",
              ac.find_run(twin).resolve() == (launch / twin).resolve()
              and ac.find_run(rid).resolve() == (launch / rid).resolve(),
              f"{ac.find_run(twin)} / {ac.find_run(rid)}")
        check("L5 two-root unknown id answers the resolved path",
              ac.find_run("20990101-000122-ghost") == root_two / "20990101-000122-ghost")
    finally:
        ac.set_owner_setting_reader(lambda key: None)


t_memo()
t_tainted()
t_one_request()
t_between_requests()
t_same_size_rewrite()
t_cold_witness_same_tick()
t_liveness_revision()
t_zero_row_probe()
t_ledger_rows()
t_budget_and_flight()
t_one_request()
t_between_requests()
t_same_size_rewrite()
t_liveness_revision()
t_delta_shapes()
t_delta_ledger()
t_overview_detail()
t_door_act_status()
t_route_since_fast()

print("FAILS", len(FAILS), *(FAILS or ()))
sys.exit(1 if FAILS else 0)
