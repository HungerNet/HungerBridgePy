"""
Example 4: follow the console and pick out joins, leaves and problems.

    python 04_console_watcher.py    # Ctrl+C to stop

Permissions: server.stream
"""
import re

import bridge

PLAYER = re.compile(r"(\w+) (joined|left) the game")
PROBLEMS = {"WARN", "ERROR", "FATAL"}


def main(client, history=50, timeout=None):
    online = set()
    for event in client.streamLogs(history=history, timeout=timeout):
        match = PLAYER.fullmatch(event.message)
        if match:
            name, action = match.groups()
            if action == "joined":
                online.add(name)
            else:
                online.discard(name)
            print(f"{name} {action}, online now: {', '.join(sorted(online)) or 'nobody'}")
        elif event.level in PROBLEMS:
            print(event.line)
    return online


if __name__ == "__main__":
    with bridge.connect() as client:
        try:
            main(client)
        except KeyboardInterrupt:
            pass
