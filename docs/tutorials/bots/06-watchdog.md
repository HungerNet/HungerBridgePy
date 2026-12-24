# 06 · Watchdog

This builds on [track 1](../README.md#track-1-the-basics). The scripts there stop at the first error. From here
on, programs run for weeks and have to deal with it.

## What you will build

A watchdog that tells you when the server goes down, comes back or lags, once for each change.

Code: [examples/06_watchdog.py](../../../examples/06_watchdog.py). Permission: `world.tps`.

```text
14:00:02 server is up
14:31:12 server is down
14:32:02 server is up
18:05:42 server is lagging
```

## Step 1: know your errors

Every error is a `HungerBridgeError`. What you should do depends on which one:

| Error | Meaning | What to do |
| --- | --- | --- |
| `HungerBridgeConnectionError` | offline, restarting, network problem | wait and try again |
| `HungerBridgeRateLimit` | too fast, even after the automatic retries | slow down |
| `HungerBridgeAuthError` | the token is wrong, expired or revoked | stop, a person has to fix it |
| `HungerBridgeForbidden` | the policy doesn't allow this | stop |
| `HungerBridgeProtocolError` | not HungerBridge 5.x | stop |
| `HungerBridgeError` | anything else, for example a 500 | report it, try again |

A program that retries a revoked token forever only fills the log. One that gives up on a restart is useless.

## Step 2: put them into groups

```python
FATAL = (HungerBridgeAuthError, HungerBridgeForbidden, HungerBridgeProtocolError)

try:
    tps = client.getTPS("1m")
except FATAL:
    raise
except HungerBridgeConnectionError:
    return "down"
except HungerBridgeError as error:
    return "failing"
```

The order matters. `HungerBridgeError` matches every other class, so it has to be last.

## Step 3: report changes only

```python
if not changes or changes[-1] != state:
```

A message every 10 seconds is one that nobody reads.

## Complete program

```python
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
```

Instead of `print()`, send the message to where you will see it, for example a webhook as in the
[next tutorial](07-error-relay.md).

## How it works

- `connect(timeout=(3, 10))` makes the watchdog notice sooner: 3 seconds to connect and 10 for an answer, instead of
  5 and 30.
- The client repeats requests by itself only after a 429, because the server has done nothing in that case.
  After a lost connection nobody knows whether the request arrived. `getTPS()` is safe to repeat;
  `runCommand("give Steve diamond")` isn't.
- The limits are your choice. If the TPS move around 15 all the time, you'll get many messages. Report "up"
  only above 17, for example, or after several good checks in a row.

All errors and their fields: [Errors and reliability](../../errors-and-reliability.md).

## Next

[07 · Error relay](07-error-relay.md): follow the console in the background.
