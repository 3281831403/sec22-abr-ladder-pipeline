"""ladder plan validation and result assembly.

A ladder plan is checked before any work happens: it must be a mapping with
exactly the documented keys, a known ladder step, an integer score floor in
the 0..1000 range and an integer limit in the 1..50 range (booleans are not
integers here).  A rejected plan is answered without touching the index, the
cache or the run statistics.

Assembly walks the ladder step postings once, orders the candidates best
first (ties broken by rendition name) and stores that ordered list; the floor
and the limit are applied to a copy, so a stored list is never mutated by the
plan that produced it and a later plan for the same step sees the same rows.

One unit is charged per emitted hit while a candidate list is assembled; a
plan served from the store is free."""

from __future__ import annotations

from . import Meter
from . import index as index_mod

QUALITY_MAX = 1000
LIMIT_MAX = 50

_FIELDS = ("ladder", "min_score", "limit")

_NAME_FIELD = "rendition"


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def validate(spec):
    """Return ``(ok, reason)`` for a ladder plan."""
    if not isinstance(spec, dict):
        return False, "bad_spec"
    if set(spec) != set(_FIELDS):
        return False, "bad_keys"
    name = spec["ladder"]
    if not isinstance(name, str) or name not in index_mod.BUCKET_BY_NAME:
        return False, "bad_bucket"
    floor = spec["min_score"]
    if not _is_int(floor) or not 0 <= floor <= QUALITY_MAX:
        return False, "bad_floor"
    limit = spec["limit"]
    if not _is_int(limit) or not 1 <= limit <= LIMIT_MAX:
        return False, "bad_limit"
    return True, ""


def _hit(record, name, score):
    return {
        "id": record[_NAME_FIELD],
        "ladder": name,
        "score": int(score),
        "kbps": int(record["kbps"]),
    }


def _narrow(candidates, floor, limit):
    rows = [hit for hit in candidates if hit["score"] >= floor][:limit]
    return [dict(hit) for hit in rows]


def run(index, cache, spec, meter=None):
    """Assemble the hits for a ladder plan."""
    meter = meter if meter is not None else Meter()
    name = spec["ladder"]
    floor = spec["min_score"]
    limit = spec["limit"]

    candidates = cache.get(spec)
    if candidates is not None:
        return _narrow(candidates, floor, limit)

    bucket = index_mod.BUCKET_BY_NAME[name]
    records = index["records"]
    candidates = []
    for record_id in index["postings"][name]:
        record = records[record_id]
        candidates.append(_hit(record, name, index_mod.score_of(record, bucket)))
    candidates.sort(key=lambda hit: (-hit["score"], hit["id"]))
    cache.put(spec, candidates)

    hits = _narrow(candidates, floor, limit)
    meter.charge(len(hits))
    return hits
