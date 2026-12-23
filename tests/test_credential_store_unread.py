#!/usr/bin/env python3
"""The plugin must not read stored sign-ins (plugin-catalog rule 11).

The door asks Hermes which providers are signed in through the names-only
`list_authenticated_providers` call; it never opens auth.json, the credential
pool, OAuth state or a vendor CLI login itself. A slow/unavailable Hermes call
is unknown and never refuses a launch.

Legs:
  1. A planted credential file (HERMES_HOME/auth.json and
     $HOME/.claude/.credentials.json) is watched with a Python audit hook while
     the catalog is read: zero opens, and the provider names still arrive.
  2. A provider the Hermes call does not answer is still refused with the
     clear door message.
  3. Timeout and error answers are unknown: provenance unavailable and the
     launch gate returns no refusal (never "provider missing").
  4. The Hermes call runs at most once per launch.

Stdlib only; Hermes modules are faked so the test runs with or without core.
Run: python3 tests/test_credential_store_unread.py
"""
import importlib.util
import json
import os
import sys
import tempfile
import time
import types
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


class CredentialStoreUnread(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="wf-cred-unread-")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.hermes_home = self.home / "hermes"
        self.hermes_home.mkdir()
        self.auth_json = self.hermes_home / "auth.json"
        self.auth_json.write_text(json.dumps({
            "credential_pool": {"signed-in": [{"access_token": "fixture-only"}]},
            "providers": {"anthropic": {"access_token": "fixture-only"}},
        }))
        claude_dir = self.home / ".claude"
        claude_dir.mkdir()
        self.claude_file = claude_dir / ".credentials.json"
        self.claude_file.write_text(json.dumps({"claudeAiOauth": {"accessToken": "fixture-only"}}))
        _PLANTED.clear()
        _PLANTED.update({os.path.realpath(self.auth_json),
                         os.path.realpath(self.claude_file)})
        _WATCH["on"] = False
        _WATCH["hits"].clear()
        env = patch.dict(os.environ, {"HERMES_HOME": str(self.hermes_home),
                                      "HOME": str(self.home),
                                      "WF_RUNS_ROOT": str(self.home / "workflows")})
        env.start()
        self.addCleanup(env.stop)

    def _tearDown_watch(self):
        _WATCH["on"] = False
        hits, _WATCH["hits"] = list(_WATCH["hits"]), []
        return hits

    def _fake_core(self, rows, *, delay=0.0, raises=None, calls=None):
        rows = list(rows)
        calls = calls if calls is not None else []

        def list_authenticated_providers(*, user_providers=None, **kwargs):
            calls.append(dict(kwargs))
            if raises is not None:
                raise raises
            if delay:
                time.sleep(delay)
            return list(rows)

        def read_credential_pool():
            # A stand-in for core's auth store reader: it opens the planted file.
            return json.loads(self.auth_json.read_text())

        def read_claude_code_credentials():
            return json.loads(self.claude_file.read_text())

        provider = types.SimpleNamespace(api_key_env_vars=(), auth_type="api_key")
        real_sha = "fixture"
        auth = types.ModuleType("hermes_cli.auth")
        auth.PROVIDER_REGISTRY = {"signed-in": provider, "anthropic": provider}
        auth.read_credential_pool = read_credential_pool
        auth.has_usable_secret = lambda _name: False
        auth.get_provider_auth_state = lambda _slug: {}
        auth.get_external_process_provider_status = lambda _slug: {"configured": False}
        auth.resolve_qwen_runtime_credentials = lambda **_kw: {}
        auth.AuthError = type("AuthError", (Exception,), {})

        config = types.ModuleType("hermes_cli.config")
        config.load_config_readonly = lambda: {"providers": {"configured": {}}}
        config.is_provider_enabled = lambda _row: True

        models = types.ModuleType("hermes_cli.models")
        models.static_catalog = lambda _slug: []

        model_switch = types.ModuleType("hermes_cli.model_switch")
        model_switch._scoped_key_env = lambda name: name
        model_switch._declared_model_ids = lambda value: list(value or [])

        providers = types.ModuleType("hermes_cli.model_switch_providers")
        providers.list_authenticated_providers = list_authenticated_providers
        providers._has_fast_aws_sdk_signal = lambda: False

        agent = types.ModuleType("agent")
        agent.__path__ = []
        anthropic_credentials = types.ModuleType("agent.anthropic_credentials")
        anthropic_credentials.read_claude_code_credentials = read_claude_code_credentials
        anthropic_credentials.read_hermes_oauth_credentials = lambda: None
        vertex = types.ModuleType("agent.vertex_adapter")
        vertex.has_vertex_credentials = lambda: False

        core = types.ModuleType("hermes_cli")
        core.__path__ = []
        core.auth, core.config, core.models = auth, config, models
        core.model_switch, core.model_switch_providers = model_switch, providers
        modules = {
            "agent": agent,
            "agent.anthropic_credentials": anthropic_credentials,
            "agent.vertex_adapter": vertex,
            "hermes_cli": core,
            "hermes_cli.auth": auth,
            "hermes_cli.config": config,
            "hermes_cli.models": models,
            "hermes_cli.model_switch": model_switch,
            "hermes_cli.model_switch_providers": providers,
        }
        return patch.dict(sys.modules, modules), calls

    def _seat(self):
        return (patch.object(door, "model_tiers", lambda: {}),
                patch.object(door, "_seat_model_cfg",
                             lambda: {"default": "seat-default", "aliases": {}}))

    def test_planted_credential_files_are_not_opened(self):
        rows = [{"slug": "signed-in", "models": ["m1"]}]
        core_patch, calls = self._fake_core(rows)
        with core_patch:
            _WATCH["hits"].clear()
            _WATCH["on"] = True
            try:
                ids, vendors, prov = door._credentialed_provider_catalog()
            finally:
                hits = self._tearDown_watch()
        self.assertEqual([], hits, "plugin opened a planted credential file")
        self.assertEqual({"signed-in"}, ids)
        self.assertEqual({"core list_authenticated_providers"}, {prov.get("source")})
        self.assertEqual(1, len(calls))
        self.assertEqual({"non_blocking_catalogs": True, "probe_custom_providers": False},
                         calls[0])

    def test_signed_out_provider_is_refused_with_clear_message(self):
        rows = [{"slug": "signed-in", "models": ["m1"]}]
        core_patch, _calls = self._fake_core(rows)
        p1, p2 = self._seat()
        graph = {"nodes": [{"id": "n", "type": "agent", "model": "m2",
                            "provider": "not-signed-in"}]}
        with core_patch, p1, p2:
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

    def test_timeout_is_unknown_and_never_refuses_launch(self):
        rows = [{"slug": "signed-in", "models": ["m1"]}]
        core_patch, _calls = self._fake_core(rows, delay=1.0)
        p1, p2 = self._seat()
        graph = {"nodes": [{"id": "n", "type": "agent", "model": "m2",
                            "provider": "not-signed-in"}]}
        with core_patch, p1, p2, patch.object(door, "_CRED_CATALOG_TIMEOUT_S", 0.05):
            ids, vendors, prov = door._credentialed_provider_catalog()
            refused = door._provider_door_refusal(graph)
        self.assertEqual((set(), set()), (ids, vendors))
        self.assertEqual(door._CRED_CATALOG_UNAVAILABLE, prov.get("source"))
        self.assertEqual("timeout", prov.get("reason"))
        self.assertIsNone(refused, "timeout was read as provider missing and refused")

    def test_error_is_unknown_and_never_refuses_launch(self):
        rows = [{"slug": "signed-in", "models": ["m1"]}]
        core_patch, _calls = self._fake_core(rows, raises=RuntimeError("core broke"))
        p1, p2 = self._seat()
        graph = {"nodes": [{"id": "n", "type": "agent", "model": "m2",
                            "provider": "not-signed-in"}]}
        with core_patch, p1, p2:
            ids, vendors, prov = door._credentialed_provider_catalog()
            refused = door._provider_door_refusal(graph)
        self.assertEqual((set(), set()), (ids, vendors))
        self.assertEqual(door._CRED_CATALOG_UNAVAILABLE, prov.get("source"))
        self.assertIsNone(refused)

    def test_one_call_per_launch(self):
        rows = [{"slug": "signed-in", "models": ["m1"]}]
        core_patch, calls = self._fake_core(rows)
        with core_patch:
            with door._credential_catalog_launch():
                door._credentialed_provider_catalog()
                door._credentialed_provider_catalog()
            self.assertEqual(1, len(calls))
            door._credentialed_provider_catalog()
            self.assertEqual(2, len(calls))


if __name__ == "__main__":
    unittest.main(verbosity=2)
