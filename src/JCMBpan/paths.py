"""Cross-platform application data directories."""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "JCMBpan"


def app_support_dir() -> Path:
    """Persistent config and lock files."""
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_NAME
    if sys.platform == "win32":
        base = os.environ.get("APPDATA")
        if base:
            return Path(base) / APP_NAME
        return Path.home() / APP_NAME
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        return Path(xdg) / APP_NAME
    return Path.home() / ".config" / APP_NAME


def lock_dir() -> Path:
    return app_support_dir() / "locks"
