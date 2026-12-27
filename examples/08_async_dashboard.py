"""
Example 8: use HungerBridge from asyncio: follow the console and poll metrics at the same time.

    python 08_async_dashboard.py    # Ctrl+C to stop

Permissions: server.stream, players.list, world.tps, world.mspt
"""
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
