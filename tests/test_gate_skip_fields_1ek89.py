"""est-1ek89 nightly sweep-c (2026-12-03): direct contract pins for the gate-skip trio
gate_can_pass_skip / gate_skip_output / gate_committed_fields (wfcommon.py:5500/5534/5518
at base 1aceec85). Census at base: 0 test call sites for gate_skip_output and
gate_can_pass_skip; gate_committed_fields appears ONLY as lint input in
test_gate_out_skip_pass_w2n10.py:61,69 — zero field-law pinning (gate-skip law was
exercised transitively via the GATE_OUT sets). Pointer here because AGENTS.md is
hint-capped (test_docs_hint_cap_73c.py): NO AGENTS.md lines added; doc-literal leg
measured NIL — no committed doc cites a suite/test count (grep over tracked .md
excl. CHANGELOG.md/changelog.d: 0 hits). Stdlib, serial, no runner spawn; zero
production lines touched."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent / "..")); import wfcommon as W; fails = 0
def check(label, cond):
    global fails; print(("PASS " if cond else "FAIL ") + label); fails += 0 if cond else 1
G = lambda **kw: dict(id="g", type="gate", **kw)
T, P = "out.j.verdict == 'ship'", "FP-1ek89"
NO, TI, CK = G(), G(wait={"wait_s": 60}), G(wait={"until_argv": ["/bin/true"]})
SK = {"no": dict(NO, when=T, on_skip="pass"), "ti": dict(TI, when=T, on_skip="pass"),
      "ck": dict(CK, when=T, on_skip="pass")}
check("gate_can_pass_skip: True ONLY for a truthy when + on_skip=='pass' (exact bools); when absent/''/0 is False; on_skip 'prune'/'skip'/absent is False; empty node False",
      W.gate_can_pass_skip(G(when=T, on_skip="pass")) is True and W.gate_can_pass_skip(G(on_skip="pass")) is False
      and W.gate_can_pass_skip(G(when="", on_skip="pass")) is False and W.gate_can_pass_skip(G(when=0, on_skip="pass")) is False
      and W.gate_can_pass_skip(G(when=T, on_skip="prune")) is False and W.gate_can_pass_skip(G(when=T, on_skip="skip")) is False
      and W.gate_can_pass_skip(G(when=T)) is False and W.gate_can_pass_skip({}) is False)
check("gate_skip_output: byte shape == {gate:'skipped', when:when, _def:fp, fp_rule_version:FP_RULE_VERSION}; when/fp verbatim (None and False ride through); key set closed at the 4 — and GATE_OUT_SKIP_PASS IS that shape built from (None, None)",
      W.gate_skip_output(T, P) == {"gate": "skipped", "when": T, "_def": P, "fp_rule_version": W.FP_RULE_VERSION}
      and set(W.gate_skip_output(T, P)) == {"gate", "when", "_def", "fp_rule_version"}
      and W.gate_skip_output(None, None) == {"gate": "skipped", "when": None, "_def": None, "fp_rule_version": W.FP_RULE_VERSION}
      and W.gate_skip_output(False, 7)["when"] is False and W.GATE_OUT_SKIP_PASS == frozenset(W.gate_skip_output(None, None)))
check("gate_committed_fields kind law: human hold == GATE_OUT_COMMON == {answer,answer_detail,answer_raw,at,_def,fp_rule_version,_machine,_ui,owner_routing} (w2-05: option-gate operator answers commit the closed member in `answer` plus `answer_detail`/`answer_raw`; est-sy342.17: owner_routing joins the COMMON face — every machine answer carries it, a hold via auto_release; the record's `via` separates callback from timer/auto-release metadata); timer wait == COMMON+{waited_s} == GATE_OUT_TIMER; check wait (until_argv) == TIMER+{attempt,last_exit,stdout_tail,stderr_tail,check_budget_s} == GATE_OUT_CHECK; wait {} is the timer face",
      W.gate_committed_fields(NO) == W.GATE_OUT_COMMON == frozenset({"answer", "answer_detail", "answer_raw", "_def", "fp_rule_version", "at", "_machine", "_ui", "owner_routing"})
      and W.gate_committed_fields(TI) == W.GATE_OUT_TIMER == W.GATE_OUT_COMMON | {"waited_s"}
      and W.gate_committed_fields(G(wait={})) == W.GATE_OUT_TIMER
      and W.gate_committed_fields(CK) == W.GATE_OUT_CHECK == W.GATE_OUT_TIMER | frozenset({"attempt", "last_exit", "stdout_tail", "stderr_tail", "check_budget_s"}))
check("skip axis joins EVERY kind: can-pass-skip joins GATE_OUT_SKIP_PASS onto the human/timer/check faces exactly (no more, no less); when-only and when+prune keep that kind's plain release face — no skip keys (a whenless gate never skips; prune publishes nothing)",
      W.gate_committed_fields(SK["no"]) == W.GATE_OUT_COMMON | W.GATE_OUT_SKIP_PASS
      and W.gate_committed_fields(SK["ti"]) == W.GATE_OUT_TIMER | W.GATE_OUT_SKIP_PASS
      and W.gate_committed_fields(SK["ck"]) == W.GATE_OUT_CHECK | W.GATE_OUT_SKIP_PASS
      and W.gate_committed_fields(G(when=T)) == W.GATE_OUT_COMMON
      and W.gate_committed_fields(G(when=T, on_skip="prune", wait={"wait_s": 1})) == W.GATE_OUT_TIMER
      and "gate" not in W.gate_committed_fields(G(when=T, on_skip="prune")))
check("malformed non-dict wait returns None (str/int/list) — and None PRECEDES the skip join: a broken wait with when+pass is still None, the error channel owns the defect, the advisory never guesses",
      W.gate_committed_fields(G(wait="60")) is None and W.gate_committed_fields(G(wait=5)) is None
      and W.gate_committed_fields(G(wait=["wait_s"])) is None
      and W.gate_committed_fields(G(wait="60", when=T, on_skip="pass")) is None)
print(f"{'FAILED' if fails else 'OK'}: {fails} failure(s)")
sys.exit(1 if fails else 0)
