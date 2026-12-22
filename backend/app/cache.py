"""A small process-local cache, like the Django LocMemCache the project used.

Holds TMDB responses and throttle histories. Counters are per process, as
before: configure a shared store before running several workers.
"""
import threading
import time

_MISSING = object()


class LocalCache:
    def __init__(self, max_entries=300, cull_frequency=3):
        self._data: dict[str, tuple[float, object]] = {}
        self._lock = threading.Lock()
        self.max_entries = max_entries
        self.cull_frequency = cull_frequency

    def get(self, key, default=None):
        with self._lock:
            item = self._data.get(key, _MISSING)
            if item is _MISSING:
                return default
            expires, value = item
            if expires and expires < time.monotonic():
                del self._data[key]
                return default
            return value

    def set(self, key, value, timeout=300):
        with self._lock:
            if len(self._data) >= self.max_entries and key not in self._data:
                for old in list(self._data)[: len(self._data) // self.cull_frequency or 1]:
                    del self._data[old]
            self._data[key] = (time.monotonic() + timeout if timeout else 0, value)

    def clear(self):
        with self._lock:
            self._data.clear()


cache = LocalCache()
throttle_store = LocalCache(max_entries=10_000)
