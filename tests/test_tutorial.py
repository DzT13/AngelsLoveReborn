"""Integration tests. Run with AO_CLIENT pointing to your extracted AO1 client."""
import os
from pathlib import Path
import unittest
from unittest.mock import Mock

import setup_local


def setUpModule():
    global World, InvalidAction, JOBS, transitable
    setup_local.prepare(Path(os.environ.get('AO_CLIENT', setup_local.ROOT / 'AO-Client')).resolve())
    from bridge import World, InvalidAction, JOBS, transitable


class Tutorial(unittest.TestCase):
    def setUp(self):
        self.now = 100.0
        self.world = World(clock=lambda: self.now, schedule=Mock(side_effect=lambda *args: Mock()))
        self.game = self.world.new_game()
        self.addCleanup(self.game.discard)
        self.form = dict(t='create', name='Celeste', body='g', hair=2, color=0, skin=0)

    def ready(self, game, scene):
        return game.handle(dict(t='ready', scene_id=scene['scene_id'],
                                stage=scene['id'], revision=scene['revision']))

    def finish(self, game):
        walk = game.walk
        self.now = walk.deadline
        game.arrive(walk)

    def play(self, game, message):
        events = game.handle({**message, 'scene_id': game.scene_id})
        if game.walk and game.walk.interaction:
            saved, updates = game.send, []
            game.send = updates.extend
            self.finish(game)
            game.send = saved
            self.assertNotEqual(updates[-1]['t'], 'notice', updates[-1])
            events = updates[1:]  # arrival position precedes the delayed action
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
        self.assertEqual((g.p.tile_x, g.p.tile_y), start)
        self.finish(g)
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
        with self.assertRaises(InvalidAction):
            a.handle(dict(t='atacar', id=b.p.entity_id, scene_id=a.scene_id))
        self.assertFalse(a.walk)
        self.assertEqual(a.s.slarm_kills, 0)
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
        token, owner, connection = registry.claim('authenticated', SimpleNamespace(closed=False))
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
        move = dict(t='mover', scene_id=a.scene_id, seq=1, ruta=[list(a.xy(157, 74))])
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
        self.assertEqual(a.p.tile_x, 155)
        stale = {**move, 'ruta': [list(a.xy(158, 74))]}
        self.assertEqual(a.handle(stale), [])
        connection.socket.closed = True
        _, _, replacement = registry.claim(token, SimpleNamespace(closed=False))
        self.assertEqual(received[-1], dict(t='desaparece', id=a.p.entity_id))
        new_scene = a.sync()[0]
        self.assertEqual(self.ready(a, scene), [])
        self.ready(a, new_scene)
        self.assertEqual([e['t'] for e in received[-3:]], ['aparece', 'pos', 'mueve'])
        self.finish(a)
        received.clear()
        registry.release(token, connection)
        self.assertIs(owner.current, replacement)
        self.assertIs(self.world.city[a.player_id], a)
        self.assertEqual(a.handle(stale), [])
        self.assertEqual(a.handle(dict(t='reset', scene_id=scene['scene_id'])), [])
        self.assertEqual(a.p.tile_x, 157)
        self.assertFalse(received)
        a.handle({**stale, 'scene_id': a.scene_id})
        self.finish(a)
        self.assertEqual(a.p.tile_x, 158)
        self.play(a, dict(t='reset'))
        self.assertEqual([e['t'] for e in received], ['mueve', 'pos', 'desaparece'])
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

    def city_player(self, name, x):
        game = self.world.new_game()
        self.addCleanup(game.discard)
        game.key = 'fixture-' + name
        game.create({**self.form, 'name': name})
        game.phase, game.p.stage = 'done', 41
        game.p.tile_x, game.p.tile_y = x, 74
        self.ready(game, game.sync()[0])
        return game

    def request_move(self, game, seq, *tiles):
        return game.handle(dict(t='mover', scene_id=game.scene_id, seq=seq,
                                ruta=[list(game.xy(*tile)) for tile in tiles]))

    def test_race_both_orders_and_timing(self):
        a, b = self.city_player('Jade', 149), self.city_player('Indigo', 155)
        for first, second in ((a, b), (b, a)):
            with self.subTest(first=first.p.nombre):
                origin = first.p.tile_x
                target = (152, 74)
                sent = first.last_move + 1
                before = second.last_move
                self.assertEqual(self.request_move(first, sent, target)[0]['t'], 'mueve')
                walk = first.walk
                self.assertAlmostEqual(walk.deadline - self.now, .5)
                self.assertEqual(self.request_move(second, second.last_move + 1, target)[0]['t'], 'pos')
                self.assertIsNone(second.walk)
                self.assertEqual(second.last_move, before)
                self.now = walk.deadline - .001
                first.arrive(walk)
                self.assertEqual(first.p.tile_x, origin)
                self.assertEqual(self.request_move(first, sent + 1, (151, 74)), [])
                self.assertEqual(first.last_move, sent)
                self.finish(first)
                self.assertEqual(first.p.tile_x, 152)
                self.assertFalse(self.world.reservations)
                self.assertEqual(self.request_move(second, second.last_move + 1, target)[0]['t'], 'pos')
                self.assertEqual(self.request_move(first, sent, (origin, 74)), [])
                self.assertEqual(self.request_move(first, sent + 2, (origin, 74)), [])
                self.request_move(first, sent + 1, (origin, 74))
                self.finish(first)
                self.assertEqual(first.p.tile_x, origin)

    def test_disconnected_walk_holds_path_and_rejoins_without_overlap(self):
        a, b = self.city_player('Jade', 149), self.city_player('Indigo', 155)
        target = (152, 74)
        self.request_move(a, 1, target)
        a.disconnect()
        self.assertEqual(self.request_move(b, 1, target)[0]['t'], 'pos')
        self.finish(a)
        self.assertEqual(self.request_move(b, 1, target)[0]['t'], 'mueve')
        self.ready(a, a.sync()[0])
        self.assertNotIn((a.p.tile_x, a.p.tile_y), self.world.reservations[b.player_id])
        self.finish(b)
        self.assertNotEqual((a.p.tile_x, a.p.tile_y), (b.p.tile_x, b.p.tile_y))

    def test_private_disconnect_drops_deferred_action(self):
        g = self.game
        self.play(g, self.form)
        g.handle(dict(t='hablar', scene_id=g.scene_id, id=19))
        old = g.walk
        self.assertIsNotNone(old)
        start = g.p.tile_x, g.p.tile_y
        g.disconnect()
        self.ready(g, g.sync()[0])
        self.now = old.deadline
        g.arrive(old)
        self.assertEqual(g.mid, 0)
        self.assertEqual((g.p.tile_x, g.p.tile_y), start)

    def test_invalid_routes_and_reservations(self):
        a, b = self.city_player('Jade', 149), self.city_player('Indigo', 155)
        for route in ([], [[True, 1]], [[1, 0.5]], [[-1, 0]], [[10**90, 1]],
                      [[149, 61]], [[150, 61], [155, 61]], [[157, 61]], [[150, 61]] * 65):
            result = a.handle(dict(t='mover', scene_id=a.scene_id, seq=1, ruta=route))
            self.assertEqual(result[0]['t'], 'pos', route)
            self.assertEqual((a.p.tile_x, a.p.tile_y, a.last_move), (149, 74, 0))
            self.assertFalse(self.world.reservations)
        self.request_move(a, 1, (152, 74), (153, 74))
        self.assertIn((151, 74), self.world.reservations[a.player_id])
        self.assertEqual(self.request_move(b, 1, (151, 74))[0]['t'], 'pos')
        old = a.walk
        a.discard()
        self.assertFalse(self.world.reservations)
        a.arrive(old)
        self.assertIsNone(a.p)
        self.assertEqual(self.request_move(b, 1, (151, 74))[0]['t'], 'mueve')

    def test_corners_walls_and_diagonal_distance(self):
        from movement import trace
        from unittest.mock import patch
        # Small walk mask with one wall immediately east of the start.
        grid = (3, 3, bytes([0b11111101, 1]))
        with patch.dict(transitable._cargar(), {41: grid}):
            self.assertIsNone(trace(41, ((0, 0), (2, 0))))
            self.assertIsNone(trace(41, ((0, 0), (1, 1))))
            length, footprint = trace(41, ((0, 1), (1, 2), (2, 2)))
            self.assertAlmostEqual(length, 2**.5 + 1)
            self.assertIn((1, 1), footprint)

    def test_approach_defers_and_rechecks_target(self):
        g = self.game
        self.play(g, self.form)
        with self.assertRaises(InvalidAction):
            g.handle(dict(t='hablar', scene_id=g.scene_id, id=99999))
        with self.assertRaises(InvalidAction):
            g.perform('talk', 19, g.version)
        request = dict(t='hablar', scene_id=g.scene_id, id=19)
        self.assertEqual(g.handle(request)[0]['t'], 'mueve')
        self.assertEqual(g.handle(request), [])
        self.assertEqual(g.mid, 0)
        g.targets[19] = (0, 0)
        self.finish(g)
        self.assertEqual(g.mid, 0)
        self.assertEqual(g.phase, 'welcome')


    def test_checkpoint_through_tutorial_and_restart(self):
        from saves import Store
        store = Store(':memory:')
        self.addCleanup(store.close)
        self.world.store = store
        game = self.game
        game.key = 'test-checkpoint'
        self.play(game, self.form)
        recovered = set()
        for _ in range(65):
            if game.phase not in recovered and not game.mid:
                recovered.add(game.phase)
                saved = store.load(game.key)
                before = (game.player_id, game.room_id, game.avatar(), game.job,
                          game.phase, game.s.oro, game.p.char_id)
                game.discard()
                game = self.world.new_game()
                self.addCleanup(game.discard)
                game.key = 'test-checkpoint'
                game.restore(saved)
                self.ready(game, game.sync()[0])
                self.assertEqual(before, (game.player_id, game.room_id, game.avatar(), game.job,
                                          game.phase, game.s.oro, game.p.char_id))
            if game.phase == 'done':
                break
            prompt = game.guide()
            choice = 'Mage' if game.phase == 'job' else next(iter(prompt['choices']))
            self.play(game, dict(t='action', version=game.version, choice=choice))
        self.assertTrue({'exam', 'fight', 'graduate', 'done'} <= recovered)
        self.assertEqual(game.s.oro, 18)
        self.play(game, dict(t='reset'))
        self.assertIsNone(store.load(game.key))

    def test_progression_round_trip_with_native_keys_and_identical_items(self):
        from saves import Store
        store = Store(':memory:')
        self.addCleanup(store.close)
        self.world.store = store
        game = self.game
        game.key = 'native'
        self.play(game, self.form)
        p = game.p
        p.banco_habilidades = {17: [4, 122]}
        p.hechizos_aprendidos = {301, 303}
        p.quests = [(81, 2)]
        p.quest_kills = {(81, 2): 3, '81_2': 3}
        p.permisos = ['51:1']
        p.checkpoint_stage, p.checkpoint_x, p.checkpoint_y = 51, 15, 21
        p.mejoras = {2: {'veces': 1, 'gemas': [21]}}
        p.inventario.update({20: 28, 21: 28})
        p.cantidades[20] = 2
        p.hp, p.mp, game.s.sp = 111, 77, 9
        game.checkpoint()
        ids = dict(game.s.instancias)
        self.assertNotEqual(ids[20], ids[21])
        game.discard()
        game.restore(store.load(game.key))
        for field in ('banco_habilidades', 'hechizos_aprendidos', 'quests', 'quest_kills',
                      'permisos', 'checkpoint_stage', 'checkpoint_x', 'checkpoint_y',
                      'mejoras', 'inventario', 'cantidades', 'hp', 'mp'):
            self.assertEqual(getattr(game.p, field), getattr(p, field), field)
        self.assertEqual(game.s.sp, 9)
        self.assertEqual(game.s.instancias, ids)
        self.assertIs(game.s.instancias, game.p._instancias)

    def test_no_early_save_and_commit_failure(self):
        from saves import Store
        store = Store(':memory:')
        self.addCleanup(store.close)
        self.world.store = store
        a, b = self.city_player('Sol', 149), self.city_player('Luna', 155)
        output = []
        b.send = output.extend
        self.request_move(a, 1, (152, 74))
        self.assertEqual(store.load(a.key).x, 149)
        store.db.execute("""CREATE TRIGGER veto BEFORE UPDATE ON checkpoints
                            BEGIN SELECT RAISE(ABORT,'test failure'); END""")
        self.finish(a)
        self.assertEqual((a.p.tile_x, store.load(a.key).x), (149, 149))
        self.assertEqual(output[-1]['x'], 149)
        self.assertFalse(self.world.reservations)
        self.assertEqual(self.play(a, dict(t='reset'))[0]['t'], 'creator')


class WriterIsolation(unittest.IsolatedAsyncioTestCase):
    async def test_stalled_city_reader_does_not_block_peer_arrival(self):
        import asyncio
        from unittest.mock import patch
        from aiohttp import ClientSession, web
        from aiohttp.test_utils import TestServer, unused_port
        from run import application

        original = World.new_game
        send = web.WebSocketResponse.send_json
        blocked, release = asyncio.Event(), asyncio.Event()
        names = iter(('Jade', 'Indigo'))

        def graduate(world):
            game = original(world)
            game.create(dict(name=next(names), body='g', hair=2, skin=0, color=0))
            game.p.stage, game.phase = 41, 'done'
            game.p.tile_x, game.p.tile_y = 152, 74
            return game

        async def stall(ws, batch):
            if any(event['t'] == 'mueve' and 'seq' not in event for event in batch):
                blocked.set()
                await release.wait()
            await send(ws, batch)

        async def join(client, server, name):
            origin = str(server.make_url('/')).rstrip('/')
            async with client.post(server.make_url('/ws/account/register'), headers={'Origin': origin},
                                   json=dict(username=name, password='local-test-only',
                                             invite=accounts.invite())) as response:
                self.assertEqual(response.status, 200)
                cookie = response.cookies[f'alr_session_{port}'].value
            ws = await client.ws_connect(server.make_url('/ws'), origin=origin,
                                         headers={'Cookie': f'alr_session_{port}={cookie}'})
            scene = (await ws.receive_json())[1]
            await ws.send_json(dict(t='ready', stage=41, revision=scene['revision'], scene_id=scene['scene_id']))
            self.assertEqual((await ws.receive_json())[-1]['t'], 'active')
            return ws, scene['scene_id']

        from accounts import Accounts
        from saves import Store
        from tempfile import TemporaryDirectory
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / 'test.sqlite3'
        store = Store(path)
        self.addCleanup(store.close)
        accounts = Accounts(store)
        port = unused_port()
        with patch.object(World, 'new_game', graduate), patch.object(web.WebSocketResponse, 'send_json', stall):
            async with TestServer(application(port, path), port=port) as server, ClientSession() as client:
                async with asyncio.timeout(10):
                    slow, _ = await join(client, server, 'slow')
                    fast, scene = await join(client, server, 'fast')
                    self.assertEqual((await slow.receive_json())[0]['t'], 'aparece')
                    try:
                        await fast.send_json(dict(t='mover', seq=1, scene_id=scene, ruta=[[158, 61]]))
                        await blocked.wait()
                        self.assertEqual((await fast.receive_json())[0]['t'], 'mueve')
                        landed = (await fast.receive_json())[0]
                        self.assertEqual((landed['t'], landed['x'], landed['settled']), ('pos', 158, True))
                    finally:
                        release.set()
                    await slow.close()
                    await fast.close()
