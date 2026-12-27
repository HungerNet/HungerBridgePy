# HungerBridgePy

Python client for [HungerBridge](https://modrinth.com/project/hungerbridge), the HTTP bridge
plugin/mod for **Paper, Purpur, Folia, Fabric and NeoForge** Minecraft servers (1.21.11 and 26.1.2 to
26.4.1). HungerBridgePy 2 speaks protocol v2 (HungerBridge 5.x).

```bash
pip install hungerbridge
```

New here? Start with the [tutorials](https://github.com/HungerNet/HungerBridgePy/blob/main/docs/tutorials/README.md).
Upgrading from 1.x: [MIGRATING.md](https://github.com/HungerNet/HungerBridgePy/blob/main/MIGRATING.md).

## Quick start

1. On the server console create a token for a policy from `policies.yaml`:

   ```text
   /hb token create my-bot admin
   HungerBridge » Token created
     ✔ my-bot uses policy admin
     • Pickup URL  /pickup/<uuid>?passkey=<hex>
   ```

2. Redeem the single-use pickup and talk to the server:

```python
from hungerbridge import BridgeClient

client = BridgeClient.fromPickup("http://127.0.0.1:1913/pickup/<uuid>?passkey=<hex>")
print(client.credentials.token_id)           # store token_id and token_secret
# later:
client = BridgeClient("http://127.0.0.1:1913", token_id="my-bot", token_secret="<64 hex chars>")
client = BridgeClient.fromEnv()              # or from HB_URL, HB_TOKEN_ID and HB_TOKEN_SECRET

print(client.getServerMeta())                # platform, minecraft_version, bridge_version, port, protocol_version
print(client.getTPS("1m"), client.getMSPT(), client.getPlayers())
print(client.runCommand("list"))             # the command's output; not printed on the server console
client.log(message="example message", level="CUSTOMLEVEL", thread="CustomThread", logger="CustomLogger")
#  → [10:53:54] [CustomThread/CUSTOMLEVEL]: [CustomLogger] example message
```

The token id and secret are always two separate values; the constructor takes them as
keyword arguments and validates them (`ValueError` otherwise).

`AsyncBridgeClient` has the same methods for asyncio:

```python
async with AsyncBridgeClient.fromEnv() as client:
    tps, players = await asyncio.gather(client.getTPS(), client.getPlayers())
    async for event in client.streamEvents(["player_join"]):
        await client.messagePlayer(event.player, "Welcome!")
```

## Documentation

- **[Tutorials](https://github.com/HungerNet/HungerBridgePy/blob/main/docs/tutorials/README.md)**: 14 tutorials in
  three tracks (the basics, building bots, under the hood)
- **[Reference guides](https://github.com/HungerNet/HungerBridgePy/blob/main/docs/README.md)**: getting started, tokens and
  permissions, commands, metrics, players, logging, streaming, game events, releases, errors
- [Architecture](https://github.com/HungerNet/HungerBridgePy/blob/main/docs/architecture.md) (contributors)
- [Examples](https://github.com/HungerNet/HungerBridgePy/blob/main/examples/README.md): the programs of the tutorials

## API

| Method | Endpoint | Returns |
|---|---|---|
| `isOk()`, `getServerTime()`, `getPing()` | `GET /ping` | bool, epoch ms, RTT ms |
| `getTokenInfo()` | `GET /auth/check` | `token_id`, `policy_id`, `permissions`, `expiry`, limits, `usage` |
| `createToken(permissions, expires_in=None, *, name=None, rate_limit=None, request_id=None)` | `POST /auth/tokens` | `MintedToken`: `token_id`, `token_secret`, `permissions`, `expiry` |
| `listTokens()` | `GET /auth/tokens` | list of dicts |
| `updateToken(token_id, *, permissions=None, expires_in=None, name=None, rate_limit=None)` | `POST /auth/tokens/update` | dict, as in the list |
| `rotateToken(token_id=None, *, overlap=None)` | `POST /auth/tokens/rotate` | `MintedToken` with the new secret; by default for the client's own token |
| `revokeToken(token_id)`, `removeToken(token_id)` | `POST /auth/tokens/revoke`, `/auth/tokens/remove` | bool / |
| `getServerMeta()`, `getPlatform()`, `getMinecraftVersion()`, `getBridgeVersion()` | `GET /server/meta` | dict / str |
| `getStatus(unit='mib')` | `GET /server/status` | TPS, tick time, players and memory in one request |
| `getPlayers()`, `getPlayerCount()`, `getMaxPlayers()`, `getPlayerStats()` | `GET /players/list` | names, counts |
| `getPlayerInfo(player)` | `GET /players/info` | dict |
| `messagePlayer(player, message)`, `kickPlayer(player, reason=None)` | `POST /players/message`, `/players/kick` | |
| `banPlayer(player, reason=None, duration=None, *, uuid=None)`, `pardonPlayer(player)` | `POST /players/ban`, `/players/pardon` | dict / bool |
| `getWhitelist()`, `whitelistAdd(player, *, uuid=None)`, `whitelistRemove(player)`, `setWhitelist(enabled)` | `/players/whitelist` | dict / bool |
| `getHiddenPlayers()`, `hidePlayer(player, *, uuid=None)`, `showPlayer(player)` | `/players/hidden` | list / bool |
| `getTPS(window='current'\|'1m'\|'5m'\|'15m')`, `getTPSStats()` | `GET /world/tps` | float, `-1` if unavailable |
| `getMSPT()` | `GET /world/mspt` | float |
| `getWorldTime()`, `getWorldTimeInfo()`, `getWorldWeather()` | `GET /world/time`, `/world/weather` | tick of day / dict / `clear`/`rain`/`thunder` |
| `getLoadedChunks()`, `getLoadedEntities()` | `GET /world/chunks`, `/world/entities` | `total`, `world`, `world_nether`, `world_the_end`, … |
| `getUptime()`, `getCPUStats()`, `getMemoryStats(unit='mib')`, `getGCStats()`, `getThreadStats()`, `getNetworkStats()` | `GET /system/*` | |
| `runCommand(command, show_console=False)` | `POST /server/run` | output text |
| `broadcast(message, prefix=None)` | `POST /server/run` (`tellraw @a`) | |
| `log(message, level='INFO', thread=None, logger=None, normalize=False)` | `POST /server/log` | the logged text |
| `stopServer()` | `POST /server/stop` | |
| `streamLogs(history=None, *, timeout=None, reconnect=True)` | `GET /server/stream` | iterator of `LogEvent` |
| `openStream(*, on_event, on_history, on_close)` | `GET /server/stream` | `Stream` |
| `streamEvents(types=None, history=None, *, timeout=None, reconnect=True)` | `GET /server/events` | iterator of `GameEvent` |
| `openEventStream(types=None, *, on_event, on_history, on_close)` | `GET /server/events` | `EventStream` |
| `BridgeClient.fromPickup(url, **options)`, `redeemPickup(url)` | `GET /pickup/<id>` | client / `Credentials` |
| `BridgeClient.fromEnv(prefix="HB_", **options)` | | client |
| `client.rate_limit` | headers of the last answer | `RateLimit`: `limit`, `remaining`, `reset` (seconds), or `None` |
| `findRelease(minecraft_version, loader, *, version=None)` | Modrinth | `BridgeRelease` |

Constructor options: `max_retries` (after HTTP 429, default 2), `retry_backoff` (seconds),
`min_interval` (seconds between requests), `timeout` (seconds or `(connect, read)`, default
`(5, 30)`), `session`, `cache_seconds` (use the answers to reads again for that long, default 0 = off).

### Commands

`runCommand()` returns the command's feedback. It is captured directly by HungerBridge and
is **not** printed on the server console unless you ask for it:

```python
client.runCommand("seed")                       # returned, console stays quiet
client.runCommand("save-all", show_console=True)  # returned and shown on the console
```

A command the server thread does not run within 5 seconds raises `HungerBridgeError` with
`code == "command_timeout"` (HTTP 504).

### Logging

`log()` writes to the server log with any level, thread label and logger name (defaults:
`INFO`, `HungerBridge`, `HungerBridge`). Custom level names use letters, digits and `_`.
`normalize=True` makes the server reduce the message to plain text first: JSON text
components are flattened, formatting codes and chat decorations are removed:

```python
client.log("System chat: Hello", normalize=True)     # logs and returns "Hello"
```

### Game events and players

```python
for event in client.streamEvents(["player_join", "player_chat"]):
    if event.type == "player_join":
        client.messagePlayer(event.player, "Welcome!")
```

See [Game events](https://github.com/HungerNet/HungerBridgePy/blob/main/docs/events.md) and
[Players](https://github.com/HungerNet/HungerBridgePy/blob/main/docs/players.md). These, `getStatus()` and the limits in
`getTokenInfo()` need HungerBridge 5-alpha.10 or newer.

### Tokens for other programs

```python
token = client.createToken(["players.list"], timedelta(hours=1), name="reader")
reader = BridgeClient(client.base, token_id=token.token_id, token_secret=token.token_secret)

client.listTokens()                      # what it created
client.rotateToken(token.token_id)       # a new secret for reader
client.revokeToken(token.token_id)       # or removeToken()
client.rotateToken()                     # a new secret for client: store client.credentials
```

The new token can never do more than yours and stops working when yours does. A client can manage only its own token and
those that go back to it. `updateToken()`, `rate_limit=`, `request_id=`, `overlap=`, `client.rate_limit` and hidden players need HungerBridge
5-beta.2 or newer. The others need the permissions `tokens.create`, `tokens.list`, `tokens.rotate` and `tokens.revoke`, and HungerBridge 5-beta.1, see
[Tokens and permissions](https://github.com/HungerNet/HungerBridgePy/blob/main/docs/tokens-and-permissions.md#create-tokens-from-your-program).

### Log streaming

```python
for event in client.streamLogs(history=50):
    if event.logger == "CustomLogger":
        print(event.level, event.thread, event.message)
    print(event)                                  # the console line
```

Each `LogEvent` has `seq`, `time` (epoch ms), `level`, `thread`, `logger`, `message`,
`throwable` and `line` (`[HH:mm:ss] [thread/LEVEL]: [logger] message`, rendered by the
server, identical on every loader). `history=True` replays everything the server buffers
(1000 events). The iterator ends when nothing arrives for `timeout` seconds, raises the
error that ended the stream, and disconnects when you leave the loop.

Reconnects resume exactly: the stream sends `Last-Event-ID` and the server replays only the
events that were missed, so nothing is lost or duplicated. If the server can no longer
replay them (it restarted, or more than 1000 events passed), the stream logs a warning on
the `hungerbridge` logger and counts it in `stream.gaps`. Authentication, permission and
protocol errors end the stream instead of being retried.

For callbacks in a background thread:

```python
stream = client.openStream(on_event=print, on_history=lambda events: None, on_close=print)
stream.connect(history=20)
stream.waitUntilConnected(10)
...
stream.disconnect()
```

### Releases (Modrinth)

```python
from hungerbridge import findRelease

release = findRelease(minecraft_version="1.21.11", loader="paper")
print(release.version_number, release.filename, release.url, release.sha512, release.directory)   # /plugins
```

Releases are resolved only through [Modrinth](https://modrinth.com/project/hungerbridge),
by its loader and game-version metadata. Only releases of HungerBridge 5.x (the protocol
this client speaks) are offered. Unknown loaders or Minecraft versions raise `ValueError`
listing what is published; no compatible release raises `HungerBridgeNotFound`.

### Errors

All errors derive from `HungerBridgeError` (`.status`, `.code`, `.reason`, `.body`):
`HungerBridgeAuthError` (401; `reason` is `invalid_credentials`, `timestamp_out_of_range`,
`nonce_replay`, `token_revoked`, `token_expired`, `missing_credentials`),
`HungerBridgeForbidden` (403), `HungerBridgeNotFound` (404), `HungerBridgeRateLimit` (429,
`.retry_after`, `.rate_limit`), `HungerBridgeConnectionError` (unreachable/timeout) and
`HungerBridgeProtocolError` (the server speaks another protocol version, or sent invalid data).

Diagnostics (reconnects, gaps, retries) go to the standard `logging` logger `hungerbridge`.

## Protocol

Requests are signed with HMAC-SHA256 over `METHOD\npath\ntimestamp\nnonce\ncanonical_json_body`
(headers `X-Auth-Id`, `X-Auth-Timestamp`, `X-Auth-Nonce`, `X-Auth-Signature`). A request with a
query string (`history=` of the log stream) also signs that, with signature version 2, which needs
HungerBridge 5-alpha.7 or newer. The canonical JSON and query rules are in `hungerbridge/canonical.py`; `tests/data/protocol-vectors.json` holds golden
vectors shared with the Java server's tests. The full wire format is HungerBridge's
[ENDPOINTS.md](https://github.com/HungerNet/HungerBridge/blob/main/ENDPOINTS.md).

## Package layout

| Module | Responsibility |
|---|---|
| `client.py` | `BridgeClient`, `redeemPickup()` |
| `aio.py` | `AsyncBridgeClient` |
| `transport.py` | HTTP session, timeouts, throttling, 429 retry, protocol check, error mapping |
| `cache.py` | answers kept for `cache_seconds` |
| `auth.py` | `Credentials`, HMAC signing |
| `canonical.py` | canonical JSON + path normalization (wire format) |
| `stream.py` | SSE parser, `LogEvent`, `Stream` |
| `releases.py` | Modrinth release resolution (`findRelease`, `BridgeRelease`) |
| `exceptions.py`, `units.py`, `protocol.py` | errors, byte units, protocol constants |

## Development

```bash
pip install -e .[test]
pytest                                                    # unit + protocol tests (no server needed)
HB_PICKUP_URL=http://127.0.0.1:1913/pickup/<id>?passkey=<hex> pytest -m live tests/test_live.py
HB_MODRINTH=1 pytest -m modrinth                          # against the real Modrinth API
```

HungerBridge's `./gradlew :common:standaloneBridge` runs the real server HTTP stack without
Minecraft for the live suite.
