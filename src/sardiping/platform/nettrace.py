"""Network traffic per process, from the Windows kernel network trace (ETW, provider Microsoft-Windows-Kernel-Network).

This is what Task Manager's Network column reads. Windows reserves it to administrators (checked 2026-12-26: ``logman``
answers "access denied" to a standard token), so it only runs in the helper that the user starts through the Windows
consent prompt (``live_channel.py``). One real-time session, no file, nothing stored: it counts bytes per process id.

ctypes on ``advapi32`` (StartTrace, EnableTraceEx2, OpenTrace, ProcessTrace): no dependency. Loopback traffic is left
out (programs talking to themselves is not the line); local network traffic counts, as in Task Manager.
"""

from __future__ import annotations

import ctypes
import struct
import sys
import threading
import uuid
from collections import defaultdict
from ctypes import POINTER, Structure, byref, c_ubyte, c_uint64, c_ulong, c_ushort, c_void_p, c_wchar, c_wchar_p, sizeof
from typing import Any

SESSION = "SardiPing-Network"
PROVIDER = uuid.UUID("7DD42A49-5329-4832-8DFD-43D979153A88")  # Microsoft-Windows-Kernel-Network
# Event ids of the provider's manifest: data sent / received, TCP then UDP, IPv4 then IPv6. All start with the process id
# and the byte count, then the destination and source addresses (4 or 16 bytes each).
SENT = {10: 4, 26: 16, 42: 4, 58: 16}  # event id -> address size
RECEIVED = {11: 4, 27: 16, 43: 4, 59: 16}

_ERROR_ACCESS_DENIED, _ERROR_ALREADY_EXISTS = 5, 183
_REAL_TIME, _EVENT_RECORD = 0x00000100, 0x10000000  # session mode, process-trace mode
_INVALID_HANDLE = 0xFFFFFFFFFFFFFFFF
_NAME_CHARS = 64


class TraceUnavailable(Exception):
    """The trace could not start. ``denied`` is true when Windows refused for lack of administrator rights."""

    def __init__(self, message: str, denied: bool = False) -> None:
        super().__init__(message)
        self.denied = denied


class _Guid(Structure):
    _fields_ = [("Data1", c_ulong), ("Data2", c_ushort), ("Data3", c_ushort), ("Data4", c_ubyte * 8)]


def _guid(value: uuid.UUID) -> _Guid:
    return _Guid(value.time_low, value.time_mid, value.time_hi_version, (c_ubyte * 8)(*value.bytes[8:]))


class _Properties(Structure):
    """EVENT_TRACE_PROPERTIES followed by room for the session name (``LoggerNameOffset`` points at it)."""

    _fields_ = [
        ("BufferSize_", c_ulong),  # Wnode.BufferSize
        ("ProviderId", c_ulong),
        ("HistoricalContext", c_uint64),
        ("TimeStamp", c_uint64),
        ("Guid", _Guid),
        ("ClientContext", c_ulong),
        ("Flags", c_ulong),
        ("BufferSize", c_ulong),
        ("MinimumBuffers", c_ulong),
        ("MaximumBuffers", c_ulong),
        ("MaximumFileSize", c_ulong),
        ("LogFileMode", c_ulong),
        ("FlushTimer", c_ulong),
        ("EnableFlags", c_ulong),
        ("AgeLimit", c_ulong),
        ("NumberOfBuffers", c_ulong),
        ("FreeBuffers", c_ulong),
        ("EventsLost", c_ulong),
        ("BuffersWritten", c_ulong),
        ("LogBuffersLost", c_ulong),
        ("RealTimeBuffersLost", c_ulong),
        ("LoggerThreadId", c_void_p),
        ("LogFileNameOffset", c_ulong),
        ("LoggerNameOffset", c_ulong),
        ("Name", c_wchar * _NAME_CHARS),
    ]


class _Descriptor(Structure):
    _fields_ = [
        ("Id", c_ushort),
        ("Version", c_ubyte),
        ("Channel", c_ubyte),
        ("Level", c_ubyte),
        ("Opcode", c_ubyte),
        ("Task", c_ushort),
        ("Keyword", c_uint64),
    ]


class _EventHeader(Structure):
    _fields_ = [
        ("Size", c_ushort),
        ("HeaderType", c_ushort),
        ("Flags", c_ushort),
        ("EventProperty", c_ushort),
        ("ThreadId", c_ulong),
        ("ProcessId", c_ulong),
        ("TimeStamp", c_uint64),
        ("ProviderId", _Guid),
        ("EventDescriptor", _Descriptor),
        ("ProcessorTime", c_uint64),
        ("ActivityId", _Guid),
    ]


class _EventRecord(Structure):
    _fields_ = [
        ("EventHeader", _EventHeader),
        ("ProcessorNumber", c_ubyte),
        ("Alignment", c_ubyte),
        ("LoggerId", c_ushort),
        ("ExtendedDataCount", c_ushort),
        ("UserDataLength", c_ushort),
        ("ExtendedData", c_void_p),
        ("UserData", c_void_p),
        ("UserContext", c_void_p),
    ]


_CALLBACK = ctypes.WINFUNCTYPE(None, POINTER(_EventRecord)) if sys.platform == "win32" else None


class _LogFile(Structure):
    """EVENT_TRACE_LOGFILEW; the embedded EVENT_TRACE (88 bytes) and TRACE_LOGFILE_HEADER (280 bytes) are never read."""

    _fields_ = [
        ("LogFileName", c_wchar_p),
        ("LoggerName", c_wchar_p),
        ("CurrentTime", c_uint64),
        ("BuffersRead", c_ulong),
        ("ProcessTraceMode", c_ulong),
        ("CurrentEvent", c_ubyte * 88),
        ("LogfileHeader", c_ubyte * 280),
        ("BufferCallback", c_void_p),
        ("BufferSize", c_ulong),
        ("Filled", c_ulong),
        ("EventsLost", c_ulong),
        ("EventRecordCallback", c_void_p),
        ("IsKernelTrace", c_ulong),
        ("Context", c_void_p),
    ]


def parse_event(event_id: int, data: bytes) -> tuple[int, int, bool] | None:
    """``(process id, bytes, is_download)`` of a data event, ``None`` for another event or loopback traffic."""
    if event_id in SENT:
        download, size = False, SENT[event_id]
    elif event_id in RECEIVED:
        download, size = True, RECEIVED[event_id]
    else:
        return None
    if len(data) < 8 + 2 * size:
        return None
    pid, count = struct.unpack_from("<II", data)
    for start in (8, 8 + size):
        address = data[start : start + size]
        if (size == 4 and address[0] == 127) or (size == 16 and address == b"\0" * 15 + b"\1"):
            return None  # addresses are in network order: 127.x.x.x starts with the byte 127
    return pid, count, download


class KernelNetworkTrace:
    """One real-time session; ``take()`` hands over the bytes counted per process id since the last call."""

    def __init__(self, session: str = SESSION) -> None:
        if sys.platform != "win32":
            raise TraceUnavailable("Disponible seulement sous Windows.")
        self.session = session
        self._advapi = ctypes.WinDLL("advapi32", use_last_error=True)
        self._advapi.OpenTraceW.restype = c_uint64  # a TRACEHANDLE is 64 bits wide
        self._handle = c_uint64(0)
        self._reader = c_uint64(_INVALID_HANDLE)
        self._lock = threading.Lock()
        self._counts: dict[int, list[int]] = defaultdict(lambda: [0, 0])  # pid -> [down, up]
        self._callback = _CALLBACK(self._on_event)  # type: ignore[misc]  # kept alive for as long as the trace runs
        self._thread: threading.Thread | None = None
        self.running = False
        self.unreadable = 0  # events the callback could not read

    def _properties(self) -> _Properties:
        props = _Properties()
        props.BufferSize_ = sizeof(props)
        props.Flags = 0x00020000  # WNODE_FLAG_TRACED_GUID
        props.ClientContext = 1  # time stamps from the performance counter
        props.LogFileMode = _REAL_TIME
        props.BufferSize = 64  # KB
        props.MinimumBuffers = 4
        props.LoggerNameOffset = _Properties.Name.offset
        props.Name = self.session
        return props

    def _stop_session(self) -> None:
        props = self._properties()
        self._advapi.ControlTraceW(c_uint64(0), self.session, byref(props), 1)  # EVENT_TRACE_CONTROL_STOP

    def start(self) -> None:
        """Start the session and the reader thread. Raises ``TraceUnavailable``."""
        for attempt in range(2):
            props = self._properties()
            code = self._advapi.StartTraceW(byref(self._handle), self.session, byref(props))
            if code == _ERROR_ALREADY_EXISTS and attempt == 0:
                self._stop_session()  # a session left by a helper that was killed
                continue
            break
        if code == _ERROR_ACCESS_DENIED:
            raise TraceUnavailable("Accès refusé : il faut les droits administrateur.", denied=True)
        if code:
            raise TraceUnavailable(f"StartTrace: erreur {code}")
        try:
            provider = _guid(PROVIDER)
            code = self._advapi.EnableTraceEx2(
                self._handle, byref(provider), 1, 5, c_uint64(2**64 - 1), c_uint64(0), 0, None
            )
            if code:
                raise TraceUnavailable(f"EnableTraceEx2: erreur {code}", denied=code == _ERROR_ACCESS_DENIED)
            logfile = _LogFile()
            logfile.LoggerName = self.session
            logfile.ProcessTraceMode = _REAL_TIME | _EVENT_RECORD
            logfile.EventRecordCallback = ctypes.cast(self._callback, c_void_p).value
            self._reader = c_uint64(self._advapi.OpenTraceW(byref(logfile)))
            if self._reader.value == _INVALID_HANDLE:
                raise TraceUnavailable(f"OpenTrace: erreur {ctypes.get_last_error()}")
        except TraceUnavailable:
            self._stop_session()
            raise
        self.running = True
        self._thread = threading.Thread(target=self._process, name="sardiping-nettrace", daemon=True)
        self._thread.start()

    def _process(self) -> None:
        self._advapi.ProcessTrace(byref(self._reader), 1, None, None)  # returns when the session is stopped
        self.running = False

    def _on_event(self, record: Any) -> None:
        try:
            event = record.contents
            event_id = event.EventHeader.EventDescriptor.Id
            if event_id in SENT or event_id in RECEIVED:
                parsed = parse_event(event_id, ctypes.string_at(event.UserData, event.UserDataLength))
                if parsed:
                    pid, count, download = parsed
                    with self._lock:
                        self._counts[pid][0 if download else 1] += count
        except Exception:  # noqa: BLE001 - a callback that raises would take the helper down; the event is just not counted
            self.unreadable += 1

    def take(self) -> dict[int, tuple[int, int]]:
        """Bytes counted per process id since the last call, as ``(down, up)``."""
        with self._lock:
            counts, self._counts = self._counts, defaultdict(lambda: [0, 0])
        return {pid: (down, up) for pid, (down, up) in counts.items()}

    def stop(self) -> None:
        self._stop_session()
        if self._reader.value != _INVALID_HANDLE:
            self._advapi.CloseTrace(self._reader)
            self._reader = c_uint64(_INVALID_HANDLE)
        if self._thread is not None:
            self._thread.join(3)
        self.running = False
