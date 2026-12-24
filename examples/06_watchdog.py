"""
Example 6: a watchdog that reports when the server goes down, comes back or lags.

    python 06_watchdog.py    # Ctrl+C to stop

Permissions: world.tps
"""
import itertools
import time

import bridge
from hungerbridge import (
    HungerBridgeAuthError,
    HungerBridgeConnectionError,
    HungerBridgeError,
    HungerBridgeForbidden,
    HungerBridgeProtocolError,
)

#: Trying again doesn't help: someone has to fix the token, the policy or the versions.
FATAL = (HungerBridgeAuthError, HungerBridgeForbidden, HungerBridgeProtocolError)


def check(client):
    """'up', 'lagging', 'down' or 'failing'. Raises the errors in FATAL."""
    try:
        tps = client.getTPS("1m")
    except FATAL:
        raise
    except HungerBridgeConnectionError:
        return "down"
    except HungerBridgeError as error:
        print(f"unexpected answer: {error}")
        return "failing"
    return "lagging" if 0 <= tps < 15 else "up"


def main(client, interval=10, checks=None):
    changes = []
    for _ in itertools.count() if checks is None else range(checks):
        state = check(client)
        if not changes or changes[-1] != state:
            print(f"{time.strftime('%H:%M:%S')} server is {state}")
            changes.append(state)
        time.sleep(interval)
    return changes


if __name__ == "__main__":
    with bridge.connect(timeout=(3, 10)) as client:
        try:
            main(client)
        except FATAL as error:
            raise SystemExit(f"giving up: {error}")
        except KeyboardInterrupt:
            pass
