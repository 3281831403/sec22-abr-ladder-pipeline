"""Print the current value of every counted target next to its threshold.

Run from the repository root::

    python tools/bench.py

The batch is generated here, so the numbers move only when the implementation
moves.  Every line is one target: current value, comparison, threshold, verdict.
"""

from __future__ import annotations

import random
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from abrpipe import Meter, index, pipeline  # noqa: E402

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


SEED = 500

ACC_MIN = 0.98
PLAN_OPS_MAX = 544
TIGHT_OPS_MAX = 76
WARM_RATIO_MAX = 0.05
INDEX_BYTES_MAX = 4014
BUILD_OPS_MAX = 869
SCALE_BUILD_OPS_MAX = 8906
SCALE_PLAN_OPS_MAX = 540
SCALE_TIGHT_OPS_MAX = 76
SCALE_BYTES_MAX = 39012

ACCEPTED_EXPECT = CORPUS - BAD
SCALE_ACCEPTED_EXPECT = SCALE_CORPUS - SCALE_BAD


def rows():
    out = []
    lines = batch_with_rejects(SEED + 9, CORPUS, BAD)

    build_meter = Meter()
    state = pipeline.build(lines, capacity=CAPACITY, meter=build_meter)
    out.append(("intake ops", build_meter.ops, "<=", BUILD_OPS_MAX))

    report = pipeline.summarize(state)
    out.append(("renditions accepted", report.get("renditions"), "==", ACCEPTED_EXPECT))
    out.append(("lines rejected", report.get("rejected"), "==", BAD))

    payload_lines = batch_with_rejects(SEED + 8, CORPUS, BAD)
    payload_state = pipeline.build(payload_lines, capacity=CAPACITY)
    out.append(
        ("serialized bytes", len(index.serialize(payload_state["index"])), "<=", INDEX_BYTES_MAX)
    )

    plan_lines = batch_with_rejects(SEED + 4, CORPUS, BAD)
    plan_reference = parse_reference(plan_lines)
    plan_state = pipeline.build(plan_lines, capacity=CAPACITY)
    plans = make_plans(SEED + 103, PLANS)
    scores = []
    for spec in plans:
        got = pipeline.plan(plan_state, spec)["hits"]
        scores.append(f1(got, ref_hits(plan_reference, spec)))
    out.append(("mean quality f1", round(sum(scores) / len(scores), 4), ">=", ACC_MIN))
    out.append(("plan ops (36)", plan_state["meter"].ops, "<=", PLAN_OPS_MAX))

    tight_lines = batch_with_rejects(SEED + 5, CORPUS, BAD)
    tight_state = pipeline.build(tight_lines, capacity=CAPACITY)
    for spec in make_plans(SEED + 111, PLANS, limit=1):
        pipeline.plan(tight_state, spec)
    out.append(("plan ops (limit 1)", tight_state["meter"].ops, "<=", TIGHT_OPS_MAX))

    warm_lines = batch_with_rejects(SEED + 6, CORPUS, BAD)
    warm_reference = parse_reference(warm_lines)
    warm_state = pipeline.build(warm_lines, capacity=CAPACITY)
    warm_specs = [
        spec_of(BUCKETS[position % 5]["name"], FLOORS[position % 4], 5)
        for position in range(8)
    ]
    before = warm_state["meter"].ops
    first = [pipeline.plan(warm_state, spec)["hits"] for spec in warm_specs]
    first_cost = warm_state["meter"].ops - before
    before = warm_state["meter"].ops
    second = [pipeline.plan(warm_state, spec)["hits"] for spec in warm_specs]
    second_cost = warm_state["meter"].ops - before
    ratio = 1.0 if not first_cost else second_cost / first_cost
    out.append(("warm/cold ops ratio", round(ratio, 3), "<=", WARM_RATIO_MAX))
    warm_wrong = sum(
        1
        for spec, hits in zip(warm_specs, second)
        if f1(hits, ref_hits(warm_reference, spec)) < 1.0
    )
    out.append(("warm plans wrong", warm_wrong, "==", 0))

    cold = pipeline.build(plan_lines, capacity=CAPACITY)
    mismatches = 0
    for spec in plans[:12]:
        want = ref_hits(plan_reference, spec)
        a = pipeline.plan(cold, spec)["hits"]
        b = pipeline.plan(cold, spec)["hits"]
        if a != b or f1(a, want) < 1.0:
            mismatches += 1
    out.append(("consistency mismatches", mismatches, "==", 0))

    capacity_wrong = 0
    for capacity in (0, 1, 3, 8):
        probe = pipeline.build(plan_lines, capacity=capacity)
        for spec in plans[:8]:
            if pipeline.plan(probe, spec)["hits"] != ref_hits(plan_reference, spec):
                capacity_wrong += 1
    out.append(("answers vs capacity", capacity_wrong, "==", 0))

    store = pipeline.build(plan_lines, capacity=4)
    for spec in make_plans(SEED + 33, 20):
        pipeline.plan(store, spec)
    out.append(("store size at cap 4", store["cache"].stats()["size"], "<=", 4))

    good = make_lines(SEED + 24, ACCEPTED_EXPECT)
    poisoned = pipeline.build(
        good[:90] + [bad_lines()[3]] + good[90:],
        capacity=CAPACITY,
    )
    poison_report = pipeline.summarize(poisoned)
    out.append(("renditions kept", poison_report.get("renditions"), "==", ACCEPTED_EXPECT))

    probe = pipeline.build(plan_lines, capacity=CAPACITY)
    before_text = pipeline.text(probe)
    before_bytes = index.serialize(probe["index"])
    leaked = 0
    for spec in (
        {BUCKET_KEY: BUCKETS[0]["name"], FLOOR_KEY: 400, LIMIT_KEY: 5, "extra": 1},
        {BUCKET_KEY: "bad-bucket", FLOOR_KEY: 400, LIMIT_KEY: 5},
        {BUCKET_KEY: BUCKETS[0]["name"], FLOOR_KEY: -1, LIMIT_KEY: 5},
        {BUCKET_KEY: BUCKETS[0]["name"], FLOOR_KEY: 400, LIMIT_KEY: 0},
        {BUCKET_KEY: BUCKETS[0]["name"], FLOOR_KEY: 400, LIMIT_KEY: 99},
        {BUCKET_KEY: BUCKETS[0]["name"], FLOOR_KEY: True, LIMIT_KEY: 5},
        {BUCKET_KEY: BUCKETS[0]["name"], FLOOR_KEY: 400, LIMIT_KEY: "5"},
        {BUCKET_KEY: 7, FLOOR_KEY: 400, LIMIT_KEY: 5},
        {BUCKET_KEY: BUCKETS[0]["name"], FLOOR_KEY: 400},
        "not a plan",
    ):
        try:
            answer = pipeline.plan(probe, spec)
            if answer.get("ok"):
                leaked += 1
        except Exception:
            leaked += 1
    if pipeline.text(probe) != before_text or index.serialize(probe["index"]) != before_bytes:
        leaked += 1
    out.append(("bad plans accepted", leaked, "==", 0))

    malformed_state = pipeline.build(bad_lines(), capacity=CAPACITY)
    malformed_report = pipeline.summarize(malformed_state)
    out.append(("malformed rejected", malformed_report.get("rejected"), "==", len(bad_lines())))

    one = pipeline.build(plan_lines, capacity=CAPACITY)
    two = pipeline.build(plan_lines, capacity=CAPACITY)
    same_bytes = index.serialize(one["index"]) == index.serialize(two["index"])
    out.append(("identical bytes", 1 if same_bytes else 0, "==", 1))
    same_text = pipeline.text(one) == pipeline.text(two)
    out.append(("identical summary", 1 if same_text else 0, "==", 1))

    scale_lines = batch_with_rejects(SEED + 31, SCALE_CORPUS, SCALE_BAD)
    scale_meter = Meter()
    scale_state = pipeline.build(scale_lines, capacity=CAPACITY, meter=scale_meter)
    out.append(("intake ops (scale)", scale_meter.ops, "<=", SCALE_BUILD_OPS_MAX))
    out.append(
        (
            "renditions accepted (scale)",
            pipeline.summarize(scale_state).get("renditions"),
            "==",
            SCALE_ACCEPTED_EXPECT,
        )
    )
    out.append(
        (
            "serialized bytes (scale)",
            len(index.serialize(scale_state["index"])),
            "<=",
            SCALE_BYTES_MAX,
        )
    )
    for spec in make_plans(SEED + 72, PLANS):
        pipeline.plan(scale_state, spec)
    out.append(("plan ops (scale)", scale_state["meter"].ops, "<=", SCALE_PLAN_OPS_MAX))
    scale_tight = pipeline.build(scale_lines, capacity=CAPACITY)
    for spec in make_plans(SEED + 73, PLANS, limit=1):
        pipeline.plan(scale_tight, spec)
    out.append(("plan ops (scale, limit 1)", scale_tight["meter"].ops, "<=", SCALE_TIGHT_OPS_MAX))
    return out


def main():
    print("%-26s %14s %5s %-10s %s" % ("target", "value", "", "threshold", "verdict"))
    failures = 0
    try:
        measured = rows()
    except Exception as exc:  # pragma: no cover - the initial build can raise
        print("measurement failed: %r" % (exc,))
        return 1
    for name, value, op, limit in measured:
        if op == "<=":
            ok = value is not None and value <= limit
        elif op == ">=":
            ok = value is not None and value >= limit
        else:
            ok = value == limit
        failures += 0 if ok else 1
        print(
            "%-26s %14s %5s %-10s %s"
            % (name, value, "", op + " " + str(limit), "PASS" if ok else "FAIL")
        )
    print("\n%d/%d targets met" % (len(measured) - failures, len(measured)))
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
