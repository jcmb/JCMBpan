"""Tests for 6Eh identity parsing."""

from JCMBpan.protocol.breakreq import (
    extract_identity_bytes,
    extract_identity_text,
    parse_identity_payload,
)


SAMPLE = (
    b"PRODUCT,BD9xx;"
    b"PORT,1,38400,38400,8,1,N,F;"
    b"VERSION,4.70,12/20/12,,;"
    b"COMM,DCOL,NMEA;"
    b"SERIAL,1028014797;"
    b"NAME,BD920-W3G, 1028014797;"
    b"ETHIP,10.1.94.242;"
    b"CORE_VER,4.70;"
)


def test_parse_identity_fields():
    info = parse_identity_payload(SAMPLE)
    assert info.product == "BD9xx"
    assert info.port_number == 1
    assert info.receiver_port_label == "COM1"
    assert info.port_field_text == "1,38400,38400,8,1,N,F"
    assert info.input_baud == 38400
    assert info.output_baud == 38400
    assert info.break_ack is False
    assert info.supports_dcol
    assert info.serial_number == "1028014797"
    assert info.eth_ip == "10.1.94.242"
    assert "PRODUCT,BD9xx;" in info.raw_text


def test_break_ack_true():
    data = b"PORT,1,9600,9600,8,1,N,T;"
    info = parse_identity_payload(data)
    assert info.break_ack is True


def test_port_status_field():
    data = (
        b"PRODUCT,BD9xx;"
        b"PORT,2,115200,115200,8,1,N,F;"
        b"PORT STATUS,READY;"
    )
    info = parse_identity_payload(data)
    assert info.port_number == 2
    assert info.receiver_port_label == "COM2"
    assert info.port_status == "READY"


def test_port_com_label():
    data = b"PRODUCT,R12;PORT,COM3,9600,9600,8,1,N,F;"
    info = parse_identity_payload(data)
    assert info.port_number == 3
    assert info.receiver_port_label == "COM3"


def test_extract_identity_from_framed_chunk():
    framed = b"\x02\x00\x6e\x40" + SAMPLE + b"\x00\x03junk"
    text = extract_identity_text(framed)
    info = parse_identity_payload(framed)
    assert text.startswith("PRODUCT,BD9xx;")
    assert info.port_number == 1
    assert extract_identity_bytes(framed).startswith(b"PRODUCT,")
