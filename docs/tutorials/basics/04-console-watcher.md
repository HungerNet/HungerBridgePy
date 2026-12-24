# 04 · Console watcher

This builds on [01](01-first-script.md). Until now your scripts asked the server; now the server tells you.

## What you will build

A program that follows the console, notes who joins and leaves, and prints warnings and errors.

Code: [examples/04_console_watcher.py](../../../examples/04_console_watcher.py). Permission: `server.stream`.

```text
Steve joined, online now: Steve
Alex joined, online now: Alex, Steve
[14:03:11] [Server thread/WARN]: Can't keep up! Is the server overloaded? Running 2034ms or 40 ticks behind
Steve left, online now: Alex
```

## Step 1: follow the console

```python
for event in client.streamLogs(history=20):
    print(event)
```

The loop first prints the last 20 lines and then waits for new ones. Each arrives the moment the server
logs it. The loop runs until you leave it, or press Ctrl+C.

## Step 2: use the parts

An event isn't just text. `print(event)` shows the line, but you also have:

```python
event.level      # 'INFO'
event.logger     # 'net.minecraft.server.MinecraftServer'
event.thread     # 'Server thread'
event.message    # 'Steve joined the game'
```

So `event.level == "WARN"` finds warnings, without catching a chat message that contains the word.

## Step 3: match the whole message

This looks right, but any player can trick it:

```python
if "joined the game" in event.line:    # also true for: <Steve> Herobrine joined the game
```

Chat is in the log too, always with the player's name in front. A pattern that has to match the **whole**
message isn't fooled:

```python
PLAYER = re.compile(r"(\w+) (joined|left) the game")
match = PLAYER.fullmatch(event.message)
```

## Complete program

```python
import re

import bridge

PLAYER = re.compile(r"(\w+) (joined|left) the game")
PROBLEMS = {"WARN", "ERROR", "FATAL"}


def main(client, history=50, timeout=None):
    online = set()
    for event in client.streamLogs(history=history, timeout=timeout):
        match = PLAYER.fullmatch(event.message)
        if match:
            name, action = match.groups()
            if action == "joined":
                online.add(name)
            else:
                online.discard(name)
            print(f"{name} {action}, online now: {', '.join(sorted(online)) or 'nobody'}")
        elif event.level in PROBLEMS:
            print(event.line)
    return online


if __name__ == "__main__":
    with bridge.connect() as client:
        try:
            main(client)
        except KeyboardInterrupt:
            pass
```

## How it works

- The set `online` knows only what the stream has shown since the start of the history. For the real list, call
  `client.getPlayers()`.
- `history=True` replays everything the server still has, up to 1000 events.
- `timeout=60` would end the loop after a minute without any event. That is useful in scripts that should finish.
- Restart your server while the program runs: it stays in the loop, reconnects and goes on. After a short
  network problem, the server replays exactly the events you missed.
- It also keeps trying if the server is off when you start, and says nothing about it. To see it, turn on
  Python's logging with `logging.basicConfig(level=logging.INFO)`.

More in the [Log streaming](../../streaming.md) guide.

## Next

[05 · Logging from your bot](05-bot-logging.md): write to the console yourself.
