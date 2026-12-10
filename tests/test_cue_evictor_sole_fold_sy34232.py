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

est-sy342.134 (the #949 review's items 1-2) widened this file from a scan of
`wf.py` alone to a scan of every production module, closed the two removal
spellings the AST walk used to walk past, tightened the conjoined leg to the
loop that actually does the eviction, and cut the declaration allowance from
"any module-scope empty-dict rebind" to the ONE birth statement the comment
claims. The detector is exercised on FIXTURE sources too — a guard that only
ever sees the one tree it was written against has never been tested.

Detector scope (AST): an evictor that reaches the dict through an ALIAS
(`d = _CUE_FETCHERS; d.pop(k)`) is INVISIBLE NO LONGER — est-sy342.153 FU-4
cured that: alias bindings are collected per module and method/subscript
removals through them count, while rebinding an alias (`d = {}`) is a binding
change, not an eviction (the dict survives under its real name). Every other
removal spelling the review could write down is caught, and the fixtures
below are the proof. The production surface is the git-tracked file list
when git is reachable (FU-4: a stray untracked copy of wf.py used to redden
the namer leg locally), with the rglob walk as fallback on archive trees.
"""
import ast
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
tree = ast.parse((ROOT / "wf.py").read_text())

DICT = "_CUE_FETCHERS"
PUBLISHED = "_CUE_PUBLISHED"
FOLD = "_cue_fold_due"
# `__delitem__` is the dunder a `del d[k]` compiles down to: written out, it is
# the SAME eviction with a louder name, and the #949 review's probe H showed the
# method set reading only the three friendly names let it through (est-sy342.134
# item 1). The functional family (`dict.pop(_CUE_FETCHERS, k)`) is the other
# spelling of the same act and is matched by _FUNNEL_TYPES below.
EVICT_METHODS = {"pop", "popitem", "clear", "__delitem__"}
_FUNNEL_TYPES = {"dict", "builtins"}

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


def _is_funnel_type(node):
    """The callee of `dict.pop(_CUE_FETCHERS, …)` / `dict.__delitem__(…, k)`."""
    return isinstance(node, ast.Name) and node.id in _FUNNEL_TYPES


def _alias_names(root):
    """Names bound to the dict itself (`d = _CUE_FETCHERS`) — removals through
    them are the same act (est-sy342.153 FU-4)."""
    out = set()
    for n in ast.walk(root):
        if isinstance(n, (ast.Assign, ast.AnnAssign)) and (
                (isinstance(n.value, ast.Name) and n.value.id == DICT)
                # the cross-module form: `d = wf._CUE_FETCHERS`
                or (isinstance(n.value, ast.Attribute) and n.value.attr == DICT)):
            tgts = n.targets if isinstance(n, ast.Assign) else [n.target]
            out.update(t.id for t in tgts if isinstance(t, ast.Name) and t.id != DICT)
    return out


def evictors(root=None):
    """Every key-removing touch of _CUE_FETCHERS in the tree rooted at `root`
    (default: the whole module set this file scans). Recognised shapes:
      `del _CUE_FETCHERS[...]` / `del _CUE_FETCHERS`            -> "del"
      `_CUE_FETCHERS.pop/popitem/clear/__delitem__(…)`          -> "<m>()"
      `dict.pop(_CUE_FETCHERS, …)` and friends                  -> "<m>()"
      `d = _CUE_FETCHERS` then `d.pop(…)` / `del d[…]`          -> "<m>(…) via alias" /
                                                                    "del via alias"
      `_CUE_FETCHERS = …` (a rebinding drops every key)          -> "rebind"
    A REBIND of an alias (`d = {}`) is not an eviction: the dict survives under
    its real name. Returns (kind, lineno, enclosing_function_or_None)."""
    found = []
    roots = [tree] if root is None else list(root)
    aliases = set()

    def visit(node, fn):
        for child in ast.iter_child_nodes(node):
            kind = None
            if isinstance(child, ast.Delete):
                for t in child.targets:
                    if _is_dict_name(t) or (isinstance(t, ast.Subscript) and _is_dict_name(t.value)):
                        kind = "del"
                    elif isinstance(t, ast.Subscript) and isinstance(t.value, ast.Name) \
                            and t.value.id in aliases:
                        kind = "del via alias"
            elif isinstance(child, ast.Call) and isinstance(child.func, ast.Attribute) \
                    and child.func.attr in EVICT_METHODS and (
                        _is_dict_name(child.func.value)
                        # an alias reached the dict: the same act, quieter name
                        or (isinstance(child.func.value, ast.Name)
                            and child.func.value.id in aliases)
                        # the functional spelling: the dict is the FIRST argument
                        # and the callee is the type, not an instance
                        or (_is_funnel_type(child.func.value) and child.args
                            and _is_dict_name(child.args[0]))):
                kind = child.func.attr + "()"
                if isinstance(child.func.value, ast.Name) and child.func.value.id in aliases:
                    kind += " via alias"
            elif isinstance(child, (ast.Assign, ast.AnnAssign)):
                tgts = child.targets if isinstance(child, ast.Assign) else [child.target]
                if any(_is_dict_name(t) for t in tgts):
                    kind = "rebind"
            if kind:
                found.append((kind, getattr(child, "lineno", 0), fn))
            visit(child, child.name if isinstance(
                child, (ast.FunctionDef, ast.AsyncFunctionDef)) else fn)

    for r in roots:
        aliases = _alias_names(r)
        visit(r, None)
    return found


def fold_body(node=None):
    """The fold's body — the LAST module-level definition wins in Python, which
    is what the fixtures rely on to override the well-formed one."""
    found = None
    for n in ast.walk(tree if node is None else node):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == FOLD:
            found = n
    return found


def _enclosing_loop(node, top):
    """The nearest For/While/AsyncFor ancestor of `node` inside `top`, or None.
    Identity-compared against the sibling's loop, so a pop in a DIFFERENT loop
    never counts as conjoined (est-sy342.134 item 2)."""
    parents = {}
    for p in ast.walk(top):
        for c in ast.iter_child_nodes(p):
            parents[c] = p
    cur = node
    while cur is not None and cur is not top:
        if isinstance(cur, (ast.For, ast.AsyncFor, ast.While)):
            return cur
        cur = parents.get(cur)
    return None


def conjoined(fold):
    """True when one and the same LOOP both removes a _CUE_FETCHERS key and pops
    the paired _CUE_PUBLISHED snapshot. The #949 review's item 2: the old leg
    accepted a pop ANYWHERE in the fold, so moving it out of the expiry loop —
    the exact edit that orphans a snapshot for every key the loop skips — kept
    the leg green."""
    if fold is None:
        return False
    drop_loops, pub_loops = set(), set()
    for n in ast.walk(fold):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) \
                and n.func.attr in EVICT_METHODS and _is_dict_name(n.func.value):
            loop = _enclosing_loop(n, fold)
            if loop is not None:
                drop_loops.add(id(loop))
        elif isinstance(n, (ast.Delete,)):
            for t in n.targets:
                if isinstance(t, ast.Subscript) and _is_dict_name(t.value):
                    loop = _enclosing_loop(n, fold)
                    if loop is not None:
                        drop_loops.add(id(loop))
        elif isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) \
                and n.func.attr in EVICT_METHODS and isinstance(n.func.value, ast.Name) \
                and n.func.value.id == PUBLISHED:
            loop = _enclosing_loop(n, fold)
            if loop is not None:
                pub_loops.add(id(loop))
    return bool(drop_loops & pub_loops)


def decl_lines(root):
    """Linenos of every module-scope `_CUE_FETCHERS = {}` (the empty-dict birth)."""
    out = []
    for n in ast.walk(root):
        if isinstance(n, ast.Assign) and isinstance(n.value, ast.Dict) and not n.value.keys \
                and any(_is_dict_name(t) for t in n.targets):
            out.append(n.lineno)
    return sorted(out)


def scan(root):
    """The whole verdict over one parsed tree: (decls, in_fold, outside, fold).
    The declaration allowance is the FIRST module-scope birth only — a second
    module-scope reset to {} drops every live key and is an evictor, which is
    what the "exactly one" comment already promises (est-sy342.134 item 2)."""
    ev = evictors([root])
    in_fold = [e for e in ev if e[2] == FOLD]
    decls = decl_lines(root)
    birth = {decls[0]} if decls else set()
    outside = [e for e in ev if e[2] != FOLD
               and not (e[0] == "rebind" and e[2] is None and e[1] in birth)]
    return decls, in_fold, outside, fold_body(root)


def _git_census_is_authoritative(listing, prefix):
    """The git answer's authority over THIS tree: the listing's stdout bytes when
    git speaks FOR the tree, None when it does not. est-sy342.162 F2: the two
    ways git can answer rc 0 while describing nothing — the tree extracted
    UNTRACKED inside another git repo (ls-files returns an empty list, so the
    census reads 'production .py files scanned: 0' and the namer legs redden
    while the rglob walk would pass), and any placement of this tree in a git
    SUBDIRECTORY (show-prefix names the ancestor walk). A real checkout of this
    repo tracks wf.py at its own top level, so requiring the listing to hold
    wf.py with an empty show-prefix accepts exactly the trees the census was
    written for."""
    if listing is None or prefix is None:
        return None
    if listing.returncode != 0 or prefix.returncode != 0:
        return None
    if prefix.stdout.strip():
        return None
    return listing.stdout if b"wf.py" in listing.stdout.split(b"\0") else None


def production_sources():
    """Every shipped .py outside tests/ — the modules the guard must read. The
    #949 review's item 1: the scan used to be wf.py alone, so an evictor added
    in another module was invisible to a guard whose whole claim is uniqueness.
    The #966 review's carried FU-4: the walk used to be `ROOT.rglob("*.py")`,
    which a STRAY untracked copy of wf.py (an unpacked tree, a scratch `build/`)
    fed with a file that never ships — the namer leg reddened locally and CI
    stayed green. The tracked manifest is the shipped surface, so `git
    ls-files` is the census when git answers FOR THIS TREE (est-sy342.162 F2:
    an rc-0 answer that omits wf.py, or that needed an ancestor walk to reach
    the directory, is the outer repo speaking — or saying nothing — not this
    tree); the rglob walk stays as the fallback wherever git does not answer
    for the tree (no `.git`, e.g. the shelf file's archive-copy re-derivation
    trick, or an untracked copy inside another repo), where the tree itself is
    the whole truth and no stray is expected."""
    try:
        listing = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z"],
                                 capture_output=True, timeout=10)
        prefix = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--show-prefix"],
                                capture_output=True, timeout=10)
    except OSError:
        listing = prefix = None
    _manifest = _git_census_is_authoritative(listing, prefix)
    if _manifest is not None:
        out = []
        for raw in _manifest.split(b"\0"):
            rel = raw.decode("utf-8", "replace")
            if not rel.endswith(".py"):
                continue
            parts = pathlib.PurePosixPath(rel).parts
            if parts[0] == "tests" or any(p.startswith(".") for p in parts):
                continue
            if not (ROOT / rel).is_file():        # tracked but locally deleted
                continue
            out.append(rel)
        return sorted(out)
    out = []
    for p in sorted(ROOT.rglob("*.py")):
        rel = p.relative_to(ROOT)
        parts = rel.parts
        if parts[0] == "tests" or any(part.startswith(".") for part in parts):
            continue
        out.append(rel.as_posix())
    return out


CURE = ("a second _CUE_FETCHERS evictor appeared — the PR #810 precondition fired: "
        "re-guard the publish at the fold, or sweep _CUE_PUBLISHED orphans in the "
        "expiry scan (docstring of _cue_fold_due; est-sy342.32)")

_decl, in_fold, outside, fold = scan(tree)

check("the fold evicts: _cue_fold_due contains a _CUE_FETCHERS removal",
      bool(in_fold),
      "found none — the guard's anchor moved: the poller fold no longer evicts at all, "
      "so demand entries are never dropped (relocate this test with the fold or fail the design)")
check("the fold is the ONLY evictor: no removal of _CUE_FETCHERS outside _cue_fold_due",
      not outside,
      "found: " + ", ".join(f"{k} at wf.py:{ln}" for k, ln, _ in outside) + " — " + CURE)
check("exactly ONE module-scope birth statement exists (the comment's 'exactly one')",
      len(_decl) == 1,
      f"found {_decl} — a second `_CUE_FETCHERS = {{}}` at module scope is a wipe, "
      "not a birth")
check("the fold's evictor is conjoined: one loop drops BOTH the fetcher and its "
      "_CUE_PUBLISHED snapshot",
      conjoined(fold),
      "the fold evicts fetchers without popping published keys IN THE SAME LOOP — orphan "
      "snapshots would already never be revisited (the #810 adversarial probe's shape; "
      "est-sy342.134 item 2: a pop parked in another loop is the same orphaning edit)")

# ---- est-sy342.134 item 1: the guard now covers the WHOLE production surface ----
_prod = production_sources()
_namers = [rel for rel in _prod
           if DICT in (ROOT / rel).read_text(encoding="utf-8", errors="replace")]
check("the scan sees every production module, not just wf.py",
      "wf.py" in _prod and len(_prod) > 1,
      f"production .py files scanned: {len(_prod)}")
check("wf.py is the ONLY production module that names _CUE_FETCHERS at all",
      _namers == ["wf.py"],
      f"namers: {_namers} — an evictor written in another module would join the fold's "
      "dict from outside the fold's lock (" + CURE + ")")
# est-sy342.153 FU-4: this used to be an if/else on `_multi` — whenever the namer
# leg above was green `_multi` was empty, `any([])` was False, and the check passed
# VACUOUSLY. It now runs the real evictor walk over every production module, so it
# can go red on its own claim (an evictor the substring namer somehow missed) and
# stays green for a reason.
_ev_out = [(rel, kind, ln) for rel in _prod
           for kind, ln, _fn in scan(ast.parse((ROOT / rel).read_text(
               encoding="utf-8", errors="replace")))[2]]
check("…and no such second module evicts today: the evictor WALK (not the "
      "substring namer) runs over every production module and finds nothing "
      "outside the fold", not _ev_out,
      f"out-of-fold evictors: {_ev_out} — " + CURE)

# ---- est-sy342.162 F2: the census authority rule, pinned on fake git answers ----
# The untracked-copy face cannot be forced without a second tree, so the DECISION
# is the fixture: the rc-0 answers that faked 'production .py files scanned: 0'
# on a tree the rglob walk passes (the #975 review-s exact-head report: 16 checks,
# 2 failures, CI green throughout) must route to the rglob fallback (None), and
# the answer a real checkout gives must stay authoritative (its bytes) — the
# census cannot silently flip which source it trusts.
class _Proc:
    def __init__(self, rc, out=b""):
        self.returncode, self.stdout = rc, out


check("census authority: a top-level tracked listing holding wf.py describes the tree "
      "(est-sy342.162 F2)",
      _git_census_is_authoritative(_Proc(0, b"wf.py\0wfcommon.py\0"), _Proc(0, b""))
      == b"wf.py\0wfcommon.py\0",
      "a real checkout must keep the git census (est-sy342.140 FU-4)")
check("census authority: …an rc-0 EMPTY listing — the untracked copy inside another "
      "repo — does not (est-sy342.162 F2)",
      _git_census_is_authoritative(_Proc(0, b""), _Proc(0, b"inner/")) is None,
      "this empty outer-repo answer is what faked 'scanned: 0' and reddened the namer "
      "legs on a tree the rglob walk passes")
check("census authority: …a listing missing the top-level anchor wf.py does not, even "
      "at an empty show-prefix (est-sy342.162 F2)",
      _git_census_is_authoritative(_Proc(0, b"notes.py\0"), _Proc(0, b"")) is None,
      "no wf.py means the listing is not this repo's manifest")
check("census authority: …a non-empty show-prefix does not, even when the listing "
      "holds wf.py (est-sy342.162 F2)",
      _git_census_is_authoritative(_Proc(0, b"wf.py\0"), _Proc(0, b"sub/")) is None,
      "the tree sits in a git subdirectory: ls-files answers under the outer repo")
check("census authority: …a failed or absent git answer does not (est-sy342.162 F2)",
      _git_census_is_authoritative(_Proc(128, b""), _Proc(0, b"")) is None
      and _git_census_is_authoritative(None, None) is None,
      "the no-git archive-tree fallback to rglob must keep working")

# ---- the detector's own teeth: fixtures the OLD detector walked past ----
_FOLD_OK = '''
_CUE_FETCHERS = {}
_CUE_PUBLISHED = {}

def _cue_fold_due():
    for k in list(_CUE_FETCHERS):
        del _CUE_FETCHERS[k]
        _CUE_PUBLISHED.pop(k, None)
'''


def _fx(body):
    return ast.parse(_FOLD_OK + body)


_PROBE_H = '''
def _probe_h(k):
    _CUE_FETCHERS.__delitem__(k)
'''
_FUNC = '''
def _func(k):
    dict.pop(_CUE_FETCHERS, k)
'''
_FUNC_CLEAR = '''
def _func2():
    dict.clear(_CUE_FETCHERS)
'''
_SECOND_DECL = '''
_CUE_FETCHERS = {}
'''
_POP_OUT_OF_LOOP = '''
def _cue_fold_due():
    for k in list(_CUE_FETCHERS):
        del _CUE_FETCHERS[k]
    for k in gone:
        _CUE_PUBLISHED.pop(k, None)
'''
_NESTED_OK = '''
def _cue_fold_due():
    for k in list(_CUE_FETCHERS):
        try:
            del _CUE_FETCHERS[k]
        finally:
            _CUE_PUBLISHED.pop(k, None)
'''

_, _h_in, _h_out, _h_fold = scan(_fx(_PROBE_H))
check("fixture: a written-out __delitem__ counts as an evictor (probe H, #949 item 1)",
      any(k == "__delitem__()" for k, _, _ in _h_out),
      f"outside={_h_out} — the fold stopped being the sole evictor and the guard said nothing")

_, _, _f_out, _ = scan(_fx(_FUNC))
check("fixture: the functional spelling dict.pop(_CUE_FETCHERS, k) counts as an evictor",
      any(k == "pop()" for k, _, _ in _f_out),
      f"outside={_f_out}")

_, _, _fc_out, _ = scan(_fx(_FUNC_CLEAR))
check("fixture: dict.clear(_CUE_FETCHERS) counts as an evictor",
      any(k == "clear()" for k, _, _ in _fc_out), f"outside={_fc_out}")

_f_dups, _, _dup_out, _ = scan(_fx(_SECOND_DECL))
check("fixture: a SECOND module-scope reset to {} is an evictor, not a birth",
      len(_f_dups) == 2 and any(k == "rebind" for k, _, _ in _dup_out),
      f"decls={_f_dups} outside={_dup_out} — a wipe would have hidden behind the birth allowance")

_, _, _, _split_fold = scan(_fx(_POP_OUT_OF_LOOP))
check("fixture: a _CUE_PUBLISHED pop parked OUTSIDE the expiry loop fails the conjoined leg",
      conjoined(_split_fold) is False,
      "the leg accepted a fold that orphans the snapshot for every key the loop skips "
      "(est-sy342.134 item 2)")

_, _, _, _ok_fold = scan(_fx(_NESTED_OK))
check("fixture control: the well-formed fold passes the conjoined leg",
      conjoined(_ok_fold) is True,
      "the tightened leg rejected the shape the real fold has — the pin is broken, not the fold")

_ALIAS_POP = '''
def _alias_probe(k):
    d = _CUE_FETCHERS
    d.pop(k, None)
'''
_ALIAS_DEL = '''
def _alias_del_probe(k):
    d = _CUE_FETCHERS
    del d[k]
'''
_ALIAS_REBIND = '''
def _alias_rebind_probe():
    d = _CUE_FETCHERS
    d = {}
'''
_, _, _al_out, _ = scan(_fx(_ALIAS_POP))
check("fixture: an evictor through an ALIAS (`d = _CUE_FETCHERS; d.pop(k)`) counts "
      "(est-sy342.153 FU-4 — the spelling the walk used to look past)",
      any(k == "pop() via alias" for k, _, _ in _al_out),
      f"outside={_al_out} — an alias eviction would rot the sole-evictor claim in silence")
_, _, _ald_out, _ = scan(_fx(_ALIAS_DEL))
check("fixture: `del d[k]` through an alias counts as an evictor too",
      any(k == "del via alias" for k, _, _ in _ald_out),
      f"outside={_ald_out}")
_, _, _arb_out, _ = scan(_fx(_ALIAS_REBIND))
check("fixture control: REBINDING an alias (`d = {}`) is a binding change, not an "
      "eviction — the dict survives under its real name",
      not _arb_out, f"outside={_arb_out} — over-counting here would red the fold's own leg")

print(f"{checks} checks, {len(fails)} failures")
sys.exit(1 if fails else 0)
