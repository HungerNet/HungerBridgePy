# 07 · Error relay

This builds on [04](../basics/04-console-watcher.md) (the stream) and [06](06-watchdog.md) (errors).

## What you will build

A program that collects the server's errors in the background and posts them to a webhook in batches.

Code: [examples/07_error_relay.py](../../../examples/07_error_relay.py). Permission: `server.stream`.

```text
2 error(s)
[14:03:11] [Server thread/ERROR]: Could not pass event PlayerJoinEvent to Shop v1.2
[14:03:12] [Server thread/ERROR]: Could not save data of Steve
```

## Step 1: a stream with callbacks

`streamLogs()` keeps your thread busy. `openStream()` doesn't: it runs in its own thread and calls you.

```python
stream = client.openStream(on_event=print)
stream.connect()
...                    # your program does other things here
stream.disconnect()
```

## Step 2: keep callbacks short

It is tempting to post to the webhook right in the callback. But the stream reads the next event only when the
callback returns. A slow webhook would hold up everything, and in the end the server disconnects a client that
doesn't keep up. So the callback only puts the event into a queue:

```python
errors = queue.Queue()

def onEvent(event):
    if event.level in ("ERROR", "FATAL"):
        errors.put(event)
```

The main thread empties the queue every few seconds. This also gives you batches: a plugin that logs 200
errors in a second causes one message, not 200.

## Step 3: notice when the stream ends

The stream reconnects by itself, but it gives up when that is pointless, for example after the token was
revoked. A background thread can't raise an error in your program, so it calls `on_close`:

```python
closed = queue.Queue()
stream = client.openStream(on_event=onEvent, on_close=closed.put)
...
if not closed.empty():
    raise closed.get()
```

Without this, the program would run on and never report anything again.

## Complete program

```python
import os
import queue
import time

import requests

import bridge


def send(text):
    url = os.environ.get("WEBHOOK_URL")
    if url:
        requests.post(url, json={"content": text[:2000], "allowed_mentions": {"parse": []}}, timeout=10).raise_for_status()
    else:
        print(text)


def main(client, send=send, interval=10, batches=None):
    errors = queue.Queue()
    closed = queue.Queue()

    def onEvent(event):
        if event.level in ("ERROR", "FATAL"):
            errors.put(event)

    stream = client.openStream(on_event=onEvent, on_close=closed.put)
    stream.connect()
    sent = 0
    try:
        while batches is None or sent < batches:
            time.sleep(interval)
            lines = [errors.get().line for _ in range(errors.qsize())]
            if lines:
                try:
                    send(f"{len(lines)} error(s)\n" + "\n".join(lines))
                except requests.RequestException as error:
                    # Not its text, which has the webhook's address: with that, anybody can post there.
                    print(f"could not send {len(lines)} error(s): {type(error).__name__}")
                sent += 1
            if not closed.empty():
                raise closed.get()
    finally:
        stream.disconnect()


if __name__ == "__main__":
    with bridge.connect() as client:
        try:
            main(client)
        except KeyboardInterrupt:
            pass
```

`{"content": "..."}` is the format of Discord webhooks, which allow 2000 characters. Without `allowed_mentions`, a line
with `@everyone` in it would notify everybody, and what players write can get into an error. Adapt `send()` to other
services. The address of a webhook is a secret like a token: whoever has it can post there.

## How it works

```
server ──SSE──► stream thread ──onEvent──► errors (queue) ──► main thread, every 10 s ──► send()
                     └──────────on_close──► closed (queue) ──► main thread: raise
```

- `queue.Queue` is made for passing things between threads. Don't share a plain list and other state without care:
  callbacks run at the same time as your main thread.
- `event.line` contains the stack trace, if there is one. `event.throwable` is only the stack trace.
- The stream's thread doesn't keep the program alive. When the main thread ends, everything ends.
- An exception in a callback is logged to the logger `hungerbridge`, and the stream goes on.
- `print()` in `onEvent` is fine for a test. `client.log(..., level="ERROR")` isn't: each error would cause the next.

## Next

[08 · Going async](08-going-async.md): the same ideas in an event loop.
