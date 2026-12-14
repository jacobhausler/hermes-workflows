#!/usr/bin/env python3
"""Render the GitHub CI adapter from the Forgejo trunk workflow (stdlib only).

The template owns runner provisioning, artifact transport and GitHub-specific
conditions. `# mirror: <key>` in Forgejo exports a named step; use the whole
step where the command is portable, or just its name where the host adapter
differs. Indentation is the repository workflow format, not general YAML.
"""
import argparse
import hashlib
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / ".forgejo/workflows/ci.yml"
MIRROR = ROOT / ".github/workflows/ci.yml"
TEMPLATE = ROOT / "ci/github-ci.yml.in"


def scalar(source, key, pattern):
    values = re.findall(rf'^  {key}: ({pattern})(?:[ \t]+#.*)?$', source, re.M)
    if len(values) != 1:
        raise ValueError(f"Forgejo CI must define exactly one {key}")
    return values[0]


def pins(source):
    return (scalar(source, "HERMES_PIN", r"[0-9a-f]{40}"),
            scalar(source, "PYTHON_VERSION", r'"[0-9]+\.[0-9]+"').strip('"'))


def render(source, template):
    pin, python = pins(source)
    fields = {"pin": pin, "python": python}
    jobs = source.split("\njobs:\n", 1)[1]
    shards = scalar(source, "SHARDS", r'"[1-9][0-9]*"').strip('"')
    for job, name in re.findall(r"^  ([\w-]+):\n    name: (.+)$", jobs, re.M):
        if job == "gates-shard":
            if not name.endswith(f"/{shards})"):
                raise ValueError("Forgejo shard label must end in /SHARDS)")
            name = name.removesuffix(f"/{shards})") + "/8)"
        fields[f"job.{job}"] = name

    # A named export is one six-space step followed by deeper (or blank) lines.
    for key, name, body in re.findall(
        r"^      # mirror: ([\w-]+)\n      - name: (.+)\n((?: {7,}[^\n]*\n|\n)*)", jobs + "\n", re.M
    ):
        if f"name.{key}" in fields:
            raise ValueError(f"duplicate Forgejo mirror step {key}")
        fields[f"name.{key}"] = name
        fields[f"step.{key}"] = f"      - name: {name}\n{body.rstrip()}"
    result = re.sub(r"@\{([\w.-]+)\}", lambda m: fields[m[1]], template)
    stamp = hashlib.sha256(source.encode("utf-8")).hexdigest()
    return ("# Generated from .forgejo/workflows/ci.yml + ci/github-ci.yml.in.\n"
            "# Regenerate: bash ci/ci-parity.sh --write-github\n"
            f"# Forgejo source SHA-256: {stamp}\n" + result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--pins", action="store_true")
    group.add_argument("--write", action="store_true")
    args = parser.parse_args()
    try:
        source = SOURCE.read_text(encoding="utf-8")
        if args.pins:
            print(*pins(source))
            return
        text = render(source, TEMPLATE.read_text(encoding="utf-8"))
        if args.write:
            MIRROR.write_text(text, encoding="utf-8")
        else:
            print(text, end="")
    except (OSError, KeyError, ValueError, IndexError) as exc:
        parser.exit(1, f"CI mirror: {exc}\n")


if __name__ == "__main__":
    main()
