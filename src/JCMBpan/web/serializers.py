"""JSON serializers for web API responses."""

from __future__ import annotations

from typing import Any

from JCMBpan.protocol.breakreq import IdentityInfo
from JCMBpan.protocol.scrdump import ScreenDump


def identity_to_dict(identity: IdentityInfo | None) -> dict[str, Any] | None:
    if identity is None:
        return None
    return {
        "product": identity.product,
        "version": identity.version,
        "serial_number": identity.serial_number,
        "comm_protocols": list(identity.comm_protocols),
        "supports_dcol": identity.supports_dcol,
        "receiver_port_label": identity.receiver_port_label,
        "port_field_text": identity.port_field_text,
        "raw_text": identity.raw_text,
        "operational_baud_hint": identity.output_baud or identity.input_baud,
    }


def screen_to_dict(screen: ScreenDump | None) -> dict[str, Any] | None:
    if screen is None:
        return None
    return {
        "lines": screen.lines(),
        "cursor_row": screen.cursor_row,
        "cursor_col": screen.cursor_col,
        "has_cursor": screen.has_cursor,
    }
