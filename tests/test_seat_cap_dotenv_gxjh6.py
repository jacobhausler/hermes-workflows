#!/usr/bin/env python3
"""est-gxjh6 — WORKFLOW_MAX_SEATS must be read FRESH from the .env files.

Base failure: a long-lived runner inherits the environment of the process that
launched it. An operator who sets WORKFLOW_MAX_SEATS in ~/.hermes/.env after
serve booted is invisible to os.environ.get for the runner's whole life — the
fleet stays silently on SEATS_DEFAULT (the seat_wait mass-death shape) no
matter what the .env says.

Fix contract (wf.py):
  * cap precedence env WORKFLOW_MAX_SEATS > .env files
    (profile .env then root .env) > SEATS_DEFAULT;
  * the .env is read at EVERY cap decision — editing it between two calls of
    _seat_pool_seed changes the answer without touching the process env;
  * hostile .env lines (garbage, empty, negative, non-numeric, comment) fall
    through to the default chain and never raise;
  * w2N-14: the resolution is (cap, source) — source names the knob that spoke
    ('env' | '.env' | 'config' | 'default'), the provenance a minted .cap
    records beside it in <seats>/.cap.src (owner incident 2026-11-27: a
    serve-proc env of 16 beat the fresh .env 48). The estate-slim merge kept
    the QUALIFIED tuple code over slim's int side; this test rides that
    contract.

Run: PYTHONPATH=/opt/hermes python3 tests/test_seat_cap_dotenv_gxjh6.py
"""
import importlib.util, os, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
HOME = HERE / "home-gxjh6"
HOME.mkdir(exist_ok=True)
os.environ["HERMES_HOME"] = str(HOME)
os.environ.pop("WORKFLOW_MAX_SEATS", None)
os.environ.pop("HERMES_PROFILE", None)
_spec = importlib.util.spec_from_file_location("hw_gxjh6_cap", ROOT / "wf.py")
wf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(wf)

ok = True
def check(label, cond, detail=""):
    global ok
    print(("PASS " if cond else "FAIL ") + label + ("" if cond or not detail else f"  {detail}"))
    ok = ok and bool(cond)

env = HOME / ".env"
D = (wf.SEATS_DEFAULT, "default")

# ---------- (1) no env, no file -> default.
if env.exists(): env.unlink()
check("no .env, no env: SEATS_DEFAULT", wf._seat_pool_seed() == D,
      f"got {wf._seat_pool_seed()}")

# ---------- (2) .env lands WITHOUT touching process env (the base failure).
env.write_text("# comment\nOTHER=1\nWORKFLOW_MAX_SEATS=12\n")
check(".env sets cap to 12 with os.environ untouched",
      wf._seat_pool_seed() == (12, ".env") and "WORKFLOW_MAX_SEATS" not in os.environ,
      f"got {wf._seat_pool_seed()}")

# ---------- (3) fresh read per decision: edit between calls changes the answer.
env.write_text("WORKFLOW_MAX_SEATS=8\n")
check("edit lands immediately (fresh read, no restart)", wf._seat_pool_seed() == (8, ".env"),
      f"got {wf._seat_pool_seed()}")

# ---------- (4) explicit process env beats the file.
os.environ["WORKFLOW_MAX_SEATS"] = "6"
check("exported env beats .env (6)", wf._seat_pool_seed() == (6, "env"),
      f"got {wf._seat_pool_seed()}")
os.environ.pop("WORKFLOW_MAX_SEATS")

# ---------- (5) export prefix + inline comment + quotes parse.
env.write_text("export WORKFLOW_MAX_SEATS=9 # fleet knob\n")
check("export prefix + trailing comment -> 9", wf._seat_pool_seed() == (9, ".env"),
      f"got {wf._seat_pool_seed()}")
env.write_text("WORKFLOW_MAX_SEATS=\"14\"\n")
check("quoted value -> 14", wf._seat_pool_seed() == (14, ".env"),
      f"got {wf._seat_pool_seed()}")

# ---------- (6) hostile lines fall through to default, never raise.
for junk in ("WORKFLOW_MAX_SEATS=banana", "WORKFLOW_MAX_SEATS=", "WORKFLOW_MAX_SEATS=-3",
             "WORKFLOW_MAX_SEATS", "  # WORKFLOW_MAX_SEATS=7"):
    env.write_text(junk + "\n")
    try:
        r = wf._seat_pool_seed()
    except Exception as e:
        check(f"hostile line {junk!r} raises: {e}", False)
        continue
    check(f"hostile line {junk!r} -> default", r == D, f"got {r}")

# ---------- (7) profile .env beats root .env.
(HOME / "profiles").mkdir(exist_ok=True)
(HOME / "profiles" / "probe").mkdir(exist_ok=True)
(HOME / "profiles" / "probe" / ".env").write_text("WORKFLOW_MAX_SEATS=10\n")
env.write_text("WORKFLOW_MAX_SEATS=12\n")
os.environ["HERMES_PROFILE"] = "probe"
try:
    check("profile .env wins over root .env (10)", wf._seat_pool_seed() == (10, ".env"),
          f"got {wf._seat_pool_seed()}")
finally:
    os.environ.pop("HERMES_PROFILE", None)

# ---------- (8) unreadable file is absent, not fatal.
env.write_text("WORKFLOW_MAX_SEATS=11\n")
try:
    env.chmod(0)
    check("unreadable .env -> default, no raise", wf._seat_pool_seed() in (D, (11, ".env")))
finally:
    env.chmod(0o644)

print("RESULT:", "OK" if ok else "FAILURES")
sys.exit(0 if ok else 1)
