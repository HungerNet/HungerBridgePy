# HungerBridgePy tutorials

Fourteen tutorials in three tracks. Each one builds a small, complete program and then explains the part
of the library that makes it work. Work through them in order: every tutorial uses what the previous ones
introduced. The [reference guides](../README.md#reference-guides) list every method; the tutorials teach how the
pieces fit together.

```
Track 1: the basics             Track 2: building bots          Track 3: under the hood

01 First script                 06 Watchdog                     11 Testing your bot
02 Remote console       ──►     07 Error relay          ──►     12 The raw protocol
03 Health report                08 Going async                  13 Tokens for other programs
04 Console watcher              09 Updating HungerBridge        14 Managing tokens
05 Logging from your bot        10 Capstone: community bot
```

## Track 1: the basics

| # | Tutorial | You build | You learn |
| --- | --- | --- | --- |
| 01 | [First script](basics/01-first-script.md) | a script that connects and remembers its token | pickups, `BridgeClient`, storing a token |
| 02 | [Remote console](basics/02-remote-console.md) | a console you can use from anywhere | `runCommand()`, output, timeouts |
| 03 | [Health report](basics/03-health-report.md) | a report with warnings for cron or CI | metrics, `-1`, one request per call |
| 04 | [Console watcher](basics/04-console-watcher.md) | a log of joins, leaves and problems | `streamLogs()`, `LogEvent`, safe matching |
| 05 | [Logging from your bot](basics/05-bot-logging.md) | a maintenance bot with its own log lines | `log()`, levels, loggers, `normalize` |

## Track 2: building bots

Programs that run for weeks have to survive restarts, network problems and bad days.

| # | Tutorial | You build | You learn |
| --- | --- | --- | --- |
| 06 | [Watchdog](bots/06-watchdog.md) | an alarm for outages and lag | which errors to retry and which not |
| 07 | [Error relay](bots/07-error-relay.md) | a background relay to a webhook | `openStream()`, callbacks, queues |
| 08 | [Going async](bots/08-going-async.md) | an asyncio dashboard | `AsyncBridgeClient`, streams in an event loop |
| 09 | [Updating HungerBridge](bots/09-updating-hungerbridge.md) | an installer that checks what it downloads | `findRelease()`, checksums |
| 10 | [Capstone: community bot](bots/10-community-bot.md) | a bot that answers chat commands | everything together |

## Track 3: under the hood

| # | Tutorial | You build | You learn |
| --- | --- | --- | --- |
| 11 | [Testing your bot](internals/11-testing-your-bot.md) | tests for the community bot | testing without a Minecraft server |
| 12 | [The raw protocol](internals/12-raw-protocol.md) | a client from scratch | signatures, Server-Sent Events |
| 13 | [Tokens for other programs](internals/13-tokens-for-other-programs.md) | a script that hands out short-lived tokens | `createToken()`, least privilege |
| 14 | [Managing tokens](internals/14-managing-tokens.md) | a tool that lists, rotates and revokes them | `listTokens()`, `rotateToken()`, replacing your own secret |

## Conventions used in the tutorials

- The code is in [examples/](../../examples/README.md) and is tested. All scripts share the small file
  `bridge.py` from tutorial 01, so work in that folder or put `bridge.py` next to your own scripts.
- `http://127.0.0.1:1913` stands for your server's HungerBridge. For a server on another machine see
  [Getting started](../getting-started.md#reach-a-server-on-another-machine).
- Each tutorial names the permissions it needs. A token with the policy `admin` (`"*"`) can do all of them.
- Methods are camelCase (`runCommand()`), parameters are snake_case (`show_console=`).
