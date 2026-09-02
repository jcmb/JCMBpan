"""Main application window."""

from __future__ import annotations

import signal

from PySide6.QtCore import QMetaObject, Qt, QTimer, Slot
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QCheckBox,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QStatusBar,
    QVBoxLayout,
    QWidget,
)

from JCMBpan import __version__
from JCMBpan.config import load_config, save_config
from JCMBpan.protocol import keysim
from JCMBpan.protocol.breakreq import IdentityInfo
from JCMBpan.session import ConnectionInfo
from JCMBpan.protocol.scrdump import ScreenDump
from JCMBpan.transport.base import Transport
from JCMBpan.transport.serial_transport import SerialTransport, list_serial_ports
from JCMBpan.transport.tcp_transport import TcpTransport
from JCMBpan.ui.display import exit_if_gui_unavailable
from JCMBpan.ui.lcd_widget import DisplayPanel
from JCMBpan.ui.worker import ReceiverWorker, WorkerThread


class MainWindow(QMainWindow):
    def __init__(self, *, debug: bool = False) -> None:
        super().__init__()
        self.setWindowTitle(f"JCMBpan {__version__}")
        self.resize(780, 620)

        self._config = load_config()
        self._cli_debug = debug
        self._apply_key_overrides()
        self._identity: IdentityInfo | None = None
        self._connection_desc = ""
        self._receiver_port_label = ""
        self._active_transport: Transport | None = None
        self._is_serial_connected = False
        self._poll_hz = int(self._config.get("poll_hz", 1))
        self._quiet_errors = False
        self._error_shown = False

        self._worker = ReceiverWorker()
        self._thread = WorkerThread(self._worker)
        self._worker.moveToThread(self._thread)
        self._thread.start()

        self._poll_timer = QTimer(self)
        self._poll_timer.timeout.connect(self._worker.poll_once)

        self._traffic_timer = QTimer(self)
        self._traffic_timer.setSingleShot(True)
        self._traffic_timer.timeout.connect(self._clear_traffic_activity)

        self._build_ui()
        self._connect_signals()
        self._refresh_ports()
        self._load_ui_from_config()
        self._apply_debug_setting()

    def _apply_debug_setting(self) -> None:
        enabled = self._cli_debug or self._chk_debug.isChecked()
        self._worker.set_debug(enabled)
        if self._cli_debug:
            self._chk_debug.blockSignals(True)
            self._chk_debug.setChecked(True)
            self._chk_debug.blockSignals(False)
        self._update_debug_label_visibility()

    def _apply_key_overrides(self) -> None:
        for attr, key in [("KEY_UP", "key_up"), ("KEY_DOWN", "key_down"), ("KEY_NEXT", "key_next")]:
            val = self._config.get(key)
            if val is not None:
                setattr(keysim, attr, int(val))

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)

        root.addWidget(self._build_connection_group())
        root.addWidget(self._build_connection_label())
        root.addWidget(self._build_break_label())
        root.addWidget(self._build_debug_label())
        root.addWidget(self._build_info_bar())
        root.addWidget(self._build_screen_group())
        root.addWidget(self._build_tabs_row())
        root.addWidget(self._build_function_row())
        root.addWidget(self._build_nav_row())
        root.addWidget(self._build_keypad())
        root.addStretch()

        self._status = QStatusBar()
        self.setStatusBar(self._status)
        self._status.showMessage("Disconnected")
        self._traffic_label = QLabel("RX: 0  TX: 0")
        self._traffic_label.setMinimumWidth(140)
        self._status.addPermanentWidget(self._traffic_label)

        quit_action = QAction("Quit", self)
        quit_action.setShortcut(QKeySequence.StandardKey.Quit)
        quit_action.triggered.connect(self.close)
        self.addAction(quit_action)

    def _build_connection_group(self) -> QGroupBox:
        box = QGroupBox("Connection")
        layout = QVBoxLayout(box)

        mode_row = QHBoxLayout()
        self._radio_serial = QRadioButton("Serial")
        self._radio_tcp = QRadioButton("TCP")
        self._radio_serial.setChecked(True)
        mode_row.addWidget(self._radio_serial)
        mode_row.addWidget(self._radio_tcp)
        mode_row.addStretch()
        layout.addLayout(mode_row)

        serial_row = QHBoxLayout()
        self._port_combo = QComboBox()
        self._port_combo.setMinimumWidth(280)
        self._btn_refresh = QPushButton("Refresh")
        serial_row.addWidget(QLabel("Port:"))
        serial_row.addWidget(self._port_combo, stretch=1)
        serial_row.addWidget(self._btn_refresh)
        layout.addLayout(serial_row)

        tcp_row = QHBoxLayout()
        self._host_edit = QLineEdit()
        self._port_edit = QLineEdit()
        self._port_edit.setMaximumWidth(80)
        tcp_row.addWidget(QLabel("Host:"))
        tcp_row.addWidget(self._host_edit, stretch=1)
        tcp_row.addWidget(QLabel("Port:"))
        tcp_row.addWidget(self._port_edit)
        layout.addLayout(tcp_row)

        btn_row = QHBoxLayout()
        self._btn_connect = QPushButton("Connect")
        self._btn_disconnect = QPushButton("Disconnect")
        self._btn_disconnect.setEnabled(False)
        btn_row.addWidget(self._btn_connect)
        btn_row.addWidget(self._btn_disconnect)
        btn_row.addStretch()
        layout.addLayout(btn_row)

        poll_row = QHBoxLayout()
        poll_row.addWidget(QLabel("Update rate (Hz):"))
        self._poll_hz_spin = QSpinBox()
        self._poll_hz_spin.setRange(1, 20)
        self._poll_hz_spin.setToolTip("Screen refresh rate while connected")
        self._poll_hz_spin.valueChanged.connect(self._on_poll_hz_changed)
        poll_row.addWidget(self._poll_hz_spin)
        self._chk_debug = QCheckBox("Debug")
        self._chk_debug.setToolTip(
            "Log each 0x82 screen-dump request and how many 0x82 reply frames arrive"
        )
        self._chk_debug.toggled.connect(self._on_debug_toggled)
        poll_row.addWidget(self._chk_debug)
        poll_row.addStretch()
        layout.addLayout(poll_row)

        return box

    def _build_connection_label(self) -> QLabel:
        self._connection_label = QLabel("Serial port: not connected")
        self._connection_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        return self._connection_label

    def _build_break_label(self) -> QLabel:
        self._break_label = QLabel("")
        self._break_label.setWordWrap(True)
        self._break_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._break_label.hide()
        return self._break_label

    def _build_debug_label(self) -> QLabel:
        self._debug_label = QLabel("")
        self._debug_label.setWordWrap(True)
        self._debug_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._debug_label.hide()
        return self._debug_label

    def _build_info_bar(self) -> QLabel:
        self._info_label = QLabel("Receiver: -")
        self._info_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        return self._info_label

    def _build_screen_group(self) -> QWidget:
        box = QWidget()
        layout = QVBoxLayout(box)
        layout.setContentsMargins(0, 0, 0, 0)

        self._display = DisplayPanel()
        self._display.softkey_clicked.connect(self._on_softkey)
        layout.addWidget(self._display)
        return box

    def _build_tabs_row(self) -> QWidget:
        w = QWidget()
        row = QHBoxLayout(w)
        tabs = [
            ("Status", keysim.KEY_STATUS),
            ("Control", keysim.KEY_CONTROL),
            ("AppFile", keysim.KEY_SESSION),
            ("SvInfo", keysim.KEY_SAT_INFO),
        ]
        for label, key_id in tabs:
            btn = QPushButton(label)
            btn.clicked.connect(lambda _=False, k=key_id: self._on_key(k))
            row.addWidget(btn)
        row.addStretch()
        return w

    def _build_function_row(self) -> QWidget:
        w = QWidget()
        row = QHBoxLayout(w)
        functions = [
            ("Power", keysim.KEY_POWER, "POWERKEY — may turn off or reboot the receiver"),
            ("Next", keysim.KEY_ALPHA, "ALPHAKEY"),
            ("Modify", keysim.KEY_MODIFY, "MODIFYKEY"),
        ]
        for label, key_id, tooltip in functions:
            btn = QPushButton(label)
            btn.setToolTip(tooltip)
            if key_id == keysim.KEY_POWER:
                btn.clicked.connect(self._on_power)
            else:
                btn.clicked.connect(lambda _=False, k=key_id: self._on_key(k))
            row.addWidget(btn)
        row.addStretch()
        return w

    def _build_nav_row(self) -> QWidget:
        w = QWidget()
        row = QHBoxLayout(w)
        nav = [
            ("<", keysim.KEY_LEFT),
            ("^", keysim.KEY_UP),
            ("v", keysim.KEY_DOWN),
            (">", keysim.KEY_RIGHT),
            ("Clear", keysim.KEY_CLEAR),
            ("Enter", keysim.KEY_ENTER),
            ("Next", keysim.KEY_NEXT),
        ]
        self._nav_buttons: dict[str, QPushButton] = {}
        for label, key_id in nav:
            btn = QPushButton(label)
            if key_id is None:
                btn.setEnabled(False)
                btn.setToolTip("Not configured — set key_next in config")
            else:
                btn.clicked.connect(lambda _=False, k=key_id: self._on_key(k))
            self._nav_buttons[label] = btn
            row.addWidget(btn)
        row.addStretch()
        return w

    def _build_keypad(self) -> QWidget:
        w = QWidget()
        grid = QGridLayout(w)
        labels = [
            ("1", keysim.KEY_DIGITS["1"]),
            ("2", keysim.KEY_DIGITS["2"]),
            ("3", keysim.KEY_DIGITS["3"]),
            ("4", keysim.KEY_DIGITS["4"]),
            ("5", keysim.KEY_DIGITS["5"]),
            ("6", keysim.KEY_DIGITS["6"]),
            ("7", keysim.KEY_DIGITS["7"]),
            ("8", keysim.KEY_DIGITS["8"]),
            ("9", keysim.KEY_DIGITS["9"]),
        ]
        for i, (label, key_id) in enumerate(labels):
            btn = QPushButton(label)
            btn.clicked.connect(lambda _=False, k=key_id: self._on_key(k))
            grid.addWidget(btn, i // 3, i % 3)
        zero = QPushButton("0")
        zero.clicked.connect(lambda: self._on_key(keysim.KEY_DIGITS["0"]))
        grid.addWidget(zero, 3, 1)
        return w

    def _connect_signals(self) -> None:
        self._btn_refresh.clicked.connect(self._refresh_ports)
        self._btn_connect.clicked.connect(self._on_connect)
        self._btn_disconnect.clicked.connect(self._on_disconnect)
        self._radio_serial.toggled.connect(self._update_connection_mode_ui)

        self._worker.connected.connect(self._on_connected)
        self._worker.identity_received.connect(self._on_identity_received)
        self._worker.disconnected.connect(self._on_disconnected)
        self._worker.connection_lost.connect(self._on_connection_lost)
        self._worker.screen_updated.connect(self._on_screen)
        self._worker.error.connect(self._on_error)
        self._worker.state_changed.connect(self._on_state)
        self._worker.traffic_updated.connect(self._on_traffic)
        self._worker.debug_message.connect(self._on_debug_message)

    def _load_ui_from_config(self) -> None:
        if self._config.get("connection_mode") == "tcp":
            self._radio_tcp.setChecked(True)
        self._host_edit.setText(str(self._config.get("tcp_host", "")))
        self._port_edit.setText(str(self._config.get("tcp_port", 5017)))
        locked_tcp = bool(self._config.get("lock_tcp_defaults"))
        self._host_edit.setReadOnly(locked_tcp)
        self._port_edit.setReadOnly(locked_tcp)
        hz = int(self._config.get("poll_hz", 1))
        self._poll_hz = hz
        self._poll_hz_spin.blockSignals(True)
        self._poll_hz_spin.setValue(hz)
        self._poll_hz_spin.blockSignals(False)
        self._chk_debug.blockSignals(True)
        self._chk_debug.setChecked(bool(self._config.get("debug", False)))
        self._chk_debug.blockSignals(False)
        self._update_debug_label_visibility()
        self._apply_poll_hz(hz)
        self._update_connection_mode_ui()

    def _apply_poll_hz(self, hz: int) -> None:
        self._poll_hz = max(1, hz)
        self._poll_timer.setInterval(max(10, 1000 // self._poll_hz))

    @Slot(int)
    def _on_poll_hz_changed(self, hz: int) -> None:
        self._apply_poll_hz(hz)
        self._worker.set_poll_hz(self._poll_hz)
        self._config["poll_hz"] = self._poll_hz
        save_config(self._config)

    @Slot(bool)
    def _on_debug_toggled(self, enabled: bool) -> None:
        self._config["debug"] = enabled
        save_config(self._config)
        self._worker.set_debug(enabled or self._cli_debug)
        self._update_debug_label_visibility()
        if not (enabled or self._cli_debug):
            self._debug_label.clear()

    def _update_debug_label_visibility(self) -> None:
        if self._chk_debug.isChecked() or self._cli_debug:
            self._debug_label.show()
        else:
            self._debug_label.hide()

    @Slot(str)
    def _on_debug_message(self, message: str) -> None:
        if self._chk_debug.isChecked() or self._cli_debug:
            self._debug_label.setText(message)
            self._debug_label.show()

    def _set_connection_controls_enabled(self, enabled: bool) -> None:
        serial = self._radio_serial.isChecked()
        self._radio_serial.setEnabled(enabled)
        self._radio_tcp.setEnabled(enabled)
        self._port_combo.setEnabled(enabled and serial)
        self._btn_refresh.setEnabled(enabled and serial)
        self._host_edit.setEnabled(enabled and not serial)
        self._port_edit.setEnabled(enabled and not serial)
        self._btn_connect.setEnabled(enabled)

    def _release_transport(self) -> None:
        if self._active_transport is not None:
            try:
                self._active_transport.close()
            except Exception:
                pass
            self._active_transport = None

    def _format_receiver_port(self, identity: IdentityInfo) -> str:
        label = identity.receiver_port_label
        if label:
            return label
        if identity.port_field_text:
            return f"PORT,{identity.port_field_text}"
        return ""

    def _format_full_connection(
        self,
        transport_desc: str,
        is_serial: bool,
        operational_baud: int = 0,
        identity: IdentityInfo | None = None,
    ) -> str:
        if is_serial:
            line = f"Host {transport_desc}"
        else:
            line = f"TCP {transport_desc}"
        if identity is not None:
            rx = self._format_receiver_port(identity)
            if rx:
                line += f" -> receiver {rx}"
        if is_serial and operational_baud:
            line += f" @ {operational_baud} baud"
        return line

    def _format_break_display(self, identity: IdentityInfo) -> str:
        parts: list[str] = []
        rx = self._format_receiver_port(identity)
        if rx:
            parts.append(f"Receiver port: {rx}")
        if identity.raw_text:
            parts.append(f"Break: {identity.raw_text}")
        return " | ".join(parts)

    def _connection_status_line(
        self,
        conn: ConnectionInfo,
        *,
        prefix: str = "Connected",
    ) -> str:
        parts = [prefix, conn.transport_desc]
        rx = self._format_receiver_port(conn.identity)
        if rx:
            parts.append(f"receiver {rx}")
        if conn.is_serial and conn.operational_baud:
            parts.append(f"{conn.operational_baud} baud")
        parts.append(f"poll {self._poll_hz} Hz")
        return " | ".join(parts)

    def _update_connection_mode_ui(self) -> None:
        if self._btn_disconnect.isEnabled():
            return
        serial = self._radio_serial.isChecked()
        self._port_combo.setEnabled(serial)
        self._btn_refresh.setEnabled(serial)
        self._host_edit.setEnabled(not serial)
        self._port_edit.setEnabled(not serial)

    def _refresh_ports(self) -> None:
        current = self._port_combo.currentData()
        self._port_combo.clear()
        for device, desc in list_serial_ports():
            self._port_combo.addItem(f"{device} - {desc}", device)
        if current:
            idx = self._port_combo.findData(current)
            if idx >= 0:
                self._port_combo.setCurrentIndex(idx)
        saved = self._config.get("serial_port", "")
        if saved:
            idx = self._port_combo.findData(saved)
            if idx >= 0:
                self._port_combo.setCurrentIndex(idx)

    def _save_config_from_ui(self) -> None:
        self._config["connection_mode"] = "serial" if self._radio_serial.isChecked() else "tcp"
        self._config["serial_port"] = self._port_combo.currentData() or ""
        if not self._config.get("lock_tcp_defaults"):
            self._config["tcp_host"] = self._host_edit.text().strip()
            try:
                self._config["tcp_port"] = int(self._port_edit.text().strip())
            except ValueError:
                self._config["tcp_port"] = 5017
        self._config["poll_hz"] = self._poll_hz_spin.value()
        self._config["debug"] = self._chk_debug.isChecked()
        save_config(self._config)

    @Slot()
    def _on_connect(self) -> None:
        self._save_config_from_ui()
        serial_mode = self._radio_serial.isChecked()
        connection_desc = ""
        try:
            if serial_mode:
                port = self._port_combo.currentData()
                if not port:
                    QMessageBox.warning(self, "Connect", "Select a serial port.")
                    return
                connection_desc = port
                transport = SerialTransport(port)
            else:
                host = self._host_edit.text().strip()
                try:
                    tcp_port = int(self._port_edit.text().strip())
                except ValueError:
                    QMessageBox.warning(self, "Connect", "Invalid TCP port.")
                    return
                if self._config.get("lock_tcp_defaults"):
                    host = str(self._config.get("tcp_host", "")).strip()
                    tcp_port = int(self._config.get("tcp_port", 5017))
                elif not host:
                    QMessageBox.warning(self, "Connect", "Enter a TCP host.")
                    return
                connection_desc = f"{host}:{tcp_port}"
                transport = TcpTransport(host, tcp_port)
        except Exception as exc:
            QMessageBox.critical(self, "Connect", f"{connection_desc}: {exc}" if connection_desc else str(exc))
            return

        self._connection_desc = connection_desc
        self._active_transport = transport
        self._is_serial_connected = serial_mode

        self._set_connection_controls_enabled(False)
        self._btn_disconnect.setEnabled(True)
        self._quiet_errors = False
        self._error_shown = False
        self._break_label.clear()
        self._break_label.hide()
        if serial_mode:
            self._connection_label.setText(f"Serial port: connecting to {connection_desc} ...")
        else:
            self._connection_label.setText(f"TCP: connecting to {connection_desc} ...")
        self._status.showMessage(f"Connecting | {connection_desc}")
        self._worker.connect_requested.emit(transport, serial_mode)

    @Slot()
    def _on_disconnect(self) -> None:
        self._quiet_errors = True
        self._poll_timer.stop()
        self._status.showMessage(f"Disconnecting | checking device | {self._connection_desc}")
        self._worker.disconnect_requested.emit()

    def _show_identity(self, identity: IdentityInfo, *, operational_baud: int = 0) -> None:
        self._identity = identity
        self._receiver_port_label = self._format_receiver_port(identity)
        parts = [
            identity.product or "Unknown",
            f"v{identity.version.split(',')[0]}" if identity.version else "",
            f"S/N {identity.serial_number}" if identity.serial_number else "",
        ]
        if self._receiver_port_label:
            parts.append(self._receiver_port_label)
        if identity.supports_dcol:
            parts.append("DCOL")
        if operational_baud:
            parts.append(f"{operational_baud} baud")
        self._info_label.setText("Receiver: " + " | ".join(p for p in parts if p))
        break_text = self._format_break_display(identity)
        if break_text:
            self._break_label.setText(break_text)
            self._break_label.show()

    @Slot(object)
    def _on_identity_received(self, identity: IdentityInfo) -> None:
        self._show_identity(identity)
        self._status.showMessage(f"Break received | {self._connection_desc}")

    @Slot(object)
    def _on_connected(self, conn: ConnectionInfo) -> None:
        self._quiet_errors = False
        self._error_shown = False
        identity = conn.identity
        self._connection_desc = conn.transport_desc
        self._show_identity(identity, operational_baud=conn.operational_baud if conn.is_serial else 0)
        self._btn_connect.setEnabled(False)
        self._btn_disconnect.setEnabled(True)
        self._set_connection_controls_enabled(False)
        self._connection_label.setText(
            self._format_full_connection(
                conn.transport_desc,
                conn.is_serial,
                conn.operational_baud,
                identity,
            )
        )
        self._poll_timer.start()
        self._status.showMessage(self._connection_status_line(conn))
        title = f"JCMBpan {__version__} | {conn.transport_desc}"
        if self._receiver_port_label:
            title += f" ({self._receiver_port_label})"
        self.setWindowTitle(title)

    @Slot()
    def _on_power(self) -> None:
        reply = QMessageBox.warning(
            self,
            "Power key",
            "Send POWER to the receiver?\n\n"
            "This may turn the unit off or reboot it, depending on the model.\n"
            "The connection will close after the key is sent.",
            QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if reply != QMessageBox.StandardButton.Ok:
            return
        self._quiet_errors = True
        self._poll_timer.stop()
        self._worker.send_power_requested.emit()

    @Slot(str)
    def _on_disconnected(self, farewell: str) -> None:
        status = "Disconnected"
        if farewell:
            status = f"{status} | {farewell}"
        self._active_transport = None
        self._reset_connection_ui(status)

    @Slot(str)
    def _on_connection_lost(self, message: str) -> None:
        self._reset_connection_ui(message)
        if not self._error_shown:
            self._error_shown = True
            QMessageBox.warning(self, "Connection lost", message)

    @Slot(int, int)
    def _on_traffic(self, bytes_rx: int, bytes_tx: int) -> None:
        self._traffic_label.setText(f"RX: {bytes_rx}  TX: {bytes_tx}")
        self._traffic_label.setStyleSheet("color: #7CFF7C;")
        self._traffic_timer.start(250)

    def _clear_traffic_activity(self) -> None:
        self._traffic_label.setStyleSheet("")

    def _reset_connection_ui(self, status_message: str, connection_desc: str = "") -> None:
        desc = connection_desc or self._connection_desc
        if desc and desc not in status_message:
            extra = desc
            if self._receiver_port_label:
                extra = f"{desc} | receiver {self._receiver_port_label}"
            status_message = f"{status_message} | {extra}"
        self._quiet_errors = True
        self._poll_timer.stop()
        self._release_transport()
        self._identity = None
        self._connection_desc = ""
        self._receiver_port_label = ""
        self._is_serial_connected = False
        self._display.lcd.set_screen(None)
        self._info_label.setText("Receiver: -")
        self._break_label.clear()
        self._break_label.hide()
        self._debug_label.clear()
        self._debug_label.hide()
        self._connection_label.setText("Serial port: not connected")
        self._traffic_label.setText("RX: 0  TX: 0")
        self._traffic_label.setStyleSheet("")
        self._btn_disconnect.setEnabled(False)
        self._set_connection_controls_enabled(True)
        self._refresh_ports()
        self._status.showMessage(status_message)
        self.setWindowTitle(f"JCMBpan {__version__}")

    @Slot(object)
    def _on_screen(self, screen: ScreenDump) -> None:
        self._display.lcd.set_screen(screen)
        if self._btn_disconnect.isEnabled() and not self._poll_timer.isActive():
            self._poll_timer.start()

    def _on_softkey(self, index: int) -> None:
        if 0 <= index < len(keysim.SOFTKEY_IDS):
            self._on_key(keysim.SOFTKEY_IDS[index])

    @Slot(str)
    def _on_error(self, message: str) -> None:
        if self._quiet_errors or self._error_shown:
            return
        self._quiet_errors = True
        self._poll_timer.stop()
        self._release_transport()
        self._set_connection_controls_enabled(True)
        self._btn_disconnect.setEnabled(False)
        self._connection_label.setText("Serial port: not connected")
        self._error_shown = True
        title = f"Error - {self._connection_desc}" if self._connection_desc else "Error"
        QMessageBox.critical(self, title, message)
        self._status.showMessage(message)
        self.setWindowTitle(f"JCMBpan {__version__}")

    @Slot(str)
    def _on_state(self, state: str) -> None:
        if self._quiet_errors:
            return
        if state in ("error", "disconnected"):
            return
        self._status.showMessage(state.capitalize())

    def _on_key(self, key_id: int) -> None:
        if self._btn_disconnect.isEnabled():
            self._poll_timer.stop()
        self._worker.send_key_requested.emit(key_id)

    def keyPressEvent(self, event) -> None:
        key = event.key()
        if key == Qt.Key.Key_Return or key == Qt.Key.Key_Enter:
            self._on_key(keysim.KEY_ENTER)
        elif key == Qt.Key.Key_Backspace or key == Qt.Key.Key_Delete or key == Qt.Key.Key_Escape:
            self._on_key(keysim.KEY_CLEAR)
        elif key == Qt.Key.Key_Left:
            self._on_key(keysim.KEY_LEFT)
        elif key == Qt.Key.Key_Right:
            self._on_key(keysim.KEY_RIGHT)
        elif keysim.KEY_UP is not None and key == Qt.Key.Key_Up:
            self._on_key(keysim.KEY_UP)
        elif keysim.KEY_DOWN is not None and key == Qt.Key.Key_Down:
            self._on_key(keysim.KEY_DOWN)
        elif event.text() and event.text()[0].isdigit():
            kid = keysim.key_id_for_digit(event.text()[0])
            if kid is not None:
                self._on_key(kid)
        else:
            super().keyPressEvent(event)

    def closeEvent(self, event) -> None:
        self._quiet_errors = True
        self._poll_timer.stop()
        self._release_transport()
        QMetaObject.invokeMethod(
            self._worker,
            "shutdown",
            Qt.ConnectionType.BlockingQueuedConnection,
        )
        self._thread.quit()
        if not self._thread.wait(5000):
            self._thread.terminate()
            self._thread.wait(1000)
        self._save_config_from_ui()
        event.accept()
        super().closeEvent(event)


def _install_signal_handlers(app: QApplication) -> None:
    def _quit(*_args: object) -> None:
        app.quit()

    signal.signal(signal.SIGINT, _quit)
    signal.signal(signal.SIGTERM, _quit)
    # Let Python handle SIGINT/SIGTERM while Qt owns the main thread.
    pulse = QTimer(app)
    pulse.timeout.connect(lambda: None)
    pulse.start(200)


def run_app(*, debug: bool = False) -> None:
    exit_if_gui_unavailable()
    app = QApplication.instance() or QApplication([])
    exit_if_gui_unavailable(qt_platform_name=app.platformName())
    app.setApplicationName("JCMBpan")
    app.setOrganizationName("JCMB")
    _install_signal_handlers(app)
    window = MainWindow(debug=debug)
    window.show()
    app.exec()
