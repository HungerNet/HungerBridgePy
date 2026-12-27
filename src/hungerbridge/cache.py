"""Keeps the answers to reads for a short time (``BridgeClient(cache_seconds=...)``)."""

from __future__ import annotations

import copy
import threading
import time
from typing import Any, Callable, Dict, Hashable, Tuple

__all__ = ["AnswerCache"]

#: The most answers that are kept, so that lookups of ever new players can't fill the memory.
MAX_ANSWERS = 1000


class AnswerCache:
    """Answers by request, each for ``seconds``. Threads that ask for the same thing at the same time wait for
    one request. Errors are not kept."""

    def __init__(self, seconds: float, clock: Callable[[], float] = time.monotonic):
        if seconds < 0:
            raise ValueError("cache_seconds must be 0 or more")
        self.seconds = float(seconds)
        self._clock = clock
        self._lock = threading.Lock()
        self._answers: Dict[Hashable, Tuple[float, Any]] = {}
        self._loading: Dict[Hashable, threading.Lock] = {}
        self._cleared = 0

    def get(self, key: Hashable, load: Callable[[], Any]) -> Any:
        """The answer to ``key``, from ``load()`` unless there is a recent one. It is the caller's own copy."""
        if self.seconds <= 0:
            return load()
        with self._lock:
            loading = self._loading.setdefault(key, threading.Lock())
        try:
            with loading:
                with self._lock:
                    kept = self._answers.get(key)
                    cleared = self._cleared
                    if kept is not None and kept[0] > self._clock():
                        return copy.deepcopy(kept[1])
                # It is as old as the question: the server may have looked right after that.
                until = self._clock() + self.seconds
                answer = load()
                with self._lock:
                    if cleared == self._cleared:   # otherwise it may be from before a change
                        self._keep(key, until, answer)
                return copy.deepcopy(answer)
        finally:
            with self._lock:
                if not loading.locked():
                    self._loading.pop(key, None)

    def _keep(self, key: Hashable, until: float, answer: Any) -> None:
        if len(self._answers) >= MAX_ANSWERS:
            now = self._clock()
            self._answers = {k: v for k, v in self._answers.items() if v[0] > now}
            while len(self._answers) >= MAX_ANSWERS:
                del self._answers[next(iter(self._answers))]
        self._answers[key] = (until, answer)

    def clear(self) -> None:
        """Forget every answer, also those that are on their way."""
        with self._lock:
            self._cleared += 1
            self._answers.clear()
