#!/usr/bin/env python3
"""Screenshot driver for the RC11 capture fixture (see SHOOT.md for the story).

Serves proof/capture/ over one ONE-shot http.server (ES modules are CORS-blocked
on file://), drives the local Chrome-for-Testing headless binary, and writes a
PNG per (state, width). No dependencies beyond stdlib + a browser binary.

  python3 proof/capture/shoot.py --out DIR            # all states x both widths
  python3 proof/capture/shoot.py --out DIR --only fleet-expanded --widths 640
  CHROME=/path/to/chrome python3 proof/capture/shoot.py ...

Binary discovery order: $CHROME, then the usual suspects
(chromium / google-chrome / Chrome-for-Testing under /opt/hermes/tools).
Exits nonzero if any shot failed.
"""
import argparse
import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent


def write_manifest(out_dir, manifest):
    """ROUND-2 §0 cure, second half: the manifest is flushed after EVERY shot,
    atomically (tmp + os.replace), so a lap that dies halfway still carries the
    identity of every PNG it actually wrote."""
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--only", action="append", default=None)
    ap.add_argument("--widths", default="640,1600")
    ap.add_argument("--budget", type=int, default=6000, help="virtual-time-budget ms")
    args = ap.parse_args()
    chrome = find_chrome()
    widths = [int(w) for w in args.widths.split(",") if w.strip()]
    wanted = [s for s in STATES if not args.only or s[0] in args.only]
    args.out.mkdir(parents=True, exist_ok=True)

    # Serve the REPO ROOT so boot.mjs's '../../desktop/plugin.js' resolves;
    # the fixture lives at /proof/capture/ under that origin.
    class Quiet(SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass
    handler = partial(Quiet, directory=str(HERE.parent.parent))
    srv = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    manifest = {"chrome": chrome, "shots": []}
    fails = 0
    for state, note in wanted:
        for w in widths:
            vw, vh = WIDTHS[w]
            qs = {"state": state, **STATE_PARAMS.get(state, {})}
            url = f"http://127.0.0.1:{port}/proof/capture/index.html?" + "&".join(f"{k}={v}" for k, v in qs.items())
            png = args.out / f"rc11-{state}-{w}px.png"
            cmd = [chrome, "--headless", "--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage",
                   "--hide-scrollbars", "--force-device-scale-factor=1",
                   f"--virtual-time-budget={args.budget}",
                   f"--window-size={vw},{vh}", f"--screenshot={png}", url]
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
            ok = png.is_file() and png.stat().st_size > 1000
            fails += 0 if ok else 1
            print(("ok  " if ok else "FAIL") + f"  {png.name}"
                  + ("" if ok else f"  rc={p.returncode} {p.stderr[-300:]}"))
            row = {"file": png.name, "state": state, "width": w,
                   "note": note, "url": url.replace(f"127.0.0.1:{port}", "LOCAL")}
            # ROUND-2 §0 (identity cure, operator: "hash each PNG into the
            # manifest as written"): the hash is computed from the BYTES ON
            # DISK at the instant the shot lands, so a later score can name the
            # exact file its pixels came from. A shot that never landed gets no
            # hash — an absent hash is honest absence, never a placeholder.
            if ok:
                row["sha256"] = hashlib.sha256(png.read_bytes()).hexdigest()
                row["bytes"] = png.stat().st_size
            manifest["shots"].append(row)
            # Written after EVERY shot (atomic tmp+rename): a crash mid-lap
            # leaves the provenance of the shots that did land, not an empty file.
            write_manifest(args.out, manifest)
    srv.shutdown()
    print(f"{len(wanted) * len(widths) - fails}/{len(wanted) * len(widths)} shots written; manifest: {args.out / 'manifest.json'}")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
