"""Time source: monotonic for durations and rates, wall clock for timestamps. Tests drive a ``FakeClock``."""

from __future__ import annotations

import time
from typing import Protocol


class Clock(Protocol):
    def monotonic(self) -> float: ...

    def wall(self) -> float:
        """Seconds since the epoch (local timestamps are derived from it)."""
        ...


class SystemClock:
    def monotonic(self) -> float:
        return time.monotonic()

    def wall(self) -> float:
        return time.time()


class FakeClock:
    """A clock that only moves when told to; ``sleep(seconds)`` also moves the wall clock alone (a suspended PC)."""

    def __init__(self, wall: float = 1_800_000_000.0, mono: float = 1000.0) -> None:
        self._wall, self._mono = wall, mono

    def monotonic(self) -> float:
        return self._mono

    def wall(self) -> float:
        return self._wall

    def advance(self, seconds: float) -> None:
        self._wall += seconds
        self._mono += seconds

    def suspend(self, seconds: float) -> None:
        """The machine slept: the wall clock jumped, the monotonic one may not have (it depends on the platform)."""
        self._wall += seconds


def local_day_start(ts: float) -> float:
    """Epoch seconds of the local midnight that starts the day containing ``ts``."""
    from datetime import datetime

    return datetime.fromtimestamp(ts).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
