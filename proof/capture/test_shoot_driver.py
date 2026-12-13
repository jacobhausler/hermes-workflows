#!/usr/bin/env python3
"""The documented capture path must reject a missing proof route, even with a PNG."""
import argparse
import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

from shoot import FRAME11_PAYLOAD_ROUTE, capture_one, find_chrome, find_node, make_handler

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    chrome = find_chrome()
    node = find_node()

    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(REPO, None))
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    try:
        route_url = f"http://127.0.0.1:{server.server_address[1]}{FRAME11_PAYLOAD_ROUTE}"
        try:
            urllib.request.urlopen(route_url, timeout=10)
            raise AssertionError("missing frame-11 payload route unexpectedly returned success")
        except urllib.error.HTTPError as exc:
            route_status = exc.code
        if route_status != 404:
            raise AssertionError(f"missing route returned HTTP {route_status}, expected 404")

        port = server.server_address[1]
        url = f"http://127.0.0.1:{port}/proof/capture/index.html?state=empty"
        png = out / "missing-route-empty-640.png"
        result = capture_one(node, chrome, url, png, "empty", 640, 900, 6000)
        if result["bytes"] is None or result["bytes"] <= 1000:
            raise AssertionError("negative control did not produce the formerly false-green-sized PNG")
        if "HTTP 404" not in result["scene"]["error"]:
            raise AssertionError(f"rendered error did not identify missing proof route: {result['scene']!r}")
        if result["ok"] or result["returncode"] == 0:
            raise AssertionError("driver accepted the missing-route screenshot as ready")

        evidence = {
            "result": "PASS",
            "route": FRAME11_PAYLOAD_ROUTE,
            "route_status": route_status,
            "state": "empty",
            "width": 640,
            "png": str(png),
            "png_bytes": result["bytes"],
            "scene_ready": result["scene"]["ready"],
            "ready_state": result["scene"]["ready_state"],
            "ready_attr": result["scene"]["ready_attr"],
            "error": result["scene"]["error"],
            "driver_fail_closed": not result["ok"],
            "failure_reasons": result["failures"],
        }
        (out / "result.json").write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(evidence, indent=2))
    finally:
        server.shutdown()
        server.server_close()
        worker.join(timeout=5)


if __name__ == "__main__":
    main()
