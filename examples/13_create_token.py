"""
Example 13: create a token for another program, which can do less than yours and expires.

    python 13_create_token.py dashboard.token.json 24 players.list world.tps

The file is for that program: bridge.connect("dashboard.token.json") uses it.

Permissions: tokens.create, and those that you hand out
"""
import sys
import time
from datetime import timedelta
from pathlib import Path

import bridge
from hungerbridge import BridgeClient, HungerBridgeForbidden


def main(client, path, hours, permissions):
    try:
        token = client.createToken(permissions, timedelta(hours=hours), name=Path(path).name)
    except HungerBridgeForbidden as error:
        raise SystemExit(f"not created: {error.message}")
    with BridgeClient(client.base, token_id=token.token_id, token_secret=token.token_secret) as other:
        bridge.save(other, path)
    expires = time.strftime("%Y-%m-%d %H:%M", time.localtime(token.expiry))
    print(f"{path}: token {token.token_id} for {', '.join(token.permissions)} until {expires}")
    return token


if __name__ == "__main__":
    if len(sys.argv) < 4:
        raise SystemExit("Usage: python 13_create_token.py <file> <hours> <permission> [<permission> ...]")
    with bridge.connect() as own:
        main(own, sys.argv[1], float(sys.argv[2]), sys.argv[3:])
