# Game events

What happens in the game, without searching the console for it. This needs HungerBridge 5-alpha.10 or newer.

```python
for event in client.streamEvents(["player_join", "player_leave"]):
    if event.type == "player_join":
        print(f"hello {event.player}, {event.data['online']} online")
    else:
        print(f"{event.player} left: {event.data['reason']}")
```

`streamEvents(types=None, history=None, *, timeout=None, reconnect=True)` and
`openEventStream(types=None, *, on_event, on_history, on_close)` work like `streamLogs()` and `openStream()`, including
history, reconnects and what ends them: see [Log streaming](streaming.md). `types` selects the events; without it you
get all that the token may see.

## Events

A `GameEvent` has `type`, `time` (epoch milliseconds), `player` (the name of the player it is about, or `None`), `data` (all
fields the server sent) and `seq`, `epoch` and `id` (the position in the stream).

| Type | Fields in `data` |
| --- | --- |
| `server_started` | `platform`, `minecraft_version` |
| `server_stopping` | `reason`: `api` (`stopServer()`) or `unknown` |
| `player_join` | `player`, `online` |
| `player_leave` | `player`, `online`, `reason`: `quit`, `kick`, `ban`, `timeout`, `unknown` |
| `player_chat` | `player`, `message` |
| `player_death` | `player`, `message` (or `None`), `killer` (a player or `None`) |
| `player_advancement` | `player`, `advancement`, `title` |
| `tps_alert` | `state`: `degraded` or `recovered`, `tps_1m`, `threshold` |
| `command_executed` | `token_id`, `command` |
| `player_action` | `token_id`, `action`, `player`, `changed` |

`data["player"]` and `killer` are dicts with `name` and `uuid`. Newer servers may send more types: ignore those you don't know.

The token needs `events.read`. `player_chat` needs `events.chat` too, and `command_executed` and `player_action` need
`events.audit`. Asking for a type the token may not see raises `HungerBridgeForbidden`.
