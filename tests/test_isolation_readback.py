"""A missed resolver pin must fail at install, before a door write is possible."""
import importlib.util
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import wf_test_isolation


class IsolationReadback(unittest.TestCase):
    def test_install_checks_the_door(self):
        root = Path(__file__).resolve().parents[1]
        spec = importlib.util.spec_from_file_location("isolation_door", root / "__init__.py")
        assert spec is not None and spec.loader is not None
        door = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(door)

        with tempfile.TemporaryDirectory(prefix="wf-isolation-decoy-") as tmp:
            decoy = Path(tmp).resolve() / "owner-runs"
            door.__dict__["_CTX"] = SimpleNamespace(
                get_config=lambda key, default: str(decoy) if key == "runs_root" else default
            )
            self.assertEqual(door.runs_root(), decoy)
            with patch.object(door._common, "set_owner_setting_reader"):
                # A dropped publish leaves the real door on the decoy root.
                with self.assertRaises(AssertionError):
                    wf_test_isolation.install(door)

            pinned = wf_test_isolation.install(door)
            self.assertEqual(door.runs_root(), Path(os.environ["WF_RUNS_ROOT"]).resolve())
            self.assertIs(wf_test_isolation.install(door), pinned)
            with patch.dict(os.environ):
                del os.environ["WF_RUNS_ROOT"]
                with self.assertRaises(AssertionError):
                    wf_test_isolation.install(door)


if __name__ == "__main__":
    unittest.main()
