"""The local channel between ReefKit Tools and the running SardiPing: one JSON line in, one JSON line out.

The server lives in the application (it handles each request on the Qt thread that owns the service, so there is
never a second engine and no locking). The client is what ``SardiPing.exe --api`` uses. Only the Windows account that
runs SardiPing can connect.
"""

from __future__ import annotations

import contextlib
import json
import logging
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from .single_instance import instance_name

log = logging.getLogger(__name__)
MAX_MESSAGE = 2_000_000  # bytes; a request is a few hundred, never a payload
IDLE_MS = 15_000  # a client that stays silent this long is dropped


class ChannelError(Exception):
    """The application did not answer (or answered something unreadable)."""


def api_name(data_dir: Path) -> str:
    """Per data directory, like the instance name: an isolated profile never reaches the real one."""
    return instance_name(data_dir) + ".api"


Answer = dict[str, Any]
Handler = Callable[[Answer], Answer | Callable[[], Answer]]  # a slow request gets back the function that answers it


class ApiServer(QObject):
    answered = Signal(object, object)  # socket, answer: a slow request is done (computed on another thread)

    def __init__(self, name: str, handler: Handler, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._handler = handler
        self._buffers: dict[QLocalSocket, bytearray] = {}
        self._waiting: set[QLocalSocket] = set()  # asked, answer on its way: not idle, not to be dropped
        self.answered.connect(self._reply_later)
        self._server = QLocalServer(self)
        self._server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        QLocalServer.removeServer(name)  # a stale socket from a crashed run
        self.listening = self._server.listen(name)
        self._server.newConnection.connect(self._accept)

    def _accept(self) -> None:
        while (socket := self._server.nextPendingConnection()) is not None:
            self._buffers[socket] = bytearray()
            socket.readyRead.connect(lambda s=socket: self._read(s))
            socket.disconnected.connect(lambda s=socket: self._drop(s))
            QTimer.singleShot(IDLE_MS, lambda s=socket: self._expire(s))

    def _drop(self, socket: QLocalSocket) -> None:
        self._buffers.pop(socket, None)
        self._waiting.discard(socket)
        socket.deleteLater()

    def _expire(self, socket: QLocalSocket) -> None:
        if socket in self._buffers:
            socket.abort()

    def _read(self, socket: QLocalSocket) -> None:
        buffer = self._buffers.get(socket)
        if buffer is None:
            return
        buffer += bytes(socket.readAll().data())
        if len(buffer) > MAX_MESSAGE:
            self._reply(socket, {"ok": False, "error": {"code": "too_large", "message": "Request too large."}})
        elif b"\n" in buffer:
            self._buffers[socket] = bytearray()  # one request per connection
            answer = self._answer(bytes(buffer))
            if callable(answer):
                del self._buffers[socket]
                self._waiting.add(socket)
                threading.Thread(target=self._work, args=(socket, answer), name="sardiping-api", daemon=True).start()
            else:
                self._reply(socket, answer)

    def _work(self, socket: QLocalSocket, work: Callable[[], Answer]) -> None:
        try:
            answer = work()
        except Exception:  # noqa: BLE001 - the last net, as in _answer
            log.exception("The assistant channel handler failed")
            answer = {"ok": False, "error": {"code": "internal", "message": "Unexpected error; see sardiping.log."}}
        with contextlib.suppress(RuntimeError):  # the server may be gone by now
            self.answered.emit(socket, answer)

    def _reply_later(self, socket: QLocalSocket, answer: Answer) -> None:
        if socket in self._waiting:  # not when the client gave up and the socket was dropped meanwhile
            self._waiting.discard(socket)
            self._reply(socket, answer)

    def _answer(self, raw: bytes) -> Answer | Callable[[], Answer]:
        try:
            message = json.loads(raw.decode("utf-8"))
            if not isinstance(message, dict):
                raise ValueError("object expected")
        except ValueError:
            return {"ok": False, "error": {"code": "invalid_input", "message": "Unreadable request."}}
        try:
            return self._handler(message)
        except Exception:  # noqa: BLE001 - the handler already answers its own errors; this is the last net
            log.exception("The assistant channel handler failed")
            return {"ok": False, "error": {"code": "internal", "message": "Unexpected error; see sardiping.log."}}

    def _reply(self, socket: QLocalSocket, answer: Answer) -> None:
        socket.write(json.dumps(answer, ensure_ascii=False).encode("utf-8") + b"\n")
        socket.flush()
        socket.disconnectFromServer()


def call(name: str, message: dict[str, Any], timeout_s: float = 30.0) -> dict[str, Any] | None:
    """Send one request to the running application. ``None`` when nobody listens; ``ChannelError`` on no answer."""
    socket = QLocalSocket()
    socket.connectToServer(name)
    if not socket.waitForConnected(1500):
        return None
    deadline = time.monotonic() + timeout_s
    socket.write(json.dumps(message, ensure_ascii=False).encode("utf-8") + b"\n")
    socket.waitForBytesWritten(5000)  # like the instance channel: a failed write shows as a closed socket below
    received = bytearray()
    while True:
        received += bytes(socket.readAll().data())  # what arrived while the request was written counts too
        if b"\n" in received or socket.state() == QLocalSocket.LocalSocketState.UnconnectedState:
            break
        left = deadline - time.monotonic()
        if left <= 0:
            raise ChannelError(f"No answer within {timeout_s:g} s.")
        if len(received) > MAX_MESSAGE * 10:
            raise ChannelError("The answer is too large.")
        socket.waitForReadyRead(int(left * 1000))
    socket.disconnectFromServer()
    try:
        answer = json.loads(bytes(received).decode("utf-8"))
    except ValueError as exc:
        raise ChannelError("Unreadable answer.") from exc
    if not isinstance(answer, dict):
        raise ChannelError("Unreadable answer.")
    return answer
