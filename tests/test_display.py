"""Tests for GUI display availability checks."""

from __future__ import annotations

import sys
from unittest import mock

import pytest

from JCMBpan.ui import display


def test_gui_unavailable_without_display_on_linux():
    with mock.patch.object(sys, "platform", "linux"):
        with mock.patch.dict(
            "os.environ",
            {},
            clear=True,
        ):
            assert display.gui_unavailable_reason() is not None


def test_gui_available_with_display_on_linux():
    with mock.patch.object(sys, "platform", "linux"):
        with mock.patch.dict(
            "os.environ",
            {"DISPLAY": ":0"},
            clear=True,
        ):
            assert display.gui_unavailable_reason() is None


def test_gui_unavailable_with_offscreen_platform():
    with mock.patch.object(sys, "platform", "linux"):
        with mock.patch.dict(
            "os.environ",
            {"DISPLAY": ":0", "QT_QPA_PLATFORM": "offscreen"},
            clear=True,
        ):
            reason = display.gui_unavailable_reason()
            assert reason is not None
            assert "offscreen" in reason


def test_unsupported_qt_platform_name():
    assert display.unsupported_qt_platform_name("offscreen") == "offscreen"
    assert display.unsupported_qt_platform_name("xcb") is None


def test_exit_if_gui_unavailable_raises():
    with mock.patch.object(sys, "platform", "linux"):
        with mock.patch.dict("os.environ", {}, clear=True):
            with pytest.raises(SystemExit) as exc:
                display.exit_if_gui_unavailable()
            assert exc.value.code == 2
