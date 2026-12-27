"""``cache_seconds`` and ``rate_limit``."""

import threading
import time

import pytest

from hungerbridge import BridgeClient, HungerBridgeError, HungerBridgeRateLimit, RateLimit
from hungerbridge import cache as cache_module
from hungerbridge.cache import AnswerCache

from conftest import SECRET


class Clock:
    now = 100.0

    def __call__(self):
        return self.now


def test_answers_are_kept_for_a_while():
    clock = Clock()
    cache = AnswerCache(5, clock)
    loads = []

    def load():
        loads.append(1)
        return {"n": [len(loads)]}

    first = cache.get("a", load)
    first["n"].append("changed by the caller")
    assert cache.get("a", load) == {"n": [1]} and cache.get("b", load) == {"n": [2]}
    clock.now += 4.9
    assert cache.get("a", load) == {"n": [1]}
    clock.now += 0.2
    assert cache.get("a", load) == {"n": [3]}
    cache.clear()
    assert cache.get("a", load) == {"n": [4]}
    assert not cache._loading


def test_errors_and_answers_from_before_a_change_are_not_kept():
    cache = AnswerCache(5)

    def fail():
        raise HungerBridgeError("no")

    with pytest.raises(HungerBridgeError):
        cache.get("a", fail)

    def overtaken():
        cache.clear()
        return "old"

    assert cache.get("a", overtaken) == "old" and cache.get("a", lambda: "new") == "new"


def test_the_cache_has_an_end(monkeypatch):
    monkeypatch.setattr(cache_module, "MAX_ANSWERS", 3)
    cache = AnswerCache(5)
    for key in range(10):
        cache.get(key, lambda: key)
    assert list(cache._answers) == [7, 8, 9]


def test_threads_share_one_request():
    cache = AnswerCache(5)
    loads = []

    def load():
        loads.append(1)
        time.sleep(0.2)
        return "answer"

    answers = []
    threads = [threading.Thread(target=lambda: answers.append(cache.get("a", load))) for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert answers == ["answer"] * 5 and len(loads) == 1


def test_a_client_with_a_cache(fake_server):
    def paths():
        seen = [r.path for r in fake_server.requests]
        fake_server.requests.clear()
        return seen

    fake_server.json_route("GET", "/world/tps", {"ok": True, "tps": 20.0, "tps_1m": 20.0, "tps_5m": 20.0, "tps_15m": 20.0})
    fake_server.json_route("GET", "/players/info", {"ok": True, "name": "x"})
    fake_server.json_route("GET", "/ping", {"ok": True, "server_time": 1})
    fake_server.json_route("GET", "/auth/tokens", {"ok": True, "tokens": []})
    fake_server.json_route("POST", "/server/run", {"ok": True, "output": []})
    client = BridgeClient(fake_server.url, token_id="tok", token_secret=SECRET, cache_seconds=30)
    client.getTPS(), client.getTPS("1m"), client.getTPSStats()
    assert paths() == ["/world/tps"]
    client.getPlayerInfo("a"), client.getPlayerInfo("b"), client.getPlayerInfo("a")
    assert paths() == ["/players/info?player=a", "/players/info?player=b"]
    client.isOk(), client.getPing(), client.listTokens(), client.listTokens()
    assert paths() == ["/ping", "/ping", "/auth/tokens", "/auth/tokens"]
    client.runCommand("list"), client.getTPS()
    assert paths() == ["/server/run", "/world/tps"]
    plain = BridgeClient(fake_server.url, token_id="tok", token_secret=SECRET)
    plain.getTPS(), plain.getTPS()
    assert paths() == ["/world/tps"] * 2
    with pytest.raises(ValueError):
        BridgeClient(fake_server.url, token_id="tok", token_secret=SECRET, cache_seconds=-1)


def test_rate_limit(fake_server):
    def headers(limit, remaining, reset):
        return {"X-RateLimit-Limit": str(limit), "X-RateLimit-Remaining": str(remaining), "X-RateLimit-Reset": str(reset)}

    answers = [(200, headers(10, 9, 1)), (200, {}), (429, {"Retry-After": "2", **headers(10, 0, 5)}), (429, {"Retry-After": "1"})]

    def ping(h, rec):
        status, extra = answers.pop(0)
        h.send_json(status, {"ok": status == 200, "server_time": 1, "error": "rate_limited"}, headers=extra)

    fake_server.route("GET", "/ping", ping)
    client = BridgeClient(fake_server.url, token_id="tok", token_secret=SECRET, max_retries=0)
    assert client.rate_limit is None
    client.isOk()
    assert client.rate_limit == RateLimit(limit=10, remaining=9, reset=1)
    client.isOk()
    assert client.rate_limit.remaining == 9, "an answer without the headers says nothing new"
    with pytest.raises(HungerBridgeRateLimit) as info:
        client.isOk()
    assert info.value.rate_limit == client.rate_limit == RateLimit(10, 0, 5) and info.value.retry_after == 2
    with pytest.raises(HungerBridgeRateLimit) as info:
        client.isOk()
    assert info.value.rate_limit is None
