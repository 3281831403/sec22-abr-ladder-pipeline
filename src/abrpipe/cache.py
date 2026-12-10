"""Bounded store for assembled ladder plan results.

The key of an entry is the complete plan -- ladder step, score floor and
limit -- because all three decide the result list.  An answer is only reused
when every part of the plan matches, so two different floors can never share
one list.

When the store is full one resident is dropped so a burst of distinct ladder
plans cannot grow it without bound.  The victim is the least recently used
resident: a deterministic rule that keeps the store stable from run to run.
A capacity of zero or less stores nothing.

Values are handed back exactly as they were stored; the store never mutates a
value, and the caller must not mutate one either."""

from __future__ import annotations

from collections import OrderedDict

_KEY_FIELDS = ("ladder", "min_score", "limit")


class Cache:
    """A small least-recently-used key/value store with a bounded resident count."""

    def __init__(self, capacity=8):
        capacity = int(capacity)
        self.capacity = capacity if capacity > 0 else 0
        self._data = OrderedDict()
        self.hits = 0
        self.misses = 0

    @staticmethod
    def key_of(spec):
        if not isinstance(spec, dict):
            return None
        return tuple(spec.get(field) for field in _KEY_FIELDS)

    def get(self, spec):
        key = self.key_of(spec)
        if key is not None and key in self._data:
            self.hits += 1
            self._data.move_to_end(key)
            return self._data[key]
        self.misses += 1
        return None

    def put(self, spec, value):
        if self.capacity <= 0:
            return
        key = self.key_of(spec)
        if key is None:
            return
        if key in self._data:
            self._data.move_to_end(key)
        self._data[key] = value
        while len(self._data) > self.capacity:
            self._data.popitem(last=False)

    def stats(self):
        return {"hits": self.hits, "misses": self.misses, "size": len(self._data)}

    def keys(self):
        return sorted(self._data)
