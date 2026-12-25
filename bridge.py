"""Translate a small, allowlisted REMAO vocabulary to Preservation session actions."""
import asyncio
from copy import deepcopy
from dataclasses import fields
import logging
import time
from itertools import count
import re
import struct
import sqlite3

from saves import Checkpoint

import app
import assets
from codec import Msg
import dialogos
import login
import personajes
import presencia
from session import Session
import transitable
from setup_local import MAP_META
from movement import SPEED, Walk, trace


JOBS = {
    'Swordsman': [9, 12, 13, 15, 16, 33],
    'Warrior': [10, 12, 13, 15, 16, 33],
    'Bowman': [17, 12, 13, 15, 16, 33],
    'Mage': [1, 2, 3, 4, 15, 16],
}
MAPS = {51: 'Guide Palace', 57: 'Fighting Palace', 41: 'Angel Lyceum'}
# Dialog completion is a native close packet. Only the positive branch is exposed.
LESSONS = {
    'tutor': (20, 'welcome', 'Ask the Interface Tutor about the original controls.'),
    'welcome': (19, 'job', 'Meet Raphael and begin your training.'),
    'training': (19, 'equip', 'Learn how to use your equipment.'),
    'inspection': (19, 'aide', 'Show Raphael your gloves and shoes.'),
    'aide': (21, 'shop', 'Visit the Angel Aide to get your exam document.'),
    'exam': (19, 'fight', 'Return to Raphael with the document.'),
    'graduate': (302, 'done', 'Report your two victories to Raphael.'),
}
PROMPTS = {
    'job': 'Choose your starting profession. Raphael will give you your first weapon.',
    'equip': 'Put on the gloves and shoes Raphael gave you.',
    'shop': 'Purchase one exam document with the gold from Raphael.',
    'fight': 'Defeat two Little Slarms. Click a Slarm or attack the nearest one.',
    'done': 'Training complete. Click the ground to explore Angel Lyceum.',
}



class InvalidAction(ValueError):
    pass


def look(m):
    body = m.get('body')
    values = [m.get(key) for key in ('hair', 'color', 'skin')]
    if body not in ('b', 'g') or any(type(x) != int or not 0 <= x < 8 for x in values):
        raise InvalidAction('Choose a valid appearance.')
    return body, *values


def layers(style, bag):
    return assets.apariencia([bag[i] for i in range(1, 11) if i in bag and i != 4],
                             *style, izq=[bag.get(4)])


class World:
    """One native handler owner. Browser sessions stay out of native shared rooms."""
    def __init__(self, clock=time.monotonic, schedule=None, store=None):
        self.clock = clock
        self.schedule = schedule or self.call_later
        self.reservations = {}
        self.store = store
        self.ids = store.ids() if store else count(1_000_001)
        self.city_id = 1_000_000
        self.city = {}  # Active browser players only, keyed by stable player ID.
        self.server = app.Servidor('127.0.0.1', 0)

    @staticmethod
    def call_later(delay, callback, *args):
        return asyncio.get_running_loop().call_later(delay, callback, *args)

    def occupied(self, player_id):
        tiles = {(g.p.tile_x, g.p.tile_y) for pid, g in self.city.items() if pid != player_id}
        for pid, path in self.reservations.items():
            if pid != player_id:
                tiles.update(path)
        return tiles

    def new_game(self):
        return Game(self)


class Game:
    """One player slot with a private, replaceable character."""
    def __init__(self, world):
        self.world = world
        self.player_id = next(world.ids)
        self.key = self.saved = None
        self.p = self.s = self.room_id = self.scene_id = None
        self.version = 0
        self.walk = None
        self.send = None
        self.active = False

    def checkpoint(self, tile=None):
        if not self.world.store:
            return
        p, s = self.p, self.s
        fields = ('char_id', 'entity_id', 'nombre', 'stage', 'hp', 'hp_max', 'mp', 'mp_max',
                  'tutorial', 'class_id', 'nivel', 'exp', 'habilidades', 'barra', 'apariencia')
        data = dict(character={k: getattr(p, k) for k in fields},
                    style=self.style, job=self.job, phase=self.phase, gold=s.oro, sp=s.sp,
                    bag=list(s.inventario.items()), amounts=list(s.cantidades.items()),
                    kills=s.slarm_kills, monsters=[(i, m.hp) for i, m in s.monstruos.items()
                                                  if p.stage == 57 and m.npc_type == 224])
        point = Checkpoint(self.player_id, self.room_id, *(tile or (p.tile_x, p.tile_y)), data)
        self.world.store.save(self.key, point)
        self.saved = deepcopy(point)

    def restore(self, point):
        # Rebuild a fresh native session from the last completed lesson. Dialogue
        # scripts, timers, callbacks and browser sockets are never deserialized.
        self.saved = point
        self.player_id, self.room_id = point.player, point.room
        data = deepcopy(point.data)
        self.style = tuple(data['style'])
        p = login.Personaje(**data['character'], tile_x=point.x, tile_y=point.y,
                            inventario=dict(data['bag']), cantidades=dict(data['amounts']),
                            oro=data['gold'], sp=data['sp'])
        self.room_stage = p.stage
        self.attach(p)
        self.phase, self.job = data['phase'], data['job']
        self.s.sp, self.s.slarm_kills = data['sp'], data['kills']
        if p.stage == 57:
            self.s.monstruos = app._monstruos_de(57)
            for i, hp in data['monsters']:
                if i in self.s.monstruos:
                    self.s.monstruos[i].hp = hp

    def storage_failure(self):
        return dict(t='notice', text='Save failed. Kept the last saved position. Please retry.')

    def rollback(self):
        self.discard()
        if self.saved:
            self.restore(self.saved)
        return self.sync() + [self.storage_failure()]

    def broadcast(self, event):
        for other in self.world.city.values():
            if other is not self and other.send:
                other.send([event])

    def leave(self):
        self.active = False
        if self.world.city.pop(self.player_id, None) is self:
            self.broadcast(dict(t='desaparece', id=self.p.entity_id))

    def disconnect(self):
        # City routes finish on the same clock through a reconnect. A pending
        # private interaction must never run in a replacement scene.
        if self.walk and self.p.stage != 41:
            self.cancel_walk()
        self.leave()
        self.send = None

    def avatar(self):
        p = self.p
        x, y = self.xy(p.tile_x, p.tile_y)
        return dict(id=p.entity_id, tipo='jugador', nombre=p.nombre, x=x, y=y,
                    dir=7, vel=SPEED, capas=layers(self.style, self.s.inventario))

    def admit(self, m):
        p = self.p
        if self.active or m.get('stage') != p.stage or m.get('revision') != MAP_META[p.stage]['v']:
            return []
        events = []
        if p.stage == 41:
            occupied = self.world.occupied(self.player_id)
            origin = p.tile_x, p.tile_y
            if origin in occupied:
                # A disconnected player's old tile may now belong to someone else.
                candidates = [(3, 0), (-3, 0), (0, 3), (0, -3)]
                candidates.extend((dx, dy) for r in range(1, 13)
                                  for dx in range(-r, r+1) for dy in range(-r, r+1)
                                  if max(abs(dx), abs(dy)) == r)
                for dx, dy in candidates:
                    tile = origin[0] + dx, origin[1] + dy
                    if tile not in occupied and transitable.linea_libre(41, origin, tile):
                        p.tile_x, p.tile_y = tile
                        break
                else:
                    return [dict(t='notice', text='No free arrival tile. Refresh to retry.')]
        try:
            self.checkpoint()
        except sqlite3.Error:
            if p.stage == 41:
                p.tile_x, p.tile_y = origin
            return [dict(t='notice', text='Could not save the new scene. Refresh to retry.', persistent=True)]
        if p.stage == 41:
            own_motion = self.motion()
            events.extend(own_motion)
            for other in self.world.city.values():
                events.append(dict(t='aparece', e=other.avatar()))
                if other.walk:
                    events.extend(other.motion())
            self.broadcast(dict(t='aparece', e=self.avatar()))
            if self.walk:
                for event in own_motion:
                    self.broadcast(event)
            self.world.city[self.player_id] = self
        self.active = True
        self.s.mapa_cargando = False
        return events + [dict(t='active', scene_id=self.scene_id)]

    def discard(self):
        self.cancel_walk()
        self.leave()
        if self.s is not None:
            old = self.s
            old.cerrada = old.desconectado = True
            old.monstruos = {}
            old.enviar = old.enviar_inmediato = lambda *packets: None
            presencia.salir(old, avisar=False)
            self.out.clear()
        self.p = self.s = self.room_id = self.scene_id = None
        self.version += 1

    def create(self, m):
        name = m.get('name', '')
        if not isinstance(name, str) or not re.fullmatch('[A-Za-z][A-Za-z0-9]{2,11}', name):
            raise InvalidAction('Use 3–12 letters or digits, starting with a letter.')
        self.style = look(m)
        data = personajes.personaje_nuevo(name, 0, next(self.world.ids))
        data['entity_id'] = next(self.world.ids)
        data['stage'] = data.pop('stage_id')
        data['inventario'] = {int(k): v for k, v in data['inventario'].items()}
        p = login.Personaje(**{f.name: data[f.name] for f in fields(login.Personaje) if f.name in data})
        self.attach(p)

    def attach(self, p):
        s = Session(('browser', self.player_id))
        s.personaje, s.rol, s.entity_id = p, 'mundo', p.entity_id
        s.inventario, s.cantidades = p.inventario, p.cantidades
        s.sp, s.oro, s.slarm_kills = 0, p.oro, 0
        s.monstruos, s.instancias, s.usuario = {}, {}, None
        # A late native callback must only ever target this character's queue.
        self.out = packets = []
        s.enviar = s.enviar_inmediato = lambda *batch: packets.extend(batch)
        self.s, self.p = s, p
        self.phase, self.job, self.mid, self.options = 'welcome', 'Novice', 0, []
        self.version += 1

    def invoke(self, op, body=b'', value=1):
        self.out.clear()
        self.world.server.manejar(self.s, op, None, {'valor': value}, 'browser', body)

    def text(self, mid):
        text = dialogos._cargar_msg_dict()[mid]
        text = re.sub(r'/c(?:\$[\da-fA-F]|\*|#[\da-fA-F]{6})', '', text)
        return text.replace('%1', self.p.nombre).replace('\\n', '\n').strip()

    def dialogue(self, npc, after):
        if self.mid:
            self.invoke(11, value=10 if self.options else 1)
        else:
            self.invoke(5, struct.pack('<I', npc))
        lines = [b[2:] for b in self.out if b[:2] == b'\x12\0' and len(b) >= 6]
        if not lines:
            raise RuntimeError('No dialogue returned by Preservation')
        self.mid = struct.unpack_from('<I', lines[-1])[0]
        self.options = dialogos.opciones_de(lines[-1]) if self.mid else []
        if not self.mid:
            self.phase = after
            if (after == 'fight' and self.p.stage != 57) or (after == 'done' and self.p.stage != 41):
                raise RuntimeError('Preservation did not change maps')

    def xy(self, x, y):
        # Vertical reflection is its own inverse.
        return x, self.height - 1 - y

    def scene(self):
        s, p = self.s, self.p
        self.leave()
        self.last_move = 0
        s.mapa_cargando = True
        if self.room_id is None or self.room_stage != p.stage:
            self.room_id = self.world.city_id if p.stage == 41 else next(self.world.ids)
            self.room_stage = p.stage
        self.scene_id = next(self.world.ids)
        self.height = assets.info_mapa(p.stage)['alto']
        self.targets = {}
        entities = {}
        parse = Msg.registry[(8, 's2c', 'privado')].parse
        # Stage 41 has no Guide Palace template NPCs. Only request map spawns
        # there, avoiding the unrelated native login and inventory rebuild.
        packets = login.poblar(41, player_level=p.nivel) if p.stage == 41 else login.secuencia(p)
        for b in packets:
            if len(b) != 65 or b[:2] != b'\x08\0':
                continue
            npc = parse(b[2:])
            eid, sprite = npc['entity_id'], npc['sprite_id']
            if not npc['name'] or sprite not in assets.sprites() or eid in s.monstruos:
                continue
            self.targets[eid] = (npc['tile_x'], npc['tile_y'])
            x, y = self.xy(*self.targets[eid])
            entities[eid] = dict(id=eid, tipo='npc', nombre=npc['name'], sprite=sprite,
                                 x=x, y=y, dir=npc['unk_33'] % 8)
        if p.stage == 57:
            for eid, m in s.monstruos.items():
                if m.npc_type == 224 and m.hp > 0:
                    x, y = self.xy(m.tile_x, m.tile_y)
                    entities[eid] = dict(id=eid, tipo='monstruo', nombre=m.nombre, sprite=m.sprite,
                                         x=x, y=y, dir=7, hp=round(100 * m.hp / m.hp_max))
        entities[p.entity_id] = self.avatar()
        return [dict(t='mapa', yo=p.entity_id, id=p.stage, nombre=MAPS[p.stage],
                     revision=MAP_META[p.stage]['v'],
                     character_id=p.char_id, room_id=self.room_id, scene_id=self.scene_id),
                dict(t='entidades', lista=list(entities.values()))]

    def guide(self):
        p, s = self.p, self.s
        speaker = 'Field guide'
        if self.phase in LESSONS:
            npc, _, text = LESSONS[self.phase]
            who = {20: 'Interface Tutor', 21: 'Angel Aide'}.get(npc, 'Angel Raphael')
            if self.mid:
                speaker, text = who, self.text(self.mid)
                choices = {'next': self.text(self.options[0]) if self.options else 'Continue'}
            else:
                choices = {'talk': 'Talk to ' + who}
                if self.phase == 'welcome':
                    choices['tutor'] = 'Optional interface lesson'
        elif self.phase == 'done':
            text, choices = PROMPTS['done'], {}
        else:
            text = PROMPTS[self.phase]
            choices = {
                'job': {k: k for k in JOBS},
                'equip': {'equip': 'Equip gloves and shoes'},
                'shop': {'buy': f'Buy document · {app._precio_compra(1386)} gold'},
                'fight': {'attack': f'Attack nearest · {s.slarm_kills}/2'},
            }[self.phase]
        return dict(t='guide', stage=p.stage, phase=self.phase, version=self.version,
                    name=p.nombre, job=self.job, gold=s.oro, hp=p.hp, maxHp=p.hp_max,
                    speaker=speaker, text=text, choices=choices, kills=s.slarm_kills, mid=self.mid)

    def sync(self):
        if self.p is None:
            return [dict(t='creator')]
        return self.scene() + [self.guide()]

    def motion(self):
        point, remaining = (self.p.tile_x, self.p.tile_y), ()
        if self.walk:
            point, remaining = self.walk.remaining(self.world.clock())
        x, y = self.xy(*point)
        events = [dict(t='pos', id=self.p.entity_id, x=x, y=y, settled=not self.walk)]
        if remaining:
            events.append(self.movement(x, y, remaining))
        return events

    def movement(self, x, y, path):
        return dict(t='mueve', id=self.p.entity_id, x=x, y=y,
                    ruta=[self.xy(*q) for q in path], vel=SPEED)

    def cancel_walk(self):
        if self.walk:
            self.walk.timer.cancel()
            self.walk = None
            self.world.reservations.pop(self.player_id, None)

    def depart(self, route, interaction=None):
        p = self.p
        path = ((p.tile_x, p.tile_y), *route)
        traced = trace(p.stage, path)
        if not traced:
            raise InvalidAction('That path is blocked.')
        length, cells = traced
        # One event loop owns validation and reservation. Never await between them.
        if p.stage == 41:
            if cells & self.world.occupied(self.player_id):
                raise InvalidAction('Another player is on that path.')
            self.world.reservations[self.player_id] = cells
        now = self.world.clock()
        duration = length / SPEED
        self.walk = Walk(path, now, now + duration, interaction)
        self.walk.timer = self.world.schedule(duration, self.arrive, self.walk)
        event = self.movement(*self.xy(*path[0]), route)
        if p.stage == 41:
            self.broadcast(event)
        return [event]

    def arrive(self, walk):
        if walk is not self.walk:
            return
        delay = walk.deadline - self.world.clock()
        if delay > 0:
            walk.timer = self.world.schedule(delay, self.arrive, walk)
            return
        self.cancel_walk()
        try:
            self.checkpoint(walk.path[-1])
        except sqlite3.Error:
            if self.active:
                correction = self.motion()
                if self.p.stage == 41:
                    self.broadcast(correction[0])
                if self.send:
                    self.send(correction + [self.storage_failure()])
            return
        self.p.tile_x, self.p.tile_y = walk.path[-1]
        if not self.active:
            return
        events = self.motion()
        if self.p.stage == 41:
            self.broadcast(events[0])
        if walk.interaction:
            try:
                events.extend(self.perform(*walk.interaction))
            except InvalidAction as err:
                events.append(dict(t='notice', text=str(err)))
            except Exception:
                logging.exception('Preservation action failed after walking')
                events.append(dict(t='notice', text='Action failed. Check the server console.'))
        if self.send:
            self.send(events)

    def move(self, route):
        if self.walk:
            return self.motion()
        if not isinstance(route, list) or not 1 <= len(route) <= 64 or not all(
                isinstance(q, list) and len(q) == 2 and all(type(i) is int for i in q)
                for q in route):
            return self.motion()
        try:
            return self.depart([self.xy(*q) for q in route])
        except InvalidAction as err:
            return self.motion() + [dict(t='notice', text=str(err))]

    def target(self, choice, selected=None):
        if choice == 'attack':
            live = [m for m in self.s.monstruos.values() if m.npc_type == 224 and m.hp > 0
                    and (selected is None or selected == m.entity_id)]
            if not live or self.p.stage != 57:
                raise InvalidAction('Select a living Little Slarm.')
            m = min(live, key=lambda a: (a.tile_x-self.p.tile_x)**2 + (a.tile_y-self.p.tile_y)**2)
            return m.entity_id, (m.tile_x, m.tile_y)
        if choice == 'equip':
            return None, None
        if self.phase in LESSONS:
            npc = LESSONS['tutor' if choice == 'tutor' else self.phase][0]
        else:
            npc = 21 if choice == 'buy' else 19
        if npc not in self.targets or (selected is not None and selected != npc):
            raise InvalidAction('Select the current guide.')
        return npc, self.targets[npc]

    def in_range(self, tile):
        start = self.p.tile_x, self.p.tile_y
        return (max(abs(a-b) for a, b in zip(start, tile)) <= 1
                and transitable.linea_libre(self.p.stage, start, tile))

    def attack(self, selected):
        s, p = self.s, self.p
        m = s.monstruos[selected]
        events = []
        damage = max(1, struct.unpack_from('<I', app._stats_ses(s), 26)[0])
        m.recibir(damage)
        # Let REMAO finish the approach before showing the hit and removing the target.
        events.append(dict(t='strike', src=p.entity_id, tgt=m.entity_id, dano=damage,
                           hp=max(0, round(100 * m.hp / m.hp_max)), dead=m.hp <= 0))
        if m.hp <= 0:
            app._procesar_muerte_monstruo(s, m, p.entity_id, 'browser')
        if s.slarm_kills >= 2:
            self.phase = 'graduate'
        return events

    def handle(self, m):
        kind = m.get('t')
        if self.p is None:
            if kind == 'preview':
                return [dict(t='preview', capas=layers(look(m), {2: 26}))]
            if kind == 'create':
                self.create(m)
                return self.sync()
            return []
        if type(m.get('scene_id')) is not int or m['scene_id'] != self.scene_id:
            return []
        if kind == 'ready':
            return self.admit(m)
        if not self.active:
            return []
        if kind == 'reset':
            if self.world.store:
                try:
                    self.world.store.delete(self.key)
                except sqlite3.Error:
                    return [self.storage_failure()]
            self.saved = None
            self.discard()
            return self.sync()
        if kind == 'mover':
            seq = m.get('seq')
            if type(seq) is not int or seq != self.last_move + 1:
                return []
            if self.walk:
                return []
            events = self.move(m.get('ruta'))
            if self.walk:
                self.last_move = seq
                events[0] = dict(events[0], seq=seq)
            return events
        if self.walk or kind not in ('hablar', 'atacar', 'action'):
            return []
        if (kind in ('hablar', 'atacar') or 'id' in m) and type(m.get('id')) is not int:
            raise InvalidAction('Select a valid target.')
        guide = self.guide()
        choice = m.get('choice')
        if kind == 'hablar':
            if self.phase == 'welcome' and m.get('id') == 20:
                choice = 'tutor'
            elif self.phase not in LESSONS or m.get('id') != LESSONS[self.phase][0]:
                raise InvalidAction('Follow the current lesson in the guide.')
            else:
                choice = 'talk'
        elif kind == 'atacar':
            choice = 'attack'
        elif m.get('version') != self.version:
            return [guide]
        if not isinstance(choice, str) or choice not in guide['choices']:
            raise InvalidAction('Follow the current lesson in the guide.')

        selected, tile = self.target(choice, m.get('id'))
        if tile and not self.in_range(tile):
            path = transitable.camino(self.p.stage, (self.p.tile_x, self.p.tile_y), tile, limite=16000)
            if len(path) < 2:
                raise InvalidAction('Walk closer to the target and try again.')
            return self.depart(path[:-1], (choice, selected, self.version))
        return self.perform(choice, selected, self.version)

    def perform(self, choice, selected, version):
        if version != self.version:
            raise InvalidAction('The lesson changed. Try again.')
        _, tile = self.target(choice, selected)
        if tile and not self.in_range(tile):
            raise InvalidAction('The target is out of range.')
        p, s, stage = self.p, self.s, self.p.stage
        events = []
        if choice == 'tutor':
            self.phase = 'tutor'
        if self.phase in LESSONS:
            npc, after, _ = LESSONS[self.phase]
            self.dialogue(npc, after)
        elif self.phase == 'job':
            self.invoke(58, bytes(JOBS[choice]))
            if not p.habilidades:
                raise RuntimeError('Profession was rejected')
            self.job, self.phase = choice, 'training'
        elif choice == 'equip':
            for item, dest in [(28, 5), (30, 6)]:
                src = next(k for k, v in s.inventario.items() if v == item)
                self.invoke(18, struct.pack('<HH', src, dest))
                if s.inventario.get(dest) != item:
                    raise RuntimeError('Equipment change was rejected')
            self.phase = 'inspection'
        elif choice == 'buy':
            self.invoke(39, struct.pack('<III', 1, 1386, 1))
            if 1386 not in s.inventario.values():
                raise RuntimeError('Document purchase was rejected')
            self.phase = 'exam'
        elif choice == 'attack':
            events += self.attack(selected)
        if choice in JOBS or choice == 'equip':
            events.append(dict(t='apariencia', id=p.entity_id, capas=layers(self.style, s.inventario)))
        if p.stage != stage:
            events = self.scene()
        self.version += 1
        # A map transition commits at ready, after resolving spawn occupancy.
        if p.stage == stage and not self.mid:
            try:
                self.checkpoint()
            except sqlite3.Error:
                return self.rollback()
        return events + [self.guide()]
