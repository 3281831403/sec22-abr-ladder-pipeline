"""ladder plan validation and result assembly.

A plan is validated strictly: it must be a dict carrying exactly the three
documented keys, ``ladder`` must name a ladder step, ``min_score`` must be an
integer inside the score range and ``limit`` must be an integer inside the
supported range.  Booleans are not integers here, and any extra key is a
mistake worth telling the caller about.  A rejected plan is returned as
``{"ok": False, "hits": [], "reason": ...}`` and touches no counter, no
cache entry and no work.

Assembly walks the ordered posting for the ladder step -- already filtered
to the samples that feed it and sorted best first, ties by rendition name.
Emission stops the moment the limit is reached; the floor only filters what
is emitted, so a floor never forces a walk past the last requested hit.

One unit is charged per posting entry examined and one per hit emitted.
A plan answered from the cache costs nothing.  A plan that fails validation
raises :class:`ValueError` before anything is read, charged or stored.
"""

from __future__ import annotations

from . import Meter
from . import index as index_mod

QUALITY_MIN = 0
QUALITY_MAX = index_mod.QUALITY_MAX
LIMIT_MIN = 1
LIMIT_MAX = 50

_FIELDS = ("ladder", "min_score", "limit")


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
    if not _is_int(floor) or not QUALITY_MIN <= floor <= QUALITY_MAX:
        return False, "bad_min_score"
    limit = spec["limit"]
    if not _is_int(limit) or not LIMIT_MIN <= limit <= LIMIT_MAX:
        return False, "bad_limit"
    return True, ""


def _hit(entry, name):
    score, rendition, kbps = entry
    return {"id": rendition, "ladder": name, "score": int(score), "kbps": int(kbps)}


def _copy(hits):
    """A fresh list of fresh hit dicts: callers may edit their answer freely."""
    return [dict(hit) for hit in hits]


def run(index, cache, spec, meter=None):
    """Assemble the hits for a ladder plan.

    Returns the list of hits.  A plan that fails :func:`validate` raises
    :class:`ValueError` carrying the reason; no counter is touched first.
    """
    meter = meter if meter is not None else Meter()
    ok, reason = validate(spec)
    if not ok:
        raise ValueError(reason)

    name = spec["ladder"]
    limit = spec["limit"]
    floor = spec["min_score"]

    hits = cache.get(spec)
    if hits is not None:
        return _copy(hits)

    hits = []
    for entry in index["postings"][name]:
        meter.charge(1)
        score = entry[0]
        if score < floor:
            continue
        hits.append(_hit(entry, name))
        meter.charge(1)
        if len(hits) >= limit:
            break
    cache.put(spec, _copy(hits))
    return _copy(hits)
