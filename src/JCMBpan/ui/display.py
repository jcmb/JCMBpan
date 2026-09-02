"""Detect whether a real Qt GUI display is available."""

from __future__ import annotations

import os
import sys

# Qt platform plugins that cannot show an interactive desktop window.
_UNSUPPORTED_QPA_PLATFORMS = frozenset(
    {
        "offscreen",
        "minimal",
        "minimalegl",
    }
)


def gui_unavailable_reason() -> str | None:
    """Return a short reason when the desktop GUI cannot run, else None."""
    if sys.platform == "linux":
        qpa = os.environ.get("QT_QPA_PLATFORM", "").strip().lower()
        if qpa in _UNSUPPORTED_QPA_PLATFORMS:
            return (
                f"QT_QPA_PLATFORM is set to {qpa!r}, which cannot show a window "
                "(and may hang on exit)."
            )
        if not os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY"):
            return "No DISPLAY or WAYLAND_DISPLAY is set (common over SSH)."
    return None


def unsupported_qt_platform_name(name: str | None) -> str | None:
    """Return the platform name if Qt selected a non-interactive plugin."""
    normalized = (name or "").strip().lower()
    if normalized in _UNSUPPORTED_QPA_PLATFORMS:
        return normalized
    return None


def _usage_hint() -> str:
    return (
        "JCMBpan desktop GUI needs a graphical session.\n"
        "On headless Linux or SSH, use web mode instead:\n\n"
        "  ./run.sh --web\n"
        "  JCMBpan --web --host 0.0.0.0 --port 7010\n"
    )


def exit_if_gui_unavailable(*, qt_platform_name: str | None = None) -> None:
    """Print a helpful message and exit when the GUI cannot run."""
    reason = gui_unavailable_reason()
    if reason is None and qt_platform_name is not None:
        bad = unsupported_qt_platform_name(qt_platform_name)
        if bad is not None:
            reason = f"Qt is using the {bad!r} platform plugin, which cannot show a window."
    if reason is None:
        return
    print(_usage_hint(), file=sys.stderr, end="")
    print(f"Reason: {reason}", file=sys.stderr)
    raise SystemExit(2)
