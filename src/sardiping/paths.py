"""Locations of user data and bundled resources."""

from __future__ import annotations

import os
from pathlib import Path

DATA_DIR_ENV = "SARDIPING_DATA_DIR"


def data_dir() -> Path:
    """User data directory; ``SARDIPING_DATA_DIR`` overrides it (tests, portable use)."""
    override = os.environ.get(DATA_DIR_ENV)
    if override:
        return Path(override)
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / "BlueShrimp" / "SardiPing"


def assets_dir() -> Path:
    """Bundled resources, next to the package (also valid inside a PyInstaller build)."""
    return Path(__file__).resolve().parent / "assets"


def asset(*parts: str) -> Path:
    return assets_dir().joinpath(*parts)
