"""wf_notice.py — the runner's notice funnel (T14 / w1-15), by namespace extension.

This file is NOT an importable module: wf.py executes its bytes INTO THE RUNNER
MODULE'S OWN NAMESPACE (compile() with this filename, exec in wf.__dict__), so:

  * every function here reads the runner's LIVE globals at call time — the
    documented seams keep their exact meaning (tests patch wf.notify,
    wf._WAKE_NATIVE, wf._notice_drain_join, ...; the runner's close paths call
    wf.notify), and no indirection layer is introduced;
  * every traceback and profile frame names this file, so the funnel's home is
    legible (`_notice_funnel` executes here, never in wf.py);
  * the load is by PATH from the plugin directory (wfcommon.sibling_path), so
    the extracted tree and an unpacked release zip behave identically;
  * nothing here ever joins sys.modules (the import-purity law) and this file
    must never be imported directly — helpers it references (`jload`, `efp`,
    `wfcommon`, ...) are defined by the runner, not here.

The five runner seams (named once, in wf.py): graph value model, scheduler,
notice funnel (THIS file), spawn/ledger, read model. The body below is a
verbatim move — no behavior change.
"""


# ---------- owner-session wake (lifecycle TRANSITIONS only) ----------
# The WORKFLOW_* stdout lines above are the runner's log voice and stay exactly as
# they are (runner.log is the door's redirect). This path is the ADDITIVE push: the
# run's state transitions also reach the session stamped in run.json `owner`
# (door: absent => manual resume => this path stays silent too). It mirrors core's
# wake self-post (gateway/wake.py: POST /v1/chat/completions carrying the raw
# X-Hermes-Session-Id + API_SERVER_KEY bearer — the contract the background-process
# completion watcher rides) because the runner is a separate process and cannot
# import the gateway's async deliver_wake directly. Same wire, same session.

WAKE_TIMEOUT_S = 10.0   # fail-open: a wake must never stall a runner exit

def _wake_safe(value):
    """Redact bearer/credential shapes out of anything the wake path may persist."""
    text = str(value)
    for pat in _SECRET_PATTERNS:
        text = pat.sub("[redacted]", text)
    return text

# AUTHORITY LAW (owner ruling, PR#97 review, r5): notify() accepts NO caller-authored
# owner text at all. The role:user content is built HERE from a finite map of events,
# so no call site — present or future — can interpolate graph question/options/context,
# node ids or outputs, validator prose, child-agent prose, exception type/message, or
# any other caller string into the owner's instruction channel. Graph-authored prose
# stays attributed DATA in events.jsonl; full failure detail stays in runner_exit.json
# and the wake probe. The canonical run id and lifecycle event ride as inert
# JSON-encoded protocol fields (quoted via json.dumps, so a hostile run name can never
# break out of the field or read as instruction prose) — exactly what makes a wake
# actionable: inspect status/gates once, act, stop, never poll.
# EST-MND (E10/E13) AMENDMENT: the runner itself may additionally append runner-
# RECOMPUTED graph content — the gate.held question/options/context read from the
# COMMITTED graph.json at the notify point, the failed-set delta, the cascade trio —
# as further inert JSON-quoted pointer fields in that same position. The law is
# about the AUTHOR, not the alphabet: call sites still pass no text, the template
# table stays the only author of owner PROSE, and quoted graph strings can speak
# only from inside their quotes (the #501 precedent, extended by owner ruling).
# #501 (est-qcyfi): run.failed/run.done additionally carry runner-COMPUTED
# pointer fields in that same inert JSON-quoted position — run_dir always,
# failed_node_logs (the efp-valid committed records' log_path set) when
# resolvable. The bodies above stay verbatim; the table stays the ONLY author
# of owner prose. Absent pointer = unresolvable, never a fabricated value.
# agent-bytes lane (C): the three TERMINAL wakes (run.done/run.partial/
# run.failed) additionally carry one runner-COMPUTED `digest` pointer in that
# same inert position — the compact terminal facts (counts by node
# disposition over the current graph via the ONE validity rule node_rec, the
# failed/partial node ids with their error_class, bounded whatever the graph
# size) an agent needs to act WITHOUT a follow-up status call (the run.done
# wake forced one — a whole extra turn on the most common journey) — and
# run_dir now rides run.partial too (its body points at the budget ledger,
# which lives under the run dir). Same laws throughout: the table stays the
# ONLY prose author; absent pointer = unresolvable, never fabricated;
# identity (disc/tid), dedupe and ledger-row semantics are untouched — the
# digest is computed AFTER the discriminant and feeds nothing it reads.
# OWNER RULING 2026-11-15 (clause inversion): the closing sentence of every body is
# bidirectional — "grants no new scope and revokes no existing authority". The old
# prohibition clause ("does not authorize repair, resume or a new launch") read to a
# woken agent as a stop order mid-task: an operator who launched a run never planned
# for its failure, so a failure notice must induce assess -> repair/amend -> relaunch
# under the mandate already on the table, not silence. The r5 law itself is unchanged:
# finite runner-authored table, zero caller text.
_WAKE_TEMPLATES = {
    "node.action_required": "A workflow node has a committed unhandled failure. "
                            "The run is not necessarily finished; independent siblings may still be running. "
                            "Inspect status once, then act under your existing mandate; steering remains "
                            "cooperative and amendments apply at node-fire (within one scheduler "
                            "tick). This notice grants "
                            "no new scope and revokes no existing authority.",
    "gate.held": "The workflow is HELD at an operator gate: you launched this run, so the "
                 "gate is yours to answer. Status contains the question and options; decide "
                 "and release. Your other work under "
                 "the existing mandate continues. This notice grants no new scope and "
                 "revokes no existing authority.",
    "run.failed": "The workflow execution FAILED. Status contains failed nodes, exit "
                  "records and original error details. Assess the failure and act under "
                  "the existing user mandate: repair, amend or relaunch when the task "
                  "still needs the run. This notice grants no new scope and revokes no "
                  "existing authority. Push delivery is optional; wait is the "
                  "blocking path and may resume an interrupted run.",
    # est-fanout-straggler (sys-nxrhxo): mid-flight observation, NOT a node state.
    # The fan-out wave loop's cohort watchdog fires this once per driven wave when
    # the census floor trips (see wfcommon.STRAGGLER_GRACE_S); the counts/indices ride in the
    # fanout.stragglers events.jsonl line (authority law: this template stays fixed).
    "fanout.stragglers": "Your workflow run has FAN-OUT STRAGGLERS: items are still "
                         "running long after their cohort finished (the fanout.stragglers "
                         "line in events.jsonl names indices and cohort timing; a celled "
                         "fan-out has already consolidated the finished members). Take "
                         "ONE action now: steer the open items, accept the partial (an "
                         "a racing fan-out (explicit quorum, or the default majority race at n>=3) commits at majority on its own), or stop the "
                         "run — then stop. Do not poll: completion and failure still "
                         "wake this session.",
    "run.done": "The workflow execution is DONE. Status contains node outputs; summary.md "
                "contains the run summary. Verify the outputs against the user's task before "
                "building on them — execution completion is not verification of the user's "
                "task. This notice grants no new scope and revokes no existing authority. "
                "Research-only work can end with its report; no dispatch, publication or "
                "curation is required.",
    "run.partial": "The workflow execution ended PARTIAL — a graceful RunBudget cap: the "
                   "ledger names what never launched, banked verdicts are committed. When "
                   "the capped work must finish, relaunch under a larger budget or amend, "
                   "under your existing mandate. This notice grants no new scope and "
                   "revokes no existing authority.",
}

# CLOSED registry of lifecycle events a call site may pass to notify()
# (est-jbcrw wake-router class-coverage law, from the dead-landing census
# run 20261016-172339-iron-gravity). Drift — a call site waking an event not
# listed here — is a CLASS GAP: it still wakes on the fixed catch-all body
# below and prints WORKFLOW_WAKE_UNMAPPED_EVENT; it never goes silent again.
_WAKE_EVENTS = frozenset(_WAKE_TEMPLATES)

# Fixed catch-all body — runner-authored like every template: the text table is
# the only author, so AUTHORITY LAW r5 holds unchanged. The old fail-silent
# rule for unmapped events let a scripted wake for an unmapped class cost
# nobody anything and the linked row rotted (wake-scripted-class-that-skipped,
# 5 dead rows in the census); a fixed alarm beats ad-hoc silence.
_WAKE_CATCHALL_BODY = (
    "The workflow recorded a lifecycle event outside the runner's emitted-event "
    "registry — a wake-router class gap. Status contains the run state; inspect it "
    "once and report the gap. This notice is a drift alarm: it grants no new scope "
    "and revokes no existing authority.")

def _wake_pointer_str(pairs):
    """Render ordered (name, value) pointer pairs as inert JSON-quoted
    protocol fields (est-mnd): a None value omits the field — absent is
    honest, the renderer never fabricates (the #501 omission law, shared)."""
    s = ""
    for name, value in pairs:
        if value is None:
            continue
        s += f" {name}={json.dumps(value, ensure_ascii=False)}"
    return s


def _wake_owner_text(run_id, event, run_dir=None, failed_node_logs=None, transition=None,
                     pointers=""):
    """Render the fixed template or catch-all for an owner wake."""
    body = _WAKE_TEMPLATES.get(event)
    if body is None:
        body = _WAKE_CATCHALL_BODY
    pointers = str(pointers or "")
    if transition is not None:
        pointers += f" transition={json.dumps(transition)}"
    if run_dir is not None:
        pointers += f" run_dir={json.dumps(str(run_dir))}"
    if failed_node_logs:
        pointers += f" failed_node_logs={json.dumps(list(failed_node_logs))}"
    return (f"[{_WAKE_TEXT_PROTOCOL}] run_id={json.dumps(str(run_id))} "
            f"event={json.dumps(event)}{pointers} \u2014 {body}")

# ---------- wake-noise control: [SILENT] verdict + per-node wake tiers (WF-GRAFT-1) ----------
# Adapted from itechmeat/hermes-workflows (notifications.py:29-45, engine.py:934-936):
# a settled result that says "nothing to report" costs the owner ZERO turns, and a
# scheduled graph can say so per node without changing the graph-wide default.
#
# The Hermes `[SILENT]` convention is honored at exactly ONE seam — the run-result
# wake — and only against the output the graph itself declares as its verdict
# (top-level `result:`, est-2ek.1.158). Binding the marker to that one committed
# record is what keeps it safe: any node's prose could otherwise swallow a
# transition, whereas `result` names the single channel the AUTHOR designated as the
# run's answer. Case-sensitive, matching the host convention.
SILENT_MARKER = "[SILENT]"

# Ephemeral test-run marker (BUGHUNT-v203(a)9, est-xfcps). A test suite that
# launches short-lived child graphs sets WF_TEST_SCRATCH=1 in the launch env;
# the door commits the fact to run.json (`ephemeral_test`, beside the owner
# stamp) and every owner wake of a marked run is suppressed with reason
# `test_scratch`. The tax this closes: a test-run's run.done costs the
# triggering lane a full turn to attribute a notice whose named run dir
# tempfile teardown already destroyed — unsatisfiable by design. The env
# marker ALSO grounds the suppression directly (a re-drive whose door predates
# the stamp, a hand-crafted run dir), so both facts are honored; an unmarked
# run is byte-identical to today (no run.json key, no suppression).
# WF_TEST_SUITE is optional attribution riding the wake probe row — never
# owner prose (AUTHORITY LAW r5 untouched: the template table stays the only
# author). The marker is the run's OWN declaration of throwaway status; the
# operator mirror and the events/wake ledgers are untouched, so a suppression
# stays legible forever in the probe.
TEST_SCRATCH_ENV = "WF_TEST_SCRATCH"
TEST_SUITE_ENV = "WF_TEST_SUITE"
TEST_SCRATCH_META_KEY = "ephemeral_test"

# The node-subject notices a wake tier may govern. Run-terminal wakes (run.done /
# run.failed / run.partial) are deliberately NOT tier-governable: the run boundary is
# the contract that makes `wait` unnecessary, and the only thing that may suppress a
# run.done wake is the run's own declared verdict carrying SILENT_MARKER. A malformed
# or optimistic tier can therefore never leave a run unreported at its boundary.
_TIERED_WAKE_EVENTS = frozenset(event for event, classes in wfcommon.EVENT_CLASSES.items()
                               if "tiered" in classes)
WAKE_TIER_DEFAULT = "full"


def _wake_graph(run, graph):
    """The graph facts the wake-noise read uses: the caller's when it carries nodes,
    else the run's COMMITTED graph.json (the same on-disk fact the wake identity's
    fingerprint read rides). Unreadable/garbage degrades to {} — the default
    behavior, never a crash and never a suppression."""
    if isinstance(graph, dict) and isinstance(graph.get("nodes"), list) and graph["nodes"]:
        return graph
    try:
        g = jload(run / "graph.json", {}) or {}
    except Exception:
        return {}
    return g if isinstance(g, dict) else {}


def _run_result_output(run, graph=None):
    """The run's COMMITTED verdict output as text — the output of the node the graph
    names as top-level `result` — or None when there is nothing grounded to read.
    The `result` id is read from the run's COMMITTED graph.json (the notify call site
    for run.done passes a run_state-derived graph carrying only `nodes`, so a
    suppression must never depend on what the caller happened to hand over); the node
    set comes from the caller's graph when it carries one, else the same file.
    None — i.e. WAKE NORMALLY — for: no `result` declaration, no committed record, a
    record the efp law says is stale (node_rec returning `pending`: the same validity
    law the wake identity and the #501 pointers use), or a commit whose status is not
    a real commit. Fail-open by construction: a suppression never rests on an
    unreadable or amended-away fact. A structured (schema-committed) verdict is read
    whole via JSON so the marker counts anywhere in the author's own answer, not only
    in a bare-string one."""
    try:
        committed = jload(run / "graph.json", {}) or {}
        committed = committed if isinstance(committed, dict) else {}
        rid = committed.get("result")
        if not isinstance(rid, str) or not rid:
            return None
        g = _wake_graph(run, graph)
        byid = {n["id"]: n for n in (g.get("nodes") or [])
                if isinstance(n, dict) and n.get("id")}
        if rid not in byid:                       # the caller handed a nodes-only
            byid = {n["id"]: n for n in (committed.get("nodes") or [])   # projection
                    if isinstance(n, dict) and n.get("id")}
        node = byid.get(rid)
        if not isinstance(node, dict):
            return None
        status, rec = node_rec(run, node, byid)
        if status not in ("done", "partial"):
            return None                      # stale/amended-away/absent: not a fact
        if not isinstance(rec, dict) or rec.get("output") is None:
            return None
        out = rec["output"]
        return out if isinstance(out, str) else json.dumps(out, ensure_ascii=False)
    except Exception:
        return None


def _wake_tier(run, graph, node_id):
    """The effective wake tier for one node: the NODE's `wake_tier` over the GRAPH's
    top-level `wake_tier` default, else `full`. Anything the door would have refused
    — a non-string, a value outside wfcommon.WAKE_TIERS, an unreadable graph, an
    unknown node — reads as `full`: the fail-open direction for a wake is always the
    loud one, so a malformed tier can over-wake and can never swallow a transition."""
    try:
        g = _wake_graph(run, graph)
        tier = None
        for n in g.get("nodes") or []:
            if isinstance(n, dict) and n.get("id") == node_id and "wake_tier" in n:
                tier = n["wake_tier"]
                break
        if tier is None:
            tier = g.get("wake_tier")
        return tier if tier in wfcommon.WAKE_TIERS else WAKE_TIER_DEFAULT
    except Exception:
        return WAKE_TIER_DEFAULT


def _wake_test_scratch(run):
    """Ephemeral-test marking of THIS run (est-xfcps), or None. Grounded in
    either fact, strongest first: the run's COMMITTED run.json stamp
    (`ephemeral_test`, written by the door when WF_TEST_SCRATCH=1 at launch —
    the same "suppression rests only on a committed fact" law as the
    [SILENT] verdict), else the process env marker (covers doors predating the
    stamp and crafted dirs). Returns {"suite": str|None}. Fail-open: an
    unreadable run.json degrades to the env answer, never to a suppression,
    and only the exact value "1" marks (any other value is unmarked — the
    loud direction)."""
    try:
        meta = jload(run / "run.json", {}) or {}
        stamp = meta.get(TEST_SCRATCH_META_KEY) if isinstance(meta, dict) else None
        if isinstance(stamp, dict):
            suite = stamp.get("suite")
            return {"suite": suite if isinstance(suite, str) and suite else None}
    except Exception:
        pass
    if str(os.environ.get(TEST_SCRATCH_ENV) or "").strip() == "1":
        suite = str(os.environ.get(TEST_SUITE_ENV) or "").strip()
        return {"suite": suite or None}
    return None


def _wake_suppression(run, event, node, graph):
    """Why this wake instance must NOT reach the owner session, or None to deliver.
    Checked BEFORE any POST and before the row would record a delivery attempt: a
    suppression is a decision, not a transport failure, and it never re-arms.
      * `test_scratch` — the run declares itself an ephemeral test child
        (est-xfcps: committed `ephemeral_test` stamp or WF_TEST_SCRATCH=1 in the
        launch env). EVERY owner notice of the run is suppressed, lifecycle
        included: the dir tempfile teardown will destroy is already unsatisfiable
        for the woken session, so the whole wake class is pure tax. This is the
        run's own declaration, not a tier: no author can quiet a real run's
        boundary this way.
      * `silent_marker` — a `run.done` whose declared verdict output carries
        [SILENT]: the worker said nothing to report. Lifecycle notices
        (run.failed / run.partial / gate.held / fanout.stragglers) never consult it.
      * `wake_tier:quiet` — a mid-flight `fanout.stragglers` observation for a node
        at tier quiet or silent (an observation, not a state the owner must act on).
      * `wake_tier:silent` — any node-subject notice, including this gate's own hold:
        the author explicitly took over polling it (status still answers
        `next: [release]`, and the desktop card still shows the question)."""
    if _wake_test_scratch(run) is not None:
        return "test_scratch"
    if event == "run.done":
        verdict = _run_result_output(run, graph)
        if verdict is not None and SILENT_MARKER in verdict:
            return "silent_marker"
    if node is not None and event in _TIERED_WAKE_EVENTS:
        tier = _wake_tier(run, graph, node)
        if tier == "silent":
            return "wake_tier:silent"
        if tier == "quiet" and event == "fanout.stragglers":
            return "wake_tier:quiet"
    return None

def _crash_gen(run):
    """Allocate THIS runner process's crash-decision generation: a durable,
    monotonically increasing counter stored in <run>/crash_gen, bumped under an flock
    on <run>/crash_gen.lock with an atomic tmp+os.replace write. One runner process
    gets ONE generation per run: the __main__ crash net mints it and the process cache
    returns the same value to every later crash notice in this process, so the whole
    retry ladder re-drives one instance; the NEXT runner process that crashes gets
    gen+1 even at an unchanged amendment revision and an identical reason. Identity
    therefore never carries wall-clock or pid, and never interpolates exception prose.
    Fail-open (F3): if the file cannot be read or written, fall back to the count of
    recorded run.failed attempts plus one; wake bookkeeping must never change the run
    verdict."""
    run_key = str(Path(run).resolve())
    if _CRASH_GEN[0] == run_key and _CRASH_GEN[1] is not None:
        return _CRASH_GEN[1]
    gen = None
    try:
        lock_fd = os.open(run / "crash_gen.lock", os.O_CREAT | os.O_RDWR, 0o644)
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_EX)      # wait, not skip: single counter
            cur = 0
            try:
                cur = int((run / "crash_gen").read_text().strip())
            except (OSError, ValueError):
                cur = 0
            new = cur + 1
            tmp = (run / f"crash_gen.{os.getpid()}.tmp")
            tmp.write_text(str(new))
            os.replace(tmp, run / "crash_gen")       # atomic publish
            gen = new
        finally:
            try:
                fcntl.flock(lock_fd, fcntl.LOCK_UN)
            except OSError:
                pass
            os.close(lock_fd)
    except Exception:
        gen = None
    if gen is None:                                  # fail-open fallback (F3)
        # crash_gen unreadable/unwritable: derive a per-crash bound from the probe —
        # every crash decision records >=1 run.failed attempt row (delivered-or-
        # recorded law). Over-counting a retry only mints an id the core window
        # replays; it can never SUPPRESS a later crash, which is the failure this
        # whole generation exists to prevent.
        gen = 1
        try:
            n = 0
            for l in (run / "wake.jsonl").read_text(encoding="utf-8").splitlines():
                try:
                    rec = json.loads(l)
                except Exception:
                    continue
                if isinstance(rec, dict) and rec.get("event") == "run.failed":
                    n += 1
            gen = n + 1
        except Exception:
            pass
    _CRASH_GEN[:] = [run_key, gen]
    return gen

def _wake_endpoint():
    return wfcommon.wake_http_endpoint()

_WAKE_SCHEMA = "wake-observe/v2"   # ledger schema, independent of wire text
_WAKE_TEXT_PROTOCOL = "runner-authored/v1"
# The |x: discriminant is part of v1 wire text AND the persisted wake id.
# Changing its encoding requires a new protocol and old-id dedupe; adding
# first-class ledger fields neither changes nor sunsets the v1 identity.

def _wake_opener():
    """Fresh no-redirect opener per call. Module-level would share urllib's
    per-instance redirect state across calls; building per notify keeps every
    delivery attempt stateless (the redirect law must hold attempt after
    attempt, not just the first)."""
    return urllib.request.build_opener(_NoRedirect)

def _wake_ledger_read(run):
    """(rows, settled_ids) from wake.jsonl, fail-open on every shape the file
    can be in (F3): unreadable (a directory), corrupt lines, non-dict records.
    A probe read must never cost a decided run its exit. An instance SETTLES
    (is never re-driven) only on an explicit ``delivered`` that is True-or-None:
    delivered, or nowhere-ever. A false row is try-later and stays open — the
    retry path must exist — and a row without the key (a legacy shape) settles
    nothing."""
    rows, settled = [], set()
    try:
        for l in (run / "wake.jsonl").read_text(encoding="utf-8").splitlines():
            if not l.strip():
                continue
            try:
                rec = json.loads(l)
            except Exception:
                continue
            if not isinstance(rec, dict):
                continue
            rows.append(rec)
            if (rec.get("id") and "delivered" in rec
                    and rec["delivered"] is not False):
                settled.add(rec["id"])
    except Exception:
        pass
    return rows, settled
                                      # Any append fault, like any report
                                      # fault, must never change the delivery
                                      # disposition the caller already earned.

def _wake_rev(run):
    """Durable amendment generation: how many graph.amended events the run's own
    ledger has recorded. Written by the DOOR before the runner ever sees a new
    graph, so it is identical across every respawn of one decision and advances
    exactly when the owner genuinely re-decides the graph — including when an
    amend reverts a gate to a previous definition (A→B→A: the third hold lives
    at a rev the first hold never saw). Fail-open (F3): unreadable ledger reads
    as 0 — a constant, so respawns still dedupe; the worst case after a lost
    ledger is one redelivered nudge, never a suppressed one."""
    try:
        n = 0
        for l in (run / "events.jsonl").read_text(encoding="utf-8").splitlines():
            try:
                ev = json.loads(l)
            except Exception:
                continue
            if isinstance(ev, dict) and ev.get("event") == "graph.amended":
                n += 1
        return n
    except Exception:
        return 0

def _wake_subject_fields(run, key, node=None, graph=None, rev=None):
    """Fields for the persisted trio row (v2 law: _WAKE_SCHEMA).
    Sources, in authority order: a caller-named JSON payload (the commit
    observer's node.action_required key carries node/efp/skey/attempts/rev);
    else the node subject's own committed record (node_rec — same validity law
    as the identity, a stale record contributes honest nulls); else null.
    rev is the durable amendment generation read directly (_wake_rev), or the
    payload's own rev when it carries one. Absent facts stay null — a field
    that exists with a null value answers "no lane", while an absent field
    would be the same hole the regex-era readers fell into. Never raises."""
    fields = {"skey": None, "attempts": None,
              "rev": _wake_rev(run) if rev is None else rev}
    try:
        payload = None
        if isinstance(key, str) and key.startswith("{"):
            try:
                p = json.loads(key)
                payload = p if isinstance(p, dict) else None
            except Exception:
                payload = None
        if payload is not None:
            if isinstance(payload.get("skey"), str):
                fields["skey"] = payload["skey"]
            if type(payload.get("attempts")) is int:
                fields["attempts"] = payload["attempts"]
            if type(payload.get("rev")) is int:
                fields["rev"] = payload["rev"]
            return fields
        if isinstance(node, str) and isinstance(graph, dict):
            byid = {n["id"]: n for n in (graph.get("nodes") or [])
                    if isinstance(n, dict) and n.get("id")}
            n = byid.get(node)
            if n is not None:
                status, rec = node_rec(run, n, byid)
                if status in ("done", "partial", "failed", "skipped") \
                        and isinstance(rec, dict):
                    if isinstance(rec.get("skey"), str):
                        fields["skey"] = rec["skey"]
                    if type(rec.get("attempts")) is int:
                        fields["attempts"] = rec["attempts"]
        return fields
    except Exception:
        return fields

def _wake_resolved_failed(run, graph):
    """The run's ALREADY-COMMITTED failed-node set straight from the node records
    (efp-validated via node_rec — stale/absent records are not facts). Identical
    across a respawn of one decided failure; genuinely new failures (an amend to
    fresh nodes) add ids. Never re-executes a node — the point is to describe the
    decision that already exists, not to reproduce it."""
    try:
        nodes = (graph or {}).get("nodes")
        if not isinstance(nodes, list):
            return None
        byid = {n["id"]: n for n in nodes if isinstance(n, dict) and n.get("id")}
        if not byid:
            return None
        return sorted(nid for nid, n in byid.items()
                      if node_rec(run, n, byid)[0] == "failed")
    except Exception:
        return None

def _wake_failed_node_logs(run, graph):
    """The recorded `log_path` fields of the run's efp-valid COMMITTED FAILED
    nodes (#501): the pointers a woken session would otherwise dig for. Same
    validity law the wake identity already uses (node_rec): a stale or absent
    record is not a fact. A graph the caller did not pass falls back to the
    run's own graph.json — the same on-disk fact the identity's fingerprint
    read rides. Returns None when the node set cannot be resolved at all (no
    graph anywhere, no nodes); otherwise the sorted, de-duplicated list of
    recorded paths — a failed node whose committed record carries no log_path
    (a pre-spawn refusal like inputs/budget/forbidden_model, or a fan-out
    aggregate record) contributes nothing, and an empty resolution surfaces as
    field ABSENCE at the renderer, never a fabricated list (AGENTS rule 8).
    Never raises: an unreadable anything is unresolvable, not a crash."""
    try:
        nodes = (graph or {}).get("nodes")
        if not isinstance(nodes, list):
            nodes = (jload(run / "graph.json", {}) or {}).get("nodes")
        if not isinstance(nodes, list):
            return None
        byid = {n["id"]: n for n in nodes if isinstance(n, dict) and n.get("id")}
        if not byid:
            return None
        logs = []
        for n in byid.values():
            status, rec = node_rec(run, n, byid)
            if status == "failed" and isinstance(rec, dict):
                lp = rec.get("log_path")
                if isinstance(lp, str) and lp.strip():
                    logs.append(lp)
        return sorted(set(logs))
    except Exception:
        return None

# agent-bytes lane (C): the digest's bounds — a few hundred bytes whatever the
# graph size (the wake text is delivered as the agent's next user turn).
_TERMINAL_DIGEST_MAX_FAILED = 5
_TERMINAL_DIGEST_MAX_BYTES = 640

# The once-per-WAKE memo (review finding (a)): the terminal retry ladder
# re-drives ONE notify decision several times, and the digest must be computed
# once per wake INSTANCE, not once per attempt (the reviewer measured it
# recomputed per attempt: 9.8 ms at 400 nodes each time). The key IS the
# instance identity (run, event, tid): a ladder retry re-drives the same tid,
# while an amend landing mid-send mints a NEW one (rev/graph-fingerprint feed
# the discriminant), so the memo can never freeze a digest against a
# re-decided instance. Single entry: bounded by construction; a different
# wake evicts the previous one.
_TERMINAL_DIGEST_MEMO = [None, None]   # [key, digest]


def _terminal_digest(run, graph=None):
    """The compact terminal facts for a run.done/run.partial/run.failed wake.

    The wake text alone forced a follow-up `status` on the most common
    journey (the agent-cost recon of 2026-12-07: an 18.8 KB status for the
    lane's 40-node fixture run — 88 % of journey J1's bytes on that same
    fixture, one run, its own measurement — existed ONLY because run.done
    carried no digest). This is the runner-COMPUTED, inert, JSON-quoted pointer payload
    (#501/est-mnd position, see the authority-law block above): counts by
    node disposition plus the failed/partial node ids with their error_class
    — the harvest death cause a repair/amend decision needs (counts carry
    the exact dispositions; `failed` names the nodes that are not done and
    why) — plus, when committed records carry a `route_challenge` note, the
    challenged node ids under `route_challenged` (est-sy342.104 F1: the same
    presence the `status` node row publishes).

    PARITY LAW (review M1/M2): the digest must never disagree with what
    `status` reports for the same final state — an agent acting on the wake
    without a status call is the whole point. The counts therefore ride the
    read model's OWN derivation, by calling its shared helpers in its own
    order, never a copy of the logic: the graph is read from disk (the one
    source run_state reads — a caller-passed graph can be a boot-time
    snapshot a mid-send amend already superseded), `wfcommon.workflow_nodes`
    applies the verdict filter (#129: an `on_exit` agent is diagnostics,
    never verdict math — M1), `node_rec` is the ONE validity rule (a stale
    or absent record reads pending, never as a fact), and
    `wfcommon.prune_states` applies the derived view (pruned-but-UNCOMMITTED
    nodes read skipped exactly as the read model derives them — M2). `byid`
    is built from the STORED nodes, as run_state builds it.

    Bounded whatever the graph size: at most _TERMINAL_DIGEST_MAX_FAILED
    listed entries, and entries are dropped (the count `failed_more` keeps
    the total exact) until the serialised digest fits
    _TERMINAL_DIGEST_MAX_BYTES. Honest absence: a graph that cannot be
    resolved yields None — the field is omitted, never fabricated (the #501
    omission law). The wake tally is deliberately NOT here: at the text seam
    it is not computed (est-orcj9.27 rides it AFTER the terminal wake so the
    verdict line reports its own delivery), and a pre-wake copy would exclude
    this very wake. Never raises into the run loop."""
    try:
        stored = jload(run / "graph.json", {}) or {}
        nodes = [n for n in (stored.get("nodes") or [])
                 if isinstance(n, dict) and n.get("id")]
        if not nodes:
            return None
        byid = {n["id"]: n for n in nodes}
        verdict = wfcommon.workflow_nodes({**stored, "nodes": nodes})
        states, recs = {}, {}
        memo = {}
        for n in verdict:
            st, rec = node_rec(run, n, byid, memo=memo)
            states[n["id"]] = st
            recs[n["id"]] = rec
        wfcommon.prune_states(verdict, states)   # the read model's derived view, shared
        counts, failed, challenged = {}, [], []
        for nid, st in states.items():
            counts[st] = counts.get(st, 0) + 1
            if st in ("failed", "partial"):
                ent = {"node": nid}
                ec = (recs.get(nid) or {}).get("error_class")
                if isinstance(ec, str) and ec:
                    ent["error_class"] = ec
                failed.append(ent)
            rc = (recs.get(nid) or {}).get("route_challenge")
            if st in ("done", "partial", "failed") and isinstance(rc, str) and rc:
                # est-sy342.104 F1: the commit-with-note challenge — the same
                # presence the `status` node row publishes (PARITY LAW). Insertion
                # order = graph declaration order, the same contract `failed` rides.
                challenged.append(nid)
        digest = {"counts": counts}
        if failed:
            digest["failed"] = failed[:_TERMINAL_DIGEST_MAX_FAILED]
        _chal_rows = challenged[:_TERMINAL_DIGEST_MAX_FAILED]
        if challenged:
            digest["route_challenged"] = _chal_rows
        while (len(json.dumps(digest)) > _TERMINAL_DIGEST_MAX_BYTES
               and digest.get("failed")):
            digest["failed"].pop()
        if failed and len(digest.get("failed") or []) < len(failed):
            digest["failed_more"] = len(failed) - len(digest.get("failed") or [])
        while (len(json.dumps(digest)) > _TERMINAL_DIGEST_MAX_BYTES
               and _chal_rows):
            _chal_rows.pop()
        if challenged and len(_chal_rows) < len(challenged):
            digest["route_challenged_more"] = len(challenged) - len(_chal_rows)
        return digest
    except Exception:
        return None


def _terminal_digest_for_wake(run, event, tid):
    """The digest for ONE wake instance — memoised on the instance identity
    (run, event, tid) so the terminal retry ladder pays for it once per wake,
    not once per attempt. See _TERMINAL_DIGEST_MEMO."""
    key = (str(run), event, tid)
    if _TERMINAL_DIGEST_MEMO[0] == key:
        return _TERMINAL_DIGEST_MEMO[1]
    dg = _terminal_digest(run)
    _TERMINAL_DIGEST_MEMO[:] = [key, dg]
    return dg


def _wake_identity(run, event, key, graph=None, rev=None):
    """THE transition-instance discriminant (B3 law): a string that is IDENTICAL
    across retries/respawns of one lifecycle decision and DIFFERENT for every
    genuinely new decision, computed from ledger-persisted facts BEFORE the POST
    (never from wall-clock or pid). It always carries the durable amendment
    generation rev, plus the decision's own subject:
      explicit key   -> caller-named subject (gate id + definition, crash reason,
                        pre-start reason), rev attached by the caller's format or here;
      run.done       -> the graph fingerprint the run finalized under, + rev;
      run.failed     -> the committed failed-node set + graph fingerprint + rev.
    A failed decision whose node records/graph cannot be read returns None:
    silence is safer than a duplicate paid owner turn."""
    keyed_v1 = f"{event}|x:{key}" if key is not None else None
    if event == "node.action_required":
        # The commit observer captured the revision under graph.lock. Delivery
        # may invoke an owner amend, so never re-bind this transition to its head.
        return keyed_v1
    # rev may be handed in by a caller that already parsed the ledger for this
    # decision (notify shares ONE events.jsonl read across both consumers);
    # None reads it directly, exactly as before.
    rev = _wake_rev(run) if rev is None else rev
    if keyed_v1 is not None:
        return f"{keyed_v1}|r{rev}"
    gfp = None
    try:
        gfp = graph_fingerprint(jload(run / "graph.json", {}) or {})
    except Exception:
        pass
    if gfp is None and event in _WAKE_EVENTS:
        return None                    # known-event facts unreadable: silent, never a duplicate
    if event == "run.done":
        return f"{event}|done:{gfp}|r{rev}"
    if event == "run.failed":
        failed = _wake_resolved_failed(run, graph)
        if failed is None or gfp is None:
            return None
        return f"{event}|failed:{','.join(failed)}@{gfp}|r{rev}"
    if event in _WAKE_EVENTS:
        return None                    # keyed transitions returned above; unkeyed = silent law
    # Unmapped class (est-jbcrw catch-all): deterministic off the durable rev
    # alone — no graph facts needed and never None, so a class gap cannot go
    # silent and retries of one decision still dedupe.
    return f"{event}|unmapped:r{rev}"

def _wake_tid(run_name, event, disc):
    """The wake instance id — ONE recipe: sha256(run|event|discriminant)[:32]
    (the B3 identity), riding the wake POST as Idempotency-Key so the endpoint
    owns retry collapse across transport retries."""
    return hashlib.sha256(f"{run_name}\0{event}\0{disc}".encode()).hexdigest()[:32]


# ---------- native-admission retry CADENCE (bd_2026-11-13-efps) ----------
# Pre-fix, one notify() call made ONE native admission attempt: a first-try
# drop (busy mid-turn, takeover, receipt-window race) wrote a delivered:false
# row and waited to piggyback the NEXT event's re-notify. Mid-flight wakes have
# a next boundary; a TERMINAL wake (run.done/run.failed/…) does not — measured
# on the estate: 108 terminal wakes never settled across 202 run ledgers
# (2026-11-28..29 census), and every busy-session refusal the gateway actually
# named was bucketed as transport_error (421 rows). Two bounded cadences, both
# riding the SAME tid (a settle lands zero extra owner turns, Idempotency-Key
# law): an in-call ladder for retry verdicts inside every notify, and an
# exit-cadence grace for the terminal wake after finalize's first attempt.
# WF_WAKE_NATIVE_ATTEMPTS clamps to [1,8]; 1 restores the one-shot shape.
# WF_WAKE_TERMINAL_DELAYS is a comma list of inter-attempt seconds
# (default 1,3,10,30); "none"/"0"/"" disables the exit-cadence ladder.
WAKE_NATIVE_ATTEMPTS_DEFAULT = 3
WAKE_NATIVE_RETRY_DELAYS = (0.5, 2.0, 5.0)   # after attempt 1, 2, 3+ (tail holds)
WAKE_TERMINAL_RETRY_DELAYS_DEFAULT = (1.0, 3.0, 10.0, 30.0)


def _wake_native_attempts():
    e = os.environ.get("WF_WAKE_NATIVE_ATTEMPTS", "").strip()
    if e:
        try:
            return max(1, min(8, int(e)))
        except ValueError:
            pass
    return WAKE_NATIVE_ATTEMPTS_DEFAULT


def _wake_native_retry_delay(attempt):
    """Backoff after the 1-based attempt that just failed; clamped to the tail."""
    i = min(max(attempt - 1, 0), len(WAKE_NATIVE_RETRY_DELAYS) - 1)
    return WAKE_NATIVE_RETRY_DELAYS[i]


def _wake_terminal_retry_delays():
    e = os.environ.get("WF_WAKE_TERMINAL_DELAYS")
    if e is None:
        return WAKE_TERMINAL_RETRY_DELAYS_DEFAULT
    e = e.strip().lower()
    if e in ("", "none", "off", "0"):
        return ()
    out = []
    for part in e.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            out.append(max(0.0, float(part)))
        except ValueError:
            return WAKE_TERMINAL_RETRY_DELAYS_DEFAULT
    return tuple(out)


_WAKE_NATIVE = None
_WAKE_NATIVE_TRIED = False
_WAKE_NATIVE_INIT_LOCK = threading.Lock()

def _native_wake():
    """Load the optional native wake adapter without changing import paths."""
    global _WAKE_NATIVE, _WAKE_NATIVE_TRIED
    with _WAKE_NATIVE_INIT_LOCK:
        if _WAKE_NATIVE_TRIED:
            return _WAKE_NATIVE
        _WAKE_NATIVE = wfcommon.load_sibling(
            _HERE / "wake_native.py",
            "_hermes_workflows_wake_native", memo=False)
        _WAKE_NATIVE_TRIED = True
        return _WAKE_NATIVE


_NOTICE_SPOOL = None
_NOTICE_SPOOL_TRIED = False
_NOTICE_SPOOL_INIT_LOCK = threading.Lock()

def _notice_spool():
    """est-i9bn0 H: the mid-turn notice spool (notice_spool.py), spec-loaded
    lazily and bound to THIS process's wfcommon. None = absent or unloadable:
    every notice takes today's wake path (the honest-degradation shape, same
    law as _native_wake)."""
    global _NOTICE_SPOOL, _NOTICE_SPOOL_TRIED
    with _NOTICE_SPOOL_INIT_LOCK:
        if _NOTICE_SPOOL_TRIED:
            return _NOTICE_SPOOL
        _NOTICE_SPOOL = wfcommon.load_sibling(
            _HERE / "notice_spool.py",
            "_hermes_workflows_notice_spool", memo=False,
            binder=lambda m: m.bind(wfcommon))
        _NOTICE_SPOOL_TRIED = True
        return _NOTICE_SPOOL

# ---------- wake-burst coalescer with trailing re-check (est-zmizd) ----------
# Ported shape: atbrace:hjs-epl / iw-recon hermes_workflows/hooks.py:50-179
# (SYNTHESIS.md #12): a cross-process mtime-style debounce so a fan-out /
# straggler wake burst costs the owner a bounded number of turns. The audited
# shape DROPS every suppressed event; a dropped tail is a lost transition, so
# this port never drops: a suppressed wake records a PENDING TRAILING RE-CHECK
# due one window after the burst's leading wake, and the re-check re-enters
# notify(); ledger dedupe then makes it cost zero POSTs when the leading wake
# already delivered. Due re-checks drain at the scheduler pass head, and finalize()
# flushes them before the terminal wake, so the final event of any burst
# always lands. Fail-open law (theirs, adopted): any marker-store error fires
# the wake: a double wake is harmless, a lost transition is not.
WAKE_DEBOUNCE_WINDOW_S = 2.0
# Only the repeat-prone mid-flight observation class coalesces; terminal and
# gate wakes are single-instance-per-decision and unchanged.
_WAKE_COALESCE = frozenset({"fanout.stragglers"})

def _wake_debounce_dir(run):
    return run / "wake-debounce"

def _wake_marker_path(run, event):
    return _wake_debounce_dir(run) / (_safe_id(event) + ".json")

def _wake_marker_write(p, st):
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(st))
    os.replace(tmp, p)

def _wake_coalesce_check(run, event, key, now=None, window=None, refire=False):
    """True = fire the wake now; False = suppressed inside the open window, a
    trailing re-check of the LATEST (event, key) pair is scheduled. refire=True
    is the re-check path: it always fires and re-arms the window fresh."""
    try:
        window = WAKE_DEBOUNCE_WINDOW_S if window is None else float(window)
        now = time.time() if now is None else float(now)
        d = _wake_debounce_dir(run)
        d.mkdir(parents=True, exist_ok=True)
        p = _wake_marker_path(run, event)
        st = None if refire else jload(p, None)
        if isinstance(st, dict) and (now - float(st.get("fire_ts", 0.0))) < window:
            st.update({"event": event, "key": key, "pending": True,
                       "due": float(st.get("fire_ts", now)) + window})
            _wake_marker_write(p, st)
            return False
        _wake_marker_write(p, {"event": event, "key": key, "fire_ts": now,
                               "due": now + window, "pending": False})
        return True
    except Exception:
        return True   # fall-through law: the coalescer never eats a transition

def _wake_recheck_armed(run, event, key):
    """est-sy342.22: does the coalescer hold a trailing re-check RIGHT NOW?
    For a coalesced notice this is the only re-drive it ever gets (admission
    writes pending:false; only a duplicate inside the open window re-arms),
    so a miss beside a false marker is a loss like any other event the
    redrive machinery does not hold.
    est-sy342.45 (r807d follow-up): the promise binds to the EXACT wake key,
    not to the event class. A controlled overlapping wave proved why: waves
    share one event class and one marker slot, so a second wave's suppression
    arms the re-check under ITS key while the first wave's miss reads
    `pending:true` and calls itself deferred — a retry promise for an
    instance the re-check will never re-drive. A miss therefore defers only on
    a marker that names its own key. The comparison runs over a canonical JSON
    rendering of both sides: the marker round-trips through json.dumps, so a
    container key would not compare equal to its raw value."""
    try:
        st = jload(_wake_marker_path(run, event), None)
        if not isinstance(st, dict) or not st.get("pending"):
            return False
        dump = lambda v: json.dumps(v, sort_keys=True, default=str)  # noqa: E731
        return st.get("event") == event and dump(st.get("key")) == dump(key)
    except Exception:
        return False

def _wake_drain_rechecks(run, now=None, force=False):
    """Due pending trailing re-checks as (event, key) pairs. READ-ONLY: the
    re-check stays armed until the refire's notify() re-arms the marker, so a
    crash between drain and POST re-drains at the next boundary (at-least-once;
    ledger dedupe bounds the duplicate cost at zero POSTs). force=True ignores
    the due clock: the terminal flush uses it so no pending tail survives the
    runner's last word."""
    out = []
    try:
        d = _wake_debounce_dir(run)
        if not d.is_dir():
            return out
        now = time.time() if now is None else float(now)
        for p in sorted(d.glob("*.json")):
            st = jload(p, None)
            if (not isinstance(st, dict) or not st.get("pending")
                    or (not force and now < float(st.get("due", 0.0)))):
                continue
            out.append((st.get("event"), st.get("key")))
    except Exception:
        return out   # fail-open; a missed drain re-lands on the next boundary
    return out

def _wake_refire_pending(run, graph=None, now=None, force=False, retry_queued=None):
    """Drain due trailing re-checks and re-notify each (refire path).
    `retry_queued` is forwarded to each re-notify (est-sy342.22: the
    last-boundary drain passes False — see _notice_last_boundary_drain for
    the settlement law)."""
    for event, key in _wake_drain_rechecks(run, now=now, force=force):
        if event is None:
            continue
        try:
            notify(run, event, key=key, graph=graph, refire=True,
                   retry_queued=retry_queued)
        except Exception:
            pass   # the marker stays pending: the next boundary tries again

# ---------- NOTICE FUNNEL: state-identity dedupe, cascade coalescing, ----------
# ---------- failed-set delta, loud delivery misses (E10/E11/E13 mnd) ----------
# Measured against: 33 delivered re-notices of which 16 were provably
# zero-info; 7 real failures rendering as one indistinguishable sentence; one
# root failure fanning into 9 'Inspect status once' owner notices in 74 s.
# The funnel's law is one sentence: an OWNER NOTICE must carry a delta of
# state over the last delivered one — a transition with no delta costs an
# audit row in wake.jsonl (`funnel:"suppressed"`, `suppressed:<reason>`,
# delivered False), never an owner turn. The settled-instance dedupe (B3)
# stays the first net (a redrive of one delivered instance writes zero rows);
# the funnel is the net for the SAME state reached over a DIFFERENT instance
# (a different call-site reason string, a bumped crash generation).
#
# Named data shapes (docs/notice-ledger.md is the ledger contract; every
# file lives under the run dir, every write is tmp+os.replace atomic, every
# read fail-opens to "no claim": a store that cannot be read passes the
# transition through, it never eats one):
#   StateIdentity      — sha256[:16] over json [skey, efp, attempts, rev]. A
#                        node record's `attempts` int is the size of the
#                        0..N-1 attempt ladder, so the count IS the
#                        attempts-set; rev is the durable amendment generation
#                        (the #610 amend re-arm law, kept whole under the
#                        delta law).
#   FailedSetBaseline  — notices/failed_set.json
#                        {"state": <current compared state: {"ids": [<sorted
#                        committed failed node ids>], "efps": {id: efp|null},
#                        "rev": int, "crash_gen": int|str|null}>, "at": <iso>}
#   StateIdentityLedger— notices/state_seen.json {"ids": [<hashes>, newest
#                        first, capped]}
#   CascadeRecord      — notices/cascade.json, keyed by root node id:
#                        {"root": id, "error_class": str|null,
#                         "first_at": <epoch>, "members": [<folded ids>],
#                         "notified": <bool>, "key": <wake key str>}
#                        The leading notice of a cascade is HELD here until
#                        the next drain point (scheduler pass head, terminal flush,
#                        runner boot — the same pass-head law as the trailing
#                        re-checks), so the one notice names the root AND
#                        the members folded so far. est-sy342.36: a leading
#                        record OPENS notified=False — the record is the
#                        durable pending fact, and a settled verdict flips it
#                        (the rule the drain already applies); main opened
#                        True before the first POST, so a kill mid-first-attempt
#                        lost the failure with both recovery paths skipping it.
#   NoticeDropRow      — notice_drop.json {"rows": [{"event", "class",
#                        "at", "tid", "outcome", "retry_handle"?}...]} — one
#                        row per delivery miss (est-sy342.22): outcome
#                        "deferred" ONLY while a re-drive is armed for the
#                        instance (retry_handle = the instance id the re-drive
#                        rides), resolved to "delivered" when it lands or
#                        "dropped" when the last attempt dies; a miss with
#                        nothing armed is written "dropped" at once — and a
#                        later delivery under the same tid resolves even a
#                        "dropped" row (est-sy342.48: a drop is a report at
#                        write time, not a seal the ledger's own
#                        delivered:false row already left re-drivable). The class
#                        is the optional wake row's error_class (WAKE_CLASSES).
#                        notice.deferred promises an ARMED re-drive;
#                        notice.drop reports that no retry was armed AT WRITE
#                        TIME: the ledger leaves the instance re-drivable and
#                        a later delivery outranks the report. For the
#                        coalescer term the promise binds to the marker's
#                        EXACT key, not its event class: one slot per event,
#                        so a re-check armed by a sibling wave under another
#                        key re-drives that instance and promises nothing to
#                        this one (est-sy342.45).
#   NoticeRouteStamp   — notice_route.json {"reachable", "error_class",
#                        "at"} — written at runner admission (E11: the
#                        accepted run states its drop risk, not a silent
#                        orphan-outside later).

# Producer vocabulary only; old ledger rows remain readable without validation.
WAKE_CLASSES = frozenset({"missing_endpoint", "http_status", "redirect", "timeout",
                          "transport", "native_refused", "native_retry", "notify_prep",
                          "retry_exhausted", "spooled"})
NOTICE_DIRNAME = "notices"
NOTICE_SEEN_CAP = 200

_NOTICE_DROP_LOCK = threading.Lock()   # est-sy342.64 A1: ONE narrow lock over
#   the notice_drop.json read-modify-write transactions below. The runner
#   already has several writers of that file inside one process — every
#   `_sched_ex` lane thread commits a failed node through
#   save_node -> _notify_node_failure -> notify, and the scheduler pass head
#   runs the drains — so an unguarded read/fold/write loses the row another
#   thread appended while this one was folding (measured on origin/main:
#   concurrent miss+settle writers lost rows, and a reader saw a truncated
#   file). The lock covers the file transaction ONLY — no transport, no emit,
#   no event append runs inside it (tests/test_notice_ledger_sy34264.py A6
#   pins that: a stuck stdout may not hold up another writer of this file).
#   It guards nothing else: the cascade, failed-set and seen-id sites
#   are single writes through _notice_write (tmp + os.replace), not
#   read-modify-writes over a fold.
_NOTICE_CASCADE_LOCK = threading.Lock()   # est-sy342.36: ONE narrow lock over
#   the notices/cascade.json read-modify-write (the fold in _notice_cascade,
#   the settled-flip in _cascade_drain, the open/close flags). The fold side
#   is reached from _notify_node_failure INSIDE graph.lock and the drain flip
#   runs on the notice drain worker thread — a second unlocked writer the
#   est-sy342.64 A1 analysis already predicted for exactly this file. Lock
#   order is ALWAYS graph.lock -> cascade ledger: nothing taken here ever
#   reaches for graph.lock, and no transport, emit or audit line runs inside
#   it (the A6 law: a stuck stdout may not hold another writer of this file).
CASCADE_COALESCE_S = 120.0          # the measured fan: 9 notices over 74 s
GATE_HOLD_TEXT_CLAMP = 2000         # a hold notice is terse; full text lives in status

def _notice_path(run, name):
    return run / NOTICE_DIRNAME / name

def _notice_write(p, doc):
    p.parent.mkdir(parents=True, exist_ok=True)
    # est-sy342.64 A1: the tmp name is per THREAD as well as per process.
    # The runner already has several writers of these files inside ONE
    # process (every `_sched_ex` lane thread commits failed nodes through
    # save_node -> _notify_node_failure -> notify, and the scheduler pass
    # head runs the drains), so a pid-only name lets two threads clobber one
    # tmp file before either replaces it. utf-8 is explicit: the marker text
    # rides owner-authored strings, and a C-locale runner must not lose the
    # write to a UnicodeEncodeError its fail-open net would hide.
    tmp = p.with_name(p.name + f".{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, p)              # a notice fact is a committed fact

def _notice_state_identity(run, key, node=None, graph=None):
    """The state identity of a node-subject transition: a hash over
    (skey, efp, attempts, rev) — the same committed facts wake-observe/v2
    already exposes (E12), never a fresh guess. REV IS part of the identity:
    the #610 amend-generation law is a pinned wake-matrix law (an amendment
    always re-arms the failed node's notice — the operator re-decided the
    graph, so the notice lives at a generation the first one never saw);
    the same state without an intervening amendment is the zero-info
    re-notice E10 exists to cut. None (fail-open: unidentifiable is never
    suppressed) when the facts are absent from both the caller payload
    and the efp-valid committed record."""
    try:
        payload = None
        if isinstance(key, str) and key.startswith("{"):
            try:
                p = json.loads(key)
                payload = p if isinstance(p, dict) else None
            except Exception:
                payload = None
        skey = payload.get("skey") if payload and isinstance(payload.get("skey"), str) else None
        efp_v = payload.get("efp") if payload and isinstance(payload.get("efp"), str) else None
        attempts = payload.get("attempts") if payload and type(payload.get("attempts")) is int else None
        if skey is None or attempts is None or efp_v is None:
            t = _wake_subject_fields(run, key, node=node, graph=graph)
            if skey is None:
                skey = t["skey"]
            if attempts is None:
                attempts = t["attempts"]
            if efp_v is None and isinstance(node, str):
                g = graph if isinstance(graph, dict) else (jload(run / "graph.json", {}) or {})
                byid = {n["id"]: n for n in (g.get("nodes") or [])
                        if isinstance(n, dict) and n.get("id")}
                if node in byid:
                    st, rec = node_rec(run, byid[node], byid)
                    if isinstance(rec, dict) and isinstance(rec.get("efp"), str):
                        efp_v = rec["efp"]
        if skey is None and efp_v is None and attempts is None:
            return None
        rev_v = (payload.get("rev") if payload and type(payload.get("rev")) is int
                 else _wake_rev(run))
        return hashlib.sha256(json.dumps([skey, efp_v, attempts, rev_v],
                                         sort_keys=True).encode()).hexdigest()[:16]
    except Exception:
        return None

def _notice_failed_state(run, graph):
    """(sorted ids, {id: efp}) for the run's efp-valid COMMITTED failed
    records, or None when unresolvable. The per-node efp is part of the state
    identity: a re-failure after an amend is a NEW failure of a DIFFERENT
    node (its definition moved), not an unchanged set — the wake-matrix
    FAILED->DONE->FAILED law, kept whole under the delta law."""
    try:
        nodes = (graph or {}).get("nodes")
        if not isinstance(nodes, list):
            return None
        byid = {n["id"]: n for n in nodes if isinstance(n, dict) and n.get("id")}
        if not byid:
            return None
        ids, efps = [], {}
        for nid, n in byid.items():
            st, rec = node_rec(run, n, byid)
            if st == "failed":
                ids.append(nid)
                efps[nid] = rec.get("efp") if isinstance(rec, dict) and isinstance(rec.get("efp"), str) else None
        return sorted(ids), {k: efps[k] for k in sorted(efps)}
    except Exception:
        return None

def _notice_crash_gen(key):
    """The durable crash generation a keyed crash notice carries (crash:gN),
    or None. A later crash is a NEW runner-process death — new state under
    the delta law — even when the committed failed set never moved (the
    wake-matrix catchable-crash pin)."""
    if isinstance(key, str) and key.startswith("crash:g"):
        tail = key[len("crash:g"):]
        try:
            return int(tail)
        except ValueError:
            return key
    return None

def _notice_funnel(run, event, key, node, graph):
    """(reason, pointers): reason None = the transition carries a delta and
    may reach the owner; pointers are the delta fields the notice renders.
    run.failed compares the COMMITTED failed SET WITH PER-NODE EFPS + the
    amendment rev + crash generation (delta law: with no amend and no new
    crash, a re-notice of an unchanged set under any reason string is
    zero-info and re-notices zero times; a change — new id, moved efp, a
    genuine amendment generation, or a later crash generation — emits one
    notice rendering the newly-failed node ids).
    node.action_required compares the state identity
    against the delivered ledger (a redrive of one instance was already cut
    by the settled check — this catches the same state over a new instance).
    Every other class (gate.held, run.done, stragglers, catch-all) passes:
    one decision, one instance, B3 law unchanged."""
    try:
        if event == "run.failed":
            g = graph if isinstance(graph, dict) else (jload(run / "graph.json", {}) or {})
            st = _notice_failed_state(run, g)
            if st is None:
                return None, {}          # unresolvable: no claim, never a suppression
            ids, efps = st
            # The comparison is over the failed SET (ids + per-node efp) plus
            # the durable amendment generation and crash generation: an amend
            # RE-DECIDES the run (#610/B3 law — a reverted definition still
            # lives at a rev the first notice never saw), and a later crash is
            # a new runner-process death, so both re-arm the delta. With no
            # amendment and no new crash, a re-notice of the same set — under
            # any call-site reason string — is zero-info (E10: an unchanged
            # set re-notices zero times).
            cur = {"ids": ids, "efps": efps, "rev": _wake_rev(run),
                   "crash_gen": _notice_crash_gen(key)}
            base = jload(_notice_path(run, "failed_set.json"), {}) or {}
            prev = base.get("state") if isinstance(base.get("state"), dict) else None
            if prev == cur:
                return "failed_set_unchanged", {}
            if not isinstance(prev, dict):
                delta = list(ids)
            else:
                pids, pef = prev.get("ids") or [], prev.get("efps") or {}
                delta = sorted(i for i in ids if i not in pids or pef.get(i) != efps.get(i))
            return None, {"failed_delta": delta, "failed_set": ids, "__base": cur}
        if event == "node.action_required":
            ident = _notice_state_identity(run, key, node=node, graph=graph)
            if ident is None:
                return None, {}
            seen = (jload(_notice_path(run, "state_seen.json"), {}) or {}).get("ids") or []
            if ident in seen:
                return "state_identity_delivered", {}
            return None, {"__state_identity": ident}
    except Exception:
        pass
    return None, {}

def _notice_funnel_after_deliver(run, event, funnel):
    """A funnel-passed transition whose delivery SETTLED (delivered or
    nowhere-ever — the tri-state law's settled classes) moves the baselines:
    the failed-set state and/or the seen state identity. A try-later False
    leaves them stale, so the retry path re-notices — the funnel never
    suppresses what never landed."""
    try:
        if event == "run.failed" and "__base" in funnel:
            _notice_write(_notice_path(run, "failed_set.json"),
                          {"state": funnel["__base"], "at": now()})
        elif event == "node.action_required" and funnel.get("__state_identity"):
            p = _notice_path(run, "state_seen.json")
            ids = (jload(p, {}) or {}).get("ids") or []
            ident = funnel["__state_identity"]
            # est-sy342.64 A2: the doc caps the LEDGER at NOTICE_SEEN_CAP; the
            # old expression sliced the TAIL to the cap and prepended the new
            # id outside the slice, so the steady state was 201. Cap the whole
            # list — newest first.
            _notice_write(p, {"ids": ([ident] + [i for i in ids
                                                 if i != ident])[:NOTICE_SEEN_CAP]})
    except Exception:
        pass

def _notice_audit_row(run, event, reason, key=None, node=None, graph=None):
    """One wake.jsonl audit row per funnel suppression — the difference
    between a suppression and a hole (the WF-GRAFT-1 legibility law): the
    re-notice is recorded, reason-typed, and cost the owner zero turns."""
    try:
        _wake_append(run, {"ts": now(), "event": event, "run_id": run.name,
                           "funnel": "suppressed", "suppressed": reason,
                           "delivered": False,
                           **_wake_subject_fields(run, key, node=node, graph=graph)})
        print(f"WORKFLOW_WAKE_SUPPRESSED {run.name} {event} {reason}")
    except Exception:
        pass

def _notice_failed_ancestors(node_id, byid):
    """Transitive `after`-ancestors of a node (cycle-safe walk)."""
    seen, stack = set(), list((byid.get(node_id) or {}).get("after") or [])
    while stack:
        a = stack.pop()
        if a in seen or a not in byid:
            continue
        seen.add(a)
        stack.extend(byid[a].get("after") or [])
    return seen

def _notice_causal_root(run, node_id, byid):
    """The topologically-highest COMMITTED-FAILED ancestor of a node (the
    root of a causal cascade), None when no failed ancestor exists. When
    several incomparable failed ancestors exist the smallest node id is the
    deterministic root (rule 6: one derivation, no wall-clock, no pid)."""
    try:
        anc = _notice_failed_ancestors(node_id, byid)
        failed = {a for a in anc if node_rec(run, byid[a], byid)[0] == "failed"}
        roots = [a for a in failed
                 if not (failed & _notice_failed_ancestors(a, byid))]
        return min(roots) if roots else None
    except Exception:
        return None

def _notice_cascade(run, node_id, rec, byid, key):
    """One committed node failure meets the cascade record (E10 fan net).
    Returns True = NO notice for this commit — it folded under an open
    cascade root (its audit row names the root) — or it is the silent
    redrive of an already-accounted commit (the pass-head observation loop
    re-notices every failed node every tick). Returns False = this commit
    leads its own cascade: the caller notices it IMMEDIATELY (the 610
    actionable-transition law: a committed failure wakes the owner while
    independent siblings still run) and opens the record. Folded members
    ride the record's member list; the terminal run.failed delta renders
    the whole newly-failed set. Deterministic: the causal (topologically-
    highest committed-failed ancestor) fold wins; else the same
    error_class inside the coalesce window (the gateway-death fan: siblings
    with no edges between them, one shared typed cause, 74 s apart at the
    limit). Only a broken store (False, no record) degrades to the plain
    pre-funnel per-commit notice: the coalescer never eats a transition.
    est-sy342.36: the leading record OPENS notified=False — the caller's send
    (synchronous on a lane commit, or handed to the bounded drain at the
    scheduler) is what closes it, so the pending fact is durable BEFORE any
    POST exists. While that record is OPEN a redrive under a MOVED key (an
    ordinary amend advanced the generation the key carries) is silent and
    leaves the key untouched: the obligation stays exact-key owned by the
    instance that already missed its POST, is retried across the revision and
    the final failed-close drain, and the revision delta re-arms through the
    fold once the old instance settles (hold 7526554680: re-keying an open
    record stranded the refused notice's deferral forever). The whole
    read-fold-write runs as one transaction under
    _NOTICE_CASCADE_LOCK (taken inside graph.lock — order graph.lock ->
    cascade ledger, never the reverse) and the fold's audit row + stdout line
    are emitted after the release: a stuck stdout may not hold another writer
    of this file (est-sy342.64 A6, extended to this ledger)."""
    try:
        p = _notice_path(run, "cascade.json")
        folded_into = None
        with _NOTICE_CASCADE_LOCK:
            doc = jload(p, {}) or {}
            if not isinstance(doc, dict):
                doc = {}
            now_s = time.time()
            e = doc.get(node_id)
            if isinstance(e, dict) and e.get("key") == key:
                return False if not e.get("notified") else True   # redrive: silent once notified
            if isinstance(e, dict) and not e.get("notified"):
                # est-sy342.36 (hold 7526554680): an OPEN obligation keeps its
                # EXACT key. A graph revision moves a re-drive's key, but the
                # pending fact is the instance that already missed its POST —
                # re-keying here strands its notice_drop deferral (no boundary
                # can name that tid again) and the failed-close drain then
                # settles a revision id that was never retried. The revision
                # delta still gets its notice: once the old instance settles
                # the record is closed and a later observation takes the fold
                # path below and re-opens it under the new key — main's
                # redrive-then-rearm order, minus the re-key.
                return True
            ecls = rec.get("error_class") if isinstance(rec.get("error_class"), str) else None
            causal = _notice_causal_root(run, node_id, byid)
            target = None
            if causal is not None and causal != node_id:
                target = causal                       # causal fold wins over the class window
            else:
                for rid, e in doc.items():
                    if (isinstance(e, dict) and rid != node_id
                            and e.get("error_class") == ecls
                            and now_s - float(e.get("first_at", 0.0)) < CASCADE_COALESCE_S):
                        target = rid
                        break
            if target is not None:
                e = doc.get(target)
                if isinstance(e, dict) and node_id in (e.get("members") or []):
                    return True                       # member redrive: silent, no duplicate row
                if not isinstance(e, dict):
                    # the root's own commit predates the funnel (or the record is
                    # junk): its direct notice already went out — open a fold
                    # record marked notified so nothing ever double-notifies.
                    e = {"root": target, "error_class": ecls, "first_at": now_s,
                         "members": [], "notified": True, "key": key}
                members = e.get("members") if isinstance(e.get("members"), list) else []
                e["members"] = members + [node_id]
                doc[target] = e
                _notice_write(p, doc)
                folded_into = target
            else:
                doc[node_id] = {"root": node_id, "error_class": ecls, "first_at": now_s,
                                "members": [], "notified": False, "key": key}
                _notice_write(p, doc)
        if folded_into is not None:
            _notice_audit_row(run, "node.action_required", f"cascade_of={folded_into}",
                              key=key, node=node_id, graph={"nodes": list(byid.values())})
            return True
        return False                              # this commit leads: caller notices now
    except Exception:
        return False

def _notice_cascade_state(run, node_id):
    """{root, members} for a just-opened cascade record (the leading notice's
    count pointer); None when unresolvable (pointer omission, never a 0-lie
    about a store we could not read)."""
    try:
        e = (jload(_notice_path(run, "cascade.json"), {}) or {}).get(node_id)
        if not isinstance(e, dict):
            return None
        members = [m for m in (e.get("members") or []) if isinstance(m, str)]
        return {"root": e.get("root") or node_id, "members": members}
    except Exception:
        return None

def _notice_cascade_flag(run, node_id, notified):
    """est-sy342.36: the ONE _NOTICE_CASCADE_LOCK transaction that moves a
    record's notified flag (False = open pending — a redrive keeps the tri-state
    retry line; True = settled, silent thereafter). Fail-open like every marker
    write: an unreadable store claims nothing either way."""
    try:
        p = _notice_path(run, "cascade.json")
        with _NOTICE_CASCADE_LOCK:
            doc = jload(p, {}) or {}
            e = doc.get(node_id) if isinstance(doc, dict) else None
            if isinstance(e, dict) and bool(e.get("notified")) != bool(notified):
                e["notified"] = bool(notified)
                _notice_write(p, doc)
    except Exception:
        pass

def _notice_cascade_reopen(run, node_id):
    """A leading notice that came back UNDELIVERED leaves its record open
    (notified=False): the pass-head redrive and the drain net re-notice it
    under the same instance id until the tri-state row settles."""
    _notice_cascade_flag(run, node_id, False)

def _cascade_drain(run, graph=None, retry_queued=None):
    """Retry net for cascade records whose leading notice never settled (a
    record opened notified=False by a crashed first pass, by the est-sy342.36
    drain handoff, or by an undelivered attempt held open by the tri-state
    law). Drains at the scheduler pass head (on the ONE bounded notice drain
    worker) and the terminal flush — the same points the trailing re-checks
    use. `retry_queued` is forwarded to each re-notify (est-sy342.22: the
    last-boundary drain passes False — see _notice_last_boundary_drain for
    the settlement law).

    est-sy342.36: the read and the flip are two short transactions under
    _NOTICE_CASCADE_LOCK and the sends run UNLOCKED (no transport inside the
    ledger lock — the est-sy342.64 A6 law, and no fold can stall behind a
    blocked admission). The flip re-reads the store and touches only the
    settled records' own flag, so a member that folded while a send was in
    flight keeps its member (review finding 3's mutation made structurally
    impossible). Fairness is per-record: every open record is attempted once
    per scan, in sorted(rid) order — a re-offer cannot move anything because
    nothing is inserted."""
    try:
        p = _notice_path(run, "cascade.json")
        with _NOTICE_CASCADE_LOCK:
            doc = jload(p, None)
        if not isinstance(doc, dict) or not doc:
            return
        settled = []
        for rid, e in sorted(doc.items()):
            if not isinstance(e, dict) or e.get("notified"):
                continue
            members = [m for m in (e.get("members") or []) if isinstance(m, str)]
            verdict = notify(run, "node.action_required", key=e.get("key"),
                             node=rid, graph=graph,
                             cascade={"root": rid, "members": members},
                             retry_queued=retry_queued)
            if verdict != "undelivered":
                settled.append(rid)
        if settled:
            with _NOTICE_CASCADE_LOCK:
                fresh = jload(p, None)
                if isinstance(fresh, dict):
                    dirty = False
                    for rid in settled:
                        e = fresh.get(rid)
                        if isinstance(e, dict) and not e.get("notified"):
                            e["notified"] = True
                            dirty = True
                    if dirty:
                        _notice_write(p, fresh)
    except Exception:
        pass

def _notice_last_boundary_drain(run, graph, close_detail=None, close_verdict=None):
    """est-sy342.22 (r807 must_fix a): finalize's two last-boundary drains as
    ONE call, so a deferral never outlives the machinery that promised its
    re-drive. Every open cascade record and every armed trailing re-check
    gets its final re-notify with retry_queued=False: the promise is honored
    by DELIVERING (the marker rows resolve to delivered) or by reporting the
    loss exactly once — a `notice.drop` row that closes every deferred row
    under the same tid to dropped, with the class the transport named, and
    it rides the same drop suffix/tally machinery as any other loss.
    finalize() runs this before the terminal wake; so does every failed-close
    that shares its exit code path (aborted, blocked-by-failed, dead end,
    effect receipt, graph stuck) — placed AFTER the `_recheck_or` REPASS
    gate, because a reload means another pass WILL run and its pass-head
    drain keeps those deferrals genuinely armed. A failed-close caller also
    hands in its line `close_detail` and the settled `_recheck_or` verdict:
    the helper then emits `WORKFLOW_FAILED <run><detail>` with
    `_wake_verdict_suffix` AFTER this drain, the same order finalize keeps,
    so the blocked verdict states the wake truth the drain just settled
    (r807b). STOP PRECEDENCE (r807c): when the recheck consumed an accepted
    stop, the recheck already emitted `WORKFLOW_STOPPED` and the run did NOT
    end failed — the drain still settles the deferrals, but no failure line
    follows, so `WORKFLOW_STOPPED` stays the LAST lifecycle line on stdout
    at every close that can consume a stop.

    est-sy342.36: the call opens with the BOUNDED join of the run's notice
    drain worker (see _notice_drain_request): every close boundary —
    finalize's drain-before-terminal-wake and every failed-close arm — first
    lets the one in-flight send settle (bounded by the transport's own
    ceiling), then runs main's forced drains synchronously, then prints its
    close line. Main's terminal-wake / last-boundary-drain / WORKFLOW_FAILED
    order is byte-identical at every arm; nothing here promises
    terminal-last."""
    _notice_drain_join(run)
    _cascade_drain(run, graph=graph, retry_queued=False)
    _wake_refire_pending(run, graph=graph, force=True, retry_queued=False)
    if close_detail is not None and close_verdict != "stopped":
        emit(f"WORKFLOW_FAILED {run.name}{close_detail}" + _wake_verdict_suffix(run))

# ---------- ONE bounded notice drain worker (est-sy342.36) ----------
# The scheduler pass must never wait on notice transport: every seam that
# used to run the deferred-notice machinery synchronously (the pass-head
# trailing refire, the pass-head cascade drain, the pass-head leading-failure
# notify, and the gate.held announce — the one notice call whose verdict main
# discards) now (1) ensures the durable pending fact is already on disk (an
# open cascade record notified:False, an armed exact-key marker, or the just
# committed held face), (2) triggers this worker, (3) continues the pass. The
# worker runs the EXISTING drain functions; no queue, no thread per send: one
# daemon thread per run, one slot, ONE scan per trigger — a trigger while a
# scan is in flight adds no work (the durable stores are the pending set and
# every boundary re-scans them whole), so pending facts cost at most one
# bounded attempt per boundary and a lost trigger costs latency, never a
# transition. Bounds: one scan's wall is capped by the transport's
# own per-attempt ceilings (wake_native.py DISCOVER 2 s + ADMIT 60 s, the
# 0.5/2/5 s in-call delays, attempts clamp 8 — ~187 s per notice at
# defaults), so a wedged slot self-clears and cannot poison the cadence
# forever; every close boundary joins it bounded (see
# _notice_last_boundary_drain). Fair ordering: _cascade_drain attempts every
# open record once per scan in sorted(rid) order — the reviewer's A,A,A,A,B
# starvation is unrepresentable because there is no insertion. Delivery truth
# is unchanged by construction: the same rows, the same fields, the same
# settle/reconcile/abandon laws, only later in wall time; a handed-off notice
# is "delivered" under exactly the same predicate as a synchronous one, and
# the pass never reports delivered for an in-flight send (the handoff seams
# never call notify at all — the worker does). The worker is a lossy
# accelerator: any death before a delivered:true row leaves the durable fact
# open and the next pass head (or the forced boundary drain) re-presents it,
# so the crash window is strictly SMALLER than main's (main opened the
# cascade record notified:True before the first POST and lost the failure on
# a mid-first-attempt kill). _notice_abandon keeps its law — no ladder
# deferral outlives a live runner — because the terminal ladder only ever
# runs on the joined thread.

_NOTICE_DRAIN_LOCK = threading.Lock()   # guards the slots below (never transport)
_NOTICE_DRAINS = {}                     # str(run) -> one drain slot per run
# The join bound at the shipped defaults: attempts x the per-attempt ceiling + the
# in-call delay ladder (0.5/2/5 s) + a 5 s render margin. The per-attempt cost is
# the native wake's own bound (wake_native.DISCOVER_TIMEOUT_S 2.0 +
# ADMIT_DEADLINE_S 60.0 = 62.0) PLUS 2 x OFFER_FOLD_DEADLINE_S (10.0 each at the
# shipped default): the seam sweeps the owner's spool inside the same attempt, and
# one sweep can hold a fold on the native leg AND on the deferred legacy leg, so an
# attempt legitimately costs 82 s and a scan sitting inside a legitimate fold must
# not be join-timed-out — that timeout fail-opens into an inline re-send of a notice
# whose fold may still land (est-sy342.96 item 2; the same double item 1 closes).
# The render margin (est-sy342.117 item 4): the comment always claimed
# it; the constant had only the ladder, so a scan that finishes its last attempt
# on time and then renders/settles was join-timed-out with zero headroom. The
# literals are the shipped defaults rather than an import: the spool loader
# (wf._notice_spool) resolves the plugin directory at call time and returns None
# before that, so a module-level cross-import would put a load-order dependency on
# the spool's own presence in front of one number. Leg 12h of
# tests/test_notice_batch_i9bn0.py reads the real knobs and goes RED on any drift; a
# knob you widen without widening this bound turns that leg RED on purpose.
# The ladder term is the SUM OF ALL THREE delays (7.5) although one in-call
# attempt sleeps only the 2 inter-attempt gaps (0.5 + 2.0): the tail rung is
# deliberate conservatism (est-sy342.132 FU-C, ruling recorded here) — a
# deferred re-drive at the drain tail re-arms the ladder, so one notice
# lifetime can legitimately burn the full 3-rung sequence across its attempts,
# and a join bound that reserved only the in-call gaps would fail open into a
# redundant inline re-send while a legitimate re-drive is still in flight.
_NOTICE_DRAIN_JOIN_TIMEOUT_S = 3 * (62.0 + 2 * 10.0) + 7.5 + 5.0


def _notice_drain_request(run, graph=None, announce=None):
    """Trigger this run's ONE bounded drain. Returns without touching the
    transport; the durable pending fact is already committed at every call
    site. `announce` = (wake-key, gate-id) hands off the scheduler gate.held
    announce (its verdict is main's discarded one); repeated announces of one
    key coalesce into the same slot, so the handoff never grows a queue entry
    per send (bounded by the run's distinct gate definitions). A trigger
    while a scan is already in flight adds no work: every pending fact is
    durable and the next pass head (or the close-boundary join + forced
    drain) re-scans it — one bounded attempt per boundary, never a thread or
    queue entry per send."""
    with _NOTICE_DRAIN_LOCK:
        st = _NOTICE_DRAINS.get(str(run))
        if st is None:
            st = {"thread": None, "graph": None, "jobs": {}}
            _NOTICE_DRAINS[str(run)] = st
        if graph is not None:
            st["graph"] = graph
        if announce is not None:
            st["jobs"][str(announce[0])] = (str(announce[0]), announce[1])
        th = st["thread"]
        if th is not None and th.is_alive():
            return                          # the running scan owns this boundary
        t = threading.Thread(target=_notice_drain_pass, args=(run, st),
                             name="wf-notice-drain", daemon=True)
        st["thread"] = t
    t.start()


def _notice_drain_pass(run, st):
    """The worker body: ONE scan (every open record once, in sorted(rid)
    order — fairness per record, not per arrival), then the slot is released
    for the next boundary. A scan that dies mid-send leaves every pending
    fact durable — exactly the at-least-once law the pass-head drains
    already had, so a re-drive is always the NEXT boundary's single bounded
    attempt."""
    try:
        with _NOTICE_DRAIN_LOCK:
            graph = st["graph"]
            jobs = sorted(st["jobs"].values())
            st["jobs"] = {}
        try:
            _cascade_drain(run, graph=graph)
            _wake_refire_pending(run, graph=graph)
            for _key, _node in jobs:
                notify(run, "gate.held", key=_key, node=_node)
        except Exception:
            pass     # the durable facts outlive the thread; next boundary
    finally:
        with _NOTICE_DRAIN_LOCK:
            if st.get("thread") is threading.current_thread():
                st["thread"] = None


def _notice_drain_join(run, timeout=None):
    """Bounded join of the run's drain worker, run by every close boundary
    BEFORE its forced drains (ruling (c)). A timeout is fail-open like every
    notice seam: the forced inline drain re-sends whatever the worker still
    holds under the SAME tid (the Idempotency-Key law collapses the pair to
    one owner turn) and the worker's own flip merges under the cascade lock
    when it lands."""
    with _NOTICE_DRAIN_LOCK:
        st = _NOTICE_DRAINS.get(str(run))
        th = st["thread"] if st is not None else None
    if th is not None and th.is_alive():
        th.join(_NOTICE_DRAIN_JOIN_TIMEOUT_S if timeout is None else timeout)

def _notice_class_of_error(err):
    e = str(err or "")
    if "redirect" in e:
        return "redirect"
    if e.startswith("HTTP "):
        return "http_status"
    if "timeout" in e:
        return "timeout"
    return "transport"

def _notice_miss(run, event, rec, deferred):
    """E11 (est-sy342.22: named by settlement): a delivery miss is LOUD where
    status can see it — a typed notice_drop.json row, an events.jsonl line,
    and a stdout lifecycle line. The run's own verdict was already decided;
    this records only that nobody was told, and HOW. A deferral is a PROMISE:
    `deferred` is decided by the caller from the machinery that holds the
    instance (a ladder rung still to fire, an open cascade record, an armed
    trailing re-check) — never from the transport verdict, because
    retryability is not a scheduled re-drive. A deferred row carries the retry
    handle (the instance tid — the same id the wake.jsonl row rides and the
    wire sends as Idempotency-Key); a miss with nothing armed is the loss
    main reported: notice.drop, and it closes any older deferred rows under
    the same tid, so the marker read top-to-bottom is the miss's final
    state — until a delivery under that tid outranks it: _notice_settle
    resolves EVERY row under the id, reported drops included
    (est-sy342.48)."""
    try:
        p = run / "notice_drop.json"
        # est-sy342.64 A1: the read, the fold and the write are ONE transaction
        # under the drop-file lock (a lane thread can be mid-append on this very
        # file), and the write goes through _notice_write — tmp + os.replace,
        # so a reader never sees a half-written marker and no tmp is left.
        with _NOTICE_DROP_LOCK:
            doc = jload(p, {}) or {}
            rows = doc.get("rows") if isinstance(doc.get("rows"), list) else []
            cls = rec.get("error_class") or _notice_class_of_error(rec.get("error"))
            row = {"event": event, "class": cls, "at": now(), "tid": rec.get("id"),
                   "outcome": "deferred" if deferred else "dropped"}
            if deferred:
                row["retry_handle"] = rec.get("id")
            rows.append(row)
            if not deferred:
                for r in rows[:-1]:
                    if (isinstance(r, dict) and r.get("outcome") == "deferred"
                            and r.get("tid") == rec.get("id")):
                        r["outcome"] = "dropped"
            _notice_write(p, {"rows": rows[-200:]})
    except Exception:
        return                      # nothing durable: the channels name nothing
    # est-qcoa9 (the _notice_abandon r5 law, mirrored): the marker is durable
    # now, so the two report channels are isolated PER CHANNEL — a faulted
    # log() (events.jsonl unwritable) must not forfeit the stdout naming for
    # a row already marked dropped/deferred, and a faulted stdout must not
    # forfeit the events name; one report fault forfeits its own line only.
    # A marker that never became durable names NOTHING: the channels report
    # recorded losses, not hoped-for ones.
    # `notice_event` (not `event`): log() spreads kwargs OVER the event
    # name — an `event=` kwarg would rename the miss row into a duplicate
    # of the notice's own lifecycle line and confuse every events reader.
    if deferred:
        try:
            log(run, "notice.deferred", notice_event=event, error_class=cls,
                retry_handle=rec.get("id"))
        except Exception:
            pass
        try:
            emit(f"WORKFLOW_NOTICE_DEFERRED {run.name} {event} {cls} "
                 f"retry={rec.get('id')}")
        except Exception:
            pass
    else:
        try:
            log(run, "notice.drop", notice_event=event, error_class=cls)
        except Exception:
            pass
        try:
            emit(f"WORKFLOW_NOTICE_DROP {run.name} {event} {cls}")
        except Exception:
            pass

def _notice_settle(run, tid):
    """est-sy342.22: a deferral that later delivered RESOLVES in the marker —
    its open rows flip outcome deferred -> delivered (append-time history
    lives in events.jsonl; the marker carries the settled state). This is
    what keeps the finalize-line suffix honest: a wake that deferred and
    then landed is not a miss. est-sy342.48: so does a REPORTED drop resolve
    — a boundary-drain drop rides a delivered:false wake row, which the
    dedupe law leaves re-drivable across a restart, and a delivery landing
    on that same tid outranks the earlier report: the marker's final state
    for the instance is delivered and the verdict line carries no stale
    notice_drop= beside a tally that counts it delivered. Fail-open like
    every marker write."""
    try:
        p = run / "notice_drop.json"
        # est-sy342.64 A1: the flip is a read-modify-write — one drop-file
        # transaction, written through _notice_write (tmp + os.replace).
        with _NOTICE_DROP_LOCK:
            doc = jload(p, {}) or {}
            rows = doc.get("rows") if isinstance(doc.get("rows"), list) else []
            dirty = False
            for r in rows:
                if (isinstance(r, dict)
                        and r.get("outcome", "dropped") in ("deferred", "dropped")
                        and r.get("tid") == tid):
                    r["outcome"] = "delivered"
                    dirty = True
            if dirty:
                _notice_write(p, {"rows": rows[-200:]})
    except Exception:
        pass

def _notice_reconcile_ledger(run, rows):
    """est-sy342.48 pass 2: a delivery already ON DISK outranks every
    reported drop, even when the settle leg never ran. The settled-id dedupe
    returns "delivered" BEFORE any _notice_settle call, so a delivered:true
    row written by a pre-upgrade runner — or by a runner killed between
    _wake_append and the settle — left the instance's marker rows unresolved
    forever: the replay cost zero POSTs and zero rows (right), yet the
    verdict line kept riding a stale notice_drop=<class> beside a tally
    counting the instance delivered. The ledger read that feeds the dedupe
    therefore reconciles the marker against the EXPLICIT delivered:true rows
    it already carries — the same flip _notice_settle performs on the
    fresh-delivery path, driven by the ledger fact instead of the POST, no
    second scan added. A delivered:null (nowhere-ever) id flips nothing: its
    drop is the dead-ladder loss the verdict line must keep riding, and the
    tri-state law (test_wake_delivery_truth_orcj27) stays pinned. Fail-open
    like every marker write; write only when a row actually moves."""
    try:
        delivered = {r.get("id") for r in rows
                     if isinstance(r, dict) and r.get("delivered") is True
                     and r.get("id")}
        if not delivered:
            return
        p = run / "notice_drop.json"
        # est-sy342.64 A1: the flip is a read-modify-write — one drop-file
        # transaction, written through _notice_write (tmp + os.replace).
        with _NOTICE_DROP_LOCK:
            doc = jload(p, {}) or {}
            mrows = doc.get("rows") if isinstance(doc.get("rows"), list) else []
            dirty = False
            for m in mrows:
                if (isinstance(m, dict)
                        and m.get("outcome", "dropped") != "delivered"
                        and m.get("tid") in delivered):
                    m["outcome"] = "delivered"
                    dirty = True
            if dirty:
                _notice_write(p, {"rows": mrows[-200:]})
    except Exception:
        pass

def _notice_abandon(run, tids):
    """est-sy342.46 r3 (R6/R8): the settle seam's twin of _notice_settle. A
    deferral's life ends with the runner: docs/notice-ledger.md — it becomes
    `dropped` when the last attempt dies, never later than the runner itself.
    When the terminal ladder EXHAUSTS, the settle row is that last boundary;
    no subsequent miss can name a deferral's tid and flip it after the runner
    is gone (the flip loop lives in _notice_miss) — the marker would promise a
    re-drive forever that the dedupe law already forbids. Close those rows as
    dropped alongside the settle append, naming each loss on events.jsonl and
    stdout exactly like _notice_miss does (est-sy342.46 r4: a flip the
    loss-readers cannot see is a silent loss). r6 (est-tuabe): the r3 filter
    named only the tid carried in tid_out["tid"], and an amend between an
    early rung and the final one recomputes the id mid-ladder — the OLD tid's
    rows strand with no boundary left to name them, the same class r3 killed
    one seam wider. So the abandonment names EVERY id the ladder carried at a
    delivery-result boundary (`tid_out["tids"]`): exactly the instances whose
    rung-armed promises died with this ladder. NOT marker-wide and NOT
    event-wide — a deferral another arm holds (an open cascade record, an
    armed trailing re-check — the last-boundary drain's, §8/§8c) rides a tid
    this ladder never carried, and flipping it here would steal the drain's
    final re-drive (r6 measured it: a marker-wide read reds §8's refused and
    §8b's delivered faces). Fail-open like every marker write."""
    try:
        p = run / "notice_drop.json"
        # est-sy342.64 A1: the flip is a read-modify-write — one drop-file
        # transaction, written through _notice_write (tmp + os.replace). The
        # transaction is the ONLY thing the lock covers: the report below runs
        # after the release, so a stuck stdout or an unwritable events.jsonl
        # can never hold up another writer of this file (est-qcoa9's per-channel
        # isolation and A6's lock scope are the same law).
        with _NOTICE_DROP_LOCK:
            doc = jload(p, {}) or {}
            rows = doc.get("rows") if isinstance(doc.get("rows"), list) else []
            flipped = []
            for r in rows:
                if (isinstance(r, dict) and r.get("outcome") == "deferred"
                        and r.get("tid") in tids):
                    r["outcome"] = "dropped"
                    flipped.append(r)
            if flipped:
                _notice_write(p, {"rows": rows[-200:]})
        # est-sy342.46 r4 (R7): a flip the loss-readers cannot see is a
        # silent loss — name each closed deferral exactly like _notice_miss
        # would, from the row's own fields, after the durable write. The
        # ordinary path flipped its rows inside _notice_miss already, so
        # this fires only for the abandonment and never duplicates.
        # r5 (R6): isolation is PER ROW AND PER CHANNEL — one report fault
        # forfeits its own line only; every flipped row's events.jsonl
        # name is attempted regardless of an earlier stdout fault.
        for r in flipped:
            cls = r.get("class") or "unknown"
            try:
                log(run, "notice.drop", notice_event=r.get("event"), error_class=cls)
            except Exception:
                pass
            try:
                emit(f"WORKFLOW_NOTICE_DROP {run.name} {r.get('event','?')} {cls}")
            except Exception:
                pass
    except Exception:
        pass

def _notice_drop_suffix(run):
    """The finalize line's tail (E11 acceptance: a later failed delivery
    appends notice_drop=<class> next to run.done) — the LAST recorded miss
    class, from the same durable marker status reads. est-sy342.22: only an
    UNRESOLVED loss rides the verdict line — rows still open on an armed
    re-drive (outcome:"deferred") or resolved by a later delivery are
    skipped. A legacy row without `outcome` is the pre-split shape: a drop."""
    try:
        doc = jload(run / "notice_drop.json", {}) or {}
        rows = doc.get("rows") if isinstance(doc.get("rows"), list) else []
        for r in reversed(rows):
            if isinstance(r, dict) and r.get("outcome", "dropped") == "dropped":
                return f" notice_drop={r.get('class') or 'unknown'}"
    except Exception:
        pass
    return ""

def _wake_tally_suffix(run):
    """est-orcj9.27: the terminal line's delivered truth — ' wake: N/M
    delivered': N delivered transition instances of M the run recorded a
    notice for (the wfcommon.wake_tally law: tri-state, dedupe by instance
    id). Suppressed rows count in the denominator — a non-delivery by
    decision — and the status 'wake' payload carries the per-class split.
    A run that recorded no wake at all (no owner lane; an unreadable ledger
    that yields no instance) claims nothing: no suffix, never a 0/0."""
    try:
        t = wfcommon.wake_tally(run)
        if not t:
            return ""
        return f" wake: {t.get('delivered', 0)}/{sum(t.values())} delivered"
    except Exception:
        return ""

def _wake_verdict_suffix(run):
    """The ONE terminal-line wake report: delivered tally, then the last
    unresolved drop class. Every boundary that prints a lifecycle verdict
    prints it — finalize's WORKFLOW_DONE/WORKFLOW_FAILED, and the failed-close
    emits that share finalize's last-boundary drain — always computed AFTER
    that drain, so the line a consumer discovers by its prefix states its own
    wake truth at both boundaries (est-sy342.22 r807b; one formatter, no
    second reporting stack)."""
    return _wake_tally_suffix(run) + _notice_drop_suffix(run)

def _notice_route_probe(owner):
    """(reachable, error_class) for one owner stamp at admission time.
    A platform-native lane has no legacy endpoint to probe; the local/absent
    lane resolves exactly the way _wake_deliver will later resolve it: the
    native adapter file, else the api_server endpoint, else missing_endpoint."""
    try:
        platform = owner.get("platform") if isinstance(owner, dict) else None
        if platform not in (None, "local"):
            return True, None
        if platform == "local" and (Path(__file__).resolve().parent / "wake_native.py").is_file():
            return True, None
        return (True, None) if _wake_endpoint() is not None else (False, "missing_endpoint")
    except Exception:
        return True, None

def _notice_route_check(run):
    """E11 at accept time: the admitted runner states the run's notice-route
    truth ONCE, before it spawns anything — a stamp file (status reads it),
    an events line, and when the route is missing, a loud stdout line naming
    the drop risk (the shape E11 measured: 'the run looked silently orphaned
    from outside'). Fail-open: a probe error states nothing, it never blocks
    the run the owner just paid for."""
    try:
        meta = jload(run / "run.json", {}) or {}
        owner = meta.get("owner")
        if not isinstance(owner, dict) or not owner.get("session_id"):
            return                       # no owner lane: no route claim either way
        reachable, cls = _notice_route_probe(owner)
        # est-sy342.64 A1: the route stamp is a notice file too — tmp +
        # replace through _notice_write, never a raw write of the final path.
        _notice_write(run / "notice_route.json",
                      {"reachable": reachable, "error_class": cls, "at": now()})
        log(run, "notice.route", reachable=reachable, error_class=cls)
        if not reachable:
            emit(f"WORKFLOW_NOTICE_ROUTE {run.name} drop_risk={cls} "
                 "(owner notices will be dropped; every drop writes a "
                 "notice_drop.json marker in the run dir)")
    except Exception:
        pass

def _gate_hold_staleness(run, key, node, graph):
    """est-sy342.11: re-read the gate and the run state AT THE RENDER POINT.
    A gate.held wake worded as a live hold that arrives after the answer or
    after the terminal verdict is the stale-hold incident class (run
    20261205-182321-poteto-takeover: hold 18:23:26Z, released 18:23:50Z,
    run.done 19:12:25Z, wake delivered at ~20:43Z still reading "The workflow
    is HELD" with dwell 0 — and two more instances logged 2026-12-06/07).
    Returns a reason string when the hold is provably history, None when it
    is live OR unprovable: an unreadable store passes the wake exactly like
    the coalescer's fail-open law (a double wake is harmless, a lost
    transition is not). The facts are the run's own committed bytes, the same
    authority the E13 pointers already ride:
      * an efp-VALID answer under the CURRENT definition
        (wfcommon.gate_answer_valid — the door's release record, the gate's
        own liveness predicate; an amend invalidates a stale answer, so a
        re-held gate stays live);
      * a committed terminal verdict: a runner_exit.json whose `reason` is
        terminal under `_terminal_status` (the durable close stamp; est-
        sy342.144 FU-d folded this arm off the bare existence predicate —
        a `held at <gate>` park leaves the file beside a LIVE hold and an
        unparseable record names no verdict, so both read live, in lockstep
        with the spool fold's `_exit_reason_terminal` mirror; a resume boot
        deletes the file), or the newest lifecycle fact in the bounded
        events tail being a terminal event
        (a run.resumed or gate answer event after it means the run is live
        again — the tail adjudicates by the NEWEST fact, not by presence).
    """
    try:
        gate_id = node if isinstance(node, str) else (
            key.split(":", 1)[0] if isinstance(key, str) and key else None)
        if gate_id is None:
            return None
        g = graph if isinstance(graph, dict) else {}
        if not isinstance(g.get("nodes"), list):
            g = jload(run / "graph.json", {}) or {}
        nodes = g.get("nodes")
        if not isinstance(nodes, list) or not nodes:
            return None                     # store unreadable: fail open
        byid = {n["id"]: n for n in nodes if isinstance(n, dict) and n.get("id")}
        gdef = byid.get(gate_id)
        if isinstance(gdef, dict) and gdef.get("type") == "gate":
            ans = wfcommon.gate_answer_valid(run, gdef, byid)
            if isinstance(ans, dict):
                return (f"gate_hold_stale=superseded_at_{ans.get('at') or '?'}")
        _exit_doc = jload(run / "runner_exit.json", None)
        if isinstance(_exit_doc, dict) and _terminal_status(_exit_doc.get("reason")):
            return "gate_hold_stale=run_terminal"
        if wfcommon.latest_gate_close_event(run) is not None:
            return "gate_hold_stale=run_terminal"
        return None
    except Exception:
        return None


def _gate_hold_pointers(run, event, key, node, graph, rows):
    """E13: a hold notice carries its payload instead of pointing at status
    — the gate id, a diff-first verdict over the fields a re-fire moved,
    the hold's own entry timestamp (est-sy342.11 item 2: gate_held_at, ISO
    UTC, from the park marker's clock else the last notice for this gate)
    and the dwell age derived from it, then the rendered
    question/options/context. The
    values are read at THIS point from the run's committed graph.json (the
    same fact source the identity already rides), JSON-quoted inert fields:
    AUTHORITY LAW r5 keeps its single author — the call site passes no text,
    and a graph-authored string can only ever speak from inside its quotes
    (the #501 precedent, extended by the E13 owner ruling). Returns
    (ordered pointer pairs, ledger fields to persist) — never raises."""
    try:
        if event != "gate.held":
            return [], {}
        gate_id = node if isinstance(node, str) else (
            key.split(":", 1)[0] if isinstance(key, str) and key else None)
        if gate_id is None:
            return [], {}
        g = graph if isinstance(graph, dict) else (jload(run / "graph.json", {}) or {})
        nodes = g.get("nodes")
        if not isinstance(nodes, list):
            nodes = (jload(run / "graph.json", {}) or {}).get("nodes") or []
        byid = {n["id"]: n for n in nodes if isinstance(n, dict) and n.get("id")}
        gdef = byid.get(gate_id)
        fields = {}
        q = o = c = None
        if isinstance(gdef, dict):
            def _digest(v):
                if v is None:
                    return None
                return hashlib.sha256(json.dumps(v, sort_keys=True, default=str)
                                      .encode()).hexdigest()[:12]
            def _clamp(v):
                if isinstance(v, str) and len(v) > GATE_HOLD_TEXT_CLAMP:
                    return v[:GATE_HOLD_TEXT_CLAMP] + "\u2026[clamped]"
                return v
            q, o, c = _clamp(wfcommon.gate_question(gdef, nodes)), gdef.get("options"), _clamp(gdef.get("context"))
            fields = {"question": _digest(wfcommon.gate_question(gdef, nodes)),
                      "options": _digest(gdef.get("options")),
                      "context": _digest(gdef.get("context"))}
        lfields = {"gate": gate_id, "gate_fields": fields}
        prev_fields, prev_ts = None, None
        for r_ in rows:
            if (isinstance(r_, dict) and r_.get("event") == "gate.held"
                    and r_.get("gate") == gate_id and not r_.get("suppressed")):
                prev_fields, prev_ts = r_.get("gate_fields"), r_.get("ts")
        if prev_fields is None:
            diff = {"question": "new_hold", "options": "new_hold", "context": "new_hold"}
        else:
            diff = {}
            for fname in ("question", "options", "context"):
                a = (prev_fields or {}).get(fname)
                b = fields.get(fname)
                if a == b:
                    diff[fname] = "unchanged"
                elif a is None:
                    diff[fname] = "added"
                elif b is None:
                    diff[fname] = "removed"
                else:
                    diff[fname] = "changed"
        dwell = None
        hm = jload(run / "gates" / f"{gate_id}.held.json", {}) or {}
        since = hm.get("since") if isinstance(hm, dict) else None
        held_at = None
        if isinstance(since, (int, float)):
            # est-sy342.11 item 2: the hold's OWN entry timestamp, ISO UTC,
            # straight from the run's park marker (epoch) — a dwell alone
            # makes the owner re-derive the start from the row's ts, which
            # stamps the NOTICE time, not the hold's.
            try:
                held_at = datetime.fromtimestamp(
                    float(since), timezone.utc).isoformat(timespec="seconds")
            except (OverflowError, OSError, ValueError):
                held_at = None
            dwell = max(0, int(time.time() - float(since)))
        elif isinstance(prev_ts, str):
            held_at = prev_ts          # no marker: the run's own last hold row
            try:
                _p = datetime.fromisoformat(prev_ts.replace("Z", "+00:00"))
                if _p.tzinfo is None:
                    _p = _p.replace(tzinfo=timezone.utc)
                dwell = max(0, int(time.time() - _p.timestamp()))
            except ValueError:
                pass
        pairs = [("gate_id", gate_id), ("gate_hold_diff", diff)]
        if isinstance(gdef, dict) and isinstance(gdef.get("hold_timeout"), (int, float)):
            pairs.append(("gate_hold_timeout_s", gdef["hold_timeout"]))
        pairs.append(("gate_held_at", held_at))
        pairs.append(("gate_hold_dwell_s", dwell))
        pairs.append(("gate_question", q))
        pairs.append(("gate_options", o))
        pairs.append(("gate_context", c))
        return pairs, lfields
    except Exception:
        return [], {}

# est-sy342.94: per-(run, tid) SEND GUARD. The settled check, the send and the
# attempt-row append are ONE step per (run, tid): since #890 a lane-worker
# commit (save_node -> _notify_node_failure, handoff=False) opens its cascade
# record notified=False and sends synchronously, and the run's ONE drain worker
# can scan that same open record while the send is in flight. An unguarded
# check-then-send lets both callers read "not settled", both POST, and both
# append a delivered row — one committed failure waking the owner TWICE (field:
# CI run 48201372217 at b76c8329, two delivered:true rows under one tid). The
# guard is its own lock (est-sy342.64 A6: no transport under _NOTICE_CASCADE_-
# LOCK, _NOTICE_DRAIN_LOCK or any ledger lock; this is the only lock a send
# runs under), bounded (the wait reuses the transport's existing per-send join
# ceiling — no new knob; on timeout fall open to today's send, the
# Idempotency-Key law unchanged), and self-cleaning (the release removes the
# entry, so the table is bounded by in-flight sends, never by notices sent).
# Callers for DIFFERENT tids never wait on each other: one entry per id.
_NOTICE_TID_CLAIMS_LOCK = threading.Lock()   # guards the table only, never transport
_NOTICE_TID_CLAIMS = {}                      # (run name, tid) -> {"ev", "owner", "key"}


def _notice_tid_guard(run, tid):
    """Claim (run, tid) for one settled-check -> send -> append step, or wait
    for the caller that beat us here (bounded) and return with the ledger moved
    under it — the caller's own ledger re-read then answers the settled-
    instance verdict, or sends because the first attempt ended undelivered
    (the tri-state retry line stays open). Returns the claim for
    _notice_tid_unguard, or None when the caller proceeds UNGUARDED: a wait
    timeout (fail open, today's behaviour) or a same-thread re-entry (no
    production path today; refuse to self-deadlock)."""
    k = (run.name, tid)
    deadline = time.monotonic() + _NOTICE_DRAIN_JOIN_TIMEOUT_S
    while True:
        with _NOTICE_TID_CLAIMS_LOCK:
            ent = _NOTICE_TID_CLAIMS.get(k)
            if ent is None:
                ent = {"ev": threading.Event(),
                       "owner": threading.get_ident(), "key": k}
                _NOTICE_TID_CLAIMS[k] = ent
                return ent
            if ent["owner"] == threading.get_ident():
                return None
            ev = ent["ev"]
        left = deadline - time.monotonic()
        if left <= 0 or not ev.wait(left):
            return None                      # fail open: send today's way


def _notice_tid_unguard(claim):
    """Release one claim: remove the entry, then wake every waiter so each
    re-reads the ledger and the settled-instance answer (or the still-open
    tri-state row) decides. Fail-raise-free like every notice seam — the
    never-raises law is unchanged."""
    if claim is None:
        return
    try:
        with _NOTICE_TID_CLAIMS_LOCK:
            if _NOTICE_TID_CLAIMS.get(claim["key"]) is claim:
                del _NOTICE_TID_CLAIMS[claim["key"]]
        claim["ev"].set()
    except Exception:
        pass
