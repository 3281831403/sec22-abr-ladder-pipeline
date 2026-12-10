"""Ladder fit score estimates and ladder step postings.

Every accepted rendition sample is filed under every ladder step it feeds, so
a ladder plan can walk the ordered short list for its ladder step instead of
the whole batch.  A posting carries the estimate up front, already ordered
best first, so a plan can stop as soon as it has the hits the caller asked
for.  The estimate is the share of the ladder step baseline the source
reaches, worked out from the rendition sample numbers (the rate is capped at
the ladder step baseline).

Serialisation writes a compact, deterministic payload: no wall clock, sorted
keys, and zlib compression.  The postings are not stored because they are a
pure function of the records; :func:`deserialize` rebuilds them, so a
round-trip is byte-identical.

One unit is charged per placement.  Ordering the postings is part of that
placement.
"""

from __future__ import annotations

import json
import zlib

from . import Meter

BUCKETS = (
    {"name": "l240", "w": 426, "h": 240, "kbps": 400},
    {"name": "l360", "w": 640, "h": 360, "kbps": 800},
    {"name": "l540", "w": 960, "h": 540, "kbps": 1600},
    {"name": "l720", "w": 1280, "h": 720, "kbps": 3000},
    {"name": "l1080", "w": 1920, "h": 1080, "kbps": 6000},
)

BUCKET_BY_NAME = {bucket["name"]: bucket for bucket in BUCKETS}

QUALITY_MAX = 1000

FIELDS = ("rendition", "codec", "w", "h", "kbps", "fps", "secs")
_NAME_FIELD = "rendition"

_MAGIC = "ABL2"


def score_of(record, bucket):
    """Predicted ladder fit score for one rendition sample at one ladder step."""
    rate = record["kbps"] if record["kbps"] < bucket["kbps"] else bucket["kbps"]
    score = 100 + (rate * 900) // bucket["kbps"]
    return min(QUALITY_MAX, max(0, score))


def feeds(record, bucket):
    """True when the ladder step can take this rendition sample."""
    return record["w"] >= bucket["w"] and record["h"] >= bucket["h"]


def _order(records, bucket):
    """The records feeding one ladder step, best first, ties by rendition name."""
    ranked = [
        (score_of(record, bucket), record)
        for record in records
        if feeds(record, bucket)
    ]
    ranked.sort(key=lambda pair: (-pair[0], pair[1][_NAME_FIELD]))
    return [
        [score, record[_NAME_FIELD], int(record["kbps"])]
        for score, record in ranked
    ]


def _postings(records):
    return {bucket["name"]: _order(records, bucket) for bucket in BUCKETS}


def _structure(records, postings):
    return {
        "records": list(records),
        "buckets": [dict(bucket) for bucket in BUCKETS],
        "postings": postings,
        "indexed": sum(len(entries) for entries in postings.values()),
    }


# The postings are derived from the records alone, so they are recomputed
# whenever a structure is rebuilt (build, deserialize) rather than carried.


def build(records, meter=None):
    """File every rendition sample under every ladder step it feeds.

    One unit is charged per placement; a record that does not fit a ladder
    step is not filed there and costs nothing at that step.
    """
    meter = meter if meter is not None else Meter()
    postings = {}
    for bucket in BUCKETS:
        ranked = []
        for record in records:
            if not feeds(record, bucket):
                continue
            meter.charge(1)
            ranked.append([score_of(record, bucket), record[_NAME_FIELD], int(record["kbps"])])
        ranked.sort(key=lambda entry: (-entry[0], entry[1]))
        postings[bucket["name"]] = ranked
    return _structure(records, postings)


def serialize(index):
    """Write the index out as deterministic bytes."""
    payload = {
        "m": _MAGIC,
        "f": list(FIELDS),
        "r": [[record[field] for field in FIELDS] for record in index["records"]],
    }
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return zlib.compress(raw, 9)


def deserialize(data):
    """Rebuild an index from :func:`serialize` output."""
    payload = json.loads(zlib.decompress(data).decode("utf-8"))
    if payload.get("m") != _MAGIC:
        raise ValueError("unknown index payload")
    fields = payload["f"]
    if tuple(fields) != FIELDS:
        raise ValueError("unknown record layout")
    records = []
    for position, row in enumerate(payload["r"]):
        record = dict(zip(fields, row))
        record["id"] = position
        records.append(record)
    return _structure(records, _postings(records))
