#!/usr/bin/env python3
"""Probe child for the door's authenticated-provider catalog read.

Spawned by ``__init__._probe_hermes_provider_rows`` in its own session. It asks
Hermes's names-only ``list_authenticated_providers`` call and writes ONLY
provider slugs and model ids to the JSON file named by ``WF_CRED_CATALOG_OUT``.
It exits at once (``os._exit``) so no refresh thread the core call warmed can
outlive the read; on timeout the parent kills its process group.
"""
import json
import os
import sys


def _emit(path, payload):
    try:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(payload, fh)
    except Exception:
        pass


def _read_rows():
    from hermes_cli.config import load_config_readonly
    from hermes_cli.model_switch_providers import list_authenticated_providers
    rows = list_authenticated_providers(
        user_providers=(load_config_readonly() or {}).get("providers") or {},
        probe_custom_providers=False, non_blocking_catalogs=True)
    if not isinstance(rows, (list, tuple)):
        return None
    keep = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        models = row.get("models")
        if isinstance(models, (list, tuple)):
            models = [str(mid) for mid in models]
        else:
            models = []
        keep.append({"slug": row.get("slug"), "models": models})
    return keep


def main():
    pp = os.environ.pop("WF_CRED_CATALOG_SYS_PATH", "")
    if pp:
        try:
            for entry in reversed(json.loads(pp)):
                if entry and entry not in sys.path:
                    sys.path.insert(0, entry)
        except Exception:
            pass
    out_path = os.environ.pop("WF_CRED_CATALOG_OUT", "")
    try:
        rows = _read_rows()
        if rows is None:
            _emit(out_path, {"ok": False, "error": "non_list_answer"})
        else:
            _emit(out_path, {"ok": True, "rows": rows})
    except BaseException as exc:
        _emit(out_path, {"ok": False, "error": type(exc).__name__})
    os._exit(0)


if __name__ == "__main__":
    main()
