"""Drive four authenticated players through four real process losses on loopback."""
import argparse
import asyncio
from contextlib import AsyncExitStack, closing
import json
from pathlib import Path
import secrets
import sqlite3
from tempfile import TemporaryDirectory

from aiohttp import ClientSession, CookieJar

from account_helper import invitation
from m04_process import Server


JOBS = ('Swordsman', 'Warrior', 'Bowman', 'Mage')


class Player:
    def __init__(self, client, server, job):
        self.client, self.server, self.job = client, server, job
        i = JOBS.index(job)
        self.look = ['bg'[i % 2], i, i + 1, i + 2]
        self.credentials = dict(username='test_' + job, password=secrets.token_urlsafe(20))
        self.origin = server.url.rstrip('/')

    async def authenticate(self, invite=None):
        action = 'register' if invite else 'login'
        body = dict(self.credentials)
        if invite:
            body['invite'] = invite
        async with self.client.post(self.server.url + 'ws/account/' + action,
                                    headers={'Origin': self.origin}, json=body) as response:
            assert response.status == 200, response.status

    async def receive(self, kind):
        while True:
            batch = await self.ws.receive_json(timeout=90)
            for event in batch:
                assert event['t'] not in ('busy', 'notice'), event
                if event['t'] == 'session':
                    self.player = event['player_id']
                    self.connection = event['connection_id']
                if event['t'] == 'mapa':
                    self.scene = event
                    await self.ws.send_json(dict(t='ready', scene_id=event['scene_id'],
                                                 stage=event['id'], revision=event['revision']))
                if event['t'] == 'entidades':
                    self.avatar = next(e for e in event['lista'] if e['id'] == self.scene['yo'])
                if event['t'] == 'guide':
                    self.guide = event
            if any(event['t'] == kind for event in batch):
                return

    async def connect(self, create=False):
        self.ws = await self.client.ws_connect(self.server.url + 'ws', origin=self.origin)
        if create:
            await self.receive('creator')
            body, hair, color, skin = self.look
            await self.ws.send_json(dict(t='create', name=self.job, body=body,
                                         hair=hair, color=color, skin=skin))
        await self.receive('active')
        assert self.guide['name'] == self.job

    async def advance(self, phase, kills):
        for _ in range(65):
            guide = self.guide
            if guide['phase'] == phase and guide['kills'] == kills and not guide['mid']:
                return
            choice = self.job if guide['phase'] == 'job' else next(iter(guide['choices']))
            await self.ws.send_json(dict(t='action', choice=choice, version=guide['version'],
                                         scene_id=self.scene['scene_id']))
            await self.receive('guide')
            if self.guide['stage'] != guide['stage']:
                await self.receive('active')
        raise AssertionError((self.job, phase, self.guide['phase']))

    def saved(self, db):
        with closing(sqlite3.connect(db)) as conn:
            row = conn.execute("""SELECT c.player,c.room,c.x,c.y,c.data FROM checkpoints c
                                   JOIN accounts a ON c.owner=a.owner WHERE a.username=?""",
                               (self.credentials['username'].lower(),)).fetchone()
        player, room, x, y, raw = row
        data = json.loads(raw)
        char = data['character']
        assert (player, room, char['char_id'], char['entity_id'], char['stage']) == (
            self.player, self.scene['room_id'], self.scene['character_id'], self.scene['yo'], self.scene['id'])
        assert data['job'] == self.job == self.guide['job'] and data['style'] == self.look
        assert char['nombre'] == self.job and char['hp'] == self.guide['hp']
        assert len(char['habilidades']) == 6 and char['barra']
        assert char['habilidades'][0][0] == (9, 10, 17, 1)[JOBS.index(self.job)]
        assert data['gold'] == self.guide['gold'] and data['kills'] == self.guide['kills']
        bag, ids = dict(data['bag']), dict(data['instances'])
        assert bag.keys() == ids.keys() and len(set(ids.values())) == len(bag)
        if data['phase'] == 'equip':
            self.gear = {item: ids[slot] for slot, item in bag.items() if item in (28, 30)}
            assert len(self.gear) == 2
        else:
            assert (bag[5], bag[6]) == (28, 30)
            assert (ids[5], ids[6]) == (self.gear[28], self.gear[30])
        assert list(bag.values()).count(1386) == int(data['phase'] == 'exam')
        return player, room, x, y, data


async def verify(server, db):
    async with AsyncExitStack() as stack:
        players = []
        for job in JOBS:
            client = await stack.enter_async_context(ClientSession(cookie_jar=CookieJar(unsafe=True)))
            p = Player(client, server, job)
            await p.authenticate(invitation(db))
            await p.connect(create=True)
            players.append(p)

        assert len({p.player for p in players}) == len(JOBS)
        for phase, kills, gold in [('equip', 0, 0), ('exam', 0, 2), ('fight', 1, 10), ('done', 2, 18)]:
            await asyncio.gather(*(p.advance(phase, kills) for p in players))
            before = [p.saved(db) for p in players]
            assert all(row[4]['gold'] == gold and row[4]['phase'] == phase for row in before)
            old = [(p.connection, p.scene['scene_id']) for p in players]
            server.stop()
            for p in players:
                await p.ws.close()
            server.start()
            # Three saved cookies and a fresh password login exercise both return paths.
            players[0].client.cookie_jar.clear()
            await players[0].authenticate()
            await asyncio.gather(*(p.connect() for p in players))
            for p, state, (connection, scene) in zip(players, before, old):
                assert connection != p.connection and scene != p.scene['scene_id']
                assert p.saved(db) == state, (phase, p.job, 'checkpoint changed on re-admission')
                assert p.guide['phase'] == phase and p.guide['kills'] == kills
                assert p.avatar['nombre'] == p.job and p.avatar['capas']
            print(f'{phase} recovered for all four. Kills {kills}, gold {gold} each.', flush=True)

        assert len({row[1] for row in before}) == 1 and len({row[2:4] for row in before}) == 4
        for p, row in zip(players, before):
            char = row[4]['character']
            assert char['stage'] == 41 and (char['nivel'], char['exp']) == (12, 16000)
            print(p.job, 'level', char['nivel'], 'HP', char['hp'], 'tile', row[2:4])
            await p.ws.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--client', required=True, type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as folder:
        db = Path(folder) / 'test.sqlite3'
        server = Server('run.py', db, '--client', str(args.client.resolve()))
        try:
            server.start()
            asyncio.run(verify(server, db))
        finally:
            server.stop()
    print('P02 four-profession restart verification passed.')
