"""Outage periods from state changes. A suspension of the monitoring is never an outage."""

from __future__ import annotations

from ..models.records import OUTAGE_STATES, ConnState, Outage

KINDS = {ConnState.OFFLINE: "offline", ConnState.INTERFACE_DOWN: "interface_down"}


class OutageTracker:
    def __init__(self) -> None:
        self.current: Outage | None = None

    def update(self, state: ConnState, now: float, onset: float | None, reason: str) -> tuple[str, Outage | None]:
        """Returns ``(action, outage)`` with action ``opened`` | ``closed`` | ``changed`` | ``""``.

        ``onset`` is when the first probe of the failing streak went unanswered (earlier than the confirmation).
        """
        if state in OUTAGE_STATES:
            kind = KINDS[state]
            if self.current is None:
                start = min(onset, now) if onset is not None else now
                self.current = Outage(start=start, end=None, kind=kind, reason=reason)
                return "opened", self.current
            if self.current.kind != kind:  # the cable came out while the line was already down, or the reverse
                self.current.kind, self.current.reason = kind, reason
                return "changed", self.current
            return "", self.current
        if self.current is not None:
            closed, self.current = self.current, None
            closed.end = now
            return "closed", closed
        return "", None

    def truncate(self, at: float) -> Outage | None:
        """Close the open outage at ``at`` because monitoring stops there (sleep, pause, exit)."""
        if self.current is None:
            return None
        closed, self.current = self.current, None
        closed.end, closed.truncated = max(at, closed.start), True
        return closed
