"""Account invariants using only SQLite and Argon2, without a client install."""
import asyncio
import secrets
import unittest

from accounts import Accounts, Denied, INVITE_SECONDS, SESSION_SECONDS
from saves import Checkpoint, Store, owner_key


class AccountTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.store = Store(':memory:')
        self.addCleanup(self.store.close)
        self.now = 1000
        self.auth = Accounts(self.store, lambda: self.now)
        self.user = dict(username='Aster', password=secrets.token_urlsafe(18))
        self.code = self.auth.invite()

    async def register(self, code=None, legacy=None, **fields):
        return await self.auth.authenticate('register', {**self.user, 'invite': code or self.code, **fields},
                                            'local', legacy)

    async def denied(self, status, operation):
        with self.assertRaises(Denied) as error:
            await operation
        self.assertEqual(error.exception.status, status)

    async def test_secrets_and_session_lifetime(self):
        self.assertIsNone(self.auth.session('chosen'))
        self.assertNotIn(self.code, ''.join(self.store.db.iterdump()))
        first = await self.register()
        current = self.auth.session(first)
        self.assertEqual(current.username, 'aster')
        dump = ''.join(self.store.db.iterdump())
        self.assertIn('$argon2id$', dump)
        self.assertNotIn(self.user['password'], dump)
        self.assertNotIn(first, dump)
        await self.denied(401, self.auth.authenticate('login', dict(self.user, password='wrong password'), 'local'))
        self.assertEqual(self.auth.session(first), current)
        second = await self.auth.authenticate('login', dict(self.user, username='ASTER'), 'local')
        self.assertIsNone(self.auth.session(first))
        self.auth.logout(first)
        self.assertEqual(current.owner, self.auth.session(second).owner)
        self.now += SESSION_SECONDS
        self.assertIsNone(self.auth.session(second))

    async def test_one_invite_race_expiry_and_duplicate_rollback(self):
        outcomes = await asyncio.gather(self.register(), self.register(username='Beryl'), return_exceptions=True)
        self.assertEqual(sum(isinstance(result, str) for result in outcomes), 1)
        self.assertEqual([r.status for r in outcomes if isinstance(r, Denied)], [403])
        name, = self.store.db.execute('SELECT username FROM accounts').fetchone()
        fresh = self.auth.invite()
        await self.denied(409, self.register(fresh, username=name.upper()))
        await self.register(fresh, username='Clover')
        expires = self.auth.invite()
        self.now += INVITE_SECONDS
        await self.denied(403, self.register(expires, username='Dawn'))

    async def test_legacy_requires_cookie_and_opt_in_and_moves_only_once(self):
        cookie = secrets.token_urlsafe(32)
        point = Checkpoint(506, 78, 15, 16, {'phase': 'welcome'})
        self.store.save(owner_key(cookie), point)
        self.assertIsNone(self.auth.session(cookie))
        token = await self.register(legacy=cookie)
        self.assertIsNone(self.store.load(self.auth.session(token).owner))
        invite = self.auth.invite()
        await self.denied(409, self.register(invite, 'unrelated', import_save=True, username='Beryl'))
        self.assertTrue(self.auth.has_legacy(cookie))
        second = await self.register(invite, cookie, import_save=True, username='Beryl')
        self.assertFalse(self.auth.has_legacy(cookie))
        self.assertEqual(self.store.load(self.auth.session(second).owner), point)
        await self.denied(409, self.register(self.auth.invite(), cookie, import_save=True, username='Clover'))

    async def test_validation_and_throttling_survive_reopen(self):
        await self.denied(400, self.register(password='short'))
        await self.denied(400, self.register(owner='other'))
        await self.denied(400, self.register(import_save='true'))
        for _ in range(5):
            await self.denied(401, self.auth.authenticate('login', self.user, 'local'))
        self.auth = Accounts(self.store, lambda: self.now)
        await self.denied(429, self.auth.authenticate('login', dict(self.user, username='ASTER'), 'another'))
        self.now += 60
        self.assertTrue(await self.register())

    async def test_address_limit_across_usernames(self):
        for n in range(30):
            await self.denied(403, self.register('invalid', username=f'Aster{n}'))
        await self.denied(429, self.register())
        self.now += 60
        self.assertTrue(await self.register())
