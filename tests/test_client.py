import importlib
import json
import socket
import traceback
from datetime import timedelta

import pytest

import hungerbridge
from hungerbridge import (
    BridgeClient,
    Credentials,
    HungerBridgeError,
    HungerBridgeForbidden,
    HungerBridgeNotFound,
    HungerBridgePlayerNotFound,
    HungerBridgeProtocolError,
    redeemPickup,
)
from hungerbridge.auth import sign, stringToSign

from conftest import SECRET


@pytest.fixture
def client(fake_server):
    return BridgeClient(fake_server.url, token_id="tok", token_secret=SECRET)


def test_public_api():
    assert hungerbridge.PROTOCOL_VERSION == 2 and hungerbridge.BRIDGE_MAJOR == 5
    for removed in ("HungerBridge", "redeem_pickup", "find_release", "ReleaseAsset", "MAX_HISTORY", "InvalidModeError"):
        assert not hasattr(hungerbridge, removed), removed
    with pytest.raises(ImportError):
        importlib.import_module("hungerbridge.bridge")


def test_constructor_requires_explicit_credentials(fake_server):
    with pytest.raises(TypeError):
        BridgeClient(fake_server.url, "tok", SECRET)                 # positional: not allowed
    with pytest.raises(TypeError):
        BridgeClient(fake_server.url, token_id="tok")                # secret missing
    with pytest.raises(ValueError, match="64 hex"):
        BridgeClient(fake_server.url, token_id="tok", token_secret=f"tok:{SECRET}")
    with pytest.raises(ValueError, match="http"):
        BridgeClient("127.0.0.1:1913", token_id="tok", token_secret=SECRET)
    client = BridgeClient(fake_server.url + "/", token_id="tok", token_secret=SECRET)
    assert client.base == fake_server.url and "tok" in repr(client) and SECRET not in repr(client)


def test_tps(client, fake_server):
    fake_server.json_route("GET", "/world/tps", {"ok": True, "tps": 20.0, "tps_1m": 19.5, "tps_5m": 19.0, "tps_15m": 18.0})
    assert [client.getTPS(w) for w in ("current", "1m", "5m", "15m")] == [20.0, 19.5, 19.0, 18.0]
    assert client.getTPSStats() == {"current": 20.0, "1m": 19.5, "5m": 19.0, "15m": 18.0}
    with pytest.raises(ValueError, match="window"):
        client.getTPS("bogus")


def test_players(client, fake_server):
    fake_server.json_route("GET", "/players/list", {"ok": True, "count": 2, "max": 20, "players": ["a", "b"]})
    assert client.getPlayers() == ["a", "b"]
    assert client.getPlayerCount() == 2 and client.getMaxPlayers() == 20
    assert client.getPlayerStats() == {"count": 2, "max": 20, "players": ["a", "b"]}


def test_memory_units(client, fake_server):
    mib = 1024 * 1024
    fake_server.json_route("GET", "/system/memory", {
        "ok": True, "heap_used_bytes": 100 * mib, "heap_committed_bytes": 300 * mib, "heap_max_bytes": 1024 * mib,
        "nonheap_used_bytes": 10 * mib, "nonheap_committed_bytes": 20 * mib, "nonheap_max_bytes": None,
        "jvm_used_bytes": 110 * mib, "jvm_committed_bytes": 320 * mib, "jvm_max_bytes": 1024 * mib,
        "process_used_bytes": 500 * mib, "process_virtual_bytes": 0,
    })
    stats = client.getMemoryStats()
    assert stats["heap_used"] == 100.0 and stats["heap_free"] == 200.0 and stats["heap_max"] == 1024.0
    assert stats["nonheap_max"] is None and "used" not in stats
    assert client.getMemoryStats("gib")["heap_max"] == 1.0
    assert client.getMemoryStats("b")["heap_used"] == 100 * mib
    with pytest.raises(ValueError, match="Unknown unit"):
        client.getMemoryStats("parsecs")


def test_meta_world_and_system(client, fake_server):
    fake_server.json_route("GET", "/server/meta", {"ok": True, "platform": "paper", "minecraft_version": "26.3",
                                                    "bridge_version": "5-alpha.1", "port": 1913, "protocol_version": 2})
    fake_server.json_route("GET", "/world/time", {"ok": True, "time": 6000, "full_time": 30000, "day": 1, "server_time": 1700000000})
    fake_server.json_route("GET", "/world/chunks", {"ok": True, "total": 4, "world": 1, "world_nether": 1, "world_the_end": 1, "custom:dim": 1})
    fake_server.json_route("GET", "/system/cpu", {"ok": True, "cpu_load": 0.5, "processors": 8})
    fake_server.json_route("GET", "/system/gc", {"ok": True, "gc_type": "G1", "gc_count": 3, "gc_time_ms": 9, "last_gc_pause_ms": 4, "avg_gc_pause_ms": 3})
    fake_server.json_route("GET", "/system/threads", {"ok": True, "current": 1, "peak": 2, "daemon": 3})
    fake_server.json_route("GET", "/system/uptime", {"ok": True, "uptime_ms": 1234})
    fake_server.json_route("GET", "/auth/check", {"ok": True, "token_id": "tok", "policy_id": "admin", "permissions": ["*"], "expiry": 0,
                                                    "allowed_ips": ["10.0.0.0/8"], "rate_limit": {"burst": 5, "rps": 2}, "allowed_commands": None})
    assert client.getPlatform() == "paper" and client.getBridgeVersion() == "5-alpha.1"
    assert client.getServerMeta()["protocol_version"] == 2
    assert client.getWorldTime() == 6000 and client.getWorldTimeInfo()["day"] == 1
    assert client.getLoadedChunks() == {"total": 4, "world": 1, "world_nether": 1, "world_the_end": 1, "custom:dim": 1}
    assert client.getCPUStats() == {"load": 0.5, "processors": 8}
    assert client.getGCStats()["gc_type"] == "G1"
    assert client.getThreadStats() == {"current": 1, "peak": 2, "daemon": 3}
    assert client.getUptime() == 1234
    assert client.getTokenInfo() == {"token_id": "tok", "policy_id": "admin", "permissions": ["*"], "expiry": 0,
                                     "allowed_ips": ["10.0.0.0/8"], "rate_limit": {"burst": 5, "rps": 2}, "allowed_commands": None,
                                     "usage": None, "created_tokens": None}, "an older server: the fields are there, without values"


def test_from_env(fake_server, monkeypatch):
    for name in ("HB_URL", "HB_TOKEN_ID", "HB_TOKEN_SECRET"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HB_TOKEN_ID", " ")
    with pytest.raises(ValueError, match="variables HB_URL, HB_TOKEN_ID, HB_TOKEN_SECRET$"):
        BridgeClient.fromEnv()
    monkeypatch.setenv("HB_URL", fake_server.url)
    monkeypatch.setenv("HB_TOKEN_ID", "tok")
    with pytest.raises(ValueError, match="variable HB_TOKEN_SECRET$"):
        BridgeClient.fromEnv()
    monkeypatch.setenv("HB_TOKEN_SECRET", SECRET + "\n")
    client = BridgeClient.fromEnv(max_retries=7)
    assert (client.base, client.credentials) == (fake_server.url, Credentials("tok", SECRET))
    assert client.transport.max_retries == 7
    monkeypatch.setenv("LOBBY_URL", "http://lobby")
    monkeypatch.setenv("LOBBY_TOKEN_ID", "other")
    monkeypatch.setenv("LOBBY_TOKEN_SECRET", SECRET)
    assert BridgeClient.fromEnv("LOBBY_").credentials.token_id == "other"


def test_limits_and_changes_of_created_tokens(client, fake_server):
    answer = {"ok": True, "token_id": "new", "token_secret": SECRET, "permissions": [], "expiry": 0}
    listed = {"token_id": "new", "name": "x"}
    fake_server.json_route("POST", "/auth/tokens", answer)
    fake_server.json_route("POST", "/auth/tokens/update", {"ok": True, "token": listed})
    fake_server.json_route("POST", "/auth/tokens/rotate", {**answer, "also_ended": 0, "previous_secret_until": 1700000600})
    client.createToken(["world.*"], rate_limit={"burst": 4, "rps": 2}, request_id="abcdefgh")
    assert client.updateToken("new", permissions=("a",), expires_in=timedelta(hours=1), name="x", rate_limit={"burst": 1, "rps": 1}) == listed
    client.updateToken("new", expires_in=0)
    client.updateToken("new", permissions=[])
    assert client.rotateToken("new", overlap=timedelta(minutes=10)).previous_secret_until == 1700000600
    client.rotateToken("new", overlap=0)
    assert [r.json() for r in fake_server.requests] == [
        {"permissions": ["world.*"], "rate_limit": {"burst": 4, "rps": 2}, "request_id": "abcdefgh"},
        {"token_id": "new", "permissions": ["a"], "expiry_seconds": 3600, "name": "x", "rate_limit": {"burst": 1, "rps": 1}},
        {"token_id": "new", "expiry_seconds": 0}, {"token_id": "new", "permissions": []},
        {"token_id": "new", "overlap_seconds": 600}, {"token_id": "new", "overlap_seconds": 0}]
    for wrong in (lambda: client.updateToken("new"), lambda: client.rotateToken(overlap=timedelta(0)),
                  lambda: client.createToken(["a"], timedelta(0))):
        with pytest.raises(ValueError):
            wrong()
    with pytest.raises(TypeError):
        client.updateToken("new", permissions="world.*")
    assert len(fake_server.requests) == 6


def test_hidden_players(client, fake_server):
    steve = {"name": "Steve", "uuid": "u"}
    fake_server.json_route("GET", "/players/hidden", {"ok": True, "players": [steve]})
    fake_server.json_route("POST", "/players/hidden", {"ok": True, "changed": True, "player": steve})
    assert client.getHiddenPlayers() == [steve]
    assert client.hidePlayer("Steve", uuid="u") is True and client.showPlayer("Steve") is True
    assert [r.json() for r in fake_server.requests[1:]] == [{"player": "Steve", "uuid": "u", "hidden": True}, {"player": "Steve", "hidden": False}]


def test_status_without_names(client, fake_server):
    fake_server.json_route("GET", "/server/status", {"ok": True, "tps": 20.0, "players_online": 3, "players": None, "heap_used_bytes": 1024 * 1024})
    assert client.getStatus() == {"tps": 20.0, "players_online": 3, "players": None, "heap_used": 1.0}


def test_create_token(client, fake_server):
    fake_server.json_route("POST", "/auth/tokens", {"ok": True, "token_id": "new", "token_secret": SECRET,
                                                    "permissions": ["players.list"], "expiry": 1700003600})
    token = client.createToken(["players.list"], timedelta(hours=1))
    assert isinstance(token, Credentials) and (token.token_id, token.token_secret) == ("new", SECRET)
    assert (token.permissions, token.expiry) == (("players.list",), 1700003600)
    assert SECRET not in repr(token)
    client.createToken(iter(["world.*"]))
    client.createToken(["world.*"], 0)
    client.createToken(["world.*"], timedelta(milliseconds=500))
    assert [r.json() for r in fake_server.requests] == [
        {"permissions": ["players.list"], "expiry_seconds": 3600}, {"permissions": ["world.*"]},
        {"permissions": ["world.*"], "expiry_seconds": 0}, {"permissions": ["world.*"], "expiry_seconds": 1}]


def test_manage_tokens(client, fake_server):
    listed = {"token_id": "a", "name": None, "created_by": "tok", "created_at": 1, "expiry": 0, "status": "active", "permissions": []}
    fake_server.json_route("GET", "/auth/tokens", {"ok": True, "tokens": [listed]})
    fake_server.json_route("POST", "/auth/tokens/revoke", {"ok": True, "changed": False, "token_id": "a", "also_ended": 0})
    fake_server.json_route("POST", "/auth/tokens/remove", {"ok": True, "changed": True, "token_id": "a", "also_ended": 0})
    fake_server.json_route("POST", "/auth/tokens", {"ok": True, "token_id": "a", "token_secret": SECRET, "permissions": [], "expiry": 0})
    assert client.listTokens() == [listed]
    assert client.revokeToken("a") is False and client.removeToken("a") is None
    client.createToken(["world.*"], name="dashboard")
    assert [r.json() for r in fake_server.requests[1:]] == [{"token_id": "a"}, {"token_id": "a"}, {"permissions": ["world.*"], "name": "dashboard"}]


def test_a_client_goes_on_with_its_own_new_secret(client, fake_server):
    new = "cd" * 32

    def rotate(h, rec):
        h.send_json(200, {"ok": True, "token_id": rec.json()["token_id"], "token_secret": new, "permissions": ["*"], "expiry": 0, "also_ended": 0})

    fake_server.route("POST", "/auth/tokens/rotate", rotate)
    fake_server.json_route("GET", "/ping", {"ok": True, "server_time": 1})
    stream = client.openStream()
    assert client.rotateToken("other").token_secret == new
    assert client.credentials.token_secret == SECRET, "the secret of another token replaced its own"
    assert client.rotateToken() == client.credentials and client.credentials.token_id == "tok"
    client.isOk()
    sent = fake_server.requests[-1].headers
    message = stringToSign("GET", "/ping", sent["X-Auth-Timestamp"], sent["X-Auth-Nonce"], "")
    assert sent["X-Auth-Signature"] == sign(bytes.fromhex(new), message)
    assert stream is not None and client.transport.credentials.token_secret == new


def test_create_token_errors(client, fake_server):
    for expires_in in (timedelta(0), timedelta(seconds=-1)):
        with pytest.raises(ValueError, match="positive"):
            client.createToken(["players.list"], expires_in)
    with pytest.raises(TypeError, match="not one string"):
        client.createToken("players.list")
    assert not fake_server.requests
    fake_server.json_route("POST", "/auth/tokens", {"ok": False, "error": "forbidden", "message": "no", "reason": "permission_not_held"}, status=403)
    with pytest.raises(HungerBridgeForbidden) as info:
        client.createToken(["server.run"])
    assert info.value.reason == "permission_not_held"
    fake_server.json_route("POST", "/auth/tokens", {"ok": True, "token_id": "new", "token_secret": SECRET + "00", "permissions": [], "expiry": 0})
    with pytest.raises(HungerBridgeProtocolError) as info:
        client.createToken(["server.run"])
    assert SECRET not in "".join(traceback.format_exception(info.value))


def test_run_command_wire_format_and_suppression_default(client, fake_server):
    fake_server.json_route("POST", "/server/run", {"ok": True, "output": ["line 1", "line 2"]})
    assert client.runCommand("list") == "line 1\nline 2"
    client.runCommand("text", False)                 # the reported call: positional show_console
    client.runCommand("say hi", show_console=True)
    bodies = [r.json() for r in fake_server.requests]
    assert bodies == [{"command": "list", "show_console": False}, {"command": "text", "show_console": False},
                      {"command": "say hi", "show_console": True}]


def test_run_command_timeout_is_raised(client, fake_server):
    fake_server.json_route("POST", "/server/run", {"ok": False, "error": "command_timeout",
                                                    "message": "Command did not complete within 5000 ms: x"}, status=504)
    with pytest.raises(HungerBridgeError) as info:
        client.runCommand("x")
    assert info.value.status == 504 and info.value.code == "command_timeout"


def test_broadcast_builds_valid_tellraw_json(client, fake_server):
    fake_server.json_route("POST", "/server/run", {"ok": True, "output": []})
    client.broadcast('a "quoted" \\ path\nnext', prefix="[HB] ")
    cmd = fake_server.requests[0].json()["command"]
    assert json.loads(cmd[len("tellraw @a "):]) == {"text": '[HB] a "quoted" \\ path\nnext'}


def test_log_with_logger_and_normalize(client, fake_server):
    def handler(h, rec):
        body = rec.json()
        h.send_json(200, {"ok": True, "message": "Hello" if body.get("normalize") else body["message"]})

    fake_server.route("POST", "/server/log", handler)
    assert client.log(message="example message", level="CUSTOMLEVEL", thread="CustomThread", logger="CustomLogger") == "example message"
    assert client.log("System chat: Hello", normalize=True) == "Hello"
    first, second = (r.json() for r in fake_server.requests)
    assert first == {"message": "example message", "level": "CUSTOMLEVEL", "thread": "CustomThread",
                     "logger": "CustomLogger", "normalize": False}
    assert second == {"message": "System chat: Hello", "level": "INFO", "normalize": True}


def test_stop_server(client, fake_server):
    fake_server.json_route("POST", "/server/stop", {"ok": True, "stopped": True})
    assert client.stopServer() is None
    assert fake_server.requests[0].json() == {}


def test_redeem_pickup(fake_server):
    fake_server.json_route("GET", "/pickup/abc", {"ok": True, "token_id": "new", "token_secret": SECRET})
    assert redeemPickup(f"{fake_server.url}/pickup/abc?passkey=pk") == Credentials(token_id="new", token_secret=SECRET)
    client = BridgeClient.fromPickup(f"{fake_server.url}/pickup/abc?passkey=pk", max_retries=0)
    assert client.credentials.token_id == "new" and client.base == fake_server.url
    # not in the URL, which proxies write to their access logs
    assert [(r.path, r.headers["X-Pickup-Passkey"]) for r in fake_server.requests] == [("/pickup/abc", "pk")] * 2


def test_redeem_pickup_of_a_server_that_only_knows_the_query(fake_server):
    def handler(h, rec):
        if "passkey=pk" in rec.path:
            h.send_json(200, {"ok": True, "token_id": "new", "token_secret": SECRET})
        else:
            h.send_json(401, {"ok": False, "error": "unauthorized", "reason": "missing_credentials"})

    fake_server.route("GET", "/pickup/abc", handler)
    assert redeemPickup(f"{fake_server.url}/pickup/abc?passkey=pk").token_id == "new"


def test_redeem_pickup_errors(fake_server):
    with pytest.raises(HungerBridgeNotFound):
        redeemPickup(f"{fake_server.url}/pickup/missing?passkey=pk")
    for incomplete in ("/pickup/x", "/pickup/?passkey=pk", "/pickup/x?passkey=", "/pickup/x?passkey=p%0Ak", "/pickup/x?passkey=%C3%BC"):
        with pytest.raises(ValueError):
            redeemPickup(fake_server.url + incomplete)
    fake_server.json_route("GET", "/pickup/old", {"ok": True, "token_id": "a", "token_secret": SECRET}, protocol="1")
    with pytest.raises(HungerBridgeProtocolError):
        redeemPickup(f"{fake_server.url}/pickup/old?passkey=pk")


def test_redeem_pickup_refuses_an_endless_response(fake_server):
    fake_server.json_route("GET", "/pickup/abc", {"ok": True, "token_id": "A" * (9 * 1024 * 1024), "token_secret": SECRET})
    with pytest.raises(HungerBridgeProtocolError) as exc:
        redeemPickup(f"{fake_server.url}/pickup/abc?passkey=pk")
    assert exc.value.code == "response_too_large"


def test_the_passkey_is_in_no_error(fake_server):
    # It can still be redeemed after most of them, and errors end up in logs and bug reports.
    passkey = "5ec2e7" * 8
    old = {"ok": False, "error": "unauthorized", "reason": "missing_credentials"}
    fake_server.route("GET", "/pickup/redirect", lambda h, r: h.send_json(302, {}, {"Location": f"http://192.0.2.1{r.path}?passkey={passkey}"}))
    fake_server.route("GET", "/pickup/hangs-up", lambda h, r: h.send_json(401, old) if "?" not in r.path else h.connection.shutdown(socket.SHUT_RDWR))
    for url in (f"{fake_server.url}/x?passkey={passkey}", f"http://127.0.0.1:9/pickup/x?passkey={passkey}",
                f"{fake_server.url}/pickup/redirect?passkey={passkey}", f"{fake_server.url}/pickup/hangs-up?passkey={passkey}"):
        with pytest.raises((HungerBridgeError, ValueError)) as info:
            redeemPickup(url)
        assert passkey not in "".join(traceback.format_exception(info.type, info.value, info.tb)), url
    assert [r.path.partition("?")[0] for r in fake_server.requests] == ["/pickup/redirect", "/pickup/hangs-up", "/pickup/hangs-up"]


def test_the_password_in_a_url_is_in_no_text(fake_server, caplog):
    # With it, requests signs in to a proxy in front of HungerBridge. Errors end up in logs and bug reports.
    token = {"token_id": "tok", "token_secret": SECRET}
    here, nowhere = fake_server.url.replace("//", "//me:5ec@2e7@"), "http://me:5ec@2e7@127.0.0.1:9"
    client = BridgeClient(here, **token)
    fake_server.json_route("GET", "/ping", {"ok": True})
    assert client.isOk() and fake_server.requests[0].headers["Authorization"] == "Basic bWU6NWVjQDJlNw=="
    fake_server.json_route("GET", "/ping", {}, status=302, headers={"Location": "/login"}, protocol=None)
    texts = [repr(client)]
    for call in (client.isOk, BridgeClient(nowhere, **token).isOk, lambda: next(BridgeClient(nowhere, **token).streamLogs(reconnect=False)),
                 lambda: redeemPickup(nowhere + "/pickup/x?passkey=a"), lambda: BridgeClient(nowhere[7:], **token)):
        with pytest.raises((HungerBridgeError, ValueError)) as info:
            call()
        texts.append("".join(traceback.format_exception(info.type, info.value, info.tb)))
    texts += caplog.messages
    assert not [text for text in texts if "2e7" in text]
    assert len([text for text in texts if "127.0.0.1" in text]) == len(texts) == 7


def test_status(client, fake_server):
    mib = 1024 * 1024
    fake_server.json_route("GET", "/server/status", {
        "ok": True, "tps": 20.0, "tps_1m": 19.9, "tps_5m": -1, "tps_15m": 20.0, "mspt": 3.5, "players_online": 1,
        "players_max": 20, "players": ["Steve"], "heap_used_bytes": 100 * mib, "heap_committed_bytes": 200 * mib,
        "heap_max_bytes": 1024 * mib, "process_used_bytes": 0, "uptime_ms": 5})
    assert client.getStatus() == {
        "tps": 20.0, "tps_1m": 19.9, "tps_5m": -1, "tps_15m": 20.0, "mspt": 3.5, "players_online": 1, "players_max": 20,
        "players": ["Steve"], "heap_used": 100.0, "heap_committed": 200.0, "heap_max": 1024.0, "process_used": 0.0, "uptime_ms": 5}
    assert client.getStatus("gib")["heap_max"] == 1.0


STEVE = {"name": "Steve", "uuid": "8667ba71-b85a-4004-af54-457a9734eed7"}


def test_player_info_signs_the_query(client, fake_server):
    fake_server.json_route("GET", "/players/info", {"ok": True, **STEVE, "online": False, "ban": None})
    assert client.getPlayerInfo("Steve & co") == {**STEVE, "online": False, "ban": None}
    request = fake_server.requests[0]
    path, _, query = request.path.partition("?")
    assert query == "player=Steve%20%26%20co"
    message = stringToSign("GET", path, request.headers["X-Auth-Timestamp"], request.headers["X-Auth-Nonce"], "", query)
    assert request.headers["X-Auth-Version"] == "2"
    assert request.headers["X-Auth-Signature"] == sign(bytes.fromhex(SECRET), message)


def test_player_actions_send_only_what_was_given(client, fake_server):
    for action in ("kick", "ban", "pardon", "whitelist", "message"):
        fake_server.json_route("POST", f"/players/{action}", {"ok": True, "changed": True, "player": STEVE, "expires": 7})
    fake_server.json_route("GET", "/players/whitelist", {"ok": True, "enabled": True, "players": [STEVE]})
    assert client.kickPlayer("steve") == STEVE
    client.kickPlayer("steve", "bye")
    assert client.banPlayer("steve") == {"changed": True, "player": STEVE, "expires": 7}
    client.banPlayer("steve", "spam", 60)
    client.banPlayer("steve", duration=timedelta(days=1), uuid=STEVE["uuid"])
    assert client.pardonPlayer("steve") is True
    assert client.whitelistAdd("steve", uuid=STEVE["uuid"]) is True
    client.whitelistRemove("steve")
    client.setWhitelist(True)
    client.setWhitelist(False)
    client.messagePlayer("steve", "hi")
    assert client.getWhitelist() == {"enabled": True, "players": [STEVE]}
    assert [(r.path[len("/players/"):], r.json()) for r in fake_server.requests if r.method == "POST"] == [
        ("kick", {"player": "steve"}),
        ("kick", {"player": "steve", "reason": "bye"}),
        ("ban", {"player": "steve"}),
        ("ban", {"player": "steve", "reason": "spam", "duration_seconds": 60}),
        ("ban", {"player": "steve", "duration_seconds": 86400, "uuid": STEVE["uuid"]}),
        ("pardon", {"player": "steve"}),
        ("whitelist", {"action": "add", "player": "steve", "uuid": STEVE["uuid"]}),
        ("whitelist", {"action": "remove", "player": "steve"}),
        ("whitelist", {"action": "on"}),
        ("whitelist", {"action": "off"}),
        ("message", {"player": "steve", "message": "hi"}),
    ]


@pytest.mark.parametrize("code", ["player_not_found", "player_not_online"])
def test_an_unknown_player_has_its_own_error(client, fake_server, code):
    fake_server.json_route("POST", "/players/kick", {"ok": False, "error": code, "message": "x"}, status=404)
    with pytest.raises(HungerBridgePlayerNotFound) as info:
        client.kickPlayer("nobody")
    assert info.value.code == code and isinstance(info.value, HungerBridgeNotFound)
