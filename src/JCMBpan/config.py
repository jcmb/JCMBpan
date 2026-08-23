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
