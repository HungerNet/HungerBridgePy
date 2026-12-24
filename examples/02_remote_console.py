"""
Example 2: a remote console. Runs commands and prints what they answer.

    python 02_remote_console.py "list" "time query daytime"    # these commands
    python 02_remote_console.py                                # type commands, Ctrl+D or Ctrl+C to leave

Permissions: server.run (full control of the server)
"""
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
