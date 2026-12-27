"""
Example 14: list the tokens that yours created, give them a new secret, or end them.

    python 14_manage_tokens.py list
    python 14_manage_tokens.py rotate <id> dashboard.token.json    # the new secret goes into the file
    python 14_manage_tokens.py rotate-own                          # the same for your own token
    python 14_manage_tokens.py revoke <id>
    python 14_manage_tokens.py remove <id>

Permissions: tokens.list, tokens.rotate, tokens.revoke
"""
import sys
import time

import bridge
from hungerbridge import BridgeClient, HungerBridgeForbidden, HungerBridgeNotFound

USAGE = "Usage: python 14_manage_tokens.py list | rotate <id> <file> | rotate-own | revoke <id> | remove <id>"


def show(token):
    expires = time.strftime("%Y-%m-%d %H:%M", time.localtime(token["expiry"])) if token["expiry"] else "never"
    print(f"{token['token_id']}  {token['status']:<7}  {expires:<16}  {token['name'] or '-'}: {', '.join(token['permissions'])}")


def run(client, args):
    action, values = (args[0], args[1:]) if args else ("", [])
    if action == "list" and not values:
        for token in client.listTokens():
            show(token)
    elif action == "rotate" and len(values) == 2:
        token_id, path = values
        token = client.rotateToken(token_id)
        with BridgeClient(client.base, token_id=token.token_id, token_secret=token.token_secret) as other:
            bridge.save(other, path)
        print(f"{path} has the new secret of {token_id}")
    elif action == "rotate-own" and not values:
        client.rotateToken()
        bridge.save(client, bridge.TOKEN_FILE)    # at once: nobody else has this secret
        print(f"{bridge.TOKEN_FILE} has your new secret")
    elif action == "revoke" and len(values) == 1:
        print("revoked" if client.revokeToken(values[0]) else "was revoked already")
    elif action == "remove" and len(values) == 1:
        client.removeToken(values[0])
        print("removed")
    else:
        raise SystemExit(USAGE)


def main(client, args):
    try:
        run(client, args)
    except (HungerBridgeForbidden, HungerBridgeNotFound) as error:
        raise SystemExit(f"not done: {error.message}")


if __name__ == "__main__":
    with bridge.connect() as own:
        main(own, sys.argv[1:])
