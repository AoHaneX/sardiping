"""The live network view: kernel event payloads (real captures), the helper's channel, and its trust boundary."""

from __future__ import annotations

import struct
import time

import pytest
from PySide6.QtNetwork import QLocalSocket
from PySide6.QtWidgets import QApplication

from sardiping.platform.live_channel import LiveServer, parse_sample
from sardiping.platform.nettrace import parse_event


def _address(size: int, *octets: int) -> bytes:
    return bytes(octets).ljust(size, b"\0")


def _payload(pid: int, count: int, dst: bytes, src: bytes) -> bytes:
    return struct.pack("<II", pid, count) + dst + src + b"\0" * 12


def test_kernel_events_become_bytes_per_process_and_loopback_is_left_out():
    # captured on Windows 11: TCP send over IPv4 (pid 0x221c, 54 bytes, to 185.25.182.20 from 192.168.1.219)
    sent = bytes.fromhex("1c22000036000000b919b614c0a801db699d331b3014de003714de000000000000000000")
    assert parse_event(10, sent) == (0x221C, 54, False)
    # captured: TCP receive over IPv6 (pid 0x491c, 42 bytes)
    received = bytes.fromhex(
        "1c4900002a00000026076bc00000000000000000000000102a01cb09a2018bfeb116ae063a909db101bb0f420000000000000000"
    )
    assert parse_event(27, received) == (0x491C, 42, True)
    assert parse_event(42, _payload(7, 100, _address(4, 8, 8, 8, 8), _address(4, 192, 168, 1, 2))) == (7, 100, False)
    assert parse_event(43, _payload(7, 100, _address(4, 127, 0, 0, 1), _address(4, 127, 0, 0, 1))) is None
    assert parse_event(59, _payload(7, 100, b"\0" * 15 + b"\1", b"\0" * 15 + b"\1")) is None  # ::1
    assert parse_event(12, sent) is None and parse_event(10, sent[:10]) is None  # another event, a truncated one


def test_a_sample_sums_programs_by_name_and_skips_what_is_malformed():
    message = {
        "span": 1.0,
        "rows": [[1, "Chrome.exe", 10, 20], [2, "chrome.EXE", 5, 5], ["bad"], [3, "x.exe", "no", 1]],
    }
    assert parse_sample(message) == (1.0, [("Chrome.exe", 15, 25)])
    assert parse_sample({"span": "never", "rows": []}) == (0.0, [])
    assert parse_sample({"span": 9999, "rows": []})[0] == 60.0  # a helper cannot make the page average over hours


@pytest.fixture
def pump():
    app = QApplication.instance() or QApplication([])  # not a bare QCoreApplication: the UI tests share the instance

    def run(until, timeout: float = 5.0) -> bool:
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            app.processEvents()
            if until():
                return True
            time.sleep(0.005)
        return False

    return run


def _helper(server: LiveServer, pump) -> QLocalSocket:
    client = QLocalSocket()
    client.connectToServer(server.name)
    assert pump(lambda: client.state() == QLocalSocket.LocalSocketState.ConnectedState)
    return client


def test_the_channel_carries_hello_samples_and_the_refusal_of_windows(pump):
    server, events = LiveServer(), []
    server.connected.connect(lambda: events.append("connected"))
    server.sample.connect(lambda span, rows: events.append((span, rows)))
    server.failed.connect(lambda reason: events.append(reason))
    client = _helper(server, pump)
    client.write(b'not json\n{"hello": 1}\n{"span": 1.0, "rows": [[1, "a.exe", 3, 4]]}\n')
    assert pump(lambda: len(events) == 2)
    assert events == ["connected", (1.0, [("a.exe", 3, 4)])]
    client.write(b'{"error": "denied"}\n')
    assert pump(lambda: len(events) == 3) and events[2] == "denied" and not server.is_connected


def test_the_channel_reports_a_helper_that_leaves_and_refuses_a_second_one(pump):
    server, events = LiveServer(), []
    server.failed.connect(events.append)
    client = _helper(server, pump)
    client.write(b'{"hello": 1}\n')
    assert pump(lambda: server.is_connected)
    second = _helper(server, pump)  # one helper at a time: the intruder is cut off, the first goes on
    assert pump(lambda: second.state() == QLocalSocket.LocalSocketState.UnconnectedState) and server.is_connected
    client.disconnectFromServer()
    assert pump(lambda: events == ["closed"])
