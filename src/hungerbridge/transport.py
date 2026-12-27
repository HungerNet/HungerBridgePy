"""HTTP transport: signing, throttling, retries, timeouts, protocol check and error mapping."""

from __future__ import annotations

import logging
import math
import re
import threading
import time
from dataclasses import dataclass
from typing import Any, Mapping, Callable, Dict, Optional, Tuple, Union
from urllib.parse import quote, urlencode, urljoin, urlsplit

import requests

from .auth import Credentials, buildAuthHeaders
from .cache import AnswerCache
from .canonical import canonicalBody
from .exceptions import (
    HungerBridgeAuthError,
    HungerBridgeConnectionError,
    HungerBridgeError,
    HungerBridgeForbidden,
    HungerBridgeNotFound,
    HungerBridgePlayerNotFound,
    HungerBridgeProtocolError,
    HungerBridgeRateLimit,
)
from .protocol import PROTOCOL_HEADER, PROTOCOL_VERSION

__all__ = ["Transport", "RateLimit", "DEFAULT_TIMEOUT", "Timeout", "errorFor", "readCapped", "parseRetryAfter", "queryString", "checkProtocol", "withoutPassword"]

log = logging.getLogger("hungerbridge")

Timeout = Union[float, Tuple[float, float]]

#: (connect, read) seconds. ``/server/run`` waits up to 5 s for the game thread.
DEFAULT_TIMEOUT: Tuple[float, float] = (5.0, 30.0)

#: The longest ``Retry-After`` that is waited for. HungerBridge asks for a second or two; another
#: server on the way could ask for any time.
MAX_RETRY_AFTER = 60

#: The largest response, in bytes after decompression. HungerBridge's are far smaller; another
#: server, or a small compressed response that expands, could fill the memory.
MAX_RESPONSE_BYTES = 8 * 1024 * 1024

#: What is asked afresh even with ``cache_seconds``: the clock, and what the token may do and has used.
_NEVER_CACHED = ("/ping", "/auth/")

BASE_HEADERS = {"Content-Type": "application/json", "Accept": "application/json"}

_STATUS_ERRORS = {
    401: HungerBridgeAuthError,
    403: HungerBridgeForbidden,
    404: HungerBridgeNotFound,
    429: HungerBridgeRateLimit,
}


@dataclass(frozen=True)
class RateLimit:
    """How much of a token's rate limit was left at the last answer (HungerBridge 5-beta.2 and newer)."""

    #: Requests that can be sent at once when nothing was used.
    limit: int
    #: Requests that can still be sent right now.
    remaining: int
    #: Seconds until ``remaining`` is ``limit`` again, if nothing is sent.
    reset: int

    @classmethod
    def fromHeaders(cls, headers: Mapping[str, str]) -> Optional["RateLimit"]:
        """``None`` if the answer doesn't tell: an older server, a token without a limit, or an unsigned request."""
        try:
            return cls(*(int(headers[f"X-RateLimit-{name}"]) for name in ("Limit", "Remaining", "Reset")))
        except (KeyError, ValueError):
            return None


def queryString(params: Optional[Dict[str, str]]) -> str:
    return urlencode(params, quote_via=quote) if params else ""


def parseRetryAfter(value: Optional[str]) -> Union[int, str, None]:
    if not value:
        return None
    try:
        seconds = float(value)
    except ValueError:
        return value  # HTTP-date form; surfaced verbatim
    return int(seconds) if 0 <= seconds < math.inf else None


def _jsonOrNone(response: requests.Response) -> Any:
    try:
        return response.json()
    except ValueError:
        return None


def readCapped(response: requests.Response, limit: int = MAX_RESPONSE_BYTES) -> requests.Response:
    """Read the body of a response that was requested with ``stream=True``, so that ``.json()``,
    ``.text`` and ``.content`` work as usual. Raises :class:`HungerBridgeProtocolError` if it has
    more than ``limit`` bytes after decompression."""
    body = bytearray()
    for chunk in response.iter_content(65536):
        body += chunk
        if len(body) > limit:
            response.close()
            raise HungerBridgeProtocolError(f"The server sent a response of more than {limit} bytes",
                                            status=response.status_code, code="response_too_large")
    response._content = bytes(body)
    return response


def errorFor(response: requests.Response) -> HungerBridgeError:
    """The typed error for a non-2xx HungerBridge response."""
    data = _jsonOrNone(response)
    data = data if isinstance(data, dict) else {}
    code = data.get("error") if isinstance(data.get("error"), str) else None
    reason = data.get("reason") if isinstance(data.get("reason"), str) else None
    text = data.get("message") if isinstance(data.get("message"), str) else response.text[:200]
    message = f"HungerBridge {response.status_code} {code or 'error'}" + (f" ({reason})" if reason else "") + (f": {text}" if text else "")
    cls = _STATUS_ERRORS.get(response.status_code, HungerBridgeError)
    if code in ("player_not_found", "player_not_online"):
        cls = HungerBridgePlayerNotFound
    kwargs = dict(status=response.status_code, code=code, reason=reason, body=data or None)
    if cls is HungerBridgeRateLimit:
        return HungerBridgeRateLimit(message, retry_after=parseRetryAfter(response.headers.get("Retry-After")),
                                     rate_limit=RateLimit.fromHeaders(response.headers), **kwargs)
    return cls(message, **kwargs)


def withoutPassword(url: str) -> str:
    """``url`` as it is shown. With ``user:password@`` in it, ``requests`` signs in to a proxy in front of HungerBridge."""
    return re.sub(r"^(\w+://)?[^/?#]*@", r"\1", url)


def checkProtocol(response: requests.Response) -> None:
    """Raise :class:`HungerBridgeProtocolError` unless the server speaks :data:`PROTOCOL_VERSION`.

    HungerBridge never redirects, but a proxy in front of it can. No request follows a redirect
    (``allow_redirects=False``): its signature or passkey would go to whatever address it names.
    """
    if response.is_redirect:
        target = urlsplit(urljoin(response.url, response.headers["Location"]))
        raise HungerBridgeProtocolError(
            f"The server answered with a redirect to {withoutPassword(f'{target.scheme}://{target.netloc}{target.path}')}, "
            f"which is not followed. If HungerBridge is there, use that address.",
            status=response.status_code,
            code="redirect",
        )
    raw = response.headers.get(PROTOCOL_HEADER)
    try:
        version = int(str(raw).split(".", 1)[0]) if raw is not None else None
    except ValueError:
        version = None
    if version != PROTOCOL_VERSION:
        seen = f"protocol v{version}" if version is not None else "no protocol version (HungerBridge before 4.x)"
        raise HungerBridgeProtocolError(
            f"The HungerBridge server speaks {seen}; this client needs protocol v{PROTOCOL_VERSION} "
            f"(HungerBridge 5.x). Update the server jar or use a matching HungerBridgePy.",
            status=response.status_code,
            code="protocol_mismatch",
        )


class Transport:
    """Signs and sends requests to one HungerBridge server. Thread-safe."""

    def __init__(
        self,
        base_url: str,
        credentials: Credentials,
        *,
        max_retries: int = 2,
        retry_backoff: float = 1.0,
        min_interval: float = 0.0,
        timeout: Timeout = DEFAULT_TIMEOUT,
        max_response_bytes: int = MAX_RESPONSE_BYTES,
        session: Optional[requests.Session] = None,
        cache_seconds: float = 0.0,
        sleep: Callable[[float], None] = time.sleep,
    ):
        if max_retries < 0:
            raise ValueError("max_retries must be 0 or more")
        if max_response_bytes <= 0:
            raise ValueError("max_response_bytes must be more than 0")
        self.base_url = base_url.rstrip("/")
        self.credentials = credentials
        self.max_retries = int(max_retries)
        self.retry_backoff = float(retry_backoff)
        self.min_interval = float(min_interval)
        self.timeout = timeout
        self.max_response_bytes = int(max_response_bytes)
        self.session = session or requests.Session()
        self.cache = AnswerCache(cache_seconds)
        #: From the last answer that had one.
        self.rate_limit: Optional[RateLimit] = None
        self._sleep = sleep
        self._last_request = 0.0
        self._throttle_lock = threading.Lock()

    def authHeaders(self, method: str, path: str, payload: Any = None, query: str = "") -> dict:
        return buildAuthHeaders(self.credentials, method, path, payload, base_headers=BASE_HEADERS, query=query)

    def _throttle(self) -> None:
        if self.min_interval <= 0:
            return
        with self._throttle_lock:
            wait = self.min_interval - (time.monotonic() - self._last_request)
            if wait > 0:
                self._sleep(wait)
            self._last_request = time.monotonic()

    def get(self, path: str, params: Optional[Dict[str, str]] = None) -> Any:
        full_path = "/" + path.lstrip("/")
        if full_path.startswith(_NEVER_CACHED):
            return self.request("GET", full_path, params=params)
        return self.cache.get((full_path, queryString(params)), lambda: self.request("GET", full_path, params=params))

    def post(self, path: str, payload: Any) -> Any:
        try:
            return self.request("POST", path, payload)
        finally:
            self.cache.clear()   # also after an error: a command that took too long can still have run

    def request(self, method: str, path: str, payload: Any = None, params: Optional[Dict[str, str]] = None) -> Any:
        """Send a signed request and return the decoded JSON body.

        HTTP 429 is retried up to ``max_retries`` times, waiting
        ``max(retry_backoff * attempt, Retry-After)``, but not if the server asks for more than
        :data:`MAX_RETRY_AFTER` seconds. Every attempt is signed afresh (a throttled request
        was not carried out).
        """
        full_path = "/" + path.lstrip("/")
        query = queryString(params)
        url = self.base_url + full_path + (f"?{query}" if query else "")
        body = canonicalBody(payload) if method.upper() != "GET" else None
        for attempt in range(self.max_retries + 1):
            self._throttle()
            headers = self.authHeaders(method, full_path, payload if body is not None else None, query)
            try:
                response = self.session.request(method, url, headers=headers, data=body, timeout=self.timeout, allow_redirects=False, stream=True)
            except requests.exceptions.Timeout as exc:
                raise HungerBridgeConnectionError(f"HungerBridge did not answer in time: {method} {full_path}") from exc
            except requests.exceptions.RequestException as exc:
                raise HungerBridgeConnectionError(f"Cannot reach HungerBridge at {withoutPassword(self.base_url)}: {exc}") from exc
            try:
                readCapped(response, self.max_response_bytes)
            except requests.exceptions.RequestException as exc:
                raise HungerBridgeConnectionError(f"HungerBridge stopped sending a reply: {exc}") from exc
            checkProtocol(response)
            self.rate_limit = RateLimit.fromHeaders(response.headers) or self.rate_limit
            if not response.ok:
                error = errorFor(response)
                retry_after = getattr(error, "retry_after", None)
                seconds = float(retry_after) if isinstance(retry_after, int) else 0.0
                if response.status_code != 429 or attempt >= self.max_retries or seconds > MAX_RETRY_AFTER:
                    raise error
                delay = max(self.retry_backoff * (attempt + 1), seconds)
                log.debug("HungerBridge rate limit on %s %s; retrying in %.1fs", method, full_path, delay)
                self._sleep(delay)
                continue
            data = _jsonOrNone(response)
            if not isinstance(data, dict):
                raise HungerBridgeProtocolError(f"HungerBridge sent a non-JSON body for {method} {full_path}", status=response.status_code)
            return data
        raise AssertionError("unreachable")  # pragma: no cover
