# Commands

## Run a command

```python
print(client.runCommand("list"))
# There are 2 of a max of 20 players online: Steve, Alex
```

`runCommand(command, show_console=False)` runs the command with console permissions and returns its
feedback as text, one line per line of output. It returns `""` if the command says nothing. A leading `/`
is optional.

The output is **not** printed on the server console, so a bot that runs `list` every minute doesn't
flood it. Ask for it when people who watch the console should see it:

```python
client.runCommand("save-all", show_console=True)
```

What the game logs by itself appears either way. `say hi` is a chat message, so the console shows it.

Things to know:

- A command that fails, or doesn't exist, is not an exception. The game's message is the output.
- Only the direct feedback is returned. A command that continues in the background (many plugin commands
  do) returns before it is done. Follow the [log stream](streaming.md) to see the rest.
- A command has at most 32500 characters.

## Timeouts

HungerBridge waits up to 5 seconds for the server thread. After that it raises an error:

```python
from hungerbridge import HungerBridgeError

try:
    client.runCommand("save-all flush")
except HungerBridgeError as error:
    if error.code != "command_timeout":
        raise
    print("no answer within 5 seconds:", error.reason)
```

`error.reason` says whether you can send it again (HungerBridge 5-alpha.10 and newer; `None` on older ones, where the
command may still run later):

| `reason` | Meaning |
| --- | --- |
| `not_run` | the server never got to it, and won't run it later |
| `still_running` | it has begun, and its result is unknown |

## Broadcast

```python
client.broadcast("Restart in 5 minutes", prefix="[Bot] ")
```

`broadcast(message, prefix=None)` shows the text to every player with `tellraw @a`. It is encoded for you,
so quotes and backslashes in a message are safe. For colours or a single player, build the text
component yourself:

```python
import json

text = json.dumps({"text": "Welcome!", "color": "gold"})
client.runCommand(f"tellraw Steve {text}")
```

## Text from other people

A command is a single string with full control over the server. Before you put something into it that a
player or a chat user wrote, check it:

```python
import re

def kick(client, name):
    if not re.fullmatch(r"\w{1,16}", name):
        raise ValueError(f"not a player name: {name!r}")
    return client.runCommand(f"kick {name}")
```

Without the check, `kick("@a")` kicks everyone. For kicks, bans, the whitelist and messages you don't need commands:
the methods for [players](players.md) check the name themselves, and their permissions don't include every other command.

## Stop the server

```python
client.stopServer()
```

Like `/stop`, but it needs only the permission `server.stop`. It returns as soon as the server has accepted the
request, while the server is still shutting down. HungerBridge can't start a server again; that is the
job of your panel, service manager or start script.

## Reference

| Method | Returns |
| --- | --- |
| `runCommand(command, show_console=False)` | the output, `str` |
| `broadcast(message, prefix=None)` | the output of `tellraw`, normally `""` |
| `stopServer()` | `None` |
