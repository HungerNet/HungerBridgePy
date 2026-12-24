"""Shared by the examples: remembers the token, so the single-use pickup is redeemed only once."""
import json
import os
from pathlib import Path

from hungerbridge import BridgeClient

TOKEN_FILE = Path(__file__).with_name("hungerbridge.json")


def save(client, path=TOKEN_FILE):
    """Store the URL and token of client in a file that only you can read."""
    data = {"url": client.base, "token_id": client.credentials.token_id, "token_secret": client.credentials.token_secret}
    with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as file:
        json.dump(data, file, indent=2)


def connect(path=TOKEN_FILE, **options):
    """A client for the stored token (options: see BridgeClient)."""
    if not Path(path).exists():
        raise SystemExit(f"No token in {path} yet. Run: python 01_first_script.py <pickup URL>")
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return BridgeClient(data["url"], token_id=data["token_id"], token_secret=data["token_secret"], **options)
