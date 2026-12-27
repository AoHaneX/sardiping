"""Network usage from interface byte counters. No I/O, no Qt.

The rate is the difference of two counter readings divided by the time that really elapsed between them (monotonic
clock), never by the nominal interval. A reading that cannot be trusted rebases the meter instead of producing a spike:

* ``baseline``: first reading, or the interface changed;
* ``counter_reset``: a counter went backwards (adapter reset, driver reload);
* ``gap``: far more time than expected elapsed (the PC slept, the app was suspended);
* ``no_adapter``: nothing to read.

This is the *used* rate, not the *available* bandwidth: it says nothing about what the line could carry.
"""

from __future__ import annotations

from dataclasses import dataclass

MAX_GAP_S = 10.0


@dataclass(frozen=True)
class TrafficSample:
    rx_bps: float | None  # bytes per second received; None when the meter just rebased or nothing is readable
    tx_bps: float | None
    reason: str = "ok"  # ok | baseline | counter_reset | gap | no_adapter


class TrafficMeter:
    def __init__(self, max_gap_s: float = MAX_GAP_S) -> None:
        self.max_gap_s = max_gap_s
        self._last: tuple[float, str, int, int] | None = None
        self.peak_rx = 0.0
        self.peak_tx = 0.0

    def reset(self) -> None:
        self._last = None

    def update(self, now: float, key: str | None, rx: int | None = None, tx: int | None = None) -> TrafficSample:
        """``key`` names the interface being read; ``None`` (or missing counters) means no adapter."""
        if key is None or rx is None or tx is None:
            self._last = None
            return TrafficSample(None, None, "no_adapter")
        previous, self._last = self._last, (now, key, rx, tx)
        if previous is None or previous[1] != key:
            return TrafficSample(None, None, "baseline")
        elapsed = now - previous[0]
        if elapsed <= 0:
            return TrafficSample(None, None, "gap")
        if elapsed > self.max_gap_s:
            return TrafficSample(None, None, "gap")
        if rx < previous[2] or tx < previous[3]:
            return TrafficSample(None, None, "counter_reset")
        rx_bps, tx_bps = (rx - previous[2]) / elapsed, (tx - previous[3]) / elapsed
        self.peak_rx, self.peak_tx = max(self.peak_rx, rx_bps), max(self.peak_tx, tx_bps)
        return TrafficSample(rx_bps, tx_bps)
