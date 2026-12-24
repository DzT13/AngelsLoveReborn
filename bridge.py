"""Translate a small, allowlisted REMAO vocabulary to Preservation session actions."""
from dataclasses import fields
from itertools import count
import re
import struct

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
VELOCITY = 6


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
    def __init__(self):
        self.ids = count(1_000_000)
        self.city_id = next(self.ids)
        self.city = {}  # Active browser players only, keyed by stable player ID.
        self.server = app.Servidor('127.0.0.1', 0)

    def new_game(self):
        return Game(self)


class Game:
    """One player slot with a private, replaceable character."""
    def __init__(self, world):
        self.world = world
        self.player_id = next(world.ids)
        self.p = self.s = self.room_id = self.scene_id = None
        self.version = 0
        self.send = None
        self.active = False

    def broadcast(self, event):
        for other in self.world.city.values():
            if other is not self and other.send:
                other.send([event])

    def leave(self):
        self.active = False
        if self.world.city.pop(self.player_id, None) is self:
            self.broadcast(dict(t='desaparece', id=self.p.entity_id))

    def disconnect(self):
        self.leave()
        self.send = None

    def avatar(self):
        p = self.p
        x, y = self.xy(p.tile_x, p.tile_y)
        return dict(id=p.entity_id, tipo='jugador', nombre=p.nombre, x=x, y=y,
                    dir=7, vel=VELOCITY, capas=layers(self.style, self.s.inventario))

    def admit(self, m):
        p = self.p
        if self.active or m.get('stage') != p.stage or m.get('revision') != MAP_META[p.stage]['v']:
            return []
        events = []
        if p.stage == 41:
            # Native graduation uses one tile. Separate simultaneous arrivals so
            # both sprites are visible. Reconnect preserves the accepted position.
            if self.arriving:
                occupied = {(g.p.tile_x, g.p.tile_y) for g in self.world.city.values()}
                for dx in (0, 3, -3, 6, -6, 1, -1, 4, -4, 7, -7):
                    tile = p.tile_x + dx, p.tile_y
                    if tile not in occupied and transitable.se_pisa(41, *tile):
                        p.tile_x, p.tile_y = tile
                        break
                self.arriving = False
            x, y = self.xy(p.tile_x, p.tile_y)
            events.append(dict(t='pos', id=p.entity_id, x=x, y=y))
            events.extend(dict(t='aparece', e=other.avatar()) for other in self.world.city.values())
            self.broadcast(dict(t='aparece', e=self.avatar()))
            self.world.city[self.player_id] = self
        self.active = True
        self.s.mapa_cargando = False
        return events + [dict(t='active', scene_id=self.scene_id)]

    def discard(self):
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
            self.arriving = p.stage == 41
            self.room_id = self.world.city_id if self.arriving else next(self.world.ids)
            self.room_stage = p.stage
        self.scene_id = next(self.world.ids)
        self.height = assets.info_mapa(p.stage)['alto']
        self.targets = {}
        entities = {}
        parse = Msg.registry[(8, 's2c', 'privado')].parse
        for b in login.secuencia(p):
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
        else:
            text = PROMPTS[self.phase]
            choices = {
                'job': {k: k for k in JOBS},
                'equip': {'equip': 'Equip gloves and shoes'},
                'shop': {'buy': f'Buy document · {app._precio_compra(1386)} gold'},
                'fight': {'attack': f'Attack nearest · {s.slarm_kills}/2'},
                'done': {},
            }[self.phase]
        return dict(t='guide', stage=p.stage, phase=self.phase, version=self.version,
                    name=p.nombre, job=self.job, gold=s.oro, hp=p.hp, maxHp=p.hp_max,
                    speaker=speaker, text=text, choices=choices, kills=s.slarm_kills, mid=self.mid)

    def sync(self):
        if self.p is None:
            return [dict(t='creator')]
        return self.scene() + [self.guide()]

    def walk(self, route):
        p = self.p
        x, y = self.xy(p.tile_x, p.tile_y)
        p.tile_x, p.tile_y = self.xy(*route[-1])
        return dict(t='mueve', id=p.entity_id, x=x, y=y, ruta=route, vel=VELOCITY)

    def move(self, route):
        p = self.p
        last = (p.tile_x, p.tile_y)
        if isinstance(route, list) and 1 <= len(route) <= 64:
            for q in route:
                if not (isinstance(q, list) and len(q) == 2 and all(type(i) == int for i in q)):
                    break
                dest = self.xy(*q)
                if not transitable.se_pisa(p.stage, *dest) or not transitable.linea_libre(p.stage, last, dest):
                    break
                last = dest
            else:
                return [self.walk(route)]
        x, y = self.xy(p.tile_x, p.tile_y)
        return [dict(t='pos', id=p.entity_id, x=x, y=y)]

    def approach(self, target):
        p = self.p
        start = p.tile_x, p.tile_y
        if max(abs(a-b) for a, b in zip(start, target)) <= 1:
            return []
        path = transitable.camino(p.stage, start, target, limite=16000)
        if not path:
            raise InvalidAction('Walk closer to the target and try again.')
        return [self.walk([self.xy(*q) for q in path[:-1]])]

    def attack(self, selected):
        s, p = self.s, self.p
        live = [m for m in s.monstruos.values() if m.npc_type == 224 and m.hp > 0
                and (selected is None or selected == m.entity_id)]
        if not live:
            raise InvalidAction('Select a living Little Slarm.')
        m = min(live, key=lambda a: (a.tile_x-p.tile_x)**2 + (a.tile_y-p.tile_y)**2)
        events = self.approach((m.tile_x, m.tile_y))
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
            self.discard()
            return self.sync()
        if kind == 'mover':
            seq = m.get('seq')
            if type(seq) is not int or seq <= self.last_move:
                return []
            self.last_move = seq
            events = self.move(m.get('ruta'))
            if self.p.stage == 41 and events[0]['t'] == 'mueve':
                self.broadcast(events[0])
            return events
        if kind not in ('hablar', 'atacar', 'action'):
            return []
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

        p, s, stage = self.p, self.s, self.p.stage
        events = []
        if choice == 'tutor':
            self.phase = 'tutor'
        if self.phase in LESSONS:
            npc, after, _ = LESSONS[self.phase]
            if not self.mid:
                events += self.approach(self.targets[npc])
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
            events += self.attack(m.get('id'))
        if choice in JOBS or choice == 'equip':
            events.append(dict(t='apariencia', id=p.entity_id, capas=layers(self.style, s.inventario)))
        if p.stage != stage:
            events = self.scene()
        self.version += 1
        return events + [self.guide()]
