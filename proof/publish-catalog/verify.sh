#!/usr/bin/env bash
# verify.sh — evidence for bd_2026-11-13-s20-publish-catalog
# Run at candidate 93701e631ca00b84c73d89bec4f900504c2d320b (tree 34d75ecd).
# Verifies the published upstream catalog entry, its pin, and its screenshot URLs.
set -u
CAND=93701e631ca00b84c73d89bec4f900504c2d320b
PIN=$(gh api "repos/NousResearch/hermes-agent/contents/plugin-catalog/hermes-workflows.yaml?ref=main" --jq '.content' | base64 -d | sed -n 's/^sha: //p')
VER=$(gh api "repos/NousResearch/hermes-agent/contents/plugin-catalog/hermes-workflows.yaml?ref=main" --jq '.content' | base64 -d | sed -n 's/^version: "//p' | sed 's/"$//')
echo "== upstream main entry =="
echo "pin_sha=$PIN"
echo "entry_version=$VER"
echo "pin_is_40hex=$(echo -n "$PIN" | grep -cE '^[0-9a-f]{40}$')"

TMP=$(mktemp -d)
gh api "repos/NousResearch/hermes-agent/contents/scripts/validate_plugin_catalog.py?ref=main" --jq '.content' | base64 -d > "$TMP/validate_plugin_catalog.py"
gh api "repos/NousResearch/hermes-agent/contents/plugin-catalog/hermes-workflows.yaml?ref=main" --jq '.content' | base64 -d > "$TMP/entry-main.yaml"
echo "== upstream validator on live main entry =="
python3 "$TMP/validate_plugin_catalog.py" "$TMP/entry-main.yaml"; echo "validator_rc=$?"

echo "== screenshot raw URLs: current merged pin vs candidate ref =="
for ref in "$PIN" "$CAND"; do
  for f in dag-review branch-gate fanout; do
    url="https://raw.githubusercontent.com/jacobhausler/hermes-workflows/${ref}/assets/${f}.png"
    code=$(curl -s -o "$TMP/$f.$ref.remote" -w '%{http_code}' "$url")
    rsha=$(sha256sum < "$TMP/$f.$ref.remote" | cut -d' ' -f1)
    lsha=$(git -C "$(git rev-parse --show-toplevel)" show "$CAND:assets/$f.png" | sha256sum | cut -d' ' -f1)
    [ "$rsha" = "$lsha" ] && m=MATCH || m=MISMATCH
    echo "ref=${ref:0:7} $f.png http=$code remote_sha256=$rsha vs-candidate-tree=$m"
  done
done
rm -rf "$TMP"
