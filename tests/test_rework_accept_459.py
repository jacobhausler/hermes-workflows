#!/usr/bin/env python3
"""#459 G3 (est-vp148 spike; engine wired by est-sy342.4): `rework` is
GRAMMAR-ACCEPTED AND LAUNCH-ACCEPTED — the full validator law now guards it.

The spike pinned acceptance + a typed launch refusal; the loop slice (this
row) replaced the refusal with the scheduler hook (wf.py `_rework_pass`,
tests/test_rework_loop_459.py holds the executable end-to-end acceptance).
What this file keeps pinning is the DOOR LAW, which got stricter:
  (1) a well-formed rework (solo agent carrier, solo ANCESTOR agent target,
      max_iters in [1, 8]) carries NO validator defect on the key;
  (2) malformed shapes are refused by name (non-agent carrier, unknown to,
      NON-ANCESTOR to, self-loop, out-of-range max_iters, fan-out carrier);
  (3) the launch refusal is GONE: no `_rework_refusal` remains on the door
      module, and the key is in the closed agent key set — a run/amend with a
      well-formed rework passes the door.

Standalone script (no pytest):
  python3 tests/test_rework_accept_459.py
"""
import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("wf_door_459g3", ROOT / "__init__.py")
door = importlib.util.module_from_spec(spec)
spec.loader.exec_module(door)
import sys
sys.path.insert(0, str(ROOT))
import wfcommon


def _nodes(rework_val, carrier_type="agent", extra=None):
    n = {"id": "verdict", "type": carrier_type, "after": ["build"]}
    if carrier_type == "agent":
        n["goal"] = "judge"
    if rework_val is not None:
        n["rework"] = rework_val
    nodes = [{"id": "build", "type": "agent", "goal": "build it"}, n]
    return nodes + (extra or [])


def _defs(nodes):
    return [d for d in wfcommon.validate_graph_errors(nodes)
            if "rework" in str(d.get("field", "")) or "rework" in str(d.get("msg", ""))]


class ReworkAccept459(unittest.TestCase):
    def test_wellformed_accepted(self):
        self.assertEqual(_defs(_nodes({"to": "build", "max_iters": 3})), [])

    def test_non_agent_carrier_refused(self):
        self.assertTrue(_defs(_nodes({"to": "build"}, carrier_type="gate")))

    def test_unknown_target_refused(self):
        self.assertTrue(_defs(_nodes({"to": "ghost"})))

    def test_self_loop_refused(self):
        self.assertTrue(_defs(_nodes({"to": "verdict"})))

    def test_non_ancestor_target_refused(self):
        # The loop-back edge must run UPSTREAM: a sibling the carrier does not
        # depend on would re-drive a node whose output the carrier never saw.
        sib = [{"id": "sibling", "type": "agent", "goal": "parallel work"}]
        self.assertTrue(_defs(_nodes({"to": "sibling"}, extra=sib)))

    def test_max_iters_bounds(self):
        for bad in (0, 9, "3", True, 2.5):
            self.assertTrue(_defs(_nodes({"to": "build", "max_iters": bad})), f"value {bad!r} accepted")

    def test_fanout_carrier_refused(self):
        nodes = _nodes({"to": "build"})
        nodes[1]["fanout"] = {"items": ["a"]}
        self.assertTrue(_defs(nodes))

    def test_launch_refusal_removed(self):
        # The engine loop is wired: the door no longer refuses the key, and a
        # well-formed rework graph passes the door validators cleanly.
        self.assertFalse(hasattr(door, "_rework_refusal"))
        self.assertIn("rework", wfcommon.AGENT_KEYS)
        graph = {"name": "loop", "nodes": _nodes({"to": "build", "max_iters": 2})}
        self.assertIsNone(door._validation_error(graph))


if __name__ == "__main__":
    unittest.main(verbosity=2)
