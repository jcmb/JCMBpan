"""Transport abstraction for serial and TCP."""

from __future__ import annotations

from abc import ABC, abstractmethod


class Transport(ABC):
    @abstractmethod
    def open(self) -> None:
        ...

    @abstractmethod
    def close(self) -> None:
        ...

    @abstractmethod
    def is_open(self) -> bool:
        ...

    @abstractmethod
    def write(self, data: bytes) -> None:
        ...

    @abstractmethod
    def read(self, size: int = 4096) -> bytes:
        ...

    @abstractmethod
    def flush(self) -> None:
        ...

    @abstractmethod
    def set_baudrate(self, baud: int) -> None:
        ...

    def set_read_timeout(self, timeout: float) -> None:
        """Adjust blocking read timeout (seconds)."""

    @property
    @abstractmethod
    def description(self) -> str:
        ...

    def send_break(self, duration: float = 0.25) -> None:
        raise NotSupportedError("Break not supported on this transport")


class NotSupportedError(Exception):
    pass
