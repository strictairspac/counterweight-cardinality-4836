"""Shift windows used to charge database measurements.

A batch is charged to the shift that accepted it (接单班次), so the key is
derived from the enqueue timestamp rather than from execution time. Windows
are aligned to the Unix epoch, which keeps them stable across restarts.
"""

from datetime import datetime, timezone

from src.config.settings import SHIFT_HOURS


def window(at):
    """Return (shift_key, starts_at, ends_at) for the shift containing `at`."""
    span = int(SHIFT_HOURS) * 3600
    start = (int(at) // span) * span
    end = start + span
    stamp = datetime.fromtimestamp(start, timezone.utc).strftime("%Y%m%dT%H")
    return f"SHIFT-{stamp}", start, end


def current(now):
    return window(now)[0]
