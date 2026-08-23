"""Break request/response (6Fh / 6Eh) and identity parsing."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from JCMBpan.protocol.packet import build_packet

BREAKREQ = 0x6F
BREAKRET = 0x6E

# Field names may include spaces (e.g. PORT STATUS).
_FIELD_RE = re.compile(r"([A-Z][A-Z0-9_ ]*?),([^;]*);")


@dataclass
class IdentityInfo:
    product: str = ""
    port_number: int = 0
    input_baud: int = 9600
    output_baud: int = 9600
    break_ack: bool = False
    port_status: str = ""
    version: str = ""
    comm_protocols: list[str] = field(default_factory=list)
    serial_number: str = ""
    name: str = ""
    eth_ip: str = ""
    wlan_ip: str = ""
    core_ver: str = ""
    raw_fields: dict[str, str] = field(default_factory=dict)
    raw_text: str = ""

    @property
    def supports_dcol(self) -> bool:
        return "DCOL" in self.comm_protocols

    @property
    def port_field_text(self) -> str:
        """Raw PORT field value from the break response (without the PORT, prefix)."""
        return self.raw_fields.get("PORT", "")

    @property
    def receiver_port_label(self) -> str:
        """Trimble PORT field port number (1=COM1, 2=COM2, …)."""
        if self.port_number > 0:
            return f"COM{self.port_number}"
        first = self.port_field_text.split(",")[0].strip() if self.port_field_text else ""
        if first.upper().startswith("COM"):
            return first.upper()
        if first.isdigit():
            return f"COM{first}"
        return ""


def build_breakreq(status: int = 0) -> bytes:
    return build_packet(BREAKREQ, b"", status)


def extract_identity_bytes(data: bytes) -> bytes:
    """Pull identity ASCII from a framed 6Eh payload or unparsed serial chunk."""
    if not data:
        return b""
    marker = b"PRODUCT,"
    idx = data.find(marker)
    if idx >= 0:
        data = data[idx:]
    end = data.rfind(b";")
    if end >= 0:
        data = data[: end + 1]
    return data


def extract_identity_text(data: bytes) -> str:
    return extract_identity_bytes(data).decode("ascii", errors="replace")


def parse_identity_payload(data: bytes) -> IdentityInfo:
    """Parse 6Eh data or raw identity ASCII (after break)."""
    text = extract_identity_text(data)
    info = IdentityInfo(raw_text=text)
    for match in _FIELD_RE.finditer(text):
        key, value = match.group(1).strip(), match.group(2)
        info.raw_fields[key] = value
        if key == "PRODUCT":
            info.product = value.strip()
        elif key == "PORT":
            _parse_port(value, info)
        elif key == "PORT STATUS":
            info.port_status = value.strip()
        elif key == "VERSION":
            info.version = value.strip()
        elif key == "COMM":
            info.comm_protocols = [p.strip() for p in value.split(",") if p.strip()]
        elif key == "SERIAL":
            info.serial_number = value.strip()
        elif key == "NAME":
            info.name = value.strip()
        elif key == "ETHIP":
            info.eth_ip = value.strip()
        elif key == "WLANIP":
            info.wlan_ip = value.strip()
        elif key == "CORE_VER":
            info.core_ver = value.strip()
    return info


def _parse_port(value: str, info: IdentityInfo) -> None:
    # PORT,port_num,input,output,8,1,N,T|F;
    parts = [p.strip() for p in value.split(",")]
    if not parts:
        return
    first = parts[0]
    if first.upper().startswith("COM") and len(first) > 3:
        try:
            info.port_number = int(first[3:])
        except ValueError:
            info.port_number = 0
    else:
        try:
            info.port_number = int(first)
        except ValueError:
            info.port_number = 0
    if len(parts) >= 6:
        info.input_baud = _parse_baud(parts[1])
        info.output_baud = _parse_baud(parts[2])
        info.break_ack = parts[-1].upper() == "T"


def _parse_baud(s: str) -> int:
    s = s.strip().lower().replace("k", "000")
    try:
        return int(s)
    except ValueError:
        return 9600
