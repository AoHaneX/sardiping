"""Real ICMP echo through the Windows IP Helper API (``IcmpSendEcho``): no raw socket, no administrator rights.

IPv4 only. The round-trip time is measured around the call with ``perf_counter`` (the field of the reply has a 1 ms
resolution, too coarse for a jitter figure). Elsewhere than on Windows every ping answers ``unsupported``.
"""

from __future__ import annotations

import ctypes
import socket
import sys
import time
from ctypes import wintypes

from ..models.records import ProbeResult

IP_SUCCESS = 0
# https://learn.microsoft.com/windows/win32/api/ipexport/ns-ipexport-icmp_echo_reply : IP_STATUS values
IP_REQ_TIMED_OUT = 11010
_UNREACHABLE = {11002, 11003, 11004, 11005, 11006}  # network, host, protocol, port unreachable...
PAYLOAD = b"SardiPing-echo-probe"  # 20 bytes, no personal data


class _OptionInfo(ctypes.Structure):
    _fields_ = [("Ttl", ctypes.c_ubyte), ("Tos", ctypes.c_ubyte), ("Flags", ctypes.c_ubyte),
                ("OptionsSize", ctypes.c_ubyte), ("OptionsData", ctypes.c_void_p)]  # fmt: skip


class _EchoReply(ctypes.Structure):
    _fields_ = [("Address", ctypes.c_uint32), ("Status", ctypes.c_uint32), ("RoundTripTime", ctypes.c_uint32),
                ("DataSize", ctypes.c_ushort), ("Reserved", ctypes.c_ushort), ("Data", ctypes.c_void_p),
                ("Options", _OptionInfo)]  # fmt: skip


class IcmpEcho:
    def __init__(self) -> None:
        self._dll = ctypes.WinDLL("iphlpapi", use_last_error=True) if sys.platform == "win32" else None
        if self._dll is not None:
            self._dll.IcmpCreateFile.restype = wintypes.HANDLE
            self._dll.IcmpCloseHandle.argtypes = [wintypes.HANDLE]
            self._dll.IcmpSendEcho.argtypes = [wintypes.HANDLE, ctypes.c_uint32, ctypes.c_void_p, wintypes.WORD,
                                               ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD]  # fmt: skip
            self._dll.IcmpSendEcho.restype = wintypes.DWORD
        self._addresses: dict[str, str] = {}

    def _ipv4(self, host: str) -> str | None:
        if host not in self._addresses:
            try:
                self._addresses[host] = socket.gethostbyname(host)
            except OSError:
                return None
        return self._addresses[host]

    def ping(self, host: str, timeout_ms: int) -> ProbeResult:
        if self._dll is None:
            return ProbeResult(False, None, "unsupported")
        address = self._ipv4(host)
        if address is None:
            return ProbeResult(False, None, "dns")
        handle = self._dll.IcmpCreateFile()
        if not handle or handle == wintypes.HANDLE(-1).value:
            return ProbeResult(False, None, "unsupported")
        try:
            destination = int.from_bytes(socket.inet_aton(address), "little")  # IPAddr is in network byte order
            reply = ctypes.create_string_buffer(ctypes.sizeof(_EchoReply) + len(PAYLOAD) + 8)
            start = time.perf_counter()
            count = self._dll.IcmpSendEcho(
                handle, destination, PAYLOAD, len(PAYLOAD), None, reply, len(reply), timeout_ms
            )
            elapsed = (time.perf_counter() - start) * 1000.0
            if count == 0:
                code = ctypes.get_last_error()
                return ProbeResult(False, None, "timeout" if code == IP_REQ_TIMED_OUT else "unreachable")
            status = _EchoReply.from_buffer(reply).Status
            if status == IP_SUCCESS:
                return ProbeResult(True, elapsed)
            return ProbeResult(False, None, "unreachable" if status in _UNREACHABLE else "timeout")
        finally:
            self._dll.IcmpCloseHandle(handle)
