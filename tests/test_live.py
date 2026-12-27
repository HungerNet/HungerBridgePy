"""End-to-end tests against a real HungerBridge server (protocol v2).

Skipped unless one of these is set:

* ``HB_PICKUP_URL`` – a fresh ``/pickup/<id>?passkey=...`` URL (redeemed once), or
* ``HB_URL``, ``HB_TOKEN_ID`` and ``HB_TOKEN_SECRET``.

Optional: ``HB_EXPECT_PLATFORM`` (paper|folia|fabric|neoforge|standalone), ``HB_EXPECT_MC`` (e.g. 26.3),
``HB_ALLOW_STOP=1`` to also exercise ``/server/stop`` as the very last test, ``HB_OPENAPI`` (path of
HungerBridge's ``api/openapi.yaml``) to check every response and event against it.

Run with ``pytest -m live tests/test_live.py``. The same suite runs against
``./gradlew :common:standaloneBridge`` and, in HungerBridge's CI, against real Paper, Purpur,
Folia, Fabric and NeoForge servers.
"""

from __future__ import annotations

import asyncio
import hashlib
import os
import re
import time
import uuid
from datetime import timedelta

import pytest
import requests

from hungerbridge import (
    PROTOCOL_VERSION,
    AsyncBridgeClient,
    BridgeClient,
    HungerBridgeAuthError,
    HungerBridgeError,
    HungerBridgeForbidden,
    HungerBridgeNotFound,
    HungerBridgePlayerNotFound,
    HungerBridgeRateLimit,
)
from hungerbridge.auth import buildAuthHeaders

pytestmark = pytest.mark.live

_PICKUP = os.environ.get("HB_PICKUP_URL")
_URL = os.environ.get("HB_URL")
_ID = os.environ.get("HB_TOKEN_ID")
_SECRET = os.environ.get("HB_TOKEN_SECRET")

if not (_PICKUP or (_URL and _ID and _SECRET)):
    pytest.skip("no live HungerBridge server configured", allow_module_level=True)

LINE = re.compile(r"^\[\d{2}:\d{2}:\d{2}] \[(?P<thread>[^/\]]+)/(?P<level>[A-Z0-9_]+)]: (?P<rest>.*)$", re.S)


@pytest.fixture(scope="module")
def client() -> BridgeClient:
    if _PICKUP:
        c = BridgeClient.fromPickup(_PICKUP, max_retries=5, retry_backoff=0.5)
        os.environ.update(HB_URL=c.base, HB_TOKEN_ID=c.credentials.token_id, HB_TOKEN_SECRET=c.credentials.token_secret)
        return c
    return BridgeClient(_URL, token_id=_ID, token_secret=_SECRET, max_retries=5, retry_backoff=0.5)


@pytest.fixture(scope="module", autouse=True)
def spec():
    """HungerBridge's API description, or None. Installed before ``client`` redeems the pickup."""
    path = os.environ.get("HB_OPENAPI")
    if not path:
        yield None
        return
    from openapi import Spec

    checked = Spec(path)
    with pytest.MonkeyPatch.context() as monkeypatch:
        checked.install(monkeypatch)
        yield checked


@pytest.fixture(autouse=True)
def follows_the_spec(spec):
    yield
    if spec is not None:
        problems, spec.problems = spec.problems, []
        assert not problems, "\n".join(problems)


@pytest.fixture(scope="module")
def management(client, spec):
    """For what HungerBridge 5-alpha.10 added. With HB_OPENAPI it has to be there."""
    if spec is None:
        try:
            client.getStatus()
        except HungerBridgeNotFound:
            pytest.skip("the server has no /server/status: it is older than 5-alpha.10")


@pytest.fixture(scope="module")
def token_endpoints(client, spec):
    """For what HungerBridge 5-beta.1 added. With HB_OPENAPI it has to be there if that describes it."""
    if spec is not None:
        if "/auth/tokens" not in spec.document["paths"]:
            pytest.skip("HB_OPENAPI has no /auth/tokens: it is older than 5-beta.1")
        return
    try:
        client.listTokens()
    except HungerBridgeNotFound:
        pytest.skip("the server has no /auth/tokens: it is older than 5-beta.1")


@pytest.fixture(scope="module")
def many_tokens(token_endpoints, client, spec):
    """For what HungerBridge 5-beta.2 added. With HB_OPENAPI it has to be there if that describes it."""
    if spec is not None:
        if "/players/hidden" not in spec.document["paths"]:
            pytest.skip("HB_OPENAPI has no /players/hidden: it is older than 5-beta.2")
        return
    if client.getTokenInfo()["usage"] is None:
        pytest.skip("the server tells no usage: it is older than 5-beta.2")


class Collector:
    """A connected stream collecting every live event (``open``: ``client.openEventStream`` for game events)."""

    def __init__(self, client: BridgeClient, open=None):
        self.events = []
        self.stream = (open or client.openStream)(on_event=self.events.append, on_history=lambda events: None)

    def __enter__(self):
        self.stream.connect(history=1, reconnect=True)
        assert self.stream.waitUntilConnected(15), self.stream.last_error
        return self

    def __exit__(self, *exc):
        self.stream.disconnect()

    def waitFor(self, predicate, timeout=15.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            hits = [e for e in list(self.events) if predicate(e)]
            if hits:
                return hits
            time.sleep(0.1)
        return []


def test_auth_check(client):
    info = client.getTokenInfo()
    assert info["token_id"] == client.credentials.token_id
    assert isinstance(info["permissions"], list) and info["permissions"]


@pytest.mark.usefixtures("token_endpoints")
def test_created_tokens_have_no_more_than_their_creator(client):
    def use(token):
        return BridgeClient(client.base, token_id=token.token_id, token_secret=token.token_secret, max_retries=5, retry_backoff=0.5)

    token = client.createToken(["server.ping", "tokens.create"], timedelta(minutes=2))
    assert abs(token.expiry - time.time() - 120) < 120
    child = use(token)
    assert child.isOk() and child.getTokenInfo()["permissions"] == ["server.ping", "tokens.create"]
    assert child.getTokenInfo()["policy_id"] == client.getTokenInfo()["policy_id"]
    with pytest.raises(HungerBridgeForbidden):
        child.getUptime()
    for permissions, expires_in, reason in ((["*"], 60, "permission_not_held"), (["server.*"], 60, "permission_not_held"),
                                            (["server.ping"], 0, "expiry_too_late"), (["server.ping"], 3600, "expiry_too_late")):
        with pytest.raises(HungerBridgeForbidden) as info:
            child.createToken(permissions, expires_in)
        assert info.value.reason == reason
    grandchild = child.createToken(["server.ping"])
    assert grandchild.expiry <= token.expiry and use(grandchild).isOk()
    with pytest.raises(HungerBridgeError) as info:
        client.createToken(["no.such.node"], 60)
    assert info.value.status == 400


@pytest.mark.usefixtures("token_endpoints")
def test_a_token_manages_itself_and_those_it_created(client):
    def use(token):
        return BridgeClient(client.base, token_id=token.token_id, token_secret=token.token_secret, max_retries=5, retry_backoff=0.5)

    nodes = ["tokens.create", "tokens.list", "tokens.rotate", "tokens.revoke", "server.ping"]
    manager = use(client.createToken(nodes, 300, name="live test"))
    own = manager.credentials.token_id
    try:
        assert [t["name"] for t in client.listTokens() if t["token_id"] == own] == ["live test"]
        assert manager.listTokens() == []
        child = manager.createToken(["server.ping"])
        assert [(t["token_id"], t["created_by"], t["status"]) for t in manager.listTokens()] == [(child.token_id, own, "active")]
        rotated = manager.rotateToken(child.token_id)
        assert rotated.token_id == child.token_id and rotated.expiry == child.expiry and use(rotated).isOk()
        with pytest.raises(HungerBridgeAuthError):
            use(child).isOk()
        assert manager.revokeToken(child.token_id) is True and manager.revokeToken(child.token_id) is False
        with pytest.raises(HungerBridgeForbidden) as info:
            manager.rotateToken(child.token_id)
        assert info.value.reason == "token_not_active"
        manager.removeToken(child.token_id)
        for action in (manager.rotateToken, manager.revokeToken, manager.removeToken):
            for other in (child.token_id, client.credentials.token_id):
                with pytest.raises(HungerBridgeNotFound) as missing:
                    action(other)
                assert missing.value.reason == "token_not_found"
        old = manager.credentials
        assert manager.rotateToken() == manager.credentials != old
        assert manager.isOk()
        with pytest.raises(HungerBridgeAuthError):
            use(old).isOk()
    finally:
        client.removeToken(own)
    with pytest.raises(HungerBridgeAuthError):
        manager.isOk()


def use(client, token, **options):
    return BridgeClient(client.base, token_id=token.token_id, token_secret=token.token_secret, **{"max_retries": 5, "retry_backoff": 0.5, **options})


@pytest.mark.usefixtures("many_tokens")
def test_the_rate_limit_and_the_usage_are_known(client):
    client.isOk()
    left = client.rate_limit
    assert left.limit == client.getTokenInfo()["rate_limit"]["burst"] and 0 <= left.remaining < left.limit and left.reset >= 1
    info = client.getTokenInfo()
    assert abs(info["usage"]["last_used"] - time.time()) < 120 and info["usage"]["requests"] > 1
    assert info["created_tokens"]["max"] >= 1


@pytest.mark.usefixtures("many_tokens")
def test_created_tokens_can_be_repeated_and_changed(client):
    request_id = uuid.uuid4().hex
    first = client.createToken(["server.ping", "world.tps"], 300, name="live test", request_id=request_id)
    try:
        assert client.createToken(["server.ping", "world.tps"], 300, name="live test", request_id=request_id) == first
        with pytest.raises(HungerBridgeForbidden) as info:
            client.createToken(["server.ping"], 300, request_id=request_id)
        assert info.value.reason == "request_id_used"
        reader = use(client, first)
        assert reader.isOk()
        changed = client.updateToken(first.token_id, permissions=["world.tps"], expires_in=timedelta(minutes=10), name="changed")
        assert (changed["name"], changed["permissions"]) == ("changed", ["world.tps"]) and changed["expiry"] > first.expiry
        assert [t["name"] for t in client.listTokens() if t["token_id"] == first.token_id] == ["changed"]
        assert reader.getTPS() is not None
        with pytest.raises(HungerBridgeForbidden):
            reader.isOk()
        if client.getTokenInfo()["created_tokens"]["rate_limit"] is None:
            with pytest.raises(HungerBridgeForbidden) as info:
                client.updateToken(first.token_id, rate_limit={"burst": 1, "rps": 1})
            assert info.value.reason == "rate_limit_too_high"
    finally:
        client.removeToken(first.token_id)


@pytest.mark.usefixtures("many_tokens")
def test_a_rotation_with_an_overlap(client):
    token = client.createToken(["server.ping", "tokens.create", "tokens.rotate"], 300)
    try:
        old, new = use(client, token), use(client, token)
        child = old.createToken(["server.ping"])
        rotated = new.rotateToken(overlap=timedelta(minutes=1))
        assert abs(rotated.previous_secret_until - time.time() - 60) < 120
        assert rotated.token_secret != token.token_secret and new.isOk() and old.isOk() and use(client, child).isOk()
        assert new.rotateToken().previous_secret_until == 0 and new.isOk()
        for ended in (old, use(client, child)):
            with pytest.raises(HungerBridgeAuthError):
                ended.isOk()
    finally:
        client.removeToken(token.token_id)


@pytest.mark.usefixtures("many_tokens")
def test_hidden_players_and_smaller_permissions(client, player):
    name, player_uuid = player
    public = client.createToken(["players.whitelist.read", "players.info.basic", "server.status.basic"], 300)
    reader = use(client, public)
    client.whitelistAdd(name, uuid=player_uuid)
    try:
        assert reader.getPlayerInfo(player_uuid)["whitelisted"] is True and reader.getStatus()["players"] is None
        assert client.hidePlayer(name, uuid=player_uuid) is True and client.hidePlayer(player_uuid) is False
        assert player_uuid in [p["uuid"] for p in client.getHiddenPlayers()]
        with pytest.raises(HungerBridgePlayerNotFound):
            reader.getPlayerInfo(player_uuid)
        for who, seen in ((reader, False), (client, True)):
            assert (player_uuid in [p["uuid"] for p in who.getWhitelist()["players"]]) is seen
        assert client.showPlayer(player_uuid) is True and client.showPlayer(player_uuid) is False
        assert reader.getPlayerInfo(player_uuid)["whitelisted"] is True
        for action in (lambda: reader.whitelistRemove(player_uuid), reader.getHiddenPlayers, lambda: reader.showPlayer(player_uuid)):
            with pytest.raises(HungerBridgeForbidden):
                action()
    finally:
        undoneAlready(lambda: client.showPlayer(player_uuid))
        client.whitelistRemove(player_uuid)
        client.removeToken(public.token_id)


def test_asyncio(client):
    async def main():
        async with AsyncBridgeClient.wrap(use(client, client.credentials)) as bridge:
            ok, tps, players = await asyncio.gather(bridge.isOk(), bridge.getTPS(), bridge.getPlayerCount())
            assert ok is True and isinstance(tps, (int, float)) and isinstance(players, int)
            marker = f"hb-async-{uuid.uuid4().hex[:8]}"
            await bridge.log(marker)
            async for event in bridge.streamLogs(history=True, timeout=15):
                if event.message == marker:
                    return
            pytest.fail("the event did not arrive")

    asyncio.run(main())


def test_ping_and_clock(client):
    assert client.isOk() is True
    assert abs(client.getServerTime() / 1000 - time.time()) < 120
    assert isinstance(client.getPing(), int)


def test_meta_and_protocol(client):
    meta = client.getServerMeta()
    assert meta["platform"] in {"paper", "folia", "fabric", "neoforge", "standalone"}
    assert meta["minecraft_version"] and meta["minecraft_version"] != "unknown"
    assert meta["bridge_version"] and meta["bridge_version"] != "unknown"
    assert meta["protocol_version"] == PROTOCOL_VERSION
    if os.environ.get("HB_EXPECT_PLATFORM"):
        assert meta["platform"] == os.environ["HB_EXPECT_PLATFORM"]
    if os.environ.get("HB_EXPECT_MC"):
        assert meta["minecraft_version"] == os.environ["HB_EXPECT_MC"]


def test_players(client):
    assert isinstance(client.getPlayers(), list)
    assert isinstance(client.getPlayerCount(), int)
    assert client.getMaxPlayers() > 0


@pytest.mark.usefixtures("management")
def test_status_agrees_with_the_single_calls(client):
    assert client.getTokenInfo()["rate_limit"]["rps"] >= 1
    status = client.getStatus()
    assert status["tps"] == -1 or 0 < status["tps"] <= 20.0
    assert status["mspt"] == -1 or status["mspt"] >= 0
    assert (status["players_online"], status["players_max"]) == (client.getPlayerCount(), client.getMaxPlayers())
    assert abs(status["heap_max"] - client.getMemoryStats()["heap_max"]) < 1
    assert abs(client.getUptime() - status["uptime_ms"]) < 60_000


@pytest.fixture
def player():
    """A player who never joined: ``(name, uuid)``. The UUID is the one of offline mode, so that it
    is right on a server in offline mode too."""
    name = f"hb_{uuid.uuid4().hex[:8]}"
    digest = bytearray(hashlib.md5(f"OfflinePlayer:{name}".encode()).digest())
    digest[6], digest[8] = digest[6] & 0x0F | 0x30, digest[8] & 0x3F | 0x80
    return name, str(uuid.UUID(bytes=bytes(digest)))


def undoneAlready(action) -> bool:
    """The second time there is nothing to undo, and the server may not know the player any more."""
    try:
        return action() is False
    except HungerBridgePlayerNotFound:
        return True


@pytest.mark.usefixtures("management")
def test_ban_and_pardon(client, player):
    name, player_uuid = player
    first = client.banPlayer(name, "live test", timedelta(hours=1), uuid=player_uuid)
    try:
        assert first["changed"] is True and first["player"]["uuid"] == player_uuid
        assert abs(first["expires"] - time.time() - 3600) < 120
        again = client.banPlayer(player_uuid, "again")
        assert again["changed"] is False and again["expires"] == first["expires"]
        ban = client.getPlayerInfo(player_uuid)["ban"]
        assert ban["reason"] == "live test" and ban["expires"] == first["expires"]
        assert abs(ban["created"] - time.time()) < 120
        info = client.getPlayerInfo(name.upper())
        assert info["online"] is False and info["gamemode"] is None and info["uuid"] == player_uuid
        if client.getPlatform() != "standalone":   # Minecraft's own list has it too
            assert name in client.runCommand("banlist players")
    finally:
        assert client.pardonPlayer(player_uuid) is True
    assert undoneAlready(lambda: client.pardonPlayer(player_uuid))
    assert name not in client.runCommand("banlist players")


@pytest.mark.usefixtures("management")
def test_whitelist(client, player):
    name, player_uuid = player
    assert client.whitelistAdd(name, uuid=player_uuid) is True
    try:
        assert client.whitelistAdd(name, uuid=player_uuid) is False
        assert player_uuid in [p["uuid"] for p in client.getWhitelist()["players"]]
        assert client.getPlayerInfo(player_uuid)["whitelisted"] is True
    finally:
        assert client.whitelistRemove(player_uuid) is True
    assert undoneAlready(lambda: client.whitelistRemove(player_uuid))
    assert player_uuid not in [p["uuid"] for p in client.getWhitelist()["players"]]


@pytest.mark.usefixtures("management")
def test_whitelist_on_and_off(client):
    enabled = client.getWhitelist()["enabled"]
    assert client.setWhitelist(enabled) is False
    if client.getPlayerCount():
        pytest.skip("turning the whitelist on could disconnect players")
    assert client.setWhitelist(not enabled) is True
    try:
        assert client.getWhitelist()["enabled"] is not enabled
    finally:
        client.setWhitelist(enabled)


@pytest.mark.usefixtures("management")
def test_players_who_are_not_there(client, player):
    name, player_uuid = player
    with pytest.raises(HungerBridgePlayerNotFound) as unknown:
        client.getPlayerInfo(player_uuid)
    assert unknown.value.code == "player_not_found"
    for action in (lambda: client.kickPlayer(name), lambda: client.messagePlayer(name, "hi")):
        with pytest.raises(HungerBridgePlayerNotFound) as info:
            action()
        assert info.value.code == "player_not_online"
    with pytest.raises(HungerBridgeError) as info:
        client.getPlayerInfo("not a name")
    assert info.value.status == 400


@pytest.mark.usefixtures("management")
def test_events_of_what_tokens_do(client, player):
    name, player_uuid = player
    with Collector(client, lambda **on: client.openEventStream(["command_executed", "player_action"], **on)) as game:
        client.runCommand("list")
        client.whitelistAdd(name, uuid=player_uuid)
        client.whitelistRemove(player_uuid)
        removed = game.waitFor(lambda e: e.data.get("action") == "whitelist_remove")
    assert removed and removed[0].data["player"]["uuid"] == player_uuid
    assert removed[0].data["token_id"] == client.credentials.token_id
    assert [e.data["command"] for e in game.events if e.type == "command_executed"] == ["list"]


@pytest.mark.usefixtures("management")
def test_event_history_and_permissions(client):
    client.runCommand("list")
    event = next(client.streamEvents(["command_executed"], history=True, timeout=15))
    assert event.type == "command_executed" and event.id == f"{event.epoch}.{event.seq}"
    started = list(client.streamEvents(["server_started"], history=True, timeout=2))
    if started:   # unless many events happened since
        assert started[0].data["minecraft_version"] == client.getMinecraftVersion()
    with pytest.raises(HungerBridgeError) as info:
        list(client.streamEvents(["no_such_event"], timeout=15, reconnect=False))
    assert info.value.status == 400


def test_world_metrics(client):
    for window in ("current", "1m", "5m", "15m"):
        tps = client.getTPS(window)
        assert isinstance(tps, (int, float)) and (tps == -1 or 0 < tps <= 20.0), (window, tps)
    mspt = client.getMSPT()
    assert isinstance(mspt, (int, float)) and (mspt == -1 or mspt >= 0)
    info = client.getWorldTimeInfo()
    assert 0 <= info["time"] < 24000, info
    assert client.getWorldWeather() in {"clear", "rain", "thunder"}
    for counts in (client.getLoadedChunks(), client.getLoadedEntities()):
        assert {"total", "world", "world_nether", "world_the_end"} <= set(counts)
        assert all(isinstance(v, int) for v in counts.values()), counts


def test_system_metrics(client):
    assert client.getUptime() > 0
    cpu = client.getCPUStats()
    assert cpu["processors"] >= 1 and 0.0 <= cpu["load"] <= 1.0
    mem = client.getMemoryStats("b")
    assert mem["heap_used"] > 0 and mem["heap_max"] >= mem["heap_committed"] >= mem["heap_used"]
    assert client.getGCStats()["gc_count"] >= 0
    threads = client.getThreadStats()
    assert threads["peak"] >= threads["current"] > 0
    assert set(client.getNetworkStats()) == {"bytes_in_per_sec", "bytes_out_per_sec", "total_bytes_in", "total_bytes_out"}


def test_run_command_returns_feedback(client):
    assert client.runCommand("seed").startswith("Seed: [")
    listing = client.runCommand("list")
    assert "players" in listing.lower(), listing
    # non-BMP characters exercise the canonical-JSON surrogate encoding end to end
    assert client.runCommand("say hungerbridgepy café \U0001F600") is not None


def test_command_feedback_reaches_the_console_only_with_show_console(client):
    """The reported bug: runCommand("text", False) printed its output on the console.
    The console is observed through the stream, which carries every console event."""
    with Collector(client) as console:
        assert client.runCommand("seed", False).startswith("Seed: [")
        time.sleep(2.0)
        assert not [e for e in console.events if "Seed: [" in e.message], "suppressed feedback reached the console"
        client.runCommand("seed", show_console=True)
        assert console.waitFor(lambda e: "Seed: [" in e.message), "echoed feedback did not reach the console"


def test_custom_logger_level_and_thread(client):
    marker = f"hb-live-{uuid.uuid4().hex[:8]}"
    with Collector(client) as console:
        logged = client.log(message=f"{marker} é\U0001F600", level="CUSTOMLEVEL", thread="CustomThread", logger="CustomLogger")
        assert logged == f"{marker} é\U0001F600"
        hits = console.waitFor(lambda e: marker in e.message)
    assert hits, console.events[-10:]
    event = hits[0]
    assert (event.level, event.thread, event.logger) == ("CUSTOMLEVEL", "CustomThread", "CustomLogger")
    match = LINE.match(event.line)
    assert match and match.group("thread") == "CustomThread" and match.group("level") == "CUSTOMLEVEL", event.line
    assert match.group("rest") == f"[CustomLogger] {marker} é\U0001F600"


def test_normalization(client):
    marker = f"hb-norm-{uuid.uuid4().hex[:8]}"
    with Collector(client) as console:
        assert client.log(f"System chat: {marker}", normalize=True) == marker
        assert client.log('{"text":"' + marker + '-json","color":"gold"}', normalize=True) == f"{marker}-json"
        hits = console.waitFor(lambda e: e.message == marker)
    assert hits and hits[0].line.endswith(f"[HungerBridge] {marker}")


def test_stream_resumes_exactly_after_a_disconnect(client):
    marker = f"hb-resume-{uuid.uuid4().hex[:8]}"
    events = []
    stream = client.openStream(on_event=events.append)
    stream.connect(reconnect=False)
    assert stream.waitUntilConnected(15), stream.last_error
    stream.disconnect()
    for i in range(3):
        client.log(f"{marker} same")       # identical messages are distinct events
    stream.connect(reconnect=True)         # resumes after the last event id (and rides out a 429)
    try:
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline and len([e for e in events if e.message == f"{marker} same"]) < 3:
            time.sleep(0.1)
    finally:
        stream.disconnect()
    hits = [e for e in events if e.message == f"{marker} same"]
    assert len(hits) == 3 and len({e.seq for e in hits}) == 3
    assert stream.gaps == 0


def test_invalid_log_names_are_rejected(client):
    with pytest.raises(HungerBridgeError) as info:
        client.log("x", level="not a level")
    assert info.value.status == 400


# -- negative paths -----------------------------------------------------------------------


def _raw(client, method, path, headers, body=None):
    for attempt in range(3):
        response = requests.request(method, client.base + path, headers=headers, data=body, timeout=10)
        if response.status_code != 429 or attempt == 2:
            return response
        time.sleep(max(1, int(response.headers.get("Retry-After", "1") or 1)))


def test_wrong_secret_is_rejected(client):
    bad = BridgeClient(client.base, token_id=client.credentials.token_id, token_secret="00" * 32, max_retries=5, retry_backoff=0.5)
    with pytest.raises(HungerBridgeAuthError) as info:
        bad.isOk()
    assert info.value.reason == "invalid_credentials"


def test_nonce_replay_is_rejected(client):
    headers = buildAuthHeaders(client.credentials, "GET", "/ping")
    assert _raw(client, "GET", "/ping", headers).status_code == 200
    second = _raw(client, "GET", "/ping", headers)
    assert second.status_code == 401 and second.json().get("reason") == "nonce_replay"


def test_clock_skew_is_reported(client):
    headers = buildAuthHeaders(client.credentials, "GET", "/ping", timestamp=int(time.time()) - 3600)
    resp = _raw(client, "GET", "/ping", headers)
    assert resp.status_code == 401 and resp.json().get("reason") == "timestamp_out_of_range"


def test_tampered_body_is_rejected(client):
    headers = buildAuthHeaders(client.credentials, "POST", "/server/log", {"message": "a"})
    assert _raw(client, "POST", "/server/log", headers, body='{"message":"b"}').status_code == 401


def test_unknown_endpoint_is_json_404(client):
    with pytest.raises(HungerBridgeNotFound):
        client._get("does/not/exist")


def test_protocol_header_on_errors(client):
    resp = requests.get(client.base + "/ping", timeout=10)
    assert resp.status_code == 401
    assert resp.headers.get("X-HungerBridge-Protocol") == str(PROTOCOL_VERSION)
    assert resp.json()["ok"] is False and resp.json()["reason"] == "missing_credentials"


def test_bad_request_is_400_not_a_dropped_connection(client):
    headers = buildAuthHeaders(client.credentials, "POST", "/server/log", {"level": None})
    resp = _raw(client, "POST", "/server/log", headers, body='{"level":null}')
    assert resp.status_code == 400, resp.text


def test_zy_every_endpoint_was_checked(spec):
    if spec is None:
        pytest.skip("HB_OPENAPI is not set")
    documented = {f"{method.upper()} {path} 200" for path, item in spec.document["paths"].items() for method in item}
    missing = documented - spec.seen - {"POST /server/stop 200", "GET /pickup/{id} 200", "GET /server/stream 200", "GET /server/events 200",
                                        "POST /players/kick 200", "POST /players/message 200"}   # need a player
    assert not missing
    assert {"/server/stream log", "/server/stream ready", "/server/events command_executed", "/server/events player_action"} <= spec.seen


# -- rate limiting (runs late: exhausts the buckets) ----------------------------------------


def test_zz_rate_limit_sends_retry_after_and_client_recovers(client):
    creds = client.credentials
    hasty = BridgeClient(client.base, token_id=creds.token_id, token_secret=creds.token_secret, max_retries=0)
    hit = None
    for _ in range(60):
        try:
            hasty.isOk()
        except HungerBridgeRateLimit as exc:
            hit = exc
            break
    assert hit is not None, "rate limit never triggered"
    assert isinstance(hit.retry_after, int) and hit.retry_after >= 1
    patient = BridgeClient(client.base, token_id=creds.token_id, token_secret=creds.token_secret, max_retries=10, retry_backoff=0.5)
    assert patient.isOk() is True
    time.sleep(3)  # let the buckets refill for anything that runs after


@pytest.mark.skipif(os.environ.get("HB_ALLOW_STOP") != "1", reason="set HB_ALLOW_STOP=1 to stop the server")
@pytest.mark.usefixtures("management")
def test_zzz_stop_server(client):
    with Collector(client, client.openEventStream) as game:
        assert client.stopServer() is None
        assert game.waitFor(lambda e: e.type == "server_stopping")[0].data["reason"] == "api"

