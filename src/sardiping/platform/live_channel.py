"""The live network view: a helper started with administrator rights counts bytes per process and reports them here.

The application listens on a local socket that only this Windows account can open (random name per start). The helper
is the same program started with ``--live-helper NAME`` through the Windows consent prompt (``ShellExecute`` ``runas``):
it connects, then sends one JSON line a second: ``{"span": seconds, "rows": [[pid, name, down, up], ...]}`` (bytes in that
span), or ``{"error": "denied" | "failed"}``. It reads nothing from the application, so a message from the socket can never
make it do anything, and it leaves by itself when the socket closes. Nothing is stored; elevation is asked each time and
never at startup.
"""

from __future__ import annotations

import ctypes
import json
import logging
import re
import secrets
import subprocess  # nosec B404  (list2cmdline only: nothing is run here)
import sys
import time
from pathlib import Path
from typing import Any

import psutil
from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from .nettrace import KernelNetworkTrace, TraceUnavailable

log = logging.getLogger(__name__)
_NAME = re.compile(r"^sardiping-live-[0-9a-f]{16}$")
MAX_LINE = 1_000_000  # bytes; a second of traffic is a few kilobytes
MAX_ROWS = 2000
CONNECT_TIMEOUT_MS = 120_000  # the user may take a while to answer the consent prompt


def new_name() -> str:
    return "sardiping-live-" + secrets.token_hex(8)


def helper_command(name: str) -> tuple[str, str]:
    """``(executable, parameters)`` that start the helper: the packaged program, or pythonw -m sardiping from sources."""
    if getattr(sys, "frozen", False):
        return sys.executable, subprocess.list2cmdline(["--live-helper", name])
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    interpreter = pythonw if pythonw.exists() else Path(sys.executable)
    return str(interpreter), subprocess.list2cmdline(["-m", "sardiping", "--live-helper", name])


def start_elevated(name: str) -> bool:
    """Ask Windows to start the helper as administrator. ``False`` when the user refuses or nothing can be started."""
    if sys.platform != "win32":
        return False
    executable, parameters = helper_command(name)
    shell_execute = ctypes.windll.shell32.ShellExecuteW
    shell_execute.restype = ctypes.c_void_p
    # This call returns only once the user has answered the consent prompt, so it never runs on the interface thread (a
    # window whose thread stays silent for five seconds is whitened by Windows as "not responding"); the shell wants COM
    # on whatever thread calls it.
    ole32 = ctypes.windll.ole32
    com = ole32.CoInitializeEx(None, 0x6) in (0, 1)  # apartment threaded, no DDE; S_OK or S_FALSE (already initialised)
    try:
        return int(shell_execute(None, "runas", executable, parameters, None, 0) or 0) > 32  # SW_HIDE; > 32: started
    finally:
        if com:
            ole32.CoUninitialize()


# --- application side ---------------------------------------------------------------------------------------------------
class LiveServer(QObject):
    """Listens for the helper; ``sample(span, rows)`` carries ``[(name, down, up)]`` summed by program, in bytes."""

    connected = Signal()
    sample = Signal(float, list)
    failed = Signal(str)  # "denied", "failed", "timeout" or "closed"

    def __init__(self, name: str | None = None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.name = name or new_name()
        self.is_connected = False
        self._socket: QLocalSocket | None = None
        self._buffer = bytearray()
        self._server = QLocalServer(self)
        self._server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        QLocalServer.removeServer(self.name)
        self.listening = self._server.listen(self.name)
        self._server.newConnection.connect(self._accept)
        self._timeout = QTimer(self)
        self._timeout.setSingleShot(True)
        self._timeout.timeout.connect(lambda: self._fail("timeout"))

    def wait(self, timeout_ms: int = CONNECT_TIMEOUT_MS) -> None:
        self._timeout.start(timeout_ms)

    def _accept(self) -> None:
        while (socket := self._server.nextPendingConnection()) is not None:
            if self._socket is not None:
                socket.abort()  # one helper at a time
                continue
            self._socket = socket
            socket.readyRead.connect(self._read)
            socket.disconnected.connect(lambda: self._fail("closed"))

    def _read(self) -> None:
        if self._socket is None:
            return
        self._buffer += bytes(self._socket.readAll().data())
        if len(self._buffer) > MAX_LINE * 2:
            self._fail("failed")
            return
        while (end := self._buffer.find(b"\n")) >= 0:
            line, self._buffer = bytes(self._buffer[:end]), self._buffer[end + 1 :]
            self._message(line)

    def _message(self, line: bytes) -> None:
        try:
            message = json.loads(line.decode("utf-8"))
        except ValueError:
            return
        if not isinstance(message, dict):
            return
        if message.get("error"):
            self._fail("denied" if message["error"] == "denied" else "failed")
        elif message.get("hello"):
            self._timeout.stop()
            self.is_connected = True
            self.connected.emit()
        elif "rows" in message:
            span, rows = parse_sample(message)
            if span > 0:
                self.sample.emit(span, rows)

    def _fail(self, reason: str) -> None:
        was_connected = self.is_connected
        self.stop()
        if reason != "closed" or was_connected:
            self.failed.emit(reason)

    def stop(self) -> None:
        """Close the socket: the helper notices within a second and leaves."""
        self._timeout.stop()
        self.is_connected = False
        socket, self._socket = self._socket, None
        if socket is not None:
            socket.disconnected.disconnect()
            socket.abort()
        self._server.close()


def parse_sample(message: dict[str, Any]) -> tuple[float, list[tuple[str, int, int]]]:
    """``(span, [(name, down, up)])`` summed by program name; malformed rows are skipped."""
    try:
        span = float(message.get("span", 0))
    except (TypeError, ValueError):
        return 0.0, []
    found: dict[str, list[int]] = {}
    shown: dict[str, str] = {}
    for item in list(message.get("rows", []))[:MAX_ROWS]:
        try:
            _pid, name, down, up = item
            name, down, up = str(name)[:260], max(0, int(down)), max(0, int(up))
        except (TypeError, ValueError):
            continue
        total = found.setdefault(name.lower(), [0, 0])
        shown.setdefault(name.lower(), name)
        total[0] += down
        total[1] += up
    return min(span, 60.0), [(shown[key], down, up) for key, (down, up) in found.items()]


# --- helper side ----------------------------------------------------------------------------------------------------------
def _process_name(pid: int, cache: dict[int, str]) -> str:
    if pid not in cache:
        try:
            cache[pid] = psutil.Process(pid).name()
        except psutil.Error:
            cache[pid] = f"PID {pid}"
        if len(cache) > 4096:
            cache.clear()
    return cache[pid]


def run_helper(name: str, interval_s: float = 1.0) -> int:
    """The elevated side: count bytes per process and send them until the application closes the socket."""
    if not _NAME.match(name):
        return 2
    socket = QLocalSocket()
    socket.connectToServer(name)
    if not socket.waitForConnected(5000):
        return 3

    def send(message: dict[str, Any]) -> bool:
        socket.write(json.dumps(message, ensure_ascii=False).encode("utf-8") + b"\n")
        socket.flush()
        socket.waitForBytesWritten(2000)  # False when the write already completed, so the state decides
        return socket.state() == QLocalSocket.LocalSocketState.ConnectedState

    trace = KernelNetworkTrace()
    try:
        trace.start()
    except TraceUnavailable as error:
        send({"error": "denied" if error.denied else "failed", "detail": str(error)})
        return 1
    names: dict[int, str] = {}
    code = 0
    try:
        send({"hello": 1})
        last = time.monotonic()
        while True:
            time.sleep(interval_s)
            now = time.monotonic()
            rows = [[pid, _process_name(pid, names), down, up] for pid, (down, up) in trace.take().items()]
            if not send({"span": now - last, "rows": rows}):
                break  # the application closed the socket
            last = now
            if not trace.running:
                send({"error": "failed", "detail": "The trace stopped."})
                code = 1
                break
    finally:
        trace.stop()
        socket.abort()
    return code
