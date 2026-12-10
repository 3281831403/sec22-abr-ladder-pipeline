"""ladder fit score estimates and ladder step postings.

Every accepted rendition sample is filed under each ladder step it can feed,
so a ladder plan can walk the short list for its ladder step instead of the
whole batch.  The estimate is the share of the ladder step baseline the source
reaches, worked out from the rendition sample numbers and capped to the
documented 0..1000 range.

Serialisation writes a compact deterministic binary layout: a magic header, a
codec vocabulary, then one fixed-size record row per rendition sample.  The
same batch always produces the same bytes, and the postings are rebuilt from
the records on load, so a restored index behaves exactly like the original.

One unit is charged per placement."""

from __future__ import annotations

import struct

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

_MAGIC = b"ABL1"
_ROW = struct.Struct(">BHHHBB")  # codec idx, w, h, kbps, fps, secs
_COUNT = struct.Struct(">I")


def score_of(record, bucket):
    """Predicted ladder fit score for one rendition sample at one ladder step."""
    rate = record["kbps"] if record["kbps"] < bucket["kbps"] else bucket["kbps"]
    score = 100 + (rate * 900) // bucket["kbps"]
    return min(QUALITY_MAX, max(0, score))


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


def _postings_for(records):
    postings = {bucket["name"]: [] for bucket in BUCKETS}
    for record in records:
        for bucket in BUCKETS:
            if feeds(record, bucket):
                postings[bucket["name"]].append(record["id"])
    return postings


def build(records, meter=None):
    """File every rendition sample under each ladder step it feeds.

    One unit is charged per placement.
    """
    meter = meter if meter is not None else Meter()
    postings = {bucket["name"]: [] for bucket in BUCKETS}
    for record in records:
        for bucket in BUCKETS:
            if feeds(record, bucket):
                meter.charge(1)
                postings[bucket["name"]].append(record["id"])
    return _structure(records, postings)


def serialize(index):
    """Write the index out as deterministic bytes."""
    records = index["records"]
    vocab = []
    vocab_index = {}
    for record in records:
        codec = record["codec"]
        if codec not in vocab_index:
            vocab_index[codec] = len(vocab)
            vocab.append(codec)
    out = bytearray()
    out += _MAGIC
    out.append(len(vocab))
    for codec in vocab:
        data = codec.encode("utf-8")
        out.append(len(data))
        out += data
    out += _COUNT.pack(len(records))
    for record in records:
        name = record["rendition"].encode("utf-8")
        out.append(len(name))
        out += name
        out += _ROW.pack(
            vocab_index[record["codec"]],
            record["w"],
            record["h"],
            record["kbps"],
            record["fps"],
            record["secs"],
        )
    return bytes(out)


def deserialize(data):
    """Rebuild an index from :func:`serialize` output."""
    if data[: len(_MAGIC)] != _MAGIC:
        raise ValueError("unknown index payload")
    pos = len(_MAGIC)
    vocab_count = data[pos]
    pos += 1
    vocab = []
    for _ in range(vocab_count):
        size = data[pos]
        pos += 1
        vocab.append(data[pos : pos + size].decode("utf-8"))
        pos += size
    (count,) = _COUNT.unpack_from(data, pos)
    pos += _COUNT.size
    records = []
    for position in range(count):
        size = data[pos]
        pos += 1
        name = data[pos : pos + size].decode("utf-8")
        pos += size
        codec_idx, width, height, kbps, fps, secs = _ROW.unpack_from(data, pos)
        pos += _ROW.size
        records.append(
            {
                "id": position,
                "rendition": name,
                "codec": vocab[codec_idx],
                "w": width,
                "h": height,
                "kbps": kbps,
                "fps": fps,
                "secs": secs,
            }
        )
    return _structure(records, _postings_for(records))
