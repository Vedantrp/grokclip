#!/usr/bin/env python3
"""Safe Blotato v2 publisher for Instagram Reels and YouTube Shorts.

Guardrails enforced before any upload or network call:
- Hard-coded & asserted ALLOWED_ACCOUNT_IDS (only your clip accounts can post)
- Persistent ledger (publish_ledger.json) preventing duplicate submissions
- Caption & title linter:
  * Requires a Credit: line
  * Rejects > 5 hashtags
  * Rejects em dashes (\u2014)
  * Rejects the word "official"
  * Rejects leak / datamine / early-play / early access / free copy / giveaway terms
  * Rejects captions ending with '?' (put debate questions in --ig-first-comment)
  * Rejects repeating an identical caption within 7 days
- Enforces pause_state.json (platform pause, global pause, 2h profile-edit quarantine)
- Enforces >= 2.5h spacing between posts per platform
- Marks YouTube Shorts containsSyntheticMedia=false (real gameplay, not AI-generated)
- Supports --scheduled-time, --ig-first-comment, --cover-frame, --yt-title, --dry-run
- Reads BLOTATO_API_KEY from environment variables and NEVER prints it
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import mimetypes
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

BLOTATO_BASE = "https://backend.blotato.com/v2"

# Hard-coded allowed clip accounts ONLY. Replace placeholders with your exact Blotato IDs.
ALLOWED_ACCOUNT_IDS: dict[str, str] = {
    "instagram": "REPLACE_WITH_IG_ACCOUNT_ID",
    "youtube": "REPLACE_WITH_YT_ACCOUNT_ID",
}

DEFAULT_LEDGER_PATH = Path(__file__).resolve().parent / "publish_ledger.json"
DEFAULT_PAUSE_PATH = Path(__file__).resolve().parent / "pause_state.json"

BANNED_WORDS_RE = re.compile(
    r"\b(official|leak|leaked|leaks|datamine|datamines|early[\s\-]?play|early[\s\-]?access|free[\s\-]?copy|giveaway|pirated)\b",
    flags=re.IGNORECASE,
)
HASHTAG_RE = re.compile(r"#\w+")
CREDIT_RE = re.compile(r"(?:^|\n)\s*Credit:\s*@\S+", flags=re.IGNORECASE)

MIN_SPACING_HOURS = 2.5
QUARANTINE_HOURS = 2.0
CAPTION_REPEAT_DAYS = 7


def _now_utc() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def parse_iso_dt(value: str) -> dt.datetime:
    """Parse ISO-8601 datetime string (requires timezone offset or 'Z')."""
    norm = value.strip()
    if norm.endswith("Z"):
        norm = norm[:-1] + "+00:00"
    parsed = dt.datetime.fromisoformat(norm)
    if parsed.tzinfo is None:
        raise ValueError(
            f"Timestamp {value!r} must include a timezone offset (e.g. +05:30 or Z)."
        )
    return parsed.astimezone(dt.timezone.utc)


def sha256_file(path: Path) -> str:
    """Compute SHA-256 hex digest of a file for deduplication."""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def validate_text_rules(
    caption: str,
    yt_title: str | None,
    ig_first_comment: str | None,
    platforms: list[str],
) -> None:
    """Enforce caption, title, and first-comment guardrails."""
    if not caption.strip():
        raise ValueError("Caption cannot be empty.")

    if not CREDIT_RE.search(caption):
        raise ValueError(
            "Caption must contain a credit line (e.g. 'Credit: @Streamer (Twitch)')."
        )

    hashtags = HASHTAG_RE.findall(caption)
    if len(hashtags) > 5:
        raise ValueError(
            f"Caption has {len(hashtags)} hashtags (maximum allowed is 5)."
        )

    for label, text in [
        ("caption", caption),
        ("yt_title", yt_title or ""),
        ("ig_first_comment", ig_first_comment or ""),
    ]:
        if "\u2014" in text:
            raise ValueError(f"Em dash ('\u2014') is forbidden in {label}.")
        m = BANNED_WORDS_RE.search(text)
        if m:
            raise ValueError(f"Banned term {m.group(0)!r} found in {label}.")

    # Check only the main caption line(s) before Credit/hashtags for trailing '?'
    main_lines = [
        ln.strip()
        for ln in caption.splitlines()
        if ln.strip()
        and not ln.strip().lower().startswith("credit:")
        and not ln.strip().startswith("#")
    ]
    if main_lines and main_lines[-1].endswith("?"):
        raise ValueError(
            "Caption body must not end with a question mark ('?'). "
            "Put debate questions in --ig-first-comment instead."
        )

    if "youtube" in platforms:
        if not yt_title or not yt_title.strip():
            raise ValueError("--yt-title is required when publishing to youtube.")
        if len(yt_title.strip()) > 100:
            raise ValueError("YouTube title must be <= 100 characters.")


def check_pause_and_quarantine(
    pause_path: Path,
    platforms: list[str],
    target_time_utc: dt.datetime,
) -> None:
    """Block publishing if global/platform pause or 2h profile-edit quarantine is active."""
    state = load_json(
        pause_path,
        {
            "global_paused": False,
            "platforms": {},
            "last_profile_edit_utc": None,
        },
    )
    if state.get("global_paused"):
        reason = state.get("global_reason", "Global emergency pause active")
        raise RuntimeError(f"Publishing blocked: {reason}. Run unpause.py to resume.")

    for plat in platforms:
        pinfo = state.get("platforms", {}).get(plat, {})
        until_raw = pinfo.get("paused_until_utc")
        if until_raw:
            until_dt = parse_iso_dt(until_raw)
            if target_time_utc < until_dt:
                raise RuntimeError(
                    f"Publishing blocked for {plat} until {until_raw} "
                    f"(reason: {pinfo.get('reason', 'paused')}). Run unpause.py to resume."
                )

    last_edit = state.get("last_profile_edit_utc")
    if last_edit:
        edit_dt = parse_iso_dt(last_edit)
        quarantine_end = edit_dt + dt.timedelta(hours=QUARANTINE_HOURS)
        if target_time_utc < quarantine_end:
            raise RuntimeError(
                f"Profile-edit quarantine active until {quarantine_end.isoformat()} "
                f"(2h rule after profile edit at {last_edit})."
            )


def check_ledger(
    ledger: dict[str, Any],
    post_id: str,
    video_hash: str,
    caption: str,
    platforms: list[str],
    target_time_utc: dt.datetime,
    ignore_spacing: bool,
) -> None:
    """Prevent duplicate submissions, repeated captions (<7d), and burst spacing (<2.5h)."""
    entries = ledger.get("submissions", [])
    norm_cap = " ".join(caption.strip().lower().split())

    for plat in platforms:
        for e in entries:
            if e.get("platform") != plat:
                continue
            if e.get("post_id") == post_id:
                raise RuntimeError(
                    f"Ledger blocked duplicate post_id={post_id!r} for {plat}."
                )
            if e.get("video_hash") == video_hash:
                raise RuntimeError(
                    f"Ledger blocked duplicate video hash {video_hash[:12]}... for {plat}."
                )

            # Check caption repeat within 7 days
            if e.get("caption_norm") == norm_cap and e.get("target_time_utc"):
                prev_dt = parse_iso_dt(e["target_time_utc"])
                if abs((target_time_utc - prev_dt).total_seconds()) < CAPTION_REPEAT_DAYS * 86400:
                    raise RuntimeError(
                        f"Caption was already used on {plat} within the last {CAPTION_REPEAT_DAYS} days."
                    )

            # Enforce >= 2.5h spacing per platform
            if not ignore_spacing and e.get("target_time_utc"):
                prev_dt = parse_iso_dt(e["target_time_utc"])
                diff_h = abs((target_time_utc - prev_dt).total_seconds()) / 3600.0
                if diff_h < MIN_SPACING_HOURS:
                    raise RuntimeError(
                        f"Spacing rule blocked {plat}: {diff_h:.2f}h from existing post "
                        f"{e.get('post_id')} (minimum {MIN_SPACING_HOURS}h required)."
                    )


def assert_allowed_accounts(platforms: list[str], allow_placeholder_dry_run: bool) -> dict[str, str]:
    """Assert every target platform maps to a hard-coded allowed account ID."""
    resolved: dict[str, str] = {}
    for plat in platforms:
        if plat not in ALLOWED_ACCOUNT_IDS:
            raise AssertionError(f"Platform {plat!r} is not in ALLOWED_ACCOUNT_IDS.")
        acc_id = ALLOWED_ACCOUNT_IDS[plat]
        if not acc_id or acc_id.startswith("REPLACE_WITH_"):
            if not allow_placeholder_dry_run:
                raise AssertionError(
                    f"ALLOWED_ACCOUNT_IDS[{plat!r}] is still a placeholder ({acc_id!r}). "
                    "Set your real Blotato clip account ID in blotato_post.py before live publishing."
                )
        resolved[plat] = acc_id
    return resolved


def get_api_key() -> str:
    """Read BLOTATO_API_KEY from environment without ever logging or printing it."""
    key = os.environ.get("BLOTATO_API_KEY", "").strip()
    if not key:
        raise EnvironmentError(
            "BLOTATO_API_KEY environment variable is not set."
        )
    return key


def api_json(method: str, path: str, api_key: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """Send authenticated JSON request to Blotato v2 API."""
    url = f"{BLOTATO_BASE}{path}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("blotato-api-key", api_key)
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            body = resp.read().decode("utf-8")
            return json.loads(body) if body else {}
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")
        # Never echo request headers or API key in error output
        raise RuntimeError(f"Blotato HTTP {exc.code} on {path}: {err_body}") from None


def upload_local_media(file_path: Path, api_key: str) -> str:
    """Upload a local video or image via Blotato v2 presigned upload flow."""
    presign = api_json("POST", "/media/uploads", api_key, {"filename": file_path.name})
    presigned_url = presign.get("presignedUrl")
    public_url = presign.get("publicUrl")
    if not presigned_url or not public_url:
        raise RuntimeError(f"Unexpected /media/uploads response keys: {list(presign.keys())}")

    ctype, _ = mimetypes.guess_type(str(file_path))
    raw = file_path.read_bytes()
    put_req = urllib.request.Request(presigned_url, data=raw, method="PUT")
    put_req.add_header("Content-Type", ctype or "application/octet-stream")
    try:
        with urllib.request.urlopen(put_req, timeout=300) as resp:
            if resp.status not in (200, 201, 204):
                raise RuntimeError(f"Presigned PUT returned status {resp.status}")
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"Presigned upload failed with HTTP {exc.code}") from None
    return public_url


def build_post_payload(
    platform: str,
    account_id: str,
    caption: str,
    video_url: str,
    scheduled_time: str | None,
    yt_title: str | None,
    ig_first_comment: str | None,
    cover_url: str | None,
    yt_privacy: str,
) -> dict[str, Any]:
    """Construct Blotato /v2/posts payload for Instagram Reels or YouTube Shorts."""
    if platform == "instagram":
        target: dict[str, Any] = {
            "targetType": "instagram",
            "mediaType": "reel",
            "shareToFeed": True,
        }
        if cover_url:
            target["coverImageUrl"] = cover_url
        if ig_first_comment:
            target["firstComment"] = ig_first_comment
    elif platform == "youtube":
        target = {
            "targetType": "youtube",
            "title": yt_title,
            "privacyStatus": yt_privacy,
            "shouldNotifySubscribers": True,
            "isMadeForKids": False,
            "containsSyntheticMedia": False,
        }
    else:
        raise ValueError(f"Unsupported platform: {platform}")

    body: dict[str, Any] = {
        "post": {
            "accountId": account_id,
            "content": {
                "platform": platform,
                "text": caption,
                "mediaUrls": [video_url],
            },
            "target": target,
        }
    }
    if scheduled_time:
        body["scheduledTime"] = scheduled_time
    return body


def list_accounts() -> None:
    """Fetch connected Blotato account IDs (never prints the API key)."""
    key = get_api_key()
    resp = api_json("GET", "/users/me/accounts", key)
    print(json.dumps(resp, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description="Safe Blotato publisher for IG Reels + YT Shorts.")
    parser.add_argument("--list-accounts", action="store_true", help="List connected Blotato accounts and exit.")
    parser.add_argument("--post-id", help="Unique post ID (e.g. GTA-001).")
    parser.add_argument("--video", help="Path to rendered MP4 file.")
    parser.add_argument("--caption", help="Caption text (or @path/to/caption.txt).")
    parser.add_argument(
        "--platforms",
        nargs="+",
        choices=["instagram", "youtube"],
        default=["instagram", "youtube"],
        help="Target platforms (default: instagram youtube).",
    )
    parser.add_argument("--scheduled-time", help="ISO-8601 scheduled time with offset (e.g. 2026-11-29T01:30:00+05:30).")
    parser.add_argument("--yt-title", help="YouTube Shorts title (required when publishing to youtube).")
    parser.add_argument("--yt-privacy", choices=["public", "unlisted", "private"], default="public")
    parser.add_argument("--ig-first-comment", help="Optional Instagram first comment (great for debate prompt).")
    parser.add_argument("--cover-frame", help="Optional local PNG/JPG cover image for Instagram Reel.")
    parser.add_argument("--ledger", type=Path, default=DEFAULT_LEDGER_PATH, help="Path to publish_ledger.json.")
    parser.add_argument("--pause-file", type=Path, default=DEFAULT_PAUSE_PATH, help="Path to pause_state.json.")
    parser.add_argument("--ignore-spacing", action="store_true", help="Bypass 2.5h spacing check (not recommended).")
    parser.add_argument("--dry-run", action="store_true", help="Validate everything and print payloads without posting.")
    args = parser.parse_args()

    if args.list_accounts:
        list_accounts()
        return

    if not args.post_id or not args.video or not args.caption:
        parser.error("--post-id, --video, and --caption are required unless --list-accounts is set.")

    video_path = Path(args.video)
    if not video_path.exists():
        raise FileNotFoundError(f"Video file not found: {video_path}")

    caption = args.caption
    if caption.startswith("@") and Path(caption[1:]).exists():
        caption = Path(caption[1:]).read_text(encoding="utf-8").strip()

    cover_path = Path(args.cover_frame) if args.cover_frame else None
    if cover_path and not cover_path.exists():
        raise FileNotFoundError(f"Cover frame not found: {cover_path}")

    target_dt = parse_iso_dt(args.scheduled_time) if args.scheduled_time else _now_utc()
    scheduled_iso = target_dt.isoformat() if args.scheduled_time else None

    # 1. Hard-coded account assertion
    accounts = assert_allowed_accounts(args.platforms, allow_placeholder_dry_run=args.dry_run)

    # 2. Text / caption / title guardrails
    validate_text_rules(caption, args.yt_title, args.ig_first_comment, args.platforms)

    # 3. Pause & 2h profile-edit quarantine check
    check_pause_and_quarantine(args.pause_file, args.platforms, target_dt)

    # 4. Ledger duplicate / 7-day repeat / 2.5h spacing check
    ledger = load_json(args.ledger, {"submissions": []})
    video_hash = sha256_file(video_path)
    check_ledger(
        ledger=ledger,
        post_id=args.post_id,
        video_hash=video_hash,
        caption=caption,
        platforms=args.platforms,
        target_time_utc=target_dt,
        ignore_spacing=args.ignore_spacing,
    )

    if args.dry_run:
        preview_video_url = f"https://dry-run.local/media/{video_path.name}"
        preview_cover_url = f"https://dry-run.local/media/{cover_path.name}" if cover_path else None
        payloads = {
            plat: build_post_payload(
                platform=plat,
                account_id=accounts[plat],
                caption=caption,
                video_url=preview_video_url,
                scheduled_time=scheduled_iso,
                yt_title=args.yt_title,
                ig_first_comment=args.ig_first_comment,
                cover_url=preview_cover_url,
                yt_privacy=args.yt_privacy,
            )
            for plat in args.platforms
        }
        print(
            json.dumps(
                {
                    "dry_run": True,
                    "post_id": args.post_id,
                    "video_sha256": video_hash,
                    "api_key_source": "<REDACTED_ENV:BLOTATO_API_KEY>",
                    "payloads": payloads,
                },
                indent=2,
            )
        )
        return

    # Live publish path
    api_key = get_api_key()
    video_url = upload_local_media(video_path, api_key)
    cover_url = upload_local_media(cover_path, api_key) if cover_path else None
    norm_cap = " ".join(caption.strip().lower().split())

    for plat in args.platforms:
        payload = build_post_payload(
            platform=plat,
            account_id=accounts[plat],
            caption=caption,
            video_url=video_url,
            scheduled_time=scheduled_iso,
            yt_title=args.yt_title,
            ig_first_comment=args.ig_first_comment,
            cover_url=cover_url,
            yt_privacy=args.yt_privacy,
        )
        resp = api_json("POST", "/posts", api_key, payload)
        ledger.setdefault("submissions", []).append(
            {
                "post_id": args.post_id,
                "platform": plat,
                "account_id": accounts[plat],
                "video_hash": video_hash,
                "video_file": video_path.name,
                "caption_norm": norm_cap,
                "yt_title": args.yt_title if plat == "youtube" else None,
                "scheduled_time": scheduled_iso,
                "target_time_utc": target_dt.isoformat(),
                "submitted_at_utc": _now_utc().isoformat(),
                "post_submission_id": resp.get("postSubmissionId"),
                "media_url": video_url,
            }
        )
        save_json(args.ledger, ledger)
        print(f"Submitted {args.post_id} to {plat}: submission_id={resp.get('postSubmissionId')}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        sys.exit(1)
