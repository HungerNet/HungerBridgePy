"""High-level HungerBridge API client."""

from __future__ import annotations

import json
import logging
import math
import os
import threading
import time
from collections import deque
from datetime import timedelta
from typing import Any, Callable, Deque, Iterable, Iterator, List, Mapping, Optional, Tuple, Union
from urllib.parse import parse_qs, urlparse

import requests

from .auth import Credentials, MintedToken
from .exceptions import HungerBridgeConnectionError, HungerBridgeProtocolError
from .stream import MAX_REPLAY_CHARS, REPLAY_EVENT_CHARS, EventStream, GameEvent, LogEvent, Stream
from .transport import DEFAULT_TIMEOUT, RateLimit, Timeout, Transport, checkProtocol, errorFor, readCapped, withoutPassword
from .units import convertBytes

__all__ = ["BridgeClient", "redeemPickup"]

log = logging.getLogger("hungerbridge")

_TPS_FIELDS = {"current": "tps", "1m": "tps_1m", "5m": "tps_5m", "15m": "tps_15m"}
_MEMORY_FIELDS = ("heap_used", "heap_committed", "heap_max", "nonheap_used", "nonheap_committed", "nonheap_max",
                  "jvm_used", "jvm_committed", "jvm_max", "process_used", "process_virtual")


def redeemPickup(pickup_url: str, *, timeout: Timeout = DEFAULT_TIMEOUT) -> Credentials:
    """Redeem the single-use pickup printed by ``/hb token create`` and return the token.

    ``pickup_url`` is the full URL, ``http://host:1913/pickup/<id>?passkey=<hex>``. The passkey is
    sent as a header, so that it is not in the access log of a proxy, and is never part of an error.
    """
    parsed = urlparse(pickup_url)
    _, is_pickup, pickup_id = parsed.path.rstrip("/").rpartition("/pickup/")
    passkey = (parse_qs(parsed.query).get("passkey") or [""])[0]
    if not (parsed.scheme and is_pickup and pickup_id and passkey.isascii() and passkey.isalnum()):
        raise ValueError("Expected a pickup URL like http://host:1913/pickup/<id>?passkey=<hex>")
    url = f"{parsed.scheme}://{parsed.netloc}/pickup/{pickup_id}"
    response = _requestPickup(url, passkey, timeout, headers={"X-Pickup-Passkey": passkey})
    if response.status_code == 401 and errorFor(response).reason == "missing_credentials":
        # HungerBridge before 5-alpha.7 only looks at the query
        response = _requestPickup(url, passkey, timeout, params={"passkey": passkey})
    if not response.ok:
        raise errorFor(response)
    data = response.json()
    try:
        return Credentials(token_id=data["token_id"], token_secret=data["token_secret"])
    except (KeyError, TypeError, ValueError) as exc:
        raise HungerBridgeProtocolError("The pickup response did not contain a valid token") from exc


def _requestPickup(url: str, passkey: str, timeout: Timeout, **options: Any) -> requests.Response:
    try:
        response = requests.get(url, timeout=timeout, allow_redirects=False, stream=True, **options)
        readCapped(response)
    except requests.exceptions.RequestException as exc:
        # requests writes the whole URL into its errors, so the original is not chained either.
        text = str(exc).replace(passkey, "...")
        raise HungerBridgeConnectionError(f"Cannot reach HungerBridge at {withoutPassword(url)}: {text}") from None
    checkProtocol(response)
    return response


def _seconds(what: str, value: Union[int, timedelta]) -> int:
    """Whole seconds. A ``timedelta`` is rounded up: half a second as 0 would mean something else, such as never."""
    if isinstance(value, timedelta):
        if value <= timedelta(0):
            raise ValueError(f"{what} must be positive" + ("; use 0 for a token that never expires" if what == "expires_in" else ""))
        return math.ceil(value.total_seconds())
    return value


def _nodes(permissions: Iterable[str]) -> List[str]:
    if isinstance(permissions, str):
        raise TypeError("permissions must be a list of permission nodes, not one string")
    return list(permissions)


def _tokenFields(expires_in: Union[int, timedelta, None], name: Optional[str], rate_limit: Optional[Mapping[str, int]]) -> dict:
    """What createToken() and updateToken() have in common, without what was not given."""
    fields = {"expiry_seconds": None if expires_in is None else _seconds("expires_in", expires_in), "name": name,
              "rate_limit": None if rate_limit is None else dict(rate_limit)}
    return {key: value for key, value in fields.items() if value is not None}


class BridgeClient:
    """Client for one HungerBridge server.

    Args:
        url: Base URL, e.g. ``"http://127.0.0.1:1913"``.
        token_id: Token id (``/hb token create <id> <policy>``).
        token_secret: The token's 64 hex character secret, from the pickup.
        max_retries: Retries after HTTP 429 (each signed afresh).
        retry_backoff: Seconds; the n-th retry waits ``max(n * retry_backoff, Retry-After)``.
        min_interval: Seconds between requests (client-side throttle), 0 = off.
        timeout: Seconds, or ``(connect, read)``.
        session: A ``requests.Session`` to use.
        cache_seconds: Seconds that the answer to a read (``get...()``) is used again for the same one, 0 = off. The
            client forgets all answers when it changes something. :meth:`isOk`, :meth:`getPing`, :meth:`getServerTime` and
            what is about tokens always ask the server.

    Example::

        client = BridgeClient("http://127.0.0.1:1913", token_id="bot", token_secret="9f2c...")
        print(client.runCommand("list"))
    """

    def __init__(
        self,
        url: str,
        *,
        token_id: str,
        token_secret: str,
        max_retries: int = 2,
        retry_backoff: float = 1.0,
        min_interval: float = 0.0,
        timeout: Timeout = DEFAULT_TIMEOUT,
        session: Optional[requests.Session] = None,
        cache_seconds: float = 0.0,
    ):
        if not isinstance(url, str) or not url.startswith(("http://", "https://")):
            raise ValueError(f"url must start with http:// or https://, got {withoutPassword(str(url))!r}")
        self.base = url.rstrip("/")
        self.credentials = Credentials(token_id=token_id, token_secret=token_secret)
        self.transport = Transport(self.base, self.credentials, max_retries=max_retries, retry_backoff=retry_backoff,
                                   min_interval=min_interval, timeout=timeout, session=session,
                                   cache_seconds=cache_seconds)

    def __repr__(self) -> str:
        return f"<BridgeClient {withoutPassword(self.base)} token={self.credentials.token_id!r}>"

    @classmethod
    def fromPickup(cls, pickup_url: str, **options: Any) -> "BridgeClient":
        """Redeem ``pickup_url`` and return a client for the new token (``options``: see the constructor)."""
        credentials = redeemPickup(pickup_url)
        parsed = urlparse(pickup_url)
        return cls(f"{parsed.scheme}://{parsed.netloc}", token_id=credentials.token_id,
                   token_secret=credentials.token_secret, **options)

    @classmethod
    def fromEnv(cls, prefix: str = "HB_", **options: Any) -> "BridgeClient":
        """A client from the environment variables ``HB_URL``, ``HB_TOKEN_ID`` and ``HB_TOKEN_SECRET``
        (``options``: see the constructor). With several servers, tell them apart by ``prefix``.

        Raises:
            ValueError: one of them is missing or empty, or has a value that can't be right.
        """
        names = [prefix + name for name in ("URL", "TOKEN_ID", "TOKEN_SECRET")]
        url, token_id, token_secret = (os.environ.get(name, "").strip() for name in names)
        missing = [name for name, value in zip(names, (url, token_id, token_secret)) if not value]
        if missing:
            raise ValueError(f"Set the environment variable{'s' if len(missing) > 1 else ''} {', '.join(missing)}")
        return cls(url, token_id=token_id, token_secret=token_secret, **options)

    @property
    def rate_limit(self) -> Optional[RateLimit]:
        """How much of the token's rate limit was left at the last answer: ``limit``, ``remaining`` and ``reset``
        (seconds). Reading it sends nothing. ``None`` before the first request, or if the server doesn't tell
        (HungerBridge before 5-beta.2, or a token without a limit)."""
        return self.transport.rate_limit

    def close(self) -> None:
        """Close the HTTP session (streams have their own connections)."""
        self.transport.session.close()

    def _get(self, path: str, **params: str) -> dict:
        return self.transport.get(path, params or None)

    def _post(self, path: str, payload: dict) -> dict:
        return self.transport.post(path, payload)

    # -- connectivity ---------------------------------------------------------------

    def isOk(self) -> bool:
        """True if the server answers an authenticated ``/ping``."""
        return self._get("ping").get("ok") is True

    def getServerTime(self) -> int:
        """Server wall-clock time in epoch milliseconds."""
        return self._get("ping")["server_time"]

    def getPing(self) -> int:
        """Round-trip time of an authenticated ``/ping`` in milliseconds."""
        start = time.perf_counter()
        self._get("ping")
        return int((time.perf_counter() - start) * 1000)

    def getTokenInfo(self) -> dict:
        """``token_id``, ``policy_id``, effective ``permissions``, ``expiry`` (unix seconds, 0 = never)
        and the token's limits: ``allowed_ips`` and ``allowed_commands`` (``None`` = no
        limit) and ``rate_limit`` (``burst`` and ``rps``).

        ``usage`` has the ``last_used`` time (unix seconds) and the number of ``requests`` and of those over the limit
        (``limited``). With the permission ``tokens.create``, ``created_tokens`` tells how many this token can create and
        with which limit. Both are ``None`` before HungerBridge 5-beta.2."""
        resp = self._get("auth/check")
        return {key: resp.get(key) for key in
                ("token_id", "policy_id", "permissions", "expiry", "allowed_ips", "rate_limit", "allowed_commands",
                 "usage", "created_tokens")}

    def createToken(self, permissions: Iterable[str], expires_in: Union[int, timedelta, None] = None, *,
                    name: Optional[str] = None, rate_limit: Optional[Mapping[str, int]] = None,
                    request_id: Optional[str] = None) -> MintedToken:
        """Create a token for another program, which can never do more than this one.

        ``permissions`` are nodes that this token has, such as ``["players.list", "world.*"]``.
        ``expires_in`` is seconds or a ``timedelta``, 0 = never. By default the token lasts a day,
        or as long as this one if that is less. ``name`` says what it is for in :meth:`listTokens` and on the
        console (at most 64 letters, digits, ``_``, ``.``, ``-`` and spaces).

        The new token has the limits of this token's policy, shares its rate limit unless the policy has
        ``created-tokens``, and stops working when this one is revoked, removed or gets a new secret without an overlap.
        The server keeps no copy of the secret that you could ask for later, so store what this returns.

        ``rate_limit`` is a lower limit than the one in ``created-tokens``, such as ``{"burst": 10, "rps": 2}``. With a
        ``request_id`` of your own (8 to 64 letters, digits, ``_`` and ``-``, for example ``uuid.uuid4().hex``) you can
        repeat the same call after a :class:`HungerBridgeConnectionError`: for a day, it returns the same
        token instead of another one. Both need HungerBridge 5-beta.2.

        Raises:
            HungerBridgeForbidden: this token lacks ``tokens.create``, or ``reason`` is ``permission_not_held``,
                ``expiry_too_late``, ``rate_limit_too_high``, ``too_many_tokens`` or ``request_id_used``.

        Example::

            token = client.createToken(["players.list"], timedelta(hours=1))
            reader = BridgeClient(client.base, token_id=token.token_id, token_secret=token.token_secret)
        """
        payload: dict = {"permissions": _nodes(permissions)}
        if request_id is not None:
            payload["request_id"] = request_id
        payload.update(_tokenFields(expires_in, name, rate_limit))
        return self._minted(self._post("auth/tokens", payload))

    def listTokens(self) -> List[dict]:
        """The tokens that this one created, and those that they did, oldest first: ``token_id``, ``name``
        (or ``None``), ``created_by``, ``created_at`` and ``expiry`` (unix seconds, 0 = never), ``status``
        (``active``, ``revoked`` or ``expired``), effective ``permissions``, and since HungerBridge 5-beta.2 ``rate_limit``
        and ``usage`` (see :meth:`getTokenInfo`). Never their secrets."""
        return list(self._get("auth/tokens")["tokens"])

    def updateToken(self, token_id: str, *, permissions: Optional[Iterable[str]] = None,
                    expires_in: Union[int, timedelta, None] = None, name: Optional[str] = None,
                    rate_limit: Optional[Mapping[str, int]] = None) -> dict:
        """Change a token from :meth:`listTokens`, under the rules of :meth:`createToken`, and return it as it is
        in that list. What you leave out stays, and so does the secret. ``expires_in`` counts from now. A token
        can't change itself. Needs HungerBridge 5-beta.2 and ``tokens.create``.

        Raises:
            HungerBridgeNotFound: this token did not create one with that id.
            HungerBridgeForbidden: see :meth:`createToken`, or ``reason`` is ``token_not_active``.
        """
        payload: dict = {"token_id": token_id}
        if permissions is not None:
            payload["permissions"] = _nodes(permissions)
        payload.update(_tokenFields(expires_in, name, rate_limit))
        if len(payload) == 1:
            raise ValueError("say what to change: permissions, expires_in, name or rate_limit")
        return self._post("auth/tokens/update", payload)["token"]

    def rotateToken(self, token_id: Optional[str] = None, *, overlap: Union[int, timedelta, None] = None) -> MintedToken:
        """Give this token, or one from :meth:`listTokens`, a new secret. The old one stops working at once,
        and so do the tokens that it created. Permissions and expiry stay.

        With ``overlap`` (seconds or a ``timedelta``, at most a week) the old secret works for that much longer, and
        the tokens that it created stay. Use it for a planned change, and leave it out if the secret has leaked. Needs
        HungerBridge 5-beta.2.

        **Store what this returns**: the server shows the secret only once. When a client rotates its own token
        (the default), it uses the new secret from then on, also in its streams. If the answer gets lost on the
        way (:class:`HungerBridgeConnectionError`), the old secret still works during the overlap, so you can rotate again;
        without one, only ``/hb token rotate`` on the server console helps, and you shouldn't use the client in
        other threads meanwhile, or their requests can fail.

        Raises:
            HungerBridgeNotFound: this token did not create one with that id.
            HungerBridgeForbidden: it lacks ``tokens.rotate``, or ``reason`` is ``token_not_active``.
        """
        own = self.credentials.token_id
        payload: dict = {"token_id": own if token_id is None else token_id}
        if overlap is not None:
            payload["overlap_seconds"] = _seconds("overlap", overlap)
        token = self._minted(self._post("auth/tokens/rotate", payload))
        if token.token_id == own:
            self.credentials = self.transport.credentials = token
        return token

    def revokeToken(self, token_id: str) -> bool:
        """End a token from :meth:`listTokens`, or this one, and those that it created. It stays in the list.
        False if it was revoked already. Errors are as for :meth:`rotateToken`, with ``tokens.revoke``."""
        return self._post("auth/tokens/revoke", {"token_id": token_id})["changed"]

    def removeToken(self, token_id: str) -> None:
        """Like :meth:`revokeToken`, and delete the token."""
        self._post("auth/tokens/remove", {"token_id": token_id})

    @staticmethod
    def _minted(resp: dict) -> MintedToken:
        try:
            return MintedToken(token_id=resp["token_id"], token_secret=resp["token_secret"],
                               permissions=tuple(resp["permissions"]), expiry=resp["expiry"],
                               previous_secret_until=resp.get("previous_secret_until") or 0)
        except (KeyError, TypeError, ValueError):
            # Not chained: the original could show the response, which has a secret in it.
            raise HungerBridgeProtocolError("The response did not contain a valid token") from None

    # -- server metadata ------------------------------------------------------------

    def getServerMeta(self) -> dict:
        """``platform`` (paper/folia/fabric/neoforge), ``minecraft_version``, ``bridge_version``, ``port``, ``protocol_version``."""
        resp = self._get("server/meta")
        return {key: resp.get(key) for key in ("platform", "minecraft_version", "bridge_version", "port", "protocol_version")}

    def getStatus(self, unit: str = "mib") -> dict:
        """What a dashboard shows, in one request: ``tps``, ``tps_1m``, ``tps_5m``, ``tps_15m``,
        ``mspt``, ``players_online``, ``players_max``, ``players`` (names, capped),
        ``heap_used``, ``heap_committed``, ``heap_max`` and ``process_used`` (in ``unit``, see
        :meth:`getMemoryStats`) and ``uptime_ms``. Unavailable values are -1. ``players`` is ``None`` for a
        token that has only ``server.status.basic``."""
        resp = self._get("server/status")
        suffix = "_bytes"
        return {key[:-len(suffix)] if key.endswith(suffix) else key: convertBytes(value, unit) if key.endswith(suffix) else value
                for key, value in resp.items() if key != "ok"}

    def getPlatform(self) -> str:
        return self.getServerMeta()["platform"]

    def getMinecraftVersion(self) -> str:
        return self.getServerMeta()["minecraft_version"]

    def getBridgeVersion(self) -> str:
        return self.getServerMeta()["bridge_version"]

    # -- players --------------------------------------------------------------------

    def getPlayers(self) -> List[str]:
        """Names of the online players (capped by the server's ``players.max-list``)."""
        return list(self._get("players/list").get("players") or [])

    def getPlayerCount(self) -> int:
        """Online players (-1 if unavailable)."""
        return int(self._get("players/list")["count"])

    def getMaxPlayers(self) -> int:
        return int(self._get("players/list")["max"])

    def getPlayerStats(self) -> dict:
        """One request: ``count`` (online), ``max`` (slots), ``players`` (names, capped)."""
        resp = self._get("players/list")
        return {"count": resp.get("count"), "max": resp.get("max"), "players": list(resp.get("players") or [])}

    # A player is given by name (in any case) or UUID. HungerBridgePlayerNotFound tells whether the
    # server doesn't know the player, or they are not online.

    def getPlayerInfo(self, player: str) -> dict:
        """``name``, ``uuid``, ``online``, ``op``, ``whitelisted`` and ``ban`` (``None``, or ``reason``,
        ``source``, ``created``, ``expires``), and while the player is online (else ``None``)
        ``gamemode``, ``world``, ``x``, ``y``, ``z``, ``health``, ``food``, ``level``, ``ping_ms``. A token that has
        only ``players.info.basic`` never gets the place (``world``, ``x``, ``y``, ``z``)."""
        return {k: v for k, v in self._get("players/info", player=player).items() if k != "ok"}

    def kickPlayer(self, player: str, reason: Optional[str] = None) -> dict:
        """Disconnect an online player; returns their ``name`` and ``uuid``."""
        return self._player("kick", player=player, reason=reason)["player"]

    def banPlayer(
        self,
        player: str,
        reason: Optional[str] = None,
        duration: Union[int, timedelta, None] = None,
        *,
        uuid: Optional[str] = None,
    ) -> dict:
        """Ban a player, for ``duration`` (seconds or a ``timedelta``) or forever.

        Returns ``changed`` (false if they were banned already; that ban stays as it is),
        ``player`` (``name``, ``uuid``) and ``expires`` (epoch seconds, 0 = never). For a player
        who never joined this server, give their ``uuid`` too: the server does not ask Mojang.
        """
        if isinstance(duration, timedelta):
            duration = int(duration.total_seconds())
        resp = self._player("ban", player=player, uuid=uuid, reason=reason, duration_seconds=duration)
        return {k: resp[k] for k in ("changed", "player", "expires")}

    def pardonPlayer(self, player: str) -> bool:
        """Lift a ban; false if there was none."""
        return self._player("pardon", player=player)["changed"]

    def getWhitelist(self) -> dict:
        """``enabled`` and ``players`` (each with ``name`` and ``uuid``)."""
        resp = self._get("players/whitelist")
        return {"enabled": resp["enabled"], "players": list(resp["players"])}

    def whitelistAdd(self, player: str, *, uuid: Optional[str] = None) -> bool:
        """Add a player (``uuid``: see :meth:`banPlayer`); false if they were on the list already."""
        return self._player("whitelist", action="add", player=player, uuid=uuid)["changed"]

    def whitelistRemove(self, player: str) -> bool:
        """Remove a player; false if they were not on the list."""
        return self._player("whitelist", action="remove", player=player)["changed"]

    def setWhitelist(self, enabled: bool) -> bool:
        """Turn the whitelist on or off; false if it was so already."""
        return self._player("whitelist", action="on" if enabled else "off")["changed"]

    def getHiddenPlayers(self) -> List[dict]:
        """The players whom the API names only to tokens with ``players.hidden``, each with ``name`` and ``uuid``.
        Needs HungerBridge 5-beta.2, as do the next two."""
        return list(self._get("players/hidden")["players"])

    def hidePlayer(self, player: str, *, uuid: Optional[str] = None) -> bool:
        """Hide a player from every token without ``players.hidden`` (``uuid``: see :meth:`banPlayer`); false if they
        were hidden already. The console and the output of commands still name them."""
        return self._player("hidden", player=player, uuid=uuid, hidden=True)["changed"]

    def showPlayer(self, player: str) -> bool:
        """Undo :meth:`hidePlayer`; false if they were not hidden."""
        return self._player("hidden", player=player, hidden=False)["changed"]

    def messagePlayer(self, player: str, message: str) -> None:
        """Show ``message`` (plain text, at most 256 characters) to one online player."""
        self._player("message", player=player, message=message)

    def _player(self, endpoint: str, **fields: Any) -> dict:
        return self._post(f"players/{endpoint}", {k: v for k, v in fields.items() if v is not None})

    # -- world ----------------------------------------------------------------------

    def getTPS(self, window: str = "current") -> float:
        """Ticks per second over ``window``: ``current``, ``1m``, ``5m`` or ``15m`` (-1 if unavailable)."""
        field = _TPS_FIELDS.get(window)
        if field is None:
            raise ValueError(f"window must be one of {', '.join(_TPS_FIELDS)}, got {window!r}")
        return self._get("world/tps")[field]

    def getTPSStats(self) -> dict:
        """Every TPS window in one request: ``{"current", "1m", "5m", "15m"}``."""
        resp = self._get("world/tps")
        return {window: resp.get(field) for window, field in _TPS_FIELDS.items()}

    def getMSPT(self) -> float:
        """Average milliseconds per tick (-1 if unavailable)."""
        return self._get("world/mspt")["mspt"]

    def getWorldTime(self) -> int:
        """Overworld time of day in ticks (0-23999)."""
        return self._get("world/time")["time"]

    def getWorldTimeInfo(self) -> dict:
        """``time`` (tick of day), ``full_time``, ``day``, ``server_time`` (epoch seconds)."""
        resp = self._get("world/time")
        return {key: resp.get(key) for key in ("time", "full_time", "day", "server_time")}

    def getWorldWeather(self) -> str:
        """``clear``, ``rain`` or ``thunder`` (``unknown`` if unavailable)."""
        return self._get("world/weather")["weather"]

    def getLoadedChunks(self) -> dict:
        """``total`` and per dimension (``world``, ``world_nether``, ``world_the_end``, others by name)."""
        return {k: v for k, v in self._get("world/chunks").items() if k != "ok"}

    def getLoadedEntities(self) -> dict:
        """Like :meth:`getLoadedChunks`, for entities."""
        return {k: v for k, v in self._get("world/entities").items() if k != "ok"}

    # -- system ---------------------------------------------------------------------

    def getUptime(self) -> int:
        """JVM uptime in milliseconds."""
        return self._get("system/uptime")["uptime_ms"]

    def getCPUStats(self) -> dict:
        """``load`` (process CPU load, 0-1) and ``processors``."""
        resp = self._get("system/cpu")
        return {"load": resp.get("cpu_load"), "processors": resp.get("processors")}

    def getMemoryStats(self, unit: str = "mib") -> dict:
        """Heap, non-heap, JVM and process memory plus ``heap_free``, in ``unit``
        (``b``, ``kb``, ``mb``, ``gb``, ``kib``, ``mib``, ``gib``, ...)."""
        resp = self._get("system/memory")
        raw = {name: resp.get(name + "_bytes") for name in _MEMORY_FIELDS}
        out = {name: convertBytes(value, unit) for name, value in raw.items()}
        used, committed = raw["heap_used"], raw["heap_committed"]
        out["heap_free"] = convertBytes(max(0, committed - used), unit) if used is not None and committed is not None else None
        return out

    def getGCStats(self) -> dict:
        """``gc_type``, ``gc_count``, ``gc_time_ms``, ``last_gc_pause_ms``, ``avg_gc_pause_ms``."""
        resp = self._get("system/gc")
        return {k: resp.get(k) for k in ("gc_type", "gc_count", "gc_time_ms", "last_gc_pause_ms", "avg_gc_pause_ms")}

    def getThreadStats(self) -> dict:
        """JVM threads: ``current``, ``peak``, ``daemon``."""
        resp = self._get("system/threads")
        return {k: resp.get(k) for k in ("current", "peak", "daemon")}

    def getNetworkStats(self) -> dict:
        """Host network (Linux): ``bytes_in_per_sec``, ``bytes_out_per_sec``, ``total_bytes_in``, ``total_bytes_out``."""
        resp = self._get("system/network")
        return {k: resp.get(k) for k in ("bytes_in_per_sec", "bytes_out_per_sec", "total_bytes_in", "total_bytes_out")}

    # -- actions --------------------------------------------------------------------

    def runCommand(self, command: str, show_console: bool = False) -> str:
        """Run a console command and return its output (feedback lines joined with ``\\n``).

        The command runs with console permissions on the server thread. Its feedback is
        captured directly and is **not** printed to the server console unless
        ``show_console`` is true.

        Raises:
            HungerBridgeError: ``code == "command_timeout"`` (HTTP 504) when the server thread
                did not finish the command within 5 seconds. ``reason`` is ``not_run`` if it never
                started (and never will), or ``still_running``.
            HungerBridgeForbidden: ``reason == "command_not_allowed"`` when the token's policy
                has ``allowed-commands`` without this command.
        """
        resp = self._post("server/run", {"command": command, "show_console": bool(show_console)})
        return "\n".join(str(line) for line in resp.get("output") or [])

    def broadcast(self, message: str, prefix: Optional[str] = None) -> str:
        """Show ``prefix + message`` to every player (``tellraw @a``)."""
        component = json.dumps({"text": (prefix or "") + message}, ensure_ascii=False)
        return self.runCommand(f"tellraw @a {component}")

    def log(
        self,
        message: str,
        level: str = "INFO",
        thread: Optional[str] = None,
        logger: Optional[str] = None,
        normalize: bool = False,
    ) -> str:
        """Write ``message`` to the server log and return the text that was logged.

        Rendered as ``[10:53:54] [thread/LEVEL]: [logger] message`` (``thread`` and ``logger``
        default to ``HungerBridge``). ``level`` is a built-in (``INFO``, ``WARN``, ...) or a
        custom name (letters, digits, ``_``). ``normalize`` makes the server reduce the
        message to plain text first: JSON text components are flattened, formatting codes
        and chat decorations such as ``System chat:`` are removed.
        """
        body = {"message": message, "level": level, "normalize": bool(normalize)}
        if thread is not None:
            body["thread"] = thread
        if logger is not None:
            body["logger"] = logger
        return self._post("server/log", body).get("message", message)

    def stopServer(self) -> None:
        """Stop the Minecraft server (like ``/stop``)."""
        self._post("server/stop", {})

    # -- streams -----------------------------------------------------------------

    def openStream(
        self,
        *,
        on_event: Optional[Callable[[LogEvent], None]] = None,
        on_history: Optional[Callable[[List[LogEvent]], None]] = None,
        on_close: Optional[Callable[[Optional[BaseException]], None]] = None,
    ) -> Stream:
        """A new, independent :class:`Stream`; call ``.connect()`` on it."""
        return Stream(
            self.base,
            lambda query="": self.transport.authHeaders("GET", "/server/stream", query=query),
            on_event=on_event,
            on_history=on_history,
            on_close=on_close,
        )

    def streamLogs(
        self,
        history: Union[int, bool, None] = None,
        *,
        timeout: Optional[float] = None,
        reconnect: bool = True,
    ) -> Iterator[LogEvent]:
        """Yield console :class:`LogEvent` objects as they are logged (blocking iterator).

        ``history`` replays that many recent events first (``True``: all the server keeps).
        Iteration ends when nothing arrives for ``timeout`` seconds, when the server closes
        the stream (unless ``reconnect``), or by raising the error that ended the stream.
        Leaving the loop disconnects. ``str(event)`` is the console line.

        Events wait in memory while the loop is busy. If it falls tens of thousands behind, the
        oldest are left out, and the log says how many.

        Example::

            for event in client.streamLogs(history=20):
                if event.level == "ERROR":
                    print(event.line)
        """
        return self._iterate(self.openStream, history, timeout, reconnect)

    def openEventStream(
        self,
        types: Optional[Iterable[str]] = None,
        *,
        on_event: Optional[Callable[[GameEvent], None]] = None,
        on_history: Optional[Callable[[List[GameEvent]], None]] = None,
        on_close: Optional[Callable[[Optional[BaseException]], None]] = None,
    ) -> EventStream:
        """A new, independent :class:`EventStream`; call ``.connect()`` on it."""
        return EventStream(
            self.base,
            lambda query="": self.transport.authHeaders("GET", "/server/events", query=query),
            types,
            on_event=on_event,
            on_history=on_history,
            on_close=on_close,
        )

    def streamEvents(
        self,
        types: Optional[Iterable[str]] = None,
        history: Union[int, bool, None] = None,
        *,
        timeout: Optional[float] = None,
        reconnect: bool = True,
    ) -> Iterator[GameEvent]:
        """Yield :class:`GameEvent` objects as things happen in the game (blocking iterator).

        ``types`` selects event types: ``server_started``, ``server_stopping``, ``player_join``,
        ``player_leave``, ``player_chat``, ``player_death``, ``player_advancement``, ``tps_alert``,
        ``command_executed``, ``player_action``. The default is every type the token may see. The
        other arguments and the end of the iteration are as for :meth:`streamLogs`.

        Example::

            for event in client.streamEvents(["player_join", "player_leave"]):
                print(event.type, event.player)
        """
        return self._iterate(lambda **callbacks: self.openEventStream(types, **callbacks), history, timeout, reconnect)

    @staticmethod
    def _iterate(open_stream: Callable[..., Stream], history: Union[int, bool, None], timeout: Optional[float], reconnect: bool) -> Iterator[Any]:
        backlog = _Backlog()

        def onHistory(events):
            for event in events:
                backlog.put(event)

        stream = open_stream(on_event=backlog.put, on_history=onHistory, on_close=backlog.close)
        backlog.description = stream.description
        stream.connect(history, reconnect=reconnect)
        try:
            while True:
                event = backlog.get(timeout)
                if event is None:
                    return
                yield event
        finally:
            stream.disconnect()

    def __enter__(self) -> "BridgeClient":
        return self

    def __exit__(self, *exc) -> None:
        self.close()


class _Backlog:
    """The events that an iterator has not got to yet. A loop that is slower than the server would
    fill the memory, so the oldest events are dropped then."""

    #: Room for the longest replay, so ``history`` is never cut.
    MAX_CHARS = MAX_REPLAY_CHARS
    #: Seconds between two warnings.
    WARN_EVERY = 60.0

    def __init__(self, on_change: Optional[Callable[[], None]] = None) -> None:
        self.description = "stream"
        self._on_change = on_change
        self.dropped = 0
        self._events: Deque[Tuple[Any, int]] = deque()
        self._chars = 0
        self._closed = False
        self._error: Optional[BaseException] = None
        self._changed = threading.Condition()
        self._reported = 0
        self._reported_at: Optional[float] = None

    def put(self, event: Any) -> None:
        size = len(repr(event)) + REPLAY_EVENT_CHARS
        with self._changed:
            self._events.append((event, size))
            self._chars += size
            while self._chars > self.MAX_CHARS and len(self._events) > 1:
                self._chars -= self._events.popleft()[1]
                self.dropped += 1
            dropped = self.dropped
            now = time.monotonic()
            warn = dropped > self._reported and (self._reported_at is None or now - self._reported_at >= self.WARN_EVERY)
            if warn:
                self._reported, self._reported_at = dropped, now
            self._changed.notify()
        if self._on_change is not None:
            self._on_change()
        if warn:
            log.warning("HungerBridge %s: the program reads events more slowly than they arrive, %d of the oldest left out so far",
                        self.description, dropped)

    def close(self, error: Optional[BaseException]) -> None:
        with self._changed:
            self._closed = True
            self._error = error
            self._changed.notify()
        if self._on_change is not None:
            self._on_change()

    @property
    def waiting(self) -> bool:
        """True while :meth:`get` would have to wait."""
        with self._changed:
            return not self._events and not self._closed

    def get(self, timeout: Optional[float]) -> Any:
        """The next event. ``None`` when none arrives within ``timeout`` seconds or the stream has
        ended; raises the error that ended it."""
        with self._changed:
            self._changed.wait_for(lambda: self._events or self._closed, timeout)
            if self._events:
                event, size = self._events.popleft()
                self._chars -= size
                return event
            if self._error is not None:
                raise self._error
            return None
