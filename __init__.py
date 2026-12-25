"""hermes-workflows plugin — the `workflow` tool: agent-owned graph runs.

The engine (wf.py) is a separate process per run; this module is the door:
launch it, read its run-dir via the SHARED read model (wfcommon.run_state), drop
its input files. No standing daemon or control plane, no second opinion on run
state (one runner process per run, detached out of the caller's tree at spawn #8).
"""
import asyncio
import contextlib
import contextvars
import importlib.util, json, math, os, re, select, shutil, signal, stat, subprocess, sys, tempfile, time
import fcntl, hashlib, uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

# Bind our sibling by path, never another plugin's already-imported wfcommon.
_COMMON_PATH = Path(__file__).resolve().parent / "wfcommon.py"
_spec = importlib.util.spec_from_file_location("_hermes_workflows_wfcommon", _COMMON_PATH)
_common = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_common)
run_state = _common.run_state
validate_graph_errors = _common.validate_graph_errors
admission_ledger_errors = _common.admission_ledger_errors   # #85: the artifact-admission guard
amend_record_ownership_errors = _common.amend_record_ownership_errors   # est-sy342.68: cross-revision record owner
efp = _common.efp
jload = _common.jload
amend_preview = _common.amend_preview
quote_json_parse_error = _common.quote_json_parse_error
kind = _common.kind   # the door consults the ONE node-kind table (wfcommon.NODE_TYPES) via this

# ---------- w2-04: per-call durable-effect answer ----------
# The catch-all exception envelope must tell a caller whether a durable side
# effect may have landed: only "none" is safe to retry blindly. Each action
# arms the tracker just before its mutating section (none -> unknown) and marks
# it immediately after its first durable write (unknown -> landed).
_EFFECT = contextvars.ContextVar("wf_door_effect", default=None)


def _effect_arm():
    slot = _EFFECT.get()
    if slot is not None and slot.get("effect") == "none":
        slot["effect"] = "unknown"


def _effect_mark(run_id=None):
    slot = _EFFECT.get()
    if slot is not None:
        slot["effect"] = "landed"
        if run_id:
            slot["run_id"] = str(run_id)
        elif slot.get("run_id") is None:
            slot["run_id"] = None


# bd_2026-11-13-9i1: the `start` verb's synthesizer — bound by path like its
# siblings, and handed this door's own wfcommon so one YAML policy serves both.
# PR-4: orphan-held awareness — advisory session-lifecycle observers
# (docs/orphan-held.md).
# est-i9bn0 H: the mid-turn notice spool — runner notices reach a BUSY owner
# inside the turn (tool-result digest, once per window), and turn-end leftovers
# fold into ONE wake. Door-owned module bound by path like its siblings; every
# handler below is fail-open (a fault returns None, never damages a tool call).
_wfstart = _common.load_sibling(Path(__file__).resolve().parent / "wfstart.py",
                                "_hermes_workflows_wfstart", required=True,
                                binder=lambda m: m.bind_wfcommon(_common))
_orphan_watch = _common.load_sibling(Path(__file__).resolve().parent / "orphan_watch.py",
                                     "_hermes_workflows_orphan_watch", required=True,
                                     binder=lambda m: m.bind(_common))
_notice_spool = _common.load_sibling(Path(__file__).resolve().parent / "notice_spool.py",
                                     "_hermes_workflows_notice_spool", required=True,
                                     binder=lambda m: m.bind(_common))


def _coerce_graph(graph):
    """The door only ever sees `graph` as a parsed object from the tool schema, but a
    model CAN hand the string form; parse it and, on malformed JSON, quote ±40 chars
    around the error offset. A `from:<name>` string is the retired library pin: it is
    refused with a pointer to the live `from` argument, never parsed as JSON.
    Returns (graph_or_None, error_response_or_None)."""
    if isinstance(graph, str) and graph.startswith("from:"):
        return None, {"error": f"graph {graph!r} is the retired library pin; replay a saved graph with the from argument",
                      "hint": f'run with from="{graph[len("from:"):]}"'}
    if isinstance(graph, str):
        try:
            graph = json.loads(graph)
        except json.JSONDecodeError as e:
            return None, {"error": f"graph is not valid JSON: {e}",
                          "near": "…" + quote_json_parse_error(graph, e) + "…"}
    if not isinstance(graph, dict):
        return None, {"error": "graph must be an object {name, nodes:[...]}"}
    return graph, None

GRAPH_MAX_BYTES = 1024 * 1024

def _inline_graph_size_error(graph):
    """#62 F-1: the INLINE branch must cap exactly like the graph_path branch —
    the SAME GRAPH_MAX_BYTES, measured on the serialized bytes, checked BEFORE any
    write. One shared helper wired into _input_graph's inline branch, so submit,
    save, run and amend all refuse an oversized graph (parity law; no second
    validator, no new config). Error wording mirrors the graph_path branch."""
    payload = json.dumps(graph, ensure_ascii=False)
    if len(payload.encode("utf-8")) > GRAPH_MAX_BYTES:
        return {"error": f"graph exceeds {GRAPH_MAX_BYTES} bytes"}
    return None
KNOB_META_KEYS = ("concurrency", "item_concurrency", "retry")

def _knob_errors(graph):
    """#100: reject malformed knob values with the repo's {node, field, msg}
    shape. Type rules mirror the validator's house style; the HARDCODED
    ceiling is the refusal (#100 item 4: the owner cap is enforced as a CLAMP
    at bake time — an over-wide author ask rides down, never a refusal), so a
    typo'd width still cannot open thousands of processes."""
    errs = []
    cap = _common.CONCURRENCY_CAP
    for key in ("concurrency", "item_concurrency"):
        if key in graph:
            v = graph[key]
            if not isinstance(v, int) or isinstance(v, bool) or v < 1:
                errs.append({"node": None, "field": key,
                             "msg": f"{key} must be a positive int (cap {cap})"})
            elif v > cap:
                errs.append({"node": None, "field": key,
                             "msg": f"{key} {v} exceeds cap {cap}"})
    if "retry" in graph:
        rt = graph["retry"]
        if not isinstance(rt, dict):
            errs.append({"node": None, "field": "retry", "msg": "retry must be an object"})
        else:
            for k in sorted(set(rt) - _common.RETRY_KEYS):
                errs.append({"node": None, "field": "retry",
                             "msg": "unknown key; allowed: " + json.dumps(sorted(_common.RETRY_KEYS))})
            if "mode" in rt and rt["mode"] not in _common.RETRY_MODES:
                errs.append({"node": None, "field": "retry.mode",
                             "msg": f"invalid retry.mode {rt['mode']!r}; allowed: {sorted(_common.RETRY_MODES)}"})
            if "resume_floor_s" in rt:
                rf = rt["resume_floor_s"]
                # #580 B3: valid JSON numeric overflow is NOT a duration —
                # 1e309 round-trips to +inf and NaN survives json; either one,
                # baked, would mint an infinite spawn wall downstream. The law
                # is FINITE positive, refused at admission naming the field.
                if not isinstance(rf, (int, float)) or isinstance(rf, bool) \
                        or not math.isfinite(rf) or rf < 1:
                    errs.append({"node": None, "field": "retry.resume_floor_s",
                                 "msg": "resume_floor_s must be a finite positive number of seconds"})
    return errs

def _knob_bake(graph, args=None):
    """#24/#100/hw-23c: THE ONE launch bake — (effective knob meta, error) from a
    graph that _knob_errors accepted, plus the args-channel retry knobs.
    Door-written at act_run's pre-write position: a malformed owner cap or retry
    arg refuses the submit BEFORE _create_run mkdirs anything (the first #497
    shape baked after mkdir+graph.json, so a refusal orphaned a run dir).
    A graph carrying NO knob bakes NOTHING (returns an empty dict): the run.json
    key set stays frozen for pre-existing readers, and the runner keeps its own
    DEFAULT_* fallbacks.
    LAUNCH-ONLY (#580 B1): this bake runs at submit alone — an amend never
    re-bakes (grammar.md line 7; the response carries knobs_frozen instead),
    so the launch bake is the whole truth for a run's life.
    A malformed owner cap is NOT baked over: it rides back as the 2nd element
    (the #42 fail-closed error) so every door refuses, never DEFAULTs silently.
    The knob family's top-level shapes are frozen upstream by _knob_errors
    (widths positive int, retry a validated object) and the post-bake
    intermediates (defaults baking, params materialization, {run.KEY} binding)
    rewrite node defs only — so one bake beside the admission gates sees the
    same truth the pre-write merge used to recompute."""
    effective = {}
    args = args or {}
    has_cap = any(_common.owner_setting(s) is not None
                  for s in ("max_concurrency", "max_item_concurrency"))
    if has_cap or any(k in graph for k in ("concurrency", "item_concurrency", "retry")):
        # #100 item 4: widths ride _concurrency_bake, the ONE clamp truth (owner
        # cap, else the author value clamped to the default). A triggered family
        # bakes BOTH widths (defaults included): the applied values are the
        # whole truth, never raw author widths.
        baked, _cap_err = _concurrency_bake(graph)
        if _cap_err:
            return None, _cap_err
        for key, dflt in (("concurrency", _common.DEFAULT_CONCURRENCY),
                          ("item_concurrency", _common.DEFAULT_ITEM_CONCURRENCY)):
            effective[key] = (baked or {}).get(key, dflt)
    if isinstance(graph.get("retry"), dict):
        effective["retry"] = dict(graph["retry"])
    # hw-23c: the door owns run.json meta; the runner has read retry_backoff /
    # retry_budget from it since #5/Q4 but the door never wrote them — the knobs
    # were test-only in practice. Bake the run args (validated) so an author can
    # reach them: retry_backoff [a, b] seconds, retry_budget N per-run draws.
    if "retry_backoff" in args:
        v = args["retry_backoff"]
        if (isinstance(v, list) and len(v) == 2
                and all(type(x) in (int, float) and not isinstance(x, bool) and x >= 0
                        for x in v)):
            effective["retry_backoff"] = [float(v[0]), float(v[1])]
        else:
            return None, {"error": "retry_backoff must be a 2-element list of "
                                   "non-negative numbers [first, second]"}
    if "retry_budget" in args:
        v = args["retry_budget"]
        if type(v) is int and v >= 0:
            effective["retry_budget"] = v
        else:
            return None, {"error": "retry_budget must be a non-negative integer"}
    return effective, None

# (est-7m6wv horde) the door's once-duplicate GRAPH_KEYS table is GONE: the live
# unknown-graph-key law is wfcommon.STRUCTURAL_GRAPH_KEYS, enforced once in
# validate_structural_graph — one grammar, one table (est-qeul precedent).


def _model_policy_error(graph):
    """Validate effective node routes after defaults and resolution, before graph.json."""
    policy = graph.get("model_policy") or {}
    seat = _seat_model_cfg()
    forbidden = set(policy.get("forbidden_models") or []) | set(seat.get("workflows_forbidden_models") or [])
    errs = []
    tiers = model_tiers()
    known = set(seat["aliases"]) | ({seat["default"]} - {None}) | set(tiers.values())
    for node in graph["nodes"]:
        if kind(node).spawns is not True:   # non-agent (gate/echo/join): no model route
            continue
        nid, requested = node["id"], node.get("model")
        if policy.get("require_model") and not requested:
            errs.append({"node": nid, "field": "model", "msg": "model policy requires an explicit model"})
        if not forbidden or not requested:
            continue
        _p, alias_target = _alias_provider_pair(node.get("tier") or requested, seat, tiers, known)
        effective = alias_target or requested
        candidates = {requested, effective}
        if node.get("provider") and "/" not in str(requested):
            # #291 F1: amend checks policy AFTER resolution, where a baked literal reads
            # {provider: X, model: Y}; the ban on the full 'X/Y' must still bind it.
            candidates.add(f"{node['provider']}/{requested}")
        if "/" in effective:
            candidates.add(effective.rsplit("/", 1)[-1])
        provider = node.get("provider") or _p
        if candidates & forbidden or any(
                _common.route_ids_equal(candidate, banned, provider)
                for candidate in candidates for banned in forbidden):
            errs.append({"node": nid, "field": "model",
                         "msg": f"model policy: node {nid} resolves to forbidden model {effective!r}"})
    if not errs:
        return None
    _common.stamp_error_examples(errs)   # z79: rejection rows carry `example`
    first = errs[0]
    return _refusal(errs, error=f"graph invalid: node {first['node']}: {first['msg']}")


def _input_graph(args, *, run_id=False, library=False):
    """Choose one explicitly supplied source; never discover files on the caller's
    behalf. `library` arms the ONE from= door: a shelf entry (bare graph or
    {meta, graph} envelope) is unwrapped here, so no caller hand-rolls the load."""
    supplied = [key for key in ("graph", "graph_path") if args.get(key) is not None]
    supplied += [key for key, enabled in (("run_id", run_id), ("from", library))
                 if enabled and args.get(key)]
    if len(supplied) > 1:
        return None, {"error": f"choose one graph source, not {', '.join(supplied)}"}
    if args.get("graph_path") is not None:
        path = args["graph_path"]
        if not isinstance(path, str) or not path or not os.path.isabs(path):
            return None, {"error": "graph_path must be an absolute local file path"}
        try:
            # O_NONBLOCK makes a hostile FIFO/device non-blocking; fstat checks the
            # opened descriptor, not a path that could be replaced between checks.
            fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | getattr(os, "O_NOFOLLOW", 0))
            with os.fdopen(fd, "rb") as source:
                info = os.fstat(source.fileno())
                if not stat.S_ISREG(info.st_mode):
                    return None, {"error": "graph_path must name a regular file"}
                if info.st_size > GRAPH_MAX_BYTES:
                    return None, {"error": f"graph_path exceeds {GRAPH_MAX_BYTES} bytes"}
                raw = source.read(GRAPH_MAX_BYTES + 1)
            if len(raw) > GRAPH_MAX_BYTES:
                return None, {"error": f"graph_path exceeds {GRAPH_MAX_BYTES} bytes"}
            graph = raw.decode("utf-8")
        except (OSError, UnicodeError) as e:
            return None, {"error": f"graph_path cannot be read as UTF-8 JSON: {e}"}
        return _coerce_graph(graph)
    if args.get("graph") is not None:
        graph, bad = _coerce_graph(args["graph"])
        if bad:
            return None, bad
        # #62 F-1: cap the INLINE branch exactly like the graph_path branch above,
        # before any caller reaches a write (act_submit/act_save/act_run/act_amend
        # all source through here).
        bad = _inline_graph_size_error(graph)
        if bad:
            return None, bad
        return graph, None
    if library and args.get("from"):
        # #50: a library file is the 1.1 BARE graph (verbatim, R10) or the
        # {meta, graph} ENVELOPE (the normalizer unwraps). Missing, unreadable,
        # shapeless or UNKNOWN-shape (F-2 #62) files all land in the
        # library_not_found nudge — the walk never raises, a typo never reads
        # as a silently broken entry.
        try:
            _probed = []
            raw = jload(_lib_read(args["from"], _probed))   # F1 #14: legacy roots stay replayable
        except ValueError as e:
            return None, {"error": str(e)}
        entry = _common.library_entry(raw)
        graph = entry.get("graph")
        if graph is None:
            return None, _from_unknown_error(args["from"], _probed)
        # l8i (instance-label-first law): an envelope's meta.description is
        # instance datum — inject it when the graph root has no non-empty one.
        _gd = graph.get("description")
        if not (isinstance(_gd, str) and _gd.strip()):
            _ed = entry.get("description")
            if isinstance(_ed, str) and _ed.strip():
                graph["description"] = _ed.strip()
        return graph, None
    return None, None

def _validation_error(graph, run_dir=None):
    """Return graph-level and node-level defects together, before any write/spawn.

    PR#84 review F-2: the structural (graph-level) half is delegated to
    wfcommon.structural_graph_errors — the SAME rules the include door measures
    every expanded shelf with — so submitted graphs and included graphs can
    never diverge in strictness again. This side keeps the door-specific node
    normalization (author-forged route_verified stripping) and composes it with
    the shared node-level validator.

    #85: composes the ARTIFACT-ADMISSION guard too (wfcommon.admission_ledger_errors):
    a fan-out node's declared `fanout.ledger` must map 1:1 to its items' sources or
    admission is REFUSED with a named error — a mis-declared item silently getting
    another item's artifacts (WOFS W1f) becomes impossible-by-construction for
    admitted graphs. `run_dir` (amend; validate given a run dir) additionally measures
    the declared artifact bytes; run creation passes None — the dir does not exist yet."""
    # #24/#580 B2: `retry` is a first-class member of the shared structural key
    # set (one table, no door-side extra_keys) — the knob shape rules below
    # refuse malformed widths AND retry in one call.
    errs = list(_common.structural_graph_errors(graph))
    errs.extend(_knob_errors(graph))     # #24: knob family (concurrency/item_concurrency/retry)
    nodes = graph.get("nodes")
    # The shared validator assumes hashable ids and iterable dependency lists.
    # Normalize only those invalid shapes in a copy, collecting their errors while
    # still letting the shared validator report unrelated defects in the same call.
    safe = [] if isinstance(nodes, list) else nodes
    if isinstance(nodes, list):
        for index, node in enumerate(nodes):
            if not isinstance(node, dict):
                safe.append(node)  # shared validator identifies the first non-object
                continue
            item = dict(node)
            nid = node.get("id")
            if isinstance(nid, (dict, list)):
                errs.append({"node": None, "field": f"nodes[{index}].id",
                             "msg": "node id must be a string"})
                item["id"] = f"__invalid_id_{index}__"
            # #25 (F1): `route_verified` is in the runner's closed set (the door bakes
            # it into graph.json AFTER this check), but an AUTHOR value is never
            # trusted: the door STRIPS it here — on the node it actually examines —
            # so act_save (which validates WITHOUT _resolve_models) can never shelve
            # a forged proof, and a resubmitted committed graph.json re-proves its
            # proof through this submit's ping instead of replaying a stale one.
            # A hard deny would break the documented amend flow (callers legitimately
            # resubmit the current graph.json, proof included, verbatim).
            if node.get("type") == "agent" and "route_verified" in node:
                node.pop("route_verified", None)
                item.pop("route_verified", None)
            # #116: same law for the engine's substitution stamp — the closed set
            # carries the key so the RUNNER loads a committed graph, but an AUTHOR
            # value is never trusted; shelved copies (act_save) drop it too.
            if node.get("type") == "agent" and "substrate_substituted" in node:
                node.pop("substrate_substituted", None)
                item.pop("substrate_substituted", None)
            deps = node.get("after", [])
            if not isinstance(deps, list) or any(not isinstance(dep, str) for dep in deps):
                errs.append({"node": nid if isinstance(nid, str) else None,
                             "field": "after", "msg": "after must be a list of node id strings"})
                item["after"] = []
            safe.append(item)
    errs.extend(validate_graph_errors(safe, admission=True,   # R10: submit door only
                                      # #475: the wall resolver may see the graph's own
                                      # defaults — the door holds the graph dict.
                                      defaults=graph.get("defaults") if isinstance(graph, dict) else None))
    # #484 (reconcile verdict @8cfcd7e): the malformed-{run.X} scan composes HERE
    # too, mirroring validate_graph_full's composition (same call, same order).
    # The PR#84 F-2 law above forbids the twins diverging in strictness, and a
    # literal that can never bind under ANY run_context is statically decidable:
    # refuse it at admission, not at _bind_run_context after validate said ok.
    errs.extend(_common._run_ref_scan(graph, safe))
    # #85: the artifact-admission guard composes with the validator here, so EVERY
    # door admission path (run/amend/submit/save/validate) measures ledgers before
    # any write/spawn. Artifact BYTES are measured only when a run dir exists to
    # measure them in (amend, and validate given run_id); the 1:1 structural law
    # always runs.
    errs.extend(admission_ledger_errors(graph, run_dir=run_dir))
    # est-sy342.68: the cross-revision record-ownership guard composes HERE too —
    # it needs the run dir (the committed graph, the amends timeline, the record
    # files) and therefore bites exactly the paths that pass a run_dir: amend
    # and validate-with-run_id. Run/submit/save pass run_dir=None and are never
    # gated by a history they do not have.
    errs.extend(amend_record_ownership_errors(graph, run_dir=run_dir))
    if not errs:
        return None
    # z79: every rejection row carries `example` (structured accepting fragment
    # on the rule, or None for a rule not yet banked) — one stamp at the door's
    # single composition point keeps the key universal without touching every
    # sub-error helper's own shape pins.
    _common.stamp_error_examples(errs)
    first = errs[0]
    head = first["msg"] if first["node"] is None else f"node {first['node']}: {first['msg']}"
    # #509(a): every graph_invalid refusal banner names the door's own version;
    # on the reload boundary (plugin file newer/older than this process) the
    # banner says so — the audit's three round-trips were spent rediscovering
    # exactly this split. Machine field `door_version` rides beside the text.
    _banner_ver = f" [door {_common.CODE_VERSION}]"
    _reload_note = _common.door_reload_note()
    if _reload_note:
        _banner_ver += f" ({_reload_note})"
    return _refusal(errs, error=f"graph invalid: {head}{_banner_ver}",
                    error_class="graph_invalid",
                    door_version=_common.CODE_VERSION)

HERE = Path(__file__).resolve().parent


def _refusal(rows, *, error=None, **extra):
    """ONE door refusal envelope (hwsep-tnz w2-08): {error, errors:[{node,field,msg,example}]}.

    This is the door's only envelope builder — graph validation, profile, model
    policy, params, include and the launch guards all return through it, so a
    machine consumer reads one shape. Rows are composed by `wfcommon.refusal`
    (plan T04), the ONE row builder; `slot` is accepted as a composer-side alias
    for `field` (the params contract's own spelling) and folded here rather than
    at that call site. `error` keeps the prose head existing callers already
    read; extra keys (ok=False, error_type, actions, routes, ...) ride beside it
    untouched. Do not grow this into a formatter."""

    rows = [_common.refusal(r.get("msg"), node=r.get("node"),
                            field=r.get("field", r.get("slot")),
                            example=r.get("example"), source=r.get("source"))
            if isinstance(r, dict) else _common.refusal(str(r))
            for r in rows]
    head = error
    if head is None:
        if not rows:
            head = "refused"
        elif rows[0].get("node") is not None:
            head = f"node {rows[0]['node']}: {rows[0]['msg']}"
        else:
            head = rows[0]["msg"]
    out = {"error": head, "errors": rows}
    out.update(extra)
    return out


def _arg_near_miss(verb, key):
    near = _did_you_mean(key, ACTION_ARG_KEYS.get(verb) or ())
    return f" — did you mean {near[0]!r}?" if near else ""


def _unknown_arg_error(args):
    """handle()'s per-action key law (hwsep-tnz w2-18): the tool object is CLOSED.

    The node grammar refuses an unknown key by name (`_reject_unknown`); the tool
    argument object used to accept and silently DROP one — `status` with `runid`
    answered 'run_id required', never naming the typo. Every verb is measured
    against its own ACTION_ARG_KEYS row (the table its enum and help derive from),
    so a cross-verb key is refused too, with the nearest accepted spelling named.
    The retired-and-inert keys of _ACTION_INERT_KEYS are the one exception: they are
    dropped in silence exactly as 2.7.x dropped them.
    """
    verb = args.get("action")
    allowed = ACTION_ARG_KEYS.get(verb)
    if allowed is None:
        return None
    unknown = sorted(k for k in args
                     if k != "action" and k not in allowed and k not in _ACTION_PRIVATE_KEYS
                     and k not in _ACTION_INERT_KEYS)
    if not unknown:
        return None
    rows = [{"node": None, "field": k,
             "msg": f"{verb} takes no {k!r}{_arg_near_miss(verb, k)}; accepted keys: "
                    + (", ".join(allowed) or "(none)")}
            for k in unknown]
    return _refusal(rows, error=f"unknown parameter(s) for action {verb!r}: "
                                + ", ".join(f"{k!r}{_arg_near_miss(verb, k)}" for k in unknown))

def _owner_setting_read(key):
    """THE owner-settings read (#41/#42 share it with hermes_bin): plugin-scoped
    ``_CTX.get_config`` -> ``plugins.entries.hermes-workflows.settings.<key>``. None
    without a ctx or on any core rejection.
    Installed into wfcommon so runs_root()/launcher_profile() read the SAME source at
    CALL time — no restart; a process without a door ctx (runner, dashboard, tests)
    falls back there to the resolved home's config.yaml, read raw (the pre-rename
    ``config`` subtree is not read — cut at SLIM-30 WP-30, zero population)."""
    if not _CTX:
        return _common.NO_READER
    try:
        return _CTX.get_config(key, None)
    except Exception:
        return None

_common.set_owner_setting_reader(_owner_setting_read)

# #100: absent settings keep the runner's historic 4/8 defaults. A supplied
# author limit can never exceed its owner cap; an owner cap below the default also
# constrains runs whose graph omitted the key. No optional key is baked otherwise.
_CONCURRENCY_CAPS = {"concurrency": ("max_concurrency", 4),
                     "item_concurrency": ("max_item_concurrency", 8)}

# est-40zxg w2-006: the door's retry bake is folded into _knob_bake (the ONE
# launch bake, so run.json keeps one merged slot) — no standalone _retry_bake.
# #787 deleted the unreleased create_retry rung and its knob with it, so nothing
# create-rung-specific rides this channel.
def _concurrency_bake(graph):
    baked = {}
    for key, (setting, default) in _CONCURRENCY_CAPS.items():
        cap = _common.owner_setting(setting)
        if cap is not None and (type(cap) is not int or cap <= 0):
            return None, {"error": f"owner settings invalid: settings.{setting} must be a positive integer"}
        if key in graph or cap is not None:
            limit = min(graph.get(key, default), cap if cap is not None else default)
            # No graph key + no effective change = the old run.json, byte for byte.
            if key in graph or limit != default:
                baked[key] = limit
    return baked, None

def _owner_settings_error():
    """FAIL-CLOSED at the door (#42): a malformed `settings.runs_root` / `settings.profile`
    is an error on EVERY action, never a silent fallback to another root/identity."""
    try:
        _common.settings_runs_root()
        _common.settings_profile()
    except ValueError as e:
        return {"error": f"owner settings invalid: {e} (fix plugins.entries.hermes-workflows.settings)"}
    return None

def _hermes_bin():
    """Operator-controlled launcher; tool arguments never choose a child executable.

    w2N-15: the law itself lives in wfcommon.hermes_bin — ONE law for this door,
    the runner's boot re-resolve, and every door respawn the tick/watchdog
    drives (the runner previously re-resolved a missing pin under a second,
    weaker law). The candidates there include /opt/homebrew/bin, the stock
    Apple-Silicon install location, and INSTALL.md Requirements states the
    serving-process PATH/HOME precondition. This seam stays: door call sites
    and tests patch _hermes_bin.

    """
    return _common.hermes_bin()

runner_alive = _common.runner_alive

def _gw_restart_window_match(anchor_iso):
    """#8 (P0, remaining half): observed gw-restart reason. The incident shape
    is the gateway itself being SIGTERMed for a restart while the sweep takes
    the runner down — the death window then shows a `Received SIGTERM` line in
    <hermes_home>/logs/gateway.log. Match it from FILES ONLY: any such line
    whose stamp falls within +/-120 s of `anchor_iso` (the death anchor).
    Never fatal: an absent/unreadable log, an unparseable anchor, or any read
    error answers False — the reap keeps today's bare reason. The host log is
    the gateway's own file; the plugin only reads it, never writes."""
    try:
        anchor = datetime.fromisoformat(anchor_iso)
    except (TypeError, ValueError):
        return False
    if anchor.tzinfo is None:
        anchor = anchor.replace(tzinfo=timezone.utc)
    try:
        lines = (_common.hermes_home() / "logs" / "gateway.log").read_text(
            errors="replace").splitlines()
    except (OSError, ValueError):
        return False
    for line in lines:
        if "Received SIGTERM" not in line:
            continue
        for tok in line.replace("[", " ").replace("]", " ").split():
            try:
                stamp = datetime.fromisoformat(tok)
            except ValueError:
                continue
            if stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=timezone.utc)
            if abs((stamp - anchor).total_seconds()) <= 120:
                return True
    return False


def _death_anchor(r):
    """The death window anchor: the last event ts on the record (the dead
    runner's last heartbeat), else the wf.pid file's mtime. Files only."""
    try:
        rows = list(_common.iter_event_rows(r))
    except OSError:
        rows = []
    for row in reversed(rows):
        ts = row.get("ts")
        if isinstance(ts, str) and ts:
            return ts
    try:
        m = (r / "wf.pid").stat().st_mtime
        return datetime.fromtimestamp(m, tz=timezone.utc).isoformat(timespec="seconds")
    except OSError:
        return None


def _run_death_claim(r):
    """w3-07 (T09 linkage): the ONE claimed slot for a runner generation's
    death — beside the per-node interruption receipts, never runner_exit.json,
    which belongs to the runner alone. Directory-scoped so a run-id-shaped node
    id keeps its own `interruptions/<id>.json`."""
    return r / "interruptions" / "runner" / f"{r.name}.json"


def _reap_silent_death(r):
    """#8 fix-law item 2 (crash-visibility): make a silent runner death loud
    BEFORE a door respawn replaces it. The incident shape: runner + children die
    together out-of-band (gateway restart / cgroup or process-tree sweep) — a
    SIGKILL records nothing, no runner_exit.json exists, node records still claim
    status=running, and every watcher shape (tail|grep, events-offset loops, wait)
    sees silence while act_wait quietly replaces the runner. Law: the door's
    RESPAWN paths (never a read path — run_state/act_status stay pure observers)
    append, in order, one `runner.reaped` (previous pid + observed reason) and one
    `node.interrupted` per node record claiming a running child whose pid fails
    the ONE verification law (_verify_spawn_rec: a verifiably-live child is
    ADOPTED, never interrupted). A graph-bound exit receipt and claim-bound
    interruption receipts expose typed current truth; original spawn bytes stay
    cold and reads remain pure. Best-effort: a reaper that itself throws never
    blocks the resume."""
    try:
        pid = _common.runner_pid(r)
        if pid is None or runner_alive(r):
            return   # no pid file = fresh run; alive = nothing to reap
        graph = _common.jload(r / "graph.json") or {}
        byid = {n["id"]: n for n in graph.get("nodes", [])}
        # The ONE exit read is the silent-death probe. ONLY
        # `crashed (no exit record)` (pid-dead + no verdict on disk) proves the
        # death was never written down. `stale` does NOT: it only says the
        # recorded verdict's graph fingerprint no longer matches — which is
        # exactly what act_amend itself causes when it replaces graph.json over
        # a CLEAN recorded exit (previous_reason "held at g" etc.). Fingerprint
        # staleness alone is never evidence of an unrecorded death (PR #82
        # review, F2); a VALID recorded exit — fresh or amend-staled — is a
        # verdict, and act_wait's rx gate owns it, no reaping.
        rx = _common.runner_exit_read(r) or {}
        reason = rx.get("reason")
        saved_rx = _common.jload(r / "runner_exit.json") or {}
        if reason == "interrupted: silent runner death":
            reason = saved_rx.get("observed_reason", "crashed (no exit record)")
        # est-6226: a RECORDED external kill (the runner's own SIGTERM handler
        # wrote the external tag before re-raising) is equally a silent death
        # needing a loud reap — the wave shape records the verdict but no
        # node.interrupted and no reaped line, leaving watchers staring at
        # silence while act_wait quietly replaces the runner. The phantom
        # gate ("crashed (no exit record)") and the external tag are the only
        # accepted shapes; every other recorded verdict is a lane verdict and
        # the rx gate in act_wait owns it.
        _external = _common.is_external_kill(reason)
        if reason != "crashed (no exit record)" and not _external:
            return
        # Event-level once-per-record dedup (PR #82 review, F3), content-aware:
        # scan the events after the LAST run.resumed (a replacement that
        # readied re-arms the channel for the NEXT death) and drop candidates
        # already on the record modulo ts. Retrying the same frozen scene
        # appends nothing; a scene that changed since (a claimed child died in
        # the meantime) contributes exactly the NEW lines — never a duplicate
        # runner.reaped or a second interrupt for the same claim. Best-effort
        # check-then-append: concurrent reapers are serialized upstream by the
        # door's own admission path (only one respawn proceeds), so the retry
        # window this pins is sequential.
        now_iso = _common.now_iso()
        # #8 (P0, remaining half): the observed-reason clause. When the death
        # window matches a gateway restart (a `Received SIGTERM` line in the
        # host gateway log within +/-120 s of the last event ts / wf.pid mtime),
        # the event says so. Never fatal: an absent/unreadable log keeps the
        # bare reason byte-identical (S2-S4 pins in tests/test_reaper_reason_8).
        if _gw_restart_window_match(_death_anchor(r)) and \
                "; gw-restart window match" not in reason:
            reason = reason + "; gw-restart window match"
        events = [{"ts": now_iso, "event": "runner.reaped", "prev_pid": pid, "reason": reason}]
        for n in graph.get("nodes", []):
            paths = [(r / "nodes" / f"{n['id']}.json", None)]
            if n.get("fanout"):
                # est-sy342.40 (the ledger name law): the item half comes from
                # wfcommon.fan_item_record_paths, which confirms the FULL id and
                # a decimal index. The glob-and-strip shape claimed any
                # `<id>.<digit>...json`, so the aggregate record of an
                # independent node `fan.7report` was filed as item `7report` of
                # the fan `fan` — one death wrote two claims, the second with an
                # index no roster holds.
                paths.extend((p, _idx) for _idx, p in
                             _common.fan_item_record_paths(r, n["id"]))
            for p, idx in paths:
                if _common.node_rec(r, n, byid)[0] != "pending":
                    continue   # committed truth (done/partial/failed) is never a false claim
                rec = _common.jload(p) or {}
                if rec.get("status") != "running":
                    continue   # nothing ever claimed a live child here
                # The ONE verification law applied to the record actually
                # loaded — NOT active_child(r, n, byid), which always probes the
                # BASE file and would call a live fan-out item's pid a ghost
                # (PR #82 review, F1). A verifiably-live child is adopted.
                if _common._verify_spawn_rec(n, byid, rec):
                    continue   # live child: adoption owns it
                ev = {"ts": now_iso, "event": "node.interrupted", "node": n["id"],
                      "pid": rec.get("pid"), "skey": rec.get("skey"),
                      "attempt": rec.get("attempt"), "of_runner": pid}
                if idx is not None:
                    # the runner's own item vocabulary (PR #82 review, F4):
                    # {node: <parent id>, index: N}, joinable to item.* events
                    # and never colliding with a real node named "fan0".
                    ev["index"] = int(idx) if idx.isdigit() else idx
                events.append(ev)
                # Keep original spawn evidence cold; expose current typed truth
                # through a claim-bound interruption receipt (never a new spawn).
                ir = r / "interruptions" / p.name
                ir.parent.mkdir(exist_ok=True)
                receipt = {"status": "interrupted", "error_class": "crashed",
                           "at": now_iso, "of_runner": pid,
                           "claim": {k: rec.get(k) for k in
                                     ("pid", "skey", "attempt", "efp", "fp_rule_version")}}
                _common.record_io.write(ir, json.dumps(receipt))
        if reason.startswith("crashed (no exit record)"):
            # w3-07/D24 (joint closure with T09): the DOOR does not author a
            # runner verdict. This receipt used to be written to
            # runner_exit.json, which made `runner_exit_read` return a door
            # synthesis as a valid graph-bound verdict — two writers for the one
            # artifact the typed-outcome order and the write-site register are
            # built on — and its body sat under `except Exception: pass`, so the
            # fabrication could also fail invisibly. The death observation now
            # lands in the claim slot beside the per-node interruption receipts,
            # keyed to the runner generation it observed. Collision-free by
            # construction: `interruptions/runner/` is a directory, so a
            # run-id-shaped NODE id can still own `interruptions/<run>.json`.
            receipt = {"reason": "interrupted: silent runner death", "error_class": "crashed",
                       "prev_pid": pid, "observed_reason": reason, "at": now_iso,
                       "graph_fingerprint": _common.graph_fingerprint(graph),
                       "fp_rule_version": _common.FP_RULE_VERSION}
            rp = _run_death_claim(r)
            if not saved_rx.get("reason") and not rp.exists():
                rp.parent.mkdir(parents=True, exist_ok=True)
                _common.record_io.write(rp, json.dumps(receipt))
        _strip = lambda e: json.dumps({k: v for k, v in e.items() if k != "ts"},
                                      sort_keys=True)
        seen = set()
        try:
            for e in _common.iter_event_rows(r):
                if e.get("event") == "run.resumed":
                    seen = set()   # a readied replacement re-arms the channel
                elif e.get("event") in ("runner.reaped", "node.interrupted"):
                    seen.add(_strip(e))
        except OSError:
            seen = None
        # `seen` now holds every reap line since the last run.resumed (modulo
        # ts). Candidates already on the record are dropped; nothing new =>
        # write nothing. A changed scene appends exactly the NEW lines.
        if seen is not None:
            events = [e for e in events if _strip(e) not in seen]
        if not events:
            return
        _common.append_event_lines(r, events)
    except Exception:
        pass  # visibility is diagnostics, never a reason to skip the resume


def _respawn_runner(r):
    """ONE bridge: the crash-visibility reaper, then the spawn. Every door path
    that RESPAWNS a possibly-dead runner goes through here; `run` launches a
    fresh dir and stays on the bare spawn."""
    _reap_silent_death(r)
    _spawn_runner(r)


def _resume_after_action(r, grace_s=0.75, consumed=None):
    """Close the live-runner terminal handoff window after a durable action.

    A release/amend/stop can run inside the runner's synchronous owner-wake POST.
    In that shape the runner cannot exit until this call returns, so the runner's
    post-notify boundary consumes the durable answer/marker. For an independent
    actor landing after that boundary but just before process exit, briefly watch
    verified liveness and respawn once the old runner is truly gone. Flock
    admission makes concurrent winners harmless; only one runner can enter.

    `consumed` distinguishes a runner that completed the requested boundary from
    one that died before consuming it; a completed stop/amend/release must never
    be respawned merely because the old process exited quickly.
    """
    def _after_death():
        if consumed is not None and consumed():
            return "consumed"
        st = run_state(r) or {}
        if st.get("status") in ("done", "partial", "stopped"):
            # est-3acn: a RunBudget `partial` is a COMMITTED terminal verdict —
            # respawning would only re-derive it (and re-emit finalize); the
            # resume machinery owes that run nothing.
            return "consumed"
        _respawn_runner(r)
        return "respawned"

    if not runner_alive(r):
        return _after_death()
    deadline = time.monotonic() + grace_s
    while time.monotonic() < deadline:
        time.sleep(0.05)
        if not runner_alive(r):
            return _after_death()
    return "live"


# #8 (P0): the transient daemonize hop. The door Popen's THIS, it forks the real
# runner (own session, ready-pipe write end inherited non-cloexec) and exits at
# once so the runner leaves the caller's process tree BEFORE handle() returns —
# adopted by the nearest enclosing subreaper, else init (claim boundary:
# _spawn_runner's docstring).
_DAEMON_INTERMEDIATE = (
    "import os, sys\n"
    "target, run_id, wd = sys.argv[1], sys.argv[2], int(sys.argv[3])\n"
    "try:\n"
    "    pid = os.fork()\n"
    "except OSError:\n"
    "    os._exit(3)  # fork refused: the door falls back to a direct spawn\n"
    "if pid == 0:\n"
    "    os.setsid()\n"
    "    os.execve(sys.executable, [sys.executable, target, 'run', run_id],\n"
    "              dict(os.environ, HERMES_WF_READY_FD=str(wd)))\n"
    "os._exit(0)  # transient parent: exit NOW so the runner reparents immediately\n")

_READY_WAIT_S = 5.0

# #152 T3: every _spawn_runner boot (launch, reaper, wait, release/amend)
# carries the run id as provenance, so a leaked stamp cannot affect other runs.
# The runner pops it at main() entry (like wf.READY_FD_ENV), never passing it
# to children. Only proven door boots hit the duplicate-consumer gate; direct
# CLI boots carry no stamp, including the tested stopped-run resume.
_SPAWNED_BY_ENV = "HERMES_WF_SPAWNED_BY"

def _ready_pid(rd):
    """One newline-terminated pid off the ready pipe, <= _READY_WAIT_S. None on
    EOF or timeout: a WORKFLOW_BUSY loser closes the write end without a line."""
    buf = b""
    deadline = time.monotonic() + _READY_WAIT_S
    while True:
        left = deadline - time.monotonic()
        if left <= 0:
            return None
        try:
            r, _, _ = select.select([rd], [], [], left)
            if not r:
                return None
            chunk = os.read(rd, 64)
        except (OSError, ValueError):
            return None
        if not chunk:                      # EOF — no pid was ever written
            return None
        buf += chunk
        if b"\n" in buf:
            tok = buf.split(b"\n", 1)[0].strip()
            return int(tok) if tok.isdigit() else None


def _runner_spawn_env(r):
    """est-sy342.118 item 1 (operator ruling: the runner-side cure), extracted
    from _spawn_runner so the law is testable at its seam. The runner is NOT an
    agent. A gateway-served door process carries core's LAST-BOUND
    HERMES_SESSION_ID in os.environ (gateway/session_context.py), and the depth
    gate's trust order ranks a PROVEN session row above the runner's own
    WF_RUN_* pins — so a non-agent child that inherited the id (a machine
    gate's until_argv probe, an on_exit or helper command) would join an
    unrelated session, prove itself NOT a child, and slip a past-cap level in.
    Hand the runner its env WITHOUT that name: the agent children rebind their
    own id as today, and every non-agent child that copies this env launches
    without it. A run under the resolved root also gets the profile stamp
    (est-8r2kd.3); a legacy-location run keeps the inherited HERMES_HOME."""
    env = {k: v for k, v in os.environ.items() if k != "HERMES_SESSION_ID"}
    if r.parent == _common.runs_root():
        _home = _common.run_launch_home(r)
        env["HERMES_HOME"] = str(_home if _home is not None else _common.hermes_home())
    return env


def _spawn_runner(r):
    """Spawn the run's runner process — DAEMONIZED out of the caller's tree (#8).

    Law (four reaped-runner incidents, 2026-09-29/30): by the time handle()
    returns the runner must NOT hang in the caller's process tree. Both killers
    walk pids, not sessions: the gateway-restart process-tree SIGTERM sweep, and
    the process_registry completion sweep (_terminate_host_pid: snapshot
    descendants WHILE the parent lives, SIGTERM parent, per-pid SIGKILL
    escalation over the snapshot, re-scan). start_new_session escapes only
    group-directed signals, never a per-pid kill of a snapshotted descendant.
    The double-fork hop reparents the runner out of the caller's tree before the
    door returns, so no CALLER-TREE sweep can ever snapshot it; children inherit
    the escape through the runner. Claim boundary (#8 review, finding 1):
    double-fork/setsid does NOT change cgroup membership — a sweep that kills by
    cgroup membership (e.g. the unit-cgroup ExecStopPost SIGKILL a gateway
    restart runs) still reaches caller, runner and children alike. Surviving an
    enclosing service/cgroup cleanup is external supervision's job (a mitigation
    outside this diff), not what this hop claims.

    Admission stays the runner-side kernel flock (loser exits WORKFLOW_BUSY
    before touching any state). SOLE-OWNER stamp law (#8 review, findings 3+4):
    the ADMITTED runner is the ONLY writer of wf.pid — it self-stamps right
    after it wins the flock (wf.py acquire_lock -> ready_stamp) and announces
    the same pid on the door's ready pipe. The door NEVER writes wf.pid: an
    observed pid may be returned, but is not ownership proof. A post-admission
    door write is a second owner racing the runner — the review reproduced both
    failures deterministically (a door parked after observing A let B be
    admitted, then its late write resurrected dead A; a forced refused-fork
    fallback stamped the flock-refused dead loser over the live winner). On the
    legacy path the Popen'd child IS the runner and stamps ITSELF once it wins
    the flock, so a flock-refused loser never names itself in wf.pid either. A
    spawn that never readied is left stamped only by whoever WON the flock; the
    explicit wait-resume law covers a dead spawn and the flock makes any retry
    a harmless loser.

    Append mode: runner.log keeps crash diagnostics across respawns. The
    contextvar profile scope does NOT cross processes: a runner spawned for a run
    under the RESOLVED runs root gets that home stamped explicitly (core's own #18594
    guidance for subprocess spawners), so its seat config and child env follow the
    OWNER's profile, not the launch root os.environ carries on a multiplex host.
    A legacy-location run (pre-fix, under the launch root) keeps the inherited
    env verbatim apart from the session-id drop below — runner_alive compares
    it against the run's parent.
    """
    log = open(r / "runner.log", "a")
    env = _runner_spawn_env(r)
    # Stamp os.environ for inheritance, and the explicit env.
    # Finally-pop prevents the door from stamping a later direct CLI boot.
    env[_SPAWNED_BY_ENV] = r.name
    os.environ[_SPAWNED_BY_ENV] = r.name
    try:
        argv = [sys.executable, str(HERE / "wf.py"), "run", r.name]
        pid = None
        if hasattr(os, "fork"):                # POSIX: daemonize through a transient hop
            rd = wd = None
            try:
                rd, wd = os.pipe()
                proc = subprocess.Popen(
                    [sys.executable, "-c", _DAEMON_INTERMEDIATE,
                     str(HERE / "wf.py"), r.name, str(wd)],
                    stdout=log, stderr=log, stdin=subprocess.DEVNULL,
                    env=env, pass_fds=(wd,), start_new_session=True, cwd=str(HERE))
                os.close(wd); wd = None        # the transient parent must not hold the write end
                pid = _ready_pid(rd)
                try:
                    rc = proc.wait(timeout=5)
                except Exception:
                    rc = 0                     # hung transient: trust the ready line
                if pid is None and rc not in (0, None):
                    pid = _spawn_runner_legacy(argv, env, log)   # fork refused pre-fork: direct spawn
            except Exception:
                pid = _spawn_runner_legacy(argv, env, log)   # daemonize path died pre-exec
                                                           # (no runner alive): direct spawn;
                                                           # the flock makes a race harmless
            finally:
                for fd in (rd, wd):
                    if fd is not None:
                        try:
                            os.close(fd)
                        except OSError:
                            pass
        else:                                  # no-fork platform: today's behavior
            pid = _spawn_runner_legacy(argv, env, log)
    finally:
        os.environ.pop(_SPAWNED_BY_ENV, None)
    try:
        log.close()
    except OSError:
        pass
    return pid

def _spawn_runner_legacy(argv, env, log):
    """Direct spawn for no-fork platforms / refused fork; see _spawn_runner's stamp law."""
    proc = subprocess.Popen(argv, stdout=log, stderr=log, stdin=subprocess.DEVNULL,
                            env=env, start_new_session=True, cwd=str(HERE))
    return proc.pid

# ---------- tool schema ----------

# ---------- the ONE action table (hwsep-tnz w1-06/w2-18) ----------
# verb -> the argument keys that verb actually reads. The tool schema's enum, the
# one-line verb help and handle()'s unknown-parameter refusal ALL derive from this
# table, so a verb can never be advertised without its keys, nor accept a key its
# row does not name. The schema's `action` enum used to be hand-typed 7,400 lines
# above the dispatch dict while handle() refused an unknown ACTION and silently
# dropped an unknown PARAMETER — the node grammar's _reject_unknown law with no
# door-side twin. A key outside the row is now refused by name (with the nearest
# accepted spelling) before dispatch.
#
# The rows are the keys each verb READS (AST census of args) — not every key the
# shared schema documents: `runid` is refused by `status` because status reads
# `run_id`, and that is the whole point.
_ACTION_PRIVATE_KEYS = frozenset({"_session_id"})   # door-injected, never public
# 2.7.x compatibility, NEVER grammar: keys the tool object accepted and IGNORED before
# the table closed. They are absent from ACTION_ARG_KEYS and from WORKFLOW_PARAMS on
# purpose (the launcher is owner vocabulary — `_hermes_bin()` reads the owner setting
# then HERMES_WF_HERMES_BIN; a tool argument has never chosen an executable), so a
# caller that still sends one must be tolerated and dropped, never refused: a refusal
# breaks every 2.7.x caller that passes `hermes_bin` and reading the value would hand a
# model the launcher identity the trust note forbids. Refusing it was the regression.
_ACTION_INERT_KEYS = frozenset({"hermes_bin"})
ACTION_ARG_KEYS = {
    "run": ("graph", "graph_path", "from", "name", "run_context", "retry_backoff",
            "retry_budget", "lane_key", "team", "dry_run"),
    "start": ("goal", "name", "team", "lane_key", "dry_run"),
    "status": ("run_id", "lane_key", "detail", "seats"),
    "wait": ("run_id", "lane_key", "detail", "seats", "timeout"),
    "release": ("run_id", "gate_id", "answer", "graph_revision"),
    "release_lock": ("run_id",),
    "steer": ("run_id", "node", "text", "cmd", "graph_revision"),
    "inbox": ("kind",),
    "amend": ("run_id", "graph", "graph_path", "patch", "dry_run", "detail",
              "graph_revision", "accept_invalidate"),
    "diff": ("run_id", "graph", "graph_path", "patch", "dry_run", "detail",
             "graph_revision", "accept_invalidate"),
    "stop": ("run_id",),
    "kill": ("run_id", "node"),
    "redrive": ("run_id", "mode"),
    "dispatch": ("graph", "graph_path", "from", "items", "run_context",
                 "run_context_template", "name", "team", "lane_key",
                 "lane_key_template", "wait_s", "no_park", "retry_backoff",
                 "retry_budget", "dry_run"),
    "list": (),
    "save": ("graph", "graph_path", "run_id", "from", "name", "description",
             "params", "tags", "owner", "source"),
    "submit": ("graph", "graph_path", "from", "why_not_library", "lane"),
    "library": ("name", "tags", "check"),
    "doctor_version": ("plugin_dir",),
    "validate": ("graph", "graph_path", "from", "run_id"),
}

# One line per verb, in table order: the schema costs ~6.7k tokens of context in
# every session that mounts the tool, so per-verb law lives in SKILL.md /
# references/, not on the `action` line.
_ACTION_HELP = {
    "run": "launch a graph",
    "start": "goal or YAML spec in, smallest graph out, echoing start_nodes "
             "(the per-node id/shape/max_turns/timeout the door baked)",
    "status": "read a run",
    "wait": "observe or resume an idle runner",
    "release": "answer a held gate",
    "release_lock": "heal a proven wedged lock",
    "steer": "gateway or the managed child's own tool-result hook sends text to a verified live "
             "child at the next tool-result boundary, else queued and baked into the next spawn (cmd=kill)",
    "inbox": "pull baked steering or list submissions",
    "amend": "change a graph mid-flight",
    "diff": "preview an amend, touch nothing",
    "stop": "request stop",
    "kill": "kill one lane",
    "redrive": "resume or rerun a failed run",
    "dispatch": "admit a batch",
    "list": "list runs",
    "save": "shelve a graph",
    "submit": "submit a graph for study",
    "library": "browse the shelf",
    "doctor_version": "file truth vs process truth (door_matches_disk): equal versions "
                      "do not prove equal code, so a same-version dev edit is invisible",
    "validate": "check a graph offline",
}
ACTION_DESCRIPTION = "; ".join(f"{v}={_ACTION_HELP.get(v, '')}" for v in ACTION_ARG_KEYS)

WORKFLOW_PARAMS = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "action": {"type": "string", "enum": list(ACTION_ARG_KEYS),
                   "description": ACTION_DESCRIPTION},
        "run_id": {"type": "string", "description": "Run id (required for every action except run/start/dispatch/list/inbox/submit/save/library/validate/doctor_version — inbox is child-side and reads its spawn identity from the bake env, never from run_id; status accepts lane_key in its place, save may instead take graph/graph_path as its source)."},
        "goal": {"type": "string", "description": "start only: the ONE input — a plain-language goal string (synthesizes a single agent node riding the seat's own route) OR a five-line yaml spec {name?, goal | nodes:[{id, goal, items_from?, after?, shape?}], shape?} (fixed fan-out: a node with items_from gets fanout:{items_from} verbatim). Refusals return {error, example}. Optional alongside: team (lane-key prefix <team>/start-<slug>), lane_key (explicit override of the derived key), name (overrides the spec/goal-derived run name), dry_run (door gates, nothing written)."},
        "name": {"type": "string", "description": "run: overrides graph.name (default workflow); save: library name overrides graph.name (lowercase alnum with [-_.], <=64); library: return one entry with refs-derived required params and an instantiate command. amend: set graph.name in the replacement graph; omitting it retains the run name."},
        "from": {"type": "string", "description": "run: library graph name to replay (instead of graph or graph_path)."},
        "retry_backoff": {"type": "array", "items": {"type": "number"}, "description": "run only: two non-negative seconds [first, second] replacing the transient ladder's retry schedule (default: exponential, 2 s base, 30 s ceiling; est-9ceqc persists the backoff deadline + attempt count per node so a restart honors the window). The runner reads them from run.json meta; the node-level `retry` key caps attempts."},
        "retry_budget": {"type": "integer", "description": "run only: non-negative cap on total retry draws across ALL ladders for the run (default 6). A storm beyond the budget fails typed retry_skipped, never silently retries on."},
        "run_context": {"type": ["string", "object"], "description": "run only: non-empty string seed appended to every first-wave agent (including agents behind gate-only paths), OR non-empty map of identifier keys to non-empty strings replacing only explicit {run.KEY} in node goals/contexts, node profiles, agent repo lanes, fan-out goals/item goals and gate questions. Library-sourced launches also render echo string output, gate options, wait.until_argv; every surviving ref refuses before any write. Inline argv retains its existing unbound-placeholder refusal. Missing keys/malformed bindings reject before any run write — as does a seed against a graph with {run.KEY} refs, or a JSON-encoded map passed as a string. Values are persisted in prompts; do not supply secrets. A seed cannot replace baked literals. A graph may declare its binding contract as the graph-level run_context key {required:[KEY...], defaults:{KEY:val}} — a missing required key rejects before any run write with error_type missing_run_context_keys. The door persists an effective MAP to run.json run_context_binding; an amend whose submitted node text still carries {run.KEY} re-binds from it, and refuses fail-closed (error_type amend_run_context_unbound / amend_run_context_rebind) when the run has no persisted binding to re-bind from (est-qohvi)."},
        "description": {"type": "string", "description": "save: one-line purpose shown by library/list."},
        "params": {"type": "object", "additionalProperties": {"type": "object"}, "description": "save: optional meta.params descriptions/default suggestions for run_context keys. Required keys derive from graph refs, never this metadata. Omission retains prior params; {} deliberately clears them. Missing/dead declarations warn, never prevent saving."},
        "tags": {"type": "array", "items": {"type": "string"}, "description": "save (optional): 1-10 discovery tags — legacy flat tokens (lowercase alnum [-_.] <=32) or faceted `facet:value` (facets: use_case, repo, domain, risk, note; values [a-z0-9._-] <=48; e.g. use_case:code-review). For explicit curation, library exposes tag_vocab for optional reuse. Resaving without tags keeps the entry's existing tags; stored in the meta envelope. library (optional): filter to entries carrying ALL listed tags (same 1-10 law as save — an empty array errors on BOTH verbs; omit tags for no filter); an empty result's tag_match_counts says which term starved."},
        "why_not_library": {"type": "string", "description": "submit (REQUIRED, >=80 chars): why no library graph covered this task — name the entries you checked and the shape you needed. Only explicit study submissions require this field; ordinary run does not."},
        "check": {"type": "boolean", "description": "library (optional, default false): true = echo a `check` block — the shelf-vs-author drift verb (est-dv8q4). For every echoed row recompute wfcommon.source_digest over the entry's own canonical nodes and compare against the stored provenance.source_digest; when provenance.source resolves to a readable local graph file, recompute from that file's nodes too. Echo: {checked, ok, drifted:[{id, stored, recomputed, source_digest_match}], unstamped, unresolvable_source}; source_digest_match is null when no source-side measurement was possible (no source, or an unresolvable one). Read-only — never mutates the shelf; the response is byte-identical when the flag is absent. A drifted row is a shelf that no longer matches the bytes its author source carries."},
        "lane": {"type": "string", "description": "submit (optional, <=128 chars): lane label carried beside the submission for the quartermaster's triage; no scheduling effect."},
        "kind": {"type": "string", "enum": ["submissions"], "description": "inbox (optional): 'submissions' = list workflow submit study items newest-first (read-only; promotion is an operator decision). Omit inside a child spawn to pull baked steering as before."},
        "team": {"type": "string", "description": "run (optional, <=64 chars): team label stamped into run.json and shown by list; no effect on scheduling."},
        "lane_key": {"type": "string", "description": "run (optional, <=128 chars): in-flight registry key — a second run with the same key while the incumbent is unfinished is deduped (no spawn; returns the incumbent's run_id); an ORPHANED incumbent (its run dir is gone) does not dedup — the fresh run is admitted, overwrites the entry, and reports superseded_orphan=<old run_id>; status lane_key=<key> reads the incumbent instead of run_id. Keys are global per runs root; prefix with <team>/ yourself."},
        "owner": {"type": "string", "description": "save (optional, <=64 chars): provenance owner override; defaults to the launcher profile. Every save now stamps provenance {owner, version, source, saved_at, source_digest} (#126 default-on)."}, 
        "source": {"type": "string", "description": "save (optional, <=512 chars): where this graph came from (repo path, URL, skill, attribution line) — every save stamps provenance {owner, version, source, saved_at, source_digest} (#126 default-on; attribution, never access control)."},
        "graph_path": {"type": "string", "description": "run/save/submit/amend/validate: absolute path to a caller-supplied local regular UTF-8 JSON graph file (max 1 MiB, no final symlink). Choose exactly one of graph, graph_path, or run's from / save's run_id. Validated before any write or spawn."},
        "graph": {
            "type": "object",
            "description": (
            "run/save/submit/amend/validate: the whole graph — {name, nodes:[...], defaults:{…}} (defaults fills agent node keys the author left unset; explicit node keys always win) — node types agent, gate, echo, join, each carrying a CLOSED key set validated at the door. "
            "A false `when` prunes the node and its skipped-only descendants — on_skip default \"prune\"; `on_skip:\"pass\"` skips the node and keeps its arm running. THE GRAMMAR IS NOT HERE: per-key rules, the bounded `when` expression, the fan-out/gate/join/include shapes and worked examples live in references/grammar.md in the `workflow` skill — read it before authoring your first graph. "
            "provider (optional explicit Hermes provider paired with model; passed as --provider; when unset it is INHERITED from a provider-qualified model alias/tier). reasoning (a hermes effort level validated PER ROUTE at the door against the resolved route's supported set — no silent downgrade and no clamped re-drive: the refusal names the nearest supported level. The builder never puts --reasoning on the child argv on this lineage: frozen-era flags are author metadata, operations.md §Spawn argv face). "
            "fanout.items | items_from; an item's own `goal` key overrides a shared template goal. quorum (OPTIONAL positive int: authored race — once quorum items commit, still-running stragglers cancel with error_class 'cancelled', excluded from the failure math). "
            "Unset is the zero-loss default race at n>=3: the wave commits at the implicit majority n//2+1, UN-STARTED lanes cancel (zero tokens), RUNNING lanes always land; n<=2 waits for every item, as does the authored quorum_mode:\"all\" opt-out (majority commit bar) or quorum_mode:\"settle\" (waits every item, commits on any one committed item with failed lanes named); quorum_drain_s authors a bounded drain window. resume_hint (bool, optional; prompt-side only, never part of the fingerprint — grammar.md). "
            "repo (optional path — absolute or run-dir-relative — of the git lane this node owns: a done/partial over uncommitted TRACKED changes commits failed incomplete_work, not a false hand-off; commit, then amend/re-run re-drives).Composite graphs: `include:[{as, use, seeds?, exports?}]` expands library graphs at materialize time; nodes land namespaced `alias__<id>`; "
            "graph.json is the EXPANDED, include-STRIPPED truth (save(run_id) of a composite run refuses — save the author graph inline); "
            "guard refusals return errors:[{node:'include:<alias>', field, msg, example}], resolver warnings echo as include_notes. "
            "Any key outside these closed sets is rejected at every graph-carrying door verb with errors:[{node, field, msg, example}] for EVERY defect — "
            "`example` is the rule's minimal accepting fragment (null when not yet banked), so a refusal is fixable without reading the grammar source."
            ),
        },
        "answer": {"type": "string", "description": "release: the operator's answer text."},
        "graph_revision": {"type": "string", "description": "amend/steer/release: optional CAS token — the run's current graph revision (a fresh read rides every status/wait payload; amend echoes the new head). A token that differs from the head is refused with {error:'graph_revision_stale', yours, head} and NOTHING is written (no graph.json, no amends row, no restart.request, no inbox line, no gate answer). Absent = last-writer-wins (today's behavior). amend echoes the new head as graph_revision."},
        "gate_id": {"type": "string", "description": "release: gate node id."},
        "mode": {"type": "string", "enum": ["same-fingerprint-resume", "new-fingerprint-rerun"], "description": "redrive: OPTIONAL mode — an omitted mode DEFAULTS to same-fingerprint-resume (the safe side: it re-drives only the failed lanes and REFUSES with redrive_fingerprint_drift, naming the nodes and writing NOTHING, when a committed done/partial/skipped receipt sits under an effective fingerprint the current graph no longer produces — the resume is promised only where the receipts are current truth; the refusal names the other mode). The response echoes the applied mode and stamps mode_defaulted when the key was absent; an unknown mode keeps the closed-set refusal (wake-consumer law #692 as amended: what stays explicit-only is the token-spending rerun, never the safe resume). new-fingerprint-rerun accepts the drift: drifted receipts re-run under the efp override rule (stale == pending, amend's law) and only still-valid receipts are preserved."},
        "node": {"type": "string", "description": "steer/kill: target node id (steer: a verified live child gets the text through the gateway, or for a managed child its own tool-result hook hands an addressed line over at the next tool-result boundary; otherwise it is queued and baked into the node's next spawn — the prompt is never rewritten. kill: see action=kill)."},
        "text": {"type": "string", "description": "steer: the steering message."},
        "cmd": {"type": "string", "enum": ["kill"], "description": "steer: cmd=kill = node-targeted lane kill (node required): that lane's in-flight children are SIGKILLed and the node finishes failed with error_class=killed; sibling nodes and the run keep going. Never queues steering text."},
        "dry_run": {"type": "boolean", "description": "amend: true = validate + preview {added, removed, changed, changed_fields (per-node changed FIELD names with value sizes), will_rerun, revive_skipped (stale prune-skip receipts this amend resets to pending), unchanged, invalidate_committed} ONLY — nothing is written, the runner is not touched; the models/routes echoes and the unified graph_diff are the detail:'full' surface (est-sy342.51: the default rows cover changed/added nodes only, so a preview scales with the amendment, not the graph). Normal amends echo the same lists. run: true = the same pre-launch gates (validate, bind, profile, policy, model resolve, route ping, quota, route enforcement) return {ok, dry_run, models, routes} and NOTHING is written — no run dir, no lane entry, no spawned runner."},
        "patch": {"type": "object", "description": "amend/diff: per-node field patch instead of resubmitting the whole graph: {\"nodes\": {\"<existing id>\": {\"<field>\": value}}, \"name\": str?} — shallow merge per node, null deletes a field; unknown ids, id changes, new nodes, and other top-level keys are refused by name. Exclusive with graph/graph_path. The patched graph goes through the FULL amend door (validation, CAS, frozen replay, preview); amends.jsonl still records the resolved graph (whole on the first row, the change on later rows)."},
        "accept_invalidate": {"type": ["boolean", "array"], "items": {"type": "string"}, "description": "amend: acknowledge the COLLATERAL receipts the write would newly invalidate — committed done/partial records whose own def the amendment does NOT edit but which get re-driven anyway (ancestor drift, re-pointing). Receipts on nodes the amendment's own def edits cover are AUTO-ACKED (the edit is the expressed intent; rows come classified `ack:\"def-edit\"`), and defaults-only amends gate on NOTHING (the blast radius compares author bytes, not post-bake churn — see references/operations.md §Amend for the efp consequence of churned defaults). Uncowered collateral refuses before graph.json/amends.jsonl/restart.request (error_type amend_invalidate_needs_ack) naming every receipt, unless this names them: true acks the whole set; a list of node ids must name every un-acked id. Records already stale under the current graph head (aftermath of an earlier acked amend) never re-gate. dry_run/diff previews the classified set as invalidate_committed; append-only amends need none."},
        "timeout": {"type": "number", "description": f"wait: max seconds to block while a runner is live (default {_common.WAIT_BLOCK_DEFAULT_S}, capped {_common.WAIT_BLOCK_CAP_S}). Self-yields ~330s segments under the harness tool deadline with status+note — call wait again until terminal."},
        "detail": {"type": "string", "enum": ["full"], "description": "status/wait: 'full' attaches every committed node output and full spawn argv; the default is compact for every non-terminal run (running, pending, held, interrupted) — those waits carry output pointers (keys+bytes) only. A terminal answer ships outputs inline UNLESS doing so would exceed the status budget (WORKFLOW_STATUS_BUDGET, default 80,000); then the largest outputs are pointed (result node last) and detail=\"full\" ships the bytes. amend/diff: 'full' returns today's payload — the unified graph_diff and per-node models/routes rows for EVERY node; the default preview stays small (est-sy342.51): lists + changed_fields (names+sizes) + route rows for changed/added nodes only."},
        "seats": {"type": "boolean", "description": "status: true attaches door:{signal, ewma_per_min, convoy_recent, create_recent, ledger_path} — the W0 admission door's ONE canonical answer to 'is the door open?', read from the shared create-rate ledger tail (est-ilnvx; est-sy342.34: create_failed outcomes arm the storm signal too, counted in create_recent). Unreadable ledger reads signal:unknown; the door never fabricates a number."},
        "plugin_dir": {"type": "string", "description": "doctor_version only: the plugin directory to read plugin.yaml/install.json from (default: this install's own dir). No other action reads it."},
        "items": {"type": "array", "description": "dispatch (required): the batch — a non-empty list, admitted IN LIST ORDER (insertion order is the contract, collapse-to-one law). Each element is a string (its own key) or an object: `key` names it (else the canonical JSON of the whole object does), `run_context` merges OVER the materialized run_context_template for that item, `name` overrides the run name, and any other field is readable to a {item.field} placeholder. Scalars take their canonical JSON as the key. Answer: one typed row per item (`{item, run_id, state: admitted|held|refused, reason}`; held reasons door-wait / seat-wait / dedup) — a batch with held rows is still `ok:true`, and admitted items are ordinary runs; full shape incl. the one park, `no_park` and the CLI: references/grammar.md §Dispatch."},
        "run_context_template": {"type": "object", "description": "dispatch (optional): the per-item run_context template. String leaves may embed `{item}` (the item key) or `{item.field}` (one field of an object item; non-strings ride as canonical JSON text); an unknown or malformed field ask refuses THAT item typed (`dispatch_item_template`), never the batch. Containers recurse for placeholder purposes, but run's own law stays whole: the run_context map admits only non-empty string VALUES, so a template carrying a dict/int/list leaf refuses that ONE item with run's own typed message (propagated verbatim, never softened) — the portable template is a map of string leaves. The materialized dict then binds exactly what `run` binds — graph `params` contracts and {run.KEY} placeholders included; dispatch adds no second binder."},
        "lane_key_template": {"type": "string", "description": "dispatch (optional): per-item lane key; may embed `{item}`/`{item.field}` like the context template. DEFAULT derives `<team>/dispatch-<slug>-<sha12-of-item-key>` (or no team prefix) so a re-dispatch of an unfinished item dedupes to one held-dedup row naming the incumbent — run's lane law verbatim. Pass the EMPTY STRING to disable dedup (every dispatch spawns)."},
        "wait_s": {"type": "number", "description": "dispatch (optional, default 120 — the gate's own red-park ceiling — capped at 600): the ONE batch park's budget, shared across the whole call and taken INSIDE the existing admission gate (_admission_broker_gate_wait: its own park slice, re-read, and probe law, never a second scheduler). It bounds the door-wait only; seat-wait and dedup rows report immediately (the seat pool's own pacing lives in the runners). 0 is the no-park shape."},
        "no_park": {"type": "boolean", "description": "dispatch (optional, default false): true = fan-and-report for scheduler callers — read the door/seat truth once per item, admit what passes NOW, report the rest as held rows; the call never sleeps. Re-invoke to retry: the derived lane key dedupes a retry only while the item's incumbent run is UNFINISHED — once it reaches a terminal status (done/partial/failed/stopped) a re-dispatch admits a NEW run."},
    },
    "required": ["action"],
}

# Registry shape = {description, parameters}; a bare JSON-schema object registers fine but
# tool_describe reads fn["parameters"] and hands the model {} (papercut 2026-09-22).
WORKFLOW_SCHEMA = {
    "description": (
        "Multi-agent workflow graphs: run a DAG of agent/gate nodes (fan-out, operator gates, replay-skip resume, "
        "steering, amend, per-node model tiers) as a background runner owned by this session. "
        "Use it for independent lanes, an operator gate, or a resumable graph; for one or two "
        "independent calls use delegate_task instead. "
        "Argument shapes are in parameters; the `workflow` skill has the grammar and examples."
    ),
    "parameters": WORKFLOW_PARAMS,
}

# ---------- model tiers ----------
# User-owned vocabulary: plugins.entries.hermes-workflows.settings.models is a dict
# {tier: model} with ARBITRARY keys ("worker"/"frontier", "1".."5", whatever the
# owner thinks in). node.model accepts a literal model id OR one of those keys.
# Resolution happens HERE at run/amend and the literal is BAKED into the node def:
# it lands in the fingerprint (replay-deterministic), run.json shows what actually
# ran, and remapping a tier later never retroacts onto a live run. A provider field
# is kept explicit and passed to the CLI; no model id is rewritten to an alias.
# Unknown tier keys fail-closed with the valid list.
_CTX = None

def model_tiers():
    tiers = {}
    try:
        tiers = _CTX.get_config("models", {}) if _CTX else {}
    except Exception:
        tiers = {}
    return {str(k): str(v) for k, v in (tiers or {}).items() if v}

_PREFLIGHT_NOT_LIVENESS = ("preflight proves RESOLUTION, not liveness — a literal model id "
                           "is never checked for reachability and is left as-is.")

import difflib

def _did_you_mean(name, pool):
    """ONE near-miss suggester (difflib, n=3): shared by the unknown-model hint in
    _resolve_models and the library nudge in _from_unknown_error."""
    return difflib.get_close_matches(str(name or ""), pool, n=3)

def _route_efforts(provider, model):
    """Prefer the core route API; on older cores use the Codex vocabulary for
    openai-codex, otherwise the global set. Guard every host import."""
    try:
        from agent.reasoning_effort import route_supported_efforts
        sup = tuple(route_supported_efforts(provider, model))
        if sup:
            return sup
    except Exception:
        pass
    if str(provider or '').strip().lower() == 'openai-codex':
        try:
            from agent.reasoning_effort import codex_supported_efforts
            sup = tuple(codex_supported_efforts(model))
            if sup:
                return sup
        except Exception:
            pass
    return _common.reasoning_levels()

def _nearest_effort(level, supported):
    """Nearest supported ladder level (weaker first — never an escalation), or None."""
    try:
        from agent.reasoning_effort import EFFORT_LADDER
    except Exception:
        return None
    if level not in EFFORT_LADDER:
        return None
    idx = EFFORT_LADDER.index(level)
    pool = [l for l in supported if l in EFFORT_LADDER and l != "none"]
    below = [l for l in pool if EFFORT_LADDER.index(l) < idx]
    if below:
        return max(below, key=EFFORT_LADDER.index)
    above = [l for l in pool if EFFORT_LADDER.index(l) > idx]
    return min(above, key=EFFORT_LADDER.index) if above else None

def _alias_provider_pair(requested, seat_raw, tiers, known_names=()):
    """(provider, model) the alias/tier TARGET names — see
    wfcommon.alias_provider_pair, the ONE resolution site: the door bakes through
    it and the #641 re-drive guard re-checks through it (moved out of this module
    so both gates speak one alias vocabulary; semantics byte-identical)."""
    return _common.alias_provider_pair(requested, seat_raw, tiers, known_names)

def _alias_target_chain(requested, seat_raw, tiers, known_names=()):
    """(provider, model) at the END of the seat's alias/tier chain: the direct
    target's pair, followed further while the bare target is itself a seat
    alias/tier (topTier -> midAlias -> example-provider/example-model-1). The chain is walked
    HERE (door-side composition over the ONE pair site) because a pinged id that
    the endpoint will actually bill is the only liveness evidence a name-ignoring
    endpoint cannot forge (est-sy342.3), and the def's provider must be the one
    that names that billable model. A chain that never names a provider returns
    (None, last-bare-target); a cycle ends the walk the same way — no guessing."""
    name = str(requested or "").strip()
    seen = set()
    while name and name not in seen:
        seen.add(name)
        tp, tm = _alias_provider_pair(name, seat_raw, tiers, known_names)
        if tp:
            return tp, tm
        nxt = str(tm or "").strip()
        if not nxt or nxt in seen:
            return None, (nxt or tm)
        if nxt not in dict((seat_raw or {}).get("aliases") or {}) \
                and nxt not in (tiers or {}):
            return None, nxt
        name = nxt
    return None, None

def model_preflight(requests, seat_raw):
    """Pure (no I/O): the FEEDBACK #43 model preflight, run at run/amend submit time
    after the route table is computed and before the first wave (spawn).

    Every requested name that claims to be an alias must resolve to a non-empty target
    in the SAME seat config the CLI uses (``seat_raw`` = the unfiltered
    ``{"default", "aliases"}``); an empty/blank target resolves to nothing and is
    REJECTED, listing which nodes share the dead model. Tier keys were already resolved
    against a non-empty target by ``model_tiers()`` (empty targets are filtered there,
    which makes such a key surface as an unknown model). Literal ids pass through: this
    proves RESOLUTION, not liveness — a literal model id is never checked for
    reachability and is left as-is. The error text states this verbatim.

    `requests` = [(node_id, requested_model, provider), ...]; the tail of
    ``_resolve_models`` passes the extended shape (..., node, eff_provider,
    eff_model) so the PER-ROUTE reasoning check validates the resolved route
    (inherited provider included) without a second resolution pass. Returns an
    error string or None. Exactly one call site (no duplicate resolution logic).
    """
    aliases = dict((seat_raw or {}).get("aliases") or {})
    dead = {}
    route_errs = []
    for req in requests:
        nid, m, _provider = req[0], req[1], req[2]
        node = req[3] if len(req) > 3 else None
        if not m:
            continue
        if m in aliases and not str(aliases[m]).strip():
            dead.setdefault(m, []).append(nid)
        if node is not None:
            lv = node.get("reasoning")
            pp = req[4] if len(req) > 4 else node.get("provider")
            mm = req[5] if len(req) > 5 else node.get("model")
            if lv and (mm or pp):
                sup = _route_efforts(pp, mm)
                if lv not in sup:
                    near = _nearest_effort(lv, sup)
                    route = f"{pp}/{mm}" if pp and mm else (pp or mm)
                    suggest = (f" — nearest supported level: {near!r}" if near else "")
                    route_errs.append(
                        f"node {nid!r}: reasoning {lv!r} is not supported by route {route!r} "
                        f"(supported: {list(sup)}){suggest} — pick a supported level; the door "
                        f"never silently downgrades reasoning.")
    if dead:
        listed = "; ".join(f"{m!r} (nodes: {', '.join(ids)})" for m, ids in sorted(dead.items()))
        return (f"model preflight: {listed} — dead seat alias: the name resolves to nothing "
                f"(empty alias target in the seat config). Fix the seat's model.aliases or "
                f"repoint these nodes. Note: {_PREFLIGHT_NOT_LIVENESS}")
    if route_errs:
        return "model preflight: " + " | ".join(route_errs)
    return None

_ROUTE_KEYS = ("model", "tier", "provider", "route_verified",
               "substrate_substituted")   # #25: the door's proof; #116: the door's
# substitution stamp rides the same frozen-restore loop — a replay-skipped node
# keeps its engine substitution verbatim.
# (F2): the "def unchanged → keep the committed bake verbatim" comparisons exclude
# the proof annotation — the author can never legally write route_verified (it is
# popped pre-submit / restored from the commit), so requiring equality on it would
# silently disable the un-bake AND the frozen replay for every alive-proved node.
# The frozen RESTORE loop still carries it (it should ride like a route key).
_ROUTE_MATCH_KEYS = ("model", "tier", "provider")
# alive-proof rides frozen restore + re-bake like a route key: a committed node's
# proof restores verbatim (replay-skip holds across amends); a re-resolved node's
# bake is dropped and re-proved by this submit's ping (never trusted from the author).

def _provider_pin_surface():
    """The surface an OPAQUE model literal's `provider:` pin is credited against at model
    resolution (`_provider_claim_ok`): the seat's own `providers:` table ids plus the
    provider ids core reports as credentialed. A routing aggregator's vendor namespaces
    are NOT provider claims and never enter this set (est-2ek.1.46) — `anthropic/…` is a
    model literal, `provider: anthropic` is a claim this set answers. An EMPTY surface
    means the seat declared no provider surface or core could not answer, so the pin
    passes: absence of evidence never blocks (#25).

    The door's REFUSAL law is not here: `_provider_unrouted_claims` owns it, and it adds
    two things this set cannot express — the vendor half (a `provider/` model prefix may
    ride an aggregator's own namespaces) and the (e) declared-table precondition (an
    explicit pin is unknown only against a seat that DECLARED a `providers:` table).

    Integration note: this predicate plus `_route_intent_rows` are the door half of
    plan T04's `parse_route(node)`; when that lands in wfcommon, they collapse into it.
    """
    declared = set(_configured_provider_ids())
    cred, _vendors, prov = _credentialed_provider_catalog()
    if prov.get("source") == _CRED_CATALOG_UNAVAILABLE:
        return set()  # agree with the launch gate: an incomplete catalog cannot disprove a pin
    return declared | {str(x) for x in (cred or set())}


def _provider_claim_ok(provider):
    """Is this explicit `provider:` a name the seat declares it serves?

    est-av3oj (e): the SAME declared-table precondition the door refusal runs on — an
    explicit pin contradicts a DECLARATION, so a seat with no `providers:` table of its
    own has declared no pin surface and the claim rides today's rule (a credential-only
    seat is not a declaration; `_provider_pin_surface` is only ever consulted once there
    is one, and carries the credentialed half so a stock aggregator pin still resolves)."""
    if not _configured_provider_ids():
        return True             # no declared surface: absence of evidence never blocks (#25)
    surface = _provider_pin_surface()
    return not surface or provider in surface


def _resolve_models(nodes, committed=None, keep=(), default_provider=None, rows=None, *,
                    report_default=False) -> tuple[str | None, dict | None, dict | None]:
    """Resolve tier keys in place and return (error, model_table, routes).

    `rows` (hwsep-tnz w2-08) is an optional collector: a refusal appends its own
    {node, field, msg} row there, so the door can answer ONE envelope
    ({error, errors:[rows]}) instead of prose plus a fabricated row. The 3-tuple
    return is unchanged on purpose — it is the suite's contract (dozens of call
    sites read it), and the row must come from the resolver, not from an edit at
    the refusal site.

    default_provider (est-sy342.3) is the graph's `defaults.provider`:
    apply_graph_defaults bakes it into every node def BEFORE resolution, so the def byte
    alone cannot tell an author pin from an inherited one. Author-law split: an alias/tier
    target that names a provider OVERRIDES the inherited pin (the chain is the seat's
    routing word; without the override the bare alias goes to a foreign endpoint — a
    phantom route that an any-name endpoint pings 'alive'), noted on the route entry; an
    author pin stays est-55z04 law (matching target expands, foreign target untouched).
    Graphs with no defaults.provider need nothing — the legacy bake covers them.

    Explicit aliases stay unchanged. A literal 'X/Y' with no provider, X a provider the
    seat routes, is split to provider=X, model=Y (est-2ek.1.46); `routes.requested`
    keeps the author's literal, and policy/freeze/quota compare the full 'X/Y'. If a provider is supplied and the
    model is prefixed by that same provider, strip the redundant prefix for the CLI's
    ``-m`` value. `routes` contains requested and effective provider/model pairs only;
    no credentials or config values. At the tail, the FEEDBACK #43 ``model_preflight``
    rejects names that resolve to nothing (fail-closed at submit, never at spawn).

    amend only (fb 034849a23af94418): `committed` = {id: committed graph.json def},
    `keep` = ids that will replay-skip (see _frozen_committed). A kept node restores
    its committed model/tier/provider verbatim and is never re-resolved against the
    current seat. Any other node still carrying its committed bake verbatim is
    UN-baked back to its tier key, so it routes exactly as the author graph would.
    act_run passes neither.
    """
    tiers = model_tiers()
    # w2-012: ONE seat-config read per resolution pass (the _model_policy_error shape).
    # The _seat_aliases/_seat_default wrappers re-invoked a FULL config read per call.
    seat = _seat_model_cfg()
    configured_default = seat.get("configured_default") if report_default else None
    table, routes = {}, {}
    # tier TARGETS are seat-owned names: resolution bakes them, so re-resolving a baked
    # def must accept them (idempotence; fb 034849a23af94418).
    known = set(seat["aliases"]) | ({seat["default"]} - {None}) | set(tiers.values())
    committed = committed or {}
    requests = []
    for n in nodes:
        if kind(n).spawns is not True:   # non-agent (gate/echo/join): no model route
            continue
        c = committed.get(n.get("id")) or {}
        frozen = bool(c) and n.get("id") in keep
        if not frozen:
            # #25: an alive-proof is ONLY ever the door's. A re-driven node's proof
            # from a previous submit (or an author-supplied one — the validator set
            # carries the key so the RUNNER can load a committed graph) drops here;
            # this submit's ping re-proves it or the node simply runs un-held.
            # Frozen (replay-skip) nodes restore the committed proof via _ROUTE_KEYS.
            n.pop("route_verified", None)
            # #116: the same law for the substitution stamp — an author value is
            # dropped (the runner's closed set carries the key so the committed
            # graph loads); only this submit's dead-pin + declared-substrate bake
            # is trusted. A frozen (replay-skip) node restores its committed stamp
            # verbatim below via _ROUTE_KEYS; a NON-frozen node whose route keys
            # (model/provider/tier) are unchanged from a committed def that carried
            # the stamp restores it verbatim too (the F2 un-bake law: an amend that
            # didn't move the route must not launder away the engine's disclosure
            # stamp), while any route change — or an author stamp with no matching
            # commit — drops it and lets this submit's ping+config re-prove.
            c_st = c.get("substrate_substituted") if c else None
            if n.get("id") not in keep:
                same_route = bool(c_st) and all(n.get(k) == c.get(k) for k in _ROUTE_MATCH_KEYS)
                if same_route:
                    n["substrate_substituted"] = c_st
                else:
                    n.pop("substrate_substituted", None)
        if frozen:
            for k in _ROUTE_KEYS:
                if c.get(k) is None:
                    n.pop(k, None)
                else:
                    n[k] = c[k]
        elif (c and c.get("tier") in tiers
              and all(n.get(k) == c.get(k) for k in _ROUTE_MATCH_KEYS)):
            n.pop("provider", None)
            n.pop("tier", None)
            n["model"] = c["tier"]
        requested_model = n.get("model")
        provider = n.get("provider")
        m = requested_model
        tier = n.get("tier") if frozen else None
        display = "(seat default)"
        if not m or frozen:
            pass
        elif m in tiers:
            tier = m
            n["model"] = m = tiers[m]
            n["tier"] = tier
        elif "/" in m or m in known:
            pass
        elif provider and _provider_claim_ok(provider):
            # w2-14: an OPAQUE literal model id under a provider the seat actually
            # ROUTES stays admissible — preflight proves resolution, not liveness.
            # The old arm accepted ANY present provider string as proof of a model
            # it never checked: {model:'gpt-7-turbo-x', provider:'anything'} was
            # admitted where the same model alone was refused. A claim with no
            # surface to be unknown against still passes (#25 fail-open).
            pass
        else:
            near = _did_you_mean(m, sorted(set(tiers) | known))
            hint = f" — did you mean {near}?" if near else ""
            # w2-20: name the stage the lookup exhausted. A guarded-import
            # failure is an INSTALL DEFECT and must never read as "no such
            # alias" — the operator would chase a typo that does not exist.
            _stage = _common.alias_resolution(requested_model, seat, tiers, known)[2]
            _why = {"core-unavailable":
                    " (the installed core alias table is UNREADABLE — an install "
                    "defect, not a missing alias)",
                    "miss": " (the core alias table was read and has no such entry)"
                    }.get(_stage, "")
            msg = (f"unknown model {m!r}{hint} — not a tier, alias, or "
                   f"provider/model id{_why}; tiers: {sorted(tiers)}; "
                   f"aliases: {sorted(known)}")
            if rows is not None:
                rows.append({"node": n.get("id"), "field": "model", "msg": msg})
            return (f"node {n['id']!r}: {msg}", None, None)
        # provider INHERITED from the model's alias when the node sets model but not
        # provider: a 'provider/model'-prefixed seat alias, a tier target, or a core
        # model_aliases entry carries its own route (the 19 "model X not supported when
        # using Codex" provider_400s were nodes that left provider unset). [N]-tier: the
        # author never writes the provider the alias already names. The model string
        # itself stays verbatim (house contract: aliases are preserved); only the
        # provider is baked so the runner's --provider matches the alias's own route.
        ip = im = lit_provider = None
        if m and not provider and not frozen and (tier or m in known):
            ip, im = _alias_provider_pair(requested_model, seat, tiers, known)
            if ip:
                n["provider"] = ip
        # est-sy342.3: an alias/tier target's provider beats an INHERITED one.
        # defaults.provider bakes into the def BEFORE resolution, so the bake
        # above (`not provider`) and the est-55z04 expansion (`not tier`) both
        # went quiet on a graph that carried a provider — a foreign-provider
        # chain (topTier -> midAlias -> example-provider/example-model-1) was sent verbatim
        # to the inherited endpoint and an any-name endpoint pinged 'alive'.
        # The chain is the seat's own routing word, so it wins over the
        # INHERITED pin: bake it and note the override on the route entry. An
        # AUTHOR-node pin keeps est-55z04 law: a matching pin expands, a
        # foreign one is left alone (no guessing).
        tp = tm = override_from = None
        if provider and m and not frozen and (tier or m in seat["aliases"]):
            tp, tm = _alias_target_chain(requested_model, seat, tiers, known)
            if tp and tp != provider:
                if default_provider and provider == default_provider:
                    override_from = provider
                    provider = n["provider"] = tp
                else:
                    tp = tm = None
        if (m and not provider and not frozen and not ip and not tier
                and "/" in m and m not in seat["aliases"]):
            # est-2ek.1.46: a literal 'provider/model' with no node.provider used to reach the
            # child as a bare `-m provider/model` (seat default route + prefixed id -> HTTP 400)
            # while the alias for the same model worked. Bake the provider the same way aliases
            # do, but ONLY for a provider the seat itself routes through: an aggregator's
            # 'vendor/model' namespace is not a provider claim. `requested` below keeps the
            # author's literal (provider None).
            lp, _, lm = m.partition("/")
            if lp.strip() and lm.strip() and lp in _seat_provider_ids(tiers, seat):
                ip = lit_provider = n["provider"] = lp
                n["model"] = m = lm
        eff_provider = provider or ip
        if m and provider:
            prefix, sep, remainder = m.partition("/")
            if sep and prefix == provider and remainder:
                n["model"] = m = remainder
        if m:
            # display: author-explicit provider names the route (base semantics);
            # an inherited provider shows in `routes` only.
            display = f"{provider or lit_provider}/{m}" if (provider or lit_provider) else str(m)
            if tier:
                display += f"  ({tier})"
        table[n["id"]] = display
        # the alias/tier TARGET's model when the name is an alias (the CLI resolves it;
        # the route table — pinged AND reported — speaks the real model id, est-2ek.1.318),
        # else the baked literal. The node def keeps the alias verbatim.
        route_model = im if (tier or m in known) and im else m
        # est-55z04 + est-sy342.3: a def that carries a provider pings and REPORTS
        # the alias/tier chain-end id — never the bare alias the endpoint cannot
        # resolve. A matching pin expands; an inherited pin was overridden to the
        # chain's provider above and expands through its new pin; an author-pin
        # foreign to the chain end stays verbatim (no guessing). The chain-end
        # walk replaces est-55z04's one-hop alias lookup and its `not tier` gate:
        # a tier target that is itself an alias (topTier -> midAlias ->
        # example-provider/example-model-1) has the SAME phantom as a pinned alias.
        if provider and m and not frozen:
            if tm and (tp == provider or tp is None):
                route_model = tm
        routes[n["id"]] = ent = {
            # requested = what the AUTHOR wrote (an inherited provider is not a
            # request; an override that replaced one still reports the byte the
            # def carried); resolved = the effective route (alias target, else
            # node def after resolution).
            "requested": {"provider": override_from or provider or None,
                          "model": requested_model or None},            "resolved": {"provider": n.get("provider") or None, "model": route_model or None},
        }
        if override_from:
            # est-sy342.3: the override is LOUD where the route already speaks —
            # the door's routes entry, the run payload, the dashboard.
            ent["provider_override"] = {"from": override_from, "to": provider,
                                        "named_by": tier or requested_model}
        # The preview reports launcher configuration, not a pin or a live
        # provider verdict. A named profile has its own route, not this one.
        if configured_default and not requested_model and not provider and not n.get("profile"):
            ent["configured_default"] = configured_default
        # route for the PER-ROUTE reasoning check (same target id as the route table).
        requests.append((n["id"], requested_model, provider, n,
                         eff_provider, route_model))
    pf_err = model_preflight(requests, seat)
    if pf_err:
        return pf_err, None, None
    return None, table, routes

# ---------- FEEDBACK #152be7f7: preflight LIVENESS ping (warn-and-surface) ----------
# model_preflight proves RESOLUTION, not liveness; a live-but-quota-dead seat used to
# first fail hours later at the first child spawn (transport_exhausted after the retry
# ladder), and the server's Retry-After never survived to the door. This ping fires at
# run/amend submit and ANNOTATES the existing routes entries only — it NEVER blocks the
# launch. Every failure path (timeout, core not importable, transient 5xx, parse
# failure, fallback-ladder surprise) maps to liveness='unknown' and the run launches.
# No new door schema keys: the annotation rides the existing routes dict; the dead
# copy rides the existing hint.
_PING_TASK = "wf-preflight-ping"
PING_TIMEOUT_S = 10.0
_PING_DEAD_STATUSES = (401, 403, 404, 429)
_PING_NOTE_MAX = 160
_PING_KEYISH = re.compile(r"(sk-[A-Za-z0-9_\-]{8,}|Bearer\s+\S+|api[_-]?key\s*[=:]\s*\S+)", re.I)

def _import_call_llm():
    """Call-time lazy core import (rule 7: stdlib at import time; host imports lazy and
    guarded). Raises on non-core hosts — the caller maps that to liveness='unknown'."""
    from agent.auxiliary_client import call_llm
    return call_llm

def _ping_status(exc):
    """Best-effort HTTP status of a ping failure: the SDK attribute first, then the
    openai escape-line format (str(exc) = 'Error code: NNN - {body}'). None otherwise."""
    st = getattr(exc, "status_code", None)
    if isinstance(st, int) and 100 <= st <= 599:
        return st
    m = re.search(r"Error code:\s*(\d{3})", str(exc))
    return int(m.group(1)) if m else None

def _ping_retry_after(exc):
    """Server Retry-After, best-effort via core's parser. None when no header — NEVER
    fabricated."""
    try:
        from agent.retry_utils import parse_retry_after_seconds
    except Exception:
        return None
    try:
        return parse_retry_after_seconds(getattr(getattr(exc, "response", None), "headers", None))
    except Exception:
        return None

def _ping_note(exc, status):
    """Short, credential-scrubbed note for the annotation: type + status + head of str.
    Never raises (the fail-open contract of the whole ping): a hostile __str__ is
    still just an unknown, never a crash at submit."""
    try:
        head = " ".join(str(exc or "").split())[:_PING_NOTE_MAX]
    except Exception:
        return f"{type(exc).__name__}: (unprintable error)"
    head = _PING_KEYISH.sub("[redacted]", head)
    return (f"HTTP {status}: {head}" if status else f"{type(exc).__name__}: {head}").strip()

def _route_label(v):
    """The ONE recorded-route label parser: core's 'main-agent(openai)' /
    'fallback_chain[0](x)' shape reduces to the bare id; anything else passes
    through lowercased."""
    v = str(v or "").strip().lower()
    m = re.search(r"\(([^()]+)\)\s*$", v)
    return m.group(1) if m else v

def _same_ping_route(ri, provider, model):
    """True when the route core RECORDED for the ping is the pinned route itself.
    call_llm's recovery ladder may answer from another lane (capacity errors bypass the
    explicit-provider gate); a ping whose recorded route is not the pinned one proves
    nothing about the pinned one — the caller degrades to 'unknown', never 'alive'/'dead'.
    The MODEL half also admits the ONE route-identity contract (wfcommon.route_ids_equal,
    est-2ek.1.699); a provider mismatch is never same-route."""
    rp, rm = _route_label((ri or {}).get("provider")), _route_label((ri or {}).get("model"))
    lp, lm = str(provider).strip().lower(), str(model).strip().lower()
    return bool(rp) and rp == lp and (rm == lm or rm == lm.rsplit("/", 1)[-1]
                                      or _common.route_ids_equal((ri or {}).get("model"), lm, lp))

def _provider_listing(provider):
    """The model ids the provider's catalog SERVES — core's picker primitive
    (disk-cached, live-probed on miss, never raises here): a list when the provider
    exposes a catalog, None when it does not or core cannot answer (est-sy342.3:
    this is what separates a SERVED model from an echoed name)."""
    try:
        from hermes_cli.models import cached_provider_model_ids
        ids = [str(x).strip() for x in (cached_provider_model_ids(provider) or [])
               if str(x).strip()]
    except Exception:
        return None
    return ids or None

def _served_admits(catalog, provider, model):
    """True/False when the catalog speaks and answers; None when there is no catalog to
    compare. Identity folds through the SAME _same_ping_route law, so a qualified catalog
    entry matches a bare request and vice versa."""
    if not catalog:
        return None
    return any(_same_ping_route({"provider": provider, "model": mid}, provider, model)
               for mid in catalog)

def _alive_after_echo(provider, model, catalog):
    """est-sy342.3 ping law: an echo match alone never yields 'alive'. route_info
    records the SELECTED route, and a name-ignoring endpoint (sglang answers any model
    string) always echoes what it was asked — so the echo proves nothing unless the
    provider's own catalog admits the model. Echo + admitted -> alive; echo + omitted,
    or no catalog to compare -> 'unknown' with the reason (warn-and-surface #152be7f7:
    never 'dead', never a block)."""
    adm = _served_admits(catalog, provider, model)
    if adm is True:
        return {"liveness": "alive"}
    if adm is False:
        return {"liveness": "unknown", "not_listed": True,
                "note": f"ping answered, but {provider}'s model catalog does not list "
                        f"{str(model)[:60]!r} — echo-only match, not counted as alive"}
    return {"liveness": "unknown",
            "note": f"{provider} exposes no model catalog to compare — an echo-only "
                    "match cannot be told from a name-ignoring endpoint, not counted as alive"}

_PING_SUBPROCESS = '''import json, sys
try:
    from agent.auxiliary_client import call_llm
    ri = {}
    try:
        call_llm(task="wf-preflight-ping", provider=sys.argv[1], model=sys.argv[2],
                 messages=[{"role": "user", "content": "ping"}], max_tokens=1,
                 timeout=float(sys.argv[3]), route_info=ri)
        verdict = {"route": ri, "ok": True}
        try:  # est-sy342.3: the echo alone cannot be trusted — bring the catalog too.
            from hermes_cli.models import cached_provider_model_ids
            verdict["catalog"] = [str(x).strip()
                                  for x in (cached_provider_model_ids(sys.argv[1]) or [])
                                  if str(x).strip()]
        except Exception:
            pass
    except Exception as e:
        import re
        status = getattr(e, "status_code", None)
        if not isinstance(status, int):
            m = re.search(r"Error code:\\s*(\\d{3})", str(e))
            status = int(m.group(1)) if m else None
        verdict = {"route": ri, "ok": False, "status": status,
                   "note": str(e)[:160], "kind": type(e).__name__}
    print(json.dumps(verdict))
except Exception:
    print(json.dumps({"unavailable": True}))
'''

def _liveness_from_verdict(verdict, provider, model):
    """The ONE verdict->annotation mapping (the #25 same-route law), shared by the
    subprocess and direct ping paths: alive ONLY when core answered on the pinned
    route, dead ONLY for a dead status ON that route, everything else 'unknown'
    (fail-open, the launch rides). `verdict` carries caller-preformatted fields —
    `ok`, `route` (dict), `status`, `note` (credential-redacted, dead statuses
    prefixed), `retry_after_s` (rides the dead annotation; None when unreadable).
    NEVER raises."""
    ri = verdict.get("route") or {}
    same = _same_ping_route(ri, provider, model)
    if verdict.get("ok"):
        if same:
            return _alive_after_echo(provider, model, verdict.get("catalog"))
        return {"liveness": "unknown", "wrong_route": True,
                "note": "ping answered by a different route (fallback ladder) — not counted as alive"}
    if verdict.get("status") in _PING_DEAD_STATUSES:
        if same:
            return {"liveness": "dead", "retry_after_s": verdict.get("retry_after_s"),
                    "note": verdict.get("note")}
        return {"liveness": "unknown",
                "note": f"dead-status on an unattributed route {ri.get('provider')!r} — not counted"}
    return {"liveness": "unknown", "note": verdict.get("note")}

def _ping_subprocess(provider, model):
    """Core-less cron door: use the operator's child launcher's venv Python.
    Missing binary, unrecognised wrapper, failed import, or timeout = unknown.
    Never run an author-supplied executable; hermes_bin is operator-controlled.
    """
    unknown = {"liveness": "unknown", "note":
               "core auxiliary client not importable (ModuleNotFoundError) — ping skipped"}
    try:
        launcher = Path(shutil.which(_hermes_bin()) or _hermes_bin())
        candidates = [launcher.parent / "python", launcher.parent / "python3"]
        # A shell shim may exec the actual venv launcher; follow only absolute
        # hermes paths in that operator-controlled shim, never arbitrary shell.
        if launcher.is_file() and launcher.stat().st_size < 16384:
            for path in re.findall(r"/[A-Za-z0-9_./+~-]+/hermes\b", launcher.read_text(errors="replace")):
                candidates.extend((Path(path).parent / "python", Path(path).parent / "python3"))
        python = next((p for p in candidates if p.is_file() and os.access(p, os.X_OK)), None)
        if python is None:
            return unknown
        env = os.environ.copy()
        # A venv alone may not have the source checkout on sys.path. The core
        # launcher sets PYTHONPATH to its repo root; mirror that for this -c call.
        repo = python.parent.parent.parent
        env["PYTHONPATH"] = str(repo) + os.pathsep + env.get("PYTHONPATH", "")
        p = subprocess.run([str(python), "-c", _PING_SUBPROCESS, provider, model,
                            str(PING_TIMEOUT_S)], env=env, capture_output=True,
                           text=True, timeout=PING_TIMEOUT_S + 2)
        if p.returncode or not p.stdout.strip():
            return unknown
        verdict = json.loads(p.stdout.strip().splitlines()[-1])
        if not isinstance(verdict, dict) or verdict.get("unavailable"):
            return unknown
        ri = verdict.get("route")
        if not isinstance(ri, dict):
            return unknown
        status = verdict.get("status")
        note = _PING_KEYISH.sub("[redacted]", str(verdict.get("note") or "")[:_PING_NOTE_MAX])
        if status in _PING_DEAD_STATUSES:
            note = f"HTTP {status}: {note}"
        return _liveness_from_verdict({"ok": bool(verdict.get("ok")), "route": ri,
                                       "status": status, "note": note,
                                       "retry_after_s": None,
                                       "catalog": verdict.get("catalog")}, provider, model)
    except Exception:
        return unknown

def _call_ping(provider, model, ri):
    """The ONE call_llm block both probes fire: a single 'ping' user message,
    max_tokens=1, a PING_TIMEOUT_S wall, the route core chose recorded into ri.
    provider=None fires provider-LESS (the A5 recovery-probe law — core's own
    routing answers and the caller matches the RECORDED MODEL); an empty-string
    provider still passes explicitly (the same-route law must see the pin to
    prove it unattributable). Imports core through the guarded seam; raises
    whatever the import or the call raises — the caller owns the failure law."""
    call_llm = _import_call_llm()
    pin = {} if provider is None else {"provider": provider}
    call_llm(task=_PING_TASK, model=str(model),
             messages=[{"role": "user", "content": "ping"}],
             max_tokens=1, timeout=PING_TIMEOUT_S, route_info=ri, **pin)

def _ping_route_once(provider, model):
    """One auxiliary ping on the pinned (provider, model) route — explicit provider AND
    model, ONE call, no ladder of ours; core's own recovery is only trusted when the
    recorded route is the pinned one. NEVER raises: returns the annotation dict."""
    ri = {}
    try:
        _call_ping(provider, model, ri)
    except ModuleNotFoundError:
        return _ping_subprocess(provider, model)
    except ImportError as e:
        return {"liveness": "unknown",
                "note": f"core auxiliary client not importable ({type(e).__name__}) — ping skipped"}
    except Exception as exc:
        # The annotation itself must never raise (a hostile __str__ is still just an
        # unknown, never a crash at submit — fail-open is the whole contract).
        try:
            st = _ping_status(exc)
        except Exception:
            st = None
        return _liveness_from_verdict(
            {"ok": False, "route": ri, "status": st, "note": _ping_note(exc, st),
             "retry_after_s": _ping_retry_after(exc)}, provider, model)
    return _liveness_from_verdict({"ok": True, "route": ri,
                                   "catalog": _provider_listing(provider)}, provider, model)

def _ping_reachable(model):
    """Weak-law recovery probe for a PROVIDER-LESS quota entry (A5): the same-route
    ALIVE law can never fire without an explicit provider (_same_ping_route needs a
    recorded provider to match), so the docstring's recovery promise for a
    seat-default stamp was unreachable — it stayed refused until expiry no matter how
    healthy the model was. Recovery is weaker than attribution: an answered ping whose
    RECORDED MODEL is the stamped one (core's own routing, provider-agnostic label
    match) proves reachability and drops the cache entry. NEVER proves alive/dead
    (that law stays gated on an explicit provider) and never raises: an exception,
    an unimportable core, or a fallback-ladder answer (recorded model != stamped) is
    NOT a recovery — a wrong-route answer proves nothing, same law as #25."""
    ri = {}
    try:
        _call_ping(None, model, ri)
    except Exception:
        return False
    rm = _route_label(ri.get("model"))
    lm = str(model).strip().lower()
    return bool(rm) and (rm == lm or rm == lm.rsplit("/", 1)[-1]
                         or _common.route_ids_equal(ri.get("model"), lm, lm.partition("/")[0] if "/" in lm else None))

def _route_liveness_ping(routes):
    """FEEDBACK #152be7f7: warn-and-surface liveness, called ONCE at the _resolve_models
    tail of BOTH submit paths (act_run / act_amend), after model_preflight (which stays
    pure — the ping is I/O and therefore lives at the call site, not inside resolution).
    One ping per DISTINCT resolved (provider, model) pair; the outcome annotates every
    route entry sharing that pair IN PLACE (existing routes dict — no new door schema
    keys). A resolved route with no explicit provider+model cannot be pinned without
    letting core auto-route (the fallback surprise condition(1) forbids) — it honestly
    gets liveness='unknown', ping skipped. Returns dead-route hint fragments; the run
    LAUNCHES regardless of every outcome."""
    notes = []
    if not routes:
        return notes
    by_route = {}
    for nid in sorted(routes):
        ent = routes[nid] or {}
        res = ent.get("resolved") or {}
        p, m = res.get("provider"), res.get("model")
        if not p or not m:
            ent["liveness"] = "unknown"
            ent["note"] = "no explicit provider+model to pin (seat default) — ping skipped"
            continue
        by_route.setdefault((str(p), str(m)), []).append(nid)
    for (p, m), ids in by_route.items():
        ann = _ping_route_once(p, m)
        for nid in ids:
            routes[nid].update(ann)
        if ann.get("liveness") == "dead":
            ra = ann.get("retry_after_s")
            when = (f"retry after {int(ra)}s" if isinstance(ra, (int, float))
                    else "retry-after absent")
            notes.append(f"route {p}/{m}: dead ({when}) — repoint node(s) "
                         f"{', '.join(ids)} before dispatch")
    return notes

def _echo_key(value):
    """Canonical JSON of one route-entry value — the identity test for grouping, for
    "identical across this row's nodes", and the total order over a field's variants.
    est-sy342.20."""
    return json.dumps(value, sort_keys=True, ensure_ascii=False, default=str)


def _routes_echo(routes):
    """est-sy342.20: the GROUPED echo of resolved routes for run/validate replies.
    The per-node routes dict stays the working truth through the gates (ping, quota,
    enforcement mutate it in place); only the ECHO groups.

    One row per DISTINCT RESOLVED ROUTE — (provider, model, liveness): what the run
    actually obeys, and the unit ONE ping is billed under. Resolution rewrites an
    alias/tier into its target pair and drops a redundant `provider/` prefix, so N
    authored spellings can name one route; keying on the AUTHORED entry would echo
    one row per spelling and re-inflate exactly the table this row asks to shrink.

    A row states ONCE what is identical across every one of its nodes (`requested`,
    `provider_override`, a dead route's `retry_after_s` — that wait belongs to THAT
    route and never rides another row). A field whose nodes disagree, or that only
    some nodes carry, rides `<field>_variants`: `[{"value": v, "nodes": [ids]}]`, one
    element per distinct value — a value several nodes authored is stated once with
    their ids, and a node named by no element simply lacks the field. The repetition
    that dies is the repetition that was never information; no per-node fact is
    dropped.

    `note` is the ONE field deduplicated ACROSS rows: the first statement of a text
    carries it, every later row or variant that would repeat it carries `note_ref` =
    the anchoring node id of that statement (node ids are unique across the reply, so
    the anchor names the statement, and a text is never referenced before it is
    stated). Two un-pinnable route classes — a fully implicit node and a node naming
    the configured default model — share one explanation; printing the 190-char note
    twice is the same spam as printing it per node.

    Order is TOTAL (collapse-to-one law): rows by (resolved, liveness) canonical
    JSON, `nodes` and variant `nodes` in sorted node-id order, a field's variants in
    canonical-JSON order of the value. Lossless: the per-node entry is the row's inline
    fields, its `<field>_variants` spread over the named nodes, and any `note_ref`
    resolved through the statement it names. 17 nodes on one seat-default route echo
    1 row, not 17 near-identical 190-byte objects. The per-node shape stays untouched
    on `amend` (its reply is a separate surface)."""
    order = []              # group keys; rows are emitted in canonical order below
    ids_by_key = {}         # key -> every node id resolving to it, sorted
    resolved_by_key = {}    # key -> the ONE resolved route the key names
    liveness_by_key = {}    # key -> (liveness value, was the key present)
    fields_by_key = {}      # key -> {field: [(canonical json of value, value, node id)]}
    for nid in sorted(routes or {}):
        ent = routes[nid] or {}
        key = (_echo_key(ent.get("resolved")), str(ent.get("liveness")),
               "liveness" in ent)
        if key not in ids_by_key:
            order.append(key)
            ids_by_key[key] = []
            fields_by_key[key] = {}
            resolved_by_key[key] = ent.get("resolved")
            liveness_by_key[key] = (ent.get("liveness"), "liveness" in ent)
        ids_by_key[key].append(nid)
        for field, val in ent.items():   # EVERY node contributes, first included
            if field in ("resolved", "liveness"):
                continue
            fields_by_key[key].setdefault(field, []).append((_echo_key(val), val, nid))
    rows, stated_notes = [], {}          # note identity -> anchoring node id
    for key in sorted(order):
        ids = ids_by_key[key]
        row = {}
        if resolved_by_key[key] is not None:
            row["resolved"] = resolved_by_key[key]
        liveness, live = liveness_by_key[key]
        if live:
            row["liveness"] = liveness
        for field in sorted(fields_by_key[key]):
            vals = fields_by_key[key][field]
            by_value = {}                # value json -> [value, [node ids]]
            for vj, val, nid in vals:
                by_value.setdefault(vj, [val, []])[1].append(nid)
            if len(by_value) == 1 and len(vals) == len(ids):
                vj, value = next((vj, g[0]) for vj, g in by_value.items())
                if field == "note":
                    if vj in stated_notes:
                        row["note_ref"] = stated_notes[vj]
                        continue
                    stated_notes[vj] = ids[0]
                row[field] = value
                continue
            els = []
            for vj, value in sorted(by_value.items()):
                if field == "note":
                    if vj in stated_notes:
                        els.append({"note_ref": stated_notes[vj], "nodes": value[1]})
                        continue
                    stated_notes[vj] = value[1][0]
                els.append({"value": value[0], "nodes": value[1]})
            row[field + "_variants"] = els
        row["nodes"] = list(ids)
        rows.append(row)
    return rows

# agent-bytes lane (B): the display string _resolve_models writes for a node
# with no pin (`display = "(seat default)"` there). Kept as its own constant
# at the wire boundary ONLY — if that string ever changes, this collapse
# simply stops firing and the full per-node table rides (degrades to the
# old shape, never to a wrong one).
_SEAT_DEFAULT_MODEL_ROW = "(seat default)"


def _models_echo(table):
    """agent-bytes lane (B): collapse N identical seat-default rows to one.

    The run answers echo the resolved {node: model} table; on a graph where
    no node pins a model (the common case — unset rides the seat default)
    every row is the SAME "(seat default)" string, ~26 B/node of repetition
    (measured on 25edf80c: 1,040 B of a 2,116 B run answer at 40 nodes,
    10,400 B at 400 — the agent-cost recon). When EVERY row is the
    seat-default row, one summarising row says the whole table:
    {"*": "(seat default)"} — every node rides the seat default, which is
    all the table ever said. `*` can never collide with a real node id (node
    ids validate alnum-start [A-Za-z0-9_.-], wfcommon's validator), and the
    node MEMBERSHIP stays recoverable from the same answer's grouped `routes`
    echo, which names every node on its route row (the _routes_echo
    precedent, est-sy342.20). Any node that differs keeps the FULL per-node
    table verbatim — the differing row is the one an agent checks. The
    resolved table itself (enforcement, billing, the committed graph) is
    untouched: this is a wire-only collapse at the two RUN answer sites.
    The amend/diff surfaces are deliberately NOT folded here: est-sy342.51
    (#840) already scales the default preview with the amendment (touched
    nodes only) and `detail:"full"` is the no-compaction verb that echoes
    every node's row on purpose."""
    if table and all(v == _SEAT_DEFAULT_MODEL_ROW for v in table.values()):
        return {"*": _SEAT_DEFAULT_MODEL_ROW}
    return table


def _liveness_hint_suffix(notes):
    """Dead-route copy appended to the run/amend hint (agent-visible, warn-and-surface):
    states the verdict AND the resolution-not-liveness caveat verbatim-flavored."""
    if not notes:
        return ""
    return (" — preflight liveness: " + "; ".join(notes)
            + f". Note: {_PREFLIGHT_NOT_LIVENESS} the submit ping is auxiliary and never "
              "blocked this launch; repoint the dead routes before their nodes spawn.")

# ---------- #24/#25: fail-closed route gates at submit (field-report asks) ----------
# Effective `require_route` precedence: wfcommon.require_route_effective.

def _confidence_substitute(n, ent, reason_note):
    """#116: declared-fallback branch of the #25 gate (R6: same path, not a parallel
    gate). Called ONLY when the submit ping affirmatively proved the node's pinned
    route unusable (dead / fallback-ladder surprise) AND the node did not opt out.
    Consults the estate `confidence_substrate` (wfcommon.confidence_substrate:
    owner-settings key or top-level `workflows:` config; absent = no ladder, the
    #25 refusal rides byte-identically). A rung serves only when ITS OWN ping proves
    it alive (the owner's ladder ruling: first alive rung wins). On success the node
    def is re-routed IN PLACE and engine-stamped (original pin, served substrate,
    reason, config source) with the result-schema disclosure clause machine-injected;
    the routes entry updates to the served route so the alive branch bakes
    `route_verified` against what will actually bill. Returns the stamp dict or None
    (never raises the submit: an unusable config is simply no ladder)."""
    try:
        rungs, source = _common.confidence_substrate()
    except Exception:
        return None
    for rung in rungs:
        p, _, m = rung.partition("/")
        try:
            ann = _ping_route_once(p, m)
        except Exception:
            continue
        if ann.get("liveness") != "alive":
            continue                                   # next rung; the ladder decides
        original = f"{(ent.get('resolved') or {}).get('provider') or ''}/" \
                   f"{(ent.get('resolved') or {}).get('model') or n.get('model') or ''}"
        stamp = {"from": original, "to": rung, "reason": reason_note, "source": source or "declared"}
        n["provider"] = p
        n["model"] = m
        n["substrate_substituted"] = stamp
        _common.apply_substrate_disclosure(n, stamp)
        ent["resolved"] = {"provider": p, "model": m}
        ent["liveness"] = "alive"
        ent["substituted_from"] = original
        ent["note"] = f"#116 confidence_substrate: pinned route unavailable " \
                      f"({reason_note}); sanctioned substrate {rung} ping-alive serves " \
                      f"(source {stamp['source']})"
        return stamp
    return None

def _refusal_provenance(evidence, tiers=None, seat=None, as_of=None):
    """est-av3oj W3-S1 (a): a route-unavailable refusal states WHERE its evidence came
    from, WHEN that evidence was taken, and WHICH providers the seat configures, so the
    refusal is auditable without re-running the door (plan §6b's consumer law: the
    catalog answers, the receipt records). Additive copy — the #25/#24 remedy text it
    rides along with is unchanged — and read fresh at refusal time: the catalog re-reads
    the seat rather than trusting a cached answer. Never raises: a seat this door cannot
    read says so, which is itself the provenance.

    refix 3: `as_of` is the EVIDENCE's own moment. The quota refusal passes the cached
    stamp's retained observation time (`at`, rendered UTC); a legacy stamp without one
    says `unknown` rather than laundering the submit clock into an evidence time. The
    ping refusal — whose evidence IS this submit — leaves it unset and gets now."""
    ids = sorted(_seat_provider_ids(model_tiers() if tiers is None else tiers,
                                    _seat_model_cfg() if seat is None else seat))
    if as_of is None:
        try:
            as_of = datetime.now(timezone.utc).isoformat(timespec="seconds")
        except Exception:
            as_of = "unknown"
    catalog = ", ".join(ids) or "(none: no providers: keys, no provider-prefixed alias or tier target)"
    return f" [evidence {evidence}; as-of {as_of}; configured providers: {catalog}]"


def _quota_stamp_as_of(at):
    """The quota refusal's evidence time: the cached stamp's OWN observation time in UTC
    (the runner retains `at` at stamp time — wf.py _quota_note), so the operator sees how
    old the exhaustion evidence is. A legacy stamp without `at` (written before the field
    existed) is honest `unknown`, never the submit clock (AGENTS.md 4c rule 8)."""
    if isinstance(at, (int, float)) and not isinstance(at, bool):
        try:
            return datetime.fromtimestamp(at, timezone.utc).isoformat(timespec="seconds")
        except (OverflowError, OSError, ValueError):
            pass
    return "unknown (legacy quota stamp: no observation time recorded)"


def _route_enforcement(graph, routes, skip=(), models=None):
    """#25: a node that pins an explicit route and did NOT opt into the
    fallback ladder refuses to launch when the submit ping AFFIRMATIVELY proves the
    pinned route unusable — `dead`, or the fallback-ladder surprise (recorded route !=
    pinned route: the exact condition under which fb-fix-9c575645 silently billed the
    seat's fallback for 3 nodes). Infra-absence (core not importable, offline seats)
    stays unknown = warn-only: missing evidence never blocks (fail-open law). When the
    ping PROVED the route alive, the node def bakes `route_verified` = the verified
    "provider/model": the runner holds the committed served_model to it
    (route_unavailable). Returns the error string or None — the FIRST refusal fails
    the whole submit (a partial graph on a dead pinned route is a lie anyway).
    #116: the dead/surprise branch first consults the estate confidence_substrate
    (see _confidence_substitute); a substituted node re-enters the same alive/bake
    law against its served route; no config (or no alive rung) = this refusal, verbatim."""
    bad = []
    for n in graph["nodes"]:
        nid = n.get("id")
        if n.get("type") != "agent" or nid in skip or not n.get("model"):
            continue
        if not _common.require_route_effective(n, graph):
            continue
        ent = (routes or {}).get(nid) or {}
        res = ent.get("resolved") or {}
        p, m = res.get("provider"), res.get("model")
        if not p or not m:
            continue                                  # unpinnable: nothing to hold
        liv = ent.get("liveness")
        if liv == "dead" or (liv == "unknown" and ent.get("wrong_route")):
            _creason = (f"HTTP-dead: {ent.get('note') or 'ping failed'}" if liv == "dead"
                        else "fallback-ladder surprise")
            if _confidence_substitute(n, ent, _creason):
                if models is not None and nid in models:
                    models[nid] = f"{n['provider']}/{n['model']} (confidence_substrate)"
                liv = "alive"                         # re-enter the bake law below
        if liv == "dead":
            bad.append(f"node {nid!r} pins {p}/{m}: route DEAD at submit "
                       f"({ent.get('note') or 'ping failed'}) — repoint it, or opt into "
                       f"the fallback ladder explicitly with require_route: false ON THAT "
                       f"NODE (a `defaults` flip opts the whole graph in)")
        elif liv == "unknown" and ent.get("wrong_route"):
            bad.append(f"node {nid!r} pins {p}/{m}: the ping answered from the FALLBACK "
                       f"LADDER (different route) — launching would bill a model you did "
                       f"not pin. Repoint it, or accept fallback with require_route: "
                       f"false ON THAT NODE (a `defaults` flip opts the whole graph in)")
        elif liv == "alive":
            # #318: bake what the ping ACTUALLY proved — the resolved route (alias
            # TARGET id when the node pins an alias), not the bare alias name.
            # A re-substituted node (#116) reads its served rung from the same place.
            res_now = ent.get("resolved") or {}
            rp = res_now.get("provider") or n.get("provider") or p
            rm = res_now.get("model") or n.get("model") or m
            n["route_verified"] = f"{rp}/{rm}"
    # (a): the refusal names its evidence, when the evidence was taken, and what the
    # seat configures — once for the whole refusal, beside the per-node remedy copy.
    return (("route_unavailable at submit — " + "; ".join(bad)
             + _refusal_provenance("submit-time preflight ping")) if bad else None)

def _quota_refusal(graph, routes=None, cache_path=None, skip=()):
    """#24 (c): refuse a launch whose node pins a model the seat KNOWS is
    subscription-exhausted (the runner's fatal_quota cache). Advisory by design:
    one recovery ping first — a route that answers pongs is alive again and the
    cache entry drops. A test-seated cache (WF_QUOTA_CACHE override) pings nothing.
    `skip` = node ids that replay-skip and never spawn (A1: the amend call passes
    the frozen set — a DONE node pinning a quota-marked model must not refuse the
    whole amend when it will not re-run). Returns the error string or None."""
    pth = _common.quota_cache_path(cache_path)
    try:
        cache = json.loads(pth.read_text()) if pth.exists() else {}
    except Exception:
        return None
    if not isinstance(cache, dict) or not cache:
        return None
    offline = bool(os.environ.get("WF_QUOTA_CACHE"))
    for n in graph["nodes"]:
        if n.get("type") != "agent" or not n.get("model"):
            continue
        nid = n.get("id")
        if nid in skip:
            continue                                        # A1: replay-skip, never spawns
        ent = (routes or {}).get(nid) or {}
        res = ent.get("resolved") or {}
        names = {str(n.get("model")),
                 *( [str(res.get("model"))] if res.get("model") else [] )}
        req = (ent.get("requested") or {}).get("model")
        if req:
            names.add(str(req))
        # The AUTHOR's provider pin, never the resolve-baked one: routes.requested
        # carries the author's spelling (an inherited alias provider is not a
        # request); with no routes the node's own spelling is all there is.
        author_provider = ((ent.get("requested") or {}).get("provider")
                           if routes else n.get("provider"))
        prov = str(res.get("provider") or n.get("provider") or "")
        for key, hit in list(cache.items()):   # the recovery pop must not resize mid-iteration
            # The est-699 route-identity contract at the quota seam: a quota death
            # marks ONE subscription, not a name. A provider-BLANK (bare) stamp
            # cannot name an explicit-provider subscription and never refuses one;
            # a qualified key binds the node's route by IDENTITY, never by raw
            # spelling (spelling never evades). #291 F3's full-id stamps keep
            # binding — the identity comparison absorbs them.
            if not isinstance(hit, dict) or hit.get("resets_epoch", 0) <= time.time():
                continue
            if author_provider and "/" not in key:
                continue
            if not any(_common.route_ids_equal(key, c, prov) for c in names):
                continue
            if not offline:
                # A5 (deep review): the same-route law makes _ping_route_once('')
                # unable to EVER attribute a pong (recorded provider can never match
                # ''), so the promised recovery ping could never clear a
                # provider-less entry. Recovery is a WEAKER law than attribution:
                # an explicit-provider route recovers on liveness=alive; a
                # provider-less (seat-default) route recovers on a pong whose
                # RECORDED MODEL is the stamped one (_ping_reachable: reachability,
                # not alive-attribution; an exception, an unimportable core, or a
                # fallback-ladder answer never recovers).
                recovered = (_ping_route_once(prov, key).get("liveness") == "alive"
                             if prov else _ping_reachable(key))
                if recovered:
                    cache.pop(key, None)
                    try:
                        pth.write_text(json.dumps(cache))
                    except Exception:
                        pass
                    continue
            eta = datetime.fromtimestamp(hit["resets_epoch"], timezone.utc).isoformat(timespec="minutes")
            return (f"route_unavailable at submit — node {nid!r} pins {key!r}, marked "
                    f"quota-exhausted (resets {eta}Z, per the provider's own horizon). "
                    f"Amend the node to a live model, or the route recovers after the "
                    f"reset and the cache entry expires on its own."
                    # (a): the horizon alone is not provenance — say which cache answered
                    # and when, and what the seat configures beside it. refix 3: the
                    # "when" is the stamp's own observation time, not this submit's clock.
                    + _refusal_provenance(f"runner quota cache {pth}",
                                          as_of=_quota_stamp_as_of(hit.get("at"))))
    return None

def _preview_endpoint(value):
    # Custom path segments, URL userinfo and query/fragment text can contain
    # credentials. Echo only bare HTTP(S) endpoints and standard API paths.
    if not isinstance(value, str) or re.search(r"[\s\x00-\x20\x7f%?#@\\]", value):
        return None
    try:
        url = urlsplit(value)
        host, port = url.hostname, url.port
    except ValueError:
        return None
    if (url.scheme in {"http", "https"} and host and (port is None or port > 0)
            and re.fullmatch(r"(?:/(?:api|openai))?(?:/v[0-9]+)?/?", url.path)):
        return value
    return None


def _seat_model_cfg():
    """The seat's model declarations via core, with a stdlib-only fallback."""
    _sfm = _common.seat_forbidden_models()          # never raises; single read serves both paths
    try:
        from hermes_cli.config import load_config_readonly
        cfg = load_config_readonly()
        if cfg:
            mc = cfg.get("model") or {}
            al = {str(k): (v if isinstance(v, str) else (v or {}).get("model") or "") for k, v in (mc.get("aliases") or {}).items()}
            # Keep EMPTY targets in what we return: the FEEDBACK #43 preflight must see an
            # alias that declares itself but resolves to nothing. Resolution consumers
            # inline their known-name sets (aliases + default + tiers) at _resolve_models.
            out = {"default": str(mc["default"]) if mc.get("default") else None, "aliases": al,
                   "workflows_forbidden_models": _sfm}
            model, provider = mc.get("default"), mc.get("provider")
            if (isinstance(model, str) and model.strip() and isinstance(provider, str)
                    and provider.strip() and provider.strip().lower() != "auto"):
                out["configured_default"] = {
                    "model": model, "provider": provider, "base_url": _preview_endpoint(mc.get("base_url")),
                }
            return out
    except Exception:
        pass
    out = {"default": None, "aliases": {}, "workflows_forbidden_models": _sfm}
    try:
        home = _common.hermes_home()
        section = None; in_aliases = False
        for line in (home / "config.yaml").read_text().splitlines():
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            indent = len(line) - len(line.lstrip())
            key, _, val = line.strip().partition(":")
            if indent == 0:
                section, in_aliases = key, False
                continue
            if section != "model":
                continue
            if indent == 2:
                in_aliases = key == "aliases"
                if key == "default" and val.strip():
                    out["default"] = val.strip().strip("'\"")
            elif indent > 2 and in_aliases and val.strip():
                out["aliases"][key.strip()] = val.strip().strip("'\"")
    except Exception:
        pass
    return out

_CRED_CATALOG_UNAVAILABLE = (
    "core list_authenticated_providers unavailable (not importable, timed out, or the read raised)")
_CRED_CATALOG_TIMEOUT_S = 5.0
_CRED_CATALOG_SCOPE = contextvars.ContextVar("wf_cred_catalog_scope", default=None)
@contextlib.contextmanager
def _credential_catalog_launch():
    """One catalog read per launch: remember the first answer inside this scope.

    A launch reads the catalog more than once (admission pins, then the door
    refusal). The Hermes probe runs at most once per launch; a credential that
    appears between launches is visible to the next one.
    """
    if _CRED_CATALOG_SCOPE.get() is not None:
        yield
        return
    token = _CRED_CATALOG_SCOPE.set({})
    try:
        yield
    finally:
        _CRED_CATALOG_SCOPE.reset(token)


def _credential_launch_scope(fn):
    def wrapped(*args, **kwargs):
        with _credential_catalog_launch():
            return fn(*args, **kwargs)
    wrapped.__name__ = getattr(fn, "__name__", "wrapped")
    wrapped.__doc__ = fn.__doc__
    return wrapped


def _probe_hermes_provider_rows():
    """Ask Hermes for signed-in provider rows in a killable child process.

    Returns ``(rows, None)`` when Hermes answered with a list of rows, else
    ``(None, reason)``. The child owns every import, credential inspection and
    background catalog refresh that ``list_authenticated_providers`` starts. It
    exits as soon as it has written its names-only answer, and on timeout it is
    killed as a process group and reaped before this returns — so no Hermes
    work, credential-file open or HERMES_HOME write outlives the call.
    """
    try:
        fd, out_path = tempfile.mkstemp(prefix="wf-cred-catalog-", suffix=".json")
        os.close(fd)
    except OSError as exc:
        return None, f"error:{type(exc).__name__}"
    env = dict(os.environ)
    env["WF_CRED_CATALOG_SYS_PATH"] = json.dumps([p for p in sys.path if p])
    env["WF_CRED_CATALOG_OUT"] = out_path
    try:
        try:
            child_path = str(Path(__file__).resolve().parent / "cred_probe_child.py")
            child = subprocess.Popen(
                [sys.executable, child_path],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, env=env, start_new_session=True)
        except Exception as exc:
            return None, f"error:{type(exc).__name__}"
        try:
            child.wait(timeout=_CRED_CATALOG_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except Exception:
                try:
                    child.kill()
                except Exception:
                    pass
            try:
                child.wait(timeout=2.0)
            except Exception:
                pass
            return None, "timeout"
        try:
            with open(out_path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
        except Exception as exc:
            return None, f"error:{type(exc).__name__}"
        if not isinstance(data, dict):
            return None, "error:bad_answer"
        if data.get("ok") is not True:
            return None, f"error:{data.get('error') or 'child'}"
        rows = data.get("rows")
        if not isinstance(rows, list):
            return None, "error:bad_answer"
        return rows, None
    finally:
        try:
            os.unlink(out_path)
        except OSError:
            pass


def _credentialed_provider_catalog():
    """(provider_ids, aggregator_vendor_ids, provenance) — names from Hermes only.

    Core owns credential detection, so the door ASKS Hermes's own
    list_authenticated_providers call and keeps only provider names and each row's
    model-id shape (est-av3oj W3-S1 c′). The plugin itself never reads auth.json,
    the credential pool, OAuth state or any vendor CLI login (plugin-catalog rule 11).

    Lazy (imported in the probe child at call time, never at plugin import) and
    guarded: a stdlib-only host, a core that raises, a core that does not answer
    inside the time limit, or an answer that is not a list yields
    ``_CRED_CATALOG_UNAVAILABLE`` provenance and the caller keeps today's
    prefix-only law — unknown never refuses a launch (#25 fail-open), and is never
    read as "provider missing". The probe runs at most once per launch (see
    `_credential_catalog_launch`) and is bounded by `_CRED_CATALOG_TIMEOUT_S`; on
    timeout the child is killed and reaped, so nothing keeps running after the
    answer. Re-read per launch, never cached across launches: a credential that
    appears at 14:00 is visible to the 14:01 launch.

    A routing AGGREGATOR — a row whose whole catalog is `vendor/model` ids (openrouter
    class, and this estate's Portal row) — comes back in BOTH sets: its own slug is a
    credentialed provider id (the seat holds a credential for the aggregator, so
    `provider: openrouter` is a provider claim core can route — hold 7538913019 item 2b,
    a regression from origin/main), while its `vendor/…` prefixes come back in the second
    set alone, because an aggregator's vendor namespace is not a provider claim
    (est-2ek.1.46's exclusion). The door therefore PASSES an aggregator `vendor/model`
    literal (the `anthropic/…` class) and still refuses `provider: anthropic` on an
    aggregator-only vendor, while estate code keeps refusing to SPLIT either. Both halves
    are read from the rows — no provider name is pinned in this file.
    """
    scope = _CRED_CATALOG_SCOPE.get()
    if scope is not None and "answer" in scope:
        ids, vendors, prov = scope["answer"]
        return set(ids), set(vendors), dict(prov)
    as_of = datetime.now(timezone.utc).isoformat(timespec="seconds")
    rows, reason = _probe_hermes_provider_rows()
    if rows is None:
        answer = (set(), set(), {"source": _CRED_CATALOG_UNAVAILABLE,
                                 "as_of": as_of, "reason": reason})
    else:
        ids: set[str] = set()
        vendors: set[str] = set()
        for row in rows:
            if not isinstance(row, dict):
                continue
            slug = str(row.get("slug") or "").strip().lower()
            if not slug:
                continue
            raw_models = row.get("models")
            models = ([str(mid).strip().lower() for mid in raw_models
                       if str(mid).strip()]
                      if isinstance(raw_models, (list, tuple)) else [])
            compounds = [mid for mid in models if "/" in mid]
            ids.add(slug)                             # an authenticated row is a credential, any shape
            if models and len(compounds) == len(models):
                vendors |= {mid.partition("/")[0] for mid in compounds}   # routing aggregator
        answer = (ids, vendors,
                  {"source": "core list_authenticated_providers", "as_of": as_of})
    if scope is not None:
        scope["answer"] = answer
    ids, vendors, prov = answer
    return set(ids), set(vendors), dict(prov)


def _configured_provider_ids():
    """The seat's own `providers:` table keys, lowercase-free (hermes_cli read, empty on
    a stdlib-only host or a seat with no table). est-av3oj W3-S1 (e) uses it alone: an
    explicit `provider:` pin is a claim about what the seat DECLARED it serves, so that
    half of the door refusal needs a table to be unknown against — a seat that names
    providers only inside alias targets has declared no provider surface of its own."""
    try:
        from hermes_cli.config import load_config_readonly
        return {str(k) for k in ((load_config_readonly() or {}).get("providers") or {})}
    except Exception:
        return set()

def _seat_provider_ids(tiers=None, seat=None, credentialed=None):
    """Provider ids the SEAT itself routes through: the 'provider/' prefix of every seat
    alias and tier target, plus the configured `providers:` keys when hermes_cli is
    importable (stdlib-only hosts fall back to the alias/tier prefixes). Deliberately not
    the core's whole provider catalogue: an aggregator route's 'vendor/model' namespace
    must not be mistaken for a provider claim (est-2ek.1.46). `seat` rides the caller's
    hoisted _seat_model_cfg() read (w2-012) instead of re-reading the config here; the
    providers: keys stay a fresh hermes_cli read (it owns that half).

    est-av3oj W3-S1 (c′): `credentialed` = the (provider ids, aggregator vendor ids) pair
    from _credentialed_provider_catalog() unions the credential half in, so one function
    answers both catalog questions. Left None (every existing caller, including the
    est-2ek.1.46 split site) the answer is exactly the seat-scoped set it always was — the
    credential half is for the door's REFUSAL, never for a truncated split.
    """
    out = set()
    aliases = (seat if seat is not None else _seat_model_cfg())["aliases"]
    for target in [*aliases.values(), *(tiers or {}).values()]:
        p, sep, rest = str(target).partition("/")
        if sep and p.strip() and rest.strip():
            out.add(p.strip())
    out |= _configured_provider_ids()
    if credentialed:
        out |= {str(x) for x in (credentialed[0] or set())} | {str(x) for x in (credentialed[1] or set())}
    return out

def _provider_unrouted_claims(graph, routes=None, *, pins_only=False):
    """est-av3oj W3-S1 (c′) + the still-real door half of (e): the ONE provider-claim
    evaluator. A node that names a provider this seat cannot route is refused at the
    submit door — before the ping, the run dir and the first Popen — instead of passing
    through unsplit and dying in the child on core's Unknown-provider banner (the
    HTTP-400 class est-2ek.1.46 records, and the typo class plan v8 §6 S1 (e) asks typed
    for).

    Two claim forms are checked, because an author writes both, and they are measured
    against DIFFERENT sets: the `provider/` prefix of a literal the door did NOT split
    (a seat-routed prefix splits and is the seat's own word, never a claim under review
    here) is a claim about a NAME the seat could route, so it passes on credentialed ∪
    configured ∪ the vendor namespaces inside a routing aggregator's own ids; an
    explicit `provider:` field claims a PROVIDER, so it is measured against the
    provider ids alone — credentialed ∪ configured ∪ seat-prefixed — never the vendor
    namespaces (refix 2, hold finding 2: an aggregator-only vendor like `anthropic`
    under an OpenRouter credential must not pass as a pin and get pinged). Net effect:
    the `astra/…`, `litellm/…` and `opnaic-codex/…` classes and a vendor-namespace pin
    refuse, while an aggregator `anthropic/…` literal passes whole and UNsplit (the
    pinned est-2ek.1.46 exclusion, read from data rather than from a list of provider
    names this repo would have to keep current).

    `pins_only` is the PRE-RESOLUTION shape (w2-14 route intent / `validate`): the
    explicit pin is decidable off author bytes, the `provider/` prefix is not — the
    resolver has not split (or refused to split) the literal yet, so the prefix half
    stays the launch gate's. Both shapes must agree on the pin, or `validate` and `run`
    answer differently about the same claim.

    Fail-open law (#25): each claim class is measured against the surface that defines it,
    and a class with no surface to be unknown against stays today's prefix-only rule. The
    compound prefix needs a seat that names providers at all (a `providers:` key or a
    provider-prefixed alias/tier target); the explicit `provider:` pin needs the seat's OWN
    `providers:` table, because that pin contradicts a declaration rather than a hint — a
    seat that names providers only inside alias targets, or only through a credential, has
    declared no pin surface. Both need the credential read to answer: a host where core
    cannot be asked, or a seat with no provider surface, keeps today's rule and launches —
    the same "missing evidence never blocks" the liveness gate runs on, and the clause that
    keeps a stdlib-only door host unchanged.

    Returns None when nothing is refused, else {"bad": [claims], "providers": str,
    "vendors": str, "prov": provenance} for `_provider_unrouted_text` to render.
    """
    tiers, seat = model_tiers(), _seat_model_cfg()
    configured = _seat_provider_ids(tiers, seat)
    if not configured:
        return None                                   # no provider surface: today's rule
    declared = _configured_provider_ids()             # the (e) half's own surface
    cred, vendors, prov = _credentialed_provider_catalog()
    if prov.get("source") == _CRED_CATALOG_UNAVAILABLE:
        return None                                   # core cannot answer: today's rule
    accept = _seat_provider_ids(tiers, seat, credentialed=(cred, vendors))
    lowered = {str(a).strip().lower() for a in accept}
    # refix 2 (hold finding 2): the two claim forms do NOT share one accepted set. An
    # explicit `provider:` pin claims a PROVIDER, so it is measured against credentialed
    # ∪ configured ∪ seat-prefixed ids — an aggregator's vendor namespace is not a
    # provider (est-2ek.1.46) and may not slip through as a pin. A `provider/` prefix on
    # a model literal is the weaker claim and still passes on the vendor half, so the
    # aggregator `anthropic/…` literal rides unsplit exactly as before.
    pin_accept = _seat_provider_ids(tiers, seat, credentialed=(cred, ()))
    pin_lowered = {str(a).strip().lower() for a in pin_accept}
    vendor_only = {str(v).strip().lower() for v in (vendors or set())} - pin_lowered
    bad = []
    _nodes = graph.get("nodes") if isinstance(graph, dict) else None
    for n in (_nodes if isinstance(_nodes, list) else []):
        if not isinstance(n, dict) or n.get("type") != "agent" or not n.get("model"):
            continue                                   # unpinnable: nothing to hold
        nid = n.get("id")
        pin = n.get("provider")
        if pin:
            if not declared:
                continue             # (e) needs the seat's own providers: table to contradict
            claim, form = str(pin), "provider pin"
            if claim.strip().lower() in pin_lowered:
                continue
        elif pins_only:
            continue                 # the `provider/` prefix needs the resolver's split
        else:
            ent = (routes or {}).get(nid) or {}
            written = (ent.get("requested") or {}).get("model") or n.get("model")
            pre, sep, rest = str(written).partition("/")
            if not sep or not pre.strip() or not rest.strip():
                continue                               # bare slug: rides the seat default
            claim, form = pre.strip(), "model prefix"
            if claim.strip().lower() in lowered:
                continue
        bad.append(f"node {nid!r} claims provider {claim!r} via its {form} "
                   f"on model {str(n.get('model'))!r}")
    if not bad:
        return None
    # The remedy proposes replacement provider pins, so the provider list carries no
    # vendor namespaces; they are named separately as model-literal prefixes only.
    return {"bad": bad,
            "providers": ", ".join(sorted(pin_lowered, key=str.lower)),
            "vendors": ", ".join(sorted(vendor_only, key=str.lower)) or "(none)",
            "prov": prov}


def _provider_unrouted_text(claims):
    """The ONE prose for a `_provider_unrouted_claims` answer: the (c′)/(e) message plus
    the catalog on stderr (delta (e)). ONE renderer on purpose — the pre-resolution gate
    and the launch gate answer the same claim, and a second phrasing is exactly how the
    shipped `provider_unrouted at submit` contract and its evidence (provenance, as-of,
    configured catalog) went missing from the operator's view. A closed or hostile
    stderr cannot lose the refusal, which is in the returned text."""
    p_cat, v_cat, prov = claims["providers"], claims["vendors"], claims["prov"]
    try:
        print(f"provider_unrouted: this seat routes providers: {p_cat}; vendor namespaces "
              f"(model-literal prefixes, never provider pins): {v_cat} "
              f"(evidence {prov['source']}; as-of {prov['as_of']})", file=sys.stderr)
    except Exception:
        pass                                           # a closed stream never loses the refusal
    return ("provider_unrouted at submit — " + "; ".join(claims["bad"])
            + f" — neither credentialed nor configured on this seat (providers: {p_cat}; "
              f"vendor namespaces ride model literals but are never provider pins: {v_cat}; "
              f"evidence {prov['source']}; as-of {prov['as_of']}) — repoint the node to one "
              f"of those providers, or write a bare model id and let the seat default route "
              f"it: this door never substitutes a provider for a name it cannot route.")


def _provider_door_refusal(graph, routes=None):
    """The launch half of the provider door: `_provider_unrouted_claims` sees the
    resolved routes (so the `provider/` prefix claim is decidable), the text is the ONE
    renderer. Returns the error string or None."""
    claims = _provider_unrouted_claims(graph, routes)
    return _provider_unrouted_text(claims) if claims else None


# (w2-012 merge) _seat_aliases()/_seat_default() deleted: thin wrappers re-invoking a
# FULL config read per call; every resolution pass now hoists one
# seat = _seat_model_cfg() (the _model_policy_error shape) and reads seat["aliases"] /
# seat["default"] from it.
# (est-7m6wv horde) _seat_model_names() deleted: zero callers; the one consumer
# (_resolve_models) inlines the filtered set plus tier values on purpose.

# ---------- run-dir plumbing ----------

def runs_root():
    """ONE resolver (wfcommon.runs_root): `settings.runs_root` (owner, #42) > `WF_RUNS_ROOT`
    > `<hermes_home>/workflows`. Read at call time — no restart."""
    return _common.runs_root()

def _legacy_twin_roots(resolved, subdir=None):
    """ONE shared resolved-then-legacy root pair (F1 #14 law): the resolved root
    first, its launch-root twin second, collapsed to one when they are the same
    dir. Every site that probes resolved-then-legacy (library shelf, lane
    registry, run census) takes its roots from here — the pair shape is never
    re-typed per site, so the sites can never drift apart again."""
    roots = _common.runs_roots(resolved)
    tail = [roots[1] / subdir] if subdir else [roots[1]]
    return list(dict.fromkeys([roots[0]] + tail))

def _valid_run_id(run_id):
    """run_dir's strict id law as its own step: ids double as directory names —
    no silent normalization. The implementation is wfcommon.valid_run_id (the
    runner's CLI argv admission calls the SAME function, w2-17); this door keeps
    its own name so the read resolver below validates the same bytes here, so a
    read can never answer an id the write door refuses."""
    return _common.valid_run_id(run_id)

def run_dir(run_id):
    """Strict: no silent normalization — ids double as directory names.
    Profile-scoped door on a multiplex host: pre-fix runs sit under the launch root —
    find_run keeps those ids resumable (resolved root wins when both exist)."""
    return _common.find_run(_valid_run_id(run_id))

_SIBLING_RID_BAD = re.compile(r"^\.\.?$|[\\/]")   # traversal is off-limits on the scan too

def _find_run_sibling_scan(rid):
    """#58 (READ paths only): resolve a run dir across the sibling known roots before
    answering unknown. The consumer's env may resolve a different home than the
    dispatcher's (profile-scoped seat vs estate shared root), stranding a demonstrably
    live run outside resolved-root + legacy launch root (all find_run covers). Known
    roots, from each base home (resolved and launch): the estate root and every
    profile under it when the base sits under a `profiles/` parent; every seat under
    `<base>/profiles/` when the base IS the estate; the base itself. First directory
    holding a graph.json wins. Returns the dir or None. READ-ONLY convenience: write
    verbs (amend/release/steer/stop/save) keep the strict resolved-root law."""
    if not rid or _SIBLING_RID_BAD.search(rid):
        return None
    resolved = _common.runs_root()
    homes = []
    for base in (_common.hermes_home(), _common.launch_runs_root().parent):
        homes.append(base)
        if base.parent.name == "profiles":                  # a profile -> estate + seats
            homes.append(base.parent.parent)
            try:
                homes.extend(p for p in sorted(base.parent.iterdir()) if p.is_dir())
            except OSError:
                pass
        try:                                                # an estate -> its seats
            homes.extend(p for p in sorted((base / "profiles").iterdir()) if p.is_dir())
        except OSError:
            pass
    seen = set()
    for h in homes:
        if str(h) in seen:
            continue
        seen.add(str(h))
        d = h / "workflows" / rid
        if d == resolved / rid:                             # the strict path's own turf
            continue
        try:
            if (d / "graph.json").exists():
                return d
        except OSError:
            continue
    return None

# ---------- graph library (named, re-runnable graphs) ----------

def library_root():
    return runs_root() / "library"

def _library_roots():
    """Resolved library root first; the launch-root library second (F1 #14,
    via _legacy_twin_roots). On a shared host the launch root IS the estate's
    shared shelf — every default-seat save lands there and pre-profile-fix
    saves live there; both stay readable/replayable from a scoped seat. Saves
    from a profile-scoped seat go to its resolved root."""
    return _legacy_twin_roots(library_root(), "library")

LIB_OK = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,63}$")
_GENERAL_PREFIX = "general/"
# est-qeul: the tag grammar is ONE source (wfcommon). The door's TAG_* names
# were dead aliases of the shared module's values and are gone (exec W2);
# call sites use _common or _norm_tags below.
DESC_MAX = _common.DESC_MAX

def _norm_tags(tags):
    """#50/#70: delegates to wfcommon.norm_tags — see there for the law
    (1..TAGS_MAX flat or facet:value tokens, lowercase-trimmed, dups collapsed,
    fail-closed). Kept as the door's name so save/query call sites are unchanged."""
    return _common.norm_tags(tags)

def _lib_path(name):
    """WRITE resolver: always the resolved root (current best version lands there).
    #50: `general/<name>` addresses the curated public subset directory (#51)."""
    n = str(name or "").strip().lower()
    if n.startswith(_GENERAL_PREFIX):
        rest = n[len(_GENERAL_PREFIX):]
        if LIB_OK.match(rest):
            return library_root() / _GENERAL_PREFIX / f"{rest}.json"
    if not LIB_OK.match(n):
        raise ValueError(f"invalid library name {name!r} (lowercase alnum, [-_.], <=64)")
    return library_root() / f"{n}.json"

# est-2ek.1.599 (waves 26-31): deep-review committee LANES re-materialized their run
# graphs onto the SHARED shelf — the runner bakes HERMES_WF_RUN_DIR into every agent
# spawn (wf.py), so a process carrying it is a spawned child: it may only publish
# RUN-LOCAL copies (under its own run dir), never onto the shared library.
def _lane_shelf_guard(p):
    """Refuse a shared-shelf save from a spawned lane child (typed error_class
    lane_shelf_write); run-local saves and parent/owner saves pass untouched.

    r4 (recon #179 marker 5980069065): containment is judged on tgt_r — the
    realpath-resolved target — ONLY. The r3 raw-string branch let a run-dir-SHAPED
    path whose realpath escapes (pre-swapped <run>/library symlink) pass and land
    the graph on the SHARED shelf (saved=atk-sym-escape). Every path is compared
    under realpath (raw tgt kept for display only), plus tgt_r is compared against
    library_root(): any resolve into the shared shelf from a lane child refuses."""
    rd = str(os.environ.get("HERMES_WF_RUN_DIR") or "").strip()
    if not rd:
        return None
    tgt = os.path.abspath(str(p))          # raw — kept for display only
    tgt_r = tgt
    try:
        tgt_r = str(Path(tgt).resolve())
    except OSError:
        pass
    base_r = os.path.abspath(rd)
    try:
        base_r = str(Path(rd).resolve())
    except OSError:
        pass
    sep = os.sep
    def _inside(t, b):
        return t == b or t.startswith(b + sep)
    # CLAUSE A (r5, recon #179 marker 5980900759): the runner bakes
    # HERMES_WF_RUN_DIR as an absolute dir UNDER the runs root it stamps (wf.py
    # spawn env; WF_RUNS_ROOT is in its keep-set forward and wins in both
    # resolvers, else the launch root — wfcommon.launch_runs_root), and wf.py
    # mkdir's the run dir for real. S3 swapped <run> for a symlink to an ANCESTOR
    # (the runs root itself) with the stamped env UNTOUCHED: base_r then swallowed
    # the shared shelf, the r4 conditional veto (cand_lib inside base_r)
    # self-skipped, and <runs>/library/atk-s3.json LANDED (saved=atk-s3). An
    # honest stamp is: a REAL dir (no symlink), realpath inside the stamped root,
    # and — when it collapses onto the root itself — raw-identical to it (the
    # legal T2 pin stamps WF_RUNS_ROOT AT the run dir). Anything else is an
    # upward escape: the lane's own-shelf exemption dies and CLAUSE B judges
    # tgt_r against realpath(library_root()) unconditionally. Deleting CLAUSE A
    # turns tests/test_lane_shelf_guard_1599.py T5 RED (the escape re-claims its
    # own-shelf exemption and the S3 save lands); deleting CLAUSE B turns T5 RED
    # too (nothing vetoes the shared-shelf landing).
    def _stamped_runs_root():
        # the runner's own stamp law, from the ONE accessor: WF_RUNS_ROOT wins,
        # else the launch root (w2-19: no second env parse here).
        return _common.launch_runs_root()
    raw_root = _stamped_runs_root()
    try:
        root_r = str(Path(str(raw_root)).resolve())
    except OSError:
        root_r = None           # fail closed: an unjudgeable root is an escape
    escape = (root_r is None or not _inside(base_r, root_r)
              or os.path.islink(rd)
              or (base_r == root_r
                  and os.path.abspath(rd) != os.path.abspath(str(raw_root))))
    # r3 raw-string refusals stay (fail-closed): a raw shape that does not even
    # claim the run dir is refused outright, before realpath can rescue it.
    raw_claims_run = (tgt == base_r or tgt_r == base_r
                      or tgt.startswith(base_r + sep) or tgt_r.startswith(base_r + sep))
    # containment is judged on tgt_r ONLY; the run dir itself under realpath.
    inside_run = _inside(tgt_r, base_r)
    # CLAUSE B (r5, unconditional): tgt_r is judged against realpath(library_root())
    # REGARDLESS of where base_r sits. The only lane-legal shelf is the lane's OWN
    # lexical <run>/library (base_r + '/library') under an HONEST run dir: no
    # upward escape (clause A) and lib_r equal to it, so neither a swapped
    # <run>/library symlink nor an ancestor-swapped <run> (which makes the shared
    # shelf trivially equal the lexical own shelf) can pass. The r4 conditional
    # (`if not _inside(cand_lib, base_r)`) self-skipped for S3-shaped base_r — that
    # is the veto that must judge tgt_r unconditionally.
    try:
        lib_r = str(Path(str(library_root())).resolve())
    except OSError:
        lib_r = None          # fail closed: an unjudgeable shelf is a shared shelf
    onto_shared = lib_r is None or escape or lib_r != base_r + sep + "library"
    if raw_claims_run and inside_run \
            and not (onto_shared and _inside(tgt_r, lib_r if lib_r is not None else "")):
        return None
    rid = str(os.environ.get("HERMES_WF_RUN_ID") or rd).strip()
    return {"error": f"lane child of run '{rid}' may not save '{p.name}' onto the shared "
                     "shelf — lanes write run-local graph copies only "
                     "(est-2ek.1.599; shelf waves 26-31; r4 realpath-only containment)",
            "error_class": "lane_shelf_write"}

def _packaged_general_root():
    """#51: the PACKAGED curated starter set shipped WITH the plugin — the repo's
    library/general/ directory, which sits next to __init__.py in any install.
    Read-only at runtime (act_save always lands on library_root()); it is the
    FALLBACK the door resolves `general/<name>` to when every private root misses.
    Resolution order: runs_root library > legacy launch-root library > packaged."""
    return Path(__file__).resolve().parent / "library" / _GENERAL_PREFIX

def _lib_read(name, probed=None):
    """READ resolver mirroring find_run: resolved first, legacy only for an EXISTING
    graph absent from the resolved root, and — for `general/<name>` (#51) — the
    packaged starter set LAST. Returns the path whether or not it exists
    (callers keep their own None/not-exists handling on the primary shape).
    est-orcj9.65 round 3: when `probed` is a list, every candidate path this
    resolver STATS is appended in probe order — the library_not_found reply
    reports the roots the lookup actually consulted, so a private shadow that
    short-circuits the chain cannot be reported as "searched packaged"."""
    p = _lib_path(name)
    if probed is not None:
        probed.append(p)
    if not p.exists():
        n = str(name or "").strip().lower()
        if n.startswith(_GENERAL_PREFIX) and LIB_OK.match(n[len(_GENERAL_PREFIX):]):
            sub = n[len(_GENERAL_PREFIX):]
            # est-orcj9.592: the SAME launch-root rule the bare spelling below
            # applies (F1 #14) — the listing walks every private root, so a
            # qualified ask that skipped the twin was listed with a `run
            # from=general/<name>` command the lookup then refused. The twin
            # stat is os.path like the packaged stat below (closing the HOLD on
            # 2eef5b5): on Python <=3.13 pathlib re-raises EACCES, so a denied
            # launch-root `library/general/` must fail closed to the packaged
            # set — precedence for a readable twin is unchanged.
            for twin in _library_roots()[1:]:
                legacy = twin / _GENERAL_PREFIX / f"{sub}.json"
                if probed is not None:
                    probed.append(legacy)
                if os.path.exists(str(legacy)):
                    return legacy
            packaged = _packaged_general_root() / f"{sub}.json"
            if packaged != p:
                if probed is not None:
                    probed.append(packaged)
                # est-orcj9.592: os.path, not Path.exists() — on Python
                # <=3.13 pathlib RE-RAISES EACCES, so a packaged root the
                # process may not enter used to escape the door as a bare
                # PermissionError instead of the typed nudge (3.14 only
                # started suppressing it). os.path fails closed on any user.
                if os.path.exists(str(packaged)):
                    return packaged
        elif LIB_OK.match(n):
            for twin in _library_roots()[1:]:   # the launch-root twin only (F1 #14)
                legacy = twin / f"{n}.json"
                if probed is not None:
                    probed.append(legacy)
                if legacy.exists():
                    return legacy
    return p

def _lib_rel_name(p):
    """#50: the replayable name for a library path — `general/<stem>` inside the
    curated public subdir (private shelf OR the #51 packaged set), plain `<stem>`
    everywhere else (what `_lib_path` and `library` both answer to)."""
    if p.parent == library_root() / _GENERAL_PREFIX or p.parent == _packaged_general_root():
        return _GENERAL_PREFIX + p.stem
    return p.stem
def _library_reader():
    """The include resolver's library reader: a closure over _lib_read — the SAME
    resolver `from=<name>` uses (resolved root first, legacy launch root second).
    Returns the parsed graph dict, or None when the entry does not exist / does not
    parse (the resolver turns None into its named `unknown library entry` refusal)."""
    def read(name):
        try:
            p = _lib_read(name)
        except ValueError:
            return None          # invalid library name -> resolver's named refusal
        return jload(p) if p.exists() else None
    return read

def _include_error_from_valueerror(e):
    """A resolver ValueError rides the existing door error envelope (the
    _validation_error shape, __init__.py's errors[{node,field,msg,example}] + error
    head). The alias is extracted from the resolver's `include '<alias>': ...` wording so
    the row names `include:<alias>` as its node; a bare message still lands in one
    named row rather than an untyped crash."""
    msg = str(e)
    node = "include:"
    if msg.startswith("include '") and "':" in msg[9:]:
        node = "include:" + msg[9:msg.index("':")]
    return _refusal([{"node": node, "field": "include", "msg": msg}],
                    error=f"graph invalid: node {node}: {msg}")

def _unbound_include_refs(graph, provenance):
    """Fail-closed check for composite runs (live composite-run receipt, 2026-09-30): after include
    seeds and run_context binding, NO {run.KEY} may survive inside an included
    subtree. The check is alias-scoped — the subtree's refs come from shelved
    bytes the parent author never sees — while parent-authored nodes keep the
    plain-graph behavior (seed-less literal spawns are their documented
    leniency). Returns an error envelope naming alias, node, and key.

    PR#84 review F-3: the text surface is the SHARED _include_text_fields
    traversal (goal/context/question/profile/repo, fan-out goal + item goals, AND an
    echo node's string `output`), not a private field list here. The private
    list omitted echo output — the one surface the runner commits VERBATIM — so
    an included echo holding `verdict={run.MISSING}` survived a closed seeds
    map and landed as literal placeholder text in a DONE run, consumable
    downstream as a verdict. One traversal means run/amend/binding/scratch-notes
    can never drift apart again."""
    aliases = [f"{p['alias']}__" for p in provenance]
    for node in graph["nodes"]:
        nid = node.get("id", "")
        if not any(nid.startswith(a) for a in aliases):
            continue
        for text in (_common._include_texts(node)
                     + [_common._include_get(node, p)
                        for _l, p in _common._include_bead_close_fields(node)]):
            m = _RUN_REF.search(text)
            if m:
                return {"error": (
                    f"include seed contract unbound: node {nid!r} still references "
                    f"{{run.{m.group(1)}}} after include seeds and run_context binding — "
                    "supply it in the include `seeds` map or the run_context; "
                    "refused before any write or spawn")}
    return None


# #459 G3 (est-sy342.4): `rework:{to, max_iters?}` was LAUNCH-REFUSED while the
# engine loop was unwired (the est-vp148 spike, PR #461). The loop is now wired
# in the scheduler (wf.py `_rework_pass`); the door's remaining law for the key
# is the full validator in wfcommon.validate_graph_errors (solo agent carrier,
# solo ANCESTOR agent target, max_iters in [1, 8]) — no separate refusal here.


def _unbound_gate_argv_refs(graph):
    """est-2ek.1.792: a gate's wait.until_argv is exec'd as FIXED argv. run_context
    renders {run.KEY} in goal/context/question/profile/repo and fan-out goals only, so a
    {run.KEY} surviving in an argv element reaches the machine gate as a literal
    token (FileNotFoundError on '{run.python}', forever, no probe ever run). Refuse
    it before any write or spawn, naming node, argv index and key. Applies to
    parent-authored and included gates alike: an included gate's seeds were already
    rendered by expansion, so anything left here is unbound."""
    for node in graph.get("nodes") or []:
        if not isinstance(node, dict):
            continue
        wait = node.get("wait")
        argv = wait.get("until_argv") if isinstance(wait, dict) else None
        if isinstance(argv, list):
            for i, el in enumerate(argv):
                m = _RUN_REF.search(el) if isinstance(el, str) else None
                if m:
                    return {"error": (
                        f"run placeholder unbound: node {node.get('id')!r} wait.until_argv[{i}] "
                        f"still references {{run.{m.group(1)}}} — run_context renders goals, "
                        "contexts, questions and profile only, never command argv; write the "
                        "value into the argv element literally (or hand it to the probe through "
                        "a file); refused before any write or spawn")}
    return None


def _expand_includes_at_door(graph):
    """The single door choke point for composite graphs (design: expand BEFORE
    _validation_error, apply_graph_defaults and _bind_run_context — every graph verb,
    including validate, comes through _admission, which calls this first).
    Returns (graph_out, notes, provenance, bad_response):
      - a graph WITHOUT an `include` key passes through byte-identical with empty
        notes/provenance and no response (no-op: an amended already-expanded run
        amends the expanded form, which carries no include key);
      - a resolver ValueError -> (None, [], None, envelope) — caller returns it
        verbatim before any write/spawn;
      - success -> (expanded include-STRIPPED graph, notes[], provenance[], None).
    Provenance is computed from the AUTHOR form (strip-on-expand means the expanded
    graph honestly has nothing to report), and a provenance-pass failure is the
    same named-envelope refusal as an expansion failure. Expansion and provenance
    are TWO passes over the shelf — a memoized reader makes them one: every library
    name is read ONCE per call, so a shelf rewritten between the two passes can
    never stamp a source_digest that differs from the bytes actually expanded
    (digest and graph must come from ONE view of the library, or the provenance
    lie says so in every later audit)."""
    if not isinstance(graph, dict) or "include" not in graph:
        return graph, [], [], None
    _memo = {}
    base_reader = _library_reader()
    def reader(name):
        # dict-valued memo: the key's presence marks the read; None is a cached
        # absence (the resolver's unknown-entry refusal), not a cache miss.
        if name not in _memo:
            data = base_reader(name)
            # #50: a shelved file is bare graph or the {meta, graph} envelope —
            # unwrap to the graph here, the same normalizer `from=<name>` uses, so
            # the resolver's full standalone validation measures THE GRAPH, not
            # the envelope wrapper (PR#84 review F-2 made the shelf check strict
            # enough to refuse an envelope's unknown `meta`/`graph` keys).
            if isinstance(data, dict) and isinstance(data.get("graph"), dict) \
                    and not isinstance(data.get("nodes"), list):
                data = data["graph"]
            _memo[name] = data
        return _memo[name]
    try:
        expanded, notes = _common.expand_includes(graph, reader)
        provenance = _common.include_provenance(graph, reader)
    except ValueError as e:
        return None, [], None, _include_error_from_valueerror(e)
    return expanded, notes, provenance, None

# est-2ek.1.245 — stale-literal detector for library saves.
# A reusable graph replays its committed text verbatim on every `run from=<name>`.
# When that text hard-codes launch-varying values (ledger keys, branch names,
# per-lane scratch paths) AND the graph carries ZERO {run.KEY} binding points,
# the entry silently replays the launch that froze it — 1.0.13's run_context
# exists but nothing made authors add binding points. Warn-and-surface at the
# save (never block): the author hears "this will go stale" at the exact moment
# they shelve it, and can either add {run.KEY} bindings or accept the freeze.
_STALE_LITERAL_PATTERNS = (
    # (label, pattern) — mirrors dag_lint s11's operative-surface law:
    # provenance/meta cold bytes are exempt; operative goal/context text counts.
    ("ledger key", re.compile(r"\bfb[0-9a-f]{8,}\b")),
    ("estate id", re.compile(r"\best-[a-z0-9]{3,}(?:\.\d+)?\b")),
    ("branch name", re.compile(r"\b(?:fix|feat|chore|est2ek1|wofs|docs)/[A-Za-z0-9._/-]{3,}\b")),
    ("lane/scratch path", re.compile(r"/home/[\w.-]+/\.hermes(?:/[\w.~+-]+)+")),
    ("dated literal", re.compile(r"\b2026-\d{2}-\d{2}\b")),
)
_RUN_REF_RE = re.compile(r"\{run\.[A-Za-z_][A-Za-z0-9_]*\}")

def _operative_texts(obj, path=""):
    """Yield (path, text) for every string in the OPERATIVE subtree (goal,
    context, question, argv-style lists) — never provenance/meta/description."""
    if isinstance(obj, str):
        yield path, obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if k in ("provenance", "meta", "description", "source", "saved_at",
                     "source_digest", "owner", "name"):
                continue
            yield from _operative_texts(v, f"{path}.{k}" if path else str(k))
    elif isinstance(obj, (list, tuple)):
        for i, v in enumerate(obj):
            yield from _operative_texts(v, f"{path}[{i}]")

def _fanout_cell_warnings(graph):
    """est-fanout-cell (sys-96dcod): the encouragement channel. A fan-out node
    whose wave has NO declared consolidate partner is legal — but nothing
    streams to a consumer until the wave commits, and on a wait-all wave
    (quorum_mode:"all", or n<=2 with no policy) that means the straggler tail
    blocks everything downstream. est-sy342.173 item 1: the wait clause is
    CONDITIONAL — a racing wave (explicit `quorum`, or the 2.0 default race at
    n>=3) commits at its bar and never "waits for every item". One warning per
    uncalled fan-out, naming the fix; a celled graph stays byte-identical
    response-wise (no empty key). NON-FATAL by law, same shape as the
    stale-literal warning: authors hear it at the exact moment they shelve or
    validate the graph."""
    notes = []
    nodes = graph.get("nodes") or []
    partners = {n.get("consolidate", {}).get("from") for n in nodes
                if isinstance(n.get("consolidate"), dict)}
    for n in nodes:
        fo = n.get("fanout")
        if isinstance(fo, dict) and n.get("id") not in partners:
            nid = str(n.get("id"))
            notes.append(
                "fanout without a consolidate cell (" + nid + "): the wave "
                + _common.fanout_cell_wait_clause(fo) + "; pair it: an agent with "
                '"consolidate":{"from":"' + nid + '","batch":1} '
                "streams finished members while the straggler tail is still out")
    return notes

def _unlabeled_shelf_warnings(args, graph, lib_name):
    """l8i (instance-label-first law): a launch replayed FROM THE SHELF with
    neither lane_key nor description carries no instance datum — every title
    surface would fall all the way to the template name, the one word the
    owner demoted. The door WARNS, never blocks (the launch succeeded; the
    label was optional at launch): the warning names exactly the two missing
    data and the fix. Shelf-only — an inline graph is authored in-flight, and
    `start` always synthesizes both. [] otherwise (no empty key, #475 shape)."""
    if not lib_name:
        return []
    lane = args.get("lane_key")
    if isinstance(lane, str) and lane.strip():
        return []
    desc = graph.get("description")
    if isinstance(desc, str) and desc.strip():
        return []
    return ["unlabeled shelf launch (" + str(lib_name) + "): no lane_key and no "
            "description \u2014 the instance carries no label, so its title falls "
            "back to the template name; relaunch with lane_key=<label> (or shelve "
            "a description) to name the instance"]

def _stale_literal_warnings(graph):
    """[] when the graph binds or is literal-free; else one warning string per
    offending literal, each naming where it lives and the run_context fix."""
    if _RUN_REF_RE.search(json.dumps(graph.get("nodes") or [], ensure_ascii=False)):
        return []   # author uses binding points — replay-safe by design
    hits, seen = [], set()
    for path, text in _operative_texts({"nodes": graph.get("nodes") or []}):
        for label, pat in _STALE_LITERAL_PATTERNS:
            for lit in pat.findall(text):
                key = (label, lit)
                if key in seen:
                    continue
                seen.add(key)
                hits.append(
                    f"stale_literal ({label}): {lit!r} is hard-coded in {path} with no "
                    f"{{run.KEY}} binding — `run from=` will replay this launch's value; "
                    f"pass it via run_context and write it as {{run.KEY}} in the goal, "
                    f"or accept the freeze")
    return hits


def act_save(args):
    """Shelve a graph under a name: from an existing run (`run_id`) or an inline `graph`.
    Overwrites — a library entry is the CURRENT best version of that graph.
    #50: `description` (<=200) and `tags` (1-10 flat or #70 `facet:value` tokens) ride
    in the entry's `meta` envelope; a save carrying NEITHER keeps writing the pre-#50
    BARE bytes. #70: omitting a field carries the previous envelope's value
    forward.
    """
    graph, bad = _input_graph(args, run_id=True)
    if bad:
        return bad
    if graph is None and args.get("run_id"):
        graph = jload(run_dir(args["run_id"]) / "graph.json")
        # A composite run's graph.json is the EXPANDED, include-stripped truth —
        # shelving it would freeze one expansion of the shelf and break the
        # author-form contract (a shelved composite must re-expand at each run so
        # shelf fixes propagate). The author form lives in amends history at best,
        # not in a shape save can read back losslessly: refuse and redirect.
        _run_meta = jload(run_dir(args["run_id"]) / "run.json", {}) or {}
        if _run_meta.get("includes"):
            return {"error": f"run {args['run_id']} was a composite (include-expanded); "
                             "its graph.json is the expanded form and shelving it would "
                             "freeze the shelf. Save the AUTHOR graph instead: "
                             "save(graph=...) or save(graph_path=...) with the graph's "
                             "`include` annotation intact"}
    if graph is None:
        return {"error": "save needs graph, graph_path or run_id of an existing run"}
    # Composite graphs: a shelved composite keeps the AUTHOR form (include key on
    # disk) so the shelf tracks shelf updates — resolution stays at run time. The
    # resolver still runs ONCE here, purely to validate guards (unknown use,
    # cycles, collisions, standalone validity) before anything is written. A
    # graph without an include key passes the choke point through byte-identical.
    # Shelf law (hwsep-tnz w2-09): the SAME admission pipeline the launch verbs use,
    # with launch=False — a shelved template is admitted as a GRAPH (includes
    # expanded and guarded, structure/node grammar/knobs measured) but its routes
    # are NOT resolved against the saving seat, because a template must stay
    # launchable on a seat with different tiers. Node-level truth is the EXPANDED
    # graph (a composite author form's `alias__id` refs exist only post-expansion);
    # the WRITE below stays the AUTHOR form.
    _expanded, _ctx, bad = _admission(graph, args, launch=False)
    if bad:
        return bad
    try:
        p = _lib_path(args.get("name") or graph.get("name"))
    except ValueError as e:
        return {"error": str(e)}
    blocked = _lane_shelf_guard(p)   # est-2ek.1.599: lanes write run-local only
    if blocked:
        return blocked
    source = args.get("source")
    if source is not None and (not isinstance(source, str) or not source.strip() or len(source) > 512):
        return {"error": "source must be a non-empty string of at most 512 characters"}
    # #126 (est-syim): provenance is DEFAULT-ON — `owner` is an optional override of the
    # launcher-profile default, never a way to skip the stamp.
    owner_arg = args.get("owner")
    if owner_arg is not None and (not isinstance(owner_arg, str) or not owner_arg.strip()
                                  or len(owner_arg) > 64):
        return {"error": "owner must be a non-empty string of at most 64 characters"}
    desc = args.get("description")
    if desc is not None and (not isinstance(desc, str) or not desc.strip() or len(desc) > DESC_MAX):
        return {"error": f"description must be a non-empty string of at most {DESC_MAX} characters"}
    tags = args.get("tags")
    if tags is not None:
        norm, terr = _norm_tags(tags)
        if terr:
            return {"error": terr}
        tags = norm
    params = args.get("params")
    if "params" in args and (not isinstance(params, dict) or any(
            not isinstance(k, str) or not _RUN_KEY.fullmatch(k) or not isinstance(v, dict)
            for k, v in params.items())):
        return {"error": "params must map identifier keys to metadata objects"}
    if (params is None and isinstance(graph.get("params"), dict) and graph["params"]
            and all(isinstance(k, str) and _RUN_KEY.fullmatch(k) for k in graph["params"])):
        # est-bwv0h: with a typed `params` block IN the graph, the block is the
        # contract — save derives the meta.params display envelope from it when the
        # author is silent (never a second manifest: the envelope follows the block).
        params = json.loads(json.dumps(graph["params"]))
    if params is None:
        prev_path = _lib_read(p.stem) if p.parent == library_root() else p
        if prev_path.exists():
            prev_meta = _common.library_entry(jload(prev_path)).get("meta") or {}
            if isinstance(prev_meta.get("params"), dict):
                params = prev_meta["params"]
    # #70 RETAIN-ON-OVERWRITE: a resave that says nothing about a meta field carries
    # the previous entry's value (re-shelve-from-run_id is the documented normal flow
    # and must not silently drop discovery coverage). `tags:[]` stays the #50 error
    # (fail-closed: an agent's sloppy empty array never erases coverage; removing a
    # tag is a deliberate edit of the entry file).
    if (desc is None or tags is None):
        prev_path = _lib_read(p.stem) if p.parent == library_root() else p
        if prev_path.exists():
            # #70 peer review: the retain read must not be unguarded — jload
            # returns None on corrupt bytes, which fell through to "no previous
            # envelope" and SILENTLY WIPED a tagged entry's tags on re-shelve.
            # Fail closed: refuse until the file is repaired or deleted.
            prev_raw = jload(prev_path)
            if prev_raw is None:
                return {"error": f"cannot retain from unreadable entry '{p.stem}' "
                                 "(corrupt JSON): repair or delete the file, then "
                                 "resave with explicit tags/description"}
            prev = _common.library_entry(prev_raw)
            # #146 item 1 (est-yzoy): the WIPE class was the whole invalid IMAGE,
            # not just unparseable bytes. A valid-JSON-but-invalid-shape prev
            # (ambiguous envelope+bare, neither-shape, empty nodes[]) returned
            # {invalid: ...} here, meta fell back to {}, the branch concluded
            # "no previous envelope", and the save SUCCEEDED — collapsing the
            # entry to bare bytes and dropping tags/description exactly when the
            # stored image is damaged. Same law as the corrupt read: refuse until
            # repaired or deleted; an EXPLICIT save naming tags+description stays
            # the documented repair route (this branch never runs for it).
            if "invalid" in prev:
                return {"error": f"cannot retain from unreadable entry '{p.stem}' "
                                 f"({prev['invalid']}): repair or delete the file, "
                                 "then resave with explicit tags/description"}
            pm = prev.get("meta") or {}
            # description: library_entry merged meta-over-graph, so this also picks
            # up a BARE entry's top-level description when the entry is re-shelved
            # into an envelope. Only when the incoming graph doesn't state its own —
            # the fresh graph wins over stale carried bytes.
            if (desc is None and isinstance(prev.get("description"), str)
                    and prev["description"].strip() and "description" not in graph):
                desc = prev["description"]
            # #146 item 3: the retain KEYS ON PRESENCE, not truthiness. Truthiness
            # made a deliberate file-edit erase (`meta.tags: []`) indistinguishable
            # from never-tagged (envelope collapsed on next resave), while a truthy
            # garbage value (a non-list) was retained VERBATIM into the new envelope.
            # An absent key retains nothing (pre-envelope entry); a stored [] keeps
            # the erase deliberate and the envelope intact; a non-list stored tags
            # is an invalid shape — fail closed, same law as the corrupt-prev read.
            if tags is None and "tags" in pm:
                stored = pm["tags"]
                if not isinstance(stored, list):
                    return {"error": f"cannot retain from entry '{p.stem}': "
                                     "meta.tags is not a list "
                                     f"({type(stored).__name__}): repair or delete "
                                     "the file, then resave with explicit tags"}
                # stored [] is the deliberate-erase state: retained as [], envelope
                # stays. A non-empty stored list re-normalizes under the save law
                # (a hand-edited element like ["x", 5] fails closed, never rides on).
                if stored:
                    norm, terr = _norm_tags(stored)
                    if terr:
                        return {"error": f"cannot retain from entry '{p.stem}': "
                                         f"{terr}: repair or delete the file, then "
                                         "resave with explicit tags"}
                    tags = norm
                else:
                    tags = []
    _effect_arm()
    p.parent.mkdir(parents=True, exist_ok=True)
    graph = dict(graph, name=p.stem)
    # #126 (est-syim, owner ruling 2026-10-15): DEFAULT-ON provenance retires the RATIFY F5
    # opt-in save law — EVERY save stamps {owner, version, source, saved_at, source_digest};
    # `version` (the plugin release that wrote the entry) is always present. Pre-existing
    # entries keep loading verbatim (golden-solo bytes unchanged; no migration).
    owner = (owner_arg.strip() if isinstance(owner_arg, str) and owner_arg.strip()
             else _common.launcher_profile())
    graph["provenance"] = {"owner": owner, "version": _common.plugin_version(),
                           "source": source,
                           "saved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                           "source_digest": _common.source_digest(graph)}
    if desc is not None or tags is not None or params is not None:
        # #50 envelope: meta carries discovery fields the wf/1 grammar has no key
        # for; the inner graph stays validator-clean. The normalizer loads either.
        meta = {}
        if desc is not None:
            meta["description"] = desc
        if tags is not None:
            meta["tags"] = tags
        if params is not None:
            meta["params"] = params
        data = {"meta": meta, "graph": graph}
    else:
        # bare form (pre-#50 bytes, and what the solo golden freezes): the
        # description rides top-level like 1.1 always wrote it — there is none here.
        data = graph
    # Atomic replace (the release path's own idiom): a torn write loses an entry outright.
    _common.record_io.write(p, json.dumps(data, ensure_ascii=False, indent=2))
    _effect_mark()
    saved = _lib_rel_name(p)   # #50: a general/<name> save must echo the replayable name
    out = {"saved": saved, "nodes": len(graph["nodes"]),
           "hint": f"re-run any time: workflow run from={saved}  |  /wf {saved}"}
    # est-2ek.1.245: warn-and-surface on a shelved graph that hard-codes
    # launch-varying literals while carrying ZERO {run.KEY} binding points —
    # such entries silently replay the launch that froze them. NON-FATAL by
    # law: the save lands; only a warning key rides the response, and a clean
    # save's response stays byte-identical (no empty key — golden bytes).
    _warn = _stale_literal_warnings(graph)
    # est-fanout-cell: the same non-fatal law — a shelved graph that
    # fans out without a consolidate partner gets ONE named warning.
    _warn.extend(_fanout_cell_warnings(graph))
    # #475: the hold-vs-wall advisory rides the SAME non-fatal save channel —
    # a shelved graph whose gate can hold past an after-consumer's wall names
    # both numbers at SAVE time, before the trap is ever launched.
    _warn.extend(_common.wall_invariant_warnings(graph))
    # est-orcj9.604 FU-4 (est-sy342.166): the implicit-fan-race advisory rides
    # this SAME non-fatal save channel — a shelved wave that authors no quorum
    # policy races at the implicit majority, and the author learns the tail can
    # drop at SAVE time, not only at launch. Node-level truth is the EXPANDED
    # graph (a fan inside an include is a fan the shelf will launch).
    _warn.extend(_fan_race_advisories(_expanded))
    # est-kg3y s12: only an ENVELOPE entry declares a contract (meta is where
    # params live), so only it can disagree with its refs. A bare entry's
    # contract is wholly derived from refs — a bound bare save stays warning-free
    # (est-2ek.1.245 T2b: binding points are the cure, never a new warning).
    if data is not graph:
        contract = _common.run_context_contract(_expanded, params)
        _s12_contract_warnings(contract, _warn)
        # est-bwv0h: a hand-passed envelope that disagrees with the graph's typed
        # params block is a drift seed — warn (the block is the truth; the envelope
        # is display).
        _gp = graph.get("params")
        if isinstance(_gp, dict) and _gp and isinstance(params, dict) and set(params) != set(_gp):
            _warn.append("s12 meta.params envelope disagrees with the graph params block: "
                         + ", ".join(sorted(set(params) ^ set(_gp))))
    if _warn:
        out["save_warnings"] = _warn
    return out

def _s12_contract_warnings(contract, into):
    """est-kg3y s12: THE emitter for the contract-disagreement warnings — the save
    door and act_validate's envelope lint both call it, so the two sites can never
    drift in wording. Plain strings appended missing-then-dead; a contract with
    nothing to say appends nothing (clean responses keep their golden bytes)."""
    if contract["missing"]:
        into.append("s12 uncontracted run_context refs: " + ", ".join(contract["missing"]))
    if contract["dead"]:
        into.append("s12 dead declared params: " + ", ".join(contract["dead"]))

def _library_rows():
    """#50: THE discovery read for the library — rich rows + honest skips. One walk
    shared by the `library` action and the run from=<unknown> fuzzy nudge, so the
    two can never disagree about what the library holds. Shapes: the 1.1 BARE graph
    (R10: still loads and lists verbatim) or the #50 ENVELOPE {meta, graph}; a file
    neither can be (bad JSON, unexpected shape) is QUARANTINED — F-2 (#62) law:
    fail-closed on the entry (named in `skipped`, with a typed refusal reason in
    `quarantined`, never replayable), fail-open on the library as a whole (the walk,
    the rows, and the nudge never crash). `general/` entries carry the prefix in
    their name/id (#51's public set). F1 #14: a graph under the legacy launch root
    stays listed/replayable."""
    rows, skipped, quarantined, seen = [], [], [], set()
    for root in _library_roots():
        if not root.exists():
            continue
        # est-1n7gx (collapse-to-one law): the by-name pick-one below is
        # FIRST-SEEN and the walk order is TOTAL, not traversal luck: roots in
        # _library_roots order (resolved before legacy, F1 #14), the general/
        # group before the bare-root group within a root, name-ASC via sorted()
        # inside each group — and within a group names are unique (one file per
        # name on disk), so the key cannot tie.
        files = ([(_GENERAL_PREFIX + p.stem, p) for p in sorted((root / _GENERAL_PREFIX).glob("*.json"))]
                 if (root / _GENERAL_PREFIX).is_dir() else [])
        files += [(p.stem, p) for p in sorted(root.glob("*.json"))]
        for name, p in files:
            if name in seen:
                continue
            seen.add(name)
            rel = str(p.relative_to(root))
            unreadable = None
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
            except OSError as e:
                # est-orcj9.592: a file the walk could not READ is not a file with
                # bad CONTENTS. Folding the OSError into `data = None` let
                # library_entry(None) answer `invalid: not a JSON object` for a
                # mode-000 override, so the `invalid: unreadable` default below
                # never fired. Name the real error, and the REAL path: `id` is
                # root-relative, so a twin-shelf override is otherwise unfindable.
                data, unreadable = None, f"invalid: unreadable: {e.strerror or e}: {p}"
            except ValueError:
                data = None           # bad JSON / wrong shape: the normalizer's own reason
            entry = _common.library_entry(data)
            if "graph" not in entry:
                skipped.append(rel)
                quarantined.append({"id": rel, "name": name,
                                    "reason": unreadable
                                    or entry.get("invalid", "invalid: unreadable")})
                continue
            graph = entry["graph"]
            # A library entry is checked when it is found, not only when it
            # is saved or launched:
            # continuous discovery-time admission — the SAME installed structural
            # validator that guards save/run, applied AFTER envelope normalization
            # and defaults fill. A shelf entry whose graph fails the door lands in
            # the existing typed `skipped`/`quarantined` outputs (fail-closed on
            # the entry, fail-open on the walk; the row never lists, never
            # replays from discovery). No route/model liveness ping is ever a
            # discovery side effect; passing entries — including bare legacy
            # bytes — stay byte-identical rows.
            try:
                _g = _common.apply_graph_defaults(graph)
            except ValueError as _e:
                _g, _bad = None, f"invalid: defaults/shape: {_e}"
            else:
                _bad = _validation_error(_g)
            if _g is None or _bad:
                skipped.append(rel)
                _r = _bad if isinstance(_bad, str) else json.dumps(
                    (_bad or {}).get("errors", [_bad])[:3], default=str)
                quarantined.append({"id": rel, "name": name,
                                    "reason": f"invalid: structural: {_r}"[:300]})
                continue
            nodes = _g["nodes"]
            row = {"name": name,
                   "nodes": len(nodes),
                   "gates": sum(1 for n in nodes if n.get("type") == "gate"),
                   "fanouts": sum(1 for n in nodes if n.get("fanout")),
                   "description": entry["description"]}
            # 149c437 emit-only-when-derivable law: a BARE (pre-#50) entry keeps the
            # exact 1.1 row key-set — solo golden stays byte-identical. The #50
            # discovery keys land on ENVELOPE entries (and general/ paths), which is
            # exactly where they were saved from.
            if entry["envelope"] or name.startswith(_GENERAL_PREFIX):
                row["id"] = str(p.relative_to(root))
                row["tags"] = entry["tags"]
            contract = _common.run_context_contract(graph, entry["meta"].get("params"))
            if contract["refs"]:
                row["params"] = contract["params"]
            if contract["dead"]:
                row["dead_params"] = contract["dead"]
            prov = graph.get("provenance")
            if isinstance(prov, dict):
                row.update({k: prov.get(k) for k in ("owner", "source", "source_digest")})
            # hw-2mb (W3 x016 merge): the per-row digest_match/author_source
            # recompute is filled by _library_digest_check — the ONE drift walk —
            # which act_library calls only under check:true; rows stay golden bytes.
            rows.append(row)
    return rows, skipped, quarantined

def _lib_entry_path(name):
    """READ resolver for listing rows: the file that produced a listed name.
    Mirrors the _library_rows walk (roots in _library_roots order; `general/`
    is part of the name, so the same relative join addresses it) — first
    existing match wins, which is exactly the first-seen `seen` law the walk
    applies, so the check can never examine a different file than the row
    came from."""
    rel = str(name) + ".json"
    for root in _library_roots():
        p = root / rel
        # est-orcj9.592: os.path.isfile, not Path.is_file() — on Python <=3.13
        # pathlib re-raises EACCES, so a `library/general/` that is listable but
        # not searchable turned this listing-side probe into a bare
        # PermissionError out of the door. os.path fails closed on any user.
        if os.path.isfile(str(p)):
            return p
    return None


def _library_digest_check(rows):
    """est-dv8q4 (WOF study council s3_engine, PR-6 shelf tooling): the
    shelf-vs-author drift verb — and (W3 x016 merge, ex-inline in
    _library_rows) the ONE per-row provenance fill. For each listed row
    recompute wfcommon.source_digest over the row's own canonical nodes and
    compare against the stored provenance.source_digest; when
    provenance.source resolves to a readable local graph file, recompute from
    that file's nodes too. The walk MUTATES the row dicts it is handed (in
    memory, never on disk): every row grows `digest_match` (CONFIRMED match
    only — an unstamped or unreadable shelf row is False, never a broken
    shelf) and, when the author source parses to a graph, `author_source`
    ("match" against the live shelf bytes, else "drift"); digest_match lands
    before author_source — the exact key order the deleted inline block
    produced. A drifted row is a shelf that no longer matches the bytes its
    author source carries — today only a hand-compare finds it. NOTHING on
    disk mutates; a bare save (source never passed, rule 10) is
    unstamped-or-not, never a broken shelf, and an unresolvable source names
    itself rather than fabricating a match (honest degradation;
    unresolvable_source stays a STAMPED-row count, so an unstamped entry
    never lands there). Collapse-to-one: `drifted` is name-ASC — a total
    order keyed on unique listing names. `ok` is CONFIRMED match only: an
    unreadable row file lands in `drifted` with recomputed=null (drift is the
    complement of a confirmed match)."""
    checked = ok = unstamped = unresolvable = 0
    drifted = []
    for row in rows:
        stored = row.get("source_digest")
        stamped = isinstance(stored, str) and bool(stored)
        recomputed = None
        p = _lib_entry_path(row.get("name"))
        if p is not None:
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                data = None
            graph = _common.library_entry(data).get("graph") if data is not None else None
            if isinstance(graph, dict):
                recomputed = _common.source_digest(graph)
        match = None
        author = None
        src = row.get("source")
        if isinstance(src, str) and src.strip():
            try:
                sdata = json.loads(Path(src.strip()).expanduser().read_text(encoding="utf-8"))
            except (OSError, ValueError):
                sdata = None
            sgraph = _common.library_entry(sdata).get("graph") if sdata is not None else None
            if isinstance(sgraph, dict):
                sdig = _common.source_digest(sgraph)
                author = "match" if recomputed is not None and sdig == recomputed else "drift"
                if stamped:
                    match = sdig == stored
            elif stamped:
                unresolvable += 1
        if stamped:
            checked += 1
        else:
            unstamped += 1
        row["digest_match"] = stamped and recomputed == stored
        if author is not None:
            row["author_source"] = author
        if stamped and (recomputed != stored or match is False):
            drifted.append({"id": row.get("id") or str(row.get("name")),
                            "stored": stored, "recomputed": recomputed,
                            "source_digest_match": match})
    ok = checked - len(drifted)
    drifted.sort(key=lambda d: str(d["id"]))
    return {"checked": checked, "ok": ok, "drifted": drifted,
            "unstamped": unstamped, "unresolvable_source": unresolvable}


def act_library(args):
    if "check" in args and not isinstance(args["check"], bool):
        return {"error": "check must be a boolean"}
    check = bool(args.get("check"))
    rows, skipped, quarantined = _library_rows()

    if args.get("name") is not None:
        name = args["name"]
        try:
            name = _lib_rel_name(_lib_path(name))
        except ValueError as e:
            return {"error": str(e)}
        row = next((r for r in rows if r["name"] == name), None)
        if row is None:
            return _from_unknown_error(name)
        # x016 merge: the drift walk fills this row's digest_match/author_source
        # IN PLACE, so it must run BEFORE the entry copy below freezes the keys.
        chk = _library_digest_check([row]) if check else None
        launch = {"action": "run", "from": name}
        # est-kg3y: an UNFILLED required input prints "" (the door refuses an empty
        # value by name). A "<KEY>" placeholder is a non-empty string the door would
        # accept and launch as a literal — the .572 phantom class — so it is never printed.
        unfilled = sorted(k for k, v in (row.get("params") or {}).items() if "default" not in v)
        if row.get("params"):
            launch["run_context"] = {k: v.get("default", "") for k, v in row["params"].items()}
        return {"entry": dict(row, instantiate=launch, unfilled=unfilled,
                              command="workflow " + json.dumps(launch, ensure_ascii=False)),
                              **({"check": chk} if check else {})}
    # Preserve the bare-library hint; populated recipes remain optional reuse.
    hinted = "workflow run from=<name> replays one; workflow save graph=... shelves a new one"
    if any(("id" in r) for r in rows):
        hinted += "; one-off graphs can run directly without saving or submitting"
    # #70: tag_vocab is the WHOLE-library {tag: count} — it rides every response once
    # the library carries tags (golden-bytes law: nothing to teach, nothing echoed).
    # The anti-drift loop: the agent sees the live taxonomy on the list call it
    # already makes and reuses it; the hint says so at the point of save.
    vocab = {}
    for r in rows:
        for t in r.get("tags") or []:
            vocab[t] = vocab.get(t, 0) + 1
    want = None
    if args.get("tags") is not None:
        # #70 peer review: ONE tags grammar across save and library —
        # `tags:[]` is the #50 error on save, so the same arg on a query errors
        # too rather than silently meaning match-all (an agent that learned the
        # save law reads an empty array as meaningful). Omit tags for no filter.
        want, terr = _norm_tags(args["tags"])
        if terr:
            return {"error": terr}
        # ALL-match (no OR grammar at this scale — two calls to union); untagged
        # entries never match a filtered query: they are simply not tagged yet.
        rows = [r for r in rows if all(t in (r.get("tags") or []) for t in want)]
        hinted += "; filter with tags:[...] ALL-match; reuse tag_vocab values verbatim, never coin unseen tags"
    out = {"library": rows, "hint": hinted}
    if vocab:
        out["tag_vocab"] = vocab
    if want:
        # est-bvg0: the self-diagnosis is promised by the FILTER, not earned by the
        # vocab — an explicit tags query on an EMPTY or fully-tagless shelf must
        # still name each starved term (all at 0 = the shelf itself starves every
        # term), or the agent cannot tell a spelling miss from an empty library
        # (SKILL.md / grammar.md: "an empty result's tag_match_counts says which
        # term starved"). The golden-bytes law is untouched: an UNFILTERED tagless
        # response still grows neither key.
        counts = {t: vocab.get(t, 0) for t in want}
        out["tag_match_counts"] = counts
        # #146 item 2 (est-yzoy): the counts let a reader INFER the cause;
        # an empty result must NAME it — and the cause is promised by the
        # FILTER, not earned by the vocabulary (zap r4): an empty vocab set —
        # empty, tagless/bare, erased-to-[], or quarantined-only shelf — still
        # owes it. spelling_miss lists the queried terms present nowhere in the
        # library (fixable by re-spelling); with no zero term, the kill is
        # CO-OCCURRENCE — every term exists and none ever appear together — and
        # the hint points at the rarest term to drop. Golden-bytes law: the key
        # lands on EMPTY filtered results only; a non-empty response and every
        # unfiltered call keep their exact pre-#146 key-set.
        if not rows:
            misses = [t for t in want if not counts[t]]
            cause = {"spelling_miss": misses, "co_occurrence_starved": not misses}
            out["empty_cause"] = cause
            if misses:
                hinted += ("; empty result — killer term(s) at 0 library-wide: "
                           + ", ".join(misses) + " (spelling miss — re-check against tag_vocab)")
            else:
                # est-1n7gx (collapse-to-one law): count ASC, term ASC. The bare
                # min(counts) broke ties on the caller's QUERY order — same corpus,
                # different tag order, different advice. Terms are unique (norm_tags
                # dedups), so the key cannot tie and the advice is query-order
                # invariant; term ASC is named arbitrarily and total by law.
                rarest = min(want, key=lambda t: (counts[t], t))
                hinted += ("; empty result — every term exists but they never "
                           "co-occur; drop the rarest term (" + rarest
                           + ") or union with two calls")
            out["hint"] = hinted   # out was built pre-diagnosis; refresh it
    if check:
        # est-dv8q4: the drift verb covers exactly the rows this listing echoes
        # (a tags filter narrows it) and lands no key when the flag is absent —
        # golden-bytes law untouched.
        out["check"] = _library_digest_check(rows)
    if skipped:
        out["skipped"] = skipped
    if quarantined:   # F-2 (#62): every refused entry is named WITH its typed reason;
        out["quarantined"] = quarantined   # a clean library never grows this key (golden bytes)
    if check:
        # hw-2mb audit, list shape: the drift half rides per-row digest_match; this
        # names the rows with NO stored stamp to recompute against (pre-#126 bytes
        # or a hand-stripped provenance block). Key lands only under check:true.
        out["unstamped"] = [r["name"] for r in rows if not r.get("source_digest")]
    return out

def _where_pruned_ids(graph, binding):
    """Node ids the params `where` seam will remove from THIS launch.

    est-orcj9.204: the door runs route intent BEFORE `_validation_error` and BEFORE
    defaults fill, while `_params_resolve` (run's launch binder) materializes
    `where` AFTER defaults fill. A mutation branch gated out by a tune value (the
    remediation template's observation-only mode) is therefore still present during route
    intent: a pinned/unroutable provider on a branch this launch will never run used
    to refuse the whole submit. Mirror `_params_resolve`'s cascade-prune here so
    route checks see only the nodes this launch keeps. Best-effort and read-only:
    malformed params are left to the params contract and structural validator to
    refuse; this helper only answers which ids would be removed under an effective
    all-tune binding.
    """
    if not isinstance(graph, dict):
        return frozenset()
    p = graph.get("params")
    nodes = graph.get("nodes")
    if not isinstance(p, dict) or not isinstance(nodes, list):
        return frozenset()
    eff = {slot: d["default"] for slot, d in p.items()
           if isinstance(d, dict) and d.get("kind") == "tune" and "default" in d}
    if isinstance(binding, dict):
        for slot, val in binding.items():
            d = p.get(slot)
            if not isinstance(d, dict) or d.get("kind") != "tune":
                continue
            if isinstance(val, str) and val.strip() and isinstance(d.get("domain"), list) and val in d["domain"]:
                eff[slot] = val
    removed = set()
    for n in nodes:
        if not isinstance(n, dict):
            continue
        where = n.get("where")
        if not isinstance(where, dict):
            continue
        nid = n.get("id")
        if not isinstance(nid, str):
            continue
        param = where.get("param")
        domain = where.get("in", [])
        if not isinstance(param, str) or not isinstance(domain, list):
            continue
        if eff.get(param) not in domain:
            removed.add(nid)
    changed = True
    while changed:
        changed = False
        for n in nodes:
            if not isinstance(n, dict):
                continue
            nid = n.get("id")
            after = n.get("after")
            if (isinstance(nid, str) and nid not in removed
                    and isinstance(after, list)
                    and any(isinstance(a, str) and a in removed for a in after)):
                removed.add(nid)
                changed = True
    return frozenset(removed)


def _route_intent_rows(graph, committed=None, skip=()):
    """hwsep-tnz w2-14: the author's ROUTE INTENT, read off the author bytes.

    `skip` (est-orcj9.204) = node ids the launch's params `where` seam prunes before
    the graph exists. Route intent measures reachable nodes only; an unreachable
    mutation branch must not block an observation-only submit with route claims it
    will never run. Fail-closed enforcement on the kept nodes is unchanged.

    Run BEFORE defaults fill (a defaults-inherited model is not an authored one), so
    the two claims below are exactly what the author wrote:

    * `tier` beside `model` is an ambiguous selector. The door's OWN bake sets tier
      (the tier key) plus model (its target), so a pair is accepted only when it
      reads as that bake under the current seat (`tiers[tier] == model` — the
      documented amend flow resubmits committed graph.json verbatim). Anything else
      is refused naming `tier`: a tier is a route SELECTOR, never a receipt of what
      ran.
    * an explicit `provider` claims a name this seat must route. It is measured by the
      ONE evaluator the launch gate uses (`_provider_unrouted_claims`, pins_only) — the
      same accepted set, the same (e) law that the pin needs the seat's OWN `providers:`
      table to be unknown against, the same text and the same catalog/evidence line on
      stderr. An EMPTY surface means the host cannot answer, so the claim passes —
      absence of evidence never blocks, the same fail-open law `_provider_door_refusal`
      keeps at launch. This is the offline half: `validate` now refuses an unrouted
      provider the launch door would have refused after the ping, with ONE refusal for
      the claim instead of two dialects of it (a pre-resolution gate that restated the
      law is how the shipped `provider_unrouted at submit` text and its evidence stopped
      reaching the operator, and how a credentialed-only seat began refusing a pin it
      had declared nothing about).

    `_resolve_models`' accept arm no longer treats a PRESENT provider as proof of a
    model the seat never checked (see its `_provider_known` arm).
    """
    tiers = model_tiers()
    rows = []
    skip = set(skip or ())
    _nodes = graph.get("nodes")
    for n in (_nodes if isinstance(_nodes, list) else []):
        if not isinstance(n, dict) or kind(n).spawns is not True:
            continue
        nid = n.get("id")
        if isinstance(nid, str) and nid in skip:
            continue
        tier, model = n.get("tier"), n.get("model")
        if tier is not None and model is not None and tiers.get(tier) != model:
            # Two shapes are a door BAKE, not an author conflict:
            #  * an amend resubmitting committed graph.json verbatim (the committed
            #    def matches on the route keys; the resolver un-bakes it,
            #    fb 034849a23af94418), and
            #  * a node carrying the door's own alive-proof stamp, which only the
            #    door writes (test_require_route_25 F2 pins the re-submit shape).
            # A forged proof cannot launder the model past the resolver or the
            # launch route gates, and _validation_error strips it before the bake.
            c = (committed or {}).get(n.get("id")) or {}
            if bool(c.get("tier")) and all(n.get(k) == c.get(k) for k in _ROUTE_MATCH_KEYS):
                continue
            if n.get("route_verified"):
                continue
            rows.append({"node": n.get("id"), "field": "tier",
                         "msg": f"tier {tier!r} rides beside model {model!r} — a tier is a "
                                f"route selector, not a receipt; send ONE of them, or the "
                                f"tier's own target. Tiers: {sorted(tiers)}"})
    # est-av3oj (c′)/(e) at the PRE-RESOLUTION door: the pin is measured by the launch
    # gate's own evaluator, so `validate` and `run` answer the same claim with the same
    # text (provenance + configured catalog + vendor namespaces on stderr) and the same
    # accept set. ONE row, head == the launch refusal: a second per-node phrasing is the
    # dialect drift this collapses.
    active_graph = ({"nodes": [n for n in _nodes
                               if not isinstance(n, dict)
                               or not (isinstance(n.get("id"), str) and n.get("id") in skip)]}
                    if skip and isinstance(_nodes, list) else graph)
    claims = _provider_unrouted_claims(active_graph, pins_only=True)
    if claims:
        rows.append({"node": None, "field": "provider",
                     "msg": _provider_unrouted_text(claims)})
    return rows


@_credential_launch_scope
def _admission(graph, args, *, launch=False, run_dir=None, committed=None, keep=(), bind=None,
               report_default=False):
    """ONE admission pipeline — validate, run, amend and save all come through here.

    hwsep-tnz w2-09: `validate` used to compose four of run's gates and skip the
    include expansion (a graph with `include:[{as:q,use:general/nope}]` answered
    {"ok": true}, and a legal `after:["q__q"]` composite was refused for a dangling
    edge). The stages below are the same list for every verb:

        expand includes            (the ONE door choke point; stripped on expand)
        _validation_error          (structure + node grammar + the knob family,
                                    which composes inside it, + artifact/ownership)
        route intent               (w2-14, author bytes, launch only; skips nodes
                                    the params `where` seam will prune)
        defaults fill              (one resolved truth before any later gate)
        [bind]                     (caller middleware: run's params/run_context
                                    binder, amend's re-bind + frozen set)
        profile -> model policy -> route resolution   (launch only)

    `launch=False` is SAVE's shelf law: a shelved template is admitted as a GRAPH
    but never resolved against the saving seat's routes — it must stay launchable
    on a seat with different tiers (behavior preserved from before this pipeline).
    Every stage here is offline: no ping, no write, no spawn.

    Returns (graph, ctx, bad). `graph` is what every later gate saw; ctx carries
    include notes/provenance, and for a launch the resolved models/routes (plus
    whatever the bind middleware stamped). `bad` is a refusal envelope or None.
    """
    graph, notes, includes, bad = _expand_includes_at_door(graph)
    if bad:
        return None, None, bad
    if launch:
        # BEFORE _validation_error: that pass strips an author-copied route_verified,
        # and route intent reads the stamp as the door's own bake mark (see its
        # docstring). Order is pinned by test_require_route_25 F2 + the w2-14 case.
        # est-orcj9.204: skip nodes the launch's params `where` seam prunes — route
        # intent measures only the reachable graph, not an unreachable mutation arm.
        _skip_where = _where_pruned_ids(graph, args.get("run_context"))
        rows = _route_intent_rows(graph, committed, skip=_skip_where)
        if rows:
            return None, None, _refusal(rows)
    bad = _validation_error(graph, run_dir=run_dir)
    if bad:
        return None, None, bad
    try:
        graph = _common.apply_graph_defaults(graph)
    except ValueError as e:
        return None, None, {"ok": False, "error": f"graph invalid: defaults/shape: {e}",
                            "errors": _common.stamp_error_examples(json.loads(str(e)))}
    ctx = {"include_notes": notes, "includes": includes, "models": None, "routes": None}
    if bind is not None:
        graph, bad = bind(graph, ctx)
        if bad or graph is None:
            return None, None, bad
    if not launch:
        return graph, ctx, None
    bad = _profile_error(graph) or _model_policy_error(graph)
    if bad:
        return None, None, bad
    # Amend's middleware owns the replay-skip set (fb 034849a23af94418): it is the
    # only verb whose resolution freezes committed nodes instead of re-resolving
    # them, and it computes that set from the OLD graph inside the binder.
    committed = ctx.get("committed", committed)
    if ctx.get("keep"):
        keep = ctx["keep"]
    rows = []
    err, models, routes = _resolve_models(
        graph["nodes"], committed=committed, keep=keep,
        default_provider=(graph.get("defaults") or {}).get("provider"), rows=rows,
        report_default=report_default)
    if err:
        return None, None, _refusal(rows, error=err)
    ctx["models"], ctx["routes"] = models, routes
    return graph, ctx, None


def _bind_launch(graph, args, lib_name, includes):
    """Run's launch-only middleware inside `_admission` (w2-09).

    Submit-state, not grammar: the params seam, the {run.KEY} binder, the
    include-seed refs and the seat cap. Returns (graph, args, extras, bad);
    extras carries the binding stamp the run dir needs (`binding`) and the
    effective run_context (`run_context`) when the params seam resolved it.
    """
    binding = None
    if graph.get("params") is not None:
        # est-bwv0h: the typed contract. It REPLACES the #126 path for graphs that
        # carry it (co-declaration is refused by the grammar — one contract per
        # graph): materialize where/by at door time, resolve the effective binding
        # with stamped tune defaults, and hand the existing binder a TOTAL map.
        _mat, _params_eff, _viol = _params_resolve(graph, args.get("run_context"))
        if _viol:
            return None, args, None, _refusal(
                _viol, error="params contract: " + "; ".join(
                    f"{x['slot']}: {x['msg']}" for x in _viol),
                field="params", error_type="params_contract", violations=_viol)
        graph = _mat
        # est-7m6wv P-01/P-03 (horde): the seam may patch node VALUES the grammar
        # never enumerated (patch keys are legal node keys; values were unchecked)
        # and cascade-prune can orphan the `result` target — the committed
        # artifact must satisfy every door law. Re-validate the CONCRETE graph
        # before any write (_params_resolve already popped the whole contract —
        # what we validate is exactly what ships). "What you read is what runs"
        # is now ENFORCED, not merely promised.
        _bad = _validation_error(graph)
        if _bad:
            return None, args, None, _refusal(
                _bad.get("errors") or [_bad.get("error")],
                error="params contract: materialized graph invalid — " + str(_bad.get("error")),
                field="params", error_type="params_contract")
        args = dict(args, run_context=_params_eff)
        # The triple is meaningful only for the graph as SUBMITTED (pre-
        # materialization): row bytes + binding reproduce everything else.
        _submitted_sha = None
        if isinstance(args.get("graph"), dict):
            _submitted_sha = hashlib.sha256(json.dumps(
                args["graph"], sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
        elif args.get("graph_path"):
            try:
                _submitted_sha = hashlib.sha256(Path(args["graph_path"]).read_bytes()).hexdigest()
            except (OSError, ValueError):
                _submitted_sha = None
        _row_sha = None
        if lib_name:
            try:
                _row_sha = hashlib.sha256(Path(_lib_read(args["from"])).read_bytes()).hexdigest()
            except (OSError, ValueError):
                _row_sha = None
        binding = {"params": _params_eff, "engine": _common.plugin_version(),
                   "row_sha256": _row_sha, "graph_sha256": _submitted_sha}
    if graph.get("run_context") is not None:
        # #126 (est-syim): machine-readable binding contract — enforced CLOSED before any
        # run write; typed missing-key error enumerates the missing bindings.
        _eff, _cerr = _run_context_contract(graph, args.get("run_context"))
        if _cerr:
            return None, args, None, _cerr
        if _eff is not None:
            args = dict(args, run_context=_eff)
    if lib_name:
        # Post-defaults: `defaults` is already baked into nodes, so the render
        # surface the runner consumes is nodes[] alone (the retained `defaults`
        # block is never rendered and must not read as a survivor).
        refs = _common.run_context_contract({"nodes": graph["nodes"]})["refs"]
        binding_ctx = args.get("run_context")
        if refs and not isinstance(binding_ctx, dict):
            return None, args, None, {
                "error": "library run_context must bind non-empty string values for: "
                         + ", ".join(refs) + "; refused before any write or spawn"}
        # est-kg3y: the exact placeholder the instantiate surface used to print is a
        # non-empty string, so the value check alone would launch it literally. Refuse
        # it for every ref'd key, even when pasted from an older printout.
        if refs and isinstance(binding_ctx, dict):
            stale = [k for k in refs
                     if isinstance(binding_ctx.get(k), str) and binding_ctx[k].strip() == f"<{k}>"]
            if stale:
                return None, args, None, {
                    "error": "library run_context value is the instantiate placeholder "
                             "<KEY> for: " + ", ".join(stale) + "; supply the real value "
                             "— refused before any write or spawn"}
    if "run_context" in args:
        try:
            graph = _bind_run_context(graph, args["run_context"], library_sourced=bool(lib_name))
        except ValueError as e:
            return None, args, None, {"error": str(e)}
    if lib_name:
        refs = _common.run_context_contract({"nodes": graph["nodes"]})["refs"]
        if refs:
            return None, args, None, {
                "error": "library run_context has surviving {run.KEY} references: "
                         + ", ".join(refs) + "; refused before any write or spawn"}
    if includes:
        # Composite runs are fail-closed on unbound refs (live composite-run receipt,
        # 2026-09-30): a shelved sub-graph's {run.KEY} contract is invisible to a
        # parent author, so the plain-graph leniency (literal placeholder spawns)
        # silently seats a placeholder verdict when run_context is absent or a
        # seed value missed a key. Every {run.*} surviving include seeds +
        # run_context binding is a refusal before any write/spawn.
        bad = _unbound_include_refs(graph, includes)
        if bad:
            return None, args, None, bad
    # est-2ek.1.792: run_context never reaches argv — refuse a surviving {run.KEY}.
    bad = _unbound_gate_argv_refs(graph)
    if bad:
        return None, args, None, bad
    # est-2ek.1.856 (B3): the seat-cap knobs are validated HERE, where they can
    # still refuse the launch before any run directory is written or child
    # spawned (the w54 field report; the typed law is SeatCapError's docstring).
    try:
        _common.seat_max_seats()
    except _common.SeatCapError as e:
        return None, args, None, {"error": _common.seat_cap_error(e)}
    return graph, args, {"binding": binding,
                         "run_context": args.get("run_context")}, None


@_credential_launch_scope
def act_validate(args):
    """Dry-run the door's validation pipeline WITHOUT liveness ping or any write:
    the same defaults fill, defect collection, and model/route policy run/amend do,
    in the same order, returning {ok, errors:[{node,field,msg,example}], resolved_routes}.
    est-sy342.20: resolved_routes is the GROUPED echo — one row per distinct
    (resolved, liveness) listing its `nodes`, the seat-default note once.
    #85: given run_id, the #85 artifact-admission guard additionally measures the
    declared artifact bytes against that run dir (the same law amend applies)."""
    graph, bad = _input_graph(args)
    if bad:
        return bad
    if graph is None:
        return {"error": "validate needs graph or graph_path"}
    _rd = None
    if args.get("run_id"):
        _rd, bad = _require_run(args)
        if bad:
            return bad
    # est-kg3y s12 (dag_lint parity): a library ENVELOPE is {meta, graph}. Validate the
    # graph body and surface meta.params disagreement as warn rows — never fatal, same
    # wording the save door uses. A bare graph has no declaration to disagree with.
    warnings = []
    if isinstance(graph, dict) and isinstance(graph.get("graph"), dict) and "nodes" not in graph:
        entry = _common.library_entry(graph)
        if "graph" in entry:
            contract = _common.run_context_contract(entry["graph"], (entry.get("meta") or {}).get("params"))
            _s12_contract_warnings(contract, warnings)
            graph = entry["graph"]
    graph, _ctx, bad = _admission(graph, args, launch=True, run_dir=_rd)
    if bad:
        return dict(bad, ok=False)
    out = {"ok": True, "errors": [], "resolved_routes": _routes_echo(_ctx["routes"]),
           "hint": "validated only — nothing pinged or written; run it: workflow run graph=..."}
    # est-vj8m (#256 ask 2), UNION with s12 (#421): shape-p95 budget advisory
    # rides the SAME warnings channel, appended AFTER defaults fill so
    # max_turns is the resolved cap. Dict-typed (node/field/msg) per the pin;
    # s12 rows stay plain strings in the same list.
    for node in graph["nodes"]:
        if _common.kind(node).spawns is not True:
            continue
        # est-ei6zk: a single_call node's small preset (2 turns / 300 s) is its
        # own law, not a shape row — the shape-p95 advisory would tell the
        # author to unset max_turns for a shape it never declared.
        if node.get("mode") == _common.SINGLE_CALL_MODE:
            continue
        shape = node.get("shape") or _common.DEFAULT_SHAPE
        budget = _common.SHAPE_PRESETS[shape]["max_turns"]
        cap = node["max_turns"]  # already resolved by apply_graph_defaults
        if cap < budget:
            warnings.append({"node": node["id"], "field": "max_turns",
                             "msg": f"max_turns {cap} is below shape {shape!r} p95 "
                                    f"budget {budget}; leave max_turns unset to use "
                                    "the preset, or keep a measured explicit cap"})
    # #475: the hold-vs-wall advisory rides the SAME warnings channel (union law
    # #421): dict rows like the p95 advisory, emitted AFTER _validation_error, so
    # a gate the admission REFUSES reports once as the error, never twice. The
    # graph is defaults-filled at this line; the resolver reads an explicit
    # (baked) timeout first, so filled bytes resolve the SAME walls.
    warnings.extend(_common.wall_invariant_warnings(graph))
    # hw-udg: the advisory semantic lints (ghost when-field, dead probe path,
    # quorum-below-items) ride this same never-fatal channel, after defaults fill.
    warnings.extend(_common.validate_graph_warnings(graph))
    # est-orcj9.44: a plain goal carrying a literal {token} ships verbatim to
    # the prompt (no fan-out render stands in front of it) — the door calls the
    # SAME warn-only scan the fan-out render uses. Advisory, never a refusal.
    warnings.extend(_common.agent_goal_placeholder_warnings(graph))
    # est-oochu (L-4): a goal/context/question citing an absolute path that does
    # not exist on this host is a plan-time-fiction claim — name it before any
    # child spawns (warn, never refuse: an output path stays legal).
    warnings.extend(_common.cited_path_warnings(graph))
    # est-orcj9.604: a fan-out with no authored quorum policy takes the 2.0
    # default RACE (n>=3 cancels its un-started items at the implicit majority)
    # — the author learns the tail can drop BEFORE launch, on the same channel.
    # Advisory, never a refusal: the default race and its cancels are unchanged.
    warnings.extend(_fan_race_advisories(graph))
    if warnings:
        out["warnings"] = warnings
    return out

# ---------- actions ----------

def _session_env(name):
    """Use the tool worker's task-local session, not another turn's process env."""
    try:
        from gateway.session_context import get_session_env
    except ImportError:  # standalone plugin host without Hermes gateway
        return os.environ.get(name, "")
    return get_session_env(name, "")

def _owner_stamp():
    """est-z717 ESTATE-SHAPE LAW: who the run's owner is, honestly.

    Interactive chats: unchanged — owner.session_id inherits HERMES_SESSION_ID
    (gateway session context first, else process env), the chat's own rail
    picks the run up at invocation with ZERO directive strings.

    Estate/dispatcher-launched runs are the gap: the door process carries the
    DISPATCHER's HERMES_SESSION_ID, so an inherited stamp would impersonate the
    dispatcher's chat — the run would surface in a rail its launching chat never
    owned. The honest rule (owner ruling 10-06): launchers that know they are
    NOT the chat set WF_OWNER_SESSION explicitly. An EMPTY WF_OWNER_SESSION
    means "no chat owns this run": owner keys land null -> the run is
    pane-only (the blank-owner honest-absent law the rail already enforces).
    A NON-EMPTY WF_OWNER_SESSION stamps that session id verbatim (a launcher
    launching ON BEHALF of a known chat), and ui_session_id/platform go null
    with it — the surrounding env ids belong to the launcher process, not to
    the stamped owner, so they would be unverifiable impersonation residue.
    UNSET (interactive chats) = today's behavior byte-identical.
    """
    override = os.environ.get("WF_OWNER_SESSION")
    if override is not None:
        sid = override.strip() or None
        return {"session_id": sid, "ui_session_id": None, "platform": None}
    return {"session_id": _session_env("HERMES_SESSION_ID") or None,
            "ui_session_id": _session_env("HERMES_UI_SESSION_ID") or None,
            "platform": _session_env("HERMES_SESSION_PLATFORM") or None}


# ---------- est-5k3dv.1.3 S3 item 4: launch-level admission floor (enforced only) ----------
# The runner's spawn gate has the per-node admission meter; a launch that never reaches a
# spawn gate (no run directory exists yet) is met HERE. The floor and the mode are
# wfcommon's two code constants (re-exported by wf.py), never a flag, env var or config
# key. ENFORCED only: in report_only nothing is read, refused or spooled.
def _meter_launch_read():
    """ONE os.statvfs of the Hermes home the door already resolves: (free, total) bytes
    (f_bavail x f_frsize, f_blocks x f_frsize) or None on any failure."""
    try:
        st = os.statvfs(str(_common.hermes_root()))
        return int(st.f_bavail * st.f_frsize), int(st.f_blocks * st.f_frsize)
    except Exception:
        return None


def _launch_disk_floor_notice(name, free, floor, at):
    """ONE notice to the existing mid-turn notice spool (notice_spool.py) for an enforced
    launch-level refusal: one offer, the spool's own ENTRY_CAP (200) decides whether a
    slot exists. Never raises; nothing is written in report_only (the caller never
    reaches here)."""
    try:
        sp = _notice_spool
        if sp is None:
            return
        owner = _owner_stamp()
        sid = owner.get("session_id") if isinstance(owner, dict) else None
        if not sid:
            return
        tid = hashlib.sha256(
            f"disk_floor\0{sid}\0{name}\0{free}\0{floor}\0{at}".encode("utf-8")).hexdigest()[:32]
        text = (f"workflow launch refused at the door: free disk {free} B is below the pinned "
                f"floor {floor} B at {at} (METER_MODE=enforced); no run directory was created")
        sp.offer(sid, {"event": "launch.disk_floor", "run_id": None}, text, tid, None,
                 platform=owner.get("platform"))
    except Exception:
        pass


def _launch_disk_floor_refusal(name):
    """est-5k3dv.1.3 S3 item 4: the launch-level admission floor, ENFORCED ONLY.
    Runs in act_run BEFORE _create_run would mkdir a run dir: when METER_MODE is
    'enforced' and the seat volume's free bytes are below METER_FLOOR_BYTES, answers the
    typed refusal (no run dir is created, no runner spawns) and offers ONE notice to the
    notice spool. report_only answers None and writes nothing to the spool. A failed
    volume read admits (the same law as the runner's admit()); any fault answers None, so
    the floor can never break a launch."""
    try:
        if _common.METER_MODE != "enforced":
            return None
        read = _meter_launch_read()
        if read is None:
            return None
        free, total = read
        floor = int(_common.METER_FLOOR_BYTES)
        if free >= floor:
            return None
        at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        msg = (f"disk_floor: launch refused before any run dir — free {free} B below the "
               f"pinned floor {floor} B at {at} (METER_MODE=enforced)")
        _launch_disk_floor_notice(name, free, floor, at)
        return _refusal([{"node": None, "field": "disk_floor", "msg": msg}],
                        error=msg, error_type="disk_floor", ok=False,
                        disk_floor={"free_bytes": free, "floor_bytes": floor,
                                    "total_bytes": total, "read_at": at})
    except Exception:
        return None


def _card(rid):
    return f'::workflow{{id="{rid}"}}'


def _lifecycle_notice(rid):
    """Optional presentation, never an execution or reply prerequisite."""
    return f'{_card(rid)} — optional desktop card; plain text and run_id also work'

# w2-005 merge: ONE copy of the {run.KEY} ref/key regexes lives in wfcommon
# (_INCLUDE_RUN_REF / _INCLUDE_RUN_KEY) — the door binds the same objects rather
# than re-compiling duplicate literals the runner could drift from.
_RUN_REF = _common._INCLUDE_RUN_REF
_RUN_KEY = _common._INCLUDE_RUN_KEY


def _bc_rendered_check(node):
    """est-h2pna: the door's existing bead_close checks applied to the RENDERED
    value (run_context map mode renders after _validation_error). Same shapes:
    plain store path, id non-empty with no whitespace, non-empty actor, and no
    bare {FIELD} item token in id/actor on a non-fan-out node."""
    bc = node.get("bead_close")
    if not isinstance(bc, dict):
        return
    nid = node.get("id")
    st_ = bc.get("store")
    if isinstance(st_, str) and ("\x00" in st_ or "\n" in st_):
        raise ValueError(f"node {nid!r} bead_close.store rendered to an invalid "
                         "plain path (no NUL/newline)")
    bi_ = bc.get("id")
    if isinstance(bi_, str):
        if not bi_.strip():
            raise ValueError(f"node {nid!r} bead_close.id rendered empty")
        if any(c.isspace() for c in bi_):
            raise ValueError(f"node {nid!r} bead_close.id {bi_!r} contains "
                             "whitespace after rendering (it rides the store "
                             "read-back argv)")
    if "actor" in bc and isinstance(bc.get("actor"), str) and not bc["actor"].strip():
        raise ValueError(f"node {nid!r} bead_close.actor rendered empty")
    if not node.get("fanout") and any(
            _common._RE_BC_ITEM_TOKEN.search(str(bc.get(k) or ""))
            for k in ("id", "actor") if isinstance(bc.get(k), str)):
        raise ValueError(f"node {nid!r} bead_close id/actor carries a {{FIELD}} "
                         "token after run_context rendering — nothing resolves "
                         "the token on a solo/echo commit")


def _bind_run_context(graph, binding, *, library_sourced=False):
    """Resolve a launch binding on a post-defaults copy, before persistence.

    Map substitution is deliberately narrow: no str.format, no interpolation of
    substituted values, and no changes to fan-out's {item}/{index} grammar.
    """
    if isinstance(binding, str):
        if not binding.strip():
            raise ValueError("run_context seed must be a non-empty string")
        # Door-transport guard: a JSON object handed over as a STRING is a caller
        # that meant the map form (tool transports routinely stringify objects).
        # Seeding it would silently skip substitution — refuse, like every other
        # malformed binding, before any run write.
        try:
            _decoded = json.loads(binding)
        except ValueError:
            _decoded = None
        if isinstance(_decoded, dict):
            raise ValueError("run_context is a JSON-encoded map passed as a string: pass the map itself "
                             "(a string is a seed and cannot replace {run.KEY} literals)")
        def _dangling(node):
            texts = [(f, node.get(f)) for f in ("goal", "context", "question", "profile", "repo")]
            fo = node.get("fanout")
            if isinstance(fo, dict):
                texts.append(("fanout.goal", fo.get("goal")))
                texts += [("fanout.items[%d].goal" % i, it.get("goal"))
                          for i, it in enumerate(fo.get("items", [])) if isinstance(it, dict)]
            texts += [(lbl, _common._include_get(node, p))
                      for lbl, p in _common._include_bead_close_fields(node)]
            for label, text in texts:
                if isinstance(text, str):
                    m = _RUN_REF.search(text)
                    if m:
                        return f"node {node['id']!r} field {label!r} reference {{run.{m.group(1)}}}"
            return None
        for node in graph["nodes"]:
            bad = _dangling(node)
            if bad:
                raise ValueError(f"run_context seed cannot bind {bad}: a seed only appends to "
                                 "context — pass a map so the reference is substituted")
        byid = {n["id"]: n for n in graph["nodes"]}
        def agent_ancestor(nid, seen):
            for parent_id in byid[nid].get("after", []):
                if parent_id in seen:
                    continue
                parent = byid[parent_id]
                if parent.get("type", "agent") == "agent" or agent_ancestor(parent_id, seen | {parent_id}):
                    return True
            return False
        nodes = []
        roots = 0
        for n in graph["nodes"]:
            n = dict(n)
            if n.get("type", "agent") == "agent" and not agent_ancestor(n["id"], {n["id"]}):
                n["context"] = (n.get("context") + "\n\n" if n.get("context") else "") + binding
                roots += 1
            nodes.append(n)
        if not roots:
            raise ValueError("run_context seed requires at least one first-wave agent")
        return dict(graph, nodes=nodes)
    if not isinstance(binding, dict) or not binding:
        raise ValueError("run_context must be a non-empty string or non-empty map of string bindings")
    for key, value in binding.items():
        if not isinstance(key, str) or not _RUN_KEY.fullmatch(key):
            raise ValueError(f"run_context invalid key {key!r}: expected identifier")
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"run_context[{key!r}] must be a non-empty string")
    def render(text, fanout=False):
        used = set()
        def replace(match):
            key = match.group(1)
            if not _RUN_KEY.fullmatch(key):
                raise ValueError(f"run_context malformed reference {match.group(0)!r}")
            if key not in binding:
                raise ValueError(f"run_context missing key {key!r} for {match.group(0)}")
            used.add(key)
            return binding[key]
        out = _RUN_REF.sub(replace, text)
        if fanout:
            # The runner re-renders fan-out goals per item (wf.fmt_goal): a bound
            # value containing braces would be interpolated a SECOND time with
            # item fields, contradicting the no-interpolation-of-substituted-
            # values contract. Reject before any run write, like every other
            # malformed binding.
            for key in used:
                if "{" in binding[key] or "}" in binding[key]:
                    raise ValueError(
                        f"run_context[{key!r}] must not contain braces when bound into a "
                        "fan-out goal — the runner re-interpolates fan-out goals per item")
        return out

    def _render_bc(n):
        # est-h2pna: bead_close store/id/actor join the run_context map surface;
        # the rendered value carries the door's existing shape checks.
        for _lbl, _p in _common._include_bead_close_fields(n):
            n = _common._include_set(n, _p, render(_common._include_get(n, _p),
                                                   fanout=False))
        _bc_rendered_check(n)
        return n

    if library_sourced:
        nodes = []
        for original in graph["nodes"]:
            n = original
            fan = isinstance(n.get("fanout"), dict)
            for label, path in _common._include_text_fields(original):
                n = _common._include_set(n, path, render(
                    _common._include_get(original, path),
                    fanout=label.startswith("fanout.") or (label == "goal" and fan)))
            n = _render_bc(n)
            nodes.append(n)
        return dict(graph, nodes=nodes)
    nodes = []
    for original in graph["nodes"]:
        n = dict(original)
        fan = n.get("fanout") if isinstance(n.get("fanout"), dict) else None
        # 1.1 (RATIFY F2): `profile` is rendered here, BEFORE profile validation, so a
        # graph can name its teammate per launch ({"profile": "{run.reviewer}"}).
        # #459 G2 (est-rza3t): `repo` mirrors profile exactly — rendered before the
        # runner's lane-boot gate reads it, so a traveling pack can name its git lane
        # per launch and the mechanical lane guards (incomplete_work/lane_wreckage)
        # reach portable graphs.
        for field in ("goal", "context", "question", "profile", "repo"):
            if isinstance(n.get(field), str):
                # issue #7: a fan-out node's OWN goal is the runner's fallback
                # template (wf.py: fo.goal or node.goal -> fmt_goal) whenever
                # items resolve without their own goals — and with items_from
                # the door cannot know that at launch. Treat it as fan-out
                # territory: braces-bearing bound values reject like any
                # other fan-out binding instead of re-interpolating per child.
                n[field] = render(n[field], fanout=(field == "goal" and fan is not None))
        if fan is not None:
            fanout = dict(n["fanout"])
            if isinstance(fanout.get("goal"), str):
                fanout["goal"] = render(fanout["goal"], fanout=True)
            if isinstance(fanout.get("items"), list):
                fanout["items"] = [dict(item, goal=render(item["goal"], fanout=True))
                                   if isinstance(item, dict) and isinstance(item.get("goal"), str)
                                   else item for item in fanout["items"]]
            n["fanout"] = fanout
        n = _render_bc(n)
        nodes.append(n)
    return dict(graph, nodes=nodes)


def _run_context_contract(graph, binding):
    """#126 (est-syim): resolve a graph's run_context contract against the launch binding.
    Returns (effective_binding_or_None, None) on success, (None, typed_error) on refusal.
    Contract defaults fill only where the launch is silent; a launch binding overrides
    them. A seed (string) binding can never satisfy a contract — contracts speak map.
    The refusal is a TYPED door error enumerating the missing keys, raised BEFORE any
    run write."""
    contract = graph.get("run_context")
    if isinstance(binding, str):
        return None, {"error": "run_context seed cannot satisfy a graph run_context "
                               "contract — pass a map binding the contract's required keys",
                      "field": "run_context", "error_type": "run_context_contract_seed"}
    eff = dict(contract.get("defaults") or {})
    if isinstance(binding, dict):
        eff.update(binding)
    missing = [k for k in (contract.get("required") or []) if k not in eff]
    if missing:
        return None, {"error": f"run_context contract: missing required key(s) "
                               f"{json.dumps(missing)} — bind them in run_context or add "
                               "contract defaults",
                      "field": "run_context", "error_type": "missing_run_context_keys",
                      "missing_run_context_keys": missing}
    return (eff or None), None


def _params_resolve(graph, binding):
    """est-bwv0h: resolve a graph's `params` contract into the EFFECTIVE binding and the
    materialized (seam-free) graph — accumulating EVERY violation into one door refusal.
    Returns (graph_or_None, effective_binding_or_None, violations=[{slot,msg}]).
    Laws, in order: supplied keys must be declared (an undeclared key is a typo, not a
    hint); values are non-empty strings; tune values live inside the domain; tune
    defaults fill where the launch is silent (they ride the stamp — an unstamped default
    is the fb-572 disease, a stamped one is just ergonomics). `where` then decides
    presence at door time: effective value outside `in` removes the node, and removal
    cascades to descendants (the on_skip:prune grammar, applied before the graph exists
    rather than after it dies). `by` then patches surviving nodes per effective value
    (deterministic sorted order; the seam is popped — the concrete graph that ships in
    graph.json carries NO gates: what you read IS what runs). Finally totality on the
    FINAL graph: a referenced pin that stayed unbound refuses, and a supplied value the
    final graph never binds refuses (a bound value silently unbuilt is the exact defect
    class this seam exists to kill). Structural well-formedness was validated upstream
    (params_errors via structural_graph_errors) — this function may assume it."""
    p = graph["params"]
    violations = []
    def V(slot, msg):
        violations.append({"slot": slot, "msg": msg})
    if isinstance(binding, str):
        return None, None, [{"slot": "run_context",
                             "msg": "a seed (string) binding cannot satisfy a params contract — pass a map"}]
    binding = binding or {}
    nodes0 = [n for n in graph["nodes"] if isinstance(n, dict)]
    # A tune slot that drives where/by is consumed BY THE MATERIALIZATION ITSELF — the
    # ladder's whole point is that depth=light uses depth by removing the deep lane.
    # Only text refs can orphan a value; a gate slot is never "unused".
    gate_slots = set()
    for n in nodes0:
        w = n.get("where")
        if isinstance(w, dict) and isinstance(w.get("param"), str):
            gate_slots.add(w["param"])
        b = n.get("by")
        if isinstance(b, dict):
            gate_slots.update(k for k in b if isinstance(k, str))
    eff = {slot: d["default"] for slot, d in p.items()
           if isinstance(d, dict) and d.get("kind") == "tune" and "default" in d}
    for key in sorted(set(binding) - set(p)):
        V(str(key), "unknown binding key — with a params block the contract is TOTAL "
                    "(typo, or an undeclared slot)")
    for key in sorted(set(binding) & set(p)):
        val = binding[key]
        d = p[key] if isinstance(p[key], dict) else {}
        if not isinstance(val, str) or not val.strip():
            V(key, "bound value must be a non-empty string")
            continue
        if d.get("kind") == "tune" and val not in (d.get("domain") or []):
            V(key, f"value {val!r} outside the domain {d.get('domain')}")
            continue
        eff[key] = val
    # No early return: materialization on the VALID subset so the final totality pass
    # can join its violations — one refusal must enumerate every defect, not just the
    # first field the caller tripped on.
    nodes = [dict(n) for n in nodes0]
    removed = {n.get("id") for n in nodes
               if isinstance(n.get("where"), dict)
               and eff.get(n["where"].get("param")) not in n["where"].get("in", [])}
    changed = True
    while changed:                      # cascade-prune: a child of a removed parent dies too
        changed = False
        for n in nodes:
            nid = n.get("id")
            if nid not in removed and removed & set(n.get("after") or []):
                removed.add(nid)
                changed = True
    kept = [n for n in nodes if n.get("id") not in removed]
    if not kept:
        V("*", "where gates removed every node — this binding launches an empty graph")
        return None, None, violations
    for n in kept:
        b = n.get("by")
        if isinstance(b, dict):
            for slot in sorted(b):
                patch_ = (b[slot] or {}).get(eff.get(slot))
                if isinstance(patch_, dict):
                    n.update({k: patch_[k] for k in sorted(patch_)})
        n.pop("where", None)
        n.pop("by", None)
    final_refs = _common.run_context_contract({"nodes": kept})["refs"]
    for slot in sorted(p):
        d = p[slot] if isinstance(p[slot], dict) else {}
        if slot in eff:
            if slot not in final_refs and not (d.get("kind") == "tune" and slot in gate_slots):
                V(slot, "value supplied but the launched graph never binds it (the where/by "
                        "materialization removed its only reference) — a bound value must be built")
        elif d.get("kind") == "pin" and slot in final_refs:
            V(slot, "required pin is unbound — pin slots carry run content and are never defaulted")
    if violations:
        return None, None, violations
    concrete = dict(graph, nodes=kept)
    # est-7m6wv P-02 (horde): the WHOLE contract is popped, not just the node
    # seams — graph.json is the fully concrete graph. The launch contract lives
    # in run.json meta.binding (the stamp is the law); a committed params block
    # could only ever go stale beside that stamp, and a stale declaration is
    # exactly the disease class of this estate.
    concrete.pop("params", None)
    return concrete, eff, []


def _profile_error(graph):
    """1.1 (RATIFY F2): node `profile:` validation — AFTER `{run.KEY}` rendering, BEFORE any
    write/spawn. Launcher identity comes from the door's own HERMES_HOME, else the owner's
    `settings.profile` (#41, env-blind gateways) — never a graph arg.
    Same error shape as _validation_error."""
    errs = _common.profile_errors(graph["nodes"], launcher=_common.launcher_profile(),
                                  profiles_dir=_common.profiles_root())
    errs = errs + _common.read_only_profile_errors(graph["nodes"],
                                                   profiles_dir=_common.profiles_root())
    if not errs:
        return None
    _common.stamp_error_examples(errs)   # z79: rejection rows carry `example`
    first = errs[0]
    return _refusal(errs, error=f"graph invalid: node {first['node']}: {first['msg']}")

_TEAM_ARG_CAPS = {"team": 64, "lane_key": 128}

def _team_arg_key_error(key, value):
    """The ONE capped-string validator behind `team`/`lane_key` (exec W2 w2-004 merge):
    non-empty string of at most _TEAM_ARG_CAPS[key] characters; returns the error dict or None."""
    cap = _TEAM_ARG_CAPS[key]
    if not isinstance(value, str) or not value.strip() or len(value) > cap:
        return {"error": f"{key} must be a non-empty string of at most {cap} characters"}
    return None

def _team_args_error(args):
    """1.1 (RATIFY F1/F3): `team` (<=64) and `lane_key` (<=128) are optional non-empty strings."""
    for key in _TEAM_ARG_CAPS:
        if key in args and args[key] is not None:
            err = _team_arg_key_error(key, args[key])
            if err:
                return err
    return None

def _accepting_home():
    """The Hermes home this door accepts runs under: the ONE value
    _identity_stamps records as run.json `launch_home` and the dispatch probe
    child pins as HERMES_HOME, so the runs a batch admits and the probe that
    gates it always name the same gateway (est-aice1, est-ouq67)."""
    return _common.hermes_home()


def _identity_stamps(args, graph, lib_name=None):
    """1.1 (RATIFY F1): run.json identity keys, emitted ONLY when derivable — a no-team run
    under the default profile without WF_RUNS_ROOT adds NOTHING except launch_home (1.0.15
    key set plus the unconditional est-aice1 accepting-home stamp).
      dispatched_by  launcher profile name (door HERMES_HOME under <root>/profiles/, else the
                     owner's settings.profile — #41); omitted for default
      launch_root    the runs root the run was created under; recorded when it is not the
                     launcher's own default (WF_RUNS_ROOT or settings.runs_root set — #42)
                     or the launcher is a named profile
      launch_home    the resolved accepting Hermes home; ALWAYS recorded (est-aice1) so a
                     runner or watchdog tick from another profile of the same seat boots
                     the accepted graph against the home whose folders the door checked
      team/lane_key  run args, verbatim
      targets[]      distinct node `profile` names (sorted)
      graph_source   {name, owner, source, source_digest} when a library graph carries provenance
    """
    out = {"launch_home": str(_accepting_home())}
    launcher = _common.launcher_profile()
    if launcher != "default":
        out["dispatched_by"] = launcher
    if launcher != "default" or _common.runs_root_overridden() \
            or _common.settings_runs_root() is not None:
        out["launch_root"] = str(runs_root())
    for key in ("team", "lane_key"):
        if args.get(key):
            out[key] = args[key]
    targets = sorted({n["profile"] for n in graph.get("nodes", [])
                      if isinstance(n, dict) and isinstance(n.get("profile"), str) and n["profile"]})
    if targets:
        out["targets"] = targets
    prov = graph.get("provenance")
    if lib_name and isinstance(prov, dict):
        out["graph_source"] = {"name": lib_name, "owner": prov.get("owner"), "source": prov.get("source"),
                               "source_digest": prov.get("source_digest")}
    return out

def _lane_paths(key):
    """WRITE side: the resolved root (new entries land with their runs)."""
    stem = hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]
    root = runs_root() / "lanes"
    return root / f"{stem}.json", root / f"{stem}.lock"

def _lane_entry(key):
    # F1 #14: a lane entry saved under the launch root before the profile-home fix
    # stays visible from the scoped door, so an in-flight incumbent is still deduped
    # (one-time upgrade hazard otherwise: same lane_key admits a second runner while
    # the old one lives). Writes always go to the resolved root via _lane_paths.
    # est-1n7gx (collapse-to-one law): the incumbent pick is TOTAL — one file per
    # key (sha256 stem) so no within-root tie exists, and between the two possible
    # homes the resolved root always wins over the legacy twin (the probe order
    # below: resolved first, legacy only on a resolved-side miss). A key-mismatched
    # winning file refuses typed rather than falling through to the twin — the
    # refusal is part of the order, not a hole in it.
    stem = hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]
    resolved = _lane_paths(key)[0]
    entry = jload(resolved)
    if entry is None:
        for twin in _legacy_twin_roots(resolved.parent, "lanes")[1:]:
            entry = jload(twin / f"{stem}.json")
    if entry is not None and entry.get("lane_key") != key:
        return None, {"error": "lane_key hash collision"}
    return entry, None

def _last_event_ts(r):
    try:
        last = None
        for row in _common.iter_event_rows(r):
            last = row.get("ts") or last
        return last
    except OSError:
        return None

def _lane_state(key, entry):
    rid = entry.get("run_id")
    if not rid:
        return {"lane_key": key, "run_id": None, "unfinished": False}
    try:
        r = run_dir(rid)
        st = run_state(r)
    except ValueError:
        st = None
        r = runs_root() / "__invalid_lane_run__"
    state = st["status"] if st else "pending"
    # est-2ek.1.199: a lane entry CLAIMING a run whose dir does not exist on
    # disk is the postmortem's census-blind ghost — 'pending forever' made the
    # ledger loop sleep 6h. Surface it as an explicit orphaned-run status the
    # monitor/STALL line can read at plugin level. The dir check is what
    # distinguishes it from a not-yet-written-but-launching dir: at this point
    # the door has already passed (or refused) its durability proof, so a
    # claimed run without a dir is gone, not pending.
    if st is None and not r.is_dir():
        state = "orphaned"
    live = st.get("runner_live", False) if st else False   # A2 one-read law
    unfinished = state not in _common.TERMINAL_STATUSES
    return {"lane_key": key, "run_id": rid, "state": state,
            "runner_live": live, "unfinished": unfinished,
            "needs_resume": unfinished and not live, "last_event_ts": _last_event_ts(r)}

def _lane_key_error(key):
    return _team_arg_key_error("lane_key", key)

WHY_MIN = 80  # #50: the why-not-library receipt floor (charcount)

def _submit_dir():
    return runs_root() / "inbox"

def _slug(name):
    return "".join(c for c in str(name or "").lower() if c.isalnum() or c in "-_")[:24] or "graph"

def act_submit(args):
    """#50 (epic #49): submit a hand-rolled graph for STUDY — the quarantine inbox
    under runs_root()/inbox, never the library. The why-not-library receipt is
    REQUIRED (>=WHY_MIN chars): the nudge that makes 'why didn't the library cover
    it?' part of the cost of hand-rolling. The graph is validated by the SAME
    `_validation_error` act_run uses — no second validator. A second submit with
    the identical graph digest from the same submitted_by is a DEDUPE HINT, not a
    bounce: the existing id is reported. Submit validates the PLAIN form: it does
    not run the include expansion choke point, so a composite whose parent wires
    `alias__id` refs is refused as an unknown id, while a ref-free composite is
    stored in author form as-is (the study inbox stays a plain-graph lane; the
    quartermaster reads it against the shelf). Nothing here auto-joins the library —
    promotion/decision is the quartermaster's operator-gated loop; door stores only.
    Consent shape mirrors save: this is a model-reachable write to runs_root; the
    launcher-consent bounce belongs to run, where profile gates are enforced."""
    graph, bad = _input_graph(args)
    if bad:
        return bad
    if graph is None:
        return {"error": "submit needs graph or graph_path"}
    why = args.get("why_not_library")
    if not isinstance(why, str) or not why.strip():
        return {"error": "submit requires why_not_library: what the library lacks "
                         f"(>= {WHY_MIN} chars) — run `workflow library` first"}
    if len(why.strip()) < WHY_MIN:
        return {"error": f"why_not_library too short: {len(why.strip())} chars, "
                         f"needs >= {WHY_MIN} — name the library entries you checked "
                         "and what shape you needed"}
    lane = args.get("lane")
    if lane is not None and (not isinstance(lane, str) or not lane.strip() or len(lane) > 128):
        return {"error": "lane must be a non-empty string of at most 128 characters"}
    bad = _validation_error(graph)
    if bad:
        return bad
    digest = _common.source_digest(graph)
    submitted_by = _common.launcher_profile()
    d = _submit_dir()
    d.mkdir(parents=True, exist_ok=True)
    # Dedupe BEFORE any write: same node-set digest + same submitter = the same
    # study item restated. Report the existing id; never a second copy, never a bounce.
    for existing in sorted(d.glob("*.json"), reverse=True):
        e = jload(existing)
        if not isinstance(e, dict):
            continue
        if e.get("submitted_by") == submitted_by \
                and _common.source_digest(e.get("graph")) == digest:
            return {"deduped": True, "existing": existing.stem,
                    "hint": f"already in the study inbox: workflow inbox (id {existing.stem})"}
    ts = datetime.now(timezone.utc)
    rid = ts.strftime("%Y%m%d-%H%M%S") + "-" + _slug(graph.get("name"))
    n, path = 0, None
    _effect_arm()
    while True:  # collision-resistant exclusive create (same law as _create_run)
        cand = d / f"{rid if n == 0 else rid + '-' + str(n)}.json"
        try:
            fd = os.open(cand, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
            path = cand
            break
        except FileExistsError:
            n += 1
    _effect_mark(path.stem if path is not None else None)
    entry = {"submitted_at": ts.isoformat(timespec="seconds"),
             "submitted_by": submitted_by,
             "why_not_library": why,
             "lane": lane,
             "graph": graph}
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(entry, f, ensure_ascii=False, indent=2)
    return {"ok": True, "submitted": path.stem, "digest": digest,
            "hint": "quarantined for study (quartermaster's loop decides promotion); "
                    "this submit did NOT join the library"}

def act_inbox(args):
    """Two inbox halves, one action name, never in conflict (a child's steer env and a
    maintainer's query never coexist in one invocation):

    CHILD-SIDE (B1, feedback #13/#40, unchanged): with baked steer env, the child pulls
    its late steering lines — see _steer_lines; a stranger without the env simply has
    nothing to pull.

    MAINTAINER-SIDE (#50, read-only): list `workflow submit` study items newest-first
    for the quartermaster / maintainer's operator-gated consume loop — explicit with
    `kind:"submissions"`, or as the fallback for any caller that is not a live child
    pull. LIST ONLY: nothing here promotes, deletes, or joins the library — door
    stores, the operator decides. (A door inherited by a descendant process that never
    had its steer file written is not a live pull — no file, no child branch.)"""
    kind = args.get("kind")
    f, c = os.environ.get("HERMES_WF_STEER_FILE"), os.environ.get("HERMES_WF_STEER_CURSOR")
    if kind is None and f and c and Path(f).is_file() and Path(c).is_file():
        try:
            hwm = int(os.environ.get("HERMES_WF_STEER_HWM", "0"))
        except ValueError:
            hwm = 0
        texts, n, steer_line_ids = _steer_lines(f, c, hwm, with_ids=True)
        if n:  # #17: the pull is a fact — log it beside the cursor advance
            try:
                # 1.1 (RATIFY F1): the runner bakes HERMES_WF_RUN_DIR (absolute); prefer it over
                # deriving the run dir from the steer file path (same dir in every legacy spawn).
                # #17: steer is only real if it lands in events.jsonl.
                run_dir_env = os.environ.get("HERMES_WF_RUN_DIR", "")
                fields = {"node": os.environ.get("HERMES_WF_STEER_NODE"),
                          "spawn": os.environ.get("HERMES_WF_STEER_SPAWN"), "pulled": n}
                if steer_line_ids is not None:
                    fields["steer_line_ids"] = list(steer_line_ids)
                graph_revision = os.environ.get("HERMES_WF_STEER_GRAPH_REVISION", "")
                if re.fullmatch(r"[0-9]+:[0-9a-f]{16}", graph_revision):
                    fields["graph_revision"] = graph_revision
                _effect_arm()
                _common.append_event(Path(run_dir_env) if run_dir_env else Path(f).parent.parent,
                                     "steer.consumed", **fields)
                _effect_mark()
            except OSError:
                pass
        return {"ok": True, "steering": texts, "pulled": n,
                "node": os.environ.get("HERMES_WF_STEER_NODE"),
                "spawn": os.environ.get("HERMES_WF_STEER_SPAWN")}
    if kind not in (None, "submissions"):
        return {"ok": False, "error": f"unknown inbox kind {kind!r} (omit, or 'submissions')"}
    d = _submit_dir()
    rows = []
    if d.is_dir():
        for p in sorted(d.glob("*.json")):
            e = jload(p)
            if not isinstance(e, dict) or "graph" not in e:
                continue  # a half-written/foreign file lists as nothing, never a crash
            graph = e.get("graph") if isinstance(e.get("graph"), dict) else {}
            rows.append({"id": p.stem,
                         "submitted_at": e.get("submitted_at"),
                         "submitted_by": e.get("submitted_by"),
                         "lane": e.get("lane"),
                         "why_not_library": e.get("why_not_library"),
                         "nodes": len(graph.get("nodes") or [])})
    rows.sort(key=lambda r: (str(r.get("submitted_at") or ""), str(r.get("id") or "")),
              reverse=True)  # newest-first; ids break same-second ties
    if kind is None and not rows:
        return {"ok": False,
                "error": "not a workflow child spawn (no baked steer env) and the study "
                         "inbox is empty: workflow submit quarantines hand-rolled graphs here"}
    return {"ok": True, "inbox": rows, "total": len(rows),
            "hint": "list only — promotion to the library is the quartermaster's "
                    "operator-gated loop; consume off-box, door never auto-joins"}

def _from_unknown_error(name, probed=()):
    """Name the missing recipe and the roots this call actually consulted — facts,
    never a command; closest names ride the same library walk discovery uses.

    est-orcj9.65: both root sections read off work THIS call performed, so "the
    library is empty" cannot mislead when the recipe sits on disk under another
    root (the 2026-12-02 starvation symptom; verdict comments 7469283885 and
    7482184323). `searched roots:` rides the resolver's probe record (`probed` —
    the _lib_read path list; empty for a discovery-only miss, where act_library
    runs no lookup at all; the private pair needs no probe, because the closest-name
    walk stats both roots on every call) and carries packaged only when the lookup
    probed inside it. `not searched:` names the fallback that never applied; a
    private file the walk read and could not list is named with the walk's own
    reason.

    OPERATOR RULING, round 4 (verdict comment 7484085531; the lane owner owns the
    shape): no recovery advice. The `re-ask with from=` / `run with from=` commands
    stacked on the single tracked ask, and the packaged probe that predicted whether
    another spelling would resolve, are deleted — every hold after the first
    attacked that advice, and the reviewer followed the discovery reply's command
    into the same malformed shadow that had just stopped the lookup. Lookup
    precedence is untouched, and the reply path stats packaged not at all."""
    rows, _skipped, quarantined = _library_rows()
    names = [r["name"] for r in rows]
    closest = _did_you_mean(name, names)
    err = (f"no library graph named {name!r}"
           + (f"; closest: {', '.join(closest)}" if closest else
              ("; the library is empty" if not names else "")))
    n = str(name or "").strip().lower()
    bare = n[len(_GENERAL_PREFIX):] if n.startswith(_GENERAL_PREFIX) else n
    qualified = n.startswith(_GENERAL_PREFIX) and bool(LIB_OK.match(bare))
    roots = _library_roots()
    packaged = _packaged_general_root()
    probed_paths = [Path(str(p)) for p in probed]
    packaged_root = Path(str(packaged))
    probed_packaged = any(p.parent == packaged_root for p in probed_paths)
    searched = [f"{roots[0]} (resolved runs_root library)"]
    if len(roots) > 1:
        searched.append(f"{roots[1]} (legacy launch-root library)")
    if probed_packaged:
        searched.append(f"{packaged} (packaged general root)")
    err += "; searched roots: " + ", ".join(searched)
    if not probed_packaged:
        err += f"; not searched: {packaged} (packaged general root)"
        if not qualified:
            err += ("; the packaged general root is read-only and answers only a"
                    " 'general/<name>' ask")
        elif not probed_paths:
            err += ("; the library listing walks the private shelf only — the packaged"
                    " root is consulted by an exact lookup")
    # The stop point, as fact: the walk's quarantine record names the private file it
    # read and could not list, and its `name` is the suffix-free relative path, so
    # `_lib_entry_path` can resolve only that file (the walk's own first-seen law).
    # When no record resolves (a directory or an unreadable root standing in its
    # place), the fail-open os.path.exists probe names the probed path instead.
    # Never a prediction about another spelling; never an instruction.
    stuck = next((q for q in quarantined if str(q["name"]).lower() == n), None)
    shelf_file = _lib_entry_path(stuck["name"]) if stuck else None
    if stuck and shelf_file:
        err += f"; the private {shelf_file} is on the shelf but {stuck['reason']}"
    elif probed_paths and os.path.exists(str(probed_paths[0])):
        err += f"; the private {probed_paths[0]} shadowed this lookup"
    out = {"error": err, "error_class": "library_not_found", "closest": closest,
           "hint": "workflow library lists recipes; run with graph or graph_path launches a one-off without saving"}
    return out

def _node_id_warnings(graph):
    """s12-adjacent readability advice only; never rename or refuse a node."""
    warnings = []
    for node in graph["nodes"]:
        node_id = node["id"]
        if len(node_id) == 1 or re.fullmatch(r"[aeiou]+", node_id, re.IGNORECASE):
            warnings.append(
                f"s12 node_id: {node_id!r} is single-character or vowel-only; "
                "use a readable 1-3 word id such as 'scan_nodes' "
                "(advisory; execution unchanged)")
    return warnings


def _fan_race_advisories(graph):
    """ONE composition site for the est-orcj9.604 implicit-fan-race advisory
    (w3-09). Save, validate, run and amend each used to recompose the same row
    set inline; the rule now lives at one seam, so a change to what the author
    is told cannot land on three faces and miss the fourth."""
    return _common.fan_default_race_warnings(graph)


def _fan_quorum_echo(graph):
    """The effective commit bar each fan-out node will run with (w3-09), echoed
    in the run reply so the number is a fact, not something the author infers
    from the advisory paragraph. Literal `items` only: an `items_from` wave is
    sized at launch and this door never guesses the count (the advisory still
    warns on it). Same arithmetic as the runner — wfcommon.fan_quorum_face."""
    rows = {}
    for n in graph.get("nodes") or []:
        if not isinstance(n, dict):
            continue
        fo = n.get("fanout")
        if not isinstance(fo, dict) or not isinstance(fo.get("items"), list):
            continue
        n_wave = len(fo["items"])
        mode, _race, _quorum, bar = _common.fan_quorum_face(fo, n_wave)
        rows[n["id"]] = {"items": n_wave, "quorum": bar, "mode": mode}
    return rows


def _launch_warnings(args, graph, lib_name):
    """One advisory composer for the launch path (act_run dry_run preview and
    _create_run): node-id advice (s12), the #475 wall-invariant law, the
    est-orcj9.44 goal-placeholder warning, the est-orcj9.604 implicit-fan-race
    warning, and the l8i unlabeled-shelf warning, in that order. Warn, never
    block; callers keep the #475 no-empty-key law at each site — run_warnings
    is set only when this list is non-empty."""
    return (_node_id_warnings(graph) + _common.wall_invariant_warnings(graph)
            + _common.agent_goal_placeholder_warnings(graph)  # est-orcj9.44: warn, never refuse
            + _common.cited_path_warnings(graph)              # est-oochu: plan-time-fiction path citation
            + _fan_race_advisories(graph)                     # est-orcj9.604: the default race is named, not silent
            + _unlabeled_shelf_warnings(args, graph, lib_name))


def _arm_from_launch(out):
    """est-ip975 PR-2: arm the watchdog tick once a launch is ACCEPTED, at the
    act_run tail — AFTER the lane flock has been released. The measured law for
    this seam: inside the flock (the first hook shape) a cold cron.jobs import
    (~5-6 s on core-installed hosts) serializes two-process claim contention
    past the incumbent's life and breaks dedupe (test_11_integration_claim,
    two run_ids); a runner-boot fork is re-adopted by the runner's own #61b
    census and gets its SIGTERM death attributed to the claimed node
    (gateway_sigterm_detach_6226 C, red 2/2 on CI). Post-flock the arm costs
    the winner's response latency only — the loser dedupe path returns
    untouched, the flock window stays tight, and no runner census can ever
    see the arm. Fail-open: a core-less host or a copy without the watchdog
    file never fails a launch; the tick re-arms itself while runs stay
    active, so a miss self-heals."""
    if not isinstance(out, dict) or not out.get("run_id"):
        return
    try:
        wd = _watchdog_module()   # the ONE door-side watchdog loader (redrive's)
        if wd is not None:
            wd.ensure_tick()
    except Exception:
        pass


def act_start(args):
    """start: prose or five-line yaml in, dispatched run out (bd_2026-11-13-9i1).

    Thin by design: the synthesizer (wfstart.py) owns every default, the run
    door owns every gate. This function only (1) parses+synthesizes, (2) hands
    the graph to act_run — so the full existing admission pipeline (door
    validation, defaults/shape-census bake, policy, route resolve, lane
    dedup, durability proof, detached spawn) applies verbatim — and (3) stamps
    the watch command. The reply also carries `start_nodes` (w3-32): the shape
    this synthesizer inferred and the max_turns/timeout the door baked, read
    off the very graph the launch wrote — the caller never has to guess which
    budget class an eight-word keyword table picked.
    """
    spec, refusal = _wfstart.parse_start(args.get("goal"))
    if refusal:
        return refusal
    graph = _wfstart.synthesize(spec)
    if args.get("name"):
        graph["name"] = args["name"]
    team = args.get("team")
    lane_key = args.get("lane_key") or _wfstart.lane_key(graph["name"], team)
    run_args = {"graph": graph, "lane_key": lane_key}
    if isinstance(args.get("_session_id"), str) and args["_session_id"]:
        run_args["_session_id"] = args["_session_id"]   # est-sy342.110: the depth
    if team is not None:                                # join must see the caller
        run_args["team"] = team
    if args.get("dry_run"):
        run_args["dry_run"] = True
    out = act_run(run_args, _start_echo=True)
    if out.get("run_id"):
        out["watch"] = f'workflow{{action:"status",run_id:{out["run_id"]}}}'
    return out


# ---------- est-sy342.110 (issue #447): nested-workflow depth gate ----------
# Owner ruling 2026-12-09: a workflow's nodes may launch their own workflows,
# bounded by ONE settable knob WORKFLOW_MAX_DEPTH (default 3). The DOOR counts
# nesting — it is the only run launcher, and every launch path (run/start,
# dispatch, and the `wf.py dispatch`/`wf.py dispatch-gate` CLI verbs that
# spec-load this door) passes through act_run/act_dispatch here (acceptance #2).
# Resolution order is a TRUST order:
#
#   1. The caller's SESSION row — the same read-only title join as the
#      est-sy342.74 delete fence (`sessions.title = wf:<run>:<node>...#a<attempt>`).
#      A gateway-served child MUST resolve here: its client env is bound
#      per-session and the runner's HERMES_WF_* pins never reach the gateway
#      (core agent/session_client_env.py `_travels` drops HERMES_* names), so an
#      env read there is at best absent and at worst a gateway-wide leak. The
#      child's OWN run dir, joined from the title, carries the durable record:
#      run.json `depth` (legacy dirs: no key = depth 1) and the parent stamp is
#      the joined run id itself. A row with a NON-wf title PROVES the caller is
#      no workflow child — depth 0, ambient env pins cannot impersonate an
#      operator launch from a lane shell. A wf title whose run record cannot be
#      read refuses FAIL-CLOSED (a child with an erased parent must not buy
#      free nesting); a missing row/db is unprovable either way and falls
#      through — a capacity knob fail-opens like the fence, it is not a sandbox.
#   2. Env pins, for CLI-spawned callers (and for the door spec-loaded inside a
#      runner process or a `wf.py dispatch` child, each of which stamps its own
#      env at boot / carries them through the spawn env):
#        HERMES_WF_RUN_DIR — the run dir; its record wins (direct children of
#          the runner, or any process whose env the runner's Popen built);
#        WF_RUN_ID / WF_RUN_DEPTH — the travel-able pair. Core's client-env
#          filter (agent/session_client_env.py `_travels`) drops every HERMES_*
#          name from a session's tool env, so a served node's `Bash(wf.py
#          dispatch …)` child can ONLY be pinned by non-HERMES names; the pair
#          is written for `terminal.client_env_passthrough` to carry. A depth
#          pin with its id pin resolves through the record (record over pin);
#          a depth pin ALONE is IGNORED (est-sy342.118 item 3 / FU5 operator
#          ruling: a number that cannot name its run proves no child — a
#          partial passthrough that lists WF_RUN_DEPTH without WF_RUN_ID buys
#          top-level depth, not nesting credit); a malformed pin proves nothing,
#          is ignored, and cannot inflate the caller to a child.
#   3. Otherwise the caller is no child: the new run is depth 1, no parent
#      (acceptance #3).

_RUN_DEPTH_ENV = "WF_RUN_DEPTH"            # exported by the runner at boot into
_RUN_ID_ENV = "WF_RUN_ID"                  # its own env and every child spawn env
_WF_TITLE_PREFIX = "wf:"                   # the child session key's prefix (fence law)


def _depth_run_meta(run_dir):
    """The caller-run half of the join: dict, or None when unreadable."""
    try:
        m = jload(Path(run_dir) / "run.json", None)
    except (OSError, ValueError):
        return None
    return m if isinstance(m, dict) else None


def _depth_of_rec(meta):
    """The stamped depth of a run record; a pre-#447 run is top-level by law."""
    d = meta.get("depth")
    return d if isinstance(d, int) and not isinstance(d, bool) and d >= 1 else 1


def _depth_session_join(session_id):
    """(run_dir_or_None, why) for the calling session. why is None when
    run_dir resolves, 'not-child' when the caller is PROVEN no workflow child,
    'record-gone:<run_id>' when the title names a child run whose record is
    unresolvable/unreadable, and 'unknown' when nothing is proven (no/bad id,
    no db, no row, transient db doubt). Read-only, uncached: launches are rare
    and run.json is durable once written."""
    if not isinstance(session_id, str) or not session_id:
        return None, "unknown"
    try:
        title = _common.session_title(session_id)   # the ONE state.db door
    except Exception:
        return None, "unknown"
    if not isinstance(title, str):
        return None, "unknown"            # no row: nothing proven
    if not title.startswith(_WF_TITLE_PREFIX):
        return None, "not-child"          # proven: an ordinary session
    skey = title.split("#a", 1)[0]        # metrics' own key split (fence law)
    parts = skey.split(":")
    if len(parts) < 4:
        return None, "not-child"          # wf-prefixed, not a child session key
    rid = parts[1]
    try:
        run = _common.find_run(_valid_run_id(rid))
    except ValueError:
        return None, "not-child"
    if not (run / "run.json").is_file():
        return None, f"record-gone:{rid}"
    return run, None


def _depth_record_gone(rid, cap):
    """The fail-closed shape: a proven workflow child whose depth cannot be
    read. Same error_type as the cap refusal — the caller reads one class."""
    out = {"error": (f"workflow nesting cap: the calling workflow child's run record "
                     f"({rid}/run.json) is unreadable, so its depth cannot be proved under "
                     f"{_common.WORKFLOW_MAX_DEPTH_ENV}={cap}; launch refused "
                     f"(the run dir may have been reaped — launch from a session that is not "
                     f"a workflow child, or restore the record)"),
           "error_type": _common.WORKFLOW_DEPTH_REFUSAL,
           "knob": _common.WORKFLOW_MAX_DEPTH_ENV, "max_depth": cap,
           "parent_run_id": rid, "detail": "caller-run-record-unreadable"}
    return out


def _depth_gate(args):
    """(refusal_or_None, new_depth, parent_run_id, invalid_raw, cap). ONE knob read
    per call, fresh like the family law. Called at the head of every launch
    path, before the dry_run preview, the lane flock, the run dir and the
    first Popen — a refusal writes nothing (acceptance #4)."""
    cap, invalid_raw = _common.workflow_max_depth()
    caller_depth, parent = 0, None
    # The registry kwarg is the trust path, but it is NOT the only caller: the CLI
    # verbs (`wf.py dispatch`, `wf.py run`) exec the door and call handle() with NO
    # kwargs, and a gateway-SERVED node's shell carries HERMES_SESSION_ID with no
    # HERMES_WF_*/WF_RUN_* pins (core's client-env filter drops every HERMES_* name;
    # the nesting pair travels only under a seat's terminal.client_env_passthrough,
    # which the door cannot assume). Fall back to the same session read `_owner_stamp`
    # uses. The TRUST ORDER is unchanged — a served operator shell's own title proves
    # it is no workflow child ('not-child' → depth 1), so the fallback cannot
    # manufacture nesting that the session row does not show. (HOLD 7555933012 B1)
    sid = args.get("_session_id") or _session_env("HERMES_SESSION_ID")
    run_dir, why = (_depth_session_join(sid)
                    if isinstance(sid, str) and sid else (None, "unknown"))
    if run_dir is not None:
        rec = _depth_run_meta(run_dir)
        if rec is None:                   # raced with a reap between checks
            return _depth_record_gone(run_dir.name, cap), None, None, invalid_raw, cap
        caller_depth, parent = _depth_of_rec(rec), run_dir.name
    elif isinstance(why, str) and why.startswith("record-gone:"):
        # The join's proven-gone answer CARRIES the run id (`record-gone:<run_id>`);
        # an equality test against the bare word made this branch dead, and a proven
        # child with a reaped record then bought depth 1 — the accident the branch
        # exists to prevent, wearing the shape of a success. (HOLD 7555933012 B2)
        return _depth_record_gone(why.split(":", 1)[1], cap), None, None, invalid_raw, cap
    elif why == "unknown":                # nothing proven — env pins get their turn
        rec_dir = (os.environ.get("HERMES_WF_RUN_DIR") or "").strip()
        pin_id = (os.environ.get(_RUN_ID_ENV) or "").strip()
        try:
            pin_depth = int((os.environ.get(_RUN_DEPTH_ENV) or "").strip())
        except ValueError:
            pin_depth = 0
        if rec_dir:
            rec = _depth_run_meta(Path(rec_dir))
            if rec is None:               # the runner spawned us and our parent
                return _depth_record_gone(Path(rec_dir).name,   # record is gone — no free nesting
                                          cap), None, None, invalid_raw, cap
            caller_depth, parent = _depth_of_rec(rec), Path(rec_dir).name
        elif pin_depth >= 1 and pin_id:
            # A pin PAIR: the id must resolve to its record (fail-closed — an
            # id pin that cannot be a run or whose record is gone cannot buy
            # the launch free nesting); the record outranks the depth pin.
            try:
                rec = _depth_run_meta(_common.find_run(_valid_run_id(pin_id)))
            except ValueError:
                rec = None                # malformed id shape — reads as gone
            if rec is None:
                return _depth_record_gone(pin_id, cap), None, None, invalid_raw, cap
            caller_depth, parent = _depth_of_rec(rec), pin_id
        # elif pin_depth >= 1:  a depth-ONLY pin (no id, no run-dir record) is
        # IGNORED — est-sy342.118 item 3 / FU5 operator ruling: the number
        # alone cannot name the run it describes, so it proves no child and
        # buys no nesting credit (it used to be trusted as-is, which let a
        # stale depth in any ancestor shell inflate the caller).
    new_depth = caller_depth + 1
    if new_depth > cap:
        return (_common.depth_refusal(caller_depth, cap, invalid_raw, parent),
                None, None, invalid_raw, cap)
    return None, new_depth, parent, invalid_raw, cap


def _depth_knob_warning(raw, cap):
    """The launch-surface sentence for an invalid knob: the same honest line the
    stderr WARN carries, where the caller of THIS launch can actually read it."""
    return (f"{_common.WORKFLOW_MAX_DEPTH_ENV}={raw!r} is not a positive integer; "
            f"nesting is bounded by the default {cap}")


def _launch_depth_echo(out, depth, parent, knob_invalid, cap, baked_nodes=None):
    """The nested-launch echo on BOTH act_run returns (lane-key and plain):
    `depth`/`parent_run_id` ride the answer only past level 1 — a depth-1
    launch keeps the historic response key set byte-identical — and an invalid
    knob note joins run_warnings under the #475 no-empty-key law.

    `baked_nodes` is the `start` verb's echo (w3-32): the node defs the door
    just BAKED and wrote to graph.json, so the caller can read which shape the
    keyword table inferred and the max_turns/timeout the preset set without
    re-deriving either. A fresh launch only — the same predicate that keeps a
    deduped/refused reply free of depth keys keeps it free of a budget claim
    about a run this request did not create."""
    if not isinstance(out, dict) or out.get("error") or out.get("deduped"):
        return out
    if baked_nodes is not None:
        out["start_nodes"] = [{k: n.get(k) for k in
                               ("id", "shape", "max_turns", "timeout")}
                              for n in baked_nodes]
    if depth > 1:
        out["depth"] = depth
        out["parent_run_id"] = parent
    if knob_invalid is not None:
        out["run_warnings"] = (out.get("run_warnings") or []) + [
            _depth_knob_warning(knob_invalid, cap)]
    return out


def _exec_command_text(desc, limit=400):
    argv = [str(a)[:200] for a in (desc.get("argv") or [])]
    text = _common.shlex.join(argv)
    return text if len(text) <= limit else text[:limit - 1] + "…"


def _approval_gate_callable():
    """Resolve stock Hermes' plugin approval gate lazily and guarded.

    Returns (callable, None) on success, (None, reason) on any failure. Never
    raises: an exec node never runs without a live gate answer (fail closed).
    The private imports are allow-listed in tests/test_private_core_imports.py.
    """
    errs = []
    try:
        from approval.gate import request_tool_approval
        if callable(request_tool_approval):
            return request_tool_approval, None
        errs.append("approval.gate.request_tool_approval is not callable")
    except Exception as exc:
        errs.append(f"approval.gate: {type(exc).__name__}: {exc}")
    try:
        from tools.approval import request_tool_approval
        if callable(request_tool_approval):
            return request_tool_approval, None
        errs.append("tools.approval.request_tool_approval is not callable")
    except Exception as exc:
        errs.append(f"tools.approval: {type(exc).__name__}: {exc}")
    return None, "; ".join(errs) or "approval gate unavailable"


def _request_exec_approval(reason, rule_key):
    """Ask the human approval gate for one exec command identity.

    Returns (approved: bool, message: str). Anything other than an explicit
    approved=True dict answer fails closed (no silent fallback).
    """
    fn, err = _approval_gate_callable()
    if fn is None:
        return False, f"approval gate unavailable: {err}"
    try:
        res = fn("workflow", reason, rule_key=rule_key)
    except Exception as exc:
        return False, f"approval gate raised {type(exc).__name__}: {exc}"
    if isinstance(res, dict) and res.get("approved") is True:
        return True, ""
    if isinstance(res, dict):
        msg = res.get("message") or res.get("user_summary") or ""
        if not msg:
            msg = f"approval refused (outcome={res.get('outcome') or 'unknown'})"
        return False, str(msg)
    return False, "approval gate returned an unrecognized answer (fail closed)"


def _exec_refusal(graph_name, nid, desc, hash_, why):
    why = str(why or "approval refused").strip()
    if len(why) > 500:
        why = why[:499] + "…"
    return {
        "error": (f"exec approval required for node {nid!r} in graph {graph_name!r}: {why} — "
                  f"command: {_exec_command_text(desc)} "
                  f"(cwd {desc.get('cwd') or '.'}, approval {hash_[:12]}). "
                  "To allow it, approve the workflow approval prompt from an interactive "
                  "session that can answer (CLI or gateway chat), or amend the run from one; "
                  "nothing was written or run."),
        "error_type": "exec_approval_required",
        "node": nid, "argv_hash": hash_, "argv": list(desc.get("argv") or []),
        "hint": ("cron, single-query and unattended contexts cannot answer an approval "
                 "prompt; launch or amend the workflow from a session where a person can "
                 "approve it"),
    }


def _gate_exec_approvals(graph, *, existing_rows=None, gate_state=None):
    """Door-side exec approval gate (maintainer point 2, 2.9.2).

    Returns (refusal_or_None, rows_or_None). Every exec node in the effective
    graph gets an approved row bound to its exact descriptor hash. Distinct
    hashes are asked once; identical argv in several nodes shares one prompt
    and gets one row per node id. Existing per-run rows (amend) or shared
    grants (dispatch's gate_state) are reused without re-asking. Nothing is
    written here: the caller persists the rows before graph.json, or refuses
    before writing anything. A refused, unanswerable or unavailable gate fails
    closed with error_type exec_approval_required.
    """
    entries = []
    for n in graph.get("nodes") or []:
        if isinstance(n, dict) and n.get("type") == "exec":
            desc = _common.exec_approval_descriptor(n)
            entries.append({"node": n, "node_id": n.get("id"), "desc": desc,
                            "hash": _common.exec_approval_hash(desc),
                            "stdin_len": len((n.get("stdin") or "").encode("utf-8"))})
    if not entries:
        return None, None
    gname = graph.get("name") or "workflow"
    for e in entries:
        missing = _common.exec_env_missing_names(e["node"], os.environ)
        if missing:
            return {"error": (f"exec node {e['node_id']!r} declares environment "
                              f"variable(s) not set in this seat: {', '.join(missing)} — "
                              "set them and relaunch; nothing was written"),
                    "error_type": "exec_env_missing", "node": e["node_id"],
                    "missing": missing}, None
    if gate_state is not None:
        if gate_state.get("refusal"):
            return gate_state["refusal"], None
        existing_rows = gate_state.get("rows") or []
    entries_by_key = {(e["node_id"], e["hash"]): e for e in entries}
    merged = {}
    for r in (existing_rows or []):
        if not isinstance(r, dict) or r.get("decision") != "approved":
            continue
        key = (r.get("node_id"), r.get("hash"))
        e = entries_by_key.get(key)
        if e is not None and not _common.approval_row_matches(r, e["desc"]):
            continue          # forged/mismatched row is never reused: ask again
        merged[key] = dict(r)
    hash_rows = {}
    for r in merged.values():
        hash_rows.setdefault(r.get("hash"), r)
    by_hash = {}
    for e in entries:
        by_hash.setdefault(e["hash"], []).append(e)

    def _row_for(e, rule_key, approved_at):
        return {"node_id": e["node_id"], "hash": e["hash"],
                "argv": list(e["desc"]["argv"]), "cwd": e["desc"]["cwd"],
                "env": list(e["desc"]["env"]),
                "stdin_sha256": e["desc"]["stdin_sha256"],
                "approved_at": approved_at, "rule_key": rule_key, "decision": "approved"}

    out_rows = list(merged.values())
    for h, group in by_hash.items():
        missing = [e for e in group if (e["node_id"], h) not in merged]
        if not missing:
            continue
        if h in hash_rows and _common.approval_row_matches(hash_rows[h], group[0]["desc"]):
            src = hash_rows[h]
            for e in missing:
                row = _row_for(e, src.get("rule_key") or f"exec_node:{h}",
                               src.get("approved_at") or datetime.now(timezone.utc).isoformat(timespec="seconds"))
                merged[(e["node_id"], h)] = row
                out_rows.append(row)
            continue
        ids = [e["node_id"] for e in group]
        desc = group[0]["desc"]
        who = ", ".join(repr(i) for i in ids)
        reason = (f"exec node{'s' if len(ids) != 1 else ''} {who} in graph {gname!r}: "
                  f"{_exec_command_text(desc)} | cwd={desc['cwd'] or '.'} | "
                  f"env: {', '.join(desc['env'])} | stdin={group[0]['stdin_len']} bytes "
                  f"sha={desc['stdin_sha256'][:12] or '-'} (approval {h[:12]})")
        approved, msg = _request_exec_approval(reason, f"exec_node:{h}")
        if not approved:
            bad = _exec_refusal(gname, ids[0], desc, h, msg)
            if gate_state is not None:
                gate_state["refusal"] = bad
            return bad, None
        at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        for e in group:
            row = _row_for(e, f"exec_node:{h}", at)
            merged[(e["node_id"], h)] = row
            out_rows.append(row)
        hash_rows[h] = next(r for r in out_rows if r.get("hash") == h)
    final = {}
    for r in out_rows:
        final[(r.get("node_id"), r.get("hash"))] = r
    rows = sorted(final.values(),
                  key=lambda r: (str(r.get("node_id", "")), str(r.get("hash", ""))))
    if gate_state is not None:
        gate_state["rows"] = rows
    return None, rows


@_credential_launch_scope
def act_run(args, *, _start_echo=False, _exec_gate=None):
    """`_start_echo` is the `start` verb's private hand-off (w3-32): the reply
    carries the baked node budgets of the graph THIS call wrote. Never a
    second defaulting pass, never a key about a run this request did not
    create (dedupe/refusal/dry-run all return before the echo)."""
    # est-sy342.110 (#447): the depth gate is the FIRST act of every launch —
    # before the version handshake, the bake, the ping, the lane flock, the run
    # dir and the first Popen, so a launch past the cap pays nothing, writes
    # nothing, and a dry_run PREVIEW of it answers with the same refusal the
    # real launch would (acceptance #2/#4).
    _depth_bad, _new_depth, _parent_run, _knob_invalid, _depth_cap = _depth_gate(args)
    if _depth_bad:
        return _depth_bad
    graph, bad = _input_graph(args, library=True)
    if bad:
        return bad
    # #50: general/ names keep their prefix; from is truth past the ONE door.
    lib_name = _lib_rel_name(_lib_path(args["from"])) if args.get("from") else None
    if graph is None:
        return {"error": "run needs graph, graph_path or from=<library name>"}
    bad = _team_args_error(args)          # 1.1 (RATIFY F1/F3): team / lane_key shapes
    if bad:
        return bad
    # The NAME law is the structural validator's own ("name must be a
    # non-empty string", wfcommon.validate_structural_graph), enforced by the
    # admission pipeline below. A pre-pipeline fast check used to shadow it;
    # w2-09 then moved validation behind that check, so a blank/None name
    # short-circuited with a bare scalar refusal and CONCEALED the graph's and
    # nodes' defect rows (pre-pipeline, _validation_error ran first and the
    # caller saw them). One grammar, one envelope: the name rides the effective
    # graph into the same validator as every other defect.
    name = args.get("name", graph.get("name", "workflow"))
    graph = dict(graph, name=name)

    def _bind(g, ctx):
        # The launch-only binder rides _admission's seam (w2-09): includes are
        # expanded, the graph is validated and defaults-filled by the pipeline
        # before submit-state binding runs — the same order the door has always
        # used, now the same ORDER for every graph verb.
        nonlocal args
        g, args, extras, bad2 = _bind_launch(g, args, lib_name, ctx["includes"])
        if bad2:
            return None, bad2
        ctx.update(extras)
        return g, None

    # ONE admission pipeline (w2-09): include expansion, structural/node/knob
    # validation, author route intent, the launch binder, profile/model policy and
    # route resolution — offline, before any write or spawn. `validate` runs the
    # same list, so its verdict is the launch door's verdict.
    graph, _ctx, bad = _admission(graph, args, launch=True, bind=_bind,
                                  report_default=bool(args.get("dry_run")))
    if bad:
        return bad
    _include_notes, _includes = _ctx["include_notes"], _ctx["includes"]
    _binding = _ctx.get("binding")
    models, routes = _ctx["models"], _ctx["routes"]
    assert models is not None and routes is not None
    # #24/#100/hw-23c: THE ONE launch bake — widths, graph retry ladder, and the
    # args-channel retry knobs all bake here, at the door, BEFORE any write: a
    # malformed owner cap or retry arg is refused before _create_run mkdirs
    # anything (the first #497 shape baked inside _create_run, AFTER
    # mkdir+graph.json, so a refusal orphaned a run dir). The returned dict is
    # merged into meta at one slot, keeping run.json byte-identical. AFTER the
    # pipeline on purpose: _validation_error owns the width SHAPES (_knob_errors),
    # so a malformed value is refused as a row there, and the bake only ever sees
    # values that already passed (test_concurrency_bake_100 pins this order).
    knob_meta, bad = _knob_bake(graph, args)
    if bad:
        return bad
    # est-2ek.1.166: the version handshake AT ARM TIME — a graph that declares
    # requires_plugin above this plugin's own version (plugin.yaml, the single
    # source) is REFUSED here, naming both versions, before any write or spawn
    # (spool e6e55416cd78c9bd: a stale seat must read exactly what to upgrade,
    # never a 03:00 mystery death on a grammar the door never had). Absent key
    # = no check: a plain run stays byte-identical (solo golden law).
    if graph.get("requires_plugin") is not None:
        _vh = _common.version_handshake_error(graph.get("requires_plugin"),
                                              _common.plugin_version())
        if _vh:
            return _refusal([{"node": None, "field": "requires_plugin", "msg": _vh}],
                            error=_vh)
    # est-av3oj W3-S1 (c′)+(e door): a provider claim the seat cannot route refuses the
    # launch HERE — before the ping, the lane registry, the run dir and the first Popen —
    # rather than launching a child that dies on core's Unknown-provider banner. Ahead of
    # the ping on purpose: a refused name is never pinged, so a typo cannot spend a retry
    # ladder at the door either (plan §12: the typed-error path refuses once).
    _pd = _provider_door_refusal(graph, routes)
    if _pd:
        return _refusal([{"node": None, "field": "provider", "msg": _pd}],
                        error=_pd, routes=_routes_echo(routes))
    # FEEDBACK #152be7f7: warn-and-surface liveness ping (annotates `routes` in place;
    # never blocks — every failure path yields liveness='unknown' and the launch).
    _liveness_notes = _route_liveness_ping(routes)
    # #24 (c): a model the seat KNOWS is subscription-exhausted refuses the launch
    # (advisory cache; one recovery ping first, never pings on an offline seat).
    _q = _quota_refusal(graph, routes)
    if _q:
        return _refusal([{"node": None, "field": "model", "msg": _q}], error=_q)
    # #25: fail-closed pinned routes — an affirmatively dead or
    # fallback-ladder-surprised pinned route refuses the launch unless the node
    # opted into the ladder (require_route: false); alive-proved nodes bake
    # route_verified so the runner holds served_model to it at commit.
    _r = _route_enforcement(graph, routes, models=models)
    if _r:
        return _refusal([{"node": None, "field": "route", "msg": _r}],
                        error=_r, routes=_routes_echo(routes))
    # run dry_run — the amend dry_run shape on the launch path: every gate above
    # (validate, bind, profile, policy, model resolve, quota, route enforcement) has
    # run; return their verdict WITHOUT touching the lane registry, creating a run
    # dir, or spawning a runner.
    if args.get("dry_run"):
        out = {"ok": True, "dry_run": True, "models": _models_echo(models),
               "routes": _routes_echo(routes),
               "hint": "nothing written — re-run without dry_run to launch"
                       + _liveness_hint_suffix(_liveness_notes)}
        if _include_notes:
            out["include_notes"] = _include_notes
        warnings = _launch_warnings(args, graph, lib_name)   # #475 + l8i, one composer
        if _knob_invalid is not None:      # est-sy342.110: the fallback is never silent
            warnings = warnings + [_depth_knob_warning(_knob_invalid, _depth_cap)]
        if warnings:
            out["run_warnings"] = warnings
        _fq = _fan_quorum_echo(graph)      # w3-09: the bar, not just the paragraph
        if _fq:
            out["fan_quorum"] = _fq
        if _new_depth > 1:                 # nested preview: the level + the parent
            out["depth"] = _new_depth      # (a depth-1 preview keeps the historic
            out["parent_run_id"] = _parent_run   # key set byte-identical)
        return out
    # est-5k3dv.1.3 S3 item 4: launch-level admission floor (enforced only) — before any
    # lane entry or _create_run write. In report_only this answers None and writes nothing.
    _df_ref = _launch_disk_floor_refusal(name)
    if _df_ref is not None:
        return _df_ref
    # Exec nodes require human approval before anything is written (2.9.2).
    _exec_bad, _exec_rows = _gate_exec_approvals(graph, gate_state=_exec_gate)
    if _exec_bad:
        return _exec_bad
    key = args.get("lane_key")
    if key is not None:
        path, lock_path = _lane_paths(key)
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        with lock_path.open("a+b") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            entry, collision = _lane_entry(key)
            if collision:
                return collision
            superseded_orphan = None
            if entry:
                incumbent = _lane_state(key, entry)
                if incumbent["unfinished"]:
                    if incumbent["state"] != "orphaned":
                        return {"deduped": True, "run_id": incumbent["run_id"],
                                "state": incumbent["state"], "runner_live": incumbent["runner_live"],
                                "needs_resume": incumbent["needs_resume"],
                                "last_event_ts": incumbent["last_event_ts"],
                                # Keep the incumbent's optional card presentation.
                                "lifecycle_notice": _lifecycle_notice(incumbent["run_id"]),
                                "hint": f"wait run_id={incumbent['run_id']} resumes it"}
                    # orphaned is a LOUD status, not a permanent lease: the run
                    # dir is gone (terminal-by-evidence), find_run can't match a
                    # renamed/removed dir so `wait` can't resume it, and no verb
                    # clears the entry — dedup would strand the key forever.
                    # Admit the fresh run (it overwrites the entry) and name the
                    # ghost it supersedes so the replacement is auditable.
                    superseded_orphan = incumbent["run_id"]
            out = _create_run(args, graph, lib_name, models, routes, _liveness_notes, path,
                              includes=_includes, include_notes=_include_notes,
                              knob_meta=knob_meta, binding=_binding,
                              depth=_new_depth, parent_run_id=_parent_run,
                              exec_approvals=_exec_rows)
            if superseded_orphan:
                out["superseded_orphan"] = superseded_orphan
        _arm_from_launch(out)   # OUTSIDE the flock — see _arm_from_launch's law
        return _launch_depth_echo(out, _new_depth, _parent_run, _knob_invalid, _depth_cap,
                                  graph["nodes"] if _start_echo else None)
    out = _create_run(args, graph, lib_name, models, routes, _liveness_notes,
                      includes=_includes, include_notes=_include_notes,
                      knob_meta=knob_meta, binding=_binding,
                      depth=_new_depth, parent_run_id=_parent_run,
                      exec_approvals=_exec_rows)
    _arm_from_launch(out)
    return _launch_depth_echo(out, _new_depth, _parent_run, _knob_invalid, _depth_cap,
                              graph["nodes"] if _start_echo else None)

def _new_ancestor_dirs(p):
    """est-2ek.1.199: the directory entries a `p.mkdir(parents=True)` would
    create, deepest first — so the durability proof can fsync the ENTRY that
    names each newly created dir, not just the leaf. Best-effort by design: a
    race here only ever means an extra fsync on a dir we did not create.
    """
    out, cur = [], Path(p)
    while True:
        try:
            if cur.exists():
                return out
        except OSError:
            return out
        out.append(cur)
        if cur.parent == cur:
            return out
        cur = cur.parent

# est-2ek.1.199: the four files a fresh run dir MUST carry before its run_id
# may ride back to the caller. The proof treats absence as failure, never skip.
_DURABLE_RUN_FILES = ("graph.json", "run.json", "wake_protocol", "spawn-ledger.drive")

def _raise_if_run_dir_vanished(r):
    """est-2ek.1.199: the ONE vanished-check (exec x013) — raise the phantom-shape
    RuntimeError unless the run dir still exists under its durable root. Called
    by _prove_run_dir and again by _create_run AFTER the spawn; both seams raise
    the same text (f-string interpolation of a Path renders exactly str(path))."""
    if not r.is_dir():
        raise RuntimeError(
            f"run dir proof FAILED: run dir vanished after launch — attempted path "
            f"{r} is not a directory under the durable runs root {r.parent}; "
            "no run was durably created (check the launch path's root resolution, "
            "esp. a stub/non-registering door carrying settings.runs_root)")

def _prove_run_dir(r, extra_dirs=()):
    """est-2ek.1.199: the door's durability proof for a fresh run dir, run
    BEFORE the runner spawns and BEFORE the run_id rides back to the caller.

    fsync the four mandatory durable files (graph.json, run.json,
    wake_protocol, spawn-ledger.drive — a missing one is an EXPLICIT failure: a half-written run
    dir must never be handed back as launched), then fsync the run dir, the
    runs root, and every ancestor entry the launch itself created via
    extra_dirs (link durability — a fsynced file in an un-fsynced dir can
    vanish with the dir on crash; `mkdir(parents=True)` can create the root
    AND its ancestors, so each newly created entry needs its own sync). Then
    VERIFY the dir still exists under the resolved durable root (the shared
    _raise_if_run_dir_vanished check) — the phantom
    shape is a run_id whose dir is not under the root the estate census walks.
    Any failure raises RuntimeError naming the ATTEMPTED PATH (loud, per the
    postmortem ticket: never a phantom run_id). handle() turns the raise into
    the tool's error payload; act_run callers inside the plugin never see a
    half-proved run advertised as launched.
    """
    attempted = str(r)
    root = r.parent
    try:
        for fname in _DURABLE_RUN_FILES:
            f = r / fname
            if not f.is_file():
                raise RuntimeError(
                    f"run dir proof FAILED: mandatory durable file {fname} is "
                    f"missing at attempted path {f} — run not launched-proof; "
                    "do not resume by id")
            with open(f, "rb") as fh:
                os.fsync(fh.fileno())
        _approvals = r / _common.APPROVALS_FILE
        if _approvals.is_file():
            with open(_approvals, "rb") as fh:      # present only for exec graphs
                os.fsync(fh.fileno())
        for d in (r, root, *extra_dirs):
            dfd = os.open(d, getattr(os, "O_DIRECTORY", 0))
            try:
                os.fsync(dfd)
            finally:
                os.close(dfd)
    except OSError as e:
        raise RuntimeError(
            f"run dir proof FAILED (fsync) at attempted path {attempted}: "
            f"{type(e).__name__}: {e} — run not launched-proof; do not resume by id")
    _raise_if_run_dir_vanished(r)


def _create_run(args, graph, lib_name, models, routes, _liveness_notes, lane_path=None,
                *, knob_meta=None, includes=None, include_notes=None, binding=None,
                depth=None, parent_run_id=None, exec_approvals=None):
    """Under the lane flock: complete run dir, atomic registry entry, then spawn.

    est-sy342.110 (#447): `depth` is the level THIS run sits at (act_run's depth
    gate resolved it from the caller: session join, env pins, or top-level 1);
    `parent_run_id` rides only for a nested launch — honest absence, the same
    law as `binding`. Both stamp the durable run record, so a restarted or
    redriven runner needs nothing but its own run dir to answer the door."""
    name = graph["name"]
    base = time.strftime("%Y%m%d-%H%M%S") + "-" + "".join(
        c for c in name.lower() if c.isalnum() or c in "-_")[:24]
    rid, n = base, 0
    root = runs_root()
    # est-2ek.1.199: snapshot which ancestor entries ALREADY exist before
    # mkdir(parents=True) gets a chance to mint them — the durability proof
    # must fsync the entry naming each newly created dir (blocker 3).
    _new_dirs = _new_ancestor_dirs(root)
    _effect_arm()
    root.mkdir(parents=True, exist_ok=True)
    while True:  # collision-resistant exclusive create
        r = root / (rid if n == 0 else f"{rid}-{n}")
        try:
            (r / "nodes").mkdir(parents=True, exist_ok=False)
            rid = r.name
            break
        except FileExistsError:
            n += 1
    _effect_mark(rid)
    (r / "gates").mkdir(exist_ok=True)
    meta = {"name": graph.get("name", "workflow"), "hermes_bin": _hermes_bin(),
            "started": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "fp_rule_version": _common.FP_RULE_VERSION,
            # OWNER = the agent session that spawned the run. The desktop uses it to
            # send a visible SDK composer turn to THIS chat, never the active chat.
            # Absent (tests, CLI) => no owner => UI asks for manual resume.
            # est-z717: the estate-shape law lives in _owner_stamp() —
            # WF_OWNER_SESSION set by an estate launcher overrides (or nulls)
            # the inherited dispatcher env; interactive chats ride today's
            # HERMES_SESSION_ID inheritance untouched.
            "owner": _owner_stamp()}
    # est-xfcps (BUGHUNT-v203(a)9): the ephemeral test-run marker, committed at
    # the door beside the owner stamp. scripts/suite.py and writer tests that
    # self-pin launch with WF_TEST_SCRATCH=1; the stamp makes the throwaway
    # status a durable run fact, so every re-drive suppresses the owner wake
    # (wf._wake_suppression, reason `test_scratch`) instead of billing the
    # triggering lane a turn for a dir tempfile teardown already destroyed.
    # WF_TEST_SUITE names the emitting suite (rides the wake probe row, never
    # owner prose — AUTHORITY LAW r5). Unset marker => no key: a plain run's
    # run.json stays byte-identical (the golden key set).
    if str(os.environ.get("WF_TEST_SCRATCH") or "").strip() == "1":
        _suite = str(os.environ.get("WF_TEST_SUITE") or "").strip()[:120]
        meta["ephemeral_test"] = {"suite": _suite or None}
    # #24/#100/hw-23c: the ONE launch bake (act_run's _knob_bake, beside every
    # other admission gate and BEFORE any write) arrives as knob_meta: owner-
    # clamped widths, the graph retry ladder, and the args-channel retry knobs.
    # Absent knobs => empty dict => no keys land => run.json byte-identical to
    # a pre-knob build; the merge slot preserves key order. (The second, late
    # _knob_bake recompute this slot once shared the merge with is gone: the
    # knob family's top-level shapes are frozen by _knob_errors upstream, and
    # the post-bake intermediates rewrite node defs only, so one bake at the
    # door is the same truth the pre-write merge used to recompute.)
    if knob_meta:
        meta.update(knob_meta)
    # est-3acn: RunBudget bake beside concurrency — the graph-root cap becomes
    # run.json meta.budget at submit (the submit-time truth; like concurrency it
    # does NOT ride amends — a capped run's ceiling is what its owner admitted).
    # Shape was validated by structural_graph_errors before this line, so the
    # guard here is belt-only. No budget in the graph => no key => run.json is
    # byte-identical to a pre-budget build (the no-cap stability law).
    if isinstance(graph.get("budget"), dict) and type(graph["budget"].get("tokens")) is int \
            and graph["budget"]["tokens"] > 0:
        meta["budget"] = {"tokens": graph["budget"]["tokens"]}
    meta.update(_identity_stamps(args, graph, lib_name))   # 1.1: only derivable keys land
    # est-2ek.1.166 (issue #125): EVERY run reports the arming
    # door's own truth (plugin.yaml via wfcommon.plugin_version), not only runs
    # that declared requires_plugin — a stale seat is visible from status for
    # plain runs too, without opening a run dir. The stamp stays DERIVED, never
    # invented (R2): an unreadable plugin.yaml ('') keeps the key absent, and
    # act_status' derive-only echo therefore omits it exactly as before. The
    # golden-solo comparison exempts this volatile provenance stamp (same
    # sanctioned-delta precedent as `started`/`fp_rule_version` — est-ciin).
    _pv = _common.plugin_version()
    if _pv:
        meta["plugin_version"] = _pv
    if binding is not None:
        # est-bwv0h: THE RUN RECORD IS THE ARCHIVE. The triple (row/graph bytes,
        # effective binding — tune defaults included, engine version) is the whole
        # reproducibility contract: re-materialize the concrete graph on demand for
        # replay and diff; nothing else needs stamping, and a plain (paramless) run
        # never grows this key — the golden bytes of every legacy run stand.
        # est-7m6wv P-02 corollary: the OUTER probe used to re-read
        # graph["params"] — harmless while materialization kept the block, a
        # silent stamp-dropper once the committed graph went fully concrete.
        # The built stamp is the only authority: if act_run made one, it stamps.
        meta["binding"] = binding
    # est-qohvi (wake-31 class): {run.KEY} refs bind at launch ONLY, so a wake
    # recovery that re-submits RAW binder output committed literal tokens into a
    # bound run's live graph. The door persists the EFFECTIVE run_context map —
    # contract/tune defaults included, because act_run already folded them into
    # args — so act_amend can re-bind from the run's own context. Only the map
    # form persists: a seed decorates first-wave agents and can never re-bind a
    # ref; and only when one was supplied, so a plain run's run.json keeps its
    # golden bytes (the same law as meta.binding above).
    _rc_eff = args.get("run_context")
    if isinstance(_rc_eff, dict) and _rc_eff:
        meta["run_context_binding"] = _rc_eff
    # Composite runs record which shelf bytes they expanded from (author-form
    # provenance) and any non-fatal resolver notes (scratch collisions). Empty =
    # key omitted: a plain run keeps the exact pre-include run.json key set.
    if includes:
        meta["includes"] = includes
    if include_notes:
        meta["include_notes"] = include_notes
    # est-sy342.110 (#447): the nesting stamp. EVERY run records its level (a
    # pre-knob dir with no key reads as top-level depth 1 — the legacy law the
    # door's _depth_of_rec applies), so the cap is enforceable from the record
    # alone; the parent rides only when this launch came from a workflow child.
    meta["depth"] = depth if isinstance(depth, int) and not isinstance(depth, bool) \
        and depth >= 1 else 1
    if parent_run_id:
        meta["parent_run_id"] = str(parent_run_id)
    _common.record_io.write(r / "run.json", json.dumps(meta))
    # Exec approval rows land BEFORE graph.json: a crash between the two leaves
    # harmless extra rows, never an unapproved runnable definition.
    if exec_approvals:
        _common.approvals_write(r, exec_approvals)
    _common.record_io.write(r / "graph.json", _graph_json_bytes(graph))
    # AUTHORITY LAW (owner ruling, PR#97 review): every owner-facing automatic wake
    # is RUNNER-AUTHORED protocol text; graph-authored prose (gate questions etc.)
    # is attributed data — it lives in events.jsonl / status / the desktop card and
    # NEVER rides a role:user owner turn. This stamp is the durable marker that the
    # run was created under that law (the door writes it at creation; the runner
    # reads it for the probe context and never rewrites it). A run dir made outside
    # the door carries no stamp — status shows it, and a replaying runner stays
    # compatible (the text law lives in wf.notify itself, not in this file).
    _common.record_io.write(r / "wake_protocol", "runner-authored/v1\n")
    # This drive-format marker controls the retry fence's legacy event fallback.
    # Keep it out of run.json: that public record's frozen key sets are part of
    # the compatibility contract. The marker is mandatory and fsynced with the
    # other launch records before this run_id can leave the door.
    _common.record_io.write(r / _common.SPAWN_LEDGER_DRIVE_FILE,
                            _common.SPAWN_LEDGER_DRIVE_FORMAT)
    # est-2ek.1.641: the door's admission proof is durable BEFORE the runner
    # spawns — every node this submit's ping proved alive gets its proved-alive
    # receipt into the lane (the runner refuses any later spawn that would bill
    # a different model, before submit). Best-effort: a receipt write failure
    # never blocks the launch (the runner-side bake re-covers at first spawn).
    try:
        _common.bake_route_receipts(r, graph)   # lives in the privately-bound
        # wfcommon (outbound review ask #1): baking through a spec-load of
        # wf.py mutated the HOST sys.path and leaked a generic `wfcommon`.
    except Exception:
        pass
    if lane_path is not None:
        entry = {"lane_key": args["lane_key"], "run_id": rid,
                 "claimed_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        _common.record_io.write(lane_path, json.dumps(entry, ensure_ascii=False))
    # est-2ek.1.199 (fb-fix STALL postmortem): a door launch returned a run_id
    # whose dir never landed under the durable root; the ledger loop slept 6h
    # on 'in_progress' because nothing ever proved the dir to the launcher.
    # DURABILITY PROOF law: every mandatory durable file is fsynced (absence
    # fails, never skips), then the run dir, the runs root, and any
    # newly-created ancestor entries are fsynced (link durability), and the dir
    # must STILL EXIST under the resolved durable root BEFORE the runner spawns
    # and before the run_id is handed back. A failed proof RAISES with the
    # attempted path — handle() surfaces it as the tool error; a phantom run_id
    # is never returned and no work starts behind a refused proof (a caller
    # retry must not duplicate work that already began).
    _prove_run_dir(r, extra_dirs=_new_dirs)
    _spawn_runner(r)
    # Re-check AFTER the spawn via the ONE shared helper: a dir that vanished
    # while/just after the runner started is still the phantom shape (the door's
    # own writes are already proved and synced at this point; only an external
    # removal lands here).
    _raise_if_run_dir_vanished(r)
    out = {"run_id": rid, "models": _models_echo(models),
           "routes": _routes_echo(routes), "hint":
            'Run accepted \u2014 the runner is a separate process: the run finishes without you. '
            'Notices reach this session INSIDE its turn: gate.held / run.done / run.failed / run.partial '
            'batch into the next tool result while you work; turn-end leftovers ride ONE wake '
            '(wake.jsonl is the ledger). '
            'Use wait only to block to a boundary or revive an interrupted run; desktop cards are optional.'
            + _liveness_hint_suffix(_liveness_notes),
            "card": _card(rid), "lifecycle_notice": _lifecycle_notice(rid)}
    if include_notes:
        out["include_notes"] = include_notes   # scratch-collision warnings ride the launch
    warnings = _launch_warnings(args, graph, lib_name)   # #475 + l8i, one composer
    if warnings:
        out["run_warnings"] = warnings
    _fq = _fan_quorum_echo(graph)          # w3-09: echo the bar this wave runs under
    if _fq:
        out["fan_quorum"] = _fq
    return out

_steer_state = _common._steer_state  # O2 re-export alias (moved to wfcommon): act_status keeps resolving via the door; bound via _common so a foreign `wfcommon` on sys.path can never hijack it

def _output_pointer(rec):
    """Compact stand-in for a committed node output: enough to DECIDE to pay for
    detail=full (shape + size + where the bytes live), never the bytes."""
    out = rec.get("output")
    try:
        size = len(json.dumps(out, ensure_ascii=False))
    except (TypeError, ValueError):
        size = -1
    keys = sorted(out.keys())[:12] if isinstance(out, dict) else (
        [f"items:{len(out)}"] if isinstance(out, list) else [type(out).__name__])
    return {"output_ptr": "nodes (detail=\"full\")", "output_keys": keys, "output_bytes": size}

# est-0k6be (R5): the ONE knob on the terminal status/wait payload budget. A
# terminal answer ships every committed node output inline; on a large harvest
# that answer blew past the harness tool-result ceiling (hermes-agent core
# tools/results.py DEFAULT_RESULT_SIZE_CHARS replaces any result over 100,000
# chars with a 1,500-char preview, so the caller lost the WHOLE answer, the
# small verdict outputs it branches on included). WORKFLOW_STATUS_BUDGET is read
# fresh on each call; a missing or non-positive-integer value means the shipped
# default, parsed the same fail-closed way WORKFLOW_AMEND_RELOAD_WAIT_S parses
# its bound (garbage -> default, never an error, never a silent 0). Default
# 80,000 = the 100,000-char harness ceiling less 20% headroom for whatever the
# door wraps around the returned dict.
STATUS_BUDGET_DEFAULT = 80_000


def _status_budget():
    raw = str(os.environ.get("WORKFLOW_STATUS_BUDGET") or "").strip()
    if not raw:
        return STATUS_BUDGET_DEFAULT
    try:
        v = int(raw)
    except ValueError:
        return STATUS_BUDGET_DEFAULT
    return v if v > 0 else STATUS_BUDGET_DEFAULT


_CLOCKS_TEMPLATE = "clocks_template"   # est-sy342.20: the ONE place a shared clock field is stated


def _clock_leaves(block, prefix=()):
    """(dot-path, value) for every non-dict leaf of a clocks block."""
    leaves = []
    for key, val in (block or {}).items():
        if isinstance(val, dict):
            leaves.extend(_clock_leaves(val, prefix + (key,)))
        else:
            leaves.append((prefix + (key,), val))
    return leaves


def _clocks_prune(block, paths):
    """A copy of `block` without `paths` (dot-path tuples), dropping any parent the
    fold emptied — and only those: a parent that was already an empty dict keeps its
    (empty) place, so the fold never silently deletes unrelated evidence."""
    rest = json.loads(json.dumps(block))
    for path in paths:
        parents, cur = [], rest
        for part in path[:-1]:
            nxt = cur.get(part) if isinstance(cur, dict) else None
            if not isinstance(nxt, dict):
                cur = None
                break
            parents.append((cur, part))
            cur = nxt
        if isinstance(cur, dict):
            cur.pop(path[-1], None)
        for parent, part in reversed(parents):   # bottom-up: only parents we emptied
            if isinstance(parent, dict) and isinstance(parent.get(part), dict) \
                    and not parent[part]:
                del parent[part]
    return rest


def _clocks_canon(val):
    """The fold's equality: canonical JSON TEXT of one clock leaf (est-sy342.61
    hold). Python `==` calls `90` and `90.0` (and `1` and `true`, inside lists
    too) equal, but they SERIALIZE differently — and a lifted path hands every
    node the template's one value, so uniformity is decided on what is written,
    not on what `==` believes. `sort_keys=True` normalizes object member order,
    which is deliberately NOT part of the contract."""
    return json.dumps(val, sort_keys=True)


def _fold_compact_clocks(out):
    """est-sy342.20: fold compact wait/status clocks so a done node is ONE line.

    The field evidence (est-sy342.20 ADD): every node of a re-driven run repeated
    the same `clocks.work` vocabulary block and the same `task_total_ceiling`; a
    10-node read spent ~7.5 KB saying the same sentence N times. Here the door's
    COMPACT slice states each clock field that EVERY clocked node shares exactly once
    in a run-level `clocks_template`, and a node's `clocks` keeps only what differs.
    The read model is untouched (`wfcommon.execution_clocks` stays per-node, the
    dashboard/desktop read it directly) — this is the door's own payload slice, and
    `detail:"full"` is the no-compaction verb: it never folds.

    The rule is uniformity, not a field list: a path lifts only when it exists in
    EVERY clocked node's block with the SAME SERIALIZED VALUE — canonical JSON text
    (`json.dumps(v, sort_keys=True)`), nested list contents included — never when
    Python `==` merely waves it through (est-sy342.61 hold: `90` and `90.0` are
    `==` but serialize apart, and a template lifted on that equality hands a node
    another node's number; so does `1` vs `true`, and inside list rows such as the
    queue's `configured_timeout_s`). What lifts is what every node gets back, so
    equal JSON text — number representation included — is the contract; object
    member order is not part of it (sort_keys normalizes it). A node-authored
    ceiling, an extra `exhaustion_reason`, or a single clocked node therefore pins
    the bytes inline. Fewer than two clocked nodes → nothing repeats → no fold at
    all, so single-node payloads (and the golden) stay byte-identical. A node whose
    block folds completely keeps an explicit `{}`: the key present means "the
    template describes me", the key absent keeps today's honest "no clocks
    recorded". Lossless by construction: node clocks = `clocks_template`
    deep-merged over the node's `clocks`, and the rebuild equals the pre-fold
    clocks as serialized JSON text (keys sorted) — pinned by
    tests/test_status_clock_fold_sy34220.py (R8 holds the mixed-representation
    queue fixture)."""
    nodes = out.get("nodes") or {}
    clocked = {nid: rec["clocks"] for nid, rec in nodes.items()
               if isinstance(rec.get("clocks"), dict)}
    if len(clocked) < 2:
        return
    per = {nid: dict(_clock_leaves(blk)) for nid, blk in clocked.items()}
    common = None
    for leaves in per.values():
        common = set(leaves) if common is None else (common & set(leaves))
    first = per[next(iter(sorted(per)))]
    uniform = sorted(p for p in (common or ())
                     if all(_clocks_canon(leaves[p]) == _clocks_canon(first[p])
                            for leaves in per.values()))
    if not uniform:
        return
    template = {}
    for path in uniform:
        cur = template
        for part in path[:-1]:
            nxt = cur.get(part)
            if not isinstance(nxt, dict):
                nxt = cur[part] = {}
            cur = nxt
        cur[path[-1]] = first[path]
    for nid, blk in clocked.items():
        nodes[nid]["clocks"] = _clocks_prune(blk, uniform) or {}
    out[_CLOCKS_TEMPLATE] = template


def _resolve_read_run(rid):
    """#58: ONE run-dir resolution for the READ verbs (status/wait): strict resolved
    path first (find_run), sibling-root scan as fallback. Returns (dir, run_state,
    resolved_via_or_None). run_state is None when no root holds the run.
    The winner's state rides back from find_run_state: the pick law's view check
    already derived it, and deriving the run a second time would pay the
    derivation twice and can only drift from the revision the response ships
    (bd_2026-11-25-cj2: one response, one revision)."""
    r, st = _common.find_run_state(_valid_run_id(rid))
    if st:
        return r, st, None
    # No view from the pick law: the shapes where the state is still derivable
    # are the ones the enumeration could not see (a root that failed to scan)
    # or a twin that yields no view at all — the re-read is one failed jload
    # there, and the honest view when the enumeration itself was the failure.
    st = run_state(r)
    if st:
        return r, st, None
    sib = _find_run_sibling_scan((rid or "").strip())
    if sib is not None:
        st = run_state(sib)
        if st:
            return sib, st, str(sib)
    return r, None, None

def _require_run(args):
    """ONE run-dir preamble for the write verbs, twin of _resolve_read_run on the
    read side (#58: a sibling read never becomes a cross-root write). Returns
    (dir, None) or (None, the byte-identical unknown-run refusal)."""
    r = run_dir(args.get("run_id"))
    if not (r / "graph.json").exists():
        return None, {"error": "unknown run_id"}
    return r, None

def _run_faults(r, faults=None):
    """Faults from the shared read-fault register whose path lies under run dir r."""
    rows = _common.read_faults() if faults is None else faults
    out = []
    root = Path(r)
    for row in rows or ():
        try:
            p = Path(str((row or {}).get("path") or ""))
            try:
                p.relative_to(root)
            except ValueError:
                p.resolve().relative_to(root.resolve())
            out.append(row)
        except Exception:
            continue
    return out


def _faults_for(path, faults):
    want = Path(path)
    out = []
    for row in faults or ():
        try:
            got = Path(str((row or {}).get("path") or ""))
            if got == want or got.resolve() == want.resolve():
                out.append(row)
        except Exception:
            continue
    return out


def _unreadable_error(r, faults):
    """One readable error naming each damaged file and its error type."""
    parts = []
    root = Path(r)
    for row in (faults or [])[:4]:
        p = Path(str((row or {}).get("path") or "?"))
        try:
            rel = str(p.relative_to(root))
        except Exception:
            try:
                rel = str(p.resolve().relative_to(root.resolve()))
            except Exception:
                rel = p.name
        parts.append(f"{rel}: {(row or {}).get('error') or 'error'}")
    if faults and len(faults) > 4:
        parts.append(f"(+{len(faults) - 4} more)")
    return "run dir unreadable (" + ", ".join(parts) + ")"


def act_status(args, _derived=None):
    """est-043wk: one read scope per status request — the run_state derivation,
    the record map and the stale-reason reads (explain_stale, node_facts) share
    ONE loaded graph, ONE set of graph states and their memos, kept across
    requests by file stamp."""
    with _common.read_scope():
        return _act_status_core(args, _derived=_derived)


def _act_status_core(args, _derived=None):
    if args.get("lane_key") is not None:
        key = args["lane_key"]
        bad = _lane_key_error(key)
        if bad:
            return bad
        if args.get("run_id"):
            return {"error": "choose lane_key or run_id for status, not both"}
        entry, collision = _lane_entry(key)
        if collision:
            return collision
        if not entry:
            return {"lane_key": key, "run_id": None, "unfinished": False}
        return _lane_state(key, entry)
    if _derived is not None:
        # act_wait's terminal read: the tick's ONE derivation IS this response's
        # state — re-resolving here would pay a second find_run + run_state and
        # could publish a runner_live that disagrees with the loop's own read
        # (the A2/91b9a3de one-read law at the wait loop). The run is in the
        # caller's resolved root by the time the loop answers.
        r, st = _derived
        resolved_via = None
    else:
        r, st, resolved_via = _resolve_read_run(args.get("run_id"))
    if not st:
        _faults = _run_faults(r)
        if _faults:
            return {"run_id": r.name, "status": "corrupt",
                    "error": _unreadable_error(r, _faults),
                    "corrupt": _faults}
        return {"error": f"no run at {r}"}
    full = str(args.get("detail") or "").lower() == "full"
    alive = st.get("runner_live", False)   # A2 (91b9a3de one-read law): THE ONE read
    # that run_state derived from — a fresh probe here can flip across a dying
    # runner's flock and make status vs runner_live disagree.
    out = {"run_id": st["run_id"], "name": st["name"], "status": st["status"],
           "terminal": (_common.run_is_terminal(st["status"])
                        and not _common.failed_run_still_working(r, st, require_running_steps=True)),
           "failed_nodes": st["failed_nodes"],   # sys-5lnm17: which nodes died, on every status/wait
           "runner_live": alive, "nodes": {k: {kk: v[kk] for kk in ("type", "status", "fanout",
                                                                     # #128: the artifact-mtime heartbeat rides
                                                                     # status/wait/list identically; honest
                                                                     # absence — no key when no artifact visible
                                                                     # #133: the wall meter rides identically —
                                                                     # {elapsed_s, wall_s, p95_s, meter}, absent
                                                                     # when nothing grounds it
                                                                     "progress", "wall", "clocks",
                                                                     "item_counts") if kk in v}
                                           for k, v in st["nodes"].items()},
           "done": st["done"], "skipped": st["skipped"], "total": st["total"],
           # Optional desktop presentation; plain status remains sufficient.
           "card": _card(st["run_id"]),
           # #19: the graph head rides EVERY status read (derived, never stored —
           # status is where a CAS caller reads the token before a guarded write).
           # Filled in after the node loop (see below) so the ledger scan the
           # stale-reason walk already paid for answers the row count too; the
           # key keeps this position in the payload.
           "graph_revision": None}
    if _common.held_run_still_working(r, st):
        out["nodes_running"] = _common.running_step_count(st)
    if not full:
        # est-sy342.20: the compact slice folds clock fields every clocked node
        # shares into one run-level `clocks_template` (detail="full" never folds;
        # the read model and the dashboard that reads it are untouched).
        _fold_compact_clocks(out)
    if args.get("seats"):
        # est-ilnvx (spec §5): the admission door rides an opted-in status read —
        # ONE canonical answer to the operator question "is the door open?",
        # retiring the ad-hoc per-minute errors.log greps. Derive-only: the
        # numbers come from the shared ledger tail, parsed once per read; an
        # unreadable ledger reports signal "unknown", never a fabricated value
        # (4c.8). Absent the opt-in key, the payload is byte-identical.
        out["door"] = _common.admission_broker_view(_common.admission_broker_ledger_path())
    # w2-23: the instant `runner_live`/`runner_lock` hold at — the read model
    # stamps its own observation, so freshness is a payload fact, never an
    # inference from when the consumer happened to call. Honest absence: a
    # state dict without the stamp gains no key.
    if st.get("observed_at") is not None:
        out["observed_at"] = st["observed_at"]
    _turns_running = _common.turn_cancel_active(r)
    if _turns_running:
        out["turns_running"] = _turns_running
    if full:
        # T15 (w1-14): the read-only liveness shadow — additive on the
        # no-compaction verb ONLY (default reads stay byte-identical), and never
        # an input to next/wait/the scheduler. It repairs nothing: the watchers
        # stay authoritative until a census agrees for N consecutive runs.
        out["liveness_shadow"] = _common.liveness_shadow(r, state=st)
    if "accounting" in st:
        out["accounting"] = st["accounting"]
    if "budget" in st:
        # est-3acn: the RunBudget read view (spent-vs-cap derived from the SAME
        # child_metrics join the runner enforces against, + the never_launched
        # ledger when the run closed on the cap). Honest absence: no caps on
        # this run => no key at all — the payload is byte-identical to a
        # pre-budget build's.
        out["budget"] = st["budget"]
    # est-orcj9.27: wake delivery truth on every status/wait read (derive-only):
    # the run-level tally over wake.jsonl — tri-state law, one count per
    # transition instance (wfcommon.wake_tally) — plus the admission-time route
    # stamp (E11's notice_route.json) when the runner recorded that it cannot
    # reach the owner: the registration-time fail-loud finally has a door face.
    # Honest absence: no ledger rows and no route stamp => no key at all. The
    # terminal lifecycle line carries the same delivered truth.
    _wk = _common.wake_tally(r)
    _wroute = jload(r / "notice_route.json", {}) or {}
    _wroute_bad = isinstance(_wroute, dict) and _wroute.get("reachable") is False
    if _wk or _wroute_bad:
        if not _wk:
            _wk = {"delivered": 0, "missed": 0, "unsettled": 0, "suppressed": 0}
        if _wroute_bad:
            _wk["route"] = "unreachable"
            _wk["route_error_class"] = _wroute.get("error_class") or "unknown"
        out["wake"] = _wk
    if st.get("runner_lock") and st["runner_lock"] not in ("busy", "free"):
        # #44: legibility of the recoverable wedge / EACCES-ambiguous lock —
        # honest absence for the two ordinary states (golden key sets unchanged).
        out["runner_lock"] = st["runner_lock"]
        if st.get("runner_lock_detail"):
            out["runner_lock_detail"] = st["runner_lock_detail"]
    if resolved_via:   # #58: the run lives outside the caller's resolved root — loud, not silent
        out["resolved_via"] = resolved_via
        out["resolved_via_note"] = ("run resolved under a sibling root (dispatch-time home "
                                    "differs from this consumer's); write verbs stay refused here")
    # Composite runs surface their resolver notes (scratch-collision warnings) on
    # every status read, read straight from the run.json the door stamped.
    _inotes = jload(r / "run.json", {}) or {}
    if _inotes.get("include_notes"):
        out["include_notes"] = _inotes["include_notes"]
    # est-2ek.1.166: a run armed with requires_plugin reports the arming door's
    # plugin_version back on every status read — a stale seat is visible WITHOUT
    # opening a run dir (derive-only: the bytes are the stamp this run.json
    # already carries; an armed-less run never gains the key).
    if _inotes.get("plugin_version"):
        out["plugin_version"] = _inotes["plugin_version"]
    # est-sy342.110 (#447): nesting truth, DERIVED from the stamp this run.json
    # already carries — a pre-knob dir reports neither key (legacy = top-level)
    # and status never fabricates them. The echo is NESTED-only, the launch
    # answer's law: a depth-1 (or legacy) status keeps its historic key set
    # byte-identical (test_wait_payload_76 (g) pins the wire against main).
    _idepth = _inotes.get("depth")
    if isinstance(_idepth, int) and not isinstance(_idepth, bool) and _idepth > 1:
        out["depth"] = _idepth
    if _inotes.get("parent_run_id"):
        out["parent_run_id"] = _inotes["parent_run_id"]
    _knobs = _knobs_report()
    if _knobs:
        out["knobs"] = _knobs
    # Tier self-report (2026-09-24): a failed child's core -Q turn report carried
    # its typed verdict key ("typed") or not ("untyped"); absent = never noted.
    tier_rec = jload(r / "turn_report.tier")
    # est-2ek.1.95: the same evidence also rides as a STRUCTURED stop_reason so a
    # budget death is never opaque error_class=unknown downstream. Derive-only
    # (A3 law): the bytes come from the tier note and the node records already
    # read in this call — no new state, nothing classified from prose. "class" is
    # passthrough ONLY when a failed/partial node record itself says
    # cap_exhausted; honest absence (no key at all) when no tier note exists.
    stop_reason = None
    if isinstance(tier_rec, dict) and tier_rec.get("tier"):
        out["turn_report"] = str(tier_rec["tier"])
        stop_reason = {"turn_tier": str(tier_rec["tier"]),
                       "tier_via_node": str(tier_rec.get("via") or ""),
                       "source": "turn_report.tier"}
        out["stop_reason"] = stop_reason
    # est-bbfy: a cue-injected lane that STILL died at the cap is a BUDGET
    # stop — the marker file the runner wrote at injection time is the
    # deterministic fact (derive-only, A3 law: one stat, no prose). Honest
    # absence: no marker, no kind (a plain cap death stays class-only).
    if stop_reason is not None and (r / "budget_cue").is_dir():
        _via = stop_reason.get("tier_via_node") or ""
        if _via and ((r / "budget_cue" / _via).is_file()
                     or any((r / "budget_cue").glob(f"{_via}.*"))):
            stop_reason["kind"] = "budget"
    if st.get("runner_exit"):
        # est-6226: an EXTERNAL signal death (gateway-restart wave) is
        # respawn-eligible, not a lane failure — the reaper/dispatcher reads
        # the classification here instead of re-deriving it from prose
        # (derive-only, A3 law: the verdict bytes + the ONE classifier).
        _rxr = (st["runner_exit"] or {}).get("reason")
        if _common.is_external_kill(_rxr):
            out["runner_exit"] = {**st["runner_exit"],
                                  "death_class": "external_kill",
                                  "respawn_eligible": True}
        else:
            out["runner_exit"] = st["runner_exit"]  # <run>/runner_exit.json or the dead-pid crash note
    if st["held_gate"]:
        out["gate"] = st["held_gate"]
    # ONE read AND ONE parse of inbox.jsonl for this response: the record map
    # rides the child-metrics fold too (run_child_metrics records=), so no
    # record is read twice and the fold cannot drift from this loop's view
    # mid-call (bd_2026-11-25-cj2: one response, one revision). The inbox used
    # to be re-read AND re-parsed per node; the parsed lines below are the
    # same bytes the per-node read parsed, once.
    recmap = {}
    try:
        _node_names = sorted(p.name for p in (r / "nodes").glob("*.json"))
    except OSError:
        _node_names = []
    for _nm in _node_names:
        recmap[_nm[:-5]] = jload(r / "nodes" / _nm)
    try:
        _inbox_text = (r / "inbox.jsonl").read_text(encoding="utf-8")
    except OSError:
        # the ONE probe answers the absent-inbox law for every node — the
        # sentinel keeps the per-node steer reads from re-probing the same
        # absent file (N+1 failed opens became 1).
        _inbox_msgs = _common._INBOX_ABSENT
    else:
        _inbox_msgs = []
        for _l in [l for l in _inbox_text.splitlines() if l.strip()]:
            try:
                _inbox_msgs.append(json.loads(_l))
            except Exception:
                continue
    # est-043wk: ONE inbox pass and ONE steer-dir listing for every node of
    # this response (was a glob per node: 344 globs, 0.49 s on a 340-node run).
    # est-pz7hm / wsr C5: the tool-boundary projection rides the SAME events
    # text run_state read for this request — events.jsonl is never opened a
    # second time per status call.
    _steer_by_name = _common.steer_states(
        r, list(st["nodes"]), inbox_msgs=_inbox_msgs,
        events_text=getattr(_common.read_ctx(r), "events_text", None))
    for nid, v in st["nodes"].items():
        rec = recmap.get(nid)
        # est-2ek.1.95: the stop_reason's class rides ONLY off the via node's own
        # record saying cap_exhausted (the one node-truth read already in hand);
        # unknown stays unknown — never invented from prose.
        if (stop_reason is not None and nid == stop_reason.get("tier_via_node")
                and v["status"] in ("failed", "partial") and rec
                and rec.get("error_class") == "cap_exhausted"):
            stop_reason["class"] = "cap_exhausted"
        if v.get("active_spawn"):
            def _trim(sp):
                return sp if full else {k: x for k, x in sp.items()
                                        if k not in ("argv", "spawn_cmd")}
            out["nodes"][nid]["active_spawn"] = _trim(v["active_spawn"])
            out["nodes"][nid]["active_spawns"] = [_trim(sp) for sp in v.get("active_spawns") or []]
        if v.get("metrics"):
            out["nodes"][nid]["metrics"] = v["metrics"]
        if v.get("blocked_by"):
            out["nodes"][nid]["blocked_by"] = v["blocked_by"]
        if v.get("parked"):
            out["nodes"][nid]["parked"] = v["parked"]
        if v.get("seat_wait"):   # est-2ek.1.833: global seat back-pressure, derive-only
            out["nodes"][nid]["seat_wait"] = v["seat_wait"]
        if v.get("route_challenge"):
            # est-sy342.104 F1: the commit-with-note challenge rides BOTH payload
            # shapes (honest absence: no key on an unchallenged run).
            out["nodes"][nid]["route_challenge"] = v["route_challenge"]
        if v.get("billed_models"):
            # SF273 routing: expose the exact-session main-loop models on the same
            # node row so a preferred metrics.served_model cannot mask a fallback
            # (honest absence: no key on a legacy/unbilled record).
            out["nodes"][nid]["billed_models"] = v["billed_models"]
        sm = _steer_by_name.get(nid)
        if sm:
            out["nodes"][nid]["steer"] = sm
        # mid-run repeat waits were re-shipping every committed output each tick
        # (feedback #76: 91% of a real wait payload; est-sy342.41: 98.7% of a
        # HELD run's status payload). The rule is the read model's ONE terminal
        # truth (wfcommon.RUN_TERMINAL), not a second list of status names:
        # a terminal payload ships outputs inline HERE, and the tail budget pass
        # (est-0k6be) points the largest only if the whole answer would overflow
        # the status budget; every non-terminal status (running, pending, held,
        # interrupted) is compact unless detail=full.
        show_out = full or _common.run_is_terminal(st["status"])
        if rec and v["status"] in ("done", "partial"):   # #4: partial output ships like done (harvest carries the death cause)
            out["nodes"][nid]["output"] = rec.get("output") if show_out else _output_pointer(rec)
            out["nodes"][nid]["ms"] = rec.get("ms")
            if v["status"] == "partial":
                out["nodes"][nid]["error"] = rec.get("error")
                out["nodes"][nid]["harvest"] = rec.get("harvest")
                # est-2ek.1.165: the harvest's DECLARED unfinished tail rides
                # verbatim — structured steps the scheduler/read model ride,
                # never prose (passthrough through the ONE node-truth read;
                # honest absence: a record without the key gains no key here).
                if "remaining" in rec:
                    out["nodes"][nid]["remaining"] = rec.get("remaining")
        elif rec and v["status"] == "failed":
            out["nodes"][nid]["error"] = rec.get("error")
            out["nodes"][nid]["output"] = rec.get("output") if show_out else _output_pointer(rec)
        # A2: a failed/partial node also ships the child's last words and the
        # failure facts — pure passthrough through the ONE node-truth read (O2),
        # so the parent never tails logs to learn why a child died.
        # est-t7yod (#583 residual): `refusal` rides beside `error_class` — the
        # machine-readable class of a final exhaustion verdict (est-mqp1f);
        # non-refusal deaths read it `unknown` like every absent core row.
        if rec and v["status"] in ("failed", "partial"):
            nf = _common.node_facts(r, nid, inbox_msgs=_inbox_msgs)
            if nf:
                out["nodes"][nid]["node_facts"] = {
                    k: nf[k] for k in ("error_class", "refusal", "attempts", "attempts_log",
                                       "final", "log_path", "prompt_path")
                    if k in nf} | ({"stale_because": nf["stale_because"]}
                                   if "stale_because" in nf else {})
        # why-rerun: a pending node WITH a committed record is efp-stale (an amend
        # invalidated it) — say so beside the fingerprint, read model only.
        if rec and v["status"] == "pending":
            sb = _common.explain_stale(r, nid)
            if sb:
                out["nodes"][nid]["stale_because"] = sb
    # est-043wk: the revision token last — its ledger row count comes from the
    # scan the stale-reason walk just made (one 221 MB pass for the response,
    # not two). The value is a read of the same two files as before.
    out["graph_revision"] = _graph_revision(r)
    # Cumulative spend is independent of heartbeat. Only a live spawn's (verified, or ledger-marked foreign-ns) exact
    # session title can supply current activity; historical unended rows are not live.
    try:
        cm = _common.run_child_metrics(r, graph=st["graph"], records=recmap)
    except Exception:
        cm = {}
    if cm or any(v.get("active_spawn") for v in st["nodes"].values()):
        # #114 (WF-04): the numeric fold + known/unknown policy is the ONE helper
        # wfcommon.fold_child_metrics (presentation — tokens string, children,
        # scope, cost_usd, heartbeat splice — stays here). api_calls is absent
        # from a fold whose rows include an unknown child, so the run total sums
        # the folds that produced a number and omits api_calls itself whenever
        # ANY node fold omitted it — never a partial sum advertised as exact.
        tot = {"tokens_in": 0, "tokens_out": 0, "api_calls": 0, "tool_calls": 0, "cost": 0.0}
        api_calls_known = True
        for nid in out["nodes"]:
            # bd_2026-11-13-0ukh + WP-45: attribution, fold and heartbeat ride
            # the ONE grouping (wfcommon.node_metrics_group) — a node's rows
            # can straddle the natural and the budget-alias form (index-width
            # flip, pre-budget history); a single-form prefix would show a
            # vanity 0 while the node's children run.
            active = st["nodes"][nid].get("active_spawns", [])
            grp = _common.node_metrics_group(cm, st["run_id"], nid, active)
            mine = grp["mine"]
            if not mine and not active:
                continue
            # a live-only node (verified spawn, no DB rows yet) folds as zeros,
            # exactly as the pre-helper sum-over-empty-did: "0▸0", not a crash.
            f = grp["folded"] or {k: 0 for k in tot}
            current = grp["heartbeat"]
            line = {"tokens": f"{f['tokens_in']}▸{f['tokens_out']}"}
            if "api_calls" in f:
                line["api_calls"] = f["api_calls"]
            else:
                api_calls_known = False
            line["tool_calls"] = f["tool_calls"]
            line["children"] = len(mine)
            line["scope"] = "cumulative"
            if f["cost"]:
                line["cost_usd"] = round(f["cost"], 4)
            if current["live"]:
                la = current["last_activity"]
                line["live"] = current["live"]
                line["idle_s"] = int(time.time() - la) if la is not None else None
                line["last"] = current["last_desc"]
                line["last_tool_at"] = la  # #18: the epoch of the last verified activity
            out["nodes"][nid]["metrics"] = {**out["nodes"][nid].get("metrics", {}), **line}
            # #127 (est-zsws): the heartbeat verdict rides EVERY running node's
            # status line — derived from the fold just built plus the #128
            # progress artifact age. Read model only: no writes, no key for a
            # node that is not running.
            if st["nodes"][nid].get("status") == "running":
                out["nodes"][nid]["heartbeat"] = _common.heartbeat(
                    line, out["nodes"][nid].get("progress"))
            for k in tot: tot[k] += f.get(k) or 0
        out["metrics"] = {"tokens": f"{tot['tokens_in']}▸{tot['tokens_out']}",
                          **({"api_calls": tot["api_calls"]} if api_calls_known else {}),
                          "tool_calls": tot["tool_calls"], **({"cost_usd": round(tot["cost"], 4)} if tot["cost"] else {})}
    # #127 (est-zsws): one-line run-level explain composed ONLY from fields the
    # payload already carries (statuses, heartbeat verdicts, blocked_by, parked).
    # Terminal runs have nothing to explain — the key is absent, never an slogan.
    # est-sy342.21 ask 3: a DEAD interrupted run whose last boot refused on the
    # clean-lane assert is explained by its BLOCKER, not by a bare `wait` slogan —
    # bare wait re-enacts the same refusal. The gate is the on-disk refusal fact
    # (runner_exit names error_class lane_wreckage); the rows come from a FRESH
    # scan with the boot's own predicate, so a lane the operator already banked
    # stops blocking here the moment it is banked (derive-only: bytes, never hope).
    if (st["status"] == "interrupted" and not st.get("runner_live")
            and "lane_wreckage" in ((st.get("runner_exit") or {}).get("reason") or "")):
        try:
            _lw = _common.lane_wreckage_scan(
                r, st["graph"].get("nodes") or [],
                skip_committed=True)
        except Exception:
            _lw = []
        if _lw:
            out["lane_wreckage"] = _lw
    _ex = _common.run_explain(out)
    if _ex:
        out["explain"] = _ex
    # est-2ek.1.158: a graph that declares `result: <node id>` names the node whose
    # output IS the run verdict; terminal status/wait report it (derive-only: the
    # node entry built above). Graphs without the key never gain the field.
    # The graph rides the state this response publishes — one revision, no
    # second graph.json read (bd_2026-11-25-cj2).
    _rid = st["graph"].get("result")
    if isinstance(_rid, str) and _rid in out["nodes"] and _common.run_is_terminal(st["status"]):
        # est-3acn: `partial` (RunBudget terminal) reports the declared result
        # too — the capped run's outputs are committed facts, and the owner
        # reading `result` is exactly who wants the harvest named.
        out["result"] = {"node": _rid, "status": out["nodes"][_rid]["status"],
                         "output": out["nodes"][_rid].get("output")}
    # A3: derived "what next?" — computed ONLY from the run_state fields already in
    # hand (derive-only, never a guess; an unreadable state yields no `next` at all).
    # The agent does what `next` says; an empty `next` means the run is terminal.
    s = st["status"]
    if s == "held" and st.get("held_gate"):
        hg = st["held_gate"]
        out["next"] = [{"action": "release", "gate_id": hg.get("id"),
                       "options": hg.get("options") or []}]
    elif s in ("running", "pending", "interrupted"):
        row: dict = {"action": "wait"}   # est-sy342.21: the row gains list-typed rows (lane_wreckage)
        # est-2ek.1.833: a live run with no progress because the GLOBAL agent-seat
        # cap is full names that reason, the cap and the oldest wait age.
        sw = {nid: v["seat_wait"] for nid, v in st["nodes"].items() if v.get("seat_wait")}
        if sw and st.get("runner_live"):
            ages = [w["age_s"] for w in sw.values() if isinstance(w.get("age_s"), int)]
            # est-1n7gx (collapse-to-one law): first-non-None cap scanned the dict's
            # INSERTION order (node-state assembly luck); scan sorted(sw) — node ids
            # are unique, so (node-name ASC) is a total scan order and every reader
            # answers the same cap for the same run bytes.
            row.update({"reason": "seat_wait", "nodes": sorted(sw),
                        "cap": next((sw[n].get("cap") for n in sorted(sw)
                                     if sw[n].get("cap") is not None), None),
                        "age_s": max(ages) if ages else None})
        # Wake-contract note (derive-only law honored): present ONLY when run.json
        # carries the door's owner.session_id stamp — the exact precondition that
        # makes between-turns re-entry real. Grounded, not a guess.
        _own = (jload(r / "run.json", {}) or {}).get("owner")
        if isinstance(_own, dict) and _own.get("session_id"):
            if (out.get("wake") or {}).get("route") == "unreachable":
                # est-orcj9.27: the admitted run stamped its notice route dead —
                # promising a wake turn here would re-enact the E11 shape (the
                # silent orphan). The note routes the agent to the fallback.
                _rc = (out.get("wake") or {}).get("route_error_class") or "unknown"
                row["wake"] = (f"owner session is stamped but the notice route is unreachable "
                               f"({_rc}) — wake delivery unproven: watch with status/wait "
                               f"instead of ending your turn")
            else:
                row["wake"] = ("owner session is stamped: notices reach this session inside its own turn "
                               "(batched tool-result digest while busy; leftovers fold into one wake) — do not poll")
        # est-sy342.21 ask 3: on a clean-lane refusal the `next` row names the BANK
        # command, not a bare `wait` — the blocker is the fact; the wait is what
        # follows the banking. Same bytes as out["lane_wreckage"]/explain (A3).
        if out.get("lane_wreckage"):
            row["blocked_by"] = "lane_wreckage"
            row["lane_wreckage"] = out["lane_wreckage"]
            row["note"] = ("bank the dead attempt's WIP first — bare wait re-hits the "
                           "clean-lane assert: "
                           + "; ".join(f"`{o['bank_cmd']}`" for o in out["lane_wreckage"])
                           + " (or save a patch at the named bank_patch), then wait re-drives")
        out["next"] = [row]
    elif s == "failed":
        rows = [{"action": "amend", "node": nid, "error_class":
                 (out["nodes"][nid].get("node_facts")
                  or _common.node_facts(r, nid) or {}).get("error_class", "unknown")}
                for nid, v in st["nodes"].items() if v["status"] == "failed"]
        if not rows and st.get("dead_end"):
            # est-sy342.56: a dead_end close fails with NOTHING failed — the
            # row names the pruned node and, under decided_by, the node whose
            # committed output decided the prune (never an order_only
            # predecessor), and error_class reads dead_end, not the unknown
            # fall-through. The run still reads failed per est-f1w4u.
            rows = [{"action": "amend", "node": d.get("pruned"),
                     "error_class": "dead_end",
                     "decided_by": d.get("decided_by") or []}
                    for d in st["dead_end"]]
        # failed with no failed node visible (e.g. a recorded crashed runner): amend the run.
        out["next"] = rows or [{"action": "amend", "node": None, "error_class": "unknown"}]
    elif s in ("done", "partial", "stopped"):
        # est-3acn: a RunBudget `partial` is terminal — `next` is EMPTY, never
        # absent (absent means the read could not ground a guess; empty means
        # the run is closed). The cap's story lives in out["budget"].
        out["next"] = []
    # PR-4: orphan-held flag — advisory, fail-open. The owner session died while the
    # run waits at a gate; stop is listed FIRST, release/wait rows stay (the operator or a
    # new session can still answer). A different live session's status re-attaches.
    try:
        _oh = _orphan_watch.status_info(r, st, _session_env("HERMES_SESSION_ID") or None) \
            if _orphan_watch.enabled() else None
        if _oh:
            out["orphan_held"] = True
            out["waiting_on"] = _oh
            out["next"] = [{"action": "stop", "note": "owner session died; stop or re-attach"},
                           *(out.get("next") or [])]
    except Exception:
        pass
    # est-0k6be (R1-R4): a terminal status/wait answer ships every committed node
    # output inline, and on a run with a large harvest that answer blew past the
    # harness tool-result ceiling (hermes-agent core tools/results.py replaces any
    # result over 100,000 chars with a 1,500-char preview, so the caller lost the
    # WHOLE answer, the small verdict outputs it branches on included). So bound
    # the WHOLE terminal answer, not each output: at/below the budget ship it
    # untouched — byte-for-byte what this function returned before the budget
    # existed — and only above it point the largest node outputs, with the SAME
    # pointer the non-terminal slice already uses (_output_pointer, unchanged
    # shape), until the answer fits. Nothing is ever silently truncated: an
    # output ships whole or pointed whole. The measure is the DEFAULT answer as
    # it stands HERE — every field added, the clocks fold already applied at its
    # est-sy342.20 place — serialized the way `handle` returns it; that is the
    # unpointed answer's own size, NOT the detail="full" size (the full answer
    # never folds, so it can be larger). The receipt's own bytes are reserved in
    # the fit arithmetic, so whenever pointing can bring the answer under the
    # budget, the answer the caller receives — receipt included — is under it.
    # R2 order (collapse-to-one, law est-1n7gx), stated with its because-clause:
    # largest output first, ties by node id ascending, and the graph's declared
    # `result` node LAST — the small outputs are the verdicts the caller branches
    # on and the declared result is the run's answer, so the values worth keeping
    # inline are pointed last. Candidates come from the committed records: in a
    # default terminal answer every node output IS the committed output, never a
    # pointer, so no pointer-looking check belongs here (agent data may
    # legitimately carry an `output_ptr` key), and an output is pointed only
    # when its pointer is SMALLER than the output:
    # pointing an output that is no bigger than its own pointer cannot help, so
    # an answer may go out over the budget only when every output that pointing
    # would shrink has been pointed (R4, amended). The running total moves by
    # exact arithmetic off sizes already in hand — each output's and pointer's
    # serialized bytes, twice for the result node, because its `result` echo
    # carries the same value as the node entry and is re-pointed with it (R3) —
    # never a re-serialize once per node. The receipt rides only when at least
    # one output was actually pointed; an over-budget answer with nothing to
    # point is returned exactly as it ships today. detail="full" and every
    # non-terminal answer skip this whole pass and stay byte-identical to
    # origin/main.
    if _common.run_is_terminal(st["status"]) and not full:
        def _dj(v):
            return json.dumps(v, ensure_ascii=False, default=str)   # the door's own serialization
        _budget = _status_budget()
        _payload_bytes = len(_dj(out))
        if _payload_bytes > _budget:
            def _receipt_cost(pointed_so_far):
                # The singleton's serialized length IS the incremental cost of
                # appending this member to the nonempty `out` object: under this
                # same default-separator json.dumps the member joins with a
                # two-char `, ` separator, and the singleton's two braces are
                # exactly those two chars, so no extra comma char may be charged here; a +1
                # over-points the exact-equality boundary (est-0k6be 4(d)).
                return len(_dj({"output_budget": {"limit": _budget,
                                                  "payload_bytes": _payload_bytes,
                                                  "pointed": pointed_so_far}}))
            _rid = st["graph"].get("result")
            _echo = isinstance(_rid, str) and "result" in out
            _cand = {}
            for _nid, _v in out["nodes"].items():
                _rec = recmap.get(_nid)
                _out = _v.get("output")
                if (_rec is not None and _v.get("status") in ("done", "partial", "failed")
                        and "output" in _v):
                    _ptr = _output_pointer(_rec)
                    _inl, _psz = len(_dj(_out)), len(_dj(_ptr))
                    if _psz < _inl:                     # pointing must actually shrink
                        _cand[_nid] = (_inl, _ptr, _psz)
            _order = sorted((_n for _n in _cand if _n != _rid),
                            key=lambda _n: (-_cand[_n][0], _n))
            _order += [_rid] if _rid in _cand else []
            _cur, _pointed = _payload_bytes, 0
            for _nid in _order:
                if _cur + _receipt_cost(_pointed) <= _budget:
                    break
                _inl, _ptr, _psz = _cand[_nid]
                out["nodes"][_nid]["output"] = _ptr
                _copies = 2 if (_nid == _rid and _echo) else 1
                if _copies == 2:
                    # R3: the echo's `output` IS the node entry's `output` —
                    # here the pointer dict, in both places, never output:null.
                    out["result"]["output"] = _ptr
                _cur += _copies * (_psz - _inl)         # exact delta; no per-node re-serialize
                _pointed += 1
            if _pointed:
                out["output_budget"] = {"limit": _budget, "payload_bytes": _payload_bytes,
                                        "pointed": _pointed}
    _corrupt = _run_faults(r)
    if _corrupt:
        out["corrupt"] = _corrupt
    return out

def _wait_foreign(args, st, resolved_via):
    """#58: wait on a run resolved OUTSIDE the caller's resolved root. Read-only
    watch: follow to a terminal/attention state, never spawn (the runner belongs to
    the owner's root; _spawn_runner from here would stamp the wrong HERMES_HOME and
    the runner_alive root-compare would reject it anyway). Answers carry the same
    resolved_via warning as the sibling status read."""
    note = ("run lives under a sibling root — this wait is read-only: resume/write "
            "verbs (wait-resume, release, amend, stop) must be issued from the owning home")
    cap = min(float(args.get("timeout", _common.WAIT_BLOCK_DEFAULT_S)), _common.WAIT_BLOCK_CAP_S)
    t0 = time.time()
    while st["status"] in ("running", "pending") and st.get("runner_live"):
        if time.time() - t0 > cap:
            return {**act_status(args), "resolved_via": resolved_via,
                    "note": f"still running after {int(time.time()-t0)}s (wait again) — {note}"}
        time.sleep(2)
        _r, st, _via = _resolve_read_run(args.get("run_id"))
        if not st:
            return {"error": "unknown run_id"}
    out = act_status(args)
    if isinstance(out, dict) and "error" not in out:
        out["resolved_via"] = resolved_via
        out["resolved_via_note"] = note
    return out

# wait-poll gate constants (perf lane wait-poll, measured on 2.4.1): a poll
# tick is ONE stat of the run's exit receipt (~µs, no child process, no parse);
# the full-read backstop keeps the base loop's own 2 s cadence, so a quiet long
# wait derives exactly as often as the base loop did.
_WAIT_POLL_FIRST_S = 0.1   # first tick gap after a full read; doubles per tick
_WAIT_POLL_CAP_S = 0.4     # tick cap — deliberately NOT the base 2 s: the tick
                           # is what notices the receipt between backstop reads,
                           # so a 2 s cap would hand the fixed-2 s completion
                           # latency straight back for any run that finishes
                           # after the first few seconds. 0.4 s keeps the
                           # worst-case receipt→return notice under half a
                           # second at ANY point in the wait.
_WAIT_FULL_S = 2.0         # full-read backstop: the base loop's sleep(2)


def _wait_receipt_sig(r):
    """The wait gate's cheap change signal: (mtime_ns, size) of the run's exit
    receipt, None when absent. Stat-only — the receipt is the runner's ONE
    terminal write per process (first verdict wins, wf.py write_runner_exit's
    _EXIT_WRITTEN guard; a resumed runner unlinks it for a fresh verdict), so a
    trigger on it is bounded to ~one extra derivation per verdict event — and
    that derivation is the one that returns. The receipt is deliberately the
    ONLY file watched: events.jsonl moves on every node commit, and a trigger
    on it would make the derivation rate track run chattiness; progress-driven
    states (held, all-settled) ride the backstop grid exactly as before. A MISS
    is safe by construction: the backstop in act_wait still fires, so the
    worst-case detection latency for anything this stat cannot see (a silently
    dead runner releases its flock without writing a byte) stays exactly the
    base loop's 2 s."""
    try:
        st = (r / "runner_exit.json").stat()
    except OSError:
        return None
    return (st.st_mtime_ns, st.st_size)

def _amended_stop(r, st):
    """A stopped run its owner amended afterwards (est-rmatq). The status stays
    `stopped` until a runner boots, and that boot accepts exactly this marker
    pair (wf.py main), so the explicit wait is what starts it."""
    return (st["status"] == "stopped" and (r / "restart.request").exists()
            and not (r / "stop.request").exists())

def act_wait(args):
    """Explicit resume/watch verb. Read-only status/list never spawn; wait may
    resume pending, interrupted or stopped-then-amended work, then block while a
    verified runner lives."""
    r, st, resolved_via = _resolve_read_run(args.get("run_id"))
    if not st:
        return {"error": "unknown run_id"}
    if resolved_via:   # #58: read convenience only — never spawn a runner from a foreign root
        return _wait_foreign(args, st, resolved_via)
    top_alive = None
    if st["status"] in ("running", "pending", "interrupted") or _amended_stop(r, st):
        top_alive = bool(st.get("runner_live"))   # A2 one-read law: THE ONE read
        if not top_alive and st.get("runner_lock") == "wedged":
            # #44 escape hatch (automatic half): the lock says HELD while the
            # kernel ledger proves ZERO holders and the admission lease is proven
            # dead — nothing can ever progress on that shape, so wait heals it
            # BEFORE the respawn below. The heal is the single safety authority
            # (wfcommon.heal_wedged_runner_lock): it REFUSES on EACCES (B1), on
            # any live holder, and on the lease-absent legacy shape (that one
            # only the explicit operator verb carries authority over). A refused
            # heal falls through to the honest status answer — never a false
            # respawn over a live holder (the flock admission still makes even a
            # raced spawn a harmless WORKFLOW_BUSY loser).
            _effect_arm()
            _wedge_heal = _common.heal_wedged_runner_lock(r)
            if _wedge_heal.get("reason") == "healed":
                _effect_mark()
                st = run_state(r)
                top_alive = bool(st.get("runner_live"))
        if not top_alive:
            _effect_arm()
            _respawn_runner(r)  # only this explicit wait resumes unfinished work
            _effect_mark()
    # fb-validator-duo (2026-09-26): echo the clamp when it bites.
    raw_timeout = args.get("timeout", _common.WAIT_BLOCK_DEFAULT_S)
    requested = float(raw_timeout)
    cap = min(requested, _common.WAIT_BLOCK_CAP_S)
    clamp_note = (f"timeout clamped to {_common.WAIT_BLOCK_CAP_S}s (requested {raw_timeout})"
                  if requested > _common.WAIT_BLOCK_CAP_S else None)
    def _echo(out):
        if clamp_note and isinstance(out, dict) and "error" not in out:
            out["timeout_note"] = clamp_note
        return out
    # The harness kills any tool call at its own concurrent-batch deadline (default
    # 420s). Yield at 330s with a clean "wait again" so the parent is never left with
    # a client-side "timed out after 420.0s" error mid-sleep (papercut 2026-09-22).
    seg = min(cap, 330)
    t0 = time.time()
    last_spawn, spawn_tries = 0.0, 0
    def _respawn_throttled():
        """91b9a3de companion (R6): the flock probe has a sub-second HELD window
        after a SIGKILL — the kernel releases only once the dying process is torn
        down — so the top-of-call liveness read can legitimately say alive for a
        runner that is already dying. When the loop then sees the work orphaned,
        re-attempt the spawn — but ONLY when the top read said alive (that dying
        shape; test_live_truth pins one spawn per explicit resume otherwise), at
        most 3 tries, and at most ~1/s. The runner's own flock admission makes a
        double-spawn harmless (loser emits WORKFLOW_BUSY and exits — see
        _spawn_runner's law), so the bound only needs to cap a crash-loop."""
        nonlocal last_spawn, spawn_tries
        if spawn_tries >= 3 or time.time() - last_spawn < 1.0:
            return False
        last_spawn, spawn_tries = time.time(), spawn_tries + 1
        _effect_arm()
        _respawn_runner(r)
        _effect_mark()
        return True
    # The wait-poll gate (perf lane wait-poll): the base loop re-derived the
    # ENTIRE read model every 2 s inside the gateway (~17 ms + one lock-probe
    # child per tick, up to the 330 s self-yield) and noticed a finished run
    # only at the next tick (measured on 2.4.1, 2026-12-09, by the perf lane's
    # repeated waits: median 1.96 s / worst 2.19 s after runner_exit.json landed
    # — the lane recorded that spread, not its n). A tick now costs ONE stat — the exit receipt's
    # (mtime_ns, size), see _wait_receipt_sig — and a full derivation happens
    # when (a) the receipt moved, so a finished run is noticed within the next
    # sub-second tick at ANY point in the wait, or (b) _WAIT_FULL_S passed
    # since the last full read: the BACKSTOP, which is the base loop's own 2 s
    # cadence, so anything a stat cannot see (a silently dead runner releases
    # its flock without writing a byte) is still caught within the base 2 s and
    # a quiet long wait derives exactly as often as the base loop did. Every
    # DECISION below stays byte-identical and still stands on ONE full
    # run_state read (the A2 one-read law): the gate can only make that read
    # happen sooner, never skip one the backstop owes, and never feeds a
    # decision itself — the published answer always comes from THE one read.
    sig = _wait_receipt_sig(r)
    full_due = time.monotonic() + _WAIT_FULL_S
    poll = _WAIT_POLL_FIRST_S
    derive = True   # first tick: the post-revive truth, exactly as the base loop
    def _pacing():
        """The base loop's time.sleep(2) lived here: back off the TICK gaps
        (0.1 → 0.2 → 0.4 s, capped) but never sleep past the full-read
        backstop deadline, so the 2 s derivation grid is hit to the millisecond
        and the tick gaps stay short enough to notice the receipt in time."""
        nonlocal poll
        time.sleep(min(poll, max(0.0, full_due - time.monotonic())))
        poll = min(poll * 2, _WAIT_POLL_CAP_S)
    while True:
        cur = _wait_receipt_sig(r)
        if not (derive or cur != sig or time.monotonic() >= full_due):
            _pacing()
            continue
        st = run_state(r)
        sig = cur   # the stat state the read began from: anything written during
        # or after it re-trips the gate on the next tick (an extra read, never
        # a skipped one — the safe direction)
        full_due = time.monotonic() + _WAIT_FULL_S
        derive = False
        alive = st.get("runner_live", False)   # THE ONE read (91b9a3de companion) —
        # a re-probe microseconds later can flip across a dying runner's flock and
        # leave status/alive disagreeing (the R6 regression shape).
        # Version-skew guard (burned 2026-09-23): a runner spawned fresh from disk may
        # commit statuses this door's read model predates; its own verdict is the truth.
        rx = (st.get("runner_exit") or {}).get("reason")
        if rx == "done" and not alive:
            return _echo(act_status(args, _derived=(r, st)))
        if not alive or (st["status"] not in ("running", "pending")
                         and not _amended_stop(r, st)):   # booting: marker not consumed yet
            if st["status"] == "interrupted" and top_alive \
                    and _respawn_throttled():
                time.sleep(0.25)
                derive = True   # the base loop re-read immediately here; keep that
                continue
            return _echo(act_status(args, _derived=(r, st)))
        if time.time() - t0 > cap:
            return _echo({**act_status(args, _derived=(r, st)), "note": f"still running after {cap}s (wait again)"})
        if time.time() - t0 > seg:
            return _echo({**act_status(args, _derived=(r, st)), "note": f"still running after {int(time.time()-t0)}s — call wait again (self-yield at {int(seg)}s keeps us under the harness tool deadline)"})
        _pacing()

# ---------- graph revision CAS (issue #19) ----------
# The revision is DERIVED, never stored: "seq:sha16" over the run's own bytes
# (seq = amends.jsonl line count, 0 for a fresh run; sha16 = sha256 of the
# current graph.json bytes, first 16 hex). Nothing to migrate (R10: pre-token
# run dirs already carry everything the token is computed from) and a stored
# token could drift from the graph it claims to name — a derived one cannot.
# Only the door's two graph.json writers exist (act_run at create, act_amend),
# so seq is monotone: every graph mutation appends exactly one amends row
# (act_run mints a run with seq 0). All CAS + write happens under the per-run
# door lock: the runner's admission flock is held for the runner's whole
# lifetime on the runner side, so the door cannot take it (deadlock).

def _graph_revision(r):
    """The run's current graph revision "<seq>:<sha16>", or None when the run
    has no graph.json (unknown run / no graph to pin)."""
    return _common.graph_revision(r)

def _revision_cas(r, args):
    """Compare-and-set on the graph revision. Tokenless (key absent/None) =
    today's last-writer-wins semantics, unchanged (returns None). A submitted
    token that differs from the head returns the typed refusal — the CALLER
    must have checked this under _graph_lock(r) and must write NOTHING on a
    refusal; the head named in the error is the head the caller must re-read
    and rebase against."""
    tok = args.get("graph_revision")
    if tok is None:
        return None
    head = _graph_revision(r)
    if tok == head:
        return None
    return {"error": "graph_revision_stale", "yours": tok, "head": head}

@contextlib.contextmanager
def _graph_lock(r):
    """#19: the per-run door lock held by every graph-revision CAS and every
    graph.json mutation (act_amend's read-modify-write; the CAS-guarded inbox
    append and gate-answer write). Locking only inside the WRITERS — the shared
    jload primitive is untouched (it is a god node; callers stay unchanged)."""
    with (r / "graph.lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)

def _gate_committed(r, gate_id, byid=None):
    if byid is None:
        graph = jload(r / "graph.json")
        if not graph:
            # w3-06: a damaged graph cannot prove a gate uncommitted — fail
            # closed for the release dedupe instead of rebuilding byid={}.
            _bad = _faults_for(r / "graph.json", _common.read_faults())
            if _bad:
                return True
            graph = {}
        byid = {n["id"]: n for n in graph.get("nodes", [])}
    gate = byid.get(gate_id)
    # A read-model "skipped" can be derived before any node record commits.
    return (gate is not None and gate.get("type") == "gate"
            and _common.node_rec(r, gate, byid)[0] in ("done", "skipped"))


def _gate_answer_fields(gate, answer):
    """The committed answer fields for one operator release (w2-05).

    A gate that declares NO options keeps free-form text untouched: the answer
    is a contract, not a missing list, so the literal text stays in `answer`
    (no split fields are invented). A gate WITH declared options commits the
    closed option member in `answer` — the field every shipped `when` equality
    branches on — and preserves the operator's literal text in `answer_raw`,
    with the scope payload after '<option>:' in `answer_detail` (None for an
    exact member). `_gate_option_error` has already proven the leading token is
    a declared option before this runs."""
    options = gate.get("options")
    if not isinstance(options, list) or not options:
        return {"answer": answer}
    text = str(answer or "").strip()
    for opt in options:
        o = str(opt)
        if text == o:
            return {"answer": o, "answer_detail": None, "answer_raw": answer}
        if text.startswith(o + ":"):
            return {"answer": o, "answer_detail": text[len(o) + 1:].strip(),
                    "answer_raw": answer}
    return {"answer": answer}


def _gate_option_error(gate, gate_id, answer):
    """hwsep-tnz w2-13: a gate's declared options are a CLOSED choice.

    The door committed ANY string: a gate announced with ['publish','hold'] took
    'publishh', so every downstream `when out.<gate>.answer == 'publish'` silently
    went false and nothing was ever typed as an error. The leading token is now
    measured against the declared list — accepting, in order:

      * the exact member,
      * a member carrying a scope payload (`'<option>: <detail>'`) — the shipped
        triage-route law ("act: refund pw-101 up to $50") and the gated-publish
        receipt's "publish: copy staged.bin to …" both stay legal,
      * an option that itself contains a colon ('override: ship anyway') by the
        exact-member arm.

    A non-member is refused with the nearest option named, BEFORE any answer is
    written or a runner woken. A gate that declares NO options keeps free-form
    text untouched — free text is a contract, not a missing list.
    """
    options = gate.get("options")
    if not isinstance(options, list) or not options:
        return None
    text = str(answer or "").strip()
    for opt in options:
        o = str(opt)
        if text == o or text.startswith(o + ":"):
            return None
    pool = [str(o) for o in options]
    near = _did_you_mean(text, pool)
    hint = f" — did you mean {near[0]!r}?" if near else ""
    rows = [{"node": gate_id, "field": "answer",
             "msg": f"answer {text!r} is not one of this gate's options {pool}{hint}; "
                    f"a scoped answer is spelled '<option>: <detail>'; nothing was answered"}]
    return _refusal(rows, ok=False, options=pool)

def _graph_json_bytes(graph):
    """THE graph.json serializer lives in wfcommon: the amend write, the "did it
    land?" test and the runner's boot repair are ONE encoding (w2-29)."""
    return _common.graph_json_bytes(graph)


def _amend_commit_repair(r):
    """The two-file commit's reconcile law is wfcommon's, so the runner's boot
    consumes the same body this door calls (w2-29 / D44)."""
    return _common.amend_commit_repair(r)


def _append_amend_row(r, row):
    """Append ONE amends.jsonl row and make it a LINE (w2-29). The row is the
    commit's INTENT and lands before graph.json, so a crash mid-write leaves a
    partial line — and the next append landing flush against it would merge two
    intents into one unparseable record. Terminate an unterminated tail first,
    then append+fsync, so a landed row is a durable, complete record before the
    graph replace that completes the commit."""
    with (r / "amends.jsonl").open("a+b") as fh:
        try:
            fh.seek(0, os.SEEK_END)
            if fh.tell() > 0:
                fh.seek(-1, os.SEEK_END)
                if fh.read(1) != b"\n":
                    fh.write(b"\n")
        except OSError:
            pass
        fh.write((json.dumps(row) + "\n").encode("utf-8"))
        try:
            fh.flush()
            os.fsync(fh.fileno())
        except OSError:
            pass


def _release_core(r, gate_id, answer, ui=False):
    """ONE gate-answer path for tool and UI. Write only if absent or stale.
    The tool may re-drive the same uncommitted operator answer without rewriting
    it. Stopped/stopping runs still refuse; amend or re-run to continue."""
    graph = jload(r / "graph.json")
    if not graph:
        _bad = _faults_for(r / "graph.json", _common.read_faults())
        if _bad:
            return {"ok": False, "error": _unreadable_error(r, _bad),
                    "corrupt": _bad}
        return {"ok": False, "error": "unknown run"}
    if (r / "stop.request").exists() or run_state(r)["status"] == "stopped":
        return {"ok": False, "error": "run is stopped/stop pending — answer refused; amend or re-run to continue"}
    byid = {n["id"]: n for n in graph["nodes"]}
    gate = byid.get(gate_id)
    if not gate or gate.get("type") != "gate":
        return {"ok": False, "error": "no such gate node in this run"}
    gate_path = r / "gates" / f"{gate_id}.json"
    old = jload(gate_path)
    if old is None and gate_path.exists():
        _bad = _faults_for(gate_path, _common.read_faults())
        if _bad:
            # An unreadable earlier answer is not an absent one: refusing the
            # overwrite prevents a duplicate/conflicting effect.
            return {"ok": False, "error": _unreadable_error(r, _bad),
                    "corrupt": _bad}
    # w2-09: the merged read (operator slot first, machine slot fallback) is
    # authoritative on EVERY release attempt, not only when an operator file
    # already exists. A hold-expiry machine default therefore counts as
    # answered and a later operator release cannot duplicate it.
    current = _common.gate_answer_valid(r, gate, byid)
    if current is not None:
        cur_raw = current.get("answer_raw")
        if not isinstance(cur_raw, str):
            cur_raw = current.get("answer")
        if (ui or current.get("_machine") or cur_raw != answer
                or _gate_committed(r, gate_id, byid)):
            return {"ok": False, "error": "gate already answered (current graph)"}
    # #152 fail-closed compat check (mixed-version door/runner skew): the respawn
    # this release may trigger runs THIS door's bundled wf.py — so this door's
    # validator IS the respawner's admission validator. If it refuses the
    # committed graph, writing the answer would consume it into a doomed
    # 'crashed: graph invalid' death: the answer becomes unrecoverable
    # ('gate already answered') and the lap must be re-walked. Refuse instead,
    # write NOTHING, leave the hold intact for a door that can honor it.
    # One-pass defect reporting (c01b4a0 style); zero cost when it passes.
    _errs = validate_graph_errors(graph["nodes"])  # the respawner validates exactly this
    if _errs:
        _off = "; ".join(f"node {e['node']}: {e['field']} — {e['msg']}" for e in _errs[:5])
        if len(_errs) > 5:
            _off += f"; (+{len(_errs) - 5} more)"
        return {"ok": False,
                "error": f"this door cannot drive this graph — drive it from its own tree ({_off})"}
    if current is not None:
        return {"ok": True, "already_answered": True, "at": current.get("at")}
    _opt = _gate_option_error(gate, gate_id, answer)
    if _opt:
        return _opt
    rec = {**_gate_answer_fields(gate, answer), "_def": efp(byid, gate),
           "fp_rule_version": _common.FP_RULE_VERSION,
           "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    if ui: rec["_ui"] = True
    _effect_arm()
    (r / "gates").mkdir(exist_ok=True)
    p = r / "gates" / f"{gate_id}.json"
    _common.record_io.write(p, json.dumps(rec, ensure_ascii=False))
    _effect_mark()
    try:   # PR-4: an answered gate is no longer orphan-held (advisory, fail-open)
        _orphan_watch.revoke_run(r.name, "release", by=_session_env("HERMES_SESSION_ID") or None)
    except Exception:
        pass
    # Additive receipt contract (bd_2026-11-13-qri review-2 Q1/Q2): the success
    # response carries the server-stamped `at` so the UI receipt/toast show the
    # DURABLE timestamp, not a client clock. Additive key only — every existing
    # caller reads .get("ok"); act_release's tool path ignores res on success.
    return {"ok": True, "at": rec["at"]}

def act_release(args):
    r, bad = _require_run(args)
    if bad:
        return bad
    gate_id = args.get("gate_id")
    # #19 (est-19k9w): optional CAS — a gate answer is a write against the
    # CURRENT graph (its efp is computed from the live defs); answering under a
    # revision the caller never saw is refused with NOTHING written — the hold
    # stays exactly as it was. release never bumps the revision: it does not
    # touch graph.json. The CAS + answer write share one door lock; the respawn
    # happens OUTSIDE it (never hold the door lock across a spawn). The UI path
    # (_release_core directly) is tokenless by construction, today's semantics.
    with _graph_lock(r):
        _stale = _revision_cas(r, args)
        if _stale:
            return _stale
        res = _release_core(r, gate_id, args.get("answer", ""))
    if not res.get("ok"):
        return res
    mode = _resume_after_action(r, consumed=lambda: _gate_committed(r, gate_id))
    # est-gexk5: promise the boundary commit only on the independent recheck
    # (est-3acn answers "consumed" on a terminal false-consume). WP-07 under
    # always-park (WP-R01): a parked runner consumes within one poll — two
    # arms; the down-copy promises nothing; auto_resumed names crash recovery.
    committed = _gate_committed(r, gate_id)
    if res.get("already_answered"):
        res["resume_mode"] = ("not_resumed" if mode == "consumed" and not committed else mode)
    if committed:
        hint = "answer recorded; the runner committed it at its boundary; wake delivery is optional (ledger wake.jsonl), wait for inline observation"
    else:
        if mode == "respawned": res["auto_resumed"] = True
        hint = ("answer durable — the boundary commit was not observed. Re-drive (wait, or resubmit this release) "
                "once the run reads interrupted — a respawned runner consumes the answer at its first boundary; if "
                "the run is terminal it never reads interrupted, nothing will commit the answer and it is inert for "
                "this run (re-run the graph to continue). Wake delivery is optional (ledger wake.jsonl)")
    return {**res, "hint": hint}

def act_release_lock(args):
    """#44 (issue ask 2): the operator escape hatch for a wedged runner.lock.
    The field shape: Errno 11 forever with the kernel ledger proving zero
    holders and the admission lease dead — wait-resume impossible without
    copying directories. Delegates to the SINGLE safety authority
    (wfcommon.heal_wedged_runner_lock): refuses unless the wedge is proven;
    never heals on EACCES (B1) or against a live/advancing holder (B2 — the
    final re-verification under the admission heal-barrier); renames the
    stranded inode aside (evidence kept), never unlinks. Read-only verbs
    (status/list) NEVER heal; only this verb and wait's wedged-gate do."""
    r, st, resolved_via = _resolve_read_run(args.get("run_id"))
    if not st:
        return {"error": "unknown run_id"}
    if resolved_via:   # #58 same law as wait: write verbs never cross roots
        return {"ok": False, "error": "run lives under a sibling root — release_lock "
                "must be issued from the owning home"}
    _effect_arm()
    res = _common.heal_wedged_runner_lock(r)
    if res.get("ok"):
        _effect_mark()
    out = {**res, "run_id": st["run_id"]}
    if res.get("ok"):
        out["hint"] = ("lane re-locked fresh; `wait` resumes unfinished work"
                       if res.get("reason") == "healed"
                       else "no wedge present; nothing to do")
    else:
        out["hint"] = ("refused: the holder is not proven dead (live ledger row, "
                       "EACCES-ambiguous, or legacy lease-absent shape). A LEGACY "
                       "pre-lease dir needs the owner's explicit force — see "
                       "references/operations.md; do NOT retry-loop this verb.")
    return out

_WAKE_NATIVE = None
#: est-sy342.6 R4: the push RPC's bound — the door must never wait longer on
#: a steer-push than this; the queue fallback is always reachable.
STEER_PUSH_TIMEOUT_S = 15.0
STEER_PUSH_DB_TIMEOUT_S = 2.0

def _wake_native():
    """Bind the sibling wake_native.py by path at first use (the same sibling-
    binding law as _common; est-sy342.6: the steer-push transport lives there,
    beside the session.resume client). Returns the module, or None when it
    cannot be loaded — the seam maps that to not-delivered, never a raise."""
    global _WAKE_NATIVE
    if _WAKE_NATIVE is None:
        _WAKE_NATIVE = _common.load_sibling(Path(__file__).resolve().parent / "wake_native.py",
                                            "_hermes_workflows_wake_native", memo=False)
    return _WAKE_NATIVE

def _steer_session_row(title, home=None):
    """The state.db half of the steer-push fence (est-sy342.6 R2): exactly one
    open (ended_at null) sessions row under the launched title, carrying its
    runtime_generation. Returns ((session_id, generation), None) or
    (None, the honest reason). Read-only through the ONE state.db door
    (wfcommon.session_open_rows — that module owns the schema, this call site
    owns the wording); any DB failure is a reason, never a raise — a locked or
    unreadable seat DB means the push does not happen and the queue path serves
    (a profile-routed child's row lives in another home: no row here, same safe
    degradation to the queue). est-ouq67: `home` is the RUN's seat home
    (run.json launch_home, see _run_seat_home) — a door serving another profile
    must read the run's state.db, not its own."""
    try:
        rows = _common.session_open_rows(title, home=home, timeout=STEER_PUSH_DB_TIMEOUT_S)
    except Exception as exc:
        return None, f"state.db lookup failed ({type(exc).__name__})"
    if rows is None:
        return None, "no state.db under the seat home"
    if not rows:
        return None, "no open session row for the launched title"
    if len(rows) > 1:
        return None, f"{len(rows)} open session rows for the launched title (ambiguous)"
    sid, gen = rows[0]
    if not isinstance(sid, str) or not sid:
        return None, "open session row carries no id"
    if not isinstance(gen, int) or isinstance(gen, bool):
        return None, "session row carries no runtime_generation (never steer without it)"
    return (sid, gen), None

# ---------- est-orcj9.121: canonical gateway cancellation on stop / lane kill ----------
#: A child PID disappearing is NOT a stopped gateway turn: each child CLI's
#: conversation is a canonical session the GATEWAY owns and keeps running
#: after the CLI died (field shape 2026-12-08). `stop` and `kill` therefore
#: also dial the canonical control path (wake_native.cancel_attempts): the
#: exact session_id read from gateway authority (the open state.db row under
#: the title the LIVE child ACTUALLY carries — never guessed, never
#: re-derived from the recycled attempt counter) and the exact
#: execution_generation read from the gateway's own session.resume snapshot.
#: A CLI that exited and was reaped leaves LAUNCH EVIDENCE only (stamped pid
#: + argv title): the launch proves a process existed, not which session owns
#: the turn, and no durable attempt-to-canonical-session-ID link exists on
#: main, so those lanes keep the OS handoff, report the gateway turn
#: unresolved, and dial zero RPCs (HOLD 7524578894). The OS-side cleanup the
#: runner performs (killpg + orphan sweep) and the marker/event ordering are
#: untouched: this pass only adds the gateway half, rides ONE total budget,
#: and reports — never claims — what actually settled, went stale, revived,
#: or remained unresolved. Unrelated sessions (an operator seat turn, a
#: detached native rollback guardian) are never dialed: custody is captured
#: per VERIFIED live spawn record of THIS run, so nothing pattern-matched
#: ever enters the dial list.
GATEWAY_CANCEL_BUDGET_S = 12.0

def _run_seat_home(r):
    """The Hermes home the run in `r` belongs to: run.json's recorded
    launch_home (est-aice1), else this door's own resolved home (a pre-stamp
    run, or no run in hand: the run dir vanished). A shared runs root (#42)
    holds runs accepted by other homes — a profile gateway pinned to the estate
    root, a test gateway — so the run-scoped verbs (cancel dial, state.db
    session lookup, steer push) must use the RUN's home, never the caller's
    (est-ouq67)."""
    try:
        home = _common.run_launch_home(r) if r is not None else None
    except Exception:
        home = None
    return Path(home) if home is not None else _common.hermes_home()

def _stop_custody(r, node=None):
    """The gateway-cancel custody list, captured at the stop/kill seam BEFORE
    the marker is written (a live runner can consume the marker and finalize
    every record inside the handoff window — the custody must be this verb's
    own past-tense snapshot, not a re-read of bytes a runner replaced).
    Returns [{"node","title","pid"}] over the live-child half —
    spawn_record_live's process-proven verification (pid alive, carrying the
    launched title in argv) — plus [{"node","pid","dead_cli": True}] for
    every status=running record whose stamped pid the live half did NOT
    claim (blocker 1, re-ruled by HOLD 7524578894): a reaped (or pid-
    recycled) CLI leaves LAUNCH EVIDENCE only — the stamp proves a process
    existed, not which canonical session owns the turn — and main carries no
    durable attempt-to-canonical-session-ID link, so those lanes are
    reported UNRESOLVED and never dialled (a pre-Popen marker, pid
    un-stamped, proves no process at all and adds no claim either).
    `node=None` covers the whole run INCLUDING lanes an amendment dropped
    from the graph while its child stayed live (O-9's lesson, read at the
    records seam): every nodes/*.json stem is resolved through the record
    bytes, so a stem can never launder an unverified process into custody.
    """
    if node is not None:
        nids = [node]
    else:
        nids = [n.get("id") for n in (_common.jload(Path(r) / "graph.json", {}) or {}).get("nodes") or []
                if isinstance(n.get("id"), str) and n["id"]]
        try:
            nids += [p.stem for p in (Path(r) / "nodes").glob("*.json")]
        except OSError:
            pass
    out, seen = [], set()
    live_pids, dead, dead_seen = set(), [], set()
    for nid in dict.fromkeys(nids):
        try:
            live = _common.spawn_record_live(r, nid)
        except Exception:
            live = []
        for it in live:
            pid, title = it.get("pid"), it.get("skey")
            if not (isinstance(pid, int) and pid > 0 and isinstance(title, str) and title):
                continue
            if (title, pid) in seen:
                continue
            seen.add((title, pid))
            live_pids.add(pid)
            out.append({"node": nid, "title": title, "pid": pid})
        try:
            paths = [Path(r) / "nodes" / f"{nid}.json",
                     *[p for _i, p in _common.fan_item_record_paths(r, nid)]]
        except Exception:
            paths = []
        for p in paths:
            rec = _common.jload(p)
            if not isinstance(rec, dict) or rec.get("status") != "running":
                continue
            pid = rec.get("pid")
            # est-orcj9.121 blocker 1 (HOLD 7524578894): the stamped pid is
            # LAUNCH evidence. A pid the live half process-proved is already
            # carried; a stamped pid WITHOUT that proof is an exited/reaped
            # (or pid-recycled) CLI — no title lookup, no pin, no dial, just
            # the honest UNRESOLVED report. A pre-Popen marker (pid
            # un-stamped) proves no process ever existed and says nothing.
            if not (isinstance(pid, int) and pid > 0) or pid in live_pids:
                continue
            if pid in dead_seen:
                continue
            dead_seen.add(pid)
            dead.append({"node": nid, "pid": pid, "dead_cli": True})
    # est-orcj9.121 blocker 2 (HOLD 7522212882): resolve and PIN the canonical
    # session NOW, at the custody snapshot — a title looked up after the marker
    # can name a replacement session opened under the same title inside the
    # handoff window (the witness interrupted the replacement and reported the
    # original untouched). A lookup that refuses here is custody refused at the
    # seam, recorded, not dropped. The dial still re-reads the gateway's own
    # resume snapshot for the exact execution_generation — the pin fixes the
    # session identity, the fence still comes from the authority being dialled.
    for e in out:
        ident, why = _steer_session_row(e["title"], _run_seat_home(r))
        if ident is None:
            e["refuse"] = why
        else:
            e["session_id"] = ident[0]
    return out + dead

def _gateway_cancel_suffix(custody, run=None, why="stop"):
    """Dial the canonical cancel for captured custody and compose the truthful
    reply-note suffix (empty string = nothing to say: no launch-proven
    children). Absent/ambiguous custody refuses the DIAL for that lane and is
    reported as refused — the verb stays ok; an honest non-cancel always beats
    a claimed one. Custody carries the session PINNED at the snapshot (blocker
    2, HOLD 7522212882): one open title match at dial time proves no
    continuity — a replacement opened under the same title inside the handoff
    window is a different canonical session and is left alone; the pinned
    session must still be the open row under its title to be dialled. NEVER
    raises: wake_native.cancel_attempts is built the same way (every failure
    is a bounded reason on its report)."""
    if not custody:
        return ""
    _home = _run_seat_home(run)
    entries, refused, dead = [], [], []
    for e in custody:
        if e.get("dead_cli"):
            dead.append(e)
            continue
        if e.get("refuse"):
            refused.append(e["refuse"])
            continue
        ident, why_row = _steer_session_row(e["title"], _home)
        if ident is None:
            refused.append(why_row)
            continue
        if ident[0] != e["session_id"]:
            refused.append("custody changed: another open session row under the launched title")
            continue
        entries.append({"session_id": e["session_id"], "title": e["title"], "node": e["node"],
                        "row_generation": ident[1]})
    reports = None
    if entries:
        wn = _wake_native()
        cancel = getattr(wn, "cancel_attempts", None) if wn is not None else None
        if cancel is None:
            refused.append("wake_native unavailable")
        else:
            reports = cancel(entries, _home,
                             budget_s=GATEWAY_CANCEL_BUDGET_S) or {}
    node_by_title = {e.get("title"): e.get("node") for e in entries if e.get("title")}
    reports = reports or {}
    for _s in reports.get("sessions") or []:
        if isinstance(_s, dict) and not _s.get("node"):
            _s["node"] = node_by_title.get(_s.get("title"))
    if run is not None:
        try:
            _common.record_turn_cancel(run, why, reports)
            # est-pz7hm: unresolved turns are followed by the watchdog tick
            # after the runner is gone (bounded 15 min, fenced to the exact
            # generation this pass saw).
            _common.record_turn_cancel_follow(run, why, reports,
                                              home=_home)
        except Exception:
            pass
    parts = []
    sess = reports.get("sessions") or []
    if sess and reports.get("endpoint"):
        settled = [s for s in sess if s.get("outcome") == "settled"]
        revived = [s for s in sess if s.get("outcome") == "revived_settled"]
        stale = [s for s in sess if s.get("outcome") == "stale"]
        unres = [s for s in sess
                 if s.get("outcome") not in ("settled", "revived_settled", "stale")]
        seg = []
        if settled:
            seg.append(f"{len(settled)} settled")
        if revived:
            seg.append(f"{len(revived)} revived then settled (attributable admission, "
                       "re-interrupted, idle readback)")
        if stale:
            seg.append(f"{len(stale)} stale-generation (the turn had already moved)")
        if unres:
            reasons = "; ".join(sorted({str(s.get("reason") or "unknown") for s in unres}))
            named = []
            for s in unres[:5]:
                title = s.get("title") or s.get("session_id") or "unknown turn"
                node = node_by_title.get(s.get("title"))
                named.append(f"{node} ({title})" if node and title != node else str(title))
            more = f"; +{len(unres) - 5} more" if len(unres) > 5 else ""
            seg.append(f"{len(unres)} unresolved ({reasons}): "
                       + ", ".join(named) + more)
        cancelled = sum(len(s.get("cancelled_admissions") or []) for s in sess)
        if cancelled:
            seg.append(f"{cancelled} observed queued admission(s) cancelled")
        term = sum(len(s.get("already_terminal_admissions") or []) for s in sess)
        if term:
            seg.append(f"{term} observed queued admission(s) already terminal (not cancelled)")
        parts.append("canonical gateway cancel: " + "; ".join(seg)
                     + " — hold_queue is a temporary shield, nothing claimed about "
                     "future arrivals")
    elif sess:
        parts.append(f"canonical gateway cancel: gateway not discoverable — {len(sess)} "
                     "canonical turn(s) NOT cancelled (honest unknown, not stopped)")
    if dead:
        parts.append(f"{len(dead)} gateway turn(s) unresolved (CLI exited and reaped: "
                     "launch evidence, not session custody — no durable session link, "
                     "nothing dialled)")
    if refused:
        uniq = sorted(set(refused))
        shown = "; ".join(u[:90] for u in uniq[:3]) + ("; ..." if len(uniq) > 3 else "")
        parts.append(f"{len(refused)} lane(s) never dialled ({shown}) — refused, "
                     "never guessed")
    if not parts:
        return ""
    return "; " + "; ".join(parts)

def _steer_push(r, node_id, text):
    """est-sy342.6: the steer-push DELIVERY — one helper doing the lookup, the
    fence and the RPC; the single seam a test replaces. A push is attempted
    only on a child whose spawn record proves a live PROCESS under the existing
    spawn-record law (spawn_record_live's process-proven result: a pid, alive,
    carrying the launched title in its argv). The runner's pre-Popen launch
    marker (pid absent) is NOT a live child for a steer — the kill law counts
    it live because the kill is refused at the child's own launch seam, but it
    proves no process to steer, so it takes the queue path (R2 round 2, hold
    comment 7507164470). The title must resolve to exactly one open
    session row (R2); execution_generation is that row's runtime_generation,
    never guessed. The RPC runs OUTSIDE the graph lock with a bounded timeout
    through the wake_native transport (the door's other blocking calls are
    bounded sync-on-worker-thread too — the route ping's wall, the native
    wake's deliver). Returns {"delivered": True, "session_id": sid} or
    {"delivered": False, "reason": ..., ["timed_out": True]}. NEVER raises:
    every miss — no identity, ambiguous rows, missing endpoint, missing
    import, RPC refusal, timeout, unknown answer — is a not-delivered verdict
    the caller queues (R4); a timeout may have landed on both channels, and
    the caller's event says so: a repeated steer line is harmless, a lost one
    is not."""
    try:
        titles = sorted({i.get("skey") for i in _common.spawn_record_live(r, node_id)
                         if isinstance(i.get("pid"), int) and i["pid"] > 0
                         and isinstance(i.get("skey"), str) and i.get("skey")})
        if not titles:
            return {"delivered": False, "reason": "no live spawn identity"}
        if len(titles) > 1:
            return {"delivered": False,
                    "reason": f"{len(titles)} live child titles (ambiguous lane)"}
        wn = _wake_native()
        if wn is None:
            return {"delivered": False, "reason": "wake_native unavailable"}
        _home = _run_seat_home(r)
        ident, why = _steer_session_row(titles[0], _home)
        if ident is None:
            return {"delivered": False, "reason": why}
        sid, gen = ident
        res = wn.steer_push(sid, text, gen, _home,
                            timeout=STEER_PUSH_TIMEOUT_S)
        if res.get("delivered"):
            return {"delivered": True, "session_id": sid, "ack": res.get("status")}
        out = {"delivered": False, "reason": str(res.get("reason") or "not delivered")}
        if res.get("timed_out"):
            out["timed_out"] = True
            out["reason"] = "push timed out"
        return out
    except Exception as exc:
        return {"delivered": False, "reason": f"push error ({type(exc).__name__})"}

def _steer_child_caller_denial(args):
    """Error dict when the steer caller resolves to a workflow child session.

    H1 (est-pz7hm): a workflow child holds the `workflow` tool too. Steer text
    is presented to the target as a message from the run's OWNER, so a child
    must not create one for a sibling or itself. The caller identity is the
    same session-title join the depth gate and fences use (`_depth_session_join`
    on the door-injected `_session_id`, with the runner spawn pins as the
    second source for a CLI child); an ordinary session rides. Refusal precedes
    any node lookup, inbox write or steer event."""
    try:
        sid = args.get("_session_id") if isinstance(args, dict) else None
        if not (isinstance(sid, str) and sid):
            sid = _session_env("HERMES_SESSION_ID")
        run_dir, why = (_depth_session_join(sid) if isinstance(sid, str) and sid
                        else (None, "unknown"))
        child_of = None
        if run_dir is not None:
            child_of = run_dir.name
        elif isinstance(why, str) and why.startswith("record-gone:"):
            child_of = why.split(":", 1)[1]
        elif why == "unknown":
            if (os.environ.get("HERMES_WF_RUN_DIR")
                    and os.environ.get("HERMES_WF_STEER_NODE")):
                child_of = "env-pins"
        if child_of is not None:
            return {"ok": False,
                    "error": "refused: a workflow child session may not steer a run — "
                             "steer text is presented to the target as a message from the "
                             "run's owner, and only the run's owner session may send one "
                             f"(caller resolves to a workflow child of run {child_of})"}
    except Exception:
        return None
    return None


def _rework_after_cone(byid, tgt):
    """Ids strictly downstream of `tgt` over after-edges (the rework round's cone).

    Same walk as wf.py `_rework_cone`; here the door needs it read-only to ask
    which done nodes an open round will spawn again. Cycle-safe."""
    kids = {}
    for nid, nd in byid.items():
        for a in (nd or {}).get("after") or []:
            kids.setdefault(a, []).append(nid)
    seen, stack = set(), list(kids.get(tgt, []))
    while stack:
        x = stack.pop()
        if x in seen:
            continue
        seen.add(x)
        stack.extend(kids.get(x, []))
    return seen


def _rework_respawn_by(run_dir, byid, nid):
    """The open rework round that WILL spawn `nid` again -> {carrier, to, round, role} | None.

    est-pz7hm 09:47Z (seen live on a night run's reviewer node): a reviewer
    whose committed verdict (hold) opened its rework
    round reads `done` on disk while the loop still owes the re-review, and the
    round re-spawns the carrier, re-drives the target and re-runs the round
    chain (the carrier's own ancestors inside the target's cone). A steer line
    to any of those is kept for that next start, not refused as a done node.
    Read-only over the face bytes and the live graph; never raises (a fault
    reads as no open round -> the ordinary refusal)."""
    try:
        for fp in _common.open_rework_faces(run_dir, list(byid.values())):
            face = jload(fp, None)
            if not isinstance(face, dict) or face.get("phase") not in ("fixing", "reviewing"):
                continue
            carrier = fp.stem
            tgt = face.get("to")
            if carrier not in byid or not isinstance(tgt, str) or tgt not in byid:
                continue
            row = {"carrier": carrier, "to": tgt, "round": face.get("round")}
            if nid == carrier:
                return dict(row, role="carrier")
            if nid == tgt:
                return dict(row, role="target")
            inter = (_rework_after_cone(byid, tgt)
                     & _common._after_closure(byid[carrier], byid)) - {tgt, carrier}
            if nid in inter:
                return dict(row, role="chain")
    except Exception:
        return None
    return None


def act_steer(args):
    # est-cl7t: steering admission for a lane kill. cmd=kill is NOT steering text —
    # it is the node-targeted kill (act_kill). Without this door an empty
    # steering line was queued silently and the lane ran to done.
    if args.get("cmd") not in (None, "", "kill"):
        return {"ok": False, "error": f"unknown steer cmd {args.get('cmd')!r}; only cmd=kill (lane kill) is admitted"}
    _child_denied = _steer_child_caller_denial(args)
    if _child_denied is not None:
        return _child_denied
    if args.get("cmd") == "kill":
        return act_kill(args)
    r, bad = _require_run(args)
    if bad:
        return bad
    graph = jload(r / "graph.json")
    byid = {n["id"]: n for n in graph["nodes"]}
    node = byid.get(args.get("node"))
    st = run_state(r)
    run_status = st["status"]
    if not node:
        # bd_2026-11-13-oaro (overwatch O-9): the STEER handle rides the spawn
        # record exactly like the kill door — an amendment may remove the
        # node's graph entry while its child is still live, and appending to
        # the run's inbox is a spawn-keyed act, not a graph act. A live child
        # accepts the line; the delivery note below is honest that no next
        # spawn is scheduled for an amended-away node (bake-at-spawn is the one
        # guaranteed channel).
        if not _common.spawn_record_live(r, str(args.get("node") or "")):
            return {"error": "no such node"}
        node = {"id": args.get("node"), "type": "agent"}
        node_status = "running"
    else:
        node_status = (st.get("nodes", {}).get(node["id"]) or {}).get("status")
    if kind(node).spawns is not True:
        return {"ok": False, "error": "gate nodes do not accept steering; use release for a held gate"}
    live_failure = _common.failed_run_still_working(r, st)
    if _common.run_is_terminal(run_status) and not live_failure:
        # Feedback #68: a terminal run (including a RunBudget partial; the ledger
        # and harvest are its report) has NO runner that will spawn that node —
        # reporting ok here made steering text vanish silently. An interrupted run
        # is NOT refused: wait/release/amend resume its runner, which then consumes
        # the inbox (the delivery line below says so). Refuse honestly and name the
        # correct verb.
        return {"ok": False,
                "error": f"run is {run_status} — steering not queued: no live runner will spawn that node, "
                         "so the text would never be delivered; amend is the correct verb (or re-run)"}
    rework_respawn = None
    if node_status in ("done", "partial", "failed", "skipped"):   # #4: a harvested partial never re-spawns either
        # est-pz7hm 09:47Z: a done node an OPEN rework round will spawn again (the
        # carrier whose verdict opened it, the target, the round chain) keeps the
        # line for that next start — it is not a node that never spawns again.
        if node_status == "done":
            rework_respawn = _rework_respawn_by(r, byid, node["id"])
        if rework_respawn is None:
            return {"ok": False,
                    "error": f"node is {node_status} — steering not queued: a {node_status} node never spawns again, "
                             "so the text would never be delivered; amend is the correct verb to make it eligible again"}
    steer_line_id = uuid.uuid4().hex
    managed = None
    managed_pending = None
    if node_status == "running":
        _mt = _common.live_managed_spawn_targets(r, node["id"])
        if len(_mt) == 1:
            managed = _mt[0]
        elif len(_mt) > 1:
            managed_pending = f"{len(_mt)} live managed children (ambiguous lane)"
    _line_row = {"node": node["id"], "text": args.get("text", ""),
                 "at": _common.now_iso(), "steer_line_id": steer_line_id}
    if managed is not None:
        # Addressed to EXACTLY this spawn: run, node, index, launch attempt and
        # the launched spawn title (its skey nonce makes the identity unique
        # per spawn; a fresh-skey retry reuses attempt 0 with a new title).
        _line_row.update({"run_id": r.name, "index": managed["index"],
                          "attempt": managed["attempt"],
                          "spawn_title": managed.get("title") or managed.get("skey")})
    inbox_blob = _common.inbox_line(_line_row)
    if inbox_blob is None:
        return {"ok": False, "error": "steering record is too large; split the text",
                "max_record_bytes": _common.RUN_LINE_CAP_B}
    # #19 (est-19k9w): optional CAS — steering text must not be queued against a
    # graph revision the caller never saw (the node set / defs may have moved).
    # est-sy342.6 R1: the gate runs BEFORE any delivery — a stale-head refusal
    # writes nothing and pushes nothing, exactly as the single lock block did.
    with _graph_lock(r):
        _stale = _revision_cas(r, args)
    if _stale:
        return _stale
    # est-sy342.6 R2/R4: the push rides a verified live child only, OUTSIDE the
    # graph lock, bounded; every miss falls back to the queue below, never a
    # raise. A delivered line is NOT also written to the inbox (R3: one
    # mechanism per line — it would otherwise bake into a later spawn as well).
    # est-pz7hm: a verified live MANAGED child has no gateway steer seam (core
    # refuses session.steer with unsupported_control); its line is addressed in
    # the inbox and the child's own transform_tool_result hook hands it over at
    # the next tool boundary.
    pushed = None
    if node_status == "running":
        if managed is not None:
            pushed = None
        elif managed_pending is not None:
            pushed = {"delivered": False, "reason": managed_pending}
        else:
            _effect_arm()
            pushed = _steer_push(r, node["id"], args.get("text", ""))
            if pushed.get("delivered"):
                _effect_mark()
                # R5 round 2: the event records the gateway's own answer (ack); the
                # wording claims only what the ack grounds — the gateway accepted
                # the text for the live session's running turn, and it joins that
                # turn at the next tool-result boundary. The plugin never sees the
                # text being read.
                _common.append_event(r, "steer.delivered", node=node["id"],
                                     chars=len(args.get("text", "") or ""),
                                     session_id=pushed.get("session_id"),
                                     ack=pushed.get("ack"))
                return {"ok": True,
                        "delivery": f"accepted by the gateway for the live session of "
                                    f"{node['id']} (session.steer, bounded "
                                    f"{STEER_PUSH_TIMEOUT_S:.0f} s); the text joins that "
                                    f"turn at its next tool-result boundary"}
    with _graph_lock(r):
        _stale = _revision_cas(r, args)
        if _stale:
            if pushed is not None:
                # est-sy342.81 item 1: an amend moved the head while the push
                # was in flight. The CAS law still refuses the write — nothing
                # lands — but the bare refusal hid the one inference the caller
                # needs: a timed-out push may already have reached the live
                # child, and the line was NOT queued. Say exactly what the
                # caller may (and may not) conclude.
                _stale["note"] = (
                    "a steer push was tried before this refusal and the line "
                    "was NOT queued; "
                    + ("the timed-out push may have reached the live child"
                       if pushed.get("timed_out")
                       else "the push did not deliver"))
                # est-sy342.98 F2: the queued reply and the steer.queued event
                # carry a tried push's bounded code as a field; the mid-push-
                # amend refusal said it in prose only — ride the field too.
                _stale["push_reason"] = pushed.get("reason")
            return _stale
        _queued_revision = (_graph_revision(r)
                            if args.get("graph_revision") is not None else None)
        _effect_arm()
        _common.record_io.append(r / "inbox.jsonl", inbox_blob)
        _effect_mark()
    # #17: the door logs the queue; R5: when a push was TRIED and did not
    # deliver, the event says why (R4: a timed-out push may have landed on both
    # channels — the row says so; a repeated steer line is harmless, a lost one
    # is not).
    _ev = {"node": node["id"], "chars": len(args.get("text", "") or ""),
           "steer_line_id": steer_line_id}
    if managed is not None:
        _ev.update({"delivery": "tool-boundary", "index": managed["index"],
                   "attempt": managed["attempt"]})
    if _queued_revision is not None:
        # The CAS token was rechecked under the same lock as the inbox append:
        # retain the exact graph head the queued event was accepted against.
        _ev["graph_revision"] = _queued_revision
    if pushed is not None:
        _ev["push_reason"] = pushed.get("reason")
        if pushed.get("timed_out"):
            _ev["push_timed_out"] = True
    _common.append_event(r, "steer.queued", **_ev)
    if managed is not None:
        # est-pz7hm: the line is addressed to this exact live managed spawn;
        # the child's tool-result hook hands it over at its next boundary.
        # Delivery is only recorded when the hook actually hands it over; a
        # node that ends first is reported steer.not_delivered (runner sweep).
        return {"ok": True,
                "delivery": f"queued for the next tool boundary of {node['id']} "
                            f"(live managed child, attempt {managed['attempt']}, "
                            f"line_id {steer_line_id}); the child's tool-result hook "
                            f"hands it over once at that boundary under this spawn's "
                            f"steer marker, and if the child ends first it is reported "
                            f"not delivered (steer.not_delivered); status reports it "
                            f"delivered, not followed, until the child names line_id "
                            f"{steer_line_id} in its notes or answer; addressed to "
                            f"this exact run/node/index/attempt"}
    if node_status == "running" and managed_pending is not None:
        # est-ouq67: the line fits more than one live managed child (ambiguous
        # lane). It is addressed to none of them, so no tool-boundary handoff
        # is possible; managed children do not pull the run inbox. It waits in
        # the inbox for the next spawn's bake — say exactly that.
        delivery = (f"queued, not delivered to any child: {managed_pending}; this line is "
                    f"addressed to none of them. Managed children receive only addressed "
                    f"lines at their tool boundary, so it waits in the run inbox and is "
                    f"baked into the next spawn of {node['id']}, if any")
    elif node_status == "running":
        # A verified live child pulls at its NEXT inbox call; lines it never
        # pulled are still baked into the node's next spawn. Both facts, no hedging.
        delivery = (f"queued; the running child will pull it at its next inbox call "
                    f"— no delivery guarantee; anything it does not pull is baked "
                    f"into the next spawn of {node['id']} — waiting for the next start if the "
                    f"live child never pulls it")
        if pushed is not None and pushed.get("reason"):
            # est-sy342.81 item 3: the event already records why a TRIED push
            # did not deliver; the reply must carry it too, so the caller sees
            # why the live path was not taken without opening events.jsonl.
            # B1 (verdict 7540452481): a TIMED-OUT push may also have landed
            # (steer_push's contract, the R4 comment above, and this PR's
            # item-1 note) — the reply must not claim the line vanished.
            delivery += (" — push timed out — it may have reached the live child "
                         "(a repeated line is harmless); push_reason: "
                         if pushed.get("timed_out")
                         else " — push tried, not delivered; push_reason: ") + pushed["reason"]
        if node["id"] not in byid:
            # bd_2026-11-13-oaro (O-9): an amended-away node has no scheduled
            # next spawn — the live child's pull is the only channel, and the
            # caller must hear that, not the generic promise.
            delivery += (f" — note: {node['id']}'s graph entry was amended away; no next "
                         f"spawn is scheduled, so the live child's inbox pull is the only "
                         f"delivery channel for this line")
    elif rework_respawn is not None:
        # est-pz7hm 09:47Z: a done node with no live child to push to — the line
        # is kept for the next spawn that an open rework round will make. Name
        # the round so the caller can see why a done node is accepted.
        delivery = (f"queued for the next start of {node['id']}: the open rework round "
                    f"{rework_respawn.get('round')} of {rework_respawn['carrier']} "
                    f"(target {rework_respawn['to']}, this node is its {rework_respawn['role']}) "
                    f"spawns it again; the line is baked into that spawn")
    elif run_status == "held":
        delivery = f"queued; baked into the next spawn of {node['id']} when the held gate releases"
    elif runner_alive(r):
        delivery = (f"queued; baked into the next spawn of {node['id']} — a running "
                    f"child's prompt is never rewritten")
    else:
        delivery = (f"queued; baked into the next spawn of {node['id']} when the runner "
                    f"resumes — call wait to resume it")
    return {"ok": True, "delivery": delivery}

def _steer_lines(path, cursor, hwm, with_ids=False):
    """Pull baked steering past the cursor, capped at the spawn HWM.

    Advance the cursor atomically before reporting delivery. The legacy two-value
    return is unchanged; `with_ids` adds bounded source IDs only when every
    consumed row is uniquely identifiable. Missing or oversized provenance is
    unknown, never inferred from bake order.
    """
    try:
        seen = int(Path(cursor).read_text().strip() or "0")
    except (OSError, ValueError):
        seen = 0
    try:
        lines = [l for l in Path(path).read_text(encoding="utf-8").splitlines() if l.strip()]
    except OSError:
        return ([], 0, None) if with_ids else ([], 0)
    recs = []
    for l in lines:
        try:
            r = json.loads(l)
        except Exception:
            continue
        recs.append(r)
    todo = [r for r in recs[seen:] if int(r.get("i", -1)) < hwm]
    if not todo:
        return ([], 0, None) if with_ids else ([], 0)
    out = [r.get("text", "") for r in todo]
    source_ids = None
    if len(todo) <= _common.STEER_RECEIPTS_MAX:
        candidates = [r.get("steer_line_id") if isinstance(r, dict) else None for r in todo]
        if (all(isinstance(value, str) and len(value) == 32
                and all(c in "0123456789abcdef" for c in value) for value in candidates)
                and len(set(candidates)) == len(candidates)):
            source_ids = tuple(candidates)
    new_seen = seen + len(todo)
    _common.record_io.write(cursor, str(new_seen))
    return (out, len(todo), source_ids) if with_ids else (out, len(todo))

def _frozen_committed(r, old, new_nodes):
    """fb 034849a23af94418: ids whose committed bake an amend keeps verbatim — ONLY nodes
    that will replay-skip. All of: (a) a committed def with that id; (b) the def minus
    budgets and route keys is unchanged; (c) the route is untouched (all of model/tier/
    provider equal, or the author wrote the committed tier key with no/same provider);
    (d) the committed record is valid at the OLD efp; (e) every `after` ancestor is
    frozen too (fixpoint). Edited, re-running and pending nodes route on the current seat."""
    ob = {n["id"]: n for n in old.get("nodes", []) if isinstance(n, dict) and n.get("id")}
    drop = set(_common._BUDGET_KEYS) | set(_ROUTE_KEYS) | set(_common._POLICY_KEYS)
    rest = lambda d: {k: v for k, v in d.items() if k not in drop}
    frozen = set()
    for n in new_nodes:
        c = ob.get(n.get("id"))
        if not c or rest(n) != rest(c):
            continue
        same = all(n.get(k) == c.get(k) for k in _ROUTE_MATCH_KEYS) or (
            bool(c.get("tier")) and n.get("model") == c["tier"]
            and n.get("provider") in (None, c.get("provider"))) or (
            # #291 F2: the author literal 'X/Y' replays as its committed bake {X, Y}
            # (est-2ek.1.46) whether or not the seat still routes X.
            not n.get("provider") and not c.get("tier") and bool(c.get("provider"))
            and n.get("model") == f"{c['provider']}/{c.get('model')}")
        if same and _common.node_rec(r, c, ob)[0] in ("done", "partial", "skipped"):
            frozen.add(n["id"])
    moved = True
    while moved:
        moved = False
        for n in new_nodes:
            if n.get("id") in frozen and any(a not in frozen for a in n.get("after", []) or []):
                frozen.discard(n["id"])
                moved = True
    return ob, frozen

def _graph_unified_diff(old, new, max_lines=400):
    """est-2del: the diff text inside the confirm surface — unified diff of the
    pretty-printed graphs (stable key order). Capped; cap is named."""
    def pretty(g):
        return json.dumps(g, indent=2, sort_keys=True, default=str).splitlines()
    d = list(difflib.unified_diff(pretty(old), pretty(new),
                                  fromfile="graph.json", tofile="proposed", n=3, lineterm=""))
    cap = len(d) > max_lines
    return {"lines": d[:max_lines], "truncated": cap,
            "changed_lines": sum(1 for ln in d if ln[:1] in "+-" and ln[:3] not in ("+++", "---"))}


# est-sy342.50: the bounded reload watch on the applied-amend reply. The pump
# consumes restart.request at its scheduler pass head (wf.py consume_markers):
# at most one poll slice (_POLL_S 0.25 s) plus pass-head work after the marker
# lands — the six measured consumes all landed ≤1 s after their graph.amended.
# One tick plus margin is the bound the door waits for the runner's OWN
# graph.reloaded line before it is allowed to answer "not observed"; the
# honest copy stays exactly for the case where the bound really passes.
# WORKFLOW_AMEND_RELOAD_WAIT_S retimes the bound (tests pause the fake runner
# past it; 0 answers immediately, the pre-fix shape).
AMEND_RELOAD_WAIT_S = 1.5
AMEND_RELOAD_POLL_S = 0.05


def _amend_reload_wait_s():
    raw = str(os.environ.get("WORKFLOW_AMEND_RELOAD_WAIT_S") or "").strip()
    if not raw:
        return AMEND_RELOAD_WAIT_S
    try:
        v = float(raw)
    except ValueError:
        return AMEND_RELOAD_WAIT_S
    # est-sy342.50 (review): the bound is a DEADLINE — 'inf' parsed clean and
    # made it unreachable, so the watch could wait forever for an event that
    # may never come. A non-finite value is parser-rejected to the shipped
    # default, the same fail direction as garbage (nan already fails >=).
    return v if (v >= 0.0 and math.isfinite(v)) else AMEND_RELOAD_WAIT_S


def _await_graph_reloaded(r, token, sha, wait_s=None, poll_s=AMEND_RELOAD_POLL_S):
    """est-sy342.50 (review round 3, operator ruling 12-07): watch for the
    reload THIS amend caused, bound by IDENTITY. `token` is the string THIS
    amend wrote into restart.request — the new graph revision
    "<amends_seq>:<sha16>", unique per applied amend because the amend
    sequence moves even when the bytes come back (A->B->A->B re-presents
    identical bytes); `sha` is the sha16 half. The runner echoes the marker's
    own content into graph.reloaded as `amend` and stamps the sha256[:16] of
    the bytes its load actually read as `sha`: only a row naming BOTH proves
    the reload consumed THIS request and read THESE bytes. Content identifies
    bytes, not an amend, so the delayed event of an older amend is rejected
    by the identity — and because a row naming this request cannot predate
    it, no byte offset or EOF sample is needed: the journal is scanned from
    byte zero, and one that did not exist when the amend began (its first
    rows are this apply's own) never disables the watch. Undecodable rows are
    SKIPPED, never repaired and credited: strict per-row decode — a U+FFFD
    inside a row is corrupt data, not observation material (a repaired `ts`
    once rode the reply). Returns the event dict when it appears inside the
    bound, else None: the watch can only ever ADD an observation, never
    invent one; an unreadable journal is retried to the bound and answers
    the honest not-observed, same fail direction as the ping matrix."""
    if wait_s is None:
        wait_s = _amend_reload_wait_s()
    deadline = time.monotonic() + wait_s
    while True:
        try:
            # Binary read, per-row STRICT decode: UnicodeDecodeError is a
            # ValueError subclass, so the one handler skips both junk bytes
            # and corrupt text. Review round 2 caught UnicodeDecodeError
            # escaping the stream read and killing the applied-amend reply
            # AFTER graph.json and restart.request were committed (the row
            # must SKIP, not throw); round 3 caught a replacement-decoded
            # row being CREDITED with a U+FFFD timestamp (the row must skip,
            # not be repaired). Observation is advisory: a corrupt journal
            # costs the observation, never the durable reply.
            with open(Path(r) / "events.jsonl", "rb") as f:
                for raw in f:
                    try:
                        ev = json.loads(raw.decode("utf-8"))
                    except ValueError:
                        continue
                    if (isinstance(ev, dict) and ev.get("event") == "graph.reloaded"
                            and token is not None and ev.get("amend") == token
                            and sha is not None and ev.get("sha") == sha):
                        return ev
        except OSError:
            pass   # unreadable journal this pass: retry until the bound
        if time.monotonic() >= deadline:
            return None
        time.sleep(poll_s)


def _amend_touched(preview):
    """est-sy342.51: the node set whose rows the compact amend preview carries.
    Added or changed only — the rows an amendment actually moves; unchanged
    siblings' routes were already reported when they launched (the ~60 KB
    three-node-append field). Total order: sorted ids."""
    return sorted(set(preview.get("added") or []) | set(preview.get("changed") or []))


def _amend_echo_tables(models, routes, preview, full):
    """est-sy342.51: the per-node tables an amend/diff reply echoes. detail=full
    returns today's payload (every node); the default echoes the touched nodes
    only, so the reply scales with the amendment, not the graph."""
    if full:
        return models, routes
    keep = set(_amend_touched(preview))
    return ({k: v for k, v in (models or {}).items() if k in keep},
            {k: v for k, v in (routes or {}).items() if k in keep})


def apply_node_patch(old_graph, patch_obj):
    """est-2del: per-node patch for amend — change a couple of fields without
    resubmitting the whole (multi-KB) graph. Pure + fail-closed:

      - patch_obj is {"nodes": {id: {field: value}}, "name": str}? — `nodes` is
        the ONLY structural key; anything else is refused, so a typo'd patch
        can never silently drop authoring (adding NEW nodes stays full-graph
        work: patch edits, it does not author).
      - a node's patch is a SHALLOW field merge; a field value of null deletes
        the field; patching `id` or patching an unknown node id is refused by
        name (no silent no-op, no re-keying).
      - "name", when present, replaces the graph name.
    Returns a NEW graph (deep-copied nodes, original order); never mutates.
    Raises ValueError with a named reason — the door turns it into a typed
    refusal before anything is written."""
    import copy as _copy
    if not isinstance(patch_obj, dict):
        raise ValueError("patch must be an object")
    unknown = sorted(set(patch_obj) - {"nodes", "name"})
    if unknown:
        raise ValueError(f"patch keys {unknown} not allowed (only 'nodes' and 'name')")
    nodes = patch_obj.get("nodes")
    if nodes is None and "name" not in patch_obj:
        raise ValueError("patch is empty: needs nodes and/or name")
    if nodes is not None:
        if not isinstance(nodes, dict) or not nodes:
            raise ValueError("patch.nodes must be a non-empty object of node id -> field updates")
    if not isinstance(old_graph, dict) or not isinstance(old_graph.get("nodes"), list):
        raise ValueError("committed graph has no nodes to patch")
    byid = {}
    for n in old_graph["nodes"]:
        if isinstance(n, dict) and isinstance(n.get("id"), str):
            byid[n["id"]] = n
    new_nodes = []
    seen = set()
    for n in old_graph["nodes"]:
        nid = n.get("id") if isinstance(n, dict) else None
        if isinstance(nid, str) and nodes and nid in nodes:
            upd = nodes[nid]
            seen.add(nid)
            if not isinstance(upd, dict) or not upd:
                raise ValueError(f"patch.nodes.{nid} must be a non-empty object of field updates")
            if "id" in upd:
                raise ValueError(f"patch.nodes.{nid} cannot change the node id")
            m = _copy.deepcopy(n)
            for k, v in upd.items():
                if v is None:
                    m.pop(k, None)
                else:
                    m[k] = _copy.deepcopy(v)
            new_nodes.append(m)
        else:
            new_nodes.append(_copy.deepcopy(n))
    if nodes:
        missing = sorted(set(nodes) - seen)
        if missing:
            raise ValueError(f"patch names unknown node ids {missing} (patch edits existing nodes only; adding nodes needs the full graph)")
    out = _copy.deepcopy(old_graph)
    out["nodes"] = new_nodes
    if "name" in patch_obj:
        if not isinstance(patch_obj["name"], str) or not patch_obj["name"]:
            raise ValueError("patch.name must be a non-empty string")
        out["name"] = patch_obj["name"]
    return out


def act_diff(args):
    """est-2del action=diff: the confirm surface for an amend — same door, same
    gates, dry_run FORCED true. Accepts patch or graph; returns the preview
    (added/removed/changed/changed_fields/will_rerun; the unified graph_diff
    rides detail='full', est-sy342.51); touches nothing."""
    return act_amend(dict(args or {}, dry_run=True))


_STOP_CONSUMED = "stop.request.consumed"


def _stop_committed(r):
    """True when a run.stopped verdict already sits on the record (w2-27): the
    ask a `stop.request` beside it carries has been HONORED, so the marker is
    residue. This is the one signal that separates residue from a stop still
    pending consumption (act_stop only writes the marker on a non-terminal run,
    so a marker with no committed verdict is live work that must keep winning)."""
    try:
        return any(row.get("event") == "run.stopped" for row in _common.iter_event_rows(r))
    except OSError:
        return False


@_credential_launch_scope
def act_amend(args):
    r, bad = _require_run(args)
    if bad:
        return bad
    # w2-29 (D44): reconcile the two-file commit BEFORE any read of the graph.
    # The ledger row lands first, so a crash between it and the graph replace
    # leaves a row naming a graph that never landed; completing it here means
    # the patch base, the preview and the CAS head all read the ONE graph the
    # ledger names. Never a dry_run write: this completes an EARLIER commit.
    _repaired = _amend_commit_repair(r)
    _patch = args.get("patch")
    if _patch is not None and (args.get("graph") or args.get("graph_path")):
        return {"error": "patch and graph/graph_path are exclusive — patch edits the "
                         "committed graph in place; send one or the other"}
    new, bad = _input_graph(args)
    if bad:
        return bad
    if _patch is not None:
        try:
            new = apply_node_patch(jload(r / "graph.json") or {}, _patch)
        except ValueError as e:
            return {"error": f"patch: {e}"}
    if new is None:
        return {"error": "amend needs full replacement graph, graph_path, or patch"}
    if new.get("params") is not None:
        # est-7m6wv P-02 (horde): params seams are LAUNCH-TIME — this run's binding
        # stamp already fixed them, and re-shelving seams into a committed graph
        # would leave graph.json's "concrete graph" claim and meta.binding lying
        # to each other. Materialize (launch reproduces it deterministically from
        # row bytes + binding) and amend the concrete graph.
        return {"error": "amend takes the CONCRETE graph: a params seam is a launch-time "
                         "contract and this run's binding stamp fixed it at launch — "
                         "send the materialized graph (or launch a new run)",
                "field": "params", "error_type": "params_contract"}
    # #19 (est-19k9w): opt-in compare-and-set on the graph revision, checked
    # EARLY so a stale caller is refused before the expensive gates and before
    # anything is written (a dry_run reports staleness too). Tokenless = today's
    # last-writer-wins, unchanged. The write site re-checks under the same lock.
    with _graph_lock(r):
        _stale = _revision_cas(r, args)
    if _stale:
        return _stale
    old = jload(r / "graph.json") or {}
    new = dict(new, name=new.get("name", old.get("name", "workflow")))
    # est-2ek.1.166 (door run/amend, as the suite docstring claims): the SAME
    # arm-time handshake act_run enforces, mirrored here — an amend is a graph
    # submit, and without this a run armed clean could smuggle a future
    # requires_plugin in via amend, trading a typed refusal for the 03:00 boot
    # death the handshake exists to prevent. Refusal lands BEFORE graph.json /
    # amends.jsonl are touched, naming both versions. Absent key = no check.
    if new.get("requires_plugin") is not None:
        _vh = _common.version_handshake_error(new.get("requires_plugin"),
                                              _common.plugin_version())
        if _vh:
            return _refusal([{"node": None, "field": "requires_plugin", "msg": _vh}],
                            error=_vh)
    # #42 fail-closed at the amend door too (same law as act_run): a malformed
    # owner settings.max_concurrency REFUSES the amend. The knob family is
    # LAUNCH-FROZEN (grammar: `amend` never re-bakes), so nothing downstream
    # re-reads the clamp channel - this is pure admission hygiene, the same
    # refusal the run door makes, landing before graph.json is touched.
    _cap_err = _concurrency_bake(new)[1]
    if _cap_err:
        return _cap_err
    # The run's committed defs, read once: route-intent admission recognises a
    # resubmitted graph.json by them, and the frozen replay-skip set is derived
    # from the same read inside the binder.
    _old_byid = {n["id"]: n for n in (old.get("nodes") or [])
                 if isinstance(n, dict) and n.get("id")}
    _state = {}

    def _bind(g, ctx):
        # amend's middleware inside _admission (w2-09): includes are expanded and
        # the graph is validated + defaults-filled before these submit-state gates.
        # An amend of an include-expanded run passes the EXPANDED graph (no
        # `include` key — strip-on-expand), so this is the identity no-op; a
        # replacement graph that DOES carry includes is a fresh author form and
        # expands before validation exactly like run. On-disk graph.json stays the
        # expanded truth either way.
        if ctx["includes"]:
            # amend never re-binds run_context, so an author-form include graph under
            # amend is ALWAYS unbound — same fail-closed law as run, scoped to the
            # included subtree.
            bad = _unbound_include_refs(g, ctx["includes"])
            if bad:
                return None, bad
        bad = _unbound_gate_argv_refs(g)    # est-2ek.1.792: same door law as run
        if bad:
            return None, bad
        # est-qohvi: {run.KEY} refs were bound at LAUNCH and amend never re-bound them —
        # wake-31 lived this: a banked-verdict re-drive of RAW binder output committed
        # literal {run.ITEM} into a bound run's live graph at 07:41:10 (hydrate gate
        # had honestly passed at launch; every prompt after rendered the token and BEAD
        # LAW fell to its file-one-first fallback). Door law now: submitted node text
        # carrying a {run.KEY} ref after defaults baking is RE-BOUND from the run's
        # persisted launch binding — the launch order mirrored (bake, then bind), so an
        # unchanged node re-binds to byte-identical text and replay-skip keeps its
        # verdict. With no persisted binding to re-bind from (pre-fix launch, or a
        # seed-form launch) the amend REFUSES fail-closed naming the surviving tokens:
        # the token could only seat as a literal, and that is the defect, not a feature.
        # The plain-lenient law stands untouched: a run whose COMMITTED graph already
        # carries the tokens launched unbound — literals riding in are the author's
        # graph, not a recovery un-binding a bound run.
        _qohvi_refs = _common.run_context_contract({"nodes": g["nodes"]})["refs"]
        if _qohvi_refs:
            _rmeta = jload(r / "run.json", {}) or {}
            _rc_map = _rmeta.get("run_context_binding")
            if isinstance(_rc_map, dict) and _rc_map:
                try:
                    g = _bind_run_context(
                        g, _rc_map,
                        library_sourced=isinstance(_rmeta.get("graph_source"), dict)
                        or isinstance(_rmeta.get("binding"), dict))
                except ValueError as e:
                    return None, {"error": f"amend: run_context re-bind refused — {e}",
                                  "field": "graph", "error_type": "amend_run_context_rebind",
                                  "hint": "edit the BOUND live graph.json (diff onto it) — never re-submit raw binder output"}
            elif not _common.run_context_contract({"nodes": (old.get("nodes") or [])})["refs"]:
                return None, {"error": "amend: submitted node text carries unbound "
                                       + ", ".join("{{run.{}}}".format(k) for k in sorted(_qohvi_refs))
                                       + " and this run has no persisted run_context binding to re-bind from — "
                                         "refused before any write",
                              "field": "graph", "error_type": "amend_run_context_unbound",
                              "surviving_run_refs": sorted(_qohvi_refs),
                              "hint": "diff your changes onto the bound live graph.json (GET run_id and edit "
                                      "node fields) instead of re-submitting re-rendered binder output; "
                                      "runs launched before this fix carry no run_context_binding"}
        # fb 034849a23af94418: freeze (against the OLD graph, BEFORE resolution) only the
        # nodes that will replay-skip; everything else re-resolves on the current seat.
        _state["frozen"] = _frozen_committed(r, old, g["nodes"])[1]
        ctx["keep"] = _state["frozen"]
        return g, None

    # ONE admission pipeline (w2-09) — the same stages validate and run use, with
    # amend's own replay-skip set handed to route resolution through the binder.
    new, _ctx, bad = _admission(new, args, launch=True, run_dir=r, committed=_old_byid,
                                bind=_bind)
    if bad:
        return bad
    _include_notes, _includes = _ctx["include_notes"], _ctx["includes"]
    _frozen = _state["frozen"]
    _models, _routes = _ctx["models"], _ctx["routes"]
    assert _models is not None and _routes is not None
    # FEEDBACK #152be7f7: the same warn-and-surface ping at the amend submit (annotates
    # `_routes` in place; never blocks — the amend applies regardless of ping outcome).
    _liveness_notes = _route_liveness_ping(_routes)
    # #24/#25: the same fail-closed gates at the amend submit. Frozen (replay-skip)
    # nodes keep their committed defs and are never re-gated — they already ran.
    _q = _quota_refusal(new, _routes, skip=_frozen)
    if _q:
        return _refusal([{"node": None, "field": "model", "msg": _q}], error=_q)
    _r = _route_enforcement(new, _routes, skip=_frozen, models=_models)
    if _r:
        return {"error": _r, "routes": _routes}
    # Q3 preview — the same replay-skip law the runner applies (wfcommon.efp +
    # node_rec), computed on the RESOLVED defs (what lands in graph.json), read-only.
    # dry_run returns here WITHOUT touching graph.json, amends.jsonl, or the runner.
    preview = amend_preview(r, new["nodes"], new.get("defaults"))
    # est-orcj9.604 FU-4 (est-sy342.166): the implicit-fan-race advisory rides
    # the amend submit exactly as it rides validate and run — an amendment that
    # ADDS a no-policy racing fan names the dropped tail on the dry_run preview
    # AND on the applied echo (key `amend_warnings`, set only when non-empty —
    # the #475 no-empty-key law every other warnings site keeps).
    _race_rows = _fan_race_advisories(new)
    # est-sy342.38 (PR #809 followup): the reset class is CERTAINED by the
    # runner state the preview observed — no "may", no silent survival.
    # will_reset_running names only real resets (moved def / dead spawn record
    # / child outside the current runner / ANY live record on a dead runner —
    # recovery boots a fresh runner, its first pass re-drives each node and the
    # respawn seam reaps prior-generation survivors with proof).
    # will_keep_running names the opposite class and is honest about why: the
    # live runner's OWN verifiable children under unchanged defs survive the
    # hot reload (the continuous scheduler's `_live_ids` anti-relaunch law).
    # The door promises survival ONLY under the live runner (a pure append a
    # live runner consumes kills nothing); it never promises a live worker
    # survives an apply whose recovery will reset it.
    _rz = preview.get("will_reset_running") or []
    _rk = preview.get("will_keep_running") or []
    _rz_note = ""
    if _rz or _rk:
        _parts = []
        if _rz:
            _why = ("the runner is not live — a fresh-runner recovery re-runs each from zero and "
                    "reaps in-flight prior-generation children; live workers do NOT survive this apply"
                    if not preview.get("runner_live") else
                    # est-sy342.49 (option 2): the live branch names what the engine
                    # REALLY does with a def-moved lane — the apply never stops the
                    # running child (the hot reload keeps live lanes; there is no
                    # kill-and-re-drive), the child runs to its own end or its wall,
                    # the wall grants NO extension once the def moved (wf.py
                    # _spawn_def_moved gate), and the node then re-runs from zero
                    # under the new definition (the efp replay-skip path).
                    "their defs moved, their spawn records are dead, or their children sit outside "
                    "the live runner — the apply stops no running child: a lane whose def moved "
                    "runs to its own end or its wall WITHOUT a wall extension, and the node then "
                    "re-runs from zero under the new definition")
            _parts.append(f"{len(_rz)} RUNNING node(s) WILL be reset: {', '.join(_rz)} ({_why})")
        if _rk:
            _parts.append(f"{len(_rk)} RUNNING lane(s) kept: {', '.join(_rk)} — the live runner's own "
                          "children under unchanged defs; the hot reload never re-launches them and "
                          "their commits land normally")
        _rz_note = " — " + "; ".join(_parts) + "."
    _full = str(args.get("detail") or "").lower() == "full"
    if args.get("dry_run"):
        # est-sy342.51: the default preview is compact — lists, changed_fields
        # (names+sizes), routes for touched nodes only; the unified graph_diff
        # (which quotes every baked defaults.context verbatim) rides
        # detail=full, which returns today's payload exactly.
        _echo_models, _echo_routes = _amend_echo_tables(_models, _routes, preview, _full)
        out = {"ok": True, "dry_run": True, "models": _echo_models, "routes": _echo_routes,
               **preview,
               "hint": "nothing written — re-run without dry_run to apply"
                       + _rz_note + _liveness_hint_suffix(_liveness_notes)}
        if _race_rows:
            out["amend_warnings"] = _race_rows
        if _full:
            out["graph_diff"] = _graph_unified_diff(old, new)
        if _repaired:
            out["graph_commit_repaired"] = _repaired
        return out
    # est-orcj9.141 (reworked per the #786 review): the author-error guard, scoped
    # to COLLATERAL. A def edit the amendment itself makes IS the expressed
    # intent — the documented amended-roster flow ("change a done node's def, it
    # re-runs") lands with no token, and rows on def-edited receipts carry the
    # classification `ack:"def-edit"` through the preview. Defaults re-bake churn
    # is not an author edit: a defaults-only amend has an empty ack radius and
    # lands (the efp law may still re-run receipts under churned def-bearing
    # keys — operations.md §Amend names that consequence; budgets/widths/policy
    # are efp-inert). What still refuses — before amends.jsonl / graph.json /
    # restart.request, same ordering as the gates above — is a committed
    # done/partial receipt the amendment does NOT edit but destroys anyway
    # (ancestor drift, re-pointing): ack it with accept_invalidate:true (whole
    # set) or a node-id list naming every collateral id; dry_run above is the
    # preview surface the refusal points at. Records already stale under the
    # on-disk head (an earlier acked amend's aftermath) never re-gate.
    _inv = preview.get("invalidate_committed") or []
    _ack = args.get("accept_invalidate")
    _named = {str(x) for x in _ack} if isinstance(_ack, list) else set()
    for e in _inv:
        if e.get("ack") is None and (_ack is True or e["node"] in _named):
            e["ack"] = "accept_invalidate"
    _un = [e for e in _inv if e.get("ack") is None]
    if _un:
        _rows = lambda xs: ", ".join(f"{e['node']} ({e['status']})" for e in xs)
        _msg = ("amend refused before any write: it would invalidate committed "
                + _rows(_un) + " — receipts your amendment does not edit.")
        if _named:
            _msg += " Your accept_invalidate list did not name: " + _rows(_un) + "."
        return {"error": _msg,
                "error_type": "amend_invalidate_needs_ack",
                "invalidate_committed": _inv,
                "hint": "preview the blast radius with dry_run:true (or action=diff); rows "
                        "marked def-edit are auto-acked by your own def edits. Ack the "
                        "collateral receipts by re-submitting with accept_invalidate:true or "
                        + json.dumps(sorted(e["node"] for e in _un))}
    preview["invalidate_committed"] = _inv   # the applied echo carries the ack classification
    # Exec nodes require human approval before any write (2.9.2): ask only for
    # hashes absent from THIS run's approvals.json (the delta), BEFORE taking the
    # graph lock so a person is never waited on under it. A denial leaves
    # graph.json byte-identical; rows are written inside the lock before graph.json.
    _exec_bad, _exec_rows = _gate_exec_approvals(
        new, existing_rows=_common.approvals_read(r))
    if _exec_bad:
        return _exec_bad
    # #19 (est-19k9w): the write site holds the per-run door lock across the
    # whole read-modify-write (the 09-27 alternating-writers shape: two amends
    # each read the old graph, the later replace silently loses the earlier).
    # The CAS token is RE-CHECKED here — between the early refuse and this lock
    # another writer may have moved the head (check+write under one lock is the
    # atomic unit; the early check is only the cheap pre-empt). A refusal lands
    # BEFORE amends.jsonl / graph.json / restart.request / gate files are touched.
    with _graph_lock(r):
        _stale = _revision_cas(r, args)
        if _stale:
            return _stale
        _base_rev = _graph_revision(r)
        # est-sy342.50 (review round 3): no file-order boundary is sampled
        # any more. The credit below is the amend's OWN identity — the new
        # graph revision, carried in the restart.request this apply writes
        # and echoed by the runner — and an event naming that identity
        # cannot predate the amend that minted it. A journal that does not
        # exist yet (a detached run's first amend: the door creates it with
        # its own graph.amended row) therefore costs nothing: the watch
        # reads from byte zero and only rows naming THIS request can credit.
        _effect_arm()
        if _exec_rows:
            _common.approvals_write(r, _exec_rows)   # rows before graph.json (crash-safe)
        # est-043wk: a delta-v1 row stores what changed instead of two whole
        # graphs; the first row of a log (or an unresolved tail) keeps the
        # legacy whole-graph form as the timeline's forward anchor.
        _anchor = _common.amend_ledger_anchor(r)
        _append_amend_row(r, {
            "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            **_common.amend_row_body(jload(r / "graph.json"), new, anchor=_anchor),
            # #19: the row names the head it was written against and
            # whether the caller pinned it (cas:true = refused-if-stale).
            "base_revision": _base_rev,
            "cas": args.get("graph_revision") is not None})
        _effect_mark()
        _common.record_io.write(r / "graph.json", _graph_json_bytes(new))
        _new_rev = _graph_revision(r)
        # est-sy342.50 (review round 3): the FULL new revision is the identity
        # the reload watch credits — the sha16 half names the bytes THIS amend
        # wrote, the seq half makes the identity per-amend (A->B->A->B returns
        # identical bytes under a newer sequence).
        _new_sha = _new_rev.split(":", 1)[1] if _new_rev else None
        _common.append_event(r, "graph.amended")
        # est-6wulk: reset to pending every node whose committed receipt is a
        # prune-skip and whose efp the new graph makes stale (the amend re-runs
        # it or an ancestor) — the receipt is removed BEFORE restart.request
        # exists, so the next runner tick re-evaluates it instead of trusting a
        # stale `skipped: all deps pruned` fact. The preview named the set.
        _revived = _common.revive_prune_skips(
            r, new["nodes"], {n["id"]: n for n in new["nodes"]})
        for _nid in _revived:
            _common.append_event(r, "node.revived", node=_nid,
                                 reason="prune-skip", rev=_new_rev)
        preview["revive_skipped"] = _revived
        # Keep door-owned metadata in the same critical section as the graph swap.
        meta = jload(r / "run.json", {}) or {}
        # knobs_frozen (law narrated once in the _knob_bake docstring): an amend
        # never re-bakes, so the response names the launch-baked values that stay
        # in effect whenever the run launched with baked knobs:
        _knobs_frozen = {k: meta[k] for k in KNOB_META_KEYS if k in meta} or None
        # An author-form amend of a composite run restamps run.json's include truth the
        # same way act_run writes it: the notes/provenance describing THIS graph, not
        # the previous one. SET-OR-REMOVE: fresh author-form provenance replaces the
        # notes even when the new graph produces NONE (PR#84 review F-5: replacing a
        # warning-bearing include with a clean one succeeded while run.json/status
        # kept warning about the old graph's fixed scratch path — a stale note list
        # describes a graph the run no longer carries). An expanded-form amend yields
        # empty lists here, so the keys are left exactly as they stand (the
        # intentional no-op: a plain run never grows them). Rides INSIDE the
        # before/after diff so a notes-clear alone turns the write on (post-rebase F:
        # the old `or _includes` term could not see a pop-only change).
        if _includes:
            meta["includes"] = _includes
            if _include_notes:
                meta["include_notes"] = _include_notes
            else:
                meta.pop("include_notes", None)
        _name_changed = meta.get("name") != new["name"]
        if _name_changed or _includes or _include_notes:
            meta["name"] = new["name"]
        _MISSING = object()                               # sentinel for the stamp check below
        # est-yka3m: the arg-channel stamp (run.json `knob_arg_keys`) describes the
        # LAUNCHED bytes. An amend replaces graph.json with author truth and the
        # widths stay frozen anyway (#580 B1), so the stamp dies with the bytes it
        # described — set-or-drop, the same law as the include notes above.
        # A save(run_id) after an amend re-shelve re-shelves the amended
        # author bytes unstripped.
        _kab_before = meta.get("knob_arg_keys", _MISSING)
        meta.pop("knob_arg_keys", None)
        if (_name_changed or _includes or _include_notes
                or _kab_before is not _MISSING):
            _common.record_io.write(r / "run.json", json.dumps(meta, ensure_ascii=False))
    # est-2ek.1.641: an applied amend re-proves routes through this submit's
    # ping — bake the proved-alive receipts for the NEW defs (frozen replay-skip
    # nodes keep their committed receipt: the file is merged, never rewritten).
    try:
        _common.bake_route_receipts(r, new)     # private wfcommon, never wf.py
    except Exception:
        pass
    # est-sy342.50 (review round 3): the marker CARRIES THE AMEND'S IDENTITY —
    # the new graph revision — so the runner can echo WHICH request it consumed
    # (content identifies bytes, not an amend). Atomic replace: the runner
    # reads the content, and a truncate-then-write could hand it an empty
    # identity and forfeit a real observation.
    # w2-27 (D22): the stop request is a ONE-GENERATION marker. A committed
    # run.stopped already honored it — the marker act_stop leaves behind ("the
    # stop is inert for this run") is residue, and the replacement runner would
    # consume it as a brand-new stop, ending the amended run at its first
    # boundary with no diagnostic (amend+wait is the DOCUMENTED continue verb).
    # Rename it into the one fixed consumed slot BEFORE the restart handoff, so
    # the next generation finds nothing to honor and the next consume clears it.
    # A stop with no committed verdict is pending work: it stays and wins.
    _stop_resid = r / "stop.request"
    if _stop_resid.exists() and _stop_committed(r):
        try:
            os.replace(_stop_resid, r / _STOP_CONSUMED)
        except OSError:
            pass
    _common.record_io.write(r / "restart.request", _new_rev or "1")
    mode = _resume_after_action(r, consumed=lambda: not (r / "restart.request").exists())
    # est-sy342.21 ask 1: THE LANE VERDICT rides this response, not just events.jsonl.
    # A respawn started by this handoff dies at the boot clean-lane assert when a
    # re-run node's lane still carries the dead attempt's TRACKED wreckage; before
    # this, the response promised "runner respawned / continuation is automatic"
    # while that refusal was already certain (field: run 20990101-000069-fixt-
    # reskin-v2). The door calls the boot's OWN predicate (wfcommon.lane_wreckage_scan
    # with the same will-rerun scope) over the NEW graph, so this list and the boot
    # refusal are the same truth read at the same bytes — never a second opinion.
    _lane_wreckage = _common.lane_wreckage_scan(r, new["nodes"], skip_committed=True)
    # est-gexk5 restart leg (hw-83v): promise continuation only for what the
    # handoff demonstrably did. A "consumed" answer is believed only when the
    # restart marker is observed gone; a live handoff names its re-drive
    # instead of promising automatic success.
    _observed = mode == "respawned" or (mode == "consumed" and not (r / "restart.request").exists())
    # est-sy342.50: a hot reload keeps the runner ALIVE, so the death-watch
    # above can never see it — watch the journal instead. Only when this reply
    # would otherwise answer "not observed" (live mode with work scheduled):
    # an inert amend owes no wait, a respawn owes none. The consumed handoff
    # (review round: reload happened, then the runner exited inside the grace)
    # gets a single no-wait scan instead — the event is durable BEFORE the
    # death this door already observed, so the recorded timestamp rides the
    # reply rather than being discarded with the runner.
    _reload_ev = None
    if (preview.get("will_rerun")
            and (mode == "live" or (mode == "consumed" and _observed))):
        _reload_ev = _await_graph_reloaded(
            r, _new_rev, _new_sha,
            wait_s=(0.0 if mode == "consumed" else None))
    if _observed and _lane_wreckage:
        applies = ("amend durable; the re-drive is BLOCKED by the clean-lane assert: "
                   + ", ".join(f"{o['node']}@{o['lane']} ({len(o['dirty'])} tracked change(s))"
                               for o in _lane_wreckage)
                   + " — the run stays interrupted until the WIP is banked")
        hint = ("bank first: " + "; ".join(f"`{o['bank_cmd']}`" for o in _lane_wreckage)
                + " (or save a patch at the named bank_patch), then wait re-drives — "
                  "the graph swap itself is committed and stands")
    elif _observed:
        if mode == "consumed" and _reload_ev is not None:
            applies = ("runner consumed the amend at its boundary; graph.reloaded at "
                       + str(_reload_ev.get("ts") or "unknown")
                       + "; efp replay-skip re-runs changed nodes and everything downstream")
        else:
            applies = ("runner respawned; efp replay-skip re-runs changed nodes and everything downstream"
                       if mode == "respawned" else
                       "runner consumed the amend at its boundary; efp replay-skip re-runs changed nodes and everything downstream")
        hint = "continuation is automatic and the owner session wakes at the next transition; wait only blocks to a boundary or revives an interrupted runner"
    elif _reload_ev is not None:
        # est-sy342.50: the reply the field deserved six times out of six —
        # the consumption observed AT the door, quotable against events.jsonl
        # by its own timestamp, and matched to THIS head's graph bytes.
        applies = ("amend durable; live-runner consume OBSERVED: graph.reloaded at "
                   + str(_reload_ev.get("ts") or "unknown")
                   + "; efp replay-skip re-runs changed nodes and everything downstream")
        hint = "the reload is on this run's events.jsonl; continuation is automatic and the owner session wakes at the next transition"
    elif mode == "consumed" and _amended_stop(r, run_state(r)):
        applies = "amend durable; the run is stopped and stays stopped until `wait` starts it"
        hint = "call `wait` to start the run again; finished nodes this amend does not change are kept"
    elif preview.get("will_rerun"):
        applies = ("amend durable; live-runner consume NOT observed inside the handoff window"
                   if mode == "live" else
                   "amend durable; the run reached a terminal verdict without consuming the restart marker (it stays as residue)")
        hint = ("the live runner may still hot-reload on its next scheduler pass (≤1 tick) — expected, not observed: "
                "verify at the next status read; if the run stalls, re-drive by resubmitting this amend once it reads interrupted"
                if mode == "live" else
                "nothing will consume this marker for this run: the graph swap is on disk but inert for a terminal run; no re-drive exists")
    else:
        applies = "amend durable; nothing scheduled to re-run, no re-drive needed"
        hint = "nothing to follow: the replay-skip law re-runs no node for this graph and no runner is bound to it"
    _echo_models, _echo_routes = _amend_echo_tables(_models, _routes, preview, _full)
    return {"ok": True, "models": _echo_models, "routes": _echo_routes, "applies": applies,
            "graph_revision": _new_rev,   # #19: the new head — the token a next CAS writes against
            "hint": hint + _rz_note + _liveness_hint_suffix(_liveness_notes),
            # est-sy342.21 ask 1: the structured verdict rides whenever non-empty —
            # [{node, lane, dirty, bank_patch, bank_cmd}], the boot refusal's shape.
            **({"lane_wreckage": _lane_wreckage} if _lane_wreckage else {}),
            **({"knobs_frozen": _knobs_frozen} if _knobs_frozen else {}),
            **({"amend_warnings": _race_rows} if _race_rows else {}),
            **({"graph_commit_repaired": _repaired} if _repaired else {}),
            **preview}

def act_stop(args):
    r, bad = _require_run(args)
    if bad:
        return bad
    st = run_state(r)
    # est-sy342.151 (issue #849): a `failed` rollup while the runner is LIVE is
    # not a closed run — one failed node + live siblings reads terminal, and
    # stop.request is exactly the marker that live runner consumes at its
    # boundary. Carve this out verbatim in the steer seam's shape (:6152): a
    # doomed-by-abort run and every other terminal status keep their current
    # answer; the rollup still answers stop once the runner is gone.
    _live_failure = _common.failed_run_still_working(r, st)
    if st and _common.run_is_terminal(st["status"]) and not _live_failure:
        return {"ok": True, "already": st["status"]}
    # est-orcj9.121: capture gateway custody at the stop seam, BEFORE the
    # marker — inside the handoff window a live runner can consume the marker
    # and finalize every record, and the dial must name this run's own past.
    custody = _stop_custody(r)
    _effect_arm()
    (r / "stop.request").write_text(datetime.now(timezone.utc).isoformat(timespec="seconds"))
    _effect_mark()
    try:   # PR-4: a stopped run is no longer orphan-held (advisory, fail-open)
        _orphan_watch.revoke_run(r.name, "stop", by=_session_env("HERMES_SESSION_ID") or None)
    except Exception:
        pass
    mode = _resume_after_action(r, consumed=lambda: not (r / "stop.request").exists())
    # The gateway half rides AFTER the OS-cleanup dispatch: whatever the
    # runner/respawned runner does to the child processes, the canonical turns
    # belong to the gateway and only this dial stops them (the 12-08 field
    # shape: CLI dead, turn alive, stop replied ok).
    cancel = _gateway_cancel_suffix(custody, r, why="stop")
    # est-gexk5 (sibling sweep of #518; #518 R8 adversary review): promise only
    # observed effect — recheck the marker itself rather than trust the mode
    # string. The est-3acn branch answers "consumed" for a run that closed
    # terminal (done/partial committed verdicts) without consuming the marker;
    # that marker is then residue this verb's terminal guard reports past as
    # `already` on any re-submit.
    if mode == "respawned":
        return {"ok": True, "note": "runner spawned to consume the stop marker" + cancel}
    if mode == "consumed" and not (r / "stop.request").exists():
        return {"ok": True, "note": "stop committed: the runner consumed the marker at its boundary" + cancel}
    if mode == "live":
        return {"ok": True, "note": "stop durable; the live-runner consume is expected but NOT "
                "observed inside the handoff window: verify at the next status read; if the run "
                "stalls, re-drive by resubmitting the stop once the run reads interrupted" + cancel}
    return {"ok": True, "note": "stop recorded; the run is terminal — no runner will consume the "
            "marker and nothing will: the stop is inert for this run, no re-drive exists "
            "(the marker stays as residue)" + cancel}

def act_kill(args):
    """est-cl7t: node-targeted lane kill (action=kill). SIGKILLs the
    in-flight children of ONE node and fails that node with error_class=killed.
    Sibling nodes and the run keep going: no stop.request, no run-wide stop."""
    run_id, nid = args.get("run_id"), args.get("node")
    if not run_id:
        return {"error": "run_id required"}
    if not isinstance(nid, str) or not nid:
        return {"error": "node required (the lane to kill)"}
    r, bad = _require_run(args)
    if bad:
        return bad
    graph = jload(r / "graph.json", {}) or {}
    if nid not in {n.get("id") for n in graph.get("nodes") or []}:
        # bd_2026-11-13-oaro (overwatch O-9): an amendment may drop a node's
        # graph entry while its child is still running. The kill handle is
        # keyed by the SPAWN RECORD, not by current graph membership — the
        # runner's _lane_kill_sweep matches registry keys and the spawn's own
        # driver commits the killed record; a door that validates only against
        # the NEW graph strands a live child the kill could still reach (run
        # 20990101-000104-fixture: an amend stranded 25 minutes behind exactly such an
        # unkillable sibling).
        if not _common.spawn_record_live(r, nid):
            return {"error": f"unknown node {nid!r} in run {run_id}"}
    st = run_state(r)
    # est-sy342.151 (issue #849): `already` is answered from the TARGET NODE's
    # own committed status, or from the run rollup ONLY when no runner is live
    # to honor the marker. One failed node + live siblings rolls run_state up
    # to `failed` (terminal) while those lanes are RUNNING — answering
    # already:failed there lied about a running lane and disabled the
    # operator's only sanctioned way to end a hung child for the rest of the
    # run. est-sy342.160 F4: the deferral is for the FAILED rollup only, like
    # act_stop's carve-out shape but NOT clause for clause — kill deliberately
    # omits act_stop's abort clause. A run that already logged run.stopped
    # while its runner exits reads every stop-cancelled lane as PENDING
    # (node_rec demotes failed+cancelled), and a marker written there would
    # last the whole run — a killed lane stays killed — against a verdict the
    # rollup has already closed, so the pending-stop shape keeps act_stop's
    # deferral (no marker) and, est-sy342.175 FU1, answers the pending stop
    # (`already: stopping`) instead of predicting `failed`. The abort flag is
    # the opposite case: it dooms the run to
    # `failed` but never ends a live lane (wf.py never kills a lane for the
    # flag), and a fan-out whose items_from resolves to [] with no else-arm
    # dies fanout_empty and writes abort.json while siblings are still
    # running. Refusing kill there leaves the operator no verb at all — stop
    # refuses the same run — and the lane runs to its wall (20.6 s vs 1.6 s in
    # the est-sy342.160 H1 probe). The #977 guarantee applies to abort-flagged
    # runs too; the rollup still answers for a runner that is gone.
    _node_st = ((st or {}).get("nodes", {}).get(nid) or {}).get("status")
    if _node_st in ("done", "partial", "failed", "skipped"):   # committed lanes never re-spawn, and a kill there is a no-op (#4 vocabulary)
        return {"ok": True, "already": _node_st}
    if (st and st["status"] == "failed" and st.get("runner_live")
            and (r / "stop.request").exists()):
        # est-sy342.175 FU1: the pending-stop shape (failed rollup, live runner,
        # a stop.request already present). Not writing a marker is correct — the
        # live runner consumes the stop and closes the run `stopped` — but
        # answering `already: failed` predicted a verdict the pending stop will
        # overwrite; name the pending stop instead.
        return {"ok": True, "already": "stopping", "stop_pending": True,
                "note": "a stop.request is already pending on this failed-rollup run; "
                        "the live runner will close it stopped — no kill marker written"}
    _live_failure = _common.failed_run_still_working(r, st, honor_abort=False)
    if st and _common.run_is_terminal(st["status"]) and not _live_failure:
        return {"ok": True, "already": st["status"]}
    custody = _stop_custody(r, node=nid)   # est-orcj9.121: capture at the seam, before the marker
    kd = r / "kill"
    _effect_arm()
    kd.mkdir(exist_ok=True)
    marker = kd / f"{nid}.json"
    # w2-26 (R2-13): the marker is BOUND TO THE DEFINITION it killed. An
    # identity-free marker is permanent, so redrive relaunched the lane and the
    # fresh spawn died on arrival — every later generation of the same node id
    # re-killed. The stamp is the target's OWN efp: the current def when the
    # graph still carries it, else the spawn record's (a node an amendment
    # dropped is still a legal kill target — overwatch O-9). amend/redrive move
    # the identity and the marker stops applying by construction; a legacy
    # marker without a stamp keeps the old meaning (always honored).
    _kbyid = {n.get("id"): n for n in graph.get("nodes") or [] if isinstance(n, dict)}
    _ktgt = _kbyid.get(nid)
    _kefp = (_common.efp(_kbyid, _ktgt) if _ktgt is not None
             else (jload(r / "nodes" / f"{nid}.json", {}) or {}).get("efp"))
    _kstamp = {"efp": _kefp, "fp_rule_version": _common.FP_RULE_VERSION} if _kefp else {}
    marker.write_text(json.dumps({"node": nid,
                                  "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                  **_kstamp}))
    _effect_mark()
    return {"ok": True, "node": nid,
            "note": "lane kill recorded; the live runner SIGKILLs this node's in-flight children "
                    "within ~2s and the node finishes failed with error_class=killed; sibling nodes "
                    "and the run continue. An explicit redrive of this failed lane retires its kill marker."
                    # est-orcj9.121: and the KILLED lane's canonical gateway turn is dialled to
                    # a stop — one lane's custody only; the sibling lanes keep their turns.
                    + _gateway_cancel_suffix(custody, r, why="kill")}

_REDRIVE_MODES = ("same-fingerprint-resume", "new-fingerprint-rerun")

def _watchdog_module():
    """The ONE door-side loader of the sibling runner_watchdog, bound to THIS
    door's common: the act_run arm-tail (_arm_from_launch) and redrive both
    route through it - one dance, no second copy. Honest None on a partial-
    tree copy. redrive CONSUMES this module's `redrive.request` continuation
    and its P40 grant ledger — one authority for both file shapes, no second
    scheduler and no second copy of the constant next to the tick's."""
    return _common.load_sibling(Path(__file__).resolve().parent / "runner_watchdog.py",
                                "_hermes_workflows_runner_watchdog", memo=False,
                                binder=lambda m: m.bind(_common))

def _receipt_at(rec):
    """When a preserved receipt landed, read from the keys a record ACTUALLY
    carries (bd_2026-11-13-v6kx). The runner writes `started` at spawn
    (wf.py spawn/record paths) and `committed_at` at the commit site
    (wf.commit_item_record); node records have no `at` key, so the old
    `rec.get("at")` made `preserved[].at` null on EVERY receipt — a payload
    field that teaches consumers to ignore the payload. Commit time wins
    where the writer left one; null remains where a receipt genuinely has no
    wall-clock (a gate record, a skipped leg) — honest unknown, never an
    invented now()."""
    return rec.get("committed_at") or rec.get("started") or None

def act_redrive(args):
    """#692 slice 1: the engine lifecycle REDRIVE verb (action=redrive).

    ONE supported retry-failed-run: drops the failed lanes' committed failed
    records (node record + runner verdict; fan-out DONE items untouched),
    relaunches the runner detached, and resumes from the preserved completed
    receipts. Replaces hand-run `setsid` + node-record deletion, which carried
    the two known failure modes: a silent re-run of completed nodes from
    scratch, and an unexplained refusal under creation-override drift.

    Mode law (wake-consumer law as amended by the 2026-11-23 defaults audit):
    mode in {same-fingerprint-resume, new-fingerprint-rerun}; an OMITTED mode
    defaults to same-fingerprint-resume. same-fingerprint-resume REFUSES
    (writing nothing) when a committed done/partial/skipped receipt sits under
    an effective fingerprint the current graph no longer produces — the resume
    is only promised where the receipts are still current truth; the refusal
    names the drifted nodes and the mode that owns them. The default is the
    safe side of the fork: a wrong guess costs the typed refusal, never a
    silent re-run. new-fingerprint-rerun — the mode that SPENDS tokens
    re-running drifted receipts — accepts the drift: drifted receipts re-run
    under the efp override rule (stale == pending, amend's law verbatim) and
    only the still-valid receipts stand as preserved. It stays explicit-only.

    The response enumerates both sides of the transaction: which nodes re-run
    and which completed-work receipts the resume preserves (receipts before
    re-drive). Every preserved row carries `at` — the receipt's own
    wall-clock, read as `committed_at` else `started` (node records write
    neither under an `at` key, so the old `rec.get("at")` was null on every
    row and the field taught consumers to ignore the payload
    [bd_2026-11-13-v6kx]); it stays null only where a receipt has no
    wall-clock at all, never an invented now(). A pending watchdog
    `redrive.request` is CONSUMED here — the
    verb is that mechanism's consumer, the tick keeps scheduling, no second
    scheduler. The respawn goes through the door's ONE bridge (reaper then
    spawn), so a SIGKILL scene still gets its interruption receipts before
    the new generation boots, and the retry-grant epoch advances at this
    boundary exactly as in the watchdog tick (P40).
    Evidence for the default: 10 of 10 redrives over the 2026-11-21/23 run shelf
    chose same-fingerprint-resume — the refused side of the fork, as above. An
    UNKNOWN mode keeps the closed-set refusal; the response echoes the applied
    mode and stamps mode_defaulted when the key was absent."""
    mode = args.get("mode")
    mode_defaulted = mode is None
    if mode_defaulted:
        mode = "same-fingerprint-resume"
    if mode not in _REDRIVE_MODES:
        return {"ok": False, "field": "mode", "error_type": "redrive_mode_required",
                "error": f"redrive mode {mode!r} invalid — one of {list(_REDRIVE_MODES)}; "
                         "omitting mode defaults to same-fingerprint-resume (the rerun mode "
                         "is explicit-only, wake-consumer law #692 as amended)"}
    r, bad = _require_run(args)
    if bad:
        return bad

    def _refusal(st):
        s = (st or {}).get("status")
        if s == "failed":
            if (st or {}).get("runner_live"):
                return {"ok": False,
                        "error": "runner alive with failed lanes — redrive refuses to replace a live "
                                 "generation; let it exit or stop it first"}
            return None
        if s in ("running", "pending", "interrupted"):
            return {"ok": False, "error": f"run is {s}, not failed — nothing to redrive; "
                                          "`wait` respawns idle unfinished work"}
        return {"ok": False, "error": f"run is {s} — no failed verdict to redrive (nothing re-runs; "
                                      "re-run the graph to continue)"}

    refusal = _refusal(run_state(r))
    if refusal:
        return refusal
    stop_pending = {"ok": False, "error": "stop pending — the run was stopped, not left failed; "
                                          "resume a stopped run with `amend`, then `wait`; redrive refuses"}
    if (r / "stop.request").exists():
        return stop_pending
    wd = _watchdog_module()
    with _graph_lock(r):
        refusal = _refusal(run_state(r))          # THE authoritative re-read under the door lock
        if refusal:
            return refusal
        if (r / "stop.request").exists():
            return stop_pending
        graph = jload(r / "graph.json", {}) or {}
        nodes = [n for n in (graph.get("nodes") or []) if isinstance(n, dict) and n.get("id")]
        byid = {n["id"]: n for n in nodes}
        memo = {}
        re_drive, preserved, drifted, deletes = [], [], [], []
        for n in nodes:
            nid = n["id"]
            s_val, rec = _common.node_rec(r, n, byid, memo=memo)
            disk = jload(r / "nodes" / f"{nid}.json") or {}
            dstat = disk.get("status")
            if s_val == "failed" or (s_val == "pending" and dstat == "failed"):
                re_drive.append(nid)              # committed failure, and a cancelled leg that
                deletes.append(r / "nodes" / f"{nid}.json")   # re-drives by the #7 law anyway
                # est-sy342.40: the enumeration is the SAME computation the
                # wave performs at dispatch (wfcommon.fan_item_replay_scan) —
                # one definition of "what stands", answered here and honored
                # there. A dynamic roster's legs enter the answer only when the
                # dispatch-input capture binds them to the value this wave would
                # dispatch (est-sy342.137): the door and the wave call the same
                # function with the same bytes, so a receipt can never name a
                # leg the scheduler re-commits — the failure this enumeration
                # exists to prevent. An UNBOUND dynamic leg still re-launches as
                # one fresh captured pair (#692-F) and is not claimed here.
                # A committed `failed` fact (a cancel straggler's
                # failed+cancelled record included — est-6226) re-drives,
                # never preserves. Under `new-fingerprint-rerun` every
                # preserved fact is stale-by-mode (stale == pending): the leg
                # is archived AND unlinked, so the scheduler never learns the
                # mode — disk state is the whole signal and the door's reply
                # matches the spawn trace.
                _pres_legs, _failed_legs, _started_legs = _common.fan_item_replay_scan(
                    r, byid, n, memo=memo)
                if mode == "new-fingerprint-rerun":
                    deletes.extend(r / "nodes" / f"{nid}.{_stem}.json"
                                   for _stem in _pres_legs)
                else:
                    for _stem, _irec in _pres_legs.items():
                        preserved.append({"node": nid, "item": _stem,
                                          "status": _irec["status"], "at": _receipt_at(_irec),
                                          "efp": _irec.get("efp")})
                deletes.extend(_failed_legs)      # only the failed leg re-runs; done legs stay
            elif s_val in ("done", "partial", "skipped"):
                preserved.append({"node": nid, "status": s_val, "at": _receipt_at(rec or disk),
                                  "efp": (rec or {}).get("efp")})
            elif s_val == "pending" and dstat in ("done", "partial", "skipped"):
                drifted.append(nid)               # committed receipt, moved fingerprint
        if drifted and mode == "same-fingerprint-resume":
            return {"ok": False, "error_type": "redrive_fingerprint_drift",
                    "error": f"{len(drifted)} committed receipt(s) sit under an effective fingerprint "
                             f"the current graph no longer produces: {', '.join(drifted)} — "
                             "same-fingerprint-resume refuses instead of silently re-running them; "
                             "re-issue with mode=new-fingerprint-rerun to re-drive the drifted lanes "
                             "under the efp override rule",
                    "drifted": drifted, "re_drive": re_drive,
                    "preserved": [p["node"] + (f".{p['item']}" if "item" in p else "") for p in preserved]}
        # An explicit retry retires the kill for the failed lane, even when its
        # fingerprint stays the same. Clear it before dropping the failed
        # receipt so a door crash still leaves the retry eligible.
        _effect_arm()
        for nid in re_drive:
            (r / "kill" / f"{nid}.json").unlink(missing_ok=True)
        if mode == "new-fingerprint-rerun":
            re_drive += drifted                   # staleness law re-runs them; bytes stay cold
        for p in deletes:
            # ui2-round4: archive the discarded generation BEFORE the unlink —
            # one durable line per dropped record in
            # nodes/<stem>.redrive-history.jsonl; the re-driven commit folds
            # it into attempts_log (wf._fold_redrive_history), so the new
            # receipt shows CURRENT-attempt metrics with the attempt history
            # intact. Fail-open: a lost archive line never blocks a redrive.
            try:
                _old = jload(p) or {}
                if isinstance(_old, dict) and _old:
                    _hst = {"attempt": _old.get("attempts"),
                            "error_class": _old.get("error_class"),
                            "status": _old.get("status"),
                            "at": (_old.get("committed_at") or _old.get("started")
                                   or datetime.now(timezone.utc).isoformat(
                                       timespec="seconds")),
                            "archived_efp": _old.get("efp"),
                            "redriven": True}
                    if isinstance(_old.get("metrics"), dict):
                        _hst["metrics"] = _old["metrics"]
                    with open(r / "nodes" / f"{p.stem}.redrive-history.jsonl", "a") as _hf:
                        _hf.write(json.dumps(_hst, ensure_ascii=False) + "\n")
            except Exception:
                pass
            try:
                p.unlink()
            except FileNotFoundError:
                pass
        rx = jload(r / "runner_exit.json", {}) or {}
        try:
            (r / "runner_exit.json").unlink()
        except FileNotFoundError:
            pass
        consumed_request = grants = None
        if wd is not None:
            consumed_request = (r / wd.REDRIVE_NAME).exists()
            if consumed_request:
                wd._drop_redrive(r)
                wd.append_event(r, "watchdog.redrive_consumed", mode=mode)
            grants = wd._advance_grant_generation(r)    # P40: expire the old grants
            if grants:
                wd.append_event(r, "watchdog.grant_ledger_reset", grants=grants)
        _common.append_event(r, "run.redriven", mode=mode, re_drive=re_drive,
                             preserved=[p["node"] + (f".{p['item']}" if "item" in p else "")
                                        for p in preserved],
                             prev_exit=rx.get("reason"),
                             scheduled_redrive="consumed" if consumed_request else None)
        _effect_mark()
        _respawn_runner(r)                        # the ONE bridge: reaper (loud) then spawn
    st = run_state(r) or {}
    return {"ok": True, "action": "redrive", "run_id": (st.get("run_id") or r.name),
            "mode": mode, "re_drive": re_drive, "preserved": preserved,
            "mode_defaulted": True if mode_defaulted else None,
            "runner_status": st.get("status"),
            "scheduled_redrive": "consumed" if consumed_request else None,
            "grant_ledger_reset": grants or None,
            "hint": "runner relaunched detached; completed receipts stand and the run resumes from "
                    "them — watch with status/wait; transitions wake the owner session on their own"}

# ---------- #692 slice 3: dispatch — the engine's batch launch ----------
# ONE door call admits N item runs through act_run's OWN pipeline (every gate,
# lane dedup, durability proof, detached spawn): a consumed admission is an
# ordinary run in every read surface, and the batch layer adds exactly two
# things — {item}/{item.field} template materialization and ONE bounded wait
# taken inside the engine's existing admission gate (wf._admission_broker_gate_wait), never
# a second scheduler. Seat pressure, the door knob and that wait are read in a
# SHORT-LIVED wf.py PROCESS (`wf.py dispatch-gate`), the same shape by which a
# launch runs `wf.py run`: the door must not import the runner at all (the
# import-purity contract), so the batch never holds a copy of a runner law —
# it asks the runner's own code and reports what came back. A blocked item
# reports a typed held row (door-wait vs seat-wait vs dedup) instead of a
# doomed run directory.
DISPATCH_GATE_MARGIN_S = 15.0    # spawn + I/O slack on top of the park budget
DISPATCH_SEAT_REFRESH_S = 1.5    # min gap between the batch's in-child seat
# re-reads (est-sy342.108). It matches the gate's own default probe spacing:
# the fan refreshes its pressure picture at most as often as the gate would
# tolerate a probe. Re-reading after EVERY admitted item was one subprocess
# launch per admission for one picture of a slowly-moving pool; between
# refreshes the fan rides the last honest view, and each item's own runner
# still meters admission through the same gate.

def _dispatch_gate_child(req, home=None):
    """Ask the runner's own admission code (the `dispatch-gate` arm beside this
    verb's CLI arm) in a short-lived child. Returns (answer, None) on a
    well-formed reply, (None, "absent") when no wf.py sits beside this door — a
    partial-tree copy, where the caller fails open to the plain fan exactly as
    WORKFLOW_DOOR=off means — and (None, reason) for a child that was missing,
    crashed, timed out or printed garbage. The two failure kinds are separated
    on purpose: a dead probe is NEVER reported as an admission, and the door
    carries no in-process copy of a runner law that could answer instead.
    The child's env pins the resolution the door already made (HERMES_HOME,
    WF_RUNS_ROOT), so the child's `_seats_dir()` is the ledger this door reads.
    est-ouq67: `home` is the accepting home the batch's new runs get recorded
    with as launch_home (est-aice1), so the probe counts the door outcomes of
    the same gateway the dispatched runs will; it defaults to this door's own
    resolved home, which is what act_run stamps when the caller has none.
    Timeout = the park budget plus a margin: a child that outran the gate's own
    bound is a dead child, not a slow one."""
    wf = Path(__file__).resolve().parent / "wf.py"
    if not wf.is_file():
        return None, "absent"
    timeout = float(req.get("wait_s") or 0) + DISPATCH_GATE_MARGIN_S
    try:
        cp = subprocess.run([sys.executable, str(wf), "dispatch-gate",
                             json.dumps(req)],
                            capture_output=True, text=True, timeout=timeout,
                            cwd=str(HERE),
                            env={**os.environ,
                                 "HERMES_HOME": str(Path(home) if home is not None
                                                   else _accepting_home()),
                                 "WF_RUNS_ROOT": str(runs_root())})
    except Exception as exc:            # timeout, OSError, decode fault
        return None, f"{type(exc).__name__}: {exc}"
    if cp.returncode != 0:
        return None, f"exit {cp.returncode}: {(cp.stderr or '').strip()[-200:]}"
    for line in reversed((cp.stdout or "").splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                out = json.loads(line)
            except ValueError:
                continue
            if isinstance(out, dict) and out.get("ok"):
                return out, None
    return None, f"no JSON answer on stdout: {(cp.stdout or '')[-120:]!r}"

DISPATCH_PARK_DEFAULT_S = 120.0    # _ADMISSION_BROKER_PARK_MAX_S: the gate's own red-park ceiling
DISPATCH_PARK_MAX_S = 600.0        # the documented knob cap
DISPATCH_BATCH_TTL_S = 86400       # park-event scratch dirs are one-day, self-reaping
_DISPATCH_TPL_FIELD = re.compile(r"\{item(?:\.([^{}]*))?\}")

def _dispatch_field_name(fld):
    """A field ask is a simple name ([A-Za-z0-9_-]+); anything else inside
    {item.…} is a typo, and the honest answer to a typo is the typed refusal,
    never silent literal text (4c.8)."""
    return fld is not None and re.fullmatch(r"[A-Za-z0-9_-]+", fld) is not None

def _dispatch_key(value):
    """The item's dedup key: a string item IS its key; an object with a
    non-empty string `key` takes it; every other JSON scalar and every object
    without an explicit key take their canonical JSON (the one spelling two
    processes always agree on)."""
    if isinstance(value, str):
        return value
    if (isinstance(value, dict) and isinstance(value.get("key"), str)
            and value["key"].strip()):
        return value["key"]
    return json.dumps(value, sort_keys=True, separators=(",", ":"))

def _dispatch_sub_leaf(text, key, item):
    """Substitute {item} / {item.field} inside one template string leaf. A
    dict item's {item} rides the KEY (explicit or canonical), {item.field}
    reads the item's own field verbatim when a string, canonical JSON when
    not; an unknown field or a field ask on a scalar item names THAT item —
    never a silent empty string (4c.8: honest refusal over fabricated text).
    Returns (text, None) or (None, reason)."""
    bad = [None]
    def _one(m):
        fld = m.group(1)
        if fld is None:
            return key
        if not _dispatch_field_name(fld):
            bad[0] = f"unknown item field {fld!r}"
            return m.group(0)
        if not isinstance(item, dict) or fld not in item:
            bad[0] = f"unknown item field {fld!r}"
            return m.group(0)
        v = item[fld]
        return v if isinstance(v, str) else json.dumps(
            v, sort_keys=True, separators=(",", ":"))
    out = _DISPATCH_TPL_FIELD.sub(_one, text)
    if bad[0]:
        return None, bad[0]
    return out, None

def _dispatch_materialize(tpl, key, item):
    """Deep-copy the template with every string leaf substituted. Containers
    recurse; non-string leaves ride unchanged (exactly what `run` binds for a
    literal run_context). Returns (value, None) or (None, reason)."""
    if isinstance(tpl, dict):
        out = {}
        for k, v in tpl.items():
            mv, err = _dispatch_materialize(v, key, item)
            if err:
                return None, err
            out[k] = mv
        return out, None
    if isinstance(tpl, list):
        out = []
        for v in tpl:
            mv, err = _dispatch_materialize(v, key, item)
            if err:
                return None, err
            out.append(mv)
        return out, None
    if isinstance(tpl, str):
        return _dispatch_sub_leaf(tpl, key, item)
    return tpl, None

def _dispatch_batch_dir(batch_id):
    """<runs_root>/dispatch/<batch-id>/ — the park-event scratch home. The
    dir never matches the run-id shape; every dispatch call sweeps siblings
    past their TTL
    (name-shaped ^d\\d{14}-<pid>$, one day old, only ever holding
    events.jsonl), which is what keeps the surface bounded. Fail-open in
    every direction: no dir, no park, plain fan."""
    root = runs_root() / "dispatch"
    now = time.time()
    try:
        for p in root.iterdir() if root.is_dir() else []:
            try:
                if (p.is_dir() and re.fullmatch(r"d\d{14}-\d+", p.name)
                        and now - p.stat().st_mtime > DISPATCH_BATCH_TTL_S):
                    shutil.rmtree(p, ignore_errors=True)
            except OSError:
                continue
    except OSError:
        pass
    d = root / batch_id
    try:
        d.mkdir(parents=True, exist_ok=True)
    except OSError:
        return None
    return d

def act_dispatch(args):
    """#692 slice 3: batch launch with metered admission. graph (| graph_path |
    from) + items + optional run_context_template / lane_key_template; every
    item is admitted by calling act_run itself, so the whole run admission
    pipeline applies VERBATIM (validate-style single pipeline: includes,
    defaults bake, params contract, policy, route resolve/enforcement, lane
    dedup, durability proof, detached spawn, watchdog arm). Pressure is read
    once per call from the estate's own ledgers; the default-mode wait is ONE
    park inside the existing gate, so the engine still has exactly one
    scheduler. no_park (or wait_s:0) is the fan-and-report shape for cron
    drivers: read once, admit what passes NOW, report the rest as held rows."""
    items = args.get("items")
    if not isinstance(items, list) or not items:
        return {"error": "dispatch needs a non-empty `items` list "
                         "(strings, JSON scalars, or objects; admitted IN LIST ORDER)",
                "error_type": "dispatch_items",
                "example": {"action": "dispatch", "graph": {"name": "audit", "nodes": [
                                {"id": "a", "type": "agent", "goal": "audit {item}"}]},
                            "items": ["alpha", {"key": "beta", "path": "srv/beta"}]}}
    tpl = args.get("run_context_template")
    if tpl is not None and not isinstance(tpl, dict):
        return {"error": "dispatch run_context_template must be an object",
                "error_type": "dispatch_template"}
    lkt = args.get("lane_key_template")
    if lkt is not None and not isinstance(lkt, str):
        return {"error": "dispatch lane_key_template must be a string "
                         "(\"\" disables dedup)", "error_type": "dispatch_template"}
    # est-sy342.110 (#447): the depth pre-check runs BEFORE the pressure read —
    # a batch launched past the cap is refused whole (one typed error, no gate
    # probe child, no park, no rows), and every per-item act_run re-measures
    # the same gate with its fresh knob read.
    _refusal, _new_depth, _parent_run, _knob_invalid, _depth_cap = _depth_gate(args)
    if _refusal:
        return _refusal
    wait_s = args.get("wait_s", DISPATCH_PARK_DEFAULT_S)
    if isinstance(wait_s, bool) or not isinstance(wait_s, (int, float)) or wait_s < 0:
        return {"error": f"dispatch wait_s must be a number 0..{int(DISPATCH_PARK_MAX_S)}",
                "error_type": "dispatch_wait"}
    wait_s = min(float(wait_s), DISPATCH_PARK_MAX_S)
    no_park = args.get("no_park")
    if no_park is not None and not isinstance(no_park, bool):
        return {"error": "dispatch no_park must be a boolean", "error_type": "dispatch_flags"}
    team = args.get("team")
    bad = _team_args_error({"team": team}) if team is not None else None
    if bad:
        return bad
    graph, bad = _input_graph(args, library=True)
    if bad:
        return bad
    if graph is None:
        return {"error": "dispatch needs graph, graph_path or from=<library name>"}
    src = {k: args[k] for k in ("graph_path", "from") if args.get(k) is not None} \
        or {"graph": args.get("graph")}
    if isinstance(args.get("_session_id"), str) and args["_session_id"]:
        src["_session_id"] = args["_session_id"]   # est-sy342.110: every item's
                                                   # act_run joins the SAME caller
    # The graph name feeds the derived lane keys — read it the way act_run will
    # (args name overrides graph.name overrides "workflow"), without baking.
    gname = args.get("name") or graph.get("name") or "workflow"
    if not isinstance(gname, str) or not gname.strip():
        return {"error": "dispatch name must be a non-empty string"}

    # -- pressure read: the estate's own numbers, never a private guess ------
    # One short-lived `wf.py dispatch-gate` child answers the pool and the door
    # knob with the RUNNER's own code; the door keeps no in-process copy of a
    # runner law to drift against.
    parked = {"waited_s": 0.0, "outcome": None}
    door_blocked = seat_blocked = False
    door_err = None
    last_seat_read = 0.0     # cadence clock for the fan's seat re-reads
    door = _common.admission_broker_view(_common.admission_broker_ledger_path())
    seats_view = None
    probe, probe_why = _dispatch_gate_child({"wait_s": 0.0})
    if probe is None and probe_why != "absent":
        # A dead probe is not an empty pool and never an admission: refuse the
        # whole call, having launched nothing, rather than guess pressure.
        # No WORKFLOW_DOOR=off advice here (est-sy342.108): the probe child
        # spawns unconditionally whenever dispatch runs — the knob changes
        # what the child REPORTS, never whether the gate read happens, so it
        # is not a way around a broken probe.
        return {"error": "dispatch could not read the admission gate: the "
                        f"`wf.py dispatch-gate` probe failed ({probe_why}); "
                        "nothing was launched — re-dispatch",
                "error_type": "dispatch_gate"}

    def _seat_state(pr):
        """Apply one probe answer to the seat view. `pr` None (a probe that died
        mid-batch) KEEPS the last honest numbers: inventing room would report an
        admission the pool may not have, and each item's own runner still meters
        admission through the same gate. Every fresh view also restarts the
        cadence clock the fan loop re-reads on."""
        nonlocal seat_blocked, seats_view, last_seat_read
        if pr is None:
            return
        seats_view = pr.get("seats")
        cap = (seats_view or {}).get("cap")
        seat_blocked = bool(cap) and ((seats_view or {}).get("live") or 0) >= cap
        last_seat_read = time.monotonic()

    if probe is not None:
        _seat_state(probe)
        door_blocked = bool(probe.get("door_enabled")) and door.get("signal") == "red"
    else:
        # partial-tree copy without the sibling runner: no seat/door truth in
        # reach — fail open to the plain fan (exactly WORKFLOW_DOOR=off's
        # meaning) rather than invent a second read of the ledgers.
        no_park = True
    probe_available = probe is not None

    if (door_blocked or seat_blocked) and not no_park and wait_s > 0 and door_blocked:
        t0 = time.monotonic()
        deadline = t0 + wait_s
        batch_id = f"d{time.strftime('%Y%m%d%H%M%S')}-{os.getpid()}"
        gd = _dispatch_batch_dir(batch_id)
        if gd is None:
            parked["outcome"] = "no-park-dir"
        else:
            # The gate's own minimum-wall law floors a park at 0.25 s, so the
            # budget handed to the child is floored too: an exhausted budget
            # gets the GATE's refusal, never the arm skipping the call.
            pr, why = _dispatch_gate_child({
                "wait_s": max(0.25, deadline - time.monotonic()),
                "park_dir": str(gd),
                "park_name": f"dispatch:{batch_id}"})
            span = round(time.monotonic() - t0, 2)
            door = _common.admission_broker_view(_common.admission_broker_ledger_path())
            if pr is None:
                # The park child died: the batch stays held (nothing was
                # launched), and the row's detail names the real cause. The
                # door-side span is the ONLY number there is for a dead
                # child, so it is honestly reported under a probe-failed
                # outcome rather than dressed up as a gate measurement.
                parked["outcome"] = "probe-failed"
                parked["waited_s"] = span
                door_err = f"dispatch-gate probe failed ({why})"
            else:
                pk = pr.get("park") or {}
                # Carry the GATE's own measurement (est-sy342.108): the
                # door-side span includes the child LAUNCH (~0.4 s on a cold
                # interpreter) and would bill that latency to the park. Fall
                # back to the span only when the answer lacks the field.
                pw = pk.get("waited_s")
                parked["waited_s"] = (round(float(pw), 2)
                                      if isinstance(pw, (int, float))
                                      and not isinstance(pw, bool) else span)
                door_err = pk.get("detail")
                _seat_state(pr)                    # the wait may have freed seats
                parked["outcome"] = pk.get("outcome") or "refused"
                door_blocked = parked["outcome"] != "cleared"
    elif door_blocked or seat_blocked:
        if no_park or wait_s <= 0:
            parked["outcome"] = "skipped"
        else:
            parked["outcome"] = "seat-only"   # pressure sat in the pool, which the
                                              # park cannot drain (the runners pace it)

    # -- the fan: one act_run call per item, IN LIST ORDER (collapse-to-one:  -
    # list order is the contract, pinned by test_dispatch_verb.py T5) --------
    rows = []
    counts = {"admitted": 0, "held": 0, "refused": 0}
    _exec_gate = {}   # one approval per distinct exec argv across all items
    for item in items:
        key = _dispatch_key(item)
        row = {"item": key}
        if lkt is None:
            lane_key = (f"{team}/" if team else "") + \
                f"dispatch-{_slug(gname)}-{hashlib.sha256(key.encode('utf-8')).hexdigest()[:12]}"
        elif lkt == "":
            lane_key = None
        else:
            lane_key, err = _dispatch_sub_leaf(lkt, key, item)
            if err:
                row.update(state="refused",
                           reason=f"dispatch_item_template: lane_key_template: {err}")
                counts["refused"] += 1
                rows.append(row)
                continue
        ctx = None
        item_ctx = item.get("run_context") if isinstance(item, dict) else None
        if isinstance(item, dict) and "run_context" in item and not isinstance(item_ctx, dict):
            row.update(state="refused",
                       reason="dispatch_item: run_context must be an object")
            counts["refused"] += 1
            rows.append(row)
            continue
        if tpl is not None or item_ctx:
            ctx, err = _dispatch_materialize(tpl or {}, key, item)
            if err:
                row.update(state="refused", reason=f"dispatch_item_template: {err}")
                counts["refused"] += 1
                rows.append(row)
                continue
            ctx = dict(ctx, **(item_ctx or {}))
        if door_blocked:
            row.update(state="held", reason="door-wait",
                       **({"detail": door_err} if door_err else {}),
                       hint="re-dispatch when the door cools; the derived lane key dedupes only against an UNFINISHED incumbent, so a re-dispatch after this item's run finished admits a NEW run")
            counts["held"] += 1
            rows.append(row)
            continue
        if seat_blocked:
            row.update(state="held", reason="seat-wait",
                       seats=seats_view,
                       hint="re-dispatch later; the derived lane key dedupes only against an UNFINISHED incumbent, so a re-dispatch after this item's run finished admits a NEW run")
            counts["held"] += 1
            rows.append(row)
            continue
        run_args = dict(src)
        run_args["lane_key"] = lane_key
        if team is not None:
            run_args["team"] = team
        if ctx is not None:
            run_args["run_context"] = ctx
        if isinstance(item, dict) and item.get("name") is not None:
            run_args["name"] = item["name"]
        out = act_run(run_args, _exec_gate=_exec_gate)
        if out.get("deduped"):
            row.update(run_id=out.get("run_id"), state="held", reason="dedup",
                       incumbent=out.get("run_id"),
                       incumbent_state=out.get("state"),
                       hint=out.get("hint"))
            counts["held"] += 1
        elif out.get("error"):
            row.update(state="refused", reason=str(out["error"]))
            counts["refused"] += 1
        else:
            row.update(run_id=out.get("run_id"), state="admitted")
            counts["admitted"] += 1
            if (probe_available
                    and time.monotonic() - last_seat_read >= DISPATCH_SEAT_REFRESH_S):
                # this launch may have filled the pool: re-read, in a child,
                # on the bounded cadence (est-sy342.108 — NOT one probe child
                # per admitted item). Items admitted between refreshes ride
                # the last honest view; their own runners still meter
                # admission through the same gate.
                _seat_state(_dispatch_gate_child({"wait_s": 0.0})[0])
        rows.append(row)

    held_any = counts["held"] > 0
    return {"ok": True, "action": "dispatch",
            "dispatched": len(items),
            **counts, "rows": rows,
            "park": parked,
            "door": {"signal": door.get("signal"),
                     "convoy_recent": door.get("convoy_recent"),
                     "create_recent": door.get("create_recent"),
                     "ewma_per_min": door.get("ewma_per_min")},
            "seats": seats_view,
            "hint": ("admitted items are ordinary runs — watch each with "
                     "workflow{action:\"status\", run_id}; held rows re-dispatch "
                     "dedup-safe" if held_any else
                     "admitted items are ordinary runs — watch each with status/wait")}


def act_list(_args):
    def _row(r, lock_state):
        st = run_state(r, telemetry=False, lock_state=lock_state)
        if not st:
            return None
        live_failed = _common.failed_run_still_working(r, st, require_running_steps=True)
        row = {"run_id": st["run_id"], "name": st["name"], "status": st["status"],
               "terminal": _common.run_is_terminal(st["status"]) and not live_failed,
               "gate": (st["held_gate"] or {}).get("id"),
               "nodes_done": st["done"], "nodes_skipped": st["skipped"], "nodes_total": st["total"],
               "runner_live": st["runner_live"]}  # A2 one-read law
        if live_failed:
            row["nodes_failed"] = len(st["failed_nodes"])
        if _common.held_run_still_working(r, st):
            row["nodes_running"] = _common.running_step_count(st)
        meta = jload(r / "run.json", {}) or {}
        # #57 census fold (QM digest, #52 pinned vocab — no renames): one field read
        # on the run.json this loop ALREADY loads (zero extra scans). Absent key or
        # null = pre-identity run: counts toward total only. The flag rides as
        # scratch to the LANDED-rows fold below (a dedupe-discarded twin never
        # counts) and is popped there, so no payload key changes.
        row["_dispatched"] = bool(meta.get("dispatched_by"))
        for key in ("lane_key", "team"):
            if key in meta:
                row[key] = meta[key]
        return (st["run_id"], row)

    # The census ritual — roots-merge, iter_run_dirs(reverse=True), the ONE
    # batch runner_lock_states probe (#44, applied to the door census too),
    # est-2ek.1.762 realpath-hygiene, est-1n7gx total-order dedupe and
    # run_summary over the complete census — rides the ONE wfcommon skeleton
    # (exec x221; the dashboard's _scan_runs shares it).
    roots, runs, summary = _common.census_scan(runs_root(), _row)
    dispatched_by_set = 0
    for row in runs:
        if row.pop("_dispatched"):
            dispatched_by_set += 1
    out = {"runs": runs[:50], **summary}
    # est-2ek.1.280: an EMPTY scan is the silent case the multi-profile papercut
    # burned 10h on (profile-scoped tool writes profiles/<p>/workflows while the
    # API globs the canonical root — both answer []). Emit the scanned roots,
    # resolved-first, ONLY when nothing was found; a non-empty payload keeps the
    # golden-solo key set {runs, total, counts(, provenance)} byte-identical.
    if not runs:
        out["roots"] = [str(x) for x in roots]
    # Emitted ONLY when derivable (the F1 identity law): a solo root where no run carries
    # dispatched_by keeps the v1.0.15 key set {runs, total, counts} exactly (golden-solo
    # EMPTY). A root with stamped runs gets provenance:{dispatched_by_set,total}.
    if dispatched_by_set:
        out["provenance"] = {"dispatched_by_set": dispatched_by_set, "total": len(runs)}
    return out

def _knobs_report(always=False):
    """est-sy342.110 (#447): knob truth for the report surfaces — the resolved
    WORKFLOW_MAX_DEPTH, the source that decided it, and the ignored raw value
    when the fallback stands (an invalid value that 'silently reads 3' is the
    exact failure acceptance #1 bans). Fresh per the family law; the invalid
    shape re-reads through the same wfcommon line; the WARN itself prints once per
    process (est-sy342.118 item 3 / FU3 — every status read re-enters the
    reader, and the per-read truth is the `ignored` datum, not a repeated
    stderr line). doctor/version ships this always. `status` ships it
    ONLY when the value is INVALID — the one case where silence would be the
    lie — so a LEGAL override never moves the status wire: test_wait_payload_76
    leg (g) pins the small terminal answer byte-for-byte against origin/main and
    the suite pins this knob at 64 for every case, so shipping on mere presence
    made a historic response differ for any caller who set a legal value."""
    env_raw = (os.environ.get(_common.WORKFLOW_MAX_DEPTH_ENV) or "").strip()
    cap, invalid_raw = _common.workflow_max_depth()
    if not always and invalid_raw is None:
        return None
    k = {"value": cap, "source": "default" if (not env_raw or invalid_raw is not None) else "env"}
    if invalid_raw is not None:
        k["ignored"] = invalid_raw
    return {_common.WORKFLOW_MAX_DEPTH_ENV: k}


def act_doctor_version(args):
    """est-2ek.1.159 version truth: one read, no network — compare the seat's live
    plugin.yaml version against the install.json provenance pack.py stamped at build
    time. drift:true means "fixed upstream, not deployed here" (the 1.0.1-seat vs
    1.1.0-source shape); a missing install.json says null provenance, never an
    invented version. est-opuob one sidecar schema: the same read surfaces
    source_repo — the ORIGIN pack.py stamped ({version, source_commit,
    packaged_at, source_repo} is the whole sidecar, installed with the single
    package copy — one copy, no separate write step). A sidecar predating the
    field still loads: source_repo:null, honest absence, never an invented origin.

    est-sy342.43: the same read now ALSO answers process truth, because FILE
    truth alone lied once — a seat install swapped the files and the verb
    reported the NEW version while the serving process still ran the OLD code.
    Two channels, one payload, both version strings:
      FILE truth (read from disk at CALL time, under plugin_dir, default this
        install's dir): live_version, newest_packaged, source_commit,
        source_repo, drift;
      PROCESS truth (what THIS running door holds IN MEMORY):
        door_version — wfcommon.CODE_VERSION, the version constant this process
          carries (release tests pin it equal to plugin.yaml at each release);
        reload_note — the #509 RELOAD BOUNDARY sentence when the file version
          this reply reports and door_version are BOTH known and differ; ''
          when they agree and '' when the reported file version is unknown —
          never answered by borrowing the serving install's version. Derived
          from the SAME manifest read that produced live_version, never a
          second read of another install; the door's own unknown-key banner
          keeps the serving-install meaning (it passes no file_version). When
          plugin_dir names a directory that is NOT this install's, the note
          names that directory and the restart advice is CONDITIONAL on that
          directory serving the plugin; an unorderable version reads
          "divergent" — the note degrades, it never raises and erases the
          reply's provenance.
        door_matches_disk — live_version == door_version: true or false ONLY
          when both versions are known, null when the selected manifest
          carries no version.
    THE LIMIT, stated honestly: equal version strings do not PROVE equal code.
    main between releases keeps one version across many commits and a dev tree
    carries no install.json, so a same-version dev-tree edit is invisible to
    this verb — it puts two version readings side by side (disk and memory);
    it is not a byte-identity check of the running code."""
    d = Path(args["plugin_dir"]).expanduser() if args.get("plugin_dir") else HERE
    _common.read_faults()   # this call publishes only faults from its own reads
    # est-sy342.43: refuse the path AS GIVEN (main's own first act is this
    # stat), then resolve once, strictly, and derive every path below from
    # that one target. The as-given stat is what catches a broken walk on
    # 3.11/3.12, where resolve(strict=True) collapses `<file>/..` unchecked.
    if not (d / "plugin.yaml").is_file():
        return {"error": f"no plugin.yaml under {d}"}
    try:
        d = d.resolve(strict=True)
    except OSError:
        return {"error": f"no plugin.yaml under {d}"}
    yaml_p, inst_p = d / "plugin.yaml", d / "install.json"
    if not yaml_p.is_file():
        return {"error": f"no plugin.yaml under {d}"}
    live = None
    m = _common.MANIFEST_VERSION_RE.search(yaml_p.read_text(encoding="utf-8", errors="replace"))
    if m:
        live = m.group(1)
    packaged = commit = repo = None
    if inst_p.is_file():
        try:
            rec = json.loads(inst_p.read_text(encoding="utf-8", errors="replace"))
        except (ValueError, OSError) as exc:
            _common._record_read_fault(inst_p, exc)
            rec = {}
        if isinstance(rec, dict):
            packaged = rec.get("version")
            commit = rec.get("source_commit")
            # est-opuob: a legacy three-key sidecar has no source_repo — .get
            # reads it null; the door never fabricates an origin.
            repo = rec.get("source_repo")
    door_v = _common.CODE_VERSION
    # Round 4 (review of 936a7401): the note may not advise a restart of the
    # serving process when this call inspected some OTHER directory's
    # manifest. Boundary-ness is real wherever the two reported strings
    # split; the RESTART advice belongs only to the install that actually
    # serves this process. Round 5: `d` is already the one resolved target
    # bound before the reads, so this comparison and the manifest bytes above
    # are about the same directory by construction.
    _serving = d == HERE
    # Round 3 (operator ruling): process truth is the version constant this
    # module already holds in memory; file truth is the selected manifest's
    # version, read from disk above at call time. Two strings, no import-
    # machinery games — equal strings do not prove equal code (docstring).
    matches = (live == door_v) if (live is not None and door_v) else None
    out = {"live_version": live, "newest_packaged": packaged,
            "source_commit": commit, "source_repo": repo,
            "drift": bool(packaged is not None and live is not None and packaged != live),
            "door_version": door_v,
            # The note derives from `live` — the SAME file-version read this
            # reply reports. An explicit None says the reported version is
            # UNKNOWN, and the sentinel-signature door_reload_note keeps it
            # silent (round-2 review finding 1: None was conflated with
            # "omitted" and borrowed the serving install's version into
            # another manifest's answer). Round 4: serving-ness and the
            # inspected path ride the call so the restart advice is scoped to
            # what this read could actually fix (RED-at-held legs P12a/P11a).
            "reload_note": _common.door_reload_note(
                live, file_is_serving_install=_serving, file_dir=str(d)),
            # null when either side is unknown — no answer, never a
            # fabricated match (round-2 review finding 3: the null fallback
            # is pinned by the unversioned-manifest leg of the focused test).
            "door_matches_disk": matches,
            # est-sy342.110 (#447): the nesting knob, always reported (an
            # invalid override is visible here as {source: default, ignored: …}
            # — the fallback never passes for a setting).
            "knobs": _knobs_report(always=True)}
    _corrupt = _common.read_faults()
    if _corrupt:
        out["corrupt"] = _corrupt
    return out


# The dispatch map DERIVES from ACTION_ARG_KEYS: every verb's handler is `act_<verb>`,
# so there is no second hand-kept verb list to drift against the enum (w1-06).
ACTIONS = {verb: globals()[f"act_{verb}"] for verb in ACTION_ARG_KEYS}

def handle(args, **kwargs):
    _effect_slot = {"effect": "none", "run_id": None}
    _effect_tok = _EFFECT.set(_effect_slot)
    _fault_tok = _common._READ_FAULTS.set(())
    try:
        fn = ACTIONS.get(args.get("action"))
        if not fn:
            return json.dumps({"error": f"unknown action {args.get('action')!r}", "actions": sorted(ACTIONS)})
        bad = _owner_settings_error()   # #42: malformed owner settings fail-closed, never fall back
        if bad:
            return json.dumps(bad)
        bad = _unknown_arg_error(args)  # w2-18: an unknown PARAMETER is refused by name
        if bad:
            return json.dumps(bad)
        # est-sy342.110 (#447): core's registry hands the calling session's id to
        # any **kwargs handler (tools/registry.py signature inspection); the depth
        # join reads it from args._session_id. Injected HERE — inside handle, past
        # the dispatcher's arg validation. When core supplies the kwarg it
        # ALWAYS wins over a `_session_id` in the model's argument object: a
        # workflow child could otherwise paste an owner session id into the
        # private key and defeat the child steer fence (H1). Direct embeds/tests
        # without the kwarg keep passing `_session_id` themselves.
        sid = kwargs.get("session_id")
        if isinstance(sid, str) and sid and isinstance(args, dict):
            args = dict(args, _session_id=sid)
        return json.dumps(fn(args), ensure_ascii=False, default=str)
    except Exception as e:
        import traceback
        out = {"error": f"{type(e).__name__}: {e}", "trace": traceback.format_exc()[-800:],
               # w2-04: only "none" proves no durable effect landed; "landed" and
               # the honest "unknown" both tell the caller to reconcile with
               # status instead of blindly repeating the action.
               "effect": _effect_slot.get("effect") or "unknown"}
        if _effect_slot.get("run_id"):
            out["run_id"] = _effect_slot["run_id"]
        return json.dumps(out)
    finally:
        _common._READ_FAULTS.reset(_fault_tok)
        _EFFECT.reset(_effect_tok)


def _wf_command(raw_args):
    """`/wf` — the library front door. `/wf <name> [note]` supplies the note
    atomically as a launch seed, never as post-launch steering."""
    arg = (raw_args or "").strip()
    # est-kg3y: `library show <name>` is the acceptance spelling of the same discovery.
    if arg.startswith("library show "):
        arg = arg[len("library "):]
    if arg.startswith("show "):
        detail = act_library({"name": arg[5:].strip()})
        if "error" in detail:
            return detail["error"]
        entry = detail["entry"]
        lines = [f"Workflow **{entry['name']}** — required inputs: "
                 + (", ".join(entry.get("params", {})) or "(none)")]
        for k, spec in (entry.get("params") or {}).items():
            line = f"  - {k}"
            if spec.get("desc"):
                line += f": {spec['desc']}"
            if "default" in spec:
                line += f" (suggested default: {spec['default']})"
            else:
                line += " — fill this (empty until supplied)"
            lines.append(line)
        if entry.get("unfilled"):
            lines.append("Fill every empty run_context value, then run "
                         "(the door refuses an empty value by name):")
        lines.append(entry["command"])
        return "\n".join(lines)
    if arg == "orphans":   # PR-4: runs whose owner session died while held at a gate
        return _orphan_watch.render_orphans()
    out = act_library({})
    lib = out["library"]
    quarantined = out.get("quarantined") or []
    if not arg or arg in ("list", "ls"):
        if not lib and not quarantined:
            return ("Workflow library is empty. Shelve one: `workflow save run_id=<run> name=<name>` "
                    "or ask the agent to save a graph it just ran.")
        rows = "\n".join(f"- **{x['name']}** — {x['nodes']} nodes, {x['gates']} gate(s), {x['fanouts']} fan-out(s)"
                          + (" [" + " ".join(x["tags"]) + "]" if x.get("tags") else "")
                          + (f": {x['description']}" if x.get('description') else "") for x in lib)
        # F-2 (#62): a quarantined entry lists with WHY it was refused — visible,
        # never fatal; a clean library never grows these lines (golden bytes).
        rows += ("\n" + "\n".join(f"- **{q['name']}** — refused: {q['reason']}"
                                  for q in quarantined)) if quarantined else ""
        return f"Workflow library:\n{rows}\n\nRun one: `/wf <name> [note for the run]`"
    name, _, note = arg.partition(" ")
    try:
        p = _lib_read(name)   # F1 #14: /wf reaches a pre-fix graph where it was saved
    except ValueError as e:
        return f"{e}"
    if not p.exists():
        names = ", ".join(x["name"] for x in lib) or "(empty)"
        return f"No library graph named `{name}`. Available: {names}"
    # #50: a library file is bare graph or {meta, graph} envelope; the normalizer
    # unwraps either, and the replayable name carries general/ when it applies.
    # F-2 (#62): an unknown shape is QUARANTINED — the operator sees the typed
    # refusal instead of a crash or a deceptive 0-node replay instruction.
    entry = _common.library_entry(jload(p))
    if "graph" not in entry:
        return (f"Library graph `{name}` is refused: {entry.get('invalid', 'invalid: unreadable')}. "
                "Fix or remove the file; the rest of the library stays usable.")
    g = entry["graph"]
    replay_name = _lib_rel_name(p) if p.parent != library_root() else p.stem
    return (f"Replay the shelved workflow **{replay_name}** ({len(g.get('nodes') or [])} nodes)"
            + (f" — operator note: {note}" if note else "") + ".\n"
            f"Agent: call `workflow{{action:\"run\", from:\"{replay_name}\""
            + (f", run_context:{json.dumps(note)}" if note else "")
            + "}`"
            + "; then `wait` and answer held gates as the run's operator. Cards are optional.")

# ---------- est-pz7hm: managed-child tool-boundary steer delivery ----------
# Hermes core refuses session.steer for managed workers (`unsupported_control`),
# so a live managed child cannot be steered through the gateway. The plugin's
# own `transform_tool_result` hook (the one boundary hook that runs inside the
# managed worker process) reads the run's inbox.jsonl for lines addressed to
# EXACTLY this session's identity and appends them to the tool result once, in
# a self-describing OUT-OF-BAND marker. Identity comes from the session row's
# title (`wf:<run>:<node>[:<i>]:<efp>.<nonce>#a<attempt>`) — the same state.db
# join the delete fence uses, because served/managed children carry none of the
# runner's HERMES_WF_* env pins (core drops every HERMES_* name from client_env).
# The line is addressed by act_steer (run_id, node, index, attempt) and recorded
# delivered in events.jsonl with its timestamp; bake/drain skip that id, so it
# never reappears in a later start.
# Cost per tool call after the once-per-process session resolution: ONE stat of
# <run>/inbox.jsonl (no directory scan, no event read unless the file changed).
# est-pz7hm 19:15Z: the managed steer marker is OUR marker, never core's
# OUT-OF-BAND USER marker (never copied: that wrapper carries user authority).
# The runner writes the token minted for this spawn into the worker's own first
# order (its prompt); the marker carries the token and the line id; the hook
# reads that token back from this spawn's prompt and quotes every marker
# lookalike in the tool payload so only the block this hook appends carries the
# exact marker. The token never appears in events, the spawn log, status or
# inbox.jsonl, and it is valid only for the spawn that minted it.
_STEER_MARKER_CLOSE = _common.STEER_MARKER_CLOSE
_STEER_MARKER_LIKE_RE = re.compile(
    r"\[\s*/?\s*(OUT[\s_-]*OF[\s_-]*BAND|WORKFLOW[\s_-]*STEER)", re.IGNORECASE)
_STEER_TOKEN_RE = _common.STEER_TOKEN_RE
_STEER_SESSION_CACHE = {}
_STEER_SESSION_CACHE_CAP = 256
_STEER_INBOX_SIG = {}
_STEER_INBOX_SIG_CAP = 256
_STEER_LINE_ID_RE = re.compile(r"^[0-9a-f]{32}$")


def _steer_spawn_record(run, skey):
    """The node record whose skey equals *skey* (the spawn identity join)."""
    try:
        for p in sorted((Path(run) / "nodes").glob("*.json")):
            try:
                rec = json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                continue
            if isinstance(rec, dict) and rec.get("skey") == skey:
                return rec, p
    except OSError:
        pass
    return None, None


def _steer_record_identity(run, stem):
    """(node_id, index) for record stem *stem* under the run's legal graph ids.

    Aggregate wins (a node literally named `stage.1` owns `stage.1.json`),
    then a fan's ledger name via `fan_item_record_id` (a fans' item record is
    `<full node id>.<decimal index>.json`). Never a blind last-dot split —
    that misread legal dotted-digit node ids as another node's item.
    None when the graph is unreadable or attributes the file to no node."""
    try:
        g = json.loads((Path(run) / "graph.json").read_text(encoding="utf-8"))
    except Exception:
        return None
    nodes = g.get("nodes") if isinstance(g, dict) else None
    if not isinstance(nodes, list):
        return None
    byid = {n["id"]: n for n in nodes
            if isinstance(n, dict) and isinstance(n.get("id"), str)}
    if not byid:
        return None
    if stem in byid:
        return stem, None
    name = f"{stem}.json"
    for nid, n in byid.items():
        if not isinstance(n.get("fanout"), dict):
            continue
        try:
            idx = _common.fan_item_record_id(nid, name)
        except Exception:
            idx = None
        if idx is not None:
            return nid, int(idx)
    return None


def _steer_session_context(session_id):
    """Identity of THIS workflow child: {run, stem, node, index, attempt, title}
    or None. Resolved from the state.db title join and cached (bounded) ONLY on
    a confirmed verdict: a read fault, absent/uncommitted session row or an
    uncommitted spawn record is re-probed at the next tool boundary (never
    cached as a permanent negative). Requires a managed spawn record whose
    launched title equals this session's title — in-process children are
    served by the gateway steer path, never this hook."""
    if not isinstance(session_id, str) or not session_id:
        return None
    if session_id in _STEER_SESSION_CACHE:
        cached = _STEER_SESSION_CACHE[session_id]
        return cached if isinstance(cached, dict) else None
    try:
        title = _common.session_title(session_id)
    except Exception:
        return None                     # read fault: never cache, re-probe next call
    if not isinstance(title, str) or not title:
        return None                     # missing/uncommitted row: re-probe next call
    verdict = None                      # None = unknown, do not cache
    ctx = None
    if not title.startswith("wf:"):
        verdict = False                 # confirmed non-workflow session
    else:
        skey, sep, tail = title.rpartition("#a")
        if not (sep and tail.isdigit()):
            verdict = False             # malformed workflow-shaped title
        else:
            parts = skey.split(":")
            run = None
            if len(parts) >= 4:
                try:
                    run = _common.find_run(_valid_run_id(parts[1]))
                except ValueError:
                    run = None
            if run is not None and (run / "run.json").is_file():
                rec, path = _steer_spawn_record(run, skey)
                if isinstance(rec, dict):
                    if rec.get("managed") is not True:
                        verdict = False     # in-process child: gateway path owns it
                    else:
                        launched = _common._launched_title(rec)
                        if isinstance(launched, str) and launched == title:
                            stem = path.name[:-len(".json")]
                            ident = _steer_record_identity(run, stem)
                            if ident is not None:
                                node_id, index = ident
                                ctx = {"run": run, "stem": stem, "node": node_id,
                                       "index": index, "attempt": int(tail), "title": title,
                                       "record_path": str(path)}
                                verdict = ctx
                        # else: record/title unknown or uncommitted -> re-probe
                # else: spawn record absent/uncommitted -> re-probe
    if verdict is not None:
        if len(_STEER_SESSION_CACHE) >= _STEER_SESSION_CACHE_CAP:
            _STEER_SESSION_CACHE.pop(next(iter(_STEER_SESSION_CACHE)), None)
        _STEER_SESSION_CACHE[session_id] = verdict
    return ctx


def _steer_spawn_token(ctx):
    """The steer token minted for THIS spawn, read back from the worker's own
    first order (the prompt artifact its spawn record names), or None.

    Fail closed: exactly one distinct 32-hex spawn_token in a prompt file inside
    the run dir. The token is never logged, never written into events, the
    spawn log, status or the inbox; the worker's first order is its only
    written home, and a sibling's prompt is never this spawn's token."""
    cached = ctx.get("spawn_token")
    if isinstance(cached, str):
        return cached
    rec_path = ctx.get("record_path")
    try:
        rec = json.loads(Path(str(rec_path)).read_text(encoding="utf-8")) if rec_path else {}
    except Exception:
        return None
    pp = rec.get("prompt_path") if isinstance(rec, dict) else None
    if not isinstance(pp, str) or not pp:
        return None
    try:
        path = Path(pp).resolve()
        path.relative_to(Path(ctx["run"]).resolve())
        text = path.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return None
    found = set(_STEER_TOKEN_RE.findall(text))
    if len(found) != 1:
        return None
    tok = next(iter(found))
    ctx["spawn_token"] = tok
    return tok


def _steer_quote_like(m):
    """Quote one marker lookalike: keep its bracket/slash, add `quoted`, keep
    the marker family its own family (never a user-message wrapper)."""
    s = m.group(0)
    family = "OUT-OF-BAND" if "OUT" in (m.group(1) or "").upper() else "WORKFLOW STEER"
    return "[" + ("/" if "/" in s else "") + "quoted " + family


def _steer_placement_ok():
    """True unless a transform_tool_result registrant ordered ahead of ours can
    outvote our returned string (core adopts the first string). On a swallowed
    placement the hook claims nothing: no steer.delivered, line re-offerable."""
    try:
        if _notice_spool is not None:
            return not _notice_spool.registrant_ordered_ahead(_notice_tool_result)
    except Exception:
        pass
    return True


def _steer_line_matches(msg, ctx):
    """True only for a line addressed to EXACTLY this run, node, index, attempt."""
    if not isinstance(msg, dict) or msg.get("cmd") == "kill":
        return False
    if not isinstance(msg.get("text"), str):
        return False
    if msg.get("node") != ctx["node"]:
        return False
    # H2: exact spawn identity (the launched title carries the per-spawn skey
    # nonce). The `#a<attempt>` tail alone is not unique — a fresh-skey retry
    # starts again at attempt 0.
    if msg.get("spawn_title") != ctx["title"]:
        return False
    rid = msg.get("run_id")
    if rid is not None and rid != ctx["run"].name:
        return False
    li = msg.get("index")
    if isinstance(li, str) and li.isdigit():
        li = int(li)
    if li == "":
        li = None
    ctx_i = ctx["index"]
    if isinstance(ctx_i, str) and ctx_i.isdigit():
        ctx_i = int(ctx_i)
    if "index" in msg:
        if li != ctx_i:
            return False
    elif ctx_i is not None:
        return False
    la = msg.get("attempt")
    if isinstance(la, str) and la.isdigit():
        la = int(la)
    if la != ctx["attempt"]:
        return False
    lid = msg.get("steer_line_id")
    return isinstance(lid, str) and bool(_STEER_LINE_ID_RE.match(lid))


def _steer_target_state(ctx):
    """(live, reason): the spawn record still names this exact running attempt."""
    try:
        rec = json.loads((ctx["run"] / "nodes" / f"{ctx['stem']}.json").read_text(encoding="utf-8"))
    except Exception:
        return False, "node_ended"
    if not isinstance(rec, dict):
        return False, "node_ended"
    if rec.get("status") != "running":
        return False, "node_ended"
    if rec.get("managed") is not True or _common._launched_title(rec) != ctx["title"]:
        return False, "attempt_superseded"
    return True, ""


def _steer_event_ids(run):
    """(delivered ids, not-delivered-reported ids) from events.jsonl."""
    delivered, reported = set(), set()
    try:
        with open(Path(run) / "events.jsonl", encoding="utf-8") as f:
            for line in f:
                if "steer.delivered" not in line and "steer.not_delivered" not in line:
                    continue
                try:
                    ev = json.loads(line)
                except Exception:
                    continue
                if not isinstance(ev, dict):
                    continue
                lid = ev.get("steer_line_id")
                if not isinstance(lid, str) or not _STEER_LINE_ID_RE.match(lid):
                    continue
                if ev.get("event") == "steer.delivered":
                    delivered.add(lid)
                elif ev.get("event") == "steer.not_delivered":
                    reported.add(lid)
    except OSError:
        pass
    return delivered, reported


def _steer_take_lines(ctx, inbox):
    """Claim and mark every new addressed line once; return its texts.

    A per-run advisory flock serializes the claim+event append across any two
    hook invocations of the same attempt; the event (ts = now) is written
    before the text is returned, so a crash can lose a line but never duplicate
    it. A line whose node/attempt has ended is reported `steer.not_delivered`
    and returns no text."""
    lock = None
    try:
        lp = ctx["run"] / "steer" / ".hook.lock"
        lp.parent.mkdir(parents=True, exist_ok=True)
        lock = open(lp, "a+")
        try:
            fcntl.flock(lock, fcntl.LOCK_EX)
        except OSError:
            pass
        try:
            raw = inbox.read_text(encoding="utf-8").splitlines()
        except OSError:
            raw = []
        delivered, reported = _steer_event_ids(ctx["run"])
        cands = []
        seen_ids = set()
        for line in raw:
            if not line.strip():
                continue
            try:
                msg = json.loads(line)
            except Exception:
                continue
            if not _steer_line_matches(msg, ctx):
                continue
            if msg["steer_line_id"] in delivered or msg["steer_line_id"] in reported:
                continue
            if msg["steer_line_id"] in seen_ids:
                # est-ouq67: two identical rows carrying one steer_line_id in
                # the same claim batch are ONE line — hand it over once and
                # log one delivered event (normal writers mint a fresh id).
                continue
            seen_ids.add(msg["steer_line_id"])
            cands.append(msg)
        if not cands:
            return []
        live, why = _steer_target_state(ctx)
        if not live:
            for msg in cands:
                try:
                    _common.append_event(ctx["run"], "steer.not_delivered",
                                         node=ctx["node"], steer_line_id=msg["steer_line_id"],
                                         chars=len(msg.get("text") or ""), index=ctx["index"],
                                         attempt=ctx["attempt"], reason=why)
                except Exception:
                    pass
            return []
        texts = []
        for msg in cands:
            text = msg.get("text") or ""
            try:
                _common.append_event(ctx["run"], "steer.delivered",
                                     node=ctx["node"], chars=len(text),
                                     steer_line_id=msg["steer_line_id"],
                                     index=ctx["index"], attempt=ctx["attempt"],
                                     mechanism="tool-boundary")
            except Exception:
                continue
            texts.append((text, msg["steer_line_id"]))
        return texts
    finally:
        if lock is not None:
            try:
                fcntl.flock(lock, fcntl.LOCK_UN)
            except Exception:
                pass
            try:
                lock.close()
            except Exception:
                pass


def _steer_tool_boundary(result, session_id=None):
    """(`transform_tool_result` body) append addressed inbox lines once, in the
    marked form, and quote marker lookalikes out of the tool's own payload.
    Returns (result_or_new, changed)."""
    if not isinstance(result, str):
        return result, False
    ctx = _steer_session_context(session_id)
    if ctx is None:
        return result, False
    if not _steer_placement_ok():
        # A registrant ordered ahead of ours can outvote this returned string
        # (core adopts the first string). Claim nothing, keep the line
        # re-offerable for the next boundary where our placement is first.
        return result, False
    out = result
    up = out.upper()
    if "BAND" in up or "WORKFLOW" in up:
        out = _STEER_MARKER_LIKE_RE.sub(_steer_quote_like, out)
    inbox = ctx["run"] / "inbox.jsonl"
    try:
        st = os.stat(inbox)
        sig = (st.st_ino, st.st_size, st.st_mtime_ns)
    except OSError:
        return (out, out != result) if out != result else (result, False)
    if _STEER_INBOX_SIG.get(session_id) == sig:
        return (out, True) if out != result else (result, False)
    token = _steer_spawn_token(ctx)
    if not token:
        # Fail closed: without this spawn's own token (its first order) no line
        # is presented as the owner's; the line stays re-offerable and the
        # spawn-end sweep reports it not delivered.
        return (out, True) if out != result else (result, False)
    texts = _steer_take_lines(ctx, inbox)
    if len(_STEER_INBOX_SIG) >= _STEER_INBOX_SIG_CAP:
        _STEER_INBOX_SIG.pop(next(iter(_STEER_INBOX_SIG)), None)
    _STEER_INBOX_SIG[session_id] = sig
    for text, line_id in texts:
        out = out + "\n\n" + _common.steer_marker_open(token, line_id) + "\n" + text + "\n" + _STEER_MARKER_CLOSE
    return (out, True) if out != result else (result, False)


# ---------- est-i9bn0 H: the notice-batch hook surface ----------
# Busy marker, mid-turn digest, turn-end fold, rotation alias. Sync handlers,
# all I/O at hook time, every entry fail-open: None means "leave the payload
# byte-identical" (core keeps the original result/context when a hook returns
# no string). These carry notices, so a notice can never impersonate the user:
# the digest marker names them EVIDENCE (H1) — deliberately not core's
# OUT-OF-BAND USER MESSAGE wrapper, which carries full user authority.

def _notice_turn_start(session_id=None, **_):
    try:
        return _notice_spool.turn_start(session_id)
    except Exception:
        return None


def _notice_turn_end(session_id=None, platform=None, **_):
    try:
        return _notice_spool.turn_end(session_id, platform=platform)
    except Exception:
        return None


def _notice_tool_result(result=None, session_id=None, conversation_id=None, **_):
    changed = False
    try:
        delivered, changed = _steer_tool_boundary(result, session_id)
        if changed:
            result = delivered
    except Exception:
        pass
    try:
        out = _notice_spool.tool_boundary(result, session_id, conversation_id)
    except Exception:
        out = None
    if isinstance(out, str):
        return out
    return result if changed else None


def _notice_rotation(session_id=None, old_session_id=None, new_session_id=None, **_):
    """`on_session_finalize` (H6 lineage): the core pair is session_id /
    old_session_id = the DYING session, `new_session_id` = the successor when
    the boundary is a rotation (/new, gateway/slash_commands_session.py). No
    successor = nothing to alias (shutdown, viewer close). Moves a live busy
    marker with the session, so rotation never fakes idle."""
    try:
        _notice_spool.note_rotation(old_session_id or session_id, new_session_id)
    except Exception:
        pass
    return None


def _notice_compaction(session_id=None, old_session_id=None, **_):
    """`post_compaction` (H6 lineage — the compression case the bead names):
    core fires it once per committed compaction with the LIVE pair —
    session_id = the successor, old_session_id = the predecessor when the
    commit rotated ids (agent/compaction_events.py). The alias lets the spool
    keep matching the owner stamp through the rotation, and moves the busy
    marker mid-conversation so a compression cannot downgrade a busy owner to
    idle."""
    try:
        if old_session_id:
            _notice_spool.note_rotation(old_session_id, session_id)
    except Exception:
        pass
    return None


# ---------- est-sy342.74: lane delete-fence (core pre_tool_call veto) ----------
# 2026-12-08 incident: a lane child ran `rm -rf <worktree>/../../*` and erased the
# operator's state; the prose deletion law refused nothing, so this hook does.
# Workflow-sourced sessions ONLY. The gate is the SESSION, not the process env:
# on the gateway-served route every lane child's tool calls execute inside the
# one gateway process, whose env carries no HERMES_WF_* pins (core
# agent/session_client_env.py binds client env per session and drops HERMES_*
# names), so the hook resolves the session_id core hands it through the same
# title join the metrics path uses — the sessions row titled
# `wf:<run_id>:<node>[:<i>]:<tail>#a<attempt>` — to the run dir and the node's
# own work dir (the writable root). The runner's spawn pins ride as a SECOND
# SOURCE (HERMES_WF_RUN_DIR + HERMES_WRITE_SAFE_ROOT_EXTRA) for CLI-spawned,
# non-gateway children. Anything unresolvable rides: the operator's own session
# is never fenced. IT IS A GUARD, NOT A SANDBOX:
# text-matching over shell prose (subshell-built paths, dynamic dispatch and the
# Python API itself can still erase state), every parse-ambiguous shape fails OPEN,
# and only the shapes the deletion law forbids are refused: a '..' chain, a
# wildcard, a shell variable, or a home-relative target, or a target that resolves
# outside the session's own writable root (lexical containment, no fs truth). A
# `background: true` call is refused by the same law: the flag must not launder
# the incident command past the veto.
# est-sy342.103 (#905 follow-ups) closes the named bypass classes with the SAME
# refusal shape: `cd` moves the frame relative targets resolve against;
# `find -exec rm`, `rsync --delete`, and the execute_code tool (its `code` text
# is scanned like a command) are checked. Classes this guard cannot close
# soundly, NAMED not papered over: a cd that PERSISTS across tool calls lives in
# the core terminal backend and is invisible here (the call's own
# workdir/TERMINAL_CWD remains the spawn-time fallback); python-API deletes
# inside execute_code (os.remove, pathlib .unlink, interpolated rmtree args) and
# os.system/subprocess payloads ride; an exec payload that wraps the verb
# (`find . -exec sh -c 'rm -rf $1' _ {} ;`) rides; rsync remote endpoints are
# read as local paths (false-RIDE, never false-REFUSE); `;` glued to a token is
# not a segment boundary for shlex, so `cd x; rm -rf ../y` can hide the verb;
# the node root is the node's OWN work dir, so an out-of-dir lane-worktree
# `rm -rf` refuses (clean via `git worktree remove <literal path>`); when no
# node record matches the title the root degrades to shape-only checks; and the
# fail-open edges — transient state.db doubt is re-probed not cached, and a
# sessions row in another profile's state.db simply never matches here. Root
# width is a design point: widening it re-opens the 2026-12-08 incident.

_DELETE_FENCE_WRAPPERS = frozenset(("sudo", "doas", "env", "nohup", "time", "command",
                                    "exec", "xargs", "sh", "bash", "zsh", "dash"))
_DELETE_FENCE_SEPS = frozenset(("&&", "||", ";", "|", "(", ")", "&"))
_DELETE_FENCE_EXEC_VERBS = frozenset(("rm", "rmdir", "unlink"))  # find -exec delete class


def _fence_shape_offense(tok):
    """The four named shapes a target may never carry, whatever frame it would
    resolve against (est-sy342.103 B1: the exec-arm placeholder needs the shape
    law without the containment law). Reason string or None."""
    bare = tok.strip("\"'")
    if re.search(r"(^|/)\.\.(/|$)", bare):
        return "'..' chain in target"
    if any(c in tok for c in "*?") or re.search(r"\[[^]]*\]", tok):
        return "wildcard in target"
    if any(c in tok for c in "$`"):
        return "shell variable in target"
    if bare == "~" or bare.startswith("~/"):
        return "home-relative target"
    return None


def _fence_target_offense(tok, cwd, root):
    """The named shapes per target, then lexical containment. Reason string or None.
    `cwd` is the CURRENT frame (None after an untrackable cd, est-sy342.103):
    an absolute target is judged on its own; a relative target with an unknown
    frame cannot be contained and fails OPEN (shape checks still apply)."""
    off = _fence_shape_offense(tok)
    if off:
        return off
    bare = tok.strip("\"'")
    if root:
        if bare.startswith("/"):
            resolved = os.path.normpath(bare)
        elif cwd:
            resolved = os.path.normpath(os.path.join(cwd, bare))
        else:
            return None  # unknown frame: containment undecidable, fail open
        try:
            if os.path.commonpath((resolved, root)) != root:
                return "target resolves outside the lane's own writable root"
        except ValueError:
            return "target resolves outside the lane's own writable root"
    return None


def _fence_cd_frame(cur, args):
    """The cwd frame after a `cd <args>` segment (est-sy342.103): a following
    relative delete target resolves against the cwd the COMMAND set, not the
    spawn-time one. Returns None (unknown frame: containment skipped, shapes
    kept) for dynamic targets and dir-stack forms; a bare `cd` goes to $HOME
    and bash `cd a b` errors leaving the frame unchanged, so both are decided
    without guessing."""
    target, skip = None, False
    for t in args:
        if skip:
            skip = False
            continue
        if t.startswith("-"):
            if t == "-" or re.fullmatch(r"[+-]\d+", t):
                return None            # dirprev / dirpopd: stack state, not lexical
            if t == "-f":
                skip = True            # cd -f PATHENV consumes its operand
            continue
        if target is None:
            target = t
        else:
            return cur                 # too many args: cd errors, frame unchanged
    if target is None:
        return os.path.expanduser("~")
    if any(c in target for c in "$`*?") or re.search(r"\[[^]]*\]", target):
        return None                    # dynamic target: frame undecidable
    bare = target.strip("\"'")
    if bare == "~" or bare.startswith("~/"):
        return os.path.normpath(os.path.expanduser(bare))
    if bare.startswith("/"):
        return os.path.normpath(bare)
    if cur is None:
        return None
    return os.path.normpath(os.path.join(cur, bare))


def _fence_rm_offense(rest, cwd, root):
    past_dd = False
    for t in rest:
        if t in _DELETE_FENCE_SEPS:
            return None
        if t == "--":
            past_dd = True
            continue
        if not past_dd and t.startswith("-") and t != "-":
            continue
        off = _fence_target_offense(t, cwd, root)
        if off:
            return f"{off}: {t}"
    return None


def _fence_find_offense(rest, cwd, root):
    # Only the traversal ROOTS are checked (the positional operands before the
    # first expression flag): -name patterns scope the delete from inside, and
    # their glob chars are not the incident shape. The delete classes are
    # -delete AND -exec/-execdir/-ok/-okdir carrying a delete verb
    # (est-sy342.103): for those the roots are checked too, plus the exec'd
    # rm's literal operands. '{}' (and '{}' embedded in a larger operand) is
    # find's per-match placeholder, NOT a path (B1, HOLD 7557220148): it is
    # never resolved as a target — that lands on the gateway's cwd and false-
    # refuses the ordinary `find <abs in-root> -exec rm {} +`. The containment
    # question for an exec delete is find's own starting points, checked at the
    # bottom of this function (cwd-relative exactly as every other relative
    # target, '.' when none is given); an embedded placeholder keeps its shape
    # check ('{}/../x' still carries a '..' chain). An exec payload that wraps
    # the verb (`find . -exec sh -c 'rm -rf $1' _ {} ;`) is NOT read — guard,
    # not sandbox (section comment).
    paths, has_delete, in_paths = [], False, True
    i = 0
    while i < len(rest):
        t = rest[i]
        if t in _DELETE_FENCE_SEPS:
            break
        if t.startswith("-"):
            in_paths = False
            if t in ("-exec", "-execdir", "-ok", "-okdir"):
                verb = rest[i + 1] if i + 1 < len(rest) else ""
                if os.path.basename(verb) in _DELETE_FENCE_EXEC_VERBS:
                    has_delete = True
                    j, arms = i + 2, []
                    while j < len(rest) and rest[j] not in (";", "+"):
                        if "{" in rest[j]:
                            if rest[j] != "{}":
                                off = _fence_shape_offense(rest[j])
                                if off:
                                    return f"{off}: {rest[j]}"
                        else:
                            arms.append(rest[j])
                        j += 1
                    off = _fence_rm_offense(arms, cwd, root)
                    if off:
                        return off
                    i = j - 1
            else:
                has_delete = has_delete or t == "-delete"
        elif in_paths:
            paths.append(t)
        i += 1
    if not has_delete:
        return None
    for p in paths or ["."]:
        off = _fence_target_offense(p, cwd, root)
        if off:
            return f"{off}: {p}"
    return None


def _fence_rsync_offense(rest, cwd, root):
    # `rsync --delete*` prunes the DESTINATION tree (est-sy342.103): every
    # positional operand is checked like any other target. A remote endpoint
    # (`host:/p`) reads as a local relative path — false-RIDE, never
    # false-REFUSE of a legal in-lane rsync of literal in-root paths.
    seg = []
    for t in rest:
        if t in _DELETE_FENCE_SEPS:
            break
        seg.append(t)
    if not any(t.startswith("--delete") for t in seg):
        return None
    for p in seg:
        if p.startswith("-"):
            continue
        off = _fence_target_offense(p, cwd, root)
        if off:
            return f"{off}: {p}"
    return None


def _fence_repo_top(cwd):
    try:
        p = Path(cwd)
        for cand in (p, *p.parents):
            if (cand / ".git").exists():
                return os.path.normpath(str(cand))
    except Exception:
        pass
    return None


def _fence_git_clean_offense(rest, cwd, root):
    seg = []
    for t in rest:
        if t in _DELETE_FENCE_SEPS:
            break
        seg.append(t)
    if "clean" not in seg:
        return None
    vals, k, after = [], 0, False
    while k < len(seg):
        t = seg[k]
        if t == "clean":
            after = True
        elif t in ("-C", "--git-dir", "--work-tree"):
            if k + 1 < len(seg):
                vals.append(seg[k + 1])
            k += 1
        elif t.startswith("-C") and len(t) > 2:
            vals.append(t[2:])
        elif t.startswith(("--work-tree=", "--git-dir=")):
            vals.append(t.split("=", 1)[1])
        elif after and not t.startswith("-"):
            vals.append(t)  # pathspec
        k += 1
    for v in vals:
        off = _fence_target_offense(v, cwd, root)
        if off:
            return f"{off}: {v}"
    if not vals and root:
        top = _fence_repo_top(cwd)  # a bare `git clean` sweeps the WHOLE repo worktree
        if top is not None and os.path.commonpath((top, root)) != root:
            return ("target resolves outside the lane's own writable root: "
                    f"git clean sweeps the repo at {top}")
    return None


def _fence_rmtree_offense(t, cwd, root):
    m = re.search(r"""rmtree\(\s*['"]?([^'"(),]+)""", t)
    if not m:
        return f"unparseable shutil.rmtree target: {t}"
    v = m.group(1).strip().strip("\"'")
    if "{" in v or re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)*", v):
        return f"variable target: {v}"
    off = _fence_target_offense(v, cwd, root)
    return f"{off}: {v}" if off else None


def _fence_scan(toks, cwd, root, depth):
    import shlex
    pos, in_wr = True, False
    cur = cwd  # cd-tracked frame targets resolve against (est-sy342.103)
    for i, t in enumerate(toks):
        if "rmtree(" in t:  # distinctive enough to check at any position (python payloads)
            off = _fence_rmtree_offense(t, cur, root)
            if off:
                return off
        if t in _DELETE_FENCE_SEPS:
            pos, in_wr = True, False
            continue
        if not pos:
            continue
        base = os.path.basename(t)
        if base == "rm":
            off = _fence_rm_offense(toks[i + 1:], cur, root)
        elif base == "find":
            off = _fence_find_offense(toks[i + 1:], cur, root)
        elif base == "rsync":
            off = _fence_rsync_offense(toks[i + 1:], cur, root)
        elif base == "git":
            off = _fence_git_clean_offense(toks[i + 1:], cur, root)
        elif base == "cd":  # frame moves; `cd` itself deletes nothing
            off = None
            arms, j = [], i + 1
            while j < len(toks) and toks[j] not in _DELETE_FENCE_SEPS:
                arms.append(toks[j])
                j += 1
            cur = _fence_cd_frame(cur, arms)
        elif depth > 0 and (" " in t or ";" in t or "\t" in t):
            try:  # compound payload (`sh -c '…'`, `python3 -c '…'`): one level in
                inner = shlex.split(t)
            except ValueError:
                inner = t.split()
            off = _fence_scan(inner, cur, root, depth - 1) if inner else None
        else:
            off = None
        if off:
            return off
        if base in _DELETE_FENCE_WRAPPERS:
            in_wr, pos = True, True
        elif in_wr and t.startswith("-") and t != "-":
            pos = True  # a flag riding the wrapper chain keeps the next verb a candidate
        else:
            pos, in_wr = False, False
    return None


# session_id -> resolved writable root ("" = workflow session, shape-only gating)
# | False = rides (a cached non-workflow / unresolvable identity). Every pre_tool_
# call in EVERY session of a long-lived gateway reaches this dict, so misses are
# cached too and the table is BOUNDED: the oldest entry is dropped past the cap.
# A stale positive is only possible for a session renamed to a wf: title mid-life
# (a workflow child's title is minted at spawn; a rotation mints a fresh id the
# hook resolves again) — the worst case rides, never a false refuse.
_FENCE_SESSION_ROOTS = {}
_FENCE_SESSION_CACHE_CAP = 256
_FENCE_SAFE_SEG_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")


def _fence_node_work_root(run, skey, node_seg):
    """The node's own writable dir inside a run dir. THE source is the committed
    node record whose `skey` equals the title's skey (the same join the metrics
    path keys on): the record's file name stem IS the work-dir name, `<node>[.<i>]`
    (wf.py child_work_dir), so fan-out items and title-budget aliases resolve. The
    literal node segment whose work dir exists is the fallback for a run dir whose
    records are torn. '' = run found, root not derived (shape-only gating)."""
    try:
        for p in sorted((run / "nodes").glob("*.json")):
            try:
                rec = json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                continue
            if isinstance(rec, dict) and rec.get("skey") == skey:
                stem = p.name[:-len(".json")]
                if _FENCE_SAFE_SEG_RE.fullmatch(stem):
                    d = run / "work" / stem
                    if d.is_dir():
                        return str(d)
                return ""
    except Exception:
        pass
    if _FENCE_SAFE_SEG_RE.fullmatch(node_seg or ""):
        d = run / "work" / node_seg
        if d.is_dir():
            return str(d)
    return ""


def _fence_session_root(session_id):
    """The served-route gate (operator ruling 2026-12-09): resolve the hook's
    session_id to the workflow child's writable root — the sessions row's title
    `wf:<run_id>:<node>[:<i>]:<tail>#a<attempt>` (the metrics title join) -> run
    dir via find_run (run.json must exist) -> node work dir via _fence_node_work_
    root. Returns the root ('' = shape-only gating) or None to RIDE: no/bad id,
    no db, no row, non-wf title, unknown run id, no run dir — the operator's own
    session is never fenced, and transient db doubt is NOT cached (probed again
    on the next call)."""
    if not isinstance(session_id, str) or not session_id:
        return None
    if session_id in _FENCE_SESSION_ROOTS:
        v = _FENCE_SESSION_ROOTS[session_id]
        return None if v is False else v
    v = False          # False = rides (cached); None = transient doubt (not cached)
    try:
        title = _common.session_title(session_id)   # the ONE state.db door
        if isinstance(title, str) and title.startswith("wf:"):
            skey = title.split("#a", 1)[0]   # metrics' own key split
            parts = skey.split(":")
            if len(parts) >= 4:              # wf, run, node, at least one tail segment
                try:
                    run = _common.find_run(_valid_run_id(parts[1]))
                    v = (_fence_node_work_root(run, skey, parts[2])
                         if (run / "run.json").is_file() else False)
                except ValueError:           # a title segment no run id can be
                    v = False
        else:
            v = False
    except Exception:
        v = None
    if v is None:
        return None
    if len(_FENCE_SESSION_ROOTS) >= _FENCE_SESSION_CACHE_CAP:
        _FENCE_SESSION_ROOTS.pop(next(iter(_FENCE_SESSION_ROOTS)), None)
    _FENCE_SESSION_ROOTS[session_id] = v
    return None if v is False else v


def _lane_delete_fence_verdict(tool_name=None, args=None, session_id=None, **_):
    """Core `pre_tool_call` veto ({"action":"block","message":…} refuses; anything
    else, incl. None, lets the call ride — core's contract). See the section
    comment: workflow children only, guard not sandbox, fail-open on any doubt.
    Two tools carry a delete surface (est-sy342.103): `terminal` (its `command`)
    and `execute_code` (its `code` text, scanned with the same tokenizer)."""
    try:
        root = _fence_session_root(session_id)
        if root is None:
            if not os.environ.get("HERMES_WF_RUN_DIR"):
                return None      # second source: a CLI-spawned (non-gateway) child
            root = os.environ.get("HERMES_WRITE_SAFE_ROOT_EXTRA") or ""
        if not isinstance(args, dict):
            return None
        if tool_name == "terminal":
            text = args.get("command")
        elif tool_name == "execute_code":
            text = args.get("code")
        else:
            return None
        if not isinstance(text, str) or not text.strip():
            return None
        root = os.path.normpath(root) if root else ""
        cwd = os.path.normpath(str(args.get("workdir") or os.environ.get("TERMINAL_CWD")
                                or os.getcwd()))
        import shlex
        try:
            toks = shlex.split(text)
        except ValueError:
            toks = text.split()  # unbalanced quotes: naive split still shape-checks
        offense = _fence_scan(toks, cwd, root, 1)
        if not offense:
            return None
        return {"action": "block",
                "message": ("lane delete-fence: refused — " + offense
                            + ". A workflow child may delete only literal paths inside its own "
                              "writable root"
                            + (" (" + root + ")" if root else " (no root pinned: shape checks only)")
                            + " — no '..' chains, wildcards, shell variables, or home-relative "
                              "targets; rm, git clean, find -delete, find -exec rm, "
                              "rsync --delete and shutil.rmtree are all checked, in terminal "
                              "commands and execute_code payloads. List the directory first, "
                              "then delete exact paths. "
                              "This is a text-matching guard, not a sandbox.")}
    except Exception:
        return None


# ---------- est-o6h56: read-only node surface (core pre_tool_call veto) ----------
# An agent node declaring `read_only: true` spawns with the read/search surface
# ONLY (wfcommon.READ_ONLY_TOOLS — one definition, stated to the child in its
# prompt too). Enforcement rides the same pre_tool_call hook as the delete fence
# and resolves the node the same way: a gateway-served child by its sessions-row
# title (wf:<run>:<node>...), a CLI-spawned child by the runner's own
# HERMES_WF_RUN_DIR + HERMES_WF_STEER_NODE pins. The node's committed definition
# is read from <run>/graph.json; a tool call whose name is not in the frozen
# read/search set is refused with a typed block message instead of running.
# Non-workflow sessions and nodes without the flag are untouched; an
# unresolvable session rides (the operator is never fenced) and an unreadable
# graph rides (the same fail-open doubt law as the delete fence — the door
# refuses a profile-delegated read_only node whose target cannot load this
# plugin, wfcommon.read_only_profile_errors). IT IS A GUARD AT THE TOOL LAYER,
# not a sandbox: a tool that is absent/denied in core never reaches here, and
# anything this plugin does not see (a second plugin's hook, an in-process
# caller) is outside it.
def _read_only_node_flag(run, node_id):
    """True/False when the committed graph names the node; None when unreadable."""
    try:
        g = json.loads((Path(run) / "graph.json").read_text(encoding="utf-8"))
    except Exception:
        return None
    for n in g.get("nodes") or []:
        if isinstance(n, dict) and n.get("id") == node_id:
            return n.get("read_only") is True
    return None


def _read_only_fence_verdict(tool_name=None, args=None, session_id=None, **_):
    """Core `pre_tool_call` veto for read_only nodes: {"action":"block", ...} or None."""
    try:
        if not isinstance(tool_name, str) or not tool_name:
            return None
        root = _fence_session_root(session_id)
        if root is None:
            # second source: a CLI-spawned (non-gateway) child carries the pins
            rd = os.environ.get("HERMES_WF_RUN_DIR")
            nid = os.environ.get("HERMES_WF_STEER_NODE")
            if not rd or not nid:
                return None
            run, node_id = Path(rd), str(nid)
        else:
            ctx = _fence_meter_context(session_id)
            if ctx is None:
                return None
            run, _stem, node_id, _index, _attempt = ctx
        if _read_only_node_flag(run, node_id) is not True:
            return None
        if tool_name in _common.READ_ONLY_TOOLS:
            return None
        return {"action": "block",
                "message": ("read-only node: refused — tool " + repr(tool_name)
                            + " is not on the read-only surface (read_only: true on node "
                            + repr(str(node_id)) + "). Allowed tools: "
                            + ", ".join(sorted(_common.READ_ONLY_TOOLS))
                            + ". Report findings; make no edits and run no mutating commands.")}
    except Exception:
        return None


# ---------- est-5k3dv.1.3 S3: the canary write fence ----------
# A report-only leg BESIDE the delete fence, always on for workflow children: when a
# file-writing tool call names an ABSOLUTE target outside the child's own node
# directory <run>/work/<node>[.<i>], one `fence` row is appended to that node's meter
# file and the call proceeds. It never refuses, needs no flag, config key or graph
# key, and records the target CLASS only — never a path, file name or argument value.
# The file-writing tools are the core's own FILE_MUTATING_TOOL_NAMES (write_file,
# patch), whose target is one `path` argument. Writes made through terminal commands
# or execute_code payloads are NOT covered by this leg (their target is prose, not an
# argument); that gap is named, not papered over. Bounds: a meter file already larger
# than METER_FENCE_MAX_BYTES takes no row (one stat decides); any failure anywhere in
# this leg is swallowed and the tool call proceeds exactly as it would without it.
_FENCE_METER_TOOLS = frozenset(("write_file", "patch"))


def _fence_meter_context(session_id):
    """(run, stem, node_id, index, attempt) for the calling workflow child, or None.
    Session-only (the state.db title join the delete fence already uses): the title
    is `wf:<run>:<node>[:<i>]:<efp>.<nonce>#a<attempt>`, the record whose `skey`
    equals it names the node's stem, and the skey's own parts answer node/index/attempt
    when no record matches (torn run dir). Never raises."""
    try:
        if not isinstance(session_id, str) or not session_id:
            return None
        title = _common.session_title(session_id)
        if not isinstance(title, str) or not title.startswith("wf:"):
            return None
        skey, _, tail = title.partition("#a")
        attempt = int(tail) if tail.isdigit() else 0
        parts = skey.split(":")
        if len(parts) < 4:
            return None
        try:
            run = _common.find_run(_valid_run_id(parts[1]))
        except ValueError:
            return None
        if not (run / "run.json").is_file():
            return None
        stem = None
        try:
            for p in sorted((run / "nodes").glob("*.json")):
                try:
                    rec = json.loads(p.read_text(encoding="utf-8"))
                except Exception:
                    continue
                if isinstance(rec, dict) and rec.get("skey") == skey:
                    stem = p.name[:-len(".json")]
                    break
        except OSError:
            pass
        if stem is not None:
            node_id, index = stem, None
            base, dot, idx = stem.rpartition(".")
            if dot and idx.isdigit():
                node_id, index = base, int(idx)
            return run, stem, node_id, index, attempt
        node_seg = parts[2]
        if not _FENCE_SAFE_SEG_RE.fullmatch(node_seg or ""):
            return None
        index = int(parts[3]) if len(parts) >= 5 and parts[3].isdigit() else None
        stem = f"{node_seg}.{index}" if index is not None else node_seg
        return run, stem, node_seg, index, attempt
    except Exception:
        return None


def _fence_meter_class(target, node_root, run):
    """Where an ABSOLUTE target lies, as the fence row contract names the classes:
    numbered_root | work_other | run_other | runs_other | scratch | home_other |
    outside. None = inside the node's own directory (no row)."""
    t = os.path.normpath(target)
    nr = os.path.normpath(node_root) if node_root else ""
    if nr and (t == nr or t.startswith(nr + os.sep)):
        return None
    home = os.path.normpath(str(_common.hermes_root()))
    work = os.path.join(home, "work")
    runs = os.path.normpath(str(_common.runs_root()))
    if t == work or t.startswith(work + os.sep):
        rel = t[len(work) + 1:] if t != work else ""
        first = rel.split(os.sep, 1)[0] if rel else ""
        if first.startswith("living") or first.startswith("drain-"):
            return "numbered_root"
        return "work_other"
    rr = os.path.normpath(str(run))
    if t == rr or t.startswith(rr + os.sep):
        return "run_other"
    if t == runs or t.startswith(runs + os.sep):
        return "runs_other"
    scratch = os.path.join(home, "cache", "scratch")
    if t == scratch or t.startswith(scratch + os.sep):
        return "scratch"
    if t == home or t.startswith(home + os.sep):
        return "home_other"
    return "outside"


def _lane_meter_write_fence(tool_name, args, session_id):
    """The report-only fence leg's whole body. Appends ONE `fence` row when a
    file-writing call names an absolute target outside the node directory; never
    refuses, never raises, and writes nothing for a relative or in-root target."""
    if tool_name not in _FENCE_METER_TOOLS or not isinstance(args, dict):
        return
    target = args.get("path")
    if not isinstance(target, str) or not target.startswith("/"):
        return
    ctx = _fence_meter_context(session_id)
    if ctx is None:
        return
    run, stem, node_id, index, attempt = ctx
    node_root = os.path.join(str(run), "work", stem)
    cls = _fence_meter_class(target, node_root, run)
    if cls is None:
        return
    try:
        if os.stat(str(_common.meter_path(run, stem))).st_size > _common.METER_FENCE_MAX_BYTES:
            return                          # one stat decides; over the cap: no row
    except OSError:
        pass
    row = {"v": _common.METER_ROW_VERSION, "kind": "fence", "run_id": run.name,
           "node_id": str(node_id), "index": index, "attempt": int(attempt),
           "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "owner": _common.meter_owner(run), "free_bytes": None,
           "tool": tool_name, "would_refuse": True, "target_class": cls}
    _common.meter_append(run, stem, row)


_INBOX_FENCE_SESSION_RUNS = {}
_INBOX_FENCE_CACHE_CAP = 256
_INBOX_CONTROL_NAMES = ("inbox.jsonl", "events.jsonl")
_INBOX_CTRL_MENTION_RE = re.compile(r"(?<![A-Za-z0-9_.-])(?:[A-Za-z0-9_./-]*/)?(?:inbox|events)\.jsonl")
_INBOX_WRITE_HINT_RE = re.compile(
    r"(>>?|\btee\b|\bcp\b|\bmv\b|\binstall\b|\bdd\b|\btruncate\b|\bopen\s*\(|"
    r"write_text|write_bytes|\.write\s*\(|record_io|\bappend\b|\bshutil\b|"
    r"\brename\b|\bunlink\b|\brm\b|\bsed\b[^\n]*\s-i)", re.IGNORECASE)


def _inbox_fence_session_run(session_id):
    """Run dir of THIS workflow child, or None to ride. Mirrors the delete
    fence's cached state.db title join (never caches transient db doubt)."""
    if not isinstance(session_id, str) or not session_id:
        return None
    if session_id in _INBOX_FENCE_SESSION_RUNS:
        v = _INBOX_FENCE_SESSION_RUNS[session_id]
        return None if v is False else v
    v = False
    try:
        title = _common.session_title(session_id)
        if isinstance(title, str) and title.startswith("wf:"):
            skey = title.split("#a", 1)[0]
            parts = skey.split(":")
            if len(parts) >= 4:
                try:
                    run = _common.find_run(_valid_run_id(parts[1]))
                    if (run / "run.json").is_file():
                        v = str(run)
                except ValueError:
                    v = False
        else:
            v = False
    except Exception:
        v = None
    if v is None:
        return None
    if len(_INBOX_FENCE_SESSION_RUNS) >= _INBOX_FENCE_CACHE_CAP:
        _INBOX_FENCE_SESSION_RUNS.pop(next(iter(_INBOX_FENCE_SESSION_RUNS)), None)
    _INBOX_FENCE_SESSION_RUNS[session_id] = v
    return None if v is False else v


def _inbox_control_target(path, run_root, workdir=None):
    """True when *path* names a run's inbox.jsonl or events.jsonl (own run or
    another run dir under the runs root — a sibling may not inject either)."""
    if not isinstance(path, str) or not path.strip():
        return False
    try:
        if os.path.isabs(path):
            norm = os.path.normpath(path)
        else:
            cwd = workdir or os.environ.get("TERMINAL_CWD") or os.getcwd()
            norm = os.path.normpath(os.path.join(str(cwd), path))
    except Exception:
        return False
    base = os.path.basename(norm)
    if base not in _INBOX_CONTROL_NAMES:
        return False
    try:
        rr = os.path.normpath(os.path.abspath(str(run_root)))
        if norm == os.path.join(rr, base):
            return True
        runs_root = os.path.normpath(os.path.abspath(str(_common.runs_root())))
        if norm.startswith(runs_root + os.sep):
            parent = os.path.dirname(norm)
            if os.path.isfile(os.path.join(parent, "run.json")):
                return True
    except Exception:
        pass
    return False


def _lane_inbox_fence_verdict(tool_name=None, args=None, session_id=None, **_):
    """Core `pre_tool_call` veto (est-pz7hm F6): a workflow child may not write
    the run's inbox.jsonl or events.jsonl. Steer lines in the inbox are labeled
    as owner messages by the managed-steer hook and events are the runner's
    ledger; a child (or a fan-out sibling) writing those bytes could forge
    owner provenance. Guard at the tool layer — text-matching, not a sandbox;
    fail-open on any doubt. Covers write_file/patch targets and write-shaped
    terminal/execute_code payloads naming the control files."""
    try:
        if not isinstance(args, dict):
            return None
        if tool_name in _FENCE_METER_TOOLS:
            run_root = _inbox_fence_session_run(session_id)
            if run_root is None:
                rd = os.environ.get("HERMES_WF_RUN_DIR")
                if not rd:
                    return None
                run_root = rd
            if _inbox_control_target(args.get("path"), run_root,
                                      args.get("workdir") or args.get("cwd")):
                return {"action": "block",
                        "message": ("lane inbox-fence: refused — a workflow child may not write "
                                    "the run's inbox.jsonl or events.jsonl (steering lines and "
                                    "run events are the owner/runner record; use the `workflow` "
                                    "tool's inbox action for child steering).")}
            return None
        if tool_name == "terminal":
            text = args.get("command")
        elif tool_name == "execute_code":
            text = args.get("code")
        else:
            return None
        if not isinstance(text, str) or not text.strip():
            return None
        if not _INBOX_CTRL_MENTION_RE.search(text):
            return None
        run_root = _inbox_fence_session_run(session_id)
        if run_root is None:
            rd = os.environ.get("HERMES_WF_RUN_DIR")
            if not rd:
                return None
            run_root = rd
        workdir = args.get("workdir")
        # Target-token scan is NOT enough by itself: reading the run's events is
        # allowed; only a write-shaped payload naming the control files is refused.
        if _INBOX_WRITE_HINT_RE.search(text):
            if tool_name == "terminal":
                import shlex
                try:
                    toks = shlex.split(text)
                except ValueError:
                    toks = text.split()
                for tok in toks:
                    cand = tok.strip("'\"()[]{},;")
                    for ch in "<>|&":
                        cand = cand.lstrip(ch)
                    if cand and _inbox_control_target(cand, run_root, workdir):
                        return {"action": "block",
                                "message": ("lane inbox-fence: refused — a workflow child may not "
                                            "write the run's inbox.jsonl or events.jsonl.")}
            return {"action": "block",
                    "message": ("lane inbox-fence: refused — a workflow child may not write "
                                "the run's inbox.jsonl or events.jsonl (steering lines and run "
                                "events are the owner/runner record; use the `workflow` tool's "
                                "inbox action for child steering).")}
    except Exception:
        return None
    return None


def _lane_delete_fence(tool_name=None, args=None, session_id=None, **_):
    """Core `pre_tool_call` hook: the read-only veto FIRST (a read_only node's tool
    surface), then the inbox write fence, then the delete-fence verdict, then the
    report-only write fence leg BESIDE it (est-5k3dv.1.3). The fence leg is
    wrapped: an exception inside it changes nothing about the call or the verdict."""
    ro = _read_only_fence_verdict(tool_name=tool_name, args=args, session_id=session_id)
    if ro is not None:
        return ro
    ib = _lane_inbox_fence_verdict(tool_name=tool_name, args=args, session_id=session_id)
    if ib is not None:
        return ib
    verdict = _lane_delete_fence_verdict(tool_name=tool_name, args=args, session_id=session_id)
    try:
        _lane_meter_write_fence(tool_name, args, session_id)
    except Exception:
        pass
    return verdict


def _hook_surface():
    """THE plugin's hook surface: (name, handler) pairs. One source for both the
    register() gate below and the structural test's expected count
    (tests/test_sprint101_D-surface.py) — the count law says count from config,
    never a literal. `on_session_finalize` appears twice ON PURPOSE (orphan
    observers + notice rotation alias): core keeps callbacks per hook, and the
    allow-list intersection is name-based, so both ride the same gate. The
    `pre_tool_call` pair is the est-sy342.74 lane delete-fence (bypass
    classes closed at est-sy342.103: cd-tracked frames, find -exec rm,
    rsync --delete, execute_code) plus the est-o6h56 read-only node veto
    (a node with read_only:true may call only wfcommon.READ_ONLY_TOOLS): it self-gates on
    the session's workflow identity (the state.db title join; the runner's spawn
    pins ride as a second source), so non-workflow processes pay one cached dict
    read."""
    return (("pre_tool_call", _lane_delete_fence),
            ("transform_tool_result", _notice_tool_result),
            ("pre_llm_call", _notice_turn_start),
            ("post_llm_call", _notice_turn_end),
            ("on_session_finalize", _notice_rotation),
            ("post_compaction", _notice_compaction)) + tuple(_orphan_watch.HOOKS.items())

# The notice hooks whose registration is coupled: the stamper only makes the spool
# safe to defer, and the drains are what surfaces a deferred notice again. Names
# here must be in _HOOKS or the pairing silently never fires.
_NOTICE_STAMP_HOOKS = ("pre_llm_call",)
_NOTICE_DRAIN_HOOKS = ("transform_tool_result", "post_llm_call")


def _hook_allowlist():
    """Hook NAMES this process may register: settings.enabled_hooks when the
    operator set it. UNSET returns the shipped surface unchanged (byte-
    identical); a LIST returns the surface INTERSECTED with it; anything
    malformed returns NOTHING — fail-closed: a broken allow-list never silently
    widens (or keeps) the hook surface.

    One narrowing applies to the INTERSECTION, not just per hook: a config that
    keeps the notice stamper (`pre_llm_call`) but excludes every notice drain
    (`transform_tool_result`, `post_llm_call`) drops the stamper too. The stamper is
    what makes the spool safe to defer; the drains are what surfaces a deferred
    notice again, so a marker with no reader strands every notice for that owner
    until `MARKER_TTL_S` ages it out (#893 FU5). The stamper/drain pairing is
    already per-unit inside `_hook_surface`, so applying it to the intersection adds
    no new rule — and dropping the stamper degrades to today's wake path, which
    never strands."""
    try:
        raw = _common.owner_setting("enabled_hooks")
    except Exception:
        return []
    if raw is None:
        return [h for h, _f in _hook_surface()]
    if not isinstance(raw, list) or not all(isinstance(x, str) and x for x in raw):
        return []
    kept = [h for h, _f in _hook_surface() if h in raw]
    if any(h in kept for h in _NOTICE_STAMP_HOOKS) and \
            not any(h in kept for h in _NOTICE_DRAIN_HOOKS):
        kept = [h for h in kept if h not in _NOTICE_STAMP_HOOKS]
    return kept

def register(ctx):
    # Core v0.21.5 runs import + register() on a deadline worker
    # (plugins.load_timeout_seconds, default 10s); on overrun it calls
    # ctx._abandon_load() and every later register_* is silently ignored.
    # Keep this body cheap and non-blocking: measured ~0.1s import, register()
    # < 1ms — two cached config reads (model_tiers, enabled_hooks) and in-memory
    # registrations, no subprocess/network/run-dir scan (every spec-loaded
    # module's exec is defs only; its I/O runs at hook time). Never pass
    # override=True to register_tool: it is operator-gated
    # (PluginToolOverrideError). Pinned by tests/test_hook_abandon_safety.py.
    global _CTX
    _CTX = ctx
    ctx.register_skill("workflow", HERE / "SKILL.md", description="Run and orchestrate agent workflows.")
    tiers = model_tiers()
    if tiers:
        WORKFLOW_PARAMS["properties"]["graph"]["description"] += (
            " node.model: a literal model id OR one of the owner's tiers " + json.dumps(tiers) +
            " — pick per node by how hard the step is. "
            "Unset = seat default. run echoes the resolved {node: model} table.")
    ctx.register_tool(name="workflow", toolset="workflows", schema=WORKFLOW_SCHEMA, handler=handle)
    # STRUCTURAL LAW (P1): every hook registration flows through register() gated
    # by the owner's allow-list, the live count FROM CONFIG never a literal. SLIM-30
    # retired every quoted register_hook site here: the surface rides the loop below.
    _hooks = _hook_allowlist()
    # PR-4 orphan-held observers (default-on advisory, owner setting
    # `orphan_watch: false` disables; all I/O at hook time, fail-open) and the
    # est-i9bn0 notice-batch surface (busy marker, mid-turn digest, turn-end
    # fold, lineage aliases via post_compaction + on_session_finalize —
    # notice_spool.py) ride here: a core without the hook just ignores.
    # Folded under the allow-list law at the P1 rebase: ONE variable-named loop over
    # the surface ON PURPOSE — the plugin still runs on the requires_hermes
    # floor core (v2026.9.21), which predates some of these hook names, so a quoted
    # literal here would make the upstream drift probe RED there; the loop's gate
    # is pinned by tests/test_sprint101_D-surface.py.
    for _hook, _fn in _hook_surface():
        if _hook in _hooks:
            try:
                ctx.register_hook(_hook, _fn)
                if _hook == "transform_tool_result" and _notice_spool is not None:
                    # est-sy342.132 FU-3: hand the spool the exact callback THIS
                    # process placed, so the re-offer rule keys on registrant
                    # ORDER (a callback after ours can never swallow ours);
                    # unbound (a floor core) it keeps the presence fallback.
                    _notice_spool.bind_own_registrant(_fn)
            except Exception:
                pass

    # Child telemetry (est-wqml6): DEFAULT OFF BY ENVIRONMENT, not by config.
    # The two stock hooks it consumes (post_api_request, post_tool_call) are
    # registered ONLY where the runner's spawn pins HERMES_WF_TELEMETRY +
    # HERMES_WF_RUN_DIR, i.e. inside workflow children. Gateway, door, and
    # interactive processes carry neither pin and pay zero (the gate IS the
    # env var, which doubles as the settle join key). Channel law, sidecar
    # schema, and fail-open rule: node_telemetry.py (the docstring is its man
    # page). Cost: one module exec (defs only) + two os.environ reads.
    try:
        _node_telemetry = _common.load_sibling(HERE / "node_telemetry.py",
                                               "_hermes_workflows_node_telemetry")
        if _node_telemetry is None:
            raise RuntimeError("node_telemetry.py not loadable")
        _node_telemetry.register_observer_hooks(ctx)
    except Exception:
        pass  # fail-open: telemetry absent, plugin intact

    ctx.register_command("wf", _wf_command, description="Workflow library: `/wf` lists, `/wf <name> [note]` replays a shelved graph",
                         args_hint="[name] [note]", argument_mode="text")
