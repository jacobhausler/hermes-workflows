fix(launcher): the child-launcher resolution is ONE law for the door, the runner's boot re-resolve, and every tick/watchdog-driven door respawn; the candidate set gains /opt/homebrew/bin (stock Apple-Silicon location); both launcher spawn-failure texts name the launcher they tried; INSTALL.md states the serving-process PATH/HOME precondition.

Pre-fix there were two laws: the door resolved owner setting > env > serving
PATH > four curated candidates > bare 'hermes', and the runner, at boot,
re-resolved a missing pin under a second, weaker law (PATH which + bare
fallback only) that could not reach the operator knobs or any install
location. On the default fresh macOS install the candidate set was blind to
the brew CLI at /opt/homebrew/bin/hermes while launchd/Finder-launched
backends carry a PATH that does not include it — a root-owned systemd unit on
Linux with a user install is the same silent miss, since Path.home() consults
the unit's HOME. Every node then died typed 'launcher spawn failed' naming
neither the launcher nor the serving process, and the death-table's advice
(per-run run.json surgery) re-derived the miss on the next run. Now: one
resolver in wfcommon (the door seam and the runner boot both call it; the
weaker law is collapsed, not extended), the Apple-Silicon location in the
shipped candidates, the launcher named in the node-spawn death and the
display-title probe refusal, an INSTALL.md Requirements bullet teaching that
the serving process must resolve `hermes` on its own PATH — units and app
launches carry their own — and a death-table fork that distinguishes fixing
the BOOT (pin settings.hermes_bin / HERMES_WF_HERMES_BIN, or give the unit
the PATH) from repairing a moved absolute pin. Pinned by
tests/test_launcher_resolution_w2n15.py (knob order, candidate discovery,
the shipped set's contents, door/runner law identity, and a real runner boot
where a missing pin resolves through the operator env — the shape the weaker
law died on), with tests/test_launcher_recovery_851.py's fails-closed leg
pinned hermetically under the unified law.
