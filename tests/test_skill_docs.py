"""Portable authoring skill contract; no provider or live-home dependencies."""
from pathlib import Path
import re

root = Path(__file__).resolve().parents[1]
skill = (root / "SKILL.md").read_text(encoding="utf-8")
assert skill.startswith("---\n")
front, body = skill.split("---\n", 2)[1:]
match = re.search(r'^description:\s*["\']?([^\n"\']+)', front, re.M)
assert match is not None
desc = match.group(1)
assert all(word in desc[:57].lower() for word in ("workflow", "fan-out", "audit", "census")), desc
assert len(desc) <= 60, desc
assert len(skill.splitlines()) < 110, len(skill.splitlines())
assert "cheapest tier" not in skill.lower()
assert "haus " not in skill.lower()
assert "/opt/hermes" not in skill
assert "```json" not in skill  # main guide should not duplicate reference grammar
assert "Cards are optional" in skill, "SKILL.md must not require rendered cards for execution"
assert "composer" in skill, "SKILL.md must describe the composer SDK gate handoff"
assert "graph_path" in skill and "proposed" not in skill.lower()
assert "interrupted" in skill
assert "seat default" in skill.lower() and "not" in skill.lower()
assert all((root / "references" / f).is_file() for f in ("grammar.md", "operations.md", "development.md"))
assert "agent.when" in (root / "references/grammar.md").read_text()
_ver = re.search(r"^version:\s*([\d.]+)", (root / "plugin.yaml").read_text(), re.M).group(1)
assert f"workflow {_ver}" in (root / "references/grammar.md").read_text().lower(), f"grammar.md must name {_ver}"
assert f"version: {_ver}" in skill, f"SKILL.md front-matter must name {_ver}"
# A6 drift guard: every shape row in budgets.md must equal SHAPE_PRESETS exactly.
import sys as _sys
_sys.path.insert(0, str(root))
import wfcommon as _wfc
_budgets = (root / "references/budgets.md").read_text(encoding="utf-8")
_rows = dict((m[0], (int(m[1]), int(m[2]))) for m in
             re.findall(r"^\|\s*(\w+)\s*\|\s*(\d+)\s*\|\s*(\d+)\s*\|", _budgets, re.M))
assert set(_rows) == set(_wfc.SHAPE_PRESETS), f"budgets.md shapes {_rows} != SHAPE_PRESETS"
for _shape, _preset in _wfc.SHAPE_PRESETS.items():
    assert _rows[_shape] == (_preset["max_turns"], _preset["timeout"]), \
        f"budgets.md row {_shape}={_rows[_shape]} drifts from SHAPE_PRESETS {_preset}"
# est-orcj9.18 (skipped-gate law, doc half): the door must NAME the on_skip default.
# The engine prunes on a false `when` (wf.py `get("on_skip", "prune")` on every skip
# path) and grammar.md says so; the old tool-description line claimed the opposite
# ("default pass = the arm still runs"), was deleted, and left the door silent.
# Silence is the same trap for an author who never opens the reference: pin the
# description <-> grammar <-> engine parity line here.
import importlib.util as _ilu
_dspec = _ilu.spec_from_file_location("skill_docs_door", root / "__init__.py")
_door = _ilu.module_from_spec(_dspec)
_dspec.loader.exec_module(_door)
_gd = _door.WORKFLOW_PARAMS["properties"]["graph"]["description"]
assert re.search(r"on_skip[^.\n]{0,60}default[^.\n]{0,20}prune"
                 r"|default[^.\n]{0,30}on_skip[^.\n]{0,30}prune", _gd, re.I), \
    "tool description must name the on_skip default prune (engine default)"
assert '"pass"' in _gd, "tool description must name on_skip pass as the keep-the-arm option"
# read_file cuts every line after 2,000 characters and appends "... [truncated]",
# so an agent following SKILL.md into references/ would silently lose the rest.
# Hold the shipped guides under that limit: a long line must fail the build.
_long = []
for _path in [root / "SKILL.md", *sorted((root / "references").glob("*.md"))]:
    for _i, _line in enumerate(_path.read_text(encoding="utf-8").splitlines(), 1):
        if len(_line) > 2000:
            _long.append(f"{_path.name}:{_i} ({len(_line)})")
assert not _long, "lines over the 2,000-char read_file limit: " + ", ".join(_long[:10])
_grammar = (root / "references/grammar.md").read_text(encoding="utf-8")
assert 'defaults to `on_skip:"prune"`' in _grammar, \
    "grammar.md must keep documenting the prune default (engine parity)"
_engine = (root / "wf.py").read_text(encoding="utf-8")
assert _engine.count('get("on_skip", "prune")') >= 2, \
    "engine must keep prune as the on_skip default on the gate and agent skip paths"
print("ALL PASS: portable workflow skill")
