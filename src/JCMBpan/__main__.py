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
    args = parser.parse_args(argv)

    if args.web:
        from JCMBpan.web.server import run_web

        run_web(host=args.host, port=args.port, debug=args.debug)
        return 0

    from JCMBpan.ui.main_window import run_app

    run_app(debug=args.debug)
    return 0


if __name__ == "__main__":
    sys.exit(main())
