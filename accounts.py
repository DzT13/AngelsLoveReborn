"""Invite-only local accounts. Only password work runs off the world loop."""
import asyncio
from dataclasses import dataclass
import re
import secrets
import time

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

from saves import owner_key

SESSION_SECONDS = 30 * 86400
INVITE_SECONDS = 86400


class Denied(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class Session:
    owner: str
    username: str
    expires: float


class Accounts:
    def __init__(self, store, clock=time.time):
        self.db = store.db
        self.clock = clock
        self.hasher = PasswordHasher()
        self.workers = asyncio.Semaphore(2)
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS accounts (
                username TEXT PRIMARY KEY, password_hash TEXT NOT NULL,
                owner TEXT UNIQUE NOT NULL, session_digest TEXT UNIQUE, expires REAL
            );
            CREATE TABLE IF NOT EXISTS invites (digest TEXT PRIMARY KEY, expires REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS attempts (bucket TEXT NOT NULL, stamp REAL NOT NULL);
        """)

    def invite(self):
        code = secrets.token_urlsafe(24)
        now = self.clock()
        with self.db:
            self.db.execute('DELETE FROM invites WHERE expires <= ?', (now,))
            self.db.execute('INSERT INTO invites VALUES (?,?)', (owner_key(code), now + INVITE_SECONDS))
        return code

    def session(self, token):
        if token:
            row = self.db.execute("""SELECT owner,username,expires FROM accounts
                                  WHERE session_digest=? AND expires>?""",
                                  (owner_key(token), self.clock())).fetchone()
            if row:
                return Session(*row)

    def logout(self, token):
        with self.db:
            self.db.execute('UPDATE accounts SET session_digest=NULL,expires=NULL WHERE session_digest=?',
                            (owner_key(token),))

    def has_legacy(self, cookie):
        return bool(cookie and self.db.execute('SELECT 1 FROM checkpoints WHERE owner=?',
                                               (owner_key(cookie),)).fetchone())

    def _limit(self, address, name):
        # Reserve attempts before yielding for Argon2 so concurrent requests count.
        now = self.clock()
        with self.db:
            self.db.execute('DELETE FROM attempts WHERE stamp<=?', (now - 60,))
            for bucket, limit in (('ip:' + address, 30), ('user:' + name, 5)):
                count, = self.db.execute('SELECT count(*) FROM attempts WHERE bucket=?', (bucket,)).fetchone()
                if count >= limit:
                    raise Denied(429, 'Too many attempts. Try again in a minute.')
                self.db.execute('INSERT INTO attempts VALUES (?,?)', (bucket, now))

    async def authenticate(self, action, data, address, legacy=None):
        fields = {'username', 'password'}
        if action == 'register':
            fields.update(('invite', 'import_save'))
        if action not in ('login', 'register') or data.keys() - fields:
            raise Denied(400, 'Unexpected account request.')
        name, password = data.get('username'), data.get('password')
        if not isinstance(name, str) or not re.fullmatch('[a-zA-Z][a-zA-Z0-9_]{2,23}', name):
            raise Denied(400, 'Use 3–24 letters, digits or underscores, starting with a letter.')
        if not isinstance(password, str) or not 12 <= len(password) <= 128:
            raise Denied(400, 'Use a password of 12–128 characters.')
        name = name.lower()
        if action == 'register' and (not isinstance(data.get('invite'), str) or
                                     not isinstance(data.get('import_save', False), bool)):
            raise Denied(400, 'Check your invite and save selection.')
        self._limit(address, name)
        token = secrets.token_urlsafe(32)
        if action == 'register':
            await self._register(name, password, data, legacy, token)
        else:
            row = self.db.execute('SELECT password_hash FROM accounts WHERE username=?', (name,)).fetchone()
            async with self.workers:
                if not row:
                    # Unknown names also pay for a full Argon2 operation.
                    await asyncio.to_thread(self.hasher.hash, password)
                    raise Denied(401, 'Incorrect username or password.')
                try:
                    await asyncio.to_thread(self.hasher.verify, row[0], password)
                except VerifyMismatchError:
                    raise Denied(401, 'Incorrect username or password.') from None
            with self.db:
                self.db.execute('UPDATE accounts SET session_digest=?,expires=? WHERE username=?',
                                (owner_key(token), self.clock() + SESSION_SECONDS, name))
        return token

    async def _register(self, name, password, data, legacy, token):
        invite = data.get('invite')
        transfer = data.get('import_save', False)
        digest = owner_key(invite)
        invalid = Denied(403, 'Invite is invalid, expired or already used.')
        if not self.db.execute('SELECT 1 FROM invites WHERE digest=? AND expires>?',
                               (digest, self.clock())).fetchone():
            raise invalid
        async with self.workers:
            encoded = await asyncio.to_thread(self.hasher.hash, password)
        # Account owners and M04 cookie digests occupy disjoint namespaces.
        owner = 'account:' + secrets.token_urlsafe(24)
        with self.db:
            now = self.clock()
            if not self.db.execute('DELETE FROM invites WHERE digest=? AND expires>?', (digest, now)).rowcount:
                raise invalid
            created = self.db.execute("""INSERT INTO accounts VALUES (?,?,?,?,?)
                                       ON CONFLICT(username) DO NOTHING""",
                                      (name, encoded, owner, owner_key(token), now + SESSION_SECONDS))
            if not created.rowcount:
                raise Denied(409, 'Choose another username.')
            if transfer:
                if not legacy or not self.db.execute('UPDATE checkpoints SET owner=? WHERE owner=?',
                                                     (owner, owner_key(legacy))).rowcount:
                    raise Denied(409, 'No unclaimed save in this browser. Your invite is still valid.')
