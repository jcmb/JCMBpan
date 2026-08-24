"""Parse HTTP query parameter strings."""

from __future__ import annotations

from fastapi import HTTPException


def optional_str(value: str) -> str | None:
    text = value.strip()
    return text if text else None


def parse_int(
    value: str,
    name: str,
    *,
    minimum: int | None = None,
    maximum: int | None = None,
) -> int | None:
    raw = optional_str(value)
    if raw is None:
        return None
    try:
        number = int(raw)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"{name} must be an integer") from exc
    if minimum is not None and number < minimum:
        raise HTTPException(status_code=400, detail=f"{name} must be >= {minimum}")
    if maximum is not None and number > maximum:
        raise HTTPException(status_code=400, detail=f"{name} must be <= {maximum}")
    return number


def parse_bool(value: str, *, name: str = "debug") -> bool | None:
    raw = optional_str(value)
    if raw is None:
        return None
    lower = raw.lower()
    if lower in ("true", "1", "yes", "on"):
        return True
    if lower in ("false", "0", "no", "off"):
        return False
    raise HTTPException(status_code=400, detail=f"{name} must be true or false")
