"""Run summary.

The summary is the only thing most operators look at, so it stays small and
flat: counters, the busiest codecs with their counts, and the cache counters
of the run.  It is rendered as JSON with sorted keys and no wall clock or
other run-dependent reading, so two runs over the same batch render the
same bytes and the same text.

``version`` is the string ``"1"``: the summary schema version.
"""

from __future__ import annotations

import json

_TOP_CODECS = 3


def build(state):
    """Collect the counters for a run."""
    stats = state["stats"]
    cache_stats = state["cache"].stats()
    index_obj = state["index"]

    per_codec = {}
    for record in state["records"]:
        name = record["codec"]
        per_codec[name] = per_codec.get(name, 0) + 1
    busiest = sorted(per_codec.items(), key=lambda pair: (-pair[1], pair[0]))[:_TOP_CODECS]

    accepted = int(stats.get("accepted", 0))
    rejected = int(stats.get("rejected", 0))
    return {
        "renditions": accepted,
        "rejected": rejected,
        "reject_reasons": dict(sorted(stats.get("reject_reasons", {}).items())),
        "total": accepted + rejected,
        "indexed": int(index_obj["indexed"]),
        "plans": int(stats.get("plans", 0)),
        "candidates": int(stats.get("candidates", 0)),
        "cache_hits": int(cache_stats["hits"]),
        "cache_misses": int(cache_stats["misses"]),
        "top_codecs": [[name, count] for name, count in busiest],
        "version": "1",
    }


def render(report):
    """Render a summary as text."""
    return json.dumps(report, indent=1, sort_keys=True)
