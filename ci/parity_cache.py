#!/usr/bin/env python3
"""Subject and advisory verdict lookup for ci-parity.sh."""
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import time

TTL = 3600
MAX_RECEIPTS = 64


def subject(root):
    digest = hashlib.sha256()
    if (root / ".git").exists():
        # Include both HEAD (pack provenance depends on it) and the actual
        # synced working bytes: an edit without a commit still changes the job.
        digest.update(subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root))
        listing = subprocess.check_output(
            ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=root
        )
        paths = set(map(os.fsdecode, listing.split(b"\0")[:-1]))
    else:
        digest.update(b"source-export\0")
        paths = {str(p.relative_to(root)) for p in root.rglob("*")
                 if p.is_symlink() or not p.is_dir()}
    for rel in sorted(paths):
        if rel == ".ci-verdict" or rel.startswith(".ci-job-"):
            continue
        path = root / rel
        digest.update(os.fsencode(rel) + b"\0")
        try:
            mode = path.lstat().st_mode
        except FileNotFoundError:
            digest.update(b"missing\0")
            continue
        if stat.S_ISLNK(mode):
            content = hashlib.sha256(os.fsencode(os.readlink(path))).digest()
        elif stat.S_ISREG(mode):
            with path.open("rb") as stream:
                content = hashlib.file_digest(stream, "sha256").digest()
        else:
            raise ValueError(f"cannot fingerprint {path}: not a file or symlink")
        digest.update(str(mode).encode() + b"\0" + content)
    return digest.hexdigest()


def verdict(path, expected, now):
    try:
        if path.is_symlink() or not path.is_file():
            return None
        with path.open("rb") as f:
            age = now - os.fstat(f.fileno()).st_mtime
            if not 0 <= age < TTL:
                return None
            row = json.loads(f.read(1024))
        if (not isinstance(row, dict) or row.keys() != {"verdict", "subject", "complete", "total"}
                or row["subject"] != expected or row["complete"] is not True
                or type(row["total"]) is not int or row["total"] != 1):
            return None
        if row["verdict"] in ("PASS", "FAIL"):
            return row["verdict"]
    except (OSError, ValueError):
        pass  # an unreadable or torn receipt cannot vote
    return None


def sweep(cache, now):
    fresh = []
    for directory in cache.iterdir():
        if (not re.fullmatch(r".+-[0-9a-f]{64}", directory.name)
                or directory.is_symlink() or not directory.is_dir()):
            continue
        for path in (*directory.glob(".verdict.*"), directory / "verdict.json"):
            try:
                st = path.lstat()
                if not stat.S_ISREG(st.st_mode):
                    continue
                if not 0 <= now - st.st_mtime < TTL:
                    path.unlink()
                elif path.name == "verdict.json":
                    fresh.append((st.st_mtime, path))
            except OSError:
                continue  # concurrent writer/pruner; caching is optional
        try:
            directory.rmdir()  # never recurse into an active writer's directory
        except OSError:
            pass
    # Oldest first, path as tiebreaker: keep at most 63 before this run publishes.
    for _, path in sorted(fresh)[:max(0, len(fresh) - MAX_RECEIPTS + 1)]:
        try:
            path.unlink()
            path.parent.rmdir()
        except OSError:
            pass


def main():
    if sys.argv[1] == "subject":
        print(subject(Path.cwd()))
    elif sys.argv[1] == "lookup":
        directory, expected = Path(sys.argv[2]), sys.argv[3]
        now = time.time()
        try:
            sweep(directory.parent, now)
        except OSError:
            pass
        print(verdict(directory / "verdict.json", expected, now) or "")
    else:
        raise ValueError("expected subject or lookup")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(f"CI parity cache unavailable: {exc}")
