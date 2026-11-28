#!/usr/bin/env python3
"""w2N-15 — ONE launcher law, the Apple-Silicon location in the candidates,
and spawn deaths that name the launcher they tried.

Defect: _hermes_bin was a door-local law and the runner re-resolved a missing
pin at boot with a second, WEAKER law (PATH which + bare fallback only). A
launchd/Finder-launched macOS backend whose CLI is the stock brew install
(/opt/homebrew/bin/hermes) resolved to a bare 'hermes', every node died typed
'launcher spawn failed', and the death named neither the launcher nor the
serving process's PATH/HOME — the docs taught neither precondition. macOS is a
supported boot path; this was its default fresh install.

Pinned here:
  L1-L3 law order: owner setting > HERMES_WF_HERMES_BIN > serving PATH,
  L4  install-location candidates consulted in order after a PATH miss,
  L5  the shipped candidate set carries /opt/homebrew/bin (plus the prior two),
  L6  the two user-local candidates (home .local/bin, runs-root sibling) are
      live law, home first;
  L7  bare 'hermes' is the last word only when everything else misses;
  L8  the door seam delegates — door and runner answer the SAME law;
  L9  runner boot re-resolve reaches the OPERATOR KNOBS (a missing pin + an
      empty PATH + a set HERMES_WF_HERMES_BIN spawns the env launcher — the
      weaker law died here: this is the collapse discriminator);
  L10 the launcher death names the launcher it tried.

stdlib-only serial script; prints PASS/FAIL lines; exit 0 = green.
"""
import importlib.util, json, os, shutil, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
BUILD = Path(tempfile.mkdtemp(prefix="launcher-w2n15-"))
(BUILD / "home").mkdir()

_spec = importlib.util.spec_from_file_location("hw_common_w2n15", ROOT / "wfcommon.py")
wfc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(wfc)

ok = True
def check(label, cond, detail=""):
    global ok
    print(("PASS " if cond else "FAIL ") + label + ("" if cond or not detail else f"  {detail}"))
    ok = ok and bool(cond)

_SENT = object()
def resolve(reader=None, which=_SENT, cands=_SENT, home=None, runs=None, env=_SENT):
    """Call wfc.hermes_bin with every host input under fixture control:
    reader -> the owner-settings answer (None = unset-final), which ->
    shutil.which's answer, cands -> the candidate tuple, home/runs -> the HOME
    and WF_RUNS_ROOT the local candidates resolve against, env ->
    HERMES_WF_HERMES_BIN. Omitted args are set to inert defaults."""
    old = {"reader": wfc._OWNER_SETTING_READER, "which": shutil.which,
           "cands": wfc.HERMES_BIN_CANDIDATES,
           "HOME": os.environ.get("HOME"), "WF_RUNS_ROOT": os.environ.get("WF_RUNS_ROOT"),
           "BIN": os.environ.get("HERMES_WF_HERMES_BIN")}
    try:
        wfc._OWNER_SETTING_READER = lambda k: reader
        if which is not _SENT:
            shutil.which = lambda *a, **k: which
        if cands is not _SENT:
            wfc.HERMES_BIN_CANDIDATES = cands
        if home is not None:
            os.environ["HOME"] = str(home)
        if runs is not None:
            os.environ["WF_RUNS_ROOT"] = str(runs)
        else:
            os.environ["WF_RUNS_ROOT"] = str(BUILD / "workflows")
        if env is _SENT:
            os.environ.pop("HERMES_WF_HERMES_BIN", None)
        elif env is not None:
            os.environ["HERMES_WF_HERMES_BIN"] = env
        return wfc.hermes_bin()
    finally:
        wfc._OWNER_SETTING_READER = old["reader"]
        shutil.which = old["which"]
        wfc.HERMES_BIN_CANDIDATES = old["cands"]
        for k, v in (("HOME", old["HOME"]), ("WF_RUNS_ROOT", old["WF_RUNS_ROOT"]),
                     ("HERMES_WF_HERMES_BIN", old["BIN"])):
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

def mkexe(p):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("#!/bin/sh\ntrue\n", encoding="utf-8")
    p.chmod(0o755)
    return p

owner = mkexe(BUILD / "owner" / "hermes")
envb = mkexe(BUILD / "envb" / "hermes")
whb = mkexe(BUILD / "whb" / "hermes")
c2 = mkexe(BUILD / "c" / "nested" / "hermes")          # second candidate hit
c1miss = BUILD / "c" / "gone" / "hermes"
homeA = BUILD / "homeA"
mkexe(homeA / ".local" / "bin" / "hermes")
runsB = BUILD / "runsB"
mkexe(runsB / ".local" / "bin" / "hermes")             # sibling under the runs root

# ---- L1-L3: knob order -------------------------------------------------------
got = resolve(reader=str(owner), env=str(envb), which=str(whb), cands=(c2,),
              home=homeA, runs=runsB / "workflows")
check("L1 owner settings.hermes_bin outranks every other channel", got == str(owner), f"got={got}")
got = resolve(reader=None, env=str(envb), which=str(whb), cands=(c2,),
              home=homeA, runs=runsB / "workflows")
check("L2 HERMES_WF_HERMES_BIN outranks PATH and candidates", got == str(envb), f"got={got}")
got = resolve(reader=None, env=None, which=str(whb), cands=(c2,),
              home=homeA, runs=runsB / "workflows")
check("L3 the SERVING process's PATH is consulted after the knobs", got == str(whb), f"got={got}")

# ---- L4/L5/L6/L7: candidates -------------------------------------------------
got = resolve(reader=None, env=None, which=None, cands=(c1miss, c2),
              home=BUILD / "home-empty", runs=BUILD / "runs-empty" / "workflows")
check("L4 after a PATH miss the candidates are consulted IN ORDER", got == str(c2), f"got={got}")
check("L5 the shipped set carries the stock Apple-Silicon location (the row's site: "
      "zero homebrew hits pre-fix) beside the prior two",
      all(Path(x) in wfc.HERMES_BIN_CANDIDATES for x in
          ("/usr/local/bin/hermes", "/opt/homebrew/bin/hermes", "/opt/hermes/bin/hermes")),
      f"cands={wfc.HERMES_BIN_CANDIDATES}")
got = resolve(reader=None, env=None, which=None, cands=(), home=homeA,
              runs=runsB / "workflows")
check("L6a ~/.local/bin/hermes is a live candidate and wins the sibling", got == str(homeA / ".local/bin/hermes"), f"got={got}")
empty_home = BUILD / "home-empty"; empty_home.mkdir()
got = resolve(reader=None, env=None, which=None, cands=(), home=empty_home,
              runs=runsB / "workflows")
check("L6b the runs root's sibling .local/bin is a live candidate", got == str(runsB / ".local/bin/hermes"), f"got={got}")
got = resolve(reader=None, env=None, which=None, cands=(), home=empty_home,
              runs=BUILD / "runs-empty" / "workflows")
check("L7 bare 'hermes' is the LAST word only when every channel misses", got == "hermes", f"got={got}")

# ---- L8: the door seam delegates (one law on both modules) -------------------
os.environ["HERMES_WF_HERMES_BIN"] = str(envb)
os.environ["HERMES_HOME"] = str(BUILD / "home")
_dspec = importlib.util.spec_from_file_location("hw_w2n15_door", ROOT / "__init__.py")
hw = importlib.util.module_from_spec(_dspec)
_dspec.loader.exec_module(hw)
check("L8 the door's _hermes_bin IS the wfcommon law (door and runner can no longer diverge)",
      hw._hermes_bin() == wfc.hermes_bin() == str(envb), f"door={hw._hermes_bin()}")
os.environ.pop("HERMES_WF_HERMES_BIN", None)

# ---- L9/L10: the runner's boot re-resolve rides the same law -----------------
def shim(name, marker):
    p = BUILD / "bins" / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(
        "#!" + sys.executable + "\n"
        "import json, os\n"
        'with open(os.environ["LAUNCH_LOG"], "a") as out:\n'
        "    out.write(" + repr(marker + "\n") + ")\n"
        'print("```json\\\\n" + json.dumps({"launcher": ' + repr(marker) + "}) + \"\\\\n```\")\n")
    p.chmod(0o755)
    return p

def boot(env_bin, pin, rid, path=""):
    run = BUILD / "bootwork" / rid
    run.mkdir(parents=True, exist_ok=True)
    (run / "graph.json").write_text(json.dumps(
        {"name": rid, "nodes": [{"id": "probe", "type": "agent", "goal": "echo"}]}))
    (run / "run.json").write_text(json.dumps(
        {"name": rid, "hermes_bin": pin, "concurrency": 1, "node_timeout": 10}))
    log = BUILD / "boot-launches.log"
    env = {k: os.environ[k] for k in ("TMPDIR", "SYSTEMROOT") if k in os.environ}
    env.update(HOME=str(BUILD / "home"), HERMES_HOME=str(BUILD / "home"),
               WF_RUNS_ROOT=str(BUILD / "bootwork"), WF_SEATS_DIR=str(BUILD / "bootseats"),
               WORKFLOW_MAX_SEATS="0", PATH=path, LAUNCH_LOG=str(log), PYTHONPATH=str(ROOT),
               HERMES_WF_HERMES_BIN=env_bin)
    p = subprocess.run([sys.executable, str(ROOT / "wf.py"), "run", rid],
                       cwd=ROOT, env=env, text=True, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, timeout=30)
    rec = json.loads((run / "nodes" / "probe.json").read_text())
    return rec, p.stdout

missing = str(BUILD / "install-moved" / "hermes")
rec, out = boot(str(shim("env-shim", "boot-env-shim")), missing, "w2n15b1")
check("L9 a missing pin re-resolves through the OPERATOR ENV at boot — the collapsed "
      "weaker law died exactly here",
      rec.get("status") == "done" and rec.get("output") == {"launcher": "boot-env-shim"},
      f"rec={ {k: rec.get(k) for k in ('status', 'error', 'output')} } out={out[:200]}")

rec, out = boot(str(BUILD / "nope-dir" / "hermes"), missing, "w2n15b2")
check("L10 the launcher death names the launcher it tried (the row: named neither PATH "
      "nor the serving process)",
      rec.get("status") == "failed" and rec.get("error_class") == "spawn"
      and "launcher spawn failed" in rec.get("error", "")
      and "launcher=" in rec.get("error", "")
      and str(BUILD / "nope-dir" / "hermes") in rec.get("error", ""),
      f"rec={ {k: rec.get(k) for k in ('status', 'error')} }")

shutil.rmtree(BUILD, ignore_errors=True)
print("launcher_resolution_w2n15: " + ("OK" if ok else "FAILURE(S)"))
sys.exit(0 if ok else 1)
