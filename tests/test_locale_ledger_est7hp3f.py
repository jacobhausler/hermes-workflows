#!/usr/bin/env python3
"""est-7hp3f — the ledger trio (wake.jsonl, events.jsonl, notice_drop.json) is
locale-proof: every writer/reader of an evidence file names encoding="utf-8".

Premise (hermes-workflows#824 adversary at head 2b1fe2df): wf.py opened the
wake ledger with the default (locale) encoding while writing
json.dumps(..., ensure_ascii=False). Under LC_ALL=C PYTHONUTF8=0
PYTHONCOERCECLOCALE=0 an em-dash wake text made the append raise
UnicodeEncodeError -> the OSError arm returned False and the row was silently
LOST (record-failed; no delivery evidence). #824 cures the disposition lie
(the never-raises report can no longer relabel an accepted delivery); THIS row
cures the loss itself: the row persists regardless of locale. Read side too:
a locale decode of a UTF-8 row either raises (fail-open readers answer
"nothing happened" — a lying read) or mojibakes under errors="replace"
(respawn preamble / crash_gen scans).

Shape: subprocesses under the exact probe env (the interpreter's codec is
fixed at startup, so an in-process env patch proves nothing). RED at base:
probe A dies with "append=False"; every other probe rides the same base-line
failure or answers from a mangled/lost ledger. UTF-8 leg guards no regression.
"""
import json, os, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent

fails = total = 0
def check(name, ok, detail=""):
    global fails, total
    total += 1
    if ok is not True:
        fails += 1
    print(("PASS " if ok is True else "FAIL " + name) + (f" :: {detail[:300]}" if detail and ok is not True else ""), flush=True)

EMDASH = "\u2014"

CHILD = r'''
import json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import wf, wfcommon
run = Path(sys.argv[2])
out = {}

def probe(name, fn):
    try:
        out[name] = fn()
    except Exception as e:
        out[name] = "EXC:" + type(e).__name__ + ":" + str(e)[:120]

# A. the loss itself: wake-ledger append carrying the em-dash (redaction
# passes caller text through, so `text` is the realistic carrier)
def a():
    return wf._wake_append(run, {"event": "run.done", "id": "i-1", "delivered": True,
                                 "text": "run finished " + chr(0x2014) + " all green"})
probe("append", a)

# B. the read side of those rows: a locale decode would fail-open to
# zero rows (a lying read) where a UTF-8 decode sees the delivered id
# settle and the delivered=False attempt stay open (the settle law).
def b():
    wf._wake_append(run, {"event": "run.failed", "id": "i-2", "delivered": False,
                          "text": "ladder " + chr(0x2014) + " retryable"})
    rows, settled = wf._wake_ledger_read(run)
    return [len(rows), sorted(settled)]
probe("ledger_read", b)

# C. crash_gen fallback counts run.failed attempts through the same file
def c():
    n = 0
    for l in (run / "wake.jsonl").read_text(encoding="utf-8").splitlines():
        try:
            rec = json.loads(l)
        except Exception:
            continue
        if isinstance(rec, dict) and rec.get("event") == "run.failed":
            n += 1
    return n
probe("failed_count", c)

# D. _wake_rev counts amendments through events.jsonl (writer already UTF-8;
# the raw reader was the locale leg)
def d():
    wfcommon.append_event(run, "graph.amended", note="gate " + chr(0x2014) + " reworded")
    wfcommon.append_event(run, "other.event")
    return wf._wake_rev(run)
probe("wake_rev", d)

# E. the miss marker: writer used ensure_ascii=False + locale codec; readers
# ride jload (locale decode before the fix)
def e():
    rec = {"id": "tid-1", "error": "HTTP 500 " + chr(0x2014) + " upstream",
           "error_class": "transport"}
    wf._notice_miss(run, "owner.wake", rec, deferred=True)
    wf._notice_settle(run, "tid-1")
    settled_rows = json.loads((run / "notice_drop.json").read_bytes().decode("utf-8"))["rows"]
    wf._notice_miss(run, "owner.wake", {"id": "tid-2",
                                        "error": "gave up " + chr(0x2014)},
                    deferred=False)
    return [wf._notice_drop_suffix(run), settled_rows[0]["outcome"]]
probe("notice", e)

# F. shared JSON read shape: a UTF-8 file with non-ASCII must decode, not
# silently default
def f():
    p = run / "manifest.json"
    p.write_text(json.dumps({"title": "hold " + chr(0x2014) + " gate"}), encoding="utf-8")
    return wfcommon.jload(p, {})
probe("jload", f)

# G. the events row-iterator must see the em-dash line intact
def g():
    return [ev.get("note") for ev in wfcommon.iter_event_rows(run)
            if ev.get("event") == "graph.amended"]
probe("iter_rows", g)

# stdout is itself locale-coded: hand the result over a UTF-8-named file.
(run / "child_result.json").write_text(json.dumps(out, ensure_ascii=False),
                                       encoding="utf-8")
'''

def run_child(env_extra, tmp):
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"),
           "HOME": tmp, "TMPDIR": tmp}
    env.update(env_extra)
    r = subprocess.run([sys.executable, "-c", CHILD, str(ROOT), tmp],
                       env=env, capture_output=True, text=True, timeout=120)
    res = Path(tmp, "child_result.json")
    if not res.exists():
        return None, r.stderr
    return json.loads(res.read_bytes().decode("utf-8")), r.stderr

BASES = {
    "C-locale": {"LC_ALL": "C", "LANG": "C", "PYTHONUTF8": "0",
                 "PYTHONCOERCECLOCALE": "0"},
    "UTF-8": {"LC_ALL": "C.UTF-8", "LANG": "C.UTF-8"},
}

for label, env_extra in BASES.items():
    with tempfile.TemporaryDirectory() as tmp:
        out, err = run_child(env_extra, tmp)
        if out is None:
            check(f"[{label}] child ran", False, err)
            continue
        check(f"[{label}] wake append persists the em-dash row",
              out["append"] is True, repr(out["append"]))
        check(f"[{label}] wake ledger read sees 2 rows / settles the delivered id only",
              out["ledger_read"] == [2, ["i-1"]], repr(out["ledger_read"]))
        check(f"[{label}] crash_gen scan counts the run.failed row",
              out["failed_count"] == 1, repr(out["failed_count"]))
        check(f"[{label}] _wake_rev counts the amended event",
              out["wake_rev"] == 1, repr(out["wake_rev"]))
        check(f"[{label}] miss marker: settle then drop, suffix names the drop",
              out["notice"][0] == " notice_drop=transport" and out["notice"][1] == "delivered",
              repr(out["notice"]))
        check(f"[{label}] jload decodes a UTF-8 file (no silent default)",
              out["jload"] == {"title": f"hold {EMDASH} gate"}, repr(out["jload"]))
        check(f"[{label}] events iterator sees the em-dash note intact",
              out["iter_rows"] == [f"gate {EMDASH} reworded"], repr(out["iter_rows"]))
        # byte-level truth: the ledger on disk carries the raw UTF-8 em-dash,
        # not an escape (the writer ran ensure_ascii=False under a C codec)
        raw = Path(tmp, "wake.jsonl").read_bytes()
        check(f"[{label}] wake.jsonl on disk holds raw UTF-8 bytes",
              EMDASH.encode("utf-8") in raw and b"\\u2014" not in raw,
              raw[:80].hex())

print(f"\n{total - fails}/{total} checks passed")
sys.exit(1 if fails else 0)
