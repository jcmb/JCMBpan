"""JCMBpan CLI entry point."""

from __future__ import annotations

import argparse
import sys


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="JCMBpan remote GNSS front panel")
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Log each 0x82 screen-dump request and reply-frame count",
    )
    parser.add_argument(
        "--web",
        action="store_true",
        help="Run the browser UI (remote access over HTTP/WebSocket)",
    )
    parser.add_argument(
        "--host",
        metavar="ADDR",
        help="Web bind address (default: config web_host or 0.0.0.0)",
    )
    parser.add_argument(
        "--port",
        type=int,
        metavar="PORT",
        help="Web port (default: config web_port or 7010)",
    )
    parser.add_argument(
        "--tcp-host",
        metavar="ADDR",
        help="Default receiver TCP host (saved to config)",
    )
    parser.add_argument(
        "--tcp-port",
        type=int,
        metavar="PORT",
        help="Default receiver TCP port (saved to config)",
    )
    parser.add_argument(
        "--connection-mode",
        choices=["serial", "tcp"],
        help="Default connection mode (saved to config)",
    )
    parser.add_argument(
        "--lock-tcp-defaults",
        action="store_true",
        help="Use config TCP host/port only; web UI cannot change them",
    )
    args = parser.parse_args(argv)

    from JCMBpan.config import apply_runtime_defaults

    apply_runtime_defaults(
        tcp_host=args.tcp_host,
        tcp_port=args.tcp_port,
        connection_mode=args.connection_mode,
        lock_tcp_defaults=True if args.lock_tcp_defaults else None,
        web_host=args.host if args.web else None,
        web_port=args.port if args.web else None,
    )

    if args.web:
        from JCMBpan.web.server import run_web

        run_web(host=args.host, port=args.port, debug=args.debug)
        return 0

    from JCMBpan.ui.main_window import run_app

    run_app(debug=args.debug)
    return 0


if __name__ == "__main__":
    sys.exit(main())
