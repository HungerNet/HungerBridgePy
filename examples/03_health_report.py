"""
Example 3: a health report with warnings. Exits with status 1 if there are any.

    python 03_health_report.py

Permissions: players.list, world.*, system.*
"""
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
