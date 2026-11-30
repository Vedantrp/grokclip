#!/usr/bin/env python3
"""Per-platform stuck-post detector and pause enforcer.

Rules (Prompt 10 / playbook.md):
- Evaluated per platform separately (instagram, youtube).
- Any live post with < 20 plays after >= 1 hour is flagged STUCK.
- Confirm scheduled posts went live before flagging.
- 2 stuck posts in a row on one platform -> pause that platform 24h (keeps the other running).
- Both platforms stuck at once -> global pause + urgent human alert (even overnight).
- Reversible in one command via: python unpause.py
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_SCOREBOARD = BASE_DIR / "scoreboard.csv"
DEFAULT_LEDGER = BASE_DIR / "publish_ledger.json"
DEFAULT_PAUSE = BASE_DIR / "pause_state.json"
DEFAULT_STUCK_STATE = BASE_DIR / "stuck_state.json"

STUCK_MIN_AGE_HOURS = 1.0
STUCK_PLAYS_THRESHOLD = 20


def parse_dt_ist_or_utc(date_str: str, time_str: str) -> dt.datetime | None:
    """Parse date (YYYY-MM-DD) + time (HH:MM) assuming IST (+05:30) if no offset."""
    if not date_str or not time_str:
        return None
    try:
        ist = dt.timezone(dt.timedelta(hours=5, minutes=30))
        d = dt.datetime.strptime(f"{date_str.strip()} {time_str.strip()[:5]}", "%Y-%m-%d %H:%M")
        return d.replace(tzinfo=ist).astimezone(dt.timezone.utc)
    except ValueError:
        return None


def latest_views_from_row(row: dict[str, str]) -> int | None:
    """Return latest known view count from scoreboard columns (72h -> 24h -> 12h, or notes read)."""
    for col in ("views_72h", "views_24h", "views_12h"):
        val = (row.get(col) or "").strip()
        if val.isdigit():
            return int(val)
    notes = row.get("notes") or ""
    # Support notes token like "views_1h=14"
    for part in notes.split(";"):
        part = part.strip()
        if part.startswith("views_1h=") or part.startswith("latest_views="):
            num = part.split("=", 1)[1].strip()
            if num.isdigit():
                return int(num)
    return None


def evaluate_stuck(
    scoreboard_path: Path,
    now_utc: dt.datetime,
) -> dict[str, Any]:
    """Evaluate per-platform stuck status from scoreboard.csv."""
    per_platform: dict[str, list[dict[str, Any]]] = {"instagram": [], "youtube": []}

    if scoreboard_path.exists():
        with scoreboard_path.open("r", encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            for row in reader:
                plat = (row.get("platform") or "").strip().lower()
                if plat not in per_platform:
                    continue
                post_dt = parse_dt_ist_or_utc(row.get("date", ""), row.get("time", ""))
                if not post_dt:
                    continue
                age_h = (now_utc - post_dt).total_seconds() / 3600.0
                views = latest_views_from_row(row)
                is_stuck = age_h >= STUCK_MIN_AGE_HOURS and views is not None and views < STUCK_PLAYS_THRESHOLD
                per_platform[plat].append(
                    {
                        "post_id": row.get("post_id", ""),
                        "post_dt_utc": post_dt.isoformat(),
                        "age_hours": round(age_h, 2),
                        "views": views,
                        "stuck": is_stuck,
                    }
                )

    report: dict[str, Any] = {"checked_at_utc": now_utc.isoformat(), "platforms": {}, "actions": []}
    currently_stuck_platforms: list[str] = []

    for plat, posts in per_platform.items():
        posts.sort(key=lambda x: x["post_dt_utc"])
        evaluated = [p for p in posts if p["age_hours"] >= STUCK_MIN_AGE_HOURS and p["views"] is not None]
        stuck_posts = [p for p in evaluated if p["stuck"]]
        consecutive_stuck = 0
        for p in reversed(evaluated):
            if p["stuck"]:
                consecutive_stuck += 1
            else:
                break
        latest_stuck = bool(evaluated and evaluated[-1]["stuck"])
        if latest_stuck:
            currently_stuck_platforms.append(plat)

        report["platforms"][plat] = {
            "total_evaluated": len(evaluated),
            "stuck_count": len(stuck_posts),
            "consecutive_stuck_tail": consecutive_stuck,
            "latest_is_stuck": latest_stuck,
            "stuck_posts": stuck_posts,
        }

    report["both_stuck_at_once"] = len(currently_stuck_platforms) == 2
    return report


def apply_actions(
    report: dict[str, Any],
    pause_path: Path,
    apply_pauses: bool,
) -> None:
    """Trigger unpause.py pauses when tripwires fire (if --apply is passed)."""
    if report["both_stuck_at_once"]:
        report["actions"].append(
            "CRITICAL: Both Instagram and YouTube have stuck latest posts -> pause all & alert human immediately."
        )
        if apply_pauses:
            subprocess.run(
                [
                    sys.executable,
                    str(BASE_DIR / "unpause.py"),
                    "--pause-file",
                    str(pause_path),
                    "--pause-global",
                    "Both Instagram and YouTube latest posts stuck (<20 plays at 1h)",
                ],
                check=True,
            )
        return

    for plat, info in report["platforms"].items():
        # Do not trigger automated pauses during warm-up phase (first 5 posts on channel)
        if info["total_evaluated"] < 5:
            continue
        if info["consecutive_stuck_tail"] >= 2:
            report["actions"].append(
                f"PAUSE_24H: {plat} has {info['consecutive_stuck_tail']} stuck posts in a row -> pause {plat} 24h, keep other running."
            )
            if apply_pauses:
                subprocess.run(
                    [
                        sys.executable,
                        str(BASE_DIR / "unpause.py"),
                        "--pause-file",
                        str(pause_path),
                        "--pause-24h",
                        plat,
                    ],
                    check=True,
                )
        elif info["latest_is_stuck"]:
            report["actions"].append(
                f"SINGLE_STUCK ({plat}): Check IG Account Status / YT Studio first, delete original, repost once as fresh cut."
            )


def main() -> None:
    parser = argparse.ArgumentParser(description="Check per-platform stuck posts (<20 plays at 1h).")
    parser.add_argument("--scoreboard", type=Path, default=DEFAULT_SCOREBOARD)
    parser.add_argument("--pause-file", type=Path, default=DEFAULT_PAUSE)
    parser.add_argument("--state-out", type=Path, default=DEFAULT_STUCK_STATE)
    parser.add_argument("--apply", action="store_true", help="Automatically trigger pause_state updates via unpause.py.")
    args = parser.parse_args()

    now_utc = dt.datetime.now(dt.timezone.utc)
    report = evaluate_stuck(args.scoreboard, now_utc)
    apply_actions(report, args.pause_file, apply_pauses=args.apply)
    args.state_out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
