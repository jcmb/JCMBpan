"""Exclusive lock for serial ports (one JCMBpan instance per port)."""

from __future__ import annotations

import fcntl
import os
import re
import sys
from pathlib import Path

from JCMBpan.paths import lock_dir

LOCK_DIR = lock_dir()


class PortInUseError(OSError):
    """Raised when another JCMBpan instance already holds this serial port."""


def _lock_path(port: str) -> Path:
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", port.strip("/"))
    return LOCK_DIR / f"{safe}.lock"


class PortLock:
    def __init__(self, port: str) -> None:
        self.port = port
        self._path = _lock_path(port)
        self._fd: int | None = None
        self._held = False

    @property
    def held(self) -> bool:
        return self._held

    def acquire(self) -> None:
        if self._held:
            return
        if sys.platform == "win32":
            raise OSError("Exclusive serial port locking is not supported on Windows")
        LOCK_DIR.mkdir(parents=True, exist_ok=True)
        fd = os.open(self._path, os.O_CREAT | os.O_RDWR, 0o644)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            os.close(fd)
            raise PortInUseError(
                f"{self.port} is already open in another JCMBpan window"
            ) from exc
        os.ftruncate(fd, 0)
        os.write(fd, str(os.getpid()).encode("ascii"))
        self._fd = fd
        self._held = True

    def release(self) -> None:
        if not self._held or self._fd is None:
            return
        try:
            fcntl.flock(self._fd, fcntl.LOCK_UN)
        finally:
            os.close(self._fd)
            self._fd = None
            self._held = False
