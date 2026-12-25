"""In-memory ownership of local play sessions. Called only on the aiohttp event loop."""
import asyncio
from dataclasses import dataclass
from itertools import count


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

    def claim(self, owner, socket):
        """Reserve a verified account before the first await."""
        if not owner:
            raise ValueError('Missing authenticated owner')
        player = self.players.get(owner)
        if player is None:
            player = Player(self.new_game())
            player.game.key = owner
            saved = self.store.load(owner) if self.store else None
            if saved:
                player.game.restore(saved)
            self.players[owner] = player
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
        return owner, player, connection

    def revoke(self, owner, expected=None):
        player = self.players.get(owner)
        if not player or not player.current or (expected and player.current is not expected):
            return
        connection = player.current
        self.release(owner, connection)
        if connection.socket.prepared:
            asyncio.create_task(connection.socket.close(code=4001, message=b'Signed out'))

    def release(self, owner, connection):
        player = self.players.get(owner)
        if player is None or player.current is not connection:
            return
        player.current = None
        player.game.disconnect()
        player.expiry = asyncio.get_running_loop().call_later(
            self.grace, self._expire, owner, player)

    def _expire(self, owner, player):
        if self.players.get(owner) is player and player.current is None:
            del self.players[owner]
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
