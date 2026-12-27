"""The machine's total network use over any period, from Windows' own data-usage counters (the ones behind
Settings > Network > Data usage): what every network joined received and sent, summed.

Checked on 2026-12-27: no administrator rights, the counter moves about every minute (a 3-minute download of 44.3 MB on the
adapter showed as 44.4 MB), history of at least 60 days, and it goes on counting while SardiPing is closed or the computer
sleeps or restarts. ``ConnectionProfile.GetLocalUsage(start, end)`` is the accurate call: the hour and day buckets of
``GetNetworkUsageAsync`` came out about a third short over the same minutes, so they are not used.

Virtual adapters (VPN tunnels such as Tailscale, IANA types 53 and 131) are left out: Windows gives them the very same
bytes as the adapter that carries them, which would count everything twice. Local-network traffic is part of the total, as
in Windows' own page. Read through Windows PowerShell like ``appusage``, never on the UI thread. Nothing is stored.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass

from .appusage import UsageUnavailable, _rows, run_powershell

# One reading is ~0.2 s per (network, period) and Windows remembers a profile per network ever joined (46 here): the first
# call finds the networks that carried data over a month, the next ones read only those and the ones connected right now.
# The call also counts the profiles: a new count means a network was joined since, and the search is made again.
_SCRIPT = r"""
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$ErrorActionPreference = 'Stop'
try {
  $null = [Windows.Networking.Connectivity.NetworkInformation, Windows.Networking.Connectivity, ContentType = WindowsRuntime]
  # Windows PowerShell 5.1 hands a JSON array over as one object, whatever its length: the double loop flattens either way
  $only = $null
  if ($env:SARDIPING_PROFILES) { $only = @(); foreach ($a in ($env:SARDIPING_PROFILES | ConvertFrom-Json)) { foreach ($b in $a) { $only += $b } } }
  $ranges = @(); foreach ($a in ($env:SARDIPING_RANGES | ConvertFrom-Json)) { foreach ($b in $a) { $ranges += $b } }
  $profiles = @([Windows.Networking.Connectivity.NetworkInformation]::GetConnectionProfiles())
  $rows = @([pscustomobject]@{ profile = ''; i = -1; down = [long]$profiles.Count; up = 0 })
  foreach ($profile in $profiles) {
    $adapter = $profile.NetworkAdapter
    if ($null -ne $adapter -and @(24, 53, 131) -contains [int]$adapter.IanaInterfaceType) { continue }
    if ($null -ne $only -and $only -notcontains $profile.ProfileName -and [string]$profile.GetNetworkConnectivityLevel() -eq 'None') { continue }
    for ($i = 0; $i -lt $ranges.Count; $i++) {
      $from = [DateTimeOffset]::FromUnixTimeSeconds([long]$ranges[$i].a)
      $to = [DateTimeOffset]::FromUnixTimeSeconds([long]$ranges[$i].b)
      $usage = $profile.GetLocalUsage($from, $to)
      $rows += [pscustomobject]@{ profile = [string]$profile.ProfileName; i = $i; down = [long]$usage.BytesReceived; up = [long]$usage.BytesSent }
    }
  }
  ConvertTo-Json -InputObject $rows -Compress
} catch { [Console]::Error.WriteLine($_.Exception.Message); exit 1 }
"""
_MONTH_S = 30 * 24 * 3600
_RESCAN_S = 24 * 3600
_SIGNIFICANT = 1_000_000  # bytes over a month below which a network is left out
_networks: tuple[float, int, list[str]] | None = None  # (when, profile count, networks that carried data over a month)


@dataclass(frozen=True)
class Volume:
    down: int = 0
    up: int = 0

    @property
    def total(self) -> int:
        return self.down + self.up


def _read(ranges: list[tuple[float, float]], profiles: list[str] | None) -> list[dict]:
    spans = [{"a": int(a), "b": int(max(a, b))} for a, b in ranges]
    environment = {
        "SARDIPING_RANGES": json.dumps(spans),
        "SARDIPING_PROFILES": "" if profiles is None else json.dumps(profiles),
    }
    return _rows(run_powershell(_SCRIPT, environment, timeout=120))


def _count(rows: list[dict]) -> int:
    return next((int(r.get("down", 0)) for r in rows if r.get("i") == -1), 0)


def sum_ranges(rows: list[dict], count: int) -> list[Volume]:
    """The rows (one per network and period) summed by period."""
    down, up = [0] * count, [0] * count
    for row in rows:
        i = int(row.get("i", -1))
        if 0 <= i < count:
            down[i] += max(0, int(row.get("down", 0)))
            up[i] += max(0, int(row.get("up", 0)))
    return [Volume(d, u) for d, u in zip(down, up, strict=True)]


def _scan() -> tuple[float, int, list[str]]:
    """Find the networks that carried data over the last month (about 8 s with 46 remembered networks)."""
    global _networks
    now = time.time()
    rows = _read([(now - _MONTH_S, now)], None)
    per_network: dict[str, int] = {}
    for row in rows:
        if row.get("i") == 0:
            name = str(row.get("profile", ""))
            per_network[name] = (
                per_network.get(name, 0) + max(0, int(row.get("down", 0))) + max(0, int(row.get("up", 0)))
            )
    found = sorted(name for name, total in per_network.items() if total >= _SIGNIFICANT)
    _networks = (time.monotonic(), _count(rows), found)
    return _networks


def volumes(ranges: list[tuple[float, float]]) -> list[Volume]:
    """Bytes received and sent over each ``(start, end)`` period (epoch seconds). Raises ``UsageUnavailable``."""
    if not ranges:
        return []
    known = _networks if _networks is not None and time.monotonic() - _networks[0] <= _RESCAN_S else _scan()
    rows = _read(ranges, known[2])
    if _count(rows) != known[1]:  # a network was joined since the search: look again, it may have carried data
        rows = _read(ranges, _scan()[2])
    return sum_ranges(rows, len(ranges))


__all__ = ["UsageUnavailable", "Volume", "sum_ranges", "volumes"]
