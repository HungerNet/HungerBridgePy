# Getting started

## What you need

- A Minecraft server with [HungerBridge](https://modrinth.com/project/hungerbridge) 5.x: the jar goes
  into `plugins/` (Paper, Purpur, Folia) or `mods/` (Fabric, NeoForge). `history` in
  [log streams](streaming.md) needs 5-alpha.7 or newer, everything else works with every 5.x.
- Python 3.9 or newer.

## Install

```bash
pip install hungerbridge
```

The package and the import are both called `hungerbridge`.

## Create a token

Every request is signed with a token. Tokens are created on the **server console**, for a policy
from HungerBridge's `policies.yaml`:

```text
/hb token create my-bot default
HungerBridge » Token created
  ✔ my-bot uses policy default
  • Pickup URL  /pickup/<uuid>?passkey=<hex>
  ▲ The pickup URL works once and expires in 5 minutes
```

The shipped `default` policy can read metrics but can't run commands, write to the log or follow the
console. [Tokens and permissions](tokens-and-permissions.md#policies) shows how to allow more.

## Connect

The console prints the path of the pickup URL. Put the address of your server in front of it:

```python
from hungerbridge import BridgeClient

client = BridgeClient.fromPickup("http://127.0.0.1:1913/pickup/<uuid>?passkey=<hex>")
print(client.credentials.token_id, client.credentials.token_secret)    # store both somewhere safe
```

The pickup works **once**. From then on, connect with the stored token:

```python
client = BridgeClient("http://127.0.0.1:1913", token_id="my-bot", token_secret="<64 hex characters>")
print(client.isOk(), client.getServerMeta())
```

In a program, better keep them out of the code. This reads the environment variables `HB_URL`, `HB_TOKEN_ID` and `HB_TOKEN_SECRET`:

```python
client = BridgeClient.fromEnv()
```

Creating a client sends nothing. A wrong address or token shows with the first request.

`BridgeClient` options, all keyword arguments (`fromPickup()` takes them too, except the token):

| Argument | Default | Description |
| --- | --- | --- |
| `url` | required | `http://` or `https://` and the address, without a path. The only positional argument. |
| `token_id`, `token_secret` | required | The two values from the pickup. |
| `max_retries` | `2` | Retries after HTTP 429 (rate limit). `0` turns them off. |
| `retry_backoff` | `1.0` | The n-th retry waits `n * retry_backoff` seconds, or longer if the server asks for it. |
| `min_interval` | `0.0` | Least time between two requests of this client, in seconds. |
| `timeout` | `(5, 30)` | Seconds, or `(connect, read)`. |
| `session` | a new one | Your own `requests.Session`, see [Errors and reliability](errors-and-reliability.md#proxies-and-certificates). |
| `cache_seconds` | `0` | Use the answer to a read again for that long, see [Errors and reliability](errors-and-reliability.md#keep-answers-for-a-moment). |

Close the connections when you are done, or use a `with` block:

```python
with BridgeClient("http://127.0.0.1:1913", token_id="my-bot", token_secret="...") as client:
    ...
```

## Reach a server on another machine

HungerBridge listens on `127.0.0.1` and accepts requests from its own machine only. Its API is
plain HTTP, so don't open the port to the internet: anyone on the way could read the console and
your commands. The quickest safe way is an SSH tunnel:

```bash
ssh -N -L 1913:127.0.0.1:1913 user@minecraft.example.com
```

While it runs, `http://127.0.0.1:1913` on your machine is the server's HungerBridge. For something
permanent, use a VPN or a reverse proxy with TLS and connect with `https://`. HungerBridge's README
has [configurations for Caddy and nginx](https://github.com/HungerNet/HungerBridge#remote-access).

## Your first script

```python
from hungerbridge import BridgeClient

with BridgeClient("http://127.0.0.1:1913", token_id="my-bot", token_secret="...") as client:
    meta = client.getServerMeta()
    players = client.getPlayerStats()
    print(f"{meta['platform']} {meta['minecraft_version']}: {players['count']}/{players['max']} players, TPS {client.getTPS('1m')}")
```

## If it doesn't work

| Error | Usual reason |
| --- | --- |
| `HungerBridgeConnectionError` | wrong address, the server is off, or HungerBridge didn't start (its log says why) |
| `HungerBridgeNotFound` from `fromPickup()` | the pickup was already used, or is older than 5 minutes. `/hb token rotate <id>` prints a new one |
| `HungerBridgeAuthError`, `reason` `invalid_credentials` | wrong token id or secret |
| `HungerBridgeAuthError`, `reason` `timestamp_out_of_range` | the clocks of the two machines are more than 5 minutes apart |
| `HungerBridgeForbidden`, `reason` `ip_not_allowed` | your address isn't in `ips` in `security.yaml` |
| `HungerBridgeForbidden` otherwise | the token's policy lacks the [permission](tokens-and-permissions.md#which-method-needs-what) |
| `HungerBridgeProtocolError` | HungerBridge is older than 5.x, or something else answers on that port |

Next: [Tokens and permissions](tokens-and-permissions.md), or follow the [tutorials](tutorials/README.md).
