"""Application bootstrap: command line, single instance, service wiring, ``--self-test``."""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from . import __version__
from .paths import asset, data_dir

if TYPE_CHECKING:
    from .models.settings import Settings
    from .services.actions import ActionRunner
    from .services.monitor import MonitorEngine
    from .services.probes import Probes
    from .storage.database import Database

APP_ID = "BlueShrimp.SardiPing"  # same id as the installer shortcuts (packaging/sardiping.iss)

EXPECTED_ASSETS = [
    ("agent.json",),
    ("backgrounds", "error.png"),
    ("backgrounds", "seascape.webp"),
    ("branding", "icon-16.png"),
    ("branding", "icon-32.png"),
    ("branding", "icon-256.png"),
    ("branding", "icon.ico"),
    ("branding", "mascot.webp"),
    ("branding", "sardiping.webp"),
    ("branding", "show", "fish.png"),
    ("branding", "show", "gauge.png"),
    ("branding", "show", "wave.png"),
    ("branding", "tray-16.png"),
    ("branding", "tray-32.png"),
    ("design", "design-tokens.json"),
    ("fonts", "chakra-petch-bold.ttf"),
    ("icons", "check.png"),
    ("icons", "pin.png"),
    ("icons", "home.png"),
    ("icons", "settings.png"),
    ("icons", "close.png"),
    ("icons", "minimize.png"),
    ("icons", "arrow-up.png"),
    ("icons", "arrow-down.png"),
    ("legal", "LICENSE.txt"),
    ("legal", "THIRD_PARTY_NOTICES.md"),
    ("legal", "ASSETS.md"),
    ("licenses", "chakra-petch-OFL.txt"),
]


@dataclass
class Services:
    db: Database
    settings: Settings
    engine: MonitorEngine
    runner: ActionRunner
    probes: Probes


def build_services(folder: Path) -> Services:
    """The Qt-free half of the application: storage, engine, active tests. Nothing runs until ``engine.start()``."""
    from .i18n import set_language
    from .models.settings import Settings
    from .platform.icmp import IcmpEcho
    from .platform.netinfo import PsutilNetInfo
    from .services.actions import ActionRunner
    from .services.monitor import MonitorEngine
    from .services.probes import HttpxChecker, Probes, SocketTcpProber, SystemDnsResolver
    from .storage.database import Database

    folder.mkdir(parents=True, exist_ok=True)
    db = Database(folder / "sardiping.db")
    settings = Settings.from_dict(db.kv_get("settings"))
    set_language(settings.language)
    probes = Probes(IcmpEcho(), SocketTcpProber(), SystemDnsResolver(), HttpxChecker(), PsutilNetInfo())
    engine = MonitorEngine(settings, probes, store=db)
    return Services(db, settings, engine, ActionRunner(engine, probes, db), probes)


def parse_args(argv: list[str] | None) -> tuple[argparse.Namespace, list[str]]:
    parser = argparse.ArgumentParser(prog="sardiping", description="SardiPing — connection monitor and speed tests.")
    parser.add_argument("--version", action="store_true", help="print the version and exit")
    parser.add_argument("--background", action="store_true", help="start in the notification area")
    parser.add_argument("--self-test", nargs="?", const="-", metavar="REPORT", help="check the installation and exit")
    parser.add_argument(
        "--api", nargs=2, metavar=("REQUEST", "RESPONSE"), help="answer one assistant request (JSON files), then exit"
    )
    parser.add_argument("--live-helper", metavar="NAME", help=argparse.SUPPRESS)  # the elevated side of the live view
    return parser.parse_known_args(argv)


def self_test(report_path: str) -> int:
    """Offscreen check of the installed application: bundled files, fonts, TLS stack, storage, ICMP, both windows.

    Uses a throw-away data directory and never touches the network: no probe is sent except one ping to this machine.
    """
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    results: list[dict[str, object]] = []

    def check(name: str, run: Callable[[], object]) -> None:
        try:
            detail = run()
            results.append({"name": name, "ok": True, "detail": detail if isinstance(detail, str) else ""})
        except Exception as exc:  # noqa: BLE001 - the report must list every failure, whatever it is
            results.append({"name": name, "ok": False, "detail": f"{type(exc).__name__}: {exc}"})

    with tempfile.TemporaryDirectory(prefix="sardiping-selftest-") as tmp:
        os.environ["SARDIPING_DATA_DIR"] = str(Path(tmp) / "data")

        def assets() -> str:
            missing = [str(Path(*p)) for p in EXPECTED_ASSETS if not asset(*p).is_file()]
            if missing:
                raise FileNotFoundError(", ".join(missing))
            marker = json.loads(asset("agent.json").read_text(encoding="utf-8"))
            if marker != {"api": 1, "version": __version__}:
                raise RuntimeError(f"agent.json says {marker}, the application is {__version__}")
            return f"{len(EXPECTED_ASSETS)} files"

        check("bundled files", assets)

        def tls() -> str:
            import httpx

            httpx.Client(verify=True).close()  # builds the certificate store: fails when it is missing from the build
            return "certificate store loaded"

        check("TLS stack", tls)

        def icmp() -> str:
            from .platform.icmp import IcmpEcho

            reply = IcmpEcho().ping("127.0.0.1", 1000)
            if sys.platform == "win32" and not reply.ok:
                raise RuntimeError(f"no answer from 127.0.0.1 ({reply.error})")
            return "loopback answered" if reply.ok else "ICMP unavailable on this system"

        check("ICMP (IP Helper)", icmp)

        from PySide6.QtWidgets import QApplication

        app = QApplication.instance() or QApplication([])
        from .ui.theme import load_fonts, stylesheet

        check("font", lambda: load_fonts())
        if isinstance(app, QApplication):
            app.setStyleSheet(stylesheet())

        services: list[Services] = []

        def storage() -> str:
            from .models.settings import Settings

            built = build_services(data_dir())
            services.append(built)
            built.db.kv_set("settings", Settings().to_dict())
            if not isinstance(built.db.kv_get("settings"), dict):
                raise RuntimeError("settings did not round-trip")
            return "database ready"

        check("storage", storage)

        def windows() -> str:
            from .platform.autostart import Autostart, MemoryRunKey
            from .ui.bridge import Bridge
            from .ui.full import PAGES
            from .ui.shell import Shell

            built = services[0]
            bridge = Bridge(built.engine, built.runner, built.db)
            shell = Shell(bridge, Autostart(MemoryRunKey()), tray=False)
            shell.compact.show()
            shell.full.show()
            for key, _name in PAGES:
                shell.full.goto(key)
                if shell.full.pages[key].grab().isNull():
                    raise RuntimeError(f"page {key} did not render")
            if shell.compact.grab().isNull() or len(shell.compact.grid.cards) != 6:
                raise RuntimeError("compact window did not render six slots")
            shell.compact.quitting = shell.full.quitting = True
            shell.compact.close()
            shell.full.close()
            return f"compact + {len(PAGES)} pages rendered"

        if services:
            check("windows", windows)

        def api() -> str:
            from .services.api import SardiPingApi

            built = services[0]
            answer = SardiPingApi(built.engine, built.runner).handle({"api": 1, "op": "app.info"})
            if not answer["ok"]:
                raise RuntimeError(str(answer))
            return "app.info answered"

        if services:
            check("assistants API", api)
            services[0].db.close()

    ok = all(r["ok"] for r in results)
    report = json.dumps({"version": __version__, "ok": ok, "checks": results}, indent=2, ensure_ascii=False)
    if report_path == "-":
        print(report)
    else:
        Path(report_path).write_text(report, encoding="utf-8")
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    args, qt_args = parse_args(argv)
    if args.version:
        print(f"SardiPing {__version__}")
        return 0
    if args.self_test is not None:
        return self_test(args.self_test)
    if args.live_helper is not None:
        from PySide6.QtCore import QCoreApplication

        from .platform.live_channel import run_helper

        QCoreApplication.instance() or QCoreApplication([sys.argv[0]])
        return run_helper(args.live_helper)
    if args.api is not None:
        from PySide6.QtCore import QCoreApplication

        from . import agent

        QCoreApplication.instance() or QCoreApplication([sys.argv[0]])  # the local socket needs an application object
        return agent.run(Path(args.api[0]), Path(args.api[1]))

    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    from . import diagnostics
    from .platform.api_channel import ApiServer, api_name
    from .platform.autostart import Autostart, MemoryRunKey, WindowsRunKey
    from .platform.single_instance import InstanceServer, instance_name, send_command
    from .platform.winapi import set_app_identity
    from .platform.winevents import WinEventFilter
    from .services.api import SardiPingApi
    from .storage.database import StorageError
    from .ui.bridge import Bridge
    from .ui.errors import show_error
    from .ui.shell import Shell
    from .ui.theme import app_icon, load_fonts, stylesheet
    from .ui.widgets import WheelGuard

    folder = data_dir()
    name = instance_name(folder)
    if send_command(name, "background" if args.background else "show"):
        return 0  # SardiPing is already running: it was asked to show itself

    set_app_identity(APP_ID, "SardiPing", str(asset("branding", "icon-256.png")))  # before any window or tray icon
    app = QApplication([sys.argv[0], *qt_args])
    app.setApplicationName("SardiPing")
    app.setOrganizationName("BlueShrimp")
    app.setApplicationVersion(__version__)
    app.setQuitOnLastWindowClosed(False)  # closing a window may only hide it (notification area)
    app.setWindowIcon(app_icon())
    load_fonts()
    app.setStyleSheet(stylesheet())
    app.installEventFilter(WheelGuard(app))

    try:
        folder.mkdir(parents=True, exist_ok=True)
        diagnostics.install(
            folder,
            lambda text: QTimer.singleShot(0, lambda: show_error(None, text, app_name="SardiPing", modal=False)),
        )
        services = build_services(folder)
    except (StorageError, OSError) as exc:
        show_error(None, "Impossible d'ouvrir les données de SardiPing.", details=str(exc), app_name="SardiPing")
        return 1

    autostart = Autostart(WindowsRunKey() if sys.platform == "win32" else MemoryRunKey())
    try:
        autostart.refresh()
    except OSError:
        pass
    bridge = Bridge(services.engine, services.runner, services.db)
    shell = Shell(bridge, autostart)
    server = InstanceServer(name)
    if not server.listening and send_command(name, "background" if args.background else "show"):
        return 0  # another instance won the race for the name
    server.command.connect(lambda cmd: shell.show_compact() if cmd in ("show", "compact") else None)
    # The assistants channel: requests are served on this thread, by the engine that runs (never a second engine).
    ApiServer(api_name(folder), SardiPingApi(services.engine, services.runner).prepare, app)
    app.installNativeEventFilter(WinEventFilter(services.engine.notify_resume))

    def on_exit() -> None:  # a clean stop records the end of monitoring: closing the PC is never an outage
        bridge.stop()
        services.engine.stop()
        services.db.close()

    app.aboutToQuit.connect(on_exit)
    if not services.settings.first_run_done:
        services.settings.first_run_done = True
        bridge.save_settings(apply=False)
    services.engine.start()
    bridge.start()
    shell.start(args.background)
    return app.exec()
