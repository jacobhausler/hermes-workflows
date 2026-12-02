#!/usr/bin/env python3
"""Serial bounded suite with durable per-case logs and atomic exit ledger.

The ledger resets per run: exits.json reports the CURRENT pass only.

Sharding (CI wall clock, never serial semantics): `--shard I/N` runs exactly
the cases at positions I::N of the SAME sorted discovery list the serial pass
uses — serial-within-shard is untouched, and matrix jobs over shards are the
only parallelism (in-process concurrency would share tests/.suite-home and is
deliberately NOT offered). A COMPLETED shard pass also writes done.json
({complete:true,total:N}); a ledger without its marker is an interrupted run.
`--merge DIR [DIR...]` fuses shard out-dirs back into the SAME contract the
serial pass emits: every named dir must carry a complete (marker-present),
non-empty ledger — a missing/incomplete/empty shard turns the merge red, so a
crashed lane can never masquerade as a green slice (#112 extended to lanes);
rows fuse and the admission + exit law is identical to the serial pass.

Pass-gate admission contract (#17): with --baseline <exits.json> (a prior run's
ledger, e.g. the clean base SHA), the run additionally writes admission.json
next to exits.json carrying the EXACT red identities (test name + exit code)
split into introduced vs pre-existing, plus fixed reds. The gate never waives
anything: only a fully-green integrated SHA (zero reds, base or fix) is green
and exits 0; pre-existing reds land in blocking_base_reds for a linked fix
item, never hand-carried. Without --baseline every red is reported as
introduced (there is no evidence it pre-existed).

Zero-discovery is a failed admission (#112): an empty tests/ dir that
discovers no cases is not a pass — the run writes exits.json == [] and
admission.json green:false + zero_discovery:true and exits nonzero, so a
suite that ran nothing can never report green. An invalid root (missing
root or missing tests directory) fails closed as exit 2 BEFORE any out-dir
side effects, leaving no ledger or admission behind.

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
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

# ci-P1 (NEXTGEN-CI (d), S6 run-attempt law): the ledger grows run_attempt
# ADDITIVELY — the done.json marker carries it when the runner exports
# GITHUB_RUN_ATTEMPT (every Actions job does); a local pass keeps its exact
# historical shape (no key), and no existing key changes meaning. Stale-ledger
# detection (rollup demands attempt == current run_attempt) is the consumer's
# job; the suite only stamps.
_RUN_ATTEMPT = os.environ.get('GITHUB_RUN_ATTEMPT')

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
DEFAULT_PER_FILE_TIMEOUT_S = 180


def attempt_fields():
    return {'run_attempt': int(_RUN_ATTEMPT)} if _RUN_ATTEMPT and _RUN_ATTEMPT.isdigit() else {}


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
    """Read a prior ledger into {test: exit}. Contract is exact identities, so
    an unreadable/malformed baseline is a hard error (exit 2), never a silent
    fallback that could launder an introduced red as pre-existing."""
    try:
        rows = json.loads(Path(path).read_text())
        if not isinstance(rows, list):
            raise ValueError('ledger is not a list')
        for row in rows:
            if not isinstance(row, dict) or 'test' not in row or 'exit' not in row:
                raise ValueError(f'ledger row missing test/exit: {row!r}')
        return {row['test']: int(row['exit']) for row in rows}
    except Exception as exc:
        print(f'suite: baseline ledger unusable ({path}): {type(exc).__name__}: {exc}',
              flush=True)
        raise SystemExit(2)


def admission(base_reds, reds, baseline_path=None, present=None):
    """Diff red identities base vs fix. An identity match requires BOTH the
    test name and the exit code: the same test dying differently (1 vs 124) is
    a different failure and counts as introduced. A base red that does not
    appear in the fix run AT ALL is `missing` — a deleted test is not a fixed
    test (review F1: `rm` must not launder a base red; the #17 'never
    auto-waives' law covers deletion, so `missing` blocks like a red does).
    `fixed` therefore requires the test PRESENT (in `present`, the set of every
    test the fix run executed) AND green. `present` defaults to
    set(base) | set(reds) for library callers. Zero discovery is a failed
    admission (#112): green requires a non-empty present set — a suite that
    ran nothing never reports green."""
    base = dict(base_reds) if base_reds is not None else {}
    present = set(reds) if present is None else set(present)
    zero_discovery = not present
    base_reds_only = {n: rc for n, rc in base.items() if rc != 0}
    introduced = sorted(n for n, rc in reds.items() if base.get(n) != rc)
    pre_existing = sorted(n for n, rc in reds.items() if base.get(n) == rc)
    missing = sorted(n for n in base_reds_only if n not in present)
    fixed = sorted(n for n in base_reds_only if n in present and n not in reds)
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
        'blocking_base_reds': sorted(set(pre_existing) | set(missing)),  # never waived
        'fixed': fixed,
        'zero_discovery': zero_discovery,
        'green': not reds and not missing and not zero_discovery,  # fully-green integrated SHA only
    }


def parse_args(argv):
    root = Path(argv[1]).resolve()
    out = Path(argv[2]).resolve()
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
        elif rest[i] == '--merge':
            merge_dirs = rest[i + 1:]
            if not merge_dirs:
                print('suite: --merge needs at least one shard out-dir', flush=True)
                raise SystemExit(2)
            i = len(rest)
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

# --merge fuses shard out-dirs instead of running anything: the ledger IS the
# contract, and a fused pass must satisfy every serial law (complete, non-empty
# shards only; disjoint rows; identical admission + exit code).
if _merge_dirs:
    _rows, _problems = [], []
    for _d in _merge_dirs:
        _led, _mark = Path(_d) / 'exits.json', Path(_d) / 'done.json'
        try:
            _srows = json.loads(_led.read_text())
            if not isinstance(_srows, list) or any(
                    not isinstance(_r, dict) or 'test' not in _r or 'exit' not in _r
                    for _r in _srows):
                raise ValueError('ledger rows malformed')
        except Exception as _exc:
            _problems.append(f'shard ledger unusable ({_led}): {type(_exc).__name__}: {_exc}')
            continue
        try:
            _mk = json.loads(_mark.read_text())
            if _mk.get('complete') is not True or int(_mk.get('total', -1)) != len(_srows):
                _problems.append(f'shard marker mismatch ({_mark}): {_mk!r}')
                continue
        except Exception as _exc:
            _problems.append(f'shard done.json marker missing/incomplete ({_mark}): '
                             f'{type(_exc).__name__}: {_exc}')
            continue
        if not _srows:
            _problems.append(f'zero-discovery shard ({_led}) — a lane that ran '
                             'nothing is not a pass (#112)')
            continue
        _rows.extend(_srows)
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
    _tmp = (out / 'exits.json').with_suffix('.tmp')
    _tmp.write_text(json.dumps(_rows, indent=2) + '\n')
    os.replace(_tmp, out / 'exits.json')
    reds = {row['test']: row['exit'] for row in _rows if row['exit'] != 0}
    present = {row['test'] for row in _rows}
    adm = admission(None if base_reds is None else dict(base_reds), reds,
                    baseline_path=_baseline_path, present=present)
    _tmp = (out / 'admission.json').with_suffix('.tmp')
    _tmp.write_text(json.dumps(adm, indent=2) + '\n')
    os.replace(_tmp, out / 'admission.json')
    _tmp = (out / 'done.json').with_suffix('.tmp')
    _tmp.write_text(json.dumps({'complete': True, 'total': len(_rows),
                                **attempt_fields()}) + '\n')
    os.replace(_tmp, out / 'done.json')
    print(f'TOTAL {len(_rows)} FAIL {sum(1 for r in _rows if r["exit"] != 0)} (merged)', flush=True)
    if _baseline_path:
        print(f"ADMISSION introduced={len(adm['introduced'])} pre_existing={len(adm['pre_existing'])} "
              f"missing={len(adm['missing'])} fixed={len(adm['fixed'])} green={'true' if adm['green'] else 'false'}", flush=True)
    raise SystemExit(1 if (any(r['exit'] != 0 for r in _rows) or adm['missing']
                           or adm['zero_discovery']) else 0)

out.mkdir(parents=True, exist_ok=True)
ledger = out / 'exits.json'
# fb 3d2175e9cd75d2a1: a suite run reports the CURRENT pass only — reset the
# ledger at start instead of appending to a stale dir's rows. Durability is
# kept: the per-case atomic tmp+os.replace write below persists progress.
rows = []
tmp = ledger.with_suffix('.tmp')
tmp.write_text('[]\n')
os.replace(tmp, ledger)
# review F5: admission.json resets with the ledger — an interrupted re-run must
# never leave a stale admission.json beside the fresh (partial) ledger.
(out / 'admission.json').unlink(missing_ok=True)
py = sorted((root / 'tests').glob('test_*.py'))
js = sorted((root / 'tests').glob('test_*.mjs'))
cases = [[sys.executable, str(p)] for p in py] + [['node', '--experimental-strip-types', str(p)] for p in js]
if _shard:
    # ci-speed: same sorted discovery list, this lane takes positions I::N.
    # Positions are taken BEFORE any other filter, so the union over all shards
    # is exactly the serial pass's case set (disjoint by construction).
    _n_all = len(cases)
    cases = cases[_shard[0]::_shard[1]]
    print(f'suite: shard {_shard[0]}/{_shard[1]} — {len(cases)} of {_n_all} cases', flush=True)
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
_base_env = {k: v for k, v in os.environ.items()
             if (not k.startswith('HERMES_WF_') or k in _KEEP_WF_ENV)
             and k not in _NO_SESSION_IDENTITY
             # sys-1w0hoy (ask 1, via #580): strip ambient PYTHONPATH so an
             # agent-terminal/cron leak can never decide suite outcomes.
             and k != 'PYTHONPATH'}
_stress_workers, _stress_samples, _verified = [], [], True
if _stress_n:
    _stress_workers = spawn_stress_workers(_stress_n, _base_env)
    print('suite: --stress %d — workers %s' % (
        _stress_n, ','.join(str(w['pid']) for w in _stress_workers)), flush=True)
    stress_heartbeat(_stress_workers, _stress_samples, None, 'spawn')
for argv in cases:
    name = Path(argv[-1]).name
    log = out / (name + '.log')
    try:
        with log.open('w') as fh:
            result = subprocess.run(argv, cwd=root, env={**_base_env, 'HERMES_HOME': str(root / 'tests' / '.suite-home'),
                                                         'WF_RUNS_ROOT': str(_suite_runs_root)},
                                    stdout=fh, stderr=subprocess.STDOUT, timeout=_per_file_timeout)
        rc = result.returncode
    except subprocess.TimeoutExpired:
        rc = 124
    except Exception as exc:
        log.write_text(f'{type(exc).__name__}: {exc}\n')
        rc = 125
    rows.append({'test': name, 'exit': rc, 'log': str(log)})
    tmp = ledger.with_suffix('.tmp')
    tmp.write_text(json.dumps(rows, indent=2) + '\n')
    os.replace(tmp, ledger)
    print(f'{name}: {rc}', flush=True)
    if _stress_workers:
        stress_heartbeat(_stress_workers, _stress_samples, name, 'case')
reds = {row['test']: row['exit'] for row in rows if row['exit'] != 0}
present = {row['test'] for row in rows}   # deleted-test detection (F1): executed set
adm = admission(None if base_reds is None else dict(base_reds), reds,
                baseline_path=_baseline_path, present=present)
tmp = (out / 'admission.json').with_suffix('.tmp')
tmp.write_text(json.dumps(adm, indent=2) + '\n')
os.replace(tmp, out / 'admission.json')
# ci-speed: completion marker — the ledger alone cannot prove the pass RAN TO
# THE END (a SIGKILL leaves a valid, all-green partial ledger). --merge demands
# this marker with total == len(ledger rows); a shard that died mid-pass is RED,
# never a green slice.
tmp = (out / 'done.json').with_suffix('.tmp')
tmp.write_text(json.dumps({'complete': True, 'total': len(rows),
                           **({'shard': f'{_shard[0]}/{_shard[1]}'} if _shard else {}),
                           **attempt_fields()}) + '\n')
os.replace(tmp, out / 'done.json')
if _stress_workers:
    stress_heartbeat(_stress_workers, _stress_samples, None, 'final')
    stop_stress_workers(_stress_workers)
    _deaths = [{'idx': w['idx'], 'pid': w['pid'], 'rc': w.get('died_rc'),
                'at': w.get('died_at')} for w in _stress_workers if 'died_rc' in w]
    _min_live = min((s['live'] for s in _stress_samples), default=0)
    _verified = bool(_stress_samples) and _min_live >= _stress_n and not _deaths
    _st = {'mode': ('shard %d/%d' % _shard) if _shard else 'serial',
           'workers': _stress_n, 'min_live': _min_live, 'deaths': _deaths,
           'verified': _verified, 'samples': _stress_samples}
    tmp = (out / 'stress.json').with_suffix('.tmp')
    tmp.write_text(json.dumps(_st, indent=2) + '\n')
    os.replace(tmp, out / 'stress.json')
    print(f"STRESS workers={_stress_n} min_live={_min_live} deaths={len(_deaths)} "
          f"verified={'true' if _verified else 'false'}", flush=True)
if adm['zero_discovery']:
    print(f'suite: zero cases discovered under {root / "tests"} — refusing green', flush=True)
print(f'TOTAL {len(rows)} FAIL {sum(row["exit"] != 0 for row in rows)}', flush=True)
if _baseline_path:
    print(f"ADMISSION introduced={len(adm['introduced'])} pre_existing={len(adm['pre_existing'])} "
          f"missing={len(adm['missing'])} fixed={len(adm['fixed'])} green={'true' if adm['green'] else 'false'}", flush=True)
raise SystemExit(1 if (any(row['exit'] != 0 for row in rows) or adm['missing'] or adm['zero_discovery']
                       or (_stress_workers and not _verified)) else 0)
