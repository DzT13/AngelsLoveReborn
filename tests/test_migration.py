"""Unversioned M04 and P01 SQLite fixtures. No game install needed."""
from contextlib import closing
from pathlib import Path
import secrets
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from accounts import Accounts
from save_migration import open_game_store
from saves import Checkpoint, Store, owner_key


def old_point(player):
    character = dict(char_id=player+1, entity_id=player+2, nombre='Aster', stage=51,
                     hp=205, hp_max=205, mp=154, mp_max=154, tutorial=2,
                     class_id=0, nivel=1, exp=0, habilidades=[[9, 1, 0]], barra=[601],
                     apariencia=[0, 0, 0, 8, 8])
    return Checkpoint(player, player+3, 12, 18, dict(
        character=character, style=['b', 1, 2, 3], job='Swordsman', phase='exam',
        gold=2, sp=0, bag=[[0, 1], [3, 10], [4, 10], [20, 1386]],
        amounts=[[20, 1]], kills=0, monsters=[]))


class Migration(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.legacy = self.root / '.runtime' / 'm04.sqlite3'
        self.legacy.parent.mkdir()
        self.target = self.root / 'player-data' / 'angels.sqlite3'

    async def test_default_migrates_wal_owners_and_sessions_once(self):
        credentials = dict(username='Aster', password=secrets.token_urlsafe(18))
        cookie = secrets.token_urlsafe(32)
        point = old_point(1000001)
        # Keep committed pages in WAL while the backup is made.
        with closing(Store(self.legacy)) as old:
            auth = Accounts(old)
            token = await auth.authenticate('register', dict(credentials, invite=auth.invite()), 'test')
            owner = auth.session(token).owner
            pending = auth.invite()
            old.save(owner, point)
            old.save(owner_key(cookie), old_point(1000011))
            next(old.ids())
            old_high, = old.db.execute('SELECT high FROM allocator').fetchone()
            with closing(open_game_store(self.root)) as store:
                self.assertTrue(self.target.is_file())
                self.assertEqual(store.db.execute('PRAGMA user_version').fetchone(), (1,))
                self.assertGreater(next(store.ids()), old_high)
                auth = Accounts(store)
                self.assertEqual(auth.session(token).owner, owner)
                self.assertTrue(auth.has_legacy(cookie))
                new = store.load(owner)
                self.assertEqual((new.player, new.room, new.x, new.y), (point.player, point.room, 12, 18))
                for key in ('bag', 'amounts', 'gold', 'phase', 'style', 'job'):
                    self.assertEqual(new.data[key], point.data[key])
                for key, value in point.data['character'].items():
                    self.assertEqual(new.data['character'][key], value)
                ids = dict(new.data['instances'])
                self.assertNotEqual(ids[3], ids[4])
                claimed = await auth.authenticate('register', dict(credentials, username='Beryl',
                                                  import_save=True, invite=pending), 'test', cookie)
                other = auth.session(claimed).owner
                self.assertEqual(store.load(other).player, 1000011)
                self.assertFalse(auth.has_legacy(cookie))
                replacement = await auth.authenticate('login', credentials, 'test')
                auth.logout(replacement)
            self.assertEqual(old.load(owner), point)
            self.assertEqual(old.db.execute('PRAGMA user_version').fetchone(), (0,))
        with closing(open_game_store(self.root)) as store:
            self.assertIsNone(Accounts(store).session(token))
            self.assertIsNone(Accounts(store).session(replacement))
            self.assertEqual(store.load(owner), new)
            self.assertEqual(store.load(other).player, 1000011)
        backup, = self.target.parent.glob('*.pre-p02-*.sqlite3')
        with closing(Store(backup)) as original:
            self.assertEqual(original.load(owner), point)
            self.assertEqual(Accounts(original).session(token).owner, owner)
            self.assertEqual(original.load(owner_key(cookie)).player, 1000011)

    async def test_custom_m04_is_backed_up_and_upgraded_in_place(self):
        path = self.root / 'private.db'
        with closing(Store(path)) as db:
            db.save('legacy', old_point(17))
        for _ in range(2):
            with closing(open_game_store(self.root, path)) as db:
                self.assertEqual(db.load('legacy').data['version'], 1)
        self.assertFalse(self.target.exists())
        backup, = self.root.glob('private.db.pre-p02-*.sqlite3')
        with closing(Store(backup)) as old:
            self.assertEqual(old.load('legacy'), old_point(17))

    async def test_bad_second_row_rolls_back_and_default_is_never_published(self):
        with closing(Store(self.legacy)) as db:
            db.save('first', old_point(17))
            db.save('bad', Checkpoint(23, 24, 1, 2, {}))
        for path in (None, self.legacy):
            with self.assertRaisesRegex(ValueError, 'rolled back'):
                open_game_store(self.root, path)
            self.assertFalse(self.target.exists())
            with closing(Store(self.legacy)) as old:
                self.assertEqual(old.load('first'), old_point(17))
                self.assertEqual(old.db.execute('PRAGMA user_version').fetchone(), (0,))

    async def test_future_version_and_foreign_database_are_refused(self):
        with closing(sqlite3.connect(self.legacy)) as db:
            db.execute('CREATE TABLE unrelated (data TEXT)')
        with self.assertRaisesRegex(ValueError, 'Unrecognized'):
            open_game_store(self.root)
        with closing(sqlite3.connect(self.legacy)) as db:
            db.execute('PRAGMA user_version=99')
        with self.assertRaisesRegex(ValueError, 'Unsupported'):
            open_game_store(self.root, self.legacy)
        self.assertFalse(self.target.exists())
        with closing(sqlite3.connect(self.legacy)) as db:
            self.assertEqual(db.execute('PRAGMA user_version').fetchone(), (99,))

    async def test_compatible_version_from_another_application_cannot_be_adopted(self):
        with closing(sqlite3.connect(self.legacy)) as db:
            db.execute('PRAGMA user_version=1')
            db.execute('PRAGMA application_id=456')
        with self.assertRaisesRegex(ValueError, 'Unrecognized'):
            open_game_store(self.root, self.legacy)
        with closing(sqlite3.connect(self.legacy)) as db:
            self.assertEqual(db.execute('SELECT name FROM sqlite_master').fetchall(), [])
            self.assertEqual(db.execute('PRAGMA application_id').fetchone(), (456,))

    async def test_new_default_stays_authoritative_if_old_file_appears_later(self):
        with closing(open_game_store(self.root)) as db:
            self.assertIsNone(db.load('old'))
        with closing(Store(self.legacy)) as old:
            old.save('old', old_point(41))
        with closing(open_game_store(self.root)) as db:
            self.assertIsNone(db.load('old'))
        self.assertFalse(list(self.target.parent.glob('*.pre-p02-*.sqlite3')))
