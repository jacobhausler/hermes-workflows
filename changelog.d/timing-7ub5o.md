bump: patch

* Six timing-sensitive test files no longer bet on how fast a child starts or a runner finishes: `test_wait_receipt_gate.py`, `test_params_contract_bwv0h.py`, `test_ratelimit_park_walls_159c.py`, `test_amend_reload_observed_sy34250.py`, `test_admission_broker_red_probe_sy34259.py` and `test_machine_watch_94.py`. Their legs now follow a recorded order, a virtual clock or a time window of their own. No engine change.
