"""Credentials and HMAC-SHA256 request signing.

Signature input::

    METHOD \\n normalized_path \\n timestamp \\n nonce \\n canonical_body

A request with a query string is signed with version 2 (``X-Auth-Version: 2``), which adds the
line ``canonical_query`` after the path. The server refuses a query string that is not signed.

The key is the 32-byte per-token secret handed out once by the server's
``/pickup/<id>`` endpoint, as 64 hex characters (``token_secret``).
"""

from __future__ import annotations

import hashlib
import hmac
import re
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Mapping, Optional, Tuple, Union

from .canonical import canonicalBody, canonicalQuery, normalizePath

__all__ = [
    "HEADER_ID",
    "HEADER_TIMESTAMP",
    "HEADER_NONCE",
    "HEADER_SIGNATURE",
    "HEADER_VERSION",
    "Credentials",
    "MintedToken",
    "stringToSign",
    "sign",
    "buildAuthHeaders",
]

HEADER_ID = "X-Auth-Id"
HEADER_TIMESTAMP = "X-Auth-Timestamp"
HEADER_NONCE = "X-Auth-Nonce"
HEADER_SIGNATURE = "X-Auth-Signature"
HEADER_VERSION = "X-Auth-Version"

_SECRET = re.compile(r"[0-9a-fA-F]{64}")


@dataclass(frozen=True)
class Credentials:
    """A HungerBridge API token: ``token_id`` and its 64-hex-character ``token_secret``.

    Raises:
        ValueError: an empty id, or a secret that is not 64 hex characters.
    """

    token_id: str
    token_secret: str = field(repr=False)

    def __post_init__(self):
        if not isinstance(self.token_id, str) or not self.token_id.strip():
            raise ValueError("token_id must be a non-empty string")
        if not isinstance(self.token_secret, str) or not _SECRET.fullmatch(self.token_secret.strip()):
            raise ValueError("token_secret must be the 64 hex characters from the token pickup")
        object.__setattr__(self, "token_id", self.token_id.strip())
        object.__setattr__(self, "token_secret", self.token_secret.strip().lower())

    @property
    def key(self) -> bytes:
        return bytes.fromhex(self.token_secret)


@dataclass(frozen=True)
class MintedToken(Credentials):
    """The :class:`Credentials` that :meth:`BridgeClient.createToken` and :meth:`BridgeClient.rotateToken` return, with what they are good for:
    ``permissions``, and ``expiry`` (unix seconds, 0 = never). After a rotation with an overlap,
    ``previous_secret_until`` tells how long the old secret works (unix seconds, else 0)."""

    permissions: Tuple[str, ...] = ()
    expiry: int = 0
    previous_secret_until: int = 0


def stringToSign(method: str, path: str, timestamp: str, nonce: str, body: str, query: Optional[str] = None) -> str:
    """The signature input: version 2 if ``query`` (a raw query string) is given, else version 1."""
    signed_query = "" if query is None else f"{canonicalQuery(query)}\n"
    return f"{method.strip().upper()}\n{normalizePath(path)}\n{signed_query}{timestamp}\n{nonce}\n{body}"


def sign(key: bytes, message: str) -> str:
    return hmac.new(key, message.encode("utf-8"), hashlib.sha256).hexdigest()


def buildAuthHeaders(
    credentials: Credentials,
    method: str,
    path: str,
    payload: Any = None,
    *,
    base_headers: Optional[Mapping[str, str]] = None,
    timestamp: Optional[Union[int, str]] = None,
    nonce: Optional[str] = None,
    query: str = "",
) -> dict:
    """Return request headers including a fresh signature.

    ``query`` is the raw query string the request will have, without ``?``.

    A new nonce and timestamp are generated on every call; never reuse the returned headers
    for another request (including retries) — the server rejects replayed nonces.
    """
    headers = dict(base_headers or {})
    ts = str(int(time.time()) if timestamp is None else timestamp)
    n = nonce or uuid.uuid4().hex
    message = stringToSign(method, path, ts, n, canonicalBody(payload), query or None)
    headers.update(
        {
            HEADER_ID: credentials.token_id,
            HEADER_TIMESTAMP: ts,
            HEADER_NONCE: n,
            HEADER_SIGNATURE: sign(credentials.key, message),
        }
    )
    if query:
        headers[HEADER_VERSION] = "2"
    return headers
