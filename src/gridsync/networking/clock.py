"""Lamport logical clock used to order events across nodes."""

from threading import Lock


class LamportClock:
    def __init__(self, start: int = 0) -> None:
        self._value = start
        self._lock = Lock()

    @property
    def value(self) -> int:
        with self._lock:
            return self._value

    def tick(self) -> int:
        """Local event or message send."""
        with self._lock:
            self._value += 1
            return self._value

    def observe(self, remote: int) -> int:
        """Message receive: max(local, remote) + 1."""
        with self._lock:
            self._value = max(self._value, int(remote or 0)) + 1
            return self._value
