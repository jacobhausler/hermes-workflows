#!/usr/bin/env python3
"""Browser-level regression for fresh demo-steer fixture distribution.

Runs frame 17 and the explicit item-14 witness against real pinned Chrome.
This is a proof-only test, not auto-discovered by the package suite.
"""
import argparse
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
NODE = Path(os.environ.get("NODE", "/usr/local/bin/node"))
CHROME = Path(os.environ.get(
    "CHROME", "/opt/hermes/tools/chromium-1254/chrome-linux64/chrome"))
OUT_ROOT = None


class FreshDemoSteerIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if OUT_ROOT is None:
            raise RuntimeError("--out-root is required")
        cls.out = OUT_ROOT
        cls.out.mkdir(parents=True, exist_ok=False)
        cls.env = dict(os.environ, NODE=str(NODE), CHROME=str(CHROME))
        if not NODE.is_file() or not CHROME.is_file():
            raise RuntimeError(f"pinned browser tool missing: node={NODE} chrome={CHROME}")
        version = subprocess.check_output([str(NODE), "--version"], text=True).strip()
        if not version.startswith("v26."):
            raise RuntimeError(f"expected pinned Node 26, got {version}")

    def run_saved(self, name, argv):
        result = subprocess.run(argv, cwd=ROOT, env=self.env, text=True,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               timeout=600)
        (self.out / f"{name}.stdout.log").write_text(result.stdout, encoding="utf-8")
        (self.out / f"{name}.stderr.log").write_text(result.stderr, encoding="utf-8")
        return result

    def test_frame17_serves_fresh_finished_demo_steer(self):
        capture_dir = self.out / "frame17"
        result = self.run_saved("frame17", [
            str(NODE), str(ROOT / "proof/capture/shoot-frames.mjs"),
            "--out", str(capture_dir), "--only", "17-tray-expanded.png",
        ])
        self.assertEqual(result.returncode, 0,
                         f"frame-17 capture failed; see {self.out / 'frame17.stdout.log'}\n{result.stderr[-3000:]}")
        manifest = json.loads((capture_dir / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest.get("head"), subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip())
        self.assertEqual(len(manifest.get("frames", [])), 1)
        frame = manifest["frames"][0]
        self.assertTrue(frame.get("shot"), frame.get("notes"))
        scene = frame.get("scene_probe") or {}
        self.assertEqual(scene.get("status"), "fixture_pass", scene)
        self.assertIn("demo-steer", scene.get("visible_tray_run_ids", []), scene)
        proof = scene.get("demo_steer_proof") or {}
        self.assertEqual(proof.get("status"), "verified_engine_projection", proof)
        self.assertEqual(proof.get("engine_head"), manifest.get("head"), proof)
        self.assertIs(proof.get("actual_host"), False, proof)

    def test_item14_witness_passes_all_68_checks_with_fresh_demo_steer(self):
        evidence = self.out / "item14.json"
        result = self.run_saved("item14", [
            str(NODE), str(HERE / "r5-tray-accept14.mjs"), "--out", str(evidence),
        ])
        summary = f"{result.stdout[-5000:]}\n{result.stderr[-2000:]}"
        self.assertEqual(result.returncode, 0,
                         f"item-14 witness failed; see {evidence}\n{summary}")
        self.assertIn("r5-tray-accept14: 68/68 checks pass", result.stdout, summary)
        report = json.loads(evidence.read_text(encoding="utf-8"))
        self.assertIsNone(report.get("aborted"), report.get("aborted"))
        self.assertEqual(len(report.get("scenes", [])), 6, report.get("scenes"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--out-root", required=True, type=Path)
    args, remaining = parser.parse_known_args()
    OUT_ROOT = args.out_root.resolve()
    unittest.main(argv=[sys.argv[0], *remaining], verbosity=2)
