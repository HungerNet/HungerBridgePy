"""
Example 1: redeem a token once, then print what the server is.

    python 01_first_script.py "http://127.0.0.1:1913/pickup/<id>?passkey=<hex>"    # first run
    python 01_first_script.py                                                      # every later run

Permissions: server.meta, players.list
"""
import sys

import bridge
from hungerbridge import BridgeClient


def main(client):
    meta = client.getServerMeta()
    token = client.getTokenInfo()
    players = client.getPlayerStats()
    print(f"HungerBridge {meta['bridge_version']} on {meta['platform']} {meta['minecraft_version']}")
    print(f"token {token['token_id']} uses policy {token['policy_id']}: {', '.join(token['permissions'])}")
    print(f"{players['count']}/{players['max']} players: {', '.join(players['players']) or 'nobody'}")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        bridge.save(BridgeClient.fromPickup(sys.argv[1]))
    with bridge.connect() as client:
        main(client)
