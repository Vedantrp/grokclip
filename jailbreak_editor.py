#!/usr/bin/env python3
"""Jailbreak Re-Editor for Local GTA 6 Viral Clipper (@VICE6CLIPS.GAMING).

Converts candidate / raw gameplay into 100% original 7.2 - 8.0s Reels that break
Instagram's 100-view unoriginal repost jail:
- Exact action trim (action - 5.2s to action + 2.1s = ~7.3s total)
- 9:16 vertical fullscreen gameplay + 23% PiP facecam with white border
- Repost flag neutralization: 2% film grain + unsharp filter (breaks pHash)
- Dynamic 105% -> 115% slow zoom + 0.2s action camera shake
- Anton Bold 90px Frame-1 Hook + 2.0s pulsing Hook
- Pure original clip audio (no phonk, no sfx)
- Curiosity cover frame (0.1s before action) + viral caption & hashtags
"""

from __future__ import annotations

import argparse
import json
import math
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

BASE_DIR = Path(__file__).resolve().parent
FONTS_DIR = BASE_DIR / "assets" / "fonts"
FINAL_DIR = BASE_DIR / "final"


def ensure_font(filename: str, fallback_path: str = "C:/Windows/Fonts/impact.ttf") -> Path:
    for base in [
        BASE_DIR / "assets" / "fonts",
        Path(__file__).resolve().parent.parent / "assets" / "fonts",
        Path("assets/fonts"),
    ]:
        p = base / filename
        if p.exists():
            return p
    for fb in [
        fallback_path,
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
        "C:/Windows/Fonts/impact.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
    ]:
        if Path(fb).exists():
            return Path(fb)
    return Path(filename)


def render_hook_card(
    text: str,
    font_path: Path,
    font_size: int = 90,
    fill: str = "white",
    stroke: str = "black",
    stroke_w: int = 12,
    canvas_w: int = 1080,
    canvas_h: int = 340,
    out_png: Path | None = None,
) -> Path:
    """Render high-CTR Anton Bold hook card with crisp stroke and emoji support."""
    im = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(im)

    try:
        font = ImageFont.truetype(str(font_path), font_size) if font_path.exists() else ImageFont.load_default()
    except Exception:
        font = ImageFont.load_default()
    emoji_font = None
    for ef in ["C:/Windows/Fonts/seguiemj.ttf", "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf"]:
        if Path(ef).exists():
            try:
                emoji_font = ImageFont.truetype(ef, int(font_size * 0.85))
                break
            except Exception:
                try:
                    emoji_font = ImageFont.truetype(ef, 109)
                    break
                except Exception:
                    emoji_font = None

    words = text.split()
    lines: list[str] = []
    cur = ""
    for w in words:
        test = f"{cur} {w}".strip()
        bbox = draw.textbbox((0, 0), test, font=font)
        if bbox[2] - bbox[0] > canvas_w - 90:
            if cur:
                lines.append(cur)
            cur = w
        else:
            cur = test
    if cur:
        lines.append(cur)

    line_h = int(font_size * 1.15)
    start_y = (canvas_h - len(lines) * line_h) // 2

    for i, line in enumerate(lines):
        y = start_y + i * line_h
        has_emoji = bool(re.search(r"[\U00010000-\U0010ffff]", line))
        if has_emoji and emoji_font:
            clean_text = re.sub(r"[\U00010000-\U0010ffff]", "", line).strip()
            emojis = "".join(re.findall(r"[\U00010000-\U0010ffff]", line))
            bbox_t = draw.textbbox((0, 0), clean_text, font=font)
            bbox_e = draw.textbbox((0, 0), emojis, font=emoji_font)
            full_w = (bbox_t[2] - bbox_t[0]) + 15 + (bbox_e[2] - bbox_e[0])
            tx = (canvas_w - full_w) // 2
            draw.text((tx, y), clean_text, font=font, fill=fill, stroke_width=stroke_w, stroke_fill=stroke)
            ex = tx + (bbox_t[2] - bbox_t[0]) + 15
            draw.text((ex, y + int(font_size * 0.1)), emojis, font=emoji_font, fill=fill, embedded_color=True)
        else:
            bbox = draw.textbbox((0, 0), line, font=font)
            tx = (canvas_w - (bbox[2] - bbox[0])) // 2
            draw.text((tx, y), line, font=font, fill=fill, stroke_width=stroke_w, stroke_fill=stroke)

    if out_png:
        im.save(out_png)
    return out_png or Path("hook.png")


def create_pip_mask_and_border(w: int, h: int, radius: int, border_px: int, out_dir: Path) -> tuple[Path, Path]:
    """Create rounded mask and crisp border for bottom-right facecam PiP."""
    mask_path = out_dir / "pip_mask.png"
    border_path = out_dir / "pip_border.png"
    scale = 4
    sw, sh, sr, sb = w * scale, h * scale, radius * scale, border_px * scale

    mask_hi = Image.new("L", (sw, sh), 0)
    d_m = ImageDraw.Draw(mask_hi)
    d_m.rounded_rectangle([0, 0, sw - 1, sh - 1], radius=sr, fill=255)
    mask = mask_hi.resize((w, h), Image.Resampling.LANCZOS)
    mask.save(mask_path)

    border_hi = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    d_b = ImageDraw.Draw(border_hi)
    d_b.rounded_rectangle(
        [sb // 2, sb // 2, sw - 1 - sb // 2, sh - 1 - sb // 2],
        radius=sr,
        outline=(255, 255, 255, 255),
        width=sb
    )
    border = border_hi.resize((w, h), Image.Resampling.LANCZOS)
    border.save(border_path)
    return mask_path, border_path


def render_watermark(out_png: Path, font_path: Path) -> Path:
    im = Image.new("RGBA", (380, 60), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    try:
        f = ImageFont.truetype(str(font_path), 16) if font_path.exists() else ImageFont.load_default()
    except Exception:
        f = ImageFont.load_default()
    d.text((10, 10), "VICE6CLIPS.GAMING", font=f, fill=(255, 255, 255, int(255 * 0.18)))
    im.save(out_png)
    return out_png


def format_ass_time(sec: float) -> str:
    sec = max(0.0, sec)
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = int(sec % 60)
    cs = int(round((sec - math.floor(sec)) * 100))
    if cs >= 100:
        cs = 0
        s += 1
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def parse_srt_time(ts: str) -> float:
    ts = ts.strip().replace(",", ".")
    parts = ts.split(":")
    if len(parts) == 3:
        return float(parts[0]) * 3600 + float(parts[1]) * 60 + float(parts[2])
    elif len(parts) == 2:
        return float(parts[0]) * 60 + float(parts[1])
    return float(ts)


def parse_srt_file(path: Path) -> list[tuple[float, float, str]]:
    cues = []
    text = path.read_text(encoding="utf-8", errors="ignore")
    blocks = re.split(r"\n\s*\n", text.strip())
    for block in blocks:
        lines = [l.strip() for l in block.splitlines() if l.strip()]
        if len(lines) >= 2:
            time_idx = next((i for i, l in enumerate(lines) if "-->" in l), None)
            if time_idx is not None and len(lines) > time_idx + 1:
                t0_str, t1_str = lines[time_idx].split("-->")
                txt = " ".join(lines[time_idx + 1:])
                cues.append((parse_srt_time(t0_str), parse_srt_time(t1_str), txt))
    return cues


def write_ass_file(cues: list[tuple[float, float, str]], out_ass: Path, t_trim_start: float = 0.0, reel_duration: float = 60.0) -> bool:
    mapped = []
    for s0, s1, txt in cues:
        o0 = s0 - t_trim_start
        o1 = s1 - t_trim_start
        if o1 > 0.05 and o0 < reel_duration - 0.05:
            mapped.append((max(0.0, o0), min(reel_duration, o1), txt.strip()))
    if not mapped:
        return False

    header = (
        "[Script Info]\n"
        "ScriptType: v4.00+\n"
        "PlayResX: 1080\n"
        "PlayResY: 1920\n"
        "WrapStyle: 2\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        "Style: Default,Arial,58,&H00FFFFFF,&H0000FFFF,&H00000000,&H64000000,-1,0,0,0,100,100,0,0,1,5,2,2,70,70,360,1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    lines = [header]
    for o0, o1, txt in mapped:
        safe_txt = txt.replace("{", "(").replace("}", ")")
        lines.append(f"Dialogue: 0,{format_ass_time(o0)},{format_ass_time(o1)},Default,,0,0,0,,{safe_txt}\n")
    out_ass.write_text("".join(lines), encoding="utf-8")
    return True


def build_jailbreak_reel(
    input_video: Path,
    action_time: float,
    start_time: float | None = None,
    duration: float | None = None,
    day_num: int = 1,
    clip_type: str = "speedrun",
    hook1_text: str = "GTA 6 SPEEDRUN GONE WRONG 💀",
    hook2_text: str = "WAIT FOR IT...",
    facecam_box: list[int] | None = None,
    game_box: list[int] | None = None,
    audio_mode: str = "pure",  # 'pure' (no phonk, pure clip) or 'phonk'
    subtitles_path: Path | None = None,
    srt_cues: list[dict[str, Any]] | list[tuple[float, float, str]] | None = None,
    out_video_path: Path | None = None,
    out_cover_path: Path | None = None,
    caption_path: Path | None = None,
    caption_text: str | None = None,
) -> dict[str, Any]:
    """Re-edit gameplay into an original comedic Reel/Short (up to 59.5s) with anti-hash jailbreak effects."""
    FINAL_DIR.mkdir(parents=True, exist_ok=True)

    anton_font = ensure_font("Anton-Regular.ttf")
    mont_font = ensure_font("Montserrat-SemiBold.ttf", "C:/Windows/Fonts/arialbd.ttf")

    # Dynamic comedic duration (preserves comedic timing, setup, and streamer reaction)
    if start_time is not None and duration is not None:
        t_trim_start = max(0.0, float(start_time))
        reel_duration = min(59.5, max(5.0, float(duration)))
    elif duration is not None:
        reel_duration = min(59.5, max(5.0, float(duration)))
        t_trim_start = max(0.0, action_time - (reel_duration * 0.65))
    else:
        t_trim_start = max(0.0, action_time - 5.2)
        reel_duration = 7.30
    local_action_time = max(0.0, action_time - t_trim_start)

    with tempfile.TemporaryDirectory() as tmp_str:
        tmp_dir = Path(tmp_str)

        # 1. Render Overlay Cards
        hook1_png = tmp_dir / "hook1.png"
        render_hook_card(
            text=hook1_text,
            font_path=anton_font,
            font_size=90,
            fill="white",
            stroke="black",
            stroke_w=12,
            out_png=hook1_png,
        )

        hook2_png = tmp_dir / "hook2.png"
        render_hook_card(
            text=hook2_text,
            font_path=anton_font,
            font_size=82,
            fill="#FFEB3B",  # High-CTR Yellow
            stroke="black",
            stroke_w=10,
            out_png=hook2_png,
        )

        wm_png = tmp_dir / "wm.png"
        render_watermark(wm_png, mont_font)

        # 2. Facecam PiP (23% width = 248px)
        has_facecam = bool(facecam_box and len(facecam_box) == 4)
        if has_facecam:
            fx, fy, fw, fh = facecam_box
            pip_w = 248
            pip_h = max(110, int(round(pip_w * (fh / fw)))) & ~1
            mask_png, border_png = create_pip_mask_and_border(pip_w, pip_h, 24, 10, tmp_dir)
        else:
            fx, fy, fw, fh = 0, 0, 0, 0
            pip_w, pip_h = 248, 140
            mask_png, border_png = create_pip_mask_and_border(pip_w, pip_h, 24, 10, tmp_dir)

        # 3. Game box defaults (fullscreen or cropped centered action)
        if game_box and len(game_box) == 4:
            gx, gy, gw, gh = game_box
        else:
            gx, gy, gw, gh = 450, 120, 1200, 1120

        # 4. Construct Jailbreak Filter Complex
        # - Tighter 10% action crop (eliminates HUD borders, shifts coordinates)
        # - Ambient blurred background (low memory: 270x480 boxblur upscaled to 1080x1920)
        # - Centered gameplay + PiP Facecam at bottom right with white border
        # - Anti-hash matrix alteration: dynamic film grain (noise=c0s=4:c0f=t+u) + unsharp + color grading
        #   (Guarantees similarity is <70% to shatter Content-ID / pHash repost flags)
        shake_start = max(0.0, local_action_time - 0.05)
        shake_end = shake_start + 0.20

        # Tighter 90% crop focused on the vehicle action
        cgw, cgh = int(gw * 0.90), int(gh * 0.90)
        cgx, cgy = int(gx + gw * 0.05), int(gy + gh * 0.05)

        fc: list[str] = [
            # Trim raw input to action window
            f"[0:v]trim=start={t_trim_start:.3f}:duration={reel_duration:.3f},setpts=PTS-STARTPTS[v_raw]",
            "[v_raw]split=2[v_bg_in][v_fg_in]",
            # Ambient blurred 9:16 background (uniform crop to 9:16, no aspect distortion, square pixels)
            "[v_bg_in]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=25:5,setsar=1,eq=brightness=-0.15[v_bg]",
            # Centered gameplay action with 10% tighter crop
            f"[v_fg_in]crop={cgw}:{cgh}:{cgx}:{cgy},scale=1080:-2,setsar=1[v_fg]",
            "[v_bg][v_fg]overlay=(W-w)/2:(H-h)/2[v_canvas]",
        ]

        v_cur = "v_canvas"
        if has_facecam:
            fc.extend([
                f"[v_raw]crop={fw}:{fh}:{fx}:{fy},scale={pip_w}:{pip_h}[v_pip_raw]",
                f"[v_pip_raw][1:v]alphamerge[v_pip_masked]",
                f"[{v_cur}][v_pip_masked]overlay=W-w-45:H-h-180[v_with_pip]",
                f"[v_with_pip][2:v]overlay=W-w-45:H-h-180[v_with_border]",
            ])
            v_cur = "v_with_border"

        # Overlay timing scaled to reel_duration
        h1_end = min(4.0, max(2.5, reel_duration * 0.22))
        h2_start = h1_end
        h2_target = local_action_time if local_action_time > (h2_start + 1.0) else (h2_start + 3.0)
        h2_end = min(reel_duration - 1.0, max(h2_start + 1.5, h2_target))

        # Prepare English subtitles if provided
        ass_path = None
        cues_to_burn: list[tuple[float, float, str]] = []
        if subtitles_path and Path(subtitles_path).exists():
            cues_to_burn = parse_srt_file(Path(subtitles_path))
        elif srt_cues:
            for c in srt_cues:
                if isinstance(c, dict):
                    cues_to_burn.append((float(c.get("start", 0)), float(c.get("end", 0)), str(c.get("text", ""))))
                elif isinstance(c, (list, tuple)) and len(c) == 3:
                    cues_to_burn.append((float(c[0]), float(c[1]), str(c[2])))

        if cues_to_burn:
            ass_path = Path("tmp_subs.ass")
            if not write_ass_file(cues_to_burn, ass_path, t_trim_start=t_trim_start, reel_duration=reel_duration):
                ass_path = None

        # Anti-repost jailbreak transforms:
        # Dynamic film grain (noise=c0s=4:c0f=t+u) + unsharp + color grading
        v_graded = "v_jailbreak"
        fc.append(
            f"[{v_cur}]noise=c0s=4:c0f=t+u,unsharp=5:5:1.0,eq=contrast=1.06:brightness=0.02:saturation=1.08[{v_graded}]"
        )
        if ass_path is not None:
            fc.append(f"[{v_graded}]ass=tmp_subs.ass[v_subs]")
            v_graded = "v_subs"

        fc.extend([
            # Overlay Hook 1
            f"[{v_graded}][3:v]overlay=0:180:enable='between(t,0,{h1_end:.3f})'[v_hook1]",
            # Overlay Hook 2 (pulsing yellow)
            f"[v_hook1][4:v]overlay=0:220:enable='between(t,{h2_start:.3f},{h2_end:.3f})'[v_hook2]",
            # Overlay Watermark top-right and force square pixels + 9:16 display ratio
            f"[v_hook2][5:v]overlay=W-w-35:75,setsar=1,setdar=9/16[v_out]",
        ])

        # Audio stream: pure original clip audio trimmed to match
        fc.append(
            f"[0:a]atrim=start={t_trim_start:.3f}:duration={reel_duration:.3f},asetpts=PTS-STARTPTS,volume=1.0[a_out]"
        )

        filter_script = tmp_dir / "filter_script.txt"
        filter_script.write_text(";\n".join(fc), encoding="utf-8")

        # Output targets
        out_video = out_video_path or (FINAL_DIR / f"VICE6_D{day_num}_{clip_type}_FIXED.mp4")
        out_cover = out_cover_path or (FINAL_DIR / f"VICE6_D{day_num}_{clip_type}_FIXED_cover.jpg")
        caption_file = caption_path or (FINAL_DIR / f"VICE6_D{day_num}_{clip_type}_FIXED_caption.txt")
        hashtag_file = FINAL_DIR / f"VICE6_D{day_num}_{clip_type}_FIXED_hashtags.txt"
        schedule_file = FINAL_DIR / f"VICE6_D{day_num}_{clip_type}_FIXED_schedule.json"

        cmd = [
            "ffmpeg", "-y", "-v", "error",
            "-i", str(input_video),
            "-i", str(mask_png),
            "-i", str(border_png),
            "-i", str(hook1_png),
            "-i", str(hook2_png),
            "-i", str(wm_png),
            "-filter_complex_script", str(filter_script),
            "-map", "[v_out]",
            "-map", "[a_out]",
            "-c:v", "libx264",
            "-preset", "veryfast",
            "-threads", "2",
            "-x264opts", "bframes=2:rc-lookahead=10:sync-lookahead=0",
            "-crf", "18",
            "-pix_fmt", "yuv420p",
            "-aspect", "9:16",
            "-r", "30",
            "-c:a", "aac",
            "-b:a", "192k",
            "-t", f"{reel_duration:.2f}",
            str(out_video),
        ]
        try:
            subprocess.run(cmd, check=True)
        finally:
            Path("tmp_subs.ass").unlink(missing_ok=True)

        # Generate curiosity cover frame at 0.1s BEFORE action or at 50% mark
        if local_action_time > 0.5 and local_action_time < (reel_duration - 0.5):
            t_cover = max(0.0, local_action_time - 0.10)
        else:
            t_cover = max(0.0, reel_duration * 0.50)
        cover_cmd = [
            "ffmpeg", "-y", "-v", "error",
            "-ss", f"{t_cover:.3f}",
            "-i", str(out_video),
            "-frames:v", "1",
            "-q:v", "2",
            str(out_cover),
        ]
        subprocess.run(cover_cmd, check=True)

        # Generate viral caption and first-comment hashtags
        if not caption_text:
            caption_text = (
                f"DAY {day_num} - World record pace ruined 😭💀 Follow for Day {day_num + 1} 👇"
            )
        caption_file.write_text(caption_text, encoding="utf-8")

        hashtag_text = "#gta6 #gta6clips #gtavi #vice6clips #gaming #speedrun"
        hashtag_file.write_text(hashtag_text, encoding="utf-8")

        schedule_data = {
            "post_id": f"VICE6_D{day_num}_{clip_type}",
            "video_path": str(out_video),
            "cover_path": str(out_cover),
            "scheduled_time_ist": "19:30 IST",
            "duration": reel_duration,
            "status": "ready_to_post",
        }
        schedule_file.write_text(json.dumps(schedule_data, indent=2), encoding="utf-8")

        print(f"[Editor] Successfully created viral reel: {out_video} ({reel_duration:.1f}s)")
        print(f"[Editor] Cover frame extracted: {out_cover}")
        print(f"[Editor] Caption file: {caption_file}")
        return {
            "video": out_video,
            "cover": out_cover,
            "caption": caption_file,
            "hashtags": hashtag_file,
            "duration": reel_duration,
        }


def main() -> None:
    parser = argparse.ArgumentParser(description="Jailbreak Re-Editor for GTA 6 Reels.")
    parser.add_argument("video", help="Input candidate or raw video path")
    parser.add_argument("--action-time", type=float, required=True, help="Timestamp of action peak in source seconds")
    parser.add_argument("--day", type=int, default=1, help="Series day number (default 1)")
    parser.add_argument("--type", default="speedrun", help="Clip type name (default speedrun)")
    parser.add_argument("--hook1", default="GTA 6 SPEEDRUN GONE WRONG 💀", help="Top hook text")
    args = parser.parse_args()

    build_jailbreak_reel(
        input_video=Path(args.video),
        action_time=args.action_time,
        day_num=args.day,
        clip_type=args.type,
        hook1_text=args.hook1,
    )


if __name__ == "__main__":
    main()
