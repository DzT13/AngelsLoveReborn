"""Serve the AO1 interface inspector on loopback, or print a local inventory."""
import argparse
import asyncio
import json
from pathlib import Path

from aiohttp import web

from setup_local import ROOT
from ui_resources import Catalog


def application(catalog, port):
    hosts = {f'127.0.0.1:{port}', f'localhost:{port}'}
    resources = ROOT / 'web' / 'inspector'

    @web.middleware
    async def local(request, handler):
        origin = 'http://' + request.host
        if (request.host not in hosts or request.headers.get('Origin', origin) != origin or
                request.headers.get('Sec-Fetch-Site') in ('cross-site', 'same-site')):
            raise web.HTTPForbidden()
        response = await handler(request)
        response.headers.update({
            'Cache-Control': 'no-store', 'Cross-Origin-Resource-Policy': 'same-origin',
            'Content-Security-Policy': "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; "
                                       "base-uri 'none'; form-action 'none'",
            'X-Content-Type-Options': 'nosniff',
        })
        return response

    async def frontend(request):
        # Avoid relying on Windows file associations for module MIME types.
        types = {'/': 'text/html', '/viewer.css': 'text/css', '/viewer.js': 'text/javascript'}
        return web.FileResponse(resources / (request.path[1:] or 'index.html'),
                                headers={'Content-Type': types[request.path]})

    async def index(request):
        return web.json_response(dict(inventory=catalog.inventory(), windows=catalog.directory()))

    async def layout(request):
        key = request.match_info['id']
        if key not in catalog.windows:
            raise web.HTTPNotFound()
        return web.json_response(await asyncio.to_thread(catalog.layout, key))

    async def pixels(request):
        index = int(request.match_info['index'])
        if index >= len(catalog.art):
            raise web.HTTPNotFound()
        try:
            data = await asyncio.to_thread(catalog.pixels, index)
        except (ValueError, IndexError):
            raise web.HTTPUnprocessableEntity()
        return web.Response(body=data, content_type='application/octet-stream')

    app = web.Application(middlewares=[local])
    for path in ('/', '/viewer.css', '/viewer.js'):
        app.router.add_get(path, frontend)
    app.router.add_get('/catalog', index)
    app.router.add_get(r'/window/{id:-?[0-9]{1,9}}', layout)
    app.router.add_get(r'/art/{index:[0-9]{1,7}}', pixels)
    return app


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--client', type=Path, default=ROOT / 'AO-Client')
    parser.add_argument('--port', type=int, default=8096)
    parser.add_argument('--inventory', action='store_true', help='Print resource metadata and exit')
    args = parser.parse_args()
    catalog = Catalog(args.client.expanduser().resolve())
    if args.inventory:
        report = catalog.inventory()
        report['frames'] = [catalog.frame(path) for path in catalog.art]
        print(json.dumps(report, indent=2))
    else:
        print(f'{len(catalog.packs)} packs, {len(catalog.windows)} window and control definitions.')
        web.run_app(application(catalog, args.port), host='127.0.0.1', port=args.port, access_log=None)
