"""Dashboard backend for hermes-workflows — thin projection of the SHARED read model.

State truth lives in wfcommon.run_state (same function the door uses); gate release
shares the door's single answer path. Endpoints land under /api/plugins/hermes-workflows.
The UI does NOT resume runs — the owning agent does (philosophy: agent owns the run).
"""
import hashlib, importlib.util, json, os, re, sqlite3, sys, threading, time
from pathlib import Path

_PLUGIN_ROOT = Path(__file__).resolve().parent.parent
_COMMON_MODULE = "_hermes_workflows_wfcommon_" + hashlib.sha256(
    str(_PLUGIN_ROOT).encode("utf-8")).hexdigest()[:16]

def _workflow_common():
    """Load this plugin's sibling module without binding global ``wfcommon``."""
    module = sys.modules.get(_COMMON_MODULE)
    if module is not None:
        return module
    spec = importlib.util.spec_from_file_location(_COMMON_MODULE, _PLUGIN_ROOT / "wfcommon.py")
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load workflow module from {_PLUGIN_ROOT}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[_COMMON_MODULE] = module
    try:
        spec.loader.exec_module(module)
    except Exception:
        sys.modules.pop(_COMMON_MODULE, None)
        raise
    return module

try:
    from fastapi import APIRouter, HTTPException
    router = APIRouter()
except ImportError:
    router = None

def _root():
    """ONE resolver (wfcommon.runs_root): `settings.runs_root` (owner, #42) > `WF_RUNS_ROOT`
    > `<hermes_home>/workflows`. Read at call time — no restart."""
    return _workflow_common().runs_root()

def _safe_run(run_id):
    rid = (run_id or "").strip()
    if not rid or rid != "".join(c for c in rid if c.isalnum() or c in "-_.") \
            or rid.startswith("."):
        return None
    r = _workflow_common().find_run(rid)   # legacy-location fallback for pre-fix ids
    return r if r.is_dir() else None

def _events(r, limit=400):
    """Events tail via the ONE wfcommon reader (x222) on the dashboard's own
    caller budget: no byte cap, the file size bounds the doubling (this route
    always read the whole file — main's read_text did the same)."""
    return _workflow_common().tail_events(r, limit, max_bytes=None)

LOG_TAIL = 16384  # O2: chosen constant, not a measured one and not a config.

# Process-scoped state for the bench fail-once knob (see release_gate): one
# refusal per (run, gate) per gateway process while the env is armed.
_PROOF_FAIL_ONCE_DONE = set()

def _node_log_tail(r, nid, index, attempt, kind, tail):
    """O2's single read-only log route core. The path comes ONLY from the record's
    log_path/prompt_path (the client never sends a path) and must resolve inside
    <run>/logs. Tails the last `tail` bytes by seek, never reads the whole file.
    Returns dict|None; None = 404-worthy (bad id, no record, escape, missing file)."""
    common = _workflow_common()
    if kind not in ("log", "prompt") or not common.ID_OK.match(nid or ""):
        return None
    try:
        tail = int(tail); attempt = None if attempt is None else int(attempt)
        index = None if index is None else int(index)
    except (TypeError, ValueError):
        return None
    if not 0 < tail <= LOG_TAIL or (attempt is not None and attempt < 0):
        return None
    name = nid + (f".{index}" if index is not None else "")
    rec = common.jload(r / "nodes" / f"{name}.json")
    if not isinstance(rec, dict):
        return None
    p = rec.get("prompt_path" if kind == "prompt" else "log_path")
    if not isinstance(p, str) or not p:
        return None
    lp = Path(p)
    if attempt is not None:  # sibling spawn log: same base, different .a<n>
        ext = ".prompt.md" if kind == "prompt" else ".log"
        lp = lp.with_name(f"{nid}" + (f".{index}" if index is not None else "") + f".a{attempt}{ext}")
    logs = (r / "logs").resolve()
    try:
        rp = lp.resolve()
        rp.relative_to(logs)  # containment; ValueError on escape
    except (OSError, ValueError):
        return None
    try:
        size = rp.stat().st_size
        with open(rp, "rb") as f:
            if size > tail:
                f.seek(-tail, os.SEEK_END)
            # read-to-EOF is right here: rows an appender lands after the size sample are the log's own newer tail; this reader enforces no byte budget
            data = f.read()
    except OSError:
        return None
    return {"id": r.name, "node": name, "kind": kind, "size": size,
            "bytes": len(data), "content": data.decode("utf-8", errors="replace")}

# ---------- originating-bot attribution (agent-first pane, 2026-10-03) ----------
# run.json owner.session_id names the LAUNCHING session but not WHO it was. Core
# stores every session in the profile that owns it: the estate root's own state.db
# (root/default profile) and profiles/<name>/state.db (sessions: id, profile_name).
# A read-only sweep of those tables resolves session -> bot name for the desktop
# pane and the drawer; it NEVER writes and never fails a listing (a locked/absent
# db just contributes no rows). TTL cache so a pane poll doesn't reopen every
# profile's db; the cache is keyed by the NORMALIZED estate root (est-wk7l): a
# named-profile home resolves through hermes_root() to the estate root, so sibling
# profiles and the root's own default db participate, and one root's cached map can
# never be served for a different root (a stale map is a wrong label, not a cache win).
_PROFILE_BY_SESSION_TTL = 60.0
_profile_by_session_cache = {}   # normalized root str -> {"at": ts, "map": {...}}


def profiles_by_session(home=None):
    """{session_id: profile_name} across the estate root's default db and every
    profile's state.db (read-only). Absent/locked db or missing table contributes
    nothing; a session absent from every table resolves to nothing — callers fall
    back honestly, never invent."""
    common = _workflow_common()
    root = common.hermes_root(home)   # named profile home -> estate root (normalizer)
    key = str(root)
    now = time.time()
    c = _profile_by_session_cache.get(key)
    if c is not None and now - c["at"] < _PROFILE_BY_SESSION_TTL:
        return c["map"]
    out = {}
    try:
        db_files = [root / "state.db", *sorted(common.profiles_root(home).glob("*/state.db"))]
    except Exception:
        db_files = []
    for db in db_files:
        try:
            import sqlite3
            con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=1.5)
            try:
                for sid, prof in con.execute(
                        "SELECT id, profile_name FROM sessions WHERE profile_name IS NOT NULL"):
                    out[str(sid)] = str(prof)
            finally:
                con.close()
        except Exception:
            continue  # locked/foreign-schema/absent db: no rows, never an error
    # every sweep commits its OWN answer for its OWN root (empty included): a
    # different root never inherits the previous root's labels.
    _profile_by_session_cache[key] = {"at": now, "map": out}
    return out


def run_executed(r):
    """Was this run dir actually EXECUTED? A run that ever spawned work has
    logs under <run>/logs; a zero-log dir is a fixture, not an executed run
    (the 774-dir production leak was entirely zero-log fixtures — est-2ek.1.762
    census). Read-only, never raises."""
    try:
        logs = r / "logs"
        return logs.is_dir() and any(logs.iterdir())
    except OSError:
        return False


_STORED_CHAT_ID = re.compile(r"local-[0-9a-f]{64}")


def _recorded_thinking(db, metrics):
    """Recent, explicitly public summary parts, from the bound current chat.

    Do not project raw reasoning columns, tool arguments or opaque replay blobs.
    Unknown/expired bindings and older stores without this column are absent.
    """
    sid = metrics.get("session_current")
    if (not isinstance(sid, str) or not _STORED_CHAT_ID.fullmatch(sid)
            or sid in (metrics.get("session_ids_expired") or ())):
        return []
    try:
        conn = sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=0.01)
        try:
            recent = conn.execute(
                "SELECT id, CASE WHEN length(codex_reasoning_items) <= 16384 "
                "THEN codex_reasoning_items END FROM messages "
                "WHERE session_id = ? AND active = 1 AND role = 'assistant' "
                "ORDER BY id DESC LIMIT 32", (sid,)).fetchall()
        finally:
            conn.close()
    except (OSError, ValueError, sqlite3.Error):
        return []
    rows, seen, room = [], set(), 4096
    for mid, payload in recent:
        if not payload:
            continue
        try:
            items = json.loads(payload)
        except ValueError:
            continue
        for item in items if isinstance(items, list) else ():
            if not isinstance(item, dict) or item.get("type") != "reasoning":
                continue
            parts = item.get("summary")
            for part in parts if isinstance(parts, list) else ():
                text = part.get("text") if isinstance(part, dict) and part.get("type") == "summary_text" else None
                if not isinstance(text, str) or not text.strip() or text in seen or len(text) > room:
                    continue
                rows.append({"messageId": mid, "text": text})
                seen.add(text)
                room -= len(text)
                if len(rows) >= 8:
                    return rows
    return rows


def _recorded_notice_count(run):
    """Count distinct delivered notices, not attempts or suppressed decisions.

    The list calls this per run: bound the read and omit an unknown count rather
    than publishing a partial tally. Never expose notice text or owner data.
    """
    ceiling = 256 * 1024
    try:
        with (run / "wake.jsonl").open("rb") as ledger:
            data = ledger.read(ceiling + 1)
        if len(data) > ceiling or not data.endswith(b"\n"):
            return None
        delivered = set()
        for line in data.splitlines():
            row = json.loads(line)
            if not isinstance(row, dict) or row.get("run_id") != run.name:
                return None
            if row.get("delivered") is True:
                identity = row.get("id")
                if not isinstance(identity, str) or not identity:
                    return None
                delivered.add(identity)
        return len(delivered)
    except (OSError, ValueError):
        return None


def _live_execution_summary(r, st, common):
    """One list-row execution identity, only when the live run names one agent.

    Fleet summaries are aggregates by default. A single active non-fan agent
    is the sole case where the row itself identifies one execution; read only
    that attempt's skey range and reuse O-3's attempt-bound route projection.
    Ambiguous runs, fan parents and unknown routes stay absent.
    """
    if st.get("status") != "running" or st.get("runner_live") is not True:
        return None
    definitions = {
        n["id"]: n for n in (st.get("graph") or {}).get("nodes", [])
        if isinstance(n, dict) and isinstance(n.get("id"), str)
    }
    active = []
    for nid, node in (st.get("nodes") or {}).items():
        for spawn in node.get("active_spawns") or ():
            active.append((nid, node, spawn))
    if len(active) != 1:
        return None
    nid, node, spawn = active[0]
    definition = definitions.get(nid)
    if (not isinstance(definition, dict)
            or definition.get("type", node.get("type")) != "agent"
            or definition.get("fanout")
            or node.get("status") != "running"):
        return None

    route = {}
    skey = spawn.get("skey") if isinstance(spawn, dict) else None
    if isinstance(skey, str) and skey:
        home = common.node_child_home(r, nid)
        cm = common.child_metrics(st.get("run_id"), home=home, skey=skey.split("#a", 1)[0])
        route = common.attempt_route(cm, [spawn])

    execution = {"node_id": nid, "type": "agent", "metrics": route}
    for key in ("model", "tier", "provider"):
        value = definition.get(key)
        if isinstance(value, str) and value.strip() and value.strip().lower() != "unknown":
            execution[key] = value.strip()
    if not route and not (execution.get("model") or execution.get("tier")):
        return None
    return execution


def _view(r, full=False, lock_state=None):
    common = _workflow_common()
    # est-043wk: one read scope per request — run_state, the claims pass, the
    # facts join and every explain_stale share ONE loaded graph, ONE set of
    # graph states and their memos (kept across requests by file stamp). A
    # stubbed common (older test doubles) carries no read_scope/read_ctx: fall
    # through to the same call with an empty memo pair and no shared context.
    scope = getattr(common, "read_scope", None)
    if scope is None or getattr(common, "read_ctx", None) is None:
        return _view_scoped(r, common, full=full, lock_state=lock_state)
    with scope():
        return _view_scoped(r, common, full=full, lock_state=lock_state)


def _view_scoped(r, common, full=False, lock_state=None):
    # bd_2026-11-25-cj2: ONE fingerprint-memo pair for the whole response —
    # run_state, the claims pass, the facts join and the turnover adjudication
    # all walk this single stored revision (wfcommon.efp's documented sharing
    # law: memo values are pure functions of one byid table).
    read_ctx = getattr(common, "read_ctx", None)
    ctx = read_ctx(r) if callable(read_ctx) else None
    fp_memo, legacy_memo = (ctx.memo(), ctx.legacy_memo) if ctx is not None else ({}, {})
    ctx_kw = {"ctx": ctx} if ctx is not None else {}
    st = (common.run_state(r, lock_state=lock_state, fp_memo=fp_memo, legacy_memo=legacy_memo, **ctx_kw)
          if full
          else common.run_state(r, telemetry=False, lock_state=lock_state,
                                fp_memo=fp_memo, legacy_memo=legacy_memo, **ctx_kw))
    if not st:
        return None
    live_failed = common.failed_run_still_working(r, st, require_running_steps=True)
    view = {"id": st["run_id"], "name": st["name"], "status": st["status"],
            "terminal": common.run_is_terminal(st["status"]) and not live_failed,
            "runner_live": st["runner_live"],
            "started": st.get("started"), "owner": st.get("owner"),
            "nodes_done": st["done"], "nodes_skipped": st["skipped"], "nodes_total": st["total"],
            "updated": (r / "events.jsonl").stat().st_mtime if (r / "events.jsonl").exists() else 0}
    if live_failed:
        view["nodes_failed"] = len(st["failed_nodes"])
    if common.held_run_still_working(r, st):
        view["nodes_running"] = common.running_step_count(st)
    # Every held row and full detail view needs the same graph identity to scope
    # transient gate receipts. Use wfcommon's CAS token, not a guessed version;
    # ordinary non-held census rows avoid the extra graph/ledger read.
    if full or st["held_gate"]:
        graph_revision = common.graph_revision(r)
        if graph_revision is not None:
            view["graph_revision"] = graph_revision
    # l8i (instance-label-first law): the display-title resolver rides every
    # row — lane_key + description when the read model carries them (the door
    # stamps lane_key at launch; description rides the graph root). Honest
    # absence: an unlabeled legacy run gains no keys and the resolver falls to
    # name — the pre-2.0 rendering, never a fabricated label.
    if st.get("lane_key"):
        view["lane_key"] = st["lane_key"]
    if st.get("description"):
        view["description"] = st["description"]
    if st.get("runner_lock") and st["runner_lock"] not in ("busy", "free"):
        # #44: a wedge (or an EACCES-ambiguous lock) is visible on the card —
        # honest absence otherwise (golden key sets byte-unchanged for busy/free).
        view["runner_lock"] = st["runner_lock"]
        if st.get("runner_lock_detail"):
            view["runner_lock_detail"] = st["runner_lock_detail"]
    # Agent-first pane (2026-10-03): stamp WHO launched this run. The read model
    # resolves owner.session_id -> profile name via the profiles' own session
    # tables (profiles_by_session below, read-only). Absent stays absent —
    # the UI falls back to the raw session id, never invents a bot.
    try:
        p = profiles_by_session().get((st.get("owner") or {}).get("session_id"))
        if p:
            view["owner_profile"] = p
    except Exception:
        pass
    notices = _recorded_notice_count(r)
    if notices is not None:
        view["notices"] = notices
    if st["held_gate"]:
        view["held_gate"] = st["held_gate"]
    if st.get("runner_exit"):
        view["runner_exit"] = st["runner_exit"]  # shared read model (wfcommon.run_state)
    if not full:
        execution = _live_execution_summary(r, st, common)
        if execution:
            view["execution"] = execution
    if full:
        # est-la8m: fold each node's children through its OWN child-DB home
        # (wfcommon.run_child_metrics, the fb-904f seam the door uses) — a bare
        # caller-home fold reads only the launcher's state.db and false-zeros
        # every profile-routed child in the dashboard's full view (issue #81).
        # bd_2026-11-13-cj2 (revision repair + late-boundary repair): EVERY
        # join that can confer a current chat rides the graph THIS very
        # response publishes. run_child_metrics takes it as its authority
        # revision (claims validate against the shipped snapshot, no graph
        # file is read) — and the facts join takes it too: the node_facts
        # aggregate re-read, made AFTER metrics, was the remaining raw
        # authority. A certified re-order landing mid-view repainted the
        # shipped layout (Case A: the visible new chip opened the OLD item's
        # chat), and a persistently stale aggregate kept being presented as
        # current beside the new binding (Case B: the visible old chip opened
        # the replacement's chat) — in a captured
        # incident replay, red at db40b950. With
        # the published revision handed in, `output` attests only a commit
        # the existing validity law honors; a demoted output rides the
        # established `unknown`, every other fact rides verbatim, history
        # stays inspectable. One response, one era. Amend-only half-demotions
        # and settled reads are unchanged: a revision-honored commit rides
        # verbatim and opens the exact ID.
        # bd_2026-11-25-cj2 (exact-attempt join): a version/efp match is not
        # execution identity — a same-efp ABA restore and a same-fingerprint
        # redrive certify BOTH generations against the published revision, and a
        # same-skey schema correction advances the attempt INSIDE one generation
        # key, so an era check alone can ship one response with the late
        # aggregate's layout over the fold's chat claim. EVERY join below
        # therefore rides ONE response-level byid table and ONE fingerprint-memo
        # pair (efp memo values are pure functions of this one revision). The
        # fan-out items' recorded-chat binding is the join of two facts this read
        # already holds: the published aggregate row's own full recorded title
        # (skey + the attempt it names, suffix included) and the already-read
        # home-scoped session rows — a landed title binds verbatim, an unread
        # title binds the computed absence (fail closed, zero host calls), and a
        # claimless legacy row keeps the documented last-entry law. Settled and
        # demoted responses pay nothing: no pre-fold aggregate capture, no
        # second fold, no pairing heuristic, no re-read loop, no per-node graph
        # maps.
        byid_pub = {n["id"]: n for n in st["graph"]["nodes"]}
        cm = common.run_child_metrics(r, graph=st["graph"],
                                      fp_memo=fp_memo, legacy_memo=legacy_memo)
        # bd_2026-11-25-cj2 (display authority): the timeline is read BEFORE the
        # chat join, and the join rides it — the bind-time item-record decision
        # (common.resolve_item_chat) adjudicates the racing generation against
        # the journal THIS response ships, so a commit landing mid-view ships
        # its COMPLETE display decision (`session_display`: the raw status plus
        # the error/refusal facts that normalize it) beside its exact chat,
        # instead of splitting paint and navigation across two read orders.
        # bd_2026-11-25-cj2 (item source, frozen-record repair): the same
        # adjudication also ships the fan-out row's identity beside the
        # pair. bd_2026-11-13-cj2 (input capture): a static def's own items
        # list joins positionally (a pure value of the captured revision);
        # a dynamic (`items_from`) fan-out resolves its item by matching
        # the record's own base execution key into the runner's
        # dispatch-time capture (fanout-inputs/<nid>.json) — at most ONE
        # lazy sidecar read per dynamic node, zero for static, aggregate and
        # legacy responses — instead of indexing the head's CURRENT output,
        # which a mid-view amend may have replaced. A legacy status-bearing
        # `output.items` aggregate is the SAME selection operation as a
        # certified `all_results` row and stays ahead of the capture.
        # The events themselves stay pure timeline: nothing here suppresses or
        # rewrites them.
        events = _events(r)
        nodes = {}
        # RC11 CG-10: the steer receipts of every node in this response ride
        # ONE bounded events.jsonl read (wfcommon.steer_receipt_index), never
        # one per node. Fan-out items stay counts-only (the log names the
        # parent, never the item), so the item join below takes no index.
        steer_receipts = common.steer_receipt_index(r, st["nodes"])
        # Read at most eight exact bindings per detail response; never in the
        # fleet census. Reuse results for the same run/session, not across views.
        thinking_cache = {}
        home = common.hermes_home().resolve()
        profiles = common.profiles_root(home).resolve()

        def apply_thinking(nid, index, metrics):
            sid = metrics.get("session_current")
            if not isinstance(sid, str) or not _STORED_CHAT_ID.fullmatch(sid):
                return
            if sid in (metrics.get("session_ids_expired") or ()):
                return
            try:
                child_home = (common.node_child_home(r, nid, index) or home).resolve()
                if child_home != home and child_home.parent != profiles:
                    return
                db = child_home / "state.db"
                if db.resolve() != db:
                    return
                key = (db, sid)
                if key not in thinking_cache and len(thinking_cache) < 8:
                    thinking_cache[key] = _recorded_thinking(db, metrics)
                if thinking_cache.get(key):
                    metrics["thinking"] = thinking_cache[key]
            except (OSError, RuntimeError, ValueError):
                return

        route_sources = {"served_model", "served_billing_provider", "served_title"}
        for nid, v in st["nodes"].items():
            nodes[nid] = dict(v)
            irec = {}
            definition = byid_pub.get(nid, {})
            fan = bool(definition.get("fanout"))
            agent = definition.get("type", v.get("type")) == "agent"
            # O2: ONE node truth — every node WITH a record gets the closed fact set
            # verbatim (was: done|failed only, which dropped `partial` output even
            # though the read model treats partial as output, wfcommon.run_state).
            facts = common.node_facts(r, nid, graph=st["graph"], byid=byid_pub,
                                      fp_memo=fp_memo, legacy_memo=legacy_memo,
                                      steer_receipts=steer_receipts, **ctx_kw)
            if facts is not None:
                facts = {k: x for k, x in facts.items() if k != "status"}
                nodes[nid].update({k: x for k, x in facts.items() if k not in route_sources})
            if facts is not None or fan:
                # 2.0 (bd_2026-11-13-jtf): a fan-out node's per-ITEM records
                # (nodes/<nid>.<index>.json, the runner's own committed child
                # files) ride the SAME closed fact set, keyed by index — the
                # NodePanel's fan pick swaps FACTS onto the item record through
                # this key and never borrows the aggregate above it. Nodes with
                # no item files keep the exact pre-2.0 payload (absent key).
                irec = {}
                try:
                    for p in sorted((r / "nodes").glob(f"{nid}.*.json")):
                        stem = p.name[:-5]
                        idx = stem[len(nid) + 1:] if stem.startswith(nid + ".") else ""
                        if idx.isdecimal():
                            ifr = common.node_facts(r, nid, index=int(idx), graph=st["graph"],
                                                    byid=byid_pub, fp_memo=fp_memo,
                                                    legacy_memo=legacy_memo, **ctx_kw)
                            if isinstance(ifr, dict):
                                irec[int(idx)] = ifr
                except OSError:
                    pass
                if irec:
                    nodes[nid]["item_records"] = {
                        i: {k: x for k, x in row.items() if k not in route_sources}
                        for i, row in irec.items()
                    }
            # metrics: node-level = the node's own child, or the fold of its items' children.

            # metrics: node-level = the fold of its prefix-attributed child
            # rows through the ONE grouping (node_metrics_group: 0ukh both-
            # prefix attribution + fold + heartbeat); the item index below is
            # read after whichever prefix matched (the post-node tail shape is
            # the same in both forms).
            active = v.get("active_spawns", [])
            grp = common.node_metrics_group(cm, st["run_id"], nid, active)
            prefixes, mine = grp["prefixes"], grp["mine"]
            route = common.attempt_route(
                mine, active, dict(facts or {}, status=v.get("status"))) if agent and not fan else {}
            items = {}
            if mine or active:
                groups = {}
                def item_index(key):
                    rest = next((key[len(p):] for p in prefixes if key.startswith(p)), "")
                    parts = rest.split(":")  # "<i>:<efp8>.<nonce>" | "<efp8>.<nonce>"
                    return int(parts[0]) if len(parts) == 2 and parts[0].isdigit() else None
                for k, m in mine.items():
                    groups.setdefault(item_index(k), {})[k] = m
                for spawn in active:
                    key = spawn["skey"].split("#a", 1)[0]
                    if key.startswith(prefixes):
                        groups.setdefault(item_index(key), {})
                nodes[nid]["metrics"] = grp["folded"] or {}
                nodes[nid]["metrics"].update(grp["heartbeat"])
                nodes[nid]["metrics"]["scope"] = "cumulative"
                # Item routes use only their own session rows and records.
                for i, ms in groups.items():
                    if i is not None:
                        items[i] = common.fold_child_metrics(ms.values()) or {}
                        _spawns_i = [s for s in active
                            if s["skey"].split("#a", 1)[0].startswith(
                                tuple(f"{p}{i}:" for p in prefixes))]
                        items[i].update(common.current_attempt(ms, _spawns_i))
                        if agent and fan:
                            items[i].update(common.attempt_route(ms, _spawns_i, irec.get(i)))
                if items:
                    common.resolve_item_chat(
                        r, nid, facts.get("output") if isinstance(facts, dict) else None,
                        items, groups, byid=byid_pub,
                        fp_memo=fp_memo, legacy_memo=legacy_memo)
                if items:
                    for i, metric in items.items():
                        apply_thinking(nid, i, metric)
                elif not fan:
                    apply_thinking(nid, None, nodes[nid]["metrics"])
            if route:
                nodes[nid].setdefault("metrics", {}).update(route)
            if agent and fan:
                for i in irec.keys() - items.keys():
                    item_route = common.attempt_route({}, [], irec[i])
                    if item_route:
                        items[i] = item_route
            if items:
                nodes[nid]["item_metrics"] = items
        active = [s for v in st["nodes"].values() for s in v.get("active_spawns", [])]
        # #114: every level (node line, fanout item, rollup) folds through
        # wfcommon.fold_child_metrics — the ONE numeric/unknown policy; no
        # local adapter, no local unknown-rule (the per-copy pop was the
        # divergence half this removes).
        rollup = common.fold_child_metrics(cm.values()) if cm else ({} if active else None)
        if rollup is not None:
            rollup.update(common.current_attempt(cm, active))
            rollup["scope"] = "cumulative"
        view.update({"graph": st["graph"], "nodes": nodes, "events": events,
                     "gate": dict(st["held_gate"] or {}), "metrics": rollup})
        # A run-wide summary never borrows a fan-out child or mixes sessions.
        if len(nodes) == 1:
            single = next(iter(nodes.values())).get("metrics") or {}
            if single.get("thinking"):
                view["thinking"] = single["thinking"]
        # bd_2026-11-13-qri: the durable answer receipt for the gate cell. Every
        # gate whose COMMITTED answer carries an 'answer' field, verbatim minus
        # the efp stamp — gate_answer_valid is the law, so an answer invalidated
        # by an amend never renders as saved. Skipped/machine records without an
        # 'answer' field and unanswered gates stay absent (honest absence). The
        # release route invalidates the census BEFORE the write resolves, so this
        # block reflects the UI's own POST on the very next GET.
        gate_records = {}
        for n in st["graph"]["nodes"]:
            if n.get("type") != "gate":
                continue
            ans = common.gate_answer_valid(r, n, byid_pub, fp_memo, legacy_memo)
            if isinstance(ans, dict) and "answer" in ans:
                rec = {"answer": ans["answer"], "at": ans.get("at")}
                if ans.get("_ui") is True:
                    rec["_ui"] = True
                gate_records[n["id"]] = rec
        if gate_records:
            view["gates"] = gate_records
    return view

def _scan_runs():
    """The full census: every de-duplicated run VIEW (uncapped), plus the
    whole-census summary. est-ey31s: split out of _list_runs so the route can
    slice pages from ONE scan; response keys are produced by _list_runs."""
    common = _workflow_common()

    def _row(r, lock_state):
        v = _view(r, lock_state=lock_state)
        return None if not v else (v["id"], v)

    # The census ritual — roots-merge, iter_run_dirs(reverse=True), the ONE
    # batch runner_lock_states probe (#44: the 50-rows-spawn-50-probe children
    # bug; _view consumes the pre-observed per-dir lock state), the
    # est-2ek.1.762/est-7ps8 realpath-hygiene enumeration, the est-1n7gx
    # total-order seen-dedupe and run_summary — rides the ONE wfcommon
    # skeleton (exec x221; the door's act_list shares it). executed_fn counts
    # EXECUTED only for LANDED rows (est-7ps8 note 2: a torn dir that never
    # reaches the list must not inflate the counter — executed > total was the
    # probe); this listing ALWAYS measures, so the count — including a
    # measured zero — is supplied (wfcommon.run_summary's
    # supplied-versus-unmeasured contract).
    # _roots is the scan record's private key: _list_runs renders it as the
    # public `roots` ONLY on an empty census, exactly as before the split.
    roots, runs, summary = common.census_scan(_root(), _row,
                                              executed_fn=run_executed)
    return {"_roots": [str(x) for x in roots], "runs": runs, **summary}


def _list_runs(offset=0, limit=100, *, _record=None):
    """Public list response (contract unchanged since before est-ey31s):
    first page of 100 newest rows by default, whole-census summary, `roots`
    alongside the summary when the census is empty. Direct callers get a
    FRESH scan (no cache) unless they pass a scan record — the dashboard
    route below is the only cache consumer, so every existing in-process
    probe of _list_runs keeps seeing live truth."""
    rec = _record if _record is not None else _scan_runs()
    off = max(0, offset)
    page = rec["runs"][off:off + max(0, limit)]
    return {**({"roots": rec["_roots"]} if not rec["runs"] else {}),
            "runs": page,
            **{k: v for k, v in rec.items() if k not in ("_roots", "runs")}}


# est-ey31s (webui slowness at the hosted console): two changes keep the
# SHARED event loop responsive — the serve process hosts every agent lane's
# traffic:
#   (a) the GET routes are plain `def`, so Starlette dispatches them to a
#       worker thread; an `async def` calling this scan blocks the loop and
#       every other webui call queues behind it (the owner-visible "not
#       working"). Same dispatch the /api/sessions reads already use.
#   (b) scans collapse through a TTL snapshot cache with a lock — the shape
#       of hermes-agent's _TOPOLOGY_CACHE (web_server_gateway.py). The
#       collapse benefit is CONCURRENT-ONLY (est-fj629, census-staggered
#       finding w1-02): pollers inside one window pay ONE scan; a lone
#       active-mode poller pays one scan per max(TTL, its poll interval).
# Chosen cache window: 6 s keeps concurrent scans coalesced and exceeds the
# desktop's 4 s live poll. Basis: the SOURCE tree ships the census that sizes
# this constant — scripts/bench_census_latency.py regenerates
# docs/measurements/census-scan-latency.json (schema wf-census-scan-latency/v1)
# — while the release pack ships NEITHER (scripts/pack.py: "not release
# surface"), so the numbers this constant rests on ride here. At the
# 3,000-dir page-walk bound (RUNS_MAX_PAGES x RUNS_PAGE_SIZE) the shipped
# census measured 1.62 s first scan after seeding / 1.64 s warm worst of 5
# repeats, linear to 3.36 s at 6,000; re-run on the 2.7.2 checkout: 1.37 s
# first scan / 1.32 s warm worst of 3 (a faster host — the shipped figure is
# the conservative one). Cold-scan bound: the walk is one directory read per
# run dir, so a scan is bounded by 3,000 sequential metadata reads and grows
# linearly in dirs; the only cold-ish figure measured is a first scan on a
# freshly seeded tree. Dropping the OS page cache needs root, so a DEVICE-cold
# scan is unmeasured and may exceed this window — missing the window costs
# coalescing (duty cycle 1.0 for that walk), never freshness or correctness.
# Freshness: the TTL is measured from scan start,
# not completion (a slow scan can use up the window). Gate release invalidates
# the cached census; callers page from one scan record without sharing a
# mutable response.
RUNS_CACHE_TTL = 6.0
# est-043wk: one slow census scan must never take every worker slot of the
# serve process (then /api/status, /api/health and every other sync route queue
# behind it). The scanner holds no lock waiters block on: a warm cache serves
# its last snapshot immediately while a scan runs (stale-while-revalidate), and
# a cold cache lets at most this many worker threads wait for the one scan to
# finish — the rest answer a cheap warming record instead of piling onto the
# threadpool.
RUNS_CACHE_MAX_WAITERS = 8
_monotonic = time.monotonic  # seam for time-free tests (behaviour, not source)
_RUNS_CACHE = {"ts": 0.0, "data": None}
_RUNS_CACHE_LOCK = threading.Lock()
_RUNS_CACHE_READY = threading.Event()          # set when the cold scan lands
_RUNS_CACHE_WAIT_SLOTS = threading.BoundedSemaphore(RUNS_CACHE_MAX_WAITERS)


def _runs_warming_record():
    return {"_roots": [], "runs": [], "total": 0,
            "counts": {"running": 0, "executed": 0, "live": 0},
            "warming": True}


def _runs_snapshot():
    c = _RUNS_CACHE
    now = _monotonic()
    if c["data"] is not None and now - c["ts"] < RUNS_CACHE_TTL:
        return c["data"]
    if _RUNS_CACHE_LOCK.acquire(blocking=False):
        try:
            now = _monotonic()
            if c["data"] is not None and now - c["ts"] < RUNS_CACHE_TTL:
                return c["data"]
            # est-fj629: stamp the WINDOW START (the `now` above, read before
            # the scan), not the scan's end — a snapshot must never be fresher
            # than its own age claims.
            try:
                rec = _scan_runs()
                _RUNS_CACHE.update(ts=now, data=rec)
            finally:
                _RUNS_CACHE_READY.set()
            return rec
        finally:
            _RUNS_CACHE_LOCK.release()
    # Another caller is scanning. A previous snapshot answers at once; only a
    # cold cache has nothing to serve, so at most RUNS_CACHE_MAX_WAITERS
    # threads wait for that one scan and every other caller returns cheaply.
    if c["data"] is not None:
        return c["data"]
    if not _RUNS_CACHE_WAIT_SLOTS.acquire(blocking=False):
        return _runs_warming_record()
    try:
        _RUNS_CACHE_READY.wait()
        return c["data"] if c["data"] is not None else _runs_warming_record()
    finally:
        _RUNS_CACHE_WAIT_SLOTS.release()


def _runs_cache_invalidate():
    _RUNS_CACHE["data"] = None
    _RUNS_CACHE_READY.clear()


if router is not None:
    @router.get("/runs")
    def list_runs(offset: int = 0, limit: int = 100):
        # est-ey31s: sync def => threadpool (off the shared loop); the scan is
        # TTL-collapsed, pages slice from the ONE cached census. Plain int
        # defaults (not Query()): FastAPI reads them as query params, and
        # _list_runs clamps negatives — no new 422 class, no import growth.
        # Default call answers exactly the pre-est-ey31s payload (newest 100
        # + summary).
        rec = _runs_snapshot()
        return _list_runs(offset, limit, _record=rec)

    @router.get("/settings")
    def get_settings():
        """est-z717: the desktop's tray-gate bootstrap read. Answers ONLY the
        keys the desktop consumes — {tray: bool}. owner_setting('tray') is THE
        established settings shape (wfcommon: the door's plugin ctx reader when
        it has one, else the raw config of the resolved home; settings subtree
        wins over the legacy config subtree). EVERYTHING other than literal
        True — absent key, false, malformed, unreadable config — answers False:
        the tray gate is FAIL-CLOSED, default OFF, until NousResearch/hermes-
        agent#133724 lands the native tray SDK area (when it lands, default-
        on rides that mount). Read-only; never exposes any other setting."""
        try:
            v = _workflow_common().owner_setting("tray")
        except Exception:
            v = None
        return {"tray": v is True}

    @router.get("/runs/{run_id}")
    def get_run(run_id: str):  # est-ey31s: sync def — the detail view is FS I/O
        r = _safe_run(run_id)
        return (_view(r, full=True) if r else None) or {"error": "unknown run"}

    @router.get("/runs/{run_id}/overview")
    def get_run_overview(run_id: str, since: str | None = None):
        """est-043wk: the page's first data (wfcommon.run_overview). `since` is
        the revision token of the last answer: unchanged -> a tiny reply."""
        r = _safe_run(run_id)
        return (_workflow_common().run_overview(r, since=since) if r else None) or {"error": "unknown run"}

    @router.get("/runs/{run_id}/nodes/{nid}/detail")
    def get_node_detail(run_id: str, nid: str, index: int | None = None):
        """est-043wk: one node's goal, context, schema, outputs and metrics —
        read when the node is opened (wfcommon.node_detail)."""
        r = _safe_run(run_id)
        return (_workflow_common().node_detail(r, nid, index=index) if r else None) or {"error": "unknown node"}

    @router.get("/runs/{run_id}/nodes/{nid}/log")
    def get_node_log(run_id: str, nid: str, index: int | None = None,
                           attempt: int | None = None, kind: str = "log",
                           tail: int = LOG_TAIL):
        """O2's ONE tail (the desktop's `rec?.raw` plumbing dies with this route).
        Read-only; path from the record only; contained to <run>/logs."""
        r = _safe_run(run_id)
        if not r:
            raise HTTPException(status_code=404, detail="unknown run")
        out = _node_log_tail(r, nid, index, attempt, kind, tail)
        if out is None:
            raise HTTPException(status_code=404, detail="no such log")
        return out

    @router.post("/runs/{run_id}/gate")
    async def release_gate(run_id: str, body: dict):
        """UI door onto the SAME answer path the tool uses (incl. stale-answer
        overwrite). Does NOT resume the run — the owning agent does."""
        # est-ey31s: a gate answer changes the census — invalidate the snapshot
        # FIRST (even for an unknown id, where the next scan is free labour) so
        # the releasing UI's very next GET reflects the action inside one
        # response, not one TTL window.
        _runs_cache_invalidate()
        r = _safe_run(run_id)
        if not r:
            return {"ok": False, "error": "unknown run"}
        # Bench proof knobs (bd_2026-11-13-qri): the current desktop serves
        # plugin REST through the IPC bridge (remote method 'hermes:api'), so
        # an in-flight answer POST is INVISIBLE to CDP Fetch interception —
        # the pending/error capture frames must instead be REAL transport.
        # UI2_PROOF_GATE_FAIL_ONCE makes the first UI answer per (run, gate)
        # a typed ok:false refusal before the write; UI2_PROOF_GATE_POST_DELAY_MS
        # sleeps AFTER the durable write but BEFORE the response, so the UI's
        # pending frame rides a genuinely slow door, not a staged picture.
        # Env-gated: production traffic never sets them.
        if os.environ.get("UI2_PROOF_GATE_FAIL_ONCE"):
            _key = (run_id, str(body.get("gate_id")))
            if _key not in _PROOF_FAIL_ONCE_DONE:
                _PROOF_FAIL_ONCE_DONE.add(_key)
                return {"ok": False, "error": "proof: transient (bench fail-once)"}
        door = _workflow_common().load_sibling(
            _PLUGIN_ROOT / "__init__.py", "_hermes_workflows_door", required=True)
        res = door._release_core(r, body.get("gate_id"), body.get("answer", ""), ui=True)
        try:
            _delay = int(os.environ.get("UI2_PROOF_GATE_POST_DELAY_MS", "0") or "0")
        except ValueError:
            _delay = 0
        if _delay and isinstance(res, dict) and res.get("ok") is True:
            import asyncio
            await asyncio.sleep(_delay / 1000.0)
        return res
