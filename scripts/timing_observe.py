#!/usr/bin/env python3
"""Timing-manifest generator, OBSERVE mode (NEXTGEN-CI.md (c) manifest split,
S3a + S3 addendum; (e) P1; forge repoint est-mwm7b.5).

Source law (est-mwm7b): the trunk's CI is the FORGE lane, so the forge is the
DEFAULT measurement source and GitHub log parsing is the FALLBACK, kept for
the mirror lane and for histories that predate the cutover.

Forge mode (default; needs --forge URL or a non-github git remote, plus the
FORGE_TOKEN env — the same seam pr_tag_audit.py --forge uses):
  * --source ledger (the default): reads the run's shard ledgers from the
    forge's own generic package registry (`hw-ci-ledgers/<run id>/shard-<i>.tgz`,
    the same artifacts `gates` fuses). Every row carries the case's measured
    wall seconds (`s`) — the exact quantity the join banner sums for lane
    case-time/skew, so the plan and the drift metric speak one unit. A green
    pass DELETES its version and `ledger_sweep` drops versions older than a
    day, so the default run selection is the NEWEST surviving version: the
    generator measures the run that still has its ledgers, never a phantom.
  * --source log: per-lane task logs via GET /api/v1/repos/{repo}/actions/
    jobs/{job id}/logs. Completion lines `NAME: rc` are timestamped exactly
    like the GitHub lane's, so wall = completion-delta within the lane and the
    first case of a lane absorbs suite startup, anchored at the lane's
    `suite: shard I/N` header line. This answers even for a green run whose
    ledger was deleted (the log store has no retention policy), and requires
    --run-id (the run's ledgers being gone is WHY you are here).
  Validation both ways: the `gates` job's `TOTAL n FAIL m (merged)` marker
  (TIERS precedent: 339/339; run ids and counts are printed for the PR body).
  A case that FAILED the measured run keeps its committed weight by default
  (--keep-red): a flaky fail's seconds are not a trustworthy weight, and
  under-charging a fat case is exactly the skew this manifest exists to kill.
  --allow-red replaces the kept row with the measured (failed) seconds.

GitHub fallback (the pre-cutover shape, unchanged): parses this repo's own CI
log (`gh run view --log`) — the suite's printed per-case completion lines
`NAME: rc`, one per case, timestamped per shard lane (`gates-shard (I/8)` job
prefix) — and writes tests/timing.json rows of EXACTLY {case, wall_s,
timeout_s}. wall = completion-delta within the lane; the first case of a lane
absorbs suite startup, anchored at the lane's `suite: shard I/N` header line.
timeout = ceil(wall * 3) (TIERS law). --log FILE also lands here.

Generator law (S3 addendum — kills timeout self-inflation): the generator may
only DECREASE a weight; raising an existing case's wall_s requires
--cite-run <id>, naming a run whose uploaded ledger shows the new p95.
Uncited raises are clamped to the committed value and reported; the citation
belongs in the commit message, not the row (rows carry three keys and nothing
else — the hunk rule of (c)). New cases may be added at measured weight;
dropped cases are reported (deletion law: burn token in the PR body).

Observe mode: no repacking, no suite changes — this file only writes the
manifest and reports.

Usage:
  python3 scripts/timing_observe.py                                   # forge, newest ledger
  python3 scripts/timing_observe.py --forge URL [--repo owner/name]
      [--run-id N] [--source ledger|log|github] [--package hw-ci-ledgers]
      [--keep-red | --allow-red] [--cite-run ID]
  python3 scripts/timing_observe.py --run-id N --source github        # fallback lane
  python3 scripts/timing_observe.py --log FILE [--source github]
  (all modes) [--existing tests/timing.json] [--out tests/timing.json]
"""
import argparse
import datetime
import io
import json
import math
import os
import re
import subprocess
import sys
import tarfile
import urllib.error
import urllib.request
from pathlib import Path

FALLBACK_NOTICE = ('timing_observe: SOURCE=github is the FALLBACK (the trunk CI is the '
                   'forge lane since est-mwm7b) — pass --forge URL to measure the trunk')


def _remotes():
    """(name, url) pairs of this checkout's git remotes (fetch URLs win)."""
    try:
        out = subprocess.run(['git', 'remote', '-v'],
                             capture_output=True, text=True, check=True,
                             cwd=Path(__file__).resolve().parent.parent
                             ).stdout
    except Exception:
        return []
    seen = {}
    for line in out.splitlines():
        m = re.match(r'^(\S+)\t(\S+)\s+\((?:fetch|push)\)$', line)
        if m:
            seen.setdefault(m.group(1), m.group(2))
    return list(seen.items())


def _derive_github_repo():
    """owner/repo of the `origin` remote — the generator must carry NO
    hardcoded repo handle: the publish-scrub forbids shipping one, and a
    derived default survives forks and renames (fail-closed if absent)."""
    for name, url in _remotes():
        if name == 'origin':
            m = re.search(r'github\.com[:/](?P<r>[\w.-]+/[\w.-]+?)(?:\.git)?/?$', url)
            return m.group('r') if m else None
    return None


def _derive_forge():
    """(base_url, owner/repo) from git remotes: a remote literally named
    `forge` wins, else the first remote whose URL is an http(S) git URL that
    is not github.com. Returns (None, None) for a GitHub-only checkout —
    the caller then decides between the env override and the fallback."""
    remotes = _remotes()
    urls = [u for n, u in remotes if n == 'forge']
    if not urls:
        urls = [u for _, u in remotes
                if re.match(r'https?://', u) and 'github.com' not in u]
    if not urls:
        return None, None
    m = re.match(r'(?P<base>https?://[^/]+)/(?P<r>[\w.-]+/[\w.-]+?)(?:\.git)?/?$',
                 urls[0])
    if not m:
        return None, None
    return m.group('base'), m.group('r')


# shard lane completion line inside the gh log prefix
JOB_RE = re.compile(r'^gates-shard \((?P<i>\d+)/(?P<n>\d+)\)\t(?P<step>[^\t]*)\t'
                    r'(?P<ts>\d{4}-\d{2}-\d{2}T[\d:.]+Z)\s(?P<msg>.*)$')
CASE_RE = re.compile(r'^(?P<case>test_[\w.+-]+\.(?:py|mjs)): (?P<rc>\d+)$')
SHARD_HDR_RE = re.compile(r'^suite: shard (?P<i>\d+)/(?P<n>\d+) ')
MERGED_RE = re.compile(r'^TOTAL (?P<total>\d+) FAIL (?P<fail>\d+) \(merged\)$')
# forge task-log lines carry no job/step prefix — just the timestamp and the line
FJ_LINE_RE = re.compile(r'^(?P<ts>\d{4}-\d{2}-\d{2}T[\d:.]+Z)\s+(?P<msg>.*)$')


def ts_s(text):
    return datetime.datetime.strptime(text[:26], '%Y-%m-%dT%H:%M:%S.%f').timestamp()


def sh(args):
    p = subprocess.run(args, capture_output=True, text=True)
    if p.returncode != 0:
        sys.exit(f'timing_observe: command failed {args}: {p.stderr.strip()[:400]}')
    return p.stdout


def resolve_latest_green(repo, workflow):
    out = sh(['gh', 'run', 'list', '-R', repo, '-b', 'main', '--workflow', workflow,
              '--status', 'success', '--event', 'push', '-L', '1',
              '--json', 'databaseId,headSha,conclusion'])
    row = json.loads(out)[0]
    if row.get('conclusion') != 'success':
        sys.exit('timing_observe: resolved run is not success — refusing')
    return int(row['databaseId'])


def fetch_log(repo, run_id):
    return sh(['gh', 'run', 'view', '-R', repo, '--log', str(run_id)])


def parse(text):
    """GitHub lane log -> {case: wall_s} plus the merged TOTAL for validation."""
    per_lane_prev = {}     # lane i -> last completion ts (or lane anchor)
    walls, merged = {}, None
    for line in text.splitlines():
        m = JOB_RE.match(line)
        if not m:
            mm = MERGED_RE.match(line.split('\t')[-1].split('Z ', 1)[-1].strip())
            if mm:
                merged = int(mm.group('total'))
            continue
        ts, msg, lane = ts_s(m.group('ts')), m.group('msg').strip(), m.group('i')
        if lane not in per_lane_prev:
            per_lane_prev[lane] = None
        h = SHARD_HDR_RE.match(msg)
        if h:
            per_lane_prev[lane] = ts
            continue
        c = CASE_RE.match(msg)
        if c and per_lane_prev[lane] is not None:
            wall = ts - per_lane_prev[lane]
            per_lane_prev[lane] = ts
            walls[c.group('case')] = round(walls.get(c.group('case'), 0.0) + wall, 1)
    return walls, merged


# ---------------------------------------------------------------- forge mode

class Forge:
    """Minimal read-only Forgejo Actions + package-registry client (stdlib,
    one token, GET only — this generator never writes to the forge)."""

    def __init__(self, base, repo, token):
        self.base = base.rstrip('/')
        self.repo = repo
        self.org = repo.split('/')[0]
        self.token = token

    def _get(self, url, want_bytes=False):
        req = urllib.request.Request(url,
                                     headers={'Authorization': f'token {self.token}'})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                data = r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            sys.exit(f'timing_observe: forge answered HTTP {e.code} for {url}: '
                     f'{e.read()[:200]!r}')
        except OSError as e:
            sys.exit(f'timing_observe: forge unreachable at {url}: {e}')
        return data if want_bytes else json.loads(data)

    def ledger_versions(self, package):
        """Existing hw-ci-ledgers versions as ints, newest first. A green pass
        deletes its version and the sweep drops >1-day-old ones, so this list
        is exactly the set of runs whose ledgers are measurable NOW."""
        rows = self._get(f'{self.base}/api/v1/packages/{self.org}'
                         f'?type=generic&q={package}&limit=50') or []
        return sorted({int(r['version']) for r in rows}, reverse=True)

    def run(self, run_id):
        return self._get(f'{self.base}/api/v1/repos/{self.repo}/actions/runs/{run_id}')

    def jobs(self, run_id):
        return self._get(f'{self.base}/api/v1/repos/{self.repo}'
                         f'/actions/runs/{run_id}/jobs') or []

    def job_log(self, job_id):
        raw = self._get(f'{self.base}/api/v1/repos/{self.repo}'
                        f'/actions/jobs/{job_id}/logs', want_bytes=True)
        return '' if raw is None else raw.decode('utf-8', 'replace')

    def shard_tgz(self, package, run_id, shard):
        return self._get(f'{self.base}/api/packages/{self.org}'
                         f'/generic/{package}/{run_id}/shard-{shard}.tgz',
                         want_bytes=True)


def lane_indices(jobs):
    """{shard index: job id} from a run's job list, + the gates job id. The
    lane set is read from the run, never hardcoded — the workflow's SHARDS
    value defines the matrix, and this IS that matrix."""
    lanes, gates = {}, None
    for j in jobs:
        m = re.match(r'^gates-shard \((?P<i>\d+)/(?P<n>\d+)\)$', j.get('name') or '')
        if m:
            lanes[int(m.group('i'))] = j['id']
        elif j.get('name') == 'gates':
            gates = j['id']
    return lanes, gates


def ledgers_to_walls(forge, package, run_id, lanes):
    """Lane ledgers -> ({case: s}, {failed cases}, problems)."""
    walls, red, problems = {}, set(), []
    for i in sorted(lanes):
        blob = forge.shard_tgz(package, run_id, i)
        if blob is None:
            problems.append(f'shard {i}: no ledger published (deleted on a green '
                            f'pass, swept, or the lane never ran)')
            continue
        try:
            tf = tarfile.open(fileobj=io.BytesIO(blob))
            want = {f'ci-out-shard-{i}/exits.json', f'ci-out-shard-{i}/done.json'}
            got = {}
            for member in tf.getmembers():
                if member.name in want:
                    fh = tf.extractfile(member)
                    if fh is not None:
                        got[member.name] = fh.read()
            rows = json.loads(got[f'ci-out-shard-{i}/exits.json'])
            mark = json.loads(got[f'ci-out-shard-{i}/done.json'])
        except (KeyError, OSError, ValueError) as exc:
            problems.append(f'shard {i}: ledger unreadable: {type(exc).__name__}: {exc}')
            continue
        if mark.get('complete') is not True or int(mark.get('total', -1)) != len(rows):
            problems.append(f'shard {i}: done.json marker incomplete ({mark!r})')
            continue
        if not rows:
            problems.append(f'shard {i}: zero-discovery ledger')
            continue
        for r in rows:
            s = r.get('s')
            if not isinstance(s, (int, float)) or isinstance(s, bool):
                problems.append(f'shard {i}: row {r.get("test")!r} has no measured '
                                f'seconds (pre-est-3p1ax ledger?)')
                continue
            walls[str(r['test'])] = round(float(s), 1)
            if r.get('exit') != 0:
                red.add(str(r['test']))
    return walls, red, problems


def tasklog_to_walls(forge, lanes):
    """Lane task logs -> ({case: wall_s}, {failed cases}, problems) using the
    same completion-delta law the GitHub parse uses: wall between consecutive
    `NAME: rc` lines within the lane; the first case absorbs suite startup,
    anchored at the lane's own `suite: shard I/N` header."""
    walls, red, problems = {}, set(), []
    for i in sorted(lanes):
        text = forge.job_log(lanes[i])
        prev = None
        for line in text.splitlines():
            m = FJ_LINE_RE.match(line)
            if not m:
                continue
            msg = m.group('msg').strip()
            if SHARD_HDR_RE.match(msg):
                prev = ts_s(m.group('ts'))
                continue
            c = CASE_RE.match(msg)
            if c and prev is not None:
                ts = ts_s(m.group('ts'))
                walls[c.group('case')] = round(
                    walls.get(c.group('case'), 0.0) + (ts - prev), 1)
                prev = ts
                if int(c.group('rc')) != 0:
                    red.add(c.group('case'))
        if prev is None:
            problems.append(f'shard {i}: no `suite: shard` anchor in its task log '
                            f'(lane never reached the suite?)')
    return walls, red, problems


def total_from_gates_log(forge, gates_job):
    """The `gates` merge marker — the same fail-closed coverage law the GitHub
    lane uses; the forge log store keeps it for every completed run."""
    for line in forge.job_log(gates_job).splitlines():
        m = FJ_LINE_RE.match(line)
        if m:
            mm = MERGED_RE.match(m.group('msg').strip())
            if mm:
                return int(mm.group('total'))
    return None


def pick_default_run(forge, versions):
    """(run_id, run, skipped) — the newest surviving ledger version whose run is a
    COMPLETED push to main; `skipped` names every version passed over and why.

    The ledger list is every run that still has a ledger, which includes cancelled
    and pull_request passes; taking versions[0] blindly selected a cancelled PR
    run and then refused it (est-mwm7b.23 F2)."""
    skipped = []
    for ver in versions:
        run = forge.run(ver)
        if run is None:
            skipped.append(f'{ver}: the forge has no run with that id')
            continue
        event, ref, status = run.get('event'), run.get('prettyref'), run.get('status')
        # A build that does not answer event/prettyref leaves the old newest-version
        # behaviour intact; when they are present they must say push to main.
        if (event is not None and event != 'push') or (ref and ref != 'main'):
            skipped.append(f'{ver}: {event} {ref!r} (status {status!r}) is not a push to main')
            continue
        if status not in ('success', 'failure'):
            skipped.append(f'{ver}: status {status!r} is not a completed run')
            continue
        return ver, run, skipped
    return None, None, skipped


def parse_forge(a, forge_url, repo):
    token = os.environ.get('FORGE_TOKEN', '').strip()
    if not token:
        sys.exit('timing_observe: FORGE_TOKEN is unset — the forge source reads the '
                 'package registry and task logs with a repo-readable token '
                 '(same seam as pr_tag_audit --forge)')
    forge = Forge(forge_url, repo, token)

    run_id = a.run_id
    if run_id is None:
        if a.source == 'log':
            sys.exit('timing_observe: --source log needs --run-id (the forge offers no '
                     'cheap newest-green-run query; name the run you measured)')
        versions = forge.ledger_versions(a.package)
        if not versions:
            sys.exit(f'timing_observe: package {a.package} has no surviving versions — '
                     f'every recent pass was green (ledgers deleted) and swept; '
                     f'measure --source log --run-id <id> instead')
        run_id, run, skipped = pick_default_run(forge, versions)
        for line in skipped:
            print(f'timing_observe: skipped ledger version {line} (default run selection '
                  f'wants the newest completed push to main)')
        if run_id is None:
            sys.exit('timing_observe: no completed push to main among the surviving ledger '
                     'versions:\n  - ' + '\n  - '.join(skipped)
                     + '\nname the run you measured with --run-id')
    else:
        run = forge.run(run_id)

    if run is None:
        sys.exit(f'timing_observe: forge has no run id {run_id} (this is the '
                 f'GITHUB_RUN_ID — the ledger version — not the run NUMBER shown '
                 f'in the web UI)')
    if run.get('status') not in ('success', 'failure'):
        sys.exit(f'timing_observe: run {run_id} is {run.get("status")!r} — measure only '
                 f'a COMPLETED run (in-flight logs answer empty)')

    lanes, gates_job = lane_indices(forge.jobs(run_id))
    if not lanes or gates_job is None:
        sys.exit(f'timing_observe: run {run_id} carries no gates-shard matrix — wrong run?')
    if a.source == 'ledger':
        walls, red, problems = ledgers_to_walls(forge, a.package, run_id, lanes)
        if problems:
            sys.exit('timing_observe: ledger source refused:\n  - '
                     + '\n  - '.join(problems)
                     + '\n(a green pass deletes its ledgers — try --source log)')
    else:
        walls, red, problems = tasklog_to_walls(forge, lanes)
        if problems:
            sys.exit('timing_observe: task-log source refused:\n  - '
                     + '\n  - '.join(problems))

    merged = total_from_gates_log(forge, gates_job)
    if merged is None:
        sys.exit('timing_observe: no `TOTAL n FAIL m (merged)` marker in the gates job '
                 'log — refusing a partial manifest')
    return (walls, red, merged, run_id,
            run.get('html_url') or f'{forge.base}/actions/runs/{run_id}')


# ------------------------------------------------------------------- law

def apply_law(parsed, existing, cite_run, red_cases=(), keep_red=True):
    """S3 addendum: decrease freely; raise only citing a run id; add new;
    report drops. A case that FAILED the measured run keeps its committed
    weight under keep_red (its seconds are the failure's, not the case's).
    Returns (rows, report_lines)."""
    old = {}
    if existing.exists():
        rows = json.loads(existing.read_text())
        old = {r['case']: r for r in rows}
    report, out_rows, clamped = [], [], []
    for case, wall in sorted(parsed.items()):
        if keep_red and case in red_cases:
            if case in old:
                ow, ot = float(old[case]['wall_s']), int(old[case]['timeout_s'])
                out_rows.append({'case': case, 'wall_s': ow, 'timeout_s': ot})
                report.append(f'KEPT-RED (failed the measured run; committed weight '
                              f'held): {case} kept={ow} measured={wall}')
            else:
                report.append(f'KEPT-RED (failed and new — omitted; the split charges '
                              f'the median until it passes): {case}')
            continue
        tmo = math.ceil(wall * 3)
        if case in old:
            ow, ot = float(old[case]['wall_s']), int(old[case]['timeout_s'])
            if wall > ow and not cite_run:
                out_rows.append({'case': case, 'wall_s': ow, 'timeout_s': ot})
                clamped.append(f'{case}: parsed {wall} > committed {ow}')
                continue
            if wall > ow:
                report.append(f'RAISE cited run={cite_run}: {case} {ow} -> {wall}')
        out_rows.append({'case': case, 'wall_s': wall, 'timeout_s': tmo})
    for case in sorted(set(old) - set(parsed)):
        report.append(f'DROP (not in this run — deletion law applies to burn-named '
                      f'rows: token in PR body): {case}')
    if clamped:
        report.append(f'RAISE-CLAMPED {len(clamped)} row(s) (generator may only '
                      f'decrease; raise needs --cite-run <run id>, '
                      f'citation goes in the commit message):')
        report.extend('  ' + c for c in clamped)
    return out_rows, report


def plan_preview(rows, shards):
    """What the NEXT pass will PLAN: greedy LPT over the new weights (the
    suite's partition law, duplicated in four lines so the generator does not
    import the runner mid-mode). PLANNED balance only — realized skew is
    runner speed + co-residency, which no refresh can flatten (PR #892)."""
    load = [0.0] * shards
    for cost in sorted((float(r['wall_s']) for r in rows), reverse=True):
        j = min(range(shards), key=lambda j: (load[j], j))
        load[j] += cost
    return load


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--run-id', type=int)
    ap.add_argument('--log')
    ap.add_argument('--repo', default=None,
                    help='owner/repo (default: git remotes — forge path or origin)')
    ap.add_argument('--workflow', default='ci')
    ap.add_argument('--existing', default='tests/timing.json')
    ap.add_argument('--out', default='tests/timing.json')
    ap.add_argument('--cite-run')
    ap.add_argument('--forge', default=os.environ.get('FORGE_URL') or None,
                    help='forge base URL (default: FORGE_URL env, else a non-github '
                         'git remote; a GitHub-only checkout falls back to GitHub mode)')
    ap.add_argument('--source', choices=('auto', 'ledger', 'log', 'github'),
                    default='auto',
                    help='ledger = forge ledgers (the default source); log = forge '
                         'task logs (works after a green pass deleted the ledgers); '
                         'github = the pre-cutover gh-log fallback')
    ap.add_argument('--package', default='hw-ci-ledgers')
    ap.add_argument('--keep-red', action='store_true', default=True,
                    help='cases that FAILED the measured run keep their committed '
                         'weight (default ON)')
    ap.add_argument('--allow-red', dest='keep_red', action='store_false',
                    help='use the failed run seconds anyway')
    a = ap.parse_args()

    source = a.source
    if source == 'auto':
        if a.log:
            source = 'github'   # explicit offline log files keep the legacy shape
        elif a.forge:
            source = 'ledger'
        else:
            forge_url, forge_repo = _derive_forge()
            if forge_url:
                a.forge, source = forge_url, 'ledger'
                if a.repo is None:
                    a.repo = forge_repo
            else:
                source = 'github'
    elif source in ('ledger', 'log') and not a.forge:
        # An EXPLICIT forge source resolves its URL and repo TOGETHER: deriving
        # only the repo left a.forge None and the client died
        # AttributeError: 'NoneType' object has no attribute 'rstrip'
        # (est-mwm7b.23 F1). Refuse cleanly when there is no forge at all.
        forge_url, forge_repo = _derive_forge()
        if not forge_url:
            sys.exit(f'timing_observe: --source {source} needs --forge (or FORGE_URL) or a '
                     f'non-github git remote to derive the forge URL from')
        a.forge = forge_url
        if a.repo is None:
            a.repo = forge_repo
    if source == 'github' and a.source != 'github':
        print(FALLBACK_NOTICE)

    red_cases = set()
    if source == 'github':
        repo = a.repo or _derive_github_repo()
        run_id = a.run_id
        if a.log:
            text = Path(a.log).read_text()
        else:
            if run_id is None:
                run_id = resolve_latest_green(repo, a.workflow)
            text = fetch_log(repo, run_id)
        if run_id is None:
            run_id = -1  # log came from file; no run id to echo
        walls, merged = parse(text)
        cite = ('' if run_id < 0
                else f'https://github.com/{repo}/actions/runs/{run_id}')
    else:
        if a.repo is None:
            a.repo = _derive_forge()[1]
            if a.repo is None:
                sys.exit('timing_observe: --repo is required with an explicit --forge '
                         '(no remote to derive the path from)')
        walls, red_cases, merged, run_id, cite = parse_forge(a, a.forge, a.repo)
    if not walls:
        sys.exit('timing_observe: parsed zero cases — wrong log shape?')
    if merged is None:
        sys.exit('timing_observe: no `TOTAL n FAIL m (merged)` marker found — '
                 'refusing a partial manifest')
    if merged != len(walls):
        sys.exit(f'timing_observe: parse coverage {len(walls)} != merged TOTAL '
                 f'{merged} — refusing')

    rows, report = apply_law(walls, Path(a.existing), a.cite_run,
                             red_cases, a.keep_red)
    Path(a.out).write_text(json.dumps(rows, indent=2) + '\n')
    total = sum(r['wall_s'] for r in rows)
    print(f'timing_observe: source={source} run={run_id} rows={len(rows)} '
          f'TOTAL-marker={merged} (100% parsed) sum_wall={total:.1f}s -> {a.out}')
    for shards in (8, 16):
        loads = plan_preview(rows, shards)
        print(f'timing_observe: PLANNED LPT balance at {shards} shards: '
              f'max {max(loads):.0f}s min {min(loads):.0f}s '
              f'(planned skew {max(loads) / max(min(loads), 1.0):.2f}x — a plan, not a '
              f'measurement: realized skew is runner speed + co-residency, PR #892)')
    cap = 150
    print(f'timing_observe: at lane_cap_s={cap} the contract would compute '
          f'shards=ceil({total:.1f}/{cap})={math.ceil(total / cap)} (observe only, '
          f'no repack)')
    for line in report:
        print('timing_observe:', line)
    print(f'timing_observe: cite this run in the commit/PR body: {cite}')


if __name__ == '__main__':
    main()
