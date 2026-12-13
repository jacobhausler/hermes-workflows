#!/usr/bin/env python3
"""End-to-end frame-11 source-binding regression; standalone, no pytest."""
import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
NODE = Path(os.environ.get("NODE", "/usr/local/bin/node"))
CHROME = Path(os.environ.get(
    "CHROME", "/opt/hermes/tools/chromium-1254/chrome-linux64/chrome"))


def run(label, argv, cwd, env, out_dir):
    result = subprocess.run(argv, cwd=cwd, env=env, text=True,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    (out_dir / f"{label}.stdout.log").write_text(result.stdout, encoding="utf-8")
    (out_dir / f"{label}.stderr.log").write_text(result.stderr, encoding="utf-8")
    print(f"{label}: rc={result.returncode}")
    if result.stdout.strip():
        print(result.stdout.strip())
    if result.stderr.strip():
        print(result.stderr.strip())
    return result


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True, type=Path,
                    help="new durable directory for logs and frame evidence")
    args = ap.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)

    node_version = subprocess.check_output([str(NODE), "--version"], text=True).strip()
    if not node_version.startswith("v26."):
        raise SystemExit(f"expected pinned Node 26 at {NODE}, got {node_version}")
    if not CHROME.is_file():
        raise SystemExit(f"pinned Chrome not found: {CHROME}")
    print(f"Node={NODE} {node_version}; Chrome={CHROME}")

    payloads = HERE / "mock" / "payloads.mjs"
    payload_sha_before = sha256(payloads)
    source_proof = out / "generator-proof"
    generator_work = out / "generator-work"
    env = dict(os.environ)
    env.update({
        "CHROME": str(CHROME),
        "RC11_PROOF_OUT": str(source_proof),
        "RC11_GEN_ROOT": str(generator_work),
    })
    generated = run("generator", [
        sys.executable, str(HERE / "make-mock.py"),
        "--steer-proof-only", "--proof-out", str(source_proof),
    ], REPO, env, out)
    if generated.returncode:
        raise SystemExit(f"proof generation failed; logs in {out}")

    proof_path = source_proof / "frame11-demo-steer-proof.json"
    event_path = source_proof / "frame11-demo-steer-events.jsonl"
    if not proof_path.is_file() or not event_path.is_file():
        raise SystemExit(f"proof-only generation omitted its proof or event log: {source_proof}")
    proof = json.loads(proof_path.read_text(encoding="utf-8"))
    event_bytes = event_path.read_bytes()
    if proof.get("engine_head") != subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=REPO, text=True).strip():
        raise SystemExit("generated proof is not bound to this checkout HEAD")
    if proof.get("event_log", {}).get("sha256") != hashlib.sha256(event_bytes).hexdigest():
        raise SystemExit("generated proof does not hash its retained event log")

    shots = out / "capture"
    env["CHROME"] = str(CHROME)
    captured = run("capture", [
        str(NODE), str(HERE / "shoot-frames.mjs"), "--out", str(shots),
        "--only", "11-steer-queued.png",
    ], REPO, env, out)
    if captured.returncode:
        manifest_path = shots / "manifest.json"
        summary = ""
        if manifest_path.is_file():
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            summary = json.dumps(manifest.get("frames", []), indent=1)
        raise SystemExit(
            f"frame-11 fresh-proof capture failed; manifest={manifest_path}\n{summary}\n"
            f"logs in {out}")

    manifest_path = shots / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    frames = manifest.get("frames", [])
    if len(frames) != 1 or frames[0].get("frame") != "11-steer-queued.png":
        raise SystemExit(f"unexpected frame roster: {frames!r}")
    frame = frames[0]
    shot_path = shots / "11-steer-queued.png"
    if frame.get("shot") != str(shot_path) or not shot_path.is_file():
        raise SystemExit(f"frame 11 image missing or unbound: {frame!r}")
    proof_meta = manifest.get("frame11_source_proof") or {}
    captured_proof_path = Path(proof_meta.get("proof_json", ""))
    captured_event_path = Path(proof_meta.get("event_log", ""))
    if not captured_proof_path.is_file() or not captured_event_path.is_file():
        raise SystemExit(f"capture manifest lacks retained source proof/log: {proof_meta!r}")
    captured_proof = json.loads(captured_proof_path.read_text(encoding="utf-8"))
    captured_events = captured_event_path.read_bytes()
    if captured_proof.get("engine_head") != manifest.get("head"):
        raise SystemExit("capture proof engine_head differs from outer capture head")
    if captured_proof.get("event_log", {}).get("sha256") != hashlib.sha256(captured_events).hexdigest():
        raise SystemExit("capture proof event-log hash does not match retained bytes")
    scene = frame.get("scene_probe") or {}
    steer = scene.get("steer") or {}
    if scene.get("status") != "engine_projection_and_chrome_verified":
        raise SystemExit(f"frame-11 source/Chrome guard did not pass: {scene.get('status')!r}")
    if steer.get("status") != "verified_engine_projection":
        raise SystemExit(f"frame-11 engine projection did not pass: {steer.get('status')!r}")
    if not steer.get("capture_source_binding", {}).get("verified"):
        raise SystemExit("frame-11 capture lacks source-log/hash binding")
    if steer.get("actual_host") is not False:
        raise SystemExit("fixture capture falsely claims installed-app attribution")
    if sha256(payloads) != payload_sha_before:
        raise SystemExit("normal capture changed tracked mock/payloads.mjs")

    env["RC11_FRAME11_PROOF_DIR"] = str(captured_proof_path.parent)
    env["RC11_REPO_ROOT"] = str(REPO)
    proof_tests = run("proof-negative-controls", [
        str(NODE), "--test", str(HERE / "test_frame11_proof.mjs"),
    ], REPO, env, out)
    if proof_tests.returncode:
        raise SystemExit(f"frame-11 negative controls failed; logs in {out}")

    print(json.dumps({
        "result": "PASS",
        "head": manifest["head"],
        "shot": str(shot_path),
        "shot_bytes": shot_path.stat().st_size,
        "shot_sha256": sha256(shot_path),
        "proof_json": str(captured_proof_path),
        "event_log": str(captured_event_path),
        "event_log_sha256": captured_proof["event_log"]["sha256"],
        "manifest": str(manifest_path),
        "logs": str(out),
        "tracked_payload_unchanged": True,
        "negative_controls": "pass",
    }, indent=2))


if __name__ == "__main__":
    main()
