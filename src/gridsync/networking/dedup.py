"""Idempotency cache so redelivered messages return the original response."""

from collections import OrderedDict
from collections.abc import Hashable
from threading import Lock
from typing import Any


class DedupCache:
    def __init__(self, max_entries: int = 10_000) -> None:
        if max_entries <= 0:
            raise ValueError("max_entries must be positive")
        self._entries: OrderedDict[Hashable, Any] = OrderedDict()
        self._max = max_entries
        self._lock = Lock()
        self.duplicates = 0

    def get(self, key: Hashable) -> Any | None:
        with self._lock:
            if key in self._entries:
                self._entries.move_to_end(key)
                self.duplicates += 1
                return self._entries[key]
            return None

    def put(self, key: Hashable, response: Any) -> None:
        with self._lock:
            self._entries[key] = response
            self._entries.move_to_end(key)
            while len(self._entries) > self._max:
                self._entries.popitem(last=False)

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)
