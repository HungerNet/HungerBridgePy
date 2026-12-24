# 03 · Health report

This builds on [01](01-first-script.md).

## What you will build

A report of the game and the Java process, with warnings. It exits with status 1 if something is wrong, so
cron, CI or a monitoring tool can use it.

Code: [examples/03_health_report.py](../../../examples/03_health_report.py). Permissions: `players.list`,
`world.*`, `system.*`; the shipped `default` policy has them.

```text
game  TPS 14.0 (1m), 19.5 (15m), MSPT 58.1, 2/20 players
world 441 chunks, 12 entities
java  heap 950/1000 MiB, CPU 50%, up 2.0 h
WARNING TPS 14.0 is below 18.0
WARNING heap is 95% full
```

## Step 1: is the game keeping up?

```python
tps = client.getTPSStats()    # {'current': 20.0, '1m': 19.9, '5m': 19.8, '15m': 19.7}
mspt = client.getMSPT()
```

Minecraft wants 20 ticks per second (TPS), so a tick may take 50 milliseconds. MSPT is how long it really
takes. The current TPS value jumps around; the average over a minute is better for a warning.

## Step 2: mind the -1

A metric that isn't available is `-1`, for example right after the start. Without a check, "unknown"
would look like a terrible lag:

```python
if 0 <= tps["1m"] < TPS_WARNING:
```

## Step 3: is Java running out of memory?

```python
memory = client.getMemoryStats()    # MiB; getMemoryStats("gib") for GiB
```

`heap_used` compared to `heap_max` (your `-Xmx`) shows how full the heap is. It goes up and down all the
time, so a single high value isn't a problem yet. If every report says 90% or more, the server needs more memory.

## Complete program

```python
import bridge

TPS_WARNING = 18.0
HEAP_WARNING = 0.9


def main(client):
    tps = client.getTPSStats()
    players = client.getPlayerStats()
    memory = client.getMemoryStats()
    cpu = client.getCPUStats()
    hours = client.getUptime() / 3_600_000

    print(f"game  TPS {tps['1m']} (1m), {tps['15m']} (15m), MSPT {client.getMSPT()}, {players['count']}/{players['max']} players")
    print(f"world {client.getLoadedChunks()['total']} chunks, {client.getLoadedEntities()['total']} entities")
    print(f"java  heap {memory['heap_used']:.0f}/{memory['heap_max']:.0f} MiB, CPU {cpu['load']:.0%}, up {hours:.1f} h")

    warnings = []
    if 0 <= tps["1m"] < TPS_WARNING:
        warnings.append(f"TPS {tps['1m']} is below {TPS_WARNING}")
    if memory["heap_used"] > memory["heap_max"] * HEAP_WARNING:
        warnings.append(f"heap is {memory['heap_used'] / memory['heap_max']:.0%} full")
    for warning in warnings:
        print(f"WARNING {warning}")
    return warnings


if __name__ == "__main__":
    with bridge.connect() as client:
        warnings = main(client)
    raise SystemExit(1 if warnings else 0)
```

Run it every five minutes with cron, which sends you the output by mail if mail is set up:

```text
*/5 * * * * cd /home/me/bots && python3 03_health_report.py > /tmp/health.txt || cat /tmp/health.txt
```

## How it works

- Every getter is one request and nothing is cached, so each value is from right now. This report sends eight
  requests. A token may send 10 at once and 5 per second after that; if you exceed it, the client waits
  and repeats the request by itself.
- `getLoadedChunks()` and `getLoadedEntities()` also have a number for each dimension: `world`, `world_nether`,
  `world_the_end`.
- If the server is off, the script stops with a `HungerBridgeConnectionError`, and that is also a status
  other than 0. Tutorial [06](../bots/06-watchdog.md) handles this properly.

The [Metrics](../../metrics.md) guide lists everything you can ask for.

## Next

[04 · Console watcher](04-console-watcher.md): stop asking and start listening.
