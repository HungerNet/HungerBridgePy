# Tokens and permissions

A token is an id (`my-bot`) and a secret (64 hex characters). The secret signs your requests and is
never sent. What a token may do is decided by its **policy** on the server.

## Pickups

`/hb token create <id> <policy> [expirySeconds]` on the server console prints a pickup URL instead of
the secret, so the secret never appears on the console. The URL works once, for 5 minutes.

```python
from hungerbridge import BridgeClient, redeemPickup

client = BridgeClient.fromPickup(pickup_url, max_retries=5)    # a client for the new token
credentials = redeemPickup(pickup_url)                         # or only the token
```

Both raise `ValueError` for something that isn't a full pickup URL, and `HungerBridgeNotFound` if the
pickup was used or has expired.

## Store the token

`client.credentials` (and what `redeemPickup()` returns) is a `Credentials` object with `token_id` and
`token_secret`. Its `repr()` leaves the secret out, so it is safe to log.

Keep the secret out of your code and your repository. Environment variables or a file that only
you can read are fine:

```python
import os

client = BridgeClient(
    os.environ["HB_URL"],
    token_id=os.environ["HB_TOKEN_ID"],
    token_secret=os.environ["HB_TOKEN_SECRET"],
)
```

[Tutorial 01](tutorials/basics/01-first-script.md) stores the token in a file.

## Manage tokens

On the server console:

| Command | Effect |
| --- | --- |
| `/hb token list` | every token with its policy and expiry |
| `/hb token rotate <id>` | a new secret, as a new pickup URL. The old secret stops working |
| `/hb token revoke <id>` | the token stops working, open streams end |
| `/hb token remove <id>` | deletes the token |

Give every program its own token. You can then revoke one without breaking the others, and
HungerBridge's audit log shows which program did what.

`client.getTokenInfo()` tells you what your token may do:

```python
client.getTokenInfo()
# {'token_id': 'my-bot', 'policy_id': 'default', 'permissions': ['server.ping', ...], 'expiry': 0}
```

`expiry` is a unix timestamp in seconds, `0` means never. This call needs no permission.

## Policies

Policies are in HungerBridge's `policies.yaml` (`plugins/HungerBridge/` or `config/HungerBridge/`).
Run `/hb reload` after a change.

```yaml
policies:
  - id: default                 # ships with HungerBridge
    default-expiry: 0
    permissions: ["server.ping", "server.meta", "players.list", "world.*", "system.*"]

  - id: bot                     # everything except running commands and stopping the server
    default-expiry: 0
    permissions: ["server.*", "players.list", "world.*", "system.*"]

  - id: admin                   # everything
    default-expiry: 0
    permissions: ["*"]
```

> **`server.run` is full control of the server.** It can run `op` and `stop`, whatever else the policy
> says. Give it only to programs that need it. `server.*` includes neither `server.run` nor
> `server.stop` (HungerBridge 5-alpha.8 and newer); list them by name.

## Which method needs what

| Permission | Methods |
| --- | --- |
| none | `getTokenInfo()`, `redeemPickup()`, `BridgeClient.fromPickup()` |
| `server.ping` | `isOk()`, `getServerTime()`, `getPing()` |
| `server.meta` | `getServerMeta()`, `getPlatform()`, `getMinecraftVersion()`, `getBridgeVersion()` |
| `server.run` | `runCommand()`, `broadcast()` |
| `server.stop` | `stopServer()` |
| `server.log` | `log()` |
| `server.stream` | `streamLogs()`, `openStream()` |
| `players.list` | `getPlayers()`, `getPlayerCount()`, `getMaxPlayers()`, `getPlayerStats()` |
| `world.tps` | `getTPS()`, `getTPSStats()` |
| `world.mspt` | `getMSPT()` |
| `world.time` | `getWorldTime()`, `getWorldTimeInfo()` |
| `world.weather` | `getWorldWeather()` |
| `world.chunks` | `getLoadedChunks()` |
| `world.entities` | `getLoadedEntities()` |
| `system.uptime` | `getUptime()` |
| `system.cpu` | `getCPUStats()` |
| `system.memory` | `getMemoryStats()` |
| `system.gc` | `getGCStats()` |
| `system.threads` | `getThreadStats()` |
| `system.network` | `getNetworkStats()` |

A missing permission raises `HungerBridgeForbidden`.
