"""One graphical instance: a second launch asks the first one to show itself, then exits."""

from __future__ import annotations

import hashlib
from pathlib import Path

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket


def instance_name(data_dir: Path) -> str:
    """Per data directory, so an isolated profile (tests, portable use) never collides with the real one."""
    return "BlueShrimp.SardiPing." + hashlib.sha256(str(data_dir).lower().encode()).hexdigest()[:16]


def send_command(name: str, command: str, timeout_ms: int = 800) -> bool:
    """Send a command to the running instance; False when there is none."""
    socket = QLocalSocket()
    socket.connectToServer(name)
    if not socket.waitForConnected(timeout_ms):
        return False
    socket.write(command.encode("utf-8"))
    socket.waitForBytesWritten(timeout_ms)
    socket.waitForDisconnected(timeout_ms)  # the server hangs up once it has read: leaving earlier loses the command
    return True


class InstanceServer(QObject):
    command = Signal(str)  # "show" | "background" | "compact" | ...

    def __init__(self, name: str) -> None:
        super().__init__()
        self._server = QLocalServer(self)
        self._server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        QLocalServer.removeServer(name)  # a stale socket from a crashed run
        self.listening = self._server.listen(name)
        self._server.newConnection.connect(self._accept)

    def _accept(self) -> None:
        while (socket := self._server.nextPendingConnection()) is not None:
            socket.waitForReadyRead(300)
            self.command.emit(bytes(socket.readAll().data()).decode("utf-8", "replace").strip()[:40])
            socket.disconnectFromServer()
