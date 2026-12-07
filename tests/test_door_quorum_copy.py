#!/usr/bin/env python3
"""Door-copy pins for the fan-out quorum blurb (fb 2f9653b1cc98a4e0) and its
lane-mates (0b68087111f35d85 provider sentence, a045f659db56185d cap messaging).

The registered tool-schema description is what the seat reads at authoring time;
this test pins that door copy to the runner's real behavior:
  - quorum is OPTIONAL (an authored race; cancelled stragglers ride
    error_class 'cancelled' and are excluded from the failure math).
  - est-orcj9.515 re-pin after the 2.0 flip (b40f431a): with no authored policy
    waves of n>=3 take the zero-loss DEFAULT race (implicit majority n//2+1;
    UN-STARTED lanes cancel, RUNNING lanes always land); n<=2 and the authored
    quorum_mode:"all" opt-out wait for every item; quorum_drain_s is the
    authored bounded drain. The pre-flip copy ("no default — waits for every
    item") was stale in the other direction once the flip shipped.
  - the provider sentence stays intact (no truncation regression).
  - numeric-bound rejections name both the value and the cap.
Stdlib-only; prints PASS/FAIL lines; exit 0 = green.
"""
import importlib.util, json, sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))

spec = importlib.util.spec_from_file_location("hw_door_quorum", root / "__init__.py")
hw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hw)

import wfcommon

ok = True
def check(label, cond, detail=""):
    global ok
    print(("PASS " if cond else "FAIL ") + label + ("" if cond or not detail else f"  {detail}"))
    ok = ok and cond

# The REGISTERED description: the registry reads WORKFLOW_SCHEMA["parameters"],
# and that dict is the WORKFLOW_PARAMS constant itself.
desc = hw.WORKFLOW_SCHEMA["parameters"]["properties"]["graph"]["description"]
check("registered desc is the WORKFLOW_PARAMS constant",
      desc is hw.WORKFLOW_PARAMS["properties"]["graph"]["description"])

# est-2ek.1.80: the model sees this registered description before loading a skill.
class Ctx:
    def __init__(self): self.tools = {}
    def register_skill(self, *_, **__): pass
    def register_hook(self, *_, **__): pass
    def register_command(self, *_, **__): pass
    def register_tool(self, **kw): self.tools[kw["name"]] = kw
    def get_config(self, _key, default): return default
ctx = Ctx()
hw.register(ctx)
selection = ctx.tools["workflow"]["schema"]["description"]
check("registered selection names delegate_task", "delegate_task" in selection, selection)
check("registered selection names independent lanes / human gate / resumable graph",
      all(s in selection for s in ("independent lanes", "operator gate", "resumable graph")), selection)
check("registered selection avoids one or two independent calls",
      "one or two independent calls" in selection, selection)

# (1) quorum copy follows the post-flip runner: optional authored race,
#     zero-loss default race at n>=3, wait-all as the authored opt-out.
check("quorum copy says OPTIONAL", "quorum (OPTIONAL" in desc,
      desc[desc.find("quorum ("):desc.find("quorum (") + 200] if "quorum (" in desc else "no 'quorum (' segment")
check("quorum copy names the authored race", "authored race" in desc)
check("quorum copy keeps cancelled+failure-math semantics",
      "error_class 'cancelled'" in desc and "excluded from the failure math" in desc)
check("quorum copy names the default race at n>=3",
      "default race at n>=3" in desc and "n//2+1" in desc)
check("quorum copy states the zero-loss shape (un-started cancel, running land)",
      "UN-STARTED lanes cancel" in desc and "RUNNING lanes always land" in desc)
check("quorum copy: n<=2 and the quorum_mode opt-out wait for every item",
      "waits for every item" in desc and "quorum_mode" in desc)
check("quorum copy names the authored drain knob", "quorum_drain_s" in desc)
check("NO stale pre-flip 'there is NO default' claim", "there is NO default" not in desc)

# (2) provider sentence intact (lane-mate 0b68087111f35d85: alleged truncation).
PROVIDER_SENT = ("provider (optional explicit Hermes provider paired with model; "
                 "passed as --provider; when unset it is INHERITED from a "
                 "provider-qualified model alias/tier)")
check("provider sentence intact", PROVIDER_SENT in desc)

# (3) numeric-bound rejection names value AND cap (lane-mate a045f659db56185d).
errors = wfcommon.validate_graph_errors(
    [{"id": "n1", "type": "agent", "goal": "x", "max_turns": 240}])
msgs = [e["msg"] for e in errors]
check("max_turns=240 rejected", any("max_turns" in m for m in msgs), json.dumps(errors))
check("rejection names the value 240", any("240" in m for m in msgs), json.dumps(msgs))
check("rejection names the cap 200", any("cap 200" in m for m in msgs), json.dumps(msgs))

print("ALL-PASS" if ok else "FAILURES")
sys.exit(0 if ok else 1)
