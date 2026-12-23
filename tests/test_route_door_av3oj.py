#!/usr/bin/env python3
"""est-av3oj W3-S1 (a) + (c′) + the still-real door half of (e): the route door names
its evidence, and a provider the seat cannot route dies at the door instead of in the
child.

Plan v8 §9 test 12 vectors, verbatim: `astra/gpt-6-astra`, `litellm/foo`,
`opnaic-codex/fixture-reasoning-v2` → typed refusal, catalog on stderr, no truncated split. The
aggregator-slug vector (a `vendor/model` id whose prefix is a vendor namespace inside a
routing aggregator's own catalog) PASSES the door and stays UNsplit — that is the
est-2ek.1.46 exclusion, which survives here as data read from the credential source,
never as a pinned provider list (tests/test_literal_provider_prefix_46.py stays
byte-identical beside this file and pins the split half).

Legs:
  (a)  the route-unavailable refusal carries provenance — its evidence source, an as-of
       time and the configured-provider catalog — beside the remedy copy that already
       shipped (#25 / #24c: the remedy text itself is unchanged);
  (c′) an unknown `provider/model` prefix is refused at the submit door with a typed
       error naming the prefix, the credentialed+configured catalog and the remedy,
       instead of passing through unsplit (the est-2ek.1.46 HTTP-400 class);
  (e)  an explicit `provider:` pin that is neither credentialed nor configured is
       refused at submit, with that catalog on stderr;
  (f)  fail-open law: with no provider surface to compare against (stdlib-only host,
       empty seat catalog, or a credential read that cannot answer) today's prefix-only
       rule rides and the launch is not refused — absence of evidence never blocks;
  (g)  a 429 / Retry-After stays on the warn-and-launch branch and is never amplified:
       one ping per distinct route, one refusal per name, no retry loop over a refused
       name.

Stdlib only; the core ping seam and the credential read are stubbed — no network, no
credential requirement, nothing written outside the sandboxed root.
Run: python3 tests/test_route_door_av3oj.py

Hold-refix legs (verdict 7528181435): the private-import row's unavailable-core fallback
(CoreCredentialReadFallback), the quota refusal's stamp observation time (the two
`test_quota_refusal_*` time legs), and the reviewer's RAW-catalog fixture
(RawCatalogProviderPin) — there the credential rows are raw core catalog data and the
plugin's own aggregator classification runs, so a vendor namespace that is neither an
authenticated nor a configured provider may not pass the door as an explicit pin.
"""
import importlib.util
import io
import json
import os
import re
import sys
import tempfile
import time
import types
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
spec = importlib.util.spec_from_file_location("wf_door_av3oj", ROOT / "__init__.py")
door = importlib.util.module_from_spec(spec)
spec.loader.exec_module(door)
import wf_test_isolation as _iso71; _iso71.install(door)  # #71 r5: pin settings.runs_root too

# The seat this lap: one configured provider (via the alias target's prefix), one
# credentialed provider that is NOT seat-routed, and one routing aggregator whose own
# catalog is `vendor/model` ids — so `anthropic` is a vendor namespace, not a provider.
SEAT = {"default": "seat-default", "aliases": {"sample": "openai-codex/fixture-reasoning-v1"}}
CRED_IDS = {"openai-codex", "lite-llm"}
AGG_VENDORS = {"anthropic"}
PROV = {"source": "core list_authenticated_providers (fixture)", "as_of": "2026-12-08T00:00:00+00:00"}

def unavailable_catalog():
    """The (c′) no-evidence answer, built lazily so this file still imports (RED, not
    broken) on a main that has no credential seam yet."""
    src = getattr(door, "_CRED_CATALOG_UNAVAILABLE", "core credential read unavailable")
    return set(), set(), {"source": src, "as_of": "2026-12-08T00:00:00+00:00"}


# fake core: agent.retry_utils is what reads the Retry-After header off the exception.
_fake_agent = types.ModuleType("agent"); _fake_agent.__path__ = []
_fake_ru = types.ModuleType("agent.retry_utils")


def _parse_retry_after(headers):
    try:
        return int(dict(headers or {}).get("Retry-After"))
    except Exception:
        return None


_fake_ru.parse_retry_after_seconds = _parse_retry_after
sys.modules.setdefault("agent", _fake_agent)
sys.modules["agent.retry_utils"] = _fake_ru


class HTTPError(Exception):
    """The openai escape-line shape the door's ping failure path reads: status attr,
    str with the body head, and a response carrying the server's Retry-After."""

    def __init__(self, status, body, retry_after=None):
        super().__init__(f"Error code: {status} - {body}")
        self.status_code = status
        self.response = types.SimpleNamespace(headers=(
            {"Retry-After": str(retry_after)} if retry_after is not None else {}))


def agent_node(nid, **kw):
    return {"id": nid, "type": "agent", "goal": "route", **kw}


class RouteDoorAv3oj(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="wf-door-av3oj-")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        env = patch.dict(os.environ, {"HERMES_HOME": tmp.name,
                                      "WF_RUNS_ROOT": str(self.home / "workflows"),
                                      "HERMES_WF_HERMES_BIN": "offline"})
        env.start()
        self.addCleanup(env.stop)
        # The seat's own provider table is the surface an explicit `provider:` pin
        # contradicts; the seam is patched below so the answer does not depend on what
        # config reader this host happens to have warm.
        (self.home / "config.yaml").write_text(
            "model:\n  default: seat-default\n"
            "providers:\n  lite-llm:\n    name: Lite-LLM\n"
            "    base_url: http://lan.invalid:4000/v1\n")
        for target, value in (("_seat_model_cfg", lambda: dict(SEAT)),
                              ("model_tiers", lambda: {}),
                              ("_credentialed_provider_catalog",
                               lambda: (set(CRED_IDS), set(AGG_VENDORS), dict(PROV))),
                              ("_configured_provider_ids", lambda: {"lite-llm"}),
                              ("_provider_listing", lambda p: None),
                              ("_spawn_runner", lambda r: None)):
            p = patch.object(door, target, value, create=True)
            p.start()
            self.addCleanup(p.stop)
        self.pings = []
        self.ping_behavior = {}
        _orig_call_llm = door._import_call_llm
        door._import_call_llm = lambda: self._call_llm
        self.addCleanup(setattr, door, "_import_call_llm", _orig_call_llm)
        # A committed graph is never in the lane registry here, but keep the door off
        # the estate shelf whatever it resolves.
        (self.home / "workflows").mkdir(exist_ok=True)

    def _call_llm(self, task=None, model=None, messages=None, max_tokens=None,
                  timeout=None, route_info=None, provider=None, **kw):
        self.pings.append((str(provider or ""), str(model or "")))
        b = self.ping_behavior.get("default", {})
        # an answer records the route core chose: the pinned pair, unless the case
        # overrides it (a fallback-ladder answer records a DIFFERENT route).
        if route_info is not None:
            route_info.update(b.get("record", {"provider": provider, "model": model}))
        exc = b.get("raise_")
        if exc is not None:
            raise exc
        return "pong"

    def dead(self, status=401, body="no credentials", retry_after=None):
        self.ping_behavior["default"] = {"raise_": HTTPError(status, body, retry_after)}

    # ---------- (a) provenance on the route-unavailable refusals ----------
    def test_dead_pin_refusal_carries_evidence_asof_and_catalog(self):
        self.dead(401)
        out = door.act_run({"graph": {"name": "a-dead", "nodes": [
            agent_node("a", model="sample")]}, "dry_run": True})
        err = out.get("error") or ""
        self.assertIn("route_unavailable at submit", err, out)
        self.assertIn("route DEAD at submit", err, out)
        # the shipped remedy copy still rides verbatim
        self.assertIn("repoint it, or opt into the fallback ladder explicitly with "
                      "require_route: false ON THAT NODE", err, out)
        # (a): provenance — source, as-of, configured-provider catalog
        self.assertIn("evidence submit-time preflight ping", err, out)
        self.assertRegex(err, r"as-of \d{4}-\d{2}-\d{2}T\d{2}:\d{2}")
        self.assertRegex(err, r"configured providers: [^\]]*\bopenai-codex\b")

    def test_quota_refusal_carries_evidence_asof_and_catalog(self):
        cache = self.home / "quota.json"
        cache.write_text(json.dumps({"openai-codex/fixture-reasoning-v1": {
            "resets_epoch": time.time() + 3600, "at": time.time(), "marker": "q"}}))
        p = patch.dict(os.environ, {"WF_QUOTA_CACHE": str(cache)})   # offline: no recovery ping
        p.start()
        self.addCleanup(p.stop)
        out = door.act_run({"graph": {"name": "a-quota", "nodes": [
            agent_node("a", model="sample")]}, "dry_run": True})
        err = out.get("error") or ""
        self.assertIn("route_unavailable at submit", err, out)
        self.assertIn("quota-exhausted", err, out)
        self.assertIn("resets", err, out)                                   # the horizon note stays
        self.assertIn("evidence runner quota cache", err, out)
        self.assertRegex(err, r"as-of \d{4}-\d{2}-\d{2}T\d{2}:\d{2}")
        self.assertRegex(err, r"configured providers: [^\]]*\bopenai-codex\b")

    # ---------- (a/refix 3) the quota refusal's as-of is the STAMP's observation time ----------
    def test_quota_refusal_reports_the_stamps_observation_time(self):
        """The runner retains `at` on every quota stamp (wf.py _quota_note); an
        operator reading a refusal must learn how OLD that evidence is, so the as-of is
        the stamp's own observation time, not the submit clock. The stamp carries a
        known past `at`, hours away from any submit, so the two renderings cannot agree."""
        cache = self.home / "quota.json"
        observed = time.time() - 2 * 3600 - 37          # two hours before this submit
        cache.write_text(json.dumps({"openai-codex/fixture-reasoning-v1": {
            "resets_epoch": time.time() + 3600, "at": observed, "marker": "q"}}))
        p = patch.dict(os.environ, {"WF_QUOTA_CACHE": str(cache)})   # offline: no recovery ping
        p.start()
        self.addCleanup(p.stop)
        out = door.act_run({"graph": {"name": "a-quota-at", "nodes": [
            agent_node("a", model="sample")]}, "dry_run": True})
        err = out.get("error") or ""
        self.assertIn("route_unavailable at submit", err, out)
        self.assertIn("quota-exhausted", err, out)                   # the horizon note stays
        expected = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(observed))
        self.assertIn(f"as-of {expected}", err, out)                  # the stamp's own moment

    def test_quota_refusal_legacy_stamp_without_at_says_unknown(self):
        """A stamp written before the `at` field existed carries no observation time.
        Saying so is honest degradation; printing the submit clock would fake freshness."""
        cache = self.home / "quota.json"
        cache.write_text(json.dumps({"openai-codex/fixture-reasoning-v1": {
            "resets_epoch": time.time() + 3600, "marker": "q"}}))
        p = patch.dict(os.environ, {"WF_QUOTA_CACHE": str(cache)})   # offline: no recovery ping
        p.start()
        self.addCleanup(p.stop)
        out = door.act_run({"graph": {"name": "a-quota-legacy", "nodes": [
            agent_node("a", model="sample")]}, "dry_run": True})
        err = out.get("error") or ""
        self.assertIn("route_unavailable at submit", err, out)
        self.assertIn("as-of unknown", err, out)
        self.assertNotRegex(err, r"as-of \d{4}-")        # no submit clock masquerading as evidence time

    # ---------- (c′) unknown compound prefix → typed refusal ----------
    def test_plan_test_12_vectors_are_refused_at_the_door(self):
        for model, prefix in (("astra/gpt-6-astra", "astra"),
                              ("litellm/foo", "litellm"),
                              ("opnaic-codex/fixture-reasoning-v2", "opnaic-codex")):
            self.dead(200)                              # never reached: the door refuses first
            self.pings.clear()
            out = door.act_run({"graph": {"name": "c-prime", "nodes": [
                agent_node("n", model=model)]}, "dry_run": True})
            err = out.get("error") or ""
            self.assertIn("provider_unrouted at submit", err, (model, out))
            self.assertIn(f"'{prefix}'", err, (model, out))                 # names the prefix
            self.assertIn(model, err, (model, out))                         # names the author's literal
            for known in ("anthropic", "lite-llm", "openai-codex"):         # the catalog
                self.assertIn(known, err, (model, out))
            self.assertIn("repoint", err, (model, out))                     # the remedy
            self.assertEqual([], self.pings, f"{model}: a refused name was pinged anyway")

    def test_refused_node_def_is_not_truncated_or_split(self):
        n = agent_node("n", model="astra/gpt-6-astra")
        door.act_run({"graph": {"name": "c-shape", "nodes": [n]}, "dry_run": True})
        self.assertNotIn("provider", n, n)               # no truncated split
        self.assertEqual("astra/gpt-6-astra", n["model"], n)

    def test_aggregator_vendor_id_passes_the_door_unsplit(self):
        """est-2ek.1.46 at the door: a vendor namespace inside a routing aggregator's own
        catalog is not a provider claim — it passes and is left UNsplit."""
        self.ping_behavior["default"] = {"record": {"provider": "", "model": "anthropic/claude-opus-5-5"}}
        n = agent_node("agg", model="anthropic/claude-opus-5-5")
        out = door.act_run({"graph": {"name": "c-agg", "nodes": [n]}, "dry_run": True})
        self.assertIsNone(out.get("error"), out)
        self.assertNotIn("provider", n, n)
        self.assertEqual("anthropic/claude-opus-5-5", n["model"], n)
        rows = out.get("routes") or []
        row = next((r for r in rows if "agg" in (r.get("nodes") or [])), {})
        self.assertEqual({"provider": None, "model": "anthropic/claude-opus-5-5"},
                         row.get("resolved"), out)

    # ---------- (e) explicit provider pin ----------
    def test_explicit_unknown_provider_pin_refused_with_catalog_on_stderr(self):
        self.dead(200)
        self.pings.clear()
        err_stream = io.StringIO()
        with redirect_stderr(err_stream):
            out = door.act_run({"graph": {"name": "e-pin", "nodes": [
                agent_node("a", provider="opnaic-codex", model="fixture-reasoning-v2")]}, "dry_run": True})
        err = out.get("error") or ""
        self.assertIn("provider_unrouted at submit", err, out)
        self.assertIn("'opnaic-codex'", err, out)
        self.assertEqual([], self.pings, "a refused pin was pinged anyway")
        seen = err_stream.getvalue()
        self.assertIn("provider_unrouted", seen, seen)
        for known in ("anthropic", "lite-llm", "openai-codex"):
            self.assertIn(known, seen, seen)

    def test_credentialed_provider_pin_passes_the_door(self):
        """The pin that IS credentialed but is not seat-configured is accepted whole —
        core splits credential-prefixed names, so the door neither refuses nor rewrites."""
        self.ping_behavior["default"] = {"record": {"provider": "lite-llm", "model": "fixture-worker"}}
        n = agent_node("a", provider="lite-llm", model="fixture-worker")
        out = door.act_run({"graph": {"name": "e-ok", "nodes": [n]}, "dry_run": True})
        self.assertIsNone(out.get("error"), out)
        self.assertEqual("lite-llm", n["provider"], n)

    def test_pin_without_a_provider_table_launches_but_a_prefix_does_not(self):
        """An explicit `provider:` pin contradicts the seat's OWN declaration, so with no
        `providers:` table it rides today's rule (the fixture-provider shape other tests
        pin); the compound prefix only needs the seat to name providers at all, so it still
        refuses off an alias-prefixed surface."""
        p = patch.object(door, "_configured_provider_ids", lambda: set())
        p.start()
        self.addCleanup(p.stop)
        self.ping_behavior["default"] = {"record": {"provider": "alt", "model": "dead-model"}}
        out = door.act_run({"graph": {"name": "f-table", "nodes": [
            agent_node("pin_node", provider="alt", model="dead-model")]}, "dry_run": True})
        self.assertIsNone(out.get("error"), out)
        out2 = door.act_run({"graph": {"name": "f-table-2", "nodes": [
            agent_node("prefix_node", model="astra/gpt-6-astra")]}, "dry_run": True})
        self.assertIn("provider_unrouted at submit", out2.get("error") or "", out2)

    # ---------- (f) fail-open when no catalog can answer ----------
    def test_empty_seat_catalog_keeps_todays_prefix_rule(self):
        """No provider surface of its own (stdlib-only door host, bare seat config: no
        `providers:` keys and no provider-prefixed alias or tier target): the door has
        nothing to prove a name unknown against, so it stays quiet."""
        for target, value in (("_seat_model_cfg", lambda: {"default": "seat-default", "aliases": {}}),
                              ("_configured_provider_ids", lambda: set())):
            p = patch.object(door, target, value)
            p.start()
            self.addCleanup(p.stop)
        self.ping_behavior["default"] = {"record": {"provider": "", "model": "astra/gpt-6-astra"}}
        n = agent_node("a", model="astra/gpt-6-astra")
        out = door.act_run({"graph": {"name": "f-open", "nodes": [n]}, "dry_run": True})
        self.assertIsNone(out.get("error"), out)
        self.assertEqual("astra/gpt-6-astra", n["model"], n)

    def test_unavailable_credential_read_keeps_todays_prefix_rule(self):
        p = patch.object(door, "_credentialed_provider_catalog", unavailable_catalog)
        p.start()
        self.addCleanup(p.stop)
        self.ping_behavior["default"] = {"record": {"provider": "", "model": "astra/gpt-6-astra"}}
        out = door.act_run({"graph": {"name": "f-core", "nodes": [
            agent_node("a", model="astra/gpt-6-astra")]}, "dry_run": True})
        self.assertIsNone(out.get("error"), out)

    # ---------- (g) 429 / Retry-After stays warn-and-launch ----------
    def test_429_with_retry_after_warns_once_and_launches(self):
        self.dead(429, "usage limit reached", retry_after=30)
        out = door.act_run({"graph": {"name": "g-429", "nodes": [
            agent_node("a", model="sample", require_route=False)]}, "dry_run": True})
        self.assertIsNone(out.get("error"), out)
        self.assertEqual(1, len(self.pings), self.pings)            # one ping per distinct route
        self.assertIn("retry after 30s", out.get("hint", ""), out)  # the server's own horizon rides
        out2 = door.act_run({"graph": {"name": "g-429", "nodes": [
            agent_node("a", model="sample", require_route=False)]}, "dry_run": True})
        self.assertIsNone(out2.get("error"), out2)
        self.assertEqual(2, len(self.pings), self.pings)            # a second submit: still one ping


class CoreCredentialReadFallback(unittest.TestCase):
    """The reason the private-import ALLOW_LIST row carries: a core this host cannot
    import degrades the credential read to `_CRED_CATALOG_UNAVAILABLE` provenance and
    NEVER raises, so the door keeps today's prefix-only rule and launches (the #25
    fail-open law). Both #456 probe shapes: absent (sys.modules entry = None) and
    renamed (a package without the submodule's symbol)."""

    def test_unavailable_core_module_pins_the_fallback(self):
        absent = {"hermes_cli": None, "hermes_cli.config": None,
                  "hermes_cli.models": None}
        with patch.dict(sys.modules, absent):
            ids, vendors, prov = door._credentialed_provider_catalog()
        self.assertEqual(set(), ids)
        self.assertEqual(set(), vendors)
        self.assertEqual(door._CRED_CATALOG_UNAVAILABLE, prov.get("source"), prov)
        # renamed: hermes_cli.config is importable, the local catalog API is not.
        pkg = types.ModuleType("hermes_cli")
        cfg_mod = types.ModuleType("hermes_cli.config")
        cfg_mod.load_config_readonly = lambda: {"providers": {"yardlocal": {}}}
        pkg.config = cfg_mod
        with patch.dict(sys.modules, {"hermes_cli": pkg, "hermes_cli.config": cfg_mod}):
            ids2, vendors2, prov2 = door._credentialed_provider_catalog()
        self.assertEqual((set(), set()), (ids2, vendors2))
        self.assertEqual(door._CRED_CATALOG_UNAVAILABLE, prov2.get("source"), prov2)

    def test_opaque_explicit_pin_survives_unavailable_catalog(self):
        with patch.object(door, "_configured_provider_ids", return_value={"yardlocal"}), \
             patch.object(door, "_credentialed_provider_catalog", unavailable_catalog):
            self.assertTrue(door._provider_claim_ok("provider-not-known-to-this-core"))


class RawCatalogProviderPin(unittest.TestCase):
    """Hold finding 2 (verdict 7528181435): the reviewer's fixture, built on RAW core
    catalog rows so the plugin's own aggregator classification runs — no stub of the
    classification result. An offline OpenRouter credential answers with a row whose
    whole catalog is `vendor/model` ids, and the seat's `providers:` table holds only
    `yardlocal`. `anthropic` is then a vendor namespace inside the aggregator's ids:
    neither authenticated nor configured. It must NOT pass the door as an explicit
    `provider:` pin (it is not a provider claim until someone authenticates it), while
    the stock `openrouter` pin and an unsplit `anthropic/…` model literal keep passing.

    HOLD 7538913019 (item 2b): the seat here is the reviewer's OWN seat, not a friendlier
    one — `providers:` = `yardlocal` only and NO `openrouter/` alias, so an
    `openrouter` pin can pass on exactly one thing: the authenticated row's own slug.
    The previous fixture seat carried `worker: openrouter/fixture-worker`, which let the
    leg pass off the seat-alias prefix and hid the regression. The default row is the
    shape the installed core actually answers with (46 `vendor/model` ids, one of them
    `openrouter/pareto-code`, i.e. the aggregator's own slug appears as a vendor
    namespace of its own row); the second leg drops that model, so nothing in the
    vendor set can carry the pin either."""

    ROWS = [{"slug": "openrouter", "name": "OpenRouter", "source": "built-in",
             "models": ["anthropic/claude-sonnet-4.5", "meta-llama/llama-3.3-70b-instruct",
                        "openrouter/pareto-code"]}]
    # The same authenticated aggregator with no model in its own namespace: `openrouter`
    # is then in NO vendor set, and only the row's own slug can route the stock pin.
    ROWS_WITHOUT_SELF_NAMESPACE = [{"slug": "openrouter", "name": "OpenRouter",
                                    "source": "built-in",
                                    "models": ["anthropic/claude-sonnet-4.5",
                                               "meta-llama/llama-3.3-70b-instruct"]}]
    CFG = {"model": {"default": "seat-default", "aliases": {}},
           "providers": {"yardlocal": {"name": "Yard Local"}}}

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="wf-door-av3oj-raw-")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        env = patch.dict(os.environ, {"HERMES_HOME": tmp.name,
                                      "WF_RUNS_ROOT": str(self.home / "workflows"),
                                      "HERMES_WF_HERMES_BIN": "offline"})
        env.start()
        self.addCleanup(env.stop)
        (self.home / "config.yaml").write_text(
            "model:\n  default: seat-default\n"
            "providers:\n  yardlocal:\n    name: Yard Local\n")
        (self.home / "workflows").mkdir(exist_ok=True)
        # The Hermes names-only call is faked at the MODULE level: raw rows ride
        # through the plugin's real _credentialed_provider_catalog, _seat_model_cfg
        # and _configured_provider_ids (the same reads CI's installed core answers).
        pkg = types.ModuleType("hermes_cli"); pkg.__path__ = []
        cfg_mod = types.ModuleType("hermes_cli.config")
        cfg_mod.load_config_readonly = lambda: dict(self.CFG)
        cfg_mod.is_provider_enabled = lambda row: row.get("enabled", True)
        self.catalog_calls = []

        def _declared_names(value):
            if isinstance(value, str):
                return [p.strip() for p in value.split(",") if p.strip()]
            if isinstance(value, dict):
                return [str(k) for k in value]
            if isinstance(value, (list, tuple)):
                return [str(x) for x in value]
            return []

        def fake_list_authenticated_providers(*, user_providers=None, **kwargs):
            self.catalog_calls.append(dict(kwargs))
            rows = {}
            for row in self.ROWS:
                rows[str(row["slug"]).lower()] = list(row.get("models") or [])
            for slug, row in (user_providers or {}).items():
                if not isinstance(row, dict):
                    continue
                if not cfg_mod.is_provider_enabled(row):
                    rows.pop(str(slug).lower(), None)
                    continue
                names = _declared_names(row.get("models"))
                default = row.get("default_model") or row.get("model")
                if isinstance(default, str):
                    names.extend(p.strip() for p in default.split(",") if p.strip())
                rows.setdefault(str(slug).lower(), []).extend(names)
            return [{"slug": slug, "name": slug, "models": list(models)}
                    for slug, models in rows.items()]

        providers_mod = types.ModuleType("hermes_cli.model_switch_providers")
        providers_mod.list_authenticated_providers = fake_list_authenticated_providers
        pkg.config = cfg_mod
        pkg.model_switch_providers = providers_mod
        fake = patch.dict(sys.modules, {"hermes_cli": pkg, "hermes_cli.config": cfg_mod,
                                        "hermes_cli.model_switch_providers": providers_mod})
        fake.start()
        self.addCleanup(fake.stop)
        for target, value in (("model_tiers", lambda: {}),
                              ("_provider_listing", lambda p: None),
                              ("_spawn_runner", lambda r: None)):
            p = patch.object(door, target, value, create=True)
            p.start()
            self.addCleanup(p.stop)
        self.pings = []
        self.record = {"provider": "openrouter", "model": "fixture-worker"}
        _orig_call_llm = door._import_call_llm
        door._import_call_llm = lambda: self._call_llm
        self.addCleanup(setattr, door, "_import_call_llm", _orig_call_llm)

    def _call_llm(self, task=None, model=None, messages=None, max_tokens=None,
                  timeout=None, route_info=None, provider=None, **kw):
        self.pings.append((str(provider or ""), str(model or "")))
        if route_info is not None:
            route_info.update(self.record)
        return "pong"

    def test_vendor_namespace_is_refused_as_an_explicit_pin(self):
        self.pings.clear()
        err_stream = io.StringIO()
        with redirect_stderr(err_stream):
            out = door.act_run({"graph": {"name": "raw-pin", "nodes": [
                agent_node("a", provider="anthropic", model="claude-x")]},
                "dry_run": True})
        err = out.get("error") or ""
        self.assertIn("provider_unrouted at submit", err, out)
        self.assertIn("'anthropic'", err, out)
        self.assertIn("provider pin", err, out)
        self.assertEqual([], self.pings, "a refused vendor-namespace pin was pinged anyway")
        seen = err_stream.getvalue()
        self.assertIn("provider_unrouted", seen, seen)
        for known in ("anthropic", "openrouter", "yardlocal"):
            self.assertIn(known, seen, seen)
        # The plugin asks Hermes's names-only call with non-blocking catalogs.
        self.assertTrue(self.catalog_calls)
        self.assertEqual({"non_blocking_catalogs": True, "probe_custom_providers": False},
                         self.catalog_calls[-1])

    def test_catalog_call_runs_at_most_once_per_launch(self):
        self.catalog_calls.clear()
        with door._credential_catalog_launch():
            first = door._credentialed_provider_catalog()
            second = door._credentialed_provider_catalog()
        self.assertEqual(first[:2], second[:2])
        self.assertEqual(1, len(self.catalog_calls))
        door._credentialed_provider_catalog()
        self.assertEqual(2, len(self.catalog_calls))   # a new launch re-reads

    def test_newly_authenticated_vendor_can_be_pinned_without_restarting(self):
        # An aggregator's vendor is initially refused, then accepted as its own
        # provider as soon as the core status changes, with no mutation of the row.
        self.test_vendor_namespace_is_refused_as_an_explicit_pin()
        self.ROWS = [*self.ROWS, {"slug": "anthropic", "models": ["claude-x"]}]
        self.record = {"provider": "anthropic", "model": "claude-x"}
        out = door.act_run({"graph": {"name": "raw-native", "nodes": [
            agent_node("a", provider="anthropic", model="claude-x")]}, "dry_run": True})
        self.assertIsNone(out.get("error"), out)
        self.assertEqual([("anthropic", "claude-x")], self.pings)

    def test_configured_router_is_a_literal_namespace_not_a_vendor_pin(self):
        self.ROWS = []
        self.CFG = {"providers": {
            "yardlocal": {"models": {"localvendor/name": {}}},
            "disabled": {"enabled": False, "models": "hiddenvendor/name"},
        }}
        ids, vendors, _ = door._credentialed_provider_catalog()
        self.assertEqual({"yardlocal"}, ids)
        self.assertEqual({"localvendor"}, vendors)
        self.assertEqual(1, len(self.catalog_calls))   # one names-only Hermes call
        self.assertEqual({"non_blocking_catalogs": True, "probe_custom_providers": False},
                         self.catalog_calls[-1])

    def test_configured_names_extend_catalog_before_aggregator_classification(self):
        self.CFG = {"providers": {"openrouter": {"models": "bare-model"}}}
        ids, vendors, _ = door._credentialed_provider_catalog()
        self.assertEqual({"openrouter"}, ids)
        self.assertEqual(set(), vendors)  # the authenticated row is no longer all compound

    def _assert_stock_pin_passes(self):
        n = agent_node("a", provider="openrouter", model="fixture-worker")
        before = len(self.pings)
        out = door.act_run({"graph": {"name": "raw-ok", "nodes": [n]}, "dry_run": True})
        self.assertIsNone(out.get("error"), out)                  # the door did not refuse
        self.assertEqual("openrouter", n["provider"], n)          # and did not rewrite the pin
        self.assertEqual(before + 1, len(self.pings),             # one launch ping, no refusal ping
                         f"expected one ping for the accepted pin: {self.pings}")
        return out

    def test_stock_openrouter_pin_still_passes(self):
        """The reviewer's seat exactly: an OpenRouter credential whose row carries
        `openrouter/pareto-code` (so `openrouter` sits in the vendor set as a namespace
        of its OWN row), `providers:` = `yardlocal`, and NO `openrouter/` alias. The pin
        rides the authenticated row's own slug — origin/main launches this."""
        self._assert_stock_pin_passes()

    def test_stock_openrouter_pin_passes_with_no_self_namespaced_model(self):
        """The same seat with the row's `openrouter/…` model removed: nothing in the
        vendor set can carry the pin, so only the aggregator's OWN slug can. The control
        that keeps the cure from being "vendors are provider pins after all" —
        `anthropic` stays refused on the very same seat, listed as a vendor namespace."""
        self.ROWS = self.ROWS_WITHOUT_SELF_NAMESPACE
        self._assert_stock_pin_passes()
        err_stream = io.StringIO()
        with redirect_stderr(err_stream):
            refused = door.act_run({"graph": {"name": "raw-vendor", "nodes": [
                agent_node("b", provider="anthropic", model="claude-x")]},
                "dry_run": True})
        self.assertIn("provider_unrouted at submit", refused.get("error") or "", refused)
        seen = err_stream.getvalue()
        providers_cat = seen.split("providers:", 1)[1].split("vendor namespaces", 1)[0]
        vendor_cat = seen.rsplit("vendor namespaces", 1)[1]
        self.assertIn("openrouter", providers_cat, seen)      # the slug is a PROVIDER
        self.assertIn("anthropic", vendor_cat, seen)          # the vendor is not
        self.assertNotIn("openrouter", vendor_cat, seen)      # never both, on this seat

    def test_vendor_model_literal_still_passes_unsplit(self):
        self.record = {"provider": "", "model": "anthropic/claude-sonnet-4.5"}
        n = agent_node("agg", model="anthropic/claude-sonnet-4.5")
        out = door.act_run({"graph": {"name": "raw-agg", "nodes": [n]}, "dry_run": True})
        self.assertIsNone(out.get("error"), out)
        self.assertNotIn("provider", n, n)
        self.assertEqual("anthropic/claude-sonnet-4.5", n["model"], n)


if __name__ == "__main__":
    unittest.main(verbosity=2)