"""TCP socket transport."""

from __future__ import annotations

import socket

from JCMBpan.transport.base import Transport


class TcpTransport(Transport):
    def __init__(self, host: str, port: int, timeout: float = 2.0) -> None:
        self.host = host
        self.port = port
        self.timeout = timeout
        self._sock: socket.socket | None = None

    @property
    def description(self) -> str:
        return f"{self.host}:{self.port}"

    def open(self) -> None:
        self._sock = socket.create_connection((self.host, self.port), timeout=self.timeout)
        self._sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self._sock.settimeout(self.timeout)

    def close(self) -> None:
        if self._sock:
            try:
                self._sock.close()
            except OSError:
                pass
        self._sock = None

    def is_open(self) -> bool:
        return self._sock is not None

    def write(self, data: bytes) -> None:
        assert self._sock is not None
        self._sock.sendall(data)

    def read(self, size: int = 4096) -> bytes:
        assert self._sock is not None
        try:
            return self._sock.recv(size)
        except socket.timeout:
            return b""

    def flush(self) -> None:
        pass

    def set_baudrate(self, baud: int) -> None:
        pass

    def set_read_timeout(self, timeout: float) -> None:
        self.timeout = timeout
        if self._sock is not None:
            self._sock.settimeout(timeout)
