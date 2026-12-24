"""
Example 12: speak protocol v2 with nothing but the standard library.

    python 12_raw_protocol.py

Permissions: server.ping, server.log, server.stream
"""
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
