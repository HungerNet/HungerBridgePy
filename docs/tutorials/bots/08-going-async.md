# 08 · Going async

This builds on [07](07-error-relay.md): streams and requests in one program. You should know the basics of `asyncio`.

## What you will build

A dashboard that follows the console and polls metrics at the same time in one event loop. A Discord bot or a
web application has the same structure.

Code: [examples/08_async_dashboard.py](../../../examples/08_async_dashboard.py). Permissions: `server.stream`,
`players.list`, `world.tps`, `world.mspt`.

```text
status  | TPS 19.9, MSPT 12.5, 2 online
console | [14:00:03] [Server thread/INFO]: Steve joined the game
status  | TPS 19.9, MSPT 12.7, 3 online
```

## Step 1: await the requests

`BridgeClient` blocks. If you call `client.getTPS()` of it in a coroutine, your whole event loop stands still until the
answer is there. `AsyncBridgeClient` has the same methods with the same arguments, but you await them:

```python
from hungerbridge import AsyncBridgeClient

async with AsyncBridgeClient("http://127.0.0.1:1913", token_id="my-bot", token_secret="<64 hex characters>") as client:
    print(await client.getTPS("1m"))
```

`AsyncBridgeClient.fromEnv()` works as with `BridgeClient`, `fromPickup()` has to be awaited, and
`AsyncBridgeClient.wrap(client)` makes one from a `BridgeClient` that you have already. The program uses the last one, to
load the token with `bridge.py`.

## Step 2: several at once

```python
tps, players = await asyncio.gather(client.getTPS("1m"), client.getPlayerCount())
```

Up to 8 requests of a client are on their way at the same time (`max_parallel=`). Remember the rate limit, though: `gather()`
with 30 requests doesn't make the server answer faster.

## Step 3: a stream in the event loop

```python
async for event in client.streamLogs(history=10):
    print(event.line)
```

This is the loop from [04](../basics/04-console-watcher.md) with `async for`. While it waits for the next event, other
coroutines run. `streamEvents()` works the same way.

## Complete program

```python
import asyncio

import bridge
from hungerbridge import AsyncBridgeClient


async def follow(client, history=None):
    async for event in client.streamLogs(history):
        print(f"console | {event.line}")


async def status(client):
    tps, mspt, players = await asyncio.gather(client.getTPS("1m"), client.getMSPT(), client.getPlayerCount())
    return f"TPS {tps}, MSPT {mspt}, {players} online"


async def poll(client, interval):
    while True:
        print(f"status  | {await status(client)}")
        await asyncio.sleep(interval)


async def main(client, interval=10):
    async with client:
        await asyncio.gather(follow(client, history=10), poll(client, interval))


if __name__ == "__main__":
    try:
        asyncio.run(main(AsyncBridgeClient.wrap(bridge.connect())))
    except KeyboardInterrupt:
        pass
```

## How it works

- `follow()` runs until it is cancelled. The stream disconnects then.
- If one of the two coroutines in `gather()` fails, the error reaches `main()`, and `asyncio.run()` cancels the other.
  In a real bot you would catch `HungerBridgeConnectionError` in `poll()`, as in [06](06-watchdog.md), so that a
  restart of the server doesn't end the program.
- The body of `async for` can use `await`, for example to send a message with your Discord library. The next
  event waits until it is done.
- To follow several servers, start one `follow()` for each client.
- Cancelling a call, also with `asyncio.wait_for()`, only stops the waiting. A request that is on its way arrives, so a
  command may still run.
- Behind each request is a thread of the client, so nothing here needs another HTTP library. For a stream with callbacks, use
  `client.sync.openStream()`: `client.sync` is the `BridgeClient` underneath. Its callbacks run on another thread; get from
  there into the event loop with `loop.call_soon_threadsafe()`.

If you already use [CalagoAPI](https://github.com/HungerNet/CalagoAPI), its `AsyncPanel` wraps this library for you:
`await server.bridge.getTPS()`.

## Next

[09 · Updating HungerBridge](09-updating-hungerbridge.md): find and install new releases.
