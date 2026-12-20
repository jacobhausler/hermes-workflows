"""The Graph's node status follows verified work, not past child metrics."""
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from dashboard import plugin_api
import wf

common = plugin_api._workflow_common()


def main():
    with tempfile.TemporaryDirectory(prefix="wf-node-status-") as tmp, patch.dict(
        os.environ, {"HERMES_HOME": tmp, "WF_RUNS_ROOT": tmp}
    ):
        run = Path(tmp) / "status-case"
        (run / "nodes").mkdir(parents=True)
        nodes = [
            {"id": "fan", "type": "agent", "fanout": {"items": ["a"]}},
            {"id": "verify", "type": "agent", "after": ["fan"],
             "consolidate": {"from": "fan", "batch": 1}},
            {"id": "queued", "type": "agent", "after": ["verify"]},
            *[{"id": word, "type": "agent"} for word in ("done", "partial", "failed")],
            {"id": "blocked", "type": "agent", "after": ["failed"]},
        ]
        byid = {n["id"]: n for n in nodes}
        (run / "graph.json").write_text(json.dumps({"name": "status-case", "nodes": nodes}))
        (run / "run.json").write_text("{}")

        def commit(nid, word, index=None, **facts):
            key = nid if index is None else f"{nid}.{index}"
            p = run / "nodes" / f"{key}.json"
            p.write_text(json.dumps({"status": word, "efp": common.efp(byid, byid[nid]),
                                     "fp_rule_version": common.FP_RULE_VERSION, **facts}))

        def graph_nodes():
            return plugin_api._view(run, full=True)["nodes"]

        def check(rows, **expected):
            actual = {nid: rows[nid]["status"] for nid in expected}
            assert actual == expected, (actual, expected)

        for word in ("done", "partial", "failed"):
            commit(word, word)
        # All producer items have committed, but not the fan aggregate: the
        # runner waits for the streaming partner's batch pool before settling.
        commit("fan", "done", 0, metrics={"tokens_in": 30})
        skey = "wf:status-case:verify:1:example"
        argv = [sys.executable, "-c", "import time; time.sleep(25)", "--name", skey + "#a1"]
        with (run / "runner.lock").open("w") as lock, subprocess.Popen(argv) as child:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX)
                rows = graph_nodes()
                check(rows, fan="pending", verify="pending", queued="pending", done="done",
                      partial="partial", failed="failed", blocked="pending")
                blocked = rows["blocked"]["blocked_by"]
                assert blocked, rows["blocked"]

                wf.write_spawn_record(run, byid["verify"], byid, 1, 1, argv,
                                      run / "child.log", child.pid, skey)
                rows = graph_nodes()
                check(rows, fan="running", verify="running", queued="pending", done="done",
                      partial="partial", failed="failed", blocked="pending")
                assert rows["verify"]["active_spawn"]["index"] == 1, rows["verify"]
                assert "active_spawn" not in rows["fan"], rows["fan"]
                assert "blocked_by" not in rows["verify"], rows["verify"]
                assert rows["queued"]["blocked_by"] == ["verify: running"], rows["queued"]
                assert rows["blocked"]["blocked_by"] == blocked, rows["blocked"]
                assert common.node_rec(run, byid["verify"], byid)[0] == "pending"
                print("PASS verified indexed batch marks partner and draining producer running")

                # The PID is still live but the attempt record is for a stale
                # graph or no longer running. Neither may supply liveness.
                p = run / "nodes" / "verify.1.json"
                rec = json.loads(p.read_text())
                p.write_text(json.dumps({**rec, "efp": "stale"}))
                check(graph_nodes(), fan="pending", verify="pending")
                commit("verify", "done", 1, metrics={"tokens_in": 40})
                check(graph_nodes(), fan="pending", verify="pending")
                print("PASS stale and completed batch records do not imply active work")

                # A current terminal aggregate outranks even a running child.
                p.write_text(json.dumps(rec))
                commit("fan", "done")
                check(graph_nodes(), fan="done", verify="running", queued="pending")
                commit("verify", "partial")
                check(graph_nodes(), fan="done", verify="partial", queued="pending",
                      done="done", partial="partial", failed="failed", blocked="pending")
                print("PASS terminal verdicts and blocked and unstarted nodes are unchanged")
            finally:
                child.terminate()
    print("ALL PASS")


if __name__ == "__main__":
    main()
