"""Tests for 82h screen dump parsing."""

from JCMBpan.protocol.scrdump import (
    SCREEN_CHARS,
    SCREEN_COLS,
    SCREEN_ROWS,
    ScreenDump,
    byte_to_extended_ascii,
    parse_scrdump,
)


def _make_dump(raw: bytes, cursor: int) -> bytes:
    assert len(raw) == SCREEN_CHARS
    return raw + bytes([cursor])


def test_parse_cursor_position():
    text = b"A" * SCREEN_CHARS
    screen = parse_scrdump(_make_dump(text, 41))
    assert screen.cursor_row == 1
    assert screen.cursor_col == 1
    assert screen.cursor_index == 41


def test_lines_four_by_forty():
    rows = [f"LINE{i}".ljust(SCREEN_COLS).encode("ascii") for i in range(SCREEN_ROWS)]
    text = b"".join(rows)[:SCREEN_CHARS]
    if len(text) < SCREEN_CHARS:
        text = text.ljust(SCREEN_CHARS, b" ")
    screen = parse_scrdump(_make_dump(text, 0))
    lines = screen.lines()
    assert len(lines) == SCREEN_ROWS
    assert all(len(line) == SCREEN_COLS for line in lines)
    assert lines[0].startswith("LINE0")


def test_hidden_cursor():
    screen = ScreenDump(text=" " * SCREEN_CHARS, cursor_index=200, raw=b" " * SCREEN_CHARS)
    assert not screen.has_cursor


def test_extended_ascii_passthrough():
    raw = bytearray(b" " * SCREEN_CHARS)
    raw[10] = 0xB0
    raw[11] = 0xF8
    raw[12] = 0xDF
    raw[13] = 0x01
    screen = parse_scrdump(_make_dump(bytes(raw), 0))
    assert screen.text[10] == chr(0xB0)
    assert screen.text[11] == chr(0xF8)
    assert screen.text[12] == chr(0xDF)
    assert screen.text[13] == " "
    assert screen.char_at(0, 10) == chr(0xB0)
    assert screen.char_at(0, 11) == chr(0xF8)
    assert screen.char_at(0, 12) == chr(0xDF)
    assert screen.char_at(0, 13) == " "


def test_byte_to_extended_ascii_control_slots():
    assert byte_to_extended_ascii(0x01) == " "
    assert byte_to_extended_ascii(0xDF) == chr(0xDF)
    assert byte_to_extended_ascii(0x09) == " "
    assert byte_to_extended_ascii(0xFF) == " "
