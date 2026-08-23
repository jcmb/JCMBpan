"""Tests for DCOL packet codec."""

from JCMBpan.protocol.packet import STX, ETX, PacketParser, build_packet, checksum


def test_checksum_empty_data():
    assert checksum(0, 0x82, 0, b"") == 0x82


def test_build_scrdump_request():
    pkt = build_packet(0x82, b"")
    assert pkt == bytes([STX, 0, 0x82, 0, 0x82, ETX])


def test_build_keysim_enter():
    pkt = build_packet(0x81, bytes([0x0D]))
    assert pkt[2] == 0x81
    assert pkt[4] == 0x0D


def test_parser_single_packet():
    raw = build_packet(0x6F, b"")
    parser = PacketParser()
    packets = parser.feed(raw)
    assert len(packets) == 1
    assert packets[0].packet_type == 0x6F
    assert packets[0].data == b""


def test_parser_streamed():
    raw = build_packet(0x82, b"x" * 0xA1)
    parser = PacketParser()
    p1 = parser.feed(raw[:10])
    assert p1 == []
    p2 = parser.feed(raw[10:])
    assert len(p2) == 1
    assert len(p2[0].data) == 0xA1


def test_parser_rejects_bad_checksum():
    raw = bytearray(build_packet(0x6F, b""))
    raw[-2] ^= 0xFF
    parser = PacketParser()
    assert parser.feed(bytes(raw)) == []


def test_parser_skips_nmea_then_dcol():
    nmea = b"$GPGGA,123519,4807.038,N,01131.000,E,1,08,0.9,545.4,M,46.9,M,,*47\r\n"
    dcol = build_packet(0x6F, b"")
    parser = PacketParser()
    packets = parser.feed(nmea + dcol)
    assert len(packets) == 1
    assert packets[0].packet_type == 0x6F


def test_parser_recovers_after_bad_frame():
    junk = bytes([0x00, 0xFF, 0x24, 0x47])
    bad = bytearray(build_packet(0x6F, b""))
    bad[-2] ^= 0xFF
    good = build_packet(0x82, b"")
    parser = PacketParser()
    packets = parser.feed(junk + bytes(bad) + good)
    assert len(packets) == 1
    assert packets[0].packet_type == 0x82


def test_parser_extract_pending():
    raw = build_packet(0x82, b"x" * 0xA1)
    parser = PacketParser()
    assert parser.feed(raw[:20]) == []
    assert parser.extract_pending() == []
    assert len(parser.feed(raw[20:])) == 1


def test_parser_skips_oversized_length():
    raw = bytes([STX, 0, 0x82, 255]) + b"x" * 20
    parser = PacketParser()
    assert parser.feed(raw) == []
    assert not parser._buf
