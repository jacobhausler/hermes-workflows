#!/usr/bin/env python3
"""Forge-source contract for scripts/timing_observe.py (est-mwm7b.5).

Post-cutover, the trunk's ledgers live in the forge's own package registry and
the lane task logs live behind the forge Actions API; the GitHub log parse was
demoted to fallback. This test drives the generator against a loopback fake
forge (the test_pr_tag_audit.py section-F pattern) and never the network:

  A  ledger source weights come from ledger `.s` seconds; decrease flows, an
     uncited raise clamps, a new case lands at measured weight
  B  a case that FAILED the measured run keeps its committed weight (default),
     and --allow-red replaces it with the failed seconds
  C  --cite-run unlocks the raise exactly like the GitHub lane's law
  D  no --run-id selects the NEWEST surviving ledger version (green passes
     delete theirs; this is the self-cleaning default) and the printed
     citation is the forge run URL, not a github.com one
  E  task-log fallback source: completion-delta walls anchored at each lane's
     own `suite: shard I/N` line; a failed rc marks the case red for KEPT-RED
  F  a deleted version (green pass) refuses with the `--source log` pointer
  G  coverage: TOTAL mismatch refuses; a missing FORGE_TOKEN refuses; the
     legacy --log (GitHub-shape) file mode still parses and only prints the
     fallback notice when --source was not named.

Stdlib only; the fixture org/repo are neutral (publish-scrub); the generator
is SOURCE_ONLY (pack.py), so an unpacked-tree run SKIPS green, not red.
"""
import gzip
import io
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "timing_observe.py"
REPO = "acme/widgets"
RUN_ID = 4242
RUN_URL = f"RUNURL/acme/widgets/actions/runs/7"

ok = True
count_pass = 0
count_fail = 0


def check(label, cond, detail=""):
    global ok, count_pass, count_fail
    if cond:
        count_pass += 1
    else:
        count_fail += 1
    print(("PASS " if cond else "FAIL ") + label +
          ("" if cond or not detail else f"  {detail}"))
    ok = ok and cond


def tgz(dir_name, exits_rows, total):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for name, payload in (
            ("exits.json", json.dumps(exits_rows).encode()),
            ("done.json", json.dumps({"complete": True, "total": total}).encode()),
        ):
            data = payload
            info = tarfile.TarInfo(f"{dir_name}/{name}")
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))
    return buf.getvalue()


LANE0 = tgz("ci-out-shard-0", [
    {"test": "test_a.py", "exit": 0, "s": 3.0, "log": "/x/test_a.py.log"},
    {"test": "test_red.py", "exit": 1, "s": 0.2, "log": "/x/test_red.py.log"},
], 2)
LANE1 = tgz("ci-out-shard-1", [
    {"test": "test_b.py", "exit": 0, "s": 5.0, "log": "/x/test_b.py.log"},
    {"test": "test_new.py", "exit": 0, "s": 7.5, "log": "/x/test_new.py.log"},
], 2)

GATES_LOG = (
    "2026-12-09T00:00:20.0000001Z checkout\n"
    "2026-12-09T00:00:21.0000001Z suite: lane case-time ci-out-shard-0=3s ci-out-shard-1=12s\n"
    "2026-12-09T00:00:21.5000001Z TOTAL 4 FAIL 1 (merged)\n"
)
# E: task logs — lane wall = delta between completions, first case anchored
# at the shard header (startup absorbed), same law as the GitHub parse.
LANE0_LOG = (
    "2026-12-09T00:00:00.0000001Z suite: shard 0/2 — 2 of 4 cases (weighted; this lane plans 13s)\n"
    "2026-12-09T00:00:03.0000001Z test_a.py: 0\n"
    "2026-12-09T00:00:03.2000001Z test_red.py: 1\n"
)
LANE1_LOG = (
    "2026-12-09T00:00:00.0000001Z suite: shard 1/2 — 2 of 4 cases (weighted; this lane plans 13s)\n"
    "2026-12-09T00:00:05.0000001Z test_b.py: 0\n"
    "2026-12-09T00:00:12.5000001Z test_new.py: 0\n"
)

JOBS = [
    {"id": 90, "run_id": RUN_ID, "name": "gates-shard (0/2)", "status": "success"},
    {"id": 91, "run_id": RUN_ID, "name": "gates-shard (1/2)", "status": "failure"},
    {"id": 92, "run_id": RUN_ID, "name": "plugin-contract", "status": "success"},
    {"id": 93, "run_id": RUN_ID, "name": "gates", "status": "failure"},
]

EXISTING = [
    {"case": "test_a.py", "wall_s": 10.0, "timeout_s": 30},
    {"case": "test_red.py", "wall_s": 60.0, "timeout_s": 180},
    {"case": "test_b.py", "wall_s": 4.0, "timeout_s": 12},
]


class FakeForge:
    """Route table over a loopback HTTP server; records every path asked for."""

    def __init__(self, ledgers=True, total_line="TOTAL 4 FAIL 1 (merged)",
                 versions=("4242", "4100"), run_meta=None):
        self.ledgers = ledgers           # False simulates the green-pass DELETE
        self.total_line = total_line
        self.versions = list(versions)
        # per-run-id event/prettyref/status for the runs route; anything else is a
        # completed push to main (est-mwm7b.23 F2's skipped-version legs)
        self.run_meta = dict(run_meta or {})
        self.seen = []
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, format, *a):  # noqa: A002 (stdlib signature)
                pass

            def _send(self, code, payload, ctype="application/json"):
                self.send_response(code)
                if code != 404:
                    self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def do_GET(self):
                p = self.path.split("?")[0]
                outer.seen.append(self.path)
                if p == f"/api/v1/packages/{REPO.split('/')[0]}":
                    body = json.dumps([
                        {"name": "hw-ci-ledgers", "version": v,
                         "created_at": "2026-12-09T00:00:00Z"}
                        for v in outer.versions]).encode()
                    return self._send(200, body)
                m_run = re.match(r"^/api/v1/repos/%s/actions/runs/(\d+)$"
                                 % re.escape(REPO), p)
                if m_run:
                    rid = int(m_run.group(1))
                    meta = {"event": "push", "prettyref": "main", "status": "failure"}
                    meta.update(outer.run_meta.get(str(rid), {}))
                    return self._send(200, json.dumps(
                        {"id": rid, **meta,
                         "html_url": RUN_URL.replace("RUNURL", outer.base)}).encode())
                if p == f"/api/v1/repos/{REPO}/actions/runs/{RUN_ID}/jobs":
                    return self._send(200, json.dumps(JOBS).encode())
                if p == "/api/v1/repos/acme/widgets/actions/jobs/93/logs":
                    gates = outer.total_line
                    return self._send(200, GATES_LOG.replace(
                        "TOTAL 4 FAIL 1 (merged)", gates).encode(),
                        "text/plain; charset=utf-8")
                if p == "/api/v1/repos/acme/widgets/actions/jobs/90/logs":
                    return self._send(200, LANE0_LOG.encode(), "text/plain; charset=utf-8")
                if p == "/api/v1/repos/acme/widgets/actions/jobs/91/logs":
                    return self._send(200, LANE1_LOG.encode(), "text/plain; charset=utf-8")
                m = p.startswith(f"/api/packages/acme/generic/hw-ci-ledgers/{RUN_ID}/shard-")
                if m and outer.ledgers:
                    blob = LANE0 if p.endswith("shard-0.tgz") else LANE1
                    return self._send(200, blob, "application/gzip")
                return self._send(404, b'{"message":"nope"}')

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"

    def stop(self):
        self.srv.shutdown()
        self.srv.server_close()


def run_gen(tmp, forge_base=None, args=(), token="t", env_extra=None):
    env = dict(os.environ)
    env.pop("FORGE_URL", None)
    env.pop("FORGE_TOKEN", None)
    if token:
        env["FORGE_TOKEN"] = token
    if env_extra:
        env.update(env_extra)
    cmd = [sys.executable, str(SCRIPT)]
    if forge_base:
        cmd += ["--forge", forge_base, "--repo", REPO]
    existing = tmp / "timing.json"
    existing.write_text(json.dumps(EXISTING))  # every leg starts from the committed file
    cmd += ["--existing", str(existing), "--out", str(existing)]
    p = subprocess.run(cmd + list(args), capture_output=True, text=True,
                       timeout=120, env=env, cwd=str(tmp))
    return p, existing


def rows_of(path):
    return {r["case"]: r for r in json.loads(path.read_text())}


if not SCRIPT.exists():
    print("PASS skip: timing_observe.py is source-only and absent in an unpacked tree")
    print("TOTAL 1 PASS 0 FAIL")
    sys.exit(0)

with tempfile.TemporaryDirectory() as td:
    tmp = Path(td)

    # ---- A/B/C: ledger source, weights, keep-red, cite
    ff = FakeForge()
    try:
        p, man = run_gen(tmp, ff.base, ["--run-id", str(RUN_ID), "--source", "ledger"])
        check("A0 ledger mode exits 0", p.returncode == 0,
              f"exit={p.returncode} out={p.stdout[:300]!r} err={p.stderr[:300]!r}")
        rows = rows_of(man)
        check("A1 weight comes from ledger .s (decrease flows)",
              rows["test_a.py"]["wall_s"] == 3.0 and rows["test_a.py"]["timeout_s"] == 9,
              rows.get("test_a.py"))
        check("A2 uncited raise clamps to committed",
              rows["test_b.py"]["wall_s"] == 4.0 and "RAISE-CLAMPED 1" in p.stdout,
              (rows.get("test_b.py"), "RAISE-CLAMPED" in p.stdout))
        check("A3 new case added at measured weight",
              rows["test_new.py"]["wall_s"] == 7.5 and rows["test_new.py"]["timeout_s"] == 23)
        check("B1 failed case keeps committed weight (default keep-red)",
              rows["test_red.py"]["wall_s"] == 60.0
              and any("KEPT-RED" in l and "test_red" in l for l in p.stdout.splitlines()),
              (rows.get("test_red.py"), p.stdout))
        check("B2 the parsed-run banner reports source and rows",
              "source=ledger" in p.stdout and "rows=4" in p.stdout)
        p2, man2 = run_gen(tmp, ff.base, ["--run-id", str(RUN_ID), "--source", "ledger",
                                          "--allow-red"],
                           env_extra=None)
        rows2 = rows_of(man2)
        check("B3 --allow-red replaces with the failed seconds",
              p2.returncode == 0 and rows2["test_red.py"]["wall_s"] == 0.2,
              rows2.get("test_red.py"))
        p3, man3 = run_gen(tmp, ff.base, ["--run-id", str(RUN_ID), "--source", "ledger",
                                          "--cite-run", str(RUN_ID)])
        rows3 = rows_of(man3)
        check("C1 --cite-run unlocks the raise",
              rows3["test_b.py"]["wall_s"] == 5.0
              and "RAISE cited" in p3.stdout, (rows3.get("test_b.py"), p3.stdout))
        check("C2 the planned-LPT preview prints for 8 and 16 shards",
              p.stdout.count("PLANNED LPT balance at") == 2)
    finally:
        ff.stop()

    # ---- D: default run selection = newest surviving version, forge citation
    ff = FakeForge()
    try:
        p, _ = run_gen(tmp, ff.base, ["--source", "ledger"])
        check("D1 no --run-id measures the newest surviving ledger version",
              p.returncode == 0 and f"run={RUN_ID}" in p.stdout
              and any(f"generic/hw-ci-ledgers/{RUN_ID}/shard-0.tgz" in s for s in ff.seen),
              (p.stdout[:200], ff.seen[-6:]))
        check("D2 the citation is the forge run URL",
              RUN_URL.replace("RUNURL", ff.base) in p.stdout
              and "github.com" not in p.stdout, p.stdout[-300:])
    finally:
        ff.stop()

    # ---- D3/D4: default selection walks past a cancelled PR version (F2) -------
    ff = FakeForge(versions=("4300", "4242", "4100"),
                   run_meta={"4300": {"event": "pull_request", "prettyref": "#99",
                                      "status": "cancelled"}})
    try:
        p, _ = run_gen(tmp, ff.base, ["--source", "ledger"])
        check("D3 default run selection walks past a cancelled PR version to the newest "
              "completed push to main (est-mwm7b.23 F2)",
              p.returncode == 0 and f"run={RUN_ID}" in p.stdout, p.stdout[:400])
        check("D4 the skipped version is named with why",
              "skipped ledger version 4300" in p.stdout
              and "pull_request" in p.stdout and "cancelled" in p.stdout, p.stdout[:400])
    finally:
        ff.stop()
    ff = FakeForge(versions=("4300",), run_meta={"4300": {"event": "pull_request",
                                                          "prettyref": "#99",
                                                          "status": "cancelled"}})
    try:
        p, _ = run_gen(tmp, ff.base, ["--source", "ledger"])
        check("D5 no completed main-push version refuses and names every skipped version",
              p.returncode != 0 and "no completed push to main" in (p.stdout + p.stderr)
              and "4300" in (p.stdout + p.stderr), (p.stdout[-300:], p.stderr[-300:]))
    finally:
        ff.stop()

    # ---- H: explicit --source without a forge URL refuses cleanly (F1) ---------
    # _derive_forge reads the SCRIPT's own checkout, so "no forge at all" is a copy
    # of the script in a tree with no git remotes.
    nogit = tmp / "nogit"
    (nogit / "scripts").mkdir(parents=True, exist_ok=True)
    nogit_script = nogit / "scripts" / "timing_observe.py"
    nogit_script.write_text(SCRIPT.read_text(encoding="utf-8"), encoding="utf-8")
    h_env = {k: v for k, v in os.environ.items() if k != "FORGE_URL"}
    h_env["FORGE_TOKEN"] = "t"      # reach the forge client, not the token refusal
    for label, src in (("H1", "log"), ("H2", "ledger")):
        p = subprocess.run([sys.executable, str(nogit_script), "--source", src,
                            "--run-id", str(RUN_ID), "--repo", REPO,
                            "--existing", str(tmp / "timing.json"),
                            "--out", str(tmp / "timing.json")],
                           capture_output=True, text=True, timeout=120, env=h_env,
                           cwd=str(tmp))
        both = p.stdout + p.stderr
        check(f"{label} explicit --source {src} with no --forge and no forge remote refuses "
              f"cleanly, no traceback (est-mwm7b.23 F1)",
              p.returncode != 0 and "AttributeError" not in both
              and "--forge" in both and "Traceback" not in both, both[-300:])

    # ---- E: task-log fallback source (green run: ledgers gone, logs kept)
    ff = FakeForge(ledgers=False)
    try:
        p, man = run_gen(tmp, ff.base, ["--run-id", str(RUN_ID), "--source", "log"])
        rows = rows_of(man)
        check("E0 log mode exits 0 on a run whose ledgers were deleted",
              p.returncode == 0, f"out={p.stdout[:300]!r} err={p.stderr[:300]!r}")
        check("E1 lane walls are completion-deltas anchored at the shard header",
              rows["test_a.py"]["wall_s"] == 3.0 and rows["test_b.py"]["wall_s"] == 4.0
              and rows["test_new.py"]["wall_s"] == 7.5
              and "RAISE-CLAMPED 1" in p.stdout, rows)
        check("E2 a failed rc in the lane log marks the case red for KEPT-RED",
              rows["test_red.py"]["wall_s"] == 60.0
              and "KEPT-RED" in p.stdout, (rows.get("test_red.py"), p.stdout))
        check("F1 log mode answers on a run whose version was deleted",
              "source=log" in p.stdout)
        p2, _ = run_gen(tmp, ff.base, ["--run-id", str(RUN_ID), "--source", "ledger"])
        check("F2 ledger source refuses with the fallback pointer",
              p2.returncode != 0 and "--source log" in (p2.stdout + p2.stderr),
              (p2.stdout[-200:], p2.stderr[-200:]))
    finally:
        ff.stop()

    # ---- G: refusals — coverage, token, legacy --log
    ff = FakeForge(total_line="TOTAL 5 FAIL 2 (merged)")
    try:
        p, _ = run_gen(tmp, ff.base, ["--run-id", str(RUN_ID), "--source", "ledger"])
        check("G1 TOTAL mismatch refuses the manifest",
              p.returncode != 0 and "coverage 4 != merged TOTAL 5" in (p.stdout + p.stderr),
              (p.stdout[-200:], p.stderr[-200:]))
    finally:
        ff.stop()
    ff = FakeForge()
    try:
        p, _ = run_gen(tmp, ff.base, ["--run-id", str(RUN_ID), "--source", "ledger"],
                       token=None)
        check("G2 missing FORGE_TOKEN refuses fail-closed",
              p.returncode != 0 and "FORGE_TOKEN" in (p.stdout + p.stderr))
    finally:
        ff.stop()

    gh_log = (
        "gates-shard (0/2)\t4. Suite shard\t2026-12-08T00:00:00.0000000Z suite: shard 0/2 — x\n"
        "gates-shard (0/2)\t4. Suite shard\t2026-12-08T00:00:03.0000000Z test_a.py: 0\n"
        "gates-shard (0/2)\t4. Suite shard\t2026-12-08T00:00:03.2000000Z test_red.py: 1\n"
        "gates-shard (1/2)\t4. Suite shard\t2026-12-08T00:00:00.0000000Z suite: shard 1/2 — x\n"
        "gates-shard (1/2)\t4. Suite shard\t2026-12-08T00:00:05.0000000Z test_b.py: 0\n"
        "gates-shard (1/2)\t4. Suite shard\t2026-12-08T00:00:12.5000000Z test_new.py: 0\n"
        "gates\t6. Merge\t2026-12-08T00:00:20.0000000Z TOTAL 4 FAIL 1 (merged)\n"
    )
    (tmp / "gh.log").write_text(gh_log)
    p, man = run_gen(tmp, None, ["--source", "github", "--log", str(tmp / "gh.log")])
    check("G3 the demoted github --log mode still parses",
          p.returncode == 0 and rows_of(man)["test_new.py"]["wall_s"] == 7.5,
          (p.stdout[:200], p.stderr[:200]))
    check("G4 explicit --source github prints no fallback notice",
          "FALLBACK" not in p.stdout)
    p, _ = run_gen(tmp, None, ["--log", str(tmp / "gh.log")])
    check("G5 auto mode on a --log file lands on github AND says it is the fallback",
          p.returncode == 0 and "FALLBACK" in p.stdout)

print(f"TOTAL {count_pass} PASS {count_fail} FAIL")
sys.exit(0 if ok else 1)
