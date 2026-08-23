"""Data Collector (DCOL) packet framing."""

from __future__ import annotations

STX = 0x02
ETX = 0x03
ACK = 0x06
NAK = 0x15
ENQ = 0x05

# Largest DCOL payloads seen in practice (SCRDUMP data is 0xA1 bytes).
MAX_DATA_LENGTH = 512
MAX_BUFFER = 16384


class DcolPacket:
    __slots__ = ("status", "packet_type", "data")

    def __init__(self, status: int, packet_type: int, data: bytes) -> None:
        self.status = status
        self.packet_type = packet_type
        self.data = data


def checksum(status: int, packet_type: int, length: int, data: bytes) -> int:
    total = status + packet_type + length + sum(data)
    return total % 256


def build_packet(packet_type: int, data: bytes = b"", status: int = 0) -> bytes:
    length = len(data)
    chk = checksum(status, packet_type, length, data)
    return bytes([STX, status, packet_type, length]) + data + bytes([chk, ETX])


class PacketParser:
    """Incremental parser for STX … ETX DCOL frames.

    Non-DCOL bytes (e.g. NMEA) and invalid frames are discarded; parsing
    continues until a valid packet is found or the buffer is exhausted.
    """

    def __init__(self) -> None:
        self._buf = bytearray()

    def feed(self, chunk: bytes) -> list[DcolPacket]:
        if chunk:
            self._buf.extend(chunk)
            self._trim_buffer()
        packets: list[DcolPacket] = []
        while True:
            packet = self._try_extract()
            if packet is None:
                break
            packets.append(packet)
        return packets

    def extract_pending(self) -> list[DcolPacket]:
        """Parse complete frames already in the internal buffer."""
        return self.feed(b"")

    def _trim_buffer(self) -> None:
        if len(self._buf) <= MAX_BUFFER:
            return
        last_stx = self._buf.rfind(STX)
        if last_stx > 0:
            del self._buf[:last_stx]
        else:
            self._buf.clear()

    def _discard_until_next_stx(self, start: int = 1) -> None:
        for idx in range(start, len(self._buf)):
            if self._buf[idx] == STX:
                del self._buf[:idx]
                return
        self._buf.clear()

    def _try_extract(self) -> DcolPacket | None:
        while self._buf and self._buf[0] != STX:
            self._buf.pop(0)

        if len(self._buf) < 5:
            return None

        status = self._buf[1]
        packet_type = self._buf[2]
        length = self._buf[3]
        if length > MAX_DATA_LENGTH:
            self._discard_until_next_stx(1)
            return None

        frame_len = 4 + length + 2  # header + data + checksum + etx

        if len(self._buf) < frame_len:
            return None

        data = bytes(self._buf[4 : 4 + length])
        chk = self._buf[4 + length]
        etx = self._buf[4 + length + 1]

        if etx != ETX:
            self._discard_until_next_stx(1)
            return None

        expected = checksum(status, packet_type, length, data)
        if chk != expected:
            self._discard_until_next_stx(1)
            return None

        del self._buf[:frame_len]
        return DcolPacket(status, packet_type, data)

    def clear(self) -> None:
        self._buf.clear()
