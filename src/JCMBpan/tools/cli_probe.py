"""Headless protocol probe for testing against hardware."""

from __future__ import annotations

import argparse
import sys
import time

from JCMBpan.protocol import keysim
from JCMBpan.session import ReceiverSession
from JCMBpan.transport.serial_transport import SerialTransport, list_serial_ports
from JCMBpan.transport.tcp_transport import TcpTransport


def _print_screen(session: ReceiverSession) -> None:
    screen = session.screen
    if not screen:
        print("(no screen)")
        return
    for i, line in enumerate(screen.lines()):
        print(f"{i + 1:1d}|{line}|")
    if screen.has_cursor:
        print(
            f"Cursor: row={screen.cursor_row + 1} col={screen.cursor_col + 1} "
            f"index={screen.cursor_index}"
        )
    else:
        print(f"Cursor: hidden index={screen.cursor_index}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="JCMBpan protocol probe")
    parser.add_argument("--list-ports", action="store_true", help="List serial ports and exit")
    conn = parser.add_mutually_exclusive_group(required=False)
    conn.add_argument("--serial", metavar="PORT", help="Serial device path")
    conn.add_argument("--tcp", metavar="HOST:PORT", help="TCP host:port")
    parser.add_argument("--poll", type=float, default=2.0, help="Poll interval seconds (0 = once)")
    parser.add_argument("--key", type=lambda s: int(s, 0), help="Send key ID after connect (e.g. 0x0D)")
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Log each 0x82 request and count of 0x82 reply frames (stderr)",
    )
    args = parser.parse_args(argv)

    if args.list_ports:
        for device, desc in list_serial_ports():
            print(f"{device}\t{desc}")
        return 0

    if not args.serial and not args.tcp:
        parser.error("one of --serial or --tcp is required (or use --list-ports)")

    if args.serial:
        transport = SerialTransport(args.serial)
        session = ReceiverSession(transport, debug=args.debug)
        print(f"Connecting serial {args.serial} …")
        identity = session.connect_serial()
    else:
        host, _, port_str = args.tcp.partition(":")
        port = int(port_str or "5017")
        transport = TcpTransport(host, port)
        session = ReceiverSession(transport, debug=args.debug)
        print(f"Connecting TCP {host}:{port} …")
        identity = session.connect_tcp()

    print(f"Product: {identity.product}")
    print(f"Version: {identity.version}")
    print(f"Serial:  {identity.serial_number}")
    print(f"COMM:    {identity.comm_protocols}")
    print(f"Baud:    {session.info.operational_baud}")
    if args.debug:
        print("Debug: logging 0x82 request/reply counts to stderr", file=sys.stderr)
    print("---")

    if args.key is not None:
        print(f"Sending key 0x{args.key:02X} …")
        session.send_key(args.key)

    if args.poll <= 0:
        _print_screen(session)
        session.disconnect()
        return 0

    try:
        while True:
            session.poll_screen()
            print("\033[2J\033[H", end="")
            _print_screen(session)
            time.sleep(args.poll)
    except KeyboardInterrupt:
        print("\nDisconnecting.")
        session.disconnect()
        return 0


if __name__ == "__main__":
    sys.exit(main())
