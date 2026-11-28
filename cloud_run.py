#!/usr/bin/env python3
"""Cloud runner for GitHub Actions (runs 24/7 even when local PC is shut down).

Responsibilities:
1. Run stuck-post health checks (stuck_check.py --apply).
2. Refresh analytics for live posts in scoreboard.csv using free platform APIs if configured.
3. Publish any APPROVED clip in publish_queue/ or approved_queue.json when its 05:00/18:00 IST slot is due
   (YouTube schedules ahead via publishAt; Instagram publishes within +/- 45 min of its IST slot).
4. Rebuild dashboard.html via dashboard_data.py.
"""

from __future__ import annotations

import csv
import datetime as dt
import json
import os
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

import free_post as fp

BASE_DIR = Path(__file__).resolve().parent
APPROVED_QUEUE_FILE = BASE_DIR / "approved_queue.json"
SCOREBOARD_PATH = BASE_DIR / "scoreboard.csv"
LEDGER_PATH = BASE_DIR / "publish_ledger.json"

IST_TZ = dt.timezone(dt.timedelta(hours=5, minutes=30))


def load_approved_queue() -> list[dict[str, Any]]:
    if not APPROVED_QUEUE_FILE.exists():
        return []
    return json.loads(APPROVED_QUEUE_FILE.read_text(encoding="utf-8"))


def save_approved_queue(items: list[dict[str, Any]]) -> None:
    APPROVED_QUEUE_FILE.write_text(json.dumps(items, indent=2), encoding="utf-8")


def already_submitted(ledger: dict[str, Any], post_id: str, platform: str) -> bool:
    return any(
        e.get("post_id") == post_id and e.get("platform") == platform
        for e in ledger.get("submissions", [])
    )


def refresh_youtube_stats(rows: list[dict[str, str]]) -> bool:
    """Update YouTube Shorts stats via yt-dlp public metadata (zero API quota cost)."""
    changed = False
    for r in rows:
        if "youtube" not in (r.get("platform") or "").lower():
            continue
        notes = r.get("notes") or ""
        url = None
        for tok in notes.split(";"):
            tok = tok.strip()
            if "youtube.com/" in tok or "youtu.be/" in tok:
                url = tok.split("=", 1)[-1].strip() if "=" in tok else tok
                break
        if not url:
            continue
        try:
            out = subprocess.check_output(
                ["yt-dlp", "--dump-json", "--no-download", "--no-warnings", url],
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=20,
            )
            d = json.loads(out.splitlines()[0])
            views = d.get("view_count")
            likes = d.get("like_count")
            comments = d.get("comment_count")
            if views is not None:
                r["views_24h"] = str(views)
                changed = True
            if likes is not None:
                r["likes"] = str(likes)
                changed = True
            if comments is not None:
                r["replies_or_comments"] = str(comments)
                changed = True
        except Exception:
            pass
    return changed


def refresh_instagram_stats(rows: list[dict[str, str]]) -> bool:
    """Update Instagram Reels stats via free Instagram Graph API if IG_ACCESS_TOKEN is set."""
    token = os.environ.get("IG_ACCESS_TOKEN", "").strip()
    if not token:
        return False
    changed = False
    for r in rows:
        if "instagram" not in (r.get("platform") or "").lower():
            continue
        media_id = None
        for tok in (r.get("notes") or "").split(";"):
            tok = tok.strip()
            if tok.startswith("ig_media_id="):
                media_id = tok.split("=", 1)[1].strip()
                break
        if not media_id:
            continue
        try:
            url = (
                f"https://graph.instagram.com/v22.0/{media_id}/insights"
                f"?metric=plays,likes,comments,shares,saved&access_token={urllib.parse.quote(token)}"
            )
            with urllib.request.urlopen(url, timeout=20) as resp:
                data = json.loads(resp.read().decode("utf-8")).get("data", [])
            metrics = {m["name"]: m["values"][0]["value"] for m in data if m.get("values")}
            if "plays" in metrics:
                r["views_24h"] = str(metrics["plays"])
                changed = True
            if "likes" in metrics:
                r["likes"] = str(metrics["likes"])
                changed = True
            if "shares" in metrics:
                r["reposts_or_shares"] = str(metrics["shares"])
                changed = True
            if "comments" in metrics:
                r["replies_or_comments"] = str(metrics["comments"])
                changed = True
            if "saved" in metrics:
                r["saves_or_bookmarks"] = str(metrics["saved"])
                changed = True
        except Exception:
            pass
    return changed


def run_analytics_refresh() -> None:
    if not SCOREBOARD_PATH.exists():
        return
    with SCOREBOARD_PATH.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        fieldnames = reader.fieldnames or []
        rows = list(reader)
    if not rows:
        return
    yt_changed = refresh_youtube_stats(rows)
    ig_changed = refresh_instagram_stats(rows)
    if yt_changed or ig_changed:
        with SCOREBOARD_PATH.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)
        print("Updated scoreboard.csv with latest platform stats.")


def run_scheduled_publishes(dry_run: bool = False) -> None:
    items = load_approved_queue()
    if not items:
        print("No items in approved_queue.json.")
        return

    now_utc = dt.datetime.now(dt.timezone.utc)
    ledger = fp.load_json(LEDGER_PATH, {"submissions": []})

    has_yt_creds = all(os.environ.get(k, "").strip() for k in ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN"))
    has_ig_creds = bool(os.environ.get("IG_ACCESS_TOKEN", "").strip())

    for item in items:
        if not item.get("approved"):
            continue
        post_id = item["post_id"]
        sched_dt = fp.parse_iso_dt(item["scheduled_time_ist"])
        video_path = BASE_DIR / item["video"]
        if not video_path.exists():
            print(f"Skipping {post_id}: video not found at {video_path}")
            continue

        # YouTube: can schedule ahead via publishAt if YT creds exist
        if "youtube" in item.get("platforms", []) and not already_submitted(ledger, post_id, "youtube"):
            if has_yt_creds or dry_run:
                cmd = [
                    sys.executable,
                    str(BASE_DIR / "free_post.py"),
                    "--mode",
                    "api",
                    "--post-id",
                    post_id,
                    "--video",
                    str(video_path),
                    "--caption",
                    item["caption"],
                    "--platforms",
                    "youtube",
                    "--scheduled-time",
                    item["scheduled_time_ist"],
                    "--yt-title",
                    item["yt_title"],
                ]
                if dry_run:
                    cmd.append("--dry-run")
                subprocess.run(cmd, check=False)
            else:
                print(f"{post_id} (youtube): waiting for YT_CLIENT_ID/SECRET/REFRESH_TOKEN secrets.")

        # Instagram: Graph API publishes immediately, so trigger within [-35m, +90m] of slot
        if "instagram" in item.get("platforms", []) and not already_submitted(ledger, post_id, "instagram"):
            diff_min = (now_utc - sched_dt).total_seconds() / 60.0
            in_window = -35.0 <= diff_min <= 90.0
            gh_repo = os.environ.get("GITHUB_REPOSITORY", "").strip()
            gh_ref = os.environ.get("GITHUB_REF_NAME", "main").strip() or "main"
            video_url = item.get("video_url") or (
                f"https://raw.githubusercontent.com/{gh_repo}/{gh_ref}/{item['video']}"
                if gh_repo
                else None
            )
            if (has_ig_creds and in_window) or dry_run:
                cmd = [
                    sys.executable,
                    str(BASE_DIR / "free_post.py"),
                    "--mode",
                    "api",
                    "--ig-login",
                    "instagram",
                    "--post-id",
                    post_id,
                    "--video",
                    str(video_path),
                    "--caption",
                    item["caption"],
                    "--platforms",
                    "instagram",
                    "--scheduled-time",
                    item["scheduled_time_ist"],
                    "--ig-first-comment",
                    item.get("ig_first_comment", ""),
                ]
                if video_url:
                    cmd.extend(["--video-url", video_url])
                if dry_run:
                    cmd.append("--dry-run")
                subprocess.run(cmd, check=False)
            elif not has_ig_creds:
                print(f"{post_id} (instagram): waiting for IG_ACCESS_TOKEN secret.")
            else:
                print(f"{post_id} (instagram): slot {item['scheduled_time_ist']} not in active window yet ({diff_min:.0f}m).")


def main() -> None:
    dry_run = "--dry-run" in sys.argv
    subprocess.run([sys.executable, str(BASE_DIR / "stuck_check.py"), "--apply"], check=True)
    run_analytics_refresh()
    run_scheduled_publishes(dry_run=dry_run)
    subprocess.run([sys.executable, str(BASE_DIR / "dashboard_data.py")], check=True)


if __name__ == "__main__":
    main()
