"""Restart a network adapter (Diagnostic page, « Redémarrer » modules), through Windows PowerShell and the Windows consent prompt.

Listing the adapters needs no right. Acting on them does: the application starts one elevated PowerShell for the whole
repair (``Start-Process -Verb RunAs``), so Windows asks the user each time and nothing is stored. Restarting an adapter that
is disabled turns it on; the repair then waits until an adapter is back up. The adapter names are text typed in Windows:
they are quoted for PowerShell and sent encoded, never pasted into a command line. Not offered to the assistants (the
local API has no operation for it): cutting the connection is the user's decision.
"""

from __future__ import annotations

import base64
import json
import re
import threading
from dataclasses import dataclass

from .appusage import UsageUnavailable, run_powershell

SCOPES = (
    "wired",
    "wifi",
    "all",
)  # what a « Redémarrer » module restarts: the wired cards, the Wi-Fi cards, every physical card
WAIT_S = 30  # how long the repair waits for the adapters to come back up
LIMIT_S = 120  # how long the elevated script may run once the user accepted (restarts and the wait above)
_QUOTES = re.compile("(['\u2018\u2019\u201a\u201b])")  # PowerShell reads these four as a single quote
_LIST = (
    "[Console]::OutputEncoding = [Text.Encoding]::UTF8; "
    "ConvertTo-Json -Compress -InputObject @(Get-NetAdapter | Where-Object Status -ne 'Not Present' | "
    "Select-Object Name, Status, PhysicalMediaType, HardwareInterface)"
)
_REPAIR = (  # exit codes: 0 the cards that were up are up again, 2 nothing could be restarted, 3 restarted but not back up
    "$names = @(@NAMES@); $done = @(); $must = @(); "
    "foreach ($n in $names) { try { $a = [WildcardPattern]::Escape($n); "
    "$was = (Get-NetAdapter -Name $a -ErrorAction Stop).Status; "
    "if ($was -eq 'Disabled') { Enable-NetAdapter -Name $a -Confirm:$false -ErrorAction Stop } "
    "else { Restart-NetAdapter -Name $a -Confirm:$false -ErrorAction Stop }; "
    "$done += $a; if ($was -eq 'Up') { $must += $a } } catch { } } "
    "if ($done.Count -eq 0) { exit 2 } "
    # every card that was up must be up again; when none was (disabled, unplugged), one card up is enough
    "$need = if ($must.Count -gt 0) { $must } else { $done }; "
    "$end = (Get-Date).AddSeconds(@WAIT@); "
    "do { $up = @(Get-NetAdapter -Name $need -ErrorAction SilentlyContinue | Where-Object Status -eq 'Up').Count; "
    "if ($(if ($must.Count -gt 0) { $up -ge $need.Count } else { $up -gt 0 })) { exit 0 }; "
    "Start-Sleep -Seconds 1 } while ((Get-Date) -lt $end); exit 3"
)
_ELEVATED = (  # the result goes to the output, not to the exit code, which ``run_powershell`` turns into an error
    "$exe = Join-Path $env:SystemRoot 'System32\\WindowsPowerShell\\v1.0\\powershell.exe'; "
    # without -Wait: Start-Process returns once the user has answered the prompt, and the wait below has its own limit
    "try { $p = Start-Process $exe -Verb RunAs -PassThru -WindowStyle Hidden "
    "-ArgumentList '-NoProfile','-NonInteractive','-EncodedCommand',$env:SARDIPING_ENCODED } catch { 'denied'; exit } "
    "if (-not $p.WaitForExit(@LIMIT@)) { 'timeout' } "
    "elseif ($p.ExitCode -eq 0) { 'ok' } elseif ($p.ExitCode -eq 3) { 'down' } else { 'failed' }"
)
_BUSY = threading.Lock()  # one repair at a time, whichever window asked: two would cut the connection twice


@dataclass(frozen=True)
class NetAdapter:
    name: str
    status: str  # Windows' own word: Up | Disconnected | Disabled | ...
    media: str = ""  # 802.3 (Ethernet) | Native 802.11 (Wi-Fi) | BlueTooth | Unspecified (tunnels) ...
    hardware: bool = False  # a real card, not a tunnel or a virtual switch


def parse_adapters(text: str) -> list[NetAdapter]:
    try:
        rows = json.loads(text.strip() or "[]")
    except ValueError:
        return []
    rows = [rows] if isinstance(rows, dict) else rows
    return [
        NetAdapter(
            str(r["name"]),
            str(r.get("status", "")),
            str(r.get("physicalmediatype", "")),
            bool(r.get("hardwareinterface")),
        )
        for r in map(_lower, rows)
        if r.get("name")
    ]


def _lower(row: object) -> dict:
    return {str(k).lower(): v for k, v in row.items()} if isinstance(row, dict) else {}


def list_adapters() -> list[NetAdapter]:
    """Every adapter Windows knows, the disabled ones too; empty when PowerShell does not answer."""
    try:
        return parse_adapters(run_powershell(_LIST, {}, timeout=30))
    except UsageUnavailable:
        return []


def targets(scope: str, found: list[NetAdapter]) -> list[str]:
    """The names of the real cards a « Redémarrer » module restarts (a disabled one is turned on, so it is included)."""
    cards = [a for a in found if a.hardware]
    if scope == "wired":
        cards = [a for a in cards if a.media == "802.3"]
    elif scope == "wifi":
        cards = [a for a in cards if "802.11" in a.media]
    return [a.name for a in cards]


def control(names: list[str]) -> str:
    """Restart these adapters (turning on a disabled one), then wait for the ones that were up to be up again.
    ``"ok"``; ``"down"`` (restarted, but not back up after ``WAIT_S`` s: cable, Wi-Fi); ``"denied"`` (the consent prompt
    was refused); ``"timeout"`` (no answer in time: the elevated script may still be running); ``"busy"`` (another
    repair is running); ``"failed"``."""
    if not names or len(names) > 16 or any(not n or len(n) > 256 or any(ord(c) < 32 for c in n) for n in names):
        raise ValueError("no adapter, or an invalid adapter name")
    if not _BUSY.acquire(blocking=False):
        return "busy"
    try:
        quoted = ",".join("'" + _QUOTES.sub(r"\1\1", n) + "'" for n in names)
        command = _REPAIR.replace("@NAMES@", quoted).replace("@WAIT@", str(WAIT_S))
        encoded = base64.b64encode(command.encode("utf-16-le")).decode()
        elevated = _ELEVATED.replace("@LIMIT@", str(LIMIT_S * 1000))
        try:
            answer = run_powershell(
                elevated, {"SARDIPING_ENCODED": encoded}, timeout=300
            ).strip()  # the prompt waits for the user
        except UsageUnavailable:
            return "failed"
    finally:
        _BUSY.release()
    return answer if answer in ("ok", "down", "denied", "timeout") else "failed"


def repair(scope: str) -> str:
    """Restart the cards of ``scope`` (see ``SCOPES``): ``control``'s answers, or ``"none"`` when there is no such card."""
    if scope not in SCOPES:
        raise ValueError("unknown scope")
    names = targets(scope, list_adapters())
    return control(names) if names else "none"
