"""Background worker for receiver I/O."""

from __future__ import annotations

from PySide6.QtCore import QObject, QThread, Signal, Slot

from JCMBpan.config import load_config
from JCMBpan.protocol.keysim import KEY_POWER
from JCMBpan.protocol.scrdump import ScreenDump
from JCMBpan.session import ConnectionAborted, ConnectionInfo, ConnectionState, ReceiverSession
from JCMBpan.transport.base import Transport
from JCMBpan.transport.serial_transport import SerialTransport


class ReceiverWorker(QObject):
    connected = Signal(object)  # ConnectionInfo
    identity_received = Signal(object)  # IdentityInfo
    disconnected = Signal(str)
    connection_lost = Signal(str)
    screen_updated = Signal(object)  # ScreenDump
    error = Signal(str)
    state_changed = Signal(str)
    traffic_updated = Signal(int, int)  # bytes_rx, bytes_tx
    debug_message = Signal(str)

    connect_requested = Signal(object, bool)  # Transport, serial_mode
    disconnect_requested = Signal()
    send_key_requested = Signal(int)
    send_power_requested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._session: ReceiverSession | None = None
        self._suppress_errors = False
        self._link_lost = False
        self._connection_desc = ""
        self._io_busy = False
        cfg = load_config()
        self._poll_misses = 0
        self._poll_miss_limit = max(1, int(cfg.get("poll_miss_limit", 15)))
        self._poll_hz = max(1, int(cfg.get("poll_hz", 1)))

        self.connect_requested.connect(self._do_connect)
        self.disconnect_requested.connect(self._do_disconnect)
        self.send_key_requested.connect(self._do_send_key)
        self.send_power_requested.connect(self._do_send_power)
        self._debug_enabled = False

    def set_debug(self, enabled: bool) -> None:
        self._debug_enabled = enabled

    def set_poll_hz(self, hz: int) -> None:
        self._poll_hz = max(1, min(20, int(hz)))
        if self._session:
            self._session.set_poll_hz(self._poll_hz)

    @Slot()
    def shutdown(self) -> None:
        """Blocking shutdown: release serial/TCP and unblock worker thread."""
        self._suppress_errors = True
        self._link_lost = True
        if self._session:
            self._session.abort()
            self._session = None

    @Slot(object, bool)
    def _do_connect(self, transport: Transport, serial_mode: bool) -> None:
        self._suppress_errors = False
        self._link_lost = False
        self._poll_misses = 0
        self._connection_desc = transport.description
        debug = self._debug_enabled
        self._session = ReceiverSession(
            transport,
            debug=debug,
            debug_log=self.debug_message.emit if debug else None,
            on_identity=self.identity_received.emit,
            poll_hz=self._poll_hz,
        )
        self.state_changed.emit(ConnectionState.CONNECTING.value)
        try:
            if serial_mode:
                identity = self._session.connect_serial()
                baud = (
                    transport.baudrate
                    if isinstance(transport, SerialTransport)
                    else self._session.info.operational_baud
                )
            else:
                identity = self._session.connect_tcp()
                baud = 0
            if self._suppress_errors:
                return
            self._emit_traffic()
            self.connected.emit(
                ConnectionInfo(
                    identity=identity,
                    operational_baud=baud,
                    is_serial=serial_mode,
                    transport_desc=self._session.info.transport_desc,
                )
            )
            self.state_changed.emit(ConnectionState.CONNECTED.value)
        except ConnectionAborted:
            pass
        except Exception as exc:
            if self._suppress_errors:
                return
            if self._session:
                try:
                    self._session.disconnect()
                except Exception:
                    pass
                self._session = None
            self.state_changed.emit(ConnectionState.ERROR.value)
            self._emit_error(str(exc))
        finally:
            if self._suppress_errors and self._session:
                self._session.abort()
                self._session = None

    @Slot()
    def _do_disconnect(self) -> None:
        self._suppress_errors = True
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
        self.state_changed.emit(ConnectionState.DISCONNECTED.value)
        self.disconnected.emit(farewell)

    @Slot(int)
    def _do_send_key(self, key_id: int) -> None:
        if self._suppress_errors or not self._session or self._session.state != ConnectionState.CONNECTED:
            return
        self._io_busy = True
        try:
            screen = self._session.send_key(key_id)
            if screen:
                self._poll_misses = 0
                self.screen_updated.emit(screen)
            self._emit_traffic()
        except ConnectionAborted:
            pass
        except Exception as exc:
            self._handle_link_failure(str(exc))
        finally:
            self._io_busy = False

    @Slot()
    def _do_send_power(self) -> None:
        if not self._session or self._session.state != ConnectionState.CONNECTED:
            self._do_disconnect()
            return
        self._suppress_errors = True
        try:
            self._session.send_key(KEY_POWER)
        except Exception:
            pass
        self._do_disconnect()

    @Slot()
    def poll_once(self) -> None:
        if self._suppress_errors or self._link_lost or self._io_busy:
            return
        if not self._session or self._session.state != ConnectionState.CONNECTED:
            return
        self._io_busy = True
        rx_before = self._session.bytes_rx
        try:
            screen = self._session.poll_screen()
            if screen:
                self._poll_misses = 0
                self.screen_updated.emit(screen)
            self._emit_traffic()
        except ConnectionAborted:
            pass
        except TimeoutError as exc:
            self._poll_misses += 1
            self._emit_traffic()
            detail = str(exc)
            if self._session.bytes_rx == rx_before:
                detail = f"{detail} (no data received from receiver)"
            else:
                detail = f"{detail} (data received, no valid 0x82 reply)"
            if self._poll_misses >= self._poll_miss_limit:
                self._handle_link_failure(detail)
        except Exception as exc:
            self._handle_link_failure(str(exc))
        finally:
            self._io_busy = False

    def _handle_link_failure(self, message: str) -> None:
        if self._suppress_errors or self._link_lost:
            return
        self._link_lost = True
        self._suppress_errors = True
        if self._session:
            try:
                self._session.disconnect()
            except Exception:
                pass
            self._session = None
        detail = self._format_message(message)
        if _is_link_error(message):
            self.connection_lost.emit(f"Connection lost: {detail}")
        else:
            self._emit_error(detail)

    def _emit_traffic(self) -> None:
        if self._session:
            self.traffic_updated.emit(self._session.bytes_rx, self._session.bytes_tx)

    def _emit_error(self, message: str) -> None:
        if not self._suppress_errors and not self._link_lost:
            self.error.emit(self._format_message(message))

    def _format_message(self, message: str) -> str:
        if self._connection_desc and not message.startswith(self._connection_desc):
            return f"{self._connection_desc}: {message}"
        return message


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


class WorkerThread(QThread):
    def __init__(self, worker: ReceiverWorker) -> None:
        super().__init__()
        self.worker = worker

    def run(self) -> None:
        self.exec()
