"""Use the normal invite command and form, including in legacy browser checks."""
from contextlib import contextmanager
from getpass import getpass
from pathlib import Path
import secrets
import subprocess
import sys
from tempfile import TemporaryDirectory

from m04_process import ROOT, Server


def invitation(db):
    if db is None:
        return getpass('Paste a new invite from run.py --invite for this test profile: ')
    return subprocess.check_output([sys.executable, 'run.py', '--database', str(db), '--invite'],
                                   cwd=ROOT, text=True).strip()


def register(page, db, *, transfer=False):
    name = 'test_' + secrets.token_hex(6)
    password = secrets.token_urlsafe(18)
    page.click('#switchMode')
    page.fill('#username', name)
    page.fill('#password', password)
    page.fill('#invite', invitation(db))
    if transfer:
        page.check('#transfer')
    page.click('#submitAccount')
    page.wait_for_selector('#logout')
    return name, password


@contextmanager
def test_server(args):
    if not args.client:
        yield f'http://127.0.0.1:{args.port}/', None
        return
    with TemporaryDirectory() as folder:
        db = Path(folder) / 'test.sqlite3'
        server = Server('run.py', db, '--client', str(Path(args.client).resolve()))
        try:
            server.start()
            yield server.url, db
        finally:
            server.stop()
