"""``SardiPing.exe --api REQUEST RESPONSE``: one assistant request, answered by the running application.

ReefKit Tools runs this as a short-lived process (files rather than standard streams: the executable has no console).
The request goes to the application that already runs, through its local channel. When none runs and the request allows
it, SardiPing is started in the background first, detached from this process, so that closing the assistant's
connection never stops the monitoring. No answer is ever invented: without a running engine, the
response is an error.
"""

from __future__ import annotations

import json
import math
import subprocess  # nosec B404  (only used to start SardiPing itself)
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from . import __version__
from .paths import data_dir
from .platform.detach import spawn_outside_job

API_VERSION = 1
START_TIMEOUT_S = 25.0  # a cold start of the packaged application, with its Qt libraries
_DETACHED_PROCESS = 0x00000008
_NEW_PROCESS_GROUP = 0x00000200
_BREAKAWAY_FROM_JOB = 0x01000000

Call = Callable[[str, dict[str, Any], float], dict[str, Any] | None]
Launch = Callable[[], int]


def _error(code: str, message: str) -> dict[str, Any]:
    return {"ok": False, "error": {"code": code, "message": message}}


def launch_app() -> int:
    """Start SardiPing in the background, outside this process and its job (Windows kills a job's children)."""
    command = (
        [sys.executable, "--background"]
        if getattr(sys, "frozen", False)
        else [sys.executable, "-m", "sardiping", "--background"]
    )
    # First as a child of the shell: the job of an assistant's host kills what it contains when the connection ends,
    # and breaking away only leaves one level of a nested job (docs/reefkit-tools.md).
    pid = spawn_outside_job(command)
    if pid is not None:
        return pid
    flags = _DETACHED_PROCESS | _NEW_PROCESS_GROUP if sys.platform == "win32" else 0
    options: dict[str, Any] = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        "close_fds": True,
    }
    try:  # a job that forbids leaving it refuses the flag: start inside it then
        process = subprocess.Popen(command, creationflags=flags | _BREAKAWAY_FROM_JOB if flags else 0, **options)  # nosec B603
    except OSError:
        process = subprocess.Popen(command, creationflags=flags, **options)  # nosec B603
    return process.pid


def _default_call(name: str, message: dict[str, Any], timeout_s: float) -> dict[str, Any] | None:
    from .platform.api_channel import call

    return call(name, message, timeout_s)


def answer(
    request: dict[str, Any],
    call: Call = _default_call,
    launch: Launch = launch_app,
    name: str | None = None,
    start_timeout_s: float = START_TIMEOUT_S,
) -> dict[str, Any]:
    """The response to ``request`` (``{"api", "op", "args", "start_app", "timeout_s"}``)."""
    op, args = request.get("op"), request.get("args", {})
    if request.get("api") != API_VERSION or not isinstance(op, str) or not isinstance(args, dict):
        return _error("invalid_input", f"Expected an interface {API_VERSION} request with an operation.")
    if name is None:
        from .platform.api_channel import api_name

        name = api_name(data_dir())
    try:
        timeout = float(request.get("timeout_s") or 30.0)
    except (TypeError, ValueError):
        timeout = math.nan
    if not (math.isfinite(timeout) and timeout > 0):
        return _error("invalid_input", "timeout_s must be a positive number of seconds.")
    message = {"api": API_VERSION, "op": op, "args": args}
    started: dict[str, Any] = {}
    try:
        reply = call(name, message, timeout)
        if reply is None and request.get("start_app") is True:
            started = {"started_app": True, "pid": launch()}
            deadline = time.monotonic() + start_timeout_s
            while reply is None and time.monotonic() < deadline:
                time.sleep(0.2)
                reply = call(name, message, timeout)
    except OSError as exc:
        return _error("app_unavailable", f"SardiPing could not be started ({exc.strerror}).")
    except Exception as exc:  # noqa: BLE001 - ChannelError: it ran but did not answer in time or sensibly
        return _error("connection_error", f"SardiPing did not answer: {exc}")
    if reply is None:
        if op == "app.status":  # « is it running? » must not start it
            return {"ok": True, "result": {"running": False, "version": __version__, "api": API_VERSION}}
        if request.get("start_app") is True:
            return _error("app_unavailable", "SardiPing was started but is not answering. Open it once by hand.")
        return _error("not_running", "SardiPing is not running, and this request may not start it.")
    return {**reply, **started}


def run(request_path: Path, response_path: Path) -> int:
    try:
        request = json.loads(request_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        response = _error("invalid_input", "The request file is unreadable.")
    else:
        try:
            response = answer(request if isinstance(request, dict) else {})
        except Exception as exc:  # noqa: BLE001 - the assistant always gets an answer file, never a silence
            response = _error("internal_error", f"The request could not be handled ({type(exc).__name__}).")
    response_path.write_text(json.dumps(response, ensure_ascii=False), encoding="utf-8")
    return 0
