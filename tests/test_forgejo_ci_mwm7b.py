#!/usr/bin/env python3
"""Forgejo CI lane contract (est-mwm7b): .forgejo/workflows/ci.yml mirrors the
GitHub gates on the estate runner without any hosted action.

Pinned, in the order the checks run: no job container; ledgers travel through
the forge's generic package registry and no step names an absolute host path;
the shard matrix is exactly range(SHARDS) and the lane names agree; the publish,
fetch and merge loops each cover every lane; every job that runs tests asserts
the image's baked pin AND compares the two values it read (a step that reads
both and asserts nothing is not a check); `gates` carries `if: always()`,
demands plugin-contract by name, drops its own ledgers on green, and sweeps the
store with a helper that pages until an empty page; every once-per-run leg is
pinned by its own step name; no `uses:` anywhere under .forgejo/workflows; the
workflows name only narrow secrets — dotted OR bracket form, in every file — and
the image push holds its registry token only in the step that uses it; the
publish tree never ships .forgejo/.

Stdlib only; prints PASS/FAIL lines, exit 0 = green. In the publish tree
`.forgejo/` is absent (make_public.py excludes it), so the file prints a SKIP
line and exits 0 there instead of crashing on the missing workflows (est-mwm7b.1
F1; c1134fe7 had this guard, the 3ddb3b1e rewrite dropped it).
"""
import contextlib
import io
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WF_DIR = ROOT / ".forgejo" / "workflows"
CI = WF_DIR / "ci.yml"
IMG = WF_DIR / "ci-image.yml"
GH = ROOT / ".github" / "workflows" / "ci.yml"
fails = []


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + (f" — {detail}" if detail and not ok else ""))
    if not ok:
        fails.append(name)


if not (CI.exists() and IMG.exists()):
    print("SKIP .forgejo/workflows/ absent (the publish tree ships tests/ without the forge lane)")
    sys.exit(0)

ci = CI.read_text(encoding="utf-8")
img = IMG.read_text(encoding="utf-8")
gh = GH.read_text(encoding="utf-8")


def steps(text):
    """[(step name, step body)] — one entry per step, keyed on the `- name:` line
    at 6 spaces (the uniform indentation both files use) up to the next step or
    the first line that leaves the step list. A quoted step name is unpicked, so
    a check can name it the way the file writes it."""
    out, name, body = [], None, []

    def flush():
        out.append((name, "\n".join(body)))

    for line in text.split("\n"):
        m = re.match(r"^      - name: (.*)$", line)
        if m:
            if name is not None:
                flush()
            name, body = m.group(1).strip().strip("'\""), [line]
        elif name is not None:
            if re.match(r"^(?:  |    )\S", line):
                flush()
                name, body = None, []
            else:
                body.append(line)
    if name is not None:
        flush()
    return out


def step_bodies(text, want):
    return [b for n, b in steps(text) if n == want]


def one_step(text, want):
    """the body of the step named `want`, or '' — the singular shape, so a check
    that means ONE step says so and a duplicated step cannot pass it."""
    bodies = step_bodies(text, want)
    return bodies[0] if len(bodies) == 1 else ""


def run_text(body):
    """the shell of one step: the lines under its `run:` block."""
    out, inside = [], False
    for line in body.split("\n"):
        if re.match(r"^ {8}run:", line):
            inside = True
            continue
        if not inside:
            continue
        if line.strip() and not line.startswith(" " * 10):
            inside = False
            continue
        out.append(line)
    return "\n".join(out)


def job_keys(text, job_id):
    """the mapping keys a job carries itself (4-space lines). A step's `if:` sits
    deeper, so it cannot answer a job-level pin."""
    lines = text.split("\n")
    if f"  {job_id}:" not in lines:
        return []
    own = []
    for line in lines[lines.index(f"  {job_id}:") + 1:]:
        if re.match(r"^  \S", line):
            break
        if re.match(r"^    \S", line):
            own.append(line.strip())
    return own


def flat(text):
    """the file as one stream of prose: comment markers folded away and every run
    of whitespace collapsed, so a phrase pinned in header comment does not depend
    on where the wrapper broke the line."""
    return re.sub(r"\s+", " ", re.sub(r"(?m)^\s*#\s?", "", text))


# Host mode: the estate ops dispatcher runs each job as one Nomad alloc of
# the digest-pinned hw-ci image, so no job here names a container; the baked
# pin assertion below is what ties the run to the right image.
check("no job container (jobs run in the dispatched image)", re.search(r"^\s+container:", ci, re.M) is None)
check("no host bind for ledgers (jobs can land on different hosts)", "/runs" not in ci)

ABS_PATH = re.compile(r"(?<![\w:/])/(?:[A-Za-z0-9._-]+/)*[A-Za-z0-9._-]+")
ALLOWED_ABS = {"/dev/null"}


def written_paths(text):
    """Every absolute path a step's shell names, with `${{ … }}` expressions and
    `$(…)` substitutions folded out (they are expansions, not paths this file
    chooses). est-mwm7b.1 F2(a): a lane's ledger reaches the merge job through
    the forge registry, so the only absolute path a step may name is /dev/null.
    Banning the literal `/runs` alone let a move to `/srv/ci-ledgers` pass — this
    reddens on whatever the host directory is called next."""
    found = set()
    for _name, body in steps(text):
        shell = re.sub(r"\$\([^)]*\)", "CMD", re.sub(r"\$\{[^}]*\}", "", run_text(body)))
        found |= {m.group(0) for m in ABS_PATH.finditer(shell)}
    return found


for path, text in ((CI, ci), (IMG, img)):
    extra = written_paths(text) - ALLOWED_ABS
    check(f"{path.name}: ledgers travel through the registry, never a host path",
          not extra, f"host paths {sorted(extra)}")

shards = int(re.search(r'^\s+SHARDS: "(\d+)"$', ci, re.M).group(1))
matrix = re.search(r"shard: \[([0-9, ]+)\]", ci).group(1)
check("matrix is exactly range(SHARDS)", [int(x) for x in matrix.split(",")] == list(range(shards)),
      matrix)
check("lane name carries SHARDS", f"/{shards})" in ci)
check("shard runs suite.py --shard I/SHARDS",
      'scripts/suite.py . "ci-out-shard-${{ matrix.shard }}" --shard ${{ matrix.shard }}/$SHARDS' in ci)
# est-mwm7b.6: every lane must report REALIZED resources (user/sys CPU, peak RSS),
# or the fan-out sizing stays a guess. The wrap keeps the suite command byte-exact.
check("the suite leg is wrapped by the lane resource meter",
      re.search(r"run: python3 \.forgejo/scripts/lane-time\.py --record "
                r"\"ci-out-shard-\$\{\{ matrix\.shard \}\}\" -- python3 scripts/suite\.py \.",
                ci) is not None)
_lw = (ROOT / ".forgejo" / "scripts" / "lane-time.py").read_text(encoding="utf-8")
check("lane-time prints the metric line and propagates the child exit code",
      "lane-resources:" in _lw and "waitstatus_to_exitcode" in _lw and "os.wait4" in _lw)
PUBLISH = "Publish the shard ledger (pass or fail)"
check("every lane publishes its ledger, pass or fail, and gates fetches each",
      ci.count("api/packages/${GITHUB_REPOSITORY%%/*}/generic/$LEDGERS/$GITHUB_RUN_ID") == 2
      and one_step(ci, PUBLISH) != "")
check("a lane publishes even when its suite died",
      re.search(r"^ {8}if: always\(\)$", one_step(ci, PUBLISH), re.M) is not None)
FETCH = "Fetch every shard ledger"
MERGE = "Merge shard ledgers (full-contract fan-in)"
LOOP = "seq 0 $((SHARDS - 1))"
check("gates fetches every lane's ledger", LOOP in run_text(one_step(ci, FETCH)))
check("gates merges every lane (the merge loop, not just the fetch loop)",
      LOOP in run_text(one_step(ci, MERGE)) and "--merge $dirs" in run_text(one_step(ci, MERGE)))
check("gates needs every leg and demands preflight and plugin-contract",
      "needs: [preflight, gates-shard, plugin-contract]" in ci
      and 'needs.plugin-contract.result }}" = "success"' in ci
      and 'needs.preflight.result }}" = "success"' in ci)
DEMAND = "Demand the plugin-contract leg"
# est-mwm7b.8 skips the demand on a lanes-skipped pass (no plugin-contract result
# exists then); #973's claim still holds on every pass that ran the fan-out: the
# demand runs even when a lane is red, so the fan-in names the leg that failed.
check("gates demands the plugin-contract leg even when a lane is red (lanes-ran passes)",
      re.search(r"^ {8}if: always\(\) && needs\.preflight\.outputs\.skip_lanes != 'true'$",
                one_step(ci, DEMAND), re.M) is not None)
check("gates runs even when a lane is red", "if: always()" in job_keys(ci, "gates"))
DROP = "Drop this run's ledgers (green only)"
check("a green run drops its own ledgers",
      re.search(r"^ {8}if: success\(\)$", one_step(ci, DROP), re.M) is not None
      and "-X DELETE" in run_text(one_step(ci, DROP))
      and "$GITHUB_RUN_ID" in run_text(one_step(ci, DROP)))
check("the required check is still named gates", re.search(r"^  gates:\n    name: gates$", ci, re.M) is not None)

# Each once-per-run leg is pinned by its own step name: removing one must redden
# a check that names it, not survive as collateral damage from a neighbour's cut.
for leg in ("Validate plugin against pinned hermes",
            "Desktop half parses (ESM)",
            "Scrub audit (moved from plugin-contract)",
            "Release ZIP provenance (a doomed tree dies here for 1 alloc)",
            "PR-tag doc audit (CONTRIBUTING: stale open-PR tags block)"):
    check(f"leg pinned by name: {leg}", bool(step_bodies(ci, leg)))

pin_expr = r"sed -n 's/^  HERMES_PIN: \([0-9a-f]\{40\}\).*/\1/p' .github/workflows/ci.yml"
PIN_STEP = "Image pin equals the CI pin"
pin_steps = step_bodies(ci, PIN_STEP)
check("every job that runs tests asserts the image's baked pin, and compares it",
      len(pin_steps) == 3
      and all(pin_expr in b and "/etc/hwci-hermes-pin" in b
              and re.search(r'test [^\n]*=\s*"\$PIN"', b) for b in pin_steps))
check("image build reads the same pin", pin_expr in img)
m = re.search(r"^  HERMES_PIN: ([0-9a-f]{40})", gh, re.M)
check("the GitHub ci.yml still writes HERMES_PIN where the expression reads it", m is not None)

# The claim the headers make. `gates` runs no tests and does not assert the
# baked pin, which is correct — so the headers may not say "every job".
PIN_CLAIM = "every job that runs tests asserts the image's baked pin"
for path, text in ((CI, ci), (IMG, img)):
    words = flat(text).lower()
    check(f"{path.name}: header says '{PIN_CLAIM}'",
          PIN_CLAIM in words and "every job asserts" not in words and "every ci job asserts" not in words)

# est-mwm7b.8: cancellation is inert on this build, so the fan-out must not
# be paid for trees that are superseded, already green, or prose-only. A
# preflight job runs the doomed-tree legs and the verdict, and the matrix is
# needs-gated behind it: a `skip_lanes=true` run dispatches 2 allocs, and a
# preflight red dispatches 1 (the gates fan-in is always() and demands it).
check("docs-only pushes are filtered at the trigger",
      "paths-ignore: ['*.md', '**/*.md', 'docs/**']" in ci)
check("preflight is the first job", ci.index("  preflight:\n") < ci.index("  gates-shard:\n"))
check("the doomed-tree legs run in preflight, before the fan-out",
      ci.index("Release ZIP provenance") < ci.index("  gates-shard:\n")
      and ci.index("make_public.py") < ci.index("  gates-shard:\n")
      and ci.index("pr_tag_audit.py") < ci.index("  gates-shard:\n"))
check("matrix and plugin-contract are job-gated on the preflight verdict",
      ci.count("\n    needs: preflight\n    if: needs.preflight.outputs.skip_lanes != 'true'\n") == 2)
check("gates only merges ledgers when the fan-out ran",
      all(re.search(r"^ {8}if: needs\.preflight\.outputs\.skip_lanes != 'true'$", one_step(ci, s), re.M)
          for s in (FETCH, MERGE)))

for path in sorted(WF_DIR.glob("*.yml")):
    text = path.read_text(encoding="utf-8")
    check(f"{path.name}: no hosted actions", re.search(r"^\s*-?\s*uses:", text, re.M) is None)
    # CI jobs run on `hwci` (one Nomad alloc per job, no docker socket); only
    # the image build needs the host daemon, on `hwci-build`.
    want = {"hwci-build"} if path == IMG else {"hwci"}
    check(f"{path.name}: runs on {sorted(want)} only",
          set(re.findall(r"runs-on: (\S+)", text)) == want)

import datetime as _dt  # noqa: E402
sys.path.insert(0, str(ROOT / ".forgejo" / "scripts"))
import ledger_sweep  # noqa: E402
import ci_plan  # noqa: E402
_now = _dt.datetime(2026, 12, 9, tzinfo=_dt.timezone.utc)
_rows = [{"name": "hw-ci-ledgers", "version": "800", "created_at": "2026-12-07T00:00:00Z"},
         {"name": "hw-ci-ledgers", "version": "801", "created_at": "2026-12-08T12:00:00Z"},
         {"name": "other", "version": "1", "created_at": "2026-01-01T00:00:00Z"}]
check("ledger sweep picks only this package's day-old versions",
      ledger_sweep.stale(_rows, "hw-ci-ledgers", _now) == ["800"] and ledger_sweep.stale(None, "x", _now) == [])


def fake_store(pages, sink=None):
    """the forge's package list, answered from memory: page numbers map to rows,
    and any page the dict does not name is the empty page that ends the store."""
    def fetch(page):
        if sink is not None:
            sink.append(page)
        return pages.get(page, [])
    return fetch


def fake_unpaged(rows, sink):
    """a forge that ignores the `page` parameter: every page answers `rows`."""
    def fetch(page):
        sink.append(page)
        return rows
    return fetch


_page2 = [{"name": "hw-ci-ledgers", "version": "790", "created_at": "2026-12-01T00:00:00Z"},
          {"name": "hw-ci-ledgers", "version": "800", "created_at": "2026-12-07T00:00:00Z"}]
_calls = []


def cli_sweep():
    """the CLI end to end against a loopback fake forge serving ONLY the
    package routes Forgejo serves: GET /api/v1/packages/{owner} (ListPackages:
    page, limit, type, q — q a substring match, as the forge's is), and every
    other path 404s, because the forge has no list route at /{type}/{name}
    (B1: the /generic/{name} URL the first cut paged is answered the way a
    real forge answers it, so a sweep on a dead route cannot pass here)."""
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from urllib.parse import parse_qs, urlparse

    class Forge(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def do_GET(self):
            u = urlparse(self.path)
            if u.path != "/api/v1/packages/org":
                self.send_response(404)
                self.end_headers()
                self.wfile.write(b'{"message":"Not Found"}')
                return
            q = parse_qs(u.query)
            name = q.get("q", [""])[0]
            page = int(q.get("page", ["1"])[0])
            limit = int(q.get("limit", ["50"])[0])
            rows = [r for r in _rows + _page2 if name in r["name"]]
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(rows[(page - 1) * limit: page * limit]).encode())

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Forge)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    buf = io.StringIO()
    try:
        rc = ledger_sweep.main(["--api", f"http://127.0.0.1:{srv.server_port}/api/v1/packages/org",
                                "--name", "hw-ci-ledgers"], now=_now, out=buf)
    finally:
        srv.shutdown()
        srv.server_close()
    return rc == 0 and buf.getvalue().split() == ["800", "790"]


def page_request():
    """_fetch_page's request, captured on the wire (no forge involved): it
    must name the ListPackages route, the page number and the token; a 404 —
    which is what the forge answers at /{type}/{name} — must reach the caller
    and print one stderr line naming the URL; and a not-JSON body must raise.
    The fake answers exactly the routes Forgejo serves under
    /packages/{owner} (GET /, the list) and 404s everything else."""
    import urllib.error
    import urllib.request as ur
    from email.message import Message
    from urllib.parse import urlparse
    real = ur.urlopen
    seen = []
    wire_err = io.StringIO()

    class _Resp:
        def __init__(self, body):
            self._body = body

        def read(self):
            return self._body

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def fake_open(url, data=None, timeout=None, **kw):
        seen.append(url)
        if urlparse(url.full_url).path != "/api/v1/packages/org":
            raise urllib.error.HTTPError(url.full_url, 404, "Not Found", Message(), None)
        return _Resp(json.dumps(_page2).encode() if len(seen) == 1 else b"not json")

    try:
        ur.urlopen = fake_open
        ok = False
        try:
            with contextlib.redirect_stderr(wire_err):
                ok = ledger_sweep._fetch_page("http://forge.invalid/api/v1/packages/org",
                                              "hw-ci-ledgers", 3, "TOK") == _page2
        except urllib.error.HTTPError:
            pass
        broken_raises = False
        try:
            with contextlib.redirect_stderr(wire_err):
                ledger_sweep._fetch_page("http://forge.invalid/api/v1/packages/org", "hw-ci-ledgers", 1, "TOK")
        except ValueError:
            broken_raises = True
        except urllib.error.HTTPError:
            pass
    finally:
        ur.urlopen = real
    req = seen[0]
    return (ok and broken_raises
            and req.full_url.startswith("http://forge.invalid/api/v1/packages/org?")
            and "type=generic" in req.full_url and "q=hw-ci-ledgers" in req.full_url
            and "page=3" in req.full_url
            and req.get_header("Authorization") == "token TOK"
            and "http://forge.invalid/api/v1/packages/org" in wire_err.getvalue())


SWEEP_LEGS = [
    ("the sweep pages until an empty page, and reports a version once",
     lambda: (lambda sink: ledger_sweep.stale_versions(fake_store({1: _rows, 2: _page2}, sink),
                                                       "hw-ci-ledgers", _now) == ["800", "790"]
              and sink == [1, 2, 3])([])),
    ("the sweep stops at the first empty page, without asking for another",
     lambda: (lambda sink: ledger_sweep.stale_versions(fake_store({}, sink), "hw-ci-ledgers", _now) == []
              and sink == [1])([])),
    ("the sweep is bounded, and reports a repeated version once, when the forge "
     "ignores the page parameter",
     lambda: (ledger_sweep.stale_versions(fake_unpaged(_rows, _calls), "hw-ci-ledgers",
                                          _now, max_pages=3) == ["800"] and _calls == [1, 2, 3])),
    ("the sweep's page fetch names the ListPackages URL, the page number and the forge token",
     page_request),
    ("the sweep's CLI pages the ListPackages route end to end and prints one stale version per line", cli_sweep),
]
if hasattr(ledger_sweep, "stale_versions") and hasattr(ledger_sweep, "main"):
    for _name, _leg in SWEEP_LEGS:
        check(_name, bool(_leg()))
else:
    for _name, _leg in SWEEP_LEGS:
        check(_name, False, "ledger_sweep.py reads one page: no paged reader, no CLI entry point")
check("gates sweeps with the forge-only helper and lets it page the list",
      "python3 .forgejo/scripts/ledger_sweep.py --api" in ci
      and '--token "$FJ"' in ci and "pkgs.json" not in ci)

_SHA = "a" * 40
_skip, _why = ci_plan.decide("pull_request", _SHA, pr_files=["README.md"])
check("ci_plan skips a docs-only PR", _skip and "docs-only" in _why)
_skip, _why = ci_plan.decide("pull_request", _SHA, pr_files=["wf.py"], pr_head="b" * 40)
check("ci_plan skips a superseded PR head even for code", _skip and "superseded" in _why)
_skip, _why = ci_plan.decide("pull_request", _SHA, pr_files=["wf.py"], pr_head=_SHA)
check("ci_plan fans out for a live code PR", not _skip)
_skip, _why = ci_plan.decide("push", _SHA, combined="success")
check("ci_plan skips a re-pushed already-green SHA", _skip and "duplicate" in _why)
_skip, _why = ci_plan.decide("push", _SHA, branch_tip="c" * 40)
check("ci_plan skips a push the branch moved past", _skip and "superseded" in _why)
_skip, _why = ci_plan.decide("push", _SHA)
check("ci_plan fails open (no probes is not a reason to skip)", not _skip)
_skip, _why = ci_plan.decide("workflow_dispatch", _SHA, push_files=[])
check("ci_plan never skips a hand dispatch", not _skip)

import os as _os

_os.environ["GITHUB_EVENT_PATH"] = "/nonexistent/payload.json"
check("ci_plan.event_files answers None without a payload (fail-open)",
      ci_plan.event_files(_SHA) is None)
import json as _json
import tempfile as _tf
_pl = _tf.NamedTemporaryFile("w", suffix=".json", delete=False)
_json.dump({"pull_request": {"base": {"sha": _SHA}, "number": 9}}, _pl)
_pl.close()
_os.environ["GITHUB_EVENT_PATH"] = _pl.name
check("ci_plan.event_files refuses to classify when base equals the tested sha",
      ci_plan.event_files(_SHA) is None)
_run_orig = ci_plan.subprocess.run
_calls2 = []


def _fake_run(cmd, **kw):
    _calls2.append(list(cmd))

    class _R:
        returncode = 0
        stdout = "wf.py\n"
    return _R()


ci_plan.subprocess.run = _fake_run
_files = ci_plan.event_files("b" * 40)
Path(_pl.name).unlink()
_os.environ.pop("GITHUB_EVENT_PATH")
check("ci_plan.event_files fetches the base tip and names the diff files",
      _files == ["wf.py"] and _calls2[0][:4] == ["git", "fetch", "-q", "--depth=1"]
      and _calls2[1][:3] == ["git", "diff", "--name-only"])


def _fake_ls(cmd, **kw):
    assert any(str(c).startswith("http.extraHeader=Authorization: Basic ") for c in cmd), cmd

    class _R:
        returncode = 0
        stdout = "d" * 40 + "\trefs/pull/9/head\n"
    return _R()


ci_plan.subprocess.run = _fake_ls
check("ci_plan.ls_remote_sha reads the tip out of the ref line",
      ci_plan.ls_remote_sha("http://h", "o/r", "t", "refs/pull/9/head") == "d" * 40)


def _ls_boom(cmd, **kw):
    raise OSError("no auth")


ci_plan.subprocess.run = _ls_boom
check("ci_plan.ls_remote_sha fails open",
      ci_plan.ls_remote_sha("http://h", "o/r", "t", "refs/pull/9/head") is None)
ci_plan.subprocess.run = _run_orig

# The HTTP layer must never red a run: a tuple/list concat once crashed exactly
# this path in a live preflight. Every probe failure means "cannot prove the
# tree doomed", which is fan-out, never a red job.
def _boom(api, repo, path, token, scheme):
    raise OSError("net down")


ci_plan._fetch = _boom
check("ci_plan.get_json returns None instead of raising when the forge is unreachable",
      ci_plan.get_json("http://x", "r", "/pulls/1", "t") is None)

_calls = []


def _flaky(api, repo, path, token, scheme):
    _calls.append(scheme)
    if scheme != "basic":
        raise OSError("404-ish")
    return {"ok": True}


ci_plan._fetch = _flaky
ci_plan._STATE["scheme"] = "token"
check("ci_plan.get_json falls through to a working auth shape and remembers it",
      ci_plan.get_json("http://x", "r", "/pulls/1", "t") == {"ok": True}
      and ci_plan._STATE["scheme"] == "basic" and _calls == ["token", "basic"])

import tempfile
_out = tempfile.NamedTemporaryFile("w+", suffix=".txt", delete=False)
_out.close()
_rc = ci_plan.main(["ci_plan", "--event", "pull_request", "--sha", _SHA,
                    "--api", "http://127.0.0.1:9", "--repo", "o/x",
                    "--token", "t", "--pr", "1", "--output", _out.name])
_verdict = Path(_out.name).read_text(encoding="utf-8")
Path(_out.name).unlink()
check("ci_plan.main exits 0 with fan-out against an unreachable API (fail-open)",
      _rc == 0 and "skip_lanes=false" in _verdict)

# Every step of a job can read whatever that job holds (host mode: one uid, one
# container, steps in sequence), so the forge workflows name only narrow
# secrets: FJ_PACKAGES_TOKEN is user hwci-publish, write:package and nothing
# else. A site-admin token here is readable by every test the suite runs, and
# so is any GitHub token: the PR-tag audit reads the forge's own PRs with the
# job token instead. est-mwm7b.3 F4: both spellings count, and every file in
# the directory — the `uses:` rule above already globs, and a secrets rule that
# read two named files missed a third one naming a site-admin token.
ALLOWED_SECRETS = {"FJ_PACKAGES_TOKEN"}
SECRET_NAME = re.compile(r"secrets\s*(?:\.\s*|\[\s*['\"])([A-Za-z0-9_]+)")
for path in sorted(WF_DIR.glob("*.yml")):
    named = set(SECRET_NAME.findall(path.read_text(encoding="utf-8")))
    check(f"{path.name}: only narrow secrets ({sorted(ALLOWED_SECRETS)})", named <= ALLOWED_SECRETS,
          f"names {sorted(named - ALLOWED_SECRETS)}")
check("the PR-tag audit reads this forge's PRs with the job token, not a GitHub token",
      re.search(r'^\s+FORGE_TOKEN: \$\{\{ github\.token \}\}$', ci, re.M) is not None
      and 'pr_tag_audit.py --repo "$GITHUB_REPOSITORY" --forge "$GITHUB_SERVER_URL"' in ci
      and "GH_TOKEN" not in ci and "GH_READ_TOKEN" not in ci)
check("the image push logs in as the token's own user",
      re.search(r"^\s+REGISTRY_USER: hwci-publish$", img, re.M) is not None and "forge_api_bot" not in img + ci)
_push = one_step(img, "Build and push")
# B2 (est-mwm7b.3 F5): the old exclusion pinned `^ {4}REGISTRY_TOKEN:`, but the
# job's env keys sit at 6 spaces, so it could never fire. The file must hold
# exactly one REGISTRY_TOKEN key, and it must sit in the push step's env.
check("the image push holds its registry token only in the step that uses it",
      re.search(r"^ {8}env:$", _push, re.M) is not None
      and re.search(r"^ {10}REGISTRY_TOKEN: \$\{\{ secrets\.FJ_PACKAGES_TOKEN \}\}$", _push, re.M) is not None
      and len(re.findall(r"^ *REGISTRY_TOKEN:", img, re.M)) == 1)

sys.path.insert(0, str(ROOT / "scripts"))
import make_public  # noqa: E402
check("publish tree excludes .forgejo/",
      make_public.excluded(".forgejo/workflows/ci.yml") and make_public.excluded(".forgejo/image/Dockerfile"))

print(f"FAILS: {', '.join(fails) if fails else 'none'}")
sys.exit(1 if fails else 0)
