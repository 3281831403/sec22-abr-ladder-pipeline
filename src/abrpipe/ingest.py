"""Intake for raw rendition sample lines.

A line is kept only when it matches the documented record shape: seven
``|``-separated fields, a rendition name, a known codec, and five plain
decimal numbers inside the documented ranges.  Anything else is dropped and
counted under a short reason code; a malformed line never produces a record
and never disturbs the counters of lines that came before it.

Every line costs one unit, whatever the outcome: intake reads it exactly
once.  Placement into the ladder structure is charged by :mod:`abrpipe.index`.
"""

from __future__ import annotations

import re

from . import Meter

CODECS = ("av1", "h264", "hevc", "vp9")

NAME_RE = re.compile(r"[a-z][a-z0-9_-]{1,15}\Z")
DIGITS_RE = re.compile(r"[0-9]{1,7}\Z")

W_MIN, W_MAX = 128, 7680
H_MIN, H_MAX = 128, 4320
KBPS_MIN, KBPS_MAX = 100, 60000
FPS_MIN, FPS_MAX = 24, 120
SECS_MIN, SECS_MAX = 1, 30


def _bump(reasons, code):
    reasons[code] = reasons.get(code, 0) + 1


def _number(text):
    """Return the integer value of a plain decimal field, or ``None``."""
    if not DIGITS_RE.match(text):
        return None
    return int(text)


def _reject(parts, reasons):
    """Return the rejection code for a seven-field line, or ``None``."""
    rendition, codec, w_text, h_text, kbps_text, fps_text, secs_text = parts
    if not NAME_RE.match(rendition):
        return "name"
    if codec.lower() not in CODECS:
        return "codec"

    numbers = {}
    for field, text in (
        ("w", w_text),
        ("h", h_text),
        ("kbps", kbps_text),
        ("fps", fps_text),
        ("secs", secs_text),
    ):
        value = _number(text)
        if value is None:
            return "number"
        numbers[field] = value

    if not W_MIN <= numbers["w"] <= W_MAX:
        return "width"
    if not H_MIN <= numbers["h"] <= H_MAX:
        return "height"
    if numbers["w"] % 2 or numbers["h"] % 2:
        return "odd_size"
    if not KBPS_MIN <= numbers["kbps"] <= KBPS_MAX:
        return "kbps"
    if not FPS_MIN <= numbers["fps"] <= FPS_MAX:
        return "fps"
    if not SECS_MIN <= numbers["secs"] <= SECS_MAX:
        return "secs"
    return None


def parse_lines(lines, meter=None):
    """Split raw lines into records.

    Returns ``(records, reasons)``.  ``reasons`` maps a short code to the
    number of lines dropped for it; ids are assigned in acceptance order
    starting at 0.
    """
    meter = meter if meter is not None else Meter()
    records = []
    reasons = {}
    for line in lines:
        meter.charge(1)
        parts = line.strip().split("|")
        if len(parts) != 7:
            _bump(reasons, "fields")
            continue
        code = _reject(parts, reasons)
        if code is not None:
            _bump(reasons, code)
            continue
        records.append(
            {
                "id": len(records),
                "rendition": parts[0],
                "codec": parts[1].strip().lower(),
                "w": int(parts[2]),
                "h": int(parts[3]),
                "kbps": int(parts[4]),
                "fps": int(parts[5]),
                "secs": int(parts[6]),
            }
        )
    return records, reasons
