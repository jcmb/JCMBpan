"""Persistent user settings."""

from __future__ import annotations

import json

from JCMBpan.paths import app_support_dir

APP_DIR = app_support_dir()
CONFIG_PATH = APP_DIR / "config.json"

DEFAULTS = {
    "connection_mode": "serial",
    "serial_port": "",
    "tcp_host": "192.168.1.1",
    "tcp_port": 5017,
    "lock_tcp_defaults": False,
    "poll_hz": 1,
    "poll_miss_limit": 15,
    "poll_retry_interval_s": 0.35,
    "poll_io_attempts": 1,
    "debug": False,
    "web_host": "0.0.0.0",
    "web_port": 7010,
    "break_duration": 0.25,
    "key_up": None,
    "key_down": None,
    "key_next": None,
}


def load_config() -> dict:
    if not CONFIG_PATH.exists():
        return dict(DEFAULTS)
    try:
        data = json.loads(CONFIG_PATH.read_text())
        merged = dict(DEFAULTS)
        merged.update(data)
        return merged
    except (json.JSONDecodeError, OSError):
        return dict(DEFAULTS)


def save_config(config: dict) -> None:
    APP_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(json.dumps(config, indent=2) + "\n")


def apply_runtime_defaults(
    *,
    tcp_host: str | None = None,
    tcp_port: int | None = None,
    connection_mode: str | None = None,
    lock_tcp_defaults: bool | None = None,
    web_host: str | None = None,
    web_port: int | None = None,
) -> None:
    """Merge CLI or launcher overrides into the saved config."""
    cfg = load_config()
    changed = False
    if tcp_host is not None:
        cfg["tcp_host"] = tcp_host
        changed = True
    if tcp_port is not None:
        cfg["tcp_port"] = int(tcp_port)
        changed = True
    if connection_mode is not None:
        cfg["connection_mode"] = connection_mode
        changed = True
    if lock_tcp_defaults is not None:
        cfg["lock_tcp_defaults"] = bool(lock_tcp_defaults)
        changed = True
    if web_host is not None:
        cfg["web_host"] = web_host
        changed = True
    if web_port is not None:
        cfg["web_port"] = int(web_port)
        changed = True
    if changed:
        save_config(cfg)


def resolve_tcp_endpoint(
    *,
    tcp_host: str | None = None,
    tcp_port: int | None = None,
) -> tuple[str, int]:
    """Resolve receiver TCP host/port from request values and saved config."""
    cfg = load_config()
    host = (tcp_host or "").strip() or str(cfg.get("tcp_host", "")).strip()
    port = tcp_port if tcp_port is not None else int(cfg.get("tcp_port", 5017))
    if cfg.get("lock_tcp_defaults"):
        host = str(cfg.get("tcp_host", "")).strip()
        port = int(cfg.get("tcp_port", 5017))
    if not host:
        raise ValueError("TCP host is required")
    if port < 1 or port > 65535:
        raise ValueError("TCP port must be between 1 and 65535")
    return host, port
