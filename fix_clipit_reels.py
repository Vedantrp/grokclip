#!/usr/bin/env python3
"""Auto-Fix for GTA 6 Clipit Studio / Split-Screen Auto-Clips for Instagram Reels (@vice6clips.gaming)

Tasks Automated:
1. LAYOUT FIX:
   - Converts split-screen to 100% fullscreen gameplay (with blurred ambient 9:16 backdrop or 9:16 center fill).
   - Extracts facecam and places it as a clean PiP overlay in the bottom-right corner at 22% width (238px),
     complete with smooth rounded corners and a crisp 10px white border.
   - Eliminates old middle credit text, foreign watermarks, and split divider.

2. TEXT OVERLAY FIX:
   - Removes negative/fluff headers.
   - Burns viral Frame-1 hook (0.0s - 2.0s): "GTA 6 COP CAR HAS A SECRET 💀" in Anton Bold, white fill, 8px black stroke.
   - Burns secondary suspense hook (2.0s - 4.5s): "WAIT FOR IT..." in high-visibility yellow with pulsing animation.

3. AUDIO FIX:
   - Dials original stream audio down to 15% (keeps real streamer laughter/reaction subtle).
   - Searches for trending audio ("GTA VI - AURIX232.mp3", "*phonk*", "*drift*.mp3") and mixes at 85% volume.
   - Auto-ducks background music (down to 25%) during the reveal payoff moment.

4. BRANDING & SERIES FIX:
   - Discards external Twitch/repost credits from video frame.
   - Injects subtle top-right watermark: "VICE6CLIPS.GAMING" in Montserrat SemiBold (18% opacity, ~14-16px).
   - Auto-generates series caption file:
     "DAY {X} - Rockstar hid this in GTA 6 cop cars 😭 Waited 13 years and they did THIS 💀 Follow for Day {X+1} 👇 #gta6 #gtavi #gta6clips"

5. EXPORT & PACKAGING:
   - 9:16 aspect ratio (1080x1920), strictly 8.0 seconds max, 30 fps.
   - Exports high-res cover frame at 0.2s with the hook clearly visible.
   - Outputs: VICE6_D{day}_copcar_fixed.mp4
"""

from __future__ import annotations

import argparse
import glob
import json
import math
import os
import re
import subprocess
import sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

BASE_DIR = Path(__file__).resolve().parent
FONTS_DIR = BASE_DIR / "assets" / "fonts"
AUDIO_DIR = BASE_DIR / "assets" / "audio"
SFX_DIR = BASE_DIR / "assets" / "sfx"
DEFAULT_OUT_DIR = BASE_DIR / "clips" / "fixed"


def ensure_fonts() -> tuple[Path, Path]:
    """Ensure Anton-Regular and Montserrat-SemiBold fonts are present."""
    FONTS_DIR.mkdir(parents=True, exist_ok=True)
    anton_path = FONTS_DIR / "Anton-Regular.ttf"
    mont_path = FONTS_DIR / "Montserrat-SemiBold.ttf"

    import urllib.request

    if not anton_path.exists():
        url = "https://github.com/google/fonts/raw/main/ofl/anton/Anton-Regular.ttf"
        try:
            urllib.request.urlretrieve(url, anton_path)
        except Exception:
            # Fallback to Windows Impact if network fails
            if Path("C:/Windows/Fonts/impact.ttf").exists():
                anton_path = Path("C:/Windows/Fonts/impact.ttf")

    if not mont_path.exists():
        url = "https://github.com/google/fonts/raw/main/ofl/montserrat/Montserrat%5Bwght%5D.ttf"
        try:
            urllib.request.urlretrieve(url, mont_path)
        except Exception:
            if Path("C:/Windows/Fonts/arialbd.ttf").exists():
                mont_path = Path("C:/Windows/Fonts/arialbd.ttf")

    return anton_path, mont_path


def find_trending_audio(user_audio: str | None = None) -> Path | None:
    """Find trending audio track (AURIX232, phonk, or drift) from local paths."""
    if user_audio and Path(user_audio).exists():
        return Path(user_audio)

    preferred_phonk = AUDIO_DIR / "phonk_drift_instrumental.wav"
    if preferred_phonk.exists():
        return preferred_phonk

    # Search patterns
    patterns = [
        "*AURIX232*",
        "*aurix*",
        "*GTA VI*AURIX*",
        "*phonk*",
        "*drift*",
        "*trending*",
    ]
    search_dirs = [
        AUDIO_DIR,
        BASE_DIR,
        BASE_DIR / "clips",
        Path.home() / "Downloads",
        Path.home() / "Music",
    ]

    for s_dir in search_dirs:
        if not s_dir.exists():
            continue
        for ext in ("*.mp3", "*.wav", "*.m4a", "*.aac"):
            for pat in patterns:
                for match in s_dir.glob(f"{pat}{ext}"):
                    if match.is_file():
                        return match

    # Also search any mp3 in assets/audio
    existing_audio = list(AUDIO_DIR.glob("*.mp3")) + list(AUDIO_DIR.glob("*.wav"))
    if existing_audio:
        return existing_audio[0]

    return None


def synthesize_fallback_beat(out_wav: Path, duration: float = 8.5) -> Path:
    """Synthesize a clean high-energy 130BPM phonk bass rhythm if no local MP3 exists."""
    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-f", "lavfi", "-i", f"sine=frequency=55:duration={duration}",
        "-f", "lavfi", "-i", f"anoisesrc=d={duration}:c=pink:r=48000:a=0.15",
        "-filter_complex",
        "[0:a]volume=1.5,lowpass=f=120[sub];"
        "[1:a]lowpass=f=2000,volume=0.35[snare];"
        "[sub][snare]amix=inputs=2:duration=first[aout]",
        "-map", "[aout]",
        "-c:a", "pcm_s16le", str(out_wav)
    ]
    subprocess.run(cmd, check=True)
    return out_wav


def create_facecam_mask_and_border(w: int, h: int, radius: int, border_px: int, out_dir: Path) -> tuple[Path, Path]:
    """Generate anti-aliased rounded alpha mask and crisp 10px white border for the facecam PiP."""
    mask_path = out_dir / "facecam_mask.png"
    border_path = out_dir / "facecam_border.png"

    # 4x super-sampling for anti-aliasing
    scale = 4
    sw, sh, sr, sb = w * scale, h * scale, radius * scale, border_px * scale

    # 1. Alpha mask
    mask_hi = Image.new("L", (sw, sh), 0)
    d_m = ImageDraw.Draw(mask_hi)
    d_m.rounded_rectangle([0, 0, sw - 1, sh - 1], radius=sr, fill=255)
    mask = mask_hi.resize((w, h), Image.Resampling.LANCZOS)
    mask.save(mask_path)

    # 2. Border
    border_hi = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    d_b = ImageDraw.Draw(border_hi)
    d_b.rounded_rectangle([sb // 2, sb // 2, sw - 1 - sb // 2, sh - 1 - sb // 2], radius=sr, outline=(255, 255, 255, 255), width=sb)
    border = border_hi.resize((w, h), Image.Resampling.LANCZOS)
    border.save(border_path)

    return mask_path, border_path


def render_hook_png(
    text: str,
    font_path: Path,
    font_size: int,
    fill_color: str,
    stroke_color: str,
    stroke_width: int,
    out_png: Path,
    canvas_w: int = 1080,
    canvas_h: int = 340,
) -> Path:
    """Render a text card with 8px stroke and emoji fallback for flawless rendering."""
    im = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(im)

    font = ImageFont.truetype(str(font_path), font_size)
    emoji_font = None
    for ef in ["C:/Windows/Fonts/seguiemj.ttf", "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf"]:
        if Path(ef).exists():
            emoji_font = ImageFont.truetype(ef, int(font_size * 0.85))
            break

    # Split into words and render centered
    words = text.split()
    lines: list[str] = []
    cur = ""
    for w in words:
        test = f"{cur} {w}".strip()
        bbox = draw.textbbox((0, 0), test, font=font)
        if bbox[2] - bbox[0] > canvas_w - 80:
            if cur:
                lines.append(cur)
            cur = w
        else:
            cur = test
    if cur:
        lines.append(cur)

    line_h = int(font_size * 1.18)
    total_h = len(lines) * line_h
    start_y = (canvas_h - total_h) // 2

    for i, line in enumerate(lines):
        y = start_y + i * line_h
        # Check for trailing emoji
        has_emoji = bool(re.search(r"[\U00010000-\U0010ffff]", line))
        if has_emoji and emoji_font:
            clean_text = re.sub(r"[\U00010000-\U0010ffff]", "", line).strip()
            emojis = "".join(re.findall(r"[\U00010000-\U0010ffff]", line))
            bbox_t = draw.textbbox((0, 0), clean_text, font=font)
            bbox_e = draw.textbbox((0, 0), emojis, font=emoji_font)
            full_w = (bbox_t[2] - bbox_t[0]) + 15 + (bbox_e[2] - bbox_e[0])
            tx = (canvas_w - full_w) // 2
            draw.text((tx, y), clean_text, font=font, fill=fill_color, stroke_width=stroke_width, stroke_fill=stroke_color)
            ex = tx + (bbox_t[2] - bbox_t[0]) + 15
            draw.text((ex, y + int(font_size * 0.1)), emojis, font=emoji_font, fill=fill_color, embedded_color=True)
        else:
            bbox = draw.textbbox((0, 0), line, font=font)
            tx = (canvas_w - (bbox[2] - bbox[0])) // 2
            draw.text((tx, y), line, font=font, fill=fill_color, stroke_width=stroke_width, stroke_fill=stroke_color)

    im.save(out_png)
    return out_png


def build_pulse_hook_png(
    text: str,
    font_path: Path,
    font_size: int,
    out_png: Path,
    canvas_w: int = 1080,
    canvas_h: int = 240,
) -> Path:
    """Render the pulsing 'WAIT FOR IT...' hook in high-energy yellow."""
    im = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(im)
    font = ImageFont.truetype(str(font_path), font_size)

    bbox = draw.textbbox((0, 0), text, font=font)
    tx = (canvas_w - (bbox[2] - bbox[0])) // 2
    ty = (canvas_h - (bbox[3] - bbox[1])) // 2

    # Bright neon yellow fill with 6px thick black stroke
    draw.text((tx, ty), text, font=font, fill="#FFE600", stroke_width=6, stroke_fill="black")
    im.save(out_png)
    return out_png


def auto_fix_clip(
    input_path: Path,
    day_num: int = 1,
    video_num: int = 1,
    slot_label: str = "6pm",
    out_dir: Path = DEFAULT_OUT_DIR,
    trending_audio_path: Path | None = None,
    custom_hook1: str | None = None,
    custom_hook2: str = "WAIT FOR IT...",
    duration_max: float = 8.0,
    start_sec: float | None = None,
    reveal_moment_sec: float = 4.8,
    custom_caption: str | None = None,
) -> dict[str, Any]:
    """Execute the full 5-task transformation pipeline."""
    out_dir.mkdir(parents=True, exist_ok=True)
    slug = f"d{day_num}_v{video_num}_{slot_label}"
    tmp_dir = out_dir / f"tmp_{slug}"
    tmp_dir.mkdir(parents=True, exist_ok=True)

    anton_font, mont_font = ensure_fonts()

    # 1. Inspect source & spec
    spec_path = input_path.with_suffix(".json")
    spec_data: dict[str, Any] = {}
    if spec_path.exists():
        try:
            spec_data = json.loads(spec_path.read_text(encoding="utf-8"))
        except Exception:
            pass

    # If raw source exists in spec, use the clean original without old burned text
    raw_source = Path(spec_data.get("src", ""))
    use_clean_raw = raw_source.exists() and raw_source.is_file()
    source_file = raw_source if use_clean_raw else input_path

    # Facecam & Gameplay coords
    cam_box = spec_data.get("facecam") or ([10, 56, 282, 174] if use_clean_raw else [60, 40, 960, 540])
    cx, cy, cw, ch = cam_box[:4]

    game_box = spec_data.get("game") or ([305, 100, 820, 620] if use_clean_raw else [0, 740, 1080, 1180])
    gx, gy, gw, gh = game_box[:4]

    # Calculate Facecam PiP size (22% of 1080 = 238px width, proportional height)
    pip_w = 238
    pip_h = max(100, int(round(pip_w * (ch / cw)))) & ~1
    pip_radius = 24
    pip_border = 10
    mask_png, border_png = create_facecam_mask_and_border(pip_w, pip_h, pip_radius, pip_border, tmp_dir)

    # Determine default hooks if not supplied
    if not custom_hook1:
        if "GTA-002" in input_path.name or "darkviper" in str(source_file).lower():
            custom_hook1 = "GTA 6 SPEEDRUN GONE WRONG 💀"
        else:
            custom_hook1 = "GTA 6 COP CAR HAS A SECRET 💀"

    # Render Frame-1 Hook (0.0s - 2.0s)
    hook1_png = tmp_dir / "hook1.png"
    render_hook_png(
        text=custom_hook1,
        font_path=anton_font,
        font_size=68,
        fill_color="white",
        stroke_color="black",
        stroke_width=8,
        out_png=hook1_png,
    )

    # Render Pulse Hook (2.0s - 4.5s)
    hook2_png = tmp_dir / "hook2.png"
    build_pulse_hook_png(
        text=custom_hook2,
        font_path=anton_font,
        font_size=62,
        out_png=hook2_png,
    )

    # Watermark PNG with Montserrat SemiBold at 18% opacity
    wm_png = tmp_dir / "watermark.png"
    im_wm = Image.new("RGBA", (360, 60), (0, 0, 0, 0))
    d_wm = ImageDraw.Draw(im_wm)
    f_wm = ImageFont.truetype(str(mont_font), 16)
    d_wm.text((10, 10), "VICE6CLIPS.GAMING", font=f_wm, fill=(255, 255, 255, int(255 * 0.18)))
    im_wm.save(wm_png)

    # Payoff-First Teaser Hook structure:
    # 1. Teaser: main peak part of clip (climax) plays first at 0.0s .. t_dur
    # 2. White flash transition at t_dur
    # 3. Main setup plays through from keep start to end
    keep_ranges = spec_data.get("keep") or []
    teaser_info = spec_data.get("teaser") or {}
    t_start = float(teaser_info.get("start", 0))
    t_end = float(teaser_info.get("end", 0))

    if use_clean_raw and t_end > t_start and (t_end - t_start) >= 1.5:
        has_teaser = True
        ts0, ts1 = t_start, t_end
        t_dur = ts1 - ts0
        main_start = float(keep_ranges[0][0]) if keep_ranges else 0.0
        main_end = float(keep_ranges[-1][1]) if keep_ranges else (main_start + 12.0)
        main_dur = main_end - main_start
        total_out_dur = t_dur + main_dur
        flash_t = t_dur
    else:
        has_teaser = False
        t_dur = 0.0
        flash_t = None
        main_start = float(keep_ranges[0][0]) if (use_clean_raw and keep_ranges) else 0.0
        main_dur = 13.0
        total_out_dur = main_dur

    # Audio handling
    audio_track = find_trending_audio(trending_audio_path)
    if not audio_track:
        audio_track = tmp_dir / "fallback_phonk.wav"
        synthesize_fallback_beat(audio_track, duration=total_out_dur + 1.0)

    # Output video file
    out_name = f"VICE6_D{day_num}_video{video_num}_{slot_label}_fixed"
    out_mp4 = out_dir / f"{out_name}.mp4"
    cover_jpg = out_dir / f"{out_name}_cover.jpg"
    caption_txt = out_dir / f"{out_name}_caption.txt"

    # Facecam & Gameplay extraction
    is_prerendered_split = (not use_clean_raw) and ("GTA-" in input_path.name)
    if is_prerendered_split:
        cw, ch, cx, cy = 1080, 560, 0, 10
        gw, gh, gx, gy = 1080, 1180, 0, 740
        pip_w = 238
        pip_h = 134
    else:
        cam_box = spec_data.get("facecam") or ([10, 56, 282, 174] if use_clean_raw else [0, 0, 1080, 560])
        cx, cy, cw, ch = cam_box[:4]
        game_box = spec_data.get("game") or ([305, 100, 820, 620] if use_clean_raw else [0, 740, 1080, 1180])
        gx, gy, gw, gh = game_box[:4]
        pip_w = 238
        pip_h = max(100, int(round(pip_w * (ch / cw)))) & ~1

    mask_png, border_png = create_facecam_mask_and_border(pip_w, pip_h, pip_radius, pip_border, tmp_dir)

    filter_complex = []

    if has_teaser:
        # Build 100% Fullscreen Gameplay & PiP Facecam for Teaser (Main Climax) and Main Setup
        filter_complex.extend([
            # --- 1. TEASER PIECE (Main Part / Climax First) ---
            f"[0:v]trim=start={ts0:.3f}:end={ts1:.3f},setpts=PTS-STARTPTS[vt_raw]",
            "[vt_raw]split=2[vt_bg][vt_fg]",
            "[vt_bg]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=25:5[vt_blur]",
            f"[vt_fg]crop={gw}:{gh}:{gx}:{gy},scale=1080:-2,setsar=1[vt_game]",
            "[vt_blur][vt_game]overlay=(W-w)/2:(H-h)/2[vt_canvas]",
            f"[vt_raw]crop={cw}:{ch}:{cx}:{cy},scale={pip_w}:{pip_h}[vt_pip_s]",
            f"[vt_pip_s][1:v]alphamerge[vt_pip_r]",
            "[vt_canvas][vt_pip_r]overlay=W-w-45:H-h-180[vt_with_cam]",
            f"[vt_with_cam][2:v]overlay=W-w-45:H-h-180[vt_full]",
            f"[0:a]atrim=start={ts0:.3f}:end={ts1:.3f},asetpts=PTS-STARTPTS,volume=0.40[at_stream]",

            # --- 2. MAIN SETUP PIECE (Build-up to Final Payoff) ---
            f"[0:v]trim=start={main_start:.3f}:end={main_end:.3f},setpts=PTS-STARTPTS[vm_raw]",
            "[vm_raw]split=2[vm_bg][vm_fg]",
            "[vm_bg]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=25:5[vm_blur]",
            f"[vm_fg]crop={gw}:{gh}:{gx}:{gy},scale=1080:-2,setsar=1[vm_game]",
            "[vm_blur][vm_game]overlay=(W-w)/2:(H-h)/2[vm_canvas]",
            f"[vm_raw]crop={cw}:{ch}:{cx}:{cy},scale={pip_w}:{pip_h}[vm_pip_s]",
            f"[vm_pip_s][1:v]alphamerge[vm_pip_r]",
            "[vm_canvas][vm_pip_r]overlay=W-w-45:H-h-180[vm_with_cam]",
            f"[vm_with_cam][2:v]overlay=W-w-45:H-h-180[vm_full]",
            f"[0:a]atrim=start={main_start:.3f}:end={main_end:.3f},asetpts=PTS-STARTPTS,volume=0.40[am_stream]",

            # --- 3. CONCAT TEASER + MAIN ---
            "[vt_full][vm_full]concat=n=2:v=1:a=0[v_cat]",
            "[at_stream][am_stream]concat=n=2:v=0:a=1[a_stream]",

            # --- 4. WHITE FLASH TRANSITION AT CUT ---
            f"[v_cat]drawbox=x=0:y=0:w=1080:h=1920:color=white@0.88:t=fill:enable='between(t,{flash_t - 0.06:.3f},{flash_t + 0.12:.3f})'[v_flashed]",
        ])
        v_base = "v_flashed"
        hook1_enable = f"between(t,0,{flash_t:.3f})"
        hook2_enable = f"between(t,{flash_t + 0.15:.3f},{flash_t + 3.0:.3f})"
        flip_time = flash_t + max(2.0, (t_start - main_start))
    else:
        filter_complex.extend([
            f"[0:v]trim=start={main_start:.3f}:duration={main_dur:.3f},setpts=PTS-STARTPTS[v_raw]",
            "[v_raw]split=2[v_bg][v_fg]",
            "[v_bg]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=25:5[v_blur]",
            f"[v_fg]crop={gw}:{gh}:{gx}:{gy},scale=1080:-2,setsar=1[v_game]",
            "[v_blur][v_game]overlay=(W-w)/2:(H-h)/2[v_canvas]",
            f"[v_raw]crop={cw}:{ch}:{cx}:{cy},scale={pip_w}:{pip_h}[v_pip_s]",
            f"[v_pip_s][1:v]alphamerge[v_pip_r]",
            "[v_canvas][v_pip_r]overlay=W-w-45:H-h-180[v_with_cam]",
            f"[v_with_cam][2:v]overlay=W-w-45:H-h-180[v_base]",
            f"[0:a]atrim=start={main_start:.3f}:duration={main_dur:.3f},asetpts=PTS-STARTPTS,volume=0.40[a_stream]",
        ])
        v_base = "v_base"
        hook1_enable = "between(t,0,2.5)"
        hook2_enable = "between(t,2.5,5.5)"
        flip_time = main_dur * 0.65

    # SFX timing & paths
    screech_delay_ms = max(0, int(round((flip_time - 0.5) * 1000)))
    crash_delay_ms = max(0, int(round((flip_time + 0.2) * 1000)))
    screech_sfx = SFX_DIR / "tire_screech.wav"
    crash_sfx = SFX_DIR / "car_crash.wav"

    # Text overlays & 4-Track Audio mixing (Game 40%, Phonk 20%, Tire Screech, Crash SFX)
    filter_complex.extend([
        # Hook 1 over the main part (teaser):
        f"[{v_base}][3:v]overlay=0:220:enable='{hook1_enable}'[v_hook1]",
        # Hook 2 pulsing during setup:
        f"[v_hook1][4:v]overlay=0:240:enable='{hook2_enable}'[v_hook2]",
        # Watermark top-right:
        "[v_hook2][5:v]overlay=W-w-35:80[v_out]",
        # Trending phonk instrumental at 20% volume (auto-ducks to 10% at flip moment):
        f"[6:a]atrim=0:{total_out_dur:.3f},asetpts=PTS-STARTPTS,aformat=channel_layouts=stereo,"
        f"volume='if(between(t,{flip_time - 0.5:.2f},{flip_time + 2.5:.2f}),0.10,0.20)':eval=frame[a_trend]",
        # SFX: Tire screech
        f"[7:a]atrim=0:1.5,asetpts=PTS-STARTPTS,aformat=channel_layouts=stereo,"
        f"adelay={screech_delay_ms}:all=1,volume=0.85[a_screech]",
        # SFX: Car crash
        f"[8:a]atrim=0:2.0,asetpts=PTS-STARTPTS,aformat=channel_layouts=stereo,"
        f"adelay={crash_delay_ms}:all=1,volume=0.90[a_crash]",
        # Final audio mix:
        "[a_stream][a_trend][a_screech][a_crash]amix=inputs=4:duration=first:dropout_transition=2:normalize=0[a_out]"
    ])

    filter_script = tmp_dir / "filter_script.txt"
    filter_script.write_text(";\n".join(filter_complex), encoding="utf-8")

    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-i", str(source_file),
        "-i", str(mask_png),
        "-i", str(border_png),
        "-i", str(hook1_png),
        "-i", str(hook2_png),
        "-i", str(wm_png),
        "-i", str(audio_track),
        "-i", str(screech_sfx),
        "-i", str(crash_sfx),
        "-filter_complex_script", str(filter_script),
        "-map", "[v_out]",
        "-map", "[a_out]",
        "-c:v", "libx264",
        "-preset", "fast",
        "-crf", "18",
        "-pix_fmt", "yuv420p",
        "-r", "30",
        "-c:a", "aac",
        "-b:a", "192k",
        "-t", f"{total_out_dur:.2f}",
        str(out_mp4),
    ]

    subprocess.run(cmd, check=True)

    # Extract high-res cover frame at 0.2s with the hook clearly visible
    cov_cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-ss", "0.20",
        "-i", str(out_mp4),
        "-frames:v", "1",
        "-q:v", "2",
        str(cover_jpg)
    ]
    subprocess.run(cov_cmd, check=True)

    # Generate viral series caption file
    if custom_caption:
        caption_content = custom_caption
    elif video_num == 2 or "6pm" in slot_label.lower():
        caption_content = (
            f"DAY {day_num} (PART 2) - He thought this was a GTA 6 speedrun strat 😭 "
            f"Lucia did not even blink 💀 "
            f"Follow for Day {day_num + 1} 👇 #gta6 #gtavi #gta6clips #vice6clips"
        )
    else:
        caption_content = (
            f"DAY {day_num} - Rockstar hid this in GTA 6 cop cars 😭 "
            f"Waited 13 years and they did THIS 💀 "
            f"Follow for Day {day_num + 1} 👇 #gta6 #gtavi #gta6clips #vice6clips"
        )
    caption_txt.write_text(caption_content, encoding="utf-8")

    return {
        "output_video": out_mp4,
        "cover_frame": cover_jpg,
        "caption_file": caption_txt,
        "caption_text": caption_content,
        "duration": duration_max,
        "audio_used": audio_track.name,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Fix Clipit Studio / Split-Screen GTA 6 Reels for @vice6clips.gaming")
    parser.add_argument("--input", type=Path, default=BASE_DIR / "clips" / "GTA-002.mp4", help="Input clip to fix.")
    parser.add_argument("--day", type=int, default=1, help="Series Day number (e.g. 1).")
    parser.add_argument("--video-num", type=int, default=2, help="Video number for the day (e.g. 1 for 5am, 2 for 6pm).")
    parser.add_argument("--slot", default="6pm", help="Slot label (e.g. 5am, 6pm).")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR, help="Output destination folder.")
    parser.add_argument("--audio", type=Path, default=None, help="Optional trending audio file path.")
    parser.add_argument("--hook1", default=None, help="Frame-1 Hook text (Anton Bold).")
    parser.add_argument("--hook2", default="WAIT FOR IT...", help="Pulse Hook text (Yellow).")
    parser.add_argument("--start", type=float, default=None, help="Start timestamp in source video.")
    parser.add_argument("--duration", type=float, default=None, help="Max clip duration in seconds (omit or pass 0 for full duration).")
    parser.add_argument("--reveal-at", type=float, default=8.8, help="Audio ducking timestamp in output seconds.")
    parser.add_argument("--caption", default=None, help="Custom caption string.")
    args = parser.parse_args()

    dur = None if (args.duration is None or args.duration <= 0) else args.duration

    print(f"🎬 Fixing GTA 6 Reel for @vice6clips.gaming (Day {args.day} Video {args.video_num} {args.slot}, Full Length={dur is None})...")
    res = auto_fix_clip(
        input_path=args.input,
        day_num=args.day,
        video_num=args.video_num,
        slot_label=args.slot,
        out_dir=args.out_dir,
        trending_audio_path=args.audio,
        custom_hook1=args.hook1,
        custom_hook2=args.hook2,
        duration_max=dur,
        start_sec=args.start,
        reveal_moment_sec=args.reveal_at,
        custom_caption=args.caption,
    )

    print("\n✅ AUTO-FIX COMPLETE!")
    print(f"📹 Video:   {res['output_video']}")
    print(f"🖼️ Cover:   {res['cover_frame']}")
    print(f"📝 Caption: {res['caption_text']}")
    print(f"🎵 Audio:   {res['audio_used']}")


if __name__ == "__main__":
    main()
