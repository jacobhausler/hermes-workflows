#!/usr/bin/env python3
"""Upstream v0.21.5 plugin contract: the load deadline and the operator-gated
tool override.

Core v2026.9.24 (hermes_cli/plugins_loader.py) runs import + register() on a
deadline worker (``plugins.load_timeout_seconds``, default 10s); on overrun it
calls ctx._abandon_load() and every later register_* is silently ignored. This
case pins that register() stays far inside that budget, registers exactly the
one tool (skill included), and never passes override=True to register_tool —
the override is operator-gated (PluginToolOverrideError).

History: this file also housed #157's card-shipper abandon-interleaving cases
(core abandons a hook WORKER whose thread keeps running and may re-fire). The
last-resort shipper and its ledger are deleted (WP-R16): a card is
presentation convenience, the wake is the delivery contract, the paste route
stays primary. With the shipper gone the race those cases pinned cannot exist;
the load-deadline and override law they shared this file with stays.
"""
import importlib.util
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))


def _load_door():
    spec = importlib.util.spec_from_file_location("hw_abandon", ROOT / "__init__.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _Ctx:
    def __init__(self):
        self.hooks, self.tools, self.config_reads = {}, [], 0

    def register_hook(self, name, fn):
        self.hooks[name] = fn

    def register_tool(self, **kw):
        self.tools.append(kw)

    def register_command(self, *_, **__):
        pass

    def register_skill(self, *_, **__):
        pass

    def get_config(self, key, default):
        self.config_reads += 1
        return default


class HookAbandonSafety(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.TemporaryDirectory(dir=ROOT / "tests")
        self.env = mock.patch.dict(os.environ, {
            "HERMES_HOME": self.home.name,
            "WF_RUNS_ROOT": str(Path(self.home.name) / "workflows"),
            "HERMES_WF_HERMES_BIN": "offline",
        })
        self.env.start()
        os.environ.pop("HERMES_SESSION_ID", None)
        self.hw = _load_door()
        import wf_test_isolation
        wf_test_isolation.install(self.hw)
        self.ctx = _Ctx()
        t0 = time.perf_counter()
        self.hw.register(self.ctx)
        self.register_secs = time.perf_counter() - t0

    def tearDown(self):
        self.env.stop()
        self.home.cleanup()

    # ---- register() is cheap; never requests an operator-gated override -------
    def test_register_is_cheap_and_never_requests_tool_override(self):
        self.assertLess(self.register_secs, 1.0, "register() must stay far inside "
                        "plugins.load_timeout_seconds (default 10s)")
        # P1 structural law (sprint-101 D-surface #5): the hook gate adds ONE more
        # cached ctx read. The LAW is the cheap one-pass budget above; the count
        # tracks the shipped config surface (model_tiers + enabled_hooks), never a
        # frozen literal. The P5 default-off approval-bridge gate is the one
        # sanctioned extra read (plugin-relative get_config answering None off);
        # a lane adding another gate read amends this line.
        self.assertEqual(self.ctx.config_reads, 3, "three cached config reads (model_tiers + hook allow-list + P5 bridge allow-list)")
        self.assertEqual([t["name"] for t in self.ctx.tools], ["workflow"])
        self.assertNotIn("override", self.ctx.tools[0],
                         "override=True is operator-gated (PluginToolOverrideError)")


if __name__ == "__main__":
    unittest.main(verbosity=2)
