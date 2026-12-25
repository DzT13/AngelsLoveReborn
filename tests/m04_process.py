"""Manage local child processes started by verification scripts."""
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]


class Server:
    def __init__(self, script, database, *args):
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        self.url = f'http://127.0.0.1:{port}/'
        self.command = [sys.executable, '-u', script, '--port', str(port)]
        if database is not None:
            self.command.extend(['--database', str(database)])
        self.command.extend(args)
        self.process = None

    def start(self):
        self.process = subprocess.Popen(self.command, cwd=ROOT)
        limit = time.monotonic() + 180
        while self.process.poll() is None and time.monotonic() < limit:
            try:
                with urlopen(self.url, timeout=1):
                    return time.monotonic()
            except (URLError, TimeoutError):
                time.sleep(.05)
        raise RuntimeError('Verifier server failed to start')

    def stop(self):
        if self.process and self.process.poll() is None:
            self.process.kill()  # No graceful save hook. Only acknowledged SQLite writes survive.
            self.process.wait(timeout=15)
