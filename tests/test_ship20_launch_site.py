#!/usr/bin/env python3
"""Ship20 launch-site checks (bd_2026-11-13-s20-launch-site).

Structural half: index.html local refs resolve, shipped render assets verify
against their SHA256SUMS, ffprobe durations match the sealed registry
(45 s / 135 s), external links stay inside the frozen destination allow-list
(hosted demo is HOLD per proof/demo-destination.md), and every cut carries its
fixture labeling.

Live half: serves the site on 127.0.0.1 and drives the estate
chrome-headless-shell over raw CDP (stdlib websocket) to assert both videos
emit loadedmetadata at their sealed durations, all 11 stills decode, and the
page loads with zero console errors and zero failed requests. Prints
`SKIP browser` (green) when no shell binary is present.

PASS/FAIL lines, exit 0 = green (repo suite convention).
"""
import base64
import hashlib
import http.server
import json
import os
import re
import socket
import struct
import subprocess
import shutil
import sys
import tempfile
import threading
import time
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "launch" / "site"
FAILS = []
LAP = {}


def check(name, ok, detail=""):
    print(("PASS" if ok else "FAIL"), name, detail)
    if not ok:
        FAILS.append(name)


# ---------------------------------------------------------------- structural
def local_refs(html):
    class P(HTMLParser):
        def __init__(self):
            super().__init__()
            self.refs = []

        def handle_starttag(self, tag, attrs):
            d = dict(attrs)
            for a in ("src", "href", "poster"):
                v = d.get(a)
                if v and not v.startswith(("http", "data:", "#", "mailto:")):
                    self.refs.append(v)
    p = P()
    p.feed(html)
    return p.refs


ALLOWED_HOSTS = re.compile(
    r'^https://github\.com/(jacobhausler/hermes-workflows|NousResearch/hermes-agent)')


def structural():
    idx = SITE / "index.html"
    check("site/index.html exists", idx.is_file())
    if not idx.is_file():
        return
    html = idx.read_text()

    refs = local_refs(html)
    missing = [r for r in refs if not (SITE / r).is_file()]
    check("all local refs resolve", not missing, f"refs={len(refs)} missing={missing}")

    for sums in sorted(SITE.rglob("SHA256SUMS")):
        bad = []
        for line in sums.read_text().splitlines():
            line = line.strip()
            if not line:
                continue
            want, _, rel = line.partition("  ")
            p = sums.parent / rel.strip()
            got = hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else "ABSENT"
            if got != want:
                bad.append(rel)
        check(f"SHA256SUMS verify {sums.parent.name}", not bad, f"bad={bad}")

    for cut, dur, frames in (("video-overview", "45.000000", "1350"),
                             ("video-walk", "135.000000", "4050")):
        d = json.loads((SITE / cut / "ffprobe.json").read_text())
        check(f"{cut} sealed duration", d["format"]["duration"] == dur,
              d["format"]["duration"])
        check(f"{cut} sealed frame count", d["streams"][0]["nb_frames"] == frames,
              d["streams"][0]["nb_frames"])

    ext = sorted(set(re.findall(r'https?://[^\s"\'<>]+', html)))
    off = [u for u in ext if not ALLOWED_HOSTS.match(u)]
    check("external links inside frozen allow-list (hosted demo HOLD)", not off,
          f"offenders={off}")

    chips = html.count("fixture cut")
    check("both cuts carry fixture labeling", chips >= 2, f"chips={chips}")
    check("final-capture pend disclosed", "pends launch-capture" in html)
    check("11 scene stills referenced", html.count("<img ") == 11,
          f"imgs={html.count('<img ')}")


# ------------------------------------------------------------ CDP browser leg
SHELL_REL = ("remotion/node_modules/.remotion/chrome-headless-shell/linux64"
             "/chrome-headless-shell-linux64/chrome-headless-shell")


def find_shell():
    env = os.environ.get("HERMES_HEADLESS_SHELL")
    if env and Path(env).is_file():
        return env
    roots = [Path.home() / ".hermes", Path.home()]
    ws = os.environ.get("REMOTION_WORKSPACE")
    if ws:
        roots.insert(0, Path(ws))
    for root in roots:
        c = root / SHELL_REL
        if c.is_file():
            return str(c)
    return None


class WS:
    """Minimum stdlib websocket client: text frames, masked, unsegmented sends."""

    def __init__(self, host, port, path):
        self.s = socket.create_connection((host, port), timeout=60)
        key = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall(
            (f"GET {path} HTTP/1.1\r\nHost: {host}:{port}\r\nUpgrade: websocket\r\n"
             f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\n"
             "Sec-WebSocket-Version: 13\r\n\r\n").encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            buf += self.s.recv(4096)
        assert b" 101 " in buf.split(b"\r\n")[0], buf[:120]
        self.buf = buf.split(b"\r\n\r\n", 1)[1]
        self.s.settimeout(60)

    def _need(self, n):
        while len(self.buf) < n:
            chunk = self.s.recv(65536)
            if not chunk:
                raise RuntimeError("ws closed")
            self.buf += chunk

    def send(self, text):
        payload = text.encode()
        n = len(payload)
        hdr = b"\x81"
        if n < 126:
            hdr += bytes([0x80 | n])
        elif n < 65536:
            hdr += bytes([0x80 | 126]) + struct.pack(">H", n)
        else:
            hdr += bytes([0x80 | 127]) + struct.pack(">Q", n)
        mask = os.urandom(4)
        self.s.sendall(hdr + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))

    def recv(self):
        msg = b""
        while True:
            self._need(2)
            b0, b1 = self.buf[0], self.buf[1]
            fin, op = b0 & 0x80, b0 & 0x0F
            ln = b1 & 0x7F
            off = 2
            if ln == 126:
                self._need(4)
                ln = struct.unpack(">H", self.buf[2:4])[0]
                off = 4
            elif ln == 127:
                self._need(10)
                ln = struct.unpack(">Q", self.buf[2:10])[0]
                off = 10
            self._need(off + ln)
            frag = self.buf[off:off + ln]
            self.buf = self.buf[off + ln:]
            if op == 8:
                raise RuntimeError("ws closed by peer")
            if op == 9:  # ping -> pong
                pong = b"\x8a\x80" + os.urandom(4)
                self.s.sendall(pong)
                continue
            msg += frag
            if fin:
                return json.loads(msg.decode())


def _split_ws_url(url):
    rest = url.split("://", 1)[1]
    hostport, _, path = rest.partition("/")
    host, _, port = hostport.partition(":")
    return host, int(port or 80), "/" + path


PROBE = """(async () => {
  const vids = [...document.querySelectorAll('video')];
  const metas = await Promise.all(vids.map(v => new Promise(res => {
    if (v.readyState >= 1) return res(v.duration);
    v.addEventListener('loadedmetadata', () => res(v.duration), {once:true});
    setTimeout(() => res(-1), 20000);
  })));
  vids.forEach(v => v.pause());
  const imgs = [...document.querySelectorAll('img')];
  await Promise.all(imgs.map(i => i.decode().catch(() => null)));
  return {title: document.title, nVideos: vids.length, durations: metas,
          nImgs: imgs.length, imgsLoaded: imgs.filter(i => i.naturalWidth > 0).length};
})()"""


def browser():
    shell = find_shell()
    if not shell:
        print("SKIP browser (no chrome-headless-shell; set HERMES_HEADLESS_SHELL)")
        return
    handler = lambda *a: http.server.SimpleHTTPRequestHandler(*a, directory=str(SITE))  # noqa: E731
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    site_port = srv.server_address[1]
    dbg = int(os.environ.get("LAUNCH_SITE_CDP_PORT", "0")) or _free_port()
    udd = tempfile.mkdtemp(prefix="launch-site-chrome.")
    proc = subprocess.Popen(
        [shell, "--headless", "--no-sandbox", "--disable-gpu",
         "--disable-dev-shm-usage", f"--user-data-dir={udd}",
         f"--remote-debugging-port={dbg}", "--hide-scrollbars", "about:blank"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        page = None
        # Cold-start chrome-headless-shell measured 27.4 s on this host
        # (dbus timeouts + fontconfig cache probe); a fixed 100x0.2 s poll
        # (~20 s) flakes red on a healthy shell. Deadline, not spin count.
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            try:
                tabs = json.loads(urllib.request.urlopen(
                    f"http://127.0.0.1:{dbg}/json", timeout=2).read())
                page = next(t for t in tabs if t.get("type") == "page")
                break
            except Exception:
                time.sleep(0.2)
        assert page, "devtools /json never came up within 120 s"
        ws = WS(*_split_ws_url(page["webSocketDebuggerUrl"]))
        state = {"id": 0, "consoleErrors": [], "failedRequests": []}

        def cmd(method, params=None):
            state["id"] += 1
            mid = state["id"]
            ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
            while True:
                m = ws.recv()
                note(m, state)
                if m.get("id") == mid:
                    assert "error" not in m, f"{method}: {m['error']}"
                    return m.get("result", {})

        for m_ in ("Page.enable", "Runtime.enable", "Log.enable", "Network.enable"):
            cmd(m_)
        cmd("Page.navigate", {"url": f"http://127.0.0.1:{site_port}/index.html"})
        t0 = time.time()
        loaded = False
        while time.time() - t0 < 25 and not loaded:
            note(ws.recv(), state)
            loaded = False  # re-check below via event scan
            # (note() sets loaded flag through state)
            loaded = state.get("loaded", False)
        val = cmd("Runtime.evaluate", {"expression": PROBE, "returnByValue": True,
                                       "awaitPromise": True})["result"]["value"]
        # Let late network failures surface, then drain briefly.
        time.sleep(0.5)
        deadline = time.time() + 1.0
        while time.time() < deadline:
            try:
                ws.s.settimeout(0.4)
                note(ws.recv(), state)
            except (socket.timeout, TimeoutError):
                break
        LAP.update(val or {})
        LAP["consoleErrors"] = state["consoleErrors"]
        LAP["failedRequests"] = state["failedRequests"]
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()
        srv.shutdown()
        shutil.rmtree(udd, ignore_errors=True)


def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def note(m, state):
    if m.get("method") == "Page.loadEventFired":
        state["loaded"] = True
    elif m.get("method") == "Runtime.consoleAPICalled":
        if m["params"].get("type") == "error":
            state["consoleErrors"].append(
                " ".join(a.get("description", str(a)) for a in m["params"].get("args", [])))
    elif m.get("method") == "Runtime.exceptionThrown":
        state["consoleErrors"].append(
            m["params"]["exceptionDetails"].get("text", "exception"))
    elif m.get("method") == "Log.entryAdded":
        if m["params"]["entry"].get("level") == "error":
            state["consoleErrors"].append(m["params"]["entry"].get("text", "log-error"))
    elif m.get("method") == "Network.loadingFailed":
        if m["params"].get("type") not in ("favicon",):
            state["failedRequests"].append(
                m["params"].get("errorText", "?"))
    elif m.get("method") == "Network.responseReceived":
        r = m["params"]["response"]
        if r.get("status", 0) >= 400 and r.get("mimeType", "") != "":
            state["failedRequests"].append(f"HTTP {r['status']} {r['url']}")


# ------------------------------------------------------------------ main
def main():
    structural()
    if os.environ.get("LAUNCH_SITE_LIVE", "1") != "0":
        try:
            browser()
            d = LAP.get("durations") or []
            check("browser: 2 videos report sealed durations",
                  LAP.get("nVideos") == 2 and len(d) == 2
                  and abs((d[0] or 0) - 45.0) < 0.5 and abs((d[1] or 0) - 135.0) < 0.5,
                  json.dumps({"nVideos": LAP.get("nVideos"), "durations": d}))
            check("browser: all 11 stills decode",
                  LAP.get("nImgs") == 11 and LAP.get("imgsLoaded") == 11,
                  f"loaded={LAP.get('imgsLoaded')}/{LAP.get('nImgs')}")
            check("browser: title rendered",
                  (LAP.get("title") or "").startswith("Hermes Workflows 2.0"),
                  str(LAP.get("title")))
            check("browser: zero console errors", not LAP.get("consoleErrors"),
                  json.dumps(LAP.get("consoleErrors"))[:300])
            check("browser: zero failed requests", not LAP.get("failedRequests"),
                  json.dumps(LAP.get("failedRequests"))[:300])
        except Exception as e:  # noqa: BLE001 - honest red, not a silent skip
            check("browser: live leg completed", False, repr(e))
    print("RESULT", "FAIL" if FAILS else "GREEN", f"fails={len(FAILS)}")
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
