"""est-p6q54 sweep-c batch-24: direct contract pins for the eight zero-ref
wfcommon helpers at a6267430: `wfcommon.end_command_state`,
`wfcommon.end_command_timeout_s`, `wfcommon.end_command_argv`,
`wfcommon.end_command_engine`, `wfcommon.end_command_claim_path`,
`wfcommon.end_command_claims`, `wfcommon.end_command_claim_is_verdict` and
`wfcommon.end_command_call`.

Measured in the 292-public-function census of wfcommon.py vs tests/: 8 zero-ref
at a6267430, the whole zero-ref list (every one from the run-end command
feature, settings.end_command). Zero is the lowest possible count.

Pins: end_command_state maps done/stopped/partial through, maps failed and
crashed to "failed", and answers None for everything else (interrupted,
budget_exhausted, empty, None, unknown words, case-sensitive). end_command_timeout_s
reads WF_END_COMMAND_TIMEOUT_S: unset/blank/non-numeric answers END_COMMAND_TIMEOUT_S
(10.0); a numeric value is stripped and clamped to END_COMMAND_TIMEOUT_RANGE
(0.1..60.0). end_command_argv reads settings.end_command through owner_setting:
absent/None, empty string/list and whitespace answer (None, None) (off); a
string is shlex-split and never run through a shell, an unparsable string
answers (None, "settings.end_command is not a parsable command line: ...");
a list of strings is argv verbatim (a copy — caller mutation does not leak),
a non-string element answers "list must hold strings only"; any other type
answers "must be a string or a list of strings"; a blank first program answers
"has an empty program name". end_command_engine answers plugin_version's
major.minor when both leading parts are digits, else the literal "2.9".
end_command_claim_path builds <run>/end_command/<int(epoch)>-<state>.json from
facts.at (ISO, int-truncated; missing/unparseable falls back to time.time()),
state missing/None -> "end", and creates no directory. end_command_claims
answers [] when the dir is absent and otherwise the name-sorted "*.json"
entries only (.log/.lock/other suffixes ignored). end_command_claim_is_verdict
is False without a runner_exit.json or with a record whose reason is "stale"
or whose graph fingerprint is stale; else True only when the record's typed
outcome (or verdict_outcome(reason)) maps via end_command_state to facts.state
AND rec.at == facts.at (a legacy record without outcome classifies by reason;
outcome wins over reason; untyped prose and non-end outcomes like interrupted
are False). end_command_call runs only a pending/started claim (any other
phase or a missing claim returns the phase as-is, untouched); argv=None
resolves through end_command_argv (off leaves the claim pending; a malformed
setting settles failed with that error); otherwise it runs the command in
cwd=run, own session, the canonical facts payload on stdin, a timeout kill at
the clamped limit: rc 0 settles finished, a nonzero exit settles failed with
rc + "exit N", a spawn exception settles failed with "spawn: ...", a timeout
settles failed with "timeout after <T>s"; after a start, end_command.started
precedes the settled ".finished"/".failed" event (a malformed argv setting
settles failed with no started event — nothing ran); output lands in a .log
beside the claim capped at END_COMMAND_OUTPUT_CAP_B (16 KiB); attempts
increments per start.

Notice lives here, not in AGENTS.md: the docs hint-cap (test_docs_hint_cap_73c)
caps that file at 32,000 chars and any addition is born-red. Batch-23 house
shape, batch-3..23 precedent. Stdlib, serial, auto-discovered by
scripts/suite.py; zero production lines touched.
"""
import json
import os
import shutil
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + "/..")
import wfcommon as W

fails = 0


def check(label, cond, *_diagnostic):
    global fails
    print(("PASS " if cond else "FAIL ") + label)
    if not cond and _diagnostic:
        print("    diag:", repr(_diagnostic)[:400])
    fails += 0 if cond else 1


_TMP = tempfile.mkdtemp(prefix="wfb24-")

_saved_env = {k: os.environ.get(k) for k in ("WF_END_COMMAND_TIMEOUT_S", "HERMES_HOME")}


def _restore_env():
    for k, v in _saved_env.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


def _cfg_home(tag, value):
    """A fresh HERMES_HOME whose config.yaml carries settings.end_command=value
    (value is the python object; None writes empty settings)."""
    home = Path(_TMP) / ("home-" + tag)
    home.mkdir(parents=True, exist_ok=True)
    if value is None:
        body = "plugins:\n  entries:\n    hermes-workflows:\n      settings: {}\n"
    else:
        body = ("plugins:\n  entries:\n    hermes-workflows:\n      settings:\n"
                "        end_command: " + json.dumps(value) + "\n")
    (home / "config.yaml").write_text(body)
    return home


def _run_dir(name):
    r = Path(_TMP) / name
    (r / "nodes").mkdir(parents=True, exist_ok=True)
    (r / "graph.json").write_text(json.dumps({"name": name, "nodes": []}))
    return r


def _events(r):
    try:
        rows = [json.loads(x) for x in (r / "events.jsonl").read_text().splitlines()
                if x.strip()]
    except OSError:
        return []
    return [e for e in rows if str(e.get("event", "")).startswith("end_command")]


try:
    # ---- end_command_state --------------------------------------------------
    check(
        "end_command_state: done/stopped/partial pass through; failed/crashed -> failed; all else None",
        W.end_command_state("done") == "done"
        and W.end_command_state("stopped") == "stopped"
        and W.end_command_state("partial") == "partial"
        and W.end_command_state("failed") == "failed"
        and W.end_command_state("crashed") == "failed"
        and all(W.end_command_state(x) is None for x in (
            "interrupted", "budget_exhausted", "", None, "Done", "unknown", 7)),
    )

    # ---- end_command_timeout_s ----------------------------------------------
    os.environ.pop("WF_END_COMMAND_TIMEOUT_S", None)
    check(
        "end_command_timeout_s: unset answers END_COMMAND_TIMEOUT_S default 10.0",
        W.END_COMMAND_TIMEOUT_S == 10.0 and W.end_command_timeout_s() == 10.0,
    )
    got = {}
    for raw in ("", "   ", "abc", " 2.5 ", "0", "-5", "0.1", "60", "1000", "inf"):
        os.environ["WF_END_COMMAND_TIMEOUT_S"] = raw
        got[raw] = W.end_command_timeout_s()
    check(
        "end_command_timeout_s: numeric clamped to [0.1, 60.0]; blank/non-numeric -> default",
        got == {"": 10.0, "   ": 10.0, "abc": 10.0, " 2.5 ": 2.5, "0": 0.1, "-5": 0.1,
                "0.1": 0.1, "60": 60.0, "1000": 60.0, "inf": 60.0},
        got,
    )
    os.environ.pop("WF_END_COMMAND_TIMEOUT_S", None)

    # ---- end_command_argv ---------------------------------------------------
    bare = Path(_TMP) / "home-bare"
    bare.mkdir()
    os.environ["HERMES_HOME"] = str(bare)
    check("end_command_argv: no config.yaml -> (None, None) off",
          W.end_command_argv() == (None, None))

    cases = [
        ("none", None, (None, None)),
        ("str", "echo hi", (["echo", "hi"], None)),
        ("quoted", 'python3 -c "print(\'a b\')"', (["python3", "-c", "print('a b')"], None)),
        ("empty", "", (None, None)),
        ("blank", "   ", (None, None)),
        ("list", ["/bin/echo", "hi"], (["/bin/echo", "hi"], None)),
        ("emptylist", [], (None, None)),
    ]
    ok = True
    for tag, val, want in cases:
        os.environ["HERMES_HOME"] = str(_cfg_home(tag, val))
        res = W.end_command_argv()
        ok = ok and res == want
    check("end_command_argv: absent/off, string shlex-split, list verbatim, empty -> off", ok)

    os.environ["HERMES_HOME"] = str(_cfg_home("badq", "echo 'unterminated"))
    av, err = W.end_command_argv()
    check("end_command_argv: unparsable string -> (None, named error)",
          av is None and err.startswith("settings.end_command is not a parsable command line:"))

    os.environ["HERMES_HOME"] = str(_cfg_home("badlist", ["ok", 1]))
    check("end_command_argv: list with non-string element -> named error",
          W.end_command_argv() == (None, "settings.end_command list must hold strings only"))

    os.environ["HERMES_HOME"] = str(_cfg_home("intval", 42))
    check("end_command_argv: non-string/non-list type -> named error",
          W.end_command_argv() == (None, "settings.end_command must be a string or a list of strings"))
    os.environ["HERMES_HOME"] = str(_cfg_home("dictval", {"a": "b"}))
    check("end_command_argv: dict is not a command -> named error",
          W.end_command_argv() == (None, "settings.end_command must be a string or a list of strings"))

    os.environ["HERMES_HOME"] = str(_cfg_home("emptyprog", ["  ", "x"]))
    check("end_command_argv: blank first program -> named error",
          W.end_command_argv() == (None, "settings.end_command has an empty program name"))
    os.environ["HERMES_HOME"] = str(_cfg_home("emptystrprog", ["", "x"]))
    check("end_command_argv: empty-string first program -> named error",
          W.end_command_argv() == (None, "settings.end_command has an empty program name"))

    os.environ["HERMES_HOME"] = str(_cfg_home("copy", ["one", "two"]))
    av, err = W.end_command_argv()
    av.append("mut")
    av2, _ = W.end_command_argv()
    check("end_command_argv: the returned list is a copy (caller mutation does not leak)",
          err is None and av2 == ["one", "two"])

    # ---- end_command_engine -------------------------------------------------
    ver = W.plugin_version()
    want_engine = ".".join(ver.split(".")[:2])
    check("end_command_engine: this plugin's own major.minor from plugin.yaml",
          len(want_engine.split(".")) == 2
          and all(p.isdigit() for p in want_engine.split("."))
          and W.end_command_engine() == want_engine)
    orig_pv = W.plugin_version
    try:
        W.plugin_version = lambda: "x.y"
        f1 = W.end_command_engine()
        W.plugin_version = lambda: "3"
        f2 = W.end_command_engine()
        W.plugin_version = lambda: ""
        f3 = W.end_command_engine()
        W.plugin_version = lambda: "4.5.6"
        n1 = W.end_command_engine()
    finally:
        W.plugin_version = orig_pv
    check("end_command_engine: non-numeric or short version -> literal '2.9'; numeric -> major.minor",
          (f1, f2, f3, n1) == ("2.9", "2.9", "2.9", "4.5"), (f1, f2, f3, n1))
    check("end_command_engine: restored after probe", W.end_command_engine() == want_engine)

    # ---- end_command_claim_path ---------------------------------------------
    r_path = Path(_TMP) / "r-path"
    at = "2026-12-31T06:00:00+00:00"
    ep = int(datetime.fromisoformat(at).timestamp())
    p = W.end_command_claim_path(r_path, {"at": at, "state": "done"})
    check("end_command_claim_path: <run>/end_command/<int(epoch)>-<state>.json; no dir created",
          p == r_path / "end_command" / f"{ep}-done.json"
          and not p.parent.exists())
    p2 = W.end_command_claim_path(r_path, {"at": "2026-12-31T06:00:00.900+00:00", "state": "done"})
    check("end_command_claim_path: epoch is int-truncated (sub-second dropped)",
          p2 == p, p2.name)
    check("end_command_claim_path: state missing or None -> 'end'",
          W.end_command_claim_path(r_path, {"at": at}).name == f"{ep}-end.json"
          and W.end_command_claim_path(r_path, {"at": at, "state": None}).name == f"{ep}-end.json")
    t0 = int(time.time())
    p3 = W.end_command_claim_path(r_path, {"at": "not-a-date", "state": "failed"})
    p4 = W.end_command_claim_path(r_path, {"state": "stopped"})
    t1 = int(time.time())
    check("end_command_claim_path: unparseable/missing at falls back to time.time()",
          p3.parent == r_path / "end_command" and p3.name.endswith("-failed.json")
          and p4.name.endswith("-stopped.json")
          and t0 <= int(p3.name.split("-")[0]) <= t1
          and t0 <= int(p4.name.split("-")[0]) <= t1,
          (p3.name, p4.name))

    # ---- end_command_claims -------------------------------------------------
    r_claims = Path(_TMP) / "r-claims"
    check("end_command_claims: missing dir -> []", W.end_command_claims(r_claims) == [])
    d = r_claims / "end_command"
    d.mkdir(parents=True)
    check("end_command_claims: empty dir -> []", W.end_command_claims(r_claims) == [])
    for name in ("1700000002-failed.json", "1700000000-done.json", "1700000001-done.log",
                 ".lock", "notes.txt", "1700000010-stopped.json"):
        (d / name).write_text("{}")
    got = W.end_command_claims(r_claims)
    check("end_command_claims: name-sorted *.json entries only, other suffixes ignored",
          got == [d / "1700000000-done.json", d / "1700000002-failed.json",
                  d / "1700000010-stopped.json"], [x.name for x in got])
    (d / "9-done.json").write_text("{}")
    (d / "10-done.json").write_text("{}")
    names = [x.name for x in W.end_command_claims(r_claims)]
    check("end_command_claims: plain lexical (name) order, not numeric",
          names[:2] == ["10-done.json", "1700000000-done.json"] and names[-1] == "9-done.json",
          names)

    # ---- end_command_claim_is_verdict ---------------------------------------
    graph = {"name": "g", "nodes": [{"id": "n", "type": "agent", "goal": "x"}]}
    r_v = _run_dir("r-verdict")
    (r_v / "graph.json").write_text(json.dumps(graph))
    check("end_command_claim_is_verdict: no runner_exit.json -> False",
          W.end_command_claim_is_verdict(r_v, {"state": "done", "at": "2026-12-31T06:00:00+00:00"}) is False)

    rec = W.runner_exit_record("done", graph)
    at_v = rec["at"]
    W.write_runner_exit_record(r_v, rec)
    check("end_command_claim_is_verdict: typed done verdict with matching state+at -> True",
          W.end_command_claim_is_verdict(r_v, {"state": "done", "at": at_v}) is True)
    check("end_command_claim_is_verdict: state or at mismatch -> False",
          W.end_command_claim_is_verdict(r_v, {"state": "failed", "at": at_v}) is False
          and W.end_command_claim_is_verdict(r_v, {"state": "done", "at": "2099-01-01T00:00:00+00:00"}) is False
          and W.end_command_claim_is_verdict(r_v, {"fallback_to": at_v}) is False
          and W.end_command_claim_is_verdict(r_v, {"state": "done"}) is False)

    fp = W.graph_fingerprint(graph)
    W.write_runner_exit_record(r_v, {
        "reason": "done", "at": "2026-12-31T06:00:00+00:00",
        "graph_fingerprint": fp, "fp_rule_version": W.FP_RULE_VERSION})
    check("end_command_claim_is_verdict: a legacy record without outcome classifies by reason",
          W.end_command_claim_is_verdict(r_v, {"state": "done", "at": "2026-12-31T06:00:00+00:00"}) is True)

    W.write_runner_exit_record(r_v, {
        "reason": "done", "outcome": "failed", "at": "2026-12-31T06:00:00+00:00",
        "graph_fingerprint": fp, "fp_rule_version": W.FP_RULE_VERSION})
    check("end_command_claim_is_verdict: typed outcome wins over the prose reason",
          W.end_command_claim_is_verdict(r_v, {"state": "failed", "at": "2026-12-31T06:00:00+00:00"}) is True
          and W.end_command_claim_is_verdict(r_v, {"state": "done", "at": "2026-12-31T06:00:00+00:00"}) is False)

    W.write_runner_exit_record(r_v, {
        "reason": "budget_exhausted", "at": "2026-12-31T06:00:00+00:00",
        "graph_fingerprint": fp, "fp_rule_version": W.FP_RULE_VERSION})
    check("end_command_claim_is_verdict: budget_exhausted classifies as partial",
          W.end_command_claim_is_verdict(r_v, {"state": "partial", "at": "2026-12-31T06:00:00+00:00"}) is True
          and W.end_command_claim_is_verdict(r_v, {"state": "failed", "at": "2026-12-31T06:00:00+00:00"}) is False)

    W.write_runner_exit_record(r_v, {
        "reason": "some untyped prose", "at": "2026-12-31T06:00:00+00:00",
        "graph_fingerprint": fp, "fp_rule_version": W.FP_RULE_VERSION})
    check("end_command_claim_is_verdict: untyped prose claims nothing -> False",
          W.end_command_claim_is_verdict(r_v, {"state": "done", "at": "2026-12-31T06:00:00+00:00"}) is False
          and W.end_command_claim_is_verdict(r_v, {"state": "failed", "at": "2026-12-31T06:00:00+00:00"}) is False)

    rec_i = W.runner_exit_record("interrupted: killed by operator", graph)
    W.write_runner_exit_record(r_v, rec_i)
    check("end_command_claim_is_verdict: an interrupted outcome is not an end -> False",
          W.end_command_claim_is_verdict(r_v, {"state": "interrupted", "at": rec_i["at"]}) is False
          and W.end_command_claim_is_verdict(r_v, {"state": "failed", "at": rec_i["at"]}) is False)

    W.write_runner_exit_record(r_v, {
        "reason": "done", "at": "2026-12-31T06:00:00+00:00",
        "graph_fingerprint": W.graph_fingerprint({"nodes": [{"id": "other", "goal": "y"}]}),
        "fp_rule_version": W.FP_RULE_VERSION})
    check("end_command_claim_is_verdict: a fingerprint-stale record is not a verdict -> False",
          W.end_command_claim_is_verdict(r_v, {"state": "done", "at": "2026-12-31T06:00:00+00:00"}) is False)

    W.write_runner_exit_record(r_v, {
        "reason": "stale", "outcome": "done", "at": "2026-12-31T06:00:00+00:00",
        "graph_fingerprint": fp, "fp_rule_version": W.FP_RULE_VERSION})
    check("end_command_claim_is_verdict: a record whose reason is 'stale' -> False",
          W.end_command_claim_is_verdict(r_v, {"state": "done", "at": "2026-12-31T06:00:00+00:00"}) is False)

    # ---- end_command_call ---------------------------------------------------
    os.environ["HERMES_HOME"] = str(_cfg_home("off", None))

    r_g = _run_dir("call-guard")
    facts_g = W.end_command_facts(r_g, "done", "2026-12-31T06:00:00+00:00")
    cp_g = W.end_command_claim_write(r_g, facts_g)
    rec_g = W.jload(cp_g)
    rec_g["phase"] = "finished"
    cp_g.write_text(json.dumps(rec_g))
    marker = Path(_TMP) / "guard-marker"
    out = W.end_command_call(r_g, cp_g,
                             argv=[sys.executable, "-c",
                                   "import sys; open(sys.argv[1], 'w').write('x')", str(marker)])
    check("end_command_call: a settled claim returns its phase untouched (no spawn, no event)",
          out == "finished" and not marker.exists() and _events(r_g) == []
          and W.jload(cp_g) == rec_g)

    r_m = _run_dir("call-missing")
    cp_m = r_m / "end_command" / "nope.json"
    out = W.end_command_call(r_m, cp_m, argv=[sys.executable, "-c", "pass"])
    check("end_command_call: a missing claim returns None and creates nothing",
          out is None and not cp_m.exists() and _events(r_m) == [])

    r_e = _run_dir("call-emptyclaim")
    cp_e = r_e / "end_command" / "000-empty.json"
    cp_e.parent.mkdir(parents=True)
    cp_e.write_text("{}")
    out = W.end_command_call(r_e, cp_e, argv=[sys.executable, "-c", "pass"])
    check("end_command_call: a claim with no phase returns None untouched",
          out is None and W.jload(cp_e) == {} and _events(r_e) == [])

    r_ok = _run_dir("call-ok")
    facts = W.end_command_facts(r_ok, "done", "2026-12-31T06:00:00+00:00")
    cp = W.end_command_claim_write(r_ok, facts)
    payload = W.end_command_payload(facts)
    cmd = ("import os, sys; data = sys.stdin.read(); "
           "print('got:' + data.strip()); print('sid', os.getsid(0)); print('cwd', os.getcwd())")
    out = W.end_command_call(r_ok, cp, argv=[sys.executable, "-c", cmd])
    rec = W.jload(cp)
    evs = _events(r_ok)
    log_text = cp.with_suffix(".log").read_text()
    lines = log_text.splitlines()
    check("end_command_call: rc 0 settles finished, rc 0, no error, attempts 1, timestamps + ms",
          out == "finished" and rec.get("phase") == "finished" and rec.get("rc") == 0
          and rec.get("error") is None and rec.get("attempts") == 1
          and isinstance(rec.get("ms"), int) and rec["ms"] >= 0
          and bool(rec.get("started_at")) and bool(rec.get("finished_at"))
          and rec.get("facts") == facts, rec)
    check("end_command_call: events are end_command.started then end_command.finished with facts fields",
          [e.get("event") for e in evs] == ["end_command.started", "end_command.finished"]
          and evs[0].get("state") == "done" and evs[0].get("at") == facts["at"]
          and evs[1].get("rc") == 0 and evs[1].get("error") is None
          and isinstance(evs[1].get("ms"), int), evs)
    check("end_command_call: the canonical facts payload arrives on stdin",
          lines[0] == "got:" + payload.decode().strip()
          and json.loads(lines[0][4:]) == facts)
    check("end_command_call: the child runs in its own session and cwd=run",
          int(lines[1].split()[1]) != os.getsid(0)
          and Path(lines[2][4:]).resolve() == r_ok.resolve(), lines)
    check("end_command_call: output lands in <claim>.log beside the claim",
          cp.with_suffix(".log").exists()
          and cp.with_suffix(".log").parent == cp.parent)

    r_rc = _run_dir("call-rc3")
    facts_rc = W.end_command_facts(r_rc, "failed", "2026-12-31T06:00:00+00:00")
    cp_rc = W.end_command_claim_write(r_rc, facts_rc)
    out = W.end_command_call(r_rc, cp_rc,
                             argv=[sys.executable, "-c",
                                   "import sys; sys.stderr.write('no\\n'); sys.exit(3)"])
    rec_rc = W.jload(cp_rc)
    evs_rc = _events(r_rc)
    check("end_command_call: nonzero exit settles failed with rc and 'exit N'",
          out == "failed" and rec_rc.get("phase") == "failed" and rec_rc.get("rc") == 3
          and rec_rc.get("error") == "exit 3"
          and [e.get("event") for e in evs_rc] == ["end_command.started", "end_command.failed"]
          and evs_rc[1].get("rc") == 3, rec_rc)
    check("end_command_call: stderr is merged into the claim's .log",
          cp_rc.with_suffix(".log").read_text() == "no\n")

    r_sp = _run_dir("call-spawn")
    facts_sp = W.end_command_facts(r_sp, "done", "2026-12-31T06:00:00+00:00")
    cp_sp = W.end_command_claim_write(r_sp, facts_sp)
    out = W.end_command_call(r_sp, cp_sp, argv=["/nonexistent/wf-b24-no-such-program"])
    rec_sp = W.jload(cp_sp)
    check("end_command_call: spawn failure settles failed with 'spawn: ...' and rc None",
          out == "failed" and rec_sp.get("phase") == "failed" and rec_sp.get("rc") is None
          and str(rec_sp.get("error")).startswith("spawn: ")
          and isinstance(rec_sp.get("ms"), int))
    check("end_command_call: spawn failure still logs the failed event",
          [e.get("event") for e in _events(r_sp)] == ["end_command.started", "end_command.failed"])

    os.environ["WF_END_COMMAND_TIMEOUT_S"] = "0.1"
    r_to = _run_dir("call-timeout")
    facts_to = W.end_command_facts(r_to, "done", "2026-12-31T06:00:00+00:00")
    cp_to = W.end_command_claim_write(r_to, facts_to)
    t0 = time.monotonic()
    out = W.end_command_call(r_to, cp_to,
                             argv=[sys.executable, "-c", "import time; time.sleep(5); print('late')"])
    elapsed = time.monotonic() - t0
    rec_to = W.jload(cp_to)
    os.environ.pop("WF_END_COMMAND_TIMEOUT_S", None)
    check("end_command_call: timeout kills the command at the clamped limit and settles failed",
          out == "failed" and rec_to.get("phase") == "failed" and rec_to.get("rc") is None
          and rec_to.get("error") == "timeout after 0.1s" and elapsed < 4.0,
          (rec_to, round(elapsed, 2)))
    check("end_command_call: timeout logs the failed event",
          [e.get("event") for e in _events(r_to)] == ["end_command.started", "end_command.failed"])

    r_off = _run_dir("call-off")
    facts_off = W.end_command_facts(r_off, "done", "2026-12-31T06:00:00+00:00")
    cp_off = W.end_command_claim_write(r_off, facts_off)
    out = W.end_command_call(r_off, cp_off)
    check("end_command_call: argv=None with off setting returns 'off' and leaves the claim pending",
          out == "off" and W.jload(cp_off) == {"version": 1, "facts": facts_off,
                                                 "phase": "pending", "attempts": 0}
          and _events(r_off) == [])

    os.environ["HERMES_HOME"] = str(_cfg_home(
        "cfgset", [sys.executable, "-c", "import sys; print('cfg:' + sys.stdin.read().strip())"]))
    r_cfg = _run_dir("call-cfg")
    facts_cfg = W.end_command_facts(r_cfg, "done", "2026-12-31T06:00:00+00:00")
    cp_cfg = W.end_command_claim_write(r_cfg, facts_cfg)
    out = W.end_command_call(r_cfg, cp_cfg)
    log_cfg = cp_cfg.with_suffix(".log").read_text() if cp_cfg.with_suffix(".log").exists() else ""
    check("end_command_call: argv=None resolves the setting and runs it to finished",
          out == "finished" and W.jload(cp_cfg).get("phase") == "finished"
          and log_cfg.startswith("cfg:") and json.loads(log_cfg[4:]) == facts_cfg,
          log_cfg[:120])

    os.environ["HERMES_HOME"] = str(_cfg_home("cfgbad", "echo 'unterminated"))
    r_bad = _run_dir("call-cfgbad")
    facts_bad = W.end_command_facts(r_bad, "done", "2026-12-31T06:00:00+00:00")
    cp_bad = W.end_command_claim_write(r_bad, facts_bad)
    out = W.end_command_call(r_bad, cp_bad)
    rec_bad = W.jload(cp_bad)
    check("end_command_call: argv=None with malformed setting settles failed with that error, rc None, ms 0",
          out == "failed" and rec_bad.get("phase") == "failed" and rec_bad.get("rc") is None
          and str(rec_bad.get("error")).startswith(
              "settings.end_command is not a parsable command line:")
          and rec_bad.get("ms") == 0
          and [e.get("event") for e in _events(r_bad)] == ["end_command.failed"],
          rec_bad)

    r_at = _run_dir("call-attempts")
    facts_at = W.end_command_facts(r_at, "done", "2026-12-31T06:00:00+00:00")
    cp_at = W.end_command_claim_write(r_at, facts_at)
    rec_at = W.jload(cp_at)
    rec_at["phase"] = "started"
    rec_at["attempts"] = 2
    cp_at.write_text(json.dumps(rec_at))
    out = W.end_command_call(r_at, cp_at, argv=[sys.executable, "-c", "pass"])
    rec_at2 = W.jload(cp_at)
    check("end_command_call: a 'started' claim is retried and attempts increments",
          out == "finished" and rec_at2.get("attempts") == 3
          and rec_at2.get("phase") == "finished", rec_at2)

    r_big = _run_dir("call-big")
    facts_big = W.end_command_facts(r_big, "done", "2026-12-31T06:00:00+00:00")
    cp_big = W.end_command_claim_write(r_big, facts_big)
    out = W.end_command_call(r_big, cp_big,
                             argv=[sys.executable, "-c", "print('x' * 20000)"])
    big_log = cp_big.with_suffix(".log").read_text()
    check("end_command_call: .log output is capped at END_COMMAND_OUTPUT_CAP_B (16 KiB)",
          out == "finished" and W.END_COMMAND_OUTPUT_CAP_B == 16 * 1024
          and len(big_log) == W.END_COMMAND_OUTPUT_CAP_B and set(big_log) == {"x"},
          len(big_log))
finally:
    _restore_env()
    shutil.rmtree(_TMP, ignore_errors=True)

print("OK: %d failure(s)" % fails)
sys.exit(1 if fails else 0)
