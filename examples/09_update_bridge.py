"""
Example 9: download the right HungerBridge jar from Modrinth, verify it and install it.

    python 09_update_bridge.py /srv/minecraft 1.21.11 paper    # stop the Minecraft server first

Runs on the machine that has the server's files. Needs no token.
"""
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
