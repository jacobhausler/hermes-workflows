#!/usr/bin/env python3
"""bd_2026-11-13-1t0j — admission_broker_stamp byte cap: the newline is never eaten, and
_admission_broker_trim evicts ts-less torn lines.

RED vs the shipped v2.2.0 blob: admission_broker_stamp built the line as
(dump + "\\n")[:255].encode() — a CHARACTER slice applied AFTER the newline.
json.dumps escapes non-ASCII to 6 bytes/char, so a 96-char CJK runner pushed
the dump past 254 chars: the slice cut the JSON mid-record AND dropped the
"\\n". Every subsequent O_APPEND stamp concatenated onto that one physical
line; 40 convoy stamps from such a runner read back signal=green,
convoy_recent=0 — the door systematically DEAF for exactly the runners it
watches (fail-quiet, not fail-open). The old _admission_broker_trim retention kept
ts-less (torn) lines indefinitely, so the garbage stayed load-bearing until
the byte-pop finally evicted it.

Pins:
  T1 one stamp from a 96-CJK-char runner = one physical line, parseable,
     <= ADMISSION_BROKER_LINE_CAP_B bytes including the newline.
  T2 the next stamp lands on a NEW line (second record unmerged).
  T3 40 convoy stamps from such a runner arm RED (the deaf repro).
  T4 worst-case record (long unicode runner + ms) stays in-cap and parseable.
  T5 _admission_broker_trim evicts ts-less lines (torn fragment AND parseable-without-ts)
     and keeps an in-window record.
  T6 invariant sweep: emoji, combining marks, 10k-char, quote/newline-runners
     — every emitted physical line <= 256 B, newline-terminated, parseable.
  T7 last resort: absurd ts (241 digits) with empty runner — the line may be
     torn but the newline survives and the cap holds.

Run: python3 tests/test_admission_broker_stamp_bytes_1t0j.py
"""
import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
HOME = HERE / "home1T0J"
sys.path.insert(0, str(BUILD))
import wfcommon as wfc  # noqa: E402

fails = 0
total = 0


def check(label, cond, detail=""):
    global fails, total
    total += 1
    print(("PASS " if cond else "FAIL ") + label
          + ("" if cond or not detail else f"  {detail[:300]}"), flush=True)
    if not cond:
        fails += 1


N = 1_780_000_000            # fixed clock: a full minute past the century-ish base
CJK = "\u8dd0" * 96          # the repro runner: 96 chars -> 576 escaped bytes


def try_parse(seg):
    try:
        return json.loads(seg)
    except (ValueError, TypeError):
        return None

shutil.rmtree(HOME, ignore_errors=True)
HOME.mkdir(parents=True)
LED = HOME / "door.jsonl"

# ---- T1/T2: one line per stamp, newline survives, cap holds ----------------
wfc.admission_broker_stamp(LED, CJK, "accepted", now=N)
raw = LED.read_bytes()
check("T1 a 96-CJK-char runner emits exactly ONE physical line",
      raw.count(b"\n") == 1, f"{raw.count(chr(10).encode())} newlines, {len(raw)} B")
rec1 = try_parse(raw)
check("T1b that line parses as JSON and carries the record",
      isinstance(rec1, dict) and rec1.get("ts") == N and rec1.get("outcome") == "accepted",
      repr(raw[:200]))
check("T1c the line is <= ADMISSION_BROKER_LINE_CAP_B bytes INCLUDING the newline",
      len(raw) <= wfc.ADMISSION_BROKER_LINE_CAP_B and raw.endswith(b"\n"), f"{len(raw)} B")
wfc.admission_broker_stamp(LED, "second", "accepted", now=N + 1)
raw = LED.read_bytes()
recs = [try_parse(l) for l in raw.split(b"\n") if l.strip()]
check("T2 the second stamp starts on a NEW line (both records parse, second is 'second')",
      raw.count(b"\n") == 2 and len(recs) == 2
      and all(isinstance(r, dict) for r in recs) and (recs[1] or {}).get("runner") == "second",
      repr(raw[:300]))

# ---- T3: the deaf-door repro — 40 convoys arm red ---------------------------
LED2 = HOME / "deaf.jsonl"
for i in range(40):
    wfc.admission_broker_stamp(LED2, CJK, "convoy", ms=5, now=N)
raw = LED2.read_bytes()
check("T3a 40 convoy stamps from the CJK runner = 40 physical lines",
      raw.count(b"\n") == 40 and raw.endswith(b"\n"),
      f"{raw.count(chr(10).encode())} lines, {len(raw)} B")
view = wfc.admission_broker_view(LED2, now=N + 30)
check("T3b the door HEARS the storm: signal red, convoy_recent 40",
      view["signal"] == "red" and view["convoy_recent"] == 40, json.dumps(view))

# ---- T4: worst-case record (unicode runner + ms) is in-cap and parseable ----
LED3 = HOME / "worst.jsonl"
wfc.admission_broker_stamp(LED3, CJK, "convoy", ms=123456, now=N)
raw = LED3.read_bytes()
rec = try_parse(raw)
check("T4 runner+ms worst case: one parseable in-cap line",
      raw.count(b"\n") == 1 and len(raw) <= wfc.ADMISSION_BROKER_LINE_CAP_B
      and isinstance(rec, dict) and rec.get("ms") == 123456
      and rec.get("outcome") == "convoy" and rec.get("runner")
      and CJK.startswith(rec["runner"][:1]),
      f"{len(raw)} B {raw[:80]!r}")
check("T4b the shrunk runner is a char-prefix of the original (never mid-escape garbage)",
      isinstance(rec, dict) and CJK.startswith(rec.get("runner", "")), repr(rec))

# ---- T5: trim evicts ts-less lines ------------------------------------------
LED4 = HOME / "torn.jsonl"
wfc.admission_broker_stamp(LED4, "old", "accepted", now=N)          # real record
LED4.write_bytes(LED4.read_bytes() + b'{"runner":"torn","out\n')       # torn fragment (no ts)
LED4.write_bytes(LED4.read_bytes() +
                 json.dumps({"runner": "no-ts", "outcome": "accepted"},
                            separators=(",", ":")).encode() + b"\n")  # parseable, ts-less
ok = wfc._admission_broker_trim(LED4, float(N))
kept = [try_parse(l) for l in LED4.read_text().splitlines()]
check("T5a trim succeeds", ok is True)
check("T5b torn AND ts-less lines are evicted; the in-window record survives alone",
      len(kept) == 1 and isinstance(kept[0], dict) and kept[0].get("runner") == "old",
      f"{kept}")

# ---- T6: invariant sweep ------------------------------------------------------
LED5 = HOME / "sweep.jsonl"
runners = ["\U0001f70d" * 80,          # non-BMP: 12 escaped bytes/char
           "e\u0301" * 100,            # combining marks
           "a" * 10000,                # absurd ASCII
           '{"q":"x","y":"\\n"}',      # quote+escape soup as a NAME
           "\u8dd0" * 40 + "\U0001f70d" * 20,
           "\t\u0001\u007f"]
for r in runners:
    wfc.admission_broker_stamp(LED5, r, "accepted", ms=7, now=N)
    blob = LED5.read_bytes()
    phy = [seg for seg in blob.split(b"\n")[:-1]]
    bad = [seg for seg in phy if len(seg) + 1 > wfc.ADMISSION_BROKER_LINE_CAP_B]
    try:
        parsed = [json.loads(seg) for seg in phy]
    except ValueError as e:
        bad.append(f"unparseable:{e}".encode())
        parsed = []
    check(f"T6 invariant holds for runner {r[:6]!r}x{len(r)}",
          blob.endswith(b"\n") and not bad
          and len(phy) == len(runners[:runners.index(r) + 1])
          and all(p["outcome"] == "accepted" and p["ts"] == N for p in parsed),
          f"{len(phy)} lines, {len(blob)} B, offenders={bad[:2]}")

# ---- T7: last resort keeps the newline on an absurd clock --------------------
LED6 = HOME / "absurd.jsonl"
wfc.admission_broker_stamp(LED6, CJK, "accepted", ms=10 ** 120, now=10 ** 240)
raw = LED6.read_bytes()
check("T7 absurd ts/ms: torn-but-separated — newline survives and the cap holds",
      raw.endswith(b"\n") and len(raw) <= wfc.ADMISSION_BROKER_LINE_CAP_B
      and raw.count(b"\n") == 1, f"{len(raw)} B")

print(f"TOTAL {total - fails} PASS {fails} FAIL", flush=True)
raise SystemExit(1 if fails else 0)
