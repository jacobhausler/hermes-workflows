#!/usr/bin/env node
// Real-app proof driver for the hermes-workflows desktop UI (source-only helper).
//
// Captures the ACTUAL React/SDK renderer — not CHATFRAME, not a file-openable
// RC, not a JSX-to-DOM fake, and NEVER synthesis/index.html as production proof.
// Bench shape (proven by the hermes-workflows-ui-qa skill and the 2026-11-22
// lookbook wave): an owned dev Hermes app instance from the hermes-agent
// checkout, fresh Electron user-data, an isolated bench HERMES_HOME with the
// CANDIDATE plugin staged into its desktop-plugins root, an isolated test runs
// root the gateway serves during the run (config-set, then reverted), trusted
// CDP input, Page.captureScreenshot PNGs, and teardown that kills ONLY the
// process groups this driver spawned plus a survivor scan scoped to this
// bench's own --user-data-dir path.
//
// Interface used by later beads:
//   node tests/proof-harness/capture.mjs [--case CASE] [--only TOKENS] [--out DIR]
// CASE defaults to baseline. --only selects surfaces by short token
// (directive, pane, tray) or full surface name; it never ADDS a surface the
// case doesn't declare (intersection only). DIR defaults to
// tests/proof-harness/captured/run-<ts>.
// Cases and their seeds live in ./cases.json; every seed declares
// kind: engine_seed | historical_snapshot. A known case whose surfaces are
// not yet wired fails exit 3 as an explicitly NEW test — never an invented
// existing command.
//
// Slice A reproducibility law (bd_2026-11-13-iqf): every run writes an
// IMMUTABLE capture set — captures/*.png (0444), contents/*.txt (0444, the
// masked visible-text layer of each captured region), and manifest.json
// (0444, written last) pinning per-file sha256 plus a REPRO section:
// content hashes over the volatile-masked text layer only, so two
// independent live-app runs at one candidate pin the same repro hash even
// though raster bytes legitimately differ (run clock words, relative
// timestamps). The volatile classes are declared (VOLATILE_MASKS below);
// masking is exported so the double-run spec can pin it with samples.
//
// Owned-bench retention law (bd_2026-11-13-4fy, fail-closed after the wave-B
// review): every capture attempt that dies leaves its bench tree (0.5-2 GiB)
// under the proof tree forever — the finally-teardown covers process groups,
// not the dir, and the provision law archives instead of deleting. So every
// STARTUP first reclaims proven-dead sibling bench dirs under its own --out
// root's parent (see planBenchRetention below): owned-marker present; Git
// PROVES nothing tracked inside (a failed git query keeps the tree — a
// git error is never read as "no tracked bytes"); the recursive scan
// completed (an unreadable subtree could hide fresh writes, so a partial
// scan keeps the tree); not written since the run began; terminality proven
// — a SEALED tree carries a manifest.json that parses as the harness's own
// terminal record (schema proof-harness/N + captures list; a corrupt or
// unreadable manifest proves NOTHING and falls to the unsealed law or is
// kept), an unsealed dir needs BOTH a quiet grace window AND dead supervisor
// evidence. Supervisor liveness is checked for EVERY tree, sealed included.
// The recorded pid names a DETACHED PROCESS GROUP (the Supervisor class
// spawns detached; teardown signals -pgid), so an ACTIVE bench is one whose
// recorded leader is alive (kill(pid,0) ok or EPERM) without its exit record,
// OR whose recorded process group answers kill(-pid,0): a reaped leader
// (ESRCH) or even a written logs/<label>.exit proves only the WRAPPER died,
// never the group — descendants can outlive the wrapper exactly through the
// teardown window between wrapper exit and descendant exit, and an
// unreaped zombie means the spawner itself lives. The tree must be
// unreferenced by any committed manifest.json — a reference set that cannot
// be fully read keeps the tree — and be either a *.stale-*/*abandoned-*
// rotation, a run-* scratch dir, or a dead attempt (no terminal manifest).
// The driver's own requested --out is never a sweep subject: one resolved
// path exclusion (wave-H review) leaves it to the ordinary rotation below,
// which archives the prior attempt instead of deleting it.
// One log line per reclaimed tree (path, MiB) on stderr; every kept tree has
// a reason. Net effect: proof disk caps at ~2 concurrent runs, and no
// uncertain tree ever dies to the sweep.
//
// Failure law (fail nonzero, never a green no-op):
//   exit 2 usage / unknown case (lists known cases)
//   exit 3 case known, surface not yet implemented (new test)
//   exit 4 preflight: absent plugin/API tooling, busy ports, missing app repo
//   exit 5 renderer/electron boot or CDP attach timeout
//   exit 6 API attachment not proven (registry and/or live run row absent)
//   exit 7 empty/suspicious captures (missing PNG magic, tiny bytes)
//   exit 8 teardown: survivor under our owned path, or config revert failed
//
// Environment knobs: UI2_PROOF_APP_REPO (hermes-agent checkout),
// UI2_PROOF_HERMES_BIN (hermes CLI), UI2_PROOF_HOME (real Hermes home,
// default ~/.hermes). Bench knobs: --cdp-port, --renderer-port, --keep,
// --no-prebuild (prebuild is the DEFAULT; there is no --prebuild flag, it is an
// unknown argument exit 2), --plan, --paint-budget S (first-paint budget; raise on a
// loaded box — field-proven: load avg 45 during a crew wave starves the
// 60 s default and the run dies exit 5 while healthy).
import { execFileSync, spawn, spawnSync } from 'node:child_process';
import crypto from 'node:crypto';
import fs from 'node:fs';
import http from 'node:http';
import vm from 'node:vm';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { stageCoveragePlugin } from './coverage-fixture.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));

// Strip ambient roots before adding the owned root to bench subprocesses.
// Readers and seeders must agree without changing the default desktop config.
export function buildBenchLaunchEnv(parentEnv, overrides = {}) {
  const env = { ...parentEnv };
  delete env.WF_RUNS_ROOT;
  delete env.HERMES_WORKFLOWS_HOME;
  return Object.assign(env, overrides);
}

/**
 * Proof-route CLI identity verdict (pure; bd_2026-11-13-s20-native-driver).
 * The bench drives `hermes ... gateway ensure --json`, so the admission
 * binds to the REAL `gateway ensure --help` LEAF that the proof drives:
 * the --json switch lives on that leaf, NOT on the group page (s20 review
 * red: the old predicate scored the group help for --json and refused the
 * real CLI before launch). A `--version` banner alone still does not prove
 * the CLI (review_native: version-only acceptance held), and text alone
 * does not prove behavior — cliAdmissionRoundTrip below closes the
 * help-echo-stub hole. Returns 'ok' or a short reason naming the missing
 * surface. Reference outputs at the app pin are banked in
 * tests/proof-harness/fixtures/cli-identity/ (manifest pins launcher hash).
 */
export function cliIdentityVerdict(helpText, gatewayHelpText, ensureHelpText) {
  const h = String(helpText || '');
  const g = String(gatewayHelpText || '');
  const e = String(ensureHelpText || '');
  const reasons = [];
  if (!/usage:/i.test(h)) reasons.push('hermes --help has no usage block');
  if (!/^\s*gateway\s/m.test(h)) reasons.push("hermes --help does not list the 'gateway' command group");
  if (!/usage: hermes gateway/i.test(g)) reasons.push('hermes gateway --help has no usage line');
  if (!/\bensure\b/.test(g)) reasons.push("hermes gateway --help lacks the 'ensure' subcommand");
  if (!/usage:/i.test(e)) reasons.push("hermes gateway ensure --help has no usage line");
  if (!/--json/.test(e)) reasons.push("hermes gateway ensure --help lacks the '--json' switch the proof route drives");
  return reasons.length ? reasons.join(' ; ') : 'ok';
}

/**
 * Private source-home admission (s20 review receipt: enforce private
 * source-home admission before any read or copy). The copy source is
 * canonicalized and must be EXPLICIT, EXISTING, outside the default home
 * (never it, never under it), and carry the driver's named ownership
 * marker contract — the same `.ui2-proof-owned` marker the out dir uses,
 * so ownership is one law, not a second special case. A live profile's
 * home could satisfy the path rules by accident and carries auth tokens
 * that belong to the human, so ownership is asserted by marker, never
 * inferred from a path; every refusal is typed `proof_home_*`. Negative
 * controls exercise equivalent DISPOSABLE paths — a real profile's path
 * is never handed to the copy as a negative control. Returns
 * { root } when admitted, else { reason, detail }.
 */
export const PROOF_OWNERSHIP_MARKER = '.ui2-proof-owned';
export function admitProofSourceHome(env = process.env, fsys = fs, homedir = os.homedir) {
  const raw = env.UI2_PROOF_HOME;
  if (!raw) {
    return { reason: 'proof_home_unset',
      detail: 'the live route copies discovery/state from an explicit private home only (SETUP.md): export UI2_PROOF_HOME=<private proof home>; no implicit ~/.hermes fallback' };
  }
  let native;
  try { native = fsys.realpathSync(path.join(homedir(), '.hermes')); }
  catch { native = path.resolve(homedir(), '.hermes'); }
  const euid = typeof process.getuid === 'function' ? process.getuid() : null;
  // lstat BEFORE any resolve or read: the named path is checked as-is.
  let st;
  try { st = fsys.lstatSync(String(raw)); }
  catch { return { reason: 'proof_home_missing', detail: `UI2_PROOF_HOME ${raw} does not exist (no implicit default-home fallback)` }; }
  if (st.isSymbolicLink()) {
    return { reason: 'proof_home_symlink',
      detail: `UI2_PROOF_HOME ${raw} is a symlink — the admitted proof home is a real directory, never a link a later moment could retarget (a symlinked PATH under a real dir may still resolve into the owned home)` };
  }
  if (!st.isDirectory()) return { reason: 'proof_home_type', detail: `UI2_PROOF_HOME ${raw} is not a directory` };
  const root = fsys.realpathSync(String(raw));
  if (root === native) {
    return { reason: 'proof_home_default',
      detail: `the default home ${root} is refused as a proof copy source before any config/auth/ledger read — point UI2_PROOF_HOME at a private owned proof home` };
  }
  if (root.startsWith(native + path.sep)) {
    return { reason: 'proof_home_nested', detail: `${root} sits under the default home ${native}` };
  }
  if (euid !== null && st.uid !== euid) {
    return { reason: 'proof_home_unowned', detail: `${root} is owned by uid ${st.uid}, not the capturing uid ${euid}` };
  }
  if ((st.mode & 0o777 & ~0o700) !== 0) {
    return { reason: 'proof_home_loose_mode',
      detail: `${root} mode ${(st.mode & 0o777).toString(8)} grants group/other access — a private proof home is 0700` };
  }
  // Unsafe nesting: no ancestor may be group/world-writable without the
  // sticky bit, or owned by a third uid — anyone could retarget my home.
  for (let dir = path.dirname(root); ; ) {
    let as; try { as = fsys.lstatSync(dir); } catch { break; }
    if ((as.mode & 0o022) !== 0 && (as.mode & 0o1000) === 0) {
      return { reason: 'proof_home_unsafe_parent',
        detail: `ancestor ${dir} mode ${(as.mode & 0o777).toString(8)} is group/world-writable without the sticky bit` };
    }
    if (euid !== null && as.uid !== 0 && as.uid !== euid) {
      return { reason: 'proof_home_unsafe_parent', detail: `ancestor ${dir} is owned by uid ${as.uid} — neither root nor the capturing uid` };
    }
    const up = path.dirname(dir);
    if (up === dir) break;
    dir = up;
  }
  // The ownership marker is a contract: regular, owned, 0600, exact bytes.
  const mpath = path.join(root, PROOF_OWNERSHIP_MARKER);
  let ms;
  try { ms = fsys.lstatSync(mpath); }
  catch { return { reason: 'proof_home_unowned',
    detail: `${root} lacks the ${PROOF_OWNERSHIP_MARKER} marker — ownership of a private source home is explicit (SETUP.md), never inferred from a path a live profile could own` }; }
  if (ms.isSymbolicLink() || !ms.isFile()) {
    return { reason: 'proof_home_marker_type', detail: `${mpath} is not a regular file` };
  }
  if (euid !== null && ms.uid !== euid) {
    return { reason: 'proof_home_unowned', detail: `${mpath} is owned by uid ${ms.uid}, not the capturing uid ${euid}` };
  }
  if ((ms.mode & 0o777 & ~0o600) !== 0) {
    return { reason: 'proof_home_marker_loose',
      detail: `${mpath} mode ${(ms.mode & 0o777).toString(8)} — the ownership contract is 0600` };
  }
  if (fsys.readFileSync(mpath, 'utf8') !== 'proof-owned\n') {
    return { reason: 'proof_home_marker_stale', detail: `${mpath} does not hold the contract bytes 'proof-owned\\n'` };
  }
  // The ACTUAL copy candidates fail closed too, before the copy reads them:
  // every one that exists must be a regular, owned, private (0600) file.
  for (const cand of ['spawn-ledger.json', 'auth.json', 'config.yaml']) {
    let fs1; try { fs1 = fsys.lstatSync(path.join(root, cand)); } catch { continue; }
    const w = `${root}/${cand}`;
    if (fs1.isSymbolicLink()) return { reason: 'proof_source_symlink', detail: `${w} is a symlink — the copy source must be the real file` };
    if (!fs1.isFile()) return { reason: 'proof_source_type', detail: `${w} is not a regular file` };
    if (euid !== null && fs1.uid !== euid) {
      return { reason: 'proof_source_unowned', detail: `${w} is owned by uid ${fs1.uid}, not the capturing uid ${euid}` };
    }
    if ((fs1.mode & 0o777 & ~0o600) !== 0) {
      return { reason: 'proof_source_loose_mode',
        detail: `${w} mode ${(fs1.mode & 0o777).toString(8)} grants group/other access to a credential source` };
    }
  }
  return { root };
}

/**
 * Per-page identity join for the live Runs ledger (SETUP.md law, executed by
 * tests/test_proof_harness_runs_ledger_join.mjs). A registered /runs
 * http.result row is evidence ONLY for its own attempt: channel app_ipc,
 * status 200, profile-scoped query matching the bench profile, and bounded
 * response_ids (1..8 strings, <=64 chars — the observer law re-checked on
 * the consumer). One attempt identity re-registering with different ids is
 * stale replay. s20-native-page-windows scoping:
 *   - cross_page_pooling is an id carried by two DIFFERENT windows (its
 *     namesake): the planned-window admission, not the id count, defines
 *     what a page must answer (see buildRunsConsumerPlan);
 *   - a planned window re-answered IDENTICALLY by a later attempt is a
 *     legal re-walk: folded into the one witness of that window and
 *     DISCLOSED in `rewalks` (never pooled, never silently dropped); the
 *     same window answered with different bounded ids is a contradictory
 *     second witness — duplicate_page refuses it;
 *   - a row whose response_ids is EMPTY is a legitimate empty-window
 *     observation (the coverage frames stage exactly this): disclosed in
 *     `empty_rows`, never evidence, never a refusal — with no other rows
 *     the join still reds `no_page_evidence`;
 *   - needles (independently seeded ids with an INTENDED planned window,
 *     derived from controlled fixture state before responses) must appear
 *     on the row of exactly their intended window: `needle_page_mismatch`
 *     refuses a needle witnessed on any other window;
 *   - every planned window needs a non-empty witness
 *     (`missing_planned_page`); every non-empty witness must answer a
 *     planned window (`unplanned_page`).
 * Every banked seeded id must be carried. Refused rows are never evidence.
 * Pure.
 */
export function joinRunsLedgerPages(expectedRunIds, rows, { profile, pages: plan, needles } = {}) {
  const RUNS = '/api/plugins/hermes-workflows/runs';
  const refusals = [];
  const pages = new Map();
  const emptyRows = [];
  if (plan !== undefined && (!Array.isArray(plan) || plan.length === 0
      || plan.some(p => !Number.isInteger(p?.offset) || p.offset < 0 || !Number.isInteger(p?.limit) || p.limit < 1 || p.limit > RUNS_PAGE_SIZE))) {
    // The bound is the CONSUMER's window (RUNS_PAGE_SIZE), not the <=8 id
    // cap: a planned window may answer fewer bounded ids than it spans
    // (s20-native-page-windows: windows come from the controlled CENSUS
    // under buildRunsConsumerPlan — an 8-wide plan could never name them).
    throw new Error(`independent page plan must be non-empty [{offset,limit}, ...] with integers, 1<=limit<=${RUNS_PAGE_SIZE}`);
  }
  const windowOf = (offset, limit) => `${offset}|${limit}`;
  for (const raw of Array.isArray(rows) ? rows : [rows]) {
    let row = raw;
    if (typeof row === 'string') { try { row = JSON.parse(row); } catch { continue; } }
    if (!row || row.event !== 'http.result' || row.route !== RUNS) continue;
    if (!Array.isArray(row.response_ids)) continue;
    const qp = new URLSearchParams(String(row.query ?? '').replace(/^\?/, ''));
    const ident = {
      call_id: row.call_id ?? 'unrecorded',
      attempt: `${row.ensure_generation ?? 0}:${row.mint_ordinal ?? 0}`,
      route: row.route, profile: qp.get('profile'), offset: qp.get('offset'),
      limit: qp.get('limit'), query: row.query ?? '',
      status: row.status, channel: row.channel ?? 'unrecorded',
    };
    const bad = [];
    if (ident.channel !== 'app_ipc') bad.push({ reason: 'channel', ...ident });
    if (row.status !== 200) bad.push({ reason: 'status', ...ident });
    if (profile !== undefined && ident.profile !== profile) bad.push({ reason: 'profile', ...ident });
    if (row.response_ids.length > 8 ||
        row.response_ids.some(x => typeof x !== 'string' || x.length === 0 || x.length > 64))
      bad.push({ reason: 'bounded_ids', count: row.response_ids.length, ...ident });
    for (const b of bad) refusals.push(b);
    if (bad.length) continue;
    if (row.response_ids.length === 0) {
      // An empty window answer (the coverage frames stage exactly this
      // under the short-page/pending knobs): it claims no ids, so it is
      // disclosed as an empty observation — never evidence, never a
      // refusal. A join with nothing else still reds no_page_evidence.
      emptyRows.push({ call_id: ident.call_id, attempt: ident.attempt,
        window: windowOf(ident.offset, ident.limit), query: ident.query });
      continue;
    }
    const key = `${ident.call_id}|${ident.attempt}`;
    if (pages.has(key)) {
      const prev = pages.get(key);
      if (JSON.stringify(prev.response_ids) !== JSON.stringify(row.response_ids)) {
        refusals.push({ reason: 'stale_replay', key, had: prev.response_ids.slice(0, 2), now: row.response_ids.slice(0, 2) });
        pages.delete(key);
      }
      continue;
    }
    pages.set(key, { ...ident, response_ids: [...row.response_ids] });
  }
  // Group attempt witnesses by the WINDOW each answered (s20-native-page-
  // windows scoping): identical re-answers of one window are legal re-walks
  // (folded, disclosed); a different answer of an already-witnessed window
  // is a contradictory second witness — duplicate_page refuses it.
  const byWindow = new Map();
  for (const [key, p] of pages) {
    const wk = windowOf(p.offset, p.limit);
    const g = byWindow.get(wk);
    if (!g) { byWindow.set(wk, { witness: key, first: p, folded: [], contradicted: false }); continue; }
    if (JSON.stringify(g.first.response_ids) === JSON.stringify(p.response_ids)) {
      g.folded.push({ key, call_id: p.call_id });
    } else {
      refusals.push({ reason: 'duplicate_page', key: wk, attempts: [g.witness, key] });
      g.contradicted = true;
    }
  }
  // Pooling is CROSS-window: one id carried by two different windows. Two
  // attempts of the SAME window carrying the same ids (a re-walk) is the
  // lawfully folded shape, not pooling.
  const owner = new Map();
  for (const [key, p] of pages) for (const rid of p.response_ids) {
    const wk = windowOf(p.offset, p.limit);
    const prev = owner.get(rid);
    if (prev && prev.window !== wk) {
      refusals.push({ reason: 'cross_page_pooling', id: rid, attempts: [prev.key, key] });
    } else if (!prev) owner.set(rid, { key, window: wk });
  }
  if (plan !== undefined) {
    // Independent scoped page plan: every planned window must be witnessed
    // by a NON-EMPTY row and no unplanned non-empty window may count. One
    // merged page is NOT a substitute for the planned per-window evidence.
    const planKeys = new Set(plan.map(p => windowOf(p.offset, p.limit)));
    for (const wk of byWindow.keys())
      if (!planKeys.has(wk)) refusals.push({ reason: 'unplanned_page', key: wk });
    for (const p of plan) if (!byWindow.has(windowOf(p.offset, p.limit)))
      refusals.push({ reason: 'missing_planned_page', offset: p.offset, limit: p.limit });
  }
  const needleFacts = [];
  if (needles !== undefined) {
    if (!Array.isArray(needles) || needles.some(n => typeof n?.id !== 'string'
        || !Number.isInteger(n?.window?.offset) || !Number.isInteger(n?.window?.limit)))
      throw new Error('needle bindings must be [{id, window:{offset,limit}}, ...]');
    const idWindows = new Map();
    for (const [key, p] of pages) for (const rid of p.response_ids) {
      const wk = windowOf(p.offset, p.limit);
      const seen = idWindows.get(rid) || [];
      if (!seen.some(s => s.window === wk)) seen.push({ key, window: wk });
      idWindows.set(rid, seen);
    }
    for (const n of needles) {
      const wk = windowOf(n.window.offset, n.window.limit);
      const seenOn = idWindows.get(n.id) || [];
      const offIntended = seenOn.filter(s => s.window !== wk);
      if (offIntended.length)
        refusals.push({ reason: 'needle_page_mismatch', id: n.id,
          intended: { offset: n.window.offset, limit: n.window.limit },
          seen_on: offIntended.map(s => s.window) });
      needleFacts.push({ id: n.id, intended: wk,
        witnessed_on: seenOn.map(s => s.window),
        bound: seenOn.some(s => s.window === wk) && offIntended.length === 0 });
    }
  }
  if (pages.size === 0) refusals.push({ reason: 'no_page_evidence' });
  const missing = (Array.isArray(expectedRunIds) ? expectedRunIds : []).filter(rid => !owner.has(rid));
  if (missing.length) refusals.push({ reason: 'missing_seeded_ids', ids: missing.slice(0, 4) });
  return {
    ok: refusals.length === 0,
    pages: [...pages.values()].sort((a, b) => String(a.call_id).localeCompare(String(b.call_id))),
    rewalks: [...byWindow.entries()].filter(([, g]) => g.folded.length).map(([wk, g]) => ({
      window: wk, witness: g.witness, folded: g.folded })),
    empty_rows: emptyRows,
    needles: needleFacts,
    refusals,
  };
}

/**
 * s20-native-page-windows: the INDEPENDENT Runs page plan. The registered
 * consumer's REAL walk is desktop/plugin.js runsIndexFetcher (pinned by the
 * focused paging test): `/runs?offset=${offset}&limit=${RUNS_PAGE_SIZE}` with
 * offset += servedRows, stopping once the covered total is reached, a short
 * page arrives, or the hard RUNS_MAX_PAGES cap clips. The planned REQUEST
 * windows therefore follow from the controlled CENSUS (the row count the
 * case materialized, known before any response) under exactly that
 * arithmetic — never from the count of sampled witness ids: the observer
 * (first-reply-observer.ts boundedResponseIds) records at most 8 ids per
 * response, so witness-id counts say nothing about windows, and inferring
 * ceil(n_ids/pageSize) windows conflated the two (native-preboot review red
 * 1's survivor: a 2-id expectation planned ONE (0,100) window, so a real
 * >100-row census walked into an unplanned second page, and a merged page
 * carrying every id satisfied the whole join).
 * The seam responder's window law (SEAM_RESPONDER_PY) and the live route
 * serve the real slice [offset, offset+limit) of the fixture census, so the
 * plan, the registered walk (executed by the REAL fetcher slice in the seam
 * world), and the admission join all name the same windows, each derived
 * BEFORE responses and never rebuilt from the ledger. An empty census still
 * plans one window: the join's no_page_evidence / missing refusals do the
 * reds there (and the live route refuses an empty expectation earlier).
 */
export const RUNS_PAGE_SIZE = 100
export const RUNS_MAX_PAGES = 30   // pinned to desktop/plugin.js by the focused test

/**
 * The consumer's own walk law over a census of `censusCount` rows:
 * window i answers [offset_i, offset_i + pageSize); served rows are
 * min(pageSize, census - offset); the walk stops when the served prefix
 * covers the census (the fetcher's `covered` test against the total it
 * received) and is finite at maxPages even if the census (or a lying total)
 * demands more. Returns the planned windows [{offset,limit}, ...]. Pure.
 */
export function buildRunsConsumerPlan(censusCount, { pageSize = RUNS_PAGE_SIZE, maxPages = RUNS_MAX_PAGES } = {}) {
  if (!Number.isInteger(censusCount) || censusCount < 0)
    throw new Error('consumer page plan needs a non-negative integer census count')
  if (!Number.isInteger(pageSize) || pageSize < 1)
    throw new Error('consumer page plan needs a positive integer page size')
  if (!Number.isInteger(maxPages) || maxPages < 1)
    throw new Error('consumer page plan needs a positive integer max page count')
  const windows = []
  let offset = 0
  for (let i = 0; i < maxPages; i++) {
    windows.push({ offset, limit: pageSize })
    const served = Math.min(pageSize, censusCount - offset)
    if (offset + served >= censusCount || served <= 0) break
    offset += served
  }
  return windows
}

/**
 * Where an independently seeded id will be VISIBLE to the bounded observer:
 * the route enumerates the census by run-id/directory name DESC
 * (wfcommon.iter_run_dirs reverse=True — the focused test differentials this
 * JS mirror against the real Python), and the app's observer records only
 * the first 8 ids of each response body (boundedResponseIds). The id's
 * intended window and observer visibility therefore follow from the
 * controlled census order — computed BEFORE any response exists. Pure.
 */
export function deriveRunsNeedleWindows(allSeededIds, {
  pageSize = RUNS_PAGE_SIZE, maxPages = RUNS_MAX_PAGES, idsPerResponse = 8 } = {}) {
  // Code-unit DESC: identical to Python's str ordering for ASCII run ids
  // (localeCompare would fold '-' vs alnum differently); the focused test
  // differentials this against the REAL wfcommon.iter_run_dirs(reverse=True).
  const ordered = (Array.isArray(allSeededIds) ? allSeededIds : []).slice()
    .sort((a, b) => (b < a ? -1 : b > a ? 1 : 0))
  const plan = buildRunsConsumerPlan(ordered.length, { pageSize, maxPages })
  return ordered.map((id, position) => {
    let window = null
    for (const p of plan) if (position >= p.offset && position < p.offset + p.limit) { window = p; break }
    return {
      id, position,
      window: window ? { offset: window.offset, limit: window.limit } : null,
      visible: window !== null && (position - window.offset) < idsPerResponse,
    }
  })
}

/**
 * The production acceptance call: join the ledger lines against the seeded
 * ids UNDER an independent page plan (and, where the case names them, the
 * needle→window bindings). A missing or empty plan throws — a normal
 * acceptance without its plan crashes, it never silently downgrades to the
 * plan-less join that let the reviewer's merged page through.
 */
export function runsLedgerAdmission(seededRunIds, ledgerLines, { profile, pagePlan, needles } = {}) {
  if (!Array.isArray(pagePlan) || pagePlan.length === 0)
    throw new Error('runs acceptance requires an independent page plan (no silent plan-less fallback)')
  return joinRunsLedgerPages(seededRunIds, ledgerLines, { profile, pages: pagePlan, needles })
}

/**
 * Behavioral admission: a real CLI can write and read back its own config
 * state in a disposable HERMES_HOME; a help-echo stub only prints text.
 * Three harmless TOP-LEVEL config ops on a dotted proof probe (set/get/
 * unset — `--profile` would require a created profile and the fresh
 * disposable home has none; top level round-trips verified live at the
 * exact pins, see fixtures/cli-identity/manifest.json). The env is fully
 * replaced (HOME/HERMES_HOME = a fresh dir under the driver's owned
 * outDir): no live config/auth read, no gateway boot, no network. Returns
 * null when admitted, else the refusal reason.
 */
export function cliAdmissionRoundTrip(execFile, hermesBin, admitHome) {
  const env = { PATH: process.env.PATH || '/usr/bin:/bin', HOME: admitHome, HERMES_HOME: admitHome };
  const opts = { encoding: 'utf8', env, stdio: ['ignore', 'pipe', 'pipe'], timeout: 20_000 };
  const probe = 'proof.identity_probe';
  try { execFile(hermesBin, ['config', 'set', '--force', probe, 'admitted'], opts); }
  catch (err) {
    return `config set refused by ${hermesBin} (exit ${err && err.status !== undefined ? err.status : '?'}): a CLI that cannot write its own config state in a disposable home is not the real CLI — a help-echo stub fails exactly here`;
  }
  let got = null;
  try { got = execFile(hermesBin, ['config', 'get', probe, '--json'], opts); }
  catch { return 'config get did not echo the probe value this CLI just wrote'; }
  if (String(got).trim().replace(/^"|"$/g, '') !== 'admitted') {
    return `config get did not echo the probe back (got ${JSON.stringify(String(got).trim().slice(0, 60))})`;
  }
  try { execFile(hermesBin, ['config', 'unset', probe], opts); }
  catch { return 'config unset refused: the probe value was left behind'; }
  try { execFile(hermesBin, ['config', 'get', probe, '--json'], opts); return 'config get still returns the probe value after unset'; }
  catch { /* gone — the round-trip closed */ }
  return null;
}

const REPO = path.resolve(HERE, '..', '..');
const MANIFEST = path.join(HERE, 'cases.json');

const USAGE = `usage: node tests/proof-harness/capture.mjs [--case CASE] [--only TOKENS] [--out DIR]
       [--app-repo PATH] [--plugin PATH] [--cdp-port N] [--renderer-port N]
       [--hermes-bin PATH] [--plan] [--keep] [--no-prebuild] [--paint-budget S]
       node tests/proof-harness/capture.mjs --offline-boundary --out DIR
                        (boundary witness from app sources only: no Electron,
                         no fork, no CDP/UDS, no network; --only not allowed)
       node tests/proof-harness/capture.mjs --offline-seam --out DIR
                        (registered-handler seam witness: the app's REAL hermes:api
                         registration and prewarm gate executed in one script
                         against a stdlib AF_UNIX responder; no Electron, no
                         network; --expect-app-* required like every mode)
       [--expect-app-commit OID] [--expect-app-tree OID]
                        (the identity the app checkout MUST match, checked
                         before any capture effect; default: the app commit and
                         root tree this witness slices — see APP_PIN)
default case: baseline; --only tokens: directive,pane,tray,gate,toast (or full
surface names; without an explicit --case, tokens that select nothing from the
default case resolve the case when exactly one implemented case declares them);
prebuild is the DEFAULT (there is no --prebuild flag; --no-prebuild skips it);
default out: tests/proof-harness/captured/run-<ts>
cases: see tests/proof-harness/cases.json (setup: tests/proof-harness/SETUP.md)`;

// short token -> surface id (slice A: directive + pane; tray pre-wired on
// this branch, slices B extend the surfaces themselves, not this map law).
const ONLY_TOKENS = {
  directive: 'directive_card', pane: 'pane_workflows', tray: 'tray_row',
  directive_card: 'directive_card', pane_workflows: 'pane_workflows', tray_row: 'tray_row',
  panel: 'nodepanel', nodepanel: 'nodepanel', timeline: 'timeline',
};

function parseOnly(raw) {
  const parts = String(raw).split(',').map(s => s.trim()).filter(Boolean);
  if (!parts.length) die(EX.usage, `--only needs at least one token (${Object.keys(ONLY_TOKENS).join(',')})\n${USAGE}`);
  const out = [];
  for (const p of parts) {
    const id = ONLY_TOKENS[p.toLowerCase()];
    if (!id) die(EX.usage, `unknown --only token ${JSON.stringify(p)}; known: ${Object.keys(ONLY_TOKENS).join(', ')}\n${USAGE}`);
    if (!out.includes(id)) out.push(id);
  }
  return out;
}

function parseArgs(argv) {
  const a = { caseName: 'baseline', cdpPort: 9394, rendererPort: 5194, prebuild: true, plan: false, keep: false,
              paintBudgetMs: 60_000 };
  for (let i = 0; i < argv.length; i++) {
    const take = () => {
      const v = argv[++i];
      if (v === undefined) die(EX.usage, `flag needs a value: ${argv[i - 1]}\n${USAGE}`);
      return v;
    };
    switch (argv[i]) {
      case '--case': a.caseName = take(); break;
      case '--only': a.only = parseOnly(take()); break;
      case '--out': a.outDir = path.resolve(take()); break;
      case '--app-repo': a.appRepo = path.resolve(take()); break;
      case '--plugin': a.plugin = path.resolve(take()); break;
      case '--cdp-port': a.cdpPort = Number(take()); break;
      case '--renderer-port': a.rendererPort = Number(take()); break;
      case '--paint-budget': a.paintBudgetMs = Number(take()) * 1000; break;
      case '--hermes-bin': a.hermesBin = take(); break;
      case '--plan': a.plan = true; break;
      case '--keep': a.keep = true; break;
      case '--no-prebuild': a.prebuild = false; break;
      case '--offline-boundary': a.offlineBoundary = true; break;
      case '--offline-seam': a.offlineSeam = true; break;
      case '--expect-app-commit': a.expectAppCommit = oidArg(take(), '--expect-app-commit'); break;
      case '--expect-app-tree': a.expectAppTree = oidArg(take(), '--expect-app-tree'); break;
      case '--help': case '-h': console.log(USAGE); process.exit(0); break;
      default: die(EX.usage, `unknown argument: ${argv[i]}\n${USAGE}`);
    }
  }
  return a;
}

const sha256 = file => crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex');
const sleep = ms => new Promise(r => setTimeout(r, ms));

// Volatile-text classes for the REPRO layer (slice A law): these are the
// only regions of captured text allowed to differ between two runs at one
// candidate pin. Anything else that changes is a REAL content change and
// must break the repro hash. Exported so the double-run spec pins the mask
// itself with samples (positive and negative).
// Volatile-text classes for the REPRO layer (slice A law): these are the
// only regions of captured text allowed to differ between two runs at one
// candidate pin. Anything else that changes is a REAL content change and
// must break the repro hash. Exported so the double-run spec pins the mask
// itself with samples (positive and negative).
export const VOLATILE_MASKS = [
  [/\b\d{8}-\d{6}-[A-Za-z0-9._-]+\b/g, '<RUN-ID>'],
  [/\brun\s+(?:\d+\s*(?:s|sec|secs?|m|min|mins?|h|hr|hrs?|d|day|days)?)(?:\s+\d+\s*(?:s|sec|secs?|m|min|mins?|h|hr|hrs?|d|day|days))?/gi, '<RUN-CLOCK>'],
  // Field-proven (slice B set-1, bd_2026-11-13-xow): the gate cell wears its
  // own held-elapsed chip ('held 1m 42s', review-2's 'held 26h 33m'), which
  // ticks between two independent captures minutes apart — pure clock, not
  // content. A unit suffix is REQUIRED so the bare status word 'held' and
  // 'held · 1/3 terminal' never mask.
  [/\bheld\s+\d+\s*(?:s|sec|secs?|m|min|mins?|h|hr|hrs?|d|day|days)(?:\s+\d+\s*(?:s|sec|secs?|m|min|mins?|h|hr|hrs?|d|day|days))?/gi, '<HELD-CLOCK>'],
  [/\b(?:now|just now|\d+\s*(?:s|sec|secs?|m|min|mins?|h|hr|hrs?|hour|hours?|d|day|days?)\s*ago)\b/gi, '<REL-TIME>'],
  [/\b\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2}[^,\s]*)?\b/g, '<DATE>'],
  // field-proven (first paired run, detail column): owner/session tokens are
  // '@local-<hex>' — the hex is per-run — and the timeline renders elapsed
  // chips as '<1s>'/'<46s>' which tick between runs.
  [/\b[0-9a-f]{40,}\b/g, '<HEX-ID>'],
  [/<\d+\s*(?:s|sec|secs?|m|min|mins?|h|hr|hrs?|d|day|days)>/gi, '<ELAPSED>'],
  // field-proven (pair run try A/B): the transcript renders wall-clock
  // message times as '10:53 PM' — they shift between two captures minutes
  // apart and are pure clock, not content.
  [/\b\d{1,2}:\d{2}(?::\d{2})?\s*[AP]\.?M\.?\b/gi, '<CLOCK>'],
];
// The empty-state intro card rotates its headline/body per mount from the
// app's own intro-copy.jsonl — a rotation pool, so a regex cannot name it.
// The driver loads the pool from the app checkout at capture time and hands
// it to maskVolatile as exact-line literals; the committed masked content
// then carries <INTRO-COPY> and the mask stays idempotent under CI (where
// the pool file need not exist).
export function maskVolatile(text, literals = []) {
  let t = String(text);
  for (const [re, rep] of VOLATILE_MASKS) t = t.replace(re, rep);
  if (literals.length) {
    const pool = new Set(literals);
    t = t.split('\n').map(line => pool.has(line.trim()) ? '<INTRO-COPY>' : line).join('\n');
  }
  return t;
}
let CAPTURE_LITERALS = [];

// Deterministic JSON: sorted keys everywhere, so a manifest section hashed
// for repro is byte-stable regardless of object insertion order.
export function canonicalJson(v) {
  if (Array.isArray(v)) return '[' + v.map(canonicalJson).join(',') + ']';
  if (v && typeof v === 'object')
    return '{' + Object.keys(v).sort().map(k => JSON.stringify(k) + ':' + canonicalJson(v[k])).join(',') + '}';
  return JSON.stringify(v);
}

// Visible text of everything inside a content-column region (same region
// predicate the locators use): DOM-ordered text nodes whose painted rect
// lives in the column. This is the captured CONTENT of a viewport shot,
// minus the sidebar (session order/relative times) and the tray strip.
function columnTextJS(region) {
  return `(() => {
    const R = ${JSON.stringify(region)};
    const out = [];
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    let n;
    while ((n = walker.nextNode())) {
      const t = (n.textContent || '').trim();
      if (!t) continue;
      const el = n.parentElement;
      if (!el) continue;
      const r = el.getBoundingClientRect();
      if (!(r.width > 0 && r.height > 0)) continue;
      if (r.x + r.width < R.xMin || r.y < R.yMin) continue;
      if (r.y + r.height > innerHeight - R.bottomMargin) continue;
      out.push(t);
    }
    return out.join('\\n');
  })()`;
}

// Immutable write: content, then 0444 — a capture file is never rewritten
// in place (stale DIRS are archived whole; files inside are write-once).
function writeImmutable(file, data) {
  fs.writeFileSync(file, data);
  fs.chmodSync(file, 0o444);
}

// One home-redaction for every evidence writer (objects or pre-stringified
// text): the bench lives under $HOME, and the witness must not leak it.
export function redactHome(obj) {
  const txt = typeof obj === 'string' ? obj : JSON.stringify(obj, null, 2)
  return txt.split(os.homedir()).join('~')
}

// -- offline boundary witness (bd_2026-11-13-l62) ----------------------------
// The boundary facts the native-first proof node needs — the app's FIRST
// TERMINAL /api/status response against a COLD bench, the LATER recovery
// recorded separately, and a registered `/runs` call whose response was
// independently witnessed — must be collectable WITHOUT Electron, a gateway
// or the network, so the proof node's boot stays supervised, not
// exploratory. This mode splices the REAL pinned app functions out of the
// app checkout (client.ts scope helpers + `hermesApi`, the preload's
// `hermes:api` bridge line, the api-expected-404 unwrap, the local-gateway
// stale-error predicate + redial pair) and the REAL plugin.js fetcher into
// one vm sandbox. Doubles are exactly three and they are named:
//   * the ipcMain plumbing (the invoke host below),
//   * the gateway transport (a loopback unix-socket responder in-process),
//   * the main.ts handler-branch SHAPE — the pinned lines in
//     `handleHermesApiRequest` (ensure OUTSIDE the redial wrapper, then
//     `redialLocalGateway({ensure, forget, use})` behind a `gatewayEndpoint`,
//     and the 404→sentinel conversion) — replayed against the doubles.
// The double sends `request.path` VERBATIM as the HTTP path (the real
// handler may rewrite it via `apiRoute.requestPath`). The real
// `ipcMain.handle('hermes:api', ...)` REGISTRATION and the main.ts module
// graph do not run offline; that residue is banked as a named gap in the
// evidence, never papered over with a fake receipt. `--offline-boundary`
// spawns no Electron, talks to no real gateway, and touches no live profile.

// App-side slices, each anchored (fn name / unique line / whole file). A
// missing anchor is a GAP (exit 4) — the witness refuses to run against a
// partial contract rather than invent one.
const OFFLINE_SLICES = [
  { id: 'unwrap', file: 'electron/api-expected-404.ts', whole: true },
  { id: 'staleSet', file: 'electron/local-gateway.ts', line: 'const STALE_CONTROL_ERRORS' },
  { id: 'isStale', file: 'electron/local-gateway.ts', fn: 'isStaleLocalGatewayError' },
  { id: 'redial', file: 'electron/local-gateway.ts', fn: 'redialLocalGateway' },
  { id: 'profileScoped', file: 'src/api/client.ts', fn: 'profileScoped' },
  { id: 'connectionScoped', file: 'src/api/client.ts', fn: 'connectionScoped' },
  { id: 'hermesApi', file: 'src/api/client.ts', fn: 'hermesApi' },
  { id: 'getStatus', file: 'src/api/config.ts', fn: 'getStatus' },
  { id: 'pathSuffix', file: 'src/api/plugins.ts', fn: 'pluginPathSuffix' },
  { id: 'pluginRest', file: 'src/api/plugins.ts', fn: 'pluginRest' },
  { id: 'preloadApi', file: 'electron/preload.ts', line: "ipcRenderer.invoke('hermes:api'" },
  { id: 'ctxRestSig', file: 'src/contrib/plugin.ts', line: 'rest: <T>(path: string, opts?: PluginRestOptions) => Promise<T>' },
]
const OFFLINE_PRODUCT_SLICES = [
  { id: 'pluginId', line: /^const ID = 'hermes-workflows'/ },
  { id: 'queryKey', line: /^const Q = / },
  { id: 'terminalSet', line: /^const TERMINAL = / },
  { id: 'ctxRestDefault', line: /^let ctxRest = / },
  { id: 'apiWrapper', fn: 'api' },
  { id: 'pageSize', line: /^const RUNS_PAGE_SIZE/ },
  { id: 'maxPages', line: /^const RUNS_MAX_PAGES/ },
  { id: 'runsFetcher', fn: 'runsIndexFetcher' },
  { id: 'listQuery', fn: 'listQuery' },
  { id: 'registerRest', line: /^\s*ctxRest = \(path, opts\) => ctx\.rest\(path, opts\)/ },
]

// Brace-balanced block grab from the anchor line (single-line when the
// anchor line itself opens no brace). Anchors are the whole contract — the
// witness executes exactly what it found, hashed and all.
function grabBlock(text, re) {
  const lines = String(text).split(/\r?\n/)
  const i = lines.findIndex(l => re.test(l))
  if (i < 0) return null
  if (!lines[i].includes('{')) {
    // Multi-line signature ONLY for `function` declaration anchors: the
    // params list (which may carry type objects on its own lines) runs
    // until the line that OPENS the body — the first line ending in '{'.
    // Any other brace-less anchor keeps the base single-line rule, so
    // statement slices (const/let/arrow assignments) never swallow
    // neighbouring statements the way a bare '=>' test would.
    if (!/^\s*(?:export\s+)?(?:async\s+)?function\b/.test(lines[i])) return lines[i]
    let k = i
    while (k + 1 < lines.length && !lines[k].trimEnd().endsWith('{')) {
      k++
      if (k > i && /^\s*(?:export\s+)?(?:const|let|class|function)\b/.test(lines[k])) return lines[i]
      if (k - i > 12) return lines[i]
    }
    if (k >= lines.length || k === i) return lines[i]
    let d = 0
    for (let j = k; j < lines.length; j++) {
      for (const ch of lines[j]) { if (ch === '{') d++; else if (ch === '}') d-- }
      if (d <= 0 && j > k) return lines.slice(i, j + 1).join('\n')
    }
    return null
  }
  let depth = 0, opened = false
  for (let j = i; j < lines.length; j++) {
    for (const ch of lines[j]) {
      if (ch === '{') { depth++; opened = true } else if (ch === '}') depth--
    }
    if (opened && depth <= 0) return lines.slice(i, j + 1).join('\n')
  }
  return null
}
function grabFn(text, name) {
  return grabBlock(text, new RegExp(`^(?:export\\s+)?(?:async\\s+)?function ${name}\\b`))
}
function grabLine(text, needle) {
  const hits = String(text).split(/\r?\n/).filter(l => l.includes(needle))
  return hits.length === 1 ? hits[0].trim() : null
}
// Raw line-range slice for declarations that aren't brace-balanced on their
// own (Set/Array literals closing on a dedicated line): first line matching
// startRe through the first later line matching endRe, inclusive.
function grabBetween(text, startRe, endRe) {
  const lines = String(text).split(/\r?\n/)
  const i = lines.findIndex(l => startRe.test(l))
  if (i < 0) return null
  const j = lines.findIndex((l, k) => k > i && endRe.test(l))
  return j < 0 ? null : lines.slice(i, j + 1).join('\n')
}

// One scope-id derivation for every mode (live bench, coverage, offline
// witness): a profile is a function of the --out dir (A16 byte-exact
// reproducibility), and the offline witness must carry the SAME id the live
// bench would have.
export function benchProfileName(outDir) {
  return 'ui2bench-' + crypto.createHash('sha1').update(outDir).digest('hex').slice(0, 8)
}

// Parse the boundary fact out of the app's OWN log (the same
// `[hermes:api GET /api/status] <detail>` records formatApiRequestFailure
// writes through rememberLog, stamped per desktop-log-line.ts). The witness
// surfaces in the app's main-process log because that is where the real
// first-request failure lands — no CDP or direct fetch involved. `line` is
// the header line's index in the log text — the stable position the merged
// boundary event stream (failure + reply lines) orders by.
export function parseFirstApiFailureLines(logText) {
  const out = []
  let cur = null
  const lines = String(logText).split(/\r?\n/)
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i]
    const m = line.match(/^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d{3}) \[hermes\] \[hermes:api ([A-Z]+) ([^\]]+)\] ([\s\S]*)$/)
    if (m) { cur = { line: i, at: m[1], method: m[2], path: m[3], detail: m[4] }; out.push(cur); continue }
    if (/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d{3} \[hermes\] /.test(line)) { cur = null; continue }
    if (cur) cur.detail += '\n' + line
  }
  return out
}

// The registered handler's own terminal-reply record (added by the app
// candidate's UI2 proof seam): `[hermes:api-reply GET /api/status]
// outcome=resolved|not_found`, stamped by rememberLog like every other
// desktop-log line. One per (method, route) — the FIRST terminal outcome
// for that route — and only under UI2_PROOF_HOME. This is what turns the
// boundary witness from a discovery proxy into an observed reply. `line` is
// the header line's index — see parseFirstApiFailureLines (one merged
// stream, one order).
export function parseFirstApiReplyLines(logText) {
  const out = []
  const lines = String(logText).split(/\r?\n/)
  for (let i = 0; i < lines.length; i++) {
    const m = lines[i].match(/^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d{3}) \[hermes\] \[hermes:api-reply ([A-Z]+) ([^\]]+)\] outcome=(resolved|not_found)$/)
    if (m) out.push({ line: i, at: m[1], method: m[2], path: m[3], outcome: m[4] })
  }
  return out
}

async function buildOfflineScript(s) {
  const { stripTypeScriptTypes } = await import('node:module')
  return stripTypeScriptTypes([
    s.unwrap, s.staleSet, s.isStale, s.redial,
    s.profileScoped, s.connectionScoped, s.hermesApi, s.getStatus,
    s.pathSuffix, s.pluginRest,
    `window.hermesDesktop = { ${s.preloadApi} }`,
    `const pluginId = 'hermes-workflows'`,
    // Double (3): the app-side plugin ctx. The real registration hands the
    // product a ctx whose .rest routes through the REAL sliced pluginRest
    // (src/api/plugins.ts) into hermes:api — s.ctxRestSig is banked as the
    // signature evidence for that seam; this is its one-line replay.
    `const ctx = { rest: (path, opts) => pluginRest(pluginId, path, opts) }`,
    s.pluginId, s.queryKey, s.terminalSet, s.ctxRestDefault,
    s.apiWrapper, s.pageSize, s.maxPages, s.runsFetcher, s.listQuery,
    s.registerRest,
    `
const savedBridge = window.hermesDesktop
function removeBridge() { window.hermesDesktop = {} }
function restoreBridge() { window.hermesDesktop = savedBridge }
// Double (1): the ipcMain plumbing, replaying the pinned handler branch of
// main.ts handleHermesApiRequest: ensure OUTSIDE the redial wrapper (the
// cold-throw is the FIRST terminal response of the app's own request), then
// redialLocalGateway({ensure, forget, use}) only behind gatewayEndpoint —
// the REAL redial and REAL stale predicate decide control flow.
// Double (2): the gateway transport (the injected 'gateway' double). 'claim'
// mirrors main.ts's coalesced backendDialClaims/ensure pair: redial's first
// deps.ensure() reuses the in-flight claim instead of double-dialling.
async function invokeHermesApi(channel, request) {
  if (channel !== 'hermes:api') throw new Error('offline witness: unexpected IPC channel ' + String(channel))
  const call = {
    seq: log.calls.length + 1,
    method: String(request.method ?? 'GET').toUpperCase(),
    path: request.path,
    connectionId: request.connectionId ?? null,
    profile: request.profile ?? null,
  }
  log.calls.push(call)
  let claim = gateway.ensure({ method: call.method, path: call.path })
  let gets = 0
  const ensure = async () => {
    gets++
    // Main.ts's backendDialClaims coalesces the OUTER first ensure and
    // redial's FIRST ensure into ONE dial (get 1 and 2 share the promise);
    // only a post-forget re-ensure dials fresh (get 3+).
    if (gets <= 2 && claim) { const pending = claim; if (gets === 2) claim = null; return await pending }
    return gateway.ensure({ method: call.method, path: call.path })
  }
  const first = await ensure()
  const send = current => gateway.send(current, request)
  try {
    return first && first.gatewayEndpoint
      ? await redialLocalGateway({ ensure, forget: () => gateway.forget(), use: send })
      : await send(first)
  } catch (error) {
    // Pinned 404→sentinel conversion of handleHermesApiRequest; the REAL
    // unwrapExpectedNotFound (preload seam) rethrows it as '404: <body>'.
    if (error && error.notFound) return { [HERMES_API_EXPECTED_404]: error.message }
    throw error
  }
}
ipcRenderer.invoke = invokeHermesApi
;({ getStatus, pluginRest, listQuery, removeBridge, restoreBridge, RealmError: Error })
`,
  ].join('\n').replace(/^export /gm, ''), { mode: 'strip' })
}

// Double (2): gateway transport + scripted owner lifecycle. Each ensure()
// consumes one plan step, so the ORDER of driver ensure vs first response is
// the experiment itself, not an accident of sequencing.
function makeGatewayDouble(plan, responder) {
  const gw = { ensures: [], forgets: 0, sends: [], realmError: Error }
  gw.ensure = async (route) => {
    const step = plan.shift()
    if (!step) throw new gw.realmError('offline witness: unexpected extra ensure (plan exhausted)')
    gw.ensures.push({ attempt: gw.ensures.length + 1, outcome: step.outcome, request: route })
    if (step.outcome === 'throw') throw new gw.realmError(step.message)
    return {
      mode: 'local', baseUrl: 'http://127.0.0.1', epoch: step.epoch,
      gatewayEndpoint: { api_origin: responder.origin },
      _fail: step.fail_sends ?? 0,
    }
  }
  gw.forget = async () => { gw.forgets++ }
  gw.send = async (endpoint, request) => {
    gw.sends.push({ method: String(request.method ?? 'GET').toUpperCase(), path: request.path, epoch: endpoint.epoch })
    if (endpoint._fail > 0) {
      endpoint._fail--
      // THE real member of the real STALE_CONTROL_ERRORS set — the REAL
      // isStaleLocalGatewayError (sliced in) is what decides the redial.
      throw new gw.realmError('Invalid gateway ticket response')
    }
    return responder.request(request)
  }
  return gw
}

// The independent witness: an in-process responder on a loopback unix
// socket. It mints the run id AT RESPONSE TIME (nothing else could have
// known it), logs every request it served, and answers unknown routes with
// 404 — the absent-route control rides real status codes, not a mock.
async function startResponder() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'ui2-offline-'))
  const sock = path.join(dir, 'gw.sock')
  const served = []
  let lastRunId = null
  const server = http.createServer((req, res) => {
    const chunks = []
    req.on('data', c => chunks.push(c))
    req.on('end', () => {
      const url = req.url || ''
      served.push({ method: String(req.method ?? 'GET').toUpperCase(), url, host: req.headers.host ?? null, at: new Date().toISOString() })
      let status = 200, body
      if (url === '/api/status') body = { status: 'ok', mode: 'bench-offline', served: served.length }
      else if (url.startsWith('/api/plugins/hermes-workflows/runs')) {
        lastRunId = 'offline-witness-' + crypto.randomBytes(4).toString('hex')
        body = { runs: [{ id: lastRunId, name: 'offline witness row', status: 'done' }], total: 1, counts: {} }
      } else { status = 404; body = { detail: 'bench route absent' } }
      const text = JSON.stringify(body)
      res.writeHead(status, { 'content-type': 'application/json', 'content-length': Buffer.byteLength(text) })
      res.end(text)
    })
  })
  await new Promise((resolve, reject) => { server.once('error', reject); server.listen(sock, resolve) })
  return {
    origin: 'unix://' + sock, served,
    takeRunId: () => lastRunId,
    request: (request) => new Promise((resolve, reject) => {
      const rq = http.request({ socketPath: sock, method: String(request.method ?? 'GET').toUpperCase(), path: request.path, headers: { host: 'gw.local' } }, rs => {
        const parts = []
        rs.on('data', c => parts.push(c))
        rs.on('end', () => {
          const raw = Buffer.concat(parts).toString('utf8')
          if (rs.statusCode === 404) { const e = new Error('404: ' + raw); e.notFound = true; reject(e); return }
          try { resolve(JSON.parse(raw)) } catch (e) { reject(new Error('offline witness: unparseable responder body: ' + raw)) }
        })
      })
      rq.on('error', reject)
      if (request.body !== undefined) { rq.setHeader('content-type', 'application/json'); rq.write(JSON.stringify(request.body)) }
      rq.end()
    }),
    close: async () => { await new Promise(r => server.close(r)); try { fs.rmSync(dir, { recursive: true, force: true }) } catch { /* tmp best-effort */ } },
  }
}

// App-pin admission (bd_2026-11-13-s20-native-driver, Wave M review_native).
// This witness slices the app's OWN shipped sources, so the checkout it reads
// is part of the identity of the claim. The base recorded the app HEAD and
// never gated on it: an off-pin checkout with the anchor strings intact exited
// 0 — the same tree under a rewritten commit, a different tree, and even a
// directory with no git metadata were all admitted. The expected commit and
// tree are therefore explicit proof inputs, never inferred from the checkout,
// and both must match BEFORE any capture effect (before the ownership marker,
// before a slice is read, before one record exists). Identical bytes under a
// commit the pin does not name are still a refusal: the pin names the commit.
// s20 startup_path (bd_2026-11-13-s20-native-driver): the admitted app
// continues the reviewed consumer d15c2ae0 with the proof-prewarm gate —
// apps/desktop/electron/proof-prewarm-gate.ts plus the gated createWindow
// kickoff — so the app-owned prewarm cannot erase the cold first-reply
// boundary on the proof route. --expect-app-commit/--expect-app-tree
// remain explicit proof inputs; off-pin stays a typed refusal, never a skip.
const APP_PIN = {
  commit: '3ed6e4e8f9371ce3f1c093f60c3b6ec2856e3471',  // the apps/desktop sources sliced below
  tree: 'dea18ce37c20074d1bed8dcabd4d5e1d74046efe',    // that commit's root tree
};
const GIT_OID = /^[0-9a-f]{40}$/;
function oidArg(v, flag) {
  if (!GIT_OID.test(v)) die(EX.usage, `${flag} needs a full 40-hex git object id, got ${JSON.stringify(v)}`);
  return v;
}

// Observed app identity, or a typed refusal (`reason=app_*`) naming the mode.
// Tracked drift is refused because the anchors are read from the working copy;
// untracked files cannot shadow a sliced path, so they are recorded, not fatal.
function admitAppPin(appRepo, expected, modeLabel) {
  const git = (...args) => execFileSync('git', ['-C', appRepo, ...args], { encoding: 'utf8' }).trim();
  const firstLine = e => String(e.stderr || e.message).split('\n')[0];
  let head, tree, porcelain;
  try {
    head = git('rev-parse', 'HEAD');
    tree = git('rev-parse', 'HEAD^{tree}');
    porcelain = git('status', '--porcelain').split('\n').filter(Boolean);
  } catch (e) {
    die(EX.preflight, `${modeLabel} app identity unavailable (reason=app_identity_unavailable): ` +
      `git cannot read HEAD/tree/status in ${appRepo} (${firstLine(e)}) — the proof input must be a ` +
      `checkout of the pinned app commit ${expected.commit} (tree ${expected.tree}); an unreadable ` +
      `identity is never admitted as a fabricated one`);
  }
  let trackedDrift = 0, untracked = 0;
  for (const l of porcelain) (l.slice(0, 2).includes('??') ? untracked++ : trackedDrift++);
  if (tree !== expected.tree) {
    die(EX.preflight, `${modeLabel} app tree mismatch (reason=app_tree_mismatch): ${appRepo} reads as ` +
      `tree ${tree} under HEAD ${head}, the proof input pins tree ${expected.tree}` +
      `${head === expected.commit ? ' (HEAD matches, contents do not)' : ''} — the sliced app sources ` +
      `are not the pinned bytes, so no witness taken here can be attributed to the candidate`);
  }
  if (head !== expected.commit) {
    die(EX.preflight, `${modeLabel} app HEAD mismatch (reason=app_head_mismatch): ${appRepo} HEAD ${head} ` +
      `is not the pinned ${expected.commit} even though the root tree matches — the same bytes under a ` +
      `commit the pin does not name; refused before any capture effect`);
  }
  if (trackedDrift) {
    die(EX.preflight, `${modeLabel} app worktree dirty (reason=app_worktree_dirty): ${trackedDrift} tracked ` +
      `file(s) differ from ${head} in ${appRepo} (${untracked} untracked) — the anchors would be read from ` +
      `bytes outside the pinned tree ${expected.tree}`);
  }
  return { commit: head, tree, tracked_drift: trackedDrift, untracked, dirty_entries: porcelain.length };
}

const OFFLINE_GAPS = [{
  id: 'G1',
  gap: 'ipcMain.handle("hermes:api") REGISTRATION and the main.ts module graph run offline as a replayed pinned branch shape (ensure/redial/404-sentinel lines of handleHermesApiRequest) against named doubles; only the registration itself and fetchJsonForBackend internals are doubled, not reimplemented logic.',
}]

async function runOfflineBoundary(A, identity, outDir) {
  const readApp = rel => fs.readFileSync(path.join(A.appRepo, 'apps', 'desktop', rel), 'utf8')
  const s = {}
  const gaps = []
  for (const spec of OFFLINE_SLICES) {
    const text = readApp(spec.file)
    const got = spec.whole ? text
      : spec.line ? grabLine(text, spec.line)
      : grabFn(text, spec.fn)
    if (!got) gaps.push({ gap: 'missing_slice', file: spec.file, anchor: spec.whole ? '<whole>' : String(spec.line ?? spec.fn) })
    else s[spec.id] = got
  }
  const product = fs.readFileSync(A.pluginPath, 'utf8')
  for (const spec of OFFLINE_PRODUCT_SLICES) {
    const got = spec.line ? grabBlock(product, spec.line) : grabFn(product, spec.fn)
    if (!got) gaps.push({ gap: 'missing_slice', file: A.pluginPath, anchor: String(spec.line ?? spec.fn) })
    else s[spec.id] = got
  }
  if (gaps.length) {
    identity.offline = { missing_gaps: gaps }
    return { ok: false, missing: gaps, gaps: [], predicates: [], records: [], slices: [] }
  }
  const scopeProfile = benchProfileName(outDir)
  const slices = [...OFFLINE_SLICES.map(x => ({ file: path.join(A.appRepo, 'apps', 'desktop', x.file), id: x.id })),
                  ...OFFLINE_PRODUCT_SLICES.map(x => ({ file: A.pluginPath, id: x.id }))]
    .map(x => ({ ...x, sha256: crypto.createHash('sha256').update(s[x.id]).digest('hex') }))
  const script = await buildOfflineScript(s)
  const records = []
  const predicates = []
  const predicate = (id, pass, detail) => { predicates.push({ id, pass, detail: detail ?? null }) }
  const responder = await startResponder()
  try {
    const newCtx = plan => {
      const log = { calls: [], directFetch: 0 }
      const gateway = makeGatewayDouble(plan, responder)
      const context = {
        window: {}, log, gateway,
        ipcRenderer: { invoke: async () => { throw new Error('offline witness: bridge invoked before wiring') } },
        $apiRequestScope: { get: () => ({ connectionId: 'local', profile: scopeProfile }) },
        fetch: () => { log.directFetch++; throw new Error('offline witness: direct fetch substitute outside the app transport') },
      }
      const api = vm.runInNewContext(script, context)
      // Cross-realm law: the sliced isStaleLocalGatewayError runs an
      // `instanceof Error` check IN THE VM REALM — every error the doubles
      // throw must be born there or the real predicate would misclassify it.
      gateway.realmError = api.RealmError
      return { ...api, context, log, gateway, plan }
    }
    const coldPlan = [
      { outcome: 'throw', message: `Gateway ticket unavailable: no running gateway for profile ${scopeProfile}` },
      { outcome: 'endpoint', epoch: 2 },                                  // E2 recovery: one coalesced dial
      { outcome: 'endpoint', epoch: 3 },                                  // E3 registered /runs
      { outcome: 'endpoint', epoch: 4, fail_sends: 1 },                   // E4: first use dies stale...
      { outcome: 'endpoint', epoch: 5 },                                  // E4: post-forget re-ensure retries
      { outcome: 'endpoint', epoch: 6 },                                  // E5b: real 404 route
    ]
    const v = newCtx(coldPlan)
    const settle = async (fn) => {
      try { return { outcome: 'resolved', value: await fn() } }
      catch (e) { return { outcome: 'rejected', message: String((e && e.message) ?? e) } }
    }
    // E1 first_terminal: the app's OWN first request (real preload line,
    // real hermesApi, real scope helpers) against a cold owner. No driver
    // ensure has run — plan entry 1 is the throw.
    const e1 = await settle(() => v.getStatus())
    records.push({ event: 'first_terminal', at: new Date().toISOString(), call: v.log.calls[0] ?? null, ...e1,
                   endpoint: null, ensures_after: v.gateway.ensures.length, plan_remaining: coldPlan.length })
    // E2 recovery: the driver-side ensure now runs (plan entry 2), recorded
    // SEPARATELY from the first response. Same request identity, later
    // call — the conflicting-request-ids evidence pair (no dedupe by
    // identity may swallow the first terminal response).
    const e2 = await settle(() => v.getStatus())
    records.push({ event: 'recovery', at: new Date().toISOString(), call: v.log.calls[1] ?? null, ...e2,
                   ensures_after: v.gateway.ensures.length })
    // E3 registered /runs, independently witnessed: the responder minted the
    // run id at response time; the fetcher's page must carry exactly it.
    const servedBefore = responder.served.length
    const e3 = await settle(() => v.listQuery().queryFn())
    records.push({ event: 'registered_runs', at: new Date().toISOString(), call: v.log.calls[2] ?? null, ...e3,
                   responder_served: responder.served.slice(servedBefore),
                   minted_run_id: responder.takeRunId(),
                   row_ids: e3.value ? e3.value.runs.map(r => r.id) : null, loaded: e3.value ? e3.value.loaded : null })
    // E4 stale redial INSIDE the app: one request, first use() dies with a
    // REAL stale-control error, the REAL redialLocalGateway forgets and
    // re-ensures (epoch transition) and the retry lands.
    const ensBefore = v.gateway.ensures.length, sendBefore = v.gateway.sends.length, forgetBefore = v.gateway.forgets
    const e4 = await settle(() => v.getStatus())
    records.push({ event: 'stale_redial', at: new Date().toISOString(), call: v.log.calls[3] ?? null, ...e4,
                   ensures_during: v.gateway.ensures.slice(ensBefore), sends_during: v.gateway.sends.slice(sendBefore),
                   forgets_during: v.gateway.forgets - forgetBefore })
    // E5a bridge removed: no fallback transport may answer.
    const callsBefore = v.log.calls.length, servedNow = responder.served.length
    v.removeBridge()
    const e5a = await settle(() => v.listQuery().queryFn())
    const e5a2 = await settle(() => v.getStatus())
    v.restoreBridge()
    records.push({ event: 'control_bridge_removed', at: new Date().toISOString(), list: e5a, status: e5a2,
                   new_calls: v.log.calls.length - callsBefore, new_served: responder.served.length - servedNow })
    // E5b absent route: the real 404 → sentinel → unwrap chain rejects.
    const servedBefore5b = responder.served.length
    const e5b = await settle(() => v.pluginRest('hermes-workflows', '/absent-route'))
    records.push({ event: 'control_absent_route', at: new Date().toISOString(), ...e5b, call: v.log.calls[v.log.calls.length - 1] ?? null,
                   new_served: responder.served.length - servedBefore5b })
    // E6 reordered ensure: owner warm BEFORE the first request — the first
    // response resolves and the cold fact is MASKED. This control is what
    // proves the pre-ensure removed from the driver used to erase the
    // boundary the native-first node depends on.
    const v2 = newCtx([{ outcome: 'endpoint', epoch: 9 }])
    const e6 = await settle(() => v2.getStatus())
    records.push({ event: 'control_reordered_ensure', at: new Date().toISOString(), ...e6, call: v2.log.calls[0] ?? null,
                   ensures_after: v2.gateway.ensures.length })

    // Predicates — every acceptance clause, machine-checked.
    predicate('first_terminal_rejected_before_recovery',
      e1.outcome === 'rejected' && records[0].plan_remaining === 5 && records[0].ensures_after === 1,
      `first=${e1.outcome}; plan remaining after E1=${records[0].plan_remaining}`)
    predicate('recovery_recorded_separately',
      e2.outcome === 'resolved' && records[0].event === 'first_terminal' && records[1].event === 'recovery',
      'first response and recovery are distinct records with distinct ordinals')
    const sameIdentity = a => a && a.method === 'GET' && a.path === '/api/status'
    predicate('conflicting_request_ids_same_scope',
      sameIdentity(records[0].call) && sameIdentity(records[1].call) &&
      records[0].call.seq === 1 && records[1].call.seq === 2 &&
      e1.outcome === 'rejected' && e2.outcome === 'resolved',
      'identical GET /api/status, later call seq, differing outcomes')
    const e3row = e3.value && e3.value.runs && e3.value.runs[0]
    predicate('runs_independently_witnessed',
      e3.outcome === 'resolved' && e3row && e3row.id === responder.takeRunId() &&
      responder.served.some(x => x.url === '/api/plugins/hermes-workflows/runs?offset=0&limit=100'),
      `row id == nonce minted at response time (${e3row && e3row.id})`)
    predicate('stale_redial_two_uses_epoch_transition',
      e4.outcome === 'resolved' && records[3].forgets_during === 1 &&
      records[3].ensures_during.length === 2 && records[3].ensures_during[1].outcome === 'endpoint' &&
      records[3].sends_during.length === 2 &&
      records[3].sends_during[0].epoch !== records[3].sends_during[1].epoch,
      'first use died on the real stale-control error; retry rode a fresh endpoint')
    predicate('control_bridge_removed_rejects_without_fallback',
      e5a.outcome === 'rejected' && /bridge unavailable/.test(e5a.message || '') &&
      e5a2.outcome === 'rejected' && /\.api is not a function/.test(e5a2.message || '') &&
      records[4].new_calls === 0 && records[4].new_served === 0 && v.log.directFetch === 0,
      'nothing left the process; context.fetch substitute unused')
    predicate('control_absent_route_rejected_never_success',
      e5b.outcome === 'rejected' && /^404: /.test(e5b.message || '') && records[5].new_served === 1,
      'sentinel + REAL unwrap produced 404 through the registered path')
    predicate('control_reordered_ensure_masks_cold_fact',
      e6.outcome === 'resolved' && records[6].ensures_after === 1,
      'warm-first context resolves the FIRST call — the masked-cold discriminator')
    predicate('scope_ids_preserved_on_every_call',
      [...v.log.calls, ...v2.log.calls].every(c => c.connectionId === 'local' && c.profile === scopeProfile) &&
      // 4 cold-scenario calls + the absent-route call; the two bridge-removed
      // attempts never reached the transport, and the warm control logged 1.
      v.log.calls.length === 5 && v2.log.calls.length === 1,
      `every logged call carried (connectionId=local, profile=${scopeProfile})`)
  } finally {
    await responder.close()
  }
  const ok = predicates.every(p => p.pass)
  return { ok, missing: [], gaps: OFFLINE_GAPS, predicates, records, slices, scope: { profile: scopeProfile, connection_id: 'local' } }
}

// -- registered-handler seam (bd_2026-11-13-s20-native-driver) --------------
// The offline boundary above proves the OLD consumer could not tell a reply
// from discovery. This seam executes the app's REAL registered
// `ipcMain.handle('hermes:api', ...)` (registration block,
// handleHermesApiRequest and every routing helper lifted from the admitted
// app candidate) inside a vm with narrow substituted I/O: ensure/dial
// resolve from facts bound BEFORE the first request, and the transport leaf
// performs a real loopback unix-socket HTTP call against a private
// stand-in responder that reports its own pid, launch instance token and
// served home. The transport leaf — the observer's eye — records the
// observer-law join rows (ensure.selected / session_ticket.verdict /
// http.result) for what the real handler actually selected, sent and
// received. Expected owner is bound from the responder's launch observation
// (stdout line, read before any request), never from a row under test.
// Headers, grants and tickets are never recorded anywhere.
// s20-native-paging caller wiring: at the admitted app pins (4049d3fb and
// ee6b54c3) the registered hermes:api / hermes:connection* statements, the
// invoke wrappers, the first-terminal reply recorder and the proof-dial gate
// binding live in electron/gateway-request-path.ts (setupGatewayRequestPath's
// body — sliced by anchor, not through setup, so every collaborator remains
// the seam world's named double); dispatchRegistryApiRequest, the kickoff and
// the profile prepare helpers stay in main.ts. A moved anchor is a typed
// preflight refusal (seam slices missing), never a silent skip.
const SEAM_APP_SLICES = [
  { file: 'electron/gateway-request-path.ts', name: 'hermes_api_registration_block', grab: t => grabBlock(t, /^\s*ipcMain\.handle\('hermes:api'/) },
  // s20 first_registered_request: the registration is now a thin delegate to
  // the extracted wrapper, so the WRAPPER BODY is sliced (the registration
  // line alone would register a channel whose logic lives nowhere else), and
  // both connection-handler statements plus the gate binding ride in too —
  // the gate is an EXECUTED surface of the first dial, not a quoted promise.
  { file: 'electron/gateway-request-path.ts', name: 'invoke_registered_hermes_api', grab: t => grabFn(t, 'invokeRegisteredHermesApi') },
  { file: 'electron/gateway-request-path.ts', name: 'invoke_registered_api', grab: t => grabFn(t, 'invokeRegisteredApi') },
  { file: 'electron/gateway-request-path.ts', name: 'hermes_connection_registration', grab: t => grabBlock(t, /^\s*ipcMain\.handle\('hermes:connection',/) },
  { file: 'electron/gateway-request-path.ts', name: 'hermes_connection_for_registration', grab: t => grabBlock(t, /^\s*ipcMain\.handle\('hermes:connection:for',/) },
  { file: 'electron/gateway-request-path.ts', name: 'proof_first_dial', grab: t => grabFn(t, 'proofFirstDial') },
  { file: 'electron/gateway-request-path.ts', name: 'first_dial_spent', grab: t => grabLine(t, 'const proofFirstDialLatch =') },
  // The bounded-ids law is the app's own helper (function + its route const)
  // — the seam records ids through the SAME code the app runs.
  { file: 'electron/first-reply-observer.ts', name: 'bounded_response_ids', grab: t => grabFn(t, 'boundedResponseIds') },
  { file: 'electron/first-reply-observer.ts', name: 'bounded_response_ids_route', grab: t => grabLine(t, 'const RUNS_ROUTE =') },
  // s20 startup_path (bd_2026-11-13-s20-native-driver): the eager-prewarm
  // gate is dependency-free by law, so the WHOLE module is sliced; the
  // createWindow kickoff statement is sliced verbatim and evaluates at
  // registration time, in the same world as the real registration block.
  // The starter doubles below make invocation observable: deferral must
  // leave the counter at zero before, during and after every registered call.
  { file: 'electron/proof-prewarm-gate.ts', name: 'proof_prewarm_gate', grab: t => t },
  { file: 'electron/main.ts', name: 'create_window_eager_kickoff',
    grab: t => grabBetween(t, /^  const startup = planEagerPrewarm\(/, /^  if \(startup\) startup\.catch/) },
  { file: 'electron/gateway-request-path.ts', name: 'handle_hermes_api_request', grab: t => grabFn(t, 'handleHermesApiRequest') },
  { file: 'electron/main.ts', name: 'dispatch_registry_api_request', grab: t => grabFn(t, 'dispatchRegistryApiRequest') },
  { file: 'electron/gateway-request-path.ts', name: 'format_api_request_failure', grab: t => grabFn(t, 'formatApiRequestFailure') },
  { file: 'electron/gateway-request-path.ts', name: 'record_first_terminal_api_reply', grab: t => grabFn(t, 'recordFirstTerminalApiReply') },
  { file: 'electron/gateway-request-path.ts', name: 'first_terminal_api_reply_routes', grab: t => grabLine(t, 'const firstTerminalApiReplyRoutes =') },
  { file: 'electron/main.ts', name: 'profile_name_re', grab: t => grabLine(t, 'const PROFILE_NAME_RE =') },
  { file: 'electron/profile-session-routing.ts', name: 'is_all_profiles_session_list_request', grab: t => grabFn(t, 'isAllProfilesSessionListRequest') },
  { file: 'electron/main.ts', name: 'prepare_profile_rename_request', grab: t => grabFn(t, 'prepareProfileRenameRequest') },
  { file: 'electron/main.ts', name: 'prepare_profile_delete_request', grab: t => grabFn(t, 'prepareProfileDeleteRequest') },
  { file: 'electron/gateway-request-path.ts', name: 'profile_route_options', grab: t => grabFn(t, 'profileRouteOptions') },
  { file: 'electron/connection-config.ts', name: 'api_request_registry_connection_id', grab: t => grabFn(t, 'apiRequestRegistryConnectionId') },
  { file: 'electron/connection-config.ts', name: 'connection_scope_key', grab: t => grabFn(t, 'connectionScopeKey') },
  { file: 'electron/connection-config.ts', name: 'resolve_profile_backend_route', grab: t => grabFn(t, 'resolveProfileBackendRoute') },
  { file: 'electron/connection-config.ts', name: 'unscopable_mutating_request', grab: t => grabFn(t, 'unscopableMutatingRequest') },
  { file: 'electron/connection-config.ts', name: 'local_primary_request_scope', grab: t => grabFn(t, 'localPrimaryRequestScope') },
  { file: 'electron/connection-config.ts', name: 'local_primary_scoped_routes', grab: t => grabBetween(t, /^const LOCAL_PRIMARY_SCOPED_ROUTES/, /^\]\)/) },
  { file: 'electron/connection-config.ts', name: 'path_with_global_remote_profile', grab: t => grabFn(t, 'pathWithGlobalRemoteProfile') },
  { file: 'electron/connection-config.ts', name: 'translate_self_profile_query', grab: t => grabFn(t, 'translateSelfProfileQuery') },
  { file: 'electron/connection-config.ts', name: 'self_profile_query_keys', grab: t => grabBlock(t, /^const SELF_PROFILE_QUERY_KEYS_BY_PATH/, /^\}$/) },
  { file: 'electron/connection-config.ts', name: 'resolve_profile_api_request', grab: t => grabFn(t, 'resolveProfileApiRequest') },
  { file: 'electron/profile-delete-routing.ts', name: 'profile_name_from_delete_request', grab: t => grabFn(t, 'profileNameFromDeleteRequest') },
  { file: 'electron/profile-delete-routing.ts', name: 'profile_name_from_path', grab: t => grabFn(t, 'profileNameFromPath') },
  { file: 'electron/profile-delete-routing.ts', name: 'resolve_route_profile', grab: t => grabFn(t, 'resolveRouteProfile') },
  { file: 'electron/profile-rename-routing.ts', name: 'profile_rename_from_request', grab: t => grabFn(t, 'profileRenameFromRequest') },
  { file: 'electron/profile-rename-routing.ts', name: 'prepare_profile_rename_lifecycle', grab: t => grabFn(t, 'prepareProfileRenameLifecycle') },
  { file: 'electron/profile-rename-routing.ts', name: 'parse_json_body', grab: t => grabFn(t, 'parseJsonBody') },
  { file: 'electron/profile-session-routing.ts', name: 'is_not_found_api_error', grab: t => grabFn(t, 'isNotFoundApiError') },
  { file: 'electron/hardening.ts', name: 'default_fetch_timeout_ms', grab: t => grabLine(t, 'const DEFAULT_FETCH_TIMEOUT_MS =') },
  { file: 'electron/hardening.ts', name: 'resolve_timeout_ms', grab: t => grabFn(t, 'resolveTimeoutMs') },
  { file: 'electron/local-gateway.ts', name: 'stale_control_errors', grab: t => grabLine(t, 'const STALE_CONTROL_ERRORS =') },
  { file: 'electron/local-gateway.ts', name: 'is_stale_local_gateway_error', grab: t => grabFn(t, 'isStaleLocalGatewayError') },
  { file: 'electron/local-gateway.ts', name: 'redial_local_gateway', grab: t => grabFn(t, 'redialLocalGateway') },
  { file: 'electron/api-expected-404.ts', name: 'hermes_api_expected_404', grab: t => grabLine(t, "const HERMES_API_EXPECTED_404 =") },
  { file: 'electron/api-expected-404.ts', name: 'is_expected_not_found_sentinel', grab: t => grabFn(t, 'isExpectedNotFoundSentinel') },
  { file: 'electron/api-expected-404.ts', name: 'unwrap_expected_not_found', grab: t => grabFn(t, 'unwrapExpectedNotFound') },
]

const SEAM_RESPONDER_PY = `
import hashlib, http.server, json, os, socket, sys, time, urllib.parse
root, sock_path, ready, primary = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]
runs_seed = sys.argv[5] if len(sys.argv) > 5 else None
# The seam fixture census: driver-authored BEFORE the responder spawns
# (s20-native-page-windows): the responder serves real window slices of it.
census = json.load(open(runs_seed))['census_ids'] if runs_seed else []
seed = hashlib.sha1(sock_path.encode()).hexdigest()
instance, start_ts = 'seam-inst-' + seed[:8], 'seam-start-' + seed[8:16]
served_set = sorted({primary} | {'default'})
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        prof = urllib.parse.parse_qs(parsed.query).get('profile', [None])[0]
        ids = None
        if parsed.path == '/api/status':
            # s20-native-first-dial: held asynchronous response. While root/HOLD
            # exists the responder HAS the request and withholds its terminal
            # answer (bounded 30 s), so the app's registered status witness sits
            # genuinely PENDING while dials overlap it. Readiness is evaluated
            # at serve time, after the hold is released.
            hold = root + '/HOLD'
            t_hold = time.time()
            while os.path.exists(hold) and time.time() - t_hold < 30:
                time.sleep(0.02)
            ready_now = os.path.exists(ready)
            status = 200 if ready_now else 503
            env, body = {'profile': primary}, {'status': 'ok' if ready_now else 'connecting',
                                               'mode': 'seam-stand-in', 'hermes_home': root}
        elif parsed.path == '/api/plugins/hermes-workflows/runs':
            home = root + '/profiles/' + prof if prof and prof != 'default' else root
            # s20-native-page-windows window law: the seam fixture IS a real
            # >100-row census (census_ids in the seed file: needle A at
            # position 0, filler, needle B at position PAGE SIZE), and the
            # responder serves the REAL window slice [offset, offset+limit)
            # the consumer asked for — the same slice law the registered
            # route applies. The observer clip (<=8 ids/response) stays
            # intact: a 100-row answer witnesses its first 8 ids, so a
            # merged single-page answer cannot substitute for the second
            # planned window's disjoint witness.
            q = urllib.parse.parse_qs(parsed.query)
            off = int(q.get('offset', ['0'])[0] or 0)
            lim = max(1, min(int(q.get('limit', ['100'])[0] or 100), len(census)))
            ids = census[off:off + lim]
            status, env, body = 200, {'profile': prof or primary}, {
                'runs': [{'id': i, 'status': 'done'} for i in ids],
                'total': len(census), 'hermes_home': home}
        else:
            status, env, body = 404, {}, {'detail': 'seam route absent'}
        env['instance'] = instance
        if status == 200:
            env['pid'] = os.getpid()
            env['start_ts'] = start_ts
        body['_ui2_envelope'] = env
        extra = (' ids=' + ','.join(ids)) if ids else ''
        sys.stderr.write('served GET ' + self.path + ' -> ' + str(status) + extra + chr(10))
        sys.stderr.flush()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(json.dumps(body).encode())
    def log_message(self, *a):
        pass
class S(http.server.ThreadingHTTPServer):
    address_family = socket.AF_UNIX
srv = S(sock_path, H)
sys.stdout.write(json.dumps({'endpoint': 'unix://' + sock_path, 'pid': os.getpid(),
                             'instance': instance, 'start_ts': start_ts,
                             'served_set': served_set, 'hermes_home': root}) + chr(10))
sys.stdout.flush()
srv.serve_forever()
`

async function runRegisteredSeam({ appRepo, outDir, appCommit, scopeProfile }) {
  const vm = await import('node:vm')
  const http = await import('node:http')
  const cp = await import('node:child_process')
  const events = []
  const rows = []
  const mark = (name) => { events.push(name) }

  const seamRoot = fs.mkdtempSync(path.join('/tmp', 'ui2-seam-'))
  const seamHome = path.join(seamRoot, 'hermes')
  const seamSock = path.join(seamRoot, 'gateway.sock')
  const seamReady = path.join(seamRoot, 'READY')
  fs.mkdirSync(seamHome, { recursive: true })
  // A launch registration is planted BEFORE any request: under the old
  // consumer this alone was 'registered'. Here it must never count.
  fs.writeFileSync(path.join(seamHome, 'gateway_state.json'),
    JSON.stringify({ pid: 0, hermes_home: seamHome }) + '\n')

  // -- independent launch observation (expected owner), read BEFORE any request
  const py = process.env.UI2_PROOF_PYTHON || 'python3'
  // s20 first_registered_request: the Runs witness is seeded INDEPENDENTLY of
  // the responder. The driver mints the expected run ids and writes them here,
  // before the responder even spawns; the responder serves them as the REAL
  // response ids of the registered /runs reply. Expected vs response joins
  // by id — no DOM text needle anywhere in this witness.
  // s20-native-page-windows: the fixture is a REAL >100-row census authored
  // right here — needle A at served position 0, 99 fillers, needle B at
  // exactly position RUNS_PAGE_SIZE. The first registered answer is a FULL
  // 100-row window, so the consumer's own walk law MUST issue a second
  // request (offset 100) to cover the 101-row total: the two planned windows
  // are forced by the fixture, at the unchanged page size, and each needle
  // sits inside its page's observer clip (first 8 ids), binding every needle
  // to its intended window.
  const seamNeedles = ['seam-run-' + crypto.randomUUID(), 'seam-run-' + crypto.randomUUID()]
  const seamCensus = [seamNeedles[0],
    ...Array.from({ length: RUNS_PAGE_SIZE - 1 },
      (_, i) => 'seam-filler-' + String(i).padStart(4, '0') + '-' + crypto.randomUUID().slice(0, 8)),
    seamNeedles[1]]
  const runsSeed = {
    seeded_by: 'driver-before-responder',
    expected_run_ids: seamNeedles,
    census_ids: seamCensus,
  }
  const runsSeedPath = path.join(seamRoot, 'runs-seed.json')
  fs.writeFileSync(runsSeedPath, JSON.stringify(runsSeed, null, 2) + '\n')
  // s20-native-page-windows: the INDEPENDENT page plan is made right here —
  // before the responder spawns and therefore before any response exists —
  // from the controlled fixture census (count and served order authored
  // above) under the consumer's own walk law (buildRunsConsumerPlan, pinned
  // to desktop/plugin.js runsIndexFetcher by the focused test). ONE plan
  // then drives the registered walk below and the production admission join
  // — the existing registered app route, not a parallel direct-HTTP path,
  // and never a plan rebuilt from the ledger.
  const runsPagePlan = buildRunsConsumerPlan(seamCensus.length)
  const runsNeedles = seamNeedles.map((id, i) => ({
    id, position: i * RUNS_PAGE_SIZE, window: { ...runsPagePlan[i] } }))
  if (runsPagePlan.length < 2)
    die(EX.preflight, 'seam fixture must force at least two planned windows under the consumer law')
  fs.writeFileSync(path.join(seamRoot, 'responder.py'), SEAM_RESPONDER_PY)
  const responder = cp.spawn(py, ['-I', '-B', path.join(seamRoot, 'responder.py'),
    seamHome, seamSock, seamReady, scopeProfile, runsSeedPath],
    { stdio: ['ignore', 'pipe', 'pipe'] })
  const responderLogPath = path.join(outDir, 'logs', 'seam-responder.log')
  fs.mkdirSync(path.dirname(responderLogPath), { recursive: true })
  const responderLogFd = fs.openSync(responderLogPath, 'a')
  const servedLines = []
  responder.stderr.on('data', d => { servedLines.push(String(d)); fs.writeSync(responderLogFd, d) })
  // One-shot cleanup: a refused mid-seam assertion (walk-plan divergence, a
  // slice miss) must never leak the responder child or the private root.
  let seamCleaned = false
  const seamCleanup = () => {
    if (seamCleaned) return
    seamCleaned = true
    try { responder.kill('SIGTERM') } catch { /* gone */ }
    try { fs.closeSync(responderLogFd) } catch { /* gone */ }
    try { fs.rmSync(seamRoot, { recursive: true, force: true }) } catch { /* gone */ }
  }
  process.once('exit', seamCleanup)
  const launchLine = await new Promise((res, rej) => {
    let buf = ''
    responder.stdout.on('data', d => {
      buf += d
      const nl = buf.indexOf('\n')
      if (nl >= 0) res(buf.slice(0, nl))
    })
    responder.on('error', e => rej(new Error(`seam responder failed to start: ${e.message}`)))
    setTimeout(() => rej(new Error('seam responder produced no launch line within 10s')), 10_000)
  })
  const launch = JSON.parse(launchLine)
  const expected = {
    profile: scopeProfile,
    served_home: seamHome,
    owner: { pid: launch.pid, start_ts: launch.start_ts, instance: launch.instance,
             endpoint: launch.endpoint },
  }
  writeImmutable(path.join(outDir, 'boundaries', 'expected-owner.json'),
    JSON.stringify(expected, null, 2) + '\n')
  mark('launch-line-read-before-any-request')
  // s20-native-paging: the plan above was derived the moment the ids were
  // minted (before the responder even existed); this tape mark puts its
  // binding ahead of EVERY registered invoke, so the witness proves
  // plan-before-response by event order, not by comment.
  mark('runs-page-plan-made')

  // -- ledger hooks (the observer's eye at the transport seam) ---------------
  let wireId = 0
  let statusTerminals = 0
  const state = { call: null, gens: 0, ords: 0 }
  const ordByCall = new Map()
  const seamLog = []
  const stamp = () => {
    const d = new Date()
    const p = n => String(n).padStart(2, '0')
    return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:` +
      `${p(d.getMinutes())}:${p(d.getSeconds())},${String(d.getMilliseconds()).padStart(3, '0')}`
  }
  const onEnsure = () => { state.gensObserved = (state.gensObserved || 0) + 1 }
  const onSend = (connection, isRetry, requestPath, opts) => {
    const selWid = ++wireId
    rows.push({ event: 'ensure.selected', call_id: state.call, ensure_generation: state.gens,
      mint_ordinal: state.ords, endpoint_slot: isRetry ? 'retry' : 'first',
      requested_profile: scopeProfile, pinned_profile: scopeProfile,
      selector_source: 'launch_descriptor', effective_profile_flag: '--profile',
      launch_root: seamRoot, data_root: seamHome, descriptor_profile_id: scopeProfile,
      descriptor_control_home: seamRoot, descriptor_origin: launch.endpoint,
      descriptor_instance: launch.instance, wire_id: selWid })
    return selWid
  }
  const onDispatch = (requestPath, selWid, status, body, parseError) => {
    const qIdx = requestPath.indexOf('?')
    const query = qIdx >= 0 ? requestPath.slice(qIdx) : 'unscoped'
    const scope = qIdx >= 0 ? 'named' : 'unscoped'
    const route = qIdx >= 0 ? requestPath.slice(0, qIdx) : requestPath
    const env = body && body._ui2_envelope
    const servedHome = body && typeof body.hermes_home === 'string' ? body.hermes_home : 'unrecorded'
    const derived = scope === 'named'
      ? expected.served_home + '/profiles/' + expected.profile : expected.served_home
    rows.push({ event: 'session_ticket.verdict', call_id: state.call,
      ensure_generation: state.gens, mint_ordinal: state.ords,
      responder_pid: launch.pid, responder_start_ts: launch.start_ts,
      responder_instance: launch.instance, responder_endpoint: launch.endpoint,
      responder_identity_source: 'responder_envelope', requested_instance: launch.instance,
      requested_profile: scopeProfile, purpose: 'interactive',
      peer_verified: !!(env && env.instance === launch.instance),
      profile_in_served_set: !!(env && launch.served_set.includes(env.profile)),
      validation_stage: 'ok',
      framing_verdict: parseError ? 'unparseable' : 'ok',
      envelope_instance_match: !!(env && env.instance === launch.instance),
      envelope_profile_match: !!(env && env.profile === scopeProfile),
      wire_id: selWid + 1 })
    const httpRow = { event: 'http.result', call_id: state.call, ensure_generation: state.gens,
      mint_ordinal: state.ords, status, scope, query, served_home: servedHome,
      expected_served_home: derived, wire_id: selWid + 1, route, channel: 'app_ipc' }
    // s20 first_registered_request: ids ride the row through the app's OWN
    // sliced helper — Runs route only, bounded, never a body.
    if (typeof ctx.boundedResponseIds === 'function') {
      const bounded = ctx.boundedResponseIds(route, body)
      if (bounded !== undefined) httpRow.response_ids = bounded
    }
    rows.push(httpRow)
    state.lastResponseStatus = status
    if (route === '/api/status') {
      // The terminal fact of the registered status route, whatever it is (a
      // 503 is terminal): the boundary the dial gate must sit behind. The
      // FIRST keeps the classic mark; every later held leg gets its own
      // numbered mark, so each leg's ordering is an observed event.
      statusTerminals++
      mark(statusTerminals === 1 ? 'status-terminal' : 'status-terminal-' + statusTerminals)
    }
    state.ords++
    ordByCall.set(state.call, state.ords)
  }
  const transport = async (requestPath, opts, selWid) => {
    const res = await new Promise((resolve, reject) => {
      const req = http.request({ socketPath: seamSock, method: 'GET', path: requestPath },
        r => {
          let raw = ''
          r.setEncoding('utf8')
          r.on('data', d => { raw += d })
          r.on('end', () => resolve({ status: r.statusCode, raw }))
        })
      req.on('error', reject)
      req.end()
    })
    let body = null
    let parseError = null
    try { body = JSON.parse(res.raw) } catch { parseError = new Error(res.raw.slice(0, 200)) }
    onDispatch(requestPath, selWid, res.status, body, parseError)
    return res.status === 200 && body ? { status: res.status, body } : { status: res.status, raw: res.raw }
  }
  const seamHost = {
    state,
    expected,
    process: { env: { ...process.env, UI2_PROOF_HERM_ENDPOINT: 'hermes-proof://seam@1' } },
    URL,
    primaryProfile: scopeProfile,
    appendLog: msg => seamLog.push(`${stamp()} [hermes] ${msg}`),
    flush: () => {},
    mark: (name) => { events.push(name) },
    onEnsure,
    onSend,
    transport,
    isFirstDispatch: () => state.gens === 0 && state.ords === 0,
  }

  const seamPluginJs = fs.readFileSync(path.join(REPO, 'desktop', 'plugin.js'), 'utf8')
  const seamPluginSha = crypto.createHash('sha256').update(seamPluginJs).digest('hex')
  const seamScript = await buildSeamScript(appRepo, seamHost, seamPluginJs)
  const ctx = vm.createContext({
    console: { log: () => {} },
    process: { env: { UI2_PROOF_HOME: seamHome } },
    __seamHost: seamHost,
  })
  vm.runInContext(seamScript, ctx, { timeout: 30_000 })
  mark('registration-evaluated')
  const registeredChannels = ctx.__seamHandlers()

  const call = async (callId, gen, request) => {
    state.call = callId
    state.gens = gen
    state.ords = ordByCall.get(callId) ?? 0
    mark(`invoke-begin:${callId}:${request.path}`)
    try {
      const response = await ctx.__seamInvoke(request)
      mark(`invoke-resolved:${callId}`)
      return { ok: true, response }
    } catch (error) {
      mark(`invoke-rejected:${callId}`)
      return { ok: false, error: String((error && error.message) || error) }
    }
  }

  const statusRequest = () => ({ method: 'GET', path: '/api/status', profile: scopeProfile })
  // (1) FIRST terminal app-owned /api/status call — responder not ready:
  const first = await call('callA', 0, statusRequest())
  const replyLinesAtFirst = parseFirstApiReplyLines(seamLog.join('\n'))
  // (2) app-owned recovery: touch READY, then the distinct retry of the SAME call.
  fs.writeFileSync(seamReady, 'ready\n')
  const retry = await call('callA', 1, statusRequest())
  // (3) s20 first_registered_request: the FIRST dial of this world enters
  // through the REAL sliced hermes:connection:for handler. The gate law (a
  // sliced app function, executed here — not quoted) must order the dial's
  // ensure AFTER the registered status has reached its terminal fact; the
  // status call itself runs the extracted invokeRegisteredApi wrapper.
  state.call = 'callE'
  state.gens = 0
  state.ords = ordByCall.get('callE') ?? 0
  mark('dial-invoked')
  let dialValue = null
  let dialError = null
  try {
    dialValue = await ctx.__seamDial({ connectionId: 'local', profile: scopeProfile })
  } catch (e) { dialError = String((e && e.message) || e) }
  mark('dial-resolved')
  const dialed = { ok: dialError === null, value: dialValue, error: dialError }
  // (4) s20-native-page-windows: the registered /runs witness IS THE REAL
  // CONSUMER WALK: the seam executes the sliced desktop/plugin.js
  // runsIndexFetcher (product slice, evaluated in the seam world) against
  // the real hermes:api registration route. The walker's own law decides
  // how many requests the fixture census forces — the driver does not
  // issue the plan at the responder — and the witness requires its request
  // sequence to equal the independent plan made before any response
  // existed. One legal re-walk of the first window then follows through
  // the same registered route (the live pane's poll loop does exactly
  // this); the admission folds it and discloses it, never pools it.
  const walkRequestPaths = []
  const walkPageBodies = []
  let walkN = 0
  seamHost.restViaRegistered = async (pid, restPath) => {
    // One-line replay of the caller's URL shaping (plugin prefix + bench
    // profile param); the renderer client chain (pluginRest/hermesApi/
    // preload) is banked as a named residue offline-boundary owns.
    const full = '/api/plugins/' + pid + restPath +
      (restPath.includes('?') ? '&' : '?') + 'profile=' + encodeURIComponent(scopeProfile)
    const callId = 'callWalk' + (++walkN)
    state.call = callId
    state.gens = 0
    state.ords = ordByCall.get(callId) ?? 0
    mark(`invoke-begin:${callId}:${full}`)
    const response = await ctx.__seamInvoke({ method: 'GET', path: full, profile: scopeProfile })
    mark(`invoke-resolved:${callId}`)
    if (seamHost.collectWalk) { walkRequestPaths.push(full); walkPageBodies.push(response) }
    return { status: state.lastResponseStatus ?? 0, body: response }
  }
  seamHost.collectWalk = true
  await ctx.__seamRunsWalk()
  seamHost.collectWalk = false
  if (walkRequestPaths.length !== runsPagePlan.length)
    die(EX.preflight, `the registered walk issued ${walkRequestPaths.length} /runs requests; the independent plan names ${runsPagePlan.length} — the fixture did not force the planned windows, or the two laws diverged`)
  for (const [i, pg] of runsPagePlan.entries()) {
    const want = `/api/plugins/hermes-workflows/runs?offset=${pg.offset}&limit=${pg.limit}&profile=${scopeProfile}`
    if (walkRequestPaths[i] !== want)
      die(EX.preflight, `walk request ${i} is ${walkRequestPaths[i]}; the independent plan names ${want}`)
  }
  const rewalkBody = await ctx.__seamRestRequest(`/runs?offset=0&limit=${RUNS_PAGE_SIZE}`)
  const runsPages = walkPageBodies.map(body => ({ ok: true, response: body }))
  const runs1 = runsPages[0], runs2 = runsPages[1]
  const runs = runs1
  void rewalkBody
  // (5) second success on the same route must NOT add a first-reply line.
  const again = await call('callD', 0, statusRequest())
  // (6) 404 route: terminal sentinel reply; its rows are control material only
  // (the observer law recognizes no route here — proved in the join step).
  const missing = await call('callC', 0, { method: 'GET', path: '/api/plugins/does-not-exist/runs' })
  // The first-terminal reply law is PER registration world (the route set is
  // module state; each evaluated world logs its own first reply). Snapshot it
  // at the end of the ORIGINAL world's legs — after callD's second success —
  // so 'adds no line' is proven inside world 1, where it is a law about one
  // registration, not confounded by the fresh first-dial worlds below.
  const world1StatusLineCount = parseFirstApiReplyLines(seamLog.join('\n'))
    .filter(l => l.path === '/api/status').length
  mark('calls-complete')

  // -- s20-native-first-dial: pending-witness legs ----------------------------
  // Fresh registration worlds (fresh module latch, fresh dial/kickoff counters)
  // evaluated against the SAME private responder. Only boundaries are injected:
  // the gate law, the latch object, the witness wrapper and all THREE handlers
  // (hermes:api, hermes:connection, hermes:connection:for) are app code sliced
  // from the admitted pin, and /api/status has a genuinely HELD terminal —
  // while root/HOLD exists the responder holds the request and delays its
  // answer, so "pending" is an I/O fact, not a mocked promise.
  const seamHold = path.join(seamHome, 'HOLD')
  const servedStatusCalls = () => servedLines.map(String).join('').split('\n')
    .filter(l => l.includes('served GET /api/status')).length
  const settle = p => p.then(v => ({ ok: true }), e => ({ ok: false, e: String((e && e.message) || e) }))
  const plainTerminal = latch => latch.terminal && {
    outcome: latch.terminal.outcome, method: latch.terminal.method,
    route: latch.terminal.route, profile: latch.terminal.profile,
    connectionId: latch.terminal.connectionId,
  }
  const newWorld = (env) => {
    const c = vm.createContext({ console: { log: () => {} }, process: { env }, __seamHost: seamHost })
    // The sliced createWindow kickoff reads defaultRoute when the starter
    // fires: the seam world has no default route, so an off-marker world walks
    // the startHermes() branch — exactly what a normal (off-bench) boot does.
    c.defaultRoute = null
    vm.runInContext(seamScript, c, { timeout: 30_000 })
    return c
  }
  const heldDialLeg = async ({ world, callId, sender1, sender2 }) => {
    fs.writeFileSync(seamHold, 'hold\n')
    const wireBefore = servedStatusCalls()
    state.call = callId
    state.gens = 0
    state.ords = ordByCall.get(callId) ?? 0
    mark(`fd-${callId}-dial1-invoked`)
    const p1 = world.__seamDialConnection(scopeProfile, sender1)
    mark(`fd-${callId}-dial2-invoked`)
    const p2 = world.__seamDialFor({ connectionId: 'local', profile: scopeProfile }, sender2)
    const latch = world.__seamLatch()
    const leg = {
      pending_during: !!latch.pending && latch.terminal === null,
      dial_spies_during: world.__seamDialSpyCalls(),
      status_rows_during: rows.filter(r => r.call_id === callId &&
        r.event === 'http.result' && r.route === '/api/status').length,
    }
    fs.unlinkSync(seamHold)
    mark(`fd-${callId}-hold-released`)
    const [r1, r2] = await Promise.all([settle(p1), settle(p2)])
    leg.dials_settled_ok = [r1, r2].filter(r => r.ok === true).length
    leg.status_wire_calls = servedStatusCalls() - wireBefore
    leg.terminal = plainTerminal(latch) ?? null
    leg.detail_503 = typeof latch.terminal?.detail === 'string' && /^503/.test(latch.terminal.detail)
    mark(`fd-${callId}-settled`)
    return leg
  }
  // (7) success ordering: two overlapping dials + one independent registered
  // status join, all behind ONE held status terminal.
  const c2 = newWorld({ UI2_PROOF_HOME: seamHome })
  state.call = 'callB'
  state.gens = 0
  state.ords = ordByCall.get('callB') ?? 0
  fs.writeFileSync(seamHold, 'hold\n')
  const wireBefore2 = servedStatusCalls()
  mark('fd-callB-dial1-invoked')
  const p21 = c2.__seamDialConnection(scopeProfile, 21)
  mark('fd-callB-dial2-invoked')
  const p22 = c2.__seamDialFor({ connectionId: 'local', profile: scopeProfile }, 22)
  const latch2 = c2.__seamLatch()
  const w2 = {
    pending_during: !!latch2.pending && latch2.terminal === null,
    dial_spies_during: c2.__seamDialSpyCalls(),
    status_rows_during: rows.filter(r => r.call_id === 'callB' &&
      r.event === 'http.result' && r.route === '/api/status').length,
  }
  const p2join = c2.__seamInvoke(statusRequest())
  w2.join_identity = p2join === latch2.pending
  mark('fd-callB-join-probed')
  fs.unlinkSync(seamHold)
  mark('fd-callB-hold-released')
  {
    const [r1, r2, rj] = await Promise.all([settle(p21), settle(p22), settle(p2join)])
    w2.dials_settled_ok = [r1, r2].filter(r => r.ok === true).length
    w2.join_ok = rj.ok === true
    w2.status_wire_calls = servedStatusCalls() - wireBefore2
    w2.terminal = plainTerminal(latch2) ?? null
    w2.pending_cleared = latch2.pending === null
  }
  mark('fd-callB-settled')
  // (8) cold-failure ordering: same overlapping dials, held status that turns
  // out a 503 REJECTION — terminal too, ordering the dials without blocking
  // them — then the retained-first-terminal control: a LATER registered status
  // (now 200) must pass through and must not overwrite the retained terminal
  // fact or its route binding, and a dial after the terminal is synchronous
  // without one extra status call.
  fs.rmSync(seamReady, { force: true })
  const c3 = newWorld({ UI2_PROOF_HOME: seamHome })
  state.call = 'callF'
  state.gens = 0
  state.ords = ordByCall.get('callF') ?? 0
  const w3 = await heldDialLeg({ world: c3, callId: 'callF', sender1: 31, sender2: 32 })
  const term3Json = JSON.stringify(plainTerminal(c3.__seamLatch()))
  const wireAfterLeg3 = servedStatusCalls()
  fs.writeFileSync(seamReady, 'ready\n')
  const laterStatus = await settle(c3.__seamInvoke(statusRequest()))
  w3.later_status_ok = laterStatus.ok === true
  w3.later_status_wire_calls = servedStatusCalls() - wireAfterLeg3
  w3.terminal_unchanged_after_later_status = JSON.stringify(plainTerminal(c3.__seamLatch())) === term3Json
  const wireBefore3d = servedStatusCalls()
  const p33 = c3.__seamDialConnection(scopeProfile, 33)
  w3.later_dial_sync = c3.__seamDialSpyCalls() === 3
  w3.later_dial_result_ok = (await settle(p33)).ok === true
  w3.later_dial_wire_delta = servedStatusCalls() - wireBefore3d
  w3.terminal_after_all = plainTerminal(c3.__seamLatch())
  // (9)/(10) marker noninterference: empty-marker and marker-absent worlds —
  // the dial is synchronous with NO status call ever issued, the kickoff
  // starter runs (normal boot semantics byte-for-byte), and the latch stays
  // untouched even when a registered status call passes through.
  const markerLeg = async (env, senderId) => {
    const cM = newWorld(env)
    const wireBefore = servedStatusCalls()
    const p1 = cM.__seamDialConnection(scopeProfile, senderId)
    const ensureSync = cM.__seamDialSpyCalls() === 1 && servedStatusCalls() === wireBefore
    const r1 = await settle(p1)
    const st1 = await settle(cM.__seamInvoke(statusRequest()))
    const latch = cM.__seamLatch()
    return {
      dial_ensure_sync: ensureSync, dial_ok: r1.ok === true,
      status_pass_through_ok: st1.ok === true,
      status_wire_calls: servedStatusCalls() - wireBefore,
      starter_calls: cM.__seamStarterCalls(),
      latch_untouched: !latch.pending && !latch.terminal,
      channels: cM.__seamHandlers(),
    }
  }
  const w4 = await markerLeg({ UI2_PROOF_HOME: '' }, 41)
  const w5 = await markerLeg({}, 51)
  const firstDial = { w2, w3, w4, w5 }

  seamCleanup()

  const ledgerPath = path.join(outDir, 'boundaries', 'ledger.json')
  fs.writeFileSync(ledgerPath, JSON.stringify({
    head: 'ui2-native-ledger/1', pin: appCommit, expected,
    product: { file: 'desktop/plugin.js', sha256: seamPluginSha },
    rows: rows.filter(r => r.call_id !== 'callC'),
    control_rows: rows.filter(r => r.call_id === 'callC'),
  }, null, 2) + '\n')
  const seamLogText = seamLog.join('\n') + '\n'
  const seamLogPath = path.join(outDir, 'logs', 'seam-desktop-main.log')
  fs.writeFileSync(seamLogPath, seamLogText)

  // Runs join (bounded ids only; tokens/body stay in the store): ids must be
  // identical across independent witnesses — the local seed file, the seam
  // app's OWN /runs responses (the registered pipeline), and the responder's
  // stderr witness at serve time. s20-native-page-windows: the witness is
  // the REAL consumer walk of a REAL >100-row census — the first page is a
  // FULL 100-row answer (observer clips it to its first 8 ids) and the
  // walker is FORCED to request the second window to cover the 101-row
  // total. TWO registered windows answered, plus one legal re-walk of the
  // first, joined at the production admission under the independent plan.
  const servedPages = servedLines.join('\n').split('\n')
    .filter(l => l.includes('served GET') && l.includes(' ids='))
    .map(l => (l.match(/ ids=(\S+)/) || [])[1]).filter(Boolean).map(s => s.split(','))
  const walkServedPages = servedPages.slice(0, runsPagePlan.length)
  const pageIds = runsPages.map(r => r.ok && Array.isArray(r.response && r.response.runs)
    ? r.response.runs.map(x => x.id) : null)
  const flatIds = pageIds.every(Array.isArray) ? pageIds.flat() : null
  const runsResultRows = rows.filter(r => r.event === 'http.result' &&
      r.route === '/api/plugins/hermes-workflows/runs' && r.call_id !== 'callC')
  const walkRows = runsResultRows.slice(0, runsPagePlan.length)
  const rewalkRows = runsResultRows.slice(runsPagePlan.length)
  const ledgerPages = walkRows
    .map(r => (r.response_ids === undefined ? null : r.response_ids))
  // s20-native-page-windows: the PRODUCTION admission runs here, over the
  // app-written http.result rows serialized in the exact JSONL line shape
  // the live boot caller feeds (identical function, identical input shape),
  // UNDER the census-derived independent plan and the needle→window
  // bindings derived from the authored fixture positions. The walk's two
  // planned windows plus the legal re-walk join green (re-walk folded,
  // disclosed); the reviewer's merged/pooled page — the FIRST registered
  // window re-stamped to carry every needle id, every other planned window
  // absent — is RED there: missing_planned_page on the second planned
  // window AND needle_page_mismatch on the needle that belongs to it. The
  // merged variant is a negative-control INPUT to production code; the plan
  // it is joined against never changes and never comes from the ledger.
  const planJoin = runsLedgerAdmission(runsSeed.expected_run_ids,
    runsResultRows.map(r => JSON.stringify(r)),
    { profile: scopeProfile, pagePlan: runsPagePlan, needles: runsNeedles })
  const mergedJoin = runsLedgerAdmission(runsSeed.expected_run_ids,
    [{ ...walkRows[0], response_ids: [...runsSeed.expected_run_ids] }]
      .map(r => JSON.stringify(r)),
    { profile: scopeProfile, pagePlan: runsPagePlan, needles: runsNeedles })
  const runsJoin = {
    seeded_by: runsSeed.seeded_by,
    expected_run_ids: runsSeed.expected_run_ids,
    census: {
      count: seamCensus.length,
      page_size: RUNS_PAGE_SIZE,
      ids_sha256: crypto.createHash('sha256').update(seamCensus.join('\n')).digest('hex'),
      needle_positions: [0, RUNS_PAGE_SIZE],
    },
    needles: runsNeedles,
    response_run_ids: flatIds,
    page1_response_run_ids: pageIds[0],
    page2_response_run_ids: pageIds[1],
    responder_served_ids: walkServedPages.flat(),
    responder_served_pages: walkServedPages,
    ledger_pages: ledgerPages,
    ledger_response_ids: ledgerPages.every(Array.isArray) ? ledgerPages.flat() : null,
    pages_disjoint: !!flatIds && new Set(flatIds).size === flatIds.length,
    walk_request_paths: walkRequestPaths,
    rewalk: {
      call_id: rewalkRows[0] ? rewalkRows[0].call_id : null,
      response_ids: rewalkRows[0] ? rewalkRows[0].response_ids : null,
    },
    page_plan: runsPagePlan.map(p => ({ offset: p.offset, limit: p.limit })),
    plan_join: {
      ok: planJoin.ok,
      refusals: planJoin.refusals,
      pages: planJoin.pages.map(pg => ({ call_id: pg.call_id, attempt: pg.attempt,
        offset: pg.offset, limit: pg.limit, response_ids: pg.response_ids })),
      rewalks: planJoin.rewalks,
      empty_rows: planJoin.empty_rows,
      needles: planJoin.needles,
    },
    merged_page_join: { ok: mergedJoin.ok, refusals: mergedJoin.refusals },
  }
  return {
    events, rows, ledgerPath, seamLogPath, seamLog: seamLogText,
    registeredChannels, launch, expected,
    first, replyLinesAtFirst, retry, runs, runs2, again, missing, dialed,
    runsJoin, firstDial, world1StatusLineCount,
    starterCalls: ctx.__seamStarterCalls(), dialSpyCalls: ctx.__seamDialSpyCalls(),
    replyLines: parseFirstApiReplyLines(seamLogText),
  }
}

async function buildSeamScript(appRepo, hooks, pluginJs) {
  const { stripTypeScriptTypes } = await import('node:module')
  const cache = new Map()
  const parts = []
  // Preamble consts are evaluated BEFORE the slices: the sliced
  // `const PROFILE_NAME_RE = DESKTOP_PROFILE_NAME_RE` line evaluates its
  // right-hand side at top level, so its source must not be in TDZ yet.
  parts.push(`// -- seam world: preamble (driver glue, NOT app code) --------
const __host = globalThis.__seamHost
const ipcMain = { handlers: {}, handle(channel, fn) { this.handlers[channel] = fn } }
// Exact value of desktop-profile.ts's DESKTOP_PROFILE_NAME_RE (shared/src
// profile-id.ts PROFILE_ID_ARG_RE); the sliced PROFILE_NAME_RE line binds it.
const DESKTOP_PROFILE_NAME_RE = /^[a-z0-9][a-z0-9_-]{0,63}$/
const ISOLATED_BACKEND = false
// s20-native-first-dial: the kickoff counters live in the preamble because an
// OFF-MARKER world invokes the sliced kickoff starter AT EVALUATION TIME —
// before any later glue part has initialized its let bindings (TDZ).
let __starterCalls = 0
let __dialSpyCalls = 0`)
  const missing = []
  let registration = null
  for (const spec of SEAM_APP_SLICES) {
    if (!cache.has(spec.file)) {
      const p = path.join(appRepo, 'apps/desktop', spec.file)
      cache.set(spec.file, fs.existsSync(p) ? fs.readFileSync(p, 'utf8') : '')
    }
    const got = cache.get(spec.file) && spec.grab(cache.get(spec.file))
    if (!got || !String(got).trim()) { missing.push(`${spec.file}#${spec.name}`); continue }
    // The seam world is ONE classic script: module syntax is meaningless
    // here, so the export keyword is dropped — bodies are verbatim.
    const line = `// -- seam slice ${spec.name} (${spec.file})\n${got.replace(/^export\s+/gm, '')}`
    // Evaluation order is semantic: the registration statement runs AFTER
    // every collaborator it references exists (ipcMain stub, consts, fns).
    if (spec.name === 'hermes_api_registration_block') { registration = line; continue }
    parts.push(line)
  }
  if (missing.length) die(EX.preflight, `seam slices missing from the admitted app: ${missing.join(', ')}`)
  // s20-native-page-windows: the product-side caller. The census WALKER is
  // the production code (desktop/plugin.js runsIndexFetcher slice), executed
  // in THIS world against the registered handler route — the seam no longer
  // paraphrases the consumer it is paging. Slices anchor on the candidate
  // bytes; a missing anchor is the same GAP exit 4 as an app-side miss.
  const SEAM_PRODUCT_SLICES = [
    { id: 'pluginId', grab: t => grabBlock(t, /^const ID = 'hermes-workflows'/) },
    { id: 'pageSize', grab: t => grabBlock(t, /^const RUNS_PAGE_SIZE/) },
    { id: 'maxPages', grab: t => grabBlock(t, /^const RUNS_MAX_PAGES/) },
    { id: 'ctxRestDefault', grab: t => grabBlock(t, /^let ctxRest = /) },
    { id: 'apiWrapper', grab: t => grabFn(t, 'api') },
    { id: 'runsFetcher', grab: t => grabFn(t, 'runsIndexFetcher') },
    { id: 'registerRest', grab: t => grabBlock(t, /^\s*ctxRest = \(path, opts\) => ctx\.rest\(path, opts\)/) },
  ]
  const productParts = []
  for (const spec of SEAM_PRODUCT_SLICES) {
    const got = pluginJs && spec.grab(pluginJs)
    if (!got || !String(got).trim()) { missing.push(`desktop/plugin.js#product:${spec.id}`); continue }
    productParts.push(`// -- seam product slice ${spec.id} (desktop/plugin.js)\n${String(got).replace(/^export\s+/gm, '')}`)
  }
  if (missing.length) die(EX.preflight, `seam product slices missing from the candidate plugin: ${missing.join(', ')}`)
  if (process.env.UI2_SEAM_DUMP) {
    fs.writeFileSync(process.env.UI2_SEAM_DUMP, parts.join('\n\n'))
  }
  parts.push(`
// -- seam world: driver glue around the app slices (NOT app code) ----------
function rememberLog(msg) { __host.appendLog(String(msg)) }
function flushDesktopLogBufferSync() { __host.flush() }
function readDesktopConnectionConfig() { return { profiles: {} } }
// profileSshOverride/profileRemoteOverride both short-circuit on
// config?.profiles?.[key] (connection-config.ts:525,:584); with the seam
// world's empty profiles map the real code returns null — the stub is the
// behavior of the real function on this world, without dragging the SSH
// normalize subtree in.
function profileSshOverride() { return null }
function profileRemoteOverride() { return null }
function globalRemoteActive() { return false }
function primaryBackendIsRemote() { return false }
function primaryProfileKey() { return __host.primaryProfile }
function interceptSessionRequestForRemote() { return undefined }
function registryConnectionKind() { return 'local' }
function createApiRequestRegistry() { return {} }
function dispatchConnectionScopedProfileDelete() { throw new Error('seam: connection-scoped delete not exercised') }
function decideProfileDeleteAction() { return { action: 'noop' } }
function writeActiveDesktopProfile() { throw new Error('seam: unexpected active-profile write') }
async function teardownPrimaryBackendAndWait() { throw new Error('seam: unexpected teardown') }
async function teardownPoolBackendAndWait() { throw new Error('seam: unexpected teardown') }
async function teardownConnectionScopedProfileBackend() { throw new Error('seam: unexpected teardown') }
const profileDeletionGate = { acquire: () => () => {} }
const desktopProfilePreferences = { afterProfileRequest() {} }
// s20 first_registered_request: the app's observer import binding firstReply
// is DOUBLED here (named double, not a reimplementation): the seam ledger is
// written by the host eye (onEnsure/onSend/onDispatch stamp every row from
// this world's own transport), so the app's per-attempt observer calls must
// EXIST and may be inert offline. The real observer module is executed in
// leg (c) of the contract and in the live path against its pinned wheel.
const firstReply = {
  beginAttempt: () => ({}),
  noteEnsureCall: () => {},
  emitEnsureSelected: () => {},
  endAttempt: () => {},
  httpCompleted: () => {},
}
async function forgetLocalGatewayDescriptor() {}
async function ensureBackend(routeProfile, opts) {
  __host.onEnsure()
  return {
    mode: 'local',
    baseUrl: 'http://hermes.local',
    gatewayEndpoint: __host.isFirstDispatch() ? __host.expected.owner.endpoint : null,
    epoch: 1,
  }
}
async function fetchJsonForBackend(connection, requestPath, opts) {
  const selWid = __host.onSend(connection, __host.state.ords > 0, requestPath, opts)
  const r = await __host.transport(requestPath, opts, selWid)
  if (r.status === 404) {
    const e = new Error('404: ' + r.raw)
    e.notFound = true
    throw e
  }
  if (r.status >= 500) {
    throw new Error(r.status + ': ' + r.raw.slice(0, 200))
  }
  const { _ui2_envelope, ...payload } = r.body
  return payload
}
globalThis.__seamInvoke = request => ipcMain.handlers['hermes:api'](null, request)
globalThis.__seamHandlers = () => Object.keys(ipcMain.handlers)
// s20 startup_path: app-owned startup doubles. The sliced kickoff hands this
// starter body to the gate; an invocation is an app-owned ensure OUTSIDE any
// registered call, and the seam world must show the gate never lets one land.
// s20 first_registered_request: the dial spy is SPLIT from the kickoff
// starter. The sliced connection handlers reach connectDesktopProfileRoute
// only through the sliced proofFirstDial gate law; the spy marks its ensure
// through the same host eye, so the ordering is OBSERVED, not asserted. The
// two counters can no longer be confused with each other.
// (the counters themselves are declared in the preamble: an off-marker world
// calls the kickoff starter at evaluation time, before this part exists)
function startHermes() { __starterCalls++; return { catch() {} } }
function connectDesktopProfileRoute(route, sender, inherits) {
  __dialSpyCalls++
  // s20-native-first-dial: the ensure mark keys on the CALLER'S SENDER ID, not
  // the ambient host call — overlapping dials from different windows interleave
  // and each ensure must stay attributable to its own dial.
  __host.mark('ensure:s' + (sender && typeof sender.id === 'number'
    ? sender.id : 'call' + String(__host.state.call)))
  return Promise.resolve({ connected: true, inherits_primary: inherits === true })
}
function resolveDesktopConnectionRequest(profile, source, primary) {
  return { connectionId: null, profile: typeof profile === 'string' && profile ? profile : primary }
}
function desktopConnectionRequestInheritsPrimary() { return false }
function registryDialConnectionId(connectionId, primary) {
  return connectionId === 'local' ? primary : connectionId || null
}
function readDesktopConnectionsRegistry() { return { primary: 'primary', connections: {} } }
const windowConnectionRoutes = { get: () => null }
globalThis.__seamStarterCalls = () => __starterCalls
globalThis.__seamDialSpyCalls = () => __dialSpyCalls
// The REAL dial entry: the sliced hermes:connection:for handler, invoked with
// a minimal event (sender.id routes through the registry double).
globalThis.__seamDial = (payload) =>
  ipcMain.handlers['hermes:connection:for']({ sender: { id: 9, once() {} } }, payload)
// s20-native-first-dial: entries for BOTH connection handlers (distinct
// sender ids so overlapping dials stay attributable) and a read handle on the
// ONE module-level pending/terminal latch the registrations close over — the
// host observes the real latch object, it never re-implements it.
globalThis.__seamLatch = () => proofFirstDialLatch
globalThis.__seamDialConnection = (profile, senderId) =>
  ipcMain.handlers['hermes:connection']({ sender: { id: senderId, once() {} } }, profile)
globalThis.__seamDialFor = (payload, senderId) =>
  ipcMain.handlers['hermes:connection:for']({ sender: { id: senderId, once() {} } }, payload)
`)
  // s20-native-page-windows: product slices + caller glue. The ctx double's
  // rest routes through the host eye into the REAL registered hermes:api
  // handler — the documented one-line replay of the app ctx prefix shaping
  // (the renderer client chain is banked as named residue; offline-boundary
  // owns that chain end-to-end). __seamRunsWalk then executes the REAL
  // runsIndexFetcher: the walk's request sequence is the experiment, not an
  // assertion of it. registerRest reassigns the sliced module-level ctxRest
  // BEFORE the walk runs, so api() rides the product wrapper verbatim.
  parts.push(productParts.join('\n'))
  parts.push(`// -- seam world: caller glue around the product slices (NOT product code) --
const pluginId = ID   // the sliced product constant, not a re-typed literal
const ctx = { rest: async (p, o) => {
  const r = await __host.restViaRegistered(pluginId, p, o)
  if (!r || r.status !== 200) throw new Error('seam ctx.rest refused: ' + String(r && r.status))
  return r.body
} }`)
  parts.push(`globalThis.__seamRunsWalk = () => runsIndexFetcher(api)()
globalThis.__seamRestRequest = async (p) => {
  const r = await __host.restViaRegistered(pluginId, p)
  if (!r || r.status !== 200) throw new Error('seam re-walk refused: ' + String(r && r.status))
  return r.body
}`)
  if (registration) parts.push(registration)
  return stripTypeScriptTypes(parts.join('\n\n'), { mode: 'strip' })
}

// Crew-wave law (field-proven 2026-11-24): parallel benches sharing one
// hermes install serialize on a GLOBAL source-update lock — a CLI call
// landing mid-install exits 'an update is still running' / 'no dependency
// environment is committed'. Those are transient by definition: retry with

// Crew-wave law (field-proven 2026-11-24): parallel benches sharing one
// hermes install serialize on a GLOBAL source-update lock — a CLI call
// landing mid-install exits 'an update is still running' / 'no dependency
// environment is committed'. Those are transient by definition: retry with
// backoff, but only that shape; anything else propagates immediately.
function retryCli(fn, { attempts = 12, delayMs = 5_000 } = {}) {
  for (let i = 1; ; i++) {
    try { return fn(); }
    catch (e) {
      const msg = String((e && (e.stderr || e.message)) || '');
      const transient = /update is still running|no dependency environment is committed|pm repair/.test(msg);
      if (!transient || i >= attempts) throw e;
      execFileSync('/bin/sleep', [String(Math.round(delayMs / 1000))]);
    }
  }
}

// -- owned-bench retention (bd_2026-11-13-4fy) ------------------------------
// Recursive stat walk (no data reads, symlinks skipped — rm never follows
// them and their bytes belong to the target, not the tree): the honest
// {bytes, maxMtimeMs, incomplete} of a bench dir. Mirrors scripts/retention.py's
// law that liveness reads file/package mtimes, never only the dir mtime.
// FAIL CLOSED (4fy wave-B qualification): every stat/readdir/lstat error
// means the walk UNDER-reported — an unreadable subtree can hide fresh
// writes — so any error sets incomplete=true and the sweep keeps the tree.
function treeScan(dir, depth = 0) {
  let bytes = 0, maxMtimeMs = 0;
  try { maxMtimeMs = fs.statSync(dir).mtimeMs; } catch { return { bytes, maxMtimeMs, incomplete: true }; }
  if (depth > 32) return { bytes, maxMtimeMs, incomplete: true }; // scan cap: remainder unproven
  let ents = [];
  try { ents = fs.readdirSync(dir, { withFileTypes: true }); } catch { return { bytes, maxMtimeMs, incomplete: true }; }
  let incomplete = false;
  for (const ent of ents) {
    const p = path.join(dir, ent.name);
    if (ent.isSymbolicLink()) continue;
    if (ent.isDirectory()) {
      const sub = treeScan(p, depth + 1);
      bytes += sub.bytes;
      incomplete = incomplete || sub.incomplete;
      if (sub.maxMtimeMs > maxMtimeMs) maxMtimeMs = sub.maxMtimeMs;
    } else {
      try { const st = fs.lstatSync(p); bytes += st.size;
            if (st.mtimeMs > maxMtimeMs) maxMtimeMs = st.mtimeMs; }
      catch { incomplete = true; /* unreadable entry: its bytes/mtimes are unproven */ }
    }
  }
  return { bytes, maxMtimeMs, incomplete };
}

// Tri-state git answer: true = some git-tracked file lives under dir
// (committed proof bytes, wherever they sit inside the tree); false =
// PROVEN untracked (dir sits outside a repo that demonstrably IS a repo —
// nothing can be tracked there by that repo's own law — or the repo's own
// index says so); 'unproven' = the git query itself failed (no git binary,
// not a repo, index lock, …) or the named repoRoot is not a git root at
// all. A failed query is NEVER read as "no tracked bytes" — that fail-open
// leg is exactly what the wave-B review reproduced (retention-probe.mjs: a
// one-second-old tree reclaimed with an unproved Git state).
function gitTrackedFiles(repoRoot, dir) {
  const rel = path.relative(repoRoot, dir);
  if (!rel || rel.startsWith('..') || path.isAbsolute(rel))
    return fs.existsSync(path.join(repoRoot, '.git')) ? false : 'unproven';
  try {
    return execFileSync('git', ['-C', repoRoot, 'ls-files', '--', rel + '/'],
      { encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] }).trim().length > 0;
  } catch { return 'unproven'; }
}

// The terminality of a tree's manifest.json, as the sweep must see it:
// the driver writes manifest.json LAST and immutable (0444, writeImmutable
// below) as the record {schema:'proof-harness/1', …, captures:[…], repro} —
// see the manifest construction at the end of the capture flow. Returns:
//   'absent'     — never written (crash before sealing)
//   'sealed'     — parses AND carries the terminal shape: this IS terminal proof
//   'corrupt'    — readable but not the terminal record (write torn mid-crash,
//                 truncated, foreign file): proves NOTHING; the tree falls
//                 to the unsealed evidence law (grace + dead supervisors)
//   'unreadable' — present but the read itself failed: provenance unknown,
//                 kept outright
function manifestTerminality(dir) {
  let raw;
  try { raw = fs.readFileSync(path.join(dir, 'manifest.json'), 'utf8'); }
  catch (e) { return e && e.code === 'ENOENT' ? 'absent' : 'unreadable'; }
  try {
    const m = JSON.parse(raw);
    if (m && typeof m === 'object' && !Array.isArray(m)
        && typeof m.schema === 'string' && m.schema.startsWith('proof-harness/')
        && Array.isArray(m.captures)) return 'sealed';
    return 'corrupt';
  } catch { return 'corrupt'; }
}

// Concatenated text of every COMMITTED manifest.json under the repo's
// captured/ dir (and any disk-side manifest of an out-of-repo proof tree):
// a bench dir whose name appears there is referenced proof, never scratch.
// Returns {text, proven}. FAIL CLOSED: if any manifest the scan could name
// was unenumerable or unreadable, proven=false — an incomplete reference set
// cannot prove ABSENCE of a reference, and the sweep then keeps every tree
// it planned to touch.
function committedManifestText(repoRoot, proofRoot) {
  const files = [];
  let proven = fs.existsSync(path.join(repoRoot, '.git')); // not a git root: the committed set is unproven
  try {
    const rel = path.relative(repoRoot, path.join(HERE, 'captured'));
    if (rel && !rel.startsWith('..') && !path.isAbsolute(rel)) {
      for (const f of execFileSync('git', ['-C', repoRoot, 'ls-files', '--', rel],
          { encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] })
        .split('\n').filter(Boolean))
        if (f.endsWith('manifest.json')) files.push(path.join(repoRoot, f));
    }
  } catch { proven = false; /* git dead: the committed set is unproven */ }
  for (const root of [proofRoot]) {
    // proof trees outside the repo carry no index; scan disk one level down
    let ents = [];
    try { ents = fs.readdirSync(root, { withFileTypes: true }); }
    catch { proven = false; continue; }
    for (const e of ents) {
      if (e.isFile() && e.name === 'manifest.json') files.push(path.join(root, e.name));
      else if (e.isDirectory()) {
        try { for (const f of fs.readdirSync(path.join(root, e.name), { withFileTypes: true }))
          if (f.isFile() && f.name === 'manifest.json')
            files.push(path.join(root, e.name, f.name)); }
        catch { proven = false; /* sibling unenumerable: its manifest unseen */ }
      }
    }
  }
  let text = '';
  for (const f of files) {
    try { text += fs.readFileSync(f, 'utf8') + '\n'; }
    catch { proven = false; /* enumerated but unreadable: reference text unseen */ }
  }
  return { text, proven };
}

// Terminality evidence for a tree the sweep plans to touch: every supervisor
// the harness spawned is recorded in the tree's own supervisors.json ({label,pid}, one
// writeFileSync per spawn) and every reaped child appends logs/<label>.exit.
// The Supervisor class spawns EVERY child detached (own pgid) and tears down
// by signalling -pgid, so the recorded pid is a process-GROUP identity: the
// ownership boundary is the group, never the wrapper pid alone.
// A tree whose supervisors.json names a pid that is still alive (kill(pid,0)
// ok, or EPERM = alive, owned by someone else) with no exit record has an
// ACTIVE supervisor — a parked gate-case bench idles on disk past any grace
// window by design, so mtime silence alone never proves it dead. A leader
// that reaps to ESRCH proves the same nothing: the wrapper can exit while
// its detached group still has living members (the teardown window between
// wrapper exit and descendant exit — field-proven by the 4fy recovery
// review, where exactly this shape selected a live tree for reclaim). So
// after leader ESRCH, or once the wrapper's exit record is present, the
// group itself must answer kill(-pid,0) with ESRCH before the supervisor
// leg counts as dead; a group probe that answers 0 (alive) or EPERM (alive,
// someone else's) — or any unexpected error (unproven) — keeps the tree.
// The check runs for SEALED trees too (4fy wave-B qualification): a live
// leader or a live group contradicts terminality no matter what manifest
// bytes exist, and an unreaped zombie means the spawner itself lives, which
// is liveness on its own.
// A missing supervisors.json means nothing was ever spawned — that only
// proves crash-before-first-spawn once the tree is quiet past the grace
// window; the boot window between the owned marker and the first supervisor
// record keeps mtimes fresh, so live-grace covers it (spec-pinned).
// An unparseable file fails CLOSED: we cannot prove the supervisors dead.
function supervisorsActive(dir) {
  const p = path.join(dir, 'supervisors.json');
  if (!fs.existsSync(p)) return false;
  let sup;
  try { sup = JSON.parse(fs.readFileSync(p, 'utf8')); } catch { return true; }
  if (!Array.isArray(sup)) return true; // malformed shape: fail closed
  for (const s of sup) {
    const pid = Number(s && s.pid);
    if (!Number.isInteger(pid) || pid <= 0) return true; // malformed: fail closed
    if (pid === 1) return true; // init is never a bench wrapper; kill(-1,·) is broadcast
    let exited = false;
    try { exited = fs.existsSync(path.join(dir, 'logs', `${s.label}.exit`)); }
    catch { /* unreadable dir: treat as no exit record */ }
    if (!exited) {
      try { process.kill(pid, 0); return true; }
      catch (e) { if (e && e.code === 'EPERM') return true; /* ESRCH: wrapper reaped */ }
    }
    // Wrapper dead (ESRCH or recorded .exit) says NOTHING about the detached
    // group: probe it. Only ESRCH proves group death; anything else — alive,
    // EPERM, an unexpected error — fails CLOSED and keeps the tree.
    try { process.kill(-pid, 0); return true; }
    catch (e) { if (!e || e.code !== 'ESRCH') return true; /* ESRCH: group dead */ }
  }
  return false;
}

// The retention law itself (header comment above is the contract). Plans AND
// reclaims direct children of proofRoot. FAIL CLOSED throughout: an owned
// tree dies only when non-tracking, scan quietness, terminal-or-abandoned
// provenance, supervisor death and unreferencedness are each PROVEN; any
// uncertain leg keeps the tree. NEVER deletes an unowned, tracked,
// git-query-unproven, scan-incomplete, live (fresh writes inside graceMs,
// or a recorded supervisor pid without its exit record — sealed trees
// included), manifest-unreadable, or committed-manifest-referenced tree
// (reference-set-unproven included), nor an uncommitted-but-SEALED (valid
// terminal manifest) custom-named dir (pending proof — deleting it would
// delete bytes, which retention must never do). A corrupt manifest is NOT
// sealed: it never bypasses the grace window and never freezes an otherwise
// proved-abandoned tree. runStartMs/nowMs/graceMs are injected so the
// fake-tree spec is deterministic; dryRun plans without touching disk.
// Returns {reclaimed:[{dir,mib,reason}], kept:[{dir, reason}]}; per-dir
// errors demote that dir to kept, never to a crash. `exclude` names ONE
// path (resolved) the sweep must skip outright — the driver's own requested
// --out, which the caller rotates right after this sweep: it is not a
// retention subject, and reclaiming it would destroy the prior attempt's
// bytes before the rotation could archive them (wave-H review, the
// ce2780fd regression pinned by the retry control in
// tests/test_bench_retention_4fy.mjs).
export function planBenchRetention({ proofRoot, runStartMs, nowMs = Date.now(),
    graceMs = 600_000, repoRoot = REPO, dryRun = false, exclude = null } = {}) {
  const reclaimed = [], kept = [];
  const excluded = exclude === null ? null : path.resolve(exclude);
  let ents = [];
  try { ents = fs.readdirSync(proofRoot, { withFileTypes: true }); }
  catch { return { reclaimed, kept }; }
  const refs = committedManifestText(repoRoot, proofRoot);
  for (const ent of ents) {
    if (!ent.isDirectory()) continue;
    const dir = path.join(proofRoot, ent.name);
    if (excluded !== null && path.resolve(dir) === excluded) continue;
    try {
      if (!fs.existsSync(path.join(dir, '.ui2-proof-owned')))
        { kept.push({ dir, reason: 'unowned' }); continue; }
      if (fs.existsSync(path.join(dir, '.owner-held'))
          || fs.existsSync(path.join(dir, 'OWNER_HELD')))
        { kept.push({ dir, reason: 'owner-held' }); continue; }
      // --keep is a durable operator instruction, independent of whether
      // the recorded supervisor process group has since exited.
      if (fs.existsSync(path.join(dir, 'logs', 'KEEP.txt')))
        { kept.push({ dir, reason: 'explicit-keep' }); continue; }
      const tracked = gitTrackedFiles(repoRoot, dir);
      if (tracked === 'unproven')
        { kept.push({ dir, reason: 'git-unproven' }); continue; }
      if (tracked)
        { kept.push({ dir, reason: 'committed-proof' }); continue; }
      const scan = treeScan(dir);
      if (scan.incomplete)
        { kept.push({ dir, reason: 'scan-incomplete' }); continue; }
      const manifest = manifestTerminality(dir);
      if (manifest === 'unreadable')
        { kept.push({ dir, reason: 'manifest-unreadable' }); continue; }
      if (scan.maxMtimeMs >= runStartMs)
        { kept.push({ dir, reason: 'younger-than-run' }); continue; }
      const sealed = manifest === 'sealed';
      if (!sealed && nowMs - scan.maxMtimeMs < graceMs)
        { kept.push({ dir, reason: 'live-grace' }); continue; }
      if (supervisorsActive(dir))
        { kept.push({ dir, reason: 'active-supervisor' }); continue; }
      if (!refs.proven)
        { kept.push({ dir, reason: 'manifest-set-unproven' }); continue; }
      if (refs.text.includes(ent.name))
        { kept.push({ dir, reason: 'referenced-by-committed-manifest' }); continue; }
      const rotation = ent.name.includes('.stale-') || ent.name.includes('abandoned-');
      const scratch = ent.name.startsWith('run-');
      if (!rotation && !scratch && sealed)
        { kept.push({ dir, reason: 'pending-proof-uncommitted' }); continue; }
      const mib = Math.round((scan.bytes / 1048576) * 10) / 10;
      if (!dryRun) fs.rmSync(dir, { recursive: true, force: true });
      reclaimed.push({ dir, mib,
        reason: rotation ? 'rotation' : scratch ? 'scratch' : 'dead-attempt' });
    } catch (e) {
      kept.push({ dir, reason: `retention-error:${String(e && e.message).slice(0, 80)}` });
    }
  }
  return { reclaimed, kept };
}

// exit codes (documented above; tests assert them)
const EX = { usage: 2, notImplemented: 3, preflight: 4, boot: 5, api: 6, capture: 7, teardown: 8 };
class Bail extends Error { constructor(code, msg) { super(msg); this.code = code; } }
const die = (code, msg) => { throw new Bail(code, msg); };

// -- Record-page style identity (baseline shots 04/05) ------------------------
// The record-page proof is the hoisted <style> ONLY WorkflowsPage mounts, and
// that element now identifies itself by a CONTENT DIGEST href over the full
// emitted bytes (plugin.js stylesheet-identity block; the hand-bumped
// `hermes-workflows.3.css` counter is retired). The expected identity is read
// off the STAGED plugin bytes themselves — same stub-SDK module load as
// tests/ship20-style-identity.mjs — so this harness owns no copy of the
// vocabulary or the digest: any token/keyframe edit in the plugin re-versions
// the emission and re-binds this lookup automatically. No compat shim, no
// runtime CSS, no build deps, no second token source.
export async function emittedRecordStyle(pluginSource) {
  const stubSdk = `
const atom = v => { let x = v; return { get: () => x, set: n => { x = n } } }
export { atom }
export const atom0 = atom
export const Badge = 'Badge', Button = 'Button', cn = (...a) => a.filter(Boolean).join(' ')
export const Codicon = 'Codicon', EmptyState = 'EmptyState', ScrollArea = 'ScrollArea'
export const StatusDot = 'StatusDot', PanelListRow = 'PanelListRow', PanelPill = 'PanelPill'
export const PanelSectionLabel = 'PanelSectionLabel'
export const atoms = { focusedSessionId: atom(''), focusedStoredSessionId: atom('') }
export const host = { state: atoms, navigate: () => {}, notify: () => {} }
export const ROUTES_AREA = 'routes', PANES_AREA = 'panes', TRANSCRIPT_DIRECTIVE_AREA = 'transcript.directives'
export const COMPOSER_AREAS = { top: 'composer.top' }
export const Tip = 'Tip'
export const SIDEBAR_NAV_AREA = 'sidebar.nav', STATUSBAR_AREAS = { left: 'statusBar.left', right: 'statusBar.right' }
export const queries = { list: { runs: [] }, run: null }
export const useMutation = () => ({ isPending: false, mutate: () => {} })
export const useQuery = q => (Array.isArray(q.queryKey) && q.queryKey[1] === 'run'
  ? { data: queries.run, error: null }
  : { data: queries.list, error: null })
export const useQueryClient = () => ({ invalidateQueries: () => {} })
export const useValue = a => (a && typeof a.get === 'function' ? a.get() : null)
export const ctxRestStub = () => Promise.reject(new Error('no backend in test'))
`
  const stubReact = `
export const useEffect = () => {}, useId = () => 't-0', useRef = () => ({ current: null }), useState = i => [typeof i === 'function' ? i() : i, () => {}]
export default { useEffect, useId, useRef, useState }
`
  const stubJsx = `
export const jsx = (type, props, key) => ({ type, props: props || {}, key })
export const jsxs = jsx
export const Fragment = 'Fragment'
`
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ui2-proof-style-'));
  try {
    const f = (name, text) => { const p = path.join(tmp, name); fs.writeFileSync(p, text); return pathToFileURL(p).href; };
    const sdkHref = f('sdk-stub.mjs', stubSdk);
    const reactHref = f('react-stub.mjs', stubReact);
    const jsxHref = f('jsx-stub.mjs', stubJsx);
    const modHref = f('plugin-under-test.mjs', pluginSource
      .replaceAll("'@hermes/plugin-sdk'", JSON.stringify(sdkHref))
      .replaceAll("'react'", JSON.stringify(reactHref))
      .replaceAll("'react/jsx-runtime'", JSON.stringify(jsxHref)));
    let mod;
    try { mod = await import(modHref); }
    catch (e) { die(EX.preflight, `staged plugin failed to evaluate for style identity: ${String(e && e.message || e).slice(0, 200)}`); }
    let el;
    try { el = mod.PolishStyles(); }
    catch (e) { die(EX.preflight, `staged plugin has no mountable PolishStyles: ${String(e && e.message || e).slice(0, 200)}`); }
    // RC11 parity lap: the digest identity rides data-href — a style with a
    // real href is a LINKED sheet whose children Chromium never parses (the
    // poisoned-sheet root cause); the data-* attribute keeps identity without
    // the link semantics.
    const identity = { 'data-plugin': el?.props?.['data-plugin'], 'data-href': el?.props?.['data-href'] };
    if (el?.type !== 'style' || typeof identity['data-plugin'] !== 'string'
        || !/^[\w-]+\.\d+\.css$/.test(String(identity['data-href']))) {
      die(EX.preflight, `staged plugin does not emit a digest style identity, got ${JSON.stringify(identity)}`);
    }
    return identity;
  } finally {
    fs.rmSync(tmp, { recursive: true, force: true });
  }
}

// The page-side lookup as ONE expression string for cdp.evl: existence of a
// <style> carrying BOTH identity attributes of the emitted element, matched by
// exact attribute equality — the digest value is interpolated as data, and a
// stale hand-bumped or unrelated sheet can never satisfy it.
export function recordStyleProbe(style) {
  return `(() => { const p = ${JSON.stringify(style['data-plugin'])}; const h = ${JSON.stringify(style['data-href'])};` +
    ` return !!Array.from(document.querySelectorAll('style')).find(s =>` +
    ` s.getAttribute('data-plugin') === p && s.getAttribute('data-href') === h); })()`;
}

// The FULL record-page proof as ONE expression, evaluated against ONE DOM
// snapshot: the emitted sheet (identity from the STAGED plugin bytes) AND an
// element stamped [data-graph-run] with the exact seeded run id — the id
// plugin.js GraphView stamps from the read model's answer for runQuery(id),
// never from a click label. Sheet presence alone is only a stylesheet-presence
// predicate: a WRONG run wearing the right sheet passes it. The join is what
// makes "record page for <seeded row>" a true statement before the shot.
export function recordPageProbe(style, runId) {
  return `(() => { const sheet = ${recordStyleProbe(style)}; const id = ${JSON.stringify(runId)};` +
    ` return sheet && Array.from(document.querySelectorAll('[data-graph-run]'))` +
    `.some(e => e.getAttribute('data-graph-run') === id); })()`;
}

async function portFree(port) {
  const net = await import('node:net');
  return new Promise(res => {
    const srv = net.createServer();
    srv.once('error', () => res(false));
    srv.once('listening', () => srv.close(() => res(true)));
    srv.listen(port, '127.0.0.1');
  });
}

// -- CDP core: port of the proven wfqa.mjs attach/trusted-input primitives,
//    with the renderer-port filter parameterized (wfqa hard-codes 5174).
async function connectCdp(port, rendererPort, timeoutMs = 90_000) {
  const t0 = Date.now();
  let ws = null;
  for (;;) {
    try {
      const list = await (await fetch(`http://127.0.0.1:${port}/json`)).json();
      const page = list.find(t => t.type === 'page' && t.url.includes(`:${rendererPort}`));
      if (page) {
        ws = new WebSocket(page.webSocketDebuggerUrl);
        await new Promise((res, rej) => { ws.onopen = res; ws.onerror = rej; });
        break;
      }
    } catch { /* backend not up yet */ }
    if (Date.now() - t0 > timeoutMs) die(EX.boot, `no CDP page target for renderer :${rendererPort} within ${timeoutMs}ms`);
    await sleep(500);
  }
  let id = 0;
  const pend = new Map();
  const bind = () => {
    ws.onmessage = e => {
      const m = JSON.parse(e.data);
      if (m.id && pend.has(m.id)) { pend.get(m.id)(m); pend.delete(m.id); }
    };
    // A dropped socket must REJECT its in-flight calls, not leave them hung:
    // the navigation-class message lets send()'s reattach loop decide.
    ws.onclose = () => {
      const gone = { error: { code: -32001, message: 'WebSocket is not open: target closed' } };
      const waiting = [...pend.entries()];
      pend.clear();
      for (const [, settle] of waiting) settle(gone);
    };
  };
  bind();
  // Field-proven (pair run, try3): throwing INSIDE the resolve callback
  // escapes through the event dispatcher as an uncaughtException — the
  // process dies and send()'s catch never sees the -32000. Reject instead;
  // the navigation-retry law below then actually governs the outcome.
  const rawSend = (method, params = {}) => new Promise((res, rej) => {
    const i = ++id;
    pend.set(i, m => { if (m.error) rej(new Error(`${method}: ${JSON.stringify(m.error).slice(0, 300)}`)); else res(m.result); });
    try { ws.send(JSON.stringify({ id: i, method, params })); }
    catch (e) { pend.delete(i); rej(new Error(`${method}: ${String(e?.message || e)}`)); }
  });
  // Field-proven (pair run, try2/3): the renderer can full-reload under us
  // (vite reload / app-init navigation) exactly between attach and eval —
  // one -32000 'Inspected target navigated or closed' killed the WHOLE run
  // via an uncaught rejection. The navigation class is transient: re-attach
  // to the fresh page target and retry, bounded, before giving up.
  const NAV_TRANSIENT = /navigated or closed|target closed|Cannot find context/i;
  const reattach = async () => {
    const list = await (await fetch(`http://127.0.0.1:${port}/json`)).json();
    const page = list.find(t => t.type === 'page' && t.url.includes(`:${rendererPort}`));
    if (!page) throw new Error('reattach: no page target yet');
    const nws = new WebSocket(page.webSocketDebuggerUrl);
    await new Promise((res, rej) => { nws.onopen = res; nws.onerror = rej; });
    // Detach the dying socket's handlers BEFORE close: its async onclose must
    // not fire against the shared pend map after the new socket started using it.
    try { ws.onmessage = ws.onclose = null; ws.close(); } catch { /* already dead */ }
    ws = nws;
    pend.clear();
    bind();
    await rawSend('Page.enable').catch(() => { /* auto-enable builds */ });
  };
  const send = async (method, params = {}) => {
    for (let attempt = 0; ; attempt++) {
      try { return await rawSend(method, params); }
      catch (e) {
        if (!NAV_TRANSIENT.test(String(e?.message)) || attempt >= 3) throw e;
        await sleep(600 * (attempt + 1));
        await reattach().catch(() => { /* target storm; loop retries */ });
        if (attempt >= 3) throw e;
      }
    }
  };
  await send('Page.enable').catch(() => { /* most builds auto-enable; reload/shot prove it anyway */ });
  // Paint truth (field-proven 2026-11-24): an occluded/background window stops
  // compositing and Page.captureScreenshot returns a black frame even though
  // the DOM is fully live — a black diagnostic shot once masked a mounted,
  // fetching plugin. Activating the target makes shots reflect what a human
  // would see. Best-effort: headless-ish builds reject it.
  await send('Page.bringToFront').catch(() => { /* unsupported on this target */ });
  const evl = async expr => {
    const r = await send('Runtime.evaluate', { expression: expr, returnByValue: true, awaitPromise: true });
    if (r.exceptionDetails) {
      die(EX.api, 'page eval threw: ' + JSON.stringify(r.exceptionDetails.exception?.description || r.exceptionDetails.text).slice(0, 400));
    }
    return r.result.value;
  };
  return { ws, send, evl };
}

// Locator JS: finds the DEEPEST visible element whose trimmed text contains
// `needle` (or the first, when `nth` given). `region` (field-proven overlay
// lesson: a full-window CONNECTING overlay paints OVER the chrome, so
// innerText/global hits can pass while the real target is occluded):
// {xMin, yMin, bottomMargin} restricts hits to the main content column,
// excluding the sidebar (x) and the tray strip (bottom).
function locateJS(needle, { exact = false, nth = null, ci = false, region = null } = {}) {
  return `(async () => {
    const needle = ${JSON.stringify(needle)}, exact = ${exact}, ci = ${ci};
    const region = ${JSON.stringify(region)};
    const nodes = [...document.querySelectorAll('div,button,a,span,li,td')];
    const norm = t => ci ? t.toLowerCase() : t;
    const hits = nodes.filter(n => {
      const t = norm((n.innerText || n.textContent || '').trim());
      if (t.length > 400 && !exact) return false;
      if (exact ? t.split('·')[0].trim() === norm(needle) : t.includes(norm(needle))) {
        const r = n.getBoundingClientRect();
        if (!(r.width > 0 && r.height > 0)) return false;
        if (region) {
          if (r.x + r.width < (region.xMin ?? 0)) return false;
          if (r.y < (region.yMin ?? 0)) return false;
          if (r.y + r.height > innerHeight - (region.bottomMargin ?? 0)) return false;
        }
        return true;
      }
      return false;
    });
    if (!hits.length) return { err: 'no-match' };
    // deepest = a hit that contains no other hit (leaf text row)
    const leaf = hits.find(h => !hits.some(o => o !== h && h.contains(o))) ?? hits[0];
    const el = ${nth === null ? 'leaf' : `hits[${nth}]`};
    el.scrollIntoView({ block: 'center', inline: 'center' });
    await new Promise(r => setTimeout(r, 120)); // settle: re-probe after scroll (skill law)
    const r = el.getBoundingClientRect();
    const out = { x: r.x + r.width / 2, y: r.y + r.height / 2, w: r.width, h: r.height,
             rect: { x: r.x, y: r.y, width: r.width, height: r.height },
             text: (el.innerText || el.textContent || '').slice(0, 80) };
    ${region ? `
    // Occlusion truth test: trusted input lands on document.elementFromPoint
    // — a hit hidden under an overlay is NOT on the rendered page.
    const top = document.elementFromPoint(out.x, out.y);
    if (!top || !(el.contains(top) || top.contains(el)))
      return { err: 'occluded', over: (top && (top.innerText || top.textContent) || '').trim().slice(0, 60) };` : ''}
    return out;
  })()`;
}

// Rect probe on the upstream region-aware locator (gate case bd_2026-11-13-qri):
// same deepest-leaf rule, returns the bounding rect (null when not on the
// rendered page) for clip-sized shots.
async function rectOf(cdp, needle, opts = {}) {
  const pt = await cdp.evl(locateJS(needle, opts));
  return pt && !pt.err ? pt.rect : null;
}

// locateClickPoint is the locator probe WITHOUT the dispatch — the coverage
// case needs the row's rect for a clipped shot BEFORE the click navigates
// away (bd_2026-11-13-yjp). Occluded retries once, then dies honest.
async function locateClickPoint(cdp, needle, opts = {}) {
  let pt = await cdp.evl(locateJS(needle, opts));
  if (pt.err === 'occluded') { await sleep(1500); pt = await cdp.evl(locateJS(needle, opts)); }
  if (pt.err) die(EX.capture, `click target not found on rendered page: ${JSON.stringify(needle)} (${pt.err}${pt.over ? ` over: ${JSON.stringify(pt.over)}` : ''})`);
  return pt;
}

// Trusted input (real pipeline, per skill): moved -> pressed -> released at
// the element's rect center.
async function trustedClick(cdp, needle, opts = {}) {
  const pt = await locateClickPoint(cdp, needle, opts);
  await cdp.send('Input.dispatchMouseEvent', { type: 'mouseMoved', x: pt.x, y: pt.y });
  await cdp.send('Input.dispatchMouseEvent', { type: 'mousePressed', x: pt.x, y: pt.y, button: 'left', clickCount: 1, buttons: 1 });
  await cdp.send('Input.dispatchMouseEvent', { type: 'mouseReleased', x: pt.x, y: pt.y, button: 'left', clickCount: 1, buttons: 0 });
  return pt;
}

// -- CDP Fetch-domain transport mock (bd_2026-11-13-yjp, coverage case) ------
// Manufactures loading / error / partial-fetch conditions ON THE REAL SURFACE:
// renderer, plugin, react-query loop and backend stay the actual code — only
// the network edge lies (stall, fail, or a short-page fulfill), so every frame
// captured behind a rule is the app's OWN honest state, never a fake DOM.
// Rules are evaluated in order against the paused request URL; a request that
// matches no rule simply continues (mock mounted, traffic untouched). The
// listener rides the raw ws (the gate case used the same trick before app
// b9b36c9 moved plugin REST onto the IPC bridge — gate now uses the door's
// bench knobs instead): the
// coverage path never closes/reconnects the session it armed (a reattach
// re-arms a fresh mock instead — see armMock at every reconnect site).
const urlGlob = p => {
  const re = new RegExp('^' + String(p).split('*').map(s => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('.*') + '$');
  return u => re.test(u);
};
async function mockRuns(cdp) {
  let rules = [];
  const paused = new Map(); // requestId -> url while stalled (continued on release)
  cdp.ws.addEventListener('message', e => {
    let m; try { m = JSON.parse(e.data); } catch { return; }
    if (m.method !== 'Fetch.requestPaused') return;
    const ev = m.params;
    const url = ev.request.url;
    const rule = rules.find(r => r.g(url));
    if (rule && rule.action === 'stall') { paused.set(ev.requestId, url); return; }
    paused.delete(ev.requestId);
    if (rule && rule.action === 'fail')
      cdp.send('Fetch.failRequest', { requestId: ev.requestId, errorReason: 'Failed' }).catch(() => {});
    else if (rule && rule.action === 'fulfill')
      cdp.send('Fetch.fulfillRequest', {
        requestId: ev.requestId, responseCode: 200,
        responseHeaders: [{ name: 'content-type', value: 'application/json' }],
        body: Buffer.from(String(rule.body)).toString('base64')
      }).catch(() => {});
    else cdp.send('Fetch.continueRequest', { requestId: ev.requestId }).catch(() => {});
  });
  await cdp.send('Fetch.enable', { patterns: [{ urlPattern: '*workflows/runs*', requestStage: 'Request' }] });
  return {
    setRules(rs) { rules = rs.map(r => ({ ...r, g: urlGlob(r.urlPattern) })); },
    releaseStalled() {
      for (const rid of paused.keys()) cdp.send('Fetch.continueRequest', { requestId: rid }).catch(() => {});
      paused.clear();
      rules = [];
    },
    async off() {
      for (const rid of paused.keys()) cdp.send('Fetch.continueRequest', { requestId: rid }).catch(() => {});
      paused.clear(); rules = [];
      try { await cdp.send('Fetch.disable'); } catch { /* disable resumes held traffic; best-effort */ }
    }
  };
}

// The app paints a full-window CONNECTING splash over the chrome until its
// gateway WS attaches; input and screenshots are the SPLASH underneath it.
// Wait for the splash to actually clear (viewport center no longer splash text).
async function waitConnected(cdp, ms = 90_000) {
  const t0 = Date.now();
  for (;;) {
    const clear = await cdp.evl(`(() => {
      const el = document.elementFromPoint(Math.floor(innerWidth/2), Math.floor(innerHeight/2));
      const t = ((el && (el.innerText || el.textContent)) || '').trim().toLowerCase();
      // The boot-failure modal replaces the splash center; treat it as NOT
      // connected (field-proven: 'Hermes couldn't start' while the backend
      // installs deps) — waiting beats clicking blind through it.
      const modal = document.body.innerText.includes("couldn't start");
      return !modal && t.length > 0 && !t.includes('connecting') && !t.includes('loading');
    })()`);
    if (clear) return Date.now() - t0;
    if (Date.now() - t0 > ms) die(EX.api, 'app never attached to its backend: viewport center still shows the CONNECTING splash or the boot-failure modal');
    await sleep(600);
  }
}

// Field-proven bench lesson: the app's gateway ensure can lose the shared
// install.lock race when several benches boot at once -> "Hermes couldn't
// start" modal covers the chrome. The modal's Retry button re-runs that
// exact ensure; bounded re-tries turn a transient lock collision into a
// slow boot, never a red proof.
let retryGateBudget = 4;
async function retryGateIfModal(cdp) {
  if (retryGateBudget <= 0) return false;
  const modal = await cdp.evl(`(() => {
    const t = (document.body && document.body.innerText || '').toLowerCase();
    return t.includes("hermes couldn't start") ? 1 : 0;
  })()`).catch(() => 0);
  if (!modal) return false;
  retryGateBudget--;
  try { await trustedClick(cdp, 'Retry', { exact: true }); } catch { /* modal re-rendering */ }
  return true;
}

async function waitPainted(cdp, ms = 20_000) {
  const t0 = Date.now();
  for (;;) {
    const n = await cdp.evl(`document.body ? document.body.innerText.length : 0`);
    if (n > 40) return n;
    if (Date.now() - t0 > ms) die(EX.boot, 'renderer never painted a page (empty document)');
    await sleep(400);
  }
}

async function waitText(cdp, needle, ms = 30_000) {
  const t0 = Date.now();
  for (;;) {
    // a reload in flight (Retry after the startup modal) is 'not yet seen',
    // not a fatal: keep polling until the wall.
    const seen = await cdp.evl(`document.body.innerText.includes(${JSON.stringify(needle)})`).catch(() => false);
    if (seen) return Date.now() - t0;
    if (Date.now() - t0 > ms) die(EX.api, `never rendered on the real app: ${JSON.stringify(needle)} (within ${ms}ms)`);
    await sleep(400);
  }
}

async function shoot(cdp, outDir, name, clipRect = null, contentText = null) {
  const params = { format: 'png' };
  if (clipRect) {
    params.clip = { x: Math.max(0, clipRect.x), y: Math.max(0, clipRect.y),
                    width: Math.max(1, clipRect.width), height: Math.max(1, clipRect.height), scale: 1 };
  }
  const r = await cdp.send('Page.captureScreenshot', params);
  const buf = Buffer.from(r.data, 'base64');
  const file = path.join(outDir, 'captures', name);
  writeImmutable(file, buf);
  const ok = buf.length > 4096 && buf[0] === 0x89 && buf[1] === 0x50 && buf[2] === 0x4e && buf[3] === 0x47;
  if (!ok) die(EX.capture, `empty/suspicious PNG (need >4096B + magic): ${name} (${buf.length}B)`);
  const rec = { file: path.relative(outDir, file), bytes: buf.length, sha256: sha256(file),
           clip: clipRect ? 'element' : 'viewport', reviewed: false };
  if (contentText !== null) {
    const masked = maskVolatile(contentText, CAPTURE_LITERALS) + '\n';
    const cfile = path.join(outDir, 'contents', name.replace(/\.png$/, '.txt'));
    fs.mkdirSync(path.dirname(cfile), { recursive: true });
    writeImmutable(cfile, masked);
    const nontrivial = masked.replace(/\n+/g, '').length >= 40;
    if (!nontrivial) die(EX.capture, `content layer trivial (masked text < 40 chars): ${name}`);
    rec.content_file = path.relative(outDir, cfile);
    rec.content_sha256 = sha256(cfile);
  }
  return rec;
}

// -- owned process supervision: spawn detached (own pgid); teardown kills the
//    group, then scans survivors by THIS bench's --user-data-dir path only.
class Supervisor {
  constructor(outDir) { this.outDir = outDir; this.children = []; this.killed = false; }
  start(label, cmd, args, opts) {
    const log = fs.openSync(path.join(this.outDir, 'logs', `${label}.log`), 'a');
    const child = spawn(cmd, args, { detached: true, stdio: ['ignore', log, log], ...opts });
    child.on('exit', code => {
      fs.appendFileSync(path.join(this.outDir, 'logs', `${label}.exit`), `${Date.now()} code=${code ?? 'signal'}\n`);
    });
    this.children.push({ label, pid: child.pid });
    fs.writeFileSync(path.join(this.outDir, 'supervisors.json'),
      JSON.stringify(this.children, null, 2) + '\n');
    return child;
  }
  ownedUserData() { return this._ownedUserData || null; }
  async teardown() {
    if (this.killed) return;
    this.killed = true;
    const survivorsReport = [];
    for (const { pid } of this.children) {
      try { process.kill(-pid, 'SIGTERM'); } catch { /* already gone */ }
    }
    await sleep(2000);
    for (const { pid } of this.children) {
      try { process.kill(-pid, 'SIGKILL'); } catch { /* already dead */ }
    }
    // Survivor scan is PATH-scoped to this bench's owned dirs only — never a
    // broad electron pattern (cleanup law: kill only the owned supervisor +
    // Electron tree; other benches and the user's app stay untouched).
    if (this._ownedUserData) {
      for (const needle of [this._ownedUserData, `--user-data-dir=${this._ownedUserData}`,
                            this._viteMarker || '@@@never@@@']) {
        if (needle === '@@@never@@@') continue;
        try {
          const out = execFileSync('/bin/ps', ['-Ao', 'pid,command'], { encoding: 'utf8' });
          for (const line of out.split('\n')) {
            const m = line.match(/^\s*(\d+)\s+(.*)$/);
            if (m && Number(m[1]) !== process.pid && line.includes(needle) &&
                !line.includes(' grep')) {
              try { process.kill(Number(m[1]), 'SIGKILL'); } catch { /* raced away */ }
              survivorsReport.push({ pid: Number(m[1]), needle, line: m[2].slice(0, 200) });
            }
          }
        } catch { /* ps failed; the group kill above still stands */ }
      }
    }
    this.survivors = survivorsReport;
  }
}

function readConfigValue(hermesBin, key, env, profile = null) {
  // `hermes config get` exits 0 printing the value; a missing key prints a
  // "not set" notice. Presence probe stays honest via --json parse, else null.
  try {
    const out = execFileSync(hermesBin,
      [...(profile ? ['--profile', profile] : []), 'config', 'get', key, '--json'], { encoding: 'utf8', env });
    return JSON.parse(out);
  } catch { return null; }
}

function writeConfig(hermesBin, kv, env, profile = null) {
  execFileSync(hermesBin,
    [...(profile ? ['--profile', profile] : []), 'config', 'set', '--force', ...kv], { encoding: 'utf8', env });
}
function unsetConfig(hermesBin, key, env, profile = null) {
  try {
    execFileSync(hermesBin,
      [...(profile ? ['--profile', profile] : []), 'config', 'unset', key], { encoding: 'utf8', env });
  } catch { /* best-effort revert */ }
}

// RC ch4 graph-grammar measurement: pick the widest route-group svg and read
// its projected identity counts + STRICT crossings off the RENDERED geometry
// (bezier-sampled polylines; edges sharing an endpoint can never count as a
// crossing). The crossing number is a count of THIS geometry — never a
// transplanted constant.
async function measureGraphSvg(cdp, minGroups, opts = {}) {
  const m = await cdp.evl(`(() => {
    const svg = [...document.querySelectorAll('svg')]
      .filter(s => s.querySelectorAll('g').length >= ${minGroups})
      .sort((a, b) => b.querySelectorAll('g').length - a.querySelectorAll('g').length)[0]
    if (!svg) return { err: 'no svg with >= ${minGroups} route groups' }
    const gs = [...svg.querySelectorAll('g')]
    const flat = d => {
      const t = d.match(/[A-Za-z]|-?\\d+(?:\\.\\d+)?(?:e[+-]?\\d+)?/g), out = []
      let i = 0, x = 0, y = 0
      while (i < t.length) {
        const op = t[i++], ax = x, ay = y
        if (op === 'M') { x = +t[i++]; y = +t[i++]; out.push([x, y]); continue }
        if (op === 'C') {
          const bx = +t[i++], by = +t[i++], cx = +t[i++], cy = +t[i++]; x = +t[i++]; y = +t[i++]
          for (let j = 1; j <= 200; j++) { const s = j / 200, u = 1 - s
            out.push([u*u*u*ax + 3*u*u*s*bx + 3*u*s*s*cx + s*s*s*x, u*u*u*ay + 3*u*u*s*by + 3*u*s*s*cy + s*s*s*y]) }
          continue
        }
        if (op === 'H') x = +t[i++]; else if (op === 'V') y = +t[i++]; else if (op === 'L') { x = +t[i++]; y = +t[i++] }
        else break
        for (let j = 1; j <= 200; j++) out.push([ax + (x - ax) * j / 200, ay + (y - ay) * j / 200])
      }
      return out
    }
    const seg = (p1, p2, p3, p4) => {
      const d = (p2[0]-p1[0])*(p4[1]-p3[1]) - (p2[1]-p1[1])*(p4[0]-p3[0]); if (!d) return false
      const t = ((p3[0]-p1[0])*(p4[1]-p3[1]) - (p3[1]-p1[1])*(p4[0]-p3[0])) / d
      const u = ((p3[0]-p1[0])*(p2[1]-p1[1]) - (p3[1]-p1[1])*(p2[0]-p1[0])) / d
      return t > 0 && t < 1 && u > 0 && u < 1
    }
    const curves = gs.map(g => ({ pts: flat(g.querySelector('path').getAttribute('d')) }))
    const ends = gs.map(g => {
      const m2 = (g.querySelector('title')?.textContent || '').match(/^([^ ]+) → ([^ ]+)/)
      return m2 ? { a: m2[1], b: m2[2] } : {}
    })
    let crossings = 0
    const pairs = []
    for (let i = 0; i < curves.length; i++) for (let j = i + 1; j < curves.length; j++) {
      if (ends[i].a === ends[j].a || ends[i].a === ends[j].b ||
          ends[i].b === ends[j].a || ends[i].b === ends[j].b) continue
      let hit = false
      for (let p = 0; p + 1 < curves[i].pts.length && !hit; p++)
        for (let q = 0; q + 1 < curves[j].pts.length && !hit; q++)
          if (seg(curves[i].pts[p], curves[i].pts[p+1], curves[j].pts[q], curves[j].pts[q+1])) hit = true
      if (hit) { crossings++; pairs.push([i, j]) }
    }
    // The svg is in the DOCUMENT, but only the SELECTED run's GraphView has
    // >= 14 route groups, so the count doubles as a selection proof.
    const hdr = document.body.innerText.match(/([A-Za-z0-9][A-Za-z0-9._-]{2,60})\s+(Finished|Running|Held|Failed|Interrupted|Stopped)/)
    return {
      detailTitle: hdr ? hdr[1] : null,
      routeGroups: gs.length,
      echoCircles: svg.querySelectorAll('circle').length,
      edgeTitles: gs.filter(g => g.querySelector('title')).length,
      crossings, pairs,
      projectedPills: [...document.querySelectorAll('[data-node]')].map(e => e.dataset.node),
      geometry: { innerWidth, innerHeight, dpr: devicePixelRatio },
    }
  })()`)
  if (m && m.err) {
    if (opts.dieOnErr === false) return m
    die(EX.api, `graph svg measurement failed: ${m.err}`)
  }
  return m
}

async function main() {
  const A = parseArgs(process.argv.slice(2));
  if (A.offlineBoundary && A.only) die(EX.usage, 'boundary mode captures no pixels: drop --only');
  const manifest = JSON.parse(fs.readFileSync(MANIFEST, 'utf8'));
  const known = Object.keys(manifest.cases);
  if (!Object.hasOwn(manifest.cases, A.caseName)) {
    die(EX.usage, `unknown case ${JSON.stringify(A.caseName)}; known cases: ${known.join(', ')} ` +
        `— a later bead ADDS a case (new test); it is not an existing command`);
  }
  const c = manifest.cases[A.caseName];
  const isCoverage = A.caseName === 'coverage';
  const unwired = (c.surfaces || []).filter(s => !manifest.surfaces_registry.includes(s))
        .concat(c.implemented === false ? c.surfaces : []);
  if (unwired.length && c.implemented === false) {
    console.error(`EXIT 3: case ${A.caseName} is a documented NEW TEST (not yet wired): surfaces ${unwired.join(',')}`);
    process.exit(EX.notImplemented);
  }
  if (unwired.length) {
    die(EX.notImplemented, `case ${A.caseName} names surfaces outside the driver's registry (${unwired.join(', ')}): they are NEW TESTS, add them to capture.mjs + surfaces_registry`);
  }
  if (!A.outDir) {
    A.outDir = path.join(HERE, 'captured',
      'run-' + new Date().toISOString().replace(/[-:]/g, '').replace(/\.\d+Z$/, 'Z'));
  }
  const surfacesFiltered = A.only
    ? (c.surfaces || []).filter(s => A.only.includes(s))
    : (c.surfaces || []);
  if (!surfacesFiltered.length) {
    die(EX.usage, `--only ${A.only.join(',')} selects nothing from case ${A.caseName} (case surfaces: ${(c.surfaces || []).join(', ')})`);
  }

  const appRepo = path.resolve(A.appRepo || process.env.UI2_PROOF_APP_REPO ||
    path.join(process.env.UI2_PROOF_HOME || path.join(os.homedir(), '.hermes'), 'hermes-agent'));
  const desktop = path.join(appRepo, 'apps', 'desktop');
  const pluginSrc = A.plugin || path.join(REPO, 'desktop', 'plugin.js');
  const hermesBin = A.hermesBin || process.env.UI2_PROOF_HERMES_BIN || 'hermes';

  const identity = {
    ts: new Date().toISOString(),
    case: A.caseName,
    plugin: { candidate: pluginSrc },
    app: { repo: appRepo },
    bench: { ports: { cdp: A.cdpPort, renderer: A.rendererPort } },
    boundary: { expected_run_ids: [] },
    seeds: {},
    config_touched: {},
  };

  // -- preflight (nonzero on any absent input — never a green no-op) --------
  if (!fs.existsSync(pluginSrc)) die(EX.preflight, `candidate plugin missing: ${pluginSrc}`);
  const pluginSha = sha256(pluginSrc);
  identity.plugin.sha256 = pluginSha;
  // The candidate is pinned to THIS repo's head (slice A: "against current
  // merged head" — after merging origin/main, repo_head IS the merge result).
  try {
    identity.candidate_head = execFileSync('git', ['-C', REPO, 'rev-parse', 'HEAD'], { encoding: 'utf8' }).trim();
  } catch { identity.candidate_head = 'unknown'; }
  try {
    identity.merge_base_origin_main = execFileSync('git', ['-C', REPO, 'merge-base', 'HEAD', 'origin/main'], { encoding: 'utf8' }).trim();
  } catch { identity.merge_base_origin_main = 'unknown'; }

  const plan = { case: A.caseName, surfaces: surfacesFiltered,
    only: A.only || null,
    seeds: (c.seeds || []).map(s => ({ name: s.name, kind: s.kind, method: s.method })),
    historical_snapshots: (c.historical_snapshots || []).map(s => s.name),
    plugin_sha256: pluginSha, ports: identity.bench.ports, out: A.outDir };
  if (A.plan) { console.log(JSON.stringify({ ok: true, mode: 'plan', plan }, null, 2)); return 0; }

  if (!fs.existsSync(desktop)) die(EX.preflight, `no apps/desktop in app repo ${appRepo} (read SETUP.md; --app-repo or UI2_PROOF_APP_REPO)`);
  // Load the app's intro-copy rotation pool: its headline/body lines mount
  // randomly on the empty-state card, so they are captured noise, not
  // content — masked as exact-line literals (see maskVolatile).
  try {
    for (const line of fs.readFileSync(path.join(desktop, 'src', 'components', 'chat', 'intro-copy.jsonl'), 'utf8').split('\n')) {
      if (!line.trim()) continue;
      const rec = JSON.parse(line);
      for (const f of ['headline', 'body']) if (typeof rec[f] === 'string') CAPTURE_LITERALS.push(rec[f]);
    }
  } catch { /* pool absent: intro lines simply stay unmasked (older app) */ }

  // -- offline boundary mode (bd_2026-11-13-l62) -----------------------------
  // --offline-seam: the registered-handler seam (bd_2026-11-13-s20-native-
  // driver). Same app-pin admission and ownership ceremony as the offline
  // boundary; runs the REAL registration block + handler (sliced from the
  // admitted app, types stripped) in a vm against a private loopback unix
  // socket responder, and writes joinable owner evidence (ledger.json, head
  // ui2-native-ledger/1) for the pinned observer to join — plus the app's own
  // first-terminal-reply log lines. Expected owner is bound from the
  // responder's launch line, read BEFORE any request; discovery is planted
  // before the first call and must never count as readiness.
  if (A.offlineSeam) {
    const expectedApp = {
      commit: A.expectAppCommit || APP_PIN.commit,
      tree: A.expectAppTree || APP_PIN.tree,
      from_cli: Boolean(A.expectAppCommit || A.expectAppTree),
    };
    const appPin = admitAppPin(appRepo, expectedApp, 'registered seam witness');
    identity.app = { ...appPin, dirty: appPin.dirty_entries, pin_admission: 'admitted',
                     expected: expectedApp, package_version: 'unknown(offline)',
                     electron: 'unknown(offline)' };
    identity.mode = 'offline-seam';
    const outDir = path.resolve(A.outDir);
    if (fs.existsSync(outDir) && fs.readdirSync(outDir).length &&
        !fs.existsSync(path.join(outDir, '.ui2-proof-owned')))
      die(EX.preflight, `--out ${outDir} is a non-empty foreign directory (no .ui2-proof-owned marker): the driver does not touch files it does not own`);
    if (fs.existsSync(outDir) && fs.readdirSync(outDir).length) {
      const archived = outDir + '.stale-' + Date.now();
      fs.renameSync(outDir, archived);
      console.log(`stale proof dir archived to ${archived}`);
    }
    fs.mkdirSync(path.join(outDir, 'boundaries'), { recursive: true });
    fs.writeFileSync(path.join(outDir, '.ui2-proof-owned'),
      'owned by ui2 proof harness (tests/proof-harness/capture.mjs)\n');
    const seam = await runRegisteredSeam({
      appRepo, outDir, appCommit: appPin.commit, scopeProfile: benchProfileName(outDir) });
    const P = []
    const p = (id, pass, detail) => { P.push({ id, pass: Boolean(pass), detail }); }
    const evIdx = n => seam.events.indexOf(n)
    const evLast = n => seam.events.lastIndexOf(n)
    const fd = seam.firstDial
    const firstInvokeIdx = seam.events.findIndex(e => e.startsWith('invoke-begin'))
    const row = (event, call, gen, ord) => seam.rows.find(r => r.event === event &&
      r.call_id === call && r.ensure_generation === gen && r.mint_ordinal === ord)
    const statusLines = seam.replyLines.filter(l => l.path === '/api/status')
    const runsLines = seam.replyLines.filter(l => l.path === '/api/plugins/hermes-workflows/runs')
    const HERMES_404 = '__hermesExpected404__'

    p('seam_registration_channels',
      ['hermes:api', 'hermes:connection', 'hermes:connection:for']
        .every(ch => seam.registeredChannels.includes(ch)) &&
      [fd.w4, fd.w5].every(w => Array.isArray(w.channels) &&
        ['hermes:api', 'hermes:connection', 'hermes:connection:for'].every(ch => w.channels.includes(ch))),
      `channels=${seam.registeredChannels.join(',')}; setupGatewayRequestPath registers ALL THREE channels ` +
      'in every world (marker-off included, per w4/w5); the first-terminal reply is an app-pipeline log line ' +
      '([hermes:api-reply]), not a second IPC channel')
    p('seam_expected_owner_bound_before_any_request',
      evIdx('launch-line-read-before-any-request') === 0 && firstInvokeIdx > 0 &&
      evIdx('registration-evaluated') > 0 && evIdx('registration-evaluated') < firstInvokeIdx,
      'launch line and registration both precede the first invoke; expected owner comes from the responder launch line only')
    // bd_2026-11-13-s20-native-driver: the eager-prewarm HOLD. The kickoff
    // slice evaluated at registration inside this same world — the gate saw
    // the armed marker and must not have invoked the starter ONCE, before,
    // during, or after any registered call. Every ensure in the ledger is
    // therefore bound to a call_id; no app-owned prewarm row can exist.
    p('seam_gate_defers_app_owned_prewarm',
      seam.starterCalls === 0 && evIdx('registration-evaluated') < firstInvokeIdx && firstInvokeIdx > 0 &&
      seam.rows.every(r => /^(call[A-F]|callWalk\d+)$/.test(String(r.call_id))),
      'createWindow kickoff deferred on the armed proof world: the starter doubles were never invoked ' +
      'and every ensure row belongs to a registered call — the cold first-terminal boundary survives the app')
    p('seam_no_early_evidence_before_first_invoke',
      seam.rows.every(r => /^(call[A-F]|callWalk\d+)$/.test(String(r.call_id))) &&
      firstInvokeIdx > 0,
      'rows exist only once an invoke began; planted discovery preceded all of them')
    p('seam_first_call_has_no_terminal_reply',
      seam.first.ok === false && String(seam.first.error).startsWith('503') &&
      seam.replyLinesAtFirst.length === 0,
      `first invoke rejected '${seam.first.error}' and the app log held no reply line — ` +
      'gateway_state.json was planted beforehand: discovery alone never a reply')
    p('seam_first_terminal_reply_is_the_retry',
      seam.retry.ok === true && seam.world1StatusLineCount === 1 &&
      statusLines[0].outcome === 'resolved' && statusLines[0].method === 'GET',
      'the first terminal app-owned /api/status reply is the retry, recorded by the app itself ' +
      '(snapshot taken at the end of the ORIGINAL registration world — the law is per module instance)')
    p('seam_retry_distinct_join',
      !!row('ensure.selected', 'callA', 0, 0) && row('ensure.selected', 'callA', 0, 0).endpoint_slot === 'first' &&
      !!row('ensure.selected', 'callA', 1, 1) && row('ensure.selected', 'callA', 1, 1).endpoint_slot === 'retry' &&
      !!row('session_ticket.verdict', 'callA', 0, 0) && row('session_ticket.verdict', 'callA', 0, 0).validation_stage === 'ok' &&
      !!row('http.result', 'callA', 0, 0) && row('http.result', 'callA', 0, 0).status === 503 &&
      !!row('http.result', 'callA', 1, 1) && row('http.result', 'callA', 1, 1).status === 200,
      'callA(0,0)=503 then callA(1,1)=200 endpoint_slot=retry: distinct join keys, terminal first response kept')
    p('seam_runs_request_identity_separate',
      seam.runs.ok === true && !!row('http.result', 'callWalk1', 0, 0) &&
      row('http.result', 'callWalk1', 0, 0).route === '/api/plugins/hermes-workflows/runs' &&
      row('http.result', 'callWalk1', 0, 0).scope === 'named' &&
      row('http.result', 'callWalk1', 0, 0).query === `?offset=0&limit=100&profile=${benchProfileName(outDir)}` &&
      runsLines.length === 1 &&
      row('session_ticket.verdict', 'callWalk1', 0, 0).responder_endpoint === seam.expected.owner.endpoint,
      'the registered /runs request carries joinable identity; verified apart from the first /api/status reply')
    // s20 startup_path: Runs ACCEPTANCE is an id join, not a rendered-text
    // needle. The driver minted the expected run ids before the responder
    // spawned (runs_seed file, argv-passed); the responder served them as
    // the REAL ids of registered windowed replies; the parsed response and
    // the responder's own stderr line are the two independent witnesses.
    p('seam_runs_seeded_ids_join',
      seam.runs.ok === true && seam.runsJoin !== undefined &&
      seam.runsJoin.census.count === 101 &&
      JSON.stringify(seam.runsJoin.page1_response_run_ids) ===
        JSON.stringify(seam.runsJoin.responder_served_pages[0]) &&
      JSON.stringify(seam.runsJoin.page2_response_run_ids) ===
        JSON.stringify(seam.runsJoin.responder_served_pages[1]) &&
      seam.runsJoin.expected_run_ids.every(id => seam.runsJoin.response_run_ids.includes(id)),
      'separately registered Runs result path: the parsed windowed responses join the responder\'s stderr witness id-for-id per page, and both driver-seeded needle ids rode real windowed responses — no DOM text needle anywhere')
    // s20 first_registered_request (three witnesses of ONE first dial):
    //   * the FIRST dial enters through the real sliced connection handler;
    //     the gate law EXECUTED here orders its ensure after the registered
    //     status terminal — observed via event sequence, not quoted source;
    //   * two disjoint one-id pages prove separate responses (a merged
    //     single-page answer cannot satisfy the page join);
    //   * the app's own ledger rows carry the ids through the sliced helper,
    //     bounded — so acceptance consumes ids, never bodies or tokens.
    {
      const terminalIdx = evIdx('status-terminal')
      const dialIdx = evIdx('dial-invoked')
      const dialEnsureIdx = evIdx('ensure:s9')
      const statusTerminalRow = row('http.result', 'callA', 1, 1)
      const dialedStatusRows = seam.rows.filter(r => r.call_id === 'callE' &&
        r.event === 'http.result' && r.route === '/api/status')
      // s20-native-paging caller wiring (slice retarget): at the admitted app
      // pins the registered entry retains ONE first-terminal witness — the
      // first marked GET /api/status (the 503 on callA is that fact), the
      // recovery 200 rides the same call's retry, and a later dial against an
      // ALREADY-TERMINAL latch is the synchronous recovery and fabricates no
      // second status. The law the predicate exists to prove — the first
      // dial's ensure sits BEHIND a registered status terminal — is asserted
      // by the event order plus the retained callA(1,1)=200 terminal row;
      // zero callE status rows is the positive no-fabrication fact.
      p('seam_first_dial_gate_orders_status_before_dial',
        terminalIdx > 0 && dialIdx > terminalIdx && dialEnsureIdx > dialIdx &&
        seam.dialed.ok === true && !!statusTerminalRow &&
        statusTerminalRow.route === '/api/status' && statusTerminalRow.status === 200 &&
        dialedStatusRows.length === 0 &&
        seam.dialSpyCalls === 1,
        `status-terminal@${terminalIdx} < dial-invoked@${dialIdx} < ensure:s9@${dialEnsureIdx}, ` +
        'the retained callA(1,1)=200 terminal row and zero fabricated callE status rows — the dial chained ' +
        'onto the registered status terminal, then the split ensure spy fired once')
      p('seam_runs_two_separate_page_responses',
        seam.runsJoin.pages_disjoint === true &&
        seam.runsJoin.ledger_pages.length === 2 &&
        JSON.stringify(seam.runsJoin.ledger_pages[0]) ===
          JSON.stringify(seam.runsJoin.page1_response_run_ids.slice(0, 8)) &&
        JSON.stringify(seam.runsJoin.ledger_pages[1]) ===
          JSON.stringify(seam.runsJoin.page2_response_run_ids),
        'two registered /runs responses answered DISTINCT windows of a real 101-row census: the 100-row ' +
        'window witnesses its first 8 ids (the observer clip, re-checked as data), the second window its ' +
        'single row — the pages were separate responses and the witnesses disjoint')
      p('seam_runs_rows_carry_bounded_response_ids',
        seam.runsJoin.ledger_pages.every(pg => Array.isArray(pg) && pg.length >= 1 && pg.length <= 8) &&
        seam.runsJoin.ledger_pages.every(pg => pg.every(id => typeof id === 'string' && id.length <= 64)) &&
        seam.runsJoin.ledger_pages[0].length === 8 &&
        seam.runsJoin.rewalk.response_ids !== null &&
        JSON.stringify(seam.runsJoin.rewalk.response_ids) === JSON.stringify(seam.runsJoin.ledger_pages[0]),
        'observer bounds PRESERVED over real windowed bodies: the 100-row answer contributes exactly its ' +
        'first 8 ids, the 1-row answer its single id, every row <=8 strings <=64 chars, and the re-walk ' +
        're-witnessed the identical 8 — no widening, no faked row, ids only (never body/tokens)')
      // s20-native-paging (native-preboot review decisive red 1) and its
      // s20-native-page-windows successor: the plan must PREDATE every /runs
      // response, it must derive from the controlled fixture CENSUS under the
      // consumer's own walk law (never from the sampled witness ids), the
      // production admission must run UNDER it, the real walk must issue
      // exactly the planned windows, every needle must bind to its intended
      // window, a legal re-walk must fold and disclose, and one merged page
      // carrying both ids must be RED — missing_planned_page on the second
      // planned window plus the needle bound to it witnessed on the wrong
      // window. That is what let the reviewer force exit 1 at the old pins.
      const runsInvokeIdx = seam.events.findIndex(e => e.startsWith('invoke-begin') &&
        e.includes('/api/plugins/hermes-workflows/runs'))
      p('seam_runs_page_plan_independent_before_responses',
        evIdx('runs-page-plan-made') === 1 && runsInvokeIdx > 1 && firstInvokeIdx > 1 &&
        JSON.stringify(seam.runsJoin.page_plan) ===
          JSON.stringify(buildRunsConsumerPlan(seam.runsJoin.census.count)),
        'the page plan re-derives from the fixture census count alone under the consumer walk law (2 ids ' +
        'cannot name two windows when the census can; 101 rows always can), and its tape mark precedes ' +
        'every registered /runs invoke — the plan is made before responses, never from them')
      p('seam_runs_planned_pages_green',
        seam.runsJoin.plan_join.ok === true &&
        new Set(seam.runsJoin.plan_join.pages.map(pg => `${pg.offset}|${pg.limit}`)).size ===
          seam.runsJoin.page_plan.length &&
        JSON.stringify(seam.runsJoin.walk_request_paths) ===
          JSON.stringify(seam.runsJoin.page_plan.map(p =>
            `/api/plugins/hermes-workflows/runs?offset=${p.offset}&limit=${p.limit}&profile=${seam.expected.profile}`)) &&
        seam.runsJoin.plan_join.pages.length === seam.runsJoin.page_plan.length + 1,
        'the REAL runsIndexFetcher walk issued exactly the planned windows IN PLAN ORDER (two requests at ' +
        'the unchanged page size, forced by the 101-row census), every planned window joined green at the ' +
        'production admission through a distinct registered attempt, and the one extra attempt is the ' +
        'legal re-walk — folded, never pooled')
      p('seam_runs_needle_page_bindings',
        seam.runsJoin.plan_join.needles.length === 2 &&
        seam.runsJoin.plan_join.needles.every(n => n.bound) &&
        seam.runsJoin.plan_join.needles[0].id === seam.runsJoin.expected_run_ids[0] &&
        seam.runsJoin.plan_join.needles[0].intended ===
          `${seam.runsJoin.page_plan[0].offset}|${seam.runsJoin.page_plan[0].limit}` &&
        seam.runsJoin.plan_join.needles[1].id === seam.runsJoin.expected_run_ids[1] &&
        seam.runsJoin.plan_join.needles[1].intended ===
          `${seam.runsJoin.page_plan[1].offset}|${seam.runsJoin.page_plan[1].limit}`,
        'each independently minted needle id is witnessed on EXACTLY its intended planned window — needle ' +
        'A on window 1 (position 0), needle B on window 2 (position 100, inside that page\'s 8-id clip) — ' +
        'bound under the fixture ordering and the app\'s own observer sample law')
      p('seam_runs_rewalk_folds',
        seam.runsJoin.plan_join.rewalks.length === 1 &&
        seam.runsJoin.plan_join.rewalks[0].window ===
          `${seam.runsJoin.page_plan[0].offset}|${seam.runsJoin.page_plan[0].limit}` &&
        seam.runsJoin.plan_join.rewalks[0].folded.length === 1 &&
        seam.runsJoin.plan_join.rewalks[0].folded[0].call_id === seam.runsJoin.rewalk.call_id,
        'the legal re-walk of the first planned window folded into that window\'s single witness and is ' +
        'DISCLOSED by attempt key (never pooled as new evidence, never dropped)')
      p('seam_runs_merged_pooled_page_refused',
        seam.runsJoin.merged_page_join.ok === false &&
        seam.runsJoin.merged_page_join.refusals.length === 2 &&
        seam.runsJoin.merged_page_join.refusals[0].reason === 'missing_planned_page' &&
        seam.runsJoin.merged_page_join.refusals[0].offset === seam.runsJoin.page_plan[1].offset &&
        seam.runsJoin.merged_page_join.refusals[0].limit === seam.runsJoin.page_plan[1].limit &&
        seam.runsJoin.merged_page_join.refusals[1].reason === 'needle_page_mismatch' &&
        seam.runsJoin.merged_page_join.refusals[1].id === seam.runsJoin.expected_run_ids[1] &&
        JSON.stringify(seam.runsJoin.merged_page_join.refusals[1].seen_on) ===
          JSON.stringify([`${seam.runsJoin.page_plan[0].offset}|${seam.runsJoin.page_plan[0].limit}`]),
        'one merged page carrying BOTH needle ids is red at the same admission under the same plan: the ' +
        'second planned window was never answered AND the needle that belongs to it was witnessed on the ' +
        'wrong window — the reviewer pooled-page pass cannot come back')
    }
    p('seam_second_status_success_adds_no_line',
      seam.again.ok === true && seam.world1StatusLineCount === 1,
      'first-per-(method,route) INSIDE the original world: the second /api/status success (callD) ' +
      'recorded no additional reply line. The fresh first-dial worlds below are separate registrations ' +
      'with their own first-reply state — each logs at most its own first line (seam_reply_lines regex)')
    // s20-native-first-dial: the pending/terminal first-dial law EXECUTED
    // through the three registered handlers against a HELD status terminal.
    // Only boundaries are injected (edge doubles + the fixture responder);
    // witnessProofFirstStatus / planFirstDialStatusFirst / proofFirstDial /
    // the two connection handlers / the one hermes:api entry are app bytes.
    const firstTermAfter = idx => {
      for (let i = idx + 1; i < seam.events.length; i++) {
        if (/^status-terminal(-\d+)?$/.test(seam.events[i])) return i
      }
      return -1
    }
    {
      const w2t = firstTermAfter(evIdx('fd-callB-join-probed'))
      p('seam_first_dial_pending_witness_orders_overlapping_dials',
        fd.w2.pending_during === true && fd.w2.dial_spies_during === 0 &&
        fd.w2.status_rows_during === 0 && fd.w2.join_identity === true &&
        fd.w2.join_ok === true && fd.w2.dials_settled_ok === 2 &&
        fd.w2.status_wire_calls === 1 && fd.w2.pending_cleared === true &&
        !!fd.w2.terminal && fd.w2.terminal.outcome === 'resolved' &&
        fd.w2.terminal.method === 'GET' && fd.w2.terminal.route === '/api/status' &&
        fd.w2.terminal.profile === seam.expected.profile && fd.w2.terminal.connectionId === null &&
        w2t > 0 && evIdx('fd-callB-dial1-invoked') < w2t && evIdx('fd-callB-dial2-invoked') < w2t &&
        evIdx('ensure:s21') > w2t && evIdx('ensure:s21') < evIdx('ensure:s22') &&
        evIdx('fd-callB-hold-released') < w2t && evIdx('fd-callB-settled') > w2t,
        'held /api/status: ONE pending witness (dial 1 re-entered the registered entry; dial 2 and the ' +
        'independent third sender JOINED it — promise identity, zero extra wire calls, zero rows, zero ' +
        'dial ensures while pending); after the release the retained terminal resolved GET /api/status ' +
        'bound to the FIRST request (connectionId stayed null — the later :for dial\'s connection binding ' +
        'never reached the latch) and only then did both ensures fire, in registration order')
      const w3t = firstTermAfter(evIdx('fd-callF-dial2-invoked'))
      p('seam_first_dial_pending_status_cold_orders_dials_after_rejection',
        fd.w3.pending_during === true && fd.w3.dial_spies_during === 0 &&
        fd.w3.status_rows_during === 0 && fd.w3.dials_settled_ok === 2 &&
        fd.w3.status_wire_calls === 1 && fd.w3.detail_503 === true &&
        !!fd.w3.terminal && fd.w3.terminal.outcome === 'rejected' &&
        fd.w3.terminal.route === '/api/status' &&
        w3t > 0 && evIdx('ensure:s31') > w3t && evIdx('ensure:s32') > w3t,
        'the same overlapping-dial leg with a COLD terminal (503 rejection): the rejection is terminal — ' +
        'it orders both dials behind it without blocking either (both dials succeeded) and the retained ' +
        'terminal carries outcome=rejected with its 503 detail, one status call on the wire')
      p('seam_first_dial_terminal_retained_no_overwrite',
        fd.w3.terminal_unchanged_after_later_status === true &&
        fd.w3.later_status_ok === true && fd.w3.later_status_wire_calls === 1 &&
        fd.w3.later_dial_sync === true && fd.w3.later_dial_result_ok === true &&
        fd.w3.later_dial_wire_delta === 0 &&
        !!fd.w3.terminal_after_all && fd.w3.terminal_after_all.outcome === 'rejected' &&
        fd.w3.terminal_after_all.connectionId === null,
        'after the retained cold terminal, a later registered status (200) passed through and could ' +
        'neither re-witness (latch record byte-equal) nor re-bind: outcome stayed rejected, the first ' +
        'request\'s route/profile/connectionId stayed the latch\'s; the dial after the terminal was ' +
        'synchronous and issued no second status call')
      p('seam_first_dial_off_or_empty_marker_passthrough',
        [fd.w4, fd.w5].every(w => w.dial_ensure_sync === true && w.dial_ok === true &&
          w.status_pass_through_ok === true && w.status_wire_calls === 1 &&
          w.starter_calls === 1 && w.latch_untouched === true),
        'empty-marker and marker-absent worlds: the first dial ensured SYNCHRONOUSLY before any status ' +
        'call existed (delta 0 at ensure time), the createWindow kickoff starter ran once (normal boot), ' +
        'a registered status call passes straight through, and the latch never gained a pending or ' +
        'terminal — the gate is inert off-bench')
    }
    p('seam_missing_route_terminal_sentinel_control',
      seam.missing.ok === true && seam.missing.response &&
      Object.keys(seam.missing.response).length === 1 &&
      String(Object.keys(seam.missing.response)[0]) === HERMES_404 &&
      row('http.result', 'callC', 0, 0) === undefined ||
      !seam.rows.filter(r => r.call_id === 'callC').some(r => r.event === 'http.result' &&
        r.route === '/api/plugins/hermes-workflows/runs'),
      'unknown route resolves the expected-404 sentinel (a TERMINAL reply, no redial fallback); its rows are control material only')
    const replyTagged = seam.seamLog.split('\n').filter(l => l.includes('[hermes:api-reply '))
    p('seam_reply_lines_carry_identity_only',
      replyTagged.length >= 2 && replyTagged.every(l =>
        /^[\d-]{10} [\d:,]{12} \[hermes\] \[hermes:api-reply [A-Z]+ [^\]\s]+\] outcome=(resolved|not_found)$/.test(l)) &&
      !replyTagged.join('\n').match(/authorization|cookie|grant|ticket|token/i),
      'app-pipeline stamped lines; timestamp+method+route+outcome only — no headers, grants, tickets, bodies')

    const gaps = [
      'app: a terminal first response was not observable from the app pipeline at the accepted pin ' +
      '(replaced by the recordFirstTerminalApiReply emitter in this candidate)',
      'driver: the boundary consumer treated gateway_state.json discovery as readiness (P1 control); ' +
      'replaced by reply-line parsing with discovery demoted to identity.boundary.discovery',
      'live: on the booted bench the deferral rests on the SAME gated statement plus the pinned ' +
      'electronEnv.UI2_PROOF_HOME handoff — proven structurally here (offline seam executes the real ' +
      'kickoff/gate; the boot env literal is source-pinned); a live fork must re-witness it at boot',
      'live/electron: the offline seam EXECUTES the gate law and the split-dial world (sliced wrapper, ' +
      'both connection handlers, the app bounded-ids helper, real responder); the preload getConnection ' +
      '-> main proofFirstDial -> observer validate/join adapter end-to-end holds only under the ' +
      'separately authorized private Electron boot — this offline node never boots Electron',
    ]
    const witnessFile = path.join(outDir, 'boundaries', 'witness.json')
    writeImmutable(witnessFile, redactHome(JSON.stringify({
      schema: 'ui2-native-seam/1', gaps, predicates: P, events: seam.events,
      expected: seam.expected, reply_lines: seam.replyLines,
      outcomes: {
        first: seam.first, retry: seam.retry, runs: seam.runs, again: seam.again,
        missing: { ok: seam.missing.ok, sentinel_keys: Object.keys(seam.missing.response ?? {}) },
        runs_join: seam.runsJoin, starter_calls: seam.starterCalls,
        dialed: { ok: seam.dialed.ok, error: seam.dialed.error ?? null },
        dial_spy_calls: seam.dialSpyCalls,
        first_dial: seam.firstDial,
      },
      ledger: 'boundaries/ledger.json',
    }, null, 2) + '\n'))
    writeImmutable(path.join(outDir, 'boundaries', 'manifest.json'), redactHome(JSON.stringify({
      schema: 'proof-harness/1', case: A.caseName, captures: [], offline_seam: true,
      head: identity.candidate_head,
      app: { repo: appRepo, commit: appPin.commit, tree: appPin.tree,
             tracked_drift: appPin.tracked_drift, untracked: appPin.untracked,
             dirty: appPin.dirty_entries, pin: expectedApp },
      responder: { log: 'logs/seam-responder.log' },
      boundaries: ['boundaries/witness.json', 'boundaries/ledger.json',
                   'boundaries/expected-owner.json'],
    }, null, 2) + '\n'))
    const failed = P.filter(x => !x.pass).map(x => x.id)
    const report = {
      ok: failed.length === 0, mode: 'offline-seam', case: A.caseName,
      app_commit: appPin.commit, app_tree: appPin.tree, app_pin: expectedApp,
      app_repo: appRepo, head: identity.candidate_head,
      predicates: P, gaps, rows: seam.rows.length,
    }
    fs.writeFileSync(path.join(outDir, 'report.json'), redactHome(JSON.stringify(report, null, 2) + '\n'))
    fs.writeFileSync(path.join(outDir, 'identity.json'), redactHome(JSON.stringify(identity, null, 2) + '\n'))
    if (!report.ok) {
      console.log(redactHome(JSON.stringify(report, null, 2)))
      die(EX.api, `seam predicates failed: ${failed.join(', ')}`)
    }
    console.log(redactHome(JSON.stringify({ ...report,
      runsJoin: seam.runsJoin,
      firstDial: seam.firstDial,
      witness: witnessFile,
    }, null, 2)))
    return 0;
  }
  // The offline boundary witness (bd_2026-11-13-s20): the app sources are the
  // ONLY inputs: no electron/.bin, no hermes CLI, no free ports, no fork —
  // and therefore no bench-home fork law (nothing re-anchors a registry
  // here). The capture-ownership law still holds: the marker lands before the
  // first byte of evidence.
  if (A.offlineBoundary) {
    // App-pin admission gates the whole run (bd_2026-11-13-s20): the expected
    // commit and tree are proof inputs (defaults: APP_PIN), and a mismatch or
    // an unreadable identity is a typed preflight refusal BEFORE any capture
    // effect — before the out dir exists, before the ownership marker, before
    // a slice is read, before one record or witness file.
    const expectedApp = {
      commit: A.expectAppCommit || APP_PIN.commit,
      tree: A.expectAppTree || APP_PIN.tree,
      from_cli: Boolean(A.expectAppCommit || A.expectAppTree),
    };
    const appPin = admitAppPin(appRepo, expectedApp, 'offline boundary witness');
    identity.app = { ...appPin, dirty: appPin.dirty_entries, pin_admission: 'admitted',
                     expected: expectedApp, package_version: 'unknown(offline)',
                     electron: 'unknown(offline)' };
    identity.mode = 'offline-boundary';
    const outDir = path.resolve(A.outDir);
    if (fs.existsSync(outDir) && fs.readdirSync(outDir).length &&
        !fs.existsSync(path.join(outDir, '.ui2-proof-owned')))
      die(EX.preflight, `--out ${outDir} is a non-empty foreign directory (no .ui2-proof-owned marker): the driver does not touch files it does not own`);
    if (fs.existsSync(outDir) && fs.readdirSync(outDir).length) {
      const archived = outDir + '.stale-' + Date.now();
      fs.renameSync(outDir, archived);
      console.log(`stale proof dir archived to ${archived}`);
    }
    fs.mkdirSync(path.join(outDir, 'boundaries'), { recursive: true });
    fs.writeFileSync(path.join(outDir, '.ui2-proof-owned'),
      'owned by ui2 proof harness (tests/proof-harness/capture.mjs)\n');
    const result = await runOfflineBoundary({ appRepo, pluginPath: pluginSrc }, identity, outDir);
    const witnessFile = path.join(outDir, 'boundaries', 'witness.json');
    if (result.missing.length) {
      writeImmutable(witnessFile, redactHome(JSON.stringify({ missing: result.missing }, null, 2)));
      die(EX.preflight, `offline boundary contract incomplete (see ${witnessFile}): ` +
          result.missing.map(g => `${g.file}#${g.anchor}`).join(', '));
    }
    writeImmutable(witnessFile, redactHome(JSON.stringify({
      gaps: result.gaps, missing: result.missing, slices: result.slices, scope: result.scope,
      records: result.records, predicates: result.predicates }, null, 2) + '\n'));
    writeImmutable(path.join(outDir, 'boundaries', 'manifest.json'), redactHome(JSON.stringify({
      schema: 'proof-harness/1', case: A.caseName, captures: [], offline_boundary: true,
      plugin: { sha256: pluginSha, source: pluginSrc }, head: identity.candidate_head,
      app: { repo: appRepo, commit: appPin.commit, tree: appPin.tree,
             tracked_drift: appPin.tracked_drift, untracked: appPin.untracked,
             dirty: appPin.dirty_entries, pin: expectedApp },
      boundaries: ['boundaries/witness.json'],
    }, null, 2) + '\n'));
    const report = {
      ok: result.ok, mode: 'offline-boundary', case: A.caseName,
      app_commit: appPin.commit, app_tree: appPin.tree, app_pin: expectedApp,
      app_repo: appRepo,
      plugin_sha256: pluginSha, head: identity.candidate_head,
      predicates: result.predicates, gaps: result.gaps, records: result.records,
      slices: result.slices, scope: result.scope,
    };
    fs.writeFileSync(path.join(outDir, 'report.json'), redactHome(JSON.stringify(report, null, 2) + '\n'));
    fs.writeFileSync(path.join(outDir, 'identity.json'), redactHome(JSON.stringify(identity, null, 2) + '\n'));
    if (!report.ok) {
      console.log(redactHome(JSON.stringify(report, null, 2)));
      die(EX.api, `offline boundary predicates failed: ${result.predicates.filter(p => !p.pass).map(f => f.id).join(', ')}`);
    }
    console.log(`offline boundary witness ok: ${result.predicates.length} predicates, ` +
      `${result.records.length} records, ${result.gaps.length} banked gap(s) -> ${witnessFile}`);
    return 0;
  }
  // The live path records the app commit the same way, so naming an identity
  // explicitly applies the same typed gate — before boot, not after.
  if (A.expectAppCommit || A.expectAppTree) {
    const expectedApp = { commit: A.expectAppCommit || APP_PIN.commit,
                          tree: A.expectAppTree || APP_PIN.tree, from_cli: true };
    Object.assign(identity.app, admitAppPin(appRepo, expectedApp, 'proof run'),
                  { pin_admission: 'admitted', expected: expectedApp });
  }

  for (const bin of ['electron', 'vite', 'tsc']) {
    if (!fs.existsSync(path.join(desktop, 'node_modules', '.bin', bin)))
      die(EX.preflight, `app checkout not provisioned: node_modules/.bin/${bin} absent in ${desktop} (pnpm install first; see SETUP.md)`);
  }
  try { execFileSync(hermesBin, ['--version'], { stdio: ['ignore', 'pipe', 'pipe'] }); }
  catch { die(EX.preflight, `hermes CLI not runnable (${hermesBin}) — gateway discovery and config revert need it`); }
  // Version-only acceptance is the s10 shape the s20 review held: the
  // subcommand surface the proof route actually drives IS the identity —
  // and the drive surface is the ensure LEAF (`gateway ensure --json`),
  // where --json is advertised; the group page only proves `ensure` exists.
  let cliHelpOut = '', gatewayHelpOut = '', ensureHelpOut = '';
  try {
    cliHelpOut = execFileSync(hermesBin, ['--help'], { encoding: 'utf8', timeout: 15_000 });
    gatewayHelpOut = execFileSync(hermesBin, ['gateway', '--help'], { encoding: 'utf8', timeout: 15_000 });
    ensureHelpOut = execFileSync(hermesBin, ['gateway', 'ensure', '--help'], { encoding: 'utf8', timeout: 15_000 });
  } catch {
    die(EX.preflight, `reason=cli_identity_incomplete: hermes --help / gateway --help / gateway ensure --help not runnable (${hermesBin}) — version-only acceptance is refused on the proof route`);
  }
  const cliVerdict = cliIdentityVerdict(cliHelpOut, gatewayHelpOut, ensureHelpOut);
  if (cliVerdict !== 'ok')
    die(EX.preflight, `reason=cli_identity_incomplete: ${cliVerdict} — without the 'ensure' surface (and the --json switch on its leaf help) the first reply cannot be attributed to this CLI`);
  identity.app.hermes_version = execFileSync(hermesBin, ['--version'], { encoding: 'utf8' }).trim();
  identity.app.cli_identity = {
    verdict: 'ok', hermes_bin: hermesBin, ensure_surface: true,
    help_sha256: crypto.createHash('sha256').update(cliHelpOut).digest('hex'),
    gateway_help_sha256: crypto.createHash('sha256').update(gatewayHelpOut).digest('hex'),
    ensure_help_sha256: crypto.createHash('sha256').update(ensureHelpOut).digest('hex'),
  };
  identity.app.hermes_version = execFileSync(hermesBin, ['--version'], { encoding: 'utf8' }).trim();
  for (const port of [A.cdpPort, A.rendererPort]) {
    if (!(await portFree(port))) die(EX.preflight, `port ${port} already in use — one bench per port (another proof run or the user's dev server owns it)`);
  }
  // Bench-home law (field-proven 2026-11-24, bd_2026-11-13-qri): a bench HERMES_HOME
  // that lives UNDER the native ~/.hermes gets the NATIVE default root — hermes_constants
  // ._hermes_root_of treats any home under ~/.hermes as profile mode of the native install.
  // The fork's own profile registry then anchors at the real root, the bench profile is
  // invisible to it, and an app that names the active profile on registry API requests
  // (hermes-agent >= the plugin-run-backend feature) 403s profile_scope_mismatch on every
  // plugin call. So --out must be provisioned OUTSIDE the native home.
  const nativeHome = path.resolve(os.homedir(), '.hermes');
  const outResolved = path.resolve(A.outDir);
  if (outResolved === nativeHome || outResolved.startsWith(nativeHome + path.sep))
    die(EX.preflight, `--out ${A.outDir} lives under the native home ${nativeHome}: the bench fork's profile registry would anchor there (hermes_constants._hermes_root_of forces the native root for homes under it) and the app would 403 profile_scope_mismatch. Provision the bench outside the native home (e.g. the repo's captured/ dir or a TMPDIR path).`);
  let appCommit = 'unknown', appDirtyEntries = -1, appVersion = 'unknown', electronVersion = 'unknown';
  try {
    appCommit = execFileSync('git', ['-C', appRepo, 'rev-parse', 'HEAD'], { encoding: 'utf8' }).trim();
    appDirtyEntries = execFileSync('git', ['-C', appRepo, 'status', '--porcelain'], { encoding: 'utf8' })
      .split('\n').filter(Boolean).length;
  } catch { /* keep 'unknown' — honest absence, never a fabricated identity */ }
  try { appVersion = JSON.parse(fs.readFileSync(path.join(desktop, 'package.json'), 'utf8')).version; } catch { /* honest unknown */ }
  Object.assign(identity.app, { commit: appCommit, dirty_entries: appDirtyEntries, package_version: appVersion, electronVersion });
  try {
    electronVersion = fs.readFileSync(path.join(desktop, 'node_modules', 'electron', 'package.json'), 'utf8');
    identity.app.electron_package_version = JSON.parse(electronVersion).version;
  } catch { /* honest unknown */ }

  // -- owned-bench retention (bd_2026-11-13-4fy): reclaim proven-dead sibling
  //    bench trees under THIS run's proof tree before provisioning ours, so
  //    crashed attempts can't grow disk past ~2 concurrent runs. The
  //    requested --out itself is EXCLUDED from this sweep (wave-H review):
  //    it is not a sibling, and the rotation below must be what archives a
  //    prior attempt — reclaiming it here deleted the prior diagnostic bytes
  //    before the rename could preserve them. Opportunistic
  //    GC: any failure here must never fail the run — planBenchRetention
  //    demotes per-dir errors to kept and this call swallows the rest.
  try {
    const ret = planBenchRetention({
      proofRoot: path.dirname(outResolved),
      exclude: outResolved,
      runStartMs: Date.parse(identity.ts),
      graceMs: Math.max(600_000, A.paintBudgetMs + 300_000),
    });
    for (const r of ret.reclaimed)
      console.error(`[retention] reclaimed ${r.dir} ${r.mib}MiB (${r.reason})`);
    const keptReasons = [...new Set(ret.kept.map(k => k.reason))];
    if (ret.reclaimed.length || keptReasons.some(x => x.startsWith('retention-error')))
      console.error(`[retention] kept ${ret.kept.length} (${keptReasons.join(',') || 'none'})`);
  } catch (e) { console.error(`[retention] disabled this run: ${String(e.message).slice(0, 200)}`); }

  // -- provision (owned scratch; stale dirs are archived, never rm'd) ------
  if (fs.existsSync(A.outDir)) {
    if (!fs.existsSync(path.join(A.outDir, '.ui2-proof-owned')))
      die(EX.preflight, `--out exists without ownership marker, refusing to touch: ${A.outDir}`);
    fs.renameSync(A.outDir, `${A.outDir}.stale-${Date.now()}`);
  }
  // Bench profile law (field-proven 2026-11-24, the estate-gateway era, twice
  // re-proven against the app-generation bump): a live host gateway makes
  // `gateway ensure` ATTACH-or-refuse for the DEFAULT profile ("one gateway
  // per host serves every profile"), and a STANDALONE default fork is refused
  // outright at this generation ("the host gateway still serves profile
  // 'default'"), so the bench serves its OWN standalone satellite profile
  // (gateway.standalone: true opts out of the host multiplexer) under an
  // isolated HERMES_GATEWAY_LOCK_DIR (the host rendezvous root is the lock
  // dir's own gateway-locks tree — $HERMES_GATEWAY_LOCK_DIR else
  // $XDG_STATE_HOME/hermes/gateway-locks — so the fork neither sees nor
  // claims the estate record). The app launches the pinned profile via
  // <userData>/active-profile.json, so the whole backend is bench-local:
  // the estate gateway is untouched and no trusted input ever lands in the
  // shared config again.
  // The profile REGISTRY enforces single use of a name across homes (hermes-agent
  // fe9a4b58ec): concurrent benches that all pin 'ui2bench' 403 every native call
  // as profile_scope_mismatch except the first holder (field-proven 2026-11-24
  // crew wave — three parallel captures, one green). The name must be unique per
  // bench home: derive it from the owned --out dir, sanitized to the CLI's
  // profile-name law, hash-suffixed for stable length.
  // FIELD-PROVEN APP-GENERATION LAW: the desktop app MUST be at (or under) a
  // build whose hermes:api honors that pinned profile — b9b36c9 (2026-11-24)
  // spawns hermes:api's gateway as the DEFAULT profile of HERMES_HOME instead,
  // which 403s profile_scope_mismatch against the satellite fork and wedges the
  // host record (exit-75 churn). Pass --app-repo at a green-era checkout
  // (0f602c5 proven) until the app half honors the pin again; the proof-harness
  // CI pins the app commit under identity.app.commit either way.
  const BENCH_PROFILE = 'ui2bench-' + crypto.createHash('sha1').update(A.outDir)
    .digest('hex').slice(0, 8);
  const B = { root: A.outDir, home: path.join(A.outDir, 'bench', 'home'),
              profile: path.join(A.outDir, 'bench', 'home', 'profiles', BENCH_PROFILE),
              locks: path.join(A.outDir, 'bench', 'locks'),
              userdata: path.join(A.outDir, 'bench', 'userdata'),
              runs: path.join(A.outDir, 'bench', 'runs'),
              plugins: path.join(A.outDir, 'bench', 'home', 'profiles', BENCH_PROFILE, 'plugins', 'hermes-workflows'),
              dplugins: path.join(A.outDir, 'bench', 'home', 'desktop-plugins', 'hermes-workflows') };
  for (const d of [B.home, B.profile, B.locks, B.userdata, B.runs, B.dplugins,
                   path.join(B.profile, 'plugins'),
                   path.join(A.outDir, 'captures'), path.join(A.outDir, 'logs'), path.join(A.outDir, 'seed')])
    fs.mkdirSync(d, { recursive: true });
  fs.writeFileSync(path.join(A.outDir, '.ui2-proof-owned'), `${identity.ts} capture.mjs --case ${A.caseName}\n`);

  // Stage the CANDIDATE into the bench home's desktop-plugins root — the app
  // loads exactly these bytes. Staged copy is re-hashed and must equal the
  // candidate before any capture is trusted.
  fs.copyFileSync(pluginSrc, path.join(B.dplugins, 'plugin.js'));
  const stagedSha = sha256(path.join(B.dplugins, 'plugin.js'));
  identity.plugin.staged = path.join(B.dplugins, 'plugin.js');
  identity.plugin.staged_sha256 = stagedSha;
  if (stagedSha !== pluginSha) die(EX.preflight, 'staged plugin bytes diverged from candidate');
  // Proof-route law (s20 review, bd_2026-11-13-s20-native-driver): the live
  // route may only copy discovery/state (spawn-ledger.json, auth.json,
  // config.yaml) from an EXPLICIT private source home named by
  // UI2_PROOF_HOME, admitted BEFORE any read or copy of it: canonicalized,
  // never the default ~/.hermes nor under it, and carrying the
  // .ui2-proof-owned marker contract (SETUP.md) — a silent ~/.hermes
  // fallback would read the operator's live auth/config into the bench,
  // and an unmarked path could accidentally be a live profile's home.
  // Every refusal is typed proof_home_* (fail closed, before the first
  // copyFileSync). The round-trip below then proves the admitted CLI is
  // behavioral, not a help-echo stub, still before any copy effect.
  const srcAdm = admitProofSourceHome(process.env, fs, os.homedir);
  if (srcAdm.reason)
    die(EX.preflight, `reason=${srcAdm.reason}: ${srcAdm.detail}`);
  const realHome = srcAdm.root;
  {
    const rtHome = path.join(A.outDir, 'cli-admission-home');
    fs.mkdirSync(rtHome, { recursive: true });
    const rtReason = cliAdmissionRoundTrip(execFileSync, hermesBin, rtHome);
    if (rtReason)
      die(EX.preflight, `reason=cli_identity_incomplete: ${rtReason}`);
    identity.app.cli_identity.round_trip = { verdict: 'ok', home: rtHome };
  }
  for (const f of ['spawn-ledger.json', 'auth.json', 'config.yaml']) {
    const src = path.join(realHome, f);
    if (fs.existsSync(src)) fs.copyFileSync(src, path.join(B.profile, f));
  }
  identity.bench.discovery_copied = ['spawn-ledger.json', 'auth.json', 'config.yaml']
    .filter(f => fs.existsSync(path.join(B.profile, f)));
  identity.bench.copy_source_home = realHome;   // canonicalized admitted UI2_PROOF_HOME — never a fallback
  // runsLedgerFreshness: the first-reply ledger under the bench home is THIS
  // run's evidence stream and acceptance reads it — a leftover from an
  // earlier run could satisfy a join that never ran. Cleared before launch;
  // the app API contract (SETUP.md): electron boot pins UI2_PROOF_HOME to
  // the bench home and first-reply-observer appends http.result rows there.
  fs.rmSync(path.join(B.home, 'ui2-first-reply.jsonl'), { force: true })

  // The app's OWN connection state lives in its user-data: seed a local-kind
  // registry so the bench app serves the bench, and pin the launch profile
  // (active-profile.json → startHermes passes `--profile ui2bench`, the one
  // deterministic way to home the primary backend at the bench).
  fs.writeFileSync(path.join(B.userdata, 'connections.json'), JSON.stringify({
    version: 2, primary: 'local', launchMode: 'primary', lastUsed: 'local',
    connections: [{ id: 'local', kind: 'local', label: 'This device' }],
  }) + '\n');
  fs.writeFileSync(path.join(B.userdata, 'connection.json'), JSON.stringify({ mode: 'local', profiles: {} }) + '\n');
  fs.writeFileSync(path.join(B.userdata, 'active-profile.json'), JSON.stringify({ profile: BENCH_PROFILE }) + '\n');
  // Agent half of the CANDIDATE: the bench PROFILE links the repo checkout, so
  // the bench fork mounts /api/plugins/hermes-workflows/ FROM the tree under
  // proof (same symlinked-dev-checkout shape the desktop-half migration
  // supports — the migration re-syncs the desktop half from this symlink, and
  // it must equal the candidate bytes or the staged re-hash below goes red).
  const coverageMarker = A.caseName === 'coverage' ? stageCoveragePlugin(REPO, B.plugins) : null;
  if (!coverageMarker) {
    fs.symlinkSync(REPO, B.plugins);
    identity.bench.plugins_symlink = REPO;
  } else {
    identity.bench.coverage_api_fixture = path.join(B.plugins, 'dashboard', 'plugin_api.py');
  }
  identity.bench.profile = BENCH_PROFILE;
  identity.bench.locks = B.locks;

  const benchEnv = buildBenchLaunchEnv(process.env, { HERMES_HOME: B.home, HERMES_GATEWAY_LOCK_DIR: B.locks, WF_RUNS_ROOT: B.runs });
  // Gate-case bench knobs (bd_2026-11-13-qri): ride the fork's env so the
  // door's fail-once / delay are armed only for THIS bench gateway (never a
  // production install, never another case). See plugin_api.release_gate.
  if (A.caseName === 'gate')
    Object.assign(benchEnv, { UI2_PROOF_GATE_FAIL_ONCE: '1', UI2_PROOF_GATE_POST_DELAY_MS: '2500' });
  // The standalone opt-out rides the COPIED config BEFORE boot: decide() reads
  // it inside the ensure CLI fork (pre-boot plugin-settings writes are
  // fork-normalized away — separate law, see below), and gateway.standalone
  // is what lets the bench fork START beside a live estate multiplexer
  // instead of ATTACH/REFUSE. Written via the profile-scoped CLI so YAML
  // shape stays canonical.
  retryCli(() => writeConfig(hermesBin, ['gateway.standalone', 'true'], benchEnv, BENCH_PROFILE));
  const sup = new Supervisor(A.outDir);
  sup._ownedUserData = B.userdata;
  sup._viteMarker = `--port ${A.rendererPort} --strictPort`;
  const touched = [];
  const revertFailures = [];
  let py = process.env.UI2_PROOF_PYTHON || '';
  let hermesAbs = hermesBin;
  const seededRuns = [];

  // s20-native-page-windows: every fixture-batch id list the coverage case
  // materializes (seed site capture) — the controlled census the join plans
  // and binds needles from, composed before any joined response exists.
  const fixtureIdBatches = [];

  try {
    // -- boot the dev renderer (owned vite, strict port) --------------------
    sup.start('renderer', process.execPath,
      [path.join(desktop, 'node_modules', 'vite', 'bin', 'vite.js'),
       '--host', '127.0.0.1', '--port', String(A.rendererPort), '--strictPort'],
      { cwd: desktop, env: process.env });
    let up = false;
    for (let i = 0; i < 120 && !up; i++) {
      try { up = (await fetch(`http://127.0.0.1:${A.rendererPort}/`)).ok; } catch { /* warming */ }
      if (!up) await sleep(500);
    }
    if (!up) die(EX.boot, `dev renderer never served http://127.0.0.1:${A.rendererPort}/ (see logs/renderer.log)`);

    // -- boundary law (bd_2026-11-13-l62): NO driver ensure runs BEFORE the
    // app's first request. The pre-ensure that lived here answered the app's
    // first registered hermes:api /api/status from a warm fork and erased the
    // cold boundary the native-first proof node witnesses; it now runs as the
    // RECOVERY record after that first response is banked (below, after
    // electron start). The boot-modal risk it existed for (a fresh profile's
    // "Installing Python dependencies" outrunning the app's own deadline) is
    // carried there under OUR paint budget instead.
    // -- prebuild the electron main (skill bench recipe), then boot ---------
    if (A.prebuild) {
      execFileSync(path.join(desktop, 'node_modules', '.bin', 'tsc'),
        ['--build', 'tsconfig.electron.json'], { cwd: desktop, stdio: 'ignore', timeout: 300_000 });
      execFileSync(process.execPath, ['scripts/bundle-electron-main.mjs', '--dev'],
        { cwd: desktop, stdio: 'ignore', timeout: 120_000 });
    }
    // App-generation law (field-proven 2026-11-24, bd_2026-11-13-qri, four
    // bench homes): do NOT pass HERMES_DESKTOP_HERMES. In the dev boot the
    // renderer checkout's SOURCE_REPO backend already pins the CLI deterministically
    // (dev rung precedes the override), and the override re-parents the app's
    // ensure to the DEFAULT profile: the boot spawns a root fork at the bench
    // home while the satellite fork from pre-ensure goes orphan, the multiplexer
    // answers every named-profile ticket with `bootstrap binding rejected`, and
    // the renderer sits on the first-run setup modal forever ('Invalid gateway
    // ticket response' storm in logs/electron.log, exit 6 with no pane). The
    // app-repo copy therefore serves BOTH halves in the green era — and the
    // b9b36c9-era app still cannot bench at all (SETUP.md App generation note).
    // App SOURCE rung law (field-proven 2026-11-24, qri-proof20): a bare
    // green-era app-copy checkout has no .venv, so the app's dev source rung
    // (isHermesSourceRoot + findPythonForRoot) finds no interpreter and the
    // resolution answer becomes 'bootstrap-needed' — the renderer wedges on
    // the 'Set up Hermes Desktop' first-run choice modal forever (exit 6).
    // Name the door interpreter explicitly: the same >=3.10 python the door
    // and the engine seeds run under.
    if (!py) {
      try {
        const shimAbs = hermesBin.startsWith('/') ? hermesBin
          : execFileSync('/usr/bin/which', [hermesBin], { encoding: 'utf8' }).trim();
        const shim = fs.readFileSync(shimAbs, 'utf8').slice(0, 4000);
        const m = shim.match(/^exec\s+(\S*python\S*)\b/m);
        if (m && fs.existsSync(m[1])) py = m[1];
      } catch { /* shim unreadable — the door-time probe still runs */ }
    }
    if (!py) {
      for (const cand of ['python3', 'python3.14', 'python3.12', 'python3.10']) {
        try {
          execFileSync(cand, ['-c', 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)']);
          py = cand; break;
        } catch { /* too old or absent */ }
      }
    }
    let pyAbs = py;
    if (py && !py.includes('/')) {
      try { pyAbs = execFileSync('/usr/bin/which', [py], { encoding: 'utf8' }).trim() || py; } catch { /* stays a name */ }
    }
    const electronEnv = buildBenchLaunchEnv(process.env, {
      // The app's proof gate (proof-prewarm-gate.ts) defers the createWindow
      // eager kickoff on this marker — the same value arming the first-terminal
      // reply seam and the observer ledger. One marker, one proof route: the
      // boot env must never leave it unset, or the app-owned prewarm erases
      // the cold first-reply boundary again (review_native HOLD).
      UI2_PROOF_HOME: B.home,
      HERMES_DESKTOP_DEV_SERVER: `http://127.0.0.1:${A.rendererPort}`,
      HERMES_DESKTOP_CDP_PORT: String(A.cdpPort),
      ...(pyAbs ? { HERMES_DESKTOP_PYTHON: pyAbs } : {}),
      HERMES_HOME: B.home, HERMES_GATEWAY_LOCK_DIR: B.locks, WF_RUNS_ROOT: B.runs,
      ...(A.caseName === 'gate' ? { UI2_PROOF_GATE_FAIL_ONCE: '1',
        UI2_PROOF_GATE_POST_DELAY_MS: '2500' } : {}) });
    sup.start('electron', path.join(desktop, 'node_modules', '.bin', 'electron'),
      ['.', `--user-data-dir=${B.userdata}`], { cwd: desktop, env: electronEnv });

    // The fork registers gateway_state.json in the BENCH PROFILE home (the
    // launch profile pins it); the bench root path is accepted too (older
    // homes).
    const statePaths = [path.join(B.profile, 'gateway_state.json'), path.join(B.home, 'gateway_state.json')];
    const desktopLogPath = path.join(B.home, 'logs', 'desktop.log');
    // -- first terminal response (bd_2026-11-13-l62; s20 ordering repair) ----
    // The app boots against a COLD bench, so its first registered
    // hermes:api /api/status gets a terminal answer of its own. The witness
    // is the EARLIEST observer line for that actual request in the app's OWN
    // log — a main-process `[hermes:api ...]` failure line
    // (formatApiRequestFailure → rememberLog — no CDP, no direct fetch) or
    // the app's own `[hermes:api-reply ...]` line — and both kinds form ONE
    // event stream ordered by log position (the order rememberLog appended
    // them). The first line for GET /api/status commits the boundary; a
    // later successful retry NEVER replaces an earlier rejection. Recorded
    // here, BEFORE the driver's own ensure runs below as the separate
    // recovery record; a paint budget that ends with no such line STOPS the
    // run before recovery (below), never reading discovery as readiness.
    {
      const bT0 = Date.now();
      let firstTerminal = null;
      while (!firstTerminal && Date.now() - bT0 < A.paintBudgetMs) {
        const logText = fs.existsSync(desktopLogPath) ? fs.readFileSync(desktopLogPath, 'utf8') : '';
        const terminal = [
          ...parseFirstApiFailureLines(logText).map(f => ({ ...f, outcome: 'rejected', source: 'desktop.log' })),
          ...parseFirstApiReplyLines(logText).map(r => ({ ...r, source: 'desktop.log.reply' })),
        ].filter(e => e.method === 'GET' && e.path === '/api/status').sort((x, y) => x.line - y.line);
        if (terminal.length) firstTerminal = terminal[0];
        else await sleep(500);
      }
      // Demoted (offline control at the pins, P1): the existence of
      // gateway_state.json is discovery — a launch registration carried by a
      // startup read can produce it before ANY request was replied to, and
      // the old registered branch is reply-insensitive (byte-identical
      // payload for pre-ensure and post-recovery states). Recorded
      // separately; discovery alone is never a first terminal reply, and
      // never a readiness gate — see the stop below the recovery marker.
      const discovery = { registered: statePaths.some(p => fs.existsSync(p)), source: 'gateway_state.json' };
      identity.boundary = {
        order: 'no-pre-ensure-before-first-request',
        desktop_log: desktopLogPath,
        first_terminal: firstTerminal || { outcome: 'unobserved',
          note: 'no [hermes:api] failure or [hermes:api-reply] line for GET /api/status within the paint budget — on Linux this line lands only under the mount-after-ready ordering (renderer mounts after the backend reports ready); the run stops BEFORE recovery (reason=no_first_terminal_reply)'},
        discovery,
      };
    }
    // -- recovery, recorded SEPARATELY from that first response ---------------
    // Missing first evidence is a STOP before recovery, not a discovery-based
    // readiness: gateway_state.json can exist before any request was ever
    // answered, and a driver that ensures past the missing fact warms the
    // fork and erases the very boundary it exists to witness. Bank the
    // unobserved record (identity.json below), then bail — the outer finally
    // tears the bench down and the recovery ensure NEVER RUNS.
    if (identity.boundary.first_terminal.outcome === 'unobserved') {
      die(EX.boot, `first terminal line for the app's own GET /api/status never observed in ${desktopLogPath} within the paint budget (reason=no_first_terminal_reply); on Linux it lands only under the mount-after-ready ordering (renderer mounts after the backend reports ready) — discovery recorded separately, never readiness — stopped BEFORE the recovery ensure`);
    }
    // The driver's own (formerly PRE-)ensure now warms the fork under OUR
    // paint budget — paying the fresh-profile bootstrap cost the app's boot
    // modal deadline cannot absorb — and the owner tuple + bench scope ids
    // are banked with it. Idempotent once warm.
    try {
      retryCli(() => execFileSync(hermesBin, ['--profile', BENCH_PROFILE, 'gateway', 'ensure', '--json'],
        { encoding: 'utf8', timeout: A.paintBudgetMs + 30_000, maxBuffer: 8 * 1024 * 1024, env: benchEnv }));
      identity.bench.recovery_ensure = 'ok';
    } catch (e) {
      identity.bench.recovery_ensure = `best-effort failed: ${String(e.stderr || e.message).slice(0, 200)}`;
    }
    {
      const stateFile = statePaths.find(p => fs.existsSync(p));
      let st = null;
      try { st = stateFile && JSON.parse(fs.readFileSync(stateFile, 'utf8')); } catch { /* partial write */ }
      const sockPath = stateFile && path.join(path.dirname(stateFile), 'gateway.sock');
      identity.boundary.recovery = {
        via: `hermes --profile ${BENCH_PROFILE} gateway ensure (idempotent once warm)`,
        owner: st ? { pid: st.pid ?? null, hermes_home: st.hermes_home ?? null } : null,
        state_file: stateFile ?? null,
        sock: sockPath && fs.existsSync(sockPath) ? sockPath : null,
        scope: { profile: BENCH_PROFILE, home: B.home, lock_dir: B.locks, connection_id: 'local' },
      };
    }
    // Trusted inputs are written AFTER the bench backend registers (the fork
    // normalizes config.yaml at boot — a pre-boot write is silently dropped,
    // field-proven). Both keys are read fresh by the door per request; the
    // tray settings-gate is a bootstrap read, so the mid-run reload below
    // re-runs plugin registration with the setting in place.
    {
      const gT0 = Date.now();
      while (!statePaths.some(p => fs.existsSync(p)) && Date.now() - gT0 < 90_000)
        await sleep(500);
      if (!statePaths.some(p => fs.existsSync(p)))
        die(EX.boot, 'bench backend never registered gateway_state.json (see logs/electron.log)');
    }

    for (const [key, value] of [['plugins.entries.hermes-workflows.settings.tray', true]]) {
      // A sibling bench mid-source-update makes EVERY CLI call exit transiently;
      // retry the read/write pair together so `before` and `after` stay coherent.
      const before = retryCli(() => {
        const b = readConfigValue(hermesBin, key, benchEnv, BENCH_PROFILE);
        writeConfig(hermesBin, [key, String(value)], benchEnv, BENCH_PROFILE);
        return b;
      });
      identity.config_touched[key] = { before, after: value, scope: `bench profile ${BENCH_PROFILE} (isolated — shared config untouched)` };
      touched.push(key);
    }

    // -- engine seed (baseline/gate): launch the held-gate graph through the
    // door. The coverage case seeds a FIXTURE CENSUS instead (seed_fixture.py
    // — read-model bytes, no door launch); the door graph stays non-coverage.
    const engSeed = (c.seeds || []).find(s => s.kind === 'engine_seed' && s.method === 'door_run');
    if (!engSeed && !isCoverage) die(EX.preflight, `case ${A.caseName} has no door_run engine seed`);
    const graphFile = path.join(A.outDir, 'seed', 'held-gate.graph.json');
    if (engSeed) fs.writeFileSync(graphFile, JSON.stringify(engSeed.graph, null, 2) + '\n');
    let runId = null;
    if (!hermesAbs.startsWith('/')) {
      try { hermesAbs = execFileSync('/usr/bin/which', [hermesAbs], { encoding: 'utf8' }).trim() || hermesAbs; } catch { /* PATH lookup stays the door's own problem */ }
    }
    // Door interpreter: the CLI shim itself names it (`exec <python> …`), so
    // the seed runs under the SAME interpreter the gateway loads the door
    // with. Fallbacks: UI2_PROOF_PYTHON (hoisted), then a >=3.10 python3 probe
    // (the door uses PEP-604 annotations at def time — system 3.9 dies on them).
    if (!py) {
      try {
        const shim = fs.readFileSync(hermesAbs, 'utf8').slice(0, 4000);
        const m = shim.match(/^exec\s+(\S*python\S*)\b/m);
        if (m && fs.existsSync(m[1])) py = m[1];
      } catch { /* not a readable shim */ }
    }
    if (!py) {
      for (const cand of ['python3', 'python3.14', 'python3.12', 'python3.10']) {
        try {
          execFileSync(cand, ['-c', 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)']);
          py = cand; break;
        } catch { /* too old or absent */ }
      }
    }
    if (!py) die(EX.preflight, 'no >=3.10 interpreter found for the door (set UI2_PROOF_PYTHON)');
    // A case may run its door children through the repo's zero-token fake CLI
    // (tests/fake_hermes.py): not +x, so wrap it with the discovered python.
    let childBin = hermesAbs;
    if (engSeed?.child_binary) {
      const wrapper = path.join(A.outDir, 'seed', 'fake-hermes.sh');
      fs.writeFileSync(wrapper, `#!/bin/sh\nexec ${py} ${path.join(REPO, engSeed.child_binary)} "$@"\n`);
      fs.chmodSync(wrapper, 0o755);
      childBin = wrapper;
    }
    if (engSeed) try {
      runId = execFileSync(py, [path.join(HERE, 'seed_run.py'),
        '--repo', REPO, '--runs-root', B.runs, '--graph-file', graphFile,
        // l8i: a case may launch its seed WITH a lane_key so the captured
        // pill/tray/pane prove the instance-label-first title law.
        ...(engSeed.lane_key ? ['--lane-key', String(engSeed.lane_key)] : []),
        '--wait-held-s', String(engSeed.wait_held_s ?? 25)],
        { encoding: 'utf8', timeout: 60_000,
          env: { ...process.env, WF_RUNS_ROOT: B.runs, HERMES_WF_HERMES_BIN: childBin, HERMES_HOME: B.home, HERMES_GATEWAY_LOCK_DIR: B.locks } }).trim();
    } catch (e) {
      die(EX.api, `engine seed launch failed (seed_run.py): ${String(e.stderr || e.message).slice(0, 400)}`);
    }
    if (engSeed && !runId)
      die(EX.api, 'engine seed produced no run id — an empty expectation would let the ledger join accept zero-page evidence')
    if (runId) {
      identity.seeds.held_gate_run = { kind: 'engine_seed', run_id: runId, graph_sha256: sha256(graphFile),
                                       // l8i: the manifest names the label the captured frames must show.
                                       ...(engSeed.lane_key ? { lane_key: String(engSeed.lane_key) } : {}) };
      seededRuns.push(runId);
    }

    // s20 repair item 3: bank the ACTUAL seeder's id into the manifest NOW —
    // before identity.boundary.runs_witness is written, i.e. before any app
    // /runs response is recorded. The retired split scalar/list contract
    // (a singular runs_witness.expected_run_id the join never read) must not
    // come back: the ledger join consumes exactly this list.
    // s20-native-page-windows: the coverage case seeds a FIXTURE CENSUS (no
    // door_run seeder exists for it), so its roster starts empty HERE and is
    // composed from the fixture batches at the second seed site — same list,
    // same before-the-joined-responses rule, no unconditional door_run die.
    identity.boundary.expected_run_ids = [...seededRuns];
    // Fixture census (coverage case): rows materialized THROUGH the shared
    // read model (wfcommon constants, run_state-acceptable trio + events) so
    // the route — not a mock — counts them. seed_fixture.py prints
    // {ids, names}; ids sort by name-DESC (the traversal contract), names are
    // what the pane rows render.
    const seedFixture = (count, start) => {
      const out = execFileSync(py, [path.join(HERE, 'seed_fixture.py'),
        '--repo', REPO, '--runs-root', B.runs, '--count', String(count), '--start', String(start)],
        { encoding: 'utf8', timeout: 120_000, env: { ...process.env, HERMES_HOME: B.home } });
      try { return JSON.parse(out); }
      catch { die(EX.api, `seed_fixture.py printed non-JSON: ${out.slice(0, 200)}`); }
    };

    // Graph case (bd 33h): materialize the pinned shelf snapshot + the MF1
    // synthetic trio beside the engine seed, then wait for the engine seed to
    // TERMINATE through the shared read model — the strip frames must show an
    // exact ENDED census, never a mid-flight count.
    let graphIds = null;
    if (A.caseName === 'graph') {
      const snap = (c.historical_snapshots || [])[0];
      if (!snap) die(EX.preflight, 'graph case pins no historical_snapshot');
      let seeded;
      try {
        seeded = JSON.parse(execFileSync(py, [path.join(HERE, 'seed_graph.py'),
          '--repo', REPO, '--runs-root', B.runs, '--fixture', snap.fixture,
          '--fixture-sha256', snap.run_json_sha256, '--wait-run', runId],
          { encoding: 'utf8', timeout: 150_000,
            env: { ...process.env, HERMES_HOME: B.home } }).trim().split('\n').pop());
      } catch (e) {
        die(EX.api, `graph fixture seed failed (seed_graph.py): ${String(e.stderr || e.message).slice(0, 400)}`);
      }
      graphIds = { council: seeded.council_run_id, mf1: seeded.mf1_run_id, thr: runId };
      identity.seeds.graph_fixtures = seeded;
    }

    // Inspection case (bd 2026-11-13-jtf): materialize the isolated
    // zero-spawn/refusal/cancelled/interrupted fixtures through the repo's
    // own read model (real efp, real log/prompt bytes) beside the engine
    // seed. Historical records are never touched.
    let inspectIds = null;
    if (A.caseName === 'inspection') {
      try {
        inspectIds = JSON.parse(execFileSync(py, [path.join(HERE, 'seed_inspect.py'),
          '--repo', REPO, '--runs-root', B.runs],
          { encoding: 'utf8', timeout: 120_000,
            env: { ...process.env, HERMES_HOME: B.home } }).trim().split('\n').pop());
      } catch (e) {
        die(EX.api, `inspection fixtures failed (seed_inspect.py): ${String(e.stderr || e.message).slice(0, 400)}`);
      }
      identity.seeds.inspect_fixtures = inspectIds.ids;
    }

    // -- CDP attach; enable decision; reload (skill gotcha wall) ------------
    let cdp = await connectCdp(A.cdpPort, A.rendererPort);
    {
      // Storage can be briefly denied while the first document is replaced by
      // the app boot — bounded retry, then a real failure.
      let stored = 'denied';
      const dT0 = Date.now();
      while (stored !== 'ok' && Date.now() - dT0 < 20_000) {
        stored = await cdp.evl(`(() => { try {
          localStorage.setItem('hermes.desktop.pluginDecisions.v2', JSON.stringify({'hermes-workflows': true}));
          return 'ok';
        } catch { return 'denied' } })()`);
        if (stored !== 'ok') { await sleep(750); cdp = await connectCdp(A.cdpPort, A.rendererPort, 20_000); }
      }
      if (stored !== 'ok') die(EX.boot, 'localStorage never writable on the renderer — enable decision impossible');
    }
    // bd yjp (coverage case): the transport edge is the FORK, not the Fetch
    // domain — plugin REST rides the app's IPC bridge (preload `hermes:api`;
    // field-proven 2026-11-24: Fetch.requestPaused never fires for plugin
    // requests), so the LOADING costume is manufactured by SIGSTOPping the
    // bench fork BEFORE the activation reload: the plugin's first census
    // page then sits unanswered — honestly — until frame 02 thaws it. The
    // mock stays mounted rule-less (a future app generation may move REST to
    // HTTP; the re-arm sites below keep working). Baseline/gate keep their
    // close/reconnect dance byte-for-byte.
    let mock = null;
    // Rules survive session churn: every re-arm re-applies them, and every
    // setRules site records them here (the field-proven #720 lesson — the
    // app's own gateway ensure can restart the fork mid-walk; the pane then
    // wears the boot-failure modal and a rule-less poll dies at 45 s).
    let mockRules = [];
    const armRules = rs => { mockRules = rs; if (mock) mock.setRules(rs); };
    const armMock = async () => {
      mock = await mockRuns(cdp);
      armRules([]);
    };
    // Fork-edge control (coverage): freeze the gateway process itself so
    // every IPC-borne /runs page hangs unanswered. The loop re-stops a
    // ROTATED fork (the app's ensure may SIGKILL+restart a frozen one),
    // holding the loading costume until covThaw.
    let covForkState = null;
    let covThawed = true;
    const covForkPid = () => {
      try { return JSON.parse(fs.readFileSync(covForkState, 'utf8')).pid ?? null; }
      catch { return null; }   // half-written state file mid-rotation
    };
    const covSignal = (pid, sig) => { try { process.kill(pid, sig); return true; } catch { return false; } };
    const covFreeze = async () => {
      let last = null;
      while (!covThawed) {
        const pid = covForkPid();
        if (pid && pid !== last && covSignal(pid, 'SIGSTOP')) last = pid;
        await sleep(300);
      }
    };
    const covFreezeAtEdge = async () => {
      const fT0 = Date.now();
      for (;;) {
        covForkState = [path.join(B.profile, 'gateway_state.json'),
                        path.join(B.home, 'gateway_state.json')].find(p => fs.existsSync(p)) ?? null;
        const pid = covForkState && covForkPid();
        if (pid && covSignal(pid, 'SIGSTOP')) break;
        if (Date.now() - fT0 > A.paintBudgetMs)
          die(EX.boot, 'coverage: fork never registered a usable gateway_state.json — cannot freeze the IPC edge');
        await sleep(500);
      }
      covThawed = false;
      covFreeze();
    };
    const covThaw = async () => {
      covThawed = true;
      await sleep(400);   // let the freeze loop exit first — a STOP landing
                          // after the CONT would re-freeze the edge forever
      const pid = covForkPid();
      if (pid) covSignal(pid, 'SIGCONT');
    };
    if (isCoverage) { await armMock(); await covFreezeAtEdge(); }
    await cdp.send('Page.reload', { ignoreCache: true });
    if (!isCoverage) {
      cdp.ws.close();
      await sleep(1500);
      cdp = await connectCdp(A.cdpPort, A.rendererPort, 60_000);
    } else {
      await sleep(1500);   // keep the session — the armed mock must survive it
    }
    // Boot can re-navigate the window (main restores the dev-server URL after
    // an early reload): be resilient — reconnect and re-paint-probe for up to
    // 60 s instead of trusting one document. On give-up, dump what we are
    // actually attached to (target list + one shot) before dying.
    {
      const pT0 = Date.now();
      for (;;) {
        try { await waitPainted(cdp, 6_000); break; }
        catch (e) {
          if (Date.now() - pT0 > A.paintBudgetMs) {
            try {
              const list = await (await fetch(`http://127.0.0.1:${A.cdpPort}/json`)).json();
              fs.writeFileSync(path.join(A.outDir, 'logs', 'targets-on-fail.json'),
                JSON.stringify(list.map(t => ({ type: t.type, url: t.url })), null, 2));
              await shoot(cdp, A.outDir, '00-diagnostic-unpainted.png');
            } catch { /* diagnostics best-effort */ }
            throw e;
          }
          try { cdp.ws.close(); } catch { /* already gone */ }
          cdp = await connectCdp(A.cdpPort, A.rendererPort, 30_000);
          if (isCoverage) await armMock();   // the session moved — re-arm
        }
      }
    }

    // Checked API attachment (1): the dev-served registry shows the plugin's
    // surfaces registered on the REAL renderer (skill probe). Bounded poll:
    // activation follows the fs-watch push + bundle import and can lag boot.
    let registry = { routes: [], panes: [], directives: [], composer: [] }, records = {};
    // A cold bench profile bootstraps backend deps on first ensure; every
    // attach probe must outlast that install, so the probe budgets ride the
    // paint knob (default 60 s keeps CI-era benches honest; loaded boxes pass
    // --paint-budget 300 and wait accordingly).
    const probeBudgetMs = Math.max(45_000, A.paintBudgetMs);
    // Navigation-tolerant probe eval (field-proven 2026-11-24): an SPA route
    // reset or self-reload under crew load kills an in-flight Runtime.evaluate
    // with 'Inspected target navigated or closed'. Inside a POLL loop that is
    // a miss, not a death: reconnect and hand the loop its no-hit shape.
    const evlPoll = async (expr, fallback) => {
      try { return await cdp.evl(expr); }
      catch (e) {
        const m = String((e && e.message) || e);
        if (!/navigated or closed|WebSocket is not open|socket hang up|target closed|not attached/i.test(m)) throw e;
        await sleep(1200);
        try { cdp.ws.close(); } catch { /* already gone */ }
        cdp = await connectCdp(A.cdpPort, A.rendererPort, 30_000);
        return fallback;
      }
    };
    const rT0 = Date.now();
    while (Date.now() - rT0 < probeBudgetMs) {
      registry = await evlPoll(`(async () => {
        const mod = await import('/src/contrib/registry.ts');
        const reg = mod.registry;
        const names = area => { try { return (reg.getArea(area) || []).map(e => e.id ?? e.name ?? String(e)) } catch { return [] } };
        return { routes: names('routes'), panes: names('panes'),
                 directives: names('transcript.directives'), composer: names('composer.underside') };
      })()`, { routes: [], panes: [], directives: [], composer: [] });
      try {
        records = await cdp.evl(`(async () => {
          const m = await import('/src/contrib/plugins-store.ts');
          const rec = m.$pluginRecords.get();
          return Object.fromEntries(Object.entries(rec).map(([k, v]) => [k, { error: v?.error ?? null, active: !!v?.active }]))
        })()`) || records;
      } catch { /* store shape differs on older builds — registry alone decides */ }
      const attachedNow = registry.panes.some(x => String(x).includes('workflow'));
      if (attachedNow) break;
      await sleep(1500);
    }
    identity.registry = registry;
    identity.plugin_records = records;
    const surfacesWanted = new Set(surfacesFiltered);
    const attached = surfacesWanted.has('pane_workflows') ? registry.panes.some(x => String(x).includes('workflow'))
      : registry.panes.length > 0;
    const postLoadSha = sha256(path.join(B.dplugins, 'plugin.js'));
    identity.plugin.staged_sha256_after_load = postLoadSha;
    if (postLoadSha !== pluginSha)
      die(EX.api, `loaded desktop half drifted from the candidate during boot (${postLoadSha.slice(0,12)} != ${pluginSha.slice(0,12)})`);
    if (!attached) {
      try { await shoot(cdp, A.outDir, '00-diagnostic-unattached.png'); } catch { /* diagnostics are best-effort */ }
      die(EX.api, `plugin API attachment unproven: registry panes=${JSON.stringify(registry.panes)} ` +
          `plugin_records=${JSON.stringify(records).slice(0, 400)} (diagnostic shot in captures/ if present)`);
    }

    // Checked API attachment (2): the seeded run row can ONLY come from
    // GET /api/plugins/hermes-workflows/ — proven by its rendering.
    // Graph case: the pane proof centers on the PINNED shelf snapshot —
    // its row can only render from GET /runs too, and it is the fixture whose
    // projection arithmetic (10/14/28) the case measures.
    // The pane column only becomes real once the splash clears (field-proven:
    // global innerText/clicks pass on DOM UNDER a CONNECTING overlay). The
    // pane-rendered content can only come from GET /api/plugins/hermes-workflows/.
    const paneRegion = { xMin: 440, yMin: 40, bottomMargin: 90 };
    await waitConnected(cdp, probeBudgetMs);
    const shots = [];
    // Field-proven (pair regen try2): route-restore can re-mount the chat
    // empty-state over the pane column exactly between the question hit and
    // the content read — everything painted is then intro-copy + clocks, and
    // the masked content layer lands trivial. Poll the column text until the
    // MASKED layer is non-trivial (shoot's own threshold) before shooting.
    const stableColumnText = async (region, budgetMs = 25_000) => {
      const t0 = Date.now();
      for (;;) {
        const txt = await cdp.evl(columnTextJS(region));
        const masked = maskVolatile(txt, CAPTURE_LITERALS).replace(/\n+/g, '');
        if (masked.length >= 40 || Date.now() - t0 > budgetMs) return txt; // shoot() decides the death
        await sleep(1000);
      }
    };
    // Checked API attachment (2): proven per mode below (baseline/gate: the
    // seeded run row IN THE PANE COLUMN — rows render the run NAME, the id
    // rides card/directive text, not every row; coverage: the whole-census
    // summary rendered over a fixture census that exceeds one page).
    const runName = engSeed ? engSeed.graph.name : null;
    const paneRowNeedle = graphIds ? 'wave6-council' : runName;

    // Registered /runs witness (bd_2026-11-13-l62): pane rows mount ONLY from
    // a resolved listQuery() page — the fetcher walks registered GET
    // /api/plugins/hermes-workflows/runs pages through the app's OWN
    // hermes:api handler (IPC, not a seeded REST/CDP/direct substitute). The
    // handler behind that route is the staged candidate itself; under the
    // coverage case it is the fixture_census wrap of _list_runs, marker-gated
    // (UI2_PROOF_COVERAGE) so it never answers a non-proof gateway. The
    // expected row id below is the independent witness: the pane must render
    // the seeded run, proving the registered route answered through the app.
    identity.boundary.runs_witness = {
      via: 'GET /api/plugins/hermes-workflows/runs through the app-registered hermes:api handler; ' +
           'ACCEPTANCE is the app-ledger page join (runs_witness.page_join) — the needle survives ' +
           'only as the render-effect gate for the pane screenshot, never as the acceptance witness',
      handler: isCoverage ? 'coverage-fixture wrap of _list_runs (staged candidate; marker-gated)'
                          : 'staged candidate dashboard/plugin_api.py',
      // s20 repair item 3: the LIST of live seeded ids (seed_run.py's actual
      // seeder output, all of it pushed at seed time) is banked BEFORE the
      // app responds; the retired split scalar/list contract must not come
      // back — the ledger join consumes exactly this list.
      // seeded at push time (identity.boundary.expected_run_ids, banked at the
      // seed site above, BEFORE the app responds).
      expected_run_ids: identity.boundary.expected_run_ids,
      // s20-native-page-windows: the acceptance below joins under an
      // independent plan of the CONSUMER's walk windows over the census this
      // case materialized (count of controlled rows: door-run seeds for the
      // door cases, the fixture batches here for coverage), with each needle
      // bound to the planned window the pinned ordering/sample law assigns
      // it — all made before the joined responses, never post-hoc from the
      // ledger. A merged single page answering only the first window is red
      // there (missing_planned_page + needle_page_mismatch); the pane's
      // periodic re-walks fold and are disclosed.
      page_plan_law: 'windows of RUNS_PAGE_SIZE from offset 0 (desktop/plugin.js runsIndexFetcher walk law, pinned by the focused paging test) over the controlled census count (buildRunsConsumerPlan), derived before responses; needles visible only inside each window\'s first-8 observer clip (deriveRunsNeedleWindows + first-reply-observer.ts boundedResponseIds)',
      render_effect_gate: paneRowNeedle,
    };
    if (isCoverage) {
      const fixture = (c.seeds || []).find(s => s.kind === 'engine_seed' && s.method === 'fixture_census');
      if (!fixture) die(EX.preflight, `case ${A.caseName} has no fixture_census seed`);

      const COUNT = Number(fixture.count) || 133;
      // Re-click the WORKFLOWS tab until the pane content itself carries
      // `needle`. The pane LIST column is the left column under the tab
      // strip (vision-proven), so the probe is region-free with exact
      // matches — the needle texts here are census-state strings unique on
      // the page. Field-proven recoverances, one budget: (a) route-restore
      // flips the view back after the tab click — re-click every pass;
      // (b) a CONNECTING splash passes global innerText waits — re-wait the
      // attach; (c) the app's gateway ensure loses a restart race and paints
      // the "Hermes couldn't start" modal — click Retry (#720 law; coverage
      // frame 01's first real-app death, fork SIGTERM + status-1 re-ensure).
      // Dumps a diagnostic shot + body excerpt + /runs resource timing on
      // give-up.
      const covPoll = async (needle, shotName, why) => {
        const t0 = Date.now();
        let last = null;
        for (;;) {
          try {
            last = await cdp.evl(locateJS(needle, { exact: true }));
            if (!last.err) return;
          } catch (e) {
            const m = String((e && e.message) || e);
            if (!/navigated or closed|WebSocket is not open|socket hang up|target closed|not attached/i.test(m)) throw e;
            await sleep(1200);
            try { cdp.ws.close(); } catch { /* already gone */ }
            cdp = await connectCdp(A.cdpPort, A.rendererPort, 30_000);
            mock = await mockRuns(cdp);
            mock.setRules(mockRules);   // session moved: same rules back
            last = { err: 'reconnecting' };
          }
          if (Date.now() - t0 > probeBudgetMs) break;
          const modalUp = await cdp.evl(`document.body.innerText.includes("couldn't start")`).catch(() => false);
          if (modalUp) { try { await trustedClick(cdp, 'Retry', { exact: true, ci: true }); } catch { /* modal between frames */ } }
          const occludedBySplash = last.err === 'occluded' && /connecting/i.test(String(last.over || ''));
          if (occludedBySplash) {
            try { await waitConnected(cdp, 15_000); } catch { /* loop budget decides */ }
          }
          try { await trustedClick(cdp, 'workflows', { exact: true, ci: true }); } catch { /* tab not painted yet */ }
          await sleep(1200);
        }
        const diag = await cdp.evl(`(() => ({
          body: (document.body.innerText || '').replace(/\\s+/g, ' ').slice(0, 300),
          runsReqs: performance.getEntriesByType('resource').filter(r => r.name.includes('workflows/runs'))
            .map(r => ({ name: r.name.slice(0, 160), start: Math.round(r.startTime), dur: Math.round(r.duration) })).slice(-6)
        }))()`).catch(() => ({}));
        try { await shoot(cdp, A.outDir, shotName); } catch { /* best effort */ }
        try { fs.writeFileSync(path.join(A.outDir, 'logs', shotName.replace(/\.png$/, '-diag.json')),
                               JSON.stringify({ needle, locate: last, ...diag }, null, 2)); } catch { /* best effort */ }
        die(EX.api, `${why}: ${JSON.stringify(last.err || last)}${last.over ? ` over ${JSON.stringify(last.over)}` : ''} | body=${JSON.stringify((diag.body || '').slice(0, 160))} | runsReqs=${JSON.stringify(diag.runsReqs || [])}`);
      };
      // Scope probe (field-proven #12: hermes:api 403 profile_scope_mismatch
      // survived the satellite home + self-link): talk to the fork directly
      // over its UDS BEFORE the frame walk needs it, and record which
      // selector it accepts — unscoped, ?profile=<bench>, /p/<bench>/api/...
      // prefixed, and /api/profiles.
      try {
        const statePath = [path.join(B.profile, 'gateway_state.json'),
                           path.join(B.home, 'gateway_state.json')].find(p => fs.existsSync(p));
        const st = statePath ? JSON.parse(fs.readFileSync(statePath, 'utf8')) : null;
        const sockDir = statePath ? path.dirname(statePath) : null;
        const sock = sockDir && fs.existsSync(path.join(sockDir, 'gateway.sock'))
          ? path.join(sockDir, 'gateway.sock') : null;
        const hits = {};
        if (sock) {
          for (const [k, u] of Object.entries({
            unscoped: `/api/plugins/hermes-workflows/runs?offset=0&limit=2`,
            named: `/api/plugins/hermes-workflows/runs?offset=0&limit=2&profile=${BENCH_PROFILE}`,
            prefixed: `/p/${BENCH_PROFILE}/api/plugins/hermes-workflows/runs?offset=0&limit=2`,
            profiles: `/api/profiles`,
          })) {
            hits[k] = await new Promise(res => {
              const req = http.request({ socketPath: sock, path: u, method: 'GET',
                                         headers: { host: 'localhost' } },
                r => { let b = ''; r.on('data', d => { b += d; });
                       r.on('end', () => res({ status: r.statusCode, body: b.slice(0, 160) })); });
              req.on('error', e => res({ err: String(e.message).slice(0, 120) }));
              req.setTimeout(5000, () => { req.destroy(new Error('uds timeout')); });
            });
          }
        }
        identity.gateway_scope_probe = { sock, hits, state_pid: st?.pid ?? null, state_home: st?.hermes_home ?? null };
        fs.writeFileSync(path.join(A.outDir, 'logs', 'scope-probe.json'),
                         JSON.stringify(identity.gateway_scope_probe, null, 2) + '\n');
      } catch (e) { identity.gateway_scope_probe = { err: String(e).slice(0, 200) }; }
      try {
        // 01 LOADING: the fork is FROZEN at the edge (SIGSTOP armed before
        // the activation reload), so every IPC-borne /runs page sits
        // unanswered — the pane's one honest costume for a census not yet
        // answered.
        await covPoll('Loading…', '00-diagnostic-loading.png',
                      'loading state never rendered IN THE PANE COLUMN');
        shots.push({ surface: 'pane_workflows', state: 'loading (fork frozen at the IPC edge)',
                     ...(await shoot(cdp, A.outDir, '01-coverage-loading.png', null, await stableColumnText(paneRegion))) });
        // 02 EMPTY: thaw the fork on the unseeded bench — an ANSWERED
        // empty census names the roots it scanned; empty is not loading.
        await covThaw();
        await waitText(cdp, 'No runs', 30_000);
        identity.coverage = {
          edge: 'fork SIGSTOP/SIGKILL at the app IPC bridge; partial fetch served only by the staged bench dashboard API',
          roots_line_seen: await cdp.evl(`document.body.innerText.includes('roots:')`) };
        shots.push({ surface: 'pane_workflows', state: 'empty census answered (roots named)',
                     ...(await shoot(cdp, A.outDir, '02-coverage-empty.png', null, await stableColumnText(paneRegion))) });

        // Seed a >1-page census THROUGH the shared read model, then reload so
        // the pane performs a FRESH page-walk against the real route.
        fixtureIdBatches.push(seeded.ids);
        const seeded = seedFixture(COUNT, 0);
        identity.coverage.fixture = { count: COUNT, first_id: seeded.ids[0],
          last_id: seeded.ids[seeded.ids.length - 1],
          ids_sha256: crypto.createHash('sha256').update(seeded.ids.join('\n')).digest('hex') };
        await cdp.send('Page.reload', { ignoreCache: true });
        await sleep(1500);
        {   // keep the armed session across the reload; re-arm if it moved
          const pT0 = Date.now();
          for (;;) {
            try { await waitPainted(cdp, 8_000); break; }
            catch (e) {
              if (Date.now() - pT0 > A.paintBudgetMs) throw e;
              try { cdp.ws.close(); } catch { /* already gone */ }
              cdp = await connectCdp(A.cdpPort, A.rendererPort, 30_000);
              mock = await mockRuns(cdp);
              mock.setRules(mockRules);   // session moved: same rules back
            }
          }
        }
        await covPoll(`runs ${COUNT} ·`, '00-diagnostic-census.png',
                      'census summary never rendered IN THE PANE COLUMN');
        identity.api_attachment = { via: 'whole-census summary rendered by the pane from GET /runs', counted: COUNT };
        shots.push({ surface: 'pane_workflows', state: `full census: ${COUNT} counted rows (>1 page), all loaded`,
                     ...(await shoot(cdp, A.outDir, '03-coverage-census-full.png', null, await stableColumnText(paneRegion))) });

        // 04/05 the FIRST-PAGE CEILING is gone: the DEEPEST counted row (last
        // position — only reachable from page 2 of the route) renders, and its
        // RECORD opens. The record-page proof is the hoisted style element
        // ONLY WorkflowsPage mounts (plugin.js PolishStyles, one per document).
        const deepest = seeded.names[0];
        await waitText(cdp, deepest, 20_000);
        const rowPt = await locateClickPoint(cdp, deepest);
        shots.push({ surface: 'pane_workflows', state: `counted row ${deepest} rendered past the first 100`,
                     ...(await shoot(cdp, A.outDir, '04-coverage-deepest-row.png', rowPt.rect)) });
        await trustedClick(cdp, deepest);
        // Bind the lookup to the STAGED plugin bytes — identity.plugin.staged,
        // the copy preflight re-hashed against the candidate before boot and
        // boot re-hashed after load: exactly the bytes the app mounts. A fresh
        // read of the INPUT path here could have drifted after staging and
        // would defeat the correct staged digest. The expected props come off
        // the emission itself — never the retired hand-bumped `.3.css`, never
        // a re-typed literal.
        const expectedStyle = await emittedRecordStyle(
          fs.readFileSync(identity.plugin.staged, 'utf8'));
        // Before the shot the OPEN record must be the seeded row itself:
        // sheet identity and the exact seeded run id (GraphView's
        // data-graph-run stamp — the id the read model served for
        // runQuery(id)) must hold in ONE evaluated DOM snapshot. A wrong run
        // wearing the right stylesheet can never satisfy the join, so the
        // shot claim stays truthful by construction.
        const recordPage = recordPageProbe(expectedStyle, seeded.ids[0]);
        let recordUp = false;
        const recT0 = Date.now();
        while (!recordUp && Date.now() - recT0 < 20_000) {
          recordUp = await cdp.evl(recordPage);
          if (!recordUp) await sleep(400);
        }
        if (!recordUp) die(EX.api, `the deepest counted row never opened the seeded record page — no DOM carried the hoisted style ${JSON.stringify(expectedStyle)} AND [data-graph-run="${seeded.ids[0]}"] (shot refused)`);
        shots.push({ surface: 'pane_workflows', state: `record page for ${deepest} opened by runQuery(id): seeded id ${seeded.ids[0]} proven on the emitted sheet ${expectedStyle['data-href']}`,
                     ...(await shoot(cdp, A.outDir, '05-coverage-record-page.png')) });

        // 06 ERROR with cached data: KILL the fork — the fixture rows read
        // `interrupted` (never TERMINAL), so the pane's own 4 s loop trips
        // on a dead gateway (the IPC bridge answers an error, which the
        // Fetch mock could never have laid), and the CACHED CENSUS WINS:
        // rows stay on screen and the failure wears the clickable stale chip.
        const deadPid = covForkPid();
        if (!deadPid || !covSignal(deadPid, 'SIGKILL'))
          die(EX.api, 'coverage: fork pid was unreachable for the error edge');
        await covPoll('stale — retry', '00-diagnostic-error.png',
                      'refetch failure never wore the stale chip IN THE PANE COLUMN');
        if (!(await cdp.evl(`document.body.innerText.includes('runs ${COUNT}')`)))
          die(EX.api, 'a refetch failure evicted the cached census — data must win over error');
        shots.push({ surface: 'pane_workflows', state: 'refetch failed (fork killed): cached census kept, stale chip clickable',
                     ...(await shoot(cdp, A.outDir, '06-coverage-error-cached.png', null, await stableColumnText(paneRegion))) });

        // 07 RECOVERY: the chip's click invalidates the runs key — the walk
        // re-runs from offset 0 and picks up a census that GREW while the
        // gateway was dead (one more fixture row seeded first), so the count
        // moving proves a real re-walk, not a redraw. The app re-ensures the
        // killed fork on its own clock; every chip click is a real
        // invalidation, so repeat until the grown census lands.
        const grown = seedFixture(1, COUNT);
        fixtureIdBatches.push(grown.ids);
        {
          // s20-native-page-windows: the coverage case's EXPECTED ids are the
          // fixture needles at controlled census positions — the route
          // enumerates id/name DESC (wfcommon.iter_run_dirs reverse=True) and
          // the app's observer witnesses the first 8 ids of each page body
          // (boundedResponseIds), so the ids at position 0 and position
          // RUNS_PAGE_SIZE are the observable independent witnesses of the
          // two planned windows. Derived from the seeded batches here —
          // deterministically, before the joined re-walk responds. The
          // engine-less coverage roster IS these needles (banked into the
          // same list the door_run cases seed at the seed site).
          const ranked = deriveRunsNeedleWindows(fixtureIdBatches.flat())
          const n1 = ranked.find(r => r.position === 0)
          const n2 = ranked.find(r => r.position === RUNS_PAGE_SIZE)
          if (!n1 || !n2 || !n1.visible || !n2.visible)
            die(EX.api, `coverage fixture cannot place a needle inside each planned window's observer clip (${JSON.stringify(ranked.slice(0, 2))}/${JSON.stringify(ranked.slice(RUNS_PAGE_SIZE, RUNS_PAGE_SIZE + 1))})`)
          for (const n of [n1, n2]) identity.boundary.expected_run_ids.push(n.id)
          identity.coverage.fixture.needles = [n1, n2].map(n => ({ id: n.id, position: n.position,
            window: `${n.window.offset}|${n.window.limit}` }))
        }
        seedFixture(1, COUNT);
        {
          const rT0 = Date.now();
          for (;;) {
            try { await trustedClick(cdp, 'stale — retry'); } catch { /* chip repainting */ }
            const hit = await cdp.evl(locateJS(`runs ${COUNT + 1} ·`, { exact: true }))
              .catch(() => ({ err: 'probe' }));
            if (!hit.err) break;
            const modalUp = await cdp.evl(`document.body.innerText.includes("couldn't start")`).catch(() => false);
            if (modalUp) { try { await trustedClick(cdp, 'Retry', { exact: true, ci: true }); } catch { /* modal between frames */ } }
            if (Date.now() - rT0 > probeBudgetMs)
              die(EX.api, 'stale chip never cleared — the retry did not re-walk every page');
            await sleep(2000);
          }
        }
        const recovered = await cdp.evl(`(() => { const t = document.body.innerText;
          return { stale: t.includes('stale'), loaded: /loaded \\d+ of/.test(t) }; })()`);
        if (recovered.stale || recovered.loaded)
          die(EX.api, `retry did not fully recover (stale=${recovered.stale} loaded=${recovered.loaded})`);
        shots.push({ surface: 'pane_workflows', state: `retry re-walked every page: census now counts ${COUNT + 1}`,
                     ...(await shoot(cdp, A.outDir, '07-coverage-recovery.png', null, await stableColumnText(paneRegion))) });

        // The marker is adjacent to the staged API, never a production env setting.
        fs.writeFileSync(coverageMarker, '', { flag: 'wx' });
        await waitText(cdp, `loaded 100 of ${COUNT + 1}`, 25_000);
        shots.push({ surface: 'pane_workflows', state: 'page-2 flake: loaded < total shown honestly',
                     ...(await shoot(cdp, A.outDir, '08-coverage-partial-fetch.png', null, await stableColumnText(paneRegion))) });

        // 09 CAP TRUNCATION (carries the #726 DESKTOP REVIEW F1 frame onto the
        // marker edge — its era's Fetch fulfill wiring cannot lay this edge:
        // plugin REST rides the IPC bridge). The staged bench fixture answers
        // EVERY /runs page with one full synthetic window and NO total, so the
        // walk can never cover and the hard page cap (RUNS_MAX_PAGES=30)
        // clips it — the fetcher records truncated:true. The disclosure must
        // be VISIBLE even though no numeric total implies it (the reviewer's
        // UNKNOWN_CAP probe). SYNTHETIC read-model rows, staged-fixture-built
        // at the bench edge — not historical, not a live-engine verdict.
        fs.writeFileSync(coverageMarker, 'cap-clip');
        await waitText(cdp, 'more unknown (page cap)', 30_000);
        if (await cdp.evl(`/loaded \\d+ of/.test(document.body.innerText)`))
          die(EX.api, 'cap clip disclosed through a numeric shortfall — a total leaked into the UNKNOWN_CAP frame');
        identity.coverage.cap_frame = {
          synthetic: 'staged bench fixture: one full 100-row window repeated at every offset (dedup keeps 100 unique), no total — the walk clips at the 30-page cap',
          disclosure: 'first 100 loaded — more unknown (page cap)' };
        shots.push({ surface: 'pane_workflows', state: 'unknown-total cap clip disclosed (truncated, no total)',
                     ...(await shoot(cdp, A.outDir, '09-coverage-cap-truncated.png', null, await stableColumnText(paneRegion))) });

        // 10 PENDING (carries the #726 F4 frame): a POSITIVE counted census
        // with ZERO loaded rows must never wear the 'No runs' costume — the
        // honest frame is 'Runs pending…' + counted-vs-loaded facts + a
        // re-walk button. total 237 is synthetic (the bench actually counts
        // COUNT + 1 — the gap pins the costume is not a misread of the real
        // census); the renderer, plugin and react-query loop are the real
        // ones.
        fs.writeFileSync(coverageMarker, 'pending');
        await waitText(cdp, 'Runs pending', 30_000);
        if (await cdp.evl(`document.body.innerText.includes('No runs')`))
          die(EX.api, 'counted-positive loaded-zero still renders No runs — F4 costume leak');
        identity.coverage.pending_frame = {
          synthetic: 'staged bench fixture: counted total 237 vs zero loaded rows (bench actually counts ' + (COUNT + 1) + ')' };
        shots.push({ surface: 'pane_workflows', state: 'counted-positive, loaded-zero: Runs pending, never No runs',
                     ...(await shoot(cdp, A.outDir, '10-coverage-pending.png', null, await stableColumnText(paneRegion))) });

        // 11 RE-WALK from pending: the button invalidates the runs key; with
        // the marker cleared the REAL staged census answers again — recovery
        // under the same law as frame 07, proving the pending frame is not a
        // dead end.
        fs.rmSync(coverageMarker, { force: true });
        await trustedClick(cdp, 're-walk census — retry');
        await waitText(cdp, `runs ${COUNT + 1} ·`, 25_000);
        if (await cdp.evl(`(() => { const t = document.body.innerText; return t.includes('Runs pending') || /loaded \\d+ of/.test(t); })()`))
          die(EX.api, 'pending re-walk did not fully recover to the real all-loaded census');
        shots.push({ surface: 'pane_workflows', state: 'pending re-walk recovered the real census',
                     ...(await shoot(cdp, A.outDir, '11-coverage-pending-recovered.png', null, await stableColumnText(paneRegion))) });
      } finally {
        fs.rmSync(coverageMarker, { force: true });
        await mock.off();
      }
    } else {
    {
      let wT0 = Date.now();
      let splashWaits = 0, paneReloaded = false;
      for (;;) {
        const hit = await evlPoll(locateJS(paneRowNeedle, { region: paneRegion }), { err: 'reconnecting' });
        if (!hit.err) break;
        if (Date.now() - wT0 > probeBudgetMs) {
          try { await shoot(cdp, A.outDir, '00-diagnostic-pane.png'); } catch { /* best effort */ }
          const loc = await cdp.evl('location.pathname').catch(() => 'unknown');
          die(EX.api, `seeded run row never rendered IN THE PANE COLUMN (${JSON.stringify(hit.err)}${hit.over ? ` over ${JSON.stringify(hit.over)}` : ''}; pathname=${JSON.stringify(loc)}) — diagnostic shot in captures/ if present`);
        }
        // Boot-modal recovery (field-proven): a backend still starting puts
        // the "Hermes couldn't start" modal over the chrome; dismiss it by
        // clicking Retry and keep polling within the probe budget.
        const modalUp = await evlPoll(`document.body.innerText.includes("couldn't start")`, false);
        if (modalUp) { try { await trustedClick(cdp, 'Retry', { exact: true, ci: true }); } catch { /* modal between frames */ } }
        // Splash recovery (field-proven, pair regen): after a route restore the
        // renderer can fall BACK to the CONNECTING splash; the pane poll then
        // burns its whole budget 'no-match' under the overlay (diagnostic shot
        // proves it). Re-wait the attach (bounded) before the next tab click.
        const underSplash = await evlPoll(`(() => {
          const el = document.elementFromPoint(Math.floor(innerWidth/2), Math.floor(innerHeight/2));
          const t = ((el && (el.innerText || el.textContent)) || '').trim().toLowerCase();
          return t.includes('connecting') || t.length === 0;
        })()`, true);
        // Occlusion-class recovery (field-proven, regen try2): the row IS
        // painted under a CONNECTING fragment INSIDE the pane column while
        // viewport-center shows restored chat — the center probe says false.
        // locateJS already reports the covering text: 'occluded over
        // CONNECTING' is direct splash evidence; re-wait attach on it too.
        const occludedBySplash = hit.err === 'occluded' && /connecting/i.test(String(hit.over || ''));
        // Onboarding wedge (field-proven 2026-11-24): a provider-less bench
        // boots into the onboarding wizard ("Let's get you setup… Connect a
        // model provider"), which occludes the pane rows forever. Dismiss it
        // with its own honest button (a plain click — dismissal is not
        // evidence; the ANSWER click stays trusted).
        if (hit.err === 'occluded' && /get you setup|provider/i.test(String(hit.over || ''))) {
          await cdp.evl(`(() => { const b = [...document.querySelectorAll('button')]
              .find(b => (b.innerText||'').includes('choose a provider later'));
            if (b) b.click(); return !!b; })()`).catch(() => false);
          await sleep(500);
        }
        if (underSplash || occludedBySplash) {
          try { await waitConnected(cdp, 15_000); wT0 = Date.now() - probeBudgetMs + 30_000; } catch { /* loop budget decides */ }
          // Splash persistence (field-proven 2026-11-24, crew load): the
          // renderer's WS/ticket exchange can die once at boot and the splash
          // never lifts — ONE bounded document reload after the second
          // splash-wait re-runs the attach from a clean slate.
          if (++splashWaits >= 2 && !paneReloaded) {
            paneReloaded = true;
            try { await cdp.send('Page.reload', { ignoreCache: true }); } catch { /* navigating */ }
            await sleep(2500);
            try { cdp.ws.close(); } catch { /* already gone */ }
            cdp = await connectCdp(A.cdpPort, A.rendererPort, 60_000);
          }
        }
        // Route-restore race (field-proven: diagnostic shows the app restored
        // the chat view AFTER the tab click — SESSIONS active, hero rendered):
        // re-click the sidebar WORKFLOWS tab every poll until the pane column
        // itself carries the seeded row. A startup modal (lock race) gets the
        // bounded Retry treatment — same field-proven lesson.
        try { if (await retryGateIfModal(cdp)) wT0 = Date.now(); } catch { /* eval transient */ }
        try { await trustedClick(cdp, 'workflows', { exact: true, ci: true }); } catch { /* tab not painted yet */ }
        await sleep(1200);
      }
    }
    identity.api_attachment = { via: 'registry + live seeded run row rendered through the plugin API route', run_id: runId };

    // s20 first_registered_request: Runs ACCEPTANCE is the app's own scoped
    // first-reply ledger joined by id — not a rendered-text needle. The app
    // appends every http.result to UI2_PROOF_HOME/ui2-first-reply.jsonl and
    // the registered /runs rows carry bounded response_ids (observer law);
    // the join proves each independently seeded id was carried by an ACTUAL
    // registered response, then the ledger is banked (home-redacted) under
    // boundaries/. A red needle keeps its old meaning: render effect only.
    {
      const runsLedgerPath = path.join(B.home, 'ui2-first-reply.jsonl')
      const seededIds = [...identity.boundary.expected_run_ids]
      // s20-native-page-windows (root defect of the prior shape: the old
      // idsPerPage law planned ceil(seeded-id-count/100) windows — it
      // inferred the
      // consumer's REQUEST windows from the count of SAMPLED witness ids —
      // two unrelated quantities): the INDEPENDENT plan is derived here from
      // the census this case MATERIALIZED — the controlled row set (door-run
      // seeds plus graph fixtures; the fixture batches for coverage, which
      // has no door run) — under the registered consumer's own walk law
      // (buildRunsConsumerPlan, pinned to desktop/plugin.js runsIndexFetcher
      // by the focused paging test), BEFORE any ledger line is read and
      // never post-hoc from the responses. Needle intended windows come from
      // the same controlled state through the pinned ordering/sample law
      // (deriveRunsNeedleWindows): a needle outside its window's first-8
      // observer clip is a case-design red and crashes before polling.
      // The join consumes the FINAL load only: the ledger line-offset mark
      // is taken from the FILE here (never from row contents); boot-era rows
      // (empty answers, pre-seed and knob-frame walks) remain banked frame
      // evidence and are disclosed through slice_from_line — not silently
      // pooled, not silently dropped. The fresh walk is triggered by the
      // same trusted tab click the pane loop itself performs, with the
      // non-terminal row's 4 s refetch loop as the fallback inside a widened
      // budget. runsLedgerAdmission THROWS without a plan: a normal
      // acceptance whose independent plan is absent crashes, it never
      // silently falls back to the plan-less join that let one merged page
      // through.
      const censusIds = [...new Set(isCoverage
        ? fixtureIdBatches.flat()
        : [...seededRuns, ...(graphIds ? [graphIds.council, graphIds.mf1] : [])])]
      const pagePlan = buildRunsConsumerPlan(censusIds.length)
      const rankOf = new Map(deriveRunsNeedleWindows(censusIds).map(r => [r.id, r]))
      const needles = seededIds.map(id => rankOf.get(id)).filter(Boolean)
      for (const n of needles)
        if (!n.visible)
          die(EX.api, `planned needle ${n.id} sits at census position ${n.position} — outside the observer's first-8 clip, can never be witnessed under the sample law (case-design red, not a capture flake)`)
      const fromLine = fs.existsSync(runsLedgerPath)
        ? fs.readFileSync(runsLedgerPath, 'utf8').split('\n').filter(Boolean).length : 0
      try { await trustedClick(cdp, 'workflows', { exact: true, ci: true }); } catch { /* tab already painted */ }
      let joined = null
      let lastJoin = null
      const tJoin = Date.now()
      while (!joined && Date.now() - tJoin < 45_000) {
        const parsed = fs.existsSync(runsLedgerPath)
          ? fs.readFileSync(runsLedgerPath, 'utf8').split('\n').filter(Boolean).slice(fromLine) : []
        lastJoin = runsLedgerAdmission(seededIds, parsed, { profile: BENCH_PROFILE, pagePlan,
          needles: needles.map(n => ({ id: n.id, window: n.window })) })
        if (lastJoin.ok) {
          joined = {
            seeded_run_ids: seededIds,
            page_plan: pagePlan,
            planned_census: {
              count: censusIds.length,
              ids_sha256: crypto.createHash('sha256').update(censusIds.join('\n')).digest('hex'),
              law: isCoverage
                ? 'coverage fixture batches (seed_fixture.py printouts), no door run'
                : 'door-run seed (plus graph fixtures) materialized at the seed site',
              slice_from_line: fromLine,
            },
            needles: lastJoin.needles,
            rewalks: lastJoin.rewalks,
            empty_rows: lastJoin.empty_rows,
            pages: lastJoin.pages.map(p => p.response_ids),
            page_count: new Set(lastJoin.pages.map(p => `${p.offset}|${p.limit}`)).size,
            // per-page identity of every accepted attempt (re-walks included
            // and folded at the window): query, attempt, route, profile,
            // status, channel — no flat pooling anywhere.
            page_identities: lastJoin.pages,
            bounded: true,
          }
        }
        else await sleep(1000)
      }
      if (!joined)
        die(EX.api, `runs_ledger_join: refused ${JSON.stringify((lastJoin && lastJoin.refusals || []).slice(0, 3))} — no registered current-run /runs page joined every banked seeded id under the independent plan ${JSON.stringify(pagePlan)} and needle bindings ${JSON.stringify(needles.map(n => [n.id, n.window]))} after line ${fromLine} of ${runsLedgerPath} in 45s`)
      const banked = path.join(A.outDir, 'boundaries', 'ui2-first-reply.jsonl')
      fs.mkdirSync(path.dirname(banked), { recursive: true })
      fs.writeFileSync(banked, redactHome(fs.readFileSync(runsLedgerPath, 'utf8')))
      joined.ledger = path.relative(A.outDir, banked)
      identity.boundary.runs_witness.page_join = joined
    }

    // 01/02 pane: runs list, then the held-gate run detail. The captured
    // CONTENT of each viewport shot is the pane column's painted text (same
    // region predicate as the locators), volatile-masked into contents/.
    shots.push({ surface: 'pane_workflows',
      state: graphIds ? 'runs list: engine-seeded fan + pinned snapshot + synthetic MF1' : 'runs list, seeded held-gate run',
      ...(await shoot(cdp, A.outDir, '01-pane-runs.png', null, await stableColumnText(paneRegion))) });
    // The first row click is a race, not a proof (field-proven 14:28/14:32/15:12
    // attempts, exit 7): the stableColumnText poll above runs up to 25 s and the
    // pane's 4 s react-query refresh re-renders the list inside that window, so
    // the single trustedClick on the council row legitimately misses. In the
    // graph case the miss is swallowed: the selection loop below is the proof
    // (the measure IS the selection predicate) and re-clicks the row.
    // Baseline/gate keep the strict semantics — no loop behind them.
    try {
      await trustedClick(cdp, paneRowNeedle, { region: paneRegion });
    } catch (e) {
      if (!(graphIds && e instanceof Bail && e.code === EX.capture)) throw e;
    }
    if (graphIds) {
      // 02 the pinned council's GraphView; 03 its fans expanded: projected
      // child pills (critics.0..5), footer attempt ticks, no ghost rings.
      // Row-selection race (field-proven 12:24:33 attempt): trustedClick can
      // land while a react-query refresh reorders the list, so the DETAIL
      // opens the wrong row (shots showed the MF1 trio, and the svg measure
      // then died on 'no svg with >= 14 route groups'). The council run is the
      // only graph on this page with >= 14 route groups, so the measure IS
      // the selection predicate: wrap click -> paint -> expand -> measure in
      // one bounded unit that re-clicks the row until the council svg is on
      // screen, and take 02/03 only once selection is proven.
      let selT0 = Date.now();
      let pageM = null, toggledOk = false, selRecovers = 0, selReloaded = false;
      for (;;) {
        let painted = false;
        const pT0 = Date.now();
        while (!painted && Date.now() - pT0 < 10_000) {
          painted = await cdp.evl(`(() => { const s = [...document.querySelectorAll('svg')]
            .filter(x => x.querySelectorAll('path').length >= 3); return s.length > 0 })()`);
          if (!painted) await sleep(500);
        }
        if (painted) {
          // Selection predicate BEFORE expansion: the static route-identity
          // layer already carries the council's 14 route groups; expansion
          // only adds the ItemCards/pills the post-03 measure counts.
          pageM = await measureGraphSvg(cdp, 14, { dieOnErr: false });
          if (!(pageM && pageM.err)) break;
        }
        // Attach-drop recovery (field-proven 2026-11-24, crew-wave v10
        // attempts a1-a9): a gateway ticket-mint storm mid-walk drops the
        // plugin runtime and the pane column re-renders its intro copy
        // ("Runtime not ready") — from there no row re-click ever repaints
        // the GraphView, and the walk dies exit 6 however quiet the box
        // looked at launch. Recover the same way the pane-row poll does:
        // re-wait the attach bounded, re-click the WORKFLOWS tab, re-grant
        // the selection window. Two recoveries max; the loop still decides.
        const introUp = await cdp.evl(columnTextJS(paneRegion))
          .then(t => /runtime not ready/i.test(t)).catch(() => false);
        if (introUp && selRecovers < 2) {
          selRecovers++;
          try { await waitConnected(cdp, 15_000); } catch { /* the loop budget decides */ }
          try { await trustedClick(cdp, 'workflows', { exact: true, ci: true }); } catch { /* tab not painted yet */ }
          selT0 = Date.now();
          await sleep(900);
          continue;
        }
        if (Date.now() - selT0 > 180_000) {
          try { await shoot(cdp, A.outDir, '00-diagnostic-detail.png'); } catch { /* best effort */ }
          if (!painted) die(EX.api, 'council detail GraphView never painted route paths in the pane');
          die(EX.api, `council detail never became the selection (last: ${JSON.stringify(pageM)}) — diagnostic shot in captures/ if present`);
        }
        // Route-restore class (a8-a10): the pane tab re-claim is part of EVERY
        // failed pass, not only the intro-copy class above — the flip-back to
        // the chat view is silent and the tab click is idempotent once the
        // pane is already up. A ticket-mint flap that never self-heals gets
        // ONE bounded document reload at half budget (same law as the list
        // wait's splash reload): the whole attach re-runs from a clean slate.
        const modalUp = await evlPoll(`document.body.innerText.includes("couldn't start")`, false);
        if (modalUp) { try { await trustedClick(cdp, 'Retry', { exact: true, ci: true }); } catch { /* modal between frames */ } }
        try { await trustedClick(cdp, 'workflows', { exact: true, ci: true }); } catch { /* tab not painted yet */ }
        if (!selReloaded && Date.now() - selT0 > 90_000) {
          selReloaded = true;
          try { await cdp.send('Page.reload', { ignoreCache: true }); } catch { /* navigating */ }
          await sleep(2500);
          try { cdp.ws.close(); } catch { /* already gone */ }
          cdp = await connectCdp(A.cdpPort, A.rendererPort, 60_000);
          selT0 = Date.now();
        }
        // A miss on this re-click is one more failed attempt inside the
        // selection budget (same refresh race as the first click): the budget
        // decides, a transient no-match never aborts the walk.
        try { await trustedClick(cdp, paneRowNeedle, { region: paneRegion }); }
        catch (e) { if (!(e instanceof Bail && e.code === EX.capture)) throw e; }
        await sleep(900);
      }
      shots.push({ surface: 'pane_workflows', state: 'council GraphView (pinned shelf fixture, no fan interaction)',
        ...(await shoot(cdp, A.outDir, '02-pane-council-graphview.png', null, await stableColumnText(paneRegion))) });
      {
        const toggled = await cdp.evl(`(() => {
          const btn = [...document.querySelectorAll('button[aria-label]')].find(b => /fan-out items/i.test(b.getAttribute('aria-label') || ''));
          if (!btn) return null;
          const r = btn.getBoundingClientRect(); return { x: r.x + r.width / 2, y: r.y + r.height / 2 } })()`);
        if (!toggled) die(EX.api, 'no fan-out expand toggle on the page canvas');
        for (const t of ['mouseMoved', 'mousePressed', 'mouseReleased'])
          await cdp.send('Input.dispatchMouseEvent', { type: t, x: toggled.x, y: toggled.y,
            button: t === 'mouseMoved' ? undefined : 'left', clickCount: 1, buttons: t === 'mouseReleased' ? 0 : 1 });
        await sleep(1300);
        toggledOk = true;
      }
      pageM = await measureGraphSvg(cdp, 14);   // post-expansion truth: pills + echoes + crossings
      shots.push({ surface: 'pane_workflows', state: 'council fans expanded on the page canvas (ItemCards + footer ticks)',
        ...(await shoot(cdp, A.outDir, '03-pane-council-expanded.png', null, await stableColumnText(paneRegion))) });
      identity.graph_measurement = { page: pageM };
      identity.graph_measurement.page.projected_pills = identity.graph_measurement.page.projectedPills.filter(n => /^critics\.\d+$/.test(n));
    } else {
    // The gate question must render IN THE DETAIL VIEW: the expanded tray run
    // card shows the same question text (field-proven: shot 02 was 'Loading…'
    // while the question wait passed on the tray card).
    {
      const qT0 = Date.now();
      let qRetryT0 = Date.now();
      for (;;) {
        const hit = await evlPoll(locateJS(engSeed.graph.nodes[1].question, { region: paneRegion }), { err: 'reconnecting' });
        if (!hit.err) break;
        try { if (await retryGateIfModal(cdp)) qRetryT0 = Date.now(); } catch { /* eval transient */ }
        // die only when the wall AND the post-Retry reload grace are both past
        // (Retry budget is bounded, so this cannot spin forever).
        if (Date.now() - qT0 > 30_000 && Date.now() - qRetryT0 > 15_000) {
          try { await shoot(cdp, A.outDir, '00-diagnostic-detail.png'); } catch { /* best effort */ }
          die(EX.api, `held-gate question never rendered IN THE PANE DETAIL (${JSON.stringify(hit.err)}) — diagnostic shot in captures/ if present`);
        }
        await sleep(600);
      }
    }
    shots.push({ surface: 'pane_workflows', state: 'run detail, held gate question',
      ...(await shoot(cdp, A.outDir, '02-pane-run-detail.png', null, await stableColumnText(paneRegion))) });
    }
    } // end non-coverage (baseline/gate/graph) pane list + detail frames

    // -- inspection (bd_2026-11-13-jtf): the 2.0 NodePanel/Timeline grammar --
    // Real-app frames for the ratified state law: sentinel sections hide while
    // the tab sentences keep their honest absence; cancelled keeps words and
    // loses the red (chips, panel, and timeline spine rows); a fan pick reads
    // the ITEM record (fact-swap, item_metrics, index/attempt tail bounds);
    // the ONE 16 KiB tail is exercised through the real dashboard route with
    // ids only; timeline rows select; run/child clocks stay separately named;
    // opt/@crew/model badges and the gate-held badge are preserved, and a live
    // runner parks on a machine timer gate.
    if (A.caseName === 'inspection') {
      const inspCol = () => stableColumnText(paneRegion);
      const pollIn = async (needle, why, ms = 30_000) => {
        const t0 = Date.now();
        for (;;) {
          const hit = await evlPoll(locateJS(needle, { region: paneRegion }), { err: 'reconnecting' });
          if (!hit.err) return;
          if (Date.now() - t0 > ms) {
            try { await shoot(cdp, A.outDir, '00-diagnostic-inspection.png'); } catch { /* best effort */ }
            die(EX.api, `inspection frame precondition failed (${why}): ${JSON.stringify(hit.err)} needle=${JSON.stringify(needle)}`);
          }
          const modalUp = await evlPoll(`document.body.innerText.includes("couldn't start")`, false);
          if (modalUp) { try { await trustedClick(cdp, 'Retry', { exact: true, ci: true }); } catch { /* between frames */ } }
          try { await trustedClick(cdp, 'workflows', { exact: true, ci: true }); } catch { /* tab not painted yet */ }
          await sleep(800);
        }
      };
      const push = async (surface, state, file, clip = null) =>
        shots.push({ surface, state, ...(await shoot(cdp, A.outDir, file, clip, await inspCol())) });
      const clickTab = async (t) => { await trustedClick(cdp, t, { region: paneRegion, exact: true }); await sleep(600); };
      const openRun = async (rowNeedle) => {
        await pollIn(rowNeedle, 'run row on the pane list', 45_000);
        await trustedClick(cdp, rowNeedle, { region: paneRegion });
        await sleep(1200);
      };
      const railRect = async () => {
        const r = await cdp.evl(`(() => {
          const lbl = [...document.querySelectorAll('div,span')].find(e =>
            (e.innerText||'').trim() === 'timeline' && e.getBoundingClientRect().x > 440);
          const rail = lbl && lbl.closest('.w-60');
          if (!rail) return null;
          const q = rail.getBoundingClientRect();
          return { x: q.x, y: Math.max(40, q.y), width: q.width,
                   height: Math.min(q.height, innerHeight - 60) } })()`);
        if (!r) die(EX.api, 'timeline rail never painted');
        return r;
      };
      // Trusted click scoped INSIDE the timeline rail (rail row, not the card
      // of the same name): dispatch at the rail row's own rect center.
      const clickRailRow = async (rowId) => {
        const pt = await cdp.evl(`(() => {
          const lbl = [...document.querySelectorAll('div,span')].find(e =>
            (e.innerText||'').trim() === 'timeline' && e.getBoundingClientRect().x > 440);
          const rail = lbl && lbl.closest('.w-60');
          if (!rail) return null;
          const btn = [...rail.querySelectorAll('button')].find(b =>
            (b.innerText||'').trim().startsWith(${JSON.stringify(rowId)}));
          if (!btn) return null;
          const r = btn.getBoundingClientRect();
          return { x: r.x + r.width / 2, y: r.y + r.height / 2 } })()`);
        if (!pt) die(EX.api, `timeline row ${JSON.stringify(rowId)} not found in the rail`);
        for (const t of ['mouseMoved', 'mousePressed', 'mouseReleased'])
          await cdp.send('Input.dispatchMouseEvent', { type: t, x: pt.x, y: pt.y,
            button: t === 'mouseMoved' ? undefined : 'left', clickCount: 1,
            buttons: t === 'mouseReleased' ? 0 : 1 });
        await sleep(800);
      };

      // (03) live parked machine gate on the engine seed (02 already holds
      // the human gate — 'gate held' badge, verbatim question).
      await pollIn('park-gate', 'parked timer gate card on the engine seed');
      await trustedClick(cdp, 'park-gate', { region: paneRegion });
      await pollIn('kind: timer', 'parked fact section in the panel');
      await push('nodepanel', 'live PARKED timer gate: parked fact section (kind timer) on a live runner — park frame from the REAL park_gate mirror', '03-panel-parked.png');

      // (04-08) insp-fan: badges, cancelled-vs-failed census, timeline.
      await openRun('insp-fan');
      await pollIn('workers', 'fan node card on the page canvas');
      await pollIn('as @crew', 'profile badge preserved on the card');
      await pollIn('luna-test', 'model tag preserved on the card');
      await pollIn('opt', 'opt badge preserved (isolated def key — the only honest carrier; the door closed key set has no optional)');
      await push('pane_workflows', 'fan run detail: opt/@profile/model badges preserved on cards; failed census word; run-wall header clock', '04-pane-fan-detail.png');
      await push('timeline', 'timeline rail: child spans, real provider_400 RED, node.failed(cancelled)+node.cancelled NEUTRAL, released gate span, run-wall axis label + child-wall row labels', '05-timeline-insp-fan.png', await railRect());
      await clickRailRow('sole');
      await pollIn('provider rejected the payload (isolated fixture)', 'sole record opened by the timeline row click');
      await push('timeline', 'timeline row click selected sole — the selection contract on the real surface', '06-timeline-selected.png', await railRect());
      await push('nodepanel', 'panel from the timeline pick: a real failure keeps the red (error verbatim)', '07-panel-sole-failed.png');
      await trustedClick(cdp, 'workers', { region: paneRegion });
      await pollIn('items ·', 'fan items row in the panel');
      await pollIn('1 cancelled', 'fanSummary cancelled bucket — its own neutral census word, never folded into failed');
      await push('nodepanel', 'fan node panel: N/M terminal + ·1 cancelled summary, chips; no child metric rows -> no vitals line (honest absence, MF1)', '08-panel-workers.png');

      // (09-13) fan pick: the ITEM record is the FACTS owner, and the ONE
      // tail carries index/attempt — the 16 KiB window proven by its own
      // bytes (HEAD ages out, TAIL rides).
      await trustedClick(cdp, 'beta-item', { region: paneRegion });
      await pollIn('BETA-400-CAPTURE', 'picked item log served by the ONE route with index bounds');
      await push('nodepanel', 'picked provider_400 item: FACTS swapped to the item record, Log default, attempt+basename header, route tail verbatim', '09-panel-item-400.png');
      await trustedClick(cdp, 'gamma-item', { region: paneRegion });
      await pollIn('stopped: owner cancel (isolated fixture)', 'cancelled item keeps its words');
      await push('nodepanel', 'picked cancelled item: its OWN neutral cancelled identity — words stay, red gone (fold F3)', '10-panel-item-cancelled.png');
      await clickTab('Final');
      await pollIn('cleaned up halfway', 'cancelled item final words');
      await push('nodepanel', 'Final tab: a cancelled death keeps its last words, neutral tone', '11-panel-item-final.png');
      await trustedClick(cdp, 'alpha-item', { region: paneRegion });
      await clickTab('Log');
      await pollIn('attempt 2 · workers.0.a2.log', 'attempt + basename header from the item record');
      await push('nodepanel', 'the ONE 16 KiB tail: TAIL-MARKER rides, HEAD-MARKER aged out of the window (route fetch; ids+index+attempt only, never a path)', '12-panel-item-logtail.png');
      await clickTab('Prompt');
      await pollIn('PROMPT-BODY-INSPECT', 'prompt tab tails the record-named prompt file through the same route');
      await push('nodepanel', 'Prompt tab: the A1 prompt file verbatim — not a second assembler', '13-panel-item-prompt.png');

      // (14-15) isolated zero-spawn and refusal records.
      await openRun('insp-zero');
      await pollIn('spawner', 'zero-spawn card');
      await trustedClick(cdp, 'spawner', { region: paneRegion });
      await pollIn('log: unknown', 'honest absence sentence on the Log tab');
      await push('nodepanel', 'red zero-spawn record: error verbatim (red), attempts 0 (the real zero the record carries), log: unknown', '14-panel-zero-spawn.png');
      await openRun('insp-refusal');
      await pollIn('asker', 'refusal card');
      await trustedClick(cdp, 'asker', { region: paneRegion });
      await pollIn('window_spent', 'refusal stamp verbatim');
      await push('nodepanel', 'refusal stamp reads verbatim beside the death facts (the #584 law, real record)', '15-panel-refusal.png');

      // (16) interrupted: an unfinished record with no live runner.
      await openRun('insp-mid');
      await pollIn('slow', 'mid-flight card');
      await push('pane_workflows', 'interrupted run detail: running record, dead runner — never painted done (row word proven on the list frame)', '16-pane-interrupted.png');

      identity.inspection = {
        fixtures: inspectIds && inspectIds.ids,
        markers: { tail: 'TAIL-MARKER-INSPECT-BOUNDED-WINDOW', head_aged_out: 'HEAD-MARKER-INSPECT-AGED-OUT',
                   beta: 'BETA-400-CAPTURE', gamma: 'GAMMA-CANCELLED-CAPTURE', prompt: 'PROMPT-BODY-INSPECT' },
        route: 'GET /runs/{run}/nodes/workers/log?kind=log|prompt&tail=16384[&index=N&attempt=N] — ids only; the path is resolved from the record, contained to <run>/logs',
        healed: 'run.lock_healed rides insp-fan/events.jsonl (journal evidence pinned in the seed bytes); it is not a plugin DOM surface and is disclosed, not painted',
      };
    }

    // -- gate modal (bd_2026-11-13-qri): ONE decision surface, real trusted
    // click, REAL pending (the answer POST is held at Fetch interception so
    // the 'Saving answer…' frame is painted truthfully, not staged), durable
    // saved receipt, and the toast's 'View exact gate' jump proven from a
    // different route. kill_runner_after_hold: the isolated runner dies at the
    // hold BEFORE the answer, so the events ledger must stay byte-identical
    // afterwards — "nothing restarted" verified for THIS tested runner only.
    if (surfacesWanted.has('gate_modal')) {
      const gateDef = (engSeed.graph.nodes || []).find(n => n.type === 'gate');
      if (!gateDef) die(EX.preflight, 'gate case seed graph carries no gate node');
      const runDir = path.join(B.runs, runId);
      const shaFile = f => crypto.createHash('sha256').update(fs.readFileSync(f)).digest('hex');
      const eventsBefore = shaFile(path.join(runDir, 'events.jsonl'));
      if (engSeed.kill_runner_after_hold) {
        try {
          const pid = parseInt(fs.readFileSync(path.join(runDir, 'wf.pid'), 'utf8').trim(), 10);
          if (pid) process.kill(pid, 'SIGKILL');
        } catch { /* already gone: the tested shape is a dead runner */ }
      }
      // 07: the held frame — verbatim question, declared requester, options.
      // One pre-dismiss of the onboarding wizard (same honest button): the
      // held frame must not wear it and waitText would match UNDER it.
      await cdp.evl(`(() => { const b = [...document.querySelectorAll('button')]
          .find(b => (b.innerText||'').includes('choose a provider later'));
        if (b) b.click(); return !!b; })()`).catch(() => false);
      await waitText(cdp, gateDef.question, 20_000);
      const heldCell = await cdp.evl(`(() => {
        const els = [...document.querySelectorAll('div,section')].filter(e =>
          (e.innerText || '').includes(${JSON.stringify(gateDef.question)})
          && (e.innerText || '').includes('requester:'));
        const cell = els.sort((a, b) => a.innerText.length - b.innerText.length)[0];
        if (!cell) return null;
        const r = cell.getBoundingClientRect();
        return { x: r.x, y: r.y, width: r.width, height: r.height };
      })()`) || await rectOf(cdp, gateDef.question);
      if (!heldCell) die(EX.capture, 'held gate cell never rendered on the record page');
      shots.push({ surface: 'gate_modal', state: 'held: question, requester, option buttons',
        ...(await shoot(cdp, A.outDir, '07-gate-held.png', heldCell)) });
      // The answer POST rides the app's IPC bridge: since app b9b36c9 plugin
      // REST goes through the 'hermes:api' remote method, so an in-flight
      // POST is INVISIBLE to CDP Fetch interception (field-proven 2026-11-24:
      // 'answer POST never paused' though the answer landed). The frames are
      // REAL server-side transport instead: the fork runs with
      // UI2_PROOF_GATE_FAIL_ONCE (the first click meets a typed {ok:false}
      // refusal from the door BEFORE any write — the error frame is the
      // rendered failure, options come back retryable) and
      // UI2_PROOF_GATE_POST_DELAY_MS (the second click's response stays
      // in-flight while the door sleeps after its durable write — a genuinely
      // slow door, not a staged picture). The SECOND click answers.
      await trustedClick(cdp, gateDef.options[0], { exact: true });
      await waitText(cdp, 'Gate answer failed', 10_000);
      const retryCell = await rectOf(cdp, 'Gate answer failed');
      const retryOpt = await rectOf(cdp, gateDef.options[0], { exact: true });
      if (!retryOpt) die(EX.capture, 'options not retryable after an ok:false answer — error state swallowed the gate');
      if (await cdp.evl(`!!document.querySelector('[data-gate-receipt]')`))
        die(EX.capture, 'ok:false rendered a saved receipt — error is not a successful mutation');
      shots.push({ surface: 'gate_modal', state: 'error: real fail-once door answer -> inline failure + retryable options, no receipt',
        ...(await shoot(cdp, A.outDir, '08b-gate-error.png', retryCell || retryOpt)) });
      // The fail-once ERROR toast is user-cleared and stays; the notification
      // stack renders later arrivals as collapsed 'older' items, which is
      // exactly how the success receipt toast escaped both the '◇ ' needle
      // and every container scan (notifications.tsx slice(1); field-proven
      // qri-proof22/23/24 body dumps). Dismiss it so the success toast is
      // the live top notification when the second answer lands.
      const dismissed = await cdp.evl(`(() => {
        const namesError = b => { let n = b;
          for (let i = 0; i < 6 && n.parentElement; i++) { n = n.parentElement;
            if ((n.innerText || '').includes('Gate answer failed')) return true; }
          return false; };
        for (const b of document.querySelectorAll('button[aria-label="Dismiss notification"]'))
          if (namesError(b)) { b.click(); return true; }
        for (const b of document.querySelectorAll('button'))
          if ((b.innerText || '').trim() === 'Clear all') { b.click(); return true; }
        return false;
      })()`);
      if (!dismissed) die(EX.capture, 'fail-once error toast present but undismissable — the success toast would stack behind it');
      await sleep(500);
      await trustedClick(cdp, gateDef.options[0], { exact: true });
      // ONE tight interleaved poll from the click instant: the success toast
      // auto-expires seconds after the response (TTL measured live,
      // qri-proof22/23 — sequential phases lost it), so the pending frame,
      // the duplicate-prevention check and the toast ride the same 150 ms
      // loop. Order of shots stays 08 -> 10.
      // 10's locator keys on the run/gate ledger line — the ONLY string the
      // toast carries and the receipt card never renders (the card shows
      // question/requester/answer/time; a structural 'Answer saved' walk
      // alone matched the card — field-proven, qri-proof21 frame 10).
      const ledgerNeedle = runId + ' / ' + gateDef.id;
      let toast = null;
      let pending = null;
      const tT0 = Date.now();
      while (Date.now() - tT0 < 15_000 && (!toast || !pending)) {
        if (!pending) {
          const r = await rectOf(cdp, 'Saving answer…').catch(() => null);
          if (r) {
            if (await cdp.evl(`(() => { const b = [...document.querySelectorAll('button')]
                .find(b => (b.innerText||'').trim() === ${JSON.stringify(gateDef.options[0])});
              return !!b && !b.disabled; })()`))
              die(EX.capture, 'options stayed enabled while the answer POST was in flight — duplicate prevention missing');
            shots.push({ surface: 'gate_modal', state: 'pending: response in-flight on the door bench delay, options disabled (duplicate prevention)',
              ...(await shoot(cdp, A.outDir, '08-gate-pending.png', r)) });
            pending = true;
          }
        }
        if (!toast) {
          toast = await cdp.evl(`(() => {
            const btns = [...document.querySelectorAll('button')].filter(b =>
              (b.innerText || '').trim() === 'View exact gate');
            for (const b of btns) {
              let n = b;
              for (let i = 0; i < 7 && n.parentElement; i++) {
                n = n.parentElement;
                if ((n.innerText || '').includes(${JSON.stringify(ledgerNeedle)})) break;
              }
              const txt = (n.innerText || '');
              if (!txt.includes(${JSON.stringify(ledgerNeedle)})) continue;
              if (!txt.includes('Answer saved') || !txt.includes('Approve review')
                  || !/\\d{4}-\\d{2}-\\d{2}T/.test(txt)) return null;
              const r = n.getBoundingClientRect();
              if (r.width === 0 || r.height === 0) continue;
              return { x: r.x, y: r.y, width: r.width, height: r.height, text: txt };
            }
            return null;
          })()`);
          if (toast) {
            delete toast.text;
            shots.push({ surface: 'gate_modal', state: 'success toast: answer saved + exact answer + requester + run / gate + stamped time, action View exact gate',
              ...(await shoot(cdp, A.outDir, '10-gate-toast.png', toast)) });
          }
        }
        if (!toast) await sleep(150);
      }
      if (!pending) die(EX.capture, 'never observed the real pending frame (Saving answer…)');
      if (!toast) {
        const bodyDump = await cdp.evl(`document.body.innerText.slice(0, 6000)`);
        fs.writeFileSync(path.join(A.outDir, 'logs', 'toast-miss-body.txt'), String(bodyDump));
        die(EX.capture, 'no notification element carried the run / gate ledger line within 15s; body dump in logs/toast-miss-body.txt');
      }
      // 09: the durable saved receipt (recorded answer, scoped copy).
      await waitText(cdp, 'Answer saved', 20_000);
      const receipt = await cdp.evl(`(() => {
        const el = document.querySelector('[data-gate-receipt]');
        if (!el) return null;
        const r = el.getBoundingClientRect();
        return { x: r.x, y: r.y, width: r.width, height: r.height };
      })()`);
      if (!receipt) die(EX.capture, 'saved receipt surface [data-gate-receipt] absent after the answer');
      // Receipt time contract (review-2 Q1/Q2): the rendered receipt carries
      // the door-stamped Answered timestamp — who/WHAT/WHEN, not a bare word.
      const receiptText = await cdp.evl(`(() => {
        const el = document.querySelector('[data-gate-receipt]');
        return el ? (el.innerText || '') : '';
      })()`);
      if (!/Answered · \d{4}-\d{2}-\d{2}T/.test(receiptText))
        die(EX.capture, `saved receipt lacks the door-stamped Answered time: ${JSON.stringify(receiptText)}`);
      shots.push({ surface: 'gate_modal', state: 'saved: Answer saved receipt, exact answer, door-stamped Answered time, nothing-restarted scope note',
        ...(await shoot(cdp, A.outDir, '09-gate-saved.png', receipt)) });
      // Identity proof: leave the record entirely, then take the toast's (or
      // the receipt's) View exact gate — the route must return to THIS run's
      // gate cell showing the durable receipt, never a bare list.
      await trustedClick(cdp, 'SESSIONS', { exact: true });
      let view = toast && await cdp.evl(`(() => {
        const btns = [...document.querySelectorAll('button')].filter(b =>
          (b.innerText || '').trim() === 'View exact gate');
        const b = btns[btns.length - 1];
        if (!b) return null;
        const r = b.getBoundingClientRect();
        return r.width > 0 ? { x: r.x + r.width / 2, y: r.y + r.height / 2 } : null;
      })()`);
      if (view) {
        for (const t of ['mouseMoved', 'mousePressed', 'mouseReleased'])
          await cdp.send('Input.dispatchMouseEvent', { type: t, x: view.x, y: view.y,
            button: t === 'mouseMoved' ? undefined : 'left', clickCount: 1,
            buttons: t === 'mouseReleased' ? 0 : 1 });
      } else {
        await trustedClick(cdp, 'WORKFLOWS', { exact: true });
        await trustedClick(cdp, runName, { region: paneRegion });
        view = await cdp.evl(`(() => {
          const btns = [...document.querySelectorAll('button')].filter(b =>
            (b.innerText || '').trim() === 'View exact gate');
          const b = btns[0];
          if (!b) return null;
          const r = b.getBoundingClientRect();
          return { x: r.x + r.width / 2, y: r.y + r.height / 2 };
        })()`);
        if (view) for (const t of ['mouseMoved', 'mousePressed', 'mouseReleased'])
          await cdp.send('Input.dispatchMouseEvent', { type: t, x: view.x, y: view.y,
            button: t === 'mouseMoved' ? undefined : 'left', clickCount: 1,
            buttons: t === 'mouseReleased' ? 0 : 1 });
      }
      if (!view) die(EX.capture, 'no View exact gate control remained to click');
      await waitText(cdp, gateDef.question, 20_000);
      const back = await cdp.evl(`!!document.querySelector('[data-gate-receipt]')`);
      if (!back) die(EX.capture, 'View exact gate did not land on the exact gate receipt');
      // Read back the recorded bytes: exact answer, _ui provenance, and the
      // untouched event ledger — the answer was RECORD-only on this path.
      const gatesRec = JSON.parse(fs.readFileSync(
        path.join(runDir, 'gates', `${gateDef.id}.json`), 'utf8'));
      const identityLine = {
        run_id: runId, gate_id: gateDef.id, answer: gatesRec.answer,
        _ui: gatesRec._ui === true,
        events_sha_before: eventsBefore, events_sha_after: shaFile(path.join(runDir, 'events.jsonl')),
        gate_node_committed: fs.existsSync(path.join(runDir, 'nodes', `${gateDef.id}.json`))
      };
      if (gatesRec.answer !== gateDef.options[0] || gatesRec._ui !== true)
        die(EX.capture, `answer read-back mismatch: ${JSON.stringify(identityLine)}`);
      if (identityLine.events_sha_before !== identityLine.events_sha_after)
        die(EX.capture, 'events ledger MOVED on the answer path — nothing-restarted claim false for this seed');
      if (identityLine.gate_node_committed)
        die(EX.capture, 'the killed runner consumed the answer — the seed is no longer isolated');
      identity.gate_answer = identityLine;
      const afterRect = await cdp.evl(`(() => {
        const el = document.querySelector('[data-gate-receipt]');
        if (!el) return null;
        const r = el.getBoundingClientRect();
        return { x: r.x, y: r.y, width: r.width, height: r.height };
      })()`) || await rectOf(cdp, gateDef.question);
      shots.push({ surface: 'gate_modal', state: 'after View exact gate: exact receipt re-rendered from the read model',
        ...(await shoot(cdp, A.outDir, '11-gate-after-view.png', afterRect)) });
    }

    // 03/04 directive card: seed one real assistant turn, open its session,
    // find the plugin's card (its 'Open in Workflows' action is the stable
    // hook — plugin.js:554) in the message stream.
    const cardSeed = (c.seeds || []).find(s => s.kind === 'engine_seed' && s.method === 'oneshot_echo');
    if (cardSeed && surfacesWanted.has('directive_card')) {
      const ask = path.join(A.outDir, 'seed', 'ask.txt');
      // The graph case echoes ALL THREE run ids in one assistant turn — one
      // session, three cards, the same shared grammar on each mount.
      fs.writeFileSync(ask, graphIds
        ? `Echo these lines verbatim and nothing else:\n` +
          [graphIds.council, graphIds.thr, graphIds.mf1].map(i => `::workflow{id="${i}"}`).join('\n') + '\n'
        : `Echo this line verbatim and nothing else:\n::workflow{id="${runId}"}\n`);
      // --source desktop: the app's session list shows titled, desktop-sourced
      // sessions; a bare --oneshot stores source=oneshot WITHOUT a title and
      // the list filters it out (field-proven: state.db source columns).
      const chatArgs = ['--profile', BENCH_PROFILE, 'chat', '--query-file', ask, '--oneshot', '-Q', '--source', 'desktop'];
      if (cardSeed.model) chatArgs.push('-m', cardSeed.model);
      if (cardSeed.provider) chatArgs.push('--provider', cardSeed.provider);
      let cardSession = null;
      let cardSessionErr = '';
      {
        const r = spawnSync(hermesAbs, chatArgs, {
          encoding: 'utf8', timeout: 240_000, maxBuffer: 32 * 1024 * 1024, env: benchEnv });
        if (r.error || r.status !== 0) {
          die(EX.api, `directive card seed failed (hermes chat oneshot): ${String(r.stderr || r.error?.message).slice(0, 300)}`);
        }
        cardSession = r.stdout || '';
        cardSessionErr = r.stderr || '';
      }
      fs.writeFileSync(path.join(A.outDir, 'seed', 'oneshot-output.txt'), cardSession + '\n--- stderr ---\n' + cardSessionErr);
      const sidMatch = `${cardSessionErr}\n${cardSession}`.match(/session_id:\s*(\S+)/);
      identity.seeds.directive_card_echo = { kind: 'engine_seed', method: 'oneshot_echo',
        ask_sha256: sha256(ask), stdout_sha256: crypto.createHash('sha256').update(cardSession).digest('hex'),
        session_id: sidMatch ? sidMatch[1] : null,
        model: cardSeed.model || 'seat-default' };
      // The session list caches at page load — reload so the freshly seeded
      // one-shot (written straight to the bench store) is in the list.
      await cdp.send('Page.reload', { ignoreCache: true });
      cdp.ws.close();
      await sleep(2000);
      cdp = await connectCdp(A.cdpPort, A.rendererPort, 60_000);
      await waitPainted(cdp, A.paintBudgetMs);
      // Field-proven (set-1c): Page.reload can land the renderer's IPC
      // bootstrap mid gateway-ticket refresh ('Invalid gateway ticket
      // response' in renderer.log); the SESSIONS list stays empty through
      // that retry window, so the attach probe must be waited here — the
      // old hardcoded 20s row window lost it under crew load.
      await waitConnected(cdp, probeBudgetMs);
      await trustedClick(cdp, 'sessions', { exact: true, ci: true });
      // Row titles are summarized (never the raw ask); in a fresh bench home
      // the ONLY session is the seeded echo — click the topmost row-shaped
      // element in the sidebar column (title + relative-time pattern).
      let rowHit = null;
      let rowT0 = Date.now();
      let rowReloads = 0;
      while (!rowHit) {
        const modalUp2 = await evlPoll(`document.body.innerText.includes("couldn't start")`, false);
        if (modalUp2) { try { await trustedClick(cdp, 'Retry', { exact: true, ci: true }); } catch { /* between frames */ } }
        rowHit = await evlPoll(`(async () => {
          const cand = [...document.querySelectorAll('div,li,button,a')]
            .map(n => ({ n, t: (n.innerText || '').trim() }))
            .filter(({ n, t }) => {
              // session row shape = title line + relative-time line (field-proven:
              // a bare /now/ hit 'runs unkNOW' — the pane stats line). Require a
              // second line whose WHOLE trimmed text is a relative-time token.
              if (!t || t.length > 120) return false;
              const lines = t.split('\\n').map(s => s.trim()).filter(Boolean);
              if (lines.length < 2) return false;
              return /^(?:now|just now|\\d+\\s*(?:s|sec|secs?|m|min|mins?|h|hr|hrs?|hour|hours?|d|day|days?)\\s*ago)$/i.test(lines[lines.length - 1]);
            })
            .filter(({ n }) => { const r = n.getBoundingClientRect(); return r.width > 60 && r.height > 16 && r.x < 420 && r.y > 40; })
            .sort((a, b) => a.n.getBoundingClientRect().y - b.n.getBoundingClientRect().y);
          const leaf = cand.find(({ n }) => !cand.some(o => o.n !== n && n.contains(o.n))) ?? cand[0];
          if (!leaf) return null;
          const el = leaf.n;
          el.scrollIntoView({ block: 'center' });
          await new Promise(r => setTimeout(r, 350));
          const r = el.getBoundingClientRect();
          return { x: r.x + r.width / 2, y: r.y + r.height / 2, t: leaf.t.slice(0, 60) };
        })()`, null);
        if (rowHit) break;
        if (Date.now() - rowT0 > probeBudgetMs) {
          if (!rowReloads++) {
            // Field-proven (set-1c): the first reload can land the ticket-
            // refresh window and wedge the INITIAL list load — recover once,
            // fresh budget, and keep probing.
            await cdp.send('Page.reload', { ignoreCache: true });
            cdp.ws.close();
            await sleep(2000);
            cdp = await connectCdp(A.cdpPort, A.rendererPort, 60_000);
            await waitPainted(cdp, A.paintBudgetMs);
            await waitConnected(cdp, probeBudgetMs);
            await trustedClick(cdp, 'sessions', { exact: true, ci: true });
            rowT0 = Date.now();
          } else {
            break;
          }
          continue;
        }
        // Pane-loop discipline: re-click SESSIONS every poll to ride route
        // resets and reconnect churn (boot-modal Retry rides the loop head).
        try { await trustedClick(cdp, 'sessions', { exact: true, ci: true }); } catch { /* view already there */ }
        await sleep(750);
      }
      if (!rowHit) {
        try { await shoot(cdp, A.outDir, '00-diagnostic-sessions.png'); } catch { /* best effort */ }
        const sb = await cdp.evl(`document.body.innerText.slice(0, 900)`).catch(() => '');
        die(EX.api, `seeded one-shot session row not found in the SESSIONS list — diagnostic shot + body text in ${JSON.stringify(sb).slice(0, 900)}`);
      }
      identity.seeds.directive_card_echo.session_row_hit = rowHit;
      {
        // Click + assert, re-located on failure: a title-summary refresh can
        // re-measure the virtualized row between rect and button-down.
        let opened = false
        for (let attempt = 0; attempt < 3 && !opened; attempt++) {
          if (attempt > 0) rowHit = await evlPoll(`(async () => {
            const cand = [...document.querySelectorAll('div,li,button,a')]
              .map(n => ({ n, t: (n.innerText || '').trim() }))
              .filter(({ t }) => {
                if (!t || t.length > 120) return false;
                const lines = t.split('\\n').map(s => s.trim()).filter(Boolean);
                if (lines.length < 2) return false;
                return /^(?:now|just now|\\d+\\s*(?:s|sec|secs?|m|min|mins?|h|hr|hrs?|hour|hours?|d|day|days?)\\s*ago)$/i.test(lines[lines.length - 1]);
              })
              .filter(({ n }) => { const r = n.getBoundingClientRect(); return r.width > 60 && r.height > 16 && r.x < 420 && r.y > 40; })
              .sort((a, b) => a.n.getBoundingClientRect().y - b.n.getBoundingClientRect().y);
            const leaf = cand.find(({ n }) => !cand.some(o => o.n !== n && n.contains(o.n))) ?? cand[0];
            if (!leaf) return ${JSON.stringify(rowHit)};  // page JS cannot see the Node-side var
            const el = leaf.n; el.scrollIntoView({ block: 'center' });
            await new Promise(r => setTimeout(r, 350));
            const r = el.getBoundingClientRect();
            return { x: r.x + r.width / 2, y: r.y + r.height / 2, t: leaf.t.slice(0, 60) };
          })()`)
          for (const t of ['mouseMoved', 'mousePressed', 'mouseReleased'])
            await cdp.send('Input.dispatchMouseEvent', { type: t, x: rowHit.x, y: rowHit.y,
              button: t === 'mouseMoved' ? undefined : 'left', clickCount: 1, buttons: t === 'mouseReleased' ? 0 : 1 });
          await sleep(1200)
          opened = await evlPoll(`document.body.innerText.includes(${JSON.stringify(runId)})`, false)
        }
        if (!opened) die(EX.api, 'session row clicks never opened the seeded transcript (run id absent after 3 attempts)')
      }
      // Directive cards render COLLAPSED (the expanded card header carries
      // the Open-in-Workflows action — plugin.js:552-554, skill: expansion is
      // in-memory only). Click collapsed directive pills (up to 3 rounds),
      // then locate the wanted card. The graph case's ask echoes three
      // directives; the wanted card is the PINNED council one (its id is
      // first in the echo), so early rounds may open the other two first —
      // the loop only exits when the wanted card itself is up.
      const cardIdWant = graphIds ? graphIds.council : runId;
      let card = null;
      for (let expand = 0; expand < 3 && !card; expand++) {
        try {
          await trustedClick(cdp, 'workflow…');
        } catch { /* fall through to the button wait — a pre-expanded card also passes */ }
        let openBtnSeen = false;
        const bT0 = Date.now();
        while (!openBtnSeen && Date.now() - bT0 < 12_000) {
          openBtnSeen = await cdp.evl(`!!document.querySelector('button[title="Open in Workflows"],button[aria-label="Open in Workflows"]')`);
          if (!openBtnSeen) await sleep(500);
        }
        // Card = the innermost ancestor of the plugin's Open-in-Workflows button
        // that still holds exactly ONE such button (walk stops before the list).
        card = await cdp.evl(`(() => {
          const CARD_BTN = 'button[title="Open in Workflows"],button[aria-label="Open in Workflows"]';
          const btns = [...document.querySelectorAll(CARD_BTN)];
          for (const b of btns) {
            let n = b, last = null;
            for (let i = 0; i < 8 && n; i++) {
              if (n.querySelectorAll(CARD_BTN).length > 1) break;
              last = n; n = n.parentElement;
            }
            if (!last) continue;
            const host = last.closest('div') ?? last;
            const cardText = (host.innerText || '') + (host.parentElement?.innerText || '');
            if (!cardText.includes(${JSON.stringify(cardIdWant)}) && !cardText.includes(${JSON.stringify(runName)})) continue;
            host.scrollIntoView({ block: 'center' });
            const r = host.getBoundingClientRect();
            if (r.width > 40 && r.height > 20)
              return { x: r.x, y: r.y, width: r.width, height: r.height, text: host.innerText || '' };
          }
          return null;
        })()`, rowHit);
        if (!card) await sleep(700);
      }
      if (!card) die(EX.api, 'directive card not rendered for the seeded run (Open in Workflows hook absent)');
      // The card's own innerText is the reproducible content of BOTH card
      // shots (the crop proves pixels, the text layer proves content; the
      // surrounding chat prose is LLM output and deliberately NOT hashed).
      shots.push({ surface: 'directive_card',
        state: graphIds ? 'in-chat card for the pinned council run' : 'in-chat card for seeded held-gate run',
        ...(await shoot(cdp, A.outDir, '04-directive-card.png', card, card.text)) });
      shots.push({ surface: 'directive_card', state: 'full viewport with card',
        ...(await shoot(cdp, A.outDir, '03-directive-card-full.png', null, card.text)) });
      if (A.caseName === 'graph') {
        // 05-09: the SAME shared grammar on every expansion mount — pill →
        // MiniGraph → fan expansion → child projection, threshold ladder and
        // MF1 raw rows in-chat, then phone and sparse-2560 geometry.
        const graphClickXY = async (x, y) => {
          for (const t of ['mouseMoved', 'mousePressed', 'mouseReleased'])
            await cdp.send('Input.dispatchMouseEvent', { type: t, x, y,
              button: t === 'mouseMoved' ? undefined : 'left', clickCount: 1, buttons: t === 'mouseReleased' ? 0 : 1 });
          await sleep(1400);
        };
        const cardPillClick = async (node) => {
          const hit = await cdp.evl(`(() => { const el = document.querySelector('[data-node="${node}"]');
            if (!el) return null; el.scrollIntoView({ block: 'center' });
            const r = el.getBoundingClientRect(); return r.width > 0 ? { x: r.x + r.width / 2, y: r.y + r.height / 2 } : null })()`);
          if (!hit) die(EX.api, `graph card pill [data-node=${node}] never rendered`);
          await graphClickXY(hit.x, hit.y);
        };
        const stripTexts = () => cdp.evl(`(() => [...document.querySelectorAll('span,div')]
          .map(e => (e.innerText || '').trim())
          .filter(t => /terminal|results|cancelled|partial|failed|aggregate/i.test(t) && t.length < 200 && t.length > 0)
          .slice(0, 40))()`);
        const tickCount = () => cdp.evl(`(() => [...document.querySelectorAll('span')].filter(s => {
          const st = s.getAttribute('style') || ''; return st.includes('width: 3px') && st.includes('height: 3px') }).length)()`);

        // (a) council card fans -> CHILD PROJECTION on the MiniGraph mount.
        await cardPillClick('critics');
        const cardM = await measureGraphSvg(cdp, 14);
        const pills = cardM.projectedPills.filter(n => /^critics\\.\\d+$/.test(n));
        // The pinned law (unit-tested in test_edge_routing.mjs): this fixture
        // projects 10 identities / 14 dependencies / 28 echoes — two echoes
        // per route. Refuse the frame if the RENDERED graph disagrees.
        if (cardM.routeGroups !== 14 || cardM.echoCircles !== 28 || pills.length !== 6)
          die(EX.api, `council card projection diverged from the pinned law: groups=${cardM.routeGroups} echoes=${cardM.echoCircles} pills=${pills.length}`);
        identity.graph_measurement.card = { ...cardM, projectedPills: undefined, projected_pills: pills };
        shots.push({ surface: 'directive_card',
          state: `council card projection: 14 routes, 28 echoes, 6 child pills; ${cardM.crossings} strict crossings MEASURED at ${cardM.geometry.innerWidth}x${cardM.geometry.innerHeight}@${cardM.geometry.dpr}`,
          ...(await shoot(cdp, A.outDir, '05-card-council-projected.png')) });

        // (b) the engine-seeded threshold run: exact ENDED census on the
        //     strip — the DOM copy must equal the engine's own rows.
        await trustedClick(cdp, 'workflow…').catch(() => {});
        await cardPillClick('work');
        const thrRec = JSON.parse(fs.readFileSync(path.join(B.runs, runId, 'nodes', 'work.json'), 'utf8'));
        const rows = (thrRec.output || {}).all_results || [];
        const counts = { total: rows.length, done: 0, failed: 0, running: 0, skipped: 0, stopped: 0, pending: 0, terminal: 0, cancelled: 0, partial: 0 };
        for (const r of rows) {
          const s = (r.error_class === 'cancelled' || r.error_class === 'cancel') ? 'cancelled' : r.status;
          counts[s] = (counts[s] || 0) + 1;
          if (['done', 'failed', 'skipped', 'stopped', 'cancelled', 'partial'].includes(s)) counts.terminal++;
        }
        const expected = `${counts.terminal}/${counts.total} terminal${counts.cancelled ? ` \u00b7${counts.cancelled} cancelled` : ''}${counts.partial ? ` \u00b7${counts.partial} partial` : ''}${counts.running ? ` \u00b7${counts.running}\u25b6` : ''}${counts.failed ? `, ${counts.failed} failed` : ''}`;
        const thrTexts = await stripTexts();
        const thrSeen = thrTexts.some(t => t.includes(expected));
        identity.graph_measurement.threshold_strip = { engine_status: thrRec.status, rows: counts, expected_summary: expected,
                                                       summary_seen_in_dom: thrSeen, texts: thrTexts };
        if (!thrSeen) die(EX.api, `threshold strip never showed the engine's exact ended census (${JSON.stringify(expected)})`);
        shots.push({ surface: 'directive_card',
          state: `threshold ladder on engine records: exact ended census ${expected}, no fabricated intermediate`,
          ...(await shoot(cdp, A.outDir, '06-card-threshold-census.png')) });

        // (c) MF1 (clearly synthetic): raw child partial + cancelled survive
        //     under a done parent — no parent-metric borrowing, cancelled
        //     separated from failed, attempt ticks replace ghost rings.
        await trustedClick(cdp, 'workflow…').catch(() => {});
        await cardPillClick('fan');
        const mf1Ticks = await tickCount();
        const mf1Texts = await stripTexts();
        if (!mf1Texts.some(t => t.includes('3/3 terminal') && t.includes('cancelled') && t.includes('partial')))
          die(EX.api, `MF1 strip census wrong (expected 3/3 terminal + cancelled + partial buckets): ${JSON.stringify(mf1Texts).slice(0, 300)}`);
        await graphClickXY(...await (async () => {
          const hit = await cdp.evl(`(() => { const el = [...document.querySelectorAll('button,div')]
            .filter(n => (n.innerText || '').trim() === 'b');
            if (!el.length) return null; el[0].scrollIntoView({ block: 'center' });
            const r = el[0].getBoundingClientRect(); return { x: r.x + r.width / 2, y: r.y + r.height / 2 } })()`);
          if (!hit) die(EX.api, 'MF1 item chip "b" (raw partial row) never rendered');
          return [hit.x, hit.y];
        })());
        const detailText = await cdp.evl(`document.body.innerText`);
        if (!detailText.includes('partial') || !detailText.includes('cap_exhausted'))
          die(EX.api, 'MF1 item detail lost the child RAW status/error_class (partial/cap_exhausted absent)');
        if (!detailText.includes('fanout aggregate'))
          die(EX.api, 'MF1 parent aggregate label absent — projection law requires the parent keeps the fanout aggregate');
        identity.graph_measurement.mf1 = { tick_spans: mf1Ticks, strip_texts: mf1Texts, detail_has_raw: true };
        shots.push({ surface: 'directive_card',
          state: 'MF1 (synthetic): child raw partial + cancelled under done parent; footer attempt ticks, ghost rings retired',
          ...(await shoot(cdp, A.outDir, '07-card-mf1-partial-item.png')) });

        // (d) phone viewport (device metrics override on the REAL renderer).
        await cdp.send('Emulation.setDeviceMetricsOverride', { width: 390, height: 844, deviceScaleFactor: 2, mobile: true });
        await sleep(1600);
        {
          const seen = await cdp.evl(`(() => { const el = document.querySelector('[data-node="critics"]'); if (el) el.scrollIntoView({ block: 'center' }); return !!el })()`);
          if (!seen) die(EX.api, 'council MiniGraph pill absent at phone metrics');
        }
        shots.push({ surface: 'directive_card', state: 'council card at phone metrics 390x844@2 (real renderer, device override)',
          ...(await shoot(cdp, A.outDir, '08-phone-council-card.png')) });
        await cdp.send('Emulation.clearDeviceMetricsOverride', {});
        await sleep(800);

        // (e) sparse 2560 window: bounds first, honest fallback to metrics.
        {
          let method = 'window-bounds';
          try {
            const { windowId } = await cdp.send('Browser.getWindowForTarget', {});
            await cdp.send('Browser.setWindowBounds', { windowId, bounds: { width: 2560, height: 1440 } });
            await sleep(1800);
            const iw = await cdp.evl('innerWidth');
            if (!(iw >= 2500)) {
              await cdp.send('Emulation.setDeviceMetricsOverride', { width: 2560, height: 1440, deviceScaleFactor: 1, mobile: false });
              await sleep(1600);
              method = 'device-metrics-override (window bounds clamped)';
            }
          } catch {
            await cdp.send('Emulation.setDeviceMetricsOverride', { width: 2560, height: 1440, deviceScaleFactor: 1, mobile: false });
            await sleep(1600);
            method = 'device-metrics-override (setWindowBounds refused)';
          }
          const geo = await cdp.evl(`({ innerWidth, innerHeight })`);
          const wide = await measureGraphSvg(cdp, 14).catch(() => null);
          identity.graph_measurement.sparse_2560 = { method, geometry: geo, page: wide };
          shots.push({ surface: 'directive_card',
            state: `sparse 2560x1440 (${method}): ${wide ? `${wide.crossings} strict crossings measured at this geometry` : 'graph off-screen'}`,
            ...(await shoot(cdp, A.outDir, '09-2560-council-card.png')) });
        }
      }
    }

    // 05 tray: settings-gated slim row in the composer underside
    // (plugin.js:1027/1111 — 'N running workflows'). OWNERSHIP LAW
    // (ownedRuns, plugin.js:728-737 + SessionStrip 1288/1326): the strip
    // renders ONLY the focused chat's owned runs — owner.session_id must
    // equal the focused session. A blank-owner run is pane-only (honest
    // absence), so the tray seed relaunches the SAME held-gate graph through
    // the door with WF_OWNER_SESSION=<the seeded one-shot's session id> —
    // the door's on-behalf stamp (__init__.py _owner_stamp), not a fixture
    // edit. Gate + runs-list refresh poll: the pane fetch is periodic.
    if (surfacesWanted.has('tray_row')) {
      const traySid = identity.seeds.directive_card_echo?.session_id;
      if (!traySid) die(EX.preflight, 'tray seed needs the one-shot session id (parse failed — see seed/oneshot-output.txt)');
      let trayRunId;
      try {
        trayRunId = execFileSync(py, [path.join(HERE, 'seed_run.py'),
          '--repo', REPO, '--runs-root', B.runs, '--graph-file', graphFile,
          ...(engSeed?.lane_key ? ['--lane-key', String(engSeed.lane_key)] : [])],
          { encoding: 'utf8', timeout: 60_000,
            env: { ...process.env, WF_RUNS_ROOT: B.runs, WF_OWNER_SESSION: traySid,
                   HERMES_WF_HERMES_BIN: hermesAbs, HERMES_HOME: B.home, HERMES_GATEWAY_LOCK_DIR: B.locks } }).trim();
      } catch (e) {
        die(EX.api, `tray engine seed launch failed: ${String(e.stderr || e.message).slice(0, 400)}`);
      }
      seededRuns.push(trayRunId);
      identity.seeds.tray_run = { kind: 'engine_seed', run_id: trayRunId, owner_stamped: traySid,
        graph_sha256: sha256(graphFile),
        ...(engSeed?.lane_key ? { lane_key: String(engSeed.lane_key) } : {}) };
      let tray = null;
      const tT0 = Date.now();
      while (!tray && Date.now() - tT0 < 45_000) {
        tray = await cdp.evl(`(() => {
          const els = [...document.querySelectorAll('div,span,button')].filter(n =>
            /\\d+ running workflows/.test((n.innerText || '').trim()) && n.getBoundingClientRect().height > 0);
          const leaf = els.find(h => !els.some(o => o !== h && h.contains(o))) ?? els[0];
          if (!leaf) return null;
          leaf.scrollIntoView({ block: 'center' });
          const r = leaf.getBoundingClientRect();
          return { x: r.x, y: r.y, width: r.width, height: r.height };
        })()`);
        if (!tray) await sleep(1500);
      }
      if (!tray) {
        const tail = await cdp.evl(`(() => { const t = document.body.innerText; const i = t.toLowerCase().indexOf('running'); return i < 0 ? t.slice(-400) : t.slice(Math.max(0, i - 80), i + 80); })()`);
        try { await shoot(cdp, A.outDir, '00-diagnostic-tray.png'); } catch { /* best effort */ }
        die(EX.api, `tray row absent after 45s: settings.tray set, owner-stamped run ${trayRunId} live, session ${traySid} focused — check $trayGate (plugin.js:709) and owner stamp; text near 'running': ${JSON.stringify(String(tail).slice(0, 240))}`);
      }
      shots.push({ surface: 'tray_row', state: 'slim live-run tray row, owner-stamped live run', ...(await shoot(cdp, A.outDir, '05-tray-row.png', tray)) });
      shots.push({ surface: 'tray_row', state: 'full viewport with tray', ...(await shoot(cdp, A.outDir, '06-tray-full.png')) });
    }

    identity.renderer_probe = await cdp.evl(`(() => {
      const s = [...document.querySelectorAll('script')].map(x => x.src);
      return { script_srcs: s.filter(Boolean).length }
    })()`) || null;
    cdp.ws.close();

    const report = { ok: true, case: A.caseName, identity, shots,
      review_note: 'reviewed:false means THIS tool run only proved PNG magic+size; visual review (vision_analyze per hermes-workflows-ui-qa) is mandatory before any layout claim' };
    // Provenance serialization law: the capture machine's home path is
    // machine-local noise — write it as ~ so committed evidence never carries
    // an operator's absolute home (publish-scrub audits the evidence tree).
    const redactHome = obj => JSON.stringify(obj, null, 2).split(os.homedir()).join('~');
    fs.writeFileSync(path.join(A.outDir, 'report.json'), redactHome(report) + '\n');
    fs.writeFileSync(path.join(A.outDir, 'identity.json'), redactHome(identity) + '\n');

    // -- immutable capture manifest (written LAST; slice A reproducibility
    //    contract). Per-file sha256 pins THIS run's bytes (immutability);
    //    the repro section pins only the volatile-masked content layer, so
    //    two independent runs at one candidate hash-diff empty there.
    const reproMap = {};
    for (const s of shots) if (s.content_sha256) reproMap[s.file] = s.content_sha256;
    const repro = {
      content_sha256_by_file: reproMap,
      combined_sha256: crypto.createHash('sha256')
        .update(canonicalJson(reproMap)).digest('hex'),
    };
    const manifestOut = {
      schema: 'proof-harness/1',
      run_ts: identity.ts,
      case: A.caseName,
      only: A.only || null,
      surfaces: [...new Set(shots.map(s => s.surface))].sort(),
      candidate: { plugin: 'desktop/plugin.js', plugin_sha256: pluginSha,
                   repo_head: identity.candidate_head,
                   merge_base_origin_main: identity.merge_base_origin_main },
      app: identity.app,
      seeds: identity.seeds,
      captures: shots.map(s => ({ surface: s.surface, state: s.state, file: s.file,
        bytes: s.bytes, sha256: s.sha256, clip: s.clip,
        content_file: s.content_file ?? null, content_sha256: s.content_sha256 ?? null,
        reviewed: false })),
      repro,
      review_note: report.review_note,
    };
    writeImmutable(path.join(A.outDir, 'manifest.json'), redactHome(manifestOut) + '\n');
    console.log(JSON.stringify({ ok: true, out: A.outDir, run_id: runId,
      plugin_sha256: pluginSha, captures: shots.map(s => s.file),
      repro_combined_sha256: repro.combined_sha256 }));
    return 0;
  } finally {
    // Stop engine-seeded runs FIRST (parked held-gate runners outlive
    // electron otherwise): the same door, action:stop, isolated runs root.
    for (const rid of seededRuns) {
      try {
        execFileSync(py, [path.join(HERE, 'seed_run.py'), '--repo', REPO,
          '--runs-root', B.runs, '--stop', rid],
          { encoding: 'utf8', timeout: 30_000,
            env: { ...process.env, WF_RUNS_ROOT: B.runs, HERMES_HOME: B.home } });
      } catch (e) { revertFailures.push(`stop ${rid}: ${String(e.stderr || e.message).slice(0, 200)}`); }
    }
    // Bench fork down: profile-scoped `gateway stop`, then the pid the state
    // file names (only when that state file lives IN THIS BENCH and names
    // this bench's profile home — never a borrowed pid). The fork is spawned
    // detached by the ensure CLI and outlives electron's process group, so
    // this is its only teardown; a survivor here is a teardown failure.
    try {
      execFileSync(hermesBin, ['--profile', BENCH_PROFILE, 'gateway', 'stop'],
        { encoding: 'utf8', timeout: 30_000, env: benchEnv });
    } catch (e) { revertFailures.push(`gateway stop: ${String(e.stderr || e.message).slice(0, 200)}`); }
    try {
      const st = JSON.parse(fs.readFileSync(path.join(B.profile, 'gateway_state.json'), 'utf8'));
      if (st.pid && st.kind === 'hermes-gateway' && st.hermes_home
          && path.resolve(st.hermes_home) === path.resolve(B.profile)) {
        try { process.kill(st.pid, 'SIGKILL'); } catch { /* raced away */ }
      }
    } catch { /* no fork ever registered */ }
    // Revert the trusted inputs (config hygiene — now profile-local, still
    // reverted for honesty), then kill ONLY this supervisor's process groups
    // + the path-scoped survivor sweep.
    for (const key of touched.reverse()) {
      try {
        const before = identity.config_touched[key]?.before;
        if (before === null || before === undefined) retryCli(() => unsetConfig(hermesBin, key, benchEnv, BENCH_PROFILE), { attempts: 3 });
        else if (['string', 'number', 'boolean'].includes(typeof before)) retryCli(() => writeConfig(hermesBin, [key, String(before)], benchEnv, BENCH_PROFILE), { attempts: 3 });
        else revertFailures.push(`${key}: prior value ${JSON.stringify(before)} is non-scalar — restore by hand`);
      } catch (e) { revertFailures.push(`${key}: ${String(e.message).slice(0, 200)}`); }
    }
    if (A.keep) fs.writeFileSync(path.join(A.outDir, 'logs', 'KEEP.txt'),
      JSON.stringify(sup.children) + '\n');
    else await sup.teardown();
    identity.teardown = { survivors: sup.survivors || [], revert_failures: revertFailures };
    fs.writeFileSync(path.join(A.outDir, 'identity.json'),
      JSON.stringify(identity, null, 2).split(os.homedir()).join('~') + '\n');
  }
}

// CLI guard: importing this module (the repro spec imports maskVolatile +
// the parse helpers) must never boot the bench.
const isCli = process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href;
if (isCli) main().then(code => process.exit(code ?? 0)).catch(async e => {
  const code = e instanceof Bail ? e.code : 1;
  console.error(`UI2_PROOF_FAIL(${code}): ${e.message}`);
  if (e.stack && code === 1) console.error(e.stack.split('\n').slice(0, 4).join('\n'));
  process.exit(code);
});
