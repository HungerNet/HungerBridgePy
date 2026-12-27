# 13 · Tokens for other programs

You need HungerBridge 5-beta.1 or newer for this one.

## What you will build

A script that creates a token for another program: only the permissions that program needs, and only for some hours.
You don't have to go to the server console for it.

Code: [examples/13_create_token.py](../../../examples/13_create_token.py). Permissions: `tokens.create`, and those that you hand
out.

```text
$ python 13_create_token.py dashboard.token.json 24 players.list world.tps
dashboard.token.json: token 3f9d0c5a7b1e4d2c8a6f0e9b7c5d3a10 for players.list, world.tps until 2026-12-28 14:05
```

## Step 1: a policy that may create tokens

`tokens.create` has to be in the policy by its name; only `"*"` includes it as well. In `policies.yaml`:

```yaml
policies:
  - id: issuer
    default-expiry: 0
    permissions: ["tokens.create", "players.list", "world.tps"]
```

Run `/hb reload` and `/hb token create issuer issuer` on the server console, and redeem the pickup with
[01_first_script.py](../basics/01-first-script.md) or `BridgeClient.fromPickup()`.

List what you want to hand out, and nothing else. A token can only give away what it has itself, so this policy is also the most
that any of the new tokens can do.

## Step 2: create the token

```python
token = client.createToken(["players.list"], timedelta(hours=24))
```

The result is a `Credentials` object with two more fields, `permissions` and `expiry`. Its `repr()` leaves the secret
out. The server doesn't keep the secret and won't show it again, so store it at once.

If you ask for too much, you get a `HungerBridgeForbidden`:

| `reason` | Why |
| --- | --- |
| `None` | your own token lacks `tokens.create` |
| `permission_not_held` | your token doesn't have this permission. For a wildcard such as `world.*` it needs the same wildcard, or `*` |
| `expiry_too_late` | your token expires before the new one would |
| `too_many_tokens` | 100 tokens that began with yours are in use |

## Step 3: hand it over

The script uses `save()` from `bridge.py`, which writes a file that only you can read. The other program needs one line:

```python
client = bridge.connect("dashboard.token.json")
```

If it runs as another user or on another machine, send the file over an encrypted connection such as `scp`, not in a chat or
an e-mail. The answer of the server has the secret in it too, so reach a server on another machine
[through a tunnel or with TLS](../../getting-started.md#reach-a-server-on-another-machine).

## Complete program

```python
import sys
import time
from datetime import timedelta
from pathlib import Path

import bridge
from hungerbridge import BridgeClient, HungerBridgeForbidden


def main(client, path, hours, permissions):
    try:
        token = client.createToken(permissions, timedelta(hours=hours), name=Path(path).name)
    except HungerBridgeForbidden as error:
        raise SystemExit(f"not created: {error.message}")
    with BridgeClient(client.base, token_id=token.token_id, token_secret=token.token_secret) as other:
        bridge.save(other, path)
    expires = time.strftime("%Y-%m-%d %H:%M", time.localtime(token.expiry))
    print(f"{path}: token {token.token_id} for {', '.join(token.permissions)} until {expires}")
    return token


if __name__ == "__main__":
    if len(sys.argv) < 4:
        raise SystemExit("Usage: python 13_create_token.py <file> <hours> <permission> [<permission> ...]")
    with bridge.connect() as own:
        main(own, sys.argv[1], float(sys.argv[2]), sys.argv[3:])
```

## How it works

- **The new token never gets ahead of yours.** It has your policy, with its `allowed-ips` and `allowed-commands`. If you take a
  permission out of the policy later, the new token loses it as well.
- **It ends with yours.** After `/hb token revoke`, `rotate` or `remove` for your token, the ones it created stop working too. If
  your secret leaks, one command is enough. It also means that you need new ones after a planned rotation.
- **Both share one rate limit**, unless the policy has [`created-tokens`](../../tokens-and-permissions.md#many-tokens), so a busy program can slow yours down. Give a program that needs a lot its own token from the
  console.
- To stop only one of them, use `/hb token revoke <id>` with the id that the script prints, or do it from a program as in the
  next tutorial. `/hb token list` shows which token created it, and its name: the script uses the name of the file.
- Run it once a day, for example with cron, and the other program always has a fresh token. The old one expires on its own.

See also [Tokens and permissions](../../tokens-and-permissions.md#create-tokens-from-your-program).

## Next

[14 · Managing tokens](14-managing-tokens.md): list, rotate and revoke them.
