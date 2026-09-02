"""Tests for config defaults and TCP endpoint resolution."""

from __future__ import annotations

import pytest

from JCMBpan.config import apply_runtime_defaults, load_config, resolve_tcp_endpoint, save_config


@pytest.fixture
def config_dir(tmp_path, monkeypatch):
    monkeypatch.setattr("JCMBpan.config.APP_DIR", tmp_path)
    monkeypatch.setattr("JCMBpan.config.CONFIG_PATH", tmp_path / "config.json")
    return tmp_path


def test_apply_runtime_defaults_saves_tcp_settings(config_dir):
    apply_runtime_defaults(
        tcp_host="10.0.0.5",
        tcp_port=9000,
        connection_mode="tcp",
        lock_tcp_defaults=True,
    )
    cfg = load_config()
    assert cfg["tcp_host"] == "10.0.0.5"
    assert cfg["tcp_port"] == 9000
    assert cfg["connection_mode"] == "tcp"
    assert cfg["lock_tcp_defaults"] is True


def test_resolve_tcp_endpoint_uses_config_when_request_empty(config_dir):
    save_config(
        {
            **load_config(),
            "tcp_host": "receiver.local",
            "tcp_port": 5017,
            "lock_tcp_defaults": False,
        }
    )
    host, port = resolve_tcp_endpoint()
    assert host == "receiver.local"
    assert port == 5017


def test_resolve_tcp_endpoint_honors_lock(config_dir):
    save_config(
        {
            **load_config(),
            "tcp_host": "10.0.0.5",
            "tcp_port": 9000,
            "lock_tcp_defaults": True,
        }
    )
    host, port = resolve_tcp_endpoint(tcp_host="other", tcp_port=1234)
    assert host == "10.0.0.5"
    assert port == 9000


def test_update_config_ignores_tcp_when_locked(config_dir):
    from JCMBpan.service.receiver_service import ReceiverService

    save_config(
        {
            **load_config(),
            "tcp_host": "10.0.0.5",
            "tcp_port": 9000,
            "lock_tcp_defaults": True,
        }
    )
    service = ReceiverService()
    service.update_config(tcp_host="other", tcp_port=1234)
    cfg = load_config()
    assert cfg["tcp_host"] == "10.0.0.5"
    assert cfg["tcp_port"] == 9000
