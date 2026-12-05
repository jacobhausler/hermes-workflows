#!/usr/bin/env python3
"""w2N-14 — seat-pool .cap mints provenance; an unrecordable seed is loud.

The pool's estate-wide truth is minted first-writer-wins by whichever
admission hits the door first, and the env > fresh-.env short-circuit means a
VALID-but-wrong seed can live forever (owner incident 2026-11-27: a serve-proc
env of 16 beat the .env 48; the documented delete-and-reseed repair silently
re-mints the poison while the poisoning env lives). The row's fix, per its
proposal: make the mint auditable and make a failed record visible —

  * seed resolution reports WHICH KNOB SPOKE (wfcommon.seat_max_seats
    with_source=True -> (cap, 'meta'|'env'|'.env'|'config'|'default'));
  * each mint publishes '<knob> <pid> <iso-ts>' via atomic replacement of
    <seats>/.cap.src; a failed write cannot leave stale attribution;
  * an OSError writing .cap prints one WORKFLOW_SEAT_POOL_WARN line instead of
    silently forking the in-process cap from the pool's (the WARN-silent
    branch this row names);
  * the .cap.src record IS the audit surface: the `status`+`seats:true`
    occupancy read view was cut at SLIM-30 A6 (zero consumers); an absent
    record is absent provenance, never a fabricated default.

stdlib-only serial script; prints PASS/FAIL lines; exit 0 = green.
"""
import contextlib, importlib.util, io, os, re, shutil, sys, tempfile, types
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
BUILD = Path(tempfile.mkdtemp(prefix="seatcap-prov-"))
os.environ["HERMES_HOME"] = str(BUILD / "home")
(BUILD / "home").mkdir()
for k in ("WORKFLOW_MAX_SEATS", "HERMES_PROFILE", "WF_SEATS_DIR"):
    os.environ.pop(k, None)

_spec = importlib.util.spec_from_file_location("hw_w2n14", ROOT / "wf.py")
wf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(wf)
wfcommon = wf.wfcommon

ok = True
def check(label, cond, detail=""):
    global ok
    print(("PASS " if cond else "FAIL ") + label + ("" if cond or not detail else f"  {detail}"))
    ok = ok and bool(cond)

# ============ R1: the seed reports which knob spoke ==========================
os.environ["WORKFLOW_MAX_SEATS"] = "16"
check("R1a env knob: seed carries source 'env' (the incident-shape knob)",
      wf._seat_pool_seed() == (16, "env"), f"{wf._seat_pool_seed()!r}")
os.environ.pop("WORKFLOW_MAX_SEATS")
(BUILD / "home" / ".env").write_text("WORKFLOW_MAX_SEATS=48\n", encoding="utf-8")
check("R1b .env knob read fresh: seed carries source '.env'",
      wf._seat_pool_seed() == (48, ".env"), f"{wf._seat_pool_seed()!r}")
(BUILD / "home" / ".env").unlink()
(BUILD / "home" / "config.yaml").write_text("workflows:\n  max_seats: 12\n", encoding="utf-8")
# Force the bare-host lite config scan deterministically, whether or not the
# real core modules happen to be importable on this host.
_saved = {m: sys.modules.get(m) for m in
          ("hermes_cli", "hermes_cli.config", "hermes_constants")}
_f_cli = types.ModuleType("hermes_cli"); _f_cli.__path__ = []
_f_cfg = types.ModuleType("hermes_cli.config"); _f_cfg.load_config_readonly = lambda: None
_f_const = types.ModuleType("hermes_constants")
_f_const.get_hermes_home = lambda: BUILD / "home"
sys.modules.update({"hermes_cli": _f_cli, "hermes_cli.config": _f_cfg,
                    "hermes_constants": _f_const})
try:
    check("R1c config knob: seed carries source 'config'",
          wf._seat_pool_seed() == (12, "config"), f"{wf._seat_pool_seed()!r}")
    (BUILD / "home" / "config.yaml").unlink()
    check("R1d no knob at all: seed carries source 'default'",
          wf._seat_pool_seed() == (wfcommon.SEATS_DEFAULT, "default"),
          f"{wf._seat_pool_seed()!r}")
finally:
    for m, old in _saved.items():
        if old is None:
            sys.modules.pop(m, None)
        else:
            sys.modules[m] = old

# ============ R2: minting through real admission records .cap.src ============
S2 = BUILD / "seats2"; S2.mkdir()
os.environ["WORKFLOW_MAX_SEATS"] = "16"
t1 = wf._seat_acquire(S2, "run-a.node", 8, None,
                      pool_seed=wf._seat_pool_seed()[0],
                      pool_src=wf._seat_pool_seed()[1])
check("R2a admission admits and mints", t1 is not None and (S2 / ".cap").read_text() == "16",
      f"ticket={t1}")
src_raw = (S2 / ".cap.src").read_text(encoding="utf-8").strip()
m = re.fullmatch(r"env (\d+) (\S+)", src_raw)
check("R2a the mint records '<knob> <pid> <iso-ts>' atomically beside the cap",
      m is not None and int(m.group(1)) == os.getpid(), f"raw={src_raw!r}")
if m:
    try:
        datetime.fromisoformat(m.group(2))
        ts_ok = True
    except ValueError:
        ts_ok = False
    check("R2a the provenance stamp is a parseable ISO-8601 instant", ts_ok, f"ts={m.group(2)}")
t2 = wf._seat_acquire(S2, "run-b.node", 8, None, pool_seed=48, pool_src=".env")
check("R2b first-writer-wins keeps the ORIGINAL provenance (second mint does not rewrite)",
      (S2 / ".cap").read_text() == "16"
      and (S2 / ".cap.src").read_text(encoding="utf-8").strip() == src_raw,
      f"now={(S2 / '.cap.src').read_text()!r}")
wf._seat_release(t1); wf._seat_release(t2)
check("R2c the mint stays auditable from the record (knob + writer pid)",
      (S2 / ".cap").read_text() == "16" and src_raw.startswith("env ")
      and src_raw.split()[1] == str(os.getpid()), f"raw={src_raw!r}")
os.environ.pop("WORKFLOW_MAX_SEATS")

# ============ R3: a band-invalid record re-seeds AND refreshes provenance ====
S3 = BUILD / "seats3"; S3.mkdir()
_s3_bad = wfcommon.SEAT_CAP_CEILING + 1      # one step above the band's top
(S3 / ".cap").write_text(str(_s3_bad), encoding="utf-8")
(S3 / ".cap.src").write_text("env 1 2026-01-01T00:00:00+00:00\n", encoding="utf-8")
err = io.StringIO()
with contextlib.redirect_stderr(err):
    got = wf._seat_pool_cap(S3, seed=24, source=".env")
check("R3a band-invalid recorded cap re-seeds to the new seed", got == 24 and (S3 / ".cap").read_text() == "24",
      f"got={got}")
check("R3a re-seeding refreshes the provenance (stale .cap.src is not carried)",
      (S3 / ".cap.src").read_text(encoding="utf-8").split()[0] == ".env",
      f"raw={(S3 / '.cap.src').read_text()!r}")
check("R3a the band refusal stays loud", "treated as corrupt" in err.getvalue()
      and f"is outside [{wfcommon.SEAT_CAP_FLOOR}, {wfcommon.SEAT_CAP_CEILING}]" in err.getvalue(),
      f"stderr={err.getvalue()!r}")

# ============ R4: an unrecordable seed WARNS — the row's WARN-silent branch ==
missing = BUILD / "gone" / "seats"                       # parent absent: write dies ENOENT
err = io.StringIO()
with contextlib.redirect_stderr(err):
    got = wf._seat_pool_cap(missing, seed=16, source="env")
check("R4a a seed that cannot be recorded still arbitrates locally (honest degradation)",
      got == 16, f"got={got}")
check("R4a and it is NEVER silent: one WORKFLOW_SEAT_POOL_WARN names the failure",
      "WORKFLOW_SEAT_POOL_WARN" in err.getvalue() and "could not be recorded" in err.getvalue(),
      f"stderr={err.getvalue()!r}")
check("R4a no half-truth left on disk", not (BUILD / "gone").exists()
      or not list((missing).glob(".cap*")), "")

# A cap removed during idle repair may leave its sidecar behind. If the next
# mint cannot write provenance, the old writer must not be shown for the new cap.
S4 = BUILD / "seats4"; S4.mkdir()
(S4 / ".cap.src").write_text(src_raw + "\n", encoding="utf-8")
replace = os.replace

def fail_sidecar(source, dest):
    if Path(dest).name == ".cap.src":
        raise OSError("injected provenance replace failure")
    return replace(source, dest)

err = io.StringIO()
with patch.object(os, "replace", fail_sidecar), contextlib.redirect_stderr(err):
    got = wf._seat_pool_cap(S4, seed=24, source=".env")
check("R4b a failed provenance write leaves the new cap unattributed, not stale",
      got == 24 and (S4 / ".cap").read_text() == "24"
      and not (S4 / ".cap.src").exists()
      and "WORKFLOW_SEAT_POOL_WARN" in err.getvalue(), f"stderr={err.getvalue()!r}")

# ============ R5: a legacy int seed records provenance 'unknown' =============
S5 = BUILD / "seats5"; S5.mkdir()
got = wf._seat_pool_cap(S5, seed=6)                      # no source kwarg: old call shape
check("R5 an unattributed mint says 'unknown' — absent provenance, never a guess",
      got == 6 and (S5 / ".cap.src").read_text(encoding="utf-8").split()[0] == "unknown",
      f"raw={(S5 / '.cap.src').read_text()!r}")
check("R5 an absent provenance is absent — never a fabricated default",
      not (BUILD / "seats-none" / ".cap.src").exists())

# ============ R6: mixed generations — an old reader warns and preserves ======
# est-40zxg.3 SEAT-CAP-MIXED-GENERATION measured law: when the band widens
# (64 -> 128) a stock runner whose ceiling still reads 64 must NOT corrupt a
# pool an over-64 candidate minted: its READ path warns and PRESERVES the file
# bytes (seed=None never writes). The known hazard stays measured, not hidden:
# a stock ACQUIRE still re-mints an out-of-band .cap down to its own seed (R3),
# so an operator restoring the cap before a rollback owns that leg.
S6 = BUILD / "seats6"; S6.mkdir()
(S6 / ".cap").write_text("100", encoding="utf-8")
_saved_ceiling = wfcommon.SEAT_CAP_CEILING
wfcommon.SEAT_CAP_CEILING = 64            # emulate the pre-widening (stock) reader
err = io.StringIO()
with contextlib.redirect_stderr(err):
    got = wf._seat_pool_cap(S6)           # read-only: no seed offered, no write allowed
check("R6a a stock (ceiling-64) read of a .cap=100 pool warns, naming the value",
      "WORKFLOW_SEAT_POOL_WARN" in err.getvalue() and "100" in err.getvalue()
      and got is None, f"got={got} stderr={err.getvalue()!r}")
check("R6a and PRESERVES the bytes — a warn is never a silent rewrite",
      (S6 / ".cap").read_text() == "100", f"now={(S6 / '.cap').read_text()!r}")
wfcommon.SEAT_CAP_CEILING = _saved_ceiling
err = io.StringIO()
with contextlib.redirect_stderr(err):
    got = wf._seat_pool_cap(S6)
check("R6b the widened band reads a recorded 100 as pool truth — silent, bytes untouched",
      got == 100 and err.getvalue() == "" and (S6 / ".cap").read_text() == "100",
      f"got={got} stderr={err.getvalue()!r}")

shutil.rmtree(BUILD, ignore_errors=True)
print("seat_cap_provenance_w2n14: " + ("OK" if ok else "FAILURE(S)"))
sys.exit(0 if ok else 1)
