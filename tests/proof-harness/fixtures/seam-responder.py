#!/usr/bin/env python3
# s20 qualify (bd_2026-11-13-s20-native-driver): the seam's independent
# control server. One process, two families:
#   * an AF_UNIX control socket speaking the REAL gateway wire — the minter's
#     `session-ticket` frame and the observer's `identify` frame (a second,
#     independent connection), with server-SET instance identity (never an
#     echo of the request), denial texts from the real control_socket law,
#     and served-set validation of the routed home;
#   * loopback HTTP answering the transport fetchJson actually drives:
#     /api/status 503 until READY (then 200 + hermes_home), the Runs plugin
#     route one seeded id per offset page, 404 for anything else.
# Every served HTTP request is witnessed on stderr (path, status, served
# home, ids) so the driver can join app-recorded ids against an independent
# response witness. No secret ever lands in a log line.
import hashlib
import json
import os
import socket
import sys
import threading
import time
from urllib.parse import parse_qs, urlparse

root, ctrl_path, ready_path, runs_seed_path = sys.argv[1:5]
START_SEC = int(time.time())
START_ISO = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(START_SEC))
INSTANCE = 'seam-inst-' + hashlib.sha1(ctrl_path.encode()).hexdigest()[:8]
SERVED = {'default': root}
for arg in sys.argv[5:]:
    name, _, home = arg.partition('=')
    SERVED[name] = home


def load_seed():
    try:
        with open(runs_seed_path) as handle:
            value = json.load(handle).get('expected_run_ids') or []
        return [str(item) for item in value if str(item)]
    except Exception:
        return []


def load_plan():
    try:
        with open(runs_seed_path) as handle:
            plan = json.load(handle).get('page_plan') or []
        return [[int(p[0]), int(p[1]), [str(i) for i in p[2]]] for p in plan]
    except Exception:
        return []


PAGE_PLAN = load_plan()

# Kernel identity of the peer on the control connection — the SAME mibs and
# validation the production Python ticket client applies
# (hermes_cli.gateway_runtime_discovery.capture_peer_identity): a second,
# independent reading of the same connection taken from the responder side,
# never a payload claim. Verbatim shape, no secret on the line.
import ctypes
import struct
SOL_LOCAL, LOCAL_PEERPID = 0, 2
CTL_KERN, KERN_PROC, KERN_PROC_PID, KERN_BOOTTIME = 1, 14, 1, 21
_KINFO_START_OFFSET = 0


def _sysctl_raw(mib):
    libc = ctypes.CDLL(None, use_errno=True)
    size = ctypes.c_size_t(0)
    if libc.sysctl(mib, len(mib), None, ctypes.byref(size), None, 0) != 0:
        raise OSError(ctypes.get_errno(), "sysctl size query failed")
    buf = ctypes.create_string_buffer(size.value)
    if libc.sysctl(mib, len(mib), buf, ctypes.byref(size), None, 0) != 0:
        raise OSError(ctypes.get_errno(), "sysctl read failed")
    return buf.raw[:size.value]


def _kernel_boot_sec():
    raw = _sysctl_raw((ctypes.c_int * 2)(CTL_KERN, KERN_BOOTTIME))
    return int(struct.unpack_from("<q", raw, 0)[0])


def _kernel_proc_start(pid):
    if pid <= 0:
        return None
    try:
        raw = _sysctl_raw((ctypes.c_int * 4)(CTL_KERN, KERN_PROC, KERN_PROC_PID, pid))
        boot = _kernel_boot_sec()
    except OSError:
        return None
    if len(raw) < _KINFO_START_OFFSET + 16:
        return None
    sec, usec = struct.unpack_from("<qq", raw, _KINFO_START_OFFSET)
    if not (0 <= usec < 1_000_000 and boot <= sec <= int(time.time()) + 60):
        return None
    return sec, usec


def peer_identity(stream):
    if sys.platform != "darwin":
        return {"error": "platform_unsupported"}
    try:
        pid = struct.unpack("<i", stream.getsockopt(SOL_LOCAL, LOCAL_PEERPID, 4))[0]
    except OSError:
        return {"error": "peer_pid_unreadable"}
    if pid <= 0:
        return {"error": "peer_pid_unreadable"}
    start = _kernel_proc_start(pid)
    if start is None:
        return {"error": "start_unreadable"}
    sec, usec = start
    return {"pid": pid, "start_sec": sec, "start_usec": usec}


def scoped_page(params):
    """The scoped paging law: every /runs page request must carry BOTH
    offset and limit as bounded integers; a page_plan pins exact per-page
    ids (overlaps allowed for negatives), otherwise the seed slices."""
    try:
        offset = int((params.get("offset") or [None])[0])
        limit = int((params.get("limit") or [None])[0])
    except (TypeError, ValueError):
        return None, "scoped paging params required: offset and limit"
    if not (0 <= offset <= 1000 and 1 <= limit <= 8):
        return None, "scoped paging params out of bounds"
    if PAGE_PLAN:
        for plan_offset, plan_limit, plan_ids in PAGE_PLAN:
            if (plan_offset, plan_limit) == (offset, limit):
                return plan_ids, None
        return None, f"unplanned page offset={offset} limit={limit}"
    return load_seed()[offset:offset + limit], None


def home_for(params):
    name = (params.get('profile') or ['default'])[0]
    return SERVED.get(name)


def send(stream, payload):
    stream.sendall((json.dumps(payload) + '\n').encode())


def deny(stream, message):
    # control_socket.py:370-371: denials carry ok:false, a string error and
    # no id — the observer maps real denial texts to real stages.
    send(stream, {'ok': False, 'error': message})


def handle_control(stream):
    buffer = ''
    while True:
        try:
            chunk = stream.recv(65536)
        except OSError:
            return
        if not chunk:
            return
        buffer += chunk.decode('utf-8', 'replace')
        while '\n' in buffer:
            line, buffer = buffer.split('\n', 1)
            if not line.strip():
                continue
            try:
                frame = json.loads(line)
            except Exception:
                deny(stream, 'Gateway control request invalid: not a JSON frame')
                continue
            verb = frame.get('verb')
            if frame.get('protocol') != 1 or frame.get('id') != 1:
                deny(stream, 'Gateway control request invalid: bad envelope')
                continue
            if verb == 'identify':
                send(stream, {
                    'protocol': 1, 'id': 1, 'ok': True,
                    'result': {
                        'pid': os.getpid(),
                        'start_time': START_ISO,
                        'hermes_home': root,
                        'runtime_protocol': 1,
                        'served_profiles': [{'home': home} for home in sorted(SERVED.values())],
                    },
                })
                continue
            if verb == 'session-ticket':
                params = frame.get('params') or {}
                granted_home = params.get('profile_id')
                purpose = params.get('purpose') or 'interactive'
                scope = params.get('scope')
                if granted_home not in set(SERVED.values()):
                    deny(stream, f'Gateway ticket profile mismatch: unserved home {granted_home!r}')
                    continue
                # Control-route witness: the kernel record of THIS connection,
                # measured by the responder — the page/owner join anchors on it.
                peer = peer_identity(stream)
                if 'error' in peer:
                    sys.stderr.write(f'ticket home={granted_home} purpose={purpose} peer=unwitnessed:{peer["error"]}\n')
                else:
                    sys.stderr.write(f'ticket home={granted_home} purpose={purpose} '
                                     f'peer_pid={peer["pid"]} peer_start_sec={peer["start_sec"]} '
                                     f'peer_start_usec={peer["start_usec"]}\n')
                sys.stderr.flush()
                if scope == 'host':
                    send(stream, {'protocol': 1, 'id': frame.get('id', 1), 'ok': True, 'result': {
                        'ticket': f'st-{len(SERVED)}', 'instance_id': INSTANCE,
                        'profile_id': granted_home, 'runtime_protocol': 1,
                        'granted_scope': 'host', 'granted_purpose': purpose,
                    }})
                    continue
                send(stream, {'protocol': 1, 'id': frame.get('id', 1), 'ok': True, 'result': {
                    'ticket': 'st-1', 'instance_id': INSTANCE, 'profile_id': granted_home,
                    'runtime_protocol': 1, 'granted_purpose': purpose,
                }})
                continue
            deny(stream, f'Gateway control request invalid: unknown verb {verb!r}')


INFLIGHT = 0
PROCESS_START = time.time()
INFLIGHT_LOCK = threading.Lock()


class HttpResponse:
    def __init__(self, status, body):
        self.status = status
        self.body = body


def http_response(path, ready):
    parsed = urlparse(path)
    params = parse_qs(parsed.query)
    hold = (params.get('hold') or [''])[0]
    if hold:
        try:
            time.sleep(min(5.0, max(0.0, float(hold))))
        except ValueError:
            pass
    if parsed.path == '/api/status':
        if not os.path.exists(ready_path):
            return HttpResponse(503, {'detail': 'gateway starting'})
        return HttpResponse(200, {'hermes_home': home_for(params) or root})
    if parsed.path == '/api/plugins/hermes-workflows/runs':
        if not os.path.exists(ready_path):
            return HttpResponse(503, {'detail': 'gateway starting'})
        page, refusal = scoped_page(params)
        if refusal:
            return HttpResponse(400, {'detail': refusal})
        return HttpResponse(200, {'runs': [{'id': run_id, 'title': 'seam'} for run_id in page],
                                  'total': len(load_seed()), 'offset': int(params['offset'][0]),
                                  'profile': (params.get('profile') or ['default'])[0]})
    if parsed.path.startswith('/api/'):
        if not os.path.exists(ready_path):
            return HttpResponse(503, {'detail': 'gateway starting'})
        return HttpResponse(200, {'hermes_home': root, 'echo_path': parsed.path})
    return HttpResponse(404, {'detail': 'no such route'})


def handle_http(conn):
    try:
        data = conn.recv(65536)
        if not data:
            return
        request_line = data.split(b'\r\n', 1)[0].decode('latin-1').split(' ')
        if len(request_line) < 2:
            return
        method, path = request_line[0], request_line[1]
        headers = {}
        for line in data.split(b'\r\n')[1:]:
            if not line:
                break
            name, _, value = line.decode('latin-1').partition(':')
            headers[name.strip().lower()] = value.strip()
        with INFLIGHT_LOCK:
            global INFLIGHT
            INFLIGHT += 1
            inflight_now = INFLIGHT
        arrived = time.time() - PROCESS_START
        try:
            parsed = urlparse(path)
            ready = os.path.exists(ready_path)
            response = http_response(path, ready)
        finally:
            with INFLIGHT_LOCK:
                INFLIGHT -= 1
        body = json.dumps(response.body).encode()
        conn.sendall(
            f'HTTP/1.1 {response.status} {"Service Unavailable" if response.status == 503 else "OK"}\r\n'
            f'Content-Type: application/json\r\nContent-Length: {len(body)}\r\nConnection: close\r\n\r\n'.encode()
            + body)
        ids = response.body.get('runs') if isinstance(response.body, dict) else None
        served_ids = ','.join(run['id'] for run in ids) if isinstance(ids, list) else ''
        home = response.body.get('hermes_home', '') if isinstance(response.body, dict) else ''
        if response.status == 200 and isinstance(response.body, dict) and 'hermes_home' not in response.body and 'runs' in response.body:
            home = home_for(parse_qs(parsed.query)) or ''
        authorized = (headers.get('authorization', '').startswith('Bearer st-')
                           or headers.get('x-hermes-gateway-ticket', '').startswith('st-'))
        sys.stderr.write(f'served {method} {path} {response.status} home={home} ids={served_ids} '
                         f'auth={"yes" if authorized else "no"} inflight={inflight_now} arrived={arrived:.3f}\n')
        sys.stderr.flush()
    finally:
        conn.close()


def serve(stream_path, handler, backlog):
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        os.unlink(stream_path)
    except FileNotFoundError:
        pass
    server.bind(stream_path)
    os.chmod(stream_path, 0o600)
    server.listen(backlog)
    while True:
        try:
            conn, _ = server.accept()
        except OSError:
            return
        threading.Thread(target=handler, args=(conn,), daemon=True).start()


os.makedirs(root, exist_ok=True)
for home in SERVED.values():
    os.makedirs(home, exist_ok=True)
if os.path.dirname(ctrl_path) != root:
    os.makedirs(os.path.dirname(ctrl_path), exist_ok=True)
    os.chmod(os.path.dirname(ctrl_path), 0o700)
http_listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
http_listener.bind(('127.0.0.1', 0))
http_listener.listen(16)
port = http_listener.getsockname()[1]
threading.Thread(target=serve, args=(ctrl_path, handle_control, 16), daemon=True).start()
print(json.dumps({'pid': os.getpid(), 'instance': INSTANCE, 'start_ts': START_ISO,
                  'endpoint': f'http://127.0.0.1:{port}', 'control': ctrl_path}), flush=True)
while True:
    conn, _ = http_listener.accept()
    threading.Thread(target=handle_http, args=(conn,), daemon=True).start()
