"""Serial port transport via pyserial."""

from __future__ import annotations

import sys

import serial
from serial.tools import list_ports

from JCMBpan.transport.base import Transport
from JCMBpan.transport.port_lock import PortLock, PortInUseError

__all__ = ["SerialTransport", "PortInUseError", "list_serial_ports"]


def list_serial_ports() -> list[tuple[str, str]]:
    """Return (device, description) pairs, preferring cu.* on macOS."""
    all_ports = list(list_ports.comports())
    devices = {p.device for p in all_ports}
    ports: list[tuple[str, str]] = []
    for p in all_ports:
        device = p.device
        if sys.platform == "darwin" and device.startswith("/dev/tty."):
            cu = f"/dev/cu.{device[10:]}"
            if cu in devices:
                continue
        desc = p.description or device
        if p.manufacturer:
            desc = f"{desc} ({p.manufacturer})"
        ports.append((device, desc))
    return sorted(ports, key=lambda x: x[0])


class SerialTransport(Transport):
    CONNECT_TIMEOUT = 0.08
    DEFAULT_TIMEOUT = 0.35

    @staticmethod
    def read_timeout_for_baud(baud: int) -> float:
        """Per-read blocking timeout tuned to line speed."""
        if baud >= 115200:
            return 0.08
        if baud >= 57600:
            return 0.10
        if baud >= 38400:
            return 0.12
        if baud >= 19200:
            return 0.15
        return 0.20

    def __init__(
        self,
        port: str,
        baudrate: int = 9600,
        timeout: float | None = None,
    ) -> None:
        self.port = port
        self.baudrate = baudrate
        self.timeout = timeout if timeout is not None else self.DEFAULT_TIMEOUT
        self._ser: serial.Serial | None = None
        self._port_lock = PortLock(port)

    @property
    def description(self) -> str:
        return self.port

    def open(self) -> None:
        self._port_lock.acquire()
        try:
            self._ser = serial.Serial(
                port=self.port,
                baudrate=self.baudrate,
                bytesize=serial.EIGHTBITS,
                parity=serial.PARITY_NONE,
                stopbits=serial.STOPBITS_ONE,
                timeout=self.timeout,
            )
        except Exception:
            self._port_lock.release()
            raise

    def close(self) -> None:
        if self._ser and self._ser.is_open:
            self._ser.close()
        self._ser = None
        self._port_lock.release()

    def is_open(self) -> bool:
        return self._ser is not None and self._ser.is_open

    def write(self, data: bytes) -> None:
        assert self._ser is not None
        self._ser.write(data)
        self._ser.flush()

    def read(self, size: int = 4096) -> bytes:
        assert self._ser is not None
        return self._ser.read(size)

    def flush(self) -> None:
        assert self._ser is not None
        self._ser.reset_input_buffer()
        self._ser.reset_output_buffer()

    def set_baudrate(self, baud: int) -> None:
        assert self._ser is not None
        self.baudrate = baud
        self._ser.baudrate = baud

    def set_read_timeout(self, timeout: float) -> None:
        self.timeout = timeout
        if self._ser and self._ser.is_open:
            self._ser.timeout = timeout

    def send_break(self, duration: float = 0.25) -> None:
        assert self._ser is not None
        self._ser.send_break(duration)
