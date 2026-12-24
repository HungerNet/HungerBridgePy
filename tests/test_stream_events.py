"""BridgeClient.streamEvents() and openEventStream()."""

import json

import pytest

from hungerbridge import BridgeClient, GameEvent, HungerBridgeForbidden
from hungerbridge.auth import sign, stringToSign

from conftest import SECRET, sse_ready

STEVE = {"name": "Steve", "uuid": "8667ba71-b85a-4004-af54-457a9734eed7"}


@pytest.fixture
def client(fake_server):
    return BridgeClient(fake_server.url, token_id="tok", token_secret=SECRET)


def game_event(seq, type, **fields):
    data = {"seq": seq, "time": 1_700_000_000_000 + seq, "type": type, **fields}
    return f"id: e1.{seq}\nevent: {type}\ndata: {json.dumps(data)}\n\n"


def test_events_have_their_type_and_fields(client, fake_server):
    def handler(h, rec):
        h.start_chunked()
        h.chunk(game_event(1, "player_join", player=STEVE, online=1) + sse_ready(1, 1))
        h.chunk(game_event(4, "from_the_future", x=1) + game_event(5, "server_stopping", reason="api"))
        h.end_chunked()

    fake_server.route("GET", "/server/events", handler)
    events = list(client.streamEvents(["player_join", "server_stopping"], history=5, timeout=5, reconnect=False))
    assert all(isinstance(e, GameEvent) for e in events)
    assert [(e.type, e.player, e.id) for e in events] == [
        ("player_join", "Steve", "e1.1"), ("from_the_future", None, "e1.4"), ("server_stopping", None, "e1.5")]
    assert events[0].data["online"] == 1
    assert len({events[0], events[0]}) == 1  # hashable

    request = fake_server.requests[0]
    path, _, query = request.path.partition("?")
    assert query == "types=player_join%2Cserver_stopping&history=5"
    message = stringToSign("GET", path, request.headers["X-Auth-Timestamp"], request.headers["X-Auth-Nonce"], "", query)
    assert request.headers["X-Auth-Signature"] == sign(bytes.fromhex(SECRET), message)


def test_reconnecting_keeps_the_types_and_drops_the_history(client, fake_server):
    def handler(h, rec):
        h.start_chunked()
        n = len(fake_server.requests)
        h.chunk(sse_ready(n - 1) + game_event(n, "player_join", player=STEVE, online=1))
        h.end_chunked()

    fake_server.route("GET", "/server/events", handler)
    for event in client.streamEvents("player_join", history=3, timeout=10):
        if event.seq == 2:
            break
    first, second = fake_server.requests[:2]
    assert first.path.endswith("?types=player_join&history=3")
    assert second.path.endswith("?types=player_join") and second.headers["Last-Event-ID"] == "e1.1"


def test_errors_end_the_iteration(client, fake_server):
    fake_server.json_route("GET", "/server/events", {"ok": False, "error": "forbidden", "message": "x"}, status=403)
    with pytest.raises(HungerBridgeForbidden):
        list(client.streamEvents(timeout=5))
    assert fake_server.requests[0].path == "/server/events"
    with pytest.raises(ValueError):
        client.openEventStream([])
