"""Power cuts: a grid-tied inverter switches itself off when the grid is down, so those hours are nobody's fault.

The owner logs a cut (start time and length). Its hours are taken out of what the sunlight allowed that day, so the
result judges only the hours the inverter could work.

Stored as SYSTEM#<id> / EVENT#<time>#cut. Code without this module ignores the type, so the feature can be removed
without touching the data. To switch it off, set OUTAGES_ON = False here and hide the "d-cut" row in index.html.
"""
from __future__ import annotations

from datetime import timedelta

import solar

OUTAGES_ON = True
MAX_HOURS = 12
RESTART = timedelta(minutes=30)       # inverters check the grid for a few minutes before starting again
GRID_WORDS = ("grid", "utility", "mains")


def _spans(cuts: list[dict]) -> list[tuple]:
    """(start, end) of each cut, with overlapping cuts merged."""
    spans = sorted((solar.parse_local(c["time"]), solar.parse_local(c["time"]) + timedelta(hours=float(c["hours"])))
                   for c in cuts)
    merged = []
    for a, b in spans:
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(b, merged[-1][1]))
        else:
            merged.append((a, b))
    return merged


def split(events: list[dict]) -> tuple[list[dict], list[dict]]:
    """(cuts, every other event)"""
    cuts = [e for e in events if e.get("type") == "power_cut"]
    return (cuts if OUTAGES_ON else []), [e for e in events if e.get("type") != "power_cut"]


def take_out(hourly: list[dict], cuts: list[dict]) -> list[dict]:
    """The hourly rows with the share of each hour that had no grid removed from expected_kw."""
    spans = _spans(cuts)
    if not spans:
        return hourly
    out = []
    for r in hourly:
        end = solar.parse_local(r["time"])
        start = end - timedelta(hours=1)
        dark = sum(max(0.0, (min(b, end) - max(a, start)).total_seconds()) for a, b in spans) / 3600
        out.append({**r, "expected_kw": round(r["expected_kw"] * (1 - min(1.0, dark)), 4)} if dark else r)
    return out


def forgive_grid_state(readings: list[dict], cuts: list[dict]) -> list[dict]:
    """A 'No Grid' message during a logged cut is expected, not a fault. Any other fault code still counts."""
    spans = _spans(cuts)

    def during_cut(r):
        t = solar.parse_local(r["time"])
        return any(a <= t <= b + RESTART for a, b in spans)

    return [{**r, "state": None} if r.get("state") and any(w in str(r["state"]).lower() for w in GRID_WORDS)
            and during_cut(r) else r for r in readings]
