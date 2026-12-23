#!/usr/bin/env python3
"""Behavioral tests for .forgejo/scripts/pr_compliance.py (est-mwm7b.16).

The port of .github/workflows/pr-compliance.yml to the forge, tested the way
test_pr_tag_audit.py tests its gate: numbered checks, a loopback fake forge, no
network beyond 127.0.0.1, and everything driven in-process except the one CLI
leg. The fake serves the ONE route the gate reads — GET
/api/v1/repos/{o}/{r}/pulls/{n}/files, paged with page/limit (the shape read off
the live server: page 1 and page 2 answer disjoint slices, and a modified file
is spelled `changed` for text and `unchanged` at 0/0 for a binary (gitdiff
never counts lines into a binary patch; every fake PNG row therefore carries
0/0, exactly as the live binary rows do) — plus a contents route for the
inherited-PNG leg, and it
404s everything else, so a gate that poked an invented route fails closed here
instead of passing.

  1-2   C2 wins first, mechanically: an exempt body passes with no HTTP at all,
        even with an inherited PNG in the tree and even with the forge dead.
  2c-2d grep's line scope, both directions: the token is honoured on line 3 (so
        a first-line-only matcher is not the spec), and a token line-initial
        only after a lone CR is NOT honoured (split on \n alone, verdict 8 F3).
  3-4   the exemption has teeth: a wrapped token and a one-claim token do not
        match, because grep matches line-initially and owes two dots.
  5-6   C1/C8 pass, and a diff PNG with no leading prose header is C8-red.
  6b    the C8 header counts on line 3 too — the spec's grep is line-scoped,
        not first-line-scoped (verdict 8 F1).
  6c    a `## Why` header behind a lone CR is NOT a line start (split on \n
        alone): the same body is C8-red — the C8 half of the splitlines pin
        (est-mwm7b.21 FU-1).
  7     a PNG that exists in the tree but is NOT in this PR's diff is C1-red —
        the fake answers its contents route with 200, so a tree-read gate would
        go green here and does not.
  8-11  the AM set, read the way `git diff --diff-filter=AM` reads it: `added`
        and a modified PNG count (on this forge a binary modification is
        spelled `unchanged` at 0/0); `deleted`, `renamed` and a PNG outside
        docs/pr-diagrams/ do not. 10c-10d drive the two text spellings the set
        also keeps — this forge's `changed` and the API docs' `modified` — to
        C1/C8 (est-mwm7b.21 FU-2).
  12    paging: a full 50-row page 1 keeps the walk going, the PNG on page 2
        decides, and the exact page/limit queries are pinned.
  13-18 fail closed: HTTP 500, HTTP 404, a refused connection, a non-JSON body,
        a missing token, a PR number that is not a number — each exits 1 and
        names itself.
  19    the auth-shape fallthrough ci_plan.py uses: a forge that answers only
        Basic still decides, in that shape, and remembers it.
  20    the spec cannot drift: the two regexes and the two error strings are
        compared against .github/workflows/pr-compliance.yml itself (SKIPped in
        a publish tree, which ships neither .github/ nor .forgejo/).
  21    the workflow that runs it: the five pull_request types, hwci, a 5-minute
        wall, BODY and FORGE_TOKEN from the event, no hosted action.
  22    decide() as a table, with no I/O in the way.
  23    the CLI end to end, as the step invokes it.
  24    a forge that ignores `page` terminates at the repeat, not at the cap.

Note on C8's width: the workflow's pattern ends its first alternative in
`([:.][[:space:]]|.*)?$`, so ANY heading whose keyword is a prefix matches
("## Problems" is a C8 header). The port copies that, and the table below pins
it, so a later tightening of either side is a decision someone has to make
out loud.
"""
import contextlib
import importlib.util
import io
import json
import os
import re
import socket
import subprocess
import sys
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / ".forgejo" / "scripts" / "pr_compliance.py"
WORKFLOW = ROOT / ".forgejo" / "workflows" / "pr-compliance.yml"
GH_WORKFLOW = ROOT / ".github" / "workflows" / "pr-compliance.yml"
REPO = "octo/whatever"          # never contacted for real: the fake answers
PR = 7
FILES_ROUTE = f"/api/v1/repos/{REPO}/pulls/{PR}/files"
TREE_PNG = "/api/v1/repos/octo/whatever/contents/docs/pr-diagrams/inherited.png"

if not (ROOT / ".forgejo").is_dir():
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


if not SCRIPT.is_file():
    # Red-proof shape: run this file against a forge/main checkout (`.forgejo/`
    # is there, the port is not) and it fails HERE, naming the missing script —
    # a SKIP would hide the whole leg list behind an exit 0.
    check("0 the ported script exists at .forgejo/scripts/pr_compliance.py", False,
          "est-mwm7b.16 has not landed: the forge has no diagram gate")
    print(f"pr_compliance_forge_mwm7b16: {count_pass} passed, {count_fail} failed")
    sys.exit(1)

spec = importlib.util.spec_from_file_location("pr_compliance_mwm7b16", str(SCRIPT))
pc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pc)


EXEMPT = ("pr-diagram: exempt — the gate moves to the forge. GitHub Actions is off "
          "on the mirror, so the check would otherwise run nowhere.")
PROBLEM = "## Problem\n\nThe gate no longer runs.\n"
PNG = "docs/pr-diagrams/pr-compliance.png"
ROW_PNG_ADDED = {"filename": PNG, "status": "added", "additions": 0, "deletions": 0}
# A modified PNG on this forge: the binary patch carries 0/0, so ToChangedFile
# answers `unchanged`, not `changed` (verdict 8 H1). Live binary rows are 0/0
# too — forge PR #2: `examples/diagrams/operator-atom.png added 0/0`.
ROW_UNCHANGED_PNG = {"filename": PNG, "status": "unchanged", "additions": 0, "deletions": 0}
# The two text spellings ADDED_OR_MODIFIED also keeps (est-mwm7b.21 FU-2): this
# forge's own text spelling `changed` and the API docs' `modified`.
ROW_PNG_CHANGED = {"filename": PNG, "status": "changed", "additions": 4, "deletions": 2}
ROW_PNG_MODIFIED = {"filename": PNG, "status": "modified", "additions": 4, "deletions": 2}
ROW_DELETED_PNG = {"filename": PNG, "status": "deleted"}
ROW_RENAMED_PNG = {"filename": PNG, "status": "renamed"}
ROW_OUTSIDE = {"filename": "docs/architecture/other.png", "status": "added"}
ROW_CODE = {"filename": "wf.py", "status": "changed"}


def dead_api():
    """An API base whose port nothing listens on: bind it, read the number,
    close it. Refusal is then deterministic, not a hope about well-known ports."""
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return f"http://127.0.0.1:{port}/api/v1"


class Forge:
    """The forge's file-list route, served from memory over loopback.

    `rows` is the PR's whole change list; `mode` picks the face:
      ok          serve pages (a short page ends the store, as the real one does)
      http500     answer every files request 500
      junk        answer 200 with a body that is not JSON
      gone        answer 404 (the PR is not here)
      unpaged     ignore `page` and answer the first slice every time
      basic_only  403 unless the request carries Basic auth
    `seen` records every path and `auths` every Authorization header, so a check
    can name exactly what the gate asked for and how it authenticated.
    """

    def __init__(self, rows, mode="ok"):
        self.rows = rows
        self.mode = mode
        self.seen = []
        self.auths = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):  # noqa: A002 - stdlib handler spelling
                pass

            def _send(self, code, body, ctype="application/json"):
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                u = urlparse(self.path)
                outer.seen.append(f"{u.path}?{u.query}" if u.query else u.path)
                outer.auths.append(self.headers.get("Authorization") or "")
                if u.path != FILES_ROUTE:
                    if u.path == TREE_PNG and outer.mode != "gone":
                        # This PNG IS in the tree — an inherited diagram. The
                        # route exists to be answered and ignored: only the diff
                        # may decide C1.
                        self._send(200, b'{"name":"inherited.png","type":"file"}')
                        return
                    self._send(404, b'{"message":"Not Found"}')
                    return
                if outer.mode == "gone":
                    self._send(404, b'{"message":"Not Found"}')   # no such PR here
                    return
                if outer.mode == "http500":
                    self._send(500, b'{"message":"boom"}')
                    return
                if outer.mode == "junk":
                    self._send(200, b"not json at all", ctype="text/plain")
                    return
                if outer.mode == "basic_only" and not (outer.auths[-1] or "").startswith("Basic "):
                    self._send(403, b'{"message":"only Basic works here"}')
                    return
                q = parse_qs(u.query)
                page = int(q.get("page", ["1"])[0])
                limit = int(q.get("limit", ["50"])[0])
                start = 0 if outer.mode == "unpaged" else (page - 1) * limit
                self._send(200, json.dumps(outer.rows[start:start + limit]).encode())

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.api = f"http://127.0.0.1:{self.srv.server_port}/api/v1"

    def stop(self):
        self.srv.shutdown()
        self.srv.server_close()

    @property
    def diff_requests(self):
        """the paths that were the diff route (the tree probe is not evidence of a read)."""
        return [p for p in self.seen if p.startswith(FILES_ROUTE)]

    @property
    def pages(self):
        return [int(parse_qs(urlparse(p).query).get("page", ["1"])[0])
                for p in self.seen if p.startswith(FILES_ROUTE)]


def run(body, rows, mode="ok", token="JOB-TOKEN", pr=PR, api=None):
    """Drive main() in-process against a fake forge. Returns
    (exit code, printed lines, forge, diff-route paths). `token=None` withholds
    the credential; `api` overrides the base (pass dead_api() for a refusal)."""
    forge = None if api is not None else Forge(rows, mode)
    had_body = "BODY" in os.environ
    prev_body = os.environ.get("BODY")
    prev_tok = os.environ.get("FORGE_TOKEN")
    pc._STATE["scheme"] = "token"
    buf = io.StringIO()
    try:
        os.environ["BODY"] = body
        os.environ.pop("FORGE_TOKEN", None)
        if token is not None:
            os.environ["FORGE_TOKEN"] = token
        with contextlib.redirect_stdout(buf):
            code = pc.main(["--api", api or forge.api, "--repo", REPO,
                            "--pr", str(pr), "--token", ""])
    finally:
        if forge:
            forge.stop()
        if had_body:
            os.environ["BODY"] = prev_body
        else:
            os.environ.pop("BODY", None)
        os.environ.pop("FORGE_TOKEN", None)
        if prev_tok is not None:
            os.environ["FORGE_TOKEN"] = prev_tok
    return code, buf.getvalue().splitlines(), forge, (forge.diff_requests if forge else [])


# ---- 1-2: C2 wins first, mechanically ---------------------------------------
code, lines, forge, seen = run(EXEMPT, [ROW_CODE])
check("1 an exempt PR passes, and the diff route was never requested",
      code == 0 and any(l == pc.OK_C2 for l in lines)
      and any("deciding rule C2" in l for l in lines) and seen == [], f"seen {seen}")
code, lines, forge, seen = run(EXEMPT, [ROW_PNG_ADDED, ROW_CODE])
check("2 the exemption outranks a diff that carries a PNG too",
      code == 0 and seen == [], f"seen {seen}")
code, lines, _, _ = run(EXEMPT, [ROW_PNG_ADDED], api=dead_api())
check("2b the exemption passes with the forge unreachable (C2 is decided before the network)",
      code == 0 and any(l == pc.OK_C2 for l in lines), lines)
code, lines, forge, seen = run("Some title line.\n\npr-diagram: exempt — the gate moves "
                               "to the forge. Actions are dark on the mirror.\n", [ROW_CODE])
check("2c the exemption is honoured on line 3 — grep is line-scoped, not first-line-scoped",
      code == 0 and any(l == pc.OK_C2 for l in lines)
      and any("deciding rule C2" in l for l in lines) and seen == [], f"seen {seen}")
code, lines, _, _ = run("intro line\rpr-diagram: exempt — the gate moves. Actions are dark.\n",
                        [ROW_CODE])
check("2d a token line-initial only after a lone CR does not exempt (grep splits on \\n alone)",
      code == 1 and any("deciding rule C1" in l for l in lines), lines)

# ---- 3-4: the exemption has teeth -------------------------------------------
code, lines, _, _ = run("Some prose first.\n\n  pr-diagram: exempt — what. why.\n", [ROW_CODE])
check("3 a wrapped (indented, not line-initial) token does not exempt",
      code == 1 and any("deciding rule C1" in l for l in lines), lines)
code, lines, _, _ = run("pr-diagram: exempt — only one claim here.", [ROW_CODE])
check("4 a one-claim token does not exempt (two dots owed)",
      code == 1 and any("deciding rule C1" in l for l in lines), lines)

# ---- 5-6: C1/C8 pass, C8 fail -----------------------------------------------
code, lines, forge, seen = run(PROBLEM, [ROW_CODE, ROW_PNG_ADDED])
check("5 a diff PNG plus a leading Problem header passes on C1/C8",
      code == 0 and any(pc.OK_C18 in l for l in lines) and any(PNG in l for l in lines)
      and seen == [f"{FILES_ROUTE}?page=1&limit=50"], f"seen {seen}")
code, lines, _, _ = run("## Summary\n\nNo problem section here.\n", [ROW_PNG_ADDED])
check("6 a diff PNG with no leading prose header is C8-red",
      code == 1 and pc.ERR_C8 in "\n".join(lines)
      and any("deciding rule C8" in l for l in lines), lines)
code, lines, forge, seen = run("Short intro line.\n\n## Why\n\nThe port restores an "
                               "enforcement the trunk flip deleted.\n", [ROW_PNG_ADDED])
check("6b the C8 header counts on line 3, not only line 1 (one request, then C1/C8)",
      code == 0 and any(pc.OK_C18 in l for l in lines)
      and seen == [f"{FILES_ROUTE}?page=1&limit=50"], f"seen {seen}, {lines}")
code, lines, _, _ = run("intro\r## Why\n\nThe port restores the gate.\n", [ROW_PNG_ADDED])
check("6c a `## Why` header behind a lone CR is not a line start: grep splits on \\n alone, so "
      "the same body is C8-red (est-mwm7b.21 FU-1 — the C8 half of F3's splitlines pin)",
      code == 1 and pc.ERR_C8 in "\n".join(lines)
      and any("deciding rule C8" in l for l in lines), lines)

# ---- 7: an inherited PNG is not this PR's diagram ---------------------------
code, lines, forge, seen = run(PROBLEM, [ROW_CODE])
check("7 a PNG inherited on main that is NOT in the diff is C1-red",
      code == 1 and pc.ERR_C1 in "\n".join(lines) and seen == [f"{FILES_ROUTE}?page=1&limit=50"],
      f"seen {seen}")
probe = Forge([ROW_CODE])
try:
    with urllib.request.urlopen(probe.api + TREE_PNG[len("/api/v1"):], timeout=15) as resp:
        tree_readable = resp.status == 200
finally:
    probe.stop()
check("7b that inherited PNG really is readable in the tree (the leg above would lie otherwise)",
      tree_readable)

# ---- 8-11: the AM set, exactly ----------------------------------------------
for label, row, want_code, rule in (
        ("8 a deleted PNG does not satisfy C1", ROW_DELETED_PNG, 1, "C1"),
        ("9 a renamed PNG does not satisfy C1", ROW_RENAMED_PNG, 1, "C1"),
        ("10 the 0/0 `unchanged` spelling this forge answers for a modified PNG does", ROW_UNCHANGED_PNG, 0, "C1/C8"),
        ("11 a PNG outside docs/pr-diagrams/ does not satisfy C1", ROW_OUTSIDE, 1, "C1"),
        ("11b a non-PNG inside docs/pr-diagrams/ does not satisfy C1",
         {"filename": "docs/pr-diagrams/notes.md", "status": "added"}, 1, "C1")):
    code, lines, _, _ = run(PROBLEM, [row])
    check(label, code == want_code and any(f"deciding rule {rule}" in l for l in lines), lines)
code, lines, _, _ = run("## Summary\n\nNo problem section here.\n", [ROW_UNCHANGED_PNG])
check("10b the modified-PNG row reaches the C8 predicate too: same `unchanged` row, no prose header, is C8-red",
      code == 1 and pc.ERR_C8 in "\n".join(lines)
      and any("deciding rule C8" in l for l in lines), lines)
for label, row in (("10c the text spelling `changed` on a PNG row reaches C1/C8", ROW_PNG_CHANGED),
                   ("10d the API-docs spelling `modified` on a PNG row reaches C1/C8", ROW_PNG_MODIFIED)):
    code, lines, _, _ = run(PROBLEM, [row])
    check(label + " (est-mwm7b.21 FU-2)", code == 0 and any(pc.OK_C18 in l for l in lines)
          and any(PNG in l for l in lines), lines)

# ---- 12: paging, with the PNG on page 2 -------------------------------------
page1 = [{"filename": f"src/f{i}.py", "status": "changed"} for i in range(pc.PAGE_LIMIT)]
code, lines, forge, seen = run(PROBLEM, page1 + [ROW_PNG_ADDED, ROW_CODE])
check("12 a full page 1 keeps paging and a PNG on page 2 decides C1/C8",
      code == 0 and any(pc.OK_C18 in l for l in lines)
      and [q.split("?")[1] for q in seen] == ["page=1&limit=50", "page=2&limit=50"],
      f"seen {seen}, {lines}")
check("12b paging stops at the short page (no third request)",
      forge is not None and forge.pages == [1, 2], f"pages {forge.pages if forge else None}")

# ---- 13-18: fail closed ------------------------------------------------------
code, lines, _, _ = run(PROBLEM, [ROW_CODE], mode="http500")
check("13 an HTTP 500 fails closed and names the status",
      code == 1 and any("FAIL-CLOSED" in l and "HTTP 500" in l for l in lines), lines)
code, lines, _, _ = run(PROBLEM, [ROW_CODE], mode="gone")
check("14 an HTTP 404 (no such PR) fails closed and names the status",
      code == 1 and any("FAIL-CLOSED" in l and "HTTP 404" in l for l in lines), lines)
code, lines, _, _ = run(PROBLEM, [ROW_CODE], api=dead_api())
check("15 a refused connection fails closed and names the refusal",
      code == 1 and any("FAIL-CLOSED" in l for l in lines)
      and any("ConnectionRefused" in l or "refused" in l.lower() for l in lines), lines)
code, lines, _, _ = run(PROBLEM, [ROW_CODE], mode="junk")
check("16 a body that is not JSON fails closed",
      code == 1 and any("FAIL-CLOSED" in l and "JSON" in l for l in lines), lines)
code, lines, _, _ = run(PROBLEM, [ROW_CODE], token=None)
check("17 no token fails closed rather than deciding from an empty diff",
      code == 1 and any("FAIL-CLOSED" in l and "token" in l for l in lines), lines)
code, lines, _, _ = run(PROBLEM, [ROW_PNG_ADDED], pr="not-a-number")
check("18 a PR number the event did not give fails closed",
      code == 1 and any("FAIL-CLOSED" in l for l in lines), lines)

# ---- 19: the auth-shape fallthrough ------------------------------------------
# `token` is what pr_tag_audit.py sends and what ci.yml's job already carries;
# `Basic` is what the git fetch in the same job uses. The gate tries the shapes
# in order and remembers the winner (ci_plan.py's _STATE), so a job token this
# build will only accept as Basic still decides instead of failing closed.
code, lines, forge, seen = run(PROBLEM, [ROW_PNG_ADDED], mode="basic_only")
check("19 a forge that 403s the token shape falls through to Basic and remembers it",
      code == 0 and pc._STATE["scheme"] == "basic"
      and len(forge.auths) == 2
      and forge.auths[0].startswith("token ") and forge.auths[1].startswith("Basic ")
      and any("deciding rule C1/C8" in l for l in lines),
      f"rc {code}, auths {forge.auths if forge else None}, {lines}")
pc._STATE["scheme"] = "token"

# ---- 20: the spec cannot drift ----------------------------------------------
if GH_WORKFLOW.is_file():
    gh = GH_WORKFLOW.read_text(encoding="utf-8")
    pats = re.findall(r"grep -q(i?)E '([^']+)'", gh)
    c2_pat = next((p for _fl, p in pats if p.startswith("^pr-diagram")), None)
    c8_pat, c8_ci = next(((p, fl) for fl, p in pats if "Problem" in p), (None, None))
    to_py = lambda p: p.replace("[[:space:]]", "\\s")  # noqa: E731
    check("20a the C2 regex is the workflow's, verbatim under [[:space:]] -> \\s",
          c2_pat is not None and pc.C2_RE.pattern == to_py(c2_pat),
          f"workflow {c2_pat!r} vs script {pc.C2_RE.pattern!r}")
    check("20b the C8 regex is the workflow's, verbatim, and case-insensitive like grep -i",
          c8_pat is not None and pc.C8_RE.pattern == to_py(c8_pat)
          and bool(pc.C8_RE.flags & re.IGNORECASE) == (c8_ci == "i"),
          f"workflow {c8_pat!r} vs script {pc.C8_RE.pattern!r}")
    check("20c both error strings appear byte-identically in the workflow",
          pc.ERR_C8 in gh and pc.ERR_C1 in gh)
else:
    print("SKIP 20 .github/workflows absent (the publish tree ships neither forge lane)")

# ---- 21: the workflow that runs it ------------------------------------------
wf = WORKFLOW.read_text(encoding="utf-8") if WORKFLOW.is_file() else ""
if not wf:
    check("21 the workflow exists at .forgejo/workflows/pr-compliance.yml", False,
          "est-mwm7b.16 item 2 has not landed: nothing runs the gate")
    types, tl = None, []
else:
    types = re.search(r"types:\s*\[([^\]]+)\]", wf)
    tl = sorted(t.strip() for t in types.group(1).split(",")) if types else []
check("21a the check runs on every body- or diff-changing PR event",
      tl == sorted(["opened", "reopened", "synchronize", "edited", "ready_for_review"]), f"{tl}")
check("21b no hosted action, and the estate runner only",
      re.search(r"^\s*-?\s*uses:", wf, re.M) is None
      and set(re.findall(r"runs-on: (\S+)", wf)) == {"hwci"})
check("21c the job is bounded to 5 minutes", re.search(r"timeout-minutes: 5$", wf, re.M) is not None)
check("21d BODY comes from the event and FORGE_TOKEN from the job token",
      re.search(r"BODY: \$\{\{\s*github\.event\.pull_request\.body\s*\}\}", wf) is not None
      and re.search(r"^\s+FORGE_TOKEN: \$\{\{ github\.token \}\}$", wf, re.M) is not None)
check("21e it checks out the exact sha the way ci.yml's preflight does",
      'fetch -q --depth=1 origin "$GITHUB_SHA"' in wf
      and 'test "$(git rev-parse HEAD)" = "$GITHUB_SHA"' in wf)
check("21f the decision step runs the ported script", ".forgejo/scripts/pr_compliance.py" in wf)
check("21g no secret is named (the job token reads the diff)", bool(wf) and "secrets." not in wf)
check("21h title-only edited events skip checkout/decision (est-x9utz)",
      "Skip unchanged decision inputs (title-only edit)" in wf
      and "if: github.event.action == 'edited'" in wf
      and wf.count("if: steps.gate.outputs.skip != 'true'") == 2
      and "same_body_and_base" in wf)

# ---- 22: decide() as a table, no I/O ----------------------------------------
TABLE = [
    (EXEMPT, [], (True, "C2")),
    (EXEMPT, [PNG], (True, "C2")),
    ("no token here", [], (False, "C1")),
    ("no token here", [PNG], (False, "C8")),
    (PROBLEM, [PNG], (True, "C1/C8")),
    (PROBLEM, [], (False, "C1")),
    ("**Why this matters**", [PNG], (True, "C1/C8")),
    ("**context** for the change\n\nlowercase, because grep ran with -i", [PNG], (True, "C1/C8")),
    ("### Story: the lane goes red", [PNG], (True, "C1/C8")),
    ("## Problems\n\nthe keyword is a prefix, and the pattern allows it", [PNG], (True, "C1/C8")),
    ("## Motivation\n\nno keyword at all", [PNG], (False, "C8")),
    ("Problem: not a heading\n\nno marker before the word", [PNG], (False, "C8")),
    ("#### Four hashes\n\nProblem", [PNG], (False, "C8")),
]
bad = [(b[:24], p, want, pc.decide(b, p)[:2]) for b, p, want in TABLE
       if pc.decide(b, p)[:2] != want]
check("22 decide() answers the whole table", not bad, f"mismatched: {bad}")

# ---- 23: the CLI as the step invokes it -------------------------------------
fj = Forge([ROW_PNG_ADDED])
cli_env = {k: v for k, v in os.environ.items() if k != "FORGE_TOKEN"}
cli_env["BODY"] = PROBLEM
p = subprocess.run([sys.executable, str(SCRIPT), "--api", fj.api, "--repo", REPO,
                    "--pr", str(PR), "--token", "JOB-TOKEN"],
                   capture_output=True, text=True, env=cli_env, timeout=60, cwd=str(ROOT))
fj.stop()
check("23 the CLI exits 0 on a diff PNG and prints the deciding rule",
      p.returncode == 0 and "deciding rule C1/C8" in p.stdout, f"rc {p.returncode}\n{p.stdout}{p.stderr}")

# ---- 24: a forge that ignores `page` ----------------------------------------
code, lines, forge, seen = run(PROBLEM, page1 + [ROW_CODE] * 10, mode="unpaged")
check("24 a forge that ignores the page parameter stops at the repeat, not at the cap",
      code == 1 and any("deciding rule C1" in l for l in lines) and len(seen) == 2, f"seen {seen}")

print(f"pr_compliance_forge_mwm7b16: {count_pass} passed, {count_fail} failed")
sys.exit(0 if ok else 1)
