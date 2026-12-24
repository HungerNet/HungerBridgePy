# Players

Look up, message, kick and ban players, and manage the whitelist. This needs HungerBridge 5-alpha.10 or newer.

```python
client.getPlayerInfo("Steve")
# {'name': 'Steve', 'uuid': '8667ba71-...', 'online': True, 'op': False, 'whitelisted': True, 'ban': None,
#  'gamemode': 'survival', 'world': 'world', 'x': 12.5, 'y': 64.0, 'z': -3.1, 'health': 20.0, 'food': 18,
#  'level': 7, 'ping_ms': 42}

client.messagePlayer("Steve", "The server restarts in 5 minutes")
client.kickPlayer("Steve", "Restarting")
```

A player is a name, in any case, or a UUID. On a server in offline mode, `Steve` and `steve` can be two players: then the
exact name counts (HungerBridge 5-alpha.11 and newer). `messagePlayer()` and `kickPlayer()` need a player who is online.
For anyone else the fields of `getPlayerInfo()` from `gamemode` on are `None`.

## Bans

```python
from datetime import timedelta

client.banPlayer("Steve", "Spam", timedelta(days=1))   # or seconds; without a duration forever
# {'changed': True, 'player': {'name': 'Steve', 'uuid': '...'}, 'expires': 1763736834}
client.pardonPlayer("Steve")                           # True, or False if there was no ban
```

`changed` is `False` if the player was banned already. That ban stays as it is, with its reason and end. To
replace it, call `pardonPlayer()` first.

## Whitelist

```python
client.getWhitelist()            # {'enabled': True, 'players': [{'name': 'Steve', 'uuid': '...'}]}
client.whitelistAdd("Alex")      # True, or False if Alex was on it already
client.whitelistRemove("Alex")
client.setWhitelist(True)        # on or off
```

If `enforce-whitelist` is on in `server.properties`, removing a player and turning the whitelist on disconnect
everyone online who isn't on it, on Paper except operators.

## Players the server doesn't know

```python
from hungerbridge import HungerBridgePlayerNotFound

try:
    client.kickPlayer("Steve")
except HungerBridgePlayerNotFound as error:
    print(error.code)            # 'player_not_online' or 'player_not_found'
```

HungerBridge finds offline players who have joined before, are banned or are on the whitelist. It doesn't ask Mojang.
To ban or whitelist somebody who never joined, give the UUID too:

```python
client.whitelistAdd("Alex", uuid="ec561538-f3fd-461d-aff5-086b22154bce")
```

Paper keeps only the UUID of such a player on its whitelist: `name` is `None` there, and `whitelistRemove()` needs the UUID.

## Reference

| Method | Returns | Permission |
| --- | --- | --- |
| `getPlayerInfo(player)` | a dict, see above | `players.info` |
| `messagePlayer(player, message)` | `None` | `players.message` |
| `kickPlayer(player, reason=None)` | the player, `name` and `uuid` | `players.kick` |
| `banPlayer(player, reason=None, duration=None, *, uuid=None)` | `changed`, `player`, `expires` (epoch seconds, 0 = never) | `players.ban` |
| `pardonPlayer(player)` | `True` if there was a ban | `players.ban` |
| `getWhitelist()` | `enabled`, `players` | `players.whitelist` |
| `whitelistAdd(player, *, uuid=None)`, `whitelistRemove(player)`, `setWhitelist(enabled)` | `True` if it changed something | `players.whitelist` |

`message` and `reason` are plain text of at most 256 characters, so text from other people can't run commands in them. But
the server writes the reason of a kick to its console: a newline in it can add a line there that looks like others.

The policy must list the permissions that change something by name: `players.*` doesn't include them.
