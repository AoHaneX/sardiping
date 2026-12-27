"""Windows glue, command line and packaging contract. Tests marked ``windows_real`` touch the real machine (opt-in)."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from test_ui import qapp, wait_for  # noqa: F401  (fixture)

from sardiping import __version__, agent
from sardiping.models.records import Adapter
from sardiping.paths import data_dir
from sardiping.platform.autostart import Autostart, MemoryRunKey, launch_command
from sardiping.platform.netinfo import PsutilNetInfo, adapter_for, parse_wifi_signal
from sardiping.platform.single_instance import InstanceServer, instance_name, send_command
from sardiping.services.probes import SocketTcpProber

ROOT = Path(__file__).resolve().parents[1]


def run_cli(*args: str, env_extra: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    env = {
        "PYTHONPATH": str(ROOT / "src"),
        "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
        "PATH": os.environ.get("PATH", ""),
        "QT_QPA_PLATFORM": "offscreen",
        "SARDIPING_DATA_DIR": str(data_dir()),
        **(env_extra or {}),
    }
    return subprocess.run(
        [sys.executable, "-m", "sardiping", *args], env=env, capture_output=True, text=True, timeout=120
    )  # noqa: S603


# --- pure parts -----------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize(
    "output, expected",
    [
        ("    SSID                   : Maison\n    Signal                 : 82%\n", 82),
        ("    Signal                 : 47 %\n", 47),  # French Windows prints the label in French: only the % matters
        ("    Récepteur : 100%\n    Canal : 6\n", 100),
        ("    State : disconnected\n", None),
        ("", None),
    ],
)
def test_wifi_signal_is_read_in_any_language(output, expected):
    assert parse_wifi_signal(output) == expected


def test_the_gateway_belongs_to_the_adapter_whose_subnet_contains_it():
    eth = Adapter("Ethernet", True, 1000, 1500, (("192.168.1.20", "255.255.255.0"),))
    vpn = Adapter("VPN", True, 100, 1400, (("10.8.0.2", "255.255.255.0"),), is_virtual=True)
    assert adapter_for("192.168.1.1", [vpn, eth]) == "Ethernet"
    assert adapter_for("172.16.0.1", [vpn, eth]) is None


def test_autostart_is_off_until_asked_and_writes_a_background_command():
    key = MemoryRunKey()
    autostart = Autostart(key)
    assert not autostart.is_enabled()
    autostart.set_enabled(True)
    assert autostart.is_enabled() and key.get().endswith("--background")
    autostart.set_enabled(False)
    assert not autostart.is_enabled() and launch_command().endswith("--background")


def test_autostart_follows_a_moved_executable_but_never_enables_itself(monkeypatch):
    key, autostart = MemoryRunKey(), None
    autostart = Autostart(key)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", r"C:\New\SardiPing.exe")
    autostart.refresh()
    assert key.get() is None  # switched off: an update never switches it on
    key.set(r'"C:\Old\SardiPing.exe" --background')
    autostart.refresh()
    assert key.get() == r'"C:\New\SardiPing.exe" --background'
    monkeypatch.setattr(sys, "frozen", False)
    key.set("an installed version")
    autostart.refresh()
    assert key.get() == "an installed version"  # a run from the sources leaves the installed entry alone


def test_a_second_launch_reaches_the_first_instance_and_leaves_only_once_it_was_heard(qapp, tmp_path):  # noqa: F811
    name = instance_name(tmp_path)
    server, received = InstanceServer(name), []
    server.command.connect(received.append)
    assert server.listening
    client = (  # a real second process: the first one's event loop runs while it works
        "import sys; sys.path.insert(0, sys.argv[1]); from PySide6.QtCore import QCoreApplication; app = QCoreApplication([]); "
        "from sardiping.platform.single_instance import send_command; sys.exit(0 if send_command(sys.argv[2], 'show') else 1)"
    )
    second = subprocess.Popen([sys.executable, "-c", client, str(ROOT / "src"), name])
    assert wait_for(lambda: second.poll() is not None, 30)
    assert second.returncode == 0 and received == ["show"]  # the process was gone, yet the command arrived whole
    assert not send_command(
        instance_name(tmp_path / "nobody"), "show"
    )  # no instance: the caller starts the window itself


def test_the_tcp_probe_reports_an_answering_port_and_never_invents_one():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        assert SocketTcpProber().connect("127.0.0.1", port, 1000).ok
    with patch.object(socket, "getaddrinfo", side_effect=socket.gaierror("no such host")):  # no real DNS query
        answer = SocketTcpProber().connect("no-such-host.invalid", 443, 3000)
    assert not answer.ok and answer.error in ("dns", "timeout", "unreachable")  # never a made-up success


def test_the_api_relay_always_writes_an_answer_file(tmp_path):
    (tmp_path / "req.json").write_text("[1, 2]", encoding="utf-8")  # valid JSON, not a request
    assert agent.run(tmp_path / "req.json", tmp_path / "res.json") == 0
    assert json.loads((tmp_path / "res.json").read_text(encoding="utf-8"))["error"]["code"] == "invalid_input"
    assert agent.run(tmp_path / "missing.json", tmp_path / "res2.json") == 0
    assert json.loads((tmp_path / "res2.json").read_text(encoding="utf-8"))["error"]["code"] == "invalid_input"


def test_each_profile_has_its_own_instance_name(tmp_path):
    assert instance_name(tmp_path / "a") != instance_name(tmp_path / "b")
    assert instance_name(tmp_path / "a") == instance_name(tmp_path / "A")  # Windows paths are case-insensitive


# --- command line ---------------------------------------------------------------------------------------------------------
def test_version_flag_prints_the_version():
    done = run_cli("--version")
    assert done.returncode == 0 and done.stdout.strip() == f"SardiPing {__version__}"


def test_self_test_checks_the_installation_and_reports_json(tmp_path):
    report = tmp_path / "report.json"
    done = run_cli("--self-test", str(report))
    data = json.loads(report.read_text(encoding="utf-8"))
    assert done.returncode == 0 and data["ok"] is True, data
    assert {c["name"] for c in data["checks"]} >= {"bundled files", "TLS stack", "storage", "windows", "assistants API"}


def test_the_api_relay_answers_without_a_running_application(tmp_path):
    (tmp_path / "req.json").write_text(json.dumps({"api": 1, "op": "app.status"}), encoding="utf-8")
    done = run_cli("--api", str(tmp_path / "req.json"), str(tmp_path / "res.json"))
    answer = json.loads((tmp_path / "res.json").read_text(encoding="utf-8"))
    assert done.returncode == 0 and answer == {
        "ok": True,
        "result": {"running": False, "version": __version__, "api": 1},
    }


# --- the real machine (opt-in: pytest -m windows_real) -------------------------------------------------------------------
@pytest.mark.windows_real
@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_real_icmp_echo_to_this_machine():
    from sardiping.platform.icmp import IcmpEcho

    reply = IcmpEcho().ping("127.0.0.1", 1500)
    assert reply.ok and reply.rtt_ms is not None and 0 <= reply.rtt_ms < 100
    assert not IcmpEcho().ping("192.0.2.1", 300).ok  # TEST-NET-1: nobody answers, and it is a missing answer, not 0 ms
    assert IcmpEcho().ping("not an address", 300).rtt_ms is None


@pytest.mark.windows_real
@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_real_adapters_counters_and_gateway_are_readable():
    net = PsutilNetInfo()
    adapters = net.adapters()
    assert any(a.is_loopback for a in adapters) and net.counters()
    gateway = net.default_gateway()
    assert gateway is None or gateway.address.count(".") == 3
    assert net.wifi_signal() is None or 0 <= net.wifi_signal() <= 100
