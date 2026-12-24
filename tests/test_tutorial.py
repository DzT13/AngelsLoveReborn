"""Integration tests. Run with AO_CLIENT pointing to your extracted AO1 client."""
import os
from pathlib import Path
import unittest

import setup_local


def setUpModule():
    global Game, InvalidAction, JOBS, transitable
    setup_local.prepare(Path(os.environ.get('AO_CLIENT', setup_local.ROOT / 'AO-Client')).resolve())
    from bridge import Game, InvalidAction, JOBS, transitable


class Tutorial(unittest.TestCase):
    def setUp(self):
        self.game = Game()
        self.form = dict(t='create', name='Celeste', body='g', hair=2, color=0, skin=0)

    def action(self, choice):
        return self.game.handle(dict(t='action', version=self.game.version, choice=choice))

    def test_route(self):
        g = self.game
        for job in JOBS:
            with self.subTest(job=job):
                events = g.handle(self.form)
                self.assertEqual(events[0]['id'], 51)
                self.assertTrue({19, 21} <= g.targets.keys())
                stages, phases = [], set()
                for _ in range(55):
                    guide = events[-1]
                    if not stages or stages[-1] != guide['stage']:
                        stages.append(guide['stage'])
                    phase = guide['phase']
                    phases.add(phase)
                    if phase == 'done':
                        break
                    if phase == 'inspection':
                        self.assertEqual([g.s.inventario[i] for i in (5, 6)], [28, 30])
                    if phase == 'shop':
                        self.assertEqual(g.s.oro, 10)
                    if phase == 'exam':
                        self.assertIn(1386, g.s.inventario.values())
                        self.assertEqual(g.s.oro, 2)
                    if phase == 'fight':
                        self.assertNotIn(1386, g.s.inventario.values())
                        self.assertEqual(g.p.tutorial, 3)
                    events = self.action(job if phase == 'job' else next(iter(guide['choices'])))
                self.assertEqual(stages, [51, 57, 41])
                self.assertTrue({'job', 'inspection', 'shop', 'exam', 'fight', 'graduate', 'done'} <= phases)
                self.assertEqual((g.p.tile_x, g.p.tile_y), (152, 74))
                self.assertEqual(g.s.slarm_kills, 2)
                self.assertEqual(g.job, job)
                self.assertEqual(g.handle({'t': 'reset'}), [{'t': 'creator'}])

    def test_input_and_reconnect(self):
        g = self.game
        with self.assertRaises(InvalidAction):
            g.handle({**self.form, 'name': '<bad>'})
        g.handle(self.form)
        with self.assertRaises(InvalidAction):
            self.action('buy')
        old = g.version
        g.handle(dict(t='hablar', id=19))
        self.assertEqual(g.mid, 5001)
        g.handle(dict(t='action', choice='next', version=old))
        self.assertEqual(g.sync()[-1]['mid'], 5001)
        self.assertIn('Celeste', g.guide()['text'])

    def test_optional_tutor(self):
        g = self.game
        g.handle(self.form)
        self.action('tutor')
        self.assertEqual(g.options[0], 5241)
        for _ in range(25):
            if g.phase == 'welcome':
                break
            self.action('next')
        self.assertEqual(g.phase, 'welcome')
        self.assertEqual(self.action('talk')[-1]['mid'], 5001)

    def test_walk(self):
        g = self.game
        g.handle(self.form)
        start = g.p.tile_x, g.p.tile_y
        self.assertEqual(g.xy(*g.xy(*start)), start)
        self.assertEqual(g.move([[999999, 0]])[0]['t'], 'pos')
        self.assertEqual(g.move([['bad', 0]])[0]['t'], 'pos')
        self.assertEqual((g.p.tile_x, g.p.tile_y), start)
        dest = transitable.camino(51, start, g.targets[19])[0]
        self.assertEqual(g.move([list(g.xy(*dest))])[0]['t'], 'mueve')
        self.assertEqual((g.p.tile_x, g.p.tile_y), dest)
