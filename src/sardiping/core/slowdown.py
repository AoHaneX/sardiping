"""Slowdown evidence. A drop of the *used* rate alone is never a slowdown: the user may simply have stopped downloading.

Only three observations are reported:

* ``TransferWatcher``: a transfer that was running (sustained rate) stops abruptly **while probes fail**;
* simultaneous latency and loss degradation: that is the ``DEGRADED`` state of ``core/state.py``;
* ``speed_drop``: an *active* test far below the median of earlier comparable tests (same server, same kind).
"""

from __future__ import annotations

from collections import deque
from statistics import median

ACTIVE_BPS = 500_000  # 0.5 MB/s sustained is a transfer, not background chatter
WINDOW_S = 6.0
STALL_FRACTION = 0.05


class TransferWatcher:
    """Feed it the used rate (and whether probes are failing) once per reading; it says when a transfer was cut."""

    def __init__(self) -> None:
        self._recent: deque[tuple[float, float]] = deque()
        self._stalled_since: float | None = None

    def reset(self) -> None:
        self._recent.clear()
        self._stalled_since = None

    def update(self, now: float, rx_bps: float | None, probes_failing: bool) -> bool:
        if rx_bps is None:
            self.reset()
            return False
        self._recent.append((now, rx_bps))
        while self._recent and now - self._recent[0][0] > WINDOW_S:
            self._recent.popleft()
        peak = max(rate for _, rate in self._recent)
        if peak < ACTIVE_BPS or rx_bps > peak * STALL_FRACTION:
            self._stalled_since = None
            return False
        if self._stalled_since is None:
            self._stalled_since = now
        if probes_failing and now - self._stalled_since >= 1.0:
            self._recent.clear()  # reported once for this transfer
            self._stalled_since = None
            return True
        return False


def speed_drop(current_bps: float, previous_bps: list[float], ratio: float = 0.6, min_samples: int = 3) -> float | None:
    """The share of the usual rate (0..1) when ``current_bps`` is confirmed far below earlier comparable tests."""
    if len(previous_bps) < min_samples:
        return None
    usual = median(previous_bps)
    if usual <= 0:
        return None
    share = current_bps / usual
    return share if share < ratio else None
