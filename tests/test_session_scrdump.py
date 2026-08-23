"""Tests for SCRDUMP collection during connect."""

from __future__ import annotations

import pytest

from JCMBpan.protocol.packet import build_packet
from JCMBpan.protocol.scrdump import SCREEN_CHARS, SCRDUMP
from JCMBpan.session import ReceiverSession


def _scrdump_payload(tag: bytes) -> bytes:
    raw = bytearray(b" " * SCREEN_CHARS)
    raw[: len(tag)] = tag
    return bytes(raw) + bytes([0])


class MockTransport:
    def __init__(self, chunks: list[bytes]) -> None:
        self._chunks = list(chunks)
        self.written: list[bytes] = []
        self.description = "mock"

    def read(self, size: int = 4096) -> bytes:
        if not self._chunks:
            return b""
        return self._chunks.pop(0)

    def write(self, data: bytes) -> None:
        self.written.append(data)

    def flush(self) -> None:
        pass

    def is_open(self) -> bool:
        return True

    def open(self) -> None:
        pass

    def close(self) -> None:
        pass

    def set_baudrate(self, baud: int) -> None:
        pass

    def set_read_timeout(self, timeout: float) -> None:
        pass

    @property
    def baudrate(self) -> int:
        return 9600


def test_scrdump_blocked_before_break_response():
    transport = MockTransport([])
    session = ReceiverSession(transport)

    with pytest.raises(RuntimeError, match="break/identity"):
        session._request_scrdump(0.5)


def test_collect_screendump_from_parser_buffer():
    payload = build_packet(SCRDUMP, _scrdump_payload(b"BUF"))
    transport = MockTransport([])
    session = ReceiverSession(transport)
    session.parser.feed(payload)

    screen = session._collect_screendump(timeout=0.2, duplicate_quiet=0.0)

    assert screen is not None
    assert screen.text.startswith("BUF")


def test_collect_screendump_returns_first_when_not_collecting_duplicates():
    first = build_packet(SCRDUMP, _scrdump_payload(b"ONE"))
    second = build_packet(SCRDUMP, _scrdump_payload(b"TWO"))
    transport = MockTransport([first + second])
    session = ReceiverSession(transport)

    screen = session._collect_screendump(timeout=0.5, duplicate_quiet=0.0)

    assert screen is not None
    assert screen.text.startswith("ONE")


def test_collect_screendump_uses_last_of_multiple_replies():
    short = build_packet(SCRDUMP, b"short")
    first = build_packet(SCRDUMP, _scrdump_payload(b"OLD"))
    second = build_packet(SCRDUMP, _scrdump_payload(b"NEW"))
    transport = MockTransport([short + first, second])
    session = ReceiverSession(transport)

    screen = session._collect_screendump(timeout=0.5, duplicate_quiet=0.02)

    assert screen is not None
    assert screen.text.startswith("NEW")


def test_debug_logs_multiple_reply_frames():
    first = build_packet(SCRDUMP, _scrdump_payload(b"ONE"))
    second = build_packet(SCRDUMP, _scrdump_payload(b"TWO"))
    transport = MockTransport([first + second])
    messages: list[str] = []
    session = ReceiverSession(transport, debug=True, debug_log=messages.append)

    session._request_scrdump(timeout=0.5)

    assert session._last_scrdump_reply_count == 2
    assert messages
    assert "2 x 0x82 frame(s)" in messages[-1]


def test_request_scrdump_enforces_minimum_gap():
    first = build_packet(SCRDUMP, _scrdump_payload(b"ONE"))
    second = build_packet(SCRDUMP, _scrdump_payload(b"TWO"))
    transport = MockTransport([first, second])
    session = ReceiverSession(transport)

    session._request_scrdump(timeout=0.5)
    sent_at = session._last_scrdump_sent_at
    session._request_scrdump(timeout=0.5)
    assert session._last_scrdump_sent_at - sent_at >= ReceiverSession.MIN_SCRDUMP_GAP_S
    assert len(transport.written) == 2


def test_poll_screen_once_waits_for_duplicate_replies_on_connect():
    first = build_packet(SCRDUMP, _scrdump_payload(b"ONE"))
    second = build_packet(SCRDUMP, _scrdump_payload(b"TWO"))
    transport = MockTransport([first, b"", second])
    session = ReceiverSession(transport)

    screen = session._poll_screen_once(timeout=0.5, collect_duplicate_replies=True)

    assert screen is not None
    assert screen.text.startswith("TWO")
    assert len(transport.written) == 1
