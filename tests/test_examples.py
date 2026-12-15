#!/usr/bin/env python3
"""examples/: the two shape graphs must pass the real door, not a mirror of it.

Data shapes under test (the deliverables, named before the logic):
  - examples/review/council-shape.workflow.json — docket echo -> blind review
    fan-out -> adjudicate barrier -> report; graph dict {grammar, name,
    description, provenance, nodes[]}.
  - examples/build/crew-shape.workflow.json — orders echo -> crew fan-out ->
    re-run verify -> closeout; same dict shape.
  - examples/README.md — first screen is exactly the three TTFW steps
    (write goal -> workflow{action:"start", goal} -> workflow{action:"status",
    run_id}); every step verb resolves against the door's ACTIONS table (w2N-11:
    the pin tests the real verb surface, not literal brand prose).

Behavior, not internals: the door is invoked through its own CLI and its own
API (the same pipeline the `workflow` tool walks), the shipped bytes pass the
publish scrub audit, and the README's opening screen carries exactly three
numbered steps naming two door actions that exist in the shipped ACTIONS table. Run directly (suite.py law) or under
pytest; exit 0 = green either way.
"""
import importlib.util as _ilu
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import wfcommon  # noqa: E402

COUNCIL = ROOT / "examples" / "review" / "council-shape.workflow.json"
CREW = ROOT / "examples" / "build" / "crew-shape.workflow.json"
README = ROOT / "examples" / "README.md"

# Import the publish scrub's OWN merged pattern (built-in + scripts/scrub-list.txt)
# so estate vocab or a vendor model name smuggled into an example fails HERE, at
# the change that introduced it — same law as test_example_census_fanout.py.
_mp_spec = _ilu.spec_from_file_location("make_public", ROOT / "scripts" / "make_public.py")
assert _mp_spec and _mp_spec.loader, "scripts/make_public.py must exist"
_make_public = _ilu.module_from_spec(_mp_spec)
_mp_spec.loader.exec_module(_make_public)
SCRUB = _make_public.load_scrub_list(ROOT)


def _door_cli(graph_path):
    """The real door CLI: rc 0 and a VALID ok line, or the printed verdict."""
    r = subprocess.run([sys.executable, str(ROOT / "wf.py"), "validate", str(graph_path)],
                       cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 0, f"door CLI refused {graph_path.name} (rc={r.returncode}):\n{r.stdout}{r.stderr}"
    assert "VALID ok" in r.stdout, f"door CLI printed no VALID ok for {graph_path.name}:\n{r.stdout}"
    return r.stdout


def _load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _readme_first_screen():
    """Text from the H1 down to the first '##' section — what a reader sees first."""
    text = README.read_text(encoding="utf-8")
    head = text.split("\n## ", 1)[0]
    return head


def test_council_shape_passes_the_door():
    assert _door_cli(COUNCIL)
    assert wfcommon.validate_graph_full(_load(COUNCIL)) == []


def test_crew_shape_passes_the_door():
    assert _door_cli(CREW)
    assert wfcommon.validate_graph_full(_load(CREW)) == []


def test_shipped_bytes_pass_the_scrub_audit():
    """The two shipped graphs are the new bytes; the README's map rows predate
    this PR and ride the publish audit's guard list (bead-to-prod etc.)."""
    for path in (COUNCIL, CREW):
        assert SCRUB.search(path.read_text(encoding="utf-8")) is None, \
            f"{path.name} carries a scrub hit (estate vocab or a vendor model name)"


def test_no_seat_pins_a_model():
    """Route rides the seat default / capability classes, never a vendor id."""
    for path in (COUNCIL, CREW):
        g = _load(path)
        assert "model" not in g.get("defaults", {})
        for n in g["nodes"]:
            assert "model" not in n, f"{path.name}: node {n.get('id')} pins a model"


def _door_actions():
    """The door's own closed ACTIONS table — the real verb surface the README
    must teach (w2N-11: step verbs resolve against code, never brand prose)."""
    spec = _ilu.spec_from_file_location("door_examples", ROOT / "__init__.py")
    assert spec and spec.loader, "__init__.py (the door) must exist"
    mod = _ilu.module_from_spec(spec)
    spec.loader.exec_module(mod)
    actions = getattr(mod, "ACTIONS", None)
    assert isinstance(actions, dict) and actions, "the door must publish its ACTIONS table"
    return set(actions)


def test_readme_first_screen_is_exactly_three_steps():
    actions = _door_actions()
    head = _readme_first_screen()
    steps = re.findall(r"(?m)^[123]\. ", head)
    numbered_any = re.findall(r"(?m)^\d+\. ", head)
    assert len(numbered_any) == 3 and steps == ["1. ", "2. ", "3. "], \
        f"first screen carries {len(numbered_any)} numbered steps, expected exactly 3"
    assert re.search(r"write the goal", head, re.I), "step 1 must be: write the goal"
    blocks = re.split(r"(?m)^(?=[123]\. )", head)
    step = {int(b[0]): b for b in blocks if re.match(r"[123]\. ", b)}
    for no, verb, arg in ((2, "start", "goal"), (3, "status", "run_id")):
        toks = re.findall(r'workflow\{action:"([a-z_]+)"', step[no])
        assert toks, f"step {no} must name a workflow tool action, not prose"
        dead = sorted(set(toks) - actions)
        assert not dead, f"step {no} teaches {dead} — verbs with no door behind them"
        assert toks[0] == verb, f"step {no} must lead with {verb!r}, got {toks[0]!r}"
        assert f"{arg}:" in step[no], f"step {no} must show the {arg} parameter"
    broken = re.findall(r"(?m)\bworkflows (start|status|run|stop|release|save|list)\b", head)
    assert not broken, f"first screen still brands a 'workflows {broken[0]}' CLI that ships nowhere"


def test_map_rows_resolve_to_files():
    """Behavior, not prose (hwsep-iyc w1-08): every graph a map row NAMES must be
    a file on disk. The old pin asserted two file names appeared in the map text —
    a prose-presence check that stayed green while the same map also handed
    readers five rows for graphs the release ZIP does not carry, and that would
    break the moment those rows were deleted. Resolving each row is the property
    that matters (a row naming a missing file is a lie); whether the row also
    ships is the pack resolver's question, tests/test_docs_surface_drift.py."""
    text = README.read_text(encoding="utf-8")
    rows = re.findall(r"\]\(([a-z]+/[^)\s]+\.json)\)", text)
    assert rows, "examples/README.md parsed no graph rows — did the map shape change?"
    missing = sorted({t for t in rows if not (README.parent / t).is_file()})
    assert not missing, f"map row(s) name a file that does not exist: {missing}"


if __name__ == "__main__":
    ok = True
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"PASS {name}")
            except AssertionError as e:
                ok = False
                print(f"FAIL {name} :: {e}")
    print("ALL PASS (6 example-shape contracts)" if ok else "FAILURES PRESENT")
    sys.exit(0 if ok else 1)
