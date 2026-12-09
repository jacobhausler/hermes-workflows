#!/usr/bin/env python3
"""Run a command and print the resources its process tree consumed.

est-mwm7b.6: sizing the CI fan-out needs REALIZED per-lane CPU/memory, not
the reservation. The hw-ci image has no GNU time, so this is the same
accounting done in-repo: fork the child, os.wait4 returns its rusage — for a
well-behaved parent (suite.py waits on every case process) the rusage at exit
already folds in every waited-for descendant, exactly what /usr/bin/time -v
reports. Orphans that outlive the child are not counted.

Usage: lane-time.py [--record DIR] -- <cmd> [args...]

When --record DIR exists after the child, the line is also written to
DIR/lane-resources.txt (a red pass keeps its ledger tgz; the print is what
survives in the task log either way). The child's exit code propagates:

  lane-resources: user_s=... sys_s=... cpu_s=... wall_s=... max_rss_mb=...

Stdlib only; runs inside the dispatched image (host mode, uid 1000).
"""
import os
import sys
import time

def main(argv):
    record = None
    if argv[:1] == ["--record"]:
        if len(argv) < 2:
            print("lane-time: --record needs a directory", file=sys.stderr)
            return 2
        record, argv = argv[1], argv[2:]
    if argv[:1] == ["--"]:
        argv = argv[1:]
    if not argv:
        print("lane-time: usage: lane-time.py [--record DIR] -- <cmd> [args...]",
              file=sys.stderr)
        return 2
    t0 = time.monotonic()
    pid = os.fork()
    if pid == 0:
        try:
            os.execvp(argv[0], argv)
        finally:
            os._exit(127)
    _, status, ru = os.wait4(pid, 0)
    wall = time.monotonic() - t0
    line = (
        f"lane-resources: user_s={ru.ru_utime:.1f} sys_s={ru.ru_stime:.1f} "
        f"cpu_s={ru.ru_utime + ru.ru_stime:.1f} wall_s={wall:.1f} "
        f"max_rss_mb={ru.ru_maxrss / 1024:.0f}"
    )
    print(line)
    if record and os.path.isdir(record):
        try:
            with open(os.path.join(record, "lane-resources.txt"), "w") as fh:
                fh.write(line + "\n")
        except OSError as exc:  # a metric must never turn a green lane red
            print(f"lane-time: could not write ledger file: {exc}", file=sys.stderr)
    return os.waitstatus_to_exitcode(status)

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
