#!/usr/bin/env python3
"""Print the versions of a Forgejo generic package older than a day (est-mwm7b).

`gates` on the Forgejo CI lane keeps each run's shard ledgers in the forge's
generic package registry (package hw-ci-ledgers, version = run id) and drops
them when green. This picks what a red or abandoned run left behind, so the
store stays bounded. Input: the JSON list from GET /api/v1/packages/<owner>.
Stdlib only.
"""
import datetime as dt
import json
import sys

MAX_AGE = dt.timedelta(days=1)


def stale(rows, name, now):
    out = []
    for row in rows or []:
        if row.get("name") != name or not row.get("created_at"):
            continue
        made = dt.datetime.fromisoformat(row["created_at"].replace("Z", "+00:00"))
        if now - made > MAX_AGE:
            out.append(str(row["version"]))
    return out


if __name__ == "__main__":
    with open(sys.argv[1], encoding="utf-8") as fh:
        rows = json.load(fh)
    for version in stale(rows, sys.argv[2], dt.datetime.now(dt.timezone.utc)):
        print(version)
