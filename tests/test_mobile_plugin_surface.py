"""est-thzoj: Hermes Mobile plugin-surface pins for hermes-workflows.

The Hermes Mobile app is a native client of the gateway (the Webapp listener);
it renders no plugin JavaScript. Its reachable plugin surfaces are the gateway
ones: the agent's plugin tools/skills, plugin slash commands, `/api/plugins/<id>/`
routes, and the Plugins hub's `plugins.manage list` row whose settings form is
built from the manifest `config_schema` (hermes_cli.plugins_settings).
The Desktop DAG view and `::workflow{id}` transcript card stay Desktop-only.

This test pins the manifest settings surface and the gateway surfaces the
mobile client can reach. Stdlib only, serial, no writes, no host assumptions.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

EXPECTED = {
    "models": "dict",
    "runs_root": "str",
    "hermes_bin": "str",
    "profile": "str",
    "max_concurrency": "int",
    "max_item_concurrency": "int",
    "enabled_hooks": "list",
    "tray": "bool",
    "orphan_watch": "bool",
    "notice_batch_window_s": "number",
    "confidence_substrate": "str",
}
WIRE_TYPES = {
    "models": "json",
    "runs_root": "string",
    "hermes_bin": "string",
    "profile": "string",
    "max_concurrency": "number",
    "max_item_concurrency": "number",
    "enabled_hooks": "json",
    "tray": "boolean",
    "orphan_watch": "boolean",
    "notice_batch_window_s": "number",
    "confidence_substrate": "string",
}

fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f" — {detail}" if detail and not cond else ""))
    fails += 0 if cond else 1


def skip(label):
    print("SKIP " + label)


def parse_config_schema(text):
    """Parse the manifest's two-level `config_schema:` block without a YAML dep."""
    out = {}
    in_schema = False
    cur = None
    for raw in text.splitlines():
        if not in_schema:
            if re.match(r"^config_schema:\s*(#.*)?$", raw):
                in_schema = True
            continue
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        if not raw[0].isspace():
            break
        indent = len(raw) - len(raw.lstrip(" "))
        s = raw.strip()
        if indent == 2 and s.endswith(":"):
            cur = s[:-1].strip()
            out[cur] = {}
        elif indent == 4 and cur and ":" in s:
            k, v = s.split(":", 1)
            out[cur][k.strip()] = v.strip()
    return out


pl_text = (ROOT / "plugin.yaml").read_text(encoding="utf-8")
schema = parse_config_schema(pl_text)

check("1 plugin.yaml declares the owner-settings config_schema key set",
      set(schema) == set(EXPECTED),
      f"seen={sorted(schema)} missing={sorted(set(EXPECTED) - set(schema))} "
      f"extra={sorted(set(schema) - set(EXPECTED))}")
check("1 every config_schema entry declares an allowed non-secret type, label and description",
      all(entry.get("type") in set(EXPECTED.values())
          and entry.get("type") != "secret"
          and entry.get("label") and entry.get("description")
          for entry in schema.values()),
      str(schema))
check("1 config_schema types match the keys' code shapes",
      all(schema.get(k, {}).get("type") == t for k, t in EXPECTED.items()),
      str({k: schema.get(k, {}).get("type") for k in EXPECTED}))
check("1 defaults mirror the code defaults (4/8 concurrency, tray off, orphan watch on, 60 s batch)",
      schema.get("max_concurrency", {}).get("default") == "4"
      and schema.get("max_item_concurrency", {}).get("default") == "8"
      and schema.get("tray", {}).get("default") == "false"
      and schema.get("orphan_watch", {}).get("default") == "true"
      and schema.get("notice_batch_window_s", {}).get("default") == "60",
      str({k: schema.get(k, {}).get("default") for k in
           ("max_concurrency", "max_item_concurrency", "tray", "orphan_watch",
            "notice_batch_window_s")}))

# Core render leg: the exact row a native client's Plugins hub receives.
try:
    from hermes_cli.plugins_settings import plugin_settings_fields
except Exception as exc:  # noqa: BLE001 — host may not expose core on this path
    skip(f"2 core plugin_settings_fields render (no importable hermes_cli: {type(exc).__name__})")
else:
    fields = plugin_settings_fields("hermes-workflows", ROOT)
    by_key = {f["key"]: f for f in fields}
    check("2 core renders one settings field per declared config_schema key",
          set(by_key) == set(EXPECTED), f"rendered={sorted(by_key)}")
    check("2 core renders the manifest types as the Plugins hub wire field types",
          all(by_key.get(k, {}).get("type") == t for k, t in WIRE_TYPES.items()),
          str({k: by_key.get(k, {}).get("type") for k in WIRE_TYPES}))
    check("2 rendered fields carry non-empty labels and descriptions",
          all(f.get("label") and f.get("description") for f in fields))

# Gateway-reachable mobile surfaces stay registered.
init_text = (ROOT / "__init__.py").read_text(encoding="utf-8")
api_text = (ROOT / "dashboard" / "plugin_api.py").read_text(encoding="utf-8")
check("3 manifest declares the workflow tool",
      bool(re.search(r"^provides_tools:\n((?:[ \t]+-.*\n|[ \t]+#.*\n|\s*\n)*)", pl_text, re.M))
      and "- workflow" in re.search(
          r"^provides_tools:\n((?:[ \t]+-.*\n|[ \t]+#.*\n|\s*\n)*)", pl_text, re.M).group(1))
check("3 plugin registers the workflow tool, skill and /wf command in register()",
      'ctx.register_tool(name="workflow"' in init_text
      and 'ctx.register_skill("workflow"' in init_text
      and 'ctx.register_command("wf"' in init_text
      and (ROOT / "SKILL.md").is_file())
check("3 dashboard backend keeps the plugin API runs route the mobile gateway calls",
      '@router.get("/runs")' in api_text
      and '@router.post("/runs/{run_id}/gate' in api_text
      and (ROOT / "dashboard" / "manifest.json").is_file())

print(f"\n{'ALL PASS' if fails == 0 else str(fails) + ' FAILED'}")
sys.exit(1 if fails else 0)
