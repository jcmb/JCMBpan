"""JCMBpan — Trimble WinPan-style remote front panel."""

from pathlib import Path

_VERSION_FILE = Path(__file__).resolve().parents[2].joinpath("VERSION")


def _read_version() -> str:
    if _VERSION_FILE.is_file():
        return _VERSION_FILE.read_text(encoding="utf-8").strip()
    try:
        from importlib.metadata import version

        return version("JCMBpan")
    except Exception:
        return "0.0.0"


__version__ = _read_version()
