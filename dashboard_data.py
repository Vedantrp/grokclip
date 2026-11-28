#!/usr/bin/env python3
"""Rebuild the marked JSON data block inside dashboard.html from workspace tracking files."""

from __future__ import annotations

import csv
import datetime as dt
import json
import re
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent
SCOREBOARD_PATH = BASE_DIR / "scoreboard.csv"
LOG_PATH = BASE_DIR / "log.md"
LEARNING_PATH = BASE_DIR / "learning.md"
LEDGER_PATH = BASE_DIR / "publish_ledger.json"
PAUSE_PATH = BASE_DIR / "pause_state.json"
STUCK_PATH = BASE_DIR / "stuck_state.json"
DASHBOARD_HTML = BASE_DIR / "dashboard.html"

START_MARKER = "<!-- DASHBOARD_DATA_START -->"
END_MARKER = "<!-- DASHBOARD_DATA_END -->"


def _int(val: Any) -> int:
    s = str(val or "").strip()
    return int(s) if s.isdigit() else 0


def _float(val: Any) -> float:
    try:
        return float(str(val or "").strip())
    except ValueError:
        return 0.0


def best_views(row: dict[str, str]) -> int:
    for col in ("views_72h", "views_24h", "views_12h"):
        v = (row.get(col) or "").strip()
        if v.isdigit():
            return int(v)
    return 0


def parse_scoreboard() -> list[dict[str, Any]]:
    if not SCOREBOARD_PATH.exists():
        return []
    rows: list[dict[str, Any]] = []
    with SCOREBOARD_PATH.open("r", encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            views = best_views(r)
            likes = _int(r.get("likes"))
            shares = _int(r.get("reposts_or_shares"))
            comments = _int(r.get("replies_or_comments"))
            rows.append(
                {
                    "post_id": r.get("post_id", ""),
                    "date": r.get("date", ""),
                    "time": r.get("time", ""),
                    "platform": r.get("platform", ""),
                    "pillar": r.get("pillar", ""),
                    "format": r.get("format", ""),
                    "hook": r.get("hook", ""),
                    "length_sec": _float(r.get("length_sec")),
                    "credit": r.get("credit", ""),
                    "views_12h": _int(r.get("views_12h")),
                    "views_24h": _int(r.get("views_24h")),
                    "views_72h": _int(r.get("views_72h")),
                    "views": views,
                    "likes": likes,
                    "shares": shares,
                    "comments": comments,
                    "saves": _int(r.get("saves_or_bookmarks")),
                    "followers": _int(r.get("followers_at_read")),
                    "share_rate": round((shares / views) * 100, 2) if views > 0 else 0.0,
                    "like_rate": round((likes / views) * 100, 2) if views > 0 else 0.0,
                    "comment_rate": round((comments / views) * 100, 3) if views > 0 else 0.0,
                    "test_name": r.get("test_name", ""),
                    "notes": r.get("notes", ""),
                }
            )
    return rows


def parse_experiments() -> list[dict[str, str]]:
    if not LEARNING_PATH.exists():
        return []
    exps: list[dict[str, str]] = []
    for line in LEARNING_PATH.read_text(encoding="utf-8").splitlines():
        if line.strip().startswith("| **EXP-"):
            cols = [c.strip().strip("*") for c in line.strip().strip("|").split("|")]
            if len(cols) >= 6:
                exps.append(
                    {
                        "id": cols[0],
                        "status": cols[1],
                        "variable": cols[2],
                        "metric": cols[3],
                        "sample_size": cols[4],
                        "rule": cols[5],
                    }
                )
    return exps


def parse_queue_from_log() -> list[dict[str, str]]:
    if not LOG_PATH.exists():
        return []
    text = LOG_PATH.read_text(encoding="utf-8")
    sections = re.split(r"\n###\s+", text)
    queue: list[dict[str, str]] = []
    for sec in sections[1:]:
        header = sec.splitlines()[0].strip()
        if header.startswith("[POST_ID]"):
            continue
        post_id = header.split("—")[0].split("-")[0].strip()
        if not post_id.startswith("GTA-"):
            post_id = header.split()[0]
        approval = "UNKNOWN"
        slot = ""
        credit = ""
        hook = ""
        for ln in sec.splitlines():
            s = ln.strip()
            if s.startswith("- **Approval:**"):
                approval = s.split(":**", 1)[1].strip()
            elif s.startswith("- **Date / Time (IST):**"):
                slot = s.split(":**", 1)[1].strip()
            elif s.startswith("- **Credit:**"):
                credit = s.split(":**", 1)[1].strip()
            elif s.startswith("- **Hook Text:**"):
                hook = s.split(":**", 1)[1].strip()
        if "PENDING" in approval.upper() or "APPROVED" in approval.upper():
            queue.append(
                {
                    "post_id": post_id,
                    "title": header,
                    "slot": slot,
                    "approval": approval,
                    "credit": credit,
                    "hook": hook,
                }
            )
    return queue


def load_json_safe(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def build_insights(rows: list[dict[str, Any]], queue: list[dict[str, str]]) -> dict[str, list[str]]:
    working: list[str] = []
    not_working: list[str] = []
    if not rows:
        working.append(
            f"{len(queue)} initial test clips (GTA-001..GTA-003) cut, proof-framed, and dry-run verified."
        )
        not_working.append(
            "No live posts published yet — awaiting approval & Blotato API key/account IDs to begin data collection."
        )
        return {"working": working, "not_working": not_working}

    high_share = [r for r in rows if r["share_rate"] >= 1.0]
    if high_share:
        top = max(high_share, key=lambda x: x["share_rate"])
        working.append(
            f"{top['post_id']} ({top['platform']}) hit {top['share_rate']}% share rate ({top['views']} views)."
        )
    else:
        not_working.append("No post has reached the >= 1.0% share/send-rate target yet.")

    by_plat: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        by_plat.setdefault(r["platform"], []).append(r)
    for plat, items in by_plat.items():
        tot_v = sum(i["views"] for i in items)
        tot_s = sum(i["shares"] for i in items)
        rate = round((tot_s / tot_v) * 100, 2) if tot_v > 0 else 0.0
        working.append(f"{plat}: {len(items)} posts, {tot_v:,} total views, {rate}% share rate.")
        stuck = [i for i in items if i["views"] < 20]
        if stuck:
            not_working.append(f"{plat}: {len(stuck)} post(s) under 20 plays — check stuck-post log.")
    return {"working": working, "not_working": not_working}


def build_payload() -> dict[str, Any]:
    rows = parse_scoreboard()
    exps = parse_experiments()
    queue = parse_queue_from_log()
    ledger = load_json_safe(LEDGER_PATH, {"submissions": []})
    pause_state = load_json_safe(
        PAUSE_PATH,
        {"global_paused": False, "platforms": {}, "last_profile_edit_utc": None},
    )
    stuck_state = load_json_safe(STUCK_PATH, {"platforms": {}, "both_stuck_at_once": False, "actions": []})

    platforms_summary: dict[str, dict[str, Any]] = {}
    for plat_key, display in [("instagram", "Instagram Reels"), ("youtube", "YouTube Shorts")]:
        p_rows = [r for r in rows if plat_key in r["platform"].lower()]
        tot_views = sum(r["views"] for r in p_rows)
        tot_likes = sum(r["likes"] for r in p_rows)
        tot_shares = sum(r["shares"] for r in p_rows)
        tot_comments = sum(r["comments"] for r in p_rows)
        latest_followers = max((r["followers"] for r in p_rows), default=0)
        platforms_summary[plat_key] = {
            "label": display,
            "posts": len(p_rows),
            "total_views": tot_views,
            "followers": latest_followers,
            "share_rate": round((tot_shares / tot_views) * 100, 2) if tot_views else 0.0,
            "like_rate": round((tot_likes / tot_views) * 100, 2) if tot_views else 0.0,
            "comment_rate": round((tot_comments / tot_views) * 100, 3) if tot_views else 0.0,
        }

    # Views over time by date + platform
    by_date: dict[str, dict[str, int]] = {}
    for r in rows:
        d = r["date"] or "unknown"
        bucket = by_date.setdefault(d, {"instagram": 0, "youtube": 0})
        if "instagram" in r["platform"].lower():
            bucket["instagram"] += r["views"]
        elif "youtube" in r["platform"].lower():
            bucket["youtube"] += r["views"]
    views_over_time = [{"date": d, **vals} for d, vals in sorted(by_date.items())]

    top_clips = sorted(rows, key=lambda x: (x["share_rate"], x["views"]), reverse=True)[:5]

    dates_posted = sorted({r["date"] for r in rows if r["date"]})
    if dates_posted:
        first_d = dt.date.fromisoformat(dates_posted[0])
        days_active = max(1, (dt.date.today() - first_d).days + 1)
    else:
        days_active = 0

    ig_foll = platforms_summary["instagram"]["followers"]
    yt_subs = platforms_summary["youtube"]["followers"]
    monetization = {
        "phase": "Phase 1: Audience Only (Days 1-14)" if days_active < 14 else "Phase 2: Selective Monetization",
        "days_active": days_active,
        "audience_only_target_days": 14,
        "milestones": [
            {"name": "14-Day Audience-Only Window", "current": days_active, "target": 14, "unit": "days"},
            {"name": "Instagram Gifts", "current": ig_foll, "target": 500, "unit": "IG followers"},
            {"name": "YouTube Partner (Fan Funding)", "current": yt_subs, "target": 500, "unit": "YT subs"},
            {"name": "First Media Kit / Sponsors", "current": max(ig_foll, yt_subs), "target": 10000, "unit": "followers"},
        ],
    }

    ist = dt.timezone(dt.timedelta(hours=5, minutes=30))
    return {
        "generated_at_ist": dt.datetime.now(ist).strftime("%Y-%m-%d %H:%M IST"),
        "page": {
            "niche": "GTA 6 Funny Moments",
            "platforms": ["Instagram Reels", "YouTube Shorts"],
            "timezone": "IST (UTC+05:30) — 05:00 & 18:00 Daily",
            "scheduler": "100% Free (free_post.py: YT/IG Official APIs or Native Studio)",
        },
        "platforms": platforms_summary,
        "views_over_time": views_over_time,
        "clips": rows,
        "top_clips": top_clips,
        "insights": build_insights(rows, queue),
        "experiments": exps,
        "queue": queue,
        "scheduled_ledger_count": len(ledger.get("submissions", [])),
        "pause_state": pause_state,
        "stuck_state": stuck_state,
        "monetization": monetization,
    }


def update_dashboard() -> None:
    if not DASHBOARD_HTML.exists():
        raise FileNotFoundError(f"Dashboard HTML not found: {DASHBOARD_HTML}")
    html = DASHBOARD_HTML.read_text(encoding="utf-8")
    if START_MARKER not in html or END_MARKER not in html:
        raise ValueError("Dashboard HTML missing DASHBOARD_DATA markers.")

    payload = build_payload()
    block = (
        f"{START_MARKER}\n"
        f'<script id="dashboard-data" type="application/json">\n'
        f"{json.dumps(payload, indent=2)}\n"
        f"</script>\n"
        f"{END_MARKER}"
    )
    pattern = re.compile(
        re.escape(START_MARKER) + r".*?" + re.escape(END_MARKER),
        flags=re.DOTALL,
    )
    updated = pattern.sub(lambda _: block, html, count=1)
    DASHBOARD_HTML.write_text(updated, encoding="utf-8")
    print(f"Updated {DASHBOARD_HTML} ({payload['generated_at_ist']})")


if __name__ == "__main__":
    update_dashboard()
