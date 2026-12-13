#!/usr/bin/env python3
"""Screenshot driver for the RC11 capture fixture (see SHOOT.md).

Serves proof/capture/ over local HTTP, generates and verifies the fresh
frame-11 engine payload through the shared Node helper, then drives headless
Chrome. A shot is successful only when its rendered scene is ready and clean,
not merely because Chrome wrote a large PNG.

  python3 proof/capture/shoot.py --out DIR
  python3 proof/capture/shoot.py --out DIR --only empty --widths 640
  CHROME=/path/to/chrome NODE=/path/to/node python3 proof/capture/shoot.py ...
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
FRAME11_PAYLOAD_ROUTE = "/__frame11-steer-payload.json"


def write_manifest(out_dir, manifest):
    """Atomically retain each landed shot and its provenance."""
    tmp = out_dir / "manifest.json.tmp"
    tmp.write_text(json.dumps(manifest, indent=1))
    os.replace(tmp, out_dir / "manifest.json")


# (state param, page note) — the matrix mirrors SHOOT.md; keep in step.
STATES = [
    ("fleet", "record page (held run) + pane fleet + composer strip"),
    ("fleet-expanded", "fan-out stack expanded: item cards under the stack"),
    ("panel", "NodePanel drawer over the record (lanes selected)"),
    ("gate-answered", "held gate answered 'approve' — receipt-in-place + ledger line"),
    ("incident", "failed node + blocked downstream, dead-dashed edges"),
    ("budge", "partial run closed at the budget cap (INERT badge)"),
    ("empty", "empty census: one centred landing cluster 'No runs yet.' + 44px Refresh; rail keeps one line"),
    ("skeleton", "cold mount: pending header stack + ONE set of five empty plates; rail keeps 'counting…'"),
    ("directive", "::workflow directive card in transcript chrome"),
    ("fanstrip", "frame 10: wide fan as one mini card, 6x4 five-tone arm grid, cancelled arm picked"),
]
STATE_PARAMS = {
    "panel": {"run": "demo-hold", "node": "lanes"},
    "fleet-expanded": {"run": "demo-hold"},
    "gate-answered": {"run": "demo-hold"},
    "incident": {"run": "demo-incident"},
    "budge": {"run": "demo-budge"},
    "directive": {"run": "demo-archive"},
    "fanstrip": {"run": "demo-fan24-live", "node": "fan"},
}
WIDTHS = {640: (640, 900), 1440: (1440, 1000), 1600: (1600, 1000)}


def make_handler(repo_root, payload_bytes, payload_route=FRAME11_PAYLOAD_ROUTE):
    """Create the local fixture handler; None deliberately means route-missing."""
    class Quiet(SimpleHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def do_GET(self):
            if urlsplit(self.path).path == payload_route:
                if payload_bytes is None:
                    self.send_error(404, "frame 11 source proof unavailable")
                    return
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(payload_bytes)))
                self.end_headers()
                self.wfile.write(payload_bytes)
                return
            super().do_GET()

    return partial(Quiet, directory=str(repo_root))


def find_chrome():
    cand = [os.environ.get("CHROME")]
    cand += [shutil.which(n) for n in
             ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable")]
    import glob
    cand += sorted(glob.glob("/opt/hermes/tools/chromium-*/chrome-linux*/chrome"))
    cand += sorted(glob.glob(os.path.expanduser("~/.cache/ms-playwright/*/chrome-linux*/chrome")))
    for c in cand:
        if c and Path(c).is_file():
            return c
    raise SystemExit("no headless browser found — see SHOOT.md for supported binaries")


def find_node():
    cand = [os.environ.get("NODE"), shutil.which("node")]
    import glob
    cand += sorted(glob.glob("/opt/hermes/tools/node-*/bin/node"), reverse=True)
    for c in cand:
        if c and Path(c).is_file():
            return c
    raise SystemExit("no Node.js runtime found — set NODE; fresh frame-11 proof is required")


def generate_fresh_payload(node, repo_root, out_dir):
    """Use the shared Node generator/verifier and retain its engine evidence."""
    proof_dir = Path(tempfile.mkdtemp(prefix="frame11-source-proof-", dir=str(out_dir)))
    source = (
        "import { FRAME11_PAYLOAD_ROUTE, generateFreshDemoSteer } from './proof/capture/fresh-demo-steer.mjs';"
        "const fresh = generateFreshDemoSteer({ repoRoot: process.cwd(), outDir: process.env.RC11_PROOF_OUT });"
        "process.stdout.write(JSON.stringify({ route: FRAME11_PAYLOAD_ROUTE, meta: fresh.meta }));"
    )
    env = dict(os.environ)
    env.update({"RC11_PROOF_OUT": str(proof_dir), "PYTHON": sys.executable})
    result = subprocess.run(
        [node, "--input-type=module", "-e", source], cwd=repo_root, env=env,
        capture_output=True, text=True, timeout=240,
    )
    if result.returncode != 0:
        raise RuntimeError("fresh demo-steer engine generation failed: "
                           + (result.stderr or result.stdout or str(result.returncode))[-2000:])
    generated = json.loads(result.stdout)
    route = generated.get("route")
    meta = generated.get("meta")
    if route != FRAME11_PAYLOAD_ROUTE or not isinstance(meta, dict):
        raise RuntimeError("fresh demo-steer helper returned an unexpected route or metadata")
    payload_path = Path(meta.get("payload_json", "")).resolve()
    if not payload_path.is_relative_to(proof_dir.resolve()) or not payload_path.is_file():
        raise RuntimeError("fresh demo-steer helper returned a payload outside its evidence directory")
    payload = payload_path.read_bytes()
    if not payload:
        raise RuntimeError("verified fresh demo-steer payload is empty")
    return route, meta, payload


def capture_one(node, chrome, url, png, state, width, height, budget):
    """Use CDP to capture only after the page exposes its completed scene."""
    png.unlink(missing_ok=True)
    result = subprocess.run(
        [node, str(HERE / "shoot-one.mjs"), chrome, url, state,
         str(width), str(height), str(budget), str(png)],
        capture_output=True, text=True, timeout=max(120, budget / 1000 + 30),
    )
    try:
        data = json.loads(result.stdout)
    except (json.JSONDecodeError, TypeError):
        return {
            "ok": False,
            "scene": {"ready": False, "ready_state": None, "app_nodes": 0, "error": ""},
            "failures": ["CDP helper returned no valid JSON: "
                         + (result.stderr or result.stdout or str(result.returncode))[-1000:]],
            "returncode": result.returncode,
            "stderr": result.stderr[-1000:],
            "bytes": png.stat().st_size if png.is_file() else None,
        }
    scene = data.get("scene", {})
    failures = list(data.get("failures", []))
    if result.returncode != 0 and not failures:
        failures.append(f"CDP helper exited {result.returncode}")
    if not png.is_file():
        failures.append("Chrome did not write a PNG")
    elif png.stat().st_size <= 1000:
        failures.append(f"PNG is too small ({png.stat().st_size} bytes)")
    return {
        "ok": not failures and bool(data.get("ok")),
        "scene": scene,
        "failures": failures,
        "returncode": result.returncode,
        "stderr": result.stderr[-1000:],
        "bytes": png.stat().st_size if png.is_file() else None,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--only", action="append", default=None)
    ap.add_argument("--widths", default="640,1600")
    ap.add_argument("--budget", type=int, default=15000, help="scene-ready timeout in ms")
    args = ap.parse_args()
    chrome = find_chrome()
    node = find_node()
    node_version = subprocess.check_output([node, "--version"], text=True).strip()
    chrome_version = subprocess.check_output([chrome, "--version"], text=True).strip()
    widths = [int(w) for w in args.widths.split(",") if w.strip()]
    wanted = [s for s in STATES if not args.only or s[0] in args.only]
    args.out.mkdir(parents=True, exist_ok=True)

    try:
        payload_route, proof_meta, payload_bytes = generate_fresh_payload(
            node, HERE.parent.parent, args.out)
    except Exception as exc:
        write_manifest(args.out, {
            "chrome": chrome,
            "chrome_version": chrome_version,
            "node": {"path": node, "version": node_version},
            "shots": [],
            "capture_error": str(exc),
        })
        print(f"FAIL fresh frame-11 source proof: {exc}")
        sys.exit(1)

    handler = make_handler(HERE.parent.parent, payload_bytes, payload_route)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    manifest = {
        "chrome": chrome,
        "chrome_version": chrome_version,
        "node": {"path": node, "version": node_version},
        "frame11_source_proof": proof_meta,
        "shots": [],
    }
    write_manifest(args.out, manifest)
    fails = 0
    for state, note in wanted:
        for w in widths:
            vw, vh = WIDTHS[w]
            qs = {"state": state, **STATE_PARAMS.get(state, {})}
            url = f"http://127.0.0.1:{port}/proof/capture/index.html?" + "&".join(f"{k}={v}" for k, v in qs.items())
            png = args.out / f"rc11-{state}-{w}px.png"
            result = capture_one(node, chrome, url, png, state, vw, vh, args.budget)
            ok = result["ok"]
            fails += 0 if ok else 1
            print(("ok  " if ok else "FAIL") + f"  {png.name}"
                  + ("" if ok else "  " + "; ".join(result["failures"])))
            row = {
                "file": png.name,
                "state": state,
                "width": w,
                "note": note,
                "url": url.replace(f"127.0.0.1:{port}", "LOCAL"),
                "scene": {key: result["scene"][key]
                          for key in ("ready", "ready_state", "app_nodes", "error")},
            }
            if ok:
                row["sha256"] = hashlib.sha256(png.read_bytes()).hexdigest()
                row["bytes"] = result["bytes"]
            else:
                row["error"] = "; ".join(result["failures"])
            manifest["shots"].append(row)
            write_manifest(args.out, manifest)
    srv.shutdown()
    print(f"{len(wanted) * len(widths) - fails}/{len(wanted) * len(widths)} shots written; manifest: {args.out / 'manifest.json'}")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
