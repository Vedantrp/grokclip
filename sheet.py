#!/usr/bin/env python3
"""Build a timestamped contact sheet (default: 1 frame every 2 seconds) for scouting clips."""

import argparse
from pathlib import Path
from clip import make_contact_sheet


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate timestamped contact sheet for candidate clip scouting.")
    parser.add_argument("video", help="Input video file")
    parser.add_argument("output", nargs="?", help="Output image path (default: <video>.sheet.png)")
    parser.add_argument("--interval", type=float, default=2.0, help="Frame interval in seconds (default: 2.0)")
    parser.add_argument("--cols", type=int, default=4, help="Grid columns (default: 4)")
    args = parser.parse_args()

    vid = Path(args.video)
    out = Path(args.output) if args.output else vid.with_suffix(".sheet.png")
    make_contact_sheet(vid, out, interval=args.interval, cols=args.cols)
    print(f"Saved contact sheet: {out}")


if __name__ == "__main__":
    main()
