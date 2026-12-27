# Architecture

This page is for contributors.

## Repositories

| Repository | Owns |
| --- | --- |
| [HungerBridge](https://github.com/HungerNet/HungerBridge) | the plugin/mod: endpoints, authentication, policies, the protocol. Its [ENDPOINTS.md](https://github.com/HungerNet/HungerBridge/blob/main/ENDPOINTS.md) is the source of truth |
| HungerBridgePy (this one) | the Python side of the protocol, typed errors, streams, pickups, finding releases |
| [CalagoAPI](https://github.com/HungerNet/CalagoAPI) | the panel. Its `calagoapi-minecraft` package uses `BridgeClient` as `server.bridge` |

Nothing about panels belongs here, and CalagoAPI contains no protocol code. The only dependency is `requests`.

## Modules

```
aio.py     AsyncBridgeClient                  the same for asyncio: runs BridgeClient in threads
client.py  BridgeClient, redeemPickup()       what users call; turns answers into plain Python values
├── transport.py   Transport                  one signed request: throttle, retry 429, check protocol, map errors
│   ├── auth.py        Credentials, signing
│   ├── cache.py       AnswerCache             keeps answers to reads (cache_seconds)
│   └── canonical.py   canonical JSON, query and path: the exact bytes that are signed
└── stream.py      Stream, EventStream        Server-Sent Events, reconnect, resume
releases.py    findRelease(), BridgeRelease    Modrinth, independent of the rest
exceptions.py  protocol.py  units.py          errors, protocol constants, byte units
```

Rules:

1. Functions and methods are camelCase; parameters, attributes and dict keys are snake_case.
2. `client.py` contains no HTTP details, `transport.py` nothing about single endpoints.
3. Getters return plain values and dicts with the server's names. A value the server doesn't know stays
   `-1` or `None`.
4. A new nonce and timestamp are made for every attempt. Signed headers are never reused.
5. Nothing is retried that may have had an effect.

## A request

```
client.runCommand("list")
└─ Transport.request("POST", "/server/run", {"command": "list", "show_console": false})
   ├─ canonicalBody()      {"command":"list","show_console":false}     this exact text is signed and sent
   ├─ buildAuthHeaders()   X-Auth-Id, X-Auth-Timestamp, X-Auth-Nonce, X-Auth-Signature
   ├─ readCapped()         at most 8 MiB after decompression, else HungerBridgeProtocolError
   ├─ checkProtocol()      no redirect, and X-HungerBridge-Protocol must be 2, else HungerBridgeProtocolError
   ├─ 429                  wait, sign again, repeat
   └─ errorFor()           other errors become typed exceptions
```

## Signatures

The signature is HMAC-SHA256 with the token's 32-byte secret, over these lines joined with `\n`:

| Version | Lines | Used for |
| --- | --- | --- |
| 1 | method, path, timestamp, nonce, body | requests without a query string |
| 2 (`X-Auth-Version: 2`) | method, path, **query**, timestamp, nonce, body | requests with one: `/server/stream?history=N`, `/players/info?player=N` |

`canonical.py` must produce the same bytes as the Java server. The details that matter (key order, escapes,
characters outside the BMP) are in its docstring, and `tests/data/protocol-vectors.json` holds test vectors that
both repositories share. [Tutorial 12](tutorials/internals/12-raw-protocol.md) builds a request by hand.

## Streams

`Stream` owns one worker thread, which runs `_streamOnce()` in a loop:

- The first connection asks for `?history=N`. Later ones send `Last-Event-ID: <epoch>.<seq>` instead.
- The server sends the replay, then one `ready` event, then live events. The replay is held back until `ready`,
  so that `on_history` gets it as one list.
- `PERMANENT_ERRORS` end the loop, everything else is retried with a growing, slightly random delay.
- `disconnect()` closes the socket from outside, because the worker is blocked in a read most of the time.

`streamLogs()` is a `Stream` whose callbacks fill a queue. When the queue is full, the oldest events are dropped.

## Compatibility

`PROTOCOL_VERSION` and `BRIDGE_MAJOR` in `protocol.py` belong together: HungerBridge raises its major version exactly
when the protocol changes. `findRelease()` offers only that major version.

## Adding an endpoint

1. Add it to HungerBridge, including ENDPOINTS.md.
2. Add a method with a docstring to `client.py`, the same one to `aio.py`, and a test to `tests/test_client.py`.
3. Add it to `tests/test_live.py`, which checks it against the real server.
4. Document it: the matching guide in `docs/`, the
   [permission table](tokens-and-permissions.md#which-method-needs-what) and the table in the
   [README](../README.md#api).

## Tests

```bash
pip install -e ".[test]"
pytest
```

These run offline, against a small HTTP server in `tests/conftest.py`:

| File | Covers |
| --- | --- |
| `test_canonical.py`, `test_auth.py` | signing, with the shared test vectors |
| `test_transport.py`, `test_client.py` | requests, retries, errors, every method |
| `test_stream.py`, `test_stream_logs.py`, `test_stream_events.py` | parsing, reconnects, resuming, `streamLogs()`, `streamEvents()` |
| `test_aio.py`, `test_cache.py` | asyncio (also that no method is missing), `cache_seconds`, `rate_limit` |
| `test_releases.py` | Modrinth, with a fake API |
| `test_examples.py` | every script in `examples/`, and that each tutorial shows the same code as its example |

Two suites are off by default:

- `pytest -m live tests/test_live.py` needs a server: set `HB_PICKUP_URL`, or `HB_URL`, `HB_TOKEN_ID` and
  `HB_TOKEN_SECRET`. No Minecraft is needed: `./gradlew :common:standaloneBridge` in the HungerBridge repository runs
  the real HTTP code with a fake game and prints a pickup URL. Set `HB_OPENAPI` to HungerBridge's `api/openapi.yaml` to
  check every response against it (`tests/openapi.py`).
- `HB_MODRINTH=1 pytest -m modrinth` asks the real Modrinth.

The code in a tutorial's "Complete program" is the example without its docstring. After you change an
example, copy the code into the tutorial; the test fails until both are the same.

## Releases

A push to `main` runs the tests, then publishes the version in `version.yaml` to PyPI and GitHub, unless that version
already exists. Changes to the documentation alone don't need a new version.
