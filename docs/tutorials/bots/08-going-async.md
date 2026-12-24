# 08 · Going async

This builds on [07](07-error-relay.md): streams with callbacks. You should know the basics of `asyncio`.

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

## Step 1: requests in worker threads

HungerBridgePy is a blocking library. If you call `client.getTPS()` directly in a coroutine, your whole event loop
stands still until the answer is there. `asyncio.to_thread()` moves the call into a worker thread:

```python
tps = await asyncio.to_thread(client.getTPS, "1m")
```

Pass the method and its arguments separately. `to_thread(client.getTPS("1m"))` would call it right away, in the wrong
thread.

## Step 2: several at once

```python
tps, players = await asyncio.gather(
    asyncio.to_thread(client.getTPS, "1m"),
    asyncio.to_thread(client.getPlayerCount),
)
```

A client can be used by several threads. Remember the rate limit, though: `gather()` with 30 requests doesn't make
the server answer faster.

## Step 3: a stream in the event loop

A stream already has a thread of its own. You only need a safe way from there into the event loop, and that is
`call_soon_threadsafe()`:

```python
loop = asyncio.get_running_loop()
items = asyncio.Queue()

def push(item):    # runs on the stream's thread
    loop.call_soon_threadsafe(items.put_nowait, item)

stream = client.openStream(on_event=push, on_close=push)
```

`asyncio.Queue` isn't thread-safe, so `on_event=items.put_nowait` would work most of the time and then fail in
strange ways. `on_close` uses the same queue: when an exception comes out of it, the stream has ended.

## Complete program

```python
import asyncio

import bridge


async def follow(client, handle, history=None):
    """Await handle(event) for every console event, until cancelled or the stream fails."""
    loop = asyncio.get_running_loop()
    items = asyncio.Queue()

    def push(item):    # runs on the stream's thread
        loop.call_soon_threadsafe(items.put_nowait, item)

    stream = client.openStream(on_event=push, on_close=push)
    stream.connect(history)
    try:
        while True:
            item = await items.get()
            if isinstance(item, Exception):
                raise item
            await handle(item)
    finally:
        await asyncio.to_thread(stream.disconnect)


async def status(client):
    tps, mspt, players = await asyncio.gather(
        asyncio.to_thread(client.getTPS, "1m"),
        asyncio.to_thread(client.getMSPT),
        asyncio.to_thread(client.getPlayerCount),
    )
    return f"TPS {tps}, MSPT {mspt}, {players} online"


async def poll(client, interval):
    while True:
        print(f"status  | {await status(client)}")
        await asyncio.sleep(interval)


async def show(event):
    print(f"console | {event.line}")


async def main(client, interval=10):
    await asyncio.gather(follow(client, show, history=10), poll(client, interval))


if __name__ == "__main__":
    with bridge.connect() as client:
        try:
            asyncio.run(main(client))
        except KeyboardInterrupt:
            pass
```

## How it works

- `follow()` runs until it is cancelled. The `finally` block closes the stream then, in a worker thread, because
  `disconnect()` waits for the stream's thread to end.
- If one of the two coroutines in `gather()` fails, the error reaches `main()`, and `asyncio.run()` cancels the other.
  In a real bot you would catch `HungerBridgeConnectionError` in `poll()`, as in [06](06-watchdog.md), so that a
  restart of the server doesn't end the program.
- `handle` is a coroutine, so it can use `await`, for example to send a message with your Discord library. The next
  event waits until it is done.
- To follow several servers, start one `follow()` for each client.

If you already use [CalagoAPI](https://github.com/HungerNet/CalagoAPI), its `AsyncPanel` wraps this library for you:
`await server.bridge.getTPS()`.

## Next

[09 · Updating HungerBridge](09-updating-hungerbridge.md): find and install new releases.
