"""
Example 8: use HungerBridge from asyncio: follow the console and poll metrics at the same time.

    python 08_async_dashboard.py    # Ctrl+C to stop

Permissions: server.stream, players.list, world.tps, world.mspt
"""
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
