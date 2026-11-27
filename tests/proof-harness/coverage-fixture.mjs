// Stage the candidate agent half for the isolated coverage bench. Only its
// dashboard API is copied: the renderer and the rest of the plugin stay at
// the exact candidate bytes. The installed plugin never imports this fixture.
import fs from 'node:fs';
import path from 'node:path';

export function stageCoveragePlugin(repo, pluginDir) {
  const api = path.join('dashboard', 'plugin_api.py');
  const fixtureAPI = path.join(pluginDir, api);
  const marker = path.join(pluginDir, 'dashboard', '.proof-short-page');
  fs.mkdirSync(path.dirname(fixtureAPI), { recursive: true });
  for (const name of fs.readdirSync(repo)) {
    if (name === 'dashboard' || name === '.git' || name === '__pycache__') continue;
    fs.symlinkSync(path.join(repo, name), path.join(pluginDir, name));
  }
  for (const name of fs.readdirSync(path.join(repo, 'dashboard'))) {
    if (name === 'plugin_api.py' || name === '__pycache__') continue;
    fs.symlinkSync(path.join(repo, 'dashboard', name), path.join(pluginDir, 'dashboard', name));
  }
  // The registered synchronous GET /runs handler calls _list_runs per request.
  // Wrap that call in the staged module; keep the real scan and summary intact.
  // The marker's CONTENT picks the staged costume (the driver flips modes by
  // rewriting the file): '' = short-page (page 2 answers an empty window, the
  // real census-wide summary rides along — partial fetch), 'cap-clip' = every
  // offset answers the SAME full synthetic window with NO total, so the walk
  // can never cover and clips at the 30-page cap (cap truncation), 'pending' =
  // counted-positive loaded-zero (the F4 pending frame). An absent marker —
  // or any other content — stages nothing; a wrong mode fails visibly at the
  // next waitText instead of inventing a third costume. Modes never touch the
  // production route: only this staged copy wraps anything.
  fs.writeFileSync(fixtureAPI, fs.readFileSync(path.join(repo, api), 'utf8') + `

# Coverage bench fixture; not installed with the production API.
_proof_original_list_runs = _list_runs
_proof_short_page = Path(__file__).with_name('.proof-short-page')
# Driver-built synthetic window (cap truncation): read-model rows, never
# historical, never a live-engine verdict — the lie lives at the bench edge.
_PROOF_CAP_ROWS = [{'id': '20990101-9%05d-cap' % i, 'name': 'cap row %d' % i,
                    'status': 'interrupted', 'updated': '2099-01-01T00:00:00+00:00'}
                   for i in range(100)]

def _list_runs(offset=0, limit=100, *, _record=None):
    mode = _proof_short_page.read_text() if _proof_short_page.is_file() else None
    if mode == 'cap-clip':
        return {'runs': [dict(r) for r in _PROOF_CAP_ROWS]}
    if mode == 'pending':
        return {'runs': [], 'total': 237, 'counts': {'running': 0}}
    page = _proof_original_list_runs(offset, limit, _record=_record)
    if offset >= 100 and mode == '':
        return {**page, 'runs': []}
    return page
`);
  return marker;
}
