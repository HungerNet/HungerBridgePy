# 02 · Remote console

This builds on [01](01-first-script.md): `bridge.py` and a stored token.

## What you will build

A console for your server that works from anywhere, with single commands or typed ones.

Code: [examples/02_remote_console.py](../../../examples/02_remote_console.py). Permission: `server.run`.

```text
$ python 02_remote_console.py
> list
There are 2 of a max of 20 players online: Steve, Alex
> time query daytime
The time is 6000
```

## Step 1: run a command

```python
print(client.runCommand("list"))
```

The output comes back as the return value. It does **not** appear on the server console, so a program
can ask as often as it likes without filling the log.

| Call | You get | The server console shows |
| --- | --- | --- |
| `runCommand("list")` | the output | nothing |
| `runCommand("list", show_console=True)` | the output | the output |

Some commands make the game log something by itself, like `say hi`. That appears either way.

## Step 2: commands without an answer

Not every command says something. `runCommand()` returns `""` then, and the program shows
`(no output)` instead of an empty line:

```python
client.runCommand(command) or "(no output)"
```

A mistyped command is no exception either. Minecraft's complaint is simply the output.

## Step 3: slow commands

The server gets 5 seconds to run a command. If it is busy for longer, you get an error with the code
`command_timeout`. All other errors are passed on:

```python
except HungerBridgeError as error:
    if error.code == "command_timeout":
        return "(no answer within 5 seconds; the command may still run)"
    raise
```

The command is still in the server's queue at that moment. Don't repeat it automatically, or it may
run twice.

## Complete program

```python
import sys

import bridge
from hungerbridge import HungerBridgeError


def run(client, command):
    try:
        return client.runCommand(command) or "(no output)"
    except HungerBridgeError as error:
        if error.code == "command_timeout":
            return "(no answer within 5 seconds; the command may still run)"
        raise


def typed():
    while True:
        try:
            command = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            return
        if command:
            yield command


def main(client, commands):
    for command in commands:
        print(run(client, command))


if __name__ == "__main__":
    with bridge.connect() as client:
        main(client, sys.argv[1:] or typed())
```

## How it works

- HungerBridge runs the command on the server's main thread (on Folia the global region) with the
  permissions of the console. It collects the feedback of exactly this command and sends it back.
- `main()` takes any iterable of commands: the list from the command line, or the generator `typed()`.
- This is as powerful as the console itself. Anyone with this token can run `op` and `stop`, so keep
  `hungerbridge.json` safe. `/hb token revoke my-bot` turns a lost token off.
- If your program builds commands from what other people typed, check it first:
  [Text from other people](../../commands.md#text-from-other-people).

## Next

[03 · Health report](03-health-report.md): look at the server's performance.
