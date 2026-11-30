#!/usr/bin/env python3
"""Cloud runner for GitHub Actions (runs every 2 hours even when local PC is shut down).

Executes the full 12-step CEO loop from the guide:
1. ANALYZE (sync newly-live ledger posts + refresh YT/IG stats + follower counts)
2. HEALTH CHECK (stuck_check.py --apply)
3. LEARN (one research question via GEMINI_API_KEY, if set)
4-7. SCOUT, VERIFY, CUT, QA (auto-cut & queue next slot via GEMINI_API_KEY + clip.py, if set)
8. SCHEDULE (free_post.py --mode api: 1 clip/platform inside 05:00 & 18:00 IST windows)
9-10. STRATEGIZE & DASHBOARD (dashboard_data.py)
11. CLEAN UP (remove published MP4s/QA >24h old)
12. UPDATE ME (reports/latest_run.md & GITHUB_STEP_SUMMARY)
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

import cloud_ceo as ceo
import free_post as fp

BASE_DIR = Path(__file__).resolve().parent
APPROVED_QUEUE_FILE = BASE_DIR / "approved_queue.json"
SCOREBOARD_PATH = BASE_DIR / "scoreboard.csv"
LEDGER_PATH = BASE_DIR / "publish_ledger.json"
STUCK_STATE_PATH = BASE_DIR / "stuck_state.json"


def load_approved_queue() -> list[dict[str, Any]]:
    if not APPROVED_QUEUE_FILE.exists():
        return []
    return json.loads(APPROVED_QUEUE_FILE.read_text(encoding="utf-8"))


def already_submitted(ledger: dict[str, Any], post_id: str, platform: str) -> bool:
    return any(
        e.get("post_id") == post_id and e.get("platform") == platform
        for e in ledger.get("submissions", [])
    )


def refresh_youtube_stats(rows: list[dict[str, str]]) -> bool:
    changed = False
    for r in rows:
        if "youtube" not in (r.get("platform") or "").lower():
            continue
        url = None
        for tok in (r.get("notes") or "").split(";"):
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
            if d.get("view_count") is not None:
                r["views_24h"] = str(d["view_count"])
                changed = True
            if d.get("like_count") is not None:
                r["likes"] = str(d["like_count"])
                changed = True
            if d.get("comment_count") is not None:
                r["replies_or_comments"] = str(d["comment_count"])
                changed = True
        except Exception:
            pass
    return changed


def refresh_instagram_stats(rows: list[dict[str, str]]) -> bool:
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
            ig_host = "https://graph.facebook.com/v22.0" if token.startswith("EA") else "https://graph.instagram.com/v22.0"
            url = (
                f"{ig_host}/{media_id}/insights"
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


def run_scheduled_publishes(
    dry_run: bool = False,
    now_utc: dt.datetime | None = None,
    force_post: str | None = None,
) -> list[str]:
    """Upload at most 1 clip per platform only when its 05:00 or 18:00 IST slot is in window, or if forced."""
    items = load_approved_queue()
    if not items:
        print("No items in approved_queue.json.")
        return []

    now_utc = now_utc or dt.datetime.now(dt.timezone.utc)
    ledger = fp.load_json(LEDGER_PATH, {"submissions": []})

    force_target_id: str | None = None
    force_target_plat: str | None = None
    if force_post:
        if ":" in force_post:
            force_target_id, force_target_plat = force_post.split(":", 1)
        else:
            force_target_id = force_post

    has_yt_creds = all(os.environ.get(k, "").strip() for k in ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN"))
    has_ig_creds = bool(os.environ.get("IG_ACCESS_TOKEN", "").strip())
    published_platforms_this_run: set[str] = set()
    triggered: list[str] = []

    for item in items:
        if not item.get("approved"):
            continue
        post_id = item["post_id"]
        sched_dt = fp.parse_iso_dt(item["scheduled_time_ist"])
        diff_min = (now_utc - sched_dt).total_seconds() / 60.0
        in_window = -60.0 <= diff_min <= 120.0

        is_force_match = (force_target_id == post_id)

        video_path = BASE_DIR / item["video"]
        if not video_path.exists():
            print(f"Skipping {post_id}: video not found at {video_path}")
            continue

        # --- YOUTUBE ---
        yt_forced = is_force_match and (force_target_plat in (None, "", "youtube"))
        if (
            "youtube" in item.get("platforms", [])
            and (yt_forced or "youtube" not in published_platforms_this_run)
            and not already_submitted(ledger, post_id, "youtube")
        ):
            if not in_window and not yt_forced:
                print(f"{post_id} (youtube): slot {item['scheduled_time_ist']} not in active window ({diff_min:.0f}m).")
            elif has_yt_creds or dry_run:
                cmd = [
                    sys.executable, str(BASE_DIR / "free_post.py"),
                    "--mode", "api", "--post-id", post_id, "--video", str(video_path),
                    "--caption", item["caption"], "--platforms", "youtube",
                    "--scheduled-time", item["scheduled_time_ist"], "--yt-title", item["yt_title"],
                ]
                if yt_forced:
                    cmd.append("--ignore-spacing")
                if dry_run:
                    cmd.append("--dry-run")
                proc = subprocess.run(cmd)
                if proc.returncode == 0:
                    published_platforms_this_run.add("youtube")
                    triggered.append(f"{post_id}:youtube")
            else:
                print(f"{post_id} (youtube): waiting for YT_CLIENT_ID/SECRET/REFRESH_TOKEN secrets.")

        # --- INSTAGRAM ---
        ig_forced = is_force_match and (force_target_plat in (None, "", "instagram"))
        if (
            "instagram" in item.get("platforms", [])
            and (ig_forced or "instagram" not in published_platforms_this_run)
            and not already_submitted(ledger, post_id, "instagram")
        ):
            gh_repo = os.environ.get("GITHUB_REPOSITORY", "").strip()
            gh_ref = os.environ.get("GITHUB_REF_NAME", "main").strip() or "main"
            video_url = item.get("video_url") or (
                f"https://raw.githubusercontent.com/{gh_repo}/{gh_ref}/{item['video']}"
                if gh_repo
                else None
            )
            if not in_window and not ig_forced:
                print(f"{post_id} (instagram): slot {item['scheduled_time_ist']} not in active window ({diff_min:.0f}m).")
            elif has_ig_creds or dry_run:
                cmd = [
                    sys.executable, str(BASE_DIR / "free_post.py"),
                    "--mode", "api", "--ig-login", "instagram", "--post-id", post_id,
                    "--video", str(video_path), "--caption", item["caption"],
                    "--platforms", "instagram", "--scheduled-time", item["scheduled_time_ist"],
                    "--ig-first-comment", item.get("ig_first_comment", ""),
                ]
                if video_url:
                    cmd.extend(["--video-url", video_url])
                if ig_forced:
                    cmd.append("--ignore-spacing")
                if dry_run:
                    cmd.append("--dry-run")
                proc = subprocess.run(cmd)
                if proc.returncode == 0:
                    published_platforms_this_run.add("instagram")
                    triggered.append(f"{post_id}:instagram")
            else:
                print(f"{post_id} (instagram): waiting for IG_ACCESS_TOKEN secret.")

    return triggered


def main() -> None:
    dry_run = "--dry-run" in sys.argv
    force_post: str | None = None
    for arg in sys.argv[1:]:
        if arg.startswith("--force-post="):
            force_post = arg.split("=", 1)[1].strip()
        elif arg == "--force-post":
            idx = sys.argv.index(arg)
            if idx + 1 < len(sys.argv):
                force_post = sys.argv[idx + 1].strip()

    # 1. ANALYZE
    synced_rows = ceo.sync_ledger_to_scoreboard()
    run_analytics_refresh()
    ceo.update_followers_in_scoreboard(ceo.fetch_channel_followers())

    # 2. HEALTH CHECK
    subprocess.run([sys.executable, str(BASE_DIR / "stuck_check.py"), "--apply"], check=True)
    stuck_report = fp.load_json(STUCK_STATE_PATH, {"actions": [], "both_stuck_at_once": False})

    # 8. SCHEDULE (05:00 & 18:00 IST slot windows, or on-demand force-post)
    published = run_scheduled_publishes(dry_run=dry_run, force_post=force_post)

    # 3. LEARN & 4-7. SCOUT / VERIFY / CUT / QA (requires GEMINI_API_KEY)
    learned_q = None
    if not dry_run:
        try:
            learned_q = ceo.run_learn_step()
        except Exception as exc:
            print(f"Learn step warning: {exc}")

    queued_msg = None
    if not dry_run:
        try:
            queued_msg = ceo.scout_verify_cut_one()
        except Exception as exc:
            print(f"Scout step warning: {exc}")

    # 10. DASHBOARD
    subprocess.run([sys.executable, str(BASE_DIR / "dashboard_data.py")], check=True)

    # 11. CLEAN UP
    cleaned = [] if dry_run else ceo.cleanup_published_media()

    # 12. UPDATE ME
    if not dry_run:
        ceo.write_run_report(synced_rows, learned_q, queued_msg, published, cleaned, stuck_report)


if __name__ == "__main__":
    main()
