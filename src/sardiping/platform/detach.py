"""Start a program outside the job object of whoever runs us (Windows).

Some hosts that run an assistant's tools put them in a job that kills every member when the connection ends, and
refuse ``CREATE_BREAKAWAY_FROM_JOB``. A timer application started by an assistant's request must outlive that
connection. A process inherits the job of its *parent*, so it is created as a child of the shell (explorer.exe),
exactly what de-elevation tools do: an ordinary, documented ``CreateProcess`` attribute.
"""

from __future__ import annotations

import ctypes
import os
import subprocess  # nosec B404  (list2cmdline only)
import sys
from ctypes import wintypes

_PROCESS_CREATE_PROCESS = 0x0080
_PROC_THREAD_ATTRIBUTE_PARENT_PROCESS = 0x00020000
_CREATE_NEW_PROCESS_GROUP = 0x00000200
_DETACHED_PROCESS = 0x00000008
_CREATE_UNICODE_ENVIRONMENT = 0x00000400
_EXTENDED_STARTUPINFO_PRESENT = 0x00080000


class _StartupInfo(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD), ("lpReserved", wintypes.LPWSTR), ("lpDesktop", wintypes.LPWSTR),
        ("lpTitle", wintypes.LPWSTR), ("dwX", wintypes.DWORD), ("dwY", wintypes.DWORD),
        ("dwXSize", wintypes.DWORD), ("dwYSize", wintypes.DWORD), ("dwXCountChars", wintypes.DWORD),
        ("dwYCountChars", wintypes.DWORD), ("dwFillAttribute", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
        ("wShowWindow", wintypes.WORD), ("cbReserved2", wintypes.WORD), ("lpReserved2", ctypes.c_void_p),
        ("hStdInput", wintypes.HANDLE), ("hStdOutput", wintypes.HANDLE), ("hStdError", wintypes.HANDLE),
    ]  # fmt: skip


class _StartupInfoEx(ctypes.Structure):
    _fields_ = [("StartupInfo", _StartupInfo), ("lpAttributeList", ctypes.c_void_p)]


class _ProcessInformation(ctypes.Structure):
    _fields_ = [
        ("hProcess", wintypes.HANDLE), ("hThread", wintypes.HANDLE),
        ("dwProcessId", wintypes.DWORD), ("dwThreadId", wintypes.DWORD),
    ]  # fmt: skip


def spawn_outside_job(command: list[str]) -> int | None:
    """The pid of ``command`` started as a child of the shell with this process's environment, or None if impossible
    (not Windows, no shell in this session, access refused). The caller then falls back to an ordinary start."""
    if sys.platform != "win32":
        return None
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    shell = user32.GetShellWindow()
    shell_pid = wintypes.DWORD()
    if not shell or not user32.GetWindowThreadProcessId(shell, ctypes.byref(shell_pid)):
        return None
    parent = kernel32.OpenProcess(_PROCESS_CREATE_PROCESS, False, shell_pid.value)
    if not parent:
        return None
    attributes = ctypes.c_void_p()
    try:
        size = ctypes.c_size_t()
        kernel32.InitializeProcThreadAttributeList(None, 1, 0, ctypes.byref(size))
        buffer = ctypes.create_string_buffer(size.value)
        attributes = ctypes.cast(buffer, ctypes.c_void_p)
        if not kernel32.InitializeProcThreadAttributeList(attributes, 1, 0, ctypes.byref(size)):
            return None
        handle = wintypes.HANDLE(parent)
        if not kernel32.UpdateProcThreadAttribute(
            attributes,
            0,
            _PROC_THREAD_ATTRIBUTE_PARENT_PROCESS,
            ctypes.byref(handle),
            ctypes.sizeof(handle),
            None,
            None,
        ):
            return None
        info = _StartupInfoEx()
        info.StartupInfo.cb = ctypes.sizeof(info)
        info.lpAttributeList = attributes
        created = _ProcessInformation()
        block = "".join(f"{k}={v}\0" for k, v in os.environ.items()) + "\0"
        flags = _DETACHED_PROCESS | _CREATE_NEW_PROCESS_GROUP | _CREATE_UNICODE_ENVIRONMENT
        ok = kernel32.CreateProcessW(
            None,
            ctypes.create_unicode_buffer(subprocess.list2cmdline(command)),
            None,
            None,
            False,
            flags | _EXTENDED_STARTUPINFO_PRESENT,
            ctypes.create_unicode_buffer(block, len(block)),
            None,
            ctypes.byref(info),
            ctypes.byref(created),
        )
        if not ok:
            return None
        kernel32.CloseHandle(created.hProcess)
        kernel32.CloseHandle(created.hThread)
        return int(created.dwProcessId)
    finally:
        if attributes:
            kernel32.DeleteProcThreadAttributeList(attributes)
        kernel32.CloseHandle(parent)
