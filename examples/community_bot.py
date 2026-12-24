"""
Example 10: a community bot. Welcomes players, answers !tps and !players, and logs lag.

    python community_bot.py    # Ctrl+C to stop

Permissions: server.stream, server.log, players.list, world.tps, server.run (for the chat messages)
"""
import logging
import re
import threading

import bridge
from hungerbridge import HungerBridgeError

LOGGER = "CommunityBot"
JOIN = re.compile(r"(\w+) joined the game")
CHAT = re.compile(r"(?:\[Not Secure] )?<(\w+)> !(\w+)")

log = logging.getLogger("community_bot")


class CommunityBot:
    def __init__(self, client):
        self.client = client
        self.lagging = False
        self.stopping = threading.Event()
        self.commands = {"tps": self.tps, "players": self.players}

    # -- chat commands

    def tps(self):
        return f"TPS: {self.client.getTPS('1m')}"

    def players(self):
        stats = self.client.getPlayerStats()
        return f"{stats['count']}/{stats['max']} online: {', '.join(stats['players'])}"

    # -- console events

    def handle(self, event):
        if event.logger == LOGGER:
            return
        joined = JOIN.fullmatch(event.message)
        chat = CHAT.fullmatch(event.message)
        if joined:
            self.say(f"Welcome, {joined.group(1)}!")
        elif chat and chat.group(2) in self.commands:
            self.say(self.commands[chat.group(2)]())

    def say(self, message):
        self.client.broadcast(message, prefix="[Bot] ")

    # -- lag monitor

    def checkLag(self):
        tps = self.client.getTPS("1m")
        lagging = 0 <= tps < 15
        if lagging != self.lagging:
            self.lagging = lagging
            self.client.log(f"TPS is {tps}", level="WARN" if lagging else "INFO", logger=LOGGER)

    def monitor(self, interval):
        while not self.stopping.wait(interval):
            self.attempt(self.checkLag)

    # -- running

    def attempt(self, action, *args):
        """One failed request (a restart, a timeout) must not stop the bot."""
        try:
            action(*args)
        except HungerBridgeError as error:
            log.warning("%s failed: %s", action.__name__, error)

    def run(self, timeout=None, interval=30):
        threading.Thread(target=self.monitor, args=(interval,), daemon=True).start()
        try:
            for event in self.client.streamLogs(timeout=timeout):
                self.attempt(self.handle, event)
        finally:
            self.stopping.set()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s: %(message)s")
    with bridge.connect(max_retries=5, min_interval=0.2) as client:
        try:
            CommunityBot(client).run()
        except KeyboardInterrupt:
            pass
