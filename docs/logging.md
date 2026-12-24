# Logging

```python
client.log("starting nightly maintenance", logger="NightlyBot")
client.log("world saved", level="BACKUP", thread="Backups", logger="NightlyBot")
```

```text
[02:00:00] [HungerBridge/INFO]: [NightlyBot] starting nightly maintenance
[02:00:04] [Backups/BACKUP]: [NightlyBot] world saved
```

The lines go to the server's console, its log file and the [log stream](streaming.md).

| Argument | Default | Rules |
| --- | --- | --- |
| `message` | required | up to 32768 characters, no control characters except tab and newline |
| `level` | `"INFO"` | `INFO`, `WARN`, `ERROR`, `DEBUG`, `TRACE`, or your own name: letters, digits and `_`, starting with a letter, up to 32 characters |
| `thread` | `"HungerBridge"` | 1 to 64 characters |
| `logger` | `"HungerBridge"` | 1 to 64 characters |
| `normalize` | `False` | see below |

Your own levels are written in upper case and are always shown; they rank between `INFO` and `WARN`.
`DEBUG` and `TRACE` are usually hidden by the server's log settings.

An invalid value raises `HungerBridgeError` with status 400, and nothing is logged.

The layout above is that of Fabric's console and of the log stream. Paper prints
`[02:00:04 BACKUP]: [NightlyBot] world saved`, and NeoForge has its own layout as well.

## Plain text from decorated messages

Text from a chat bridge or another server may carry Minecraft's decorations. `normalize=True` lets the
server reduce it to plain text. `log()` returns what was logged:

```python
client.log("System chat: Hello", normalize=True)                              # 'Hello'
client.log("§aHello §lworld", normalize=True)                                 # 'Hello world'
client.log('{"text":"Hello ","extra":[{"text":"world"}]}', normalize=True)    # 'Hello world'
```

It flattens JSON text components, and removes `§` codes, colour escapes and leading decorations such as
`System chat:`, `[System]`, `[CHAT]`, `[Not Secure]`, `[Server]` and `[Rcon]`.

## Use Python's logging module

A small handler sends your program's own log to the server:

```python
import logging

class BridgeHandler(logging.Handler):
    LEVELS = {"WARNING": "WARN", "CRITICAL": "ERROR"}

    def __init__(self, client):
        super().__init__()
        self.client = client

    def emit(self, record):
        try:
            level = self.LEVELS.get(record.levelname, record.levelname)
            self.client.log(self.format(record), level=level, logger=record.name)
        except Exception:
            self.handleError(record)

logging.getLogger("NightlyBot").addHandler(BridgeHandler(client))
```

Each record is one request, so use it for a few important lines. Don't add it to the root logger or
to `hungerbridge` and `urllib3`: these log while a request is sent, which would send another one.
