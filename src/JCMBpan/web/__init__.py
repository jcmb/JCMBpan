"""Remote web UI for JCMBpan."""

from __future__ import annotations

from typing import Any

__all__ = ["create_app", "run_web"]


def __getattr__(name: str) -> Any:
    if name == "create_app":
        from JCMBpan.web.server import create_app

        return create_app
    if name == "run_web":
        from JCMBpan.web.server import run_web

        return run_web
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
