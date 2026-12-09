"""ladder fit score estimates and ladder step postings.

Every accepted rendition sample is filed under every ladder step, so a ladder
plan can walk the short list for its ladder step instead of the whole batch.
The estimate is the share of the ladder step baseline the source reaches,
worked out from the rendition sample numbers.

Serialisation writes the whole structure out as JSON with one space of
indentation: easy to inspect by hand, which matters while the table is still
moving.

One unit is charged per placement."""

from __future__ import annotations

import json
import time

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
_NUM_FIELDS = ("w", "h", "kbps", "fps", "secs")
_VOCAB_FIELD = "codec"

_MAGIC = "ABL1"


def score_of(record, bucket):
    """Predicted ladder fit score for one rendition sample at one ladder step."""
    score = 100 + (record["kbps"] * 900) // bucket["kbps"]
    return round(float(score), 3)


def feeds(record, bucket):
    """True when the ladder step can take this rendition sample."""
    return record["w"] >= bucket["w"] and record["h"] >= bucket["h"]


def _structure(records, postings):
    return {
        "records": list(records),
        "buckets": [dict(bucket) for bucket in BUCKETS],
        "postings": postings,
        "indexed": sum(len(ids) for ids in postings.values()),
    }


def build(records, meter=None):
    """File every rendition sample under every ladder step; one unit per placement."""
    meter = meter if meter is not None else Meter()
    postings = {bucket["name"]: [] for bucket in BUCKETS}
    for record in records:
        for bucket in BUCKETS:
            meter.charge(1)
            postings[bucket["name"]].append(record["id"])
    return _structure(records, postings)


def serialize(index):
    """Write the index out as bytes."""
    payload = {
        "magic": _MAGIC,
        "written_at": round(time.time(), 6),
        "records": index["records"],
        "postings": index["postings"],
    }
    return json.dumps(payload, indent=1).encode("utf-8")


def deserialize(data):
    """Rebuild an index from :func:`serialize` output."""
    payload = json.loads(data.decode("utf-8"))
    if payload.get("magic") != _MAGIC:
        raise ValueError("unknown index payload")
    postings = {name: list(ids) for name, ids in payload["postings"].items()}
    return _structure(payload["records"], postings)
