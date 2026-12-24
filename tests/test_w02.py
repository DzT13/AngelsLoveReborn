"""Fixture/server compatibility tests. No AO installation required."""
import json
from pathlib import Path
import unittest
import zlib

from w02.server import BLOCKED, CHECKSUM, REVISION, SPANS, Yard


class FixtureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).resolve().parents[1] / 'fixtures/lantern-yard.json'
        cls.fixture = json.loads(path.read_text(encoding='utf-8'))

    def test_content_revision(self):
        self.assertEqual(self.fixture['revision'], REVISION)
        wire = json.dumps(self.fixture, separators=(',', ':'), ensure_ascii=False).encode()
        self.assertEqual(zlib.adler32(wire), CHECKSUM)

    def test_collision_matches_local_art(self):
        walkable = {(x, y) for y, row in enumerate(self.fixture['tiles'])
                    for x, tile in enumerate(row) if tile in 'GFP='}
        available = {(x, y) for y, (first, last) in SPANS.items()
                     for x in range(first, last + 1)} - BLOCKED
        self.assertEqual(available, walkable)
        with Yard(('127.0.0.1', 0)) as server:
            for x, y in walkable:
                for command, dx, dy in [('left', -1, 0), ('right', 1, 0), ('up', 0, -1), ('down', 0, 1)]:
                    server.position = (x, y)
                    dest = x + dx, y + dy
                    state = server.step(command)
                    self.assertEqual(state['blocked'], dest not in walkable)
                    self.assertEqual(state['tile'], dest if dest in walkable else (x, y))
