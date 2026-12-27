"""A small log file and a last-resort exception hook, so a failure of the packaged (windowless) app leaves a trace."""

from __future__ import annotations

import logging
import sys
from collections.abc import Callable
from logging.handlers import RotatingFileHandler
from pathlib import Path
from types import TracebackType

LOG_NAME = "sardiping.log"
_installed: tuple[logging.Handler, Callable[..., object]] | None = None


def install(folder: Path, notify: Callable[[str], None]) -> Path:
    """Log to ``folder/sardiping.log`` (about 1 MB, two backups) and log unhandled exceptions.

    ``notify`` is called once, with a sentence naming the log file, on the first unhandled exception.
    """
    uninstall()
    path = folder / LOG_NAME
    handler = RotatingFileHandler(path, maxBytes=1_000_000, backupCount=2, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger = logging.getLogger("sardiping")
    logger.setLevel(logging.INFO)
    logger.addHandler(handler)
    previous = sys.excepthook
    announced = False

    def hook(kind: type[BaseException], error: BaseException, trace: TracebackType | None) -> None:
        nonlocal announced
        logger.critical("Unhandled exception", exc_info=(kind, error, trace))
        if not announced:
            announced = True
            notify(f"Une erreur inattendue est survenue. Les détails sont dans :\n{path}")

    sys.excepthook = hook
    global _installed
    _installed = (handler, previous)
    return path


def uninstall() -> None:
    global _installed
    if _installed is not None:
        handler, previous = _installed
        logging.getLogger("sardiping").removeHandler(handler)
        handler.close()
        sys.excepthook = previous
        _installed = None
