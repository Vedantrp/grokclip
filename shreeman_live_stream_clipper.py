"""Shreeman Legend GTA 6 Live Stream Continuous Clipper Daemon.

Monitors the active live stream of Shreeman Legend, records rolling chunks,
extracts high-energy comedic moments, transcribes & translates Hindi audio to English subtitles,
renders 9:16 vertical reels with burned-in subtitles, and queues them until the stream ends.
"""

import datetime as dt
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import cloud_ceo
import free_post as fp
import jailbreak_editor

ROOT_DIR = Path(__file__).resolve().parent
CLIPS_DIR = ROOT_DIR / "clips"
PROOF_DIR = ROOT_DIR / "proof"
RAW_DIR = ROOT_DIR / "raw"
QUEUE_PATH = ROOT_DIR / "approved_queue.json"
LOG_PATH = ROOT_DIR / "clips_status_log.md"

STREAM_CHANNEL_URL = "https://www.youtube.com/@shreemanlegendliveofficial/live"
BROADCASTER = "shreemanlegendliveofficial"
BROADCASTER_DISPLAY = "Shreeman Legend"
IST_TZ = dt.timezone(dt.timedelta(hours=5, minutes=30))


def ensure_dirs():
    CLIPS_DIR.mkdir(parents=True, exist_ok=True)
    PROOF_DIR.mkdir(parents=True, exist_ok=True)
    RAW_DIR.mkdir(parents=True, exist_ok=True)


def get_live_m3u8() -> tuple[str | None, str | None]:
    """Get active live m3u8 and video title. Returns (m3u8_url, title) or (None, None)."""
    try:
        cmd_info = [
            "yt-dlp",
            "--dump-json",
            "--extractor-args", "youtube:player_client=android",
            STREAM_CHANNEL_URL,
        ]
        out_info = subprocess.check_output(cmd_info, text=True, timeout=30)
        d = json.loads(out_info)
        if not d.get("is_live"):
            return None, None
        title = d.get("title") or "GTA 6 Live Stream"

        cmd_url = [
            "yt-dlp",
            "-g",
            "--extractor-args", "youtube:player_client=android",
            "-f", "300/301/94/best",
            STREAM_CHANNEL_URL,
        ]
        m3u8 = subprocess.check_output(cmd_url, text=True, timeout=30).strip()
        if m3u8.startswith("http"):
            return m3u8, title
    except Exception as exc:
        print(f"[LiveCheck] Error or stream ended: {exc}")
    return None, None


def get_next_slot_ist(existing_queue: list[dict[str, Any]]) -> str:
    """Calculate the next open 05:00 or 18:00 IST slot."""
    taken = {q.get("scheduled_time_ist") for q in existing_queue if q.get("scheduled_time_ist")}
    now_ist = dt.datetime.now(IST_TZ)
    # Start looking from tomorrow or today's next slot
    for day_offset in range(0, 10):
        target_date = (now_ist + dt.timedelta(days=day_offset)).date()
        for hour in (5, 18):
            slot_dt = dt.datetime(target_date.year, target_date.month, target_date.day, hour, 0, 0, tzinfo=IST_TZ)
            if slot_dt <= now_ist + dt.timedelta(minutes=30):
                continue
            slot_iso = slot_dt.isoformat()
            if slot_iso not in taken:
                return slot_iso
    fallback = (now_ist + dt.timedelta(days=1)).replace(hour=5, minute=0, second=0).isoformat()
    return fallback


def get_next_post_id(existing_queue: list[dict[str, Any]]) -> str:
    existing_ids = set()
    for q in existing_queue:
        pid = q.get("post_id", "")
        m = re.search(r"\d+", pid)
        if m:
            existing_ids.add(int(m.group(0)))
    next_num = 1
    while next_num in existing_ids:
        next_num += 1
    return f"GTA-{next_num:03d}"


def analyze_audio_peaks(mp3_path: Path, chunk_dur: float) -> float:
    """Find peak volume/shouting timestamp using ffmpeg ebur128/volumedetect or astats."""
    try:
        # Detect audio levels across 1s intervals
        out = subprocess.check_output(
            [
                "ffmpeg", "-i", str(mp3_path),
                "-af", "astats=metadata=1:reset=1,ametadata=print:key=lavfi.astats.Overall.RMS_level:file=-",
                "-f", "null", "-",
            ],
            text=True,
            stderr=subprocess.STDOUT,
        )
        # Parse timestamps and RMS levels
        best_time = chunk_dur * 0.5
        max_rms = -999.0
        cur_pts = 0.0
        for line in out.splitlines():
            if "pts_time:" in line:
                m = re.search(r"pts_time:([0-9.]+)", line)
                if m:
                    cur_pts = float(m.group(1))
            elif "RMS_level=" in line:
                m = re.search(r"RMS_level=([0-9.-]+)", line)
                if m:
                    val = float(m.group(1))
                    if val > max_rms and cur_pts > 5.0 and cur_pts < chunk_dur - 5.0:
                        max_rms = val
                        best_time = cur_pts
        return best_time
    except Exception:
        return chunk_dur * 0.55


def process_chunk(chunk_idx: int, raw_chunk: Path, stream_title: str) -> bool:
    """Extract comedic segment from chunk, transcribe, translate to English, render 9:16 and queue."""
    print(f"\n[Clipper] Processing Chunk #{chunk_idx}: {raw_chunk.name}...")
    try:
        probe = subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(raw_chunk)],
            text=True,
        ).strip()
        dur = float(probe)
    except Exception as exc:
        print(f"[Clipper] ffprobe failed on chunk #{chunk_idx}: {exc}")
        return False

    if dur < 25.0:
        print(f"[Clipper] Chunk too short ({dur:.1f}s), skipping.")
        return False

    # Extract audio for faster-whisper
    mp3_path = raw_chunk.with_suffix(".mp3")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(raw_chunk), "-vn", "-acodec", "libmp3lame", "-q:a", "4", str(mp3_path)], check=True)

    # Transcribe and translate to English subtitles
    print("[Clipper] Transcribing & translating Hindi speech with faster-whisper...")
    whisper_segs = cloud_ceo.transcribe_audio_segments(mp3_path)
    print(f"[Clipper] Extracted {len(whisper_segs)} translated subtitle cues.")

    # Find peak climax action or comedic line
    peak_time = analyze_audio_peaks(mp3_path, dur)

    # Determine comedic clip window (20s to 45s)
    target_dur = min(40.0, max(22.0, dur * 0.45))
    start_time = max(0.0, min(peak_time - (target_dur * 0.45), dur - target_dur))
    clip_dur = min(dur - start_time, target_dur)
    action_time = start_time + (clip_dur * 0.5)

    # Check transcript in window
    window_cues = []
    text_summary = ""
    for s in whisper_segs:
        s0, s1, stxt = s["start"], s["end"], s["text"].strip()
        if s1 >= start_time and s0 <= start_time + clip_dur and stxt:
            window_cues.append({
                "start": max(0.0, s0 - start_time),
                "end": max(0.5, s1 - start_time),
                "text": stxt,
            })
            text_summary += " " + stxt

    text_summary = text_summary.strip()
    print(f"[Clipper] Selected window: {start_time:.1f}s to {start_time + clip_dur:.1f}s ({clip_dur:.1f}s)")
    if text_summary:
        print(f"[Clipper] Subtitles: {text_summary[:120]}...")

    # Load queue and get IDs
    queue = fp.load_json(QUEUE_PATH, [])
    post_id = get_next_post_id(queue)
    match = re.search(r"\d+", post_id)
    post_num = int(match.group(0)) if match else 1
    day_num = (post_num + 1) // 2
    is_part2 = (post_num % 2 == 0)
    part_str = " (PART 2)" if is_part2 else ""

    out_video = CLIPS_DIR / f"{post_id}.mp4"
    out_cover = PROOF_DIR / f"{post_id}_proof.png"
    caption_file = CLIPS_DIR / f"{post_id}_caption.txt"

    # Select dynamic comedic hooks
    lower_txt = text_summary.lower()
    if any(k in lower_txt for k in ("sorry", "police", "cop", "star", "chase")):
        hook1 = "SHREEMAN LEGEND VS 5 STAR COPS 💀"
        hook2 = "BRO GOT INSTANT KARMA..."
        caption_hook = "shreeman thought he escaped the 5 star cops"
        yt_title = f"Shreeman Legend 5 Star Police Chase Gone Wrong 💀 ({post_id})"
    elif any(k in lower_txt for k in ("wait", "look", "what", "how", "no", "die", "crash")):
        hook1 = "SHREEMAN'S GTA 6 TIMING IS UNREAL 💀"
        hook2 = "WAIT FOR THE END..."
        caption_hook = "shreeman legend comedic timing in gta 6 is unmatched"
        yt_title = f"Shreeman Legend Unmatched GTA 6 Moment 💀 ({post_id})"
    else:
        hook1 = "SHREEMAN LEGEND GTA 6 CHAOS 💀"
        hook2 = "WAIT FOR IT..."
        caption_hook = "shreeman legend causing absolute vice city chaos"
        yt_title = f"Shreeman Legend GTA 6 Vice City Chaos 💀 ({post_id})"

    print(f"[Clipper] Rendering {post_id} with burned-in English ASS subtitles...")
    try:
        jailbreak_editor.build_jailbreak_reel(
            input_video=raw_chunk,
            action_time=action_time,
            start_time=start_time,
            duration=clip_dur,
            day_num=day_num,
            clip_type="viral",
            hook1_text=hook1,
            hook2_text=hook2,
            facecam_box=None,  # Single natural facecam inside 16:9 gameplay
            game_box=[0, 0, 1280, 720],
            audio_mode="pure",
            srt_cues=window_cues if window_cues else None,
            out_video_path=out_video,
            out_cover_path=out_cover,
            caption_path=caption_file,
        )
    except Exception as exc:
        print(f"[Clipper] Render failed for {post_id}: {exc}")
        out_video.unlink(missing_ok=True)
        out_cover.unlink(missing_ok=True)
        caption_file.unlink(missing_ok=True)
        return False

    if not out_video.exists() or out_video.stat().st_size < 100_000:
        print(f"[Clipper] Output video {out_video} is missing or empty.")
        return False

    # Build queue entry & captions
    slot_ist = get_next_slot_ist(queue)
    next_day = day_num + 1
    tag_line = "#shreemanlegend #shreemanlegendlive #indiangaming #gta6 #gtavi #vice6clips #gamingindia"
    full_caption = (
        f"DAY {day_num}{part_str} - {caption_hook} 😭 "
        f"Waited 13 years and they did THIS 💀 "
        f"Follow for Day {next_day} 👇\n\n"
        f"Credit: @{BROADCASTER} (YouTube)\n"
        f"{tag_line}"
    )
    ig_first_comment = "Rate Shreeman's reaction from 1-10 💀👇"

    entry = {
        "post_id": post_id,
        "approved": True,
        "video": f"clips/{post_id}.mp4",
        "platforms": ["instagram", "youtube"],
        "scheduled_time_ist": slot_ist,
        "yt_title": yt_title[:95],
        "caption": full_caption,
        "ig_first_comment": ig_first_comment,
    }
    queue.append(entry)
    fp.save_json(QUEUE_PATH, queue)
    print(f"[Clipper] Successfully added {post_id} to approved_queue.json for {slot_ist}!")

    # Append to clips_status_log.md
    log_line = (
        f"\n### {post_id} — @{BROADCASTER} (Live Stream Clip)\n"
        f"- **Date / Time (IST):** `{slot_ist}` (queued)\n"
        f"- **Approval:** **LOCAL SHREEMAN LIVE APPROVED**\n"
        f"- **Source:** Shreeman Legend GTA 6 Live Stream (`{stream_title}`)\n"
        f"- **Credit:** `@{BROADCASTER} (YouTube)`\n"
        f"- **Proof Frame:** [proof/{post_id}_proof.png](proof/{post_id}_proof.png)\n"
        f"- **Hook:** `\"{hook1}\"`\n"
        f"- **YT Title:** `{yt_title}`\n"
        f"- **English Subtitles:** `{text_summary[:100]}...`\n"
        f"- **Caption:** `{caption_hook}`\n"
        f"- **Live Links:** `IG: queued | YT: queued`\n"
    )
    if LOG_PATH.exists():
        existing_log = LOG_PATH.read_text(encoding="utf-8")
        LOG_PATH.write_text(existing_log.rstrip() + "\n" + log_line + "\n---\n", encoding="utf-8")

    # Git commit & push
    try:
        subprocess.run(["git", "add", "approved_queue.json", "clips_status_log.md", str(out_cover)], check=False)
        # Note: we do not add huge raw chunk to git; only queue, proof, and log
        commit_msg = f"Add {post_id} live clip from Shreeman Legend stream with English captions"
        subprocess.run(["git", "commit", "-m", commit_msg], check=False)
        subprocess.run(["git", "push", "origin", "main"], check=False)
        print(f"[Clipper] Committed & pushed {post_id} to GitHub main.")
    except Exception as exc:
        print(f"[Clipper] Git push skipped/error: {exc}")

    return True


def run_clipper_loop(chunk_duration: int = 180, max_chunks: int = 40):
    """Main live monitor loop. Runs until the live stream ends."""
    ensure_dirs()
    print("=" * 70)
    print("STARTING SHREEMAN LEGEND GTA 6 LIVE STREAM CLIPPER DAEMON")
    print(f"Target: {STREAM_CHANNEL_URL}")
    print(f"Chunk Duration: {chunk_duration}s | Max Chunks: {max_chunks}")
    print("=" * 70)

    chunk_idx = 0
    consecutive_errors = 0

    while chunk_idx < max_chunks:
        m3u8_url, title = get_live_m3u8()
        if not m3u8_url:
            print("[Monitor] Stream is not active or ended. Checking once more in 20s...")
            time.sleep(20)
            m3u8_url, title = get_live_m3u8()
            if not m3u8_url:
                print("[Monitor] LIVE STREAM HAS ENDED. Clipper daemon completed successfully!")
                break

        consecutive_errors = 0
        chunk_idx += 1
        raw_chunk_path = RAW_DIR / f"shreeman_live_chunk_{chunk_idx}_{int(time.time())}.mp4"
        print(f"\n[Monitor] Recording live chunk #{chunk_idx} ({chunk_duration}s) from stream: '{title}'...")

        # Record chunk directly from live m3u8
        ff_record_cmd = [
            "ffmpeg", "-y",
            "-i", m3u8_url,
            "-t", str(chunk_duration),
            "-c", "copy",
            str(raw_chunk_path),
        ]
        try:
            subprocess.run(ff_record_cmd, check=True)
            print(f"[Monitor] Chunk #{chunk_idx} recorded ({raw_chunk_path.stat().st_size / 1_000_000:.1f} MB).")
        except Exception as exc:
            print(f"[Monitor] Error recording chunk #{chunk_idx}: {exc}")
            consecutive_errors += 1
            if consecutive_errors >= 4:
                print("[Monitor] Too many recording errors, exiting.")
                break
            time.sleep(10)
            continue

        # Process chunk
        process_chunk(chunk_idx, raw_chunk_path, title or "GTA 6 Live")

        # Clean up raw chunk to save disk space
        try:
            raw_chunk_path.unlink(missing_ok=True)
            raw_chunk_path.with_suffix(".mp3").unlink(missing_ok=True)
        except Exception:
            pass

        print(f"[Monitor] Chunk #{chunk_idx} complete. Fetching next chunk...")
        time.sleep(5)


if __name__ == "__main__":
    dur = 180
    if len(sys.argv) > 1:
        try:
            dur = int(sys.argv[1])
        except ValueError:
            pass
    run_clipper_loop(chunk_duration=dur)
