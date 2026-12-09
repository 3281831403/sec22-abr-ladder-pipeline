"""Public checks for the sec22-abr-ladder-pipeline pipeline.

The batch below is generated deterministically so a failure is reproducible.
Nothing here measures a budget; it pins the contract the counted targets are
built on: what a batch reports about itself, what a hit looks like, how the
floor narrows a result, that the payload round-trips and that the summary
carries the documented fields.
"""

from __future__ import annotations

import json
import random
import re

from abrpipe import cache, index, pipeline, query

CODECS = ("av1", "h264", "hevc", "vp9")
GEOMETRIES = (
    (3840, 2160), (2560, 1440), (1920, 1080), (1280, 720),
    (960, 540), (640, 360), (480, 270), (320, 180),
)
RATES = (400, 600, 900, 1400, 2200, 3500, 5500, 9000, 14000)
FRAME_RATES = (24, 25, 30, 50, 60, 120)
SEGMENTS = (2, 4, 6, 8, 10, 20, 30)

FLOORS = (300, 500, 700, 850)
TIGHT_FLOORS = (100, 200, 300, 400, 500, 600, 700, 800)
LIMITS = (3, 5, 8, 12)

BUCKETS = index.BUCKETS
BUCKET_BY_NAME = index.BUCKET_BY_NAME

CORPUS = 220
BAD = 20
PLANS = 36
CAPACITY = 8

SCALE_CORPUS = 2200
SCALE_BAD = 200

BUCKET_KEY = "ladder"
FLOOR_KEY = "min_score"
LIMIT_KEY = "limit"
HIT_KEY = "kbps"
_VOCAB_FIELD = "codec"

_NAME = re.compile(r"[a-z][a-z0-9_-]{1,15}\Z")
_DIGITS = re.compile(r"[0-9]{1,7}\Z")
_INT = re.compile(r"-?[0-9]{1,7}\Z")


def make_lines(seed, n):
    """Deterministic batch of well formed rendition sample lines."""
    rng = random.Random(seed)
    lines = []
    for position in range(n):
        width, height = rng.choice(GEOMETRIES)
        codec = rng.choice(CODECS)
        if rng.random() < 0.15:
            codec = codec.upper()
        lines.append(
            "r%04d|%s|%d|%d|%d|%d|%d"
            % (
                position + 1,
                codec,
                width,
                height,
                rng.choice(RATES),
                rng.choice(FRAME_RATES),
                rng.choice(SEGMENTS),
            )
        )
    return lines


def bad_lines():
    """Twenty malformed rendition sample lines, covering every rejection reason."""
    return [
        "not-a-rendition",
        "r0001|h264|1920|1080|3000|30",
        "r0001|h264|1920|1080|3000|30|6|extra",
        "",
        "R0001|h264|1920|1080|3000|30|6",
        "0001|h264|1920|1080|3000|30|6",
        "r|h264|1920|1080|3000|30|6",
        "r0001|h265|1920|1080|3000|30|6",
        "r0001||1920|1080|3000|30|6",
        "r0001|h264|1921|1080|3000|30|6",
        "r0001|h264|1920|1081|3000|30|6",
        "r0001|h264|0|1080|3000|30|6",
        "r0001|h264|1920|99999|3000|30|6",
        "r0001|h264|1920|1080|50|30|6",
        "r0001|h264|1920|1080|70000|30|6",
        "r0001|h264|1920|1080|3000|10|6",
        "r0001|h264|1920|1080|3000|240|6",
        "r0001|h264|1920|1080|3000|30|0",
        "r0001|h264|1920|1080|3000|30|31",
        "r0001|h264|1920|1080|3000|30|6s",
    ]


def malformed_six():
    """One malformed line per rejection reason."""
    return [
        "not-a-rendition",
        "R0002|h264|1920|1080|3000|30|6",
        "r0002|h265|1920|1080|3000|30|6",
        "r0002|h264|1921|1080|3000|30|6",
        "r0002|h264|1920|1080|50|30|6",
        "r0002|h264|1920|1080|3000|30|0",
    ]


def boundary_lines():
    """Well formed lines that sit on the documented edges."""
    return [
        "e001|h264|128|128|100|24|1",
        "e002|av1|7680|4320|60000|120|30",
        "e003|hevc|1920|1080|100|30|6",
        "e004|vp9|1920|1080|60000|60|30",
    ]


def batch_with_rejects(seed, total, bad):
    """A batch of ``total`` lines that carries ``bad`` malformed lines."""
    good = make_lines(seed, total - bad)
    half = len(good) // 2
    noisy = bad_lines() * (bad // len(bad_lines()))
    return good[:half] + noisy + good[half:]


def parse_reference(lines):
    """Independent reading of a batch, used as ground truth."""
    items = []
    for line in lines:
        parts = line.strip().split("|")
        if len(parts) != 7:
            continue
        rendition, codec, w_text, h_text, kbps_text, fps_text, secs_text = parts
        if not _NAME.match(rendition):
            continue
        codec = codec.lower()
        if codec not in CODECS:
            continue
        if not all(
            _DIGITS.match(text)
            for text in (w_text, h_text, kbps_text, fps_text, secs_text)
        ):
            continue
        width, height = int(w_text), int(h_text)
        kbps, fps, secs = int(kbps_text), int(fps_text), int(secs_text)
        if not 128 <= width <= 7680:
            continue
        if not 128 <= height <= 4320:
            continue
        if width % 2 or height % 2:
            continue
        if not 100 <= kbps <= 60000:
            continue
        if not 24 <= fps <= 120:
            continue
        if not 1 <= secs <= 30:
            continue
        items.append(
            {
                "id": len(items),
                "rendition": rendition,
                "codec": codec,
                "w": width,
                "h": height,
                "kbps": kbps,
                "fps": fps,
                "secs": secs,
            }
        )
    return items


def ref_score(item, bucket):
    """Predicted ladder fit score for one rendition sample at one ladder step."""
    rate = item["kbps"] if item["kbps"] < bucket["kbps"] else bucket["kbps"]
    score = 100 + (rate * 900) // bucket["kbps"]
    return min(1000, max(0, score))


def ref_feeds(item, bucket):
    """True when the ladder step takes this rendition sample."""
    return item["w"] >= bucket["w"] and item["h"] >= bucket["h"]


def ref_hits(items, spec):
    bucket = BUCKET_BY_NAME[spec[BUCKET_KEY]]
    rows = []
    for item in items:
        if not ref_feeds(item, bucket):
            continue
        score = ref_score(item, bucket)
        if score < spec[FLOOR_KEY]:
            continue
        rows.append((score, item))
    rows.sort(key=lambda pair: (-pair[0], pair[1]["rendition"]))
    return [
        {
            "id": item["rendition"],
            BUCKET_KEY: bucket["name"],
            "score": score,
            HIT_KEY: item["kbps"],
        }
        for score, item in rows[: spec[LIMIT_KEY]]
    ]


def spec_of(bucket, floor, limit):
    return {BUCKET_KEY: bucket, FLOOR_KEY: floor, LIMIT_KEY: limit}


def make_plans(seed, n, limit=None):
    rng = random.Random(seed)
    floors = FLOORS if limit is None else TIGHT_FLOORS
    plans = []
    seen = set()
    attempts = 0
    while len(plans) < n:
        attempts += 1
        if attempts > 20000:
            raise ValueError("cannot build %d distinct plans" % n)
        spec = spec_of(
            rng.choice([bucket["name"] for bucket in BUCKETS]),
            rng.choice(floors),
            limit if limit is not None else rng.choice(LIMITS),
        )
        key = (spec[BUCKET_KEY], spec[FLOOR_KEY], spec[LIMIT_KEY])
        if key in seen:
            continue
        seen.add(key)
        plans.append(spec)
    return plans


def expected_indexed(items):
    total = 0
    for item in items:
        for bucket in BUCKETS:
            if ref_feeds(item, bucket):
                total += 1
    return total


def top_vocab(items, top=3):
    counts = {}
    for item in items:
        counts[item[_VOCAB_FIELD]] = counts.get(item[_VOCAB_FIELD], 0) + 1
    ranked = sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))[:top]
    return [[name, count] for name, count in ranked]


def f1(got, want):
    got_ids = {hit["id"] for hit in got}
    want_ids = {hit["id"] for hit in want}
    if not want_ids:
        return 1.0 if not got_ids else 0.0
    if not got_ids:
        return 0.0
    common = len(got_ids & want_ids)
    if not common:
        return 0.0
    precision = common / len(got_ids)
    recall = common / len(want_ids)
    return 2 * precision * recall / (precision + recall)


def ids(hits):
    return [hit["id"] for hit in hits]


EXPECTED_FIELDS = {
    "renditions",
    "rejected",
    "reject_reasons",
    "total",
    "indexed",
    "plans",
    "candidates",
    "cache_hits",
    "cache_misses",
    "top_codecs",
    "version",
}


def test_batch_counts_clean_and_malformed():
    lines = make_lines(500, 40) + bad_lines()
    state = pipeline.build(lines)
    report = pipeline.summarize(state)
    assert report["renditions"] == 40
    assert report["rejected"] == len(bad_lines())
    assert report["total"] == len(lines)
    assert sum(report["reject_reasons"].values()) == len(bad_lines())


def test_plan_shape_and_order():
    lines = make_lines(500 + 1, 60)
    state = pipeline.build(lines)
    spec = spec_of("l240", 300, 5)
    answer = pipeline.plan(state, spec)
    assert answer["ok"] is True
    hits = answer["hits"]
    assert isinstance(hits, list) and len(hits) == 5
    for hit in hits:
        assert set(hit) == {"id", BUCKET_KEY, "score", HIT_KEY}
        assert isinstance(hit["id"], str)
        assert hit[BUCKET_KEY] == "l240"
        assert isinstance(hit["score"], int) and not isinstance(hit["score"], bool)
        assert isinstance(hit[HIT_KEY], int) and not isinstance(hit[HIT_KEY], bool)
    order = [(-hit["score"], hit["id"]) for hit in hits]
    assert order == sorted(order)


def test_score_floor_narrows_result():
    lines = make_lines(500 + 2, 80)
    items = parse_reference(lines)
    state = pipeline.build(lines)
    for spec in (
        spec_of("l240", 300, 4),
        spec_of("l540", 500, 3),
        spec_of("l720", 700, 6),
    ):
        got = ids(pipeline.plan(state, spec)["hits"])
        want = ids(ref_hits(items, spec))
        assert got == want, spec


def test_serialized_payload_roundtrips():
    lines = make_lines(500 + 3, 60) + bad_lines()
    items = parse_reference(lines)
    state = pipeline.build(lines)
    data = index.serialize(state["index"])
    assert isinstance(data, bytes) and data
    restored = index.deserialize(data)
    assert index.serialize(restored) == data
    for spec in (
        spec_of("l240", 300, 4),
        spec_of("l540", 500, 2),
        spec_of("l720", 700, 6),
    ):
        from_copy = query.run(restored, cache.Cache(8), spec)
        assert ids(from_copy) == ids(ref_hits(items, spec)), spec


def test_summary_schema_and_rendered_text():
    lines = make_lines(500 + 4, 50)
    state = pipeline.build(lines)
    assert pipeline.plan(state, spec_of("l240", 300, 3))["ok"] is True
    report = pipeline.summarize(state)
    assert set(report) == EXPECTED_FIELDS
    assert report["version"] == "1"
    assert report["plans"] == 1
    assert report["renditions"] == 50
    assert report["indexed"] == expected_indexed(parse_reference(lines))
    rendered = pipeline.text(state)
    parsed = json.loads(rendered)
    assert parsed == report
    assert parsed["top_codecs"]
    for entry in parsed["top_codecs"]:
        assert isinstance(entry, list) and len(entry) == 2
        assert isinstance(entry[0], str) and isinstance(entry[1], int)
