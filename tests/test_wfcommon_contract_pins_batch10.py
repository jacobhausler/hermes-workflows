"""est-5x8xm sweep-c: batch-10 direct contract pins for `wfcommon.iter_jsonl_rows`
— the ONE JSONL row-iterator behind `iter_event_rows` (events.jsonl) and the
runner's spawn-ledger replay. Measured ZERO direct test references in the
218-public-callable census of wfcommon.py vs tests/ (23 zero-ref at c34f59d4,
after batch-9 pinned manifest_version).
Pins: dict rows in file order with nested/unicode content preserved; lines that
do not parse (truncated JSON, bare words, blank lines, invalid UTF-8 bytes) are
corruption tolerance and are skipped; JSON values that are not objects are
skipped too; a final line without a trailing newline still parses; an empty
file yields nothing; str and Path both accepted; lazy generator — the call
itself opens nothing (a missing path raises FileNotFoundError on first next,
never at call time), and the returned object is its own iterator. Notice lives
here, not in AGENTS.md: the docs hint-cap (test_docs_hint_cap_73c.py) caps that
file at 32,000 chars and any addition is born-red. Batch-9 house shape,
batch-3..9 precedent. Stdlib, serial, auto-discovered by scripts/suite.py;
zero production lines touched.
"""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + "/..")
import wfcommon as W

fails = 0


def check(label, cond):
    global fails
    print(("PASS " if cond else "FAIL ") + label)
    fails += 0 if cond else 1


import tempfile

with tempfile.TemporaryDirectory() as td:
    d = Path(td)

    p = d / "rows.jsonl"
    rows = [{"ts": "2026-12-16T00:00:00+00:00", "event": "run.started", "nested": {"n": 2}},
            {"event": "run.done", "note": "naïve — ünïcode ✓", "items": [1, 2]}]
    p.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
    check(
        "iter_jsonl_rows: yields each parsed JSON-object row in file order, with nested objects and unicode content preserved",
        list(W.iter_jsonl_rows(p)) == rows and list(W.iter_jsonl_rows(str(p))) == rows,
    )

    p2 = d / "mixed.jsonl"
    p2.write_bytes(
        b'{"ok": 1}\n'
        b'not json\n'
        b'\n'
        b'{"ok": 2\n'
        b'{"ok": 3}\n'
    )
    check(
        "iter_jsonl_rows: unparseable lines (bare word, blank line, truncated JSON) are skipped while the valid rows before and after survive in order",
        list(W.iter_jsonl_rows(p2)) == [{"ok": 1}, {"ok": 3}],
    )

    p3 = d / "nonobj.jsonl"
    p3.write_text('{"a": 1}\n[1, 2]\n7\n"str"\nnull\ntrue\n{"b": 2}\n', encoding="utf-8")
    check(
        "iter_jsonl_rows: JSON lines that parse to non-objects (array, number, string, null, bool) are skipped — only dict rows are yielded",
        list(W.iter_jsonl_rows(p3)) == [{"a": 1}, {"b": 2}],
    )

    p4 = d / "no-trailing-nl.jsonl"
    p4.write_text('{"last": true}', encoding="utf-8")
    p5 = d / "empty.jsonl"
    p5.write_text("", encoding="utf-8")
    check(
        "iter_jsonl_rows: a final line without a trailing newline still parses; an empty file yields zero rows",
        list(W.iter_jsonl_rows(p4)) == [{"last": True}]
        and list(W.iter_jsonl_rows(p5)) == [],
    )

    p6 = d / "bad-utf8.jsonl"
    p6.write_bytes(b'{"ok": 1}\n\xff\xfe\n{"ok": 2}\n')
    check(
        "iter_jsonl_rows: a line with invalid UTF-8 bytes is skipped as corruption tolerance (UnicodeDecodeError is a ValueError), neighbours survive",
        list(W.iter_jsonl_rows(p6)) == [{"ok": 1}, {"ok": 2}],
    )

    it = W.iter_jsonl_rows(d / "does-not-exist.jsonl")
    lazy_ok = hasattr(it, "__next__") and iter(it) is it
    raised = None
    try:
        next(it)
    except OSError as e:
        raised = type(e).__name__
    check(
        "iter_jsonl_rows: the call returns a lazy generator — constructing it over a missing path raises nothing, and the first next() propagates FileNotFoundError to the caller",
        lazy_ok and raised == "FileNotFoundError",
    )

print(f"{'FAILED' if fails else 'OK'}: {fails} failure(s)")
sys.exit(1 if fails else 0)
