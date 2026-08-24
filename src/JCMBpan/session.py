"""Receiver session: connect, poll screen, send keys."""

from __future__ import annotations

import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum

from JCMBpan.protocol.breakreq import (
    BREAKRET,
    IdentityInfo,
    build_breakreq,
    extract_identity_bytes,
    parse_identity_payload,
)
from JCMBpan.protocol.keysim import build_keysim
from JCMBpan.protocol.packet import DcolPacket, PacketParser
from JCMBpan.protocol.scrdump import SCRDUMP, ScreenDump, build_scrdump_request, parse_scrdump
from JCMBpan.transport.base import Transport
from JCMBpan.transport.serial_transport import SerialTransport
from JCMBpan.transport.tcp_transport import TcpTransport


class ConnectionAborted(Exception):
    """Raised when connect/poll is cancelled (e.g. window close)."""


class ConnectionState(Enum):
    DISCONNECTED = "disconnected"
    CONNECTING = "connecting"
    CONNECTED = "connected"
    ERROR = "error"


@dataclass
class SessionInfo:
    identity: IdentityInfo | None = None
    operational_baud: int = 9600
    transport_desc: str = ""


@dataclass
class ConnectionInfo:
    identity: IdentityInfo
    operational_baud: int
    is_serial: bool
    transport_desc: str = ""


class ReceiverSession:
    BREAK_DURATION = 0.25
    DISCOVERY_BAUD = 9600
    MIN_SCRDUMP_GAP_S = 0.010

    def __init__(
        self,
        transport: Transport,
        *,
        debug: bool = False,
        debug_log: Callable[[str], None] | None = None,
        on_identity: Callable[[IdentityInfo], None] | None = None,
        poll_hz: int = 1,
    ) -> None:
        self.transport = transport
        self.parser = PacketParser()
        self.state = ConnectionState.DISCONNECTED
        self.info = SessionInfo()
        self.last_error: str = ""
        self._last_screen: ScreenDump | None = None
        self._aborted = False
        self.bytes_rx = 0
        self.bytes_tx = 0
        self._scrdump_outstanding = False
        self._last_scrdump_sent_at = 0.0
        self.debug = debug
        self._debug_log = debug_log
        self._on_identity = on_identity
        self._last_scrdump_reply_count = 0
        self._identity_ready = False
        self._poll_hz = max(1, min(20, int(poll_hz)))

    def set_poll_hz(self, hz: int) -> None:
        self._poll_hz = max(1, min(20, int(hz)))
        if self._is_tcp() and self.transport.is_open():
            self.transport.set_read_timeout(self._tcp_read_timeout())

    def _tcp_read_timeout(self) -> float:
        """Per-read socket timeout; keep below one poll period."""
        return max(0.05, min(0.15, 0.80 / self._poll_hz))

    @property
    def screen(self) -> ScreenDump | None:
        return self._last_screen

    def abort(self) -> None:
        """Force-close transport to unblock reads (disconnect or app shutdown)."""
        self._aborted = True
        try:
            self.transport.close()
        except Exception:
            pass
        self.state = ConnectionState.DISCONNECTED

    def _emit_debug(self, message: str) -> None:
        if not self.debug:
            return
        line = f"[debug] {message}"
        if self._debug_log is not None:
            self._debug_log(line)
        else:
            print(line, file=sys.stderr, flush=True)

    def connect_serial(self) -> IdentityInfo:
        """Break discovery at 9600, then negotiate operational baud."""
        self._aborted = False
        self.state = ConnectionState.CONNECTING
        self.last_error = ""
        self.parser.clear()
        self.bytes_rx = 0
        self.bytes_tx = 0
        self._identity_ready = False

        try:
            if not self.transport.is_open():
                self.transport.open()

            self.transport.flush()
            self.transport.set_baudrate(self.DISCOVERY_BAUD)
            self._set_fast_read_timeout()

            self.transport.send_break(self.BREAK_DURATION)
            break_packet = self._wait_for_breakret(timeout=1.5)
            parsed = parse_identity_payload(break_packet.data)

            if not parsed.product:
                self._write(build_breakreq())
                break_packet = self._wait_for_packet(BREAKRET, timeout=1.0)
                parsed = parse_identity_payload(extract_identity_bytes(break_packet.data))

            if not parsed.supports_dcol:
                raise RuntimeError(
                    f"Port does not report DCOL protocol (COMM={parsed.comm_protocols})"
                )

            self.info.identity = parsed
            self.info.transport_desc = self.transport.description
            self._notify_identity(parsed)
            self._mark_identity_ready()

            baud = parsed.output_baud or parsed.input_baud or self.DISCOVERY_BAUD
            # break_ack T → receiver holds 9600 for several seconds after break
            if parsed.break_ack:
                baud = self.DISCOVERY_BAUD
            self.info.operational_baud = baud

            self._drain_input()
            self.parser.clear()

            if self.transport.baudrate != baud:
                self.transport.set_baudrate(baud)
                time.sleep(0.08 if baud >= 38400 else 0.05)

            self._settle_after_baud_change(parsed.break_ack)
            self._set_normal_read_timeout()
            self._poll_screen_connect()
            self.state = ConnectionState.CONNECTED
            return parsed

        except Exception as exc:
            self.state = ConnectionState.ERROR
            self.last_error = str(exc)
            if self._aborted:
                raise ConnectionAborted(str(exc)) from exc
            raise

    def connect_tcp(self) -> IdentityInfo:
        """TCP connect — no break; request identity via 6Fh."""
        self._aborted = False
        self.state = ConnectionState.CONNECTING
        self.last_error = ""
        self.parser.clear()
        self.bytes_rx = 0
        self.bytes_tx = 0
        self._identity_ready = False

        try:
            if not self.transport.is_open():
                self.transport.open()

            self.transport.flush()
            self.transport.set_read_timeout(0.5)
            self._write(build_breakreq())
            packet = self._wait_for_packet(BREAKRET, timeout=5.0)
            parsed = parse_identity_payload(extract_identity_bytes(packet.data))

            if not parsed.supports_dcol:
                raise RuntimeError(
                    f"Port does not report DCOL protocol (COMM={parsed.comm_protocols})"
                )

            self.info.identity = parsed
            self.info.transport_desc = self.transport.description
            self.info.operational_baud = 0
            self._notify_identity(parsed)
            self._mark_identity_ready()

            self._set_normal_read_timeout()
            self._poll_screen_connect()
            self.state = ConnectionState.CONNECTED
            return parsed

        except Exception as exc:
            self.state = ConnectionState.ERROR
            self.last_error = str(exc)
            if self._aborted:
                raise ConnectionAborted(str(exc)) from exc
            raise

    def disconnect(self) -> None:
        self._aborted = True
        try:
            if self.transport.is_open():
                self.transport.flush()
            self.transport.close()
        except Exception:
            pass
        self.parser.clear()
        self.state = ConnectionState.DISCONNECTED
        self._last_screen = None
        self._identity_ready = False
        self.info = SessionInfo()

    def farewell_break(self) -> str:
        """Send break (serial) or 6Fh (TCP) before close to verify the device responds."""
        if not self.transport.is_open():
            return "port already closed"
        saved_aborted = self._aborted
        self._aborted = False
        try:
            self.parser.clear()
            if isinstance(self.transport, SerialTransport):
                self.transport.set_baudrate(self.DISCOVERY_BAUD)
                self.transport.set_read_timeout(SerialTransport.CONNECT_TIMEOUT)
                self.transport.send_break(self.BREAK_DURATION)
                packet = self._wait_for_breakret(timeout=1.0)
            else:
                self.transport.set_read_timeout(0.5)
                self._write(build_breakreq())
                packet = self._wait_for_packet(BREAKRET, timeout=1.0)
            parsed = parse_identity_payload(extract_identity_bytes(packet.data))
            product = parsed.product or "receiver"
            port = parsed.receiver_port_label or parsed.port_field_text
            detail = product
            if port:
                detail = f"{product} ({port})"
            return f"device present: {detail}"
        except Exception as exc:
            return f"device not responding: {exc}"
        finally:
            self._aborted = saved_aborted

    def _notify_identity(self, parsed: IdentityInfo) -> None:
        if self._on_identity is not None:
            self._on_identity(parsed)

    def _write(self, data: bytes) -> None:
        self.transport.write(data)
        self.bytes_tx += len(data)

    def _drain_input(self, duration: float = 0.2) -> None:
        """Read and discard trailing bytes after identity (e.g. before baud change)."""
        deadline = time.monotonic() + duration
        while time.monotonic() < deadline:
            self._check_aborted()
            chunk = self.transport.read()
            if chunk:
                self.bytes_rx += len(chunk)
                self.parser.feed(chunk)

    def _mark_identity_ready(self) -> None:
        self._identity_ready = True
        self._emit_debug("Break/identity response complete — 0x82 requests enabled")

    def _poll_screen_connect(self) -> ScreenDump | None:
        """First SCRDUMP after connect — only after break/identity response."""
        if not self._identity_ready:
            raise RuntimeError("Cannot request screen dump before break/identity response")
        timeout = max(self._connect_io_timeout(), 1.25)
        last_error: TimeoutError | None = None

        for attempt in range(3):
            self._check_aborted()
            if attempt:
                time.sleep(0.12)
                self._drain_screendump_replies(0.15)
            try:
                return self._request_scrdump(
                    timeout=timeout,
                    collect_duplicate_replies=True,
                )
            except TimeoutError as exc:
                last_error = exc
        assert last_error is not None
        raise last_error

    def send_key(self, key_id: int) -> ScreenDump | None:
        self._check_aborted()
        self._write(build_keysim(key_id))
        timeout = self._poll_io_timeout()
        screen = self._collect_screendump(timeout=timeout)
        if screen is not None:
            self._last_screen = screen
            return screen
        return self._request_scrdump(timeout=timeout)

    def poll_screen(self) -> ScreenDump | None:
        return self._request_scrdump(timeout=self._poll_io_timeout())

    def _settle_after_baud_change(self, break_ack: bool) -> None:
        """Pause and read stray bytes without flushing in-flight DCOL replies."""
        time.sleep(0.15 if break_ack else 0.10)
        self._drain_input(duration=0.15)

    def _set_fast_read_timeout(self) -> None:
        if isinstance(self.transport, SerialTransport):
            self.transport.set_read_timeout(SerialTransport.CONNECT_TIMEOUT)

    def _set_normal_read_timeout(self) -> None:
        if isinstance(self.transport, SerialTransport):
            baud = self.info.operational_baud or self.transport.baudrate
            self.transport.set_read_timeout(SerialTransport.read_timeout_for_baud(baud))
        elif isinstance(self.transport, TcpTransport):
            self.transport.set_read_timeout(self._tcp_read_timeout())

    def _is_tcp(self) -> bool:
        return isinstance(self.transport, TcpTransport)

    def _poll_io_timeout(self) -> float:
        """End-to-end wait for one SCRDUMP response; scale with requested poll rate."""
        hz = self._poll_hz
        # Leave headroom within each poll interval (loop sleep + processing).
        budget = max(0.12, 0.92 / hz)
        if self._is_tcp():
            return min(0.9, budget)
        baud = self.info.operational_baud
        cap = 1.0
        if baud >= 115200:
            cap = 0.65
        elif baud >= 38400:
            cap = 0.85
        return min(cap, budget)

    def _connect_io_timeout(self) -> float:
        """Longer timeout while the link is still settling at connect."""
        if self._is_tcp():
            return 1.0
        baud = self.info.operational_baud
        if baud >= 115200:
            return 0.75
        if baud >= 38400:
            return 1.0
        return 1.25

    def _read_packets(self) -> list[DcolPacket]:
        packets = self.parser.extract_pending()
        chunk = self.transport.read()
        if chunk:
            self.bytes_rx += len(chunk)
            packets.extend(self.parser.feed(chunk))
        return packets

    def _check_aborted(self) -> None:
        if self._aborted:
            raise ConnectionAborted("Connection aborted")

    def _wait_scrdump_gap(self) -> None:
        elapsed = time.monotonic() - self._last_scrdump_sent_at
        if elapsed < self.MIN_SCRDUMP_GAP_S:
            time.sleep(self.MIN_SCRDUMP_GAP_S - elapsed)

    def _request_scrdump(
        self,
        timeout: float,
        *,
        collect_duplicate_replies: bool = False,
    ) -> ScreenDump | None:
        """Send at most one 0x82 request; wait >= 10 ms before the next send."""
        self._check_aborted()
        duplicate_quiet = 0.12 if collect_duplicate_replies else 0.0

        if self._scrdump_outstanding:
            self._last_scrdump_reply_count = 0
            screen = self._collect_screendump(
                timeout=timeout,
                duplicate_quiet=duplicate_quiet,
            )
            self._scrdump_outstanding = False
            self._log_scrdump_result(sent=False, screen=screen)
            if screen is None:
                raise TimeoutError(f"No response for packet type 0x{SCRDUMP:02X}")
            self._last_screen = screen
            return screen

        if not self._identity_ready:
            raise RuntimeError("Cannot send SCRDUMP before break/identity response")

        self._wait_scrdump_gap()
        self._last_scrdump_reply_count = 0
        self._write(build_scrdump_request())
        self._last_scrdump_sent_at = time.monotonic()
        self._scrdump_outstanding = True
        try:
            screen = self._collect_screendump(
                timeout=timeout,
                duplicate_quiet=duplicate_quiet,
            )
            self._log_scrdump_result(sent=True, screen=screen)
            if screen is None:
                raise TimeoutError(f"No response for packet type 0x{SCRDUMP:02X}")
            self._last_screen = screen
            return screen
        finally:
            self._scrdump_outstanding = False

    def _log_scrdump_result(self, *, sent: bool, screen: ScreenDump | None) -> None:
        if not self.debug:
            return
        action = "0x82 sent" if sent else "0x82 wait (outstanding)"
        valid = "yes" if screen is not None else "no"
        self._emit_debug(
            f"{action} -> {self._last_scrdump_reply_count} x 0x82 frame(s), "
            f"valid={valid}, rx={self.bytes_rx} tx={self.bytes_tx}"
        )

    def _poll_screen_once(
        self,
        timeout: float = 0.75,
        *,
        collect_duplicate_replies: bool = False,
    ) -> ScreenDump | None:
        return self._request_scrdump(
            timeout=timeout,
            collect_duplicate_replies=collect_duplicate_replies,
        )

    def _collect_screendump(
        self,
        timeout: float,
        duplicate_quiet: float = 0.0,
    ) -> ScreenDump | None:
        """Read until timeout; optionally wait for duplicate 0x82 replies to stop."""
        deadline = time.monotonic() + timeout
        last_valid: ScreenDump | None = None
        last_seen = 0.0
        reply_frames = 0

        while time.monotonic() < deadline:
            self._check_aborted()
            for packet in self._read_packets():
                if packet.packet_type != SCRDUMP:
                    continue
                reply_frames += 1
                try:
                    last_valid = parse_scrdump(packet.data)
                    last_seen = time.monotonic()
                except ValueError:
                    continue

            if (
                last_valid is not None
                and duplicate_quiet > 0
                and last_seen
                and (time.monotonic() - last_seen) >= duplicate_quiet
            ):
                break

            if last_valid is not None and duplicate_quiet <= 0:
                break

        if last_valid is None:
            self._last_scrdump_reply_count = reply_frames
            return None

        if duplicate_quiet > 0:
            tail = time.monotonic() + duplicate_quiet
            while time.monotonic() < tail:
                for packet in self._read_packets():
                    if packet.packet_type != SCRDUMP:
                        continue
                    reply_frames += 1
                    try:
                        last_valid = parse_scrdump(packet.data)
                    except ValueError:
                        continue

        self._last_scrdump_reply_count = reply_frames
        return last_valid

    def _drain_screendump_replies(self, duration: float) -> None:
        """Discard extra 0x82 replies already on the wire (not a serial flush)."""
        deadline = time.monotonic() + duration
        while time.monotonic() < deadline:
            self._read_packets()

    def _wait_for_breakret(self, timeout: float) -> DcolPacket:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self._check_aborted()
            chunk = self.transport.read()
            if not chunk:
                continue
            self.bytes_rx += len(chunk)
            for packet in self.parser.feed(chunk):
                if packet.packet_type == BREAKRET:
                    return packet
            if b"PRODUCT," in chunk:
                return DcolPacket(0, BREAKRET, extract_identity_bytes(chunk))
        raise TimeoutError("No BREAKRET (6Eh) response after break")

    def _wait_for_packet(self, packet_type: int, timeout: float) -> DcolPacket:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self._check_aborted()
            for packet in self._read_packets():
                if packet.packet_type == packet_type:
                    return packet
        raise TimeoutError(f"No response for packet type 0x{packet_type:02X}")
