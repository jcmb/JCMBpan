"""Key simulator (81h KEYSIM)."""

from __future__ import annotations

from JCMBpan.protocol.packet import build_packet

KEYSIM = 0x81

# Official Trimble 81h KEYSIM key IDs (4000SE / WinPan)
KEY_CLEAR = 0x7F  # CLEARKEY
KEY_ENTER = 0x0D  # ENTERKEY
KEY_CHOICE_1 = 0x41  # CHOICE1
KEY_CHOICE_2 = 0x42  # CHOICE2
KEY_CHOICE_3 = 0x43  # CHOICE3
KEY_CHOICE_4 = 0x44  # CHOICE4
KEY_SOFTKEY_1 = KEY_CHOICE_1
KEY_SOFTKEY_2 = KEY_CHOICE_2
KEY_SOFTKEY_3 = KEY_CHOICE_3
KEY_SOFTKEY_4 = KEY_CHOICE_4
KEY_POWER = 0x1B  # POWERKEY
KEY_RIGHT = 0x1C  # ARROWRTKEY
KEY_LEFT = 0x1D  # ARROWLTKEY
KEY_DATALOG = 0x1E  # DATALOGKEY
KEY_ZEROIZE = 0x1F  # ZEROIZEKEY (Koam receivers only)
KEY_UP = 0xFD  # ARROWUPKEY
KEY_DOWN = 0xFE  # ARROWDNKEY

KEY_DIGITS = {str(d): 0x30 + d for d in range(10)}

KEY_STATUS = 0x4C  # STATKEY
KEY_SESSION = 0x4A  # SESSKEY
KEY_SAT_INFO = 0x4B  # SATKEY
KEY_SURVEY = 0x4F  # SURVKEY
KEY_LOG_DATA = KEY_SURVEY
KEY_CONTROL = 0x4D  # CTRLKEY
KEY_ALPHA = 0x50  # ALPHAKEY
KEY_MODIFY = 0x4E  # MODIFYKEY

# Not listed in the official KEYSIM table — optional override via config
KEY_NEXT: int | None = None

SOFTKEY_IDS = (KEY_SOFTKEY_1, KEY_SOFTKEY_2, KEY_SOFTKEY_3, KEY_SOFTKEY_4)

KEY_LABELS: dict[int, str] = {
    KEY_CLEAR: "Clear",
    KEY_ENTER: "Enter",
    KEY_SOFTKEY_1: "Choice1",
    KEY_SOFTKEY_2: "Choice2",
    KEY_SOFTKEY_3: "Choice3",
    KEY_SOFTKEY_4: "Choice4",
    KEY_LEFT: "Left",
    KEY_RIGHT: "Right",
    KEY_POWER: "Power",
    KEY_DATALOG: "DataLog",
    KEY_ZEROIZE: "Zeroize",
    KEY_UP: "Up",
    KEY_DOWN: "Down",
    KEY_STATUS: "Status",
    KEY_SESSION: "Session",
    KEY_SAT_INFO: "SatInfo",
    KEY_SURVEY: "Survey",
    KEY_CONTROL: "Control",
    KEY_ALPHA: "Alpha",
    KEY_MODIFY: "Modify",
    **{v: k for k, v in KEY_DIGITS.items()},
}


def build_keysim(key_id: int, status: int = 0) -> bytes:
    return build_packet(KEYSIM, bytes([key_id]), status)


def key_id_for_digit(digit: str) -> int | None:
    return KEY_DIGITS.get(digit)
