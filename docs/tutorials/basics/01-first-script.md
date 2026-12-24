# 01 · First script

This is the starting point: you need Python 3.9 or newer, and a Minecraft server with
[HungerBridge](https://modrinth.com/project/hungerbridge) 5.x whose console you can use.

## What you will build

A script that connects to your server and prints what it is, what your token may do and who is online.
It asks for a token once and remembers it.

Code: [examples/01_first_script.py](../../../examples/01_first_script.py), and
[examples/bridge.py](../../../examples/bridge.py), which every tutorial uses.

```text
HungerBridge 5-alpha.9 on paper 1.21.11
token my-bot uses policy admin: *
2/20 players: Steve, Alex
```

## Step 1: install

```bash
pip install hungerbridge
```

## Step 2: create a token

HungerBridge answers signed requests only. The signature needs a **token**, and what a token may do is
decided by a **policy** on the server. These tutorials also run commands and read the console, which the
shipped `default` policy doesn't allow. Add a policy to HungerBridge's `policies.yaml`:

```yaml
policies:
  # keep the policies that are already here
  - id: admin
    default-expiry: 0
    permissions: ["*"]
```

Then type on the server console:

```text
/hb reload
/hb token create my-bot admin
```

It answers with a **pickup URL**, `/pickup/<uuid>?passkey=<hex>`. It works once, for 5 minutes. The token
itself never appears on the console.

> `admin` is full control over your server. It is fine for learning on a test server. For a real program, choose
> only [the permissions it needs](../../tokens-and-permissions.md#policies).

## Step 3: redeem the pickup

Put your server's address in front of the path:

```python
from hungerbridge import BridgeClient

client = BridgeClient.fromPickup("http://127.0.0.1:1913/pickup/<uuid>?passkey=<hex>")
print(client.getPlayers())
```

`BridgeClient` is the only object you need. Every method of it sends one request and returns plain Python
values.

## Step 4: remember the token

Run that script again and it fails with `HungerBridgeNotFound`, because the pickup is used up. The token
it gave you is valid from now on, so store it. Save this as `bridge.py`:

```python
import json
import os
from pathlib import Path

from hungerbridge import BridgeClient

TOKEN_FILE = Path(__file__).with_name("hungerbridge.json")


def save(client, path=TOKEN_FILE):
    """Store the URL and token of client in a file that only you can read."""
    data = {"url": client.base, "token_id": client.credentials.token_id, "token_secret": client.credentials.token_secret}
    with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as file:
        json.dump(data, file, indent=2)


def connect(path=TOKEN_FILE, **options):
    """A client for the stored token (options: see BridgeClient)."""
    if not Path(path).exists():
        raise SystemExit(f"No token in {path} yet. Run: python 01_first_script.py <pickup URL>")
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return BridgeClient(data["url"], token_id=data["token_id"], token_secret=data["token_secret"], **options)
```

`save()` creates the file so that only you can read it. If your project is a git repository, add
`hungerbridge.json` to `.gitignore` before anything else.

## Complete program

```python
import sys

import bridge
from hungerbridge import BridgeClient


def main(client):
    meta = client.getServerMeta()
    token = client.getTokenInfo()
    players = client.getPlayerStats()
    print(f"HungerBridge {meta['bridge_version']} on {meta['platform']} {meta['minecraft_version']}")
    print(f"token {token['token_id']} uses policy {token['policy_id']}: {', '.join(token['permissions'])}")
    print(f"{players['count']}/{players['max']} players: {', '.join(players['players']) or 'nobody'}")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        bridge.save(BridgeClient.fromPickup(sys.argv[1]))
    with bridge.connect() as client:
        main(client)
```

The first time, pass the pickup URL. The quotes matter, because `?` and `&` mean something to your shell:

```bash
python 01_first_script.py "http://127.0.0.1:1913/pickup/<uuid>?passkey=<hex>"
```

After that:

```bash
python 01_first_script.py
```

## How it works

```
/hb token create ──► pickup URL ──► fromPickup() ──► token_id + token_secret ──► hungerbridge.json
                     (once)                                                           │
                                     signed requests ◄── BridgeClient ◄── connect() ──┘
```

- The secret signs each request and is never sent again. Someone who sees a request can neither read the
  secret from it nor send the request a second time.
- The answers aren't encrypted, though. Over a network, use a tunnel or HTTPS:
  [Getting started](../../getting-started.md#reach-a-server-on-another-machine).
- `getPlayerStats()` returns the count, the maximum and the names from **one** request.
  `getPlayerCount()` and `getMaxPlayers()` would be two.
- The `with` block closes the HTTP connections at the end.

## Next

[02 · Remote console](02-remote-console.md): run commands and read their output.
