#!/usr/bin/env python3
"""Test-only crash injector: kill the claiming process at an actual filesystem seam.
No monkeypatch or hook in production code. Usage: 11-claim-wrapper.py PHASE GRAPH_JSON.
PHASE: post-run-json | mid-entry | post-entry. EXIT 93 marks the precise seam.
"""
import importlib.util
import json
import os
from pathlib import Path
import sys

phase, graph_path = sys.argv[1:3]
if phase not in ('post-run-json', 'mid-entry', 'post-entry'):
    sys.exit('invalid phase')
root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root))
orig_fdopen = os.fdopen
orig_open = os.open
orig_replace = os.replace
_runs_root = Path(os.environ['WF_RUNS_ROOT'])
_runs_roots = {_runs_root, _runs_root.resolve()}
_lane_tmp_fds = set()


def die():
    # os._exit bypasses finally, mimicking SIGKILL while the per-key kernel flock
    # remains held; parent detects the 93 sentinel instead of relying on timing.
    os._exit(93)


def _lane_tmp(path):
    p = Path(path)
    return p.parent.name == 'lanes' and p.name.endswith('.tmp')


class _HalfWriter:
    """Stand-in for os.fdopen on the lane entry temp: persist only half the
    encoded entry, then die before record_io can os.replace it into place."""

    def __init__(self, fd):
        self.fd = fd

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        try:
            os.close(self.fd)
        except OSError:
            pass
        return False

    def write(self, body):
        blob = body.encode('utf-8') if isinstance(body, str) else body
        half = blob[:max(1, len(blob) // 2)]
        written = 0
        while written < len(half):
            written += os.write(self.fd, half[written:])
        die()


def open_(path, flags, *args, **kwargs):
    fd = orig_open(path, flags, *args, **kwargs)
    if phase == 'mid-entry' and _lane_tmp(path):
        _lane_tmp_fds.add(fd)
    return fd


def fdopen_(fd, *args, **kwargs):
    if phase == 'mid-entry' and fd in _lane_tmp_fds:
        _lane_tmp_fds.discard(fd)
        return _HalfWriter(fd)
    return orig_fdopen(fd, *args, **kwargs)


def replace(src, dst, *args, **kwargs):
    d = Path(dst)
    if phase == 'post-run-json' and d.name == 'run.json' and d.parent.parent in _runs_roots:
        result = orig_replace(src, dst, *args, **kwargs)
        die()
        return result
    if phase == 'post-entry' and d.parent.name == 'lanes' and d.suffix == '.json':
        result = orig_replace(src, dst, *args, **kwargs)
        die()
        return result
    return orig_replace(src, dst, *args, **kwargs)


os.open = open_
os.fdopen = fdopen_
os.replace = replace
spec = importlib.util.spec_from_file_location('lane_e_claim_wrapper_door', root / '__init__.py')
door = importlib.util.module_from_spec(spec)
spec.loader.exec_module(door)
result = door.act_run({'graph': json.loads(Path(graph_path).read_text()), 'lane_key': 'claim/fixture'})
print(json.dumps(result))
sys.exit(f'phase {phase}: crash seam not reached')
