"""Original 7x5 ALO-RE contract fixture. Independent of both game submodules."""
import argparse
import asyncio
from contextlib import suppress
import json
from pathlib import Path
import secrets
import sqlite3
import sys

from aiohttp import web

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from saves import Checkpoint, Store, owner_key

ROWS = ('#######', '#.....#', '#..#..#', '#.....#', '#######')
FLOOR = [(x, y) for y, row in enumerate(ROWS) for x, c in enumerate(row) if c == '.']
SPAWNS = [(1, 1), (5, 1)] + [t for t in FLOOR if t not in [(1, 1), (5, 1)]]
DIRECTIONS = {'E': (1, 0), 'W': (-1, 0), 'N': (0, -1), 'S': (0, 1)}
REVISION = 'yard-v1'
CAPACITY = 8


class Viewer:
    def __init__(self, room, key, saved):
        self.room, self.key = room, key
        self.player = str(saved.player if saved else next(room.ids))
        self.scene = secrets.token_urlsafe(12)
        self.tile = (saved.x, saved.y) if saved else None
        self.out = asyncio.Queue(CAPACITY)
        self.closed = False
        self.last = None
        self.expected = 1

    def emit(self, kind, **fields):
        if self.closed:
            return
        if self.out.full():
            # Drop the backlog and force a fresh snapshot on reconnect.
            self.closed = True
            while not self.out.empty():
                self.out.get_nowait()
            self.out.put_nowait(None)
            return
        self.out.put_nowait(dict(v=1, kind=kind, scene=self.scene, **fields))
        self.room.peak = max(self.room.peak, self.out.qsize())

    def error(self, code):
        self.emit('error', code=code, expectedSeq=self.expected)

    def persist(self, tile):
        self.room.store.save(self.key, Checkpoint(int(self.player), self.room.id, *tile, {}))
        self.tile = tile


class Yard:
    def __init__(self, store, room_id=1):
        self.store, self.id, self.ids = store, room_id, store.ids()
        self.owners, self.members = {}, {}
        self.rev = self.peak = 0

    def open(self, token):
        saved = self.store.load(owner_key(token)) if token else None
        if not saved or saved.room != self.id:
            token, saved = secrets.token_urlsafe(32), None
        viewer = Viewer(self, owner_key(token), saved)
        previous = self.owners.get(viewer.player)
        if previous:
            self.close(previous)
            previous.emit('superseded')
            previous.closed = True
        self.owners[viewer.player] = viewer
        viewer.emit('welcome', room=str(self.id), player=viewer.player, map='yard',
                    contentRev=REVISION, rows=ROWS)
        return token, viewer

    def close(self, v):
        if self.owners.get(v.player) is not v:
            return
        del self.owners[v.player]
        if self.members.pop(v.player, None):
            self.publish()

    def snapshot(self, v):
        v.emit('snapshot', rev=self.rev, room=str(self.id),
               players={p: other.tile for p, other in self.members.items()})

    def publish(self):
        self.rev += 1
        for other in self.members.values():
            self.snapshot(other)

    def handle(self, v, m):
        if self.owners.get(v.player) is not v or v.closed:
            return
        if not isinstance(m, dict) or type(m.get('v')) is not int or m.get('v') != 1:
            return v.error('bad_message')
        if not isinstance(m.get('scene'), str):
            return v.error('bad_message')
        if m['scene'] != v.scene:
            return v.error('stale_scene')
        occupied = {other.tile for other in self.members.values()}
        if m.get('kind') == 'ready':
            if set(m) != {'kind','scene','v','contentRev'} or m.get('contentRev') != REVISION:
                return v.error('revision_mismatch')
            if v.player in self.members:
                return self.snapshot(v)
            tile = v.tile
            if tile not in FLOOR or tile in occupied:
                tile = next((p for p in SPAWNS if p not in occupied), None)
            if not tile:
                return v.error('room_full')
            try:
                v.persist(tile)
            except sqlite3.Error:
                return v.error('storage_unavailable')
            self.members[v.player] = v
            return self.publish()

        seq, direction = m.get('seq'), m.get('dir')
        if (set(m) != {'kind','scene','v','seq','dir'} or m['kind'] != 'step'
                or type(seq) is not int or not 1 <= seq < 2**53
                or not isinstance(direction, str) or direction not in DIRECTIONS):
            return v.error('bad_message')
        if v.player not in self.members:
            return v.error('not_ready')
        if seq == v.expected - 1 and v.last:
            if direction != v.last[0]:
                return v.error('sequence_conflict')
            return v.emit('result', **v.last[1])
        if seq != v.expected:
            return v.error('sequence_gap' if seq > v.expected else 'old_sequence')
        dx, dy = DIRECTIONS[direction]
        goal = v.tile[0]+dx, v.tile[1]+dy
        reason = 'blocked' if goal not in FLOOR else 'occupied' if goal in occupied else None
        if not reason:
            try:
                v.persist(goal)
            except sqlite3.Error:
                reason = 'storage_unavailable'
        result = dict(seq=seq, ok=not reason, rev=self.rev + int(not reason))
        if reason:
            result['reason'] = reason
        v.expected += 1
        v.last = direction, result
        v.emit('result', **result)
        if not reason:
            self.publish()


def application(store, port):
    yard = Yard(store)
    host = f'127.0.0.1:{port}'
    cookie = f'yard_{port}'

    async def socket(request):
        if request.host != host or request.headers.get('Origin') != 'http://' + host:
            raise web.HTTPForbidden()
        ws = web.WebSocketResponse(max_msg_size=1024)
        token, v = yard.open(request.cookies.get(cookie))
        ws.set_cookie(cookie, token, httponly=True, samesite='Strict', path='/ws')

        async def write():
            while True:
                event = await v.out.get()
                if event is None or event['kind'] == 'superseded':
                    await ws.close()
                    return
                await ws.send_json(event)

        writer = None
        try:
            await ws.prepare(request)
            writer = asyncio.create_task(write())
            async for msg in ws:
                if msg.type == web.WSMsgType.TEXT:
                    try:
                        yard.handle(v, msg.json())
                    except json.JSONDecodeError:
                        v.error('bad_message')
        finally:
            yard.close(v)
            if writer:
                writer.cancel()
                with suppress(asyncio.CancelledError, ConnectionError):
                    await writer
        return ws

    async def page(request):
        return web.FileResponse(Path(__file__).with_name('yard.html'))

    async def metrics(request):
        return web.json_response(dict(peak=yard.peak))

    app = web.Application()
    app.add_routes([web.get('/', page), web.get('/ws', socket), web.get('/metrics', metrics)])
    return app


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', required=True)
    parser.add_argument('--port', type=int, default=8096)
    args = parser.parse_args()
    store = Store(args.database)
    try:
        web.run_app(application(store, args.port), host='127.0.0.1', port=args.port, access_log=None)
    finally:
        store.close()
