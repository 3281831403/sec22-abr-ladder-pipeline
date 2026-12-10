"""Intake for raw rendition sample lines.

A line is kept only when every segment holds up: exactly seven fields, a
rendition name that matches the documented shape, a known codec (case is
normalised), five plain digit strings, and numbers inside the documented
bounds (even geometry within 128..7680 x 128..4320, 100..60000 kbps,
24..120 fps, 1..30 second segments).  Anything else is dropped and counted
under a short reason code; a dropped line never becomes a record and never
touches the accepted statistics.

Each line is charged one unit, kept or dropped.
"""

from __future__ import annotations

import re

from . import Meter

CODECS = ("av1", "h264", "hevc", "vp9")

_NAME = re.compile(r"[a-z][a-z0-9_-]{1,15}\Z")
_DIGITS = re.compile(r"[0-9]{1,7}\Z")

MIN_WIDTH, MAX_WIDTH = 128, 7680
MIN_HEIGHT, MAX_HEIGHT = 128, 4320
MIN_KBPS, MAX_KBPS = 100, 60000
MIN_FPS, MAX_FPS = 24, 120
MIN_SECS, MAX_SECS = 1, 30


def _bump(reasons, code):
    reasons[code] = reasons.get(code, 0) + 1


def parse_lines(lines, meter=None):
    """Split raw lines into records.

    Returns ``(records, reasons)``.  ``reasons`` maps a short code to the number
    of lines dropped for it; ids are assigned in acceptance order starting at 0.
    """
    meter = meter if meter is not None else Meter()
    records = []
    reasons = {}
    for line in lines:
        meter.charge(1)
        parts = line.strip().split("|")
        if len(parts) != 7:
            _bump(reasons, "bad_fields")
            continue
        rendition, codec, w_text, h_text, kbps_text, fps_text, secs_text = parts
        if not _NAME.match(rendition):
            _bump(reasons, "bad_name")
            continue
        codec = codec.lower()
        if codec not in CODECS:
            _bump(reasons, "bad_codec")
            continue
        if not all(
            _DIGITS.match(text)
            for text in (w_text, h_text, kbps_text, fps_text, secs_text)
        ):
            _bump(reasons, "bad_number")
            continue
        width, height = int(w_text), int(h_text)
        kbps, fps, secs = int(kbps_text), int(fps_text), int(secs_text)
        if (
            not MIN_WIDTH <= width <= MAX_WIDTH
            or not MIN_HEIGHT <= height <= MAX_HEIGHT
            or width % 2
            or height % 2
        ):
            _bump(reasons, "bad_geometry")
            continue
        if not MIN_KBPS <= kbps <= MAX_KBPS:
            _bump(reasons, "bad_rate")
            continue
        if not MIN_FPS <= fps <= MAX_FPS:
            _bump(reasons, "bad_fps")
            continue
        if not MIN_SECS <= secs <= MAX_SECS:
            _bump(reasons, "bad_segment")
            continue
        records.append(
            {
                "id": len(records),
                "rendition": rendition,
                "codec": codec,
                "w": width,
                "h": height,
                "kbps": kbps,
                "fps": fps,
                "secs": secs,
            }
        )
    return records, reasons
