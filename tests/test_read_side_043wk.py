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
  F. The door's act_status takes the same path: one amend-ledger parse for the
     whole request (two calls -> one parse), answers identical to a cold walk.

Standalone, stdlib only: python3 tests/test_read_side_043wk.py
"""
import importlib, json, os, sys, tempfile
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

    def counting_build(self):
        counts["amends"] += 1
        return orig_build(self)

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

    def counting(self):
        calls.append(str(self.dir))
        return orig(self)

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


# ------------------------------------------------- G. the liveness token's zero-row probe shape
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


# ------------------------------------------------- H. the lazy legacy timeline
def legacy_payload_run(rid, node_extra=None, row_extra=None):
    """A legacy (whole-graph) amend log whose rows are big enough for the
    slicing index: state 0 = g0, amend 1 changes n1, head = g1."""
    pad = "x" * (c.READ_TIMELINE_LAZY_MIN_BYTES // 2)
    nodes0 = [mk_node("n0", goal="g0 " + pad), mk_node("n1", after=["n0"]),
              mk_node("n2", after=["n1"])]
    nodes1 = [mk_node("n0", goal="g0 " + pad), mk_node("n1", after=["n0"], goal="n1 v2"),
              mk_node("n2", after=["n1"])]
    if node_extra is not None:
        nodes1[0] = node_extra(dict(nodes1[0]))
    g0, g1 = graph_of(nodes0), graph_of(nodes1)
    row = {"at": "2026-12-23T01:00:00+00:00", "old": g0, "new": g1,
           "base_revision": None, "cas": False}
    if row_extra is not None:
        row = row_extra(row)
    recs = {"n0": rec_for(g0, "n0"), "n2": rec_for(g0, "n2")}
    return write_run(rid, g1, [row], recs)


def lazystates(d):
    with c.read_scope():
        return [type(s.nodes).__name__ for s in c.read_ctx(d).timeline()]


def t_lazy_timeline():
    """The lazy legacy reader answers the full parse's bytes: the fast path is
    real (states are _LazyNodes), one node definition equals json.loads, and a
    row the index cannot prove (a nested id, an id that is not the node's first
    key, a second `"new"` key) falls back to the whole-row parse with the same
    verdict."""
    d = legacy_payload_run("20990101-000115-lazy-fast")
    clear_read_cache()
    kinds = lazystates(d)
    check("I1 a legacy row is indexed, not parsed (lazy states present)",
          "_LazyNodes" in kinds, str(kinds))
    with c.read_scope():
        ctx = c.read_ctx(d)
        st = ctx.timeline()[1]
        got = st.nodes.get("n1")
        row = json.loads((d / "amends.jsonl").read_text().splitlines()[0])
        want = {n["id"]: n for n in row["new"]["nodes"]}["n1"]
        check("I2 the extracted definition equals json.loads of the row",
              got == want and isinstance(got, dict), str(got)[:120])
        check("I3 an absent id reads as absent", st.nodes.get("zzz") is None
              and ("zzz" in st.nodes) is False)
        lazy_reason = c.explain_stale(d, "n2")
    check("I4 the lazy walk names the amended ancestor",
          isinstance(lazy_reason, str) and lazy_reason.startswith("stale because n1:"),
          str(lazy_reason))

    # the same log through the full parse (no lazy path) must give the same bytes
    saved = c.READ_TIMELINE_LAZY_MIN_BYTES
    c.READ_TIMELINE_LAZY_MIN_BYTES = 1 << 60
    try:
        clear_read_cache()
        check("I5 the full-parse walk agrees with the lazy one",
              c.explain_stale(d, "n2") == lazy_reason)
    finally:
        c.READ_TIMELINE_LAZY_MIN_BYTES = saved

    # a nested object carrying the node's id -> ambiguous -> full parse, same answer
    def nested(node):
        node["schema"] = {"properties": {"x": {"id": "n0", "type": "agent"}}}
        return node
    d2 = legacy_payload_run("20990101-000116-lazy-nested", node_extra=nested)
    clear_read_cache()
    with c.read_scope():
        st2 = c.read_ctx(d2).timeline()[1]
        got2 = st2.nodes.get("n0")
        check("I6 a nested id key falls back to the whole-row parse",
              isinstance(got2, dict) and got2.get("schema", {}).get("properties", {})
              .get("x", {}).get("id") == "n0", str(got2)[:120])
    check("I7 the nested-id run's stale answer matches the full parse",
          c.explain_stale(d2, "n2") == lazy_reason
          or (c.explain_stale(d2, "n2") or "").startswith("stale because n1:"))

    # a node whose "id" is not its first key -> not provable -> full parse
    def reordered(node):
        out = {"type": node["type"], "id": node["id"]}
        out.update({k: v for k, v in node.items() if k not in ("type", "id")})
        return out
    d3 = legacy_payload_run("20990101-000117-lazy-reordered", node_extra=reordered)
    clear_read_cache()
    with c.read_scope():
        st3 = c.read_ctx(d3).timeline()[1]
        got3 = st3.nodes.get("n0")
        check("I8 an id that is not the node's first key falls back",
              isinstance(got3, dict) and got3.get("id") == "n0"
              and got3.get("goal", "").startswith("g0 "), str(got3)[:120])
    check("I9 the reordered run's stale answer is unchanged",
          c.explain_stale(d3, "n2") == lazy_reason)

    # a row with a second `"new"` key (a schema field named new) -> full parse
    def second_new(row):
        row["new"]["nodes"][0]["schema"] = {"new": {"k": 1}}
        return row
    d4 = legacy_payload_run("20990101-000118-lazy-second-new", row_extra=second_new)
    clear_read_cache()
    kinds4 = lazystates(d4)
    check("I10 a legacy row with a second `new` key is parsed whole",
          "_LazyNodes" not in kinds4, str(kinds4))
    check("I11 its stale answer is still the same",
          c.explain_stale(d4, "n2") == lazy_reason)


# ------------------------------------------------- I. byte budget + single flight
def t_budget_and_flight():
    """The timeline cache is byte-bounded (trim drops the extracted defs and id
    indices, the answer is unchanged) and a cold build is single-flighted: two
    concurrent requests share ONE build."""
    import threading
    d = legacy_payload_run("20990101-000119-lazy-budget")
    clear_read_cache()
    with c.read_scope():
        ctx = c.read_ctx(d)
        tl = ctx.cache.timeline  # noqa: F841 (built on first use below)
        before = c.explain_stale(d, "n2")
        states = ctx.timeline()
        lazy = [s.nodes for s in states if isinstance(s.nodes, c._LazyNodes)]
        check("J1 the run's states hold extracted definitions after a walk",
              any(ln.defs for ln in lazy), str([len(ln.defs) for ln in lazy]))
        saved = c.READ_TIMELINE_BUDGET_BYTES
        c.READ_TIMELINE_BUDGET_BYTES = 1
        try:
            tl_obj = ctx.cache._timeline
            tl_obj.note_bytes(10)                 # over budget -> trim
            check("J2 the byte budget trims the cached definitions and indices",
                  all(not ln.defs and ln.idx is None for ln in lazy),
                  str([(len(ln.defs), ln.idx is None) for ln in lazy]))
        finally:
            c.READ_TIMELINE_BUDGET_BYTES = saved
        check("J3 the answer after a trim is unchanged (re-extracted on demand)",
              c.explain_stale(d, "n2") == before)

    # single flight: two cold asks share ONE build
    clear_read_cache()
    orig_build = c._AmendTimeline._build
    builds = []
    gate = threading.Event()

    def slow_build(self):
        builds.append(str(self.dir))
        gate.wait(2.0)
        return orig_build(self)

    c._AmendTimeline._build = slow_build
    out = {}

    def ask(k):
        try:
            out[k] = c.explain_stale(d, "n2")
        except Exception as e:      # pragma: no cover - surfaced in the check
            out[k] = e

    try:
        ts = [threading.Thread(target=ask, args=(i,)) for i in range(2)]
        for t in ts:
            t.start()
        import time as _time
        _time.sleep(0.3)
        gate.set()
        for t in ts:
            t.join(5)
        check("J4 two concurrent cold asks build the timeline ONCE",
              len(builds) == 1, str(builds))
        check("J5 both concurrent answers agree",
              out.get(0) is not None and out.get(0) == out.get(1), str(out)[:160])
    finally:
        c._AmendTimeline._build = orig_build


t_memo()
t_tainted()
t_one_request()
t_between_requests()
t_same_size_rewrite()
t_liveness_revision()
t_zero_row_probe()
t_lazy_timeline()
t_budget_and_flight()
t_one_request()
t_between_requests()
t_same_size_rewrite()
t_liveness_revision()
t_delta_shapes()
t_delta_ledger()
t_overview_detail()
t_door_act_status()

print("FAILS", len(FAILS), *(FAILS or ()))
sys.exit(1 if FAILS else 0)
