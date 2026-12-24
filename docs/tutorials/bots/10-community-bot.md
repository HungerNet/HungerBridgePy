# 10 · Capstone: community bot

This brings everything together: commands (02), metrics (03), the stream (04), logging (05) and errors (06).

## What you will build

A bot that runs next to your server for as long as you like. It

- welcomes players when they join,
- answers `!tps` and `!players` in the chat,
- writes to the server log when the server starts or stops lagging,
- survives restarts of the server.

Code: [examples/community_bot.py](../../../examples/community_bot.py). Permissions: `server.stream`, `server.log`,
`players.list`, `world.tps` and `server.run`, which the chat messages need.

```text
Steve joined the game
[Bot] Welcome, Steve!
<Steve> !tps
[Bot] TPS: 19.9
```

## Step 1: a table of commands

```python
self.commands = {"tps": self.tps, "players": self.players}
```

Every player can use these, so the bot looks the word up in a table. It never passes what a player typed to
`runCommand()`. A new command is a new method and one more entry.

## Step 2: understand the chat

A chat message is in the log as `<Steve> !tps`. If the message isn't signed, `[Not Secure]` comes first:

```python
CHAT = re.compile(r"(?:\[Not Secure] )?<(\w+)> !(\w+)")
```

A chat plugin may change this format. In that case look at your console and adapt the pattern.

## Step 3: errors must not end the bot

When the server restarts, the stream reconnects by itself, but the bot's own requests fail for a moment. `attempt()`
logs such an error, and the bot goes on with the next event:

```python
try:
    action(*args)
except HungerBridgeError as error:
    log.warning("%s failed: %s", action.__name__, error)
```

A revoked token still ends the bot, because then the stream itself raises an error out of `run()`.

## Step 4: two things at once

The stream needs the main thread, so the lag monitor gets its own. An `Event` is better than `time.sleep()` here, because
the thread stops at once when the bot does:

```python
while not self.stopping.wait(interval):
    self.attempt(self.checkLag)
```

## Complete program

```python
import logging
import re
import threading

import bridge
from hungerbridge import HungerBridgeError

LOGGER = "CommunityBot"
JOIN = re.compile(r"(\w+) joined the game")
CHAT = re.compile(r"(?:\[Not Secure] )?<(\w+)> !(\w+)")

log = logging.getLogger("community_bot")


class CommunityBot:
    def __init__(self, client):
        self.client = client
        self.lagging = False
        self.stopping = threading.Event()
        self.commands = {"tps": self.tps, "players": self.players}

    # -- chat commands

    def tps(self):
        return f"TPS: {self.client.getTPS('1m')}"

    def players(self):
        stats = self.client.getPlayerStats()
        return f"{stats['count']}/{stats['max']} online: {', '.join(stats['players'])}"

    # -- console events

    def handle(self, event):
        if event.logger == LOGGER:
            return
        joined = JOIN.fullmatch(event.message)
        chat = CHAT.fullmatch(event.message)
        if joined:
            self.say(f"Welcome, {joined.group(1)}!")
        elif chat and chat.group(2) in self.commands:
            self.say(self.commands[chat.group(2)]())

    def say(self, message):
        self.client.broadcast(message, prefix="[Bot] ")

    # -- lag monitor

    def checkLag(self):
        tps = self.client.getTPS("1m")
        lagging = 0 <= tps < 15
        if lagging != self.lagging:
            self.lagging = lagging
            self.client.log(f"TPS is {tps}", level="WARN" if lagging else "INFO", logger=LOGGER)

    def monitor(self, interval):
        while not self.stopping.wait(interval):
            self.attempt(self.checkLag)

    # -- running

    def attempt(self, action, *args):
        """One failed request (a restart, a timeout) must not stop the bot."""
        try:
            action(*args)
        except HungerBridgeError as error:
            log.warning("%s failed: %s", action.__name__, error)

    def run(self, timeout=None, interval=30):
        threading.Thread(target=self.monitor, args=(interval,), daemon=True).start()
        try:
            for event in self.client.streamLogs(timeout=timeout):
                self.attempt(self.handle, event)
        finally:
            self.stopping.set()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s: %(message)s")
    with bridge.connect(max_retries=5, min_interval=0.2) as client:
        try:
            CommunityBot(client).run()
        except KeyboardInterrupt:
            pass
```

## How it works

```
main thread      streamLogs() ──► handle(event) ──► say()       ──► broadcast()
monitor thread   every 30 s   ──► checkLag()    ──► only on change ──► log()
```

- `handle()` skips events of the logger `CommunityBot`. These are the bot's own lines.
- `connect(max_retries=5, min_interval=0.2)` keeps the bot below the server's rate limit, even if ten players join
  at once. Both threads share the client and therefore this limit.
- After a short interruption, the stream replays what it missed. A player who joined in that time is still welcomed.
- `broadcast()` encodes the text, so a name or message with quotes can't break out of the command.

To keep it running after you log out, use a service manager. A minimal unit for systemd:

```ini
[Unit]
Description=Minecraft community bot
After=network-online.target

[Service]
WorkingDirectory=/home/me/bots
ExecStart=/usr/bin/python3 community_bot.py
Restart=on-failure
RestartSec=30
User=me

[Install]
WantedBy=multi-user.target
```

## Where to go from here

- `!help` that lists `self.commands`, or a reply that only the player sees with `tellraw`.
- An answer limit per player, so that nobody can make the bot fill the chat.
- A bridge to Discord, with the event loop from [08](08-going-async.md).

## Next

Track 3: [11 · Testing your bot](../internals/11-testing-your-bot.md).
