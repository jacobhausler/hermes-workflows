#!/usr/bin/env python3
"""est-mwm7b.22 — error paths name the Authorization header, never its value.

A malformed FORGE_TOKEN bearing CR/LF dies in http.client's header validation
— ValueError('Invalid header value b'token ...'') — and that repr carries the
token bytes repr-escaped, so the raw value never occurs in the message: any
scrubber must catch the ESCAPED form. Pre-fix, that str folded into every
script's failure echo: pr_compliance.py's FAIL-CLOSED line (:167-168 into
:172, printed at :227), ci_plan.py's fail-open GET echo (:104), and
ledger_sweep.py's unreadable-page stderr line (:85). lane-time.py never sees
the token — audit outcome, not a leg here.

Legs (the mutation check that shipped with the fix: make each file's _redact
the identity — the legs marked RED-under are the ones that must die):
  1-3   pr_compliance CLI with token "pfx\\nSECMARKER9f3q" against a forge that
        honors only the `token` shape: every scheme fails (token/bearer on the
        client, basic on the server), rc 1, FAIL-CLOSED names the Authorization
        header and carries the <redacted> placeholder, and the marker reaches
        neither stdout nor stderr. RED-under pr_compliance._redact.
        3b    only the Basic attempt ever reached the server (the other two
        died at putheader before the request went out).
  4     the same token against a Basic-honoring forge falls through and decides
        C1/C8 rc 0, and the base64 of the token appears nowhere in the output.
  5-6   ci_plan.get_json with the same token against a listener that 403s
        everything: returns None, echoes the reason ONCE, marker absent,
        placeholder present. RED-under ci_plan._redact.
  7     ci_plan.ls_remote_sha: the git subprocess failure must not echo the
        base64 Authorization value — the function prints nothing
        on any channel and answers None. A guard, not a proof of the fix:
        it held at 13abaa6f too, since ls_remote_sha never calls _redact
        (est-mwm7b.24 FU-3).
  8-9   ledger_sweep._fetch_page with the same token against a live listener:
        raises, prints one stderr line naming the page and the URL, marker
        absent, placeholder present. RED-under ledger_sweep._redact.
  10    the fix must not swallow the OLD face: a good token plus a junk body
        still fails closed naming JSON.
  11    a token carrying U+2028 dies in the header codec with UnicodeEncodeError,
        whose text names no "header": it still gets the Authorization-header
        label (decided on the exception type, not a word in the message) and the
        output carries neither the token, that character, nor its offset
        (est-mwm7b.24 FU-1).


House style (test_pr_compliance_forge_mwm7b16.py): a loopback fake, numbered
check() lines, PASS/FAIL, and a trailer whose counts match the exit code.
"""
import base64
import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / ".forgejo" / "scripts"

if not SCRIPTS.is_dir():
    print("SKIP .forgejo/ absent (the publish tree ships tests/ without the forge lane)")
    sys.exit(0)

ok = True
count_pass = 0
count_fail = 0


def check(label, cond, detail=""):
    global ok, count_pass, count_fail
    if cond:
        count_pass += 1
    else:
        count_fail += 1
    print(("PASS " if cond else "FAIL ") + label + ("" if cond or not detail else f"  {detail}"))
    ok = ok and bool(cond)


def load(name, stem):
    spec = importlib.util.spec_from_file_location(stem, str(SCRIPTS / name))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


pc = load("pr_compliance.py", "pc_under_redact")
ci_plan = load("ci_plan.py", "ci_plan_under_redact")
ledger_sweep = load("ledger_sweep.py", "ledger_sweep_under_redact")

MARKER = "SECMARKER9f3q"
TOKEN = f"pfx\n{MARKER}"                     # a secret one shell heredoc away from real
B64 = base64.b64encode(f"x-access-token:{TOKEN}".encode()).decode()
REPO = "octo/whatever"
FILES_ROWS = [{"filename": "docs/pr-diagrams/auth-redact.png",
               "status": "added", "additions": 0, "deletions": 0}]
PROBLEM = "## Problem\n\nThe token bytes rode the error print.\n"


class Fake:
    """One listener, four faces (the pr_compliance fake's cousin):

      token_only  200 the files route ONLY for `token` auth; everything else 403
      basic_ok    200 the files route ONLY for Basic auth; everything else 403
      all403      403 for every request, whatever the auth (ci_plan's shape)
      junk        200 with a body that is not JSON (the old ValueError face)
    """

    def __init__(self, mode):
        self.mode = mode
        self.auths = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):  # noqa: A002 - stdlib handler spelling
                pass

            def do_GET(self):  # noqa: N802 - stdlib handler spelling
                auth = self.headers.get("Authorization") or ""
                outer.auths.append(auth)
                if outer.mode == "junk":
                    self._send(200, b"not json at all", "text/plain")
                    return
                if outer.mode == "all403":
                    self._send(403, b'{"message":"nope"}')
                    return
                accepted = ("token " if outer.mode == "token_only" else "Basic ") \
                    if "/files" in self.path else None
                if accepted and auth.startswith(accepted):
                    self._send(200, json.dumps(FILES_ROWS).encode())
                else:
                    self._send(403, b'{"message":"no"}')

            def _send(self, code, body, ctype="application/json"):
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.end_headers()
                self.wfile.write(body)

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.api = f"http://127.0.0.1:{self.srv.server_port}/api/v1"

    def stop(self):
        self.srv.shutdown()
        self.srv.server_close()


# ---- 1-3: pr_compliance fails closed WITHOUT the token bytes -----------------
fake = Fake("token_only")
env = {k: v for k, v in os.environ.items() if k != "FORGE_TOKEN"}
env["BODY"] = PROBLEM
p = subprocess.run([sys.executable, str(SCRIPTS / "pr_compliance.py"),
                    "--api", fake.api, "--repo", REPO, "--pr", "7", "--token", TOKEN],
                   capture_output=True, text=True, env=env, timeout=60, cwd=str(ROOT))
out = p.stdout + p.stderr
check("1 a newline-bearing token fails closed and the marker reaches neither stdout nor stderr",
      p.returncode == 1 and MARKER not in out and B64 not in out, f"rc {p.returncode}\n{out}")
check("2 the FAIL-CLOSED line names the Authorization header and shows the placeholder",
      "FAIL-CLOSED" in p.stdout and "Authorization header" in p.stdout
      and "<redacted>" in p.stdout, out)
fake.stop()
check("3 the escaped header value left no residue: 'Invalid header value' survived, the bytes did not",
      "Invalid header value" in out and MARKER not in out, out)
fake = Fake("token_only")
env["BODY"] = PROBLEM
p2 = subprocess.run([sys.executable, str(SCRIPTS / "pr_compliance.py"),
                     "--api", fake.api, "--repo", REPO, "--pr", "7", "--token", TOKEN],
                    capture_output=True, text=True, env=env, timeout=60, cwd=str(ROOT))
check("3b only the Basic attempt reached the server (token/bearer died at header validation)",
      fake.auths and all(a.startswith("Basic ") for a in fake.auths)
      and len(fake.auths) == 1 and p2.returncode == 1, f"auths {fake.auths}")
fake.stop()

# ---- 4: the same token falls through to Basic and DECIDES, still silent ------
fake = Fake("basic_ok")
env["BODY"] = PROBLEM
# The gate runs as a SUBPROCESS here, so its auth-shape state starts at "token"
# on its own: an in-process `pc._STATE["scheme"]` write did nothing (est-mwm7b.24 FU-3).
p = subprocess.run([sys.executable, str(SCRIPTS / "pr_compliance.py"),
                    "--api", fake.api, "--repo", REPO, "--pr", "7", "--token", TOKEN],
                   capture_output=True, text=True, env=env, timeout=60, cwd=str(ROOT))
out = p.stdout + p.stderr
check("4 a newline-bearing token still falls through to Basic, decides C1/C8, and leaks nothing",
      p.returncode == 0 and "deciding rule C1/C8" in out
      and MARKER not in out and B64 not in out, f"rc {p.returncode}\n{out}")
fake.stop()

# ---- 5-6: ci_plan's fail-open echo is readable without the secret ------------
fake = Fake("all403")
ci_plan._STATE["scheme"] = "token"
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    verdict = ci_plan.get_json(fake.api, REPO, "/pulls/7/files?limit=50&page=1", TOKEN)
out = buf.getvalue()
check("5 get_json still answers None (fail-open) and echoes the reason exactly once",
      verdict is None and out.count("ci_plan: GET") == 1, f"verdict {verdict!r}\n{out}")
check("6 the echo carries the placeholder, not the escaped token bytes",
      MARKER not in out and B64 not in out and "<redacted>" in out and "ValueError" in out, out)
fake.stop()

# ---- 7: ls_remote_sha's git extraHeader stays off every channel --------------
# This leg is a GUARD, not a proof of the est-mwm7b.22 fix: ls_remote_sha
# swallowed its subprocess error and stayed silent at 13abaa6f too (it never calls
# _redact). It pins that the silence holds if anyone makes it echo later
# (est-mwm7b.24 FU-3).
fake = Fake("all403")
server = f"http://127.0.0.1:{fake.srv.server_port}"
buf_o, buf_e = io.StringIO(), io.StringIO()
with contextlib.redirect_stdout(buf_o), contextlib.redirect_stderr(buf_e):
    tip = ci_plan.ls_remote_sha(server, REPO, TOKEN, "refs/pull/7/head")
out = buf_o.getvalue() + buf_e.getvalue()
check("7 ls_remote_sha prints nothing and returns None when git refuses — the base64 extraHeader "
      "appears on no channel",
      tip is None and MARKER not in out and B64 not in out, f"tip {tip!r}\n{out}")
fake.stop()

# ---- 8-9: ledger_sweep's unreadable-page line -------------------------------
fake = Fake("all403")
buf = io.StringIO()
raised = False
try:
    with contextlib.redirect_stderr(buf):
        ledger_sweep._fetch_page(fake.api + "/packages/org", "hw-ci-ledgers", 1, TOKEN)
except ValueError:
    raised = True
out = buf.getvalue()
fake.stop()
check("8 _fetch_page still raises the header ValueError (the sweep fails open on it)",
      raised, out)
check("9 the stderr line names the page and the URL, and carries the placeholder, not the token",
      "ledger_sweep: page 1 unreadable at" in out and fake.api in out
      and MARKER not in out and "<redacted>" in out, out)

# ---- 10: the old face survives the split -------------------------------------
fake = Fake("junk")
env["BODY"] = PROBLEM
p = subprocess.run([sys.executable, str(SCRIPTS / "pr_compliance.py"),
                    "--api", fake.api, "--repo", REPO, "--pr", "7", "--token", "GOOD-TOKEN-9f3"],
                   capture_output=True, text=True, env=env, timeout=60, cwd=str(ROOT))
fake.stop()
check("10 a well-formed token with a junk body still fails closed naming JSON "
      "(the header-rejection arm did not swallow the reply-shape arm)",
      p.returncode == 1 and "FAIL-CLOSED" in p.stdout and "not JSON" in p.stdout,
      f"rc {p.returncode}\n{p.stdout}{p.stderr}")

# ---- 11: a non-latin-1 token gets the HEADER label, not "not JSON" -----------
# http.client raises UnicodeEncodeError on the outgoing header for a character
# latin-1 cannot encode (U+2028 here). Its message names no "header", so the old
# `"header" in msg` split called it a JSON problem and echoed the character and
# its offset (est-mwm7b.24 FU-1). The face is now decided on the exception type.
U2028 = "\u2028"
TOK_U = "pfx" + U2028 + MARKER
fake = Fake("token_only")
env["BODY"] = PROBLEM
p = subprocess.run([sys.executable, str(SCRIPTS / "pr_compliance.py"),
                    "--api", fake.api, "--repo", REPO, "--pr", "7", "--token", TOK_U],
                   capture_output=True, text=True, env=env, timeout=60, cwd=str(ROOT))
out = p.stdout + p.stderr
fake.stop()
check("11 a non-latin-1 token is labelled an Authorization-header rejection, not a JSON problem",
      p.returncode == 1 and "FAIL-CLOSED" in p.stdout
      and "Authorization header rejected before the request went out" in p.stdout
      and "UnicodeEncodeError" in p.stdout and "not JSON" not in p.stdout, out)
check("11b that header label echoes neither the token nor the offending character or its offset",
      MARKER not in out and B64 not in out and U2028 not in out
      and "position" not in out, out)

print(f"auth_redact_mwm7b22: {count_pass} passed, {count_fail} failed")
sys.exit(0 if ok else 1)
