# 05 · Logging from your bot

This builds on [04](04-console-watcher.md): the log stream.

## What you will build

A maintenance bot that writes its own, clearly marked lines into the server log, relays a chat message as plain
text, and finds its lines again in the stream.

Code: [examples/05_bot_logging.py](../../../examples/05_bot_logging.py). Permissions: `server.log`, `server.stream`.

```text
[02:00:00] [HungerBridge/INFO]: [NightlyBot] starting nightly maintenance
[02:00:04] [Backups/BACKUP]: [NightlyBot] world saved
[02:00:05] [HungerBridge/INFO]: [NightlyBot] maintenance in 5 minutes
```

## Step 1: level, thread and logger

```python
client.log("starting nightly maintenance", logger="NightlyBot")
client.log("world saved", level="BACKUP", thread="Backups", logger="NightlyBot")
```

| Argument | Default | Where it appears |
| --- | --- | --- |
| `message` | required | the text |
| `level` | `"INFO"` | after the `/`. `WARN`, `ERROR` and so on, or a name of your own |
| `thread` | `"HungerBridge"` | before the `/` |
| `logger` | `"HungerBridge"` | in front of the message |

Always set `logger` to the name of your program. Whoever reads the log later will know where the line came
from, and your program can recognise its own lines.

## Step 2: clean up relayed messages

Text from a chat bridge or another server often brings decorations along. `normalize=True` removes them, and
`log()` returns what was really logged:

```python
client.log("System chat: maintenance in 5 minutes", normalize=True)    # 'maintenance in 5 minutes'
client.log("§6Hello §lworld", normalize=True)                          # 'Hello world'
```

## Step 3: read your lines back

```python
for event in client.streamLogs(history=50, timeout=5):
    if event.logger == "NightlyBot":
        print(event.level, event.thread, event.message)
```

The lines were written before the stream was opened, but `history=50` includes them.

## Complete program

```python
import bridge

LOGGER = "NightlyBot"


def main(client):
    client.log("starting nightly maintenance", logger=LOGGER)
    client.log("world saved", level="BACKUP", thread="Backups", logger=LOGGER)
    relayed = client.log("System chat: maintenance in 5 minutes", normalize=True, logger=LOGGER)
    print(f"relayed as {relayed!r}")

    mine = []
    for event in client.streamLogs(history=50, timeout=5):
        if event.logger == LOGGER:
            print(f"{event.level:<7} {event.thread:<13} {event.message}")
            mine.append(event)
        if len(mine) == 3:
            break
    return mine


if __name__ == "__main__":
    with bridge.connect() as client:
        main(client)
```

## How it works

- The line goes through the server's normal logging. It is on the console, in `logs/latest.log` and in the stream.
- Paper and NeoForge use their own layout on the console. In the stream, `event.line` is the same on every loader.
- Names are checked by the server. `level="not a level"` raises `HungerBridgeError` with status 400 and
  nothing is logged.
- A bot that reads the console **and** writes to it must skip its own lines, or it may answer itself forever.
  The community bot in [10](../bots/10-community-bot.md) does this with `event.logger`.

To send the output of Python's `logging` module to the server, see the handler in the
[Logging](../../logging.md#use-pythons-logging-module) guide.

## Next

Track 2: [06 · Watchdog](../bots/06-watchdog.md).
