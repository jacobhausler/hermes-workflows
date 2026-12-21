#!/usr/bin/env python3
"""Shard-ledger rerun pin (est-sy342.152): after "Re-run failed jobs", the
gates fan-in must never have two same-name shard artifacts to choose between.

Hosted CI evidence (run 48514673867): attempt 1's failed shard-3 ledger
(artifact 16390455503) outranked the green rerun's fresh ledger (artifact
16390434847) in the fan-in, because actions/upload-artifact@v4 keeps ONE
artifact per name (highest id) and GitHub artifact ids are not monotonic in
time — so the required `gates` check merged the stale FAILED ledger and
reported red on a green rerun.

Pins (all offline; parse .github/workflows/ci.yml, no hosted API):
  * the shard-ledger upload is rerun-safe — it sets overwrite: true (a rerun
    replaces the same-name artifact), OR its name carries github.run_attempt
    and the fan-in selects the newest attempt (the alternative the item
    allows; half-wired attempt naming is still a bug, so the fan-in side is
    checked too);
  * the overwrite value is read as a YAML scalar, not a fixed string (FU-3,
    est-sy342.157): quoted true and a trailing ` # ...` comment are valid
    spellings and satisfy the pin; anything else (absent, false, 'false')
    still fails closed;
  * the attempt-name fan-in leg counts run_attempt only in the merge step's
    shell CODE — a mention inside a comment is prose, not wiring (FU-4,
    est-sy342.157);
  * the gates job's merged-ledger upload (name `ci-out`, under if: always())
    is rerun-safe the same way — a failed-jobs rerun replays that step and
    the duplicate upload is accepted (the bead's run 48514673867 shows a
    second same-name artifact landing beside the first), so without
    overwrite the highest-id resolution can leave a stale first-attempt
    merged ledger;
  * the fan-in keeps its shape: pattern download of ci-out-shard-* plus an
    explicit per-shard merge dir list (the shape the overwrite cure keeps
    single-artifact);
  * fail-closed: the steps must be FOUND; a rename that hides them reddens,
    so the pin cannot pass vacuously.

Override the parsed file with HW_CI_YML=<path> to mutate the pin's target
without touching the live tree (the receipt's reversal proof uses it).
"""
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CI = Path(os.environ.get("HW_CI_YML", str(ROOT / ".github" / "workflows" / "ci.yml")))
fails = []


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + (f"  — {detail}" if detail and not ok else ""))
    if not ok:
        fails.append(name)


lines = CI.read_text(encoding="utf-8").splitlines()

# job-name -> [start_line, end_line) (line indices into `lines`), read as:
# 2-space keys under `jobs:` until the next 2-space key, another top-level
# key, or EOF. This repo's workflow files indent uniformly (2-space job
# keys, 6-space step dashes, 8-space step keys) — the pin parses that shape.
def job_line_ranges(lines):
    ranges = {}
    in_jobs = False
    cur = None
    start = 0
    for i, line in enumerate(lines):
        if re.match(r"^jobs:\s*$", line):
            in_jobs = True
            continue
        if in_jobs and re.match(r"^\S", line):
            in_jobs = False
        if in_jobs:
            m = re.match(r"^  ([A-Za-z0-9_-]+):\s*(#.*)?$", line)
            if m:
                if cur is not None:
                    ranges[cur] = (start, i)
                cur = m.group(1)
                start = i
        elif cur is not None:
            ranges[cur] = (start, i)
            cur = None
    if cur is not None:
        ranges[cur] = (start, len(lines))
    return ranges


RANGES = job_line_ranges(lines)


def job_for_line(lineno):
    for name, (s, e) in RANGES.items():
        if s <= lineno < e:
            return name
    return None


def parse_uses_steps(want):
    """Every step whose `uses:` names actions/<want>-artifact@vN, as
    {job, step_name, with:{key: raw_value}}. `with` keys are read one level
    (10 spaces) under a `with:` step key (8 spaces); the step name comes from
    a bounded backward scan of the same step block."""
    steps = []
    for i, line in enumerate(lines):
        if not re.match(r"^        uses:\s*actions/" + want + r"-artifact@v\d+\s*$", line):
            continue
        step_name = None
        for k in range(i - 1, max(i - 7, -2), -1):
            ms = re.match(r"^      - name: (.*)$", lines[k])
            if ms:
                step_name = ms.group(1).strip()
                break
            if re.match(r"^      - ", lines[k]):
                break
        with_keys = {}
        in_with = False
        j = i + 1
        while j < len(lines):
            l2 = lines[j]
            if not l2.strip():
                j += 1
                continue
            if re.match(r"^        with:\s*$", l2):
                in_with = True
                j += 1
                continue
            if (len(l2) - len(l2.lstrip(" "))) <= 8:
                break
            if in_with:
                mk = re.match(r"^          ([A-Za-z0-9_-]+):\s*(.*?)\s*$", l2)
                if mk:
                    with_keys[mk.group(1)] = mk.group(2)
            j += 1
        steps.append({"job": job_for_line(i), "step_name": step_name, "with": with_keys})
    return steps


uploads = parse_uses_steps("upload")
downloads = parse_uses_steps("download")

# --- fail-closed discovery (the pin must not pass vacuously) ---
shard_ups = [s for s in uploads if s["with"].get("name", "").startswith("ci-out-shard-")]
check("one shard-ledger upload step is found in gates-shard",
      len(shard_ups) == 1 and shard_ups[0]["job"] == "gates-shard",
      f"found {len(shard_ups)} in jobs {[s['job'] for s in shard_ups]}")
merged_ups = [s for s in uploads if s["with"].get("name", "").strip() == "ci-out"]
check("the merged-ledger upload step (name ci-out) is found in gates",
      len(merged_ups) == 1 and merged_ups[0]["job"] == "gates",
      f"found {len(merged_ups)} in jobs {[s['job'] for s in merged_ups]}")
fan_in = [s for s in downloads if s["with"].get("pattern", "").strip() == "ci-out-shard-*"]
check("the fan-in downloads the shard ledgers by pattern",
      len(fan_in) == 1 and fan_in[0]["job"] == "gates",
      f"found {len(fan_in)}")

gates_s, gates_e = RANGES.get("gates", (0, 0))
merge_blobs = re.findall(r"run: \|.*?(?=^      - |\Z)", "\n".join(lines[gates_s:gates_e]), re.M | re.S)
merge_step = next((b for b in merge_blobs if "--merge" in b), "")

# --- the rerun property itself ---
def scalar_is_true(raw):
    """A workflow input scalar that means true (FU-3, est-sy342.157): the
    bare `true`, either quote style (`'true'`, `"true"`), and any of those
    with a trailing ` # ...` comment — all spell the three literals
    actions/upload-artifact's getBooleanInput accepts (true / True / TRUE),
    nothing case-folded past them (FU-E, est-sy342.171: `tRuE` is rejected).
    Fail-closed on everything else: absent, empty, false in any spelling, or
    a tail that is not a comment."""
    v = raw.strip()
    if not v:
        return False
    if v[0] in "'\"":
        q = v[0]
        end = v.find(q, 1)
        if end == -1:
            return False                      # unterminated quote: unrecognized
        rest = v[end + 1:].lstrip()
        if rest and not rest.startswith("#"):
            return False                      # junk after the closing quote
        return v[1:end].strip() in ("true", "True", "TRUE")
    head = re.split(r"\s+#", v, maxsplit=1)[0]  # YAML comment: needs preceding whitespace
    return head.strip() in ("true", "True", "TRUE")


def rerun_safe(step):
    """overwrite: true on a fixed name (rerun replaces the slot) or the name
    carries github.run_attempt (distinct slot per attempt)."""
    name = step["with"].get("name", "")
    if "github.run_attempt" in name:
        return True
    return scalar_is_true(step["with"].get("overwrite", ""))


def shell_code(text):
    """Drop shell comments from a run-step blob: a `#` opens a comment when
    it starts a word (line start, or after whitespace); the comment runs to
    end of line. Quote tracking is deliberately absent — the pin only asks
    whether the surviving text names run_attempt, and no `${{ }}` expression
    or path in this workflow carries a word-initial `#`."""
    kept = []
    for line in text.splitlines():
        if line.lstrip().startswith("#"):
            continue
        cut = re.search(r"\s+#", line)
        kept.append(line[:cut.start()] if cut else line)
    return "\n".join(kept)


def merge_step_selects_attempt(step_text):
    """FU-4 (est-sy342.157): the merge step names run_attempt in its CODE —
    a mention inside a comment does not wire anything."""
    return "run_attempt" in shell_code(step_text)


if shard_ups:
    check("a rerun replaces the shard ledger (overwrite: true, or the name "
          "carries github.run_attempt): no two same-name shard artifacts "
          "can exist for the fan-in to choose between",
          rerun_safe(shard_ups[0]),
          f"with={shard_ups[0]['with']}")
if merged_ups:
    check("a rerun of gates replaces the merged ledger (name ci-out is fixed "
          "and the step is if: always(), so the rerun's duplicate upload is "
          "accepted and the highest-id pick can leave a stale ledger even "
          "after a green merge)",
          rerun_safe(merged_ups[0]),
          f"with={merged_ups[0]['with']}")

# --- the alternative shape must be fully wired ---
shard_name = shard_ups[0]["with"].get("name", "") if shard_ups else ""
if "github.run_attempt" in shard_name:
    check("attempt-named shard artifacts require a newest-attempt fan-in "
          "(the merge step must select by run_attempt in its code, not the "
          "bare dir and not a comment)",
          merge_step_selects_attempt(merge_step),
          f"merge step code lacks run_attempt: {shell_code(merge_step)[:120]!r}")

# --- FU-3 (est-sy342.157): the overwrite scalar is read, not string-matched ---
check("the overwrite pin accepts the quoted spelling (overwrite: 'true')",
      rerun_safe({"with": {"name": "ci-out-shard-0", "overwrite": "'true'"}}))
check("the overwrite pin accepts a trailing comment (overwrite: true  # why)",
      rerun_safe({"with": {"name": "ci-out-shard-0",
                           "overwrite": "true  # one slot per rerun"}}))
check("the overwrite pin refuses false in every spelling and an absent key "
      "— the widened parse stays fail-closed",
      not rerun_safe({"with": {"name": "ci-out-shard-0", "overwrite": "false"}})
      and not rerun_safe({"with": {"name": "ci-out-shard-0", "overwrite": "'false'"}})
      and not rerun_safe({"with": {"name": "ci-out-shard-0",
                                   "overwrite": "false  # two slots can exist"}})
      and not rerun_safe({"with": {"name": "ci-out-shard-0"}})
      and not rerun_safe({"with": {"name": "ci-out-shard-0", "overwrite": "trueish"}}))
# FU-E (est-sy342.171): the true spellings are the three literals
# getBooleanInput accepts — case-folded tRuE is NOT true.
check("the overwrite pin accepts True / TRUE and refuses a mixed-case tRuE",
      scalar_is_true("True") and scalar_is_true("TRUE")
      and scalar_is_true("'True'") and scalar_is_true('"TRUE"')
      and not scalar_is_true("tRuE") and not scalar_is_true("'tRuE'")
      and not rerun_safe({"with": {"name": "ci-out-shard-0", "overwrite": "tRuE"}}))

# --- FU-4 (est-sy342.157): a comment is not wiring ---
check("run_attempt named only inside a merge-step comment does NOT satisfy "
      "the fan-in wiring leg",
      not merge_step_selects_attempt(
          "# fan-in selects the newest run_attempt slot\n"
          "  gh run download -n ci-out-shard-3 -d shards/ci-out-shard-3\n"
          "  seq 0 $((SHARDS - 1))  # zero based\n"))
check("run_attempt in a live command DOES satisfy it",
      merge_step_selects_attempt(
          "  AT=$(gh api repos/o/r/actions/runs/$RUN --jq .run_attempt)\n"
          "  # a stale comment\n"))

# --- the fan-in shape the cure preserves ---
check("fan-in keeps its explicit per-shard merge (pattern download + "
      "seq/SHARDS dir list + suite.py --merge): every lane's ledger is "
      "demanded by name, so a rerun must offer exactly one per name",
      bool(fan_in) and "seq 0 $((SHARDS - 1))" in merge_step
      and "shards/ci-out-shard-" in merge_step and "--merge" in merge_step,
      f"merge step: {merge_step[:160]!r}")

print(f"FAILS: {', '.join(fails) if fails else 'none'}")
sys.exit(1 if fails else 0)
