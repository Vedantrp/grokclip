#!/usr/bin/env python3
"""Manage and reverse emergency/platform pauses and profile-edit quarantine in one command."""

from __future__ import annotations

import argparse
import datetime as dt
import json
from pathlib import Path

DEFAULT_PAUSE_PATH = Path(__file__).resolve().parent / "pause_state.json"


def load_state(path: Path) -> dict:
    if not path.exists():
        return {
            "global_paused": False,
            "global_reason": None,
            "platforms": {},
            "last_profile_edit_utc": None,
            "history": [],
        }
    return json.loads(path.read_text(encoding="utf-8"))


def save_state(path: Path, state: dict) -> None:
    path.write_text(json.dumps(state, indent=2), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Unpause (or inspect/set) publishing pause state.")
    parser.add_argument(
        "--platform",
        choices=["all", "instagram", "youtube"],
        default="all",
        help="Platform to unpause (default: all).",
    )
    parser.add_argument("--status", action="store_true", help="Print current pause state without modifying.")
    parser.add_argument("--pause-global", help="Set global emergency pause with reason.")
    parser.add_argument("--pause-24h", choices=["instagram", "youtube"], help="Pause one platform for 24 hours.")
    parser.add_argument("--record-profile-edit", action="store_true", help="Start 2-hour profile-edit quarantine now.")
    parser.add_argument("--pause-file", type=Path, default=DEFAULT_PAUSE_PATH)
    args = parser.parse_args()

    state = load_state(args.pause_file)
    now = dt.datetime.now(dt.timezone.utc)

    if args.status:
        print(json.dumps(state, indent=2))
        return

    if args.pause_global:
        state["global_paused"] = True
        state["global_reason"] = args.pause_global
        state.setdefault("history", []).append({"ts": now.isoformat(), "action": "pause_global", "reason": args.pause_global})
        save_state(args.pause_file, state)
        print(f"Global pause enabled: {args.pause_global}")
        return

    if args.pause_24h:
        until = (now + dt.timedelta(hours=24)).isoformat()
        state.setdefault("platforms", {})[args.pause_24h] = {
            "paused_until_utc": until,
            "reason": "2 consecutive stuck posts (24h pause)",
        }
        state.setdefault("history", []).append({"ts": now.isoformat(), "action": f"pause_24h_{args.pause_24h}", "until": until})
        save_state(args.pause_file, state)
        print(f"Paused {args.pause_24h} until {until}")
        return

    if args.record_profile_edit:
        state["last_profile_edit_utc"] = now.isoformat()
        state.setdefault("history", []).append({"ts": now.isoformat(), "action": "profile_edit_quarantine_2h"})
        save_state(args.pause_file, state)
        print(f"Recorded profile edit at {now.isoformat()}; 2h quarantine active.")
        return

    # Default action: unpause!
    if args.platform == "all":
        state["global_paused"] = False
        state["global_reason"] = None
        state["platforms"] = {}
    else:
        state.setdefault("platforms", {}).pop(args.platform, None)

    state.setdefault("history", []).append({"ts": now.isoformat(), "action": f"unpause_{args.platform}"})
    save_state(args.pause_file, state)
    print(f"Unpaused: {args.platform}")


if __name__ == "__main__":
    main()
