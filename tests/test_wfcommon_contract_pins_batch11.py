"""est-wgur9 sweep-c: batch-11 direct contract pins for `wfcommon.graph_json_bytes`
— THE graph.json serializer: the amend write (`_graph_json_bytes`, __init__.py),
the runner's boot repair and the "did it land?" content test (`_graph_landed`)
all ride this one encoding (w2-29). Measured ZERO direct test references in the
219-public-callable census of wfcommon.py vs tests/ (21 zero-ref at 40b62d2a,
after batch-10 pinned iter_jsonl_rows).
Pins: canonical json.dumps(ensure_ascii=False, indent=2).encode("utf-8") bytes
with no trailing newline and a content round-trip; raw UTF-8 output (no \\u
escapes) including non-ASCII keys; insertion key order preserved (never sorted);
scalar fidelity (true/false/null/float/int/nested) on parse-back; None — never
an exception — on TypeError (unserializable object/set) and ValueError (circular
reference); deterministic bytes; an empty graph is b"{}". Notice lives here, not
in AGENTS.md: the docs hint-cap (test_docs_hint_cap_73c.py) caps that file at
32,000 chars and any addition is born-red. Batch-10 house shape, batch-3..10
precedent. Stdlib, serial, auto-discovered by scripts/suite.py; zero production
lines touched.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + "/..")
import wfcommon as W

fails = 0


def check(label, cond):
    global fails
    print(("PASS " if cond else "FAIL ") + label)
    fails += 0 if cond else 1


g = {"name": "g", "nodes": [{"id": "a", "goal": "do it"}]}
b = W.graph_json_bytes(g)
check(
    "graph_json_bytes: canonical json.dumps(ensure_ascii=False, indent=2).encode('utf-8') bytes, no trailing newline, content round-trips",
    b == json.dumps(g, ensure_ascii=False, indent=2).encode("utf-8")
    and not b.endswith(b"\n")
    and json.loads(b.decode("utf-8")) == g,
)

u = {"label": "naïve — ünïcode ✓", "ключ": "значение"}
ub = W.graph_json_bytes(u)
check(
    "graph_json_bytes: raw UTF-8 output — unicode values and non-ASCII keys ride as UTF-8 bytes with no \\u escapes",
    "naïve".encode("utf-8") in ub and "ключ".encode("utf-8") in ub
    and b"\\u" not in ub and json.loads(ub.decode("utf-8")) == u,
)

z = W.graph_json_bytes({"z": 1, "a": 2, "m": 3})
z2 = W.graph_json_bytes({"a": 2, "m": 3, "z": 1})
check(
    "graph_json_bytes: insertion key order is preserved — the serializer never sorts, and two insertion orders are distinct bytes",
    list(json.loads(z.decode("utf-8"))) == ["z", "a", "m"]
    and z.index(b'"z"') < z.index(b'"a"') < z.index(b'"m"')
    and z != z2 and json.loads(z2.decode("utf-8")) == {"a": 2, "m": 3, "z": 1},
)

s = {"t": True, "f": False, "n": None, "fl": 1.5, "i": 7, "str": "7",
     "deep": [1, {"k": "v"}]}
p = json.loads(W.graph_json_bytes(s).decode("utf-8"))
check(
    "graph_json_bytes: scalar fidelity on parse-back — true/false/null/float/int/string/nested objects keep their types and values",
    p == s and p["t"] is True and p["f"] is False and p["n"] is None
    and isinstance(p["i"], int) and not isinstance(p["i"], bool)
    and p["fl"] == 1.5 and p["str"] == "7" and p["deep"][1] == {"k": "v"},
)

r1 = R2 = None
try:
    r1 = W.graph_json_bytes({"obj": object(), "set": {1, 2}})
    r2 = W.graph_json_bytes({"bytes": b"raw"})
except Exception:
    r1, r2 = "raised", "raised"
check(
    "graph_json_bytes: unserializable values (object, set, bytes -> TypeError) return None and never raise",
    r1 is None and r2 is None,
)

d = {}
d["self"] = d
r3 = None
try:
    r3 = W.graph_json_bytes(d)
except Exception:
    r3 = "raised"
check(
    "graph_json_bytes: a circular reference (ValueError) returns None and never raises",
    r3 is None,
)

check(
    "graph_json_bytes: deterministic — repeated calls are byte-equal, and an empty graph is b'{}'",
    W.graph_json_bytes(g) == b and W.graph_json_bytes(g) == W.graph_json_bytes(g)
    and W.graph_json_bytes({}) == b"{}",
)

print(f"{'FAILED' if fails else 'OK'}: {fails} failure(s)")
sys.exit(1 if fails else 0)
