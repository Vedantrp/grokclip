"""Smart Live Stream Clipper for Shreeman Legend.

Quality-Gated: Only clips moments that are genuinely hilarious, action-packed, or viral.
Dynamic Hooks: Analyzes the scene and dialogue to generate customized, scene-specific hook cards.
"""

import datetime as dt
import json
import math
import os
import re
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
IST_TZ = dt.timezone(dt.timedelta(hours=5, minutes=30))

ACTION_KEYWORDS = re.compile(
    r"\b(police|cop|cops|chopper|helicopter|rocket|rpg|blast|explosion|crash|crashed|die|died|kill|killed|"
    r"flew|flying|fall|falling|glitch|bug|fail|stunt|flip|shoot|shooting|chase|"
    r"mar gaya|arrey|bhago|bachao|thok diya|omg|wtf|no way|busted|wasted|ragdoll)\b",
    re.I,
)

BORING_KEYWORDS = re.compile(
    r"\b(shower|bathroom|toilet|balcony|bedroom|sleep|sleeping|coffee|tea|routine|menu|settings|"
    r"door|walk|walking|stroll|elevator|reception|hotel room|closet|sweetie|gardener|attitude|pablo|"
    r"tutorial|press right|press left|mission passed|cutscene|sit down|stand up|loading|dialogue|"
    r"hand in front|right hand|left side)\b",
    re.I,
)

FREAKOUT_KEYWORDS = re.compile(
    r"\b(mar gaya|mar gya|arrey|aree|bachao|bacha|omg|oh my god|wtf|what the fuck|no way|holy shit|"
    r"bhai bhai|kya tha|ye kya|hassi|hasi|laugh|has raha|has rahe|scream|screaming|shouting|"
    r"thok diya|gaya kaam se|chhat se|bawaal|dikh gaya|darr gaya|lag gaye)\b",
    re.I,
)

HOOK_PRESETS = {
    "air_combat": [
        ("LUCIA VS ATTACK HELICOPTER 💥", "HE ACCIDENTALLY STARTED A WAR 💀"),
        ("SHREEMAN VS MILITARY CHOPPER 🚁", "THIS ESCALATED WAY TOO FAST 💀"),
        ("GTA 6 RPG COMBAT IS UNHINGED 💥", "BRO DID NOT EXPECT THIS 😭"),
    ],
    "police_chase": [
        ("SHREEMAN VS 5 STAR POLICE CHASE 🚔", "THE GETAWAY PLAN DID NOT WORK 💀"),
        ("VICE CITY COPS DO NOT PLAY AROUND 🚔", "THE ENDING WAS UNEXPECTED 😭"),
        ("WORST GETAWAY DRIVER IN GTA 6 💀", "COPS SURROUNDED HIM IN 10 SECONDS 🚔"),
    ],
    "crash_disaster": [
        ("CLEANEST GTA 6 OVERTAKE FAIL 💀", "THE PHYSICS WERE NOT READY 😭"),
        ("GTA 6 PHYSICS LAUNCHED HIM INTO ORBIT 🚀", "HOW DID HE FLY ACROSS THE MAP 💀"),
        ("DRIVING AT 200 MPH GONE WRONG 🚗💨", "THE RAGDOLL PHYSICS HIT DIFFERENT 😭"),
    ],
    "game_bug": [
        ("GTA 6 PHYSICS ENGINE BROKE 😭💀", "WHAT JUST HAPPENED HERE... 💀"),
        ("ROCKSTAR PLEASE EXPLAIN THIS 💀", "THE GLITCH WAS TOO PERSONAL 😭"),
        ("GTA 6 BEFORE PATCH UPDATES 💀", "THE CAR ENTERED THE 4TH DIMENSION 😭"),
    ],
    "streamer_reaction": [
        ("SHREEMAN'S REACTION IS UNREAL 😭💀", "HIS SOUL LEFT HIS BODY 💀"),
        ("SHREEMAN LOST HIS MIND IN GTA 6 💀", "THE COMEDIC TIMING IS UNMATCHED 😭"),
        ("BRO WAS FIGHTING FOR HIS LIFE 😭", "RATE THIS REACTION FROM 1-10 💀"),
    ],
    "action_gameplay": [
        ("SHREEMAN'S GTA 6 TIMING IS WILD 💀", "HE TRIED TO BE A HERO 😭"),
        ("CHAOS UNLOCKED IN VICE CITY 💀", "WATCH TILL THE REACTION 👇"),
        ("ONLY SHREEMAN COULD DO THIS IN GTA 6 😭", "THE DISASTER WAS INEVITABLE 💀"),
    ],
}


def get_live_m3u8() -> tuple[str | None, str | None]:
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


def analyze_audio_profile(mp3_path: Path, dur: float) -> tuple[float, float, float]:
    """Return (peak_time, peak_rms, mean_rms)."""
    try:
        out = subprocess.check_output(
            [
                "ffmpeg", "-i", str(mp3_path),
                "-af", "astats=metadata=1:reset=1,ametadata=print:key=lavfi.astats.Overall.RMS_level:file=-",
                "-f", "null", "-",
            ],
            text=True,
            stderr=subprocess.STDOUT,
        )
        rms_vals = []
        cur_pts = 0.0
        best_pts = dur * 0.5
        max_rms = -999.0
        for line in out.splitlines():
            if "pts_time:" in line:
                m = re.search(r"pts_time:([0-9.]+)", line)
                if m:
                    cur_pts = float(m.group(1))
            elif "RMS_level=" in line:
                m = re.search(r"RMS_level=([0-9.-]+)", line)
                if m:
                    v = float(m.group(1))
                    if not math.isinf(v) and not math.isnan(v):
                        rms_vals.append(v)
                        if v > max_rms and 5.0 < cur_pts < dur - 5.0:
                            max_rms = v
                            best_pts = cur_pts
        mean_rms = sum(rms_vals) / len(rms_vals) if rms_vals else -40.0
        return best_pts, max_rms, mean_rms
    except Exception:
        return dur * 0.5, -20.0, -35.0


def evaluate_worth_clipping(transcript: str, peak_rms: float, mean_rms: float, dur: float, chunk_idx: int = 1) -> tuple[bool, str, str, str, str]:
    """Evaluate if chunk is genuinely worth clipping.
    
    Returns (accepted, reason, event_type, hook1, hook2).
    """
    lower = transcript.lower()
    has_boring = bool(BORING_KEYWORDS.search(lower))
    rms_spike = peak_rms - mean_rms

    if has_boring:
        return False, "mundane cutscene/dialogue/room detected", "boring", "", ""

    event_type = None
    reason = ""

    # Rule 1: Helicopter / Aircraft / Explosives
    if any(k in lower for k in ("helicopter", "chopper", "rpg", "rocket", "explosion", "blast")):
        event_type = "air_combat"
        reason = "Explosive air/weapon combat detected"

    # Rule 2: Police Chase / 5 Stars / Cops
    elif any(k in lower for k in ("police", "cops", "5 star", "star", "arrest", "busted", "chase")):
        event_type = "police_chase"
        reason = "High-stakes police pursuit detected"

    # Rule 3: Car/Bike Crash / Physics Fling / Launch
    elif any(k in lower for k in ("crash", "crashed", "flew", "flying", "flip", "ragdoll", "thok diya")):
        event_type = "crash_disaster"
        reason = "High-speed crash or ragdoll fling detected"

    # Rule 4: Glitch / Bug
    elif any(k in lower for k in ("glitch", "bug", "broken physics")):
        event_type = "game_bug"
        reason = "Game-breaking glitch or physics bug detected"

    # Rule 5: Genuine Streamer Freakout (Requires freakout/screaming words + heavy audio spike)
    elif FREAKOUT_KEYWORDS.search(lower) and (rms_spike > 16.0 or peak_rms > -14.0):
        event_type = "streamer_reaction"
        reason = f"High-energy comedic freakout detected (spike: {rms_spike:.1f}dB, peak: {peak_rms:.1f}dB)"

    # Rule 6: Strong combat/action dialogue + audio spike
    elif ACTION_KEYWORDS.search(lower) and rms_spike > 15.0:
        event_type = "action_gameplay"
        reason = "High-intensity action/combat detected"

    if not event_type:
        return False, "mundane dialogue/driving without crash, chase, or comedic climax", "boring", "", ""

    # Pick dynamic distinct hook preset using chunk_idx
    presets = HOOK_PRESETS[event_type]
    h1, h2 = presets[chunk_idx % len(presets)]
    return True, reason, event_type, h1, h2


def generate_scene_captions(event_type: str, post_id: str, day_num: int, is_part2: bool, chunk_idx: int = 1) -> tuple[str, str, str]:
    caption_variants = {
        "air_combat": [
            "shreeman tried to fight an attack chopper with a grenade launcher",
            "lucia vs military helicopter in gta 6 did not end well",
            "shreeman accidentally started a full military war in vice city",
        ],
        "police_chase": [
            "shreeman thought his getaway plan was 200 IQ against 5 star cops",
            "vice city police had personal beef with shreeman today",
            "the cleanest gta 6 police evasion attempt turned into pure chaos",
        ],
        "crash_disaster": [
            "he thought he had the cleanest overtake in vice city",
            "gta 6 physics engine decided to launch him into low orbit",
            "the driving at 200 mph experience in gta 6 is humbling",
        ],
        "game_bug": [
            "gta 6 physics engine decided to break in the funniest way possible",
            "rockstar please explain what just happened to this car",
            "gta 6 day 1 glitches are already legendary",
        ],
        "streamer_reaction": [
            "shreeman legend reaction to this gta 6 moment is completely unhinged",
            "bro was genuinely fighting for his life here",
            "shreeman comedic timing in gta 6 is unmatched",
        ],
        "action_gameplay": [
            "shreeman unleashed pure chaos on the streets of vice city",
            "only shreeman legend could turn this simple mission into a disaster",
            "gta 6 gameplay peak comedy moment",
        ],
    }

    variants = caption_variants.get(event_type, [
        "shreeman legend pure chaos in vice city",
        "gta 6 gameplay hit peak comedy",
        "shreeman comic timing in gta 6 hits different",
    ])
    caption_hook = variants[chunk_idx % len(variants)]
    yt_title = f"{caption_hook.title()} 💀 ({post_id})"[:95]

    tag_line = "#shreemanlegend #shreemanlegendlive #indiangaming #gta6 #gtavi #vice6clips #gamingindia #shorts #reels"
    full_caption = (
        f"{caption_hook.title()} 😭💀\n"
        f"Shreeman Legend's comic timing in GTA 6 hits different!\n\n"
        f"Credit: @{BROADCASTER} (YouTube)\n"
        f"{tag_line}"
    )
    ig_first_comment = "Rate Shreeman's reaction from 1-10 💀👇"
    return full_caption, yt_title, ig_first_comment


def get_next_slot_ist(existing_queue: list[dict[str, Any]]) -> str:
    taken = {q.get("scheduled_time_ist") for q in existing_queue if q.get("scheduled_time_ist")}
    now_ist = dt.datetime.now(IST_TZ)
    for day_offset in range(0, 10):
        target_date = (now_ist + dt.timedelta(days=day_offset)).date()
        for hour in (17, 20):  # 5:00 PM IST and 8:00 PM IST prime gaming hours
            slot_dt = dt.datetime(target_date.year, target_date.month, target_date.day, hour, 0, 0, tzinfo=IST_TZ)
            if slot_dt <= now_ist + dt.timedelta(minutes=30):
                continue
            slot_iso = slot_dt.isoformat()
            if slot_iso not in taken:
                return slot_iso
    return (now_ist + dt.timedelta(days=1)).replace(hour=17, minute=0, second=0).isoformat()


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


def process_live_chunk(chunk_idx: int, raw_chunk: Path, stream_title: str) -> bool:
    print(f"\n" + "=" * 60)
    print(f"[SmartClipper] Analyzing Chunk #{chunk_idx}: {raw_chunk.name}")
    print("=" * 60)

    try:
        probe = subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(raw_chunk)],
            text=True,
        ).strip()
        dur = float(probe)
    except Exception as exc:
        print(f"[SmartClipper] ffprobe failed: {exc}")
        return False

    if dur < 25.0:
        print(f"[SmartClipper] Chunk too short ({dur:.1f}s), skipping.")
        return False

    # Extract audio
    mp3_path = raw_chunk.with_suffix(".mp3")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(raw_chunk), "-vn", "-acodec", "libmp3lame", "-q:a", "4", str(mp3_path)], check=True)

    # 1. Transcribe with faster-whisper (Hindi to English translation)
    print("[SmartClipper] Transcribing & translating audio...")
    whisper_segs = cloud_ceo.transcribe_audio_segments(mp3_path)
    full_transcript = " ".join(s["text"] for s in whisper_segs).strip()
    print(f"[SmartClipper] Full Chunk Transcript: {full_transcript[:180]}...")

    # 2. Analyze Audio Profile (peak energy vs mean energy)
    peak_time, peak_rms, mean_rms = analyze_audio_profile(mp3_path, dur)
    print(f"[SmartClipper] Audio profile: peak at {peak_time:.1f}s | Peak: {peak_rms:.1f}dB | Mean: {mean_rms:.1f}dB | Spike: {peak_rms - mean_rms:.1f}dB")

    # 3. Quality Gate Evaluation
    accepted, reason, event_type, hook1, hook2 = evaluate_worth_clipping(full_transcript, peak_rms, mean_rms, dur, chunk_idx)

    if not accepted:
        print(f"❌ [QUALITY GATE REJECTED] Chunk #{chunk_idx} is NOT worth clipping: {reason}")
        # Log rejection to clips_status_log.md
        today = dt.datetime.now(IST_TZ).strftime("%Y-%m-%d %H:%M")
        rej_line = f"- `{today}` | Shreeman Live Chunk #{chunk_idx} — Rejected: {reason}\n"
        if LOG_PATH.exists():
            txt = LOG_PATH.read_text(encoding="utf-8")
            if "## Scout Rejects Log" in txt:
                h, t = txt.split("## Scout Rejects Log", 1)
                LOG_PATH.write_text(h.rstrip() + "\n" + rej_line + "\n## Scout Rejects Log" + t, encoding="utf-8")
        return False

    print(f"✅ [QUALITY GATE PASSED] Chunk #{chunk_idx} ACCEPTED!")
    print(f"   Reason: {reason}")
    print(f"   Event Type: {event_type}")
    print(f"   Dynamic Hook 1: \"{hook1}\"")
    print(f"   Dynamic Hook 2: \"{hook2}\"")

    # 4. Target Comedic Window (22s to 45s around climax)
    target_dur = min(42.0, max(22.0, dur * 0.45))
    start_time = max(0.0, min(peak_time - (target_dur * 0.45), dur - target_dur))
    clip_dur = min(dur - start_time, target_dur)
    action_time = start_time + (clip_dur * 0.5)

    # Filter subtitle cues for this window
    window_cues = []
    window_text = ""
    for s in whisper_segs:
        s0, s1, stxt = s["start"], s["end"], s["text"].strip()
        if s1 >= start_time and s0 <= start_time + clip_dur and stxt:
            window_cues.append({
                "start": max(0.0, s0 - start_time),
                "end": max(0.5, s1 - start_time),
                "text": stxt,
            })
            window_text += " " + stxt

    window_text = window_text.strip()
    print(f"[SmartClipper] Comedic timing: {start_time:.1f}s to {start_time + clip_dur:.1f}s ({clip_dur:.1f}s)")

    # 5. Load queue & assign IDs
    queue = fp.load_json(QUEUE_PATH, [])
    post_id = get_next_post_id(queue)
    match = re.search(r"\d+", post_id)
    post_num = int(match.group(0)) if match else 1
    day_num = (post_num + 1) // 2
    is_part2 = (post_num % 2 == 0)

    out_video = CLIPS_DIR / f"{post_id}.mp4"
    out_cover = PROOF_DIR / f"{post_id}_proof.png"
    caption_file = CLIPS_DIR / f"{post_id}_caption.txt"

    full_caption, yt_title, ig_first_comment = generate_scene_captions(event_type, post_id, day_num, is_part2, chunk_idx)

    # 6. Render 9:16 Vertical Video with Custom Contextual Hooks
    print(f"[SmartClipper] Rendering {post_id} with custom hooks & burned-in English subtitles...")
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
            facecam_box=None,
            game_box=[0, 0, 1280, 720],
            audio_mode="pure",
            srt_cues=window_cues if window_cues else None,
            out_video_path=out_video,
            out_cover_path=out_cover,
            caption_path=caption_file,
            caption_text=full_caption,
        )
    except Exception as exc:
        print(f"[SmartClipper] Render error for {post_id}: {exc}")
        out_video.unlink(missing_ok=True)
        out_cover.unlink(missing_ok=True)
        caption_file.unlink(missing_ok=True)
        return False

    if not out_video.exists() or out_video.stat().st_size < 100_000:
        print(f"[SmartClipper] Render output missing or corrupt for {post_id}.")
        return False

    # 7. Build Queue Entry
    slot_ist = get_next_slot_ist(queue)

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
    print(f"[SmartClipper] Successfully added {post_id} to approved_queue.json for {slot_ist}!")

    # 8. Append to clips_status_log.md
    log_line = (
        f"\n### {post_id} — @{BROADCASTER} (Smart Live Clip)\n"
        f"- **Date / Time (IST):** `{slot_ist}` (queued)\n"
        f"- **Approval:** **LOCAL QUALITY GATE APPROVED**\n"
        f"- **Source:** Shreeman Legend Live (`{stream_title}`)\n"
        f"- **Event Type:** `{event_type}` ({reason})\n"
        f"- **Custom Hook 1:** `\"{hook1}\"`\n"
        f"- **Custom Hook 2:** `\"{hook2}\"`\n"
        f"- **Proof Frame:** [proof/{post_id}_proof.png](proof/{post_id}_proof.png)\n"
        f"- **YT Title:** `{yt_title}`\n"
        f"- **English Subtitles:** `{window_text[:90]}...`\n"
        f"- **Live Links:** `IG: queued | YT: queued`\n"
    )
    if LOG_PATH.exists():
        txt = LOG_PATH.read_text(encoding="utf-8")
        LOG_PATH.write_text(txt.rstrip() + "\n" + log_line + "\n---\n", encoding="utf-8")

    # 9. Git Commit & Push
    try:
        subprocess.run(["git", "add", "approved_queue.json", "clips_status_log.md", str(out_cover)], check=False)
        commit_msg = f"Add {post_id} ({event_type}): {hook1}"
        subprocess.run(["git", "commit", "-m", commit_msg], check=False)
        subprocess.run(["git", "push", "origin", "main"], check=False)
        print(f"[SmartClipper] Pushed {post_id} to GitHub main.")
    except Exception as exc:
        print(f"[SmartClipper] Git push skipped/error: {exc}")

    return True


def run_smart_clipper_loop(chunk_duration: int = 150, max_chunks: int = 50):
    CLIPS_DIR.mkdir(parents=True, exist_ok=True)
    PROOF_DIR.mkdir(parents=True, exist_ok=True)
    RAW_DIR.mkdir(parents=True, exist_ok=True)

    print("=" * 70)
    print("STARTING SMART QUALITY-GATED LIVE STREAM CLIPPER")
    print(f"Target: {STREAM_CHANNEL_URL}")
    print(f"Chunk Duration: {chunk_duration}s | Max Chunks: {max_chunks}")
    print("=" * 70)

    chunk_idx = 0
    consecutive_errors = 0

    while chunk_idx < max_chunks:
        m3u8_url, title = get_live_m3u8()
        if not m3u8_url:
            print("[Monitor] Stream not active or ended. Checking once more in 20s...")
            time.sleep(20)
            m3u8_url, title = get_live_m3u8()
            if not m3u8_url:
                print("[Monitor] LIVE STREAM HAS ENDED. Daemon complete!")
                break

        consecutive_errors = 0
        chunk_idx += 1
        raw_chunk_path = RAW_DIR / f"shreeman_smart_chunk_{chunk_idx}_{int(time.time())}.mp4"
        print(f"\n[Monitor] Recording live chunk #{chunk_idx} ({chunk_duration}s) from '{title}'...")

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

        # Process chunk through quality gate
        process_live_chunk(chunk_idx, raw_chunk_path, title or "GTA 6 Live")

        # Clean up raw chunk
        try:
            raw_chunk_path.unlink(missing_ok=True)
            raw_chunk_path.with_suffix(".mp3").unlink(missing_ok=True)
        except Exception:
            pass

        print(f"[Monitor] Done chunk #{chunk_idx}. Listening to live stream for next moment...")
        time.sleep(4)


if __name__ == "__main__":
    dur = 150
    if len(sys.argv) > 1:
        try:
            dur = int(sys.argv[1])
        except ValueError:
            pass
    run_smart_clipper_loop(chunk_duration=dur)
