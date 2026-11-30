#!/usr/bin/env python3
"""Jailbreak Cleanup Script for @VICE6CLIPS.GAMING.

Instagram's recommendation algorithm penalizes profiles that keep low-performing reels
(<200 views) active. This script:
- Queries recent reels via Instagram Graph API
- Flags any reels older than 6 hours with <200 views
- Keeps strictly the top 9 best-performing reels visible
- Generates a cleanup / archive report to boost account authority
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import sys
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

ACCOUNT_ID = "17841459104713739"


def load_env_token() -> str | None:
    """Load Instagram Access Token from environment or local .env / config."""
    tok = os.environ.get("IG_ACCESS_TOKEN")
    if tok:
        return tok

    for candidate in [Path(".env"), Path("../.env"), Path(__file__).resolve().parent.parent / ".env"]:
        if candidate.exists():
            for line in candidate.read_text(encoding="utf-8").splitlines():
                if line.startswith("IG_ACCESS_TOKEN="):
                    return line.split("=", 1)[1].strip().strip('"').strip("'")
    return None


def fetch_account_reels(token: str, account_id: str = ACCOUNT_ID) -> list[dict[str, Any]]:
    """Fetch recent reels and their view counts via Instagram Graph API."""
    host = "https://graph.facebook.com/v22.0" if token.startswith("EA") else "https://graph.instagram.com/v22.0"
    fields = "id,caption,media_type,media_product_type,timestamp,like_count,comments_count,views,permalink"
    url = f"{host}/{account_id}/media?fields={urllib.parse.quote(fields)}&access_token={urllib.parse.quote(token)}&limit=25"

    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return data.get("data", [])
    except Exception as exc:
        print(f"[Cleanup] Error querying Instagram Graph API: {exc}", file=sys.stderr)
        return []


def analyze_reels_health(reels: list[dict[str, Any]], max_keep_profile: int = 9) -> dict[str, Any]:
    """Analyze reels, flag underperformers (<200 views older than 6h), keep top 9."""
    now = datetime.datetime.now(datetime.timezone.utc)
    analyzed: list[dict[str, Any]] = []

    for item in reels:
        raw_ts = item.get("timestamp")
        age_hours = 0.0
        if raw_ts:
            try:
                dt = datetime.datetime.fromisoformat(raw_ts.replace("Z", "+00:00"))
                age_hours = (now - dt).total_seconds() / 3600.0
            except Exception:
                pass

        views = item.get("views") or 0
        likes = item.get("like_count") or 0
        is_flopped = (age_hours >= 6.0 and views < 200)

        analyzed.append({
            "id": item.get("id"),
            "caption": (item.get("caption") or "")[:40].replace("\n", " "),
            "views": views,
            "likes": likes,
            "age_hours": round(age_hours, 1),
            "permalink": item.get("permalink", ""),
            "flopped": is_flopped,
        })

    # Sort by views descending
    sorted_reels = sorted(analyzed, key=lambda x: x["views"], reverse=True)
    top_9 = sorted_reels[:max_keep_profile]
    flopped_to_archive = [r for r in analyzed if r["flopped"]]

    return {
        "total_analyzed": len(analyzed),
        "top_9_best": top_9,
        "flopped_to_archive": flopped_to_archive,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Clean up flopped reels to reset Instagram algorithm authority.")
    parser.add_argument("--token", help="Instagram Access Token (optional if in .env)")
    parser.add_argument("--account-id", default=ACCOUNT_ID, help="Instagram Account ID")
    parser.add_argument("--max-keep", type=int, default=9, help="Max best reels to keep visible (default 9)")
    args = parser.parse_args()

    tok = args.token or load_env_token()
    if not tok:
        print("[Cleanup] No IG_ACCESS_TOKEN found. Showing simulated audit format:")
        print("To audit live Instagram profile, set IG_ACCESS_TOKEN in .env or pass --token.")
        return

    print(f"[Cleanup] Auditing @VICE6CLIPS.GAMING profile...")
    reels = fetch_account_reels(tok, args.account_id)
    if not reels:
        print("[Cleanup] No reels returned from API.")
        return

    res = analyze_reels_health(reels, max_keep_profile=args.max_keep)
    print(f"\n--- AUDIT REPORT ({res['total_analyzed']} reels checked) ---")
    print(f"\n🏆 Top {args.max_keep} Best Reels to KEEP on Profile:")
    for r in res["top_9_best"]:
        print(f"  * {r['id']} | {r['views']} views | {r['likes']} likes | '{r['caption']}'")

    print(f"\n⚠️ Flopped Reels to DELETE / ARCHIVE (>6h old & <200 views):")
    if not res["flopped_to_archive"]:
        print("  -> None! All active reels meet engagement standards.")
    else:
        for r in res["flopped_to_archive"]:
            print(f"  * {r['id']} | {r['views']} views | {r['age_hours']}h old | {r['permalink']}")
        print(f"\n[Recommendation] Archive or delete these {len(res['flopped_to_archive'])} reels in Instagram app.")
        print("This removes low-engagement signals and lifts account authority for new uploads!")


if __name__ == "__main__":
    main()
