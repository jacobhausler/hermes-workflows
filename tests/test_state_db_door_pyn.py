#!/usr/bin/env python3
"""hwsep-pyn T13 (w2-24): the host state.db has ONE door.

Six runtime call sites used to open `home/state.db` themselves, each carrying a
slice of the same schema assumption (which tables, which columns, what a fault
means). This pin holds the collapse: `wfcommon.state_db` (path),
`wfcommon.state_db_ro` (the ONE read-only open) and the three queries the
plugin actually runs — `session_title`, `session_open_rows`,
`session_billed_models` — plus the census that no runtime module has gone back
to building its own path or connection.

Every case is a real sqlite3 file under TMPDIR; no HOME, no network, no children.
Run: python3 tests/test_state_db_door_pyn.py
"""
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import wfcommon  # noqa: E402

fails = total = 0


def check(name, cond, detail=""):
    global fails, total
    total += 1
    print(("PASS " if cond else "FAIL ") + name
          + (f" :: {str(detail)[:400]}" if detail and not cond else ""), flush=True)
    if not cond:
        fails += 1


TMP = Path(tempfile.mkdtemp(prefix="state-db-door-", dir=os.environ.get("TMPDIR") or None))
HOME = TMP / "seat"
HOME.mkdir()


def build(home, ddl):
    db = home / "state.db"
    c = sqlite3.connect(db)
    try:
        for stmt in ddl:
            c.execute(stmt)
        c.commit()
    finally:
        c.close()
    return db


DDL = [
    "create table sessions (id text, title text, ended_at text, "
    "runtime_generation integer, expiry_finalized integer)",
    "create table session_model_usage (session_id text, task text, model text, "
    "api_call_count integer)",
]
build(HOME, DDL)
c = sqlite3.connect(HOME / "state.db")
c.executescript("""
insert into sessions values ('s-open', 'wf:20260101-000000-aaa:plan:d34db33f#a0', null, 7, 0);
insert into sessions values ('s-ended', 'wf:20260101-000000-aaa:plan:d34db33f#a1', '2026-01-01T01:00:00+00:00', 3, 0);
insert into sessions values ('s-plain', 'an ordinary chat', null, 1, 0);
insert into session_model_usage values ('s-open', '', 'model-main', 9);
insert into session_model_usage values ('s-open', 'aux', 'model-aux', 4);
insert into session_model_usage values ('s-open', '', 'model-unbilled', 0);
insert into session_model_usage values ('s-ended', '', 'model-attempt2', 2);
insert into session_model_usage values ('s-plain', '', 'model-other', 5);
""")
c.commit()
c.close()

# ---------------- 1 — the path law ----------------
check("1a state_db(home) is <home>/state.db", wfcommon.state_db(HOME) == HOME / "state.db",
      wfcommon.state_db(HOME))
check("1b state_db() defaults to this seat's hermes_home()",
      wfcommon.state_db() == Path(wfcommon.hermes_home()) / "state.db", wfcommon.state_db())

# ---------------- 2 — session_title: row or honest absence, fault raised ----------------
check("2a a known id reads its own title",
      wfcommon.session_title("s-open", home=HOME) == "wf:20260101-000000-aaa:plan:d34db33f#a0",
      wfcommon.session_title("s-open", home=HOME))
check("2b an unknown id is None (no row: nothing proven)",
      wfcommon.session_title("nobody", home=HOME) is None)
check("2c a non-string / empty id is None without touching the db",
      wfcommon.session_title("", home=HOME) is None and wfcommon.session_title(None, home=HOME) is None)

NODB = TMP / "no-db"
NODB.mkdir()
check("2d no state.db under the home is None (never a create, never a raise)",
      wfcommon.session_title("s-open", home=NODB) is None
      and not (NODB / "state.db").exists())

NOTITLE = TMP / "no-title"
NOTITLE.mkdir()
build(NOTITLE, ["create table sessions (id text)"])
c = sqlite3.connect(NOTITLE / "state.db")
c.execute("insert into sessions values ('s-open')")
c.commit()
c.close()
check("2e a schema without id+title is None (the pragma guard, not a query fault)",
      wfcommon.session_title("s-open", home=NOTITLE) is None)

GARBAGE = TMP / "garbage"
GARBAGE.mkdir()
(GARBAGE / "state.db").write_bytes(b"not a sqlite file at all" * 40)
raised = None
try:
    wfcommon.session_title("s-open", home=GARBAGE)
except Exception as exc:                                  # noqa: BLE001
    raised = exc
check("2f a read FAULT raises (the depth join says unknown, the delete fence re-probes;"
      " one swallow here would silently cache 'rides')", raised is not None, raised)

# ---------------- 3 — session_open_rows: open rows only, absent db is None ----------------
rows = wfcommon.session_open_rows("wf:20260101-000000-aaa:plan:d34db33f#a0", home=HOME)
check("3a an open row is returned with its runtime_generation",
      rows == [("s-open", 7)], rows)
check("3b an ENDED row under the same title is not an open row",
      wfcommon.session_open_rows("wf:20260101-000000-aaa:plan:d34db33f#a1", home=HOME) == [], "ended leaked")
check("3c no state.db is None (the caller words its own refusal), never []",
      wfcommon.session_open_rows("whatever", home=NODB) is None)
check("3d a busy-timeout is forwarded (the steer fence's 2 s bound)",
      wfcommon.session_open_rows("wf:20260101-000000-aaa:plan:d34db33f#a0", home=HOME,
                                 timeout=2.0) == [("s-open", 7)])

# ---------------- 4 — session_billed_models: main-loop rows only ----------------
models = set(wfcommon.session_billed_models("wf:20260101-000000-aaa:plan:d34db33f", home=HOME))
check("4a the skey and every #a<attempt> of it fold together (main-loop rows only)",
      models == {"model-main", "model-attempt2"}, models)
check("4b an auxiliary task is not the node's served route", "model-aux" not in models)
check("4c a zero-api-call row is not billed", "model-unbilled" not in models)
check("4d another session's model never leaks into this skey", "model-other" not in models)
check("4e a missing db is [] (the record then carries no billed_models)",
      wfcommon.session_billed_models("wf:x:y#a0", home=NODB) == [])
check("4f an unreadable db is [] (the same honest absence, never a raise)",
      wfcommon.session_billed_models("wf:x:y#a0", home=GARBAGE) == [])

# ---------------- 5 — the door reads THROUGH the door (behavior, not shape) ----------------
os.environ["HERMES_HOME"] = str(HOME)
try:
    import importlib.util
    spec = importlib.util.spec_from_file_location("_pyn_door", ROOT / "__init__.py")
    door = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(door)
    run_dir, why = door._depth_session_join("s-open")
    check("5a the door's depth join resolves the title through the ONE door"
          " (a wf: title with no resolvable run dir is record-gone, not unknown)",
          run_dir is None and why == "record-gone:20260101-000000-aaa", why)
    check("5b an ordinary session is proven no workflow child",
          door._depth_session_join("s-plain") == (None, "not-child"),
          door._depth_session_join("s-plain"))
    check("5c an unknown id stays unknown (nothing proven)",
          door._depth_session_join("nobody") == (None, "unknown"))
finally:
    os.environ.pop("HERMES_HOME", None)

# ---------------- 6 — census: ONE open, ONE path law ----------------
RUNTIME = ("wf.py", "__init__.py", "wfcommon.py", "notice_spool.py",
           "runner_watchdog.py", "orphan_watch.py", "wfstart.py", "wake_native.py",
           "node_telemetry.py", "outcome.py", "cron_bridge.py")
conn_sites = []
for rel in RUNTIME:
    for i, line in enumerate((ROOT / rel).read_text(encoding="utf-8").splitlines(), 1):
        if "sqlite3.connect(" in line:
            conn_sites.append(f"{rel}:{i}")
check("6a exactly ONE read-only open in the runtime (wfcommon.state_db_ro)",
      conn_sites == ["wfcommon.py:" + str(conn_sites[0].split(":")[1])] if conn_sites else False,
      conn_sites)
check("6b that open is read-only (uri mode=ro, never a writable connect)",
      'mode=ro' in (ROOT / "wfcommon.py").read_text(encoding="utf-8").split("def state_db_ro")[1][:400])

path_sites = []
for rel in RUNTIME:
    for i, line in enumerate((ROOT / rel).read_text(encoding="utf-8").splitlines(), 1):
        bare = line.split("#", 1)[0]
        if '"state.db"' in bare and rel != "wfcommon.py":
            path_sites.append(f"{rel}:{i}: {line.strip()[:90]}")
check("6c no runtime module builds the state.db path itself", not path_sites, path_sites)

print(f"TOTAL {total - fails} PASS {fails} FAIL", flush=True)
raise SystemExit(1 if fails else 0)
