#!/usr/bin/env python3
"""Serial bounded suite with durable per-case logs and atomic exit ledger.

The ledger resets per run: exits.json reports the CURRENT pass only. Each row
carries {test, path, exit, log, s, pass, skip, fail}: basename (ledger/timing
key), path relative to tests/, outcome, log, wall seconds, and the per-test
pass/skip/fail tallies — non-null integers counted from the case's own leading
PASS/FAIL/SKIP verdict lines (0 when the case printed none). The tallies are
counts, not outcomes: a case that exits 0 after recording a skip still shows
its skip count, so a file exit can never absorb recorded skips invisibly
(est-y1kgk). Discovery is recursive; duplicate basenames are refused because
they cannot share a ledger or log key.

A successful child that ends with a SKIP declaration has outcome 77, not 0;
its row carries skipped:true and the verbatim declaration as reason. A partial
skip followed by the case's normal verdict is not a full skip. Declines do not
fail the command on their own, but admission.green requires no declines. A
baseline red cannot be fixed by skipping it.

Sharding (CI wall clock, never serial semantics): `--shard I/N` runs a
disjoint slice of the SAME sorted discovery list the serial pass uses, so the
union over all shards is exactly the serial case set — serial-within-shard is
untouched, and matrix jobs over shards are the only parallelism (in-process
concurrency would share tests/.suite-home and is deliberately NOT offered).
The slice is WEIGHTED when the repo's measured per-case manifest
(`tests/timing.json`, rows of {case, wall_s, timeout_s} written by
scripts/timing_observe.py from a real CI run) covers the discovered list:
greedy longest-processing-time over discovery order, so no lane inherits two
fat tails and the pass wall stops depending on a coin flip. Without it (missing,
malformed, or under-covered) the split is the historical position slice I::N.
Either way the union law holds. The manifest is a HINT, never a gate, and the
merge only REPORTS lane cost — refreshing the manifest stays the generator's
job, because that is where its raise-citation law lives.
Completed serial and shard passes write done.json ({complete:true,total:N,
subject:...}); the marker names the checkout HEAD (or hashes the discovered cases
when there's no Git checkout). A merge requires all stamped subjects to identify
the receiving checkout and one another; all-legacy subjectless shards remain
explicitly unattributed. A ledger without its marker cannot prove it ran to
completion. `--merge DIR [DIR...]` fuses shard out-dirs back into the SAME
contract the serial pass emits: every named dir must carry a complete, non-empty
ledger. Under GITHUB_RUN_ATTEMPT, a stamped shard from another attempt is
refused; a shard without an attempt stamp is reported as legacy. Any accepted
merge containing an unstamped shard remains unstamped; it does not inherit the
current merge pin. Without that pin, stamped shard attempts must agree,
stamped/legacy mixtures are refused, and a common stamped attempt is carried
through; all-legacy attempts remain unstamped. Rows fuse and the admission + exit
law is identical to the serial pass.

Pass-gate admission contract (#17): with --baseline <exits.json> (a prior run's
ledger paired with its subject-stamped done.json), the run writes admission.json
next to exits.json carrying the EXACT red identities (test name + exit code)
split into introduced vs pre-existing, plus fixed reds. The gate never waives
anything: only a fully checked integrated SHA with zero reds (base or fix) is green; pre-existing reds land in blocking_base_reds for a linked fix
item, never hand-carried. Without --baseline every red is reported as
introduced (there is no evidence it pre-existed).

Zero-discovery is a failed admission (#112): an empty tests/ dir that
discovers no cases is not a pass — the run writes exits.json == [] and
admission.json green:false + zero_discovery:true and exits nonzero, so a
suite that ran nothing can never report green. An invalid root (missing
root or missing tests directory) fails closed as exit 2 BEFORE any out-dir
side effects, leaving no ledger or admission behind. A dash-token in the
out-dir slot (est-sy342.116 — `suite.py . --list`) is likewise refused as
exit 2 before any side effect: the resolved out-dir basename must not start
with '-', so a forgotten flag can never mint a dash-named dir that gets
committed and shipped.

Agent-terminal hermeticity (sys-1w0hoy ask 1): the suite OWNS its child
environment. An ambient PYTHONPATH (agent terminals, cron, hooks — anything
but a clean shell) leaks into every case and has repeatedly red-shifted the
suite with ModuleNotFoundError/ImportError noise that gets re-diagnosed every
session. suite.py strips PYTHONPATH unconditionally: tests that need the
hermes checkout on the path pin it themselves (repo convention: the pinned
core rides sys.path via site-packages, and tests import hermes_constants
directly or fall back per their own contract), exactly as the suite already
pins HERMES_HOME/WF_RUNS_ROOT rather than trusting the caller.

Stress (est-jwhw0.1): `--stress N` runs the pass (serial or shard) under a
VERIFIED loaded box — N busy-worker subprocesses spin for the whole run, the
parent probes every one at every case boundary, and a worker that dies early
fails the pass (a silently unloaded box cannot certify load-insensitivity).
Per-case liveness counts + loadavg samples land in `stress.json` beside the
ledger — the receipt a load-sensitive acceptance cites (e.g. "two full serial
passes at --stress 8"). `--stress` rides run modes only; `--merge` runs
nothing and refuses it. Workers self-kill with the parent (PR_SET_PDEATHSIG on
Linux) so a SIGKILLed suite never leaks CPU.
"""
import hashlib
import json
import os
import re
import signal
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

# ci-P1: Actions writes a run_attempt stamp; local invocations do not.
_RUN_ATTEMPT = os.environ.get('GITHUB_RUN_ATTEMPT')
_ATTEMPT = (int(_RUN_ATTEMPT) if _RUN_ATTEMPT is not None
            and re.fullmatch(r'[0-9]+', _RUN_ATTEMPT) else None)

# est-jggzt (#592): the per-file wall is the suite's last line of defence against
# a HUNG case, not a performance budget. The old inline 90s sat below the measured
# floor of four integration files on an estate host (serial rechecks at 7faed79:
# test_11_integration_crash_resume 91.14s, test_11_integration_lane_supervisor
# 92.40s, test_concurrency_retry_knobs_24 94.39s, test_suite_runs_root_762
# 110.68s), so the full serial merge gate red-exited 124 deterministically while
# CI's clean runner stayed under 90s. 180s = 1.6x the observed worst, and strictly
# above the 120s hook-internal deadline #581 raised, so the inner deadline stays
# the first responder. Override: --per-file-timeout N (int >= 1); CI's job wall
# still backstops a pathological shard.
# est-3p1ax retime (180 -> 240): the same law re-applied to the CURRENT observed
# worst. Two full CI passes (main push + a PR head, 546 and 545 cases) both put
# test_fan_create_retry_scf34.py at 157-158 s, so 180 sat at 88% of the cap and a
# loaded runner only had to be 13% slower to red-exit a green suite (the exact
# #592 failure mode, one file later). 240 s = 1.5x that 158 s witness, and
# tests/test_shard_weights_3p1ax.py pins the ratio against tests/timing.json so
# this knob cannot drift under the suite a second time. The cap is a deadline,
# not a sleep: nothing is paid when a case is fast.
# est-qz107 superseded that witness at its source: the 158 s file was ONE case
# and a case is indivisible — no split can move it and no runner speedup shrinks
# it — so it is now three cases of 52/54/56 s (tests/fan_door_lib.py carries the
# law map). 240 s stays: it is the deadline for the remaining fat integration
# files, and the ratio pin re-grounds itself on each timing.json refresh.
DEFAULT_PER_FILE_TIMEOUT_S = 240


SKIP_EXIT = 77
_SKIP_LINE = re.compile(r'SKIP(?:-reason:|:|[ \t])\s*\S')
# est-y1kgk: per-test verdict lines start with PASS/FAIL/SKIP followed by the
# end of the line, whitespace, ':', or (for SKIP) '-reason:'. The lookahead
# excludes prose lookalikes (FAILURES PRESENT, FAILME, PASSED, SKIP-FIELDS).
_TALLY_LINE = re.compile(r'^(PASS|FAIL|SKIP)(?=$|[\s:]|-reason:)')
_TALLY_KEY = {'PASS': 'pass', 'FAIL': 'fail', 'SKIP': 'skip'}


def log_tally(path):
    """Count the case's own leading PASS/FAIL/SKIP verdict lines. Always three
    non-null ints (0 when absent), streamed line-by-line so no log size bound
    decides the tally."""
    tally = {'pass': 0, 'skip': 0, 'fail': 0}
    with path.open('rb') as log:
        for raw in log:
            m = _TALLY_LINE.match(raw.decode('utf-8', 'replace').lstrip())
            if m:
                tally[_TALLY_KEY[m.group(1)]] += 1
    return tally


def skip_reason(path, rc):
    if rc not in (0, SKIP_EXIT):
        return None
    # Legacy cases signal a decline in their output, not their exit status.
    # Read only the verdict tail; a partial line at the boundary is not a verdict.
    with path.open('rb') as log:
        log.seek(0, 2)
        start = max(0, log.tell() - (1 << 20))
        log.seek(start)
        if start:
            log.readline()
        lines = [line.strip() for line in log.read().decode('utf-8', 'replace').splitlines()
                 if line.strip()]
    if any(line.startswith('FAIL') for line in lines):
        return None
    # The siginfo probe prints this machine token even on a platform decline.
    if lines and lines[-1] == 'QH32B_OK':
        lines.pop()
    return lines[-1] if lines and _SKIP_LINE.match(lines[-1]) else None


def discover_paths(tests_dir):
    return [p for ext in ('py', 'mjs') for p in sorted(tests_dir.rglob(f'test_*.{ext}'))
            if p.is_file()]


def tree_subject(root):
    if (root / '.git').exists():  # also true for the .git file in a linked worktree
        try:
            return subprocess.check_output(['git', 'rev-parse', '--verify', 'HEAD'],
                                           cwd=root, stderr=subprocess.DEVNULL,
                                           text=True, timeout=15).strip()
        except (OSError, subprocess.SubprocessError):
            pass
    # Fixture and unpacked trees have no HEAD. Name the case input bytes, not
    # their temp path or any logs/receipts in the tree.
    digest = hashlib.sha256()
    for path in discover_paths(root / 'tests'):
        digest.update(os.fsencode(path.relative_to(root)) + b'\0')
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return 'tests-sha256:' + digest.hexdigest()


def write_json_atomic(target, obj):
    """The ONE atomic-JSON write: tmp + os.replace, so a reader never sees a
    half-written file and a crash mid-write leaves the prior file intact."""
    tmp = Path(target).with_suffix('.tmp')
    tmp.write_text(json.dumps(obj, indent=2) + '\n')
    os.replace(tmp, target)


def read_completed_ledger(path, *, require_subject=False):
    """Read matching exits and completion receipts; old shards may lack a subject."""
    marker_path = path.with_name('done.json')
    rows = json.loads(path.read_text())
    if not isinstance(rows, list) or any(
            not isinstance(row, dict) or not isinstance(row.get('test'), str)
            or 'exit' not in row for row in rows):
        raise ValueError('ledger rows malformed')
    try:
        marker = json.loads(marker_path.read_text())
    except (OSError, ValueError) as exc:
        raise ValueError(f'{marker_path}: {exc}') from exc
    if (not isinstance(marker, dict) or marker.get('complete') is not True
            or type(marker.get('total')) is not int or marker['total'] != len(rows)):
        raise ValueError(f'{marker_path} must mark complete:true and total:{len(rows)}')
    if require_subject or 'subject' in marker:
        subject = marker.get('subject')
        if not isinstance(subject, str) or not subject.strip():
            raise ValueError(f'{marker_path} lacks a tree subject')
    return rows, marker


# ---- --stress N (est-jwhw0.1): VERIFIED loaded-box runs ----------------------------
# N busy workers spin for the whole pass; the parent probes every one at every
# case boundary (no sampling optimism — a worker that dies early FAILS the
# stress verification, because a box that silently unloaded cannot certify
# load-insensitivity). Workers pin a parent-death kill (Linux PR_SET_PDEATHSIG,
# the arg is SIGKILL=9) so even a SIGKILLed suite leaks no spinners; the stop
# in finalize covers every normal exit path. Samples land in stress.json beside
# the ledger: {mode, workers, min_live, samples:[per-case live+loadavg], verified}.
_BUSY_LOOP_SRC = (
    "import ctypes, math\n"
    "try:\n"
    "    ctypes.CDLL('libc.so.6').prctl(1, 9, 0, 0, 0)\n"
    "except OSError:\n"
    "    pass\n"
    "while True:\n"
    "    for _ in range(10000):\n"
    "        math.sqrt(_)\n"
)

def load_avg_1m():
    try:
        return os.getloadavg()[0]
    except OSError:
        return None

def spawn_stress_workers(n, env):
    # env: the suite's own scrubbed child env — the load must be indistinguishable
    # from the pass's real CPU work (no inherited agent identity in the workers).
    ws = []
    for k in range(n):
        p = subprocess.Popen([sys.executable, '-B', '-c', _BUSY_LOOP_SRC],
                             env=env, start_new_session=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        ws.append({'idx': k, 'pid': p.pid, 'p': p})
    return ws

def stress_heartbeat(ws, samples, case_name, why):
    """Probe ALL workers at a case boundary; append one sample."""
    for w in ws:
        rc = w['p'].poll()
        if rc is not None and 'died_rc' not in w:
            w['died_rc'] = rc
            w['died_at'] = round(time.time(), 3)
    live = sum(1 for w in ws if w['p'].poll() is None)
    samples.append({'why': why, 'case': case_name, 'live': live,
                    'loadavg': load_avg_1m(), 't': round(time.time(), 3)})
    return live

def stop_stress_workers(ws):
    for w in ws:
        try:
            w['p'].terminate()
        except OSError:
            pass
    for w in ws:
        try:
            w['p'].wait(timeout=5)
        except Exception:
            try:
                os.killpg(os.getpgid(w['pid']), signal.SIGKILL)   # whole group
            except OSError:
                pass


def load_baseline(path):
    """Read a prior ledger into {test: exit}, refusing incomplete evidence."""
    try:
        rows, _ = read_completed_ledger(path, require_subject=True)
        return {row['test']: int(row['exit']) for row in rows}
    except (OSError, ValueError, TypeError, OverflowError) as exc:
        print(f'suite: baseline ledger unusable ({path}): {type(exc).__name__}: {exc}',
              flush=True)
        raise SystemExit(2)


# ---------------------------------------------------------------------------
# ci-speed (est-3p1ax): WEIGHTED SHARD SPLIT.
#
# Why: the position split (I::N of the sorted discovery list) balances case
# COUNT, and case cost is not uniform, so the pass wall was set by whichever
# lane happened to inherit the tail. Measured on the 2026-12-08 pass to main:
# 8 lanes of 68-69 cases each, lane case-time 221-659 s — one lane carried
# test_fan_create_retry_scf34.py (158 s) and idled the other seven at its drain.
# Greedy longest-processing-time over the same list flattens that pass's worst
# lane to 391 s (4.5 min off the critical path) with the union law untouched.
#
# Total order (collapse-to-one law): assign in (cost desc, discovery index asc);
# choose the lane by (lane load asc, lane index asc). Both are TOTAL, so every
# lane recomputes the identical partition from the same committed file, and the
# lane runs its own cases in discovery order (index asc) — the same relative
# order the serial pass uses.
#
# The weights are a HINT, never a gate: a case missing from the manifest is
# charged the manifest's median (a new test is never free), and if the manifest
# is absent, unparseable, or covers under MANIFEST_MIN_COVERAGE of the
# discovered list the split falls back to the historical position slice and
# SAYS WHY on the banner.
MANIFEST_FILE = 'timing.json'
MANIFEST_MIN_COVERAGE = 0.6


def load_weights(root, names):
    """tests/timing.json -> ({case: wall seconds}, reason). Exactly one of the
    two is None. Never raises: the split may not be the thing that reddens a
    pass, so any read/parse failure is a reason, not an error. The manifest's
    `timeout_s` (its per-case deadline rung, TIERS law) is not read here — that
    belongs to the hang path, not to the split.

    Row shape is validated per row rather than up front: a manifest with a few
    junk rows still balances the cases it does know about."""
    path = root / 'tests' / MANIFEST_FILE
    if not path.exists():
        return None, f'no timing manifest at {path.name}'
    try:
        raw = json.loads(path.read_text())
    except Exception:
        return None, f'{path.name} unparseable'
    if not isinstance(raw, list) or not raw:
        return None, f'{path.name} is empty or not a row list'
    w = {}
    for row in raw:
        try:
            case, wall = str(row['case']), float(row['wall_s'])
        except (TypeError, KeyError, ValueError):
            continue
        if wall >= 0.0:
            w[case] = wall
    if not w:
        return None, f'{path.name} has no rows with a numeric wall_s'
    hit = sum(1 for n in names if n in w)
    need = MANIFEST_MIN_COVERAGE * len(names)
    if hit < need:
        return None, (f'{path.name} covers {hit} of {len(names)} discovered cases, '
                      f'under the {MANIFEST_MIN_COVERAGE:.0%} floor')
    return w, None


def weighted_lane(cases, weights, shard):
    """This lane's slice of `cases` under greedy LPT. Returns (cases, plan_s)."""
    vals = sorted(weights.values())
    med = vals[len(vals) // 2]
    cost = {i: weights.get(Path(c[-1]).name, med) for i, c in enumerate(cases)}
    lanes = [[] for _ in range(shard[1])]
    load = [0.0] * shard[1]
    for i in sorted(range(len(cases)), key=lambda i: (-cost[i], i)):
        j = min(range(shard[1]), key=lambda j: (load[j], j))
        lanes[j].append(i)
        load[j] += cost[i]
    return [cases[i] for i in sorted(lanes[shard[0]])], load[shard[0]]


def admission(base_reds, reds, baseline_path=None, *, present, skips=None):
    """Diff red identities base vs fix. An identity match requires BOTH the
    test name and the exit code: the same test dying differently (1 vs 124) is
    a different failure and counts as introduced. A base red that does not
    appear in the fix run AT ALL is `missing` — a deleted test is not a fixed
    test (review F1: `rm` must not launder a base red; the #17 'never
    auto-waives' law covers deletion, so `missing` blocks like a red does).
    `fixed` therefore requires the test PRESENT (in `present`, the required set
    of every test the fix run executed) AND green. Zero discovery is a failed
    admission (#112): green requires a non-empty present set — a suite that
    ran nothing never reports green.

    Skip-aware (hwsep-awr): `reds` is the FAILING set only — a skip (exit 77)
    is a real row that ran but declined its check, so it is neither a red nor
    a fix. A base red whose re-run SKIPPED is reported in `unchecked_base_reds`
    and BLOCKS: converting a known failure into a decline must not launder it
    to green, the same law as `missing`."""
    base = dict(base_reds) if base_reds is not None else {}
    skips = dict(skips or {})
    present = set(present)
    zero_discovery = not present
    base_reds_only = {n: rc for n, rc in base.items() if rc not in (0, SKIP_EXIT)}
    introduced = sorted(n for n, rc in reds.items() if base.get(n) != rc)
    pre_existing = sorted(n for n, rc in reds.items() if base.get(n) == rc)
    missing = sorted(n for n in base_reds_only if n not in present)
    unchecked_base_reds = sorted(n for n in base_reds_only
                                 if n in skips)
    fixed = sorted(n for n in base_reds_only if n in present and n not in reds and n not in skips)
    return {
        'baseline': None if baseline_path is None else str(baseline_path),
        # review F2: `base_reds` = RED identities only (rc != 0) — the shape the
        # downstream pass gate reads literally; the whole baseline map rides as
        # `base_exits` for provenance.
        'base_reds': dict(sorted(base_reds_only.items())),
        'base_exits': dict(sorted(base.items())),
        'reds': dict(sorted(reds.items())),
        'introduced': introduced,
        'pre_existing': pre_existing,
        'missing': missing,
        # a skip is a row that RAN and declined; its reason is the case's own
        'skips': dict(sorted(skips.items())),
        'unchecked_base_reds': unchecked_base_reds,
        'blocking_base_reds': sorted(set(pre_existing) | set(missing)
                                     | set(unchecked_base_reds)),  # never waived
        'fixed': fixed,
        'zero_discovery': zero_discovery,
        'green': not reds and not missing and not skips and not zero_discovery,
    }


def parse_args(argv):
    root = Path(argv[1]).resolve()
    out = Path(argv[2]).resolve()
    # est-sy342.116: a dash-token in the out-dir slot is a forgotten flag, not a
    # directory. argv[2] is taken unconditionally, so `suite.py . --list` once
    # resolved the literal token to a NEW dir `--list/` at the repo root and
    # shipped exits.json into it; the stray got committed on main and rode into
    # every install. Any resolved basename starting with '-' is refused here —
    # before any out-dir side effect, matching the #112 validate-first law.
    if out.name.startswith('-'):
        print(f'suite: dash-named out-dir {out} is a flag token in the out-dir slot; '
              'pass suite.py ROOT OUTDIR [flags] — refusing to create a dash-named dir',
              flush=True)
        raise SystemExit(2)
    baseline = None
    shard = None            # (i, n) for --shard i/n
    merge_dirs = None       # list of shard out-dirs for --merge
    per_file_timeout = DEFAULT_PER_FILE_TIMEOUT_S
    stress = 0              # --stress N: N busy workers alive for the whole pass
    rest = argv[3:]
    i = 0
    while i < len(rest):
        if rest[i] == '--baseline':
            if i + 1 >= len(rest):
                print('suite: --baseline needs a path to an exits.json ledger', flush=True)
                raise SystemExit(2)
            baseline = Path(rest[i + 1]).resolve()
            i += 2
        elif rest[i] == '--shard':
            if i + 1 >= len(rest) or '/' not in rest[i + 1]:
                print('suite: --shard needs I/N (e.g. --shard 3/8)', flush=True)
                raise SystemExit(2)
            si, sn = rest[i + 1].split('/', 1)
            try:
                si, sn = int(si), int(sn)
            except ValueError:
                print(f'suite: --shard needs integer I/N, got {rest[i+1]!r}', flush=True)
                raise SystemExit(2)
            if not (sn >= 1 and 0 <= si < sn):
                print(f'suite: --shard {rest[i+1]} out of range (need N>=1, 0<=I<N)', flush=True)
                raise SystemExit(2)
            shard, i = (si, sn), i + 2
        elif rest[i] == '--per-file-timeout':
            if i + 1 >= len(rest):
                print('suite: --per-file-timeout needs an integer number of seconds', flush=True)
                raise SystemExit(2)
            try:
                pft = int(rest[i + 1])
            except ValueError:
                print(f'suite: --per-file-timeout needs an integer, got {rest[i+1]!r}', flush=True)
                raise SystemExit(2)
            if pft < 1:
                print(f'suite: --per-file-timeout must be >= 1, got {pft}', flush=True)
                raise SystemExit(2)
            per_file_timeout, i = pft, i + 2
        elif rest[i] == '--stress':
            if i + 1 >= len(rest):
                print('suite: --stress needs an integer worker count (e.g. --stress 8)', flush=True)
                raise SystemExit(2)
            try:
                sn = int(rest[i + 1])
            except ValueError:
                print(f'suite: --stress needs an integer, got {rest[i+1]!r}', flush=True)
                raise SystemExit(2)
            if sn < 1:
                print(f'suite: --stress needs >= 1, got {sn}', flush=True)
                raise SystemExit(2)
            stress, i = sn, i + 2
        elif rest[i] == '--merge':
            merge_dirs = rest[i + 1:]
            if not merge_dirs:
                print('suite: --merge needs at least one shard out-dir', flush=True)
                raise SystemExit(2)
            i = len(rest)
        else:
            print(f'suite: unknown argument {rest[i]!r}', flush=True)
            raise SystemExit(2)
    if shard and merge_dirs:
        print('suite: --shard and --merge are exclusive modes', flush=True)
        raise SystemExit(2)
    if merge_dirs and stress:
        print('suite: --stress is a run-mode load knob; --merge runs nothing to load', flush=True)
        raise SystemExit(2)
    return root, out, baseline, shard, merge_dirs, per_file_timeout, stress


root, out, _baseline_path, _shard, _merge_dirs, _per_file_timeout, _stress_n = parse_args(sys.argv)


def invalidate_receipts():
    """A refused invocation must never leave a PRIOR green receipt standing in a
    reused out-dir (CI cache reuse, stale --baseline flows): a consumer reading
    only admission.json would mistake yesterday's success for current proof.
    Invalidate if the dir exists; never CREATE it."""
    if out.exists():
        (out / 'admission.json').unlink(missing_ok=True)
        (out / 'exits.json').unlink(missing_ok=True)
        (out / 'done.json').unlink(missing_ok=True)
        (out / 'stress.json').unlink(missing_ok=True)
        # Only entries this suite could have named, not caller-owned logs.
        for log in out.glob('test_*.log'):
            if log.name.endswith(('.py.log', '.mjs.log')) and (log.is_symlink() or log.is_file()):
                log.unlink(missing_ok=True)


# #112: validate the invocation BEFORE any out-dir side effects — an invalid
# root must never leave a green-looking ledger or admission behind.
if not root.is_dir() or not (root / 'tests').is_dir():
    print(f'suite: invalid root: {root} (missing root or tests directory)', flush=True)
    invalidate_receipts()
    raise SystemExit(2)
if _baseline_path:
    try:
        base_reds = load_baseline(_baseline_path)
    except SystemExit:
        # The refusal is right; the durable receipt must agree with it. A reused
        # out-dir holding a prior green admission + ledger would otherwise still
        # read as current proof after this exit-2 (#112 F4 law, baseline path).
        invalidate_receipts()
        raise
else:
    base_reds = None


def receipt_tail(_rows, subject, merged=False, attempt=None, use_current_attempt=True,
                 stress_ok=True):
    """Write the same final receipts for serial, shard, and merge modes."""
    if attempt is None and use_current_attempt:
        attempt = _ATTEMPT
    skips = {row['test']: row['reason'] for row in _rows
             if row['exit'] == SKIP_EXIT and row.get('skipped') is True and row.get('reason')}
    reds = {row['test']: row['exit'] for row in _rows if row['exit'] != 0 and row['test'] not in skips}
    present = {row['test'] for row in _rows}
    adm = admission(None if base_reds is None else dict(base_reds), reds,
                    baseline_path=_baseline_path, present=present, skips=skips)
    write_json_atomic(out / 'admission.json', adm)
    # ci-speed: completion marker — the ledger alone cannot prove the pass RAN TO
    # THE END (a SIGKILL leaves a valid, all-green partial ledger). --merge demands
    # this marker with total == len(ledger rows); a shard that died mid-pass is RED,
    # never a green slice.
    marker = {'complete': True, 'total': len(_rows)}
    if subject is not None:
        marker['subject'] = subject
    if _shard:
        marker['shard'] = f'{_shard[0]}/{_shard[1]}'
    if attempt is not None:
        marker['run_attempt'] = attempt
    write_json_atomic(out / 'done.json', marker)
    if adm['zero_discovery']:
        print(f'suite: zero cases discovered under {root / "tests"} — refusing green', flush=True)
    print(f'TOTAL {len(_rows)} FAIL {len(reds)}'
          f'{" (merged)" if merged else ""}', flush=True)
    if skips:
        if merged:
            for name, reason in sorted(skips.items()):
                print(f'suite: SKIP {name} — {reason}', flush=True)
        print(f'suite: SKIPPED {len(skips)} of {len(_rows)} cases declined (exit {SKIP_EXIT})',
              flush=True)
    if _baseline_path:
        print(f"ADMISSION introduced={len(adm['introduced'])} pre_existing={len(adm['pre_existing'])} "
              f"missing={len(adm['missing'])} unchecked={len(adm['unchecked_base_reds'])} "
              f"fixed={len(adm['fixed'])} green={'true' if adm['green'] else 'false'}", flush=True)
    raise SystemExit(1 if (reds or adm['missing'] or adm['unchecked_base_reds']
                           or adm['zero_discovery'] or not stress_ok) else 0)


# --merge fuses shard out-dirs instead of running anything: the ledger IS the
# contract, and a fused pass must satisfy every serial law (complete, non-empty
# shards only; disjoint rows; identical admission + exit code).
if _merge_dirs:
    if _RUN_ATTEMPT is not None and _ATTEMPT is None:
        print('suite: merge refused: GITHUB_RUN_ATTEMPT must be an integer', flush=True)
        invalidate_receipts()
        raise SystemExit(2)
    _rows, _problems, _lane_costs = [], [], []
    _subject_stamps, _legacy_subjects, _attempt_stamps, _legacy_attempts = [], [], [], []
    for _d in _merge_dirs:
        _led = Path(_d) / 'exits.json'
        try:
            _srows, _mk = read_completed_ledger(_led)
        except (OSError, ValueError) as _exc:
            _problems.append(f'shard ledger unusable ({_led}): {type(_exc).__name__}: {_exc}')
            continue
        _mark = _led.with_name('done.json')
        if 'subject' in _mk:
            _subject_stamps.append((_mark, _mk['subject']))
        else:
            _legacy_subjects.append(_mark)
            print(f'suite: shard marker ({_mark}): legacy shape without subject', flush=True)
        if 'run_attempt' in _mk:
            if type(_mk['run_attempt']) is not int:
                _problems.append(f'shard marker ({_mark}): run_attempt must be an integer, '
                                 f'got {_mk["run_attempt"]!r}')
                continue
            _attempt_stamps.append((_mark, _mk['run_attempt']))
            if _ATTEMPT is not None and _mk['run_attempt'] != _ATTEMPT:
                _problems.append(f'shard marker ({_mark}): run_attempt={_mk["run_attempt"]!r} '
                                 f'does not match GITHUB_RUN_ATTEMPT={_ATTEMPT}')
                continue
        else:
            _legacy_attempts.append(_mark)
            if _ATTEMPT is not None:
                print(f'suite: shard marker ({_mark}): legacy shape without run_attempt', flush=True)
        if not _srows:
            _problems.append(f'zero-discovery shard ({_led}) — a lane that ran '
                             'nothing is not a pass (#112)')
            continue
        # est-3p1ax drift report: a lane's measured case-time, only when EVERY
        # row carries an `s` (a pre-est-3p1ax ledger is honest as `unknown`,
        # never as a zero that would fake a perfectly-balanced pass).
        _timed = [row['s'] for row in _srows
                  if isinstance(row.get('s'), (int, float)) and not isinstance(row.get('s'), bool)]
        _lane_costs.append((Path(_d).name,
                            float(sum(_timed)) if len(_timed) == len(_srows) else None))
        _rows.extend(_srows)
    if _legacy_subjects and _subject_stamps:
        _problems.append('mixed legacy and subject-stamped shards; one source cannot be established')
    elif len({_subject for _mark, _subject in _subject_stamps}) > 1:
        _stamps = ', '.join(f'{_mark}={_subject!r}'
                            for _mark, _subject in _subject_stamps)
        _problems.append(f'mixed subject stamps across shards: {_stamps}')
    elif _subject_stamps:
        _expected_subject = tree_subject(root)
        _mark, _subject = _subject_stamps[0]
        if _subject != _expected_subject:
            _problems.append(f'foreign tree subject ({_mark}): {_subject!r} '
                             f'does not match merge root subject={_expected_subject!r}')
    if len({_attempt for _mark, _attempt in _attempt_stamps}) > 1:
        _stamps = ', '.join(f'{_mark}={_attempt}'
                            for _mark, _attempt in _attempt_stamps)
        _problems.append(f'mixed run_attempt stamps across shards: {_stamps}')
    if _ATTEMPT is None and _legacy_attempts and _attempt_stamps:
        _problems.append('mixed legacy and run_attempt-stamped shards without '
                         'a current attempt pin; one attempt cannot be established')
    if _problems:
        print('suite: merge refused:', flush=True)
        for _p in _problems:
            print(f'  - {_p}', flush=True)
        invalidate_receipts()
        raise SystemExit(2)
    if len({r['test'] for r in _rows}) != len(_rows):
        print('suite: merge refused: duplicate test names across shards — the split '
              'is not disjoint (did two lanes run the same shard index?)', flush=True)
        invalidate_receipts()
        raise SystemExit(2)
    _rows.sort(key=lambda r: r['test'])
    out.mkdir(parents=True, exist_ok=True)
    # A crash during the merged write must not pair new rows with an old marker.
    (out / 'done.json').unlink(missing_ok=True)
    _subject = _subject_stamps[0][1] if _subject_stamps else None
    _merge_attempt = None
    if not _legacy_attempts:
        _merge_attempt = _ATTEMPT
        if _merge_attempt is None and _attempt_stamps:
            _merge_attempt = _attempt_stamps[0][1]
    write_json_atomic(out / 'exits.json', _rows)
    # est-3p1ax: lane-cost telemetry, not a new authority. The fused ledger is
    # the observation; the manifest that drives the next split is written by
    # scripts/timing_observe.py, because that generator is where the
    # raise-citation law lives (a weight goes UP only against a named run) — an
    # ungoverned rewrite here would let one loaded lap silently inflate every
    # later plan. Skew is drift telemetry only: it never turns a pass red.
    _timed = [c for _n, c in _lane_costs if c is not None]
    if _timed and len(_timed) == len(_lane_costs) and len(_timed) > 1:
        _lo, _hi = min(_timed), max(_timed)
        print('suite: lane case-time ' + ' '.join(f'{n}={c:.0f}s' for n, c in _lane_costs),
              flush=True)
        print(f'suite: lane skew {_hi / max(_lo, 1.0):.2f}x (max {_hi:.0f}s, min {_lo:.0f}s)'
              + ('' if _hi / max(_lo, 1.0) <= 1.6
                 else ' — split stale; re-run scripts/timing_observe.py '
                      '--run-id <this run> --cite-run <this run> and commit the manifest'),
              flush=True)
    elif _lane_costs:
        print('suite: lane case-time unknown (a lane reported no per-case timings)',
              flush=True)
    receipt_tail(_rows, _subject, merged=True, attempt=_merge_attempt,
                 use_current_attempt=False)

tests_dir = root / 'tests'
paths = discover_paths(tests_dir)
_dupes = sorted(n for n, count in Counter(p.name for p in paths).items() if count > 1)
if _dupes:
    print('suite: duplicate case basenames: ' + ', '.join(_dupes), flush=True)
    invalidate_receipts()
    raise SystemExit(2)
cases = [[sys.executable, str(p)] if p.suffix == '.py' else
         ['node', '--experimental-strip-types', str(p)] for p in paths]

out.mkdir(parents=True, exist_ok=True)
ledger = out / 'exits.json'
# Reset the prior receipts before writing this invocation's per-case ledger.
invalidate_receipts()
_subject = tree_subject(root)
rows = []
write_json_atomic(ledger, [])

if _shard:
    # ci-speed: this lane takes a DISJOINT slice of the sorted discovery list,
    # taken BEFORE any other filter, so the union over all shards is exactly the
    # serial pass's case set either way. Weighted when the committed hint covers
    # the list (est-3p1ax: count-balance made the wall a lottery over which lane
    # inherited the fat tail); otherwise the historical position slice.
    _n_all = len(cases)
    _wmap, _why = load_weights(root, [Path(c[-1]).name for c in cases]) if cases else (None, 'no cases discovered')
    if _wmap is not None:
        cases, _plan = weighted_lane(cases, _wmap, _shard)
        print(f'suite: shard {_shard[0]}/{_shard[1]} — {len(cases)} of {_n_all} cases '
              f'(weighted; this lane plans {_plan:.0f}s)', flush=True)
    else:
        cases = cases[_shard[0]::_shard[1]]
        print(f'suite: shard {_shard[0]}/{_shard[1]} — {len(cases)} of {_n_all} cases '
              f'(position slice — {_why})', flush=True)
print(f'suite: per-file-timeout={_per_file_timeout}s', flush=True)
# est-2ek.1.762: the serial run exports a TEMPORARY WF_RUNS_ROOT so a test that
# forgets its own pin can never land fixture runs in the PRODUCTION runs root
# (774/1227 zero-log fixture dirs were leaked exactly this way; census spool
# key 9cfe87a0199e5e1b). An inherited hostile root is replaced; tests that
# self-pin (the law) overwrite it in their own child envs and are unaffected.
import atexit as _atexit
import shutil as _shutil
import tempfile as _tempfile
_suite_runs_root = Path(_tempfile.mkdtemp(prefix='wf-suite-runs-'))
# est-7ps8 (note 3): the temp root is the suite's own scratch — best-effort
# removal at process end via atexit, which runs on normal exit, SystemExit,
# and handled exceptions; it is NOT a guarantee under SIGKILL or a native
# crash (no handler runs there). mkdir'd lazily by an unpinned test's child,
# so cleanup is best-effort and never raises.
_atexit.register(_shutil.rmtree, _suite_runs_root, ignore_errors=True)
# Tests own private shelves, not the caller's lane identity. Keep the operator
# launcher override; leave the live shelf guard unchanged (est-2ek.1.808).
_KEEP_WF_ENV = {'HERMES_WF_HERMES_BIN'}
# est-2ek.1.862: a test process must never wear the LAUNCHING agent's session
# identity. An API seat exports HERMES_SESSION_PLATFORM=api_server (and friends);
# the door stamps run.json.owner.{session_id,ui_session_id,platform} via
# _session_env, so the frozen golden baseline (owner.platform null) was CI-green
# / seat-red — six owner diffs under an inherited env. The suite owns the seat
# the tests see: HERMES_SESSION_* / HERMES_UI_SESSION_* are lane-identity keys,
# stripped exactly like HERMES_WF_* above. Tests that WANT a session identity
# set it themselves in their own child env (wake matrices, card suites).
_NO_SESSION_IDENTITY = {k for k in os.environ
                        if k.startswith('HERMES_SESSION_')
                        or k.startswith('HERMES_UI_SESSION_')}
# est-xfcps: the scratch-marker family is a per-test opt-in (it exists to
# suppress OWNER wakes, and a delivery-matrix test that WANTS its wake must
# not wear one). The suite strips an ambient WF_TEST_* so a lane shell's
# export can never decide suite outcomes — the same determinism law as the
# session-identity strip above (suite-launched runs need no marker: no owner
# stamp, no wake).
_NO_TEST_SCRATCH = {'WF_TEST_SCRATCH', 'WF_TEST_SUITE'}
# est-orcj9.288: the launcher ranking gained a HERMES_PROFILE stage, so an ambient
# seat env in a lane shell would decide every launcher-identity test — the same
# lane-identity-key law as HERMES_SESSION_* above. Tests that want an env-carrying
# seat set it in their own child env (the tool-bridge probes do).
_NO_LAUNCHER_IDENTITY = {'HERMES_PROFILE'}
# est-sy342.110 (#447): the nesting pins are per-launch identity — an ambient
# WF_RUN_DEPTH/WF_RUN_ID in a lane shell would decide every door that reads a
# pin (and a lane spawned BY a workflow would inherit its launcher's level).
# Same determinism law as HERMES_SESSION_* above; tests that want a level set
# it in their own env (the focused depth test).
_NO_NESTING_PIN = {'WF_RUN_DEPTH', 'WF_RUN_ID'}
_base_env = {k: v for k, v in os.environ.items()
             if (not k.startswith('HERMES_WF_') or k in _KEEP_WF_ENV)
             and k not in _NO_SESSION_IDENTITY
             and k not in _NO_TEST_SCRATCH
             and k not in _NO_LAUNCHER_IDENTITY
             and k not in _NO_NESTING_PIN
             # sys-1w0hoy (ask 1, via #580): strip ambient PYTHONPATH so an
             # agent-terminal/cron leak can never decide suite outcomes.
             and k != 'PYTHONPATH'}
_stress_workers, _stress_samples, _stress_ok = [], [], True
if _stress_n:
    _stress_workers = spawn_stress_workers(_stress_n, _base_env)
    print('suite: --stress %d — workers %s' % (
        _stress_n, ','.join(str(w['pid']) for w in _stress_workers)), flush=True)
    stress_heartbeat(_stress_workers, _stress_samples, None, 'spawn')
# est-40zxg.22 (closing pass 3): the suite owns the pacing the tests see. Spawn
# spacing ships default-on and reddens timing-premised files under CI load;
# which file surfaces is a load lottery (eight, then two, then C3's flush legs),
# so a per-file pin cannot prove the class gone. The knob joins the env law
# _base_env already enforces: every case is handed WORKFLOW_SPAWN_SPACING_S=0
# in the env below (it rides after **_base_env, exactly like HERMES_HOME and
# WF_RUNS_ROOT, so an ambient value never decides a suite outcome). A test that
# WANTS spacing sets the knob in its own child env
# (tests/test_spawn_spacing_40zxg22.py S7); a test that asserts the shipped
# default pops it there (same file, S1–S6).
for argv in cases:
    name = Path(argv[-1]).name
    log = out / (name + '.log')
    _t0 = time.monotonic()
    try:
        with log.open('w') as fh:
            result = subprocess.run(argv, cwd=root, env={**_base_env, 'HERMES_HOME': str(root / 'tests' / '.suite-home'),
                                                         'WF_RUNS_ROOT': str(_suite_runs_root),
                                                         'WORKFLOW_SPAWN_SPACING_S': '0',
                                                         # est-sy342.127 (H1, operator ruling 2026-12-10):
                                                         # the suite owns the child-execution default the
                                                         # tests see, exactly like the spacing knob above.
                                                         # A custom-stub `hermes_bin` counts ANY invocation
                                                         # as a child, so the `chat --help` capability
                                                         # probe is a phantom spawn in ~10 stub ledgers —
                                                         # under load WHICH file surfaces is a lottery, so
                                                         # the suite turns the feature off for every case.
                                                         # A test that wants the shipped default pops it in
                                                         # its own env (tests/test_child_managed_sy342_127.py
                                                         # does); every file that counts stub invocations
                                                         # ALSO pins it locally, so a solo run stays
                                                         # deterministic without the harness.
                                                         'WORKFLOW_CHILD_MANAGED': '0',
                                                         # est-sy342.110: the suite owns the cap the
                                                         # tests see — 64 is effectively unbounded for
                                                         # every fixture (max fixture nesting is 3), and
                                                         # tests that assert the knob set it in their own
                                                         # env. An ambient WORKFLOW_MAX_DEPTH=1 in a lane
                                                         # shell must never redden unrelated cases.
                                                         'WORKFLOW_MAX_DEPTH': '64'},
                                    stdout=fh, stderr=subprocess.STDOUT, timeout=_per_file_timeout)
        rc = result.returncode
    except subprocess.TimeoutExpired:
        rc = 124
    except Exception as exc:
        log.write_text(f'{type(exc).__name__}: {exc}\n')
        rc = 125
    row = {'test': name, 'path': Path(argv[-1]).relative_to(tests_dir).as_posix(),
           'exit': rc, 'log': str(log),
           # est-3p1ax additive key: this case's wall seconds, which is what
           # --merge folds into the next shard plan. The stdout line keeps its
           # historical `name: rc` shape — consumers parse it by anchor, and the
           # ledger is the durable record.
           's': round(time.monotonic() - _t0, 2)}
    # est-y1kgk: per-test tallies ride the same row as the per-file exit, so
    # an exit-0 case that recorded a skip cannot hide it. Non-null always.
    row.update(log_tally(log))
    # Skip outcome contract (hwsep-awr): a case that declined its check is
    # folded at 77 with its own printed reason — the row can never read green.
    reason = skip_reason(log, rc)
    if reason is not None:
        row['exit'] = rc = SKIP_EXIT
        row['skipped'] = True
        row['reason'] = reason
    elif rc == SKIP_EXIT:
        # A child cannot use the reserved code without declaring what it skipped.
        print(f'suite: {name}: exit {SKIP_EXIT} without a skip declaration', flush=True)
        row['exit'] = rc = 1
    rows.append(row)
    write_json_atomic(ledger, rows)
    print(f'{name}: {rc}', flush=True)
    if reason is not None:
        print(f'suite: SKIP {name} — {reason}', flush=True)
    if _stress_workers:
        stress_heartbeat(_stress_workers, _stress_samples, name, 'case')
if _stress_workers:
    stress_heartbeat(_stress_workers, _stress_samples, None, 'final')
    stop_stress_workers(_stress_workers)
    _deaths = [{'idx': w['idx'], 'pid': w['pid'], 'rc': w.get('died_rc'),
                'at': w.get('died_at')} for w in _stress_workers if 'died_rc' in w]
    _min_live = min((s['live'] for s in _stress_samples), default=0)
    _stress_ok = bool(_stress_samples) and _min_live >= _stress_n and not _deaths
    _st = {'mode': ('shard %d/%d' % _shard) if _shard else 'serial',
           'workers': _stress_n, 'min_live': _min_live, 'deaths': _deaths,
           'verified': _stress_ok, 'samples': _stress_samples}
    write_json_atomic(out / 'stress.json', _st)
    print(f"STRESS workers={_stress_n} min_live={_min_live} deaths={len(_deaths)} "
          f"verified={'true' if _stress_ok else 'false'}", flush=True)
receipt_tail(rows, _subject, stress_ok=_stress_ok)
