#!/usr/bin/env python3
"""est-sy342.32 (PR #810 followup 1): the _cue_fold_due precondition, made structural.

The fold publishes outside the eviction lock and drops FETCHER + PUBLISHED
together, and its docstring records WHY that needs no membership guard: the
poller fold is the ONLY evictor of _CUE_FETCHERS (precondition noted in merge
3c1a352d, triage re-check 2026-12-06 confirmed the count is ONE). A comment can
rot; this test cannot silently: it parses wf.py and fails when ANY code path
other than _cue_fold_due removes keys from _CUE_FETCHERS, or when the fold's
own evictor stops dropping the paired _CUE_PUBLISHED snapshot. If it ever goes
red, take one of the two documented cures: re-guard the publish inside the
fold's lock, or sweep _CUE_PUBLISHED orphans in the expiry scan.

Static scope (AST): an evictor that reaches the dict through an alias
(`d = _CUE_FETCHERS; d.pop(k)`) is invisible here, same as everywhere a grep
would reach.
"""
import ast
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
tree = ast.parse((ROOT / "wf.py").read_text())

DICT = "_CUE_FETCHERS"
PUBLISHED = "_CUE_PUBLISHED"
FOLD = "_cue_fold_due"
EVICT_METHODS = {"pop", "popitem", "clear"}

checks = 0
fails = []


def check(label, ok, detail=""):
    global checks
    checks += 1
    print(("PASS " if ok else "FAIL ") + label + ((" — " + detail) if not ok and detail else ""))
    if not ok:
        fails.append(label)


def _is_dict_name(node):
    return isinstance(node, ast.Name) and node.id == DICT


def evictors():
    """Every key-removing touch of _CUE_FETCHERS: `del _CUE_FETCHERS[...]`,
    `del _CUE_FETCHERS`, `_.pop/popitem/clear(...)`, and rebinding
    `_CUE_FETCHERS = ...` (a rebinding drops every key). Returns
    (kind, lineno, enclosing_function_or_None)."""
    found = []

    def visit(node, fn):
        for child in ast.iter_child_nodes(node):
            kind = None
            if isinstance(child, ast.Delete):
                for t in child.targets:
                    if _is_dict_name(t) or (isinstance(t, ast.Subscript) and _is_dict_name(t.value)):
                        kind = "del"
            elif isinstance(child, ast.Call) and isinstance(child.func, ast.Attribute) \
                    and child.func.attr in EVICT_METHODS and _is_dict_name(child.func.value):
                kind = child.func.attr + "()"
            elif isinstance(child, (ast.Assign, ast.AnnAssign)):
                tgts = child.targets if isinstance(child, ast.Assign) else [child.target]
                if any(_is_dict_name(t) for t in tgts):
                    kind = "rebind"
            if kind:
                found.append((kind, getattr(child, "lineno", 0), fn))
            visit(child, child.name if isinstance(
                child, (ast.FunctionDef, ast.AsyncFunctionDef)) else fn)

    visit(tree, None)
    return found


def fold_body():
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == FOLD:
            return n
    return None


CURE = ("a second _CUE_FETCHERS evictor appeared — the PR #810 precondition fired: "
        "re-guard the publish at the fold, or sweep _CUE_PUBLISHED orphans in the "
        "expiry scan (docstring of _cue_fold_due; est-sy342.32)")

ev = evictors()
in_fold = [e for e in ev if e[2] == FOLD]

# The declaration `_CUE_FETCHERS = {}` at module scope is the dict's birth, not
# an eviction: exactly one module-scope rebind whose value is an empty dict is
# allowed. Any other rebind (or a non-empty one) drops keys and counts.
decl_linenos = set()
for n in ast.walk(tree):
    if isinstance(n, ast.Assign) and isinstance(n.value, ast.Dict) and not n.value.keys \
            and any(_is_dict_name(t) for t in n.targets):
        decl_linenos.add(n.lineno)

outside = [e for e in ev if e[2] != FOLD
           and not (e[0] == "rebind" and e[2] is None and e[1] in decl_linenos)]

check("the fold evicts: _cue_fold_due contains a _CUE_FETCHERS removal",
      bool(in_fold),
      "found none — the guard's anchor moved: the poller fold no longer evicts at all, "
      "so demand entries are never dropped (relocate this test with the fold or fail the design)")
check("the fold is the ONLY evictor: no removal of _CUE_FETCHERS outside _cue_fold_due",
      not outside,
      "found: " + ", ".join(f"{k} at wf.py:{ln}" for k, ln, _ in outside) + " — " + CURE)

fold = fold_body()
pub_pops = []
if fold is not None:
    for n in ast.walk(fold):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) \
                and n.func.attr in ("pop", "popitem") and isinstance(n.func.value, ast.Name) \
                and n.func.value.id == PUBLISHED:
            pub_pops.append(n.lineno)
check("the fold's evictor is conjoined: the same loop drops the _CUE_PUBLISHED snapshot",
      fold is not None and bool(pub_pops),
      "the fold evicts fetchers without popping published keys — orphan snapshots "
      "would already never be revisited (the #810 adversarial probe's shape)")

print(f"{checks} checks, {len(fails)} failures")
sys.exit(1 if fails else 0)
