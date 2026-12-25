"""Deterministic protocol and storage cases for the independent M04 fixture."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from yard_server import CAPACITY, REVISION, Store, Yard, owner_key


def drain(v):
    return [v.out.get_nowait() for _ in range(v.out.qsize())]


def step(v, /, direction, seq=None, **extra):
    m = dict(v=1, kind='step', scene=v.scene, seq=v.expected if seq is None else seq, dir=direction)
    v.room.handle(v, {**m, **extra})
    return drain(v)


def ready(v):
    v.room.handle(v, dict(v=1, kind='ready', scene=v.scene, contentRev=REVISION))
    return drain(v)


class Protocol(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = Store(Path(folder.name) / 'test.sqlite3')
        self.addCleanup(self.store.close)
        self.yard = Yard(self.store)
        self.token, self.a = self.yard.open(None)
        drain(self.a)
        ready(self.a)

    def test_T01_T02_loading_and_spawn(self):
        _, b = self.yard.open(None)
        drain(b)
        self.assertEqual(step(b, 'W')[0]['code'], 'not_ready')
        self.assertEqual(b.expected, 1)
        self.assertFalse(drain(self.a))
        self.assertEqual(ready(b), [{**drain(self.a)[0], 'scene': b.scene}])
        self.assertEqual((self.a.tile, b.tile), ((1, 1), (5, 1)))
        self.assertEqual(self.yard.rev, 2)
        ready(b)
        self.assertEqual(self.yard.rev, 2)

    def test_T03_T04_terrain_and_revision(self):
        a = self.a
        self.assertTrue(step(a, 'E')[0]['ok'])
        self.assertEqual(step(a, 'N')[0]['reason'], 'blocked')
        step(a, 'E')
        self.assertEqual(step(a, 'S')[0]['reason'], 'blocked')
        self.assertEqual(a.tile, (3, 1))
        _, b = self.yard.open(None)
        drain(b)
        self.yard.handle(b, dict(kind='ready', scene=b.scene, v=1))
        self.assertEqual(drain(b)[0]['code'], 'revision_mismatch')
        self.assertNotIn(b.player, self.yard.members)

    def test_T05_T06_retries_and_gaps(self):
        a = self.a
        for seq, direction in enumerate(('E', 'N'), 1):
            result = step(a, direction)[0]
            self.assertEqual(step(a, direction, seq), [result])
            self.assertEqual(step(a, 'W', seq)[0]['code'], 'sequence_conflict')
        self.assertEqual(self.yard.rev, 2)
        error = step(a, 'E', 4)[0]
        self.assertEqual((error['code'], error['expectedSeq']), ('sequence_gap', 3))
        self.assertTrue(step(a, 'E', 3)[0]['ok'])

    def test_T07_contest(self):
        _, b = self.yard.open(None)
        ready(b)
        drain(self.a)
        step(self.a, 'E')
        step(b, 'W')
        drain(self.a)
        step(self.a, 'E')
        result = step(b, 'W')[-1]
        self.assertEqual(result['reason'], 'occupied')
        self.assertEqual((self.a.tile, b.tile), ((3, 1), (4, 1)))

    def test_T08_T09_drop_reply_and_late_close(self):
        a = self.a
        _, b = self.yard.open(None)
        ready(b)
        drain(a)
        self.yard.handle(a, dict(kind='step', v=1, scene=a.scene, dir='E', seq=1))
        self.assertEqual(a.out.qsize(), 2)  # drop result and snapshot without delivery
        self.yard.close(a)
        _, new = self.yard.open(self.token)
        ready(new)
        _, current = self.yard.open(self.token)
        ready(current)
        self.yard.close(new)
        self.yard.close(a)
        step(new, 'W')
        self.assertEqual(current.tile, (2, 1))
        self.assertNotEqual(current.scene, a.scene)
        self.assertIs(self.yard.members[a.player], current)
        self.assertEqual(drain(b)[-1]['players'], {a.player: (2, 1), b.player: (5, 1)})

    def test_T10_two_instances(self):
        other = Yard(self.store, 2)
        _, b = other.open(None)
        self.assertEqual(ready(b)[-1]['players'], {b.player: (1, 1)})
        self.assertEqual(step(self.a, 'E')[-1]['players'], {self.a.player: (2, 1)})
        self.assertFalse(drain(b))
        self.assertEqual(b.tile, (1, 1))

    def test_T11_write_abort(self):
        self.store.db.execute("""CREATE TRIGGER fail BEFORE UPDATE ON checkpoints
                              BEGIN SELECT RAISE(ABORT,'injected'); END""")
        result = step(self.a, 'E')
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]['reason'], 'storage_unavailable')
        self.assertEqual(self.yard.rev, 1)
        self.assertEqual(self.a.tile, (1, 1))
        self.assertEqual(self.store.load(owner_key(self.token)).x, 1)
        self.store.db.execute('DROP TRIGGER fail')
        self.assertTrue(step(self.a, 'E')[0]['ok'])

    def test_T13_invalid_envelopes(self):
        for m in ({}, {'v': 1}, [], {'v': 1, 'kind': 'step', 'scene': self.a.scene}):
            self.yard.handle(self.a, m)
            self.assertEqual(drain(self.a)[0]['code'], 'bad_message')
        for fields in ({'dir':'NE'}, {'player':'b'}, {'v':2}, {'seq':True}, {'v':True}):
            self.assertEqual(step(self.a, 'E', **fields)[0]['code'], 'bad_message')
        self.assertTrue(step(self.a, 'E', 1)[0]['ok'])

    def test_T14_paused_reader(self):
        token, slow = self.yard.open(None)
        ready(slow)
        drain(self.a)
        for i in range(2 * CAPACITY):
            self.assertTrue(step(self.a, 'E' if i%2 == 0 else 'W')[0]['ok'])
        self.assertTrue(slow.closed)
        self.assertEqual(drain(slow), [None])
        self.assertEqual(self.yard.peak, CAPACITY)
        _, back = self.yard.open(token)
        self.assertEqual(ready(back)[-1]['players'][self.a.player], self.a.tile)
