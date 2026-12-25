"""In-memory ownership of local play sessions. Called only on the aiohttp event loop."""
import asyncio
from dataclasses import dataclass
from itertools import count
import secrets

from saves import owner_key


@dataclass
class Connection:
    id: int
    socket: object


@dataclass
class Player:
    game: object
    current: Connection | None = None
    expiry: asyncio.TimerHandle | None = None


class PlayerRegistry:
    def __init__(self, new_game, grace_seconds=1800, store=None):
        self.store = store
        self.new_game = new_game
        self.grace = grace_seconds
        self.players = {}
        self.connections = count(1)

    def claim(self, token, socket):
        """Reserve before the first await. Never adopt an unknown cookie as an ID."""
        player = self.players.get(token)
        if player is None:
            saved = self.store.load(owner_key(token)) if self.store and token else None
            if saved is None:
                token = secrets.token_urlsafe(32)
            player = Player(self.new_game())
            if self.store:
                player.game.key = owner_key(token)
                if saved:
                    player.game.restore(saved)
            self.players[token] = player
        elif player.current is not None and not player.current.socket.closed:
            return None
        if player.current is not None:
            # The closed socket's receive loop may still be unwinding.
            player.game.disconnect()
        if player.expiry is not None:
            player.expiry.cancel()
            player.expiry = None
        connection = Connection(next(self.connections), socket)
        player.current = connection
        return token, player, connection

    def release(self, token, connection):
        player = self.players.get(token)
        if player is None or player.current is not connection:
            return
        player.current = None
        player.game.disconnect()
        player.expiry = asyncio.get_running_loop().call_later(
            self.grace, self._expire, token, player)

    def _expire(self, token, player):
        if self.players.get(token) is player and player.current is None:
            del self.players[token]
            player.game.discard()

    async def shutdown(self, app):
        for player in list(self.players.values()):
            if player.expiry is not None:
                player.expiry.cancel()
            connection, player.current = player.current, None
            player.game.discard()
            if connection is not None:
                await connection.socket.close(code=1001, message=b'Server shutdown')
        self.players.clear()
