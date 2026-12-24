"""W02 is an isolated, single-avatar LAN test. No AO modules, accounts or file uploads."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
import json
from pathlib import Path
from threading import Lock

ROOT = Path(__file__).resolve().parent
REVISION = 'lantern-yard-1'
CHECKSUM = 1696391574  # Adler-32 of compact fixture JSON, for accidental mismatches only
FILES = {'/': ('index.html', 'text/html'), '/yard.js': ('yard.js', 'text/javascript'),
         '/yard.css': ('yard.css', 'text/css')}
# Walkable spans, excluding props. Only the browser has the tile art and animation.
SPANS = {1: (4, 10), 2: (2, 12), 3: (1, 13), 4: (0, 14),
         5: (1, 13), 6: (2, 12), 7: (4, 10)}
BLOCKED = {(7, 1), (12, 3), (2, 5), (5, 6), (9, 6)}
DIRECTIONS = {'left': (-1, 0), 'right': (1, 0), 'up': (0, -1), 'down': (0, 1)}


class Yard(ThreadingHTTPServer):
    def __init__(self, address):
        super().__init__(address, Handler)
        self.position = (7, 4)
        self.lock = Lock()

    def step(self, direction):
        with self.lock:
            x, y = self.position
            dx, dy = DIRECTIONS.get(direction, (0, 0))
            dest = x + dx, y + dy
            low, high = SPANS.get(dest[1], (1, 0))
            blocked = not (low <= dest[0] <= high) or dest in BLOCKED
            if not blocked:
                self.position = dest
            return dict(revision=REVISION, tile=self.position, blocked=blocked)


class Handler(BaseHTTPRequestHandler):
    def reply(self, status, data, mime='application/json'):
        body = data if isinstance(data, bytes) else json.dumps(data).encode()
        self.send_response(status)
        self.send_header('Content-Type', mime + '; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Security-Policy', "default-src 'none'; script-src 'self'; "
                         "style-src 'self'; connect-src 'self'; img-src data:; "
                         "form-action 'none'; base-uri 'none'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == '/manifest':
            return self.reply(200, dict(revision=REVISION, checksum=CHECKSUM))
        if self.path in FILES:
            name, mime = FILES[self.path]
            return self.reply(200, (ROOT / name).read_bytes(), mime)
        self.reply(404, {})

    def do_POST(self):
        if self.path not in ('/enter', '/step'):
            return self.reply(404, {})
        if self.headers.get('Origin') != 'http://' + self.headers.get('Host', ''):
            return self.reply(403, {})
        if self.headers.get_content_type() != 'application/json':
            return self.reply(415, {})
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= 128:
                return self.reply(413, {})
            data = json.loads(self.rfile.read(length))
        except (ValueError, UnicodeError):
            return self.reply(400, {})
        keys = {'revision'} if self.path == '/enter' else {'revision', 'direction'}
        if not isinstance(data, dict) or set(data) != keys:
            return self.reply(400, {})
        if data['revision'] != REVISION:
            return self.reply(409, dict(revision=REVISION))
        direction = data.get('direction')
        if self.path == '/step' and (not isinstance(direction, str) or direction not in DIRECTIONS):
            return self.reply(400, {})
        self.reply(200, self.server.step(direction))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bind', default='127.0.0.1', help='loopback or a specific private LAN IPv4 address')
    parser.add_argument('--port', type=int, default=8096)
    args = parser.parse_args()
    addr = ipaddress.IPv4Address(args.bind)
    if not addr.is_loopback and not any(addr in ipaddress.ip_network(cidr)
                                        for cidr in ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16')):
        parser.error('Use loopback or a private LAN address')
    with Yard((str(addr), args.port)) as server:
        print(f'Lantern Yard at http://{addr}:{server.server_port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
