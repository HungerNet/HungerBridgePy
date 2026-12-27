# Errors and reliability

## Errors

Everything that goes wrong with a server is a `HungerBridgeError`:

| Exception | When | Try again? |
| --- | --- | --- |
| `HungerBridgeConnectionError` | the server (or Modrinth) can't be reached, or didn't answer in time | yes, later |
| `HungerBridgeRateLimit` | 429, still too many requests after all retries. See `retry_after` (seconds) and `rate_limit` | yes, later |
| `HungerBridgeAuthError` | 401, see `reason` below | no |
| `HungerBridgeForbidden` | 403, the policy lacks a permission, your address isn't allowed (`reason` `ip_not_allowed`, `ip_not_allowed_for_token`), the command isn't (`command_not_allowed`), or `createToken()` asked for too much (`permission_not_held`, `expiry_too_late`, `rate_limit_too_high`, `too_many_tokens`) or reused a `request_id` (`request_id_used`), or `rotateToken()` for an ended token (`token_not_active`) | no |
| `HungerBridgeNotFound` | 404, a used or expired pickup, no such release, or a token that yours did not create (`token_not_found`) | no |
| `HungerBridgePlayerNotFound` | 404, a kind of `HungerBridgeNotFound`: the server doesn't know the player, or they are offline (`code`) | no |
| `HungerBridgeProtocolError` | the server isn't HungerBridge 5.x, redirects to another address (`code` `redirect`), or sent something invalid or far too large (`response_too_large`, `event_too_large`, `replay_too_large`) | no |
| `HungerBridgeError` | everything else, see `status` and `code` | depends |

Invalid arguments (a secret that isn't 64 hex characters, an unknown TPS window or memory unit) are a
`ValueError`, before anything is sent.

Each error has:

| Attribute | Example |
| --- | --- |
| `status` | `504`, or `None` if there was no answer |
| `code` | `'command_timeout'`, `'bad_request'`, `'too_many_clients'` |
| `reason` | `'token_expired'`, often `None` |
| `message` | the text, also `str(error)` |
| `body` | the server's whole answer, a dict or `None` |

```python
from hungerbridge import HungerBridgeAuthError, HungerBridgeConnectionError, HungerBridgeError

try:
    print(client.runCommand("list"))
except HungerBridgeConnectionError:
    print("the server is offline")
except HungerBridgeAuthError as error:
    print(f"check the token: {error.reason}")
except HungerBridgeError as error:
    print(f"{error.status} {error.code}: {error}")
```

Reasons of `HungerBridgeAuthError`:

| `reason` | Fix |
| --- | --- |
| `invalid_credentials` | wrong token id or secret; also after `/hb token rotate` or `remove` |
| `token_expired`, `token_revoked` | create or rotate the token. One from `createToken()` is also revoked with the token that created it |
| `timestamp_out_of_range` | the clocks are more than 5 minutes apart (`skew-seconds`); synchronise them |
| `nonce_replay` | a request arrived twice, usually because a proxy repeats requests |
| `query_not_signed` | update this library to 2-dev.3 or newer |
| `auth_version_too_old` | set `min-auth-version: 1` in `security.yaml`; this library uses version 2 only where a query string needs it |

## Retries

Only HTTP 429 is retried automatically, up to `max_retries` times. The server refuses such a request before
it does anything, so repeating it is always safe. If the server asks to wait for more than a minute, you get the
error at once.

A lost connection is **not** retried, because the library can't know whether your command ran. Repeat reads
as you like; think first before you repeat `runCommand()`. `createToken()` is safe to repeat with a
[`request_id`](tokens-and-permissions.md#create-tokens-from-your-program). After `rotateToken()` for your own token the new secret may be lost, see
[tutorial 14](tutorials/internals/14-managing-tokens.md#step-4-your-own-secret). Log streams are the exception, they
[reconnect by themselves](streaming.md#reconnects).

## Rate limits

HungerBridge's defaults are 5 requests per second for a token and 10 for an address. Short bursts may be
twice as large. Both are set in `security.yaml`, and
a policy can have its own limit for tokens.

```python
client = BridgeClient(url, token_id=..., token_secret=..., min_interval=0.2, max_retries=5)
```

`min_interval=0.2` spaces the requests of this client so that they stay below the limit. Several clients
with the same token share the token's limit but don't know about each other.

`client.rate_limit` says how much was left at the last answer (HungerBridge 5-beta.2 and newer). Reading it sends nothing:

```python
client.getStatus()
client.rate_limit          # RateLimit(limit=10, remaining=9, reset=1)
```

`limit` is how many requests can be sent at once, `remaining` how many are left right now, and in `reset` seconds it is the full number again.
It is `None` before the first request, for older servers and for a token without a limit. It is about the token only: the
limit of your address is separate.

## Keep answers for a moment

A web page or a bot often asks the same thing many times in a row. With `cache_seconds`, the client answers that by itself:

```python
client = BridgeClient(url, token_id=..., token_secret=..., cache_seconds=5)
client.getStatus()    # asks the server
client.getStatus()    # the same answer, for 5 seconds
```

It is off by default. Only reads (`get...()`) are kept, each with its arguments, and threads that ask at the same time share one
request. When the client changes something, it forgets all of them. It can't know what others change, so
an answer can be up to `cache_seconds` old. `isOk()`, `getPing()`, `getServerTime()`, `getTokenInfo()` and `listTokens()` always ask.

## Timeouts

`timeout=(5, 30)`: 5 seconds to connect, 30 to wait for the answer. Keep the second number above 5, the time
the server gives a command. Log streams don't use this option; they notice a dead connection after 45 seconds.

## Threads

One client can be used by several threads. Each stream has its own thread and its own connection. In
asyncio, use `AsyncBridgeClient`, see [tutorial 08](tutorials/bots/08-going-async.md).

## Proxies and certificates

The library uses [requests](https://requests.readthedocs.io), so its environment variables work everywhere:
`HTTPS_PROXY`, `NO_PROXY`, and `REQUESTS_CA_BUNDLE` for your own certificate authority.

A `session=` that you pass is used for normal requests only. Pickups and log streams open their own
connections and don't see its settings, so prefer the environment variables.

Redirects are not followed, because the signed request would go to an address that you didn't choose. If a proxy
in front of HungerBridge redirects from `http://` to `https://`, use the `https://` address.

## Logging

Retries, reconnects and lost events go to the logger `hungerbridge`:

```python
import logging

logging.basicConfig(level=logging.INFO)
logging.getLogger("hungerbridge").setLevel(logging.DEBUG)
```

| Level | What |
| --- | --- |
| `DEBUG` | a request is repeated after a 429 |
| `INFO` | a stream reconnects, or the server restarted |
| `WARNING` | a stream lost events, or stopped with an error |
| `ERROR` | one of your callbacks raised an exception |
