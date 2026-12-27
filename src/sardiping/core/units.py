"""Rates and sizes. Network units are decimal: 1 Mb/s = 1 000 000 bit/s, 1 Mo/s = 1 000 000 byte/s = 8 Mb/s."""

from __future__ import annotations

from datetime import datetime

from ..i18n import tr


def mbps(bytes_per_s: float) -> float:
    """Megabits per second from bytes per second."""
    return bytes_per_s * 8 / 1_000_000


def mo_per_s(bytes_per_s: float) -> float:
    """Megabytes (Mo) per second from bytes per second."""
    return bytes_per_s / 1_000_000


def bytes_from_mb(megabytes: float) -> int:
    return int(megabytes * 1_000_000)


def _num(value: float, digits: int) -> str:
    return f"{value:.{digits}f}".replace(".", ",")


# shortcut: one process-wide display preference (the "primary unit" setting, set by the Bridge), not a parameter threaded
# through every screen; the unit is only ever a display choice. Upgrade if two windows ever need different units.
_primary = "mbps"  # mbps | mo_s


def set_rate_unit(unit: str) -> None:
    global _primary
    _primary = unit if unit in ("mbps", "mo_s") else "mbps"


def format_bits_s(bytes_per_s: float | None) -> str:
    """Adaptive bit rate: ``842 kb/s``, ``94,2 Mb/s``, ``1,20 Gb/s``. ``—`` when unknown."""
    if bytes_per_s is None:
        return "—"
    bits = bytes_per_s * 8
    if bits >= 1e9:
        return f"{_num(bits / 1e9, 2)} Gb/s"
    if bits >= 1e6:
        return f"{_num(bits / 1e6, 1 if bits < 1e8 else 0)} Mb/s"
    return f"{_num(bits / 1e3, 0)} kb/s"


def format_mo_s(bytes_per_s: float | None) -> str:
    """Adaptive byte rate: ``850 Ko/s``, ``1,25 Mo/s``, ``12,34 Mo/s``, ``125,0 Mo/s``. ``—`` when unknown."""
    if bytes_per_s is None:
        return "—"
    if bytes_per_s >= 1e6:
        mega = bytes_per_s / 1e6
        return f"{_num(mega, 2 if mega < 100 else 1)} {tr('Mo/s')}"
    return f"{_num(bytes_per_s / 1e3, 0)} {tr('Ko/s')}"


def format_rate(bytes_per_s: float | None, unit: str | None = None) -> str:
    """A rate in the primary unit (the setting, or ``unit``: ``mbps`` | ``mo_s``)."""
    return format_mo_s(bytes_per_s) if (unit or _primary) == "mo_s" else format_bits_s(bytes_per_s)


def format_rate_other(bytes_per_s: float | None, unit: str | None = None) -> str:
    """The same rate in the other unit: the legend under the primary one."""
    return format_bits_s(bytes_per_s) if (unit or _primary) == "mo_s" else format_mo_s(bytes_per_s)


def format_rate_both(bytes_per_s: float | None, unit: str | None = None) -> str:
    """``94,2 Mb/s (11,8 Mo/s)``, or ``11,8 Mo/s (94,2 Mb/s)`` when the primary unit is Mo/s."""
    if bytes_per_s is None:
        return "—"
    return f"{format_rate(bytes_per_s, unit)} ({format_rate_other(bytes_per_s, unit)})"


def format_bytes(count: float | None) -> str:
    """``12,4 Mo``, ``1,50 Go`` (decimal, French unit names)."""
    if count is None:
        return "—"
    if count >= 1e9:
        return f"{_num(count / 1e9, 2)} {tr('Go')}"
    if count >= 1e6:
        return f"{_num(count / 1e6, 1)} {tr('Mo')}"
    if count >= 1e3:
        return f"{_num(count / 1e3, 0)} {tr('Ko')}"
    return f"{int(count)} {tr('o')}"


def format_ms(value: float | None, digits: int = 0) -> str:
    return "—" if value is None else f"{_num(value, digits)} ms"


def format_pct(value: float | None, digits: int = 1) -> str:
    return "—" if value is None else f"{_num(value, digits)} %"


def format_duration(seconds: float | None) -> str:
    """``42 s``, ``3 min 05 s``, ``2 h 07 min``."""
    if seconds is None:
        return "—"
    total = int(round(seconds))
    if total < 60:
        return f"{total} s"
    if total < 3600:
        return f"{total // 60} min {total % 60:02d} s"
    return f"{total // 3600} h {total % 3600 // 60:02d} min"


def format_datetime(ts: float | None) -> str:
    return "—" if ts is None else datetime.fromtimestamp(ts).strftime("%d/%m/%Y %H:%M:%S")
