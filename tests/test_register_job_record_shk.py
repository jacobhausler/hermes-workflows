from contextlib import ExitStack
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import wf


class RegisterJobRecord(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        enter = stack.enter_context
        tmp = enter(tempfile.TemporaryDirectory())
        self.rundir = Path(tmp)
        self.node = {"id": "work", "type": "agent", "goal": "produce fixture"}
        self.byid = {"work": self.node}
        self.target = self.rundir / "jobs/work.json"
        self.artifact = self.rundir / "answer.json"
        self.log = self.rundir / "job.log"
        self.log.touch()
        # Exercise the actual writer; substitute process identity/ancestry only.
        self.pid = 3456
        enter(patch.object(wf, "active_child", return_value={"pid": os.getpid()}))
        enter(patch.object(wf, "_subtree_of", return_value={self.pid}))
        enter(patch.object(wf, "_proc_boottime", return_value=42))
        enter(patch.object(wf, "_proc_alive", return_value=True))
        enter(patch.object(wf.os, "getpgid", return_value=self.pid))

    def register(self):
        return wf.register_job(self.rundir, self.node, self.byid, self.pid, self.artifact, self.log)

    def test_publish_only_after_complete_and_leave_retry_possible(self):
        visible = []

        def interrupted_dump(_record, stream):
            stream.write('{"status":')
            stream.flush()
            visible.append(self.target.exists())
            raise OSError("fixture interrupted write")

        with patch.object(wf.json, "dump", side_effect=interrupted_dump):
            with self.assertRaisesRegex(OSError, "fixture interrupted write"):
                self.register()
        self.assertEqual(visible, [False], "reader could see a partial final record")
        self.assertFalse(self.target.exists())
        self.assertEqual(list(self.target.parent.iterdir()), [])
        accepted = self.register()
        self.assertEqual(json.loads(self.target.read_bytes()), accepted)

    def test_duplicate_preserves_first_record_and_cleans_staging_file(self):
        accepted = self.register()
        first = self.target.read_bytes()
        with self.assertRaises(FileExistsError):
            self.register()
        self.assertEqual(json.loads(first), accepted)
        self.assertEqual(self.target.read_bytes(), first)
        self.assertEqual(list(self.target.parent.iterdir()), [self.target])


if __name__ == "__main__":
    unittest.main()
