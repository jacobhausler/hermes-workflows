"""est-oi9ho sweep-c batch-21: direct contract pins for the last three zero-ref
wfcommon helpers plus the two thinnest one-ref helpers at 029b3a2c:
`wfcommon.workflow_session_family`, `wfcommon.revive_prune_skips`,
`wfcommon.census_scan`, `wfcommon.gate_wait_timeout_s` and
`wfcommon.exec_approval_env_names`.

Measured in the 280-public-function census of wfcommon.py vs tests/: 3
zero-ref at 029b3a2c (census_scan, revive_prune_skips, workflow_session_family
— the whole remaining zero-ref list after batch-20 pinned the 12-27 five),
plus the lowest one-ref candidates gate_wait_timeout_s and
exec_approval_env_names.

Pins: workflow_session_family reads state.db `sessions` by both node-level
prefixes (natural `wf:<run>:<node>:` and the budget alias
`wf:<run>:~<digest16>:`) in the prefix window [pre, pre[:-1]+';') with no
':' after the prefix remainder, so node-level (index=None) rows exclude
indexed rows and index=N selects only `N:` rows; delegated sessions follow
`parent_session_id` recursively from the matched rows, siblings and other
runs never match, and a node id that already starts with `~` uses only its
literal alias prefix. revive_prune_skips resets exactly the node records
whose node_rec status is `pending` (stale under the current efp — including
a legacy no-efp receipt, which the chain law reads as pending) and whose
receipt is a prune-skip (cascade `skipped: all deps pruned`, gate
`when`-false `gate: skipped`, agent `when`-false with no output); current
efp-valid skips, `on_fail: skip` catches, non-skipped commits and
unreadable/non-dict records stay, the receipt file is unlinked, and the
revived ids come back in the caller's node order. census_scan merges the
explicit root with the env launch root (deduped), scans name-DESC
iter_run_dirs, keeps the first row per key, feeds run_summary the COMPLETE
census with live counted from row `runner_live`, and supplies `executed`
only when executed_fn is given (its measured zero including). A missing
lock is a free state. gate_wait_timeout_s answers an explicit timeout_s
verbatim (0 is valid), else the 3600 s base — a timer without until_argv
and with a positive numeric wait_s takes max(base, wait_s + every_s 60);
non-dict, bool, string and non-positive wait_s all answer the base.
exec_approval_env_names returns the sorted EXEC_ENV_FIXED names plus the
node's declared string env names, duplicates collapsed and non-string /
non-list values ignored.

Notice lives here, not in AGENTS.md: the docs hint-cap (test_docs_hint_cap_73c)
caps that file at 32,000 chars and any addition is born-red. Batch-20 house
shape, batch-3..20 precedent. Stdlib, serial, auto-discovered by
scripts/suite.py; zero production lines touched.
"""
import json
import os
import shutil
import sqlite3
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


_TMP = tempfile.mkdtemp(prefix="wfb21-")

_saved_env = {k: os.environ.get(k) for k in ("WF_RUNS_ROOT", "HERMES_HOME")}


def _restore_env():
    for k, v in _saved_env.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


def _sess_db(rows):
    conn = sqlite3.connect(":memory:")
    conn.execute("create table sessions(id text, title text, parent_session_id text)")
    conn.executemany("insert into sessions values(?,?,?)", rows)
    return conn


try:
    # ---- workflow_session_family -------------------------------------------
    nat, ali = W.skey_bases("r1", "n1")
    conn = _sess_db([
        ("s1", "wf:r1:n1:abc#a1", None),
        ("s2", "wf:r1:n1:xyz#a2", None),
        ("sk1", "wf:r1:n1:1:abc#a1", None),
        ("sk2", "wf:r1:n1:1:kid#a2", None),
        ("sk3", "wf:r1:n1:1:x:y#a1", None),
        ("sk4", "wf:r1:n1:2:abc#a1", None),
        ("d1", "delegated", "s1"),
        ("d2", "delegated deeper", "d1"),
        ("o1", "wf:r1:n2:abc#a1", None),
        ("od", "delegated of sibling", "o1"),
        ("x1", "wf:r9:n1:abc#a1", None),
    ])
    check(
        "workflow_session_family: node-level rows (attempts) match; indexed rows and siblings do not",
        W.workflow_session_family(conn, "r1", "n1") == {"s1", "s2", "d1", "d2"},
    )
    check(
        "workflow_session_family: index=N selects only the N: rows (no colon in the remainder)",
        W.workflow_session_family(conn, "r1", "n1", 1) == {"sk1", "sk2"}
        and W.workflow_session_family(conn, "r1", "n1", 2) == {"sk4"},
    )
    check(
        "workflow_session_family: an unmatched index (0) answers an empty set",
        W.workflow_session_family(conn, "r1", "n1", 0) == set(),
    )
    conn_alias = _sess_db([
        ("a0", ali + ":abc#a1", None),
        ("a1", ali + ":1:abc#a1", None),
        ("a4", ali + ":2:abc#a1", None),
        ("ak", "delegated of a1", "a1"),
        ("n0", nat + ":abc#a1", None),
        ("other", "wf:r1:n2:abc#a1", None),
    ])
    check(
        "workflow_session_family: BOTH node-level prefixes are read (natural + budget alias), with recursion",
        W.workflow_session_family(conn_alias, "r1", "n1") == {"a0", "n0"},
    )
    ali_id = ali.split(":")[2]
    check(
        "workflow_session_family: a ~-prefixed node id reads its literal alias prefix only (delegates follow)",
        W.workflow_session_family(conn_alias, "r1", ali_id, 1) == {"a1", "ak"}
        and W.workflow_session_family(conn_alias, "r1", ali_id) == {"a0"},
    )
    check(
        "workflow_session_family: an unknown run/node answers an empty set",
        W.workflow_session_family(conn, "rX", "nX") == set(),
    )

    # ---- revive_prune_skips -------------------------------------------------
    nodes = [
        {"id": "a", "type": "agent", "argv": ["true"]},
        {"id": "ag", "type": "agent", "when": "{{a.status}} == done"},
        {"id": "g", "type": "gate", "when": "{{a.status}} == done"},
        {"id": "onfail", "type": "agent", "argv": ["x"], "after": ["a"]},
        {"id": "done", "type": "agent", "argv": ["y"]},
        {"id": "cur", "type": "gate", "when": "{{a.status}} == done"},
    ]
    byid = {n["id"]: n for n in nodes}
    old_a = {**nodes[0], "argv": ["false"]}
    efp_old = W.efp({**byid, "a": old_a}, old_a)
    check(
        "revive_prune_skips fixture: the stale efp differs from the current one",
        efp_old != W.efp(byid, nodes[0]),
    )

    def _wr(run, nid, rec):
        p = run / "nodes" / f"{nid}.json"
        p.write_text(json.dumps(rec))

    run = Path(_TMP) / "run-revive"
    (run / "nodes").mkdir(parents=True)
    _wr(run, "a", {"status": "skipped", "output": {"skipped": "all deps pruned"},
                   "efp": efp_old, "fp_rule_version": W.FP_RULE_VERSION})
    _wr(run, "ag", {"status": "skipped", "efp": efp_old,
                    "fp_rule_version": W.FP_RULE_VERSION})
    _wr(run, "g", {"status": "skipped", "output": {"gate": "skipped"},
                   "efp": efp_old, "fp_rule_version": W.FP_RULE_VERSION})
    _wr(run, "onfail", {"status": "skipped", "output": {"skipped": "on_fail"},
                        "efp": efp_old, "fp_rule_version": W.FP_RULE_VERSION})
    _wr(run, "done", {"status": "done", "output": {"ok": 1},
                      "efp": W.efp(byid, nodes[4]), "fp_rule_version": W.FP_RULE_VERSION})
    _wr(run, "cur", {"status": "skipped", "output": {"gate": "skipped"},
                     "efp": W.efp(byid, nodes[5]), "fp_rule_version": W.FP_RULE_VERSION})
    picked = W.revive_prune_skips(run, nodes, byid)
    check(
        "revive_prune_skips: stale prune-skips are revived (cascade, agent when-false, gate when-false)",
        picked == ["a", "ag", "g"],
    )
    check(
        "revive_prune_skips: the revived receipts are unlinked, the others stay on disk",
        not (run / "nodes" / "a.json").exists()
        and not (run / "nodes" / "ag.json").exists()
        and not (run / "nodes" / "g.json").exists()
        and (run / "nodes" / "onfail.json").exists()
        and (run / "nodes" / "done.json").exists()
        and (run / "nodes" / "cur.json").exists(),
    )
    check(
        "revive_prune_skips: a second pass over the same dir revives nothing (files are gone)",
        W.revive_prune_skips(run, nodes, byid) == [],
    )

    run2 = Path(_TMP) / "run-revive-order"
    (run2 / "nodes").mkdir(parents=True)
    _wr(run2, "g", {"status": "skipped", "output": {"gate": "skipped"},
                    "efp": efp_old, "fp_rule_version": W.FP_RULE_VERSION})
    _wr(run2, "a", {"status": "skipped", "output": {"skipped": "all deps pruned"},
                    "efp": efp_old, "fp_rule_version": W.FP_RULE_VERSION})
    _wr(run2, "ag", {"status": "skipped", "output": None,
                     "efp": efp_old, "fp_rule_version": W.FP_RULE_VERSION})
    order_nodes = [nodes[2], nodes[0], nodes[1]]
    check(
        "revive_prune_skips: revived ids follow the caller's node order, not alphabetical",
        W.revive_prune_skips(run2, order_nodes, byid) == ["g", "a", "ag"],
    )

    run3 = Path(_TMP) / "run-revive-junk"
    (run3 / "nodes").mkdir(parents=True)
    _wr(run3, "a", {"status": "skipped", "output": {"skipped": "all deps pruned"}})
    (run3 / "nodes" / "ag.json").mkdir()
    junk_nodes = [{"no_id": 1}, {"id": ""}, {"id": 7}, nodes[0], nodes[1]]
    check(
        "revive_prune_skips: a legacy no-efp prune-skip is pending (revived); a directory at the record path is untouched; junk node entries skipped",
        W.revive_prune_skips(run3, junk_nodes, byid) == ["a"]
        and not (run3 / "nodes" / "a.json").exists()
        and (run3 / "nodes" / "ag.json").is_dir(),
    )

    # ---- census_scan --------------------------------------------------------
    base = Path(_TMP) / "census"
    home = base / "home"
    (home / "workflows").mkdir(parents=True)
    primary = base / "runs"
    for name in ("20261228-zzzz", "20261228-aaaa", "20261227-mmmm"):
        (primary / name).mkdir(parents=True)
        (primary / name / "run.json").write_text("{}")
    (primary / ".seats").mkdir()
    (primary / "notadir.txt").write_text("x")
    legacy = home / "workflows" / "20261226-legacy"
    legacy.mkdir(parents=True)
    (legacy / "run.json").write_text("{}")
    os.symlink(legacy, primary / "20261226-legacy")
    os.environ["WF_RUNS_ROOT"] = ""
    os.environ["HERMES_HOME"] = str(home)

    table = {
        "20261228-zzzz": ("k1", {"id": "20261228-zzzz", "status": "done", "runner_live": False}),
        "20261228-aaaa": ("k1", {"id": "20261228-aaaa", "status": "failed",
                                 "runner_live": False, "terminal": False}),
        "20261227-mmmm": ("m", {"id": "20261227-mmmm", "status": "running", "runner_live": True}),
        "20261226-legacy": ("l", {"id": "20261226-legacy", "status": "done", "runner_live": False}),
    }
    seen_rows = []

    def make_row(r, lock_state):
        seen_rows.append((r.name, lock_state))
        return table.get(r.name)

    exec_calls = []
    roots, runs, summary = W.census_scan(
        str(primary), make_row,
        executed_fn=lambda r: (exec_calls.append(r.name), r.name.endswith("legacy"))[1])
    check(
        "census_scan: roots merge is explicit root first then the env launch root",
        roots == [str(primary), Path(os.environ["HERMES_HOME"]) / "workflows"],
    )
    check(
        "census_scan: name-DESC scan, realpath dedupe across roots, dot-dirs and files skipped, first row per key wins",
        [x["id"] for x in runs] == ["20261228-zzzz", "20261227-mmmm", "20261226-legacy"],
    )
    check(
        "census_scan: summary covers the complete census (total 3, done 2, running 1, live 1, executed 1)",
        summary == {"total": 3, "counts": {"running": 1, "done": 2, "executed": 1, "live": 1}},
    )
    check(
        "census_scan: executed_fn is consulted only for landed (deduped) rows",
        exec_calls == ["20261228-zzzz", "20261227-mmmm", "20261226-legacy"],
    )
    check(
        "census_scan: make_row receives a lock_state (free for a missing runner.lock)",
        all(ls is not None for _, ls in seen_rows)
        and any(name == "20261228-zzzz" and ls == ("free", {"probe": "missing"})
                for name, ls in seen_rows),
    )
    roots2, runs2, summary2 = W.census_scan(str(primary), make_row)
    check(
        "census_scan: an omitted executed_fn leaves the executed key absent",
        summary2 == {"total": 3, "counts": {"running": 1, "done": 2, "live": 1}},
    )
    roots3, runs3, summary3 = W.census_scan(str(primary), make_row, executed_fn=lambda r: False)
    check(
        "census_scan: a measured zero executed count rides as executed=0",
        summary3["counts"].get("executed") == 0,
    )
    roots4, runs4, summary4 = W.census_scan(str(primary), lambda r, ls: None)
    check(
        "census_scan: a None projection lands no row and total stays 0 (roots still returned)",
        runs4 == [] and summary4 == {"total": 0, "counts": {"running": 0, "live": 0}}
        and roots4 == roots,
    )

    # ---- gate_wait_timeout_s ------------------------------------------------
    check(
        "gate_wait_timeout_s: a non-dict answers the 3600 s base",
        W.gate_wait_timeout_s(None) == 3600.0 and W.gate_wait_timeout_s([]) == 3600.0,
    )
    check(
        "gate_wait_timeout_s: an explicit timeout_s is used verbatim (0 is valid)",
        W.gate_wait_timeout_s({"timeout_s": 5}) == 5.0
        and W.gate_wait_timeout_s({"timeout_s": 0, "wait_s": 9999}) == 0.0,
    )
    check(
        "gate_wait_timeout_s: until_argv keeps the base regardless of wait_s",
        W.gate_wait_timeout_s({"until_argv": ["true"], "wait_s": 9999}) == 3600.0,
    )
    check(
        "gate_wait_timeout_s: a plain timer keeps the base when wait_s + every_s fits under it",
        W.gate_wait_timeout_s({"wait_s": 100}) == 3600.0
        and W.gate_wait_timeout_s({"wait_s": 3540}) == 3600.0,
    )
    check(
        "gate_wait_timeout_s: a timer longer than the base finishes at wait_s + every_s (60)",
        W.gate_wait_timeout_s({"wait_s": 3600}) == 3660.0
        and W.gate_wait_timeout_s({"wait_s": 4000}) == 4060.0,
    )
    check(
        "gate_wait_timeout_s: bool, string and non-positive wait_s answer the base",
        W.gate_wait_timeout_s({"wait_s": True}) == 3600.0
        and W.gate_wait_timeout_s({"wait_s": "5000"}) == 3600.0
        and W.gate_wait_timeout_s({"wait_s": 0}) == 3600.0
        and W.gate_wait_timeout_s({"wait_s": -5}) == 3600.0,
    )

    # ---- exec_approval_env_names ---------------------------------------------
    fixed = ["HERMES_HOME", "HERMES_WF_RUN_DIR", "HERMES_WF_RUN_ID", "HOME", "LANG",
             "LC_ALL", "PATH", "TMPDIR", "TZ"]
    check(
        "exec_approval_env_names: a node without env answers the sorted EXEC_ENV_FIXED list",
        W.exec_approval_env_names({"id": "x"}) == fixed
        and W.exec_approval_env_names(None) == fixed
        and W.exec_approval_env_names({"env": "EXTRA"}) == fixed
        and W.exec_approval_env_names({"env": {"EXTRA": "1"}}) == fixed,
    )
    check(
        "exec_approval_env_names: declared env names are merged, sorted and deduped; non-strings are ignored",
        W.exec_approval_env_names({"env": ["ZED", "ALPHA", "PATH", "ALPHA", 7, None]})
        == sorted(fixed + ["ZED", "ALPHA"]),
    )
    check(
        "exec_approval_env_names: fixed names are the shipped tuple (no silent list drift)",
        W.EXEC_ENV_FIXED == ("PATH", "HOME", "TMPDIR", "LANG", "LC_ALL", "TZ",
                             "HERMES_HOME", "HERMES_WF_RUN_DIR", "HERMES_WF_RUN_ID"),
    )
finally:
    _restore_env()
    shutil.rmtree(_TMP, ignore_errors=True)

print("OK: %d failure(s)" % fails)
sys.exit(1 if fails else 0)
