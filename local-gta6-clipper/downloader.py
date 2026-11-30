#!/usr/bin/env python3
"""YouTube Downloader for Local GTA 6 Viral Clipper using yt-dlp.

Downloads fresh GTA 6 videos / clips directly from YouTube into /raw/ for processing.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

import yt_dlp

BASE_DIR = Path(__file__).resolve().parent
RAW_DIR = BASE_DIR / "raw"


def download_youtube_video(url_or_query: str, max_duration: int = 300) -> Path | None:
    """Download a video by YouTube URL or search query using yt-dlp."""
    RAW_DIR.mkdir(parents=True, exist_ok=True)

    is_search = not (url_or_query.startswith("http://") or url_or_query.startswith("https://"))
    target = f"ytsearch1:{url_or_query}" if is_search else url_or_query

    out_template = str(RAW_DIR / "%(id)s.%(ext)s")

    ydl_opts: dict[str, Any] = {
        "format": "bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/best[height<=1080][ext=mp4]/best",
        "outtmpl": out_template,
        "merge_output_format": "mp4",
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "max_filesize": 150 * 1024 * 1024,  # 150 MB max
    }

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(target, download=True)
            if "entries" in info:
                entry = info["entries"][0]
            else:
                entry = info

            dur = entry.get("duration") or 0
            if dur > max_duration:
                print(f"[Downloader] Skipping video (duration {dur}s > {max_duration}s limit)")
                return None

            video_id = entry.get("id")
            downloaded = RAW_DIR / f"{video_id}.mp4"
            if downloaded.exists():
                print(f"[Downloader] Successfully downloaded: {downloaded} ({dur}s)")
                return downloaded
            # Search for any file matching video_id
            for f in RAW_DIR.glob(f"*{video_id}*.mp4"):
                return f
    except Exception as exc:
        print(f"[Downloader] Error downloading {url_or_query}: {exc}", file=sys.stderr)
        return None
    return None


def main() -> None:
    parser = argparse.ArgumentParser(description="Download GTA 6 YouTube videos to /raw/.")
    parser.add_argument("query", help="YouTube URL or search query (e.g. 'gta 6 speedrun fail')")
    parser.add_argument("--max-duration", type=int, default=300, help="Max duration in seconds (default 300)")
    args = parser.parse_args()

    res = download_youtube_video(args.query, max_duration=args.max_duration)
    if res:
        print(f"Downloaded to: {res}")
    else:
        sys.exit(1)


if __name__ == "__main__":
    main()
