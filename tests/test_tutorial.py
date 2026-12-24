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

    def ready(self, game, scene):
        return game.handle(dict(t='ready', scene_id=scene['scene_id'],
                                stage=scene['id'], revision=scene['revision']))

    def play(self, game, message):
        events = game.handle({**message, 'scene_id': game.scene_id})
        if events and events[0]['t'] == 'mapa':
            self.assertEqual(self.ready(game, events[0])[-1]['t'], 'active')
        return events

    def action(self, choice):
        return self.play(self.game, dict(t='action', version=self.game.version, choice=choice))

    def test_route(self):
        g = self.game
        for job in JOBS:
            with self.subTest(job=job):
                events = self.play(g, self.form)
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
                self.assertEqual(self.play(g, {'t': 'reset'}), [{'t': 'creator'}])

    def test_input_and_reconnect(self):
        g = self.game
        with self.assertRaises(InvalidAction):
            self.play(g, {**self.form, 'name': '<bad>'})
        self.play(g, self.form)
        with self.assertRaises(InvalidAction):
            self.action('buy')
        old = g.version
        self.play(g, dict(t='hablar', id=19))
        self.assertEqual(g.mid, 5001)
        self.play(g, dict(t='action', choice='next', version=old))
        self.assertEqual(g.sync()[-1]['mid'], 5001)
        self.assertIn('Celeste', g.guide()['text'])

    def test_optional_tutor(self):
        g = self.game
        self.play(g, self.form)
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
        self.play(g, self.form)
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
            self.play(game, {**self.form, 'name': name})
            for _ in range(40):
                prompt = game.guide()
                if prompt['phase'] == 'fight':
                    break
                choice = job if prompt['phase'] == 'job' else next(iter(prompt['choices']))
                self.play(game, dict(t='action', choice=choice, version=prompt['version']))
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
        self.play(a, dict(t='atacar', id=901))
        self.assertEqual(a.s.slarm_kills, 1)
        self.assertEqual(b.s.slarm_kills, 0)
        self.play(a, dict(t='reset', player_id=b.player_id))
        self.play(a, {**self.form, 'name': 'Nova'})
        old_session.enviar(b'late')
        stale_send(b'late')
        self.assertFalse(a.out)
        self.assertEqual(before, (b.guide(), b.s.inventario, b.s.monstruos[901].hp))
        self.assertEqual(old_rooms, set(app._SALAS_DEL_MUNDO))
        self.assertEqual(old_presence, set(presencia._ENTIDADES_ASIGNADAS))

    def test_city_admission_and_replacement_connection(self):
        from types import SimpleNamespace
        from player_sessions import PlayerRegistry

        registry = PlayerRegistry(self.world.new_game)
        token, owner, connection = registry.claim(None, SimpleNamespace(closed=False))
        a, b = owner.game, self.game
        self.addCleanup(a.discard)
        received = []
        b.send = received.extend
        for game, name in [(b, 'Jade'), (a, 'Indigo')]:
            game.create({**self.form, 'name': name})
            game.phase, game.p.stage = 'done', 41
            game.p.tile_x, game.p.tile_y = 152, 74
            scene = game.sync()[0]
            self.assertTrue(game.s.mapa_cargando)
            if game is b:
                self.ready(b, scene)

        self.assertEqual(a.room_id, b.room_id)
        self.assertNotEqual(a.p.entity_id, b.p.entity_id)
        for changed in (dict(revision='wrong'), dict(id=57), dict(scene_id=b.scene_id)):
            self.assertEqual(self.ready(a, {**scene, **changed}), [])
        move = dict(t='mover', scene_id=a.scene_id, seq=1, ruta=[list(a.xy(150, 74))])
        self.assertEqual(a.handle(move), [])
        self.assertEqual(a.p.tile_x, 152)
        self.assertFalse(received)
        self.assertNotIn(a.player_id, self.world.city)

        joined = self.ready(a, scene)
        self.assertEqual(joined[-1]['t'], 'active')
        self.assertEqual(joined[-2]['e']['id'], b.p.entity_id)
        self.assertEqual(self.ready(a, scene), [])
        self.assertEqual([e['t'] for e in received], ['aparece'])
        self.assertNotEqual(a.p.tile_x, b.p.tile_x)
        a.handle(move)
        self.assertEqual(received[-1]['t'], 'mueve')
        self.assertEqual(a.p.tile_x, 150)
        stale = {**move, 'ruta': [list(a.xy(149, 74))]}
        self.assertEqual(a.handle(stale), [])
        connection.socket.closed = True
        _, _, replacement = registry.claim(token, SimpleNamespace(closed=False))
        self.assertEqual(received[-1], dict(t='desaparece', id=a.p.entity_id))
        new_scene = a.sync()[0]
        self.assertEqual(self.ready(a, scene), [])
        self.ready(a, new_scene)
        self.assertEqual(received[-1]['t'], 'aparece')
        received.clear()
        registry.release(token, connection)
        self.assertIs(owner.current, replacement)
        self.assertIs(self.world.city[a.player_id], a)
        self.assertEqual(a.handle(stale), [])
        self.assertEqual(a.handle(dict(t='reset', scene_id=scene['scene_id'])), [])
        self.assertEqual(a.p.tile_x, 150)
        self.assertFalse(received)
        a.handle({**stale, 'scene_id': a.scene_id})
        self.assertEqual(a.p.tile_x, 149)
        self.play(a, dict(t='reset'))
        self.assertEqual([e['t'] for e in received], ['mueve', 'desaparece'])
        self.assertEqual(list(self.world.city.values()), [b])

    def test_preservation_map_ready_order(self):
        # Exercise the pinned handler with a constructed Servidor and native
        # Session output. No browser overrides, live sockets or __new__ stub.
        import clases
        import framing
        import login
        import presencia
        from session import Session

        s = Session(('test', 0))
        self.addCleanup(presencia.salir, s, avisar=False)
        s.usuario = 'mapready'
        s.personaje = login.Personaje(stage=41)
        s.entity_id = s.personaje.entity_id
        s.inventario = s.personaje.inventario = {}
        s.cantidades, s.instancias, s.monstruos = {}, {}, {}
        s.sp = 2000

        def drain():
            raw, messages, offset = s.drenar(), [], 0
            while offset < len(raw):
                header = framing.decode_header(raw, offset)
                start = offset + 6
                batch, _ = framing.submessages(raw[start:start + header['length']])
                messages.extend(batch)
                offset += header['wire']
            return messages

        s.enviar(clases.cambiar_mapa(41))
        self.assertEqual([op for op, _ in drain()], [12])
        s.enviar(b'\x1b\x00inventory', b'\x11\x00old animation')
        self.assertTrue(s.mapa_cargando)
        self.assertFalse(drain())
        self.world.server.manejar(s, 9, None, {}, 'test')
        ready = drain()
        # Native services may send other packets before the character and
        # after the inventory. The old animation must never cross scenes.
        inventory = ready.index((27, b'inventory'))
        self.assertIn(2, [op for op, _ in ready[:inventory]])
        self.assertNotIn((17, b'old animation'), ready)
        self.assertFalse(s.mapa_cargando)
        self.assertFalse(s._mapa_ui_diferida)
