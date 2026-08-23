"""JCMBpan CLI entry point."""

from __future__ import annotations

import argparse
import sys

from JCMBpan.ui.main_window import run_app


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="JCMBpan remote GNSS front panel")
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Log each 0x82 screen-dump request and reply-frame count",
    )
    args = parser.parse_args(argv)
    run_app(debug=args.debug)
    return 0


if __name__ == "__main__":
    sys.exit(main())
