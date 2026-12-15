import ast
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import wf


def classes(expr):
    if isinstance(expr, ast.IfExp):
        return classes(expr.body) | classes(expr.orelse)
    if not isinstance(expr, ast.Constant) or not isinstance(expr.value, str):
        raise AssertionError(f"Wake class is not a finite literal at line {expr.lineno}")
    return {expr.value}


def written_classes():
    """Track delivery-row assignments and literal rows given to the append funnel.

    Do not scan unrelated error_class values from node records or events.
    The current watchdog and spool writers emit no error_class field.
    """
    tree = ast.parse((ROOT / "wf.py").read_text(encoding="utf-8"))
    deliver = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_wake_deliver")
    result = set()
    for n in ast.walk(deliver):
        if isinstance(n, ast.Assign) and any(
            isinstance(t, ast.Subscript) and isinstance(t.value, ast.Name) and t.value.id == "rec"
            and isinstance(t.slice, ast.Constant) and t.slice.value == "error_class"
            for t in n.targets
        ):
            result |= classes(n.value)
    for n in ast.walk(tree):
        if (isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "_wake_append"
                and len(n.args) == 2 and isinstance(n.args[1], ast.Dict)):
            result |= {value for key, expr in zip(n.args[1].keys, n.args[1].values)
                       if isinstance(key, ast.Constant) and key.value == "error_class"
                       for value in classes(expr)}
    return result


class WakeClasses(unittest.TestCase):
    def test_retry_exhaustion_class_is_declared(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)
            wf._notify_terminal_exhausted(run, "run.failed", "fixture-tid")
            row = json.loads((run / "wake.jsonl").read_text())
            self.assertIsNone(row["delivered"])
            self.assertEqual(row["error_class"], "retry_exhausted")
            self.assertIn(row["error_class"], getattr(wf, "WAKE_CLASSES", ()))

    def test_declared_vocabulary_matches_writer_literals(self):
        self.assertIsInstance(getattr(wf, "WAKE_CLASSES", None), frozenset)
        self.assertEqual(wf.WAKE_CLASSES, written_classes())


if __name__ == "__main__":
    unittest.main()
