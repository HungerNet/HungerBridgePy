import asyncio
import inspect
import threading
import time

import pytest

from hungerbridge import AsyncBridgeClient, BridgeClient, HungerBridgeAuthError, HungerBridgeForbidden

from conftest import SECRET, sse_event, sse_ready


def connect(fake_server, **options):
    return AsyncBridgeClient(fake_server.url, token_id="tok", token_secret=SECRET, **options)


def public(cls):
    return {name for name in vars(cls) if not name.startswith("_")}


def test_it_has_every_method_with_the_same_arguments():
    assert public(BridgeClient) - public(AsyncBridgeClient) == {"openStream", "openEventStream"}, "use client.sync for them"
    for name in public(BridgeClient) & public(AsyncBridgeClient) - {"rate_limit", "fromEnv", "fromPickup", "streamLogs", "streamEvents"}:
        blocking, waiting = getattr(BridgeClient, name), getattr(AsyncBridgeClient, name)
        assert asyncio.iscoroutinefunction(waiting), name
        assert inspect.signature(blocking) == inspect.signature(waiting), name
    for name in ("streamLogs", "streamEvents"):
        assert list(inspect.signature(getattr(BridgeClient, name)).parameters.values()) \
            == list(inspect.signature(getattr(AsyncBridgeClient, name)).parameters.values()), name


def test_each_method_calls_its_namesake():
    calls = []

    class Fake:
        def __getattr__(self, name):
            def call(*args, **kwargs):
                bound = inspect.signature(getattr(BridgeClient, name)).bind(None, *args, **kwargs)
                calls.append((name, {k: v for k, v in bound.arguments.items() if k != "self"}))
            return call

    async def main():
        client = AsyncBridgeClient.wrap(Fake())
        for name in sorted(public(AsyncBridgeClient)):
            method = getattr(AsyncBridgeClient, name)
            if not asyncio.iscoroutinefunction(method) or name in ("close", "fromPickup"):
                continue
            wanted = {p: f"<{p}>" for p in inspect.signature(method).parameters if p != "self"}
            await getattr(client, name)(**wanted)
            assert calls.pop() == (name, wanted)

    asyncio.run(main())


def test_requests_run_at_the_same_time_and_the_loop_goes_on(fake_server):
    together = threading.Barrier(3, timeout=10)

    def slow(h, rec):
        together.wait()    # only passes if three requests are here at once
        h.send_json(200, {"ok": True, "server_time": 1, "mspt": 2.0})

    fake_server.route("GET", "/ping", slow)
    fake_server.route("GET", "/world/mspt", slow)

    async def main():
        async with connect(fake_server) as client:
            ticks = 0

            async def tick():
                nonlocal ticks
                while True:
                    ticks += 1
                    await asyncio.sleep(0)

            ticking = asyncio.ensure_future(tick())
            assert await asyncio.gather(client.isOk(), client.getMSPT(), client.getServerTime()) == [True, 2.0, 1]
            ticking.cancel()
            assert ticks > 10
            assert (client.base, client.credentials.token_id) == (fake_server.url, "tok")
            assert repr(client).startswith("<AsyncBridgeClient ") and SECRET not in repr(client)
            assert client.rate_limit is None

    asyncio.run(main())


def test_errors_and_a_pickup(fake_server):
    fake_server.json_route("GET", "/pickup/p", {"ok": True, "token_id": "tok", "token_secret": SECRET})
    fake_server.json_route("GET", "/ping", {"ok": False, "error": "forbidden", "message": "no"}, status=403)

    async def main():
        client = await AsyncBridgeClient.fromPickup(f"{fake_server.url}/pickup/p?passkey=ab", max_retries=0)
        async with client:
            assert client.sync.transport.max_retries == 0
            with pytest.raises(HungerBridgeForbidden):
                await client.isOk()

    asyncio.run(main())


def test_from_env(fake_server, monkeypatch):
    for name, value in (("URL", fake_server.url), ("TOKEN_ID", "tok"), ("TOKEN_SECRET", SECRET)):
        monkeypatch.setenv(f"HB_{name}", value)
    client = AsyncBridgeClient.fromEnv(cache_seconds=3)
    assert client.credentials.token_id == "tok" and client.sync.transport.cache.seconds == 3


def serve(fake_server, *live):
    """The log stream: two past events, then what is in ``live``, then silence. Returns an event that is set
    when the client has gone."""
    left = threading.Event()

    def handler(h, rec):
        h.start_chunked()
        h.chunk(sse_event(1, "one") + sse_event(2, "two") + sse_ready(2, 2))
        for seq, message in enumerate(live, 3):
            time.sleep(0.05)
            h.chunk(sse_event(seq, message))
        try:
            for _ in range(200):
                time.sleep(0.05)
                h.chunk(": keepalive\n\n")
        except OSError:
            left.set()

    fake_server.route("GET", "/server/stream", handler)
    return left


def test_a_stream(fake_server):
    left = serve(fake_server, "three", "four")

    async def main():
        async with connect(fake_server) as client:
            seen = []
            async for event in client.streamLogs(history=2):
                seen.append(event.message)
                if event.message == "four":
                    break
            assert seen == ["one", "two", "three", "four"]
            assert await asyncio.get_running_loop().run_in_executor(None, left.wait, 5), "the stream stayed open"
            assert [e.message async for e in client.streamLogs(history=2, timeout=0.5)] == ["one", "two", "three", "four"]

    asyncio.run(main())


def test_a_cancelled_stream_disconnects(fake_server):
    left = serve(fake_server)

    async def follow(client):
        async for _ in client.streamLogs():
            pass

    async def main():
        client = connect(fake_server)
        task = asyncio.ensure_future(follow(client))
        await asyncio.sleep(0.4)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(main())
    assert left.wait(5)


def test_a_stream_ends_with_its_error(fake_server):
    fake_server.json_route("GET", "/server/events", {"ok": False, "error": "unauthorized", "message": "no", "reason": "token_revoked"}, status=401)

    async def main():
        with pytest.raises(HungerBridgeAuthError):
            async for _ in connect(fake_server).streamEvents(["player_join"]):
                pass

    asyncio.run(main())
