"""Independent publishers, bounded cyclic reads, and legacy spool readback."""
import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import notice_spool as spool


class AliasEdges(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())) / '.notice-spool'
        self.root.mkdir()

    def test_independent_rotation_writes_survive_the_same_interleave(self):
        # Both publishers have prepared their write but neither has published.
        # At base both writes were complete maps built from the same snapshot.
        write = spool._atomic_write
        barrier = threading.Barrier(2)

        def simultaneous(path, data):
            barrier.wait(timeout=5)
            return write(path, data)

        with patch.object(spool, '_atomic_write', simultaneous), ThreadPoolExecutor(2) as pool:
            a = pool.submit(spool._note_alias, self.root, 'a', 'b')
            b = pool.submit(spool._note_alias, self.root, 'b', 'a')
            a.result(timeout=10)
            b.result(timeout=10)
        with self.subTest('both facts survive'):
            self.assertEqual(spool._alias_map(self.root), {'a': 'b', 'b': 'a'})
        with self.subTest('one durable file per predecessor'):
            self.assertEqual(len(list((self.root / 'aliases').iterdir())), 2)
        with self.subTest('the cycle closes from either end'):
            self.assertEqual(spool._closure(self.root, 'a'), {'a', 'b'})
            self.assertEqual(spool._closure(self.root, 'b'), {'a', 'b'})

    def test_historical_lineage_is_read_and_current_edge_wins(self):
        old = {'head': 'live', 'older': 'head'}
        legacy = self.root / 'aliases.json'
        legacy.write_text(json.dumps(old), encoding='utf-8')
        self.assertEqual(spool._closure(self.root, 'live'), {'live', 'head'})
        spool._note_alias(self.root, 'head', 'next')
        self.assertEqual(spool._closure(self.root, 'next'), {'head', 'next'})
        self.assertEqual(spool._closure(self.root, 'head'), {'older', 'head', 'next'})
        self.assertEqual(spool._closure(self.root, 'live'), {'live'})
        self.assertEqual(json.loads(legacy.read_text(encoding='utf-8')), old)

    def test_legacy_and_edge_stores_compose_in_one_chain(self):
        # The upgrade path: an old binary keeps appending to aliases.json while
        # a new one writes edge files. Neither writer may hide the other.
        (self.root / 'aliases.json').write_text(json.dumps({'a': 'b'}),
                                                encoding='utf-8')
        spool._note_alias(self.root, 'b', 'c')
        self.assertEqual(spool._closure(self.root, 'a'), {'a', 'b', 'c'})
        self.assertEqual(spool._closure(self.root, 'c'), {'b', 'c'})
        # A pre-upgrade edge is still visible after the process reloads.
        self.assertEqual(spool._alias_map(self.root), {'a': 'b', 'b': 'c'})

    def test_cap_prunes_the_least_recent_edge_not_the_replaced_edge(self):
        with patch.object(spool, 'ALIAS_CAP', 2):
            spool._note_alias(self.root, 'a', 'first-a')
            spool._note_alias(self.root, 'b', 'first-b')
            # Give both edges an old deterministic age; refresh only a.
            for path in (self.root / 'aliases').iterdir():
                os.utime(path, (1, 1))
            spool._note_alias(self.root, 'a', 'next-a')
            spool._note_alias(self.root, 'c', 'first-c')
        self.assertEqual(spool._closure(self.root, 'b'), {'b'})
        self.assertEqual(spool._closure(self.root, 'a'), {'a', 'next-a'})
        self.assertEqual(spool._closure(self.root, 'c'), {'c', 'first-c'})
        self.assertEqual(len(list((self.root / 'aliases').iterdir())), 2)

    def test_next_write_reaps_only_stale_publish_debris(self):
        directory = self.root / 'aliases'
        directory.mkdir()
        stale = directory / 'stale.json.123.456.tmp'
        recent = directory / 'recent.json.123.456.tmp'
        stale.touch()
        recent.touch()
        os.utime(stale, (1, 1))
        spool._note_alias(self.root, 'a', 'b')
        self.assertFalse(stale.exists())
        self.assertTrue(recent.is_file())
        self.assertEqual(spool._closure(self.root, 'b'), {'a', 'b'})

    def test_unwritable_edge_store_does_not_hide_legacy_or_raise(self):
        (self.root / 'aliases').touch()
        (self.root / 'aliases.json').write_text('{"old": "live"}', encoding='utf-8')
        spool._note_alias(self.root, 'a', 'b')
        self.assertEqual(spool._closure(self.root, 'live'), {'old', 'live'})
        self.assertEqual(spool._closure(self.root, 'a'), {'a'})


if __name__ == '__main__':
    unittest.main(verbosity=2)
