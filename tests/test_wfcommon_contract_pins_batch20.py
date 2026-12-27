"""est-pwuzo sweep-c: batch-20 direct contract pins for five zero-ref wfcommon
helpers: `wfcommon.wake_http_endpoint`, `wfcommon.read_only_profile_errors`,
`wfcommon.held_since`, `wfcommon.sweep_undelivered_steer` and
`wfcommon.session_turn_states`.

Measured ZERO direct test references in the 280-public-function census of
wfcommon.py vs tests/ (8 zero-ref at 0546f4a6, after batch-19 pinned
runs_root_overridden + run_launch_home + admission_broker_ledger_path +
exec_approval_ok + turn_cancel_settle).

Pins: wake_http_endpoint answers the WF_WAKE_SINK_PORT sidecar rung
(http://127.0.0.1:<port>/wake, empty key, X-Hermes-Session-Id) when set,
else the expanded config.yaml platforms.api_server host/port/key (0.0.0.0,
:: and * become 127.0.0.1, an IPv6 host is bracketed), with API_SERVER_HOST/
PORT/KEY env fallbacks below config; a non-integer port or a missing key
answers None. read_only_profile_errors checks only agent nodes whose
read_only is True and whose profile name is well-formed with an existing
config.yaml (other rows belong to profile_errors): a target config that
does not list hermes-workflows in plugins.enabled, disables it via
plugins.entries, or does not parse answers one read_only row with the
read_only_unsupported reason. held_since answers the held face's since
epoch only when gates/<id>.held.json carries a _def matching the recomputed
efp for the gate def (legacy records without fp_rule_version accepted) and
a non-negative finite real since; absent, malformed, stale-def and
bad-since faces all answer None. sweep_undelivered_steer reports each
addressed inbox line (matching run name, attempt, 32-hex steer_line_id,
optional node/index/spawn_title filters) once as steer.not_delivered when
no steer.delivered/steer.not_delivered event already covers it — kill
lines, non-str text, wrong run_id, missing attempt and malformed lids are
skipped; it returns the emitted count, a second pass emits 0 and it never
raises. session_turn_states reads state.db read-only: runtime_generation
moved -> moved, ended_at or a terminal admission/worker row at the
followed generation -> done, a live admission/worker row -> live, anything
else -> unknown; junk/boolean/absent entries are dropped, and a missing db
or empty input answers {}.

Notice lives here, not in AGENTS.md: the docs hint-cap (test_docs_hint_cap_73c)
caps that file at 32,000 chars and any addition is born-red. Batch-19 house
shape, batch-3..19 precedent. Stdlib, serial, auto-discovered by
scripts/suite.py; zero production lines touched.
"""
import json
import os
import shutil
import sqlite3
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + "/..")
import wfcommon as W

fails = 0


def check(label, cond):
    global fails
    print(("PASS " if cond else "FAIL ") + label)
    fails += 0 if cond else 1


_TMP = tempfile.mkdtemp(prefix="wfb20-")

_saved_env = {k: os.environ.get(k) for k in (
    "WF_WAKE_SINK_PORT", "HERMES_HOME", "API_SERVER_HOST", "API_SERVER_PORT",
    "API_SERVER_KEY")}


def _restore_env():
    for k, v in _saved_env.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


try:
    # ---- wake_http_endpoint --------------------------------------------------
    home = os.path.join(_TMP, "home-wake")
    os.makedirs(home)
    os.environ["HERMES_HOME"] = home
    for k in ("API_SERVER_HOST", "API_SERVER_PORT", "API_SERVER_KEY",
              "WF_WAKE_SINK_PORT"):
        os.environ.pop(k, None)
    cfgp = os.path.join(home, "config.yaml")
    with open(cfgp, "w", encoding="utf-8") as f:
        f.write("platforms:\n  api_server:\n    host: 0.0.0.0\n    port: 9000\n"
                "    key: cfgkey\n")
    os.environ["WF_WAKE_SINK_PORT"] = "7777"
    check(
        "wake_http_endpoint: WF_WAKE_SINK_PORT is the sidecar rung (empty key, loopback, /wake)",
        W.wake_http_endpoint() == ("http://127.0.0.1:7777/wake", "", "X-Hermes-Session-Id"),
    )
    os.environ["WF_WAKE_SINK_PORT"] = " 9001 "
    check(
        "wake_http_endpoint: the sink port is stripped and wins over any config",
        W.wake_http_endpoint() == ("http://127.0.0.1:9001/wake", "", "X-Hermes-Session-Id"),
    )
    os.environ["WF_WAKE_SINK_PORT"] = ""
    check(
        "wake_http_endpoint: config host 0.0.0.0 maps to 127.0.0.1 on /v1/chat/completions",
        W.wake_http_endpoint() == ("http://127.0.0.1:9000/v1/chat/completions",
                                   "cfgkey", "X-Hermes-Session-Id"),
    )
    with open(cfgp, "w", encoding="utf-8") as f:
        f.write("platforms:\n  api_server:\n    host: '::1'\n    port: 9000\n"
                "    key: k\n")
    check(
        "wake_http_endpoint: an IPv6 API host is bracketed",
        W.wake_http_endpoint() == ("http://[::1]:9000/v1/chat/completions", "k",
                                   "X-Hermes-Session-Id"),
    )
    with open(cfgp, "w", encoding="utf-8") as f:
        f.write("platforms:\n  api_server:\n    host: localhost\n    port: 8123\n"
                "    key: cfgkey\n")
    os.environ["API_SERVER_HOST"] = "envhost"
    os.environ["API_SERVER_PORT"] = "1"
    os.environ["API_SERVER_KEY"] = "envkey"
    check(
        "wake_http_endpoint: config host/port/key take precedence over API_SERVER_* env",
        W.wake_http_endpoint() == ("http://localhost:8123/v1/chat/completions",
                                   "cfgkey", "X-Hermes-Session-Id"),
    )
    with open(cfgp, "w", encoding="utf-8") as f:
        f.write("platforms:\n  api_server:\n    host: localhost\n    port: 8123\n")
    check(
        "wake_http_endpoint: a config without a key falls back to API_SERVER_KEY and the env port",
        W.wake_http_endpoint() == ("http://localhost:8123/v1/chat/completions",
                                   "envkey", "X-Hermes-Session-Id"),
    )
    os.remove(cfgp)
    check(
        "wake_http_endpoint: with no config it reads API_SERVER_HOST/PORT/KEY",
        W.wake_http_endpoint() == ("http://envhost:1/v1/chat/completions", "envkey",
                                   "X-Hermes-Session-Id"),
    )
    os.environ.pop("API_SERVER_KEY", None)
    check(
        "wake_http_endpoint: no key anywhere answers None (core refuses keyless continuation)",
        W.wake_http_endpoint() is None,
    )
    os.environ["API_SERVER_KEY"] = "envkey"
    os.environ["API_SERVER_PORT"] = "notanint"
    check(
        "wake_http_endpoint: a non-integer port answers None",
        W.wake_http_endpoint() is None,
    )
    with open(cfgp, "w", encoding="utf-8") as f:
        f.write("platforms:\n  api_server:\n    host: '*'\n    port: 8642\n"
                "    key: k\n")
    os.environ.pop("API_SERVER_PORT", None)
    os.environ["API_SERVER_HOST"] = "envhost"
    check(
        "wake_http_endpoint: a '*' host maps to 127.0.0.1 and config port wins",
        W.wake_http_endpoint() == ("http://127.0.0.1:8642/v1/chat/completions", "k",
                                   "X-Hermes-Session-Id"),
    )
    _restore_env()

    # ---- read_only_profile_errors -------------------------------------------
    profs = os.path.join(_TMP, "profiles")
    os.makedirs(profs)

    def _prof(name, text):
        d = os.path.join(profs, name)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "config.yaml"), "w", encoding="utf-8") as fh:
            fh.write(text)

    _prof("good", "plugins:\n  enabled:\n    - hermes-workflows\n")
    _prof("good2", "plugins:\n  enabled:\n    - hermes-workflows\n  entries:\n"
                   "    hermes-workflows:\n      enabled: true\n")
    _prof("off", "plugins:\n  enabled:\n    - other-plugin\n")
    _prof("dis", "plugins:\n  enabled:\n    - hermes-workflows\n  entries:\n"
                 "    hermes-workflows:\n      enabled: false\n")
    _prof("bad", "{not yaml: [")
    ro_nodes = [
        {"id": "n1", "type": "agent", "read_only": True, "profile": "good"},
        {"id": "n2", "type": "agent", "read_only": True, "profile": "off"},
        {"id": "n3", "type": "agent", "read_only": True, "profile": "dis"},
        {"id": "n4", "type": "agent", "read_only": True, "profile": "bad"},
        {"id": "n5", "type": "agent", "read_only": True, "profile": "missing"},
        {"id": "n6", "type": "agent", "read_only": False, "profile": "off"},
        {"id": "n7", "type": "gate", "read_only": True, "profile": "off"},
        {"id": "n8", "type": "agent", "read_only": True, "profile": "../escape"},
        {"id": "n9", "type": "agent", "read_only": True},
        {"id": "n0", "type": "agent", "read_only": True, "profile": "good2"},
        "junk",
    ]
    errs = W.read_only_profile_errors(ro_nodes, profiles_dir=profs)
    check(
        "read_only_profile_errors: exactly the off/dis/bad profiles answer one row each",
        [e.get("node") for e in errs] == ["n2", "n3", "n4"],
    )
    check(
        "read_only_profile_errors: every row is field=read_only with the read_only_unsupported reason",
        all(e.get("field") == "read_only" and "read_only_unsupported" in (e.get("msg") or "")
            and "refused pre-spawn" in (e.get("msg") or "") for e in errs),
    )
    check(
        "read_only_profile_errors: the row names the offending profile and node id",
        all(("profile '" + {"n2": "off", "n3": "dis", "n4": "bad"}[e["node"]] + "'") in e["msg"]
            and ("node '" + e["node"] + "'") in e["msg"] for e in errs),
    )
    check(
        "read_only_profile_errors: good profiles, non-agent rows, read_only False, malformed or missing profiles and non-dicts are skipped",
        "n1" not in [e.get("node") for e in errs] and "n0" not in [e.get("node") for e in errs]
        and "n5" not in [e.get("node") for e in errs]
        and "n6" not in [e.get("node") for e in errs]
        and "n7" not in [e.get("node") for e in errs]
        and "n8" not in [e.get("node") for e in errs]
        and "n9" not in [e.get("node") for e in errs],
    )
    check(
        "read_only_profile_errors: empty/None node lists and a missing profiles dir answer []",
        W.read_only_profile_errors(None, profiles_dir=profs) == []
        and W.read_only_profile_errors([], profiles_dir=profs) == []
        and W.read_only_profile_errors(
            [{"id": "x", "type": "agent", "read_only": True, "profile": "good"}],
            profiles_dir=os.path.join(_TMP, "no-profiles")) == [],
    )

    # ---- held_since ----------------------------------------------------------
    hr = os.path.join(_TMP, "run-held")
    os.makedirs(os.path.join(hr, "gates"))
    gate = {"id": "g1", "type": "gate", "question": "q"}
    byid = {"g1": gate}
    hfile = os.path.join(hr, "gates", "g1.held.json")

    def _held(doc):
        with open(hfile, "w", encoding="utf-8") as fh:
            json.dump(doc, fh)

    check(
        "held_since: no held file answers None",
        W.held_since(hr, gate, byid) is None,
    )
    _held({"since": 1700000000.5, "_def": W.efp(byid, gate),
           "fp_rule_version": W.FP_RULE_VERSION})
    check(
        "held_since: a current-efp face answers its since epoch",
        W.held_since(hr, gate, byid) == 1700000000.5,
    )
    _held({"since": 0, "_def": W.efp(byid, gate),
           "fp_rule_version": W.FP_RULE_VERSION})
    check(
        "held_since: since 0 is a valid non-negative epoch (not treated as missing)",
        W.held_since(hr, gate, byid) == 0,
    )
    _held({"since": 1700000000.5, "_def": W.efp(byid, gate)})
    check(
        "held_since: a legacy face without fp_rule_version is accepted when _def matches",
        W.held_since(hr, gate, byid) == 1700000000.5,
    )
    _held({"since": 1700000000.5, "_def": W.efp(byid, gate),
           "fp_rule_version": W.FP_RULE_VERSION,
           "watch": {"blocked_since": 1699999999.0, "strikes": 2},
           "expired": True})
    check(
        "held_since: watch and expired siblings on the face do not change the since answer",
        W.held_since(hr, gate, byid) == 1700000000.5,
    )
    _held({"since": 1700000000.5, "_def": "deadbeef",
           "fp_rule_version": W.FP_RULE_VERSION})
    check(
        "held_since: a stale _def (gate def moved) answers None",
        W.held_since(hr, gate, byid) is None
        and W.held_since(hr, {**gate, "question": "q2"}, byid) is None,
    )
    _held({"since": 1700000000.5, "_def": W.efp(byid, gate),
           "fp_rule_version": W.FP_RULE_VERSION})
    changed = {**gate, "question": "q2"}
    check(
        "held_since: the same held file answers the old def but None once the def changes",
        W.held_since(hr, gate, {"g1": gate, "g2": changed}) == 1700000000.5
        and W.held_since(hr, changed, {"g1": changed}) is None,
    )
    for bad in ({"since": "123"}, {"since": -1}, {"since": True}):
        _held({**bad, "_def": W.efp(byid, gate),
               "fp_rule_version": W.FP_RULE_VERSION})
        check(
            "held_since: a non-real or negative since answers None (%r)" % (bad["since"],),
            W.held_since(hr, gate, byid) is None,
        )
    with open(hfile, "w", encoding="utf-8") as fh:
        fh.write("{not json")
    check(
        "held_since: a malformed held file answers None (never raises)",
        W.held_since(hr, gate, byid) is None,
    )

    # ---- sweep_undelivered_steer --------------------------------------------
    def _lid(ch):
        return (ch * 32)[:32]

    sr = os.path.join(_TMP, "r-b20-sweep")
    os.makedirs(sr)

    def _inbox(run_dir, rows):
        with open(os.path.join(run_dir, "inbox.jsonl"), "w", encoding="utf-8") as fh:
            for row in rows:
                fh.write(json.dumps(row) + "\n")

    _inbox(sr, [
        {"node": "n1", "text": "hello", "at": "t", "steer_line_id": _lid("a"),
         "run_id": "r-b20-sweep", "index": 0, "attempt": 0, "spawn_title": "t1"},
        {"node": "n2", "text": "bye", "at": "t", "steer_line_id": _lid("b"),
         "run_id": "r-b20-sweep", "index": None, "attempt": 1, "spawn_title": "t1"},
        {"node": "n1", "text": "killme", "cmd": "kill", "steer_line_id": _lid("c"),
         "run_id": "r-b20-sweep", "attempt": 0},
        {"node": "n1", "text": 5, "steer_line_id": _lid("d"),
         "run_id": "r-b20-sweep", "attempt": 0},
        {"node": "n1", "text": "wrongrun", "steer_line_id": _lid("e"),
         "run_id": "another-run", "attempt": 0},
        {"node": "n1", "text": "noattempt", "steer_line_id": _lid("f"),
         "run_id": "r-b20-sweep"},
        {"node": "n1", "text": "shortlid", "steer_line_id": "abc",
         "run_id": "r-b20-sweep", "attempt": 0},
        {"node": "n1", "text": "delivered", "steer_line_id": _lid("1"),
         "run_id": "r-b20-sweep", "attempt": 0},
    ])
    W.append_event(sr, "steer.delivered", node="n1", steer_line_id=_lid("1"), chars=9)
    emitted = W.sweep_undelivered_steer(sr)
    evs = [json.loads(l) for l in open(os.path.join(sr, "events.jsonl"),
                                       encoding="utf-8") if l.strip()]
    nd = [e for e in evs if e.get("event") == "steer.not_delivered"]
    check(
        "sweep_undelivered_steer: emits one row per qualifying un-reported addressed line",
        emitted == 2 and len(nd) == 2,
    )
    check(
        "sweep_undelivered_steer: the row carries node, steer_line_id, chars, index, attempt and reason",
        sorted((e.get("node"), e.get("steer_line_id"), e.get("chars"),
                e.get("index"), e.get("attempt"), e.get("reason")) for e in nd)
        == [("n1", _lid("a"), 5, 0, 0, "node_ended"),
            ("n2", _lid("b"), 3, None, 1, "node_ended")],
    )
    check(
        "sweep_undelivered_steer: kill lines, non-str text, wrong run_id, missing attempt, bad lids and already-delivered lines are skipped",
        all(e.get("steer_line_id") not in (_lid("c"), _lid("d"), _lid("e"), _lid("f"),
                                           _lid("1"), "abc") for e in nd),
    )
    before_lines = open(os.path.join(sr, "events.jsonl"), encoding="utf-8").read()
    check(
        "sweep_undelivered_steer: a second pass emits 0 and leaves events.jsonl byte-identical",
        W.sweep_undelivered_steer(sr) == 0
        and open(os.path.join(sr, "events.jsonl"), encoding="utf-8").read() == before_lines,
    )
    def _filter_run(name):
        r = os.path.join(_TMP, name)
        os.makedirs(r)
        _inbox(r, [
            {"node": "n1", "text": "a", "steer_line_id": _lid("9"), "run_id": name,
             "index": "1", "attempt": "0", "spawn_title": "t1"},
            {"node": "n2", "text": "b", "steer_line_id": _lid("8"), "run_id": name,
             "index": 0, "attempt": 0, "spawn_title": "t2"},
        ])
        return r

    check(
        "sweep_undelivered_steer: node_id, spawn_title and string index filters narrow the scan",
        W.sweep_undelivered_steer(_filter_run("r-b20-fnode"), node_id="n1") == 1
        and W.sweep_undelivered_steer(_filter_run("r-b20-ftitle"), spawn_title="t2") == 1
        and W.sweep_undelivered_steer(_filter_run("r-b20-fidx"), node_id="n1",
                                      index="1") == 1,
    )
    check(
        "sweep_undelivered_steer: missing run dir or a non-matching index answers 0 (never raises)",
        W.sweep_undelivered_steer(os.path.join(_TMP, "nope-run")) == 0
        and W.sweep_undelivered_steer(_filter_run("r-b20-fnone"), index=99) == 0,
    )

    # ---- session_turn_states -------------------------------------------------
    shome = os.path.join(_TMP, "home-state")
    os.makedirs(shome)
    db = os.path.join(shome, "state.db")
    conn = sqlite3.connect(db)
    try:
        conn.execute("create table sessions (id text primary key, title text, "
                     "ended_at text, runtime_generation integer)")
        conn.execute("create table session_admissions (id text, target_session_id text, "
                     "status text, generation integer)")
        conn.execute("create table worker_executions (session_id text, status text, "
                     "generation integer)")
        conn.execute("insert into sessions values ('s-moved','t',null,5)")
        conn.execute("insert into sessions values ('s-ended','t','2026-01-01',3)")
        conn.execute("insert into sessions values ('s-live-adm','t',null,3)")
        conn.execute("insert into session_admissions values ('a1','s-live-adm','started',3)")
        conn.execute("insert into sessions values ('s-term-adm','t',null,3)")
        conn.execute("insert into session_admissions values ('a2','s-term-adm','terminal',3)")
        conn.execute("insert into sessions values ('s-live-wk','t',null,3)")
        conn.execute("insert into worker_executions values ('s-live-wk','running',3)")
        conn.execute("insert into sessions values ('s-term-wk','t',null,3)")
        conn.execute("insert into worker_executions values ('s-term-wk','terminal',3)")
        conn.execute("insert into sessions values ('s-noev','t',null,3)")
        conn.execute("insert into sessions values ('s-othergen','t',null,3)")
        conn.execute("insert into worker_executions values ('s-othergen','terminal',9)")
        conn.execute("insert into sessions values ('s-ended-live','t','2026-01-01',3)")
        conn.execute("insert into session_admissions values ('a3','s-ended-live','queued',3)")
        conn.commit()
    finally:
        conn.close()
    ents = [
        {"session_id": "s-moved", "generation": 3},
        {"session_id": "s-ended", "generation": 3},
        {"session_id": "s-live-adm", "generation": 3},
        {"session_id": "s-term-adm", "generation": 3},
        {"session_id": "s-live-wk", "generation": 3},
        {"session_id": "s-term-wk", "generation": 3},
        {"session_id": "s-noev", "generation": 3},
        {"session_id": "s-othergen", "generation": 3},
        {"session_id": "s-ghost", "generation": 3},
        {"session_id": "s-ended-live", "generation": 3},
        {"session_id": "s-bool", "generation": True},
        {"session_id": 5, "generation": 3},
        "junk",
    ]
    got = W.session_turn_states(ents, home=shome)
    check(
        "session_turn_states: a moved runtime_generation answers moved",
        got.get("s-moved") == "moved",
    )
    check(
        "session_turn_states: ended_at answers done even with a live admission row",
        got.get("s-ended") == "done" and got.get("s-ended-live") == "done",
    )
    check(
        "session_turn_states: live admission else terminal admission at the followed generation",
        got.get("s-live-adm") == "live" and got.get("s-term-adm") == "done",
    )
    check(
        "session_turn_states: live worker else terminal worker at the followed generation",
        got.get("s-live-wk") == "live" and got.get("s-term-wk") == "done",
    )
    check(
        "session_turn_states: a terminal row at another generation and no evidence answer unknown",
        got.get("s-othergen") == "unknown" and got.get("s-noev") == "unknown"
        and got.get("s-ghost") == "unknown",
    )
    check(
        "session_turn_states: malformed entries (non-dict, non-str id, bool or non-int generation) are dropped",
        "s-bool" not in got and len(got) == 10,
    )
    oldhome = os.path.join(_TMP, "home-state-old")
    os.makedirs(oldhome)
    conn = sqlite3.connect(os.path.join(oldhome, "state.db"))
    try:
        conn.execute("create table sessions (id text primary key, title text)")
        conn.execute("insert into sessions values ('s-old','t')")
        conn.commit()
    finally:
        conn.close()
    check(
        "session_turn_states: a missing db or an old schema without evidence answers {} or unknown",
        W.session_turn_states(ents, home=os.path.join(_TMP, "home-nodb")) == {}
        and W.session_turn_states([], home=shome) == {}
        and W.session_turn_states([{"session_id": "s-old", "generation": 1}], home=oldhome)
        == {"s-old": "unknown"},
    )
finally:
    _restore_env()
    shutil.rmtree(_TMP, ignore_errors=True)

print("OK: %d failure(s)" % fails)
sys.exit(1 if fails else 0)
