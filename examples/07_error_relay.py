"""
Example 7: collect errors in the background and send them on in batches.

    python 07_error_relay.py                                 # prints the batches
    WEBHOOK_URL=https://... python 07_error_relay.py         # posts them as {"content": "..."}

Permissions: server.stream
"""
import os
import queue
import time

import requests

import bridge


def send(text):
    url = os.environ.get("WEBHOOK_URL")
    if url:
        requests.post(url, json={"content": text[:2000]}, timeout=10).raise_for_status()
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
                    print(f"could not send {len(lines)} error(s): {error}")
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
