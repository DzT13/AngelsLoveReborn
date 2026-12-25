"""Move legacy defaults once and upgrade local game databases before accepting players."""
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import sys
from tempfile import NamedTemporaryFile, TemporaryDirectory

import progression
from saves import Store

APPLICATION_ID = int.from_bytes(b'ALRB', 'big')


def _snapshot(source, destination):
    # SQLite's backup API includes committed WAL pages, even after an abrupt exit.
    with closing(sqlite3.connect(source.as_uri() + '?mode=ro', uri=True)) as reader, \
            closing(sqlite3.connect(destination)) as target:
        reader.backup(target)
        if target.execute('PRAGMA quick_check').fetchall() != [('ok',)]:
            raise ValueError('SQLite snapshot failed its integrity check')


def _backup(source, destination):
    with NamedTemporaryFile(dir=destination.parent, prefix=destination.name + '.pre-p02-',
                            suffix='.sqlite3', delete=False) as file:
        path = Path(file.name)
    _snapshot(source, path)
    print(f'Pre-P02 backup: {path}', file=sys.stderr)
    return path


def _upgrade(path, *, backed_up=False):
    with closing(sqlite3.connect(path)) as db, db:
        version, = db.execute('PRAGMA user_version').fetchone()
        app_id, = db.execute('PRAGMA application_id').fetchone()
        if version == progression.VERSION and app_id == APPLICATION_ID:
            return
        if version not in (0, progression.VERSION):
            raise ValueError(f'Unsupported save database version {version}. Use a compatible server.')
        if version != 0 or app_id != 0:
            raise ValueError('Unrecognized database. Expected an Angels Love Reborn save.')
        db.execute('BEGIN IMMEDIATE')
        tables = {name for name, in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if tables:
            if not {'checkpoints', 'allocator'} <= tables or not db.execute(
                    'SELECT high FROM allocator WHERE id=1').fetchone():
                raise ValueError('Unrecognized database. Expected an M04 or P01 save file.')
            if not backed_up:
                _backup(path, path)
            rows = db.execute('SELECT owner,data FROM checkpoints').fetchall()
            for owner, payload in rows:
                try:
                    data = progression.upgrade(json.loads(payload))
                except (KeyError, TypeError, ValueError, AttributeError) as exc:
                    raise ValueError('Invalid legacy checkpoint. Migration rolled back.') from exc
                db.execute('UPDATE checkpoints SET data=? WHERE owner=?', (json.dumps(data), owner))
        db.execute(f'PRAGMA application_id={APPLICATION_ID}')
        db.execute(f'PRAGMA user_version={progression.VERSION}')


def open_game_store(root, database=None):
    """Only the default path discovers old saves. Explicit paths always stand alone."""
    path = (Path(database).expanduser() if database else root / 'player-data' / 'angels.sqlite3').resolve()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    legacy = root / '.runtime' / 'm04.sqlite3'
    if database is None and not path.exists() and legacy.is_file():
        # Never expose a partial migration or overwrite an existing destination.
        backup = _backup(legacy.resolve(), path)
        with TemporaryDirectory(dir=path.parent) as work:
            staged = Path(work) / 'upgrade.sqlite3'
            _snapshot(backup, staged)
            _upgrade(staged, backed_up=True)
            # The staged file must be self-contained before publishing the link.
            with closing(sqlite3.connect(staged)) as db:
                db.execute('PRAGMA journal_mode=DELETE')
            if os.name == 'nt':
                os.rename(staged, path)  # Windows rename refuses an existing destination.
            else:
                os.link(staged, path)
        print(f'Migrated local saves to {path}', file=sys.stderr)
    else:
        _upgrade(path)
    return Store(path)
