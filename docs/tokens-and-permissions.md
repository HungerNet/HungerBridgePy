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
pickup was used or has expired. The passkey is sent as a header, so it isn't in the access log of a proxy, and it is
in no error message (HungerBridge before 5-alpha.7 still needs it in the URL).

## Store the token

`client.credentials` (and what `redeemPickup()` returns) is a `Credentials` object with `token_id` and
`token_secret`. Its `repr()` leaves the secret out, so it is safe to log.

Keep the secret out of your code and your repository. Environment variables or a file that only
you can read are fine:

```bash
export HB_URL=http://127.0.0.1:1913 HB_TOKEN_ID=my-bot HB_TOKEN_SECRET=<64 hex characters>
```

```python
client = BridgeClient.fromEnv()           # with the options of the constructor: fromEnv(max_retries=5)
lobby = BridgeClient.fromEnv("LOBBY_")    # LOBBY_URL, LOBBY_TOKEN_ID and LOBBY_TOKEN_SECRET
```

A missing variable is a `ValueError` that names it.

[Tutorial 01](tutorials/basics/01-first-script.md) stores the token in a file.

## Manage tokens

On the server console:

| Command | Effect |
| --- | --- |
| `/hb token list` | every token with its policy and expiry |
| `/hb token rotate <id> [overlapSeconds]` | a new secret, as a new pickup URL. The old secret stops working, at once or after the overlap |
| `/hb token revoke <id>` | the token stops working, open streams end |
| `/hb token remove <id>` | deletes the token |

`rotate` and `revoke` also revoke the tokens that this one [created](#create-tokens-from-your-program) (not a `rotate` with an overlap), and `remove` deletes them.

Give every program its own token. You can then revoke one without breaking the others, and
HungerBridge's audit log shows which program did what.

`client.getTokenInfo()` tells you what your token may do:

```python
client.getTokenInfo()
# {'token_id': 'my-bot', 'policy_id': 'default', 'permissions': ['server.ping', ...], 'expiry': 0,
#  'allowed_ips': None, 'rate_limit': {'burst': 10, 'rps': 5}, 'allowed_commands': None,
#  'usage': {'last_used': 1798380300, 'requests': 42, 'limited': 0}, 'created_tokens': None}
```

`expiry` is a unix timestamp in seconds, `0` means never. The next three are the token's limits (HungerBridge 5-alpha.10
and newer), `None` means no limit. `usage` counts its requests, and those that were over the rate limit (`limited`). `created_tokens` is for tokens with
`tokens.create`: how many they can create (`max`), and the rate limit that each of these can have. Both need HungerBridge 5-beta.2. This call
needs no permission.

## Create tokens from your program

A token with the permission `tokens.create` can create others, without the server console (HungerBridge 5-beta.1 and
newer):

```python
from datetime import timedelta

token = client.createToken(["players.list", "world.tps"], timedelta(hours=1), name="dashboard")
token
# MintedToken(token_id='3f9d...', permissions=('players.list', 'world.tps'), expiry=1798383900)

reader = BridgeClient(client.base, token_id=token.token_id, token_secret=token.token_secret)
```

A new token can never do more than the one that created it:

- It gets only permissions that yours has. For a wildcard yours needs the same wildcard, or `*`.
- It has the same policy, so `allowed-ips` and `allowed-commands` apply to it, and it loses what you take out of the policy later.
- It can't expire after yours. Without `expires_in` it lasts a day, or as long as yours if that is less. `0` means never.
- It shares your token's rate limit, unless the policy [says otherwise](#many-tokens).
- It stops working when yours is revoked, removed or rotated without an overlap.

At most 100 of them can be in use for one token from the console, including those that they create themselves, unless the policy says otherwise. Give
`tokens.create` only to programs that need it. [Tutorial 13](tutorials/internals/13-tokens-for-other-programs.md) builds a script around it.

If the connection breaks, you can't know whether there is a token now. Give the call a `request_id`, a new one per token, and repeat it as it was: for a
day you get the same token, not another one (HungerBridge 5-beta.2 and newer).

```python
request_id = uuid.uuid4().hex
for attempt in range(3):
    try:
        token = client.createToken(["players.list"], timedelta(days=30), request_id=request_id)
        break
    except HungerBridgeConnectionError:
        time.sleep(2)
```

### Many tokens

For a program that gives tokens to many people, the policy can set other limits for the tokens it creates (HungerBridge 5-beta.2 and newer):

```yaml
  - id: issuer
    permissions: ["tokens.create", "tokens.list", "tokens.rotate", "tokens.revoke", "players.list"]
    allowed-ips: [203.0.113.8]                 # only the program itself can create tokens
    created-tokens:
      max: 500                                 # up to 5000
      rate-limit: {burst: 20, rps: 5}          # for each of them, instead of a shared one
      allowed-ips: [0.0.0.0/0, "::/0"]         # they work from anywhere
```

```python
client.createToken(["players.list"], rate_limit={"burst": 4, "rps": 1})    # a lower limit than the policy's
```

### Manage them

```python
client.listTokens()
# [{'token_id': '3f9d...', 'name': 'dashboard', 'created_by': 'my-bot', 'created_at': 1798380300, 'expiry': 1798383900,
#   'status': 'active', 'permissions': ['players.list', 'world.tps'], 'rate_limit': {'burst': 10, 'rps': 5},
#   'usage': {'last_used': 1798380999, 'requests': 42, 'limited': 0}}]

client.updateToken(token.token_id, permissions=["players.list"], expires_in=timedelta(days=7))   # the secret stays
new = client.rotateToken(token.token_id)    # a new secret, with the same permissions and expiry
client.revokeToken(token.token_id)          # ends the token
client.removeToken(token.token_id)          # ends and deletes it

client.rotateToken()                        # a new secret for the client's own token ...
store(client.credentials)                   # ... which you have to save at once
```

`rotateToken()` ends the old secret at once, and the tokens created with it. For a planned change, let it work a little longer: `rotateToken(overlap=600)`.
Both secrets work for 10 minutes then, and the created tokens stay. `updateToken()` and `overlap=` need HungerBridge 5-beta.2.

This works for the client's own token (but `updateToken()` doesn't) and for those that go back to it. Any other id raises `HungerBridgeNotFound`, also with `"*"`;
use `/hb token` on the console for them. A lost answer to `rotateToken()` for your own token, without an overlap, means that nobody has the new secret, and
only the console helps. [Tutorial 14](tutorials/internals/14-managing-tokens.md) builds a tool with these methods.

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
> `server.stop` (HungerBridge 5-alpha.8 and newer), `players.*` only reads, and `tokens.*` only lists; list the others by name.
> What it reads includes where a player is (`players.info`), and `events.*` includes the chat. `server.stream` is
> the whole console, with the chat and the IP addresses of the players.

A policy can also limit its tokens (HungerBridge 5-alpha.10 and newer):

```yaml
  - id: discord-bot
    permissions: ["server.run", "server.status", "events.read"]
    allowed-ips: [203.0.113.7]                # may connect from here only
    rate-limit: {burst: 30, rps: 10}          # instead of the default in security.yaml
    allowed-commands: [list, say, whitelist]  # what runCommand() may run
```

`broadcast()` uses the command `tellraw`. What to keep in mind when you allow commands is in HungerBridge's
[ENDPOINTS.md](https://github.com/HungerNet/HungerBridge/blob/main/ENDPOINTS.md).

## Which method needs what

| Permission | Methods |
| --- | --- |
| none | `getTokenInfo()`, `redeemPickup()`, `BridgeClient.fromPickup()` |
| `tokens.create` | `createToken()`, `updateToken()` |
| `tokens.list` | `listTokens()` |
| `tokens.rotate` | `rotateToken()` |
| `tokens.revoke` | `revokeToken()`, `removeToken()` |
| `server.ping` | `isOk()`, `getServerTime()`, `getPing()` |
| `server.meta` | `getServerMeta()`, `getPlatform()`, `getMinecraftVersion()`, `getBridgeVersion()` |
| `server.status.basic` or `server.status` | `getStatus()`; without the players' names for the former |
| `server.run` | `runCommand()`, `broadcast()` |
| `server.stop` | `stopServer()` |
| `server.log` | `log()` |
| `server.stream` | `streamLogs()`, `openStream()` |
| `events.read` | `streamEvents()`, `openEventStream()` |
| `events.chat`, `events.audit` | the events `player_chat`; `command_executed` and `player_action` |
| `players.list` | `getPlayers()`, `getPlayerCount()`, `getMaxPlayers()`, `getPlayerStats()` |
| `players.info.basic` or `players.info` | `getPlayerInfo()`; without the place for the former |
| `players.message` | `messagePlayer()` |
| `players.kick` | `kickPlayer()` |
| `players.ban` | `banPlayer()`, `pardonPlayer()` |
| `players.whitelist.read` or `players.whitelist` | `getWhitelist()` |
| `players.hidden` | `getHiddenPlayers()`, and to see hidden players |
| `players.hide` | `hidePlayer()`, `showPlayer()` |
| `players.whitelist` | `whitelistAdd()`, `whitelistRemove()`, `setWhitelist()` |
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

A missing permission raises `HungerBridgeForbidden`. The nodes `.basic` and `.read`, and those for hidden players, need HungerBridge 5-beta.2.
