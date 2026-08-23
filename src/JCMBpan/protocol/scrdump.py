"""Screen dump (82h SCRDUMP)."""

from __future__ import annotations

from dataclasses import dataclass

from JCMBpan.protocol.packet import build_packet

SCRDUMP = 0x82
SCREEN_CHARS = 160
SCREEN_COLS = 40
SCREEN_ROWS = 4
DATA_LENGTH = 0xA1  # 161 = 160 ASCII + 1 cursor byte


def byte_to_extended_ascii(byte: int) -> str:
    """Map one SCRDUMP screen byte to an extended-ASCII display character.

    Receiver LCD fonts use raw bytes (ISO-8859-1 / CP1252 style), not Unicode
    code-point remapping.  Control bytes and 0xFF render as space.
    """
    if byte < 0x20 or byte == 0xFF:
        return " "
    return chr(byte)


# Backward-compatible alias (deprecated name).
byte_to_unicode = byte_to_extended_ascii


def decode_screen_text(raw: bytes) -> str:
    """Decode 160-byte screen buffer as extended ASCII."""
    return "".join(byte_to_extended_ascii(b) for b in raw[:SCREEN_CHARS])


@dataclass(frozen=True)
class ScreenDump:
    text: str
    cursor_index: int
    raw: bytes = b""

    @property
    def cursor_row(self) -> int:
        if not self.has_cursor:
            return -1
        return self.cursor_index // SCREEN_COLS

    @property
    def cursor_col(self) -> int:
        if not self.has_cursor:
            return -1
        return self.cursor_index % SCREEN_COLS

    @property
    def has_cursor(self) -> bool:
        return 0 <= self.cursor_index < SCREEN_CHARS

    def char_at(self, row: int, col: int) -> str:
        idx = row * SCREEN_COLS + col
        if self.raw and len(self.raw) >= SCREEN_CHARS:
            return byte_to_extended_ascii(self.raw[idx])
        line = self.line(row)
        return line[col] if col < len(line) else " "

    def line(self, row: int) -> str:
        start = row * SCREEN_COLS
        if self.raw and len(self.raw) >= SCREEN_CHARS:
            return "".join(
                byte_to_extended_ascii(b) for b in self.raw[start : start + SCREEN_COLS]
            )
        end = start + SCREEN_COLS
        padded = self.text.ljust(SCREEN_COLS)
        return padded[start:end]

    def lines(self) -> list[str]:
        return [self.line(r) for r in range(SCREEN_ROWS)]


def build_scrdump_request(status: int = 0) -> bytes:
    return build_packet(SCRDUMP, b"", status)


def parse_scrdump(data: bytes) -> ScreenDump:
    if len(data) < DATA_LENGTH:
        raise ValueError(f"SCRDUMP data too short: {len(data)} bytes, expected {DATA_LENGTH}")

    raw = bytes(data[:SCREEN_CHARS])
    ascii_data = decode_screen_text(raw)
    cursor_index = data[SCREEN_CHARS]
    return ScreenDump(text=ascii_data, cursor_index=cursor_index, raw=raw)
