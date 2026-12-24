"""Integration tests. Run with AO_CLIENT pointing to your extracted AO1 client."""
import os
from pathlib import Path
import unittest

import setup_local


def setUpModule():
    global World, InvalidAction, JOBS, transitable
    setup_local.prepare(Path(os.environ.get('AO_CLIENT', setup_local.ROOT / 'AO-Client')).resolve())
    from bridge import World, InvalidAction, JOBS, transitable


class Tutorial(unittest.TestCase):
    def setUp(self):
        self.world = World()
        self.game = self.world.new_game()
        self.addCleanup(self.game.discard)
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

    def test_two_players_in_fighting_palace(self):
        import app
        import presencia

        a, b = self.game, self.world.new_game()
        self.addCleanup(b.discard)
        self.assertIs(a.world.server, b.world.server)
        old_rooms = set(app._SALAS_DEL_MUNDO)
        old_presence = set(presencia._ENTIDADES_ASIGNADAS)
        for game, name, job in [(a, 'Raine', 'Swordsman'), (b, 'Sol', 'Mage')]:
            game.handle({**self.form, 'name': name})
            for _ in range(40):
                prompt = game.guide()
                if prompt['phase'] == 'fight':
                    break
                choice = job if prompt['phase'] == 'job' else next(iter(prompt['choices']))
                game.handle(dict(t='action', choice=choice, version=prompt['version']))
            self.assertEqual(game.p.stage, 57)
            self.assertEqual(game.guide()['gold'], 2)
            self.assertIsNone(app._sala_de(game.s))
            self.assertIsNone(getattr(game.s, '_mapa_presencia', None))

        self.assertFalse(a.world.server.mundos)
        self.assertNotEqual(a.room_id, b.room_id)
        self.assertNotEqual(a.p.entity_id, b.p.entity_id)
        self.assertIsNot(a.s.inventario, b.s.inventario)
        self.assertIsNot(a.s.monstruos[901], b.s.monstruos[901])
        before = b.guide(), dict(b.s.inventario), b.s.monstruos[901].hp
        stale_send, old_session = a.s.enviar_inmediato, a.s
        a.handle(dict(t='atacar', id=901))
        self.assertEqual(a.s.slarm_kills, 1)
        self.assertEqual(b.s.slarm_kills, 0)
        a.handle(dict(t='reset', player_id=b.player_id))
        a.handle({**self.form, 'name': 'Nova'})
        old_session.enviar(b'late')
        stale_send(b'late')
        self.assertFalse(a.out)
        self.assertEqual(before, (b.guide(), b.s.inventario, b.s.monstruos[901].hp))
        self.assertEqual(old_rooms, set(app._SALAS_DEL_MUNDO))
        self.assertEqual(old_presence, set(presencia._ENTIDADES_ASIGNADAS))
