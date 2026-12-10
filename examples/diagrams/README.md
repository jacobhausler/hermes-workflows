# examples/diagrams/ — derived diagram table

Every template below ships with a diagram that is **derived from its
graph bytes**, never drawn by hand (DIAGRAM LAW v1). The layout rule
(lane/col/stack, compared bytes) is the **LAYOUT RULE paragraph in
`scripts/graph_diagram.py`'s docstring** — one-source law: that
paragraph is the spec, this README cites it, a contradiction between
diagram and graph is a bug in that file (named defendant).
Regenerate everything after editing any example:

```sh
python3 scripts/graph_diagram.py --all        # candidates (stdlib, deterministic)
# render + shoot with the VENDORED archify (scripts/vendor/archify/, version in
# ARCHIFY_VERSION — the only oven the repo owns; keep ruling and the full
# consumer census live in scripts/vendor/archify/README.md; any machine with node >= 18:
#   node scripts/vendor/archify/renderers/workflow/render-workflow.mjs \
#     examples/diagrams/<name>.candidate.json examples/diagrams/<name>.html
#   # then screenshot examples/diagrams/<name>.html with any headless chromium
#   # (chrome-headless-shell --headless --no-sandbox --screenshot=... works;
#   #  strip the viewer chrome before saving the records png)
#   # and record a QA lap per diagram at examples/diagrams/qa/<name>.qa.json:
#   #  {browser, expected_nodes (= candidate nodes length), clipped, legible,
#   #   chrome_free} — this table DERIVES the gates column from those receipts,
python3 scripts/diagram_readme.py             # rebuild this table (derived)
python3 scripts/graph_diagram.py --check --all # CI freshness gate: exit 1 on drift
```

Shoot-loop preconditions, measured so the next author does not debug the
installer. The headless-shell the screenshot step needs is installed through
`@puppeteer/browsers`, and that install requires **`unzip` on PATH**: without
it the download succeeds and the *extract* step dies, which reads like a
network failure until you look at the tail (older builds printed only
`All providers failed` / `IncompleteInstallationError` and named nothing):

```text
Error: All providers failed for chrome-headless-shell 158.0.8127.91:
  - DefaultProvider: Extraction failed: no zip archiver is available. Install
    `unzip` (or `tar.exe`/Powershell on Windows), or add the optional `yauzl`
    dependency.
```

So: install `unzip` (or add the optional `yauzl` dependency) before the lap.
The stdlib fallback is `zipfile.ZipFile(a).extractall(b)` — measured: it drops
the archive's 0o755 mode to 0644, so `chmod +x` the binary afterwards or the
shot step cannot exec it.

The viewer-chrome strip is in-place. `.gitignore` ignores
`examples/diagrams/*.html` (~740 KB each), which also swallows a
`<name>.shot.html` strip variant: the pre-strip render, the stripped copy
and the QA receipt are the disposable half of the lap — delete them after
the shot rather than stranding an untracked megabyte in the working tree.
The committed truth stays the `<name>.candidate.json` + `<name>.png` pair.

| example | diagram | candidate sha256 | png sha256 | profile | gates |
|---|---|---|---|---|---|
| examples/basics/approve-publish.json | [approve-publish.png](approve-publish.png) | `360b573b1f09290c` | `f69abda1566c6d24` | standard | derived + rendered via vendored archify; browser-check done (local chrome-headless-shell (Google Chrome for Testing 158.0.8127.107) via CDP Page.captureScreenshot (captureBeyondViewport; 1512px layout viewport, deviceScaleFactor 2, clip = diagram container bounds + margin); archify viewer chrome (.toolbar, .diagram-nav, .diagram-guide, .rail-controls, .node-outline, .no-print) hidden by injected style before capture; authoring box carries no full chromium — recorded honestly as headless-shell, not desktop chrome, no-clip, legible, chrome-free); receipts in qa/ (generator + renderer version-stamped) |
| examples/basics/branch-on-verdict.json | [branch-on-verdict.png](branch-on-verdict.png) | `080ea9c8451a72cf` | `629edeb83fefac22` | standard | derived + rendered via vendored archify; browser-check done (local chrome-headless-shell (Google Chrome for Testing 154.0.8037.92) via CDP Page.captureScreenshot (captureBeyondViewport); authoring box carries no full chromium — recorded honestly as headless-shell, not desktop chrome; archify viewer chrome (.toolbar, .diagram-nav, .no-print rail/node-outline) hidden by injected style before capture, no-clip, legible, chrome-free); receipts in qa/ (generator + renderer version-stamped) |
| examples/basics/exchange-run.workflow.json | [exchange-run.workflow.png](exchange-run.workflow.png) | `e09d40d68e42c83f` | `c36f6301551df1bf` | standard | derived + rendered via vendored archify; browser-check done (local chromium (snap) headless --screenshot at 1512px width; archify viewer toolbars (.toolbar, .diagram-nav) hidden by injected style before capture, no PATH/MAP/LENS/zoom visible in any shot; vision-QA lap per png (clip, legibility, counts vs legend), no-clip, legible, chrome-free); receipts in qa/ (generator + renderer version-stamped) |
| examples/basics/operator-atom.json | [operator-atom.png](operator-atom.png) | `a84a20f28d3bead1` | `8639fa44895f2a30` | standard | derived + rendered via vendored archify; browser-check done (local chrome-headless-shell (Google Chrome for Testing 158.0.8127.107) via CDP Page.captureScreenshot (captureBeyondViewport; 1512px layout viewport, deviceScaleFactor 2, clip = the .container bounds exactly); archify viewer chrome (.toolbar, .diagram-nav, .diagram-guide, .rail-controls, .node-outline, .no-print) hidden by injected style before capture; authoring box carries no full chromium — recorded honestly as headless-shell, not desktop chrome, no-clip, legible, chrome-free); receipts in qa/ (generator + renderer version-stamped) |
| examples/basics/smoke.json | [smoke.png](smoke.png) | `e9266133e9e2c189` | `5801d18b4241eeea` | standard | derived + rendered via vendored archify; browser-check done (local chrome-headless-shell (Google Chrome for Testing 158.0.8127.88) --headless --no-sandbox --screenshot at 1512px width (deviceScaleFactor 2); archify viewer chrome (.toolbar, .diagram-nav, .diagram-guide, .no-print, rail) hidden by injected style before capture, bottom page-margin band cropped; authoring box carries no full chromium — recorded honestly as headless-shell, not desktop chrome, no-clip, legible, chrome-free); receipts in qa/ (generator + renderer version-stamped) |
| examples/build/admission-lap.workflow.json | [admission-lap.workflow.png](admission-lap.workflow.png) | `327a1a2194c117d9` | `6c40051a319f4919` | standard | derived + rendered via vendored archify; browser-check done (local chromium (snap) headless --screenshot at 1512px width; archify viewer toolbars (.toolbar, .diagram-nav, .diagram-guide) hidden by injected style before capture, no PATH/MAP/LENS/zoom visible in any shot; vision-QA lap per png (clip, legibility, counts vs legend), no-clip, legible, chrome-free); receipts in qa/ (generator + renderer version-stamped) |
| examples/build/bulk-transform.workflow.json | [bulk-transform.workflow.png](bulk-transform.workflow.png) | `c8bdef15d7c2ab3e` | `2fd80c9af2b4173d` | standard | derived + rendered via vendored archify; browser-check done (local chromium (snap) headless --screenshot at 1512px width; archify viewer toolbars (.toolbar, .diagram-nav) hidden by injected style before capture, no PATH/MAP/LENS/zoom visible in any shot; vision-QA lap per png (clip, legibility, counts vs legend), no-clip, legible, chrome-free); receipts in qa/ (generator + renderer version-stamped) |
| examples/build/census-fanout.workflow.json | [census-fanout.workflow.png](census-fanout.workflow.png) | `484b0733752dc923` | `877f81acd8de3de7` | standard | derived + rendered via vendored archify; browser-check done (cloud-chromium via CDP Page.captureScreenshot (captureBeyondViewport); authoring box has no local chromium — recorded honestly as cloud, not local, no-clip, legible, chrome-free); receipts in qa/ (generator + renderer version-stamped) |
| examples/build/crew-shape.workflow.json | `crew-shape.workflow.png` (render pending) | `f2d370c9e56e20ab` | `—` | standard | derived + rendered via vendored archify; browser-check not-run — visual QA lap per diagram before edits land |
| examples/build/quorum-probe.workflow.json | [quorum-probe.workflow.png](quorum-probe.workflow.png) | `656e7624c671edb6` | `20748709a9d73684` | standard | derived + rendered via vendored archify; browser-check done (cloud-chromium via CDP Page.captureScreenshot (captureBeyondViewport); authoring box has no local chromium — recorded honestly as cloud, not local, no-clip, legible, chrome-free); receipts in qa/ (generator + renderer version-stamped) |
| examples/build/rubric-repair.workflow.json | [rubric-repair.workflow.png](rubric-repair.workflow.png) | `599ee9457e7059ef` | `07532ded21599dc6` | standard | derived + rendered via vendored archify; browser-check done (local chromium (snap) headless --screenshot at 1512px width; viewer chrome (.toolbar, .diagram-nav, .diagram-guide, .no-print, rail) hidden by injected style before capture, no-clip, legible, chrome-free); receipts in qa/ (generator + renderer version-stamped) |
| examples/build/triage-route.workflow.json | [triage-route.workflow.png](triage-route.workflow.png) | `26822f1c991334de` | `749c5257a3686109` | standard | derived + rendered via vendored archify; browser-check done (local chrome-headless-shell (Google Chrome for Testing 158.0.8127.107) via CDP Page.captureScreenshot (captureBeyondViewport; 1512px layout viewport, deviceScaleFactor 2, clip = diagram container bounds + margin); archify viewer chrome (.toolbar, .diagram-nav, .diagram-guide, .rail-controls, .node-outline, .no-print) hidden by injected style before capture; authoring box carries no full chromium — recorded honestly as headless-shell, not desktop chrome, no-clip, legible, chrome-free); receipts in qa/ (generator + renderer version-stamped) |
| examples/ops/bead-to-prod.json | [bead-to-prod.png](bead-to-prod.png) | `c07e1cbcc906066b` | `fc636a6159cf3e4f` | standard | derived + rendered via vendored archify; browser-check done (local chrome-headless-shell (Google Chrome for Testing 158.0.8127.107) via CDP Page.captureScreenshot (captureBeyondViewport; 1512px layout viewport, deviceScaleFactor 2, clip = diagram container bounds + margin); archify viewer chrome (.toolbar, .diagram-nav, .diagram-guide, .rail-controls, .node-outline, .no-print) hidden by injected style before capture; authoring box carries no full chromium — recorded honestly as headless-shell, not desktop chrome, no-clip, legible, chrome-free); receipts in qa/ (generator + renderer version-stamped) |
| examples/ops/incident-response.json | [incident-response.png](incident-response.png) | `89f1b188e91fb475` | `fb23098ac32fa977` | standard | derived + rendered via vendored archify; browser-check done (local chrome-headless-shell (Google Chrome for Testing 158.0.8127.107) via CDP Page.captureScreenshot (captureBeyondViewport; 1512px layout viewport, deviceScaleFactor 2, clip = diagram container bounds + margin); archify viewer chrome (.toolbar, .diagram-nav, .diagram-guide, .rail-controls, .node-outline, .no-print) hidden by injected style before capture; authoring box carries no full chromium — recorded honestly as headless-shell, not desktop chrome, no-clip, legible, chrome-free); receipts in qa/ (generator + renderer version-stamped) |
| examples/release/gated-publish.workflow.json | [gated-publish.workflow.png](gated-publish.workflow.png) | `bae51ffc97ff39b1` | `2499e7e1d49527d6` | standard | derived + rendered via vendored archify; browser-check done (local chrome-headless-shell (Google Chrome for Testing 158.0.8127.107) via CDP Page.captureScreenshot (captureBeyondViewport; 1512px layout viewport, deviceScaleFactor 2, clip = diagram container bounds + margin); archify viewer chrome (.toolbar, .diagram-nav, .diagram-guide, .rail-controls, .node-outline, .no-print) hidden by injected style before capture; authoring box carries no full chromium — recorded honestly as headless-shell, not desktop chrome, no-clip, legible, chrome-free); receipts in qa/ (generator + renderer version-stamped) |
| examples/release/issue-to-pr.workflow.json | [issue-to-pr.workflow.png](issue-to-pr.workflow.png) | `affe4f6f270ce49c` | `db6aafa2c2fe2545` | standard | derived + rendered via vendored archify; browser-check done (local chrome-headless-shell (Google Chrome for Testing 158.0.8127.107) via CDP Page.captureScreenshot (captureBeyondViewport; 1512px layout viewport, deviceScaleFactor 2, clip = diagram container bounds + margin); archify viewer chrome (.toolbar, .diagram-nav, .diagram-guide, .rail-controls, .node-outline, .no-print) hidden by injected style before capture; authoring box carries no full chromium — recorded honestly as headless-shell, not desktop chrome, no-clip, legible, chrome-free); receipts in qa/ (generator + renderer version-stamped) |
| examples/release/machine-watch.workflow.json | [machine-watch.workflow.png](machine-watch.workflow.png) | `19591bb7539b6ade` | `4bd7e1b66431749d` | standard | derived + rendered via vendored archify; browser-check done (local chromium (snap) headless --screenshot at 1512px width; archify viewer toolbars (.toolbar, .diagram-nav) hidden by injected style before capture, no PATH/MAP/LENS/zoom visible in any shot; vision-QA lap per png (clip, legibility, counts vs legend), no-clip, legible, chrome-free); receipts in qa/ (generator + renderer version-stamped) |
| examples/release/release-lifecycle.workflow.json | [release-lifecycle.workflow.png](release-lifecycle.workflow.png) | `55274cc940390e30` | `dfdc9dc1b423b7fa` | standard | derived + rendered via vendored archify; browser-check done (local chrome-headless-shell (Google Chrome for Testing 158.0.8127.107) via CDP Page.captureScreenshot (captureBeyondViewport; 1512px layout viewport, deviceScaleFactor 2, clip = diagram container bounds + margin); archify viewer chrome (.toolbar, .diagram-nav, .diagram-guide, .rail-controls, .node-outline, .no-print) hidden by injected style before capture; authoring box carries no full chromium — recorded honestly as headless-shell, not desktop chrome, no-clip, legible, chrome-free); receipts in qa/ (generator + renderer version-stamped) |
| examples/release/submit-pr.workflow.json | [submit-pr.workflow.png](submit-pr.workflow.png) | `5a323d3ef049d268` | `1790845bd78b7938` | standard | derived + rendered via vendored archify; browser-check done (local chrome-headless-shell (Google Chrome for Testing 158.0.8127.107) via CDP Page.captureScreenshot (captureBeyondViewport; 1512px layout viewport, deviceScaleFactor 2, clip = diagram container bounds + margin); archify viewer chrome (.toolbar, .diagram-nav, .diagram-guide, .rail-controls, .node-outline, .no-print) hidden by injected style before capture; authoring box carries no full chromium — recorded honestly as headless-shell, not desktop chrome, no-clip, legible, chrome-free); receipts in qa/ (generator + renderer version-stamped) |
| examples/review/blind-council.workflow.json | [blind-council.workflow.png](blind-council.workflow.png) | `163891d0085e7e7e` | `7b077bb36cdb2711` | standard | derived + rendered via vendored archify; browser-check done (local chromium (snap) headless --screenshot at 1512px width; archify viewer toolbars (.toolbar, .diagram-nav) hidden by injected style before capture, no PATH/MAP/LENS/zoom visible in any shot; vision-QA lap per png (clip, legibility, counts vs legend), no-clip, legible, chrome-free); receipts in qa/ (generator + renderer version-stamped) |
| examples/review/council-shape.workflow.json | `council-shape.workflow.png` (render pending) | `00a520150f0fd1ed` | `—` | standard | derived + rendered via vendored archify; browser-check not-run — visual QA lap per diagram before edits land |
| examples/review/escalation-ladder.workflow.json | [escalation-ladder.workflow.png](escalation-ladder.workflow.png) | `d0cc9befa5dca6dc` | `642ce8e11a5844c8` | standard | derived + rendered via vendored archify; browser-check done (local chrome-headless-shell (Google Chrome for Testing 158.0.8127.107) via CDP Page.captureScreenshot (captureBeyondViewport; 1512px layout viewport, deviceScaleFactor 2, clip = diagram container bounds + margin); archify viewer chrome (.toolbar, .diagram-nav, .diagram-guide, .rail-controls, .node-outline, .no-print) hidden by injected style before capture; authoring box carries no full chromium — recorded honestly as headless-shell, not desktop chrome, no-clip, legible, chrome-free); receipts in qa/ (generator + renderer version-stamped) |
| examples/review/portable-review.workflow.json | [portable-review.workflow.png](portable-review.workflow.png) | `eca24a58063b50cd` | `9c5a940488c4676d` | standard | derived + rendered via vendored archify; browser-check done (cloud-chromium via CDP Page.captureScreenshot (captureBeyondViewport); authoring box has no local chromium — recorded honestly as cloud, not local, no-clip, legible, chrome-free); receipts in qa/ (generator + renderer version-stamped) |

Cards (the two panels inside each diagram) are the ONLY hand-authored
diagram input; they live in `<name>.cards.json` beside the graph. Every
number in a card must be recomputable from the graph bytes it describes.

Scope: every graph under `examples/` carries a conforming diagram.
Test fixtures (`tests/fixtures/`) are engine inputs consumed by test
code, not docs — no diagram (rung zero). Census command for the scope:
`git ls-tree -r --name-only HEAD | grep '\.json$' | grep '^examples/'
 | grep -v '^examples/diagrams/' | grep -v '\.cards\.json$'` —
every file whose parsed JSON has a non-empty `nodes` array must have a
table row or queue row in this table (receipt at build: examples/ 23
= 23 table + 0 queue).

