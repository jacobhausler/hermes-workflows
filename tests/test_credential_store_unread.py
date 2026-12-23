#!/usr/bin/env python3
"""The plugin must not read stored sign-ins (plugin-catalog rule 11).

The door asks Hermes which providers are signed in through the names-only
`list_authenticated_providers` call, run in a killable child process; it never
opens auth.json, the credential pool, OAuth state or a vendor CLI login itself.
A slow/unavailable Hermes call is unknown and never refuses a launch.

Legs:
  1. A planted credential file (HERMES_HOME/auth.json and
     $HOME/.claude/.credentials.json) is watched with a Python audit hook while
     the catalog is read: zero plugin opens, and the provider names still arrive.
  2. A provider the Hermes call does not answer is still refused with the
     clear door message.
  3. A timeout kills the child probe: no Hermes work, credential-file open or
     HERMES_HOME write happens after the catalog read returns, and the answer is
     unknown (no launch refusal, never "provider missing").
  4. Error and non-list answers are unknown and run at most once per launch.

Stdlib only; a fixture hermes_cli package is written to a temp dir and found by
the probe child through PYTHONPATH, so the test runs with or without core.
Run: python3 tests/test_credential_store_unread.py
"""
import importlib.util
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

spec = importlib.util.spec_from_file_location("wf_door_cred_unread", ROOT / "__init__.py")
door = importlib.util.module_from_spec(spec)
spec.loader.exec_module(door)

_WATCH = {"on": False, "hits": []}
_PLANTED = set()


def _audit(event, args):
    if event != "open" or not _WATCH["on"]:
        return
    path = args[0] if args else None
    if isinstance(path, (str, bytes, os.PathLike)):
        try:
            real = os.path.realpath(os.fsdecode(path))
        except Exception:
            return
        if real in _PLANTED:
            _WATCH["hits"].append(real)


sys.addaudithook(_audit)


_FAKE = {
    "hermes_cli/__init__.py": "",
    "hermes_cli/config.py": """
def load_config_readonly():
    return {"model": {"default": "seat-default", "aliases": {}},
            "providers": {"configured": {}}}

def is_provider_enabled(row):
    return bool(row.get("enabled", True))

def coerce_provider_id(value):
    return str(value or "").strip().lower()

def stringify_provider_map(value):
    return value or {}
""",
    "hermes_cli/models.py": """
OPENROUTER_MODELS = ()

def static_catalog(slug):
    return []

def _read_openrouter_catalog_disk():
    return None
""",
    "hermes_cli/model_switch.py": """
def _scoped_key_env(name):
    return name

def _declared_model_ids(value):
    if isinstance(value, str):
        return [p.strip() for p in value.split(",") if p.strip()]
    if isinstance(value, dict):
        return [str(k) for k in value]
    if isinstance(value, (list, tuple)):
        return [str(x) for x in value]
    return []
""",
    "hermes_cli/auth.py": """
import json
import os

class AuthError(Exception):
    pass

class _P:
    api_key_env_vars = ()
    auth_type = "api_key"

PROVIDER_REGISTRY = {"signed-in": _P(), "anthropic": _P()}

def read_credential_pool(*_a, **_kw):
    path = os.path.join(os.environ.get("HERMES_HOME", ""), "auth.json")
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh).get("credential_pool") or {}

def has_usable_secret(_name):
    return False

def get_provider_auth_state(_slug):
    return {}

def get_external_process_provider_status(_slug):
    return {"configured": False}

def resolve_qwen_runtime_credentials(**_kw):
    return {}
""",
    "hermes_cli/model_switch_providers.py": """
import json
import os
import time

def list_authenticated_providers(*, user_providers=None, **kwargs):
    log = os.environ.get("WF_TEST_CALLLOG")
    if log:
        with open(log, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"kwargs": {k: kwargs.get(k) for k in sorted(kwargs)},
                                 "user_providers": sorted((user_providers or {}).keys())}) + "\\n")
    mode = os.environ.get("WF_TEST_FAKE_MODE", "rows")
    if mode == "raise":
        raise RuntimeError("fixture core failure")
    if mode == "nonlist":
        return "not-a-list"
    if mode == "slow":
        pidf = os.environ.get("WF_TEST_PIDFILE")
        if pidf:
            with open(pidf, "w", encoding="utf-8") as fh:
                fh.write(str(os.getpid()))
        planted = os.environ.get("WF_TEST_PLANTED", "")
        openlog = os.environ.get("WF_TEST_OPENLOG", "")
        homewrite = os.environ.get("WF_TEST_HOMEWRITE", "")
        end = time.time() + 30
        while time.time() < end:
            stamp = time.time()
            try:
                with open(planted, "rb") as fh:
                    fh.read(1)
            except Exception:
                pass
            if openlog:
                with open(openlog, "a", encoding="utf-8") as fh:
                    fh.write(str(stamp) + "\\n")
            if homewrite:
                with open(homewrite, "a", encoding="utf-8") as fh:
                    fh.write(str(stamp) + "\\n")
            time.sleep(0.005)
        return []
    return [{"slug": "signed-in", "models": ["m1"]}]

def _has_fast_aws_sdk_signal():
    return False

def _free_tier_nous_row(row):
    return row
""",
    "agent/__init__.py": "",
    "agent/anthropic_credentials.py": """
import json
import os

def read_claude_code_credentials():
    path = os.path.join(os.environ.get("HOME", ""), ".claude", ".credentials.json")
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None

def read_hermes_oauth_credentials():
    return None
""",
    "agent/vertex_adapter.py": """
def has_vertex_credentials():
    return False
""",
}


class CredentialStoreUnread(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="wf-cred-unread-")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.hermes_home = self.home / "hermes"
        self.hermes_home.mkdir()
        self.auth_json = self.hermes_home / "auth.json"
        self.auth_json.write_text(json.dumps({
            "credential_pool": {"signed-in": [{"last_status": "ok"}]},
            "providers": {"anthropic": {}},
        }))
        claude_dir = self.home / ".claude"
        claude_dir.mkdir()
        self.claude_file = claude_dir / ".credentials.json"
        self.claude_file.write_text(json.dumps({"claudeAiOauth": {}}))

        self.fake_pkg = self.home / "fake_core"
        for rel, text in _FAKE.items():
            path = self.fake_pkg / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        self.fake_pkg_str = str(self.fake_pkg)
        sys.path.insert(0, self.fake_pkg_str)
        self.addCleanup(lambda: sys.path.remove(self.fake_pkg_str)
                        if self.fake_pkg_str in sys.path else None)

        _PLANTED.clear()
        _PLANTED.update({os.path.realpath(self.auth_json),
                         os.path.realpath(self.claude_file)})
        _WATCH["on"] = False
        _WATCH["hits"].clear()
        self.calllog = self.home / "calls.log"
        env = patch.dict(os.environ, {
            "HERMES_HOME": str(self.hermes_home),
            "HOME": str(self.home),
            "WF_RUNS_ROOT": str(self.home / "workflows"),
            "WF_TEST_CALLLOG": str(self.calllog),
            "WF_TEST_FAKE_MODE": "rows",
            "WF_TEST_PLANTED": str(self.auth_json),
            "WF_TEST_OPENLOG": str(self.home / "opens.log"),
            "WF_TEST_HOMEWRITE": str(self.hermes_home / "writes.log"),
            "WF_TEST_PIDFILE": str(self.home / "probe.pid"),
        }, clear=False)
        env.start()
        self.addCleanup(env.stop)

    def _tearDown_watch(self):
        _WATCH["on"] = False
        hits, _WATCH["hits"] = list(_WATCH["hits"]), []
        return hits

    def _seat(self):
        return (patch.object(door, "model_tiers", lambda: {}),
                patch.object(door, "_seat_model_cfg",
                             lambda: {"default": "seat-default", "aliases": {}}),
                patch.object(door, "_configured_provider_ids", lambda: {"configured"}))

    def test_planted_credential_files_are_not_opened(self):
        with patch.dict(os.environ, {"WF_TEST_FAKE_MODE": "rows"}):
            _WATCH["hits"].clear()
            _WATCH["on"] = True
            try:
                ids, vendors, prov = door._credentialed_provider_catalog()
            finally:
                hits = self._tearDown_watch()
        self.assertEqual([], hits, "plugin opened a planted credential file")
        self.assertEqual({"signed-in"}, ids)
        self.assertEqual({"core list_authenticated_providers"}, {prov.get("source")})
        calls = [json.loads(line) for line in self.calllog.read_text().splitlines() if line.strip()]
        self.assertEqual(1, len(calls))
        self.assertEqual({"non_blocking_catalogs": True, "probe_custom_providers": False},
                         calls[0]["kwargs"])

    def test_signed_out_provider_is_refused_with_clear_message(self):
        p1, p2, p3 = self._seat()
        graph = {"nodes": [{"id": "n", "type": "agent", "model": "m2",
                            "provider": "not-signed-in"}]}
        with p1, p2, p3:
            _WATCH["hits"].clear()
            _WATCH["on"] = True
            try:
                claims = door._provider_unrouted_claims(graph, pins_only=True)
                text = door._provider_unrouted_text(claims) if claims else ""
            finally:
                hits = self._tearDown_watch()
        self.assertTrue(claims, "a provider Hermes did not list was admitted")
        self.assertIn("provider_unrouted", text)
        self.assertIn("not-signed-in", text)
        self.assertIn("signed-in", text)            # the answer's names are the evidence
        self.assertIn("repoint", text)
        self.assertEqual([], hits)

    def test_timeout_kills_probe_and_nothing_continues_after_return(self):
        p1, p2, p3 = self._seat()
        graph = {"nodes": [{"id": "n", "type": "agent", "model": "m2",
                            "provider": "not-signed-in"}]}
        with patch.dict(os.environ, {"WF_TEST_FAKE_MODE": "slow"}), \
                p1, p2, p3, patch.object(door, "_CRED_CATALOG_TIMEOUT_S", 0.25):
            started = time.time()
            with door._credential_catalog_launch():
                ids, vendors, prov = door._credentialed_provider_catalog()
                refused = door._provider_door_refusal(graph)
            returned = time.time()
        self.assertLess(returned - started, 5.0, "time bound did not stop the probe")
        self.assertEqual((set(), set()), (ids, vendors))
        self.assertEqual(door._CRED_CATALOG_UNAVAILABLE, prov.get("source"))
        self.assertEqual("timeout", prov.get("reason"))
        self.assertIsNone(refused, "timeout was read as provider missing and refused")
        self.assertNotIn("wf-cred-catalog",
                         [t.name for t in threading.enumerate()])
        time.sleep(0.4)
        pidfile = self.home / "probe.pid"
        if pidfile.exists():
            pid = int(pidfile.read_text().strip())
            with self.assertRaises(ProcessLookupError):
                os.kill(pid, 0)
        for log in (self.home / "opens.log", self.hermes_home / "writes.log"):
            if not log.exists():
                continue
            stamps = [float(x) for x in log.read_text().split() if x.strip()]
            self.assertTrue(stamps, f"{log.name} recorded no pre-timeout work")
            late = [s for s in stamps if s > returned]
            self.assertEqual([], late, f"{log.name} kept writing after the return")

    def test_error_is_unknown_and_never_refuses_launch(self):
        p1, p2, p3 = self._seat()
        graph = {"nodes": [{"id": "n", "type": "agent", "model": "m2",
                            "provider": "not-signed-in"}]}
        with patch.dict(os.environ, {"WF_TEST_FAKE_MODE": "raise"}), p1, p2, p3:
            ids, vendors, prov = door._credentialed_provider_catalog()
            refused = door._provider_door_refusal(graph)
        self.assertEqual((set(), set()), (ids, vendors))
        self.assertEqual(door._CRED_CATALOG_UNAVAILABLE, prov.get("source"))
        self.assertEqual("error:RuntimeError", prov.get("reason"))
        self.assertIsNone(refused)

    def test_non_list_answer_is_unknown(self):
        with patch.dict(os.environ, {"WF_TEST_FAKE_MODE": "nonlist"}):
            ids, vendors, prov = door._credentialed_provider_catalog()
        self.assertEqual((set(), set()), (ids, vendors))
        self.assertEqual(door._CRED_CATALOG_UNAVAILABLE, prov.get("source"))
        self.assertEqual("error:non_list_answer", prov.get("reason"))

    def test_one_call_per_launch(self):
        def calls():
            if not self.calllog.exists():
                return 0
            return len([x for x in self.calllog.read_text().splitlines() if x.strip()])
        with patch.dict(os.environ, {"WF_TEST_FAKE_MODE": "rows"}):
            with door._credential_catalog_launch():
                door._credentialed_provider_catalog()
                door._credentialed_provider_catalog()
            self.assertEqual(1, calls())
            door._credentialed_provider_catalog()
            self.assertEqual(2, calls())


if __name__ == "__main__":
    unittest.main(verbosity=2)
