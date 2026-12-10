"""End to end wiring.

``build`` turns a batch of rendition sample lines into the state every later
call works against; ``plan`` answers one ladder plan; ``summarize`` and
``text`` expose the run summary.

The intake is fed one line at a time so a very large batch never has to be
materialised twice, which keeps peak memory flat when the collector replays a
busy hour.

A rebuild is a fresh state: nothing is carried over from an earlier batch,
and a rejected plan leaves the state exactly as it found it.

The cache and the answer are one answer: a cached plan and a freshly
assembled plan for the same ladder step, floor and limit return the same
hits, and a caller may edit its own copy without disturbing the next one.
"""

from __future__ import annotations

from . import Meter
from . import cache as cache_mod
from . import index as index_mod
from . import ingest as ingest_mod
from . import query as query_mod
from . import report as report_mod

DEFAULT_CAPACITY = 8


def build(lines, capacity=DEFAULT_CAPACITY, meter=None):
    """Build the state for a batch of rendition sample lines."""
    meter = meter if meter is not None else Meter()
    records = []
    reasons = {}
    total = 0
    for line in lines:
        total += 1
        kept, dropped = ingest_mod.parse_lines([line], meter=meter)
        records.extend(kept)
        for code, count in dropped.items():
            reasons[code] = reasons.get(code, 0) + count
    index_obj = index_mod.build(records, meter=meter)
    return {
        "capacity": capacity,
        "records": records,
        "index": index_obj,
        "cache": cache_mod.Cache(capacity),
        "meter": Meter(),
        "stats": {
            "accepted": len(records),
            "rejected": total - len(records),
            "reject_reasons": reasons,
            "plans": 0,
            "candidates": 0,
        },
    }


def plan(state, spec):
    """Answer one ladder plan; ``{"ok": bool, "hits": [...], "reason": str}``.

    A rejected plan comes back as ``ok`` false with no hits, and leaves the
    counters, the cache and the index untouched.
    """
    try:
        hits = query_mod.run(state["index"], state["cache"], spec, meter=state["meter"])
    except ValueError as exc:
        return {"ok": False, "hits": [], "reason": str(exc)}
    state["stats"]["plans"] += 1
    state["stats"]["candidates"] += len(hits)
    return {"ok": True, "hits": list(hits), "reason": ""}


def summarize(state):
    """Return the run summary for a state."""
    return report_mod.build(state)


def text(state):
    """Return the rendered run summary for a state."""
    return report_mod.render(report_mod.build(state))
