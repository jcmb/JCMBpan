"""Tests for cross-platform path helpers."""

from __future__ import annotations

import sys
from unittest import mock

from JCMBpan.paths import app_support_dir, lock_dir


def test_app_support_dir_linux_uses_xdg():
    with mock.patch.object(sys, "platform", "linux"):
        with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": "/tmp/xdg-test"}, clear=False):
            path = app_support_dir()
            assert path.name == "JCMBpan"
            assert "xdg-test" in str(path)


def test_app_support_dir_darwin():
    with mock.patch.object(sys, "platform", "darwin"):
        path = app_support_dir()
        assert "Application Support" in str(path)
        assert str(path).endswith("JCMBpan")


def test_lock_dir_under_app_support():
    with mock.patch.object(sys, "platform", "darwin"):
        assert lock_dir() == app_support_dir() / "locks"
