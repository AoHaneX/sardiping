"""Start with Windows through the per-user Run key. Never enabled unless the user asks for it."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Protocol

RUN_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "SardiPing"


class RunKey(Protocol):
    def get(self) -> str | None: ...

    def set(self, command: str) -> None: ...

    def delete(self) -> None: ...


class WindowsRunKey:
    def get(self) -> str | None:
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH) as key:
                value, _ = winreg.QueryValueEx(key, VALUE_NAME)
                return str(value)
        except OSError:
            return None

    def set(self, command: str) -> None:
        import winreg

        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH) as key:
            winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, command)

    def delete(self) -> None:
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, VALUE_NAME)
        except OSError:
            pass


class MemoryRunKey:
    """In-memory stand-in used by tests and on non-Windows systems."""

    def __init__(self) -> None:
        self.value: str | None = None

    def get(self) -> str | None:
        return self.value

    def set(self, command: str) -> None:
        self.value = command

    def delete(self) -> None:
        self.value = None


def launch_command() -> str:
    """Command line written to the Run key: the frozen executable, or pythonw -m sardiping from sources."""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --background'
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    interpreter = pythonw if pythonw.exists() else Path(sys.executable)
    return f'"{interpreter}" -m sardiping --background'


class Autostart:
    def __init__(self, run_key: RunKey) -> None:
        self.run_key = run_key

    def is_enabled(self) -> bool:
        return self.run_key.get() is not None

    def set_enabled(self, enabled: bool) -> None:
        if enabled:
            self.run_key.set(launch_command())
        else:
            self.run_key.delete()

    def refresh(self) -> None:
        """Keep the registered path valid after an update or a move of the installed executable."""
        if not getattr(sys, "frozen", False):
            return  # a run from the sources must not replace the entry of an installed version
        current = self.run_key.get()
        if current is not None and current != launch_command():
            self.run_key.set(launch_command())
