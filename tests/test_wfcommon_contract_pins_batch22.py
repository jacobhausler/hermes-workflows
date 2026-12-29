"""est-a013d sweep-c batch-22: direct contract pins for five one-ref helpers at
cb70bea0: `wfcommon.env_flag`, `wfcommon.hermes_root`, `wfcommon.norm_tags`,
`wfcommon.is_prune_skip` and `wfcommon.latest_stop_event`.

Measured in the 280-public-function census of wfcommon.py vs tests/: 0 zero-ref
at cb70bea0 (batch-21 pinned the last three), so this batch pins the lowest
one-ref candidates env_flag and hermes_root plus three further one-ref helpers
(norm_tags, is_prune_skip, latest_stop_event).

Pins: env_flag is the ONE process-environment boolean read — an absent key
answers the default, a string is stripped/lowercased and is false only in
FLAG_FALSEY (0/false/no/off/empty), any non-string is plain bool(); an explicit
environ mapping wins over os.environ. hermes_root returns the canonical root
for a given home: `home.parent.parent` when the home is a named profile home
(`<root>/profiles/<name>`), the home itself otherwise, always as a Path; an
explicit home (str or Path) wins and None reads hermes_home(). norm_tags is
fail-closed: a list of 1..TAGS_MAX tokens, each a lowercase flat token or a
faceted `facet:value` with one ':' and an allowed facet — trimmed/lowered, dups
collapsed in first-seen order, and anything else returns (None, error).
is_prune_skip is True only for a committed status=skipped receipt that is one
of the three prune shapes (no output, gate `when`-false `gate: skipped`, or a
cascade `skipped: all deps pruned`); an `on_fail: skip` catch never matches and
a status other than skipped is always False. latest_stop_event returns the
newest run.stopped row since the last exec_boundary row — trailing non-boundary
rows (steer.queued, run.done) do not erase it, an exec boundary (run.started,
run.resumed, graph.reloaded, gate.released) does, run.partial is not a
verdict_stop, garbled/non-dict lines are skipped, and the events_bytes snapshot
wins over the file read and is scanned only in its last _EVENTS_TAIL_WINDOW
bytes.

Notice lives here, not in AGENTS.md: the docs hint-cap (test_docs_hint_cap_73c)
caps that file at 32,000 chars and any addition is born-red. Batch-21 house
shape, batch-3..21 precedent. Stdlib, serial, auto-discovered by
scripts/suite.py; zero production lines touched.
"""
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + "/..")
import wfcommon as W

fails = 0


def check(label, cond):
    global fails
    print(("PASS " if cond else "FAIL ") + label)
    fails += 0 if cond else 1


_TMP = tempfile.mkdtemp(prefix="wfb22-")
_ENV_KEY = "WFB22_ENV_FLAG_PROBE"
_saved_env = os.environ.get(_ENV_KEY)
_saved_home_fn = W.hermes_home


def _restore_env():
    if _saved_env is None:
        os.environ.pop(_ENV_KEY, None)
    else:
        os.environ[_ENV_KEY] = _saved_env


def _rows_bytes(rows):
    return b"\n".join(json.dumps(r).encode() for r in rows) + b"\n"


try:
    # ---- env_flag ---------------------------------------------------------
    check("env_flag: missing key answers the default (False and True)",
          W.env_flag("MISSING", environ={}) is False
          and W.env_flag("MISSING", default=True, environ={}) is True)
    check("env_flag: truthy strings (strip/lower) answer True",
          all(W.env_flag("X", environ={"X": v}) is True
              for v in ("1", "true", "TRUE", " yes ", "on", "On", "maybe")))
    check("env_flag: FLAG_FALSEY strings and blank answer False",
          all(W.env_flag("X", default=True, environ={"X": v}) is False
              for v in ("0", "false", "no", "off", "", "  Off ")))
    check("env_flag: FLAG_FALSEY is the shipped tuple (no silent list drift)",
          W.FLAG_FALSEY == ("0", "false", "no", "off", ""))
    check("env_flag: non-strings are plain bool()",
          W.env_flag("X", environ={"X": 0}) is False
          and W.env_flag("X", environ={"X": 1}) is True
          and W.env_flag("X", environ={"X": []}) is False
          and W.env_flag("X", environ={"X": ["y"]}) is True)
    os.environ[_ENV_KEY] = "off"
    off_read = W.env_flag(_ENV_KEY, default=True)
    os.environ[_ENV_KEY] = "ON"
    on_read = W.env_flag(_ENV_KEY)
    _restore_env()
    check("env_flag: environ=None reads os.environ; an explicit mapping wins",
          off_read is False and on_read is True
          and W.env_flag("X", environ={"X": "1"}) is True)

    # ---- hermes_root ------------------------------------------------------
    check("hermes_root: a named profile home returns the root above profiles/",
          W.hermes_root("/r/profiles/work") == Path("/r")
          and W.hermes_root(Path("/r/profiles/work")) == Path("/r"))
    check("hermes_root: a non-profile home is returned unchanged as a Path",
          W.hermes_root("/r/home") == Path("/r/home")
          and W.hermes_root("/r") == Path("/r")
          and isinstance(W.hermes_root("/r/home"), Path))
    check("hermes_root: only `profiles` as the immediate parent counts",
          W.hermes_root("/r/profiles") == Path("/r/profiles")
          and W.hermes_root("/r/profiles/a/b") == Path("/r/profiles/a/b"))
    W.hermes_home = lambda: Path("/q/profiles/seat")
    prof_default = W.hermes_root()
    W.hermes_home = lambda: Path("/q/data")
    plain_default = W.hermes_root()
    W.hermes_home = _saved_home_fn
    check("hermes_root: None reads hermes_home() and applies the same rule",
          prof_default == Path("/q") and plain_default == Path("/q/data"))

    # ---- norm_tags --------------------------------------------------------
    check("norm_tags: normalized list is lowercased, trimmed, deduped in order",
          W.norm_tags(["  Foo ", "repo:Abr", "repo:abr", "use_case:triage",
                       "foo"]) == (["foo", "repo:abr", "use_case:triage"], None))
    check("norm_tags: not-a-list, empty and over-cap lists fail closed",
          all(isinstance(W.norm_tags(v)[1], str) and "tags must be a list" in W.norm_tags(v)[1]
              for v in ("x", None, {}, [], ["t%d" % i for i in range(11)])))
    check("norm_tags: an exact TAGS_MAX list passes and TAGS_MAX is 10",
          W.TAGS_MAX == 10
          and W.norm_tags(["t%d" % i for i in range(10)]) == (["t%d" % i for i in range(10)], None))
    check("norm_tags: a non-string entry is an error, never dropped",
          all(isinstance(W.norm_tags(v)[1], str)
              for v in ([7], ["ok", None], [{"a": 1}])))
    check("norm_tags: flat token grammar is [a-z0-9][a-z0-9_.-]{0,31}",
          W.norm_tags(["a"]) == (["a"], None)
          and W.norm_tags(["a" * 32]) == (["a" * 32], None)
          and W.norm_tags(["A.B_c-1"]) == (["a.b_c-1"], None)
          and isinstance(W.norm_tags(["a" * 33])[1], str)
          and isinstance(W.norm_tags(["-a"])[1], str)
          and isinstance(W.norm_tags(["a b"])[1], str))
    check("norm_tags: faceted tags require one ':' an allowed facet and a value",
          W.norm_tags(["repo:Okay"]) == (["repo:okay"], None)
          and W.norm_tags(["note:x"]) == (["note:x"], None)
          and all(isinstance(W.norm_tags([v])[1], str)
                  for v in ("unknown:value", "use_case:", "repo:a:b", "repo:")))
    check("norm_tags: an unknown facet error names the facet and the tag is dropped",
          W.norm_tags(["bad:value"])[0] is None
          and "unknown facet" in W.norm_tags(["bad:value"])[1])
    check("norm_tags: TAG_LEN 48 bounds a faceted tag and TAG_FACETS is the namespace",
          W.TAG_LEN == 48
          and W.TAG_FACETS == ("domain", "note", "repo", "risk", "use_case")
          and W.norm_tags(["repo:" + "a" * 43]) == (["repo:" + "a" * 43], None)
          and W.norm_tags(["repo:" + "a" * 44])[0] is None)

    # ---- is_prune_skip ----------------------------------------------------
    check("is_prune_skip: non-dict and non-skipped statuses are never prune skips",
          all(W.is_prune_skip(v) is False
              for v in (None, "skipped", [], {}, {"status": "done"},
                        {"status": "failed", "output": None})))
    check("is_prune_skip: a skipped receipt with no output is an agent when:false skip",
          W.is_prune_skip({"status": "skipped"}) is True
          and W.is_prune_skip({"status": "skipped", "output": None}) is True)
    check("is_prune_skip: gate when:false `gate: skipped` matches (extra keys allowed)",
          W.is_prune_skip({"status": "skipped", "output": {"gate": "skipped"}}) is True
          and W.is_prune_skip({"status": "skipped",
                               "output": {"gate": "skipped", "note": "x"}}) is True)
    check("is_prune_skip: cascade `all deps pruned` matches",
          W.is_prune_skip({"status": "skipped",
                           "output": {"skipped": "all deps pruned"}}) is True)
    check("is_prune_skip: on_fail catches, empty and non-dict outputs never match",
          all(W.is_prune_skip(v) is False
              for v in ({"status": "skipped", "output": {"skipped": "on_fail"}},
                        {"status": "skipped", "output": {}},
                        {"status": "skipped", "output": "all deps pruned"},
                        {"status": "skipped", "output": {"skipped": "other"}})))

    # ---- latest_stop_event ------------------------------------------------
    stop_a = {"event": "run.stopped", "at": "a"}
    stop_b = {"event": "run.stopped", "at": "b"}
    check("latest_stop_event: empty events answer None",
          W.latest_stop_event(_TMP, events_bytes=b"") is None)
    check("latest_stop_event: a lone run.stopped row is returned verbatim",
          W.latest_stop_event(_TMP, events_bytes=_rows_bytes([stop_a])) == stop_a)
    check("latest_stop_event: trailing non-boundary rows do not hide the stop",
          W.latest_stop_event(_TMP, events_bytes=_rows_bytes(
              [stop_a, {"event": "steer.queued"}, {"event": "graph.amended"},
               {"event": "run.done"}])) == stop_a)
    check("latest_stop_event: an exec boundary ends the stop's authority",
          all(W.latest_stop_event(_TMP, events_bytes=_rows_bytes(
              [stop_a, {"event": b}])) is None
              for b in ("run.started", "run.resumed", "graph.reloaded",
                        "gate.released", "run.redriven")))
    check("latest_stop_event: the newest stop since the last boundary wins",
          W.latest_stop_event(_TMP, events_bytes=_rows_bytes(
              [stop_a, {"event": "run.resumed"}, stop_b,
               {"event": "steer.queued"}])) == stop_b)
    check("latest_stop_event: run.partial is not a verdict_stop",
          W.latest_stop_event(_TMP, events_bytes=_rows_bytes(
              [{"event": "run.partial"}])) is None)
    check("latest_stop_event: garbled and non-dict lines are skipped",
          W.latest_stop_event(_TMP, events_bytes=b"not json\n[1,2]\n\"s\"\n"
                              + _rows_bytes([stop_a])) == stop_a)
    snap_dir = os.path.join(_TMP, "snapshot")
    os.makedirs(snap_dir, exist_ok=True)
    with open(os.path.join(snap_dir, "events.jsonl"), "w") as fh:
        fh.write(json.dumps(stop_a) + "\n")
    check("latest_stop_event: events_bytes wins over the on-disk events.jsonl",
          W.latest_stop_event(snap_dir, events_bytes=b"") is None
          and W.latest_stop_event(snap_dir, events_bytes=_rows_bytes([stop_b])) == stop_b)
    big_tail = b"\n".join(json.dumps({"event": "steer.queued", "pad": "x" * 200}).encode()
                          for _ in range(400)) + b"\n"
    check("latest_stop_event: the scan is bounded to the last _EVENTS_TAIL_WINDOW bytes",
          W._EVENTS_TAIL_WINDOW == 65536
          and len(big_tail) > W._EVENTS_TAIL_WINDOW
          and W.latest_stop_event(_TMP, events_bytes=_rows_bytes([stop_a]) + big_tail) is None
          and W.latest_stop_event(_TMP, events_bytes=_rows_bytes(
              [stop_a, {"event": "steer.queued"}])) == stop_a)
finally:
    W.hermes_home = _saved_home_fn
    _restore_env()
    shutil.rmtree(_TMP, ignore_errors=True)

print("OK: %d failure(s)" % fails)
sys.exit(1 if fails else 0)
