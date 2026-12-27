"""The same client for asyncio."""

from __future__ import annotations

import asyncio
import contextvars
import functools
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from typing import Any, AsyncIterator, Callable, Iterable, List, Mapping, Optional, TypeVar, Union

from .auth import Credentials, MintedToken
from .client import BridgeClient, _Backlog
from .stream import GameEvent, LogEvent, Stream
from .transport import RateLimit

__all__ = ["AsyncBridgeClient"]

T = TypeVar("T")


class AsyncBridgeClient:
    """:class:`BridgeClient` for asyncio: the same methods with the same arguments, to be awaited.

    Args:
        url, token_id, token_secret, options: see :class:`BridgeClient`.
        max_parallel: Requests that can be on their way at the same time; more wait for their turn.

    The requests run in threads of the client's own, so the event loop never waits for the server. A cancelled call
    stops waiting for its answer; a request that was on its way still arrives, so a command may run.

    :attr:`sync` is the :class:`BridgeClient` behind it, with ``openStream()`` for streams with callbacks.

    Example::

        async with AsyncBridgeClient("http://127.0.0.1:1913", token_id="bot", token_secret="9f2c...") as client:
            tps, players = await asyncio.gather(client.getTPS(), client.getPlayers())
            async for event in client.streamEvents(["player_join"]):
                await client.messagePlayer(event.player, "Welcome!")
    """

    def __init__(self, url: str, *, token_id: str, token_secret: str, max_parallel: int = 8, **options: Any):
        self._start(BridgeClient(url, token_id=token_id, token_secret=token_secret, **options), max_parallel)

    def _start(self, client: BridgeClient, max_parallel: int) -> None:
        #: The blocking client that does the work.
        self.sync = client
        self._threads = ThreadPoolExecutor(max_parallel, thread_name_prefix="HungerBridge")

    @classmethod
    def wrap(cls, client: BridgeClient, *, max_parallel: int = 8) -> "AsyncBridgeClient":
        """An async client that uses ``client``, and closes it in :meth:`close`."""
        self = cls.__new__(cls)
        self._start(client, max_parallel)
        return self

    @classmethod
    def fromEnv(cls, prefix: str = "HB_", *, max_parallel: int = 8, **options: Any) -> "AsyncBridgeClient":
        """See :meth:`BridgeClient.fromEnv`. This one is not awaited."""
        return cls.wrap(BridgeClient.fromEnv(prefix, **options), max_parallel=max_parallel)

    @classmethod
    async def fromPickup(cls, pickup_url: str, *, max_parallel: int = 8, **options: Any) -> "AsyncBridgeClient":
        """See :meth:`BridgeClient.fromPickup`."""
        redeem = functools.partial(BridgeClient.fromPickup, pickup_url, **options)
        client = await asyncio.get_running_loop().run_in_executor(None, redeem)
        return cls.wrap(client, max_parallel=max_parallel)

    def __repr__(self) -> str:
        return f"<Async{repr(self.sync)[1:]}"

    @property
    def base(self) -> str:
        return self.sync.base

    @property
    def credentials(self) -> Credentials:
        return self.sync.credentials

    @property
    def rate_limit(self) -> Optional[RateLimit]:
        """See :attr:`BridgeClient.rate_limit`."""
        return self.sync.rate_limit

    async def close(self) -> None:
        """Close the HTTP session. Waits for requests that are on their way."""
        await asyncio.get_running_loop().run_in_executor(None, self._threads.shutdown)
        self.sync.close()

    async def __aenter__(self) -> "AsyncBridgeClient":
        return self

    async def __aexit__(self, *exc) -> None:
        await self.close()

    async def _run(self, method: Callable[..., T], *args: Any, **kwargs: Any) -> T:
        call = functools.partial(contextvars.copy_context().run, method, *args, **kwargs)
        return await asyncio.get_running_loop().run_in_executor(self._threads, call)

    # -- streams -------------------------------------------------------------------

    def streamLogs(self, history: Union[int, bool, None] = None, *, timeout: Optional[float] = None,
                   reconnect: bool = True) -> AsyncIterator[LogEvent]:
        """See :meth:`BridgeClient.streamLogs`, for ``async for``."""
        return self._iterate(self.sync.openStream, history, timeout, reconnect)

    def streamEvents(self, types: Optional[Iterable[str]] = None, history: Union[int, bool, None] = None, *,
                     timeout: Optional[float] = None, reconnect: bool = True) -> AsyncIterator[GameEvent]:
        """See :meth:`BridgeClient.streamEvents`, for ``async for``."""
        return self._iterate(lambda **callbacks: self.sync.openEventStream(types, **callbacks), history, timeout, reconnect)

    @staticmethod
    async def _iterate(open_stream: Callable[..., Stream], history: Union[int, bool, None], timeout: Optional[float],
                       reconnect: bool) -> AsyncIterator[Any]:
        loop = asyncio.get_running_loop()
        changed = asyncio.Event()

        def wake() -> None:    # runs on the stream's thread
            try:
                loop.call_soon_threadsafe(changed.set)
            except RuntimeError:    # the event loop is closed, so nobody waits
                pass

        backlog = _Backlog(wake)

        def onHistory(events):
            for event in events:
                backlog.put(event)

        stream = open_stream(on_event=backlog.put, on_history=onHistory, on_close=backlog.close)
        backlog.description = stream.description
        stream.connect(history, reconnect=reconnect)
        try:
            while True:
                changed.clear()
                if backlog.waiting:
                    try:
                        await asyncio.wait_for(changed.wait(), timeout)
                    except asyncio.TimeoutError:
                        return
                    continue
                event = backlog.get(0)
                if event is None:
                    return
                yield event
        finally:
            stream.disconnect(timeout=0)    # doesn't wait for the thread, which would block the event loop

    # -- connectivity ----------------------------------------------------------------------

    async def isOk(self) -> bool:
        return await self._run(self.sync.isOk)

    async def getServerTime(self) -> int:
        return await self._run(self.sync.getServerTime)

    async def getPing(self) -> int:
        return await self._run(self.sync.getPing)

    async def getTokenInfo(self) -> dict:
        return await self._run(self.sync.getTokenInfo)

    async def createToken(self, permissions: Iterable[str], expires_in: Union[int, timedelta, None] = None, *,
                          name: Optional[str] = None, rate_limit: Optional[Mapping[str, int]] = None,
                          request_id: Optional[str] = None) -> MintedToken:
        return await self._run(self.sync.createToken, permissions, expires_in, name=name, rate_limit=rate_limit,
                               request_id=request_id)

    async def listTokens(self) -> List[dict]:
        return await self._run(self.sync.listTokens)

    async def updateToken(self, token_id: str, *, permissions: Optional[Iterable[str]] = None,
                          expires_in: Union[int, timedelta, None] = None, name: Optional[str] = None,
                          rate_limit: Optional[Mapping[str, int]] = None) -> dict:
        return await self._run(self.sync.updateToken, token_id, permissions=permissions, expires_in=expires_in, name=name,
                               rate_limit=rate_limit)

    async def rotateToken(self, token_id: Optional[str] = None, *, overlap: Union[int, timedelta, None] = None) -> MintedToken:
        return await self._run(self.sync.rotateToken, token_id, overlap=overlap)

    async def revokeToken(self, token_id: str) -> bool:
        return await self._run(self.sync.revokeToken, token_id)

    async def removeToken(self, token_id: str) -> None:
        return await self._run(self.sync.removeToken, token_id)

    # -- server metadata -------------------------------------------------------------------

    async def getServerMeta(self) -> dict:
        return await self._run(self.sync.getServerMeta)

    async def getStatus(self, unit: str = "mib") -> dict:
        return await self._run(self.sync.getStatus, unit)

    async def getPlatform(self) -> str:
        return await self._run(self.sync.getPlatform)

    async def getMinecraftVersion(self) -> str:
        return await self._run(self.sync.getMinecraftVersion)

    async def getBridgeVersion(self) -> str:
        return await self._run(self.sync.getBridgeVersion)

    # -- players ---------------------------------------------------------------------------

    async def getPlayers(self) -> List[str]:
        return await self._run(self.sync.getPlayers)

    async def getPlayerCount(self) -> int:
        return await self._run(self.sync.getPlayerCount)

    async def getMaxPlayers(self) -> int:
        return await self._run(self.sync.getMaxPlayers)

    async def getPlayerStats(self) -> dict:
        return await self._run(self.sync.getPlayerStats)

    async def getPlayerInfo(self, player: str) -> dict:
        return await self._run(self.sync.getPlayerInfo, player)

    async def kickPlayer(self, player: str, reason: Optional[str] = None) -> dict:
        return await self._run(self.sync.kickPlayer, player, reason)

    async def banPlayer(self, player: str, reason: Optional[str] = None,
                        duration: Union[int, timedelta, None] = None, *, uuid: Optional[str] = None) -> dict:
        return await self._run(self.sync.banPlayer, player, reason, duration, uuid=uuid)

    async def pardonPlayer(self, player: str) -> bool:
        return await self._run(self.sync.pardonPlayer, player)

    async def getWhitelist(self) -> dict:
        return await self._run(self.sync.getWhitelist)

    async def whitelistAdd(self, player: str, *, uuid: Optional[str] = None) -> bool:
        return await self._run(self.sync.whitelistAdd, player, uuid=uuid)

    async def whitelistRemove(self, player: str) -> bool:
        return await self._run(self.sync.whitelistRemove, player)

    async def setWhitelist(self, enabled: bool) -> bool:
        return await self._run(self.sync.setWhitelist, enabled)

    async def getHiddenPlayers(self) -> List[dict]:
        return await self._run(self.sync.getHiddenPlayers)

    async def hidePlayer(self, player: str, *, uuid: Optional[str] = None) -> bool:
        return await self._run(self.sync.hidePlayer, player, uuid=uuid)

    async def showPlayer(self, player: str) -> bool:
        return await self._run(self.sync.showPlayer, player)

    async def messagePlayer(self, player: str, message: str) -> None:
        return await self._run(self.sync.messagePlayer, player, message)

    # -- world -----------------------------------------------------------------------------

    async def getTPS(self, window: str = "current") -> float:
        return await self._run(self.sync.getTPS, window)

    async def getTPSStats(self) -> dict:
        return await self._run(self.sync.getTPSStats)

    async def getMSPT(self) -> float:
        return await self._run(self.sync.getMSPT)

    async def getWorldTime(self) -> int:
        return await self._run(self.sync.getWorldTime)

    async def getWorldTimeInfo(self) -> dict:
        return await self._run(self.sync.getWorldTimeInfo)

    async def getWorldWeather(self) -> str:
        return await self._run(self.sync.getWorldWeather)

    async def getLoadedChunks(self) -> dict:
        return await self._run(self.sync.getLoadedChunks)

    async def getLoadedEntities(self) -> dict:
        return await self._run(self.sync.getLoadedEntities)

    # -- system ----------------------------------------------------------------------------

    async def getUptime(self) -> int:
        return await self._run(self.sync.getUptime)

    async def getCPUStats(self) -> dict:
        return await self._run(self.sync.getCPUStats)

    async def getMemoryStats(self, unit: str = "mib") -> dict:
        return await self._run(self.sync.getMemoryStats, unit)

    async def getGCStats(self) -> dict:
        return await self._run(self.sync.getGCStats)

    async def getThreadStats(self) -> dict:
        return await self._run(self.sync.getThreadStats)

    async def getNetworkStats(self) -> dict:
        return await self._run(self.sync.getNetworkStats)

    # -- actions ---------------------------------------------------------------------------

    async def runCommand(self, command: str, show_console: bool = False) -> str:
        return await self._run(self.sync.runCommand, command, show_console)

    async def broadcast(self, message: str, prefix: Optional[str] = None) -> str:
        return await self._run(self.sync.broadcast, message, prefix)

    async def log(self, message: str, level: str = "INFO", thread: Optional[str] = None,
                  logger: Optional[str] = None, normalize: bool = False) -> str:
        return await self._run(self.sync.log, message, level, thread, logger, normalize)

    async def stopServer(self) -> None:
        return await self._run(self.sync.stopServer)
