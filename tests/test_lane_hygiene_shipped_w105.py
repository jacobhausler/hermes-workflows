#!/usr/bin/env python3
"""w1-05: render lane guidance from what actually shipped, never from the checkout.

`scripts/lane_recover.py` and `scripts/lane-recovery.md` are declared
SOURCE_ONLY in pack.py and never travel in the release ZIP, yet the injected
build-lane preamble (and the timeout re-drive refusal) told a dying packed lane
to run them. Here the same runner module is exercised twice — once in a packed
root (no `scripts/`) and once beside the checkout files — and the rendered text
must follow the availability:

  A1 packed: no path into the source-only `scripts/` dir, the journal-replay
     aid is disclosed as `in-repo only`, and the surviving exits (durable work
     dir / banked corpus / resume or amend) are the ones named;
  A2 checkout: the same lines name the exact command and its write-up;
  A3 packer roster law: no basename declared in pack.py SOURCE_ONLY_SCRIPTS or
     SOURCE_ONLY_TESTS is named by the packed render (one member source, the
     packer's own, never a second resolver here);
  A4 the timeout re-drive refusal follows the SAME availability rule;
  A5 the RED-by-checkout ban and the one sanctioned reload form are unchanged
     in both modes; frame shapes (recon / undeclared) still get nothing.
"""
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROBE = """
import json, sys
sys.path.insert(0, sys.argv[1])
import wf
print(json.dumps({
    "texts": [wf._lane_hygiene_preamble(node) for node in
              ({'shape': 'build'}, {'repo': 'lane'}, {'shape': 'review'}, {})],
    "clause": [wf._lane_replay_clause("run-1", "work")],
}))
"""


def _pack_roster():
    spec = importlib.util.spec_from_file_location("lane_pack_roster", ROOT / "scripts/pack.py")
    assert spec is not None and spec.loader is not None
    pack = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pack)
    # Denylist model: a source-only script is any scripts/ row in DENIED_PATHS
    # (the old SOURCE_ONLY_SCRIPTS table was folded into that one authority),
    # and the test rows keep their reason ledger.
    scripts = {Path(n).name for n in pack.DENIED_PATHS
               if str(n).startswith("scripts/")}
    return scripts | {Path(n).name for n in pack.SOURCE_ONLY_TESTS}


class LaneRecoveryGuidance(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="lane-hygiene-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        for name in ("wf.py", "wfcommon.py", "outcome.py", "park_watch.py"):
            shutil.copyfile(ROOT / name, self.root / name)

    def render(self):
        out = subprocess.check_output([sys.executable, "-B", "-c", PROBE, str(self.root)],
                                      cwd=str(ROOT), text=True, timeout=60)
        return json.loads(out)

    def test_packed_root_offers_banked_work_not_journal_replay(self):
        probe = self.render()
        packed, repo_prompt, review, plain = probe["texts"]
        clause = probe["clause"][0]
        self.assertEqual((repo_prompt, review, plain), (packed, "", ""))
        self.assertIn("in-repo only", packed)
        self.assertIn("in-repo only", clause)
        self.assertNotIn("scripts/", packed)
        self.assertNotIn("lane_recover.py", clause)
        self.assertIn("durable work dir", packed)
        self.assertIn("resume or amend", packed)
        for text in (packed, clause):
            self.assertIn("banked corpus", text)

        # Presence markers only: the renderer must inspect, not execute, these files.
        (self.root / "scripts").mkdir()
        (self.root / "scripts/lane_recover.py").touch()
        (self.root / "scripts/lane-recovery.md").touch()
        probe = self.render()
        checkout = probe["texts"][0]
        self.assertIn("scripts/lane-recovery.md", checkout)
        self.assertIn("`scripts/lane_recover.py` (--profile/--skey or --run/--node)", checkout)
        self.assertIn("scripts/lane_recover.py --run run-1 --node work", probe["clause"][0])
        for text in (packed, checkout):
            self.assertIn("git restore --source=<base>", text)
            self.assertIn("BEFORE the cap", text)
            self.assertIn("curl -X POST /-/reload", text)

    def test_packed_render_never_names_a_source_only_member(self):
        packed = self.render()["texts"][0]
        named = sorted(name for name in _pack_roster() if name in packed)
        self.assertEqual(named, [], "packed lane text names a member the pack withholds")


if __name__ == "__main__":
    unittest.main(verbosity=2)
