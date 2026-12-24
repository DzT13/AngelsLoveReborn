"""Connection ownership and cleanup, independent of the game installation."""
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock

from player_sessions import PlayerRegistry


def socket():
    return SimpleNamespace(closed=False, close=AsyncMock())


class Ownership(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.registry = PlayerRegistry(Mock)
        self.addAsyncCleanup(self.registry.shutdown, None)

    async def test_unrecognized_cookie_never_selects_a_player(self):
        first, a, _ = self.registry.claim('chosen', socket())
        second, b, _ = self.registry.claim('chosen', socket())
        self.assertNotIn('chosen', (first, second))
        self.assertNotEqual(first, second)
        self.assertIsNot(a.game, b.game)

    async def test_duplicate_and_late_close(self):
        token, owner, old = self.registry.claim(None, socket())
        self.assertIsNone(self.registry.claim(token, socket()))
        old.socket.closed = True
        _, resumed, current = self.registry.claim(token, socket())
        self.registry.release(token, old)
        self.assertIs(resumed, owner)
        self.assertIs(owner.current, current)
        self.assertNotEqual(old.id, current.id)
        self.assertIsNone(owner.expiry)

    async def test_reconnect_cancels_expiry_and_expired_cookie_starts_fresh(self):
        token, first, old = self.registry.claim(None, socket())
        self.registry.release(token, old)
        timer = first.expiry
        _, resumed, current = self.registry.claim(token, socket())
        self.assertTrue(timer.cancelled())
        self.registry._expire(token, first)
        self.assertIs(resumed.current, current)
        first.game.discard.assert_not_called()
        self.registry.release(token, current)
        resumed.expiry.cancel()
        self.registry._expire(token, resumed)
        first.game.discard.assert_called_once()
        new_token, fresh, _ = self.registry.claim(token, socket())
        self.assertNotEqual(token, new_token)
        self.assertIsNot(fresh.game, first.game)

    async def test_shutdown_cancels_timers_and_closes_active_sockets(self):
        token, first, old = self.registry.claim(None, socket())
        _, active, second = self.registry.claim(None, socket())
        self.registry.release(token, old)
        await self.registry.shutdown(None)
        self.assertTrue(first.expiry.cancelled())
        second.socket.close.assert_awaited_once()
        active.game.discard.assert_called_once()
        self.assertFalse(self.registry.players)
