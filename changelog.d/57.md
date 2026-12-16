test(cj2): pin the `_adopt_child` stub signatures in both cj2 probes (est-mu9xn)

bump: patch

Bughunt-v203 bucket-a (wp-w102 row 16): `tests/ship20-cj2-faults-probes.py`
and `tests/test_fanout_input_generation_cj2.py` wrap `wf._adopt_child` with
position-mirroring stubs, and no gate caught a drifted stub — only a runtime
TypeError on some leg, or nothing at all when a position moved with the same
arity. Both stubs now declare exactly the shipped signature
`(meta, node, index, child, schema, fo_cancel=None)` (the faults probe passes
`fo_cancel` through instead of absorbing `**kw`), and
`tests/test_adopt_child_stub_shape.py` compares each stub's AST-declared
signature to `inspect.signature(wf._adopt_child)` parameter-for-parameter.
No production bytes changed.
