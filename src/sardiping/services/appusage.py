"""Network use per application, from Windows' own data-usage counters (the ones behind Settings > Data usage).

Live rates (Task Manager's Network column) need an ETW kernel-network session, which Windows reserves to administrators
(checked 2026-12-26: ``logman`` answers "access denied", and ``psutil`` I/O counters do not count socket bytes): they come
from the elevated helper of ``platform/live_channel.py``, never from here. The data-usage database, on the other hand, is readable by any user through
``ConnectionProfile.GetAttributedNetworkUsageAsync`` (0.3 to 0.8 s a call), but Windows flushes it about hourly: it answers
"who used the line today, this week, this month", not "who uses it now". It is read through Windows PowerShell (no
dependency, no administrator rights), never on the UI thread. What runs now is added from the connection table
(``psutil``): how many connections each application holds.

Nothing is stored and nothing leaves the machine.
"""

from __future__ import annotations

import json
import ntpath
import os
import subprocess  # nosec B404  (only Windows PowerShell, with a fixed script)
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import psutil

from ..i18n import tr

_CREATE_NO_WINDOW = 0x08000000
OTHERS = "Système et autres"  # usage Windows does not attribute to an application (empty attribution)
# Windows keeps one connection profile per network ever joined (46 here) and each call costs about 0.4 s whatever it returns:
# ``SARDIPING_PROFILES`` (a JSON list of profile names, in the environment so that no network name is ever pasted into the
# command) limits the reading to the profiles that had usage. ``{minutes}`` is an int.
_SCRIPT = r"""
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$ErrorActionPreference = 'Stop'
try {
  Add-Type -AssemblyName System.Runtime.WindowsRuntime
  $null = [Windows.Networking.Connectivity.NetworkInformation, Windows.Networking.Connectivity, ContentType = WindowsRuntime]
  $null = [Windows.Networking.Connectivity.NetworkUsageStates, Windows.Networking.Connectivity, ContentType = WindowsRuntime]
  $asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
  $list = [System.Collections.Generic.IReadOnlyList[Windows.Networking.Connectivity.AttributedNetworkUsage]]
  $end = [DateTimeOffset]::Now; $start = $end.AddMinutes(-{minutes})
  $only = if ($env:SARDIPING_PROFILES) { @($env:SARDIPING_PROFILES | ConvertFrom-Json) } else { $null }
  $profiles = @([Windows.Networking.Connectivity.NetworkInformation]::GetConnectionProfiles())
  $rows = @([pscustomobject]@{ profile = ''; id = '#count'; down = [long]$profiles.Count; up = 0 })
  foreach ($profile in $profiles) {
    if ($null -ne $only -and $only -notcontains $profile.ProfileName -and [string]$profile.GetNetworkConnectivityLevel() -eq 'None') { continue }
    $call = $profile.GetAttributedNetworkUsageAsync($start, $end, (New-Object Windows.Networking.Connectivity.NetworkUsageStates))
    $task = $asTask.MakeGenericMethod($list).Invoke($null, @($call))
    if (-not $task.Wait(20000)) { throw 'timeout' }
    foreach ($u in $task.Result) { $rows += [pscustomobject]@{ profile = [string]$profile.ProfileName; id = [string]$u.AttributionId; down = [long]$u.BytesReceived; up = [long]$u.BytesSent } }
  }
  ConvertTo-Json -InputObject $rows -Compress
} catch { [Console]::Error.WriteLine($_.Exception.Message); exit 1 }
"""


class UsageUnavailable(Exception):
    """Windows could not give the figures (not Windows, PowerShell missing or restricted, no answer in time)."""


@dataclass
class AppUse:
    name: str  # file name (``chrome.exe``) or package name
    detail: str  # full path or package id, for a tooltip
    down: int = 0
    up: int = 0
    connections: int = 0  # established TCP connections right now

    @property
    def total(self) -> int:
        return self.down + self.up


def label_for(attribution: str) -> tuple[str, str]:
    """``(name, detail)`` of an attribution id: a device path (``\\device\\harddiskvolume3\\...\\chrome.exe``), a package
    family (``OpenAI.Codex_2p2nqsd0c76g0``), or nothing."""
    if not attribution:
        return tr(OTHERS), ""
    if "\\" in attribution:
        return ntpath.basename(attribution) or attribution, attribution
    return attribution.split("_", 1)[0], attribution


def run_powershell(script: str, environment: dict[str, str], timeout: int = 90) -> str:
    """Run a fixed script in Windows PowerShell (never on the UI thread); the inputs go through ``environment``."""
    if sys.platform != "win32":
        raise UsageUnavailable(tr("Disponible seulement sous Windows."))
    exe = (
        Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    )
    try:
        done = subprocess.run(  # nosec B603  (fixed executable and script, no shell, the inputs are in the environment)
            [str(exe), "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True,
            timeout=timeout,
            creationflags=_CREATE_NO_WINDOW,
            env={**os.environ, **environment},
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise UsageUnavailable(tr("Windows PowerShell n'a pas répondu.")) from error
    if done.returncode != 0:
        raise UsageUnavailable(tr("Windows n'a pas fourni les données de consommation sur cette machine."))
    return done.stdout.decode("utf-8", "replace")


def _powershell(minutes: int, profiles: list[str] | None) -> str:
    environment = {"SARDIPING_PROFILES": "" if profiles is None else json.dumps(profiles)}
    return run_powershell(_SCRIPT.replace("{minutes}", str(int(minutes))), environment)  # one int inserted


def _rows(text: str) -> list[dict]:
    try:
        rows = json.loads(text.strip() or "[]")
    except ValueError as error:
        raise UsageUnavailable(tr("Réponse de Windows illisible.")) from error
    return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []


def sum_usage(rows: list[dict]) -> list[AppUse]:
    """Sum the rows by application (one program has several paths, versions and profiles), biggest first."""
    found: dict[str, AppUse] = {}
    for row in rows:
        name, detail = label_for(str(row.get("id", "")))
        use = found.setdefault(name.lower(), AppUse(name, detail))
        use.down += max(0, int(row.get("down", 0)))
        use.up += max(0, int(row.get("up", 0)))
    return sorted(found.values(), key=lambda u: u.total, reverse=True)


def connections_now() -> dict[str, int]:
    """Established TCP connections per application (lower-case file name); empty when the table cannot be read."""
    count: dict[str, int] = {}
    try:
        table = psutil.net_connections(kind="tcp")
    except (psutil.Error, OSError):
        return count
    for connection in table:
        if connection.status != psutil.CONN_ESTABLISHED or not connection.pid:
            continue
        try:
            name = psutil.Process(connection.pid).name().lower()
        except psutil.Error:
            continue
        count[name] = count.get(name, 0) + 1
    return count


def merge(usage: list[AppUse], connections: dict[str, int]) -> list[AppUse]:
    """Add the live connection count to each application; one that is connected but has no usage yet is listed too."""
    by_name = {u.name.lower(): u for u in usage}
    for name, count in connections.items():
        by_name.setdefault(name, AppUse(name, "")).connections = count
    return sorted(by_name.values(), key=lambda u: (u.total, u.connections), reverse=True)


_MONTH = 43200  # minutes
_RESCAN_S = 24 * 3600
_SIGNIFICANT = 1_000_000  # bytes over a month below which a network is left out (45 of 46 here had zero rows)
_COUNT = "#count"  # the script's first row: how many networks Windows remembers (not an application)
_known: tuple[float, int, list[str]] | None = None  # (when, network count, networks that carried data over a month)


def _split(rows: list[dict]) -> tuple[int, list[dict]]:
    """``(network count, the usage rows)``."""
    count = next((int(r.get("down", 0)) for r in rows if r.get("id") == _COUNT), 0)
    return count, [r for r in rows if r.get("id") != _COUNT]


def _scan() -> list[dict]:
    """Find the networks that carried data over the last month (every profile is read); returns that month's rows."""
    global _known
    count, month = _split(_rows(_powershell(_MONTH, None)))
    per_network: dict[str, int] = {}
    for row in month:
        key = str(row.get("profile", ""))
        per_network[key] = per_network.get(key, 0) + max(0, int(row.get("down", 0))) + max(0, int(row.get("up", 0)))
    _known = (time.monotonic(), count, sorted(k for k, total in per_network.items() if total >= _SIGNIFICANT))
    return month


def _known_or_fail() -> tuple[float, int, list[str]]:
    """The result of the last search; ``_scan()`` always sets it, so this only guards against a changed order of calls."""
    if _known is None:
        raise UsageUnavailable(tr("Lecture de Windows incomplète."))
    return _known


def usage(minutes: int) -> list[AppUse]:
    """Usage per application over the last ``minutes`` minutes, biggest first. Raises ``UsageUnavailable``.

    The first call (and a call after a network was joined, or one a day) reads every profile over a month, about 30 s
    with 46 remembered networks; the others read only the networks that carried data and the one connected now (a hotspot
    joined an hour ago), about two seconds."""
    scanned = None
    if _known is None or time.monotonic() - _known[0] > _RESCAN_S:
        scanned = _scan()
    if scanned is not None and minutes == _MONTH:
        return sum_usage(scanned)
    known = _known_or_fail()
    count, rows = _split(_rows(_powershell(minutes, known[2])))
    if count != known[1] and scanned is None:  # a network was joined since the search: it may have carried data
        _scan()
        count, rows = _split(_rows(_powershell(minutes, _known_or_fail()[2])))
    return sum_usage(rows)
