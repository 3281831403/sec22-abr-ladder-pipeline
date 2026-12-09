"""ladder plan validation and result assembly.

Validation is kept shallow on purpose: the caller is the planning entry point,
the table already types the ladder step, and a deep check would duplicate the
work.

Assembly walks the rendition sample table, orders the result best first and
trims it to the limit before the floor is applied, so a floor never has to look
at more entries than the caller asked for.

One unit is charged per rendition sample examined."""

from __future__ import annotations

from . import Meter
from . import index as index_mod

QUALITY_MAX = 1000
LIMIT_MAX = 50

_FIELDS = ("ladder", "min_score", "limit")

_NAME_FIELD = "rendition"


def validate(spec):
    """Return ``(ok, reason)`` for a ladder plan."""
    if not isinstance(spec, dict):
        return False, "bad_spec"
    if "ladder" not in spec or "min_score" not in spec or "limit" not in spec:
        return False, "bad_keys"
    if spec["ladder"] not in index_mod.BUCKET_BY_NAME:
        return False, "bad_bucket"
    return True, ""


_NAME_FIELD = "rendition"


def _hit(record, name, score):
    return {
        "id": record[_NAME_FIELD],
        "ladder": name,
        "score": round(float(score), 3),
        "kbps": int(record["kbps"]),
    }


def run(index, cache, spec, meter=None):
    """Assemble the hits for a ladder plan."""
    meter = meter if meter is not None else Meter()
    name = spec["ladder"]
    limit = spec["limit"]
    floor = spec["min_score"]
    bucket = index_mod.BUCKET_BY_NAME[name]

    hits = cache.get(spec)
    if hits is None:
        hits = []
        for record in index["records"]:
            meter.charge(1)
            hits.append(_hit(record, name, index_mod.score_of(record, bucket)))
        cache.put(spec, hits)
    hits.sort(key=lambda hit: -hit["score"])
    del hits[limit:]
    return [hit for hit in hits if hit["score"] >= floor]
