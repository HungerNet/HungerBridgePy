# Examples

The programs of the [tutorials](../docs/tutorials/README.md). You need a server with
[HungerBridge](https://modrinth.com/project/hungerbridge) 5.x and a token
([how to create one](../docs/tutorials/basics/01-first-script.md#step-2-create-a-token)).

```bash
pip install hungerbridge
```

```bash
python 01_first_script.py "http://127.0.0.1:1913/pickup/<id>?passkey=<hex>"
```

This stores the token in `hungerbridge.json` next to the scripts. git ignores the file; don't share it. All other
scripts use it.

| Script | Shows | Changes something on the server? | Tutorial |
| --- | --- | --- | --- |
| [bridge.py](bridge.py) | storing and loading the token, used by the other scripts | | 01 |
| [01_first_script.py](01_first_script.py) | pickup, server information, players | no | 01 |
| [02_remote_console.py](02_remote_console.py) | commands and their output | **what you type** | 02 |
| [03_health_report.py](03_health_report.py) | TPS, memory, CPU, warnings | no | 03 |
| [04_console_watcher.py](04_console_watcher.py) | following the console with `streamLogs()` | no | 04 |
| [05_bot_logging.py](05_bot_logging.py) | writing log lines and finding them again | log lines | 05 |
| [06_watchdog.py](06_watchdog.py) | which errors to retry | no | 06 |
| [07_error_relay.py](07_error_relay.py) | a background stream and a webhook | no | 07 |
| [08_async_dashboard.py](08_async_dashboard.py) | asyncio with `AsyncBridgeClient` | no | 08 |
| [09_update_bridge.py](09_update_bridge.py) | finding, checking and installing a release | **replaces the jar** | 09 |
| [community_bot.py](community_bot.py) | a complete bot | chat messages, log lines | 10 |
| [test_community_bot.py](test_community_bot.py) | testing a bot without a server | no | 11 |
| [12_raw_protocol.py](12_raw_protocol.py) | the protocol without the library | a log line | 12 |
| [13_create_token.py](13_create_token.py) | a token for another program | **a new token** | 13 |
| [14_manage_tokens.py](14_manage_tokens.py) | listing, rotating and ending tokens | **tokens** | 14 |

`tests/test_examples.py` runs all of them against a fake server.
