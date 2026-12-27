# Log streaming

HungerBridge streams everything that is written to the server log. (For joins, chat, deaths and the like,
[game events](events.md) are easier to use.) There are two ways to read it:

| | `streamLogs()` | `openStream()` |
| --- | --- | --- |
| Shape | an iterator | callbacks |
| Runs | in your thread, the loop blocks | in a background thread |
| Good for | scripts, a bot that only reacts to the console | programs that do other things too |

## Iterate

```python
for event in client.streamLogs(history=50):
    print(event)
```

`streamLogs(history=None, *, timeout=None, reconnect=True)`

| Argument | Meaning |
| --- | --- |
| `history` | first replay the last N events. `True`: everything the server still has (up to 1000) |
| `timeout` | end the loop after this many seconds without an event. `None`: never |
| `reconnect` | reconnect when the connection drops |

Leaving the loop closes the connection.

**An unreachable server is not an error here.** With `reconnect=True` the stream keeps trying in the
background: without a `timeout` the loop waits, and with one it simply ends. If your program must know,
call `client.isOk()` first or pass `reconnect=False`, which raises `HungerBridgeConnectionError`.

## Events

Each item is a `LogEvent`:

| Field | Example |
| --- | --- |
| `level` | `'INFO'` |
| `thread` | `'Server thread'` |
| `logger` | `'net.minecraft.server.MinecraftServer'` |
| `message` | `'Steve joined the game'` |
| `throwable` | the stack trace, or `None` |
| `time` | `1763650434123`, epoch milliseconds |
| `line` | `'[10:53:54] [Server thread/INFO]: Steve joined the game'`, also `str(event)` |
| `seq`, `epoch`, `id` | the position in the stream; `epoch` changes when the server restarts |

`line` looks the same on every loader and contains no colour codes. The logger is left out of it for
Minecraft's own messages, and a stack trace follows on the next lines.

Match on fields, not on the line. `event.message` can't be confused by the time or the thread, and a
full match can't be fooled by a player who types the same words in chat:

```python
import re

JOIN = re.compile(r"(\w+) joined the game")

for event in client.streamLogs():
    match = JOIN.fullmatch(event.message)    # chat is "<Steve> Alex joined the game", which doesn't match
    if match:
        print(f"hello {match.group(1)}")
```

## Callbacks

```python
stream = client.openStream(on_event=print, on_close=lambda error: print(f"closed: {error}"))
stream.connect(history=20)
...
stream.disconnect()
```

| Callback | Called with |
| --- | --- |
| `on_event` | every `LogEvent` |
| `on_history` | the list of events that `connect(history=...)` asked for, once. Without it they go to `on_event` |
| `on_close` | the error that ended the stream, or `None` after `disconnect()` |

Callbacks run on the stream's thread, one after the other. Keep them short: while one runs, no further
events are read, and the server disconnects a client that falls too far behind. Hand slow work to a
queue, as in [tutorial 07](tutorials/bots/07-error-relay.md). An exception in a callback is logged and
doesn't stop the stream.

The thread is a daemon thread: it doesn't keep your program running.

`Stream` members:

| Member | Description |
| --- | --- |
| `connect(history=None, *, reconnect=True, reconnect_delay=1.0, max_reconnect_delay=30.0)` | start the thread; returns the stream. Does nothing while it runs |
| `disconnect(timeout=5.0)` | stop it. A later `connect()` continues after the last event |
| `waitUntilConnected(timeout=None)` | `True` once connected and replayed, `False` after `timeout` seconds. Always pass a timeout: it doesn't notice when the stream has given up |
| `isConnected()` | `True` while the thread runs, also while it waits to reconnect |
| `last_error` | why the last connection ended, or `None` |
| `gaps` | how many times events were lost |
| `last_event_id`, `epoch` | the position in the stream |

## Reconnects

When the connection drops, the stream reconnects after 1, 2, 4, ... up to 30 seconds and tells the server
the last event it has seen. The server replays exactly what was missed, so nothing is lost or repeated.

There are two limits. The server keeps the last 1000 events (fewer if they are very large) and forgets
them when it restarts. If events are gone for good, the stream logs a warning and adds one to `gaps`.

Some errors end the stream, because trying again can't help: `HungerBridgeAuthError` (for example a
revoked token), `HungerBridgeForbidden`, `HungerBridgeNotFound` and `HungerBridgeProtocolError`.
`streamLogs()` raises them, `openStream()` passes them to `on_close`.

A token can have 16 streams at the same time.

## Slow programs

While the loop over `streamLogs()` or `streamEvents()` is busy, new events wait in memory. There is room for
64 million characters, which is about 50,000 ordinary log lines. A program that falls further behind loses the
oldest events: a warning in the log of `hungerbridge` says how many, at most once a minute. Hand slow work to
another thread if that happens.

## Async

`AsyncBridgeClient` has both streams for `async for`:

```python
async for event in client.streamLogs(history=20):
    print(event.line)
```

Leaving the loop or cancelling the task disconnects. See [tutorial 08](tutorials/bots/08-going-async.md).
