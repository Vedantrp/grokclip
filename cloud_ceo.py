#!/usr/bin/env python3
"""Autonomous 2-hour Cloud CEO module (Steps 1, 3, 4, 5, 6, 7, 9, 11, 12 of the guide).

Designed to run inside GitHub Actions every 2 hours even when the user's PC is shut down:
- Step 1 (ANALYZE): Sync newly-live posts from publish_ledger.json into scoreboard.csv & fetch stats.
- Step 3 (LEARN): Use GEMINI_API_KEY (free tier) to answer 1 data-raised question & log to learning.md.
- Step 4-5 (SCOUT & VERIFY): Pull <24h EN GTA 6 Twitch clips, contact-sheet + audio check via Gemini Vision,
  save GTA 6 proof frame, apply Send Test, reject NSFW/spoilers/GTA-V/bad cams, log rejects to log.md.
- Step 6-7 (CUT & QA): Render via clip.py, verify QA frames via Gemini Vision, queue for 05:00/18:00 IST.
- Step 11 (CLEAN UP): Remove temporary raw files and already-published MP4s >24h old to keep repo small.
- Step 12 (UPDATE ME): Write concise summary to reports/latest_run.md & GITHUB_STEP_SUMMARY (quiet 23:00-07:00 IST unless critical).
"""

from __future__ import annotations

import base64
import csv
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

import clip as clip_mod
import free_post as fp

BASE_DIR = Path(__file__).resolve().parent
SCOREBOARD_PATH = BASE_DIR / "scoreboard.csv"
LOG_PATH = BASE_DIR / "log.md"
LEARNING_PATH = BASE_DIR / "learning.md"
LEDGER_PATH = BASE_DIR / "publish_ledger.json"
APPROVED_QUEUE_PATH = BASE_DIR / "approved_queue.json"
PROOF_DIR = BASE_DIR / "proof_frames"
CLIPS_DIR = BASE_DIR / "clips"
REPORTS_DIR = BASE_DIR / "reports"

IST_TZ = dt.timezone(dt.timedelta(hours=5, minutes=30))
GEMINI_MODEL = "gemini-3.8-flash"
_RESOLVED_MODEL: str | None = None
_WHISPER_MODEL: Any = None
_WHISPER_FAILED: bool = False
RUN_NOTES: list[str] = []


def has_ai_configured() -> bool:
    return any(
        os.environ.get(k, "").strip()
        for k in ("GROQ_API_KEY", "OPENROUTER_API_KEY", "GEMINI_API_KEY")
    )


def _extract_json_obj(text: str) -> dict[str, Any]:
    s = re.sub(r"<think>.*?</think>", "", text or "", flags=re.IGNORECASE | re.DOTALL).strip()
    if s.startswith("```"):
        s = re.sub(r"^```(?:json)?\s*|\s*```$", "", s, flags=re.IGNORECASE | re.DOTALL).strip()
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", s, flags=re.DOTALL)
        if m:
            return json.loads(m.group(0))
        raise


def _clamp_box(box: list[Any], src_w: int, src_h: int) -> list[int]:
    """Clamp [x, y, w, h] into valid even-aligned crop bounds inside src_w x src_h."""
    x, y, w, h = [int(round(float(v))) for v in box[:4]]
    x = max(0, min(src_w - 32, x)) & ~1
    y = max(0, min(src_h - 32, y)) & ~1
    w = max(32, min(src_w - x, w)) & ~1
    h = max(32, min(src_h - y, h)) & ~1
    return [x, y, w, h]


def build_numbered_grid_image(raw_mp4: Path, ts: float, out_jpg: Path, src_w: int, src_h: int) -> None:
    """Render a native-resolution coordinate grid with readable X/Y pixel labels scaled to <=960px."""
    raw_png = out_jpg.with_suffix(".raw.png")
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-ss", f"{ts:.2f}", "-i", str(raw_mp4), "-frames:v", "1", str(raw_png)],
        check=True,
    )
    try:
        from PIL import Image, ImageDraw, ImageFont
        im = Image.open(raw_png).convert("RGB")
        draw = ImageDraw.Draw(im)
        font_sz = max(18, src_w // 64)
        font = None
        for fp_try in (
            "C:/Windows/Fonts/arialbd.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ):
            if Path(fp_try).exists():
                font = ImageFont.truetype(fp_try, font_sz)
                break
        if font is None:
            font = ImageFont.load_default()

        minor = 100
        major = 200 if src_w > 960 else 100
        for gx in range(0, src_w, minor):
            is_maj = gx % major == 0
            draw.line([(gx, 0), (gx, src_h)], fill=(255, 255, 0) if is_maj else (0, 220, 255), width=3 if is_maj else 1)
            if is_maj and gx > 0:
                lbl = str(gx)
                draw.rectangle([gx + 2, 2, gx + len(lbl) * (font_sz // 2 + 4) + 10, font_sz + 10], fill=(0, 0, 0))
                draw.text((gx + 6, 4), lbl, fill=(255, 255, 255), font=font)
        for gy in range(0, src_h, minor):
            is_maj = gy % major == 0
            draw.line([(0, gy), (src_w, gy)], fill=(255, 255, 0) if is_maj else (0, 220, 255), width=3 if is_maj else 1)
            if is_maj and gy > 0:
                lbl = str(gy)
                draw.rectangle([2, gy + 2, len(lbl) * (font_sz // 2 + 4) + 12, gy + font_sz + 10], fill=(0, 0, 0))
                draw.text((6, gy + 4), lbl, fill=(255, 255, 255), font=font)

        if src_w > 960:
            im = im.resize((960, max(2, int(round(src_h * 960 / src_w)) & ~1)), Image.Resampling.LANCZOS)
        im.save(out_jpg, format="JPEG", quality=85)
    except Exception:
        subprocess.run(
            [
                "ffmpeg", "-y", "-v", "error", "-i", str(raw_png),
                "-vf", "drawgrid=width=100:height=100:thickness=2:color=yellow@0.7,scale='min(960,iw)':-2",
                "-q:v", "5", str(out_jpg),
            ],
            check=True,
        )
    finally:
        raw_png.unlink(missing_ok=True)


def transcribe_audio_segments(audio_path: Path) -> list[dict[str, Any]]:
    """Transcribe speech locally with faster-whisper (tiny.en CPU, $0) via 16kHz PCM pipe."""
    global _WHISPER_MODEL, _WHISPER_FAILED
    if _WHISPER_FAILED:
        return []
    try:
        if _WHISPER_MODEL is None:
            from faster_whisper import WhisperModel
            _WHISPER_MODEL = WhisperModel("tiny.en", device="cpu", compute_type="int8")
        try:
            import numpy as np
            pcm = subprocess.check_output(
                ["ffmpeg", "-y", "-v", "error", "-i", str(audio_path), "-vn", "-ac", "1", "-ar", "16000", "-f", "s16le", "pipe:1"],
                timeout=20,
            )
            audio_input: Any = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
        except Exception:
            audio_input = str(audio_path)
        segs, _ = _WHISPER_MODEL.transcribe(audio_input, vad_filter=True)
        out = []
        for s in segs:
            txt = (s.text or "").strip()
            if txt:
                out.append({"start": round(float(s.start), 2), "end": round(float(s.end), 2), "text": txt})
        return out
    except Exception as exc:
        _WHISPER_FAILED = True
        RUN_NOTES.append(f"faster-whisper unavailable ({exc}); skipping local ASR")
        return []


_GROQ_MODELS_CACHE: list[str] | None = None


def list_groq_models(api_key: str) -> list[str]:
    """Query active Groq chat/vision models so deprecated names never waste requests."""
    global _GROQ_MODELS_CACHE
    if _GROQ_MODELS_CACHE is not None:
        return _GROQ_MODELS_CACHE
    req = urllib.request.Request(
        "https://api.groq.com/openai/v1/models",
        headers={"Authorization": f"Bearer {api_key}", "User-Agent": "clipper-cloud-ceo/1.0"},
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        items = json.loads(resp.read().decode("utf-8")).get("data", [])
    ids = [
        m["id"]
        for m in items
        if m.get("active", True)
        and m.get("id")
        and not any(bad in m["id"].lower() for bad in ("whisper", "guard", "tts", "orpheus", "embedding"))
    ]
    _GROQ_MODELS_CACHE = ids
    return ids


def call_openai_compat_json(
    provider_tag: str,
    endpoint_url: str,
    api_key: str,
    models: list[str],
    prompt: str,
    media_files: list[tuple[str, Path]] | None = None,
    temperature: float = 0.2,
    extra_headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Call an OpenAI-compatible chat/completions endpoint (Groq or OpenRouter) with 429 backoff."""
    global _RESOLVED_MODEL
    img_parts: list[dict[str, Any]] = []
    for mime, path in media_files or []:
        if not mime.startswith("image/"):
            continue
        b64 = base64.b64encode(path.read_bytes()).decode("ascii")
        img_parts.append({"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}", "detail": "auto"}})

    content: Any = [{"type": "text", "text": prompt}, *img_parts] if img_parts else prompt
    model_errs: list[str] = []
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
        "User-Agent": "clipper-cloud-ceo/1.0",
    }
    if extra_headers:
        headers.update(extra_headers)

    for model_name in models:
        payload: dict[str, Any] = {
            "model": model_name,
            "messages": [{"role": "user", "content": content}],
            "temperature": temperature,
            "response_format": {"type": "json_object"},
        }
        retried_429 = False
        strip_rf = False
        while True:
            if strip_rf:
                payload.pop("response_format", None)
            req = urllib.request.Request(
                endpoint_url,
                data=json.dumps(payload).encode("utf-8"),
                headers=headers,
                method="POST",
            )
            raw_body = ""
            resp_status = 0
            try:
                with urllib.request.urlopen(req, timeout=40) as resp:
                    resp_status = getattr(resp, "status", 200)
                    raw_body = resp.read().decode("utf-8", errors="replace")
                data = json.loads(raw_body)
                msg = (data.get("choices") or [{}])[0].get("message") or {}
                raw_txt = msg.get("content") or ""
                parsed = _extract_json_obj(raw_txt)
                _RESOLVED_MODEL = f"{provider_tag}:{model_name}"
                return parsed
            except urllib.error.HTTPError as exc:
                err_txt = exc.read().decode("utf-8", errors="replace")
                if exc.code == 400 and "response_format" in err_txt and not strip_rf:
                    strip_rf = True
                    continue
                if exc.code == 429 and not retried_429:
                    import time
                    m_wait = re.search(r"try again in\s*([\d.]+)s", err_txt, flags=re.IGNORECASE)
                    wait_s = min(45.0, max(5.0, float(m_wait.group(1)) + 1.5)) if m_wait else 20.0
                    time.sleep(wait_s)
                    retried_429 = True
                    continue
                model_errs.append(f"{provider_tag} HTTP {exc.code} ({model_name}): {err_txt[:180]}")
                break
            except (TimeoutError, urllib.error.URLError, OSError, json.JSONDecodeError) as exc:
                model_errs.append(
                    f"{provider_tag} error ({model_name}, status={resp_status}, body={raw_body[:120]!r}): {exc}"
                )
                break
    raise RuntimeError("; ".join(model_errs) if model_errs else f"{provider_tag}: no models attempted")


def call_ai_json(
    prompt: str,
    media_files: list[tuple[str, Path]] | None = None,
    temperature: float = 0.2,
) -> dict[str, Any]:
    """Route JSON/vision requests across Groq -> OpenRouter (:free) -> Gemini."""
    errors: list[str] = []
    has_img = any(m.startswith("image/") for m, _ in (media_files or []))

    groq_key = os.environ.get("GROQ_API_KEY", "").strip()
    if groq_key:
        try:
            active_groq = list_groq_models(groq_key)
        except Exception:
            active_groq = []
        if has_img:
            vision_pref = [m for m in active_groq if any(k in m.lower() for k in ("qwen3.8", "qwen3", "llama-4", "vision"))]
            groq_models = list(dict.fromkeys(["qwen/qwen3.8-27b", *vision_pref]))
        else:
            text_pref = [m for m in active_groq if any(k in m.lower() for k in ("qwen", "llama", "gpt-oss"))]
            groq_models = list(dict.fromkeys([*text_pref, "qwen/qwen3.8-27b"]))[:4]
        try:
            return call_openai_compat_json(
                "groq",
                "https://api.groq.com/openai/v1/chat/completions",
                groq_key,
                groq_models,
                prompt,
                media_files=media_files,
                temperature=temperature,
            )
        except Exception as exc:
            errors.append(str(exc))

    or_key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if or_key:
        or_models = (
            ["google/gemma-3-27b-it:free", "meta-llama/llama-4-scout:free"]
            if has_img
            else ["google/gemma-3-27b-it:free", "meta-llama/llama-3.3-70b-instruct:free"]
        )
        try:
            return call_openai_compat_json(
                "openrouter",
                "https://openrouter.ai/api/v1/chat/completions",
                or_key,
                or_models,
                prompt,
                media_files=media_files,
                temperature=temperature,
            )
        except Exception as exc:
            errors.append(str(exc))

    if os.environ.get("GEMINI_API_KEY", "").strip():
        try:
            return call_gemini_json(prompt, media_files=media_files, temperature=temperature)
        except Exception as exc:
            errors.append(str(exc))

    if not errors:
        raise EnvironmentError("No AI provider configured (GROQ_API_KEY, OPENROUTER_API_KEY, or GEMINI_API_KEY).")
    raise RuntimeError(" | ".join(errors))

NSFW_BLOCK_RE = re.compile(
    r"\b(boob|boobs|boobies|naked|nude|nudist|gyat|gooner|freaky|sex|porn|onlyfans|bouncing)\b",
    flags=re.IGNORECASE,
)
SPOILER_BLOCK_RE = re.compile(
    r"\b(ending|true ending|final mission|finale|dies|killed|leak|leaked|datamine|credits)\b",
    flags=re.IGNORECASE,
)


def list_gemini_models(api_key: str) -> list[str]:
    """Query /v1beta/models and return prioritized generateContent Gemini models."""
    url = f"https://generativelanguage.googleapis.com/v1beta/models?key={urllib.parse.quote(api_key)}"
    with urllib.request.urlopen(url, timeout=20) as resp:
        models = json.loads(resp.read().decode("utf-8")).get("models", [])
    eligible = [
        m["name"].replace("models/", "")
        for m in models
        if "generateContent" in (m.get("supportedGenerationMethods") or [])
        and "gemini" in m.get("name", "").lower()
        and not any(
            bad in m.get("name", "").lower()
            for bad in ("embedding", "imagen", "veo", "tts", "robotics", "computer-use", "image-generation")
        )
    ]
    flash_main = sorted([m for m in eligible if "flash" in m.lower() and "lite" not in m.lower()], reverse=True)
    flash_lite = sorted([m for m in eligible if "flash" in m.lower() and "lite" in m.lower()], reverse=True)
    others = sorted([m for m in eligible if "flash" not in m.lower()], reverse=True)
    ordered = flash_main + flash_lite + others
    return ordered or [GEMINI_MODEL]


def call_gemini_json(
    prompt: str,
    media_files: list[tuple[str, Path]] | None = None,
    temperature: float = 0.2,
) -> dict[str, Any]:
    """Call Gemini REST API with retry on 429/503/timeouts and fallback across available models."""
    global _RESOLVED_MODEL
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise EnvironmentError("GEMINI_API_KEY not set.")

    parts: list[dict[str, Any]] = [{"text": prompt}]
    for mime, path in media_files or []:
        b64 = base64.b64encode(path.read_bytes()).decode("ascii")
        parts.append({"inline_data": {"mime_type": mime, "data": b64}})

    body = {
        "contents": [{"parts": parts}],
        "generationConfig": {
            "response_mime_type": "application/json",
            "temperature": temperature,
        },
    }

    candidates: list[str] = []
    if _RESOLVED_MODEL and ":" not in _RESOLVED_MODEL:
        candidates.append(_RESOLVED_MODEL)
    try:
        for m in list_gemini_models(api_key):
            if m not in candidates:
                candidates.append(m)
    except Exception:
        pass
    if GEMINI_MODEL not in candidates:
        candidates.append(GEMINI_MODEL)

    last_err = "unknown error"
    resp_json: dict[str, Any] | None = None
    for idx, model_name in enumerate(candidates[:5]):
        # Try fast failover (1 attempt on primary if other models exist, 2 attempts otherwise)
        waits = (0,) if (idx == 0 and len(candidates) > 1) else (2, 0)
        for wait_s in waits:
            url = (
                f"https://generativelanguage.googleapis.com/v1beta/models/"
                f"{model_name}:generateContent?key={urllib.parse.quote(api_key)}"
            )
            req = urllib.request.Request(
                url,
                data=json.dumps(body).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=40) as resp:
                    resp_json = json.loads(resp.read().decode("utf-8"))
                _RESOLVED_MODEL = model_name
                break
            except urllib.error.HTTPError as exc:
                err = exc.read().decode("utf-8", errors="replace")
                last_err = f"Gemini HTTP {exc.code} ({model_name}): {err}"
                if exc.code == 404:
                    break  # Try next model immediately
                if exc.code in (429, 500, 503) and wait_s > 0:
                    import time
                    time.sleep(wait_s)
                    continue
                if exc.code in (429, 500, 503):
                    break  # Exhausted retries on this model; try fallback model
                raise RuntimeError(last_err) from None
            except (TimeoutError, urllib.error.URLError, OSError) as exc:
                last_err = f"Gemini network/timeout ({model_name}): {exc}"
                if wait_s > 0:
                    import time
                    time.sleep(wait_s)
                    continue
                break  # Move to next model on timeout/socket error
        if resp_json is not None:
            break

    if resp_json is None:
        raise RuntimeError(last_err)

    cands = resp_json.get("candidates") or []
    if not cands:
        raise RuntimeError(f"Gemini returned no candidates: {resp_json}")
    text = cands[0]["content"]["parts"][0]["text"]
    return json.loads(text)


def sync_ledger_to_scoreboard() -> int:
    """Ensure every live submission in publish_ledger.json has a row in scoreboard.csv."""
    if not LEDGER_PATH.exists() or not SCOREBOARD_PATH.exists():
        return 0
    ledger = fp.load_json(LEDGER_PATH, {"submissions": []})
    with SCOREBOARD_PATH.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        fieldnames = reader.fieldnames or []
        rows = list(reader)

    existing = {(r.get("post_id"), (r.get("platform") or "").lower()) for r in rows}
    now_utc = dt.datetime.now(dt.timezone.utc)
    added = 0

    for sub in ledger.get("submissions", []):
        pid = sub.get("post_id", "")
        plat = (sub.get("platform") or "").lower()
        if not pid or not plat or (pid, plat) in existing:
            continue
        sched_utc = fp.parse_iso_dt(sub["target_time_utc"]) if sub.get("target_time_utc") else now_utc
        if sched_utc > now_utc:
            continue  # Still scheduled in the future

        sched_ist = sched_utc.astimezone(IST_TZ)
        res = sub.get("result") or {}
        notes_parts = []
        if res.get("url"):
            notes_parts.append(f"url={res['url']}")
        if res.get("media_id"):
            notes_parts.append(f"ig_media_id={res['media_id']}")

        spec_path = CLIPS_DIR / f"{pid}.json"
        hook_txt = ""
        credit_txt = ""
        if spec_path.exists():
            spec = json.loads(spec_path.read_text(encoding="utf-8"))
            hook_txt = spec.get("teaser_text", "")
            credit_txt = spec.get("credit", "")

        rows.append(
            {
                "post_id": pid,
                "date": sched_ist.strftime("%Y-%m-%d"),
                "time": sched_ist.strftime("%H:%M"),
                "platform": plat,
                "pillar": "gta6_funny",
                "format": "stack",
                "hook": hook_txt,
                "length_sec": "15",
                "credit": credit_txt,
                "views_12h": "",
                "views_24h": "",
                "views_72h": "",
                "likes": "",
                "reposts_or_shares": "",
                "replies_or_comments": "",
                "saves_or_bookmarks": "",
                "followers_at_read": "",
                "test_name": "",
                "notes": "; ".join(notes_parts),
            }
        )
        existing.add((pid, plat))
        added += 1

    if added:
        with SCOREBOARD_PATH.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)
    return added


def fetch_channel_followers() -> dict[str, int]:
    """Fetch latest YouTube subscriber count and Instagram follower count if tokens exist."""
    counts: dict[str, int] = {}
    yt_id = fp.ALLOWED_ACCOUNTS.get("youtube", "")
    if yt_id and not yt_id.startswith("REPLACE_") and all(
        os.environ.get(k, "").strip() for k in ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN")
    ):
        try:
            tok = fp.get_yt_access_token()
            req = urllib.request.Request(
                f"https://www.googleapis.com/youtube/v3/channels?part=statistics&id={urllib.parse.quote(yt_id)}",
                headers={"Authorization": f"Bearer {tok}"},
            )
            with urllib.request.urlopen(req, timeout=20) as resp:
                items = json.loads(resp.read().decode("utf-8")).get("items", [])
            if items:
                counts["youtube"] = int(items[0]["statistics"].get("subscriberCount", 0))
        except Exception:
            pass

    ig_id = fp.ALLOWED_ACCOUNTS.get("instagram", "")
    ig_tok = os.environ.get("IG_ACCESS_TOKEN", "").strip()
    if ig_id and not ig_id.startswith("REPLACE_") and ig_tok:
        try:
            host = "https://graph.facebook.com/v22.0" if ig_tok.startswith("EA") else "https://graph.instagram.com/v22.0"
            url = f"{host}/{ig_id}?fields=followers_count&access_token={urllib.parse.quote(ig_tok)}"
            with urllib.request.urlopen(url, timeout=20) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            if "followers_count" in data:
                counts["instagram"] = int(data["followers_count"])
        except Exception:
            pass
    return counts


def update_followers_in_scoreboard(counts: dict[str, int]) -> None:
    if not counts or not SCOREBOARD_PATH.exists():
        return
    with SCOREBOARD_PATH.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        fieldnames = reader.fieldnames or []
        rows = list(reader)
    changed = False
    for r in reversed(rows):
        plat = (r.get("platform") or "").lower()
        if plat in counts and not (r.get("followers_at_read") or "").strip():
            r["followers_at_read"] = str(counts[plat])
            changed = True
    if changed:
        with SCOREBOARD_PATH.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)


def run_learn_step() -> str | None:
    """Step 3: Pick 1 question from latest data, study primary sources, log to learning.md."""
    if not has_ai_configured():
        return None
    today_str = dt.datetime.now(IST_TZ).strftime("%Y-%m-%d")
    existing = LEARNING_PATH.read_text(encoding="utf-8") if LEARNING_PATH.exists() else ""
    if f"## {today_str} — Cloud Research Pass" in existing:
        return None  # At most 1 research entry per day to avoid noise

    sb_preview = SCOREBOARD_PATH.read_text(encoding="utf-8")[:2500] if SCOREBOARD_PATH.exists() else ""
    prompt = (
        "You are the CEO of a GTA 6 faceless clipping page on Instagram Reels & YouTube Shorts.\n"
        "Review this scoreboard snapshot and current learning.md, pick ONE specific open question, "
        "reason from primary platform mechanics (IG Sends/Reach & Material Edit; YT Viewed% & APV loop; "
        "Benign Violation humor; Berger & Milkman arousal), mark anything unconfirmed as UNVERIFIED, "
        "and return JSON: {\"question\": \"...\", \"finding\": \"...\", \"action\": \"...\"}.\n\n"
        f"Scoreboard:\n{sb_preview}\n\nRecent learning.md:\n{existing[-1800:]}"
    )
    try:
        res = call_ai_json(prompt)
        entry = (
            f"\n## {today_str} — Cloud Research Pass\n"
            f"- **Question:** {res.get('question', '')}\n"
            f"- **Finding:** {res.get('finding', '')}\n"
            f"- **Action:** {res.get('action', '')}\n"
        )
        LEARNING_PATH.write_text(existing.rstrip() + "\n" + entry, encoding="utf-8")
        return res.get("question")
    except Exception as exc:
        msg = f"LEARN step skipped: {exc}"
        print(msg)
        RUN_NOTES.append(msg)
        return None


def fetch_twitch_24h_gta6_clips(limit: int = 30) -> list[dict[str, Any]]:
    """Query fresh (<24h) English GTA 6 Twitch clips (Helix if keys set, else public Twitch directory)."""
    cid = os.environ.get("TWITCH_CLIENT_ID", "").strip()
    csec = os.environ.get("TWITCH_CLIENT_SECRET", "").strip()
    if cid and csec:
        try:
            tok_req = urllib.request.Request(
                "https://id.twitch.tv/oauth2/token",
                data=urllib.parse.urlencode(
                    {"client_id": cid, "client_secret": csec, "grant_type": "client_credentials"}
                ).encode("utf-8"),
                method="POST",
            )
            with urllib.request.urlopen(tok_req, timeout=15) as resp:
                tok = json.loads(resp.read().decode("utf-8"))["access_token"]
            started_at = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=22)).isoformat().replace("+00:00", "Z")
            # Grand Theft Auto VI game lookup
            g_req = urllib.request.Request(
                "https://api.twitch.tv/helix/games?name=" + urllib.parse.quote("Grand Theft Auto VI"),
                headers={"Client-Id": cid, "Authorization": f"Bearer {tok}"},
            )
            with urllib.request.urlopen(g_req, timeout=15) as resp:
                gdata = json.loads(resp.read().decode("utf-8")).get("data", [])
            if gdata:
                gid = gdata[0]["id"]
                c_req = urllib.request.Request(
                    f"https://api.twitch.tv/helix/clips?game_id={gid}&started_at={started_at}&first={limit}",
                    headers={"Client-Id": cid, "Authorization": f"Bearer {tok}"},
                )
                with urllib.request.urlopen(c_req, timeout=15) as resp:
                    clips = json.loads(resp.read().decode("utf-8")).get("data", [])
                return [
                    {
                        "url": c["url"],
                        "title": c["title"],
                        "created_at": c["created_at"],
                        "duration": c["duration"],
                        "views": c["view_count"],
                        "broadcaster": c["broadcaster_name"].lower(),
                    }
                    for c in clips
                    if c.get("language") == "en"
                ]
        except Exception:
            pass

    query = """
    query ClipsDirectory($gameName: String!, $limit: Int!, $criteria: GameClipsInput) {
      game(name: $gameName) {
        clips(first: $limit, criteria: $criteria) {
          edges {
            node {
              url title viewCount createdAt durationSeconds
              broadcaster { login displayName }
            }
          }
        }
      }
    }
    """
    last_gql_err: Exception | None = None
    for criteria in ({"filter": "LAST_DAY"}, {"filter": "LAST_WEEK", "languages": ["EN"]}):
        payload = [{
            "operationName": "ClipsDirectory",
            "variables": {
                "gameName": "Grand Theft Auto VI",
                "limit": limit,
                "criteria": criteria,
            },
            "query": query,
        }]
        req = urllib.request.Request(
            "https://gql.twitch.tv/gql",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Client-Id": "kimne78kx3ncx6brgo4mv6wki5h1ko", "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            root = data[0] if isinstance(data, list) and data else {}
            if root.get("errors"):
                raise RuntimeError(f"Twitch GQL errors ({criteria['filter']}): {root['errors']}")
            game_obj = (root.get("data") or {}).get("game") or {}
            edges = (game_obj.get("clips") or {}).get("edges") or []
            if edges:
                return [
                    {
                        "url": e["node"]["url"],
                        "title": e["node"]["title"],
                        "created_at": e["node"]["createdAt"],
                        "duration": e["node"]["durationSeconds"],
                        "views": e["node"]["viewCount"],
                        "broadcaster": ((e["node"].get("broadcaster") or {}).get("login") or "unknown").lower(),
                    }
                    for e in edges
                    if e.get("node")
                ]
        except Exception as exc:
            last_gql_err = exc
    if last_gql_err:
        raise last_gql_err
    return []


def fetch_youtube_today_gta6_clips(limit: int = 24) -> list[dict[str, Any]]:
    """Query YouTube (<4min) for fresh GTA 6 bugs, glitches, funny moments & mind-blowing clips."""
    queries = [
        "gta 6 glitch bug funny",
        "gta 6 funny moments physics",
        "gta 6 crazy insane moment clip",
        "gta 6 clip",
    ]
    today_iso = dt.datetime.now(dt.timezone.utc).isoformat()
    results: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for sp_code in ("EgYIAhABGAE%3D", "EgYIAxABGAE%3D"):  # Today <4m, then This Week <4m if needed
        if len(results) >= 6:
            break
        for q in queries:
            search_url = f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(q)}&sp={sp_code}"
            try:
                out = subprocess.check_output(
                    ["yt-dlp", "--flat-playlist", "--dump-json", "--playlist-end", "8", "--no-warnings", search_url],
                    text=True,
                    timeout=35,
                )
            except Exception:
                continue
            for line in out.splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    item = json.loads(line)
                except json.JSONDecodeError:
                    continue
                vid = item.get("id") or ""
                url = item.get("webpage_url") or item.get("url") or (f"https://www.youtube.com/watch?v={vid}" if vid else "")
                dur = float(item.get("duration") or 0)
                if not url or not vid or vid in seen_ids or "/shorts/" in url or dur < 14 or dur > 65:
                    continue
                seen_ids.add(vid)
                uploader = re.sub(r"[^a-zA-Z0-9_]", "", item.get("channel") or item.get("uploader") or "creator").lower() or "creator"
                results.append(
                    {
                        "url": url,
                        "title": item.get("title") or "GTA 6 Clip",
                        "created_at": today_iso,
                        "duration": dur,
                        "views": int(item.get("view_count") or 0),
                        "broadcaster": uploader,
                        "source": "YouTube",
                    }
                )
                if len(results) >= limit:
                    return results
    return results


def already_seen_sources() -> set[str]:
    seen: set[str] = set()
    for p in (LOG_PATH, APPROVED_QUEUE_PATH):
        if p.exists():
            txt = p.read_text(encoding="utf-8")
            seen.update(re.findall(r"https://www\.twitch\.tv/\S+/clip/[^\s\)`\"']+", txt))
            seen.update(re.findall(r"https://www\.youtube\.com/watch\?v=[^\s\)`\"']+", txt))
    return seen


def next_post_id(queue: list[dict[str, Any]]) -> str:
    nums = []
    for item in queue:
        m = re.match(r"GTA-(\d+)", item.get("post_id", ""))
        if m:
            nums.append(int(m.group(1)))
    if LOG_PATH.exists():
        for m in re.findall(r"GTA-(\d+)", LOG_PATH.read_text(encoding="utf-8")):
            nums.append(int(m))
    return f"GTA-{(max(nums, default=0) + 1):03d}"


def next_open_slot_ist(queue: list[dict[str, Any]]) -> str | None:
    """Return the next open 05:00 IST or 18:00 IST slot (only queues up to 2 days ahead)."""
    taken = {item.get("scheduled_time_ist") for item in queue}
    for slot in fp.next_daily_slots(days=2):
        if slot not in taken:
            return slot
    return None


def append_reject(url: str, broadcaster: str, reason: str) -> None:
    today = dt.datetime.now(IST_TZ).strftime("%Y-%m-%d")
    line = f"- `{today}` | `{url}` (`@{broadcaster}`) — Rejected: {reason}\n"
    txt = LOG_PATH.read_text(encoding="utf-8") if LOG_PATH.exists() else ""
    LOG_PATH.write_text(txt.rstrip() + "\n" + line, encoding="utf-8")


def append_approved_log(
    post_id: str,
    slot_ist: str,
    cand: dict[str, Any],
    plan: dict[str, Any],
    proof_rel: str,
) -> None:
    txt = LOG_PATH.read_text(encoding="utf-8") if LOG_PATH.exists() else ""
    src_plat = "YouTube" if "youtu" in cand.get("url", "") else "Twitch"
    block = (
        f"\n### {post_id} — @{cand['broadcaster']} (Cloud Auto-Cut)\n"
        f"- **Date / Time (IST):** `{slot_ist}` (queued)\n"
        f"- **Approval:** **CLOUD AUTO-APPROVED** (Vision QA passed)\n"
        f"- **Source URL & Created At:** `{cand['url']}` (`{cand['created_at']}`)\n"
        f"- **Credit:** `@{cand['broadcaster']} ({src_plat})`\n"
        f"- **Proof Frame:** [{Path(proof_rel).name}]({proof_rel}) ({plan.get('proof_cue', '')})\n"
        f"- **Pillar / Experiment:** {plan.get('pillar', 'gta6_funny')}\n"
        f"- **Send Test:** {plan.get('send_test', '')}\n"
        f"- **Hook Text:** `\"{plan.get('teaser_text', '')}\"`\n"
        f"- **YT Title:** `{plan.get('yt_title', '')}`\n"
        f"- **Caption:** `{plan.get('caption', '').splitlines()[0]}`\n"
        f"- **IG First Comment:** `{plan.get('ig_first_comment', '')}`\n"
        f"- **Live Links:** `IG: queued | YT: queued`\n"
    )
    marker = "## Scout Rejects Log"
    if marker in txt:
        head, tail = txt.split(marker, 1)
        LOG_PATH.write_text(head.rstrip() + "\n" + block + "\n---\n\n" + marker + tail, encoding="utf-8")
    else:
        LOG_PATH.write_text(txt + block, encoding="utf-8")


def scout_verify_cut_one() -> str | None:
    """Steps 4-7: Scout fresh clips, transcribe with faster-whisper, verify with AI Vision, cut, QA, queue."""
    if not has_ai_configured():
        msg = "No AI provider configured (GITHUB_TOKEN/GROQ_API_KEY/GEMINI_API_KEY) — skipping scout/cut."
        print(msg)
        RUN_NOTES.append(msg)
        return None

    queue = fp.load_json(APPROVED_QUEUE_PATH, [])
    now_utc = dt.datetime.now(dt.timezone.utc)
    pending_count = sum(
        1 for q in queue if fp.parse_iso_dt(q["scheduled_time_ist"]) > now_utc
    )
    if pending_count >= 4:
        msg = f"Queue buffer full ({pending_count} upcoming clips) — skipping scout."
        print(msg)
        RUN_NOTES.append(msg)
        return None

    slot_ist = next_open_slot_ist(queue)
    if not slot_ist:
        msg = "All 05:00/18:00 IST slots in next 2 days are filled."
        print(msg)
        RUN_NOTES.append(msg)
        return None

    tw_cands: list[dict[str, Any]] = []
    yt_cands: list[dict[str, Any]] = []
    try:
        tw_cands = fetch_twitch_24h_gta6_clips(limit=25)
    except Exception as exc:
        msg = f"Twitch scout failed: {exc}"
        print(msg)
        RUN_NOTES.append(msg)
    try:
        yt_cands = fetch_youtube_today_gta6_clips(limit=20)
    except Exception as exc:
        msg = f"YouTube scout failed: {exc}"
        print(msg)
        RUN_NOTES.append(msg)

    seen = already_seen_sources()
    bug_re = re.compile(r"\b(bug|glitch|physics|funny|insane|crazy|mind.?blow|fail|broken|wtf|launch|fling|ragdoll|karma|chase|stunt)\b", re.I)
    tw_cands.sort(key=lambda c: (bool(bug_re.search(c.get("title", ""))), int(c.get("views") or 0)), reverse=True)
    yt_cands.sort(key=lambda c: (bool(bug_re.search(c.get("title", ""))), int(c.get("views") or 0)), reverse=True)

    # Interleave YouTube + Twitch so both platforms get scouted every cycle
    candidates: list[dict[str, Any]] = []
    for i in range(max(len(tw_cands), len(yt_cands))):
        if i < len(yt_cands):
            candidates.append(yt_cands[i])
        if i < len(tw_cands):
            candidates.append(tw_cands[i])

    eligible_count = sum(
        1 for c in candidates if c["url"] not in seen and 14 <= float(c.get("duration") or 0) <= 65
    )
    if eligible_count == 0:
        RUN_NOTES.append(f"0 eligible unseen 14-65s clips (yt={len(yt_cands)}, tw={len(tw_cands)})")
        return None

    with tempfile.TemporaryDirectory(prefix="cloud_scout_") as tmp:
        tmp_dir = Path(tmp)
        checked = 0
        for cand in candidates:
            if checked >= 3:
                break
            url = cand["url"]
            title = cand["title"]
            dur = float(cand.get("duration") or 0)
            if url in seen or dur < 14 or dur > 65:
                continue
            if NSFW_BLOCK_RE.search(title) or SPOILER_BLOCK_RE.search(title):
                append_reject(url, cand["broadcaster"], "title blocked by NSFW/spoiler filter")
                seen.add(url)
                continue

            checked += 1
            raw_mp4 = tmp_dir / f"cand_{checked}.mp4"
            try:
                subprocess.run(
                    ["yt-dlp", "-o", str(raw_mp4), url, "--no-warnings", "--quiet"],
                    check=True,
                    timeout=60,
                )
            except Exception as exc:
                append_reject(url, cand["broadcaster"], f"download failed: {exc}")
                continue

            probe = clip_mod.probe_video(raw_mp4)
            v_dur = probe["video_duration"]
            # Build 2s contact sheet (resized to JPG for Gemini) + mid grid frame + mp3
            sheet_png = tmp_dir / f"sheet_{checked}.png"
            sheet_jpg = tmp_dir / f"sheet_{checked}.jpg"
            grid_jpg = tmp_dir / f"grid_{checked}.jpg"
            mp3_path = tmp_dir / f"audio_{checked}.mp3"

            res_out = subprocess.check_output(
                ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0", str(raw_mp4)],
                text=True,
            ).strip()
            src_w, src_h = [int(x) for x in res_out.split(",")]

            clip_mod.make_contact_sheet(raw_mp4, sheet_png, interval=2.0, cols=4)
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-i", str(sheet_png), "-vf", "scale='min(960,iw)':-2", "-q:v", "5", str(sheet_jpg)],
                check=True,
            )
            build_numbered_grid_image(raw_mp4, v_dur * 0.6, grid_jpg, src_w, src_h)
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-i", str(raw_mp4), "-vn", "-acodec", "libmp3lame", "-q:a", "4", str(mp3_path)],
                check=True,
            )

            whisper_segs = transcribe_audio_segments(mp3_path)
            transcript_text = " ".join(s["text"] for s in whisper_segs)
            if transcript_text and (NSFW_BLOCK_RE.search(transcript_text) or SPOILER_BLOCK_RE.search(transcript_text)):
                append_reject(url, cand["broadcaster"], "transcript blocked by NSFW/spoiler filter")
                seen.add(url)
                continue
            transcript_lines = "\n".join(
                f"[{s['start']:.2f}-{s['end']:.2f}] {s['text']}" for s in whisper_segs
            ) or "(no speech detected or ASR skipped)"

            prompt = (
                f"Evaluate this {src_w}x{src_h} ({v_dur:.1f}s) clip from @{cand['broadcaster']} ('{title}') "
                "for a GTA 6 viral shorts/reels page focused on: **bugs, glitches, funny physics/movements, "
                "mind-blowing moments, and chaotic funny reactions**.\n"
                f"Whisper audio transcript (source seconds):\n{transcript_lines}\n\n"
                f"CRITICAL COORDINATE GUIDE ({src_w}x{src_h}): The grid image shows bold yellow major lines (200px apart) "
                "with white-on-black pixel numbers printed across the top (X) and left edge (Y), plus cyan 100px midlines.\n"
                "REJECT immediately if ANY apply: not real GTA 6 (e.g. GTA V / FiveM), VTuber avatar, sexual/NSFW, animal harm, "
                "slurs, story ending spoiler, pre-edited vertical, or boring/weak (not a real bug/glitch/funny movement/mind-blowing moment).\n"
                "LAYOUT CHOICE:\n"
                "- If there IS a clearly visible human facecam: set has_facecam=true and give facecam [x,y,w,h] (~1.8:1 wide, w ≈ 1.8*h, "
                "centering their FULL HEAD — eyes, nose, mouth, forehead — NEVER the minimap/HUD/shoulder) + game [x,y,w,h] excluding facecam.\n"
                "- If there is NO human facecam (pure no-cam GTA 6 bug / glitch / physics break / mind-blowing moment): "
                "set has_facecam=false, facecam=null, and game=[0, 0, src_w, src_h] (or main 16:9 area without borders/watermarks).\n"
                "If ACCEPTED, design a 12-16s payoff-first edit in source seconds:\n"
                "- teaser {start,end} (2-3.5s from payoff/end), teaser_text (ALL CAPS, no emoji, includes GTA 6/GLITCH/LUCIA/JASON)\n"
                "- keep [[start,end], ...] (aim 8+ s before payoff returns)\n"
                "- 1 freeze {at,duration,text} OR slowmo {start,end,speed} + optional punchlines (no emoji in burned text)\n"
                "- srt_cues: proofread Whisper transcript words ONLY (never invent speech!)\n"
                "- caption_hook (1-6 word friend joke + 1 emoji, NO Credit/hashtags), yt_title (<70 chars), "
                "ig_first_comment (debate question), send_test, proof_timestamp_sec, proof_cue.\n"
                "Return JSON strictly:\n"
                "{\"accept\": bool, \"reject_reason\": \"...\", \"has_facecam\": bool, \"proof_timestamp_sec\": float, \"proof_cue\": \"...\", "
                "\"send_test\": \"...\", \"pillar\": \"...\", \"facecam\": [x,y,w,h] or null, \"game\": [x,y,w,h], "
                "\"teaser\": {\"start\": float, \"end\": float}, \"teaser_text\": \"...\", "
                "\"keep\": [[float, float]], \"freeze\": [{\"at\": float, \"duration\": float, \"text\": \"...\"}], "
                "\"punchlines\": [{\"start\": float, \"end\": float, \"text\": \"...\"}], "
                "\"srt_cues\": [{\"start\": float, \"end\": float, \"text\": \"...\"}], "
                "\"caption_hook\": \"...\", \"yt_title\": \"...\", \"ig_first_comment\": \"...\"}"
            )
            media_payload: list[tuple[str, Path]] = [
                ("image/jpeg", sheet_jpg),
                ("image/jpeg", grid_jpg),
            ]
            if not whisper_segs and os.environ.get("GEMINI_API_KEY", "").strip():
                media_payload.append(("audio/mp3", mp3_path))
            try:
                plan = call_ai_json(prompt, media_files=media_payload)
            except Exception as exc:
                msg = f"AI inspect error on {url}: {exc}"
                print(msg)
                RUN_NOTES.append(msg)
                continue

            if isinstance(plan, list):
                plan = plan[0] if (plan and isinstance(plan[0], dict)) else {}
            if not isinstance(plan, dict):
                append_reject(url, cand["broadcaster"], "AI scout returned invalid JSON structure")
                continue

            if not plan.get("accept"):
                append_reject(url, cand["broadcaster"], plan.get("reject_reason", "rejected by AI scout"))
                continue

            if not (plan.get("srt_cues")) and whisper_segs:
                plan["srt_cues"] = whisper_segs

            post_id = next_post_id(queue)
            CLIPS_DIR.mkdir(parents=True, exist_ok=True)
            PROOF_DIR.mkdir(parents=True, exist_ok=True)

            # Save proof frame
            proof_ts = float(plan.get("proof_timestamp_sec") or v_dur * 0.5)
            proof_path = PROOF_DIR / f"{post_id}_proof.png"
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-ss", f"{proof_ts:.2f}", "-i", str(raw_mp4), "-frames:v", "1", str(proof_path)],
                check=True,
            )

            # Write SRT (skip invalid timestamps cleanly)
            srt_path = CLIPS_DIR / f"{post_id}.srt"
            srt_lines = []
            def fmt_srt(sec_val: float) -> str:
                tot = max(0.0, sec_val)
                h, rem = divmod(tot, 3600)
                m, s = divmod(rem, 60)
                return f"{int(h):02d}:{int(m):02d}:{int(s):02d},{int((s - int(s))*1000):03d}"
            cue_idx = 0
            for c in (plan.get("srt_cues") or []):
                c0 = max(0.0, min(v_dur, float(c.get("start", 0))))
                c1 = max(0.0, min(v_dur, float(c.get("end", 0))))
                ctext = (c.get("text") or "").strip()
                if c1 > c0 and ctext:
                    cue_idx += 1
                    srt_lines.append(f"{cue_idx}\n{fmt_srt(c0)} --> {fmt_srt(c1)}\n{ctext}\n\n")
            srt_path.write_text("".join(srt_lines), encoding="utf-8")

            src_plat = "YouTube" if "youtu" in url else "Twitch"
            raw_teaser = plan.get("teaser") or {}
            t_start = max(0.0, min(v_dur - 1.5, float(raw_teaser.get("start", max(0.0, v_dur - 3.0)))))
            t_end = max(t_start + 1.5, min(v_dur, float(raw_teaser.get("end", v_dur))))
            raw_keep = [
                [max(0.0, min(v_dur, float(k[0]))), max(0.0, min(v_dur, float(k[1])))]
                for k in (plan.get("keep") or [])
                if isinstance(k, (list, tuple)) and len(k) >= 2 and float(k[1]) > float(k[0]) + 0.3
            ]
            if not raw_keep:
                raw_keep = [[max(0.0, round(v_dur - 13.0, 2)), round(v_dur, 2)]]

            use_stack = bool(plan.get("has_facecam", True) and isinstance(plan.get("facecam"), (list, tuple)) and len(plan["facecam"]) == 4)
            spec_path = CLIPS_DIR / f"{post_id}.json"
            spec = {
                "src": str(raw_mp4),
                "out": f"{post_id}.mp4",
                "credit": f"@{cand['broadcaster']} ({src_plat})",
                "layout": "stack" if use_stack else "full",
                "facecam": _clamp_box(plan["facecam"], src_w, src_h) if use_stack else None,
                "game": _clamp_box(plan.get("game") or [0, 0, src_w, src_h], src_w, src_h),
                "teaser": {"start": round(t_start, 2), "end": round(t_end, 2)},
                "teaser_text": clip_mod.EMOJI_RE.sub("", plan.get("teaser_text") or "GTA 6 INSANE MOMENT").strip(),
                "keep": raw_keep,
                "freeze": plan.get("freeze") or [],
                "punchlines": [
                    {**p, "text": clip_mod.EMOJI_RE.sub("", (p.get("text") or "")).strip()}
                    for p in (plan.get("punchlines") or [])
                    if isinstance(p, dict) and (p.get("text") or "").strip()
                ],
                "subtitles": f"{post_id}.srt",
                "volume": 1.35,
            }
            spec_path.write_text(json.dumps(spec, indent=2), encoding="utf-8")

            try:
                clip_mod.render_clip(spec_path, strip_emoji=True, qa_frames=True)
            except Exception as exc:
                append_reject(url, cand["broadcaster"], f"render failed: {exc}")
                spec_path.unlink(missing_ok=True)
                srt_path.unlink(missing_ok=True)
                proof_path.unlink(missing_ok=True)
                continue

            # Step 7: QA frames visual check (stitch Hook+Payoff+End into 1 compact JPEG for low token cost)
            qa_dir = CLIPS_DIR / f"{post_id}_qa"
            qa_pngs = [p for p in [qa_dir / "qa_hook.png", qa_dir / "qa_payoff.png", qa_dir / "qa_end.png"] if p.exists()]
            qa_imgs: list[tuple[str, Path]] = []
            if qa_pngs:
                qa_panel = tmp_dir / "qa_panel.jpg"
                if len(qa_pngs) > 1:
                    ff_inputs: list[str] = []
                    filters = []
                    for i, p in enumerate(qa_pngs):
                        ff_inputs.extend(["-i", str(p)])
                        filters.append(f"[{i}:v]scale=360:640[s{i}]")
                    stitched = "".join(f"[s{i}]" for i in range(len(qa_pngs)))
                    subprocess.run(
                        ["ffmpeg", "-y", "-v", "error", *ff_inputs, "-filter_complex", f"{';'.join(filters)};{stitched}hstack=inputs={len(qa_pngs)}", "-q:v", "5", str(qa_panel)],
                        check=True,
                    )
                else:
                    subprocess.run(
                        ["ffmpeg", "-y", "-v", "error", "-i", str(qa_pngs[0]), "-vf", "scale=360:640", "-q:v", "5", str(qa_panel)],
                        check=True,
                    )
                qa_imgs.append(("image/jpeg", qa_panel))
            try:
                if use_stack:
                    qa_prompt = (
                        f"This side-by-side image shows 3 QA frames (hook | payoff | end) rendered by our pipeline for @{cand['broadcaster']}. "
                        "STEP 1 (FACECAM CHECK): Look ONLY at the TOP 30% panel of each frame. Is a clearly visible human streamer FACE "
                        "(eyes, nose, mouth, full head NOT cut off — NOT a game minimap/UI/shoulder/gameplay wall) centered in that top panel? "
                        "Set has_clear_face=false immediately if NOT! "
                        f"STEP 2 (LAYOUT CHECK): OUR OWN top uppercase teaser banner, bottom attribution line ('Credit: @{cand['broadcaster']} ({src_plat})'), "
                        "and bottom-center white/yellow dialogue subtitles ARE EXPECTED — do NOT fail for them! "
                        "Fail ONLY if text overlaps the streamer's face inside the top facecam, if an uncropped ORIGINAL third-party "
                        "TikTok/Kick/YouTube watermark or foreign burned-in subtitles remain, or if the bottom game crop looks broken. "
                        "Return JSON: {\"has_clear_face\": bool, \"pass\": bool, \"reason\": \"...\"}."
                    )
                else:
                    qa_prompt = (
                        f"This side-by-side image shows 3 QA frames (hook | payoff | end) of a pure no-facecam gameplay clip rendered by our pipeline for @{cand['broadcaster']}. "
                        f"OUR OWN top uppercase teaser banner, bottom attribution line ('Credit: @{cand['broadcaster']} ({src_plat})'), "
                        "and bottom-center dialogue subtitles ARE EXPECTED — do NOT fail for them! "
                        "Set has_clear_face=true (not needed for full gameplay) and pass=true unless an uncropped ORIGINAL third-party "
                        "TikTok/Reels watermark or foreign burned-in subtitles remain or gameplay looks broken/cropped off. "
                        "Return JSON: {\"has_clear_face\": bool, \"pass\": bool, \"reason\": \"...\"}."
                    )
                qa_res = call_ai_json(qa_prompt, media_files=qa_imgs)
            except Exception as exc:
                msg = f"AI QA error on {post_id}: {exc}"
                print(msg)
                RUN_NOTES.append(msg)
                (CLIPS_DIR / f"{post_id}.mp4").unlink(missing_ok=True)
                shutil.rmtree(qa_dir, ignore_errors=True)
                spec_path.unlink(missing_ok=True)
                srt_path.unlink(missing_ok=True)
                proof_path.unlink(missing_ok=True)
                continue
            if not qa_res.get("pass") or (use_stack and not qa_res.get("has_clear_face")):
                append_reject(url, cand["broadcaster"], f"QA failed: {qa_res.get('reason') or 'facecam missing/cropped'}")
                (CLIPS_DIR / f"{post_id}.mp4").unlink(missing_ok=True)
                shutil.rmtree(qa_dir, ignore_errors=True)
                spec_path.unlink(missing_ok=True)
                srt_path.unlink(missing_ok=True)
                proof_path.unlink(missing_ok=True)
                continue

            # Replace raw src path inside spec with placeholder so no /tmp paths are committed
            spec["src"] = f"source_{post_id}.mp4"
            spec_path.write_text(json.dumps(spec, indent=2), encoding="utf-8")

            caption_hook = (plan.get("caption_hook") or "gta 6 chaos hits different").strip().replace("\u2014", "-")
            caption_hook = fp.HASHTAG_RE.sub("", caption_hook)
            caption_hook = re.sub(r"\bcredit:\s*@\S+", "", caption_hook, flags=re.IGNORECASE)
            caption_hook = fp.BANNED_WORDS_RE.sub("", caption_hook).rstrip("?").strip() or "gta 6 chaos hits different"
            yt_title = fp.BANNED_WORDS_RE.sub("", (plan.get("yt_title") or "GTA 6 funny moment").strip().replace("\u2014", "-")).strip()[:95] or "GTA 6 funny moment"
            ig_first_comment = fp.BANNED_WORDS_RE.sub("", (plan.get("ig_first_comment") or "Who in your squad does this?").strip().replace("\u2014", "-")).strip() or "Who in your squad does this?"
            match = re.search(r"\d+", post_id)
            post_num = int(match.group(0)) if match else 1
            day_num = (post_num + 1) // 2
            next_day = day_num + 1
            is_part2 = (post_num % 2 == 0)
            part_str = " (PART 2)" if is_part2 else ""

            full_caption = (
                f"DAY {day_num}{part_str} - {caption_hook} 😭 "
                f"Waited 13 years and they did THIS 💀 "
                f"Follow for Day {next_day} 👇\n\n"
                f"Credit: @{cand['broadcaster']} ({src_plat})\n"
                f"#gta6 #gtavi #gta6clips #vice6clips #gaming"
            )
            try:
                fp.validate_text_rules(full_caption, yt_title, ig_first_comment, ["instagram", "youtube"])
            except Exception as exc:
                append_reject(url, cand["broadcaster"], f"caption/title linter failed: {exc}")
                (CLIPS_DIR / f"{post_id}.mp4").unlink(missing_ok=True)
                shutil.rmtree(qa_dir, ignore_errors=True)
                spec_path.unlink(missing_ok=True)
                srt_path.unlink(missing_ok=True)
                proof_path.unlink(missing_ok=True)
                continue

            plan["caption"] = full_caption
            plan["yt_title"] = yt_title
            plan["ig_first_comment"] = ig_first_comment
            queue.append(
                {
                    "post_id": post_id,
                    "approved": True,
                    "video": f"clips/{post_id}.mp4",
                    "platforms": ["instagram", "youtube"],
                    "scheduled_time_ist": slot_ist,
                    "yt_title": yt_title,
                    "caption": full_caption,
                    "ig_first_comment": ig_first_comment,
                }
            )
            APPROVED_QUEUE_PATH.write_text(json.dumps(queue, indent=2), encoding="utf-8")
            append_approved_log(post_id, slot_ist, cand, plan, f"proof_frames/{post_id}_proof.png")
            return f"{post_id} queued for {slot_ist}"

        RUN_NOTES.append(f"Scout checked {checked} of {len(candidates)} candidates; 0 approved")

    return None


def cleanup_published_media() -> list[str]:
    """Step 11: Remove rendered MP4s/QA dirs after BOTH IG and YT have published (>24h old)."""
    if not LEDGER_PATH.exists():
        return []
    ledger = fp.load_json(LEDGER_PATH, {"submissions": []})
    by_post: dict[str, list[dict[str, Any]]] = {}
    for s in ledger.get("submissions", []):
        by_post.setdefault(s.get("post_id", ""), []).append(s)

    now_utc = dt.datetime.now(dt.timezone.utc)
    removed: list[str] = []
    for pid, subs in by_post.items():
        plats = {s.get("platform") for s in subs}
        if not {"instagram", "youtube"}.issubset(plats):
            continue
        latest_t = max(fp.parse_iso_dt(s["target_time_utc"]) for s in subs if s.get("target_time_utc"))
        if (now_utc - latest_t).total_seconds() < 24 * 3600:
            continue
        mp4 = CLIPS_DIR / f"{pid}.mp4"
        qa_dir = CLIPS_DIR / f"{pid}_qa"
        if mp4.exists():
            mp4.unlink()
            removed.append(str(mp4.name))
        if qa_dir.exists():
            shutil.rmtree(qa_dir, ignore_errors=True)
            removed.append(str(qa_dir.name))
    return removed


def write_run_report(
    synced_rows: int,
    learned_q: str | None,
    queued_msg: str | None,
    published: list[str],
    cleaned: list[str],
    stuck_report: dict[str, Any],
) -> None:
    """Step 12: Write concise summary to reports/latest_run.md and GitHub Actions summary."""
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    now_ist = dt.datetime.now(IST_TZ)
    quiet_hours = now_ist.hour >= 23 or now_ist.hour < 7
    critical = bool(stuck_report.get("both_stuck_at_once"))

    configured = [
        k for k in ("GROQ_API_KEY", "OPENROUTER_API_KEY", "GEMINI_API_KEY")
        if os.environ.get(k, "").strip()
    ]
    lines = [
        f"# Cloud CEO Run — {now_ist.strftime('%Y-%m-%d %H:%M IST')}",
        f"- **Quiet Hours:** {'Yes (23:00-07:00 IST)' if quiet_hours else 'No'} | **Critical Alert:** {critical}",
        f"- **Published this run:** {', '.join(published) if published else 'None'}",
        f"- **Synced newly-live rows:** {synced_rows}",
        f"- **Learn question:** {learned_q or 'Skipped / already logged today'}",
        f"- **Scout/Cut:** {queued_msg or 'None queued this cycle'}",
        f"- **Cleanup:** {', '.join(cleaned) if cleaned else 'Nothing expired'}",
        f"- **Stuck actions:** {', '.join(stuck_report.get('actions', [])) or 'All clean'}",
        f"- **Model / Notes:** {_RESOLVED_MODEL or 'none'} (keys={','.join(configured) or 'none'}) | {'; '.join(RUN_NOTES) if RUN_NOTES else 'OK'}",
    ]
    report_txt = "\n".join(lines) + "\n"
    (REPORTS_DIR / "latest_run.md").write_text(report_txt, encoding="utf-8")

    gh_summary = os.environ.get("GITHUB_STEP_SUMMARY", "").strip()
    if gh_summary:
        Path(gh_summary).write_text(report_txt, encoding="utf-8")

    # Optional user-supplied webhook (only alerts during daytime, 07:00 IST recap, or critical break)
    webhook = os.environ.get("NOTIFY_WEBHOOK_URL", "").strip()
    if webhook and (critical or not quiet_hours):
        try:
            req = urllib.request.Request(
                webhook,
                data=json.dumps({"content": report_txt}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            urllib.request.urlopen(req, timeout=10).read()
        except Exception:
            pass
