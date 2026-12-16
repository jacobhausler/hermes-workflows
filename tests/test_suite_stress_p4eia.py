#!/usr/bin/env python3
"""suite.py --stress N (est-p4eia): VERIFIED loaded-box runs.

The load-sensitive class (BUGHUNT-v203 bucket-a item 1) needs a receipt that a
pass actually ran under load. `--stress N` spawns N busy workers for the whole
pass, probes every one at every case boundary, records per-case live counts and
loadavg samples in stress.json, and fails the pass if a worker died early (a
silently unloaded box cannot certify load-insensitivity).

This pin covers the CLI/refusal contract and the receipt shape with a tiny
fixture tree — it asserts the mechanism, not a particular machine's timing.
"""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SUITE = HERE.parent / "scripts" / "suite.py"

fails = total = 0


def check(label, cond, detail=""):
    global fails, total
    total += 1
    print(("PASS " if cond else "FAIL ") + label + ("" if cond else f"  {detail}"))
    fails += 0 if cond else 1


root = Path(tempfile.mkdtemp(prefix="suite-stress-p4eia-"))
try:
    (root / "tests").mkdir()
    (root / "tests" / "test_ok_a.py").write_text('print("PASS a")\n')
    (root / "tests" / "test_ok_b.py").write_text('print("PASS b")\n')
    out = root / "out"
    p = subprocess.run([sys.executable, str(SUITE), str(root), str(out), "--stress", "2"],
                       capture_output=True, text=True, timeout=120)
    check("--stress 2 pass exits 0", p.returncode == 0, p.stdout + p.stderr)
    st_path = out / "stress.json"
    check("stress.json lands beside the ledger", st_path.is_file(), str(out))
    if st_path.is_file():
        st = json.loads(st_path.read_text())
        check("receipt names mode/workers/min_live/verified",
              st.get("mode") == "serial" and st.get("workers") == 2
              and st.get("min_live") == 2 and st.get("verified") is True
              and st.get("deaths") == [], json.dumps(st)[:300])
        samples = st.get("samples") or []
        whys = [s.get("why") for s in samples]
        check("every worker is probed at spawn, every case, and finalize",
              "spawn" in whys and "final" in whys
              and whys.count("case") == 2, str(whys))
        check("every sample observed all workers live with a loadavg reading",
              all(s.get("live") == 2 and isinstance(s.get("loadavg"), (int, float))
                  for s in samples), json.dumps(samples)[:300])
    check("exits.json and done.json written by the same pass",
          (out / "exits.json").is_file() and (out / "done.json").is_file())

    for bad in (["--stress", "0"], ["--stress", "xx"], ["--stress"]):
        p = subprocess.run([sys.executable, str(SUITE), str(root), str(root / "bad-out")] + bad,
                           capture_output=True, text=True, timeout=120)
        check(f"invalid {bad} exits 2", p.returncode == 2, str(p.returncode) + p.stdout + p.stderr)
    check("invalid invocations create no out dir", not (root / "bad-out").exists())

    # --merge runs nothing, so it cannot be asked to verify load.
    p = subprocess.run([sys.executable, str(SUITE), str(root), str(root / "merged"),
                        "--stress", "2", "--merge", str(out)],
                       capture_output=True, text=True, timeout=120)
    check("--stress refuses --merge (runs nothing to load)",
          p.returncode == 2 and "stress" in (p.stdout + p.stderr).lower(),
          str(p.returncode) + p.stdout + p.stderr)
finally:
    shutil.rmtree(root, ignore_errors=True)

print(f"test_suite_stress_p4eia: {'PASS' if fails == 0 else 'FAIL'} ({total - fails}/{total})")
sys.exit(0 if fails == 0 else 1)
