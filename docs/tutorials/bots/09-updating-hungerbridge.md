# 09 · Updating HungerBridge

This stands on its own. The script runs on the machine with the server's files and needs no token.

## What you will build

An installer that finds the right HungerBridge jar on Modrinth, checks the download and replaces the old jar. It
works for the first installation as well.

Code: [examples/09_update_bridge.py](../../../examples/09_update_bridge.py).

```text
$ python 09_update_bridge.py /srv/minecraft 1.21.11 paper
removing HungerBridge-5-alpha.7.jar
installed /srv/minecraft/plugins/HungerBridge-5-alpha.8.jar (HungerBridge 5-alpha.8, alpha)
```

## Step 1: is there anything new?

A running server knows its versions, so you can ask it:

```python
from hungerbridge import findRelease

meta = client.getServerMeta()
release = findRelease(meta["minecraft_version"], meta["platform"])
if release.version_number != meta["bridge_version"]:
    print(f"update available: {meta['bridge_version']} -> {release.version_number}")
```

`findRelease()` returns only releases that this version of HungerBridgePy can talk to. An unknown loader or Minecraft
version raises a `ValueError` that lists the valid ones.

Read the [changelog](https://github.com/HungerNet/HungerBridge/blob/main/CHANGELOG.md) before you update. Some
releases ask you to change a setting first.

## Step 2: check the download

`release.sha512` is the checksum that Modrinth lists. The script computes the checksum of what really arrived,
while it writes the file:

```python
digest = hashlib.sha512()
for chunk in response.iter_content(65536):
    digest.update(chunk)
    file.write(chunk)
if digest.hexdigest() != release.sha512:
    raise ValueError(...)
```

This jar will run with all the rights of your server, so an incomplete or wrong file must not get into `plugins/`.

## Step 3: replace the old jar last

The download goes into a file ending in `.part`, which the server ignores. Only when the checksum is right does it
get its real name, and only then is the old jar deleted. Whatever goes wrong before that, your server still has
a working HungerBridge.

There must not be two HungerBridge jars in the folder, so the script removes every other `HungerBridge-*.jar`.

## Complete program

```python
import hashlib
import sys
from pathlib import Path

import requests

from hungerbridge import findRelease


def download(release, target):
    """Download the jar to target, or raise ValueError if it isn't the file Modrinth lists."""
    digest = hashlib.sha512()
    with requests.get(release.url, stream=True, timeout=30) as response, open(target, "wb") as file:
        response.raise_for_status()
        for chunk in response.iter_content(65536):
            digest.update(chunk)
            file.write(chunk)
    if digest.hexdigest() != release.sha512:
        raise ValueError(f"{release.filename} is damaged: the checksum doesn't match")


def main(server_dir, minecraft_version, loader):
    release = findRelease(minecraft_version, loader)
    folder = Path(server_dir) / release.directory.strip("/")
    if not folder.is_dir():
        raise SystemExit(f"{folder} doesn't exist. Is {server_dir} a {loader} server?")
    jar = folder / release.filename
    if jar.exists():
        print(f"HungerBridge {release.version_number} is already installed")
        return jar

    part = folder / f"{release.filename}.part"
    try:
        download(release, part)
        part.replace(jar)
    finally:
        part.unlink(missing_ok=True)
    for old in folder.glob("HungerBridge-*.jar"):
        if old != jar:
            print(f"removing {old.name}")
            old.unlink()
    print(f"installed {jar} (HungerBridge {release.version_number}, {release.version_type})")
    return jar


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit("Usage: python 09_update_bridge.py <server directory> <minecraft version> <loader>")
    main(*sys.argv[1:])
```

**Stop the server before you run it**, and start it again afterwards. Java reads from the jar while the server is
running, so replacing it can cause errors, and Windows doesn't allow it at all.

## How it works

- `release.directory` is `/plugins` for Paper, Purpur and Folia, and `/mods` for Fabric and NeoForge.
- The script stops if that folder doesn't exist. Creating it would only hide a wrong path or loader.
- Releases are selected by what Modrinth says about them, not by file names. One jar works for every loader.
- If the server is in a Calagopus panel, you don't need file access: CalagoAPI's `server.installBridge()` does the
  same through the panel.

See also the [Releases](../../releases.md) guide.

## Next

[10 · Capstone: community bot](10-community-bot.md).
