"""Single-process local checkpoints. No AO imports, browser secrets or pickled objects."""
import hashlib
import json
import sqlite3
from dataclasses import dataclass


def owner_key(token):
    return hashlib.sha256(token.encode()).hexdigest()


@dataclass(frozen=True)
class Checkpoint:
    player: int
    room: int
    x: int
    y: int
    data: dict


class Store:
    def __init__(self, path):
        # One synchronous transaction per commit on the world event loop.
        # Fail a busy write quickly rather than blocking every connected player.
        self.db = sqlite3.connect(path, timeout=0.05)
        self.db.executescript("""
            PRAGMA journal_mode=WAL;
            PRAGMA synchronous=FULL;
            CREATE TABLE IF NOT EXISTS checkpoints (
                owner TEXT PRIMARY KEY, player INTEGER NOT NULL UNIQUE,
                room INTEGER NOT NULL, x INTEGER NOT NULL, y INTEGER NOT NULL,
                data TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS allocator (id INTEGER PRIMARY KEY, high INTEGER NOT NULL);
            INSERT OR IGNORE INTO allocator VALUES (1, 1000000);
        """)

    def ids(self):
        # Never reuse a scene or entity from an earlier process, even after a crash.
        while True:
            with self.db:
                high, = self.db.execute(
                    'UPDATE allocator SET high=high+4096 WHERE id=1 RETURNING high').fetchone()
            yield from range(high - 4095, high + 1)

    def load(self, key):
        row = self.db.execute(
            'SELECT player,room,x,y,data FROM checkpoints WHERE owner=?', (key,)).fetchone()
        if row:
            return Checkpoint(*row[:4], json.loads(row[4]))

    def save(self, key, point):
        with self.db:
            self.db.execute("""
                INSERT INTO checkpoints VALUES (?,?,?,?,?,?)
                ON CONFLICT(owner) DO UPDATE SET room=excluded.room,
                    x=excluded.x,y=excluded.y,data=excluded.data
            """, (key, point.player, point.room, point.x, point.y, json.dumps(point.data)))

    def delete(self, key):
        with self.db:
            self.db.execute('DELETE FROM checkpoints WHERE owner=?', (key,))

    def close(self):
        self.db.close()
