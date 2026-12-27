# 14 · Managing tokens

You need HungerBridge 5-beta.1 or newer, and a token that has created others, see [13](13-tokens-for-other-programs.md).

## What you will build

A small command-line tool for the tokens that yours created: list them, give them a new secret, and end them. It can also
replace the secret of your own token.

Code: [examples/14_manage_tokens.py](../../../examples/14_manage_tokens.py). Permissions: `tokens.list`, `tokens.rotate`,
`tokens.revoke`.

```text
$ python 14_manage_tokens.py list
3f9d0c5a7b1e4d2c8a6f0e9b7c5d3a10  active   2026-12-28 14:05  dashboard.token.json: players.list, world.tps
$ python 14_manage_tokens.py revoke 3f9d0c5a7b1e4d2c8a6f0e9b7c5d3a10
revoked
```

## Step 1: the permissions

Add them to the policy from tutorial 13, and run `/hb reload`:

```yaml
policies:
  - id: issuer
    default-expiry: 0
    permissions: ["tokens.create", "tokens.list", "tokens.rotate", "tokens.revoke", "players.list", "world.tps"]
```

Write each by its name. `tokens.*` includes only `tokens.list`.

## Step 2: which tokens you can manage

Your token can manage itself, the tokens it created, and those that they created. For any other id you get a
`HungerBridgeNotFound` with the reason `token_not_found`, whether the token exists or not, and even if yours has `"*"`. Otherwise a program could
give a more powerful token a new secret, and use it.

Tokens from the server console are managed there, with `/hb token`.

## Step 3: rotate, revoke or remove?

| You want to | Use |
| --- | --- |
| replace a secret now and then, or one that may have leaked | `rotateToken(id)` |
| stop a program, and still see its token in the list | `revokeToken(id)` |
| stop a program and forget its token | `removeToken(id)` |

There is no way back from any of them. Each one also ends the tokens that this token created.

## Step 4: your own secret

```python
client.rotateToken()
bridge.save(client, bridge.TOKEN_FILE)
```

Without an id, `rotateToken()` is about the client's own token. The client then goes on with the new secret, but your file still has
the old one, which doesn't work any more. So save it at once, before anything else can go wrong.

If the program or the connection breaks in between, nobody has the new secret. Then run `/hb token rotate <id>` on the server
console and redeem the new pickup. Also remember that the tokens which yours created end with the old secret, so create them
again afterwards.

With HungerBridge 5-beta.2 or newer, `client.rotateToken(overlap=600)` avoids both: the old secret works for another 10 minutes, and the tokens that
yours created stay. Leave the overlap out if somebody else may have the old secret.

## Complete program

```python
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
```

## How it works

- The server never shows a secret twice. `listTokens()` has none, so a lost one can only be replaced.
- A rotated token keeps its id, its permissions and its expiry. Rotating doesn't make a token last longer.
- `status` is `active`, `revoked` or `expired`. Ended tokens stay in the list until the room is needed, or until
  you remove them.
- To change what a token may do or how long it lasts, without a new secret, there is `updateToken()`.
- To renew the token of another program regularly, rotate it into the file that the program reads, and let the program read the file
  again when it gets a `HungerBridgeAuthError`.
- The server's audit log has every one of these requests: who sent it (`token_id=`) and which token it was about (`target=`).

See also [Tokens and permissions](../../tokens-and-permissions.md#create-tokens-from-your-program).

## Next

Back to the [tutorial index](../README.md).
