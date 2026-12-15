"""Runner and batched wakes keep the same wire behavior on the HTTP rung."""
import importlib.util
import json
import os
import tempfile
import unittest
import urllib.request
from pathlib import Path
from unittest.mock import MagicMock, patch


class WakeHttpEndpointTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).resolve().parents[1] / "wf.py"
        spec = importlib.util.spec_from_file_location("_wake_http_runner", path)
        assert spec is not None and spec.loader is not None
        cls.wf = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.wf)
        cls.spool = cls.wf._notice_spool()

    def test_runner_and_spool_http_requests(self):
        # JSON is a YAML subset. Stub the parser so the test has no optional
        # dependency; the profile read and environment expansion still run.
        cases = (
            ("sink wins", {"port": "bogus"},
             {"WF_WAKE_SINK_PORT": " 1234 ", "API_SERVER_KEY": "unused"},
             "http://127.0.0.1:1234/wake", None),
            ("config wins", {"host": "::1", "port": "08643", "key": "${env:TEST_KEY}"},
             {"API_SERVER_HOST": "unused", "API_SERVER_PORT": "bogus",
              "API_SERVER_KEY": "unused", "TEST_KEY": "config-key"},
             "http://[::1]:8643/v1/chat/completions", "Bearer config-key"),
            ("default address from env key", {}, {"API_SERVER_KEY": "env-key"},
             "http://127.0.0.1:8642/v1/chat/completions", "Bearer env-key"),
            ("malformed platforms fall back", [],
             {"API_SERVER_HOST": "::", "API_SERVER_PORT": "8644", "API_SERVER_KEY": "env-key"},
             "http://127.0.0.1:8644/v1/chat/completions", "Bearer env-key"),
            ("bad port declines", {"port": "bogus", "key": "config-key"},
             {"API_SERVER_PORT": "8644"}, None, None),
            ("missing key declines", {}, {}, None, None),
        )
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(self.wf.wfcommon, "hermes_home", return_value=Path(tmp)), \
                patch.object(self.wf.wfcommon, "_yaml_load", side_effect=json.loads), \
                patch.object(urllib.request, "build_opener") as build_opener:
            config = Path(tmp) / "config.yaml"
            opener = MagicMock()
            opener.open.return_value.__enter__.return_value.status = 200
            build_opener.return_value = opener
            for label, api, env, url, auth in cases:
                with self.subTest(label=label), patch.dict(os.environ, env, clear=True):
                    platforms = {"api_server": api} if isinstance(api, dict) else api
                    config.write_text(json.dumps({"platforms": platforms}), encoding="utf-8")
                    opener.open.reset_mock()
                    rec = {}
                    # An explicit non-local owner takes the legacy rung, no native dial.
                    runner = self.wf._wake_deliver(rec, "sid", "text", "tid",
                                                   owner={"platform": "remote"})
                    spool = self.spool._wake_deliver_spool("sid", "text", "tid", platform="remote")
                    if url is None:
                        self.assertIsNone(runner)
                        self.assertEqual(rec.get("error_class"), "missing_endpoint")
                        self.assertIs(spool, False)
                        opener.open.assert_not_called()
                        continue
                    self.assertIs(runner, True)
                    self.assertIs(spool, True)
                    self.assertEqual(opener.open.call_count, 2)
                    for call in opener.open.call_args_list:
                        req = call.args[0]
                        self.assertEqual(req.full_url, url)
                        self.assertEqual(req.get_header("Authorization"), auth)
                        self.assertEqual(req.get_header("X-hermes-session-id"), "sid")
                        self.assertEqual(req.get_header("Idempotency-key"), "tid")
                        self.assertEqual(json.loads(req.data)["messages"],
                                         [{"role": "user", "content": "text"}])


if __name__ == "__main__":
    unittest.main()
