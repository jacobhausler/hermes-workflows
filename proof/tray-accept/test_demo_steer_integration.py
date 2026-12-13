#!/usr/bin/env python3
"""Browser-level regression for fresh demo-steer fixture distribution.

Runs the tray capture and the complete item-14 witness against explicit
browser/tool paths. This is a proof-only test, not suite auto-discovery.
"""
import argparse
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

ARGS = None


class FreshDemoSteerIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if ARGS is None:
            raise RuntimeError("--repo-root, --node, --chrome, --python, --tmpdir and --out-root are required")
        paths = (ARGS.repo_root, ARGS.node, ARGS.chrome, ARGS.python, ARGS.tmpdir, ARGS.out_root)
        if any(not path.is_absolute() for path in paths):
            raise RuntimeError("all path arguments must be absolute")
        cls.root = ARGS.repo_root.resolve()
        cls.here = cls.root / "proof" / "tray-accept"
        cls.node = ARGS.node.resolve()
        cls.chrome = ARGS.chrome.resolve()
        cls.python = ARGS.python.resolve()
        cls.tmpdir = ARGS.tmpdir.resolve()
        cls.out = ARGS.out_root.resolve()
        if not cls.root.is_dir():
            raise RuntimeError(f"repo root is not a directory: {cls.root}")
        if any(not tool.is_file() for tool in (cls.node, cls.chrome, cls.python)):
            raise RuntimeError(f"tool path missing: node={cls.node} chrome={cls.chrome} python={cls.python}")
        if not cls.tmpdir.is_dir():
            raise RuntimeError(f"--tmpdir must be an existing private directory: {cls.tmpdir}")
        if cls.out == cls.root or cls.root in cls.out.parents:
            raise RuntimeError("--out-root must be outside the checkout")
        cls.out.mkdir(parents=True, exist_ok=False)
        cls.env = {
            "PATH": os.pathsep.join(dict.fromkeys((
                str(cls.node.parent), str(cls.python.parent), str(cls.chrome.parent),
                "/usr/bin", "/bin", "/usr/local/bin"
            ))),
            "HOME": str(cls.tmpdir),
            "TMPDIR": str(cls.tmpdir),
            "LANG": "C.UTF-8",
            "LC_ALL": "C.UTF-8",
            "NODE": str(cls.node),
            "CHROME": str(cls.chrome),
            "PYTHON": str(cls.python),
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        version = subprocess.check_output([str(cls.node), "--version"], text=True,
                                          env=cls.env).strip()
        if not version.startswith("v26."):
            raise RuntimeError(f"expected Node 26, got {version}")

    def run_saved(self, name, argv):
        result = subprocess.run(argv, cwd=self.root, env=self.env, text=True,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                timeout=600)
        (self.out / f"{name}.stdout.log").write_text(result.stdout, encoding="utf-8")
        (self.out / f"{name}.stderr.log").write_text(result.stderr, encoding="utf-8")
        return result

    def test_frame17_proves_active_tray_and_retained_finished_fleet_history(self):
        capture_dir = self.out / "frame17"
        result = self.run_saved("frame17", [
            str(self.node), str(self.root / "proof/capture/shoot-frames.mjs"),
            "--out", str(capture_dir), "--only", "17-tray-expanded.png",
        ])
        self.assertEqual(result.returncode, 0,
                         f"frame-17 capture failed; see {self.out / 'frame17.stdout.log'}\n{result.stderr[-3000:]}")
        manifest = json.loads((capture_dir / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest.get("head"), subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=self.root, text=True, env=self.env).strip())
        frames = manifest.get("frames", [])
        self.assertEqual([row.get("frame") for row in frames], ["17-tray-expanded.png"])
        frame = frames[0]
        self.assertTrue(frame.get("shot"), frame.get("notes"))
        scene = frame.get("scene_probe") or {}
        self.assertEqual(scene.get("status"), "fixture_pass", scene)
        self.assertEqual(scene.get("fleet_source"), "frames", scene)
        self.assertEqual((scene.get("census") or {}).get("source"), "fixture response runs", scene)
        self.assertEqual(scene.get("focused_owned_run_ids"),
                         ["demo-budge", "demo-hold", "demo-model", "demo-steer"], scene)
        self.assertEqual(scene.get("visible_tray_run_ids"),
                         ["demo-budge", "demo-hold", "demo-model"], scene)
        self.assertEqual(scene.get("demo_steer_status"), "done", scene)
        self.assertIn("demo-steer", scene["focused_owned_run_ids"])
        self.assertNotIn("demo-steer", scene["visible_tray_run_ids"])
        proof = scene.get("demo_steer_proof") or {}
        self.assertEqual(proof.get("status"), "verified_engine_projection", proof)
        self.assertEqual(proof.get("run_id"), "demo-steer", proof)
        self.assertEqual(proof.get("engine_head"), manifest.get("head"), proof)
        self.assertIs(proof.get("actual_host"), False, proof)

    def test_item14_witness_completes_without_a_check_count_pin(self):
        evidence = self.out / "item14.json"
        result = self.run_saved("item14", [
            str(self.node), str(self.here / "r5-tray-accept14.mjs"), "--out", str(evidence),
        ])
        summary = f"{result.stdout[-5000:]}\n{result.stderr[-2000:]}"
        self.assertEqual(result.returncode, 0,
                         f"item-14 witness failed; see {evidence}\n{summary}")
        report = json.loads(evidence.read_text(encoding="utf-8"))
        self.assertIsNone(report.get("aborted"), report.get("aborted"))
        self.assertTrue(report.get("browser"), report)
        scenes = {row.get("name") for row in report.get("scenes", [])}
        required_scenes = {
            "tray-1440", "tray-720", "tray-640",
            "tray-1440-reflow-640", "tray-720-reflow-1440", "tray-640-reflow-1440",
        }
        self.assertTrue(required_scenes.issubset(scenes),
                        f"full item-14 width/reflow witness missing: {required_scenes - scenes}")
        reachability = report.get("reachability") or {}
        self.assertEqual(reachability.get("target"), "demo-model Open button", reachability)
        self.assertEqual(reachability.get("readyForWheel"), "tray-expanded", reachability)
        self.assertEqual(reachability.get("readyForTab"), "tray-expanded", reachability)
        self.assertEqual(((reachability.get("tabTarget") or {}).get("active") or {}).get("rowId"),
                         "demo-model", reachability)
        screenshot = reachability.get("screenshot")
        self.assertTrue(screenshot and Path(screenshot).is_file(), reachability)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo-root", required=True, type=Path)
    parser.add_argument("--node", required=True, type=Path)
    parser.add_argument("--chrome", required=True, type=Path)
    parser.add_argument("--python", required=True, type=Path)
    parser.add_argument("--tmpdir", required=True, type=Path)
    parser.add_argument("--out-root", required=True, type=Path)
    ARGS, remaining = parser.parse_known_args()
    unittest.main(argv=[sys.argv[0], *remaining], verbosity=2)
