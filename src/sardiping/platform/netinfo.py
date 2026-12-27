"""Adapters, byte counters, default gateway and Wi-Fi signal (psutil, IP Helper API and ``netsh``). No admin rights."""

from __future__ import annotations

import ctypes
import ipaddress
import re
import socket
import subprocess  # nosec B404  (only netsh, with a fixed argument list)
import sys
from ctypes import wintypes
from pathlib import Path

import psutil

from ..models.records import Adapter, Gateway

VIRTUAL_HINTS = ("vethernet", "vmware", "virtualbox", "hyper-v", "loopback", "bluetooth", "tailscale", "wireguard",
                 "tap-", "tun", "vpn", "zerotier", "docker", "wsl", "vmnet", "npcap")  # fmt: skip
WIFI_HINTS = ("wi-fi", "wifi", "wlan", "wireless", "sans fil")
_ERROR_INSUFFICIENT_BUFFER = 122
_CREATE_NO_WINDOW = 0x08000000
_PERCENT = re.compile(r":\s*(\d{1,3})\s*%")


class _ForwardRow(ctypes.Structure):
    _fields_ = [("dest", wintypes.DWORD), ("mask", wintypes.DWORD), ("policy", wintypes.DWORD),
                ("next_hop", wintypes.DWORD), ("if_index", wintypes.DWORD), ("type", wintypes.DWORD),
                ("proto", wintypes.DWORD), ("age", wintypes.DWORD), ("next_hop_as", wintypes.DWORD),
                ("metric1", wintypes.DWORD), ("metric2", wintypes.DWORD), ("metric3", wintypes.DWORD),
                ("metric4", wintypes.DWORD), ("metric5", wintypes.DWORD)]  # fmt: skip


def default_route_gateway() -> str | None:
    """Next hop of the 0.0.0.0/0 route with the lowest metric (``GetIpForwardTable``), None when there is none."""
    if sys.platform != "win32":
        return None
    api = ctypes.WinDLL("iphlpapi")
    size = wintypes.ULONG(0)
    if api.GetIpForwardTable(None, ctypes.byref(size), False) != _ERROR_INSUFFICIENT_BUFFER:
        return None
    buffer = ctypes.create_string_buffer(size.value)
    if api.GetIpForwardTable(buffer, ctypes.byref(size), False) != 0:
        return None
    count = wintypes.DWORD.from_buffer(buffer).value
    rows = (_ForwardRow * count).from_buffer(buffer, ctypes.sizeof(wintypes.DWORD))
    best = min(
        (r for r in rows if r.dest == 0 and r.mask == 0 and r.next_hop != 0), key=lambda r: r.metric1, default=None
    )
    return None if best is None else socket.inet_ntoa(best.next_hop.to_bytes(4, "little"))


def adapter_for(gateway: str, adapters: list[Adapter]) -> str | None:
    """The adapter whose IPv4 subnet contains the gateway."""
    target = ipaddress.ip_address(gateway)
    for adapter in adapters:
        for address, mask in adapter.ipv4:
            try:
                if target in ipaddress.ip_network(f"{address}/{mask}", strict=False):
                    return adapter.name
            except ValueError:
                continue
    return None


def parse_wifi_signal(output: str) -> int | None:
    """The signal percentage in the output of ``netsh wlan show interfaces``, whatever the display language is."""
    values = [int(m.group(1)) for m in _PERCENT.finditer(output) if int(m.group(1)) <= 100]
    return values[0] if values else None


class PsutilNetInfo:
    def adapters(self) -> list[Adapter]:
        stats, addresses = psutil.net_if_stats(), psutil.net_if_addrs()
        out: list[Adapter] = []
        for name, st in stats.items():
            lower = name.lower()
            ipv4 = tuple(
                (a.address, a.netmask or "255.255.255.255")
                for a in addresses.get(name, [])
                if a.family == socket.AF_INET
            )
            out.append(
                Adapter(
                    name=name,
                    up=bool(st.isup),
                    speed_mbps=int(st.speed or 0),
                    mtu=int(st.mtu or 0),
                    ipv4=ipv4,
                    is_loopback="loopback" in lower or any(a.startswith("127.") for a, _ in ipv4),
                    is_virtual=any(h in lower for h in VIRTUAL_HINTS),
                    is_wifi=any(h in lower for h in WIFI_HINTS),
                )
            )
        return out

    def counters(self) -> dict[str, tuple[int, int]]:
        return {name: (c.bytes_recv, c.bytes_sent) for name, c in psutil.net_io_counters(pernic=True).items()}

    def default_gateway(self) -> Gateway | None:
        address = default_route_gateway()
        return None if address is None else Gateway(address, adapter_for(address, self.adapters()))

    def wifi_signal(self) -> int | None:
        if sys.platform != "win32":
            return None
        netsh = Path(r"C:\Windows\System32\netsh.exe")
        try:
            done = subprocess.run(  # nosec B603  (fixed executable, fixed arguments, no shell)
                [str(netsh), "wlan", "show", "interfaces"],
                capture_output=True,
                timeout=4,
                creationflags=_CREATE_NO_WINDOW,
            )
        except (OSError, subprocess.SubprocessError):
            return None
        return parse_wifi_signal(done.stdout.decode("mbcs", "replace")) if done.returncode == 0 else None
