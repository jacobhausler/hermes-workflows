#!/usr/bin/env python3
"""Behavioral lock on the pr-compliance `edited` skip gate (est-x9utz rework).

Runs the exact inline Python the workflow ships, against a loopback fake
Forgejo that serves the runs/jobs/auth routes the gate reads. The defect this
locks out: a title-only edit after a FAILED diagram-check must never skip.

  1  failed opened run + title edit -> skip=false (re-decide; failure stays)
  2  passed opened run + title edit -> skip=true (the two-step saving remains)
  3  bug-era skip run (job success, decision step skipped) cannot launder an
     earlier failure -> skip=false
  4  a real passing run older than a skip run still justifies a skip -> true
  5  same sha, body changed -> skip=false
  6  the current run never matches itself -> skip=false
  7  an unfinished run is not a basis -> skip=false
  8  an API error while checking steps fails closed -> skip=false
  9  a passing edited decision is a valid basis for a later title edit
 10  a failing edited decision is not -> skip=false
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import textwrap
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".forgejo" / "workflows" / "pr-compliance.yml"
REPO = "o/r"
SHA = "a" * 40
BODY = "## Problem\n\nneeds a diagram.\n"
BASE = "main"
DENY = "diagram or two-claim exemption (standard C1/C2, prose section C8)"


if not (ROOT / ".forgejo").is_dir():
    print("SKIP .forgejo/ absent (the publish tree ships tests/ without the forge lane)")
    sys.exit(0)
WORKFLOW_TEXT = WORKFLOW.read_text(encoding="utf-8")


def extract_gate():
    m = re.search(r"python3 - <<'PY'\n(.*?)\n\s*PY\n", WORKFLOW_TEXT, re.S)
    assert m, "gate python block not found in pr-compliance.yml"
    return textwrap.dedent(m.group(1))


GATE = extract_gate()
checks = []


def check(label, cond, detail=""):
    checks.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + label + (f"  {detail}" if detail and not cond else ""))


class Fake:
    def __init__(self, runs, jobs_by_run, job_details, fail_jobs=()):
        self.runs = runs
        self.jobs_by_run = jobs_by_run
        self.job_details = job_details
        self.fail_jobs = set(fail_jobs)
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, fmt, *a):
                pass

            def _send(self, code, obj):
                b = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b)

            def do_GET(self):
                p = urlparse(self.path).path
                pre = f"/api/v1/repos/{REPO}/actions/"
                if p == pre + "runs":
                    self._send(200, {"workflow_runs": outer.runs})
                    return
                m = re.match(re.escape(pre) + r"runs/(\d+)/jobs$", p)
                if m:
                    rid = int(m.group(1))
                    if rid in outer.fail_jobs:
                        self._send(500, {"message": "boom"})
                        return
                    self._send(200, outer.jobs_by_run.get(rid, []))
                    return
                m = re.match(re.escape(pre) + r"jobs/(\d+)$", p)
                if m:
                    jid = int(m.group(1))
                    if jid in outer.fail_jobs:
                        self._send(500, {"message": "boom"})
                        return
                    self._send(200, outer.job_details.get(jid, {}))
                    return
                self._send(404, {"message": "not found"})

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.port = self.srv.server_address[1]
        self.th = threading.Thread(target=self.srv.serve_forever, daemon=True)
        self.th.start()

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


def run_obj(rid, status, body=BODY, base=BASE, event="pull_request", sha=SHA, wf="pr-compliance.yml"):
    return {
        "id": rid, "index_in_repo": rid, "status": status, "event": event,
        "workflow_id": wf, "commit_sha": sha,
        "event_payload": json.dumps({"pull_request": {"body": body, "base": {"ref": base}}}),
    }


def job_defs(rid, jid, decision_status):
    jobs = {rid: [{"id": jid, "run_id": rid, "name": "diagram-check", "status": "success"}]}
    details = {jid: {"id": jid, "run_id": rid, "name": "diagram-check", "steps": [
        {"number": 0, "name": "Set up job", "status": "success"},
        {"number": 1, "name": "Skip unchanged decision inputs (title-only edit)", "status": "success"},
        {"number": 2, "name": "Checkout (exact sha, no actions)", "status": "skipped" if decision_status == "skipped" else "success"},
        {"number": 3, "name": DENY, "status": decision_status},
    ]}}
    return jobs, details


def gate_skip(runs, jobs_by_run, job_details, cur_id=999, body=BODY, fail_jobs=()):
    fake = Fake(runs, jobs_by_run, job_details, fail_jobs=fail_jobs)
    try:
        with tempfile.NamedTemporaryFile("w+", delete=False) as out:
            outpath = out.name
        env = dict(os.environ)
        env.update({
            "GITHUB_SERVER_URL": f"http://127.0.0.1:{fake.port}",
            "GITHUB_REPOSITORY": REPO, "FORGE_TOKEN": "x", "GITHUB_OUTPUT": outpath,
            "RUN_ID": str(cur_id), "BODY": body, "BASE_REF": BASE, "SHA": SHA,
        })
        p = subprocess.run([sys.executable, "-c", GATE], env=env, capture_output=True,
                           text=True, timeout=60)
        if p.returncode != 0:
            return None, p.stderr
        txt = Path(outpath).read_text()
        os.unlink(outpath)
        m = re.search(r"^skip=(true|false)$", txt, re.M)
        return (m.group(1) if m else None), p.stdout
    finally:
        fake.close()


# 1 failed opened -> title edit must re-decide
j1, d1 = job_defs(10, 100, "failure")
s, _ = gate_skip([run_obj(10, "failure")], j1, d1)
check("1 failed opened run is never a skip basis", s == "false", f"skip={s}")

# 2 passed opened -> title edit skips
j2, d2 = job_defs(10, 100, "success")
s, _ = gate_skip([run_obj(10, "success")], j2, d2)
check("2 passed opened run lets a title edit skip", s == "true", f"skip={s}")

# 3 bug-era skip run (job success, decision skipped) alongside failed opened
j3a, d3a = job_defs(9, 90, "failure")
j3b, d3b = job_defs(10, 100, "skipped")
s, _ = gate_skip([run_obj(10, "success"), run_obj(9, "failure")], {**j3a, **j3b}, {**d3a, **d3b})
check("3 a skipped run cannot launder a failure", s == "false", f"skip={s}")

# 4 older real pass behind a skip run still justifies skip
j4a, d4a = job_defs(9, 90, "success")
j4b, d4b = job_defs(10, 100, "skipped")
s, _ = gate_skip([run_obj(10, "success"), run_obj(9, "success")], {**j4a, **j4b}, {**d4a, **d4b})
check("4 older passing decision found behind a skip run", s == "true", f"skip={s}")

# 5 body changed
s, _ = gate_skip([run_obj(10, "success", body="## Problem\n\nchanged\n")], j2, d2, body="## Problem\n\nother\n")
check("5 body change re-decides", s == "false", f"skip={s}")

# 6 current run excluded
s, _ = gate_skip([run_obj(999, "success")], {999: [{"id": 9990, "name": "diagram-check"}]},
                 {9990: {"id": 9990, "steps": [{"name": DENY, "status": "success"}]}}, cur_id=999)
check("6 current run never matches itself", s == "false", f"skip={s}")

# 7 unfinished run
j7, d7 = job_defs(10, 100, "success")
s, _ = gate_skip([run_obj(10, "running")], j7, d7)
check("7 unfinished run is not a basis", s == "false", f"skip={s}")

# 8 API error checking jobs fails closed
s, _ = gate_skip([run_obj(10, "success")], j2, d2, fail_jobs=(10,))
check("8 job lookup error fails closed", s == "false", f"skip={s}")

# 9 passing edited decision is a valid basis for a later title edit
j9, d9 = job_defs(10, 100, "success")
s, _ = gate_skip([run_obj(10, "success", body="## Problem\n\nfixed\n")], j9, d9, body="## Problem\n\nfixed\n")
check("9 passing edited decision is a valid basis", s == "true", f"skip={s}")

# 10 failing edited decision is not
j10, d10 = job_defs(10, 100, "failure")
s, _ = gate_skip([run_obj(10, "failure", body="## Problem\n\nbroken\n")], j10, d10, body="## Problem\n\nbroken\n")
check("10 failing edited decision is not a basis", s == "false", f"skip={s}")

wf = WORKFLOW.read_text(encoding="utf-8")
check("11 gate requires status success, not success-or-failure",
      "r.get('status') != 'success'" in wf and "not in ('success', 'failure')" not in wf)

print(f"pr_compliance_edited_gate: {sum(checks)} passed, {len(checks) - sum(checks)} failed")
sys.exit(0 if all(checks) else 1)
