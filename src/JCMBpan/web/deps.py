"""Check optional web-mode dependencies."""

from __future__ import annotations

import sys

# pip package name -> import name
WEB_DEPENDENCIES: tuple[tuple[str, str], ...] = (
    ("fastapi", "fastapi"),
    ("uvicorn[standard]", "uvicorn"),
)


def missing_web_packages() -> list[str]:
    missing: list[str] = []
    for pip_name, import_name in WEB_DEPENDENCIES:
        try:
            __import__(import_name)
        except ImportError:
            missing.append(pip_name)
    return missing


def web_deps_error_message() -> str:
    missing = missing_web_packages()
    lines = [
        "Web mode requires optional packages that are not installed in this Python:",
        f"  {sys.executable}",
        "",
        "Missing:",
    ]
    lines.extend(f"  - {name}" for name in missing)
    lines.extend(
        [
            "",
            "Install into this environment:",
            f"  {sys.executable} -m pip install -e '.[web]'",
            "",
            "If you use ./run.sh --web, run:",
            "  .venv/bin/pip install -e '.[dev,web]'",
        ]
    )
    return "\n".join(lines)


def ensure_web_dependencies() -> None:
    if missing_web_packages():
        print(web_deps_error_message(), file=sys.stderr)
        raise SystemExit(1)
