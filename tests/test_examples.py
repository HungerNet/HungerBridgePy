"""Runs every script in examples/ against the fake server, and checks that the tutorials show the same code."""

import ast
import asyncio
import hashlib
import importlib
import os
import re
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from hungerbridge import AsyncBridgeClient, BridgeClient, HungerBridgeAuthError
from hungerbridge.auth import sign, stringToSign

from conftest import SECRET, sse_event, sse_ready

ROOT = Path(__file__).parent.parent
EXAMPLES = ROOT / "examples"
TUTORIALS = sorted((ROOT / "docs" / "tutorials").glob("*/[0-9]*.md"))

MIB = 1024 * 1024
RESPONSES = {
    "/ping": {"server_time": 1_700_000_000_000},
    "/auth/check": {"token_id": "tok", "policy_id": "admin", "permissions": ["*"], "expiry": 0},
    "/server/meta": {"platform": "paper", "minecraft_version": "26.3", "bridge_version": "5-alpha.9", "port": 1913,
                     "protocol_version": 2},
    "/players/list": {"count": 2, "max": 20, "players": ["Steve", "Alex"]},
    "/world/tps": {"tps": 20.0, "tps_1m": 14.0, "tps_5m": 19.0, "tps_15m": 19.5},
    "/world/mspt": {"mspt": 58.1},
    "/world/chunks": {"total": 441, "world": 441},
    "/world/entities": {"total": 12, "world": 12},
    "/system/memory": {"heap_used_bytes": 950 * MIB, "heap_committed_bytes": 1000 * MIB, "heap_max_bytes": 1000 * MIB},
    "/system/cpu": {"cpu_load": 0.5, "processors": 8},
    "/system/uptime": {"uptime_ms": 7_200_000},
}


@pytest.fixture
def example(monkeypatch):
    monkeypatch.syspath_prepend(str(EXAMPLES))
    return importlib.import_module


@pytest.fixture
def server(fake_server):
    for path, fields in RESPONSES.items():
        fake_server.json_route("GET", path, {"ok": True, **fields})
    fake_server.json_route("POST", "/server/run", {"ok": True, "output": ["done"]})
    fake_server.route("POST", "/server/log", lambda h, r: h.send_json(200, {"ok": True, "message": r.json()["message"]}))
    fake_server.hold = threading.Event()
    yield fake_server
    fake_server.hold.set()


@pytest.fixture
def client(server):
    return BridgeClient(server.url, token_id="tok", token_secret=SECRET)


def stream(server, *events):
    """Serve events as the replay of the log stream, which then stays open."""
    def handler(h, rec):
        h.start_chunked()
        h.chunk("".join(events) + sse_ready(len(events), len(events)))
        server.hold.wait(20)

    server.route("GET", "/server/stream", handler)


def sent(server, path):
    return [r.json() for r in server.requests if r.path == path]


def test_token_file(example, client, tmp_path):
    bridge, path = example("bridge"), tmp_path / "token.json"
    with pytest.raises(SystemExit, match="01_first_script"):
        bridge.connect(path)
    bridge.save(client, path)
    assert os.name == "nt" or path.stat().st_mode & 0o777 == 0o600
    stored = bridge.connect(path, max_retries=0)
    assert (stored.base, stored.credentials, stored.transport.max_retries) == (client.base, client.credentials, 0)


def test_first_script(example, client, capsys):
    example("01_first_script").main(client)
    assert "HungerBridge 5-alpha.9 on paper 26.3" in capsys.readouterr().out


def test_remote_console(example, client, server, capsys):
    script = example("02_remote_console")
    script.main(client, ["list"])
    server.json_route("POST", "/server/run", {"ok": False, "error": "command_timeout"}, status=504)
    script.main(client, ["save-all"])
    assert capsys.readouterr().out == "done\n(no answer within 5 seconds; the command may still run)\n"


def test_health_report(example, client):
    assert example("03_health_report").main(client) == ["TPS 14.0 is below 18.0", "heap is 95% full"]


def test_console_watcher(example, client, server, capsys):
    stream(server, sse_event(1, "Steve joined the game"), sse_event(2, "Alex joined the game"),
           sse_event(3, "<Steve> Bob joined the game"), sse_event(4, "Steve left the game"),
           sse_event(5, "Can't keep up!", level="WARN"))
    assert example("04_console_watcher").main(client, timeout=0.5) == {"Alex"}
    assert "Can't keep up!" in capsys.readouterr().out


def test_bot_logging(example, client, server):
    stream(server, sse_event(1, "one", logger="NightlyBot"), sse_event(2, "unrelated"),
           sse_event(3, "two", logger="NightlyBot"), sse_event(4, "three", logger="NightlyBot"))
    assert [e.message for e in example("05_bot_logging").main(client)] == ["one", "two", "three"]
    assert sent(server, "/server/log")[1] == {"message": "world saved", "level": "BACKUP", "thread": "Backups",
                                              "logger": "NightlyBot", "normalize": False}


def test_watchdog(example, client, server):
    script = example("06_watchdog")
    answers = iter([(200, {"tps_1m": 20.0}), (200, {"tps_1m": 20.0}), (200, {"tps_1m": 9.0}), (500, {}), (200, {"tps_1m": -1})])

    def tps(h, rec):
        status, fields = next(answers)
        h.send_json(status, {"ok": status == 200, **fields})

    server.route("GET", "/world/tps", tps)
    assert script.main(client, interval=0, checks=5) == ["up", "lagging", "failing", "up"]
    assert script.check(BridgeClient("http://127.0.0.1:9", token_id="tok", token_secret=SECRET)) == "down"
    server.json_route("GET", "/world/tps", {"ok": False, "error": "unauthorized", "reason": "token_revoked"}, status=401)
    with pytest.raises(HungerBridgeAuthError):
        script.main(client, interval=0, checks=1)


def test_error_relay(example, client, server):
    script, batches = example("07_error_relay"), []
    stream(server, sse_event(1, "fine"), sse_event(2, "boom", level="ERROR"), sse_event(3, "bang", level="ERROR"))
    script.main(client, send=batches.append, interval=0.5, batches=1)
    assert len(batches) == 1 and batches[0].startswith("2 error(s)\n") and "boom" in batches[0]
    server.json_route("GET", "/server/stream", {"ok": False, "error": "unauthorized", "reason": "token_revoked"}, status=401)
    with pytest.raises(HungerBridgeAuthError):
        script.main(client, send=batches.append, interval=0.5)


def test_error_relay_to_a_webhook(example, client, server, monkeypatch, capsys):
    script = example("07_error_relay")
    monkeypatch.setenv("WEBHOOK_URL", f"{server.url}/hook/5ec2e7")
    for status in (200, 404):
        stream(server, sse_event(1, "@everyone", level="ERROR"))
        server.json_route("POST", "/hook/5ec2e7", {}, status=status)
        script.main(client, interval=0.5, batches=1)
    posted = [r.json() for r in server.requests if r.method == "POST"]
    assert len(posted) == 2 and all("@everyone" in p["content"] and p["allowed_mentions"] == {"parse": []} for p in posted)
    assert capsys.readouterr().out == "could not send 1 error(s): HTTPError\n"


def test_async_dashboard(example, client, server, capsys):
    script = example("08_async_dashboard")
    stream(server, sse_event(1, "hello"))
    with pytest.raises(asyncio.TimeoutError):
        asyncio.run(asyncio.wait_for(script.main(AsyncBridgeClient.wrap(client), interval=0.2), 1))
    out = capsys.readouterr().out
    assert "status  | TPS 14.0, MSPT 58.1, 2 online" in out and "hello" in out
    server.json_route("GET", "/server/stream", {"ok": False, "error": "forbidden"}, status=403)
    with pytest.raises(Exception, match="403"):
        asyncio.run(asyncio.wait_for(script.follow(AsyncBridgeClient.wrap(client)), 5))


def test_update_bridge(example, server, tmp_path, monkeypatch):
    jar = b"the new jar"
    version = {"id": "v", "version_number": "5-alpha.9", "version_type": "alpha", "status": "listed", "loaders": ["paper"],
               "game_versions": ["26.3"], "date_published": "2026-12-24T00:00:00Z",
               "files": [{"filename": "HungerBridge-5-alpha.9.jar", "url": f"{server.url}/jar", "primary": True, "size": len(jar),
                          "hashes": {"sha512": hashlib.sha512(jar).hexdigest()}}]}
    server.json_route("GET", "/project/hungerbridge", {"loaders": ["paper"], "game_versions": ["26.3"]})
    server.json_route("GET", "/project/hungerbridge/version", [version])
    monkeypatch.setattr("hungerbridge.releases.MODRINTH_API", server.url)

    def download(content):
        def handler(h, rec):
            h.start_chunked()
            h.chunk(content)
            h.end_chunked()
        server.route("GET", "/jar", handler)

    script, plugins = example("09_update_bridge"), tmp_path / "plugins"
    with pytest.raises(SystemExit, match="Is .* a paper server"):
        script.main(tmp_path, "26.3", "paper")
    plugins.mkdir()
    for name in ("HungerBridge-5-alpha.8.jar", "Other-1.0.jar"):
        (plugins / name).write_bytes(b"old")

    download("damaged")
    with pytest.raises(ValueError, match="checksum"):
        script.main(tmp_path, "26.3", "paper")
    assert sorted(p.name for p in plugins.iterdir()) == ["HungerBridge-5-alpha.8.jar", "Other-1.0.jar"]

    download(jar.decode())
    assert script.main(tmp_path, "26.3", "paper").read_bytes() == jar
    assert sorted(p.name for p in plugins.iterdir()) == ["HungerBridge-5-alpha.9.jar", "Other-1.0.jar"]
    script.main(tmp_path, "26.3", "paper")
    assert len([r for r in server.requests if r.path == "/jar"]) == 2, "an installed release was downloaded again"


def test_community_bot(example, client, server):
    stream(server, sse_event(1, "Steve joined the game"), sse_event(2, "<Steve> !tps"))
    example("community_bot").CommunityBot(client).run(timeout=1, interval=0.2)
    assert [body["command"] for body in sent(server, "/server/run")] == [
        'tellraw @a {"text": "[Bot] Welcome, Steve!"}', 'tellraw @a {"text": "[Bot] TPS: 14.0"}']
    assert [(body["message"], body["level"]) for body in sent(server, "/server/log")] == [("TPS is 14.0", "WARN")]


def test_community_bot_tests():
    result = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(EXAMPLES / "test_community_bot.py")],
                            capture_output=True, text=True, timeout=60, env={**os.environ, "PYTHONPATH": str(ROOT / "src")})
    assert result.returncode == 0, result.stdout + result.stderr


def test_raw_protocol(example, server):
    stream(server, sse_event(1, "hello"))
    lines = example("12_raw_protocol").main(server.url, "tok", SECRET)
    assert lines[-1] == "event: ready"
    for request in server.requests:
        path, _, query = request.path.partition("?")
        h = request.headers
        message = stringToSign(request.method, path, h["X-Auth-Timestamp"], h["X-Auth-Nonce"], request.body.decode(), query)
        assert h["X-Auth-Version"] == "2" and h["X-Auth-Signature"] == sign(bytes.fromhex(SECRET), message)


def test_create_token(example, client, server, tmp_path, capsys):
    script, path = example("13_create_token"), tmp_path / "other.token.json"
    server.json_route("POST", "/auth/tokens", {"ok": True, "token_id": "new", "token_secret": "cd" * 32,
                                               "permissions": ["players.list"], "expiry": 1_700_000_000})
    script.main(client, path, 1.5, ["players.list"])
    assert sent(server, "/auth/tokens") == [{"permissions": ["players.list"], "expiry_seconds": 5400, "name": "other.token.json"}]
    stored = example("bridge").connect(path)
    assert (stored.base, stored.credentials.token_id, stored.credentials.token_secret) == (client.base, "new", "cd" * 32)
    out = capsys.readouterr().out
    assert "token new for players.list until" in out and "cdcd" not in out
    server.json_route("POST", "/auth/tokens", {"ok": False, "error": "forbidden", "message": "no", "reason": "permission_not_held"}, status=403)
    with pytest.raises(SystemExit, match="permission_not_held"):
        script.main(client, path, 1, ["*"])


def test_manage_tokens(example, client, server, tmp_path, monkeypatch, capsys):
    script, bridge = example("14_manage_tokens"), example("bridge")
    own, other = tmp_path / "own.json", tmp_path / "other.json"
    monkeypatch.setattr(bridge, "TOKEN_FILE", own)
    server.json_route("GET", "/auth/tokens", {"ok": True, "tokens": [
        {"token_id": "abc", "name": "dashboard", "created_by": "tok", "created_at": 1_700_000_000, "expiry": 0, "status": "active",
         "permissions": ["players.list"]}]})
    server.route("POST", "/auth/tokens/rotate", lambda h, r: h.send_json(200, {
        "ok": True, "token_id": r.json()["token_id"], "token_secret": "cd" * 32, "permissions": [], "expiry": 0, "also_ended": 0}))
    for action in ("revoke", "remove"):
        server.json_route("POST", f"/auth/tokens/{action}", {"ok": True, "changed": True, "token_id": "abc", "also_ended": 0})
    script.main(client, ["list"])
    assert "abc  active   never" in (out := capsys.readouterr().out) and "dashboard" in out
    script.main(client, ["rotate", "abc", str(other)])
    assert bridge.connect(other).credentials.token_id == "abc" and not own.exists()
    script.main(client, ["revoke", "abc"])
    script.main(client, ["remove", "abc"])
    script.main(client, ["rotate-own"])
    assert (bridge.connect(own).credentials.token_id, bridge.connect(own).credentials.token_secret) == ("tok", "cd" * 32)
    assert "cdcd" not in capsys.readouterr().out
    for args in ([], ["rotate", "abc"], ["revoke"]):
        with pytest.raises(SystemExit, match="Usage"):
            script.main(client, args)
    server.json_route("POST", "/auth/tokens/revoke", {"ok": False, "error": "not_found", "message": "no", "reason": "token_not_found"}, status=404)
    with pytest.raises(SystemExit, match="token_not_found"):
        script.main(client, ["revoke", "somebody"])


@pytest.mark.parametrize("tutorial", TUTORIALS, ids=lambda path: path.stem)
def test_tutorial_shows_the_example(tutorial):
    """The complete program of a tutorial is the linked example without its docstring."""
    text = tutorial.read_text(encoding="utf-8")
    script = EXAMPLES / re.search(r"^Code: \[examples/([\w.]+)]", text, re.M).group(1)
    source = script.read_text(encoding="utf-8")
    code = "\n".join(source.splitlines()[ast.parse(source).body[0].end_lineno:]).strip()
    assert f"```python\n{code}\n```" in text, f"{script.name} and the complete program of {tutorial.name} differ"


def test_there_is_a_tutorial_for_every_example():
    linked = {re.search(r"^Code: \[examples/([\w.]+)]", t.read_text(encoding="utf-8"), re.M).group(1) for t in TUTORIALS}
    assert linked == {path.name for path in EXAMPLES.glob("*.py")} - {"bridge.py"}
