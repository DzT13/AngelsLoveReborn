"""Local-only HTTP assets and shared Angel Lyceum."""
import argparse
from contextlib import suppress
import asyncio
import json
import logging
from pathlib import Path
import re
import sqlite3
import time

from aiohttp import WSMsgType, web

from accounts import Accounts, Denied, SESSION_SECONDS
from player_sessions import PlayerRegistry
from saves import Store
from setup_local import prepare, ROOT, WEB, STAGES, MAP_META


def tints(value):
    if value is None:
        return None
    if value == '-':
        return []
    if len(value) > 512:
        raise web.HTTPBadRequest()
    result = []
    for entry in value.split(';'):
        if not entry:
            continue
        parts = entry.split(',')
        try:
            triple = tuple(int(x, 0) for x in parts[:3])
        except ValueError:
            raise web.HTTPBadRequest()
        if len(triple) != 3 or any(abs(x) > 0xffffffff for x in triple):
            raise web.HTTPBadRequest()
        result.append(triple + (('mascara',) if parts[3:] == ['m'] else ()))
    return result


def resource(path, tint):
    import assets
    if path == 'mundo.json':
        return {'propio': True, 'nombre': 'AO1', 'titulo': 'Angels Love Reborn'}
    if path == 'emotes.json':
        return []
    if path == 'doll.json':
        return assets.chardef()
    if m := re.fullmatch(r'mapa/(\d{1,3})(.*)', path):
        stage, suffix = int(m[1]), m[2]
        if stage not in STAGES:
            raise web.HTTPNotFound()
        if suffix == '.json':
            info = {k: v for k, v in assets.info_mapa(stage).items() if k != 'musica'}
            return {**info, **MAP_META[stage]}
        if suffix == '/fondo.png':
            return assets.fondo_mapa(stage)[0]
        methods = {'/suelo.bin': assets.suelo_mapa, '/paso.bin': assets.banderas_mapa,
                   '/objetos.json': assets.objetos_mapa}
        return methods[suffix](stage)

    idx = int(path.endswith('.json'))
    if path in ('pincel/mascaras.png', 'pincel/mascaras.json'):
        return assets.mascaras_png()[idx]
    if m := re.fullmatch(r'pincel/(\d{1,3})\.png', path):
        return assets.pincel_png(int(m[1]))[0]
    if m := re.fullmatch(r'objeto/(\d{1,9})\.(png|json)', path):
        return assets.objeto_png(int(m[1]))[idx]
    if m := re.fullmatch(r'sprite/(\d{1,9})/([a-z0-9_]{1,32})\.(png|json)', path):
        return assets.hoja_sprite(int(m[1]), m[2], tints(tint))[idx]
    if m := re.fullmatch(r'sprite_acciones/(\d{1,9})\.json', path):
        return list(assets.sprites().get(int(m[1]), {}))
    if m := re.fullmatch(r'(cursor|font)/([a-z0-9_]+)\.(png|json)', path):
        shp = f"shape/{m[1]}/{m[2]}.shp"
        if m[1] == "cursor" and not assets.existe(shp):
            shp = "shape/cursor/c01_1.shp"
        # REMAO uses color-series digits. AO1 stores the ASCII number in the name.
        if m[1] == 'font' and re.fullmatch(r'a[0-9][0-9]', m[2]):
            shp = f'shape/font/a{ord(m[2][-1]):03}.shp'
        return assets.imagen_shp(shp)[idx]
    raise web.HTTPNotFound()


async def api(request):
    path = request.match_info['path']
    try:
        data = await asyncio.to_thread(resource, path, request.query.get('t'))
    except (KeyError, FileNotFoundError, IndexError):
        raise web.HTTPNotFound()
    if path.endswith('.json'):
        response = web.json_response(data)
    else:
        mime = 'image/png' if path.endswith('.png') else 'application/octet-stream'
        response = web.Response(body=data, content_type=mime)
    metadata = re.fullmatch(r'mapa/\d+\.json', path)
    response.headers['Cache-Control'] = 'no-store' if metadata else 'private, max-age=3600'
    return response


async def frontend(request):
    path = request.path.lstrip('/') or 'index.html'
    if path in ('index.html', 'client.js', 'auth.js', 'session.js', 'style.css'):
        file = ROOT / 'web' / path
    elif re.fullmatch(r'(js|vendor)/(?:[a-zA-Z0-9_-]+/)*[a-zA-Z0-9_.-]+\.m?js', path):
        file = WEB / path
    else:
        raise web.HTTPNotFound()
    if not file.is_file():
        raise web.HTTPNotFound()
    if path == 'js/scene.js':
        # Keep the pinned pathfinder, but leave prediction and retry decisions
        # to the server. Otherwise a rejected destination is retried six times.
        source = file.read_text(encoding='utf8')
        submit = "mandar({ t: 'mover', ruta: ruta.slice(0, 64) });"
        if source.count(submit) != 1:
            raise RuntimeError('Check REMAO movement hook after updating the dependency.')
        source = source.replace(submit, submit + ' return true;')
        return web.Response(text=source, content_type='text/javascript')
    response = web.FileResponse(file)
    if path.endswith('js'):
        response.content_type = 'text/javascript'
    return response


# The authenticated connection selects the only playable slot. Target IDs
# refer to local NPCs/monsters, never to a player to act as.
APPEARANCE = {'body', 'hair', 'color', 'skin'}
INPUTS = {
    'preview': APPEARANCE, 'create': APPEARANCE | {'name'},
    'ready': {'scene_id', 'stage', 'revision'}, 'reset': {'scene_id'},
    'mover': {'scene_id', 'seq', 'ruta'}, 'action': {'scene_id', 'version', 'choice', 'id'},
    'hablar': {'scene_id', 'id'}, 'atacar': {'scene_id', 'id'},
}


def application(port, database):
    from bridge import World, InvalidAction
    store = Store(database)
    accounts = Accounts(store)
    world = World(store=store)
    registry = PlayerRegistry(world.new_game, store=store)
    registry.connections = world.ids
    cookie_name = f'alr_session_{port}'
    legacy_name = f'alr_player_{port}'
    hosts = {f'127.0.0.1:{port}', f'localhost:{port}'}

    @web.middleware
    async def local(request, handler):
        if request.host not in hosts or request.headers.get('Origin', 'http://' + request.host) != 'http://' + request.host:
            raise web.HTTPForbidden()
        return await handler(request)

    def reply(status=200, **payload):
        return web.json_response(payload, status=status, headers={'Cache-Control': 'no-store'})

    async def status(request):
        if request.query:
            raise web.HTTPBadRequest()
        current = accounts.session(request.cookies.get(cookie_name))
        return reply(username=current.username if current else None,
                     legacy=accounts.has_legacy(request.cookies.get(legacy_name)))

    async def account(request):
        if not request.headers.get('Origin') or request.content_type != 'application/json':
            raise web.HTTPForbidden()
        action = request.match_info['action']
        try:
            data = json.loads((await request.read()).decode('utf8'))
            # Reject isolated surrogates before passing text to Argon2 or SQLite.
            json.dumps(data, ensure_ascii=False).encode('utf8')
        except (ValueError, RecursionError):
            raise web.HTTPBadRequest() from None
        if not isinstance(data, dict) or request.query:
            raise web.HTTPBadRequest()
        token = request.cookies.get(cookie_name)
        current = accounts.session(token)
        try:
            if action == 'logout':
                if data:
                    raise web.HTTPBadRequest()
                if current:
                    accounts.logout(token)
                    registry.revoke(current.owner)
                response = reply()
                response.del_cookie(cookie_name, path='/ws')
                return response
            if current:
                return reply(409, error='Sign out before switching accounts.')
            token = await accounts.authenticate(action, data, request.remote, request.cookies.get(legacy_name))
            user = accounts.session(token)
            registry.revoke(user.owner)
        except Denied as error:
            return reply(error.status, error=str(error))
        except sqlite3.Error:
            return reply(503, error='Account storage unavailable. Please try again.')
        response = reply(username=user.username)
        response.set_cookie(cookie_name, token, path='/ws', httponly=True, samesite='Strict',
                            max_age=SESSION_SECONDS)
        if data.get('import_save'):
            response.del_cookie(legacy_name, path='/ws')
        return response

    async def socket(request):
        if not request.headers.get('Origin'):
            raise web.HTTPForbidden()
        ws = web.WebSocketResponse(max_msg_size=4096, heartbeat=30)
        if not ws.can_prepare(request).ok:
            raise web.HTTPBadRequest()
        current = accounts.session(request.cookies.get(cookie_name))
        if not current:
            raise web.HTTPUnauthorized()
        claim = registry.claim(current.owner, ws)
        if claim is None:
            await ws.prepare(request)
            await ws.send_json([dict(t='busy')])
            await ws.close()
            return ws

        owner, player, connection = claim
        # One FIFO per connection orders replies with peer events. No world
        # mutation awaits network I/O, even when another browser stops reading.
        pending = asyncio.Queue(maxsize=128)
        writer = None
        closing = False

        def send(batch):
            nonlocal closing
            if closing or player.current is not connection:
                return
            try:
                pending.put_nowait(batch)
            except asyncio.QueueFull:
                closing = True
                asyncio.create_task(ws.close(code=1013, message=b'Reconnect to resync'))

        async def write_batches():
            try:
                while True:
                    batch = await pending.get()
                    if player.current is not connection or ws.closed:
                        return
                    await ws.send_json(batch)
            except ConnectionError:
                await ws.close()

        expiry = asyncio.get_running_loop().call_later(
            current.expires - time.time(), registry.revoke, owner, connection)
        try:
            await ws.prepare(request)
            if player.current is not connection:
                return ws
            writer = asyncio.create_task(write_batches())
            game = player.game
            game.send = send
            hello = dict(t='session', player_id=game.player_id, connection_id=connection.id)
            send([hello, *game.sync()])
            async for msg in ws:
                if closing or player.current is not connection or msg.type != WSMsgType.TEXT:
                    break
                if time.time() >= current.expires:
                    break
                try:
                    m = msg.json()
                    if not isinstance(m, dict):
                        continue
                    kind = m.get('t')
                    if not isinstance(kind, str) or kind not in INPUTS or m.keys() - {'t'} - INPUTS[kind]:
                        raise InvalidAction('Unsupported action or fields.')
                    events = game.handle(m)
                except (InvalidAction, json.JSONDecodeError) as err:
                    events = [dict(t='notice', text=str(err))]
                except Exception:
                    logging.exception('Preservation action failed')
                    events = [dict(t='notice', text='Action failed. Check the server console or restart the tutorial.')]
                if events:
                    send(events)
        finally:
            expiry.cancel()
            registry.release(owner, connection)
            if writer is not None:
                writer.cancel()
                with suppress(asyncio.CancelledError):
                    await writer
        return ws

    async def cleanup(app):
        store.close()

    app = web.Application(middlewares=[local], client_max_size=4096)
    app.on_shutdown.append(registry.shutdown)
    app.on_cleanup.append(cleanup)
    app.router.add_get('/ws/account/status', status)
    app.router.add_post('/ws/account/{action:register|login|logout}', account)
    app.router.add_get('/ws', socket)
    app.router.add_get('/api/{path:.*}', api)
    app.router.add_get('/{path:.*}', frontend)
    return app


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--client', type=Path, default=ROOT / 'AO-Client')
    parser.add_argument('--port', type=int, default=8095)
    parser.add_argument('--database', type=Path, default=ROOT / '.runtime' / 'm04.sqlite3',
                        help='Local prototype checkpoint file')
    parser.add_argument('--invite', action='store_true', help='Print one single-use 24-hour invitation and exit')
    args = parser.parse_args()
    database = args.database.expanduser().resolve()
    database.parent.mkdir(parents=True, exist_ok=True)
    if args.invite:
        store = Store(database)
        try:
            print(Accounts(store).invite())
        finally:
            store.close()
        raise SystemExit
    prepare(args.client.expanduser().resolve())
    web.run_app(application(args.port, database), host='127.0.0.1', port=args.port, access_log=None)
