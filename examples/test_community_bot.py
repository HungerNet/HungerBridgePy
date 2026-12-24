"""
Example 11: tests for the community bot, without a Minecraft server.

    pip install pytest
    pytest test_community_bot.py
"""
from unittest.mock import create_autospec

import pytest

from community_bot import LOGGER, CommunityBot
from hungerbridge import BridgeClient, HungerBridgeConnectionError, LogEvent


def event(message, logger="net.minecraft.server.MinecraftServer", level="INFO"):
    line = f"[12:00:00] [Server thread/{level}]: {message}"
    return LogEvent(seq=1, time=1_700_000_000_000, level=level, thread="Server thread", logger=logger,
                    message=message, line=line, epoch="test")


@pytest.fixture
def client():
    client = create_autospec(BridgeClient, instance=True)
    client.getTPS.return_value = 20.0
    client.getPlayerStats.return_value = {"count": 2, "max": 20, "players": ["Steve", "Alex"]}
    return client


@pytest.mark.parametrize("message, answer", [
    ("Steve joined the game", "Welcome, Steve!"),
    ("<Steve> !tps", "TPS: 20.0"),
    ("[Not Secure] <Steve> !players", "2/20 online: Steve, Alex"),
])
def test_answers(client, message, answer):
    CommunityBot(client).handle(event(message))
    client.broadcast.assert_called_once_with(answer, prefix="[Bot] ")


@pytest.mark.parametrize("message, logger", [
    ("<Steve> Alex joined the game", "net.minecraft.server.MinecraftServer"),    # said in chat, didn't happen
    ("<Steve> !stop", "net.minecraft.server.MinecraftServer"),                   # not one of the bot's commands
    ("Steve joined the game", LOGGER),                                           # the bot's own line
])
def test_ignores(client, message, logger):
    CommunityBot(client).handle(event(message, logger))
    client.broadcast.assert_not_called()


def test_lag_is_logged_once(client):
    bot = CommunityBot(client)
    for tps in (20.0, 12.0, 11.0, 19.0, -1):
        client.getTPS.return_value = tps
        bot.checkLag()
    assert [call.args[0] for call in client.log.call_args_list] == ["TPS is 12.0", "TPS is 19.0"]


def test_survives_an_unreachable_server(client):
    client.streamLogs.return_value = [event("Steve joined the game"), event("Alex joined the game")]
    client.broadcast.side_effect = [HungerBridgeConnectionError("restarting"), ""]
    CommunityBot(client).run()
    assert client.broadcast.call_count == 2
