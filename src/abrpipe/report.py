"""Run summary.

The summary is the only thing most operators look at, so it stays small and
flat: intake counters, plan counters, store counters, the placement total and
the busiest codecs with their counts.  It carries no clock reading, so the
same run always renders the same text."""

from __future__ import annotations

import json

VERSION = "1"


def build(state):
    """Collect the counters for a run."""
    stats = state["stats"]
    cache = state["cache"]

    per_codec = {}
    for record in state["records"]:
        name = record["codec"]
        per_codec[name] = per_codec.get(name, 0) + 1
    busiest = sorted(per_codec.items(), key=lambda pair: (-pair[1], pair[0]))[:3]

    accepted = int(stats.get("accepted", 0))
    rejected = int(stats.get("rejected", 0))
    return {
        "renditions": accepted,
        "rejected": rejected,
        "reject_reasons": dict(stats.get("reject_reasons", {})),
        "total": accepted + rejected,
        "indexed": int(state["index"]["indexed"]),
        "plans": int(stats.get("plans", 0)),
        "candidates": int(stats.get("candidates", 0)),
        "cache_hits": int(cache.hits),
        "cache_misses": int(cache.misses),
        "top_codecs": [[name, count] for name, count in busiest],
        "version": VERSION,
    }


def render(report):
    """Render a summary as text."""
    return json.dumps(report, indent=1)
