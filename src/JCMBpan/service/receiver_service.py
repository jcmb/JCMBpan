"""Thread-safe receiver controller for web mode."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Any

from JCMBpan.config import load_config, resolve_tcp_endpoint, save_config
from JCMBpan.protocol import keysim
from JCMBpan.protocol.breakreq import IdentityInfo
from JCMBpan.protocol.keysim import KEY_POWER
from JCMBpan.protocol.scrdump import ScreenDump
from JCMBpan.session import ConnectionAborted, ConnectionState, ReceiverSession
from JCMBpan.transport.base import Transport
from JCMBpan.transport.serial_transport import SerialTransport, list_serial_ports
from JCMBpan.transport.tcp_transport import TcpTransport
from JCMBpan.web.serializers import identity_to_dict, screen_to_dict

EventCallback = Callable[[str, dict[str, Any]], None]


def _is_link_error(message: str) -> bool:
    markers = (
        "Timeout",
        "timeout",
        "No response",
        "timed out",
        "Input/output",
        "I/O error",
        "Broken pipe",
        "Connection reset",
        "Connection refused",
        "Network is unreachable",
        "No such file",
        "could not open port",
        "Access is denied",
        "device reports readiness",
        "ClearCommError",
        "errno",
        "Connection aborted",
    )
    lower = message.lower()
    return any(m.lower() in lower for m in markers)


class ReceiverService:
    """Runs receiver I/O on a dedicated poll thread; connect/key ops use the lock."""

    def __init__(self, *, debug: bool = False) -> None:
        self._lock = threading.RLock()
        self._session: ReceiverSession | None = None
        self._transport: Transport | None = None
        self._callbacks: list[EventCallback] = []
        self._poll_stop = threading.Event()
        self._poll_thread: threading.Thread | None = None
        self._io_busy = False
        self._suppress_errors = False
        self._link_lost = False
        self._connection_desc = ""
        self._poll_misses = 0
        cfg = load_config()
        self._poll_hz = max(1, int(cfg.get("poll_hz", 1)))
        self._poll_miss_limit = max(1, int(cfg.get("poll_miss_limit", 15)))
        self._debug = debug or bool(cfg.get("debug", False))
        self._identity: IdentityInfo | None = None
        self._screen: ScreenDump | None = None
        self._connected = False
        self._is_serial = False
        self._operational_baud = 0
        self._bytes_rx = 0
        self._bytes_tx = 0
        self._status = "Disconnected"
        self._debug_message = ""
        self._error_message = ""
        self._connecting = False
        self._apply_key_overrides(cfg)

    def subscribe(self, callback: EventCallback) -> None:
        self._callbacks.append(callback)

    def unsubscribe(self, callback: EventCallback) -> None:
        try:
            self._callbacks.remove(callback)
        except ValueError:
            pass

    @property
    def connected(self) -> bool:
        with self._lock:
            return self._connected

    def list_ports(self) -> list[dict[str, str]]:
        return [{"device": device, "description": desc} for device, desc in list_serial_ports()]

    def get_config(self) -> dict[str, Any]:
        cfg = load_config()
        return {
            "connection_mode": cfg.get("connection_mode", "serial"),
            "serial_port": cfg.get("serial_port", ""),
            "tcp_host": cfg.get("tcp_host", "192.168.1.1"),
            "tcp_port": int(cfg.get("tcp_port", 5017)),
            "lock_tcp_defaults": bool(cfg.get("lock_tcp_defaults", False)),
            "poll_hz": self._poll_hz,
            "debug": self._debug,
        }

    def resolve_tcp_endpoint(
        self,
        *,
        tcp_host: str | None = None,
        tcp_port: int | None = None,
    ) -> tuple[str, int]:
        return resolve_tcp_endpoint(tcp_host=tcp_host, tcp_port=tcp_port)

    def update_config(
        self,
        *,
        poll_hz: int | None = None,
        debug: bool | None = None,
        connection_mode: str | None = None,
        serial_port: str | None = None,
        tcp_host: str | None = None,
        tcp_port: int | None = None,
    ) -> dict[str, Any]:
        cfg = load_config()
        with self._lock:
            if poll_hz is not None:
                self._poll_hz = max(1, min(20, poll_hz))
                cfg["poll_hz"] = self._poll_hz
                if self._session:
                    self._session.set_poll_hz(self._poll_hz)
            if debug is not None:
                self._debug = debug
                cfg["debug"] = debug
                if self._session:
                    self._session.debug = debug
            if connection_mode is not None:
                cfg["connection_mode"] = connection_mode
            if serial_port is not None:
                cfg["serial_port"] = serial_port
            if not cfg.get("lock_tcp_defaults"):
                if tcp_host is not None:
                    cfg["tcp_host"] = tcp_host
                if tcp_port is not None:
                    cfg["tcp_port"] = tcp_port
            if poll_hz is not None and self._connected:
                self._status = self._connection_status_locked()
        save_config(cfg)
        snap = self.snapshot()
        self._emit("config", config=self.get_config(), snapshot=snap)
        return snap

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "connected": self._connected,
                "connecting": self._connecting,
                "is_serial": self._is_serial,
                "connection_desc": self._connection_desc,
                "operational_baud": self._operational_baud,
                "identity": identity_to_dict(self._identity),
                "screen": screen_to_dict(self._screen),
                "bytes_rx": self._bytes_rx,
                "bytes_tx": self._bytes_tx,
                "status": self._status,
                "debug_message": self._debug_message,
                "error": self._error_message,
                "poll_hz": self._poll_hz,
                "debug": self._debug,
            }

    def connect_serial(self, port: str) -> None:
        if not port:
            raise ValueError("Serial port is required")
        self._connect(SerialTransport(port), serial_mode=True)
        cfg = load_config()
        cfg["connection_mode"] = "serial"
        cfg["serial_port"] = port
        save_config(cfg)

    def connect_tcp(self, host: str, port: int) -> None:
        if not host:
            raise ValueError("TCP host is required")
        self._connect(TcpTransport(host, port), serial_mode=False)
        cfg = load_config()
        cfg["connection_mode"] = "tcp"
        cfg["tcp_host"] = host
        cfg["tcp_port"] = port
        save_config(cfg)

    def disconnect(self) -> str:
        with self._lock:
            self._suppress_errors = True
            self._stop_poll_loop_locked()
            farewell = ""
            if self._session:
                try:
                    farewell = self._session.farewell_break()
                except Exception as exc:
                    farewell = f"device not responding: {exc}"
                try:
                    self._session.disconnect()
                except Exception:
                    pass
                self._session = None
            self._transport = None
            self._reset_state_locked(status="Disconnected", farewell=farewell)
        self._emit("disconnected", snapshot=self.snapshot(), farewell=farewell)
        return farewell

    def send_key(self, key_id: int) -> None:
        with self._lock:
            if self._suppress_errors or not self._session or self._session.state != ConnectionState.CONNECTED:
                return
            self._io_busy = True
            try:
                screen = self._session.send_key(key_id)
                if screen:
                    self._poll_misses = 0
                    self._screen = screen
                self._sync_traffic_locked()
            except ConnectionAborted:
                return
            except Exception as exc:
                self._handle_link_failure_locked(str(exc))
                return
            finally:
                self._io_busy = False
        self._emit("screen", snapshot=self.snapshot())

    def send_power(self) -> None:
        with self._lock:
            if not self._session or self._session.state != ConnectionState.CONNECTED:
                return
            self._suppress_errors = True
            try:
                self._session.send_key(KEY_POWER)
            except Exception:
                pass
        self.disconnect()

    def shutdown(self) -> None:
        with self._lock:
            self._suppress_errors = True
            self._link_lost = True
            self._stop_poll_loop_locked()
            if self._session:
                self._session.abort()
                self._session = None
            self._transport = None

    def _apply_key_overrides(self, cfg: dict) -> None:
        for attr, key in [("KEY_UP", "key_up"), ("KEY_DOWN", "key_down"), ("KEY_NEXT", "key_next")]:
            val = cfg.get(key)
            if val is not None:
                setattr(keysim, attr, int(val))

    def _connect(self, transport: Transport, *, serial_mode: bool) -> None:
        with self._lock:
            if self._connected:
                raise RuntimeError("Already connected")
            if self._connecting:
                raise RuntimeError("Connection already in progress")
            self._connecting = True
            self._suppress_errors = False
            self._link_lost = False
            self._poll_misses = 0
            self._error_message = ""
            self._connection_desc = transport.description
            self._transport = transport
            self._is_serial = serial_mode
            self._status = f"Connecting | {transport.description}"
            debug = self._debug
            session = ReceiverSession(
                transport,
                debug=debug,
                debug_log=self._on_debug_log,
                on_identity=self._on_identity,
                poll_hz=self._poll_hz,
            )
            self._session = session

        identity: IdentityInfo | None = None
        baud = 0
        try:
            session = self._session
            if session is None or self._suppress_errors:
                return
            if serial_mode:
                identity = session.connect_serial()
                baud = (
                    transport.baudrate
                    if isinstance(transport, SerialTransport)
                    else session.info.operational_baud
                )
            else:
                identity = session.connect_tcp()
                baud = 0

            if self._suppress_errors:
                return

            with self._lock:
                self._identity = identity
                self._connected = True
                self._operational_baud = baud
                self._sync_traffic_locked()
                self._status = self._connection_status_locked()
                self._start_poll_loop_locked()
            self._emit("connected", snapshot=self.snapshot())
        except ConnectionAborted:
            pass
        except Exception as exc:
            with self._lock:
                if self._session:
                    try:
                        self._session.disconnect()
                    except Exception:
                        pass
                    self._session = None
                self._transport = None
                self._reset_state_locked(status=str(exc))
                message = self._format_message(str(exc))
            self._emit("error", message=message, snapshot=self.snapshot())
            raise RuntimeError(message) from exc
        finally:
            with self._lock:
                self._connecting = False

    def _poll_loop(self) -> None:
        while not self._poll_stop.is_set():
            with self._lock:
                hz = self._poll_hz
            interval = max(0.05, 1.0 / hz)
            deadline = time.monotonic() + interval
            while not self._poll_stop.is_set():
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                if self._poll_stop.wait(min(remaining, 0.05)):
                    return
                with self._lock:
                    if self._poll_hz != hz:
                        break
            if self._poll_stop.is_set():
                break
            self._poll_once()

    def _poll_once(self) -> None:
        emit = False
        session = None
        rx_before = 0
        with self._lock:
            if self._suppress_errors or self._link_lost or self._io_busy:
                return
            if not self._session or self._session.state != ConnectionState.CONNECTED:
                return
            self._io_busy = True
            session = self._session
            rx_before = session.bytes_rx

        screen = None
        try:
            screen = session.poll_screen()
        except ConnectionAborted:
            return
        except TimeoutError as exc:
            with self._lock:
                self._poll_misses += 1
                self._sync_traffic_locked()
                detail = str(exc)
                if session.bytes_rx == rx_before:
                    detail = f"{detail} (no data received from receiver)"
                else:
                    detail = f"{detail} (data received, no valid 0x82 reply)"
                if self._poll_misses >= self._poll_miss_limit:
                    self._handle_link_failure_locked(detail)
                    self._emit("connection_lost", message=detail, snapshot=self.snapshot())
            return
        except Exception as exc:
            with self._lock:
                self._handle_link_failure_locked(str(exc))
                self._emit("connection_lost", message=str(exc), snapshot=self.snapshot())
            return
        finally:
            with self._lock:
                self._io_busy = False

        with self._lock:
            if screen:
                self._poll_misses = 0
                self._screen = screen
                emit = True
            self._sync_traffic_locked()
        if emit:
            self._emit("screen", snapshot=self.snapshot())
        elif self._bytes_rx or self._bytes_tx:
            self._emit("traffic", snapshot=self.snapshot())

    def _on_identity(self, identity: IdentityInfo) -> None:
        with self._lock:
            self._identity = identity
            self._status = f"Break received | {self._connection_desc}"
        self._emit("identity", snapshot=self.snapshot())

    def _on_debug_log(self, message: str) -> None:
        with self._lock:
            self._debug_message = message
        self._emit("debug", message=message, snapshot=self.snapshot())

    def _start_poll_loop_locked(self) -> None:
        self._stop_poll_loop_locked()
        self._poll_stop.clear()
        self._poll_thread = threading.Thread(target=self._poll_loop, name="jcmbpan-poll", daemon=True)
        self._poll_thread.start()

    def _stop_poll_loop_locked(self) -> None:
        self._poll_stop.set()
        thread = self._poll_thread
        self._poll_thread = None
        if thread and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=2.0)

    def _sync_traffic_locked(self) -> None:
        if self._session:
            self._bytes_rx = self._session.bytes_rx
            self._bytes_tx = self._session.bytes_tx

    def _connection_status_locked(self) -> str:
        parts = ["Connected", self._connection_desc]
        if self._identity and self._identity.receiver_port_label:
            parts.append(f"receiver {self._identity.receiver_port_label}")
        if self._is_serial and self._operational_baud:
            parts.append(f"{self._operational_baud} baud")
        parts.append(f"poll {self._poll_hz} Hz")
        return " | ".join(parts)

    def _reset_state_locked(self, *, status: str, farewell: str = "") -> None:
        self._connected = False
        self._identity = None
        self._screen = None
        self._operational_baud = 0
        self._bytes_rx = 0
        self._bytes_tx = 0
        self._connection_desc = ""
        self._is_serial = False
        self._debug_message = ""
        if farewell:
            self._status = f"Disconnected | {farewell}"
        else:
            self._status = status

    def _handle_link_failure_locked(self, message: str) -> None:
        if self._suppress_errors or self._link_lost:
            return
        self._link_lost = True
        self._suppress_errors = True
        self._stop_poll_loop_locked()
        if self._session:
            try:
                self._session.disconnect()
            except Exception:
                pass
            self._session = None
        self._transport = None
        detail = self._format_message(message)
        if _is_link_error(message):
            self._error_message = f"Connection lost: {detail}"
            self._status = self._error_message
        else:
            self._error_message = detail
            self._status = detail
        self._connected = False
        self._screen = None

    def _format_message(self, message: str) -> str:
        if self._connection_desc and not message.startswith(self._connection_desc):
            return f"{self._connection_desc}: {message}"
        return message

    def _emit(self, event: str, **data: Any) -> None:
        payload = dict(data)
        for callback in list(self._callbacks):
            try:
                callback(event, payload)
            except Exception:
                pass
