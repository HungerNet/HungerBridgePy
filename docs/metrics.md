# Metrics

Each method sends one request and returns the current value; nothing is cached. When you need several
values of one area, use the `...Stats()` method: `getPlayerStats()` is one request, `getPlayerCount()`
plus `getMaxPlayers()` are two.

## Everything for a dashboard

```python
client.getStatus()
# {'tps': 20.0, 'tps_1m': 19.9, 'tps_5m': 19.8, 'tps_15m': 19.7, 'mspt': 12.4, 'players_online': 2, 'players_max': 20,
#  'players': ['Steve', 'Alex'], 'heap_used': 950.0, 'heap_committed': 2048.0, 'heap_max': 4096.0,
#  'process_used': 2900.0, 'uptime_ms': 7200000}
```

One request, so prefer it if you poll. Memory is in MiB; `getStatus("gib")` changes the unit. It needs the permission
`server.status` and HungerBridge 5-alpha.10 or newer. With `server.status.basic`, `players` is `None` instead of the names. If
you ask very often, see [`cache_seconds`](errors-and-reliability.md#keep-answers-for-a-moment).

## Players

```python
client.getPlayers()        # ['Steve', 'Alex']
client.getPlayerCount()    # 2
client.getMaxPlayers()     # 20
client.getPlayerStats()    # {'count': 2, 'max': 20, 'players': ['Steve', 'Alex']}
```

The server caps the list of names (`players.max-list` in `config.yaml`, 50 by default). `count` is always
the real number, so don't use `len(client.getPlayers())`.

## Performance

```python
client.getTPS()            # 20.0, the current value
client.getTPS("1m")        # average over 1 minute, also "5m" and "15m"
client.getTPSStats()       # {'current': 20.0, '1m': 19.9, '5m': 19.8, '15m': 19.7}
client.getMSPT()           # 12.4, milliseconds per tick
```

A healthy server has 20 TPS, which leaves 50 ms for each tick. MSPT shows trouble earlier: at 45 ms
the TPS are still 20, but there is hardly any room left.

**`-1` means unavailable**, for example shortly after the start. Check for it before you compare:

```python
if 0 <= client.getTPS("1m") < 18:
    print("lagging")
```

On Folia, which has no single tick loop, TPS and MSPT are those of the region at the overworld's spawn.

## World

```python
client.getWorldTime()       # 6000, tick of the day, 0 to 23999
client.getWorldTimeInfo()   # {'time': 6000, 'full_time': 30000, 'day': 1, 'server_time': 1700000000}
client.getWorldWeather()    # 'clear', 'rain', 'thunder', or 'unknown' if unavailable
client.getLoadedChunks()    # {'total': 441, 'world': 441, 'world_nether': 0, 'world_the_end': 0}
client.getLoadedEntities()  # the same keys
```

Time and weather are the overworld's. The keys of chunks and entities don't depend on your folder names: the
overworld is always `world`. Other dimensions appear under their own name, and a world that couldn't be
counted is `-1`.

## Java and the machine

| Method | Returns |
| --- | --- |
| `getUptime()` | milliseconds since Java started |
| `getCPUStats()` | `load` of the server process (0 to 1), `processors` |
| `getMemoryStats(unit="mib")` | see below |
| `getGCStats()` | `gc_type`, `gc_count`, `gc_time_ms`, `last_gc_pause_ms`, `avg_gc_pause_ms` |
| `getThreadStats()` | `current`, `peak`, `daemon` |
| `getNetworkStats()` | `bytes_in_per_sec`, `bytes_out_per_sec`, `total_bytes_in`, `total_bytes_out` of the whole machine. Linux only, `0` elsewhere |

`getMemoryStats()` returns numbers in the unit you ask for: `b`, `kb`, `mb`, `gb`, `tb` (powers of 1000)
or `kib`, `mib`, `gib`, `tib` (powers of 1024).

| Keys | What |
| --- | --- |
| `heap_used`, `heap_committed`, `heap_max`, `heap_free` | the Java heap. `heap_max` is your `-Xmx`, `heap_free` is committed minus used |
| `nonheap_used`, `nonheap_committed`, `nonheap_max` | classes, compiled code and so on. `nonheap_max` is `None` if there is no limit |
| `jvm_used`, `jvm_committed`, `jvm_max` | heap and non-heap together |
| `process_used`, `process_virtual` | what the operating system sees |

`heap_used` rises until the garbage collector runs, so a high value alone is normal. Watch whether
it stays high.

## Connection

| Method | Returns |
| --- | --- |
| `isOk()` | `True` if the server answers. It raises an error if not, so catch `HungerBridgeError` |
| `getPing()` | milliseconds for one request |
| `getServerTime()` | the server's clock in epoch milliseconds |
| `getServerMeta()` | `platform`, `minecraft_version`, `bridge_version`, `port`, `protocol_version` |
| `getPlatform()`, `getMinecraftVersion()`, `getBridgeVersion()` | one of these values |

`platform` is `paper`, `folia`, `fabric` or `neoforge`. Purpur reports `paper`.

## Polling

A token may send 5 requests per second on average, and 10 at once, unless `security.yaml` says otherwise. For a
dashboard, every 10 to 30 seconds is plenty. See
[rate limits](errors-and-reliability.md#rate-limits).
