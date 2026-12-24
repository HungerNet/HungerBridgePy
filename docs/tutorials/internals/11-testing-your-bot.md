# 11 · Testing your bot

This builds on [10](../bots/10-community-bot.md): the community bot.

## What you will build

Tests that check the bot in less than a second, without a Minecraft server.

Code: [examples/test_community_bot.py](../../../examples/test_community_bot.py). It needs `pip install pytest`.

```text
$ pytest -q test_community_bot.py
........                                                                 [100%]
```

## Step 1: a fake client

The bot gets its client from outside: `CommunityBot(client)`. A test can therefore pass something else.
`create_autospec()` makes an object with the same methods as a `BridgeClient`:

```python
from unittest.mock import create_autospec
from hungerbridge import BridgeClient

client = create_autospec(BridgeClient, instance=True)
client.getTPS.return_value = 20.0
```

A plain `Mock()` accepts everything. This one knows the real methods and their parameters: `client.getTps()` or
`client.broadcast("hi", colour="red")` fail in the test just as they would in reality.

## Step 2: make events

`LogEvent` is an ordinary dataclass, so you can create the events you need:

```python
bot.handle(event("<Steve> !tps"))
client.broadcast.assert_called_once_with("TPS: 20.0", prefix="[Bot] ")
```

`event()` is a small helper in the test file that fills in the fields the bot doesn't look at.

## Step 3: test what must not happen

The interesting cases are the ones the bot should ignore: a player who writes "Alex joined the game" in the chat, a
command that doesn't exist, and the bot's own lines.

## Step 4: test failures

`side_effect` makes a method raise an error. Here the first message fails, as it would during a restart, and the
second one has to work:

```python
client.broadcast.side_effect = [HungerBridgeConnectionError("restarting"), ""]
```

## Complete program

```python
from unittest.mock import create_autospec

import pytest

from community_bot import LOGGER, CommunityBot
from hungerbridge import BridgeClient, HungerBridgeConnectionError, LogEvent


def event(message, logger="net.minecraft.server.MinecraftServer", level="INFO"):
    line = f"[12:00:00] [Server thread/{level}]: {message}"
    return LogEvent(seq=1, time=1_700_000_000_000, level=level, thread="Server thread", logger=logger,
                    message=message, line=line, epoch="test")


@pytest.fixture
def client():
    client = create_autospec(BridgeClient, instance=True)
    client.getTPS.return_value = 20.0
    client.getPlayerStats.return_value = {"count": 2, "max": 20, "players": ["Steve", "Alex"]}
    return client


@pytest.mark.parametrize("message, answer", [
    ("Steve joined the game", "Welcome, Steve!"),
    ("<Steve> !tps", "TPS: 20.0"),
    ("[Not Secure] <Steve> !players", "2/20 online: Steve, Alex"),
])
def test_answers(client, message, answer):
    CommunityBot(client).handle(event(message))
    client.broadcast.assert_called_once_with(answer, prefix="[Bot] ")


@pytest.mark.parametrize("message, logger", [
    ("<Steve> Alex joined the game", "net.minecraft.server.MinecraftServer"),    # said in chat, didn't happen
    ("<Steve> !stop", "net.minecraft.server.MinecraftServer"),                   # not one of the bot's commands
    ("Steve joined the game", LOGGER),                                           # the bot's own line
])
def test_ignores(client, message, logger):
    CommunityBot(client).handle(event(message, logger))
    client.broadcast.assert_not_called()


def test_lag_is_logged_once(client):
    bot = CommunityBot(client)
    for tps in (20.0, 12.0, 11.0, 19.0, -1):
        client.getTPS.return_value = tps
        bot.checkLag()
    assert [call.args[0] for call in client.log.call_args_list] == ["TPS is 12.0", "TPS is 19.0"]


def test_survives_an_unreachable_server(client):
    client.streamLogs.return_value = [event("Steve joined the game"), event("Alex joined the game")]
    client.broadcast.side_effect = [HungerBridgeConnectionError("restarting"), ""]
    CommunityBot(client).run()
    assert client.broadcast.call_count == 2
```

## Test against the real thing

A fake client can't tell you whether HungerBridge really behaves the way you think. The
[HungerBridge repository](https://github.com/HungerNet/HungerBridge) can run its real HTTP server with a pretend game
behind it. You need a JDK (see its
[BUILDING.md](https://github.com/HungerNet/HungerBridge/blob/main/BUILDING.md)), but no Minecraft:

```bash
git clone https://github.com/HungerNet/HungerBridge
```

```bash
cd HungerBridge && ./gradlew :common:standaloneBridge
```

It prints `PICKUP_URL=http://127.0.0.1:19130/pickup/...`. Pass that to [01_first_script.py](../../../examples/01_first_script.py),
and all the other examples work too. The pretend game knows only a few commands, such as `list`, `seed` and `say`. You can
make a player "join" from a second script:

```python
client.log("Steve joined the game", logger="net.minecraft.server.MinecraftServer")
```

## How it works

- The design makes the tests easy. The bot takes its client as an argument, and `handle()` deals with one event at a time.
- `streamLogs()` returns an iterator, so in a test a simple list can replace it.
- HungerBridgePy's own tests go one level deeper and use a small HTTP server, see
  [Architecture](../../architecture.md#tests).

## Next

[12 · The raw protocol](12-raw-protocol.md): what the library does for you.
