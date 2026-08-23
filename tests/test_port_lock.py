"""Tests for exclusive serial port locking."""

from __future__ import annotations

import pytest

from JCMBpan.transport.port_lock import PortInUseError, PortLock


def test_second_lock_on_same_port_fails():
    lock_a = PortLock("/dev/cu.test-lock")
    lock_b = PortLock("/dev/cu.test-lock")
    lock_a.acquire()
    try:
        with pytest.raises(PortInUseError):
            lock_b.acquire()
    finally:
        lock_a.release()


def test_lock_released_and_reacquired():
    port = "/dev/cu.test-lock-reacquire"
    lock_a = PortLock(port)
    lock_a.acquire()
    lock_a.release()
    lock_b = PortLock(port)
    lock_b.acquire()
    lock_b.release()
