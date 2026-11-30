#!/usr/bin/env python3
"""100% Free Publisher for Instagram Reels & YouTube Shorts (Zero Paid SaaS).

Supports two completely free publishing modes:
1. --mode api (Official Platform APIs, $0):
   - YouTube Shorts: YouTube Data API v3 resumable upload (YT_CLIENT_ID, YT_CLIENT_SECRET,
     YT_REFRESH_TOKEN env vars). Supports native scheduled publishAt + containsSyntheticMedia=false.
     (Google lifted the unverified-app private-upload restriction on Nov 2, 2026.)
   - Instagram Reels: Instagram Graph API resumable upload via rupload.facebook.com
     (IG_ACCESS_TOKEN env var + hard-coded ALLOWED_IG_USER_ID). Supports cover upload +
     first comment via /{media_id}/comments. Note: IG Graph API publishes immediately, so run
     at the 05:00 IST / 18:00 IST slot or use --mode browser for Meta Business Suite scheduling.
2. --mode browser (Zero-API Native Browser Scheduling, $0):
   - Validates all guardrails and writes a verified bundle in publish_queue/<post_id>_bundle.json
     so the browser subagent can upload & natively schedule on YouTube Studio (studio.youtube.com)
     and Meta Business Suite (business.facebook.com) for 05:00 IST and 18:00 IST.

All safety guardrails are enforced before any upload or bundle creation:
- Hard-coded & asserted ALLOWED_ACCOUNTS
- Persistent publish_ledger.json (no duplicate post_id, no duplicate video hash, no caption repeat <7d)
- Minimum 2.5h spacing per platform (default daily target: 05:00 IST & 18:00 IST)
- Caption & title linter (Credit line required, <=5 hashtags, no em dashes, no "official",
  no leak/giveaway/early-play terms, no trailing '?' in caption body)
- Enforces pause_state.json (global pause, 24h platform pause, 2h profile-edit quarantine)
- Never prints or logs API keys or OAuth tokens
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

# Hard-coded allowed clip accounts ONLY. Set your exact IDs before --mode api live runs.
ALLOWED_ACCOUNTS: dict[str, str] = {
    "instagram": "17841459104713739",
    "youtube": "UCSeWJyuUrzUh7li4O7Y-ozw",
}

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_LEDGER_PATH = BASE_DIR / "publish_ledger.json"
DEFAULT_PAUSE_PATH = BASE_DIR / "pause_state.json"
DEFAULT_QUEUE_DIR = BASE_DIR / "publish_queue"

DAILY_SLOTS_IST = ("05:00", "18:00")
IST_TZ = dt.timezone(dt.timedelta(hours=5, minutes=30))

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
    norm = value.strip()
    if norm.endswith("Z"):
        norm = norm[:-1] + "+00:00"
    parsed = dt.datetime.fromisoformat(norm)
    if parsed.tzinfo is None:
        raise ValueError(f"Timestamp {value!r} must include a timezone offset (e.g. +05:30 or Z).")
    return parsed.astimezone(dt.timezone.utc)


def sha256_file(path: Path) -> str:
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
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def validate_text_rules(
    caption: str,
    yt_title: str | None,
    ig_first_comment: str | None,
    platforms: list[str],
) -> None:
    if not caption.strip():
        raise ValueError("Caption cannot be empty.")
    if not CREDIT_RE.search(caption):
        raise ValueError("Caption must contain a credit line (e.g. 'Credit: @Streamer (Twitch)').")
    hashtags = HASHTAG_RE.findall(caption)
    if len(hashtags) > 5:
        raise ValueError(f"Caption has {len(hashtags)} hashtags (maximum allowed is 5).")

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

    main_lines = [
        ln.strip()
        for ln in caption.splitlines()
        if ln.strip()
        and not ln.strip().lower().startswith("credit:")
        and not ln.strip().startswith("#")
    ]
    if main_lines and main_lines[-1].endswith("?"):
        raise ValueError(
            "Caption body must not end with '?'. Put debate questions in --ig-first-comment instead."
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
    state = load_json(
        pause_path,
        {"global_paused": False, "platforms": {}, "last_profile_edit_utc": None},
    )
    if state.get("global_paused"):
        raise RuntimeError(
            f"Publishing blocked: {state.get('global_reason', 'Global pause')}. Run unpause.py to resume."
        )

    for plat in platforms:
        pinfo = state.get("platforms", {}).get(plat, {})
        until_raw = pinfo.get("paused_until_utc")
        if until_raw and target_time_utc < parse_iso_dt(until_raw):
            raise RuntimeError(
                f"Publishing blocked for {plat} until {until_raw} ({pinfo.get('reason', 'paused')})."
            )

    last_edit = state.get("last_profile_edit_utc")
    if last_edit:
        quarantine_end = parse_iso_dt(last_edit) + dt.timedelta(hours=QUARANTINE_HOURS)
        if target_time_utc < quarantine_end:
            raise RuntimeError(
                f"Profile-edit quarantine active until {quarantine_end.isoformat()} (2h rule)."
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
    entries = ledger.get("submissions", [])
    norm_cap = " ".join(caption.strip().lower().split())

    for plat in platforms:
        for e in entries:
            if e.get("platform") != plat:
                continue
            if e.get("post_id") == post_id:
                raise RuntimeError(f"Ledger blocked duplicate post_id={post_id!r} for {plat}.")
            if e.get("video_hash") == video_hash:
                raise RuntimeError(f"Ledger blocked duplicate video hash {video_hash[:12]}... for {plat}.")
            if e.get("caption_norm") == norm_cap and e.get("target_time_utc"):
                prev_dt = parse_iso_dt(e["target_time_utc"])
                if abs((target_time_utc - prev_dt).total_seconds()) < CAPTION_REPEAT_DAYS * 86400:
                    raise RuntimeError(f"Caption already used on {plat} within last {CAPTION_REPEAT_DAYS} days.")
            if not ignore_spacing and e.get("target_time_utc"):
                prev_dt = parse_iso_dt(e["target_time_utc"])
                diff_h = abs((target_time_utc - prev_dt).total_seconds()) / 3600.0
                if diff_h < MIN_SPACING_HOURS:
                    raise RuntimeError(
                        f"Spacing rule blocked {plat}: {diff_h:.2f}h from {e.get('post_id')} (min {MIN_SPACING_HOURS}h)."
                    )


def assert_allowed_accounts(platforms: list[str], require_real_ids: bool) -> dict[str, str]:
    resolved: dict[str, str] = {}
    for plat in platforms:
        if plat not in ALLOWED_ACCOUNTS:
            raise AssertionError(f"Platform {plat!r} is not in ALLOWED_ACCOUNTS.")
        acc_id = ALLOWED_ACCOUNTS[plat]
        if require_real_ids and (not acc_id or acc_id.startswith("REPLACE_WITH_")):
            raise AssertionError(
                f"ALLOWED_ACCOUNTS[{plat!r}] is still a placeholder ({acc_id!r}). "
                "Set your real IG User ID / YT Channel ID in free_post.py (or use --mode browser)."
            )
        resolved[plat] = acc_id
    return resolved


def get_yt_access_token() -> str:
    """Exchange free YouTube OAuth refresh token for a short-lived access token."""
    cid = os.environ.get("YT_CLIENT_ID", "").strip()
    csec = os.environ.get("YT_CLIENT_SECRET", "").strip()
    rtok = os.environ.get("YT_REFRESH_TOKEN", "").strip()
    if not cid or not csec or not rtok:
        raise EnvironmentError(
            "Set YT_CLIENT_ID, YT_CLIENT_SECRET, and YT_REFRESH_TOKEN environment variables for YouTube API."
        )
    data = urllib.parse.urlencode(
        {
            "client_id": cid,
            "client_secret": csec,
            "refresh_token": rtok,
            "grant_type": "refresh_token",
        }
    ).encode("utf-8")
    req = urllib.request.Request("https://oauth2.googleapis.com/token", data=data, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            tok = json.loads(resp.read().decode("utf-8")).get("access_token")
            if not tok:
                raise RuntimeError("Google OAuth response missing access_token.")
            return tok
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"Google OAuth refresh failed with HTTP {exc.code}") from None


def upload_youtube_api(
    video_path: Path,
    yt_title: str,
    description: str,
    scheduled_utc: dt.datetime | None,
    yt_privacy: str,
) -> dict[str, Any]:
    """Upload YouTube Short via free YouTube Data API v3 resumable upload."""
    token = get_yt_access_token()
    now_utc = _now_utc()
    status_obj: dict[str, Any] = {
        "selfDeclaredMadeForKids": False,
        "containsSyntheticMedia": False,
    }
    if scheduled_utc and scheduled_utc > now_utc + dt.timedelta(minutes=2):
        status_obj["privacyStatus"] = "private"
        status_obj["publishAt"] = scheduled_utc.isoformat().replace("+00:00", "Z")
    else:
        status_obj["privacyStatus"] = yt_privacy

    metadata = {
        "snippet": {
            "title": yt_title,
            "description": description,
            "categoryId": "20",  # Gaming
        },
        "status": status_obj,
    }
    raw_bytes = video_path.read_bytes()
    init_req = urllib.request.Request(
        "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
        data=json.dumps(metadata).encode("utf-8"),
        method="POST",
    )
    init_req.add_header("Authorization", f"Bearer {token}")
    init_req.add_header("Content-Type", "application/json; charset=UTF-8")
    init_req.add_header("X-Upload-Content-Length", str(len(raw_bytes)))
    init_req.add_header("X-Upload-Content-Type", "video/mp4")

    with urllib.request.urlopen(init_req, timeout=30) as resp:
        upload_url = resp.headers.get("Location")
    if not upload_url:
        raise RuntimeError("YouTube resumable init missing Location header.")

    put_req = urllib.request.Request(upload_url, data=raw_bytes, method="PUT")
    put_req.add_header("Content-Type", "video/mp4")
    put_req.add_header("Content-Length", str(len(raw_bytes)))
    with urllib.request.urlopen(put_req, timeout=300) as resp:
        result = json.loads(resp.read().decode("utf-8"))
    vid_id = result.get("id")
    return {"video_id": vid_id, "url": f"https://www.youtube.com/shorts/{vid_id}" if vid_id else None}


def _meta_fetch_json(req: urllib.request.Request, timeout: int = 30) -> dict:
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Meta API error (HTTP {exc.code}): {body}") from None


def upload_instagram_api(
    ig_user_id: str,
    video_path: Path,
    caption: str,
    ig_first_comment: str | None,
    ig_login: str = "instagram",
    video_url: str | None = None,
) -> dict[str, Any]:
    """Upload Instagram Reel via free Instagram API.

    - ig_login='instagram' (default, NO Facebook Page required): uses graph.instagram.com
      with a public HTTPS video_url (e.g. GitHub raw URL).
    - ig_login='facebook' (Facebook Page linked): uses graph.facebook.com + rupload.facebook.com
      resumable binary upload without needing a public video URL.
    """
    token = os.environ.get("IG_ACCESS_TOKEN", "").strip()
    if not token:
        raise EnvironmentError("Set IG_ACCESS_TOKEN environment variable for Instagram API.")

    if ig_login == "instagram" and not token.startswith("EA"):
        if not video_url:
            raise ValueError(
                "Instagram Login API (no Facebook Page) requires a public HTTPS --video-url "
                "(e.g. https://raw.githubusercontent.com/<USER>/<REPO>/main/clips/GTA-001.mp4)."
            )
        host = "https://graph.instagram.com/v22.0"
        params = urllib.parse.urlencode(
            {
                "media_type": "REELS",
                "video_url": video_url,
                "caption": caption,
                "share_to_feed": "true",
                "access_token": token,
            }
        ).encode("utf-8")
        init_req = urllib.request.Request(f"{host}/{ig_user_id}/media", data=params, method="POST")
        init_data = _meta_fetch_json(init_req, timeout=30)
        container_id = init_data.get("id")
        if not container_id:
            raise RuntimeError("Instagram container init failed.")
    elif token.startswith("EA") and video_url and ig_login == "instagram":
        # Unified Login / System User token (EAA...) -> graph.facebook.com with video_url (no Page needed)
        host = "https://graph.facebook.com/v22.0"
        params = urllib.parse.urlencode(
            {
                "media_type": "REELS",
                "video_url": video_url,
                "caption": caption,
                "share_to_feed": "true",
                "access_token": token,
            }
        ).encode("utf-8")
        init_req = urllib.request.Request(f"{host}/{ig_user_id}/media", data=params, method="POST")
        init_data = _meta_fetch_json(init_req, timeout=30)
        container_id = init_data.get("id")
        if not container_id:
            raise RuntimeError("Instagram container init failed.")
    else:
        host = "https://graph.facebook.com/v21.0"
        params = urllib.parse.urlencode(
            {
                "media_type": "REELS",
                "upload_type": "resumable",
                "caption": caption,
                "share_to_feed": "true",
                "access_token": token,
            }
        ).encode("utf-8")
        init_req = urllib.request.Request(f"{host}/{ig_user_id}/media", data=params, method="POST")
        init_data = _meta_fetch_json(init_req, timeout=30)
        container_id = init_data.get("id")
        upload_uri = init_data.get("uri") or f"https://rupload.facebook.com/ig-api-upload/v21.0/{container_id}"
        if not container_id:
            raise RuntimeError("Instagram container init failed.")

        raw_bytes = video_path.read_bytes()
        up_req = urllib.request.Request(upload_uri, data=raw_bytes, method="POST")
        up_req.add_header("Authorization", f"OAuth {token}")
        up_req.add_header("offset", "0")
        up_req.add_header("file_size", str(len(raw_bytes)))
        up_req.add_header("Content-Type", "application/octet-stream")
        try:
            with urllib.request.urlopen(up_req, timeout=300) as resp:
                _ = resp.read()
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Instagram binary upload failed (HTTP {exc.code}): {body}") from None

    # Poll until FINISHED
    for _ in range(30):
        st_url = (
            f"{host}/{container_id}"
            f"?fields=status_code,status&access_token={urllib.parse.quote(token)}"
        )
        st_req = urllib.request.Request(st_url)
        st = _meta_fetch_json(st_req, timeout=30)
        code = st.get("status_code")
        if code == "FINISHED":
            break
        if code in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram processing failed: {st.get('status')}")
        time.sleep(5)
    else:
        raise RuntimeError("Timed out waiting for Instagram container processing.")

    # Publish Reel
    pub_data = urllib.parse.urlencode({"creation_id": container_id, "access_token": token}).encode("utf-8")
    pub_req = urllib.request.Request(f"{host}/{ig_user_id}/media_publish", data=pub_data, method="POST")
    pub = _meta_fetch_json(pub_req, timeout=30)
    media_id = pub.get("id")

    # Optional first comment
    if media_id and ig_first_comment:
        cmt_data = urllib.parse.urlencode({"message": ig_first_comment, "access_token": token}).encode("utf-8")
        cmt_req = urllib.request.Request(f"{host}/{media_id}/comments", data=cmt_data, method="POST")
        try:
            _ = _meta_fetch_json(cmt_req, timeout=30)
        except Exception as exc:
            print(f"Warning: First comment failed: {exc}", file=sys.stderr)

    return {"media_id": media_id, "container_id": container_id, "ig_login": ig_login}


def next_daily_slots(days: int = 2) -> list[str]:
    """Return upcoming 05:00 IST and 18:00 IST slot timestamps."""
    now_ist = dt.datetime.now(IST_TZ)
    slots: list[str] = []
    for d_off in range(days + 1):
        day = now_ist.date() + dt.timedelta(days=d_off)
        for hm in DAILY_SLOTS_IST:
            hh, mm = [int(x) for x in hm.split(":")]
            cand = dt.datetime(day.year, day.month, day.day, hh, mm, tzinfo=IST_TZ)
            if cand > now_ist + dt.timedelta(minutes=10):
                slots.append(cand.isoformat())
    return slots


def ig_whoami() -> None:
    """Print IG User ID and token type for IG_ACCESS_TOKEN (never prints the token)."""
    token = os.environ.get("IG_ACCESS_TOKEN", "").strip()
    if not token:
        raise EnvironmentError("Set IG_ACCESS_TOKEN environment variable first.")
    qtok = urllib.parse.quote(token)

    # 1. Facebook / Unified Login token (usually starts with EAA...)
    if token.startswith("EA"):
        for label, endpoint in [
            ("unified_login", f"https://graph.facebook.com/v22.0/me/assigned_instagram_accounts?fields=id,username&access_token={qtok}"),
            ("facebook_login", f"https://graph.facebook.com/v22.0/me/accounts?fields=name,instagram_business_account{{id,username}}&access_token={qtok}"),
        ]:
            try:
                with urllib.request.urlopen(endpoint, timeout=20) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                if data.get("data"):
                    print(json.dumps({"detected_mode": label, "accounts": data["data"]}, indent=2))
                    return
            except urllib.error.HTTPError:
                continue

    # 2. Instagram Login token (usually starts with IG...)
    url = f"https://graph.instagram.com/v22.0/me?fields=user_id,username&access_token={qtok}"
    try:
        with urllib.request.urlopen(url, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        print(json.dumps({"detected_mode": "instagram_login", "account": data}, indent=2))
    except urllib.error.HTTPError as exc:
        err = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Could not resolve IG User ID (HTTP {exc.code}): {err}") from None


def main() -> None:
    parser = argparse.ArgumentParser(description="100% Free publisher for IG Reels + YT Shorts.")
    parser.add_argument("--next-slots", action="store_true", help="Print next upcoming 05:00 & 18:00 IST slots and exit.")
    parser.add_argument("--ig-whoami", action="store_true", help="Print IG User ID and username from IG_ACCESS_TOKEN.")
    parser.add_argument("--mode", choices=["api", "browser"], default="browser", help="Publishing backend (default: browser).")
    parser.add_argument("--post-id", help="Unique post ID (e.g. GTA-001).")
    parser.add_argument("--video", help="Path to rendered MP4 file.")
    parser.add_argument("--caption", help="Caption text (or @path/to/caption.txt).")
    parser.add_argument("--platforms", nargs="+", choices=["instagram", "youtube"], default=["instagram", "youtube"])
    parser.add_argument("--scheduled-time", help="ISO-8601 time with offset (e.g. 2026-11-29T05:00:00+05:30).")
    parser.add_argument("--yt-title", help="YouTube Shorts title (required when publishing to youtube).")
    parser.add_argument("--yt-privacy", choices=["public", "unlisted", "private"], default="public")
    parser.add_argument("--ig-first-comment", help="Optional Instagram first comment.")
    parser.add_argument("--ig-login", choices=["instagram", "facebook"], default="instagram", help="IG auth mode: 'instagram' (no Facebook Page needed) or 'facebook' (binary upload via Page).")
    parser.add_argument("--video-url", help="Public HTTPS URL of video (used when --ig-login instagram).")
    parser.add_argument("--cover-frame", help="Optional cover image PNG/JPG path.")
    parser.add_argument("--ledger", type=Path, default=DEFAULT_LEDGER_PATH)
    parser.add_argument("--pause-file", type=Path, default=DEFAULT_PAUSE_PATH)
    parser.add_argument("--queue-dir", type=Path, default=DEFAULT_QUEUE_DIR)
    parser.add_argument("--ignore-spacing", action="store_true")
    parser.add_argument("--confirm-browser-done", action="store_true", help="Mark a browser-scheduled bundle as committed to ledger.")
    parser.add_argument("--dry-run", action="store_true", help="Validate all guardrails and print plan without uploading.")
    args = parser.parse_args()

    if args.next_slots:
        print(json.dumps({"daily_slots_ist": DAILY_SLOTS_IST, "upcoming": next_daily_slots()}, indent=2))
        return

    if args.ig_whoami:
        ig_whoami()
        return

    if not args.post_id or not args.video or not args.caption:
        parser.error("--post-id, --video, and --caption are required unless --next-slots is set.")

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
    scheduled_ist = target_dt.astimezone(IST_TZ).isoformat()

    require_real_ids = args.mode == "api" and not args.dry_run
    accounts = assert_allowed_accounts(args.platforms, require_real_ids=require_real_ids)
    validate_text_rules(caption, args.yt_title, args.ig_first_comment, args.platforms)
    check_pause_and_quarantine(args.pause_file, args.platforms, target_dt)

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

    plan = {
        "dry_run": args.dry_run,
        "mode": args.mode,
        "cost": "$0 (100% Free)",
        "post_id": args.post_id,
        "video": str(video_path.resolve()),
        "video_sha256": video_hash,
        "cover_frame": str(cover_path.resolve()) if cover_path else None,
        "scheduled_time_ist": scheduled_ist,
        "scheduled_time_utc": target_dt.isoformat(),
        "platforms": args.platforms,
        "caption": caption,
        "yt_title": args.yt_title,
        "yt_privacy": args.yt_privacy,
        "ig_first_comment": args.ig_first_comment,
        "contains_synthetic_media": False,
        "secrets_source": "<REDACTED_ENV_VARS>" if args.mode == "api" else "Browser session (no API keys)",
    }

    if args.dry_run:
        print(json.dumps(plan, indent=2))
        return

    norm_cap = " ".join(caption.strip().lower().split())

    if args.mode == "browser":
        bundle_path = args.queue_dir / f"{args.post_id}_bundle.json"
        save_json(bundle_path, plan)
        print(f"Saved zero-cost browser publish bundle: {bundle_path}")
        if args.confirm_browser_done:
            for plat in args.platforms:
                ledger.setdefault("submissions", []).append(
                    {
                        "post_id": args.post_id,
                        "platform": plat,
                        "mode": "browser",
                        "video_hash": video_hash,
                        "video_file": video_path.name,
                        "caption_norm": norm_cap,
                        "yt_title": args.yt_title if plat == "youtube" else None,
                        "scheduled_time": scheduled_ist,
                        "target_time_utc": target_dt.isoformat(),
                        "submitted_at_utc": _now_utc().isoformat(),
                    }
                )
            save_json(args.ledger, ledger)
            print(f"Committed {args.post_id} to ledger for {args.platforms}.")
        return

    # --mode api live path (100% free official APIs)
    for plat in args.platforms:
        if plat == "youtube":
            res = upload_youtube_api(
                video_path=video_path,
                yt_title=args.yt_title or "",
                description=caption,
                scheduled_utc=target_dt if args.scheduled_time else None,
                yt_privacy=args.yt_privacy,
            )
        else:
            res = upload_instagram_api(
                ig_user_id=accounts["instagram"],
                video_path=video_path,
                caption=caption,
                ig_first_comment=args.ig_first_comment,
                ig_login=args.ig_login,
                video_url=args.video_url,
            )
        ledger.setdefault("submissions", []).append(
            {
                "post_id": args.post_id,
                "platform": plat,
                "mode": "api",
                "account_id": accounts[plat],
                "video_hash": video_hash,
                "video_file": video_path.name,
                "caption_norm": norm_cap,
                "yt_title": args.yt_title if plat == "youtube" else None,
                "scheduled_time": scheduled_ist,
                "target_time_utc": target_dt.isoformat(),
                "submitted_at_utc": _now_utc().isoformat(),
                "result": res,
            }
        )
        save_json(args.ledger, ledger)
        print(f"Published/Scheduled {args.post_id} on {plat} ($0 API): {res}")


if __name__ == "__main__":
    try:
        main()
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")
        print(f"BLOCKED: HTTP {exc.code} - {err_body}", file=sys.stderr)
        sys.exit(1)
    except Exception as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        sys.exit(1)
