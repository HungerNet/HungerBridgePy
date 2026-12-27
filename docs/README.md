# HungerBridgePy documentation

## Tutorials

Start here if you are new: [tutorials/](tutorials/README.md), 14 tutorials in three tracks.

| Track | Tutorials |
| --- | --- |
| 1. The basics | [01 First script](tutorials/basics/01-first-script.md) · [02 Remote console](tutorials/basics/02-remote-console.md) · [03 Health report](tutorials/basics/03-health-report.md) · [04 Console watcher](tutorials/basics/04-console-watcher.md) · [05 Logging from your bot](tutorials/basics/05-bot-logging.md) |
| 2. Building bots | [06 Watchdog](tutorials/bots/06-watchdog.md) · [07 Error relay](tutorials/bots/07-error-relay.md) · [08 Going async](tutorials/bots/08-going-async.md) · [09 Updating HungerBridge](tutorials/bots/09-updating-hungerbridge.md) · [10 Community bot](tutorials/bots/10-community-bot.md) |
| 3. Under the hood | [11 Testing your bot](tutorials/internals/11-testing-your-bot.md) · [12 The raw protocol](tutorials/internals/12-raw-protocol.md) · [13 Tokens for other programs](tutorials/internals/13-tokens-for-other-programs.md) · [14 Managing tokens](tutorials/internals/14-managing-tokens.md) |

## Reference guides

1. [Getting started](getting-started.md): install, create a token, connect, reach a remote server
2. [Tokens and permissions](tokens-and-permissions.md): pickups, storing, creating and managing tokens, policies, which method needs which permission
3. [Commands](commands.md): run commands, read their output, broadcast, stop the server
4. [Metrics](metrics.md): players, TPS, world, memory, CPU and the rest
5. [Players](players.md): look up, message, kick and ban players, whitelist
6. [Logging](logging.md): write to the server log with your own level, thread and logger
7. [Log streaming](streaming.md): follow the console with an iterator or with callbacks
8. [Game events](events.md): joins, chat, deaths, low TPS and more
9. [Releases](releases.md): find HungerBridge jars on Modrinth
10. [Errors and reliability](errors-and-reliability.md): exceptions, retries, rate limits, timeouts, threads

## Migration and architecture

- [Migrating from 1.x to 2.0](../MIGRATING.md)
- [Architecture](architecture.md): for contributors, including the protocol and the tests

Runnable examples: [examples/](../examples/README.md).

The server side (installing the plugin or mod, `config.yaml`, `security.yaml`, the HTTP endpoints)
is documented in [HungerBridge](https://github.com/HungerNet/HungerBridge). To manage a server
through a Calagopus panel as well, use [CalagoAPI](https://github.com/HungerNet/CalagoAPI), which
builds on this library.

The public classes and most methods have docstrings, so `help()` works in a Python shell:

```python
help(BridgeClient)
help(client.streamLogs)
```
