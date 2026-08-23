"""Tests for web JSON serializers."""

from __future__ import annotations

from JCMBpan.protocol.breakreq import IdentityInfo
from JCMBpan.protocol.scrdump import ScreenDump
from JCMBpan.web.serializers import identity_to_dict, screen_to_dict


def test_identity_to_dict_minimal():
    identity = IdentityInfo(product="TestRx", version="1.0", serial_number="123")
    data = identity_to_dict(identity)
    assert data["product"] == "TestRx"
    assert data["serial_number"] == "123"


def test_screen_to_dict_lines():
    raw = b" " * 160
    screen = ScreenDump(text=" " * 160, cursor_index=41, raw=raw)
    data = screen_to_dict(screen)
    assert len(data["lines"]) == 4
    assert data["cursor_row"] == 1
    assert data["cursor_col"] == 1
    assert data["has_cursor"] is True
