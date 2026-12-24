"""
Example 5: write your own lines into the server log and read them back.

    python 05_bot_logging.py

Permissions: server.log, server.stream
"""
import bridge

LOGGER = "NightlyBot"


def main(client):
    client.log("starting nightly maintenance", logger=LOGGER)
    client.log("world saved", level="BACKUP", thread="Backups", logger=LOGGER)
    relayed = client.log("System chat: maintenance in 5 minutes", normalize=True, logger=LOGGER)
    print(f"relayed as {relayed!r}")

    mine = []
    for event in client.streamLogs(history=50, timeout=5):
        if event.logger == LOGGER:
            print(f"{event.level:<7} {event.thread:<13} {event.message}")
            mine.append(event)
        if len(mine) == 3:
            break
    return mine


if __name__ == "__main__":
    with bridge.connect() as client:
        main(client)
