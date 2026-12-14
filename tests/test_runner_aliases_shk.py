import ast
from pathlib import Path
import unittest

# w2-21: the header may bind a shared name ONLY when an in-repo consumer
# addresses wf.<name> (patch seam or documented runner API). Internal call
# sites qualify wfcommon.<name>; a bare name at a runner call site may
# otherwise be a definition, an alias, or absent.
COMPATIBILITY = {
    "FP_RULE_VERSION", "SeatCapError", "active_child", "bake_route_receipts",
    "child_metrics", "efp", "graph_fingerprint", "jload", "node_rec", "own_table_memo",
    "record_efp_valid", "runs_root", "seat_forbidden_models", "validate", "validate_graph",
    # patch seam: tests/test_deleted_cwd_resume_5c37b19.py swaps wf.when_true.
    "when_true",
}


class RunnerAliases(unittest.TestCase):
    def test_only_compatibility_bindings_may_alias_wfcommon(self):
        source = Path(__file__).resolve().parents[1] / "wf.py"
        header = ast.parse(source.read_bytes()).body
        header = header[:next(i for i, node in enumerate(header)
                              if isinstance(node, ast.FunctionDef) and node.name == "_route_home")]
        aliases = {node.targets[0].id for node in header
                   if (isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
                       and isinstance(node.value, ast.Attribute)
                       and isinstance(node.value.value, ast.Name)
                       and node.value.value.id == "wfcommon")}
        self.assertEqual(aliases - COMPATIBILITY, set(), "qualify internal uses with wfcommon")
        self.assertEqual(aliases, COMPATIBILITY, "a dead binding is a concept, not a courtesy")


if __name__ == "__main__":
    unittest.main()
