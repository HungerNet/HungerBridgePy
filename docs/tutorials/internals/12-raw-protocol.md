# 12 · The raw protocol

You don't need this to use the library. It helps if you want to know what happens on the network, look for a problem in
a proxy, or write a client in another language.

## What you will build

A program that talks to HungerBridge without HungerBridgePy, with only Python's standard library: one GET, one POST and the log stream.

Code: [examples/12_raw_protocol.py](../../../examples/12_raw_protocol.py). Permissions: `server.ping`, `server.log`,
`server.stream`.

```text
{'ok': True, 'server_time': 1798129329228}
{'ok': True, 'message': 'signed by hand ✔'}
retry: 2000

id: 4027d6c7.16
event: log
data: {"seq":16,"time":1798129329234,"level":"INFO","thread":"HungerBridge","logger":"RawClient",...}

event: ready
```

## Step 1: what is signed

The signature covers everything that matters in a request, joined with line breaks:

```text
POST                                 method
/server/log                          path
                                     query string (empty here)
1798129329                           time, unix seconds
0b5c8e0c4d0f4f0f9f6d1b0e6c1f7a52     nonce, different for each request
{"logger":"RawClient","message":"signed by hand \u2714"}
```

```python
hmac.new(bytes.fromhex(token_secret), text.encode(), hashlib.sha256).hexdigest()
```

- The secret is hex. Decode it first; the key is 32 bytes, not 64 characters.
- The time and the nonce protect you from someone who records a request and sends it again. The server refuses old
  requests, and any nonce it has seen before.

## Step 2: the body has to match exactly

The server writes the JSON in its **canonical** form and compares the signature with that: keys sorted, no spaces,
everything outside ASCII as `\uXXXX`. In Python this is one line:

```python
json.dumps(payload, sort_keys=True, separators=(",", ":"))
```

This covers ordinary requests. The library's `canonical.py` also handles the rare cases, like the order of keys with
emoji in them.

## Step 3: headers

| Header | Value |
| --- | --- |
| `X-Auth-Id` | the token id |
| `X-Auth-Timestamp`, `X-Auth-Nonce` | the same values as in the signature |
| `X-Auth-Signature` | the signature, in hex |
| `X-Auth-Version` | `2`: the query string is signed too |

Without `X-Auth-Version`, the server expects version 1, which has no line for the query string. HungerBridgePy uses version 1
for requests without a query, because every HungerBridge 5.x understands it.

Every answer has the header `X-HungerBridge-Protocol: 2`. Check it, so that you notice when the protocol changes.

## Step 4: the stream

`GET /server/stream` is an answer that never ends, in the format of
[Server-Sent Events](https://developer.mozilla.org/en-US/docs/Web/API/Server-sent_events). Each event is a few lines followed
by an empty one. The replay comes first, then one `ready` event, then live events. `: keepalive` every 15 seconds shows that the
connection is alive.

To resume after an interruption, send the last `id` you received in the header `Last-Event-ID`.

## Complete program

```python
import hashlib
import hmac
import json
import time
import urllib.request
import uuid

import bridge


def signedRequest(url, token_id, token_secret, method, path, payload=None, query=""):
    body = "" if payload is None else json.dumps(payload, sort_keys=True, separators=(",", ":"))
    timestamp, nonce = str(int(time.time())), uuid.uuid4().hex
    lines = [method, path, query, timestamp, nonce, body]    # signature version 2
    signature = hmac.new(bytes.fromhex(token_secret), "\n".join(lines).encode(), hashlib.sha256).hexdigest()
    return urllib.request.Request(
        url + path + (f"?{query}" if query else ""),
        method=method,
        data=body.encode() if body else None,
        headers={
            "Content-Type": "application/json",
            "X-Auth-Version": "2",
            "X-Auth-Id": token_id,
            "X-Auth-Timestamp": timestamp,
            "X-Auth-Nonce": nonce,
            "X-Auth-Signature": signature,
        },
    )


def main(url, token_id, token_secret):
    def send(*args, **options):
        response = urllib.request.urlopen(signedRequest(url, token_id, token_secret, *args, **options), timeout=30)
        assert response.headers["X-HungerBridge-Protocol"] == "2"
        return response

    with send("GET", "/ping") as response:
        print(json.load(response))
    with send("POST", "/server/log", {"message": "signed by hand ✔", "logger": "RawClient"}) as response:
        print(json.load(response))

    lines = []
    with send("GET", "/server/stream", query="history=1") as response:
        for raw in response:
            line = raw.decode().rstrip("\r\n")
            print(line)
            lines.append(line)
            if line == "event: ready":    # the replay is over, live events would follow
                break
    return lines


if __name__ == "__main__":
    client = bridge.connect()
    main(client.base, client.credentials.token_id, client.credentials.token_secret)
```

## How it works

- This works, but it is not a client you should use. The library adds retries, typed errors, limits, reconnects and
  the resume. You can read all of it in about 1500 lines: [Architecture](../../architecture.md).
- To check your own implementation, use `tests/data/protocol-vectors.json` from this repository. It contains requests with
  the exact text to sign and the right signature. The tests of the Java server use the same file.
- The complete reference is HungerBridge's
  [ENDPOINTS.md](https://github.com/HungerNet/HungerBridge/blob/main/ENDPOINTS.md).

## Next

[13 · Tokens for other programs](13-tokens-for-other-programs.md): create tokens without the server console.
