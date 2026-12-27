"""Latency, loss and jitter over a sliding window of probes. No I/O, no Qt.

Method (documented in docs/mesures-reseau.md):

* a probe either has a round-trip time or it has none; **a missing answer is never turned into 0 ms**;
* loss is the share of probes without answer in the window;
* jitter is the mean absolute difference between the round-trip times of two *consecutive answered* probes (the
  mean one-way-delay-variation of RFC 3393, applied to round trips). A pair that straddles a lost probe is skipped.
  It needs ``MIN_JITTER_PAIRS`` pairs, otherwise it is unavailable (``None``).
"""

from __future__ import annotations

from collections import deque

MIN_JITTER_PAIRS = 3


class LatencyWindow:
    def __init__(self, size: int = 60) -> None:
        self._probes: deque[float | None] = deque(maxlen=size)
        self.total_sent = 0
        self.total_lost = 0

    def add(self, rtt_ms: float | None) -> None:
        if rtt_ms is not None and rtt_ms < 0:
            raise ValueError("a round-trip time cannot be negative")
        self._probes.append(rtt_ms)
        self.total_sent += 1
        if rtt_ms is None:
            self.total_lost += 1

    def clear(self) -> None:
        """Forget the window (after a suspension: old probes say nothing about the connection now)."""
        self._probes.clear()

    @property
    def count(self) -> int:
        return len(self._probes)

    def _answered(self) -> list[float]:
        return [p for p in self._probes if p is not None]

    def last(self) -> float | None:
        return self._probes[-1] if self._probes else None

    def average(self) -> float | None:
        values = self._answered()
        return sum(values) / len(values) if values else None

    def maximum(self) -> float | None:
        values = self._answered()
        return max(values) if values else None

    def minimum(self) -> float | None:
        values = self._answered()
        return min(values) if values else None

    def loss_pct(self) -> float | None:
        if not self._probes:
            return None
        return 100.0 * sum(1 for p in self._probes if p is None) / len(self._probes)

    def jitter(self) -> float | None:
        diffs = [
            abs(b - a)
            for a, b in zip(self._probes, list(self._probes)[1:], strict=False)
            if a is not None and b is not None
        ]
        if len(diffs) < MIN_JITTER_PAIRS:
            return None
        return sum(diffs) / len(diffs)

    def recent_average(self, n: int = 10) -> float | None:
        """Average of the answered probes among the last ``n`` (what the state logic compares to a threshold)."""
        values = [p for p in list(self._probes)[-n:] if p is not None]
        return sum(values) / len(values) if values else None
