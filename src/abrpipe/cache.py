"""Bounded store for assembled ladder plan candidates.

One entry holds the full ordered candidate list for one ladder step: the
part of a ladder plan answer that does not depend on the score floor or the
limit, so every plan for the same step reads the same list and the store can
never disagree with the results it feeds.  When the store is full the least
recently used resident is dropped, which keeps eviction deterministic: the
same sequence of plans always produces the same hit/miss counts.

Values are handed back exactly as they were stored."""

from __future__ import annotations

from collections import OrderedDict


class Cache:
    """A small key/value store with a bounded resident count."""

    def __init__(self, capacity=8):
        self.capacity = int(capacity)
        self._data = OrderedDict()
        self.hits = 0
        self.misses = 0

    @staticmethod
    def key_of(spec):
        return spec.get("ladder")

    def get(self, spec):
        key = self.key_of(spec)
        if key in self._data:
            self.hits += 1
            self._data.move_to_end(key)
            return self._data[key]
        self.misses += 1
        return None

    def put(self, spec, value):
        if self.capacity <= 0:
            return
        key = self.key_of(spec)
        if key in self._data:
            self._data.move_to_end(key)
            self._data[key] = value
            return
        while len(self._data) >= self.capacity:
            self._data.popitem(last=False)
        self._data[key] = value

    def stats(self):
        return {"hits": self.hits, "misses": self.misses, "size": len(self._data)}

    def keys(self):
        return sorted(self._data, key=repr)
