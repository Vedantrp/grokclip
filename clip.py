#!/usr/bin/env python3
"""Render a 1080x1920, 30 fps vertical clip from a JSON spec using ffmpeg.

Supports:
- Stack layout (facecam crop on top, gameplay crop below)
- Payoff-first teaser segment with dedicated teaser_text
- White flash + synthesized whoosh transition at the teaser cut
- Keep ranges to trim dead setup (all spec timestamps in source seconds)
- Slow-mo ranges and freeze frames with optional text
- Punchline overlays mapped from source seconds to output timeline
- Burned-in SRT subtitles remapped to output timeline (never over facecam)
- Hook text never covering the facecam, credit line, and no emoji in burned text
- Volume boost / loudness check and full-res QA frame extraction
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from PIL import Image, ImageDraw, ImageFont

OUT_W = 1080
OUT_H = 1920
FPS = 30
FACECAM_H = 640
GAME_H = OUT_H - FACECAM_H  # 1280

FONTS_DIR = Path(__file__).resolve().parent / "assets" / "fonts"
AUDIO_DIR = Path(__file__).resolve().parent / "assets" / "audio"
SFX_DIR = Path(__file__).resolve().parent / "assets" / "sfx"


def _ensure_font(font_filename: str, fallback_candidates: list[Path]) -> Path:
    FONTS_DIR.mkdir(parents=True, exist_ok=True)
    target = FONTS_DIR / font_filename
    if target.exists():
        return target
    for c in fallback_candidates:
        if c.exists():
            return c
    return target


def _build_pip_mask_and_border(w: int, h: int, radius: int, border_px: int, out_dir: Path) -> tuple[Path, Path]:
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
    d_b.rounded_rectangle([sb // 2, sb // 2, sw - 1 - sb // 2, sh - 1 - sb // 2], radius=sr, outline=(255, 255, 255, 255), width=sb)
    border = border_hi.resize((w, h), Image.Resampling.LANCZOS)
    border.save(border_path)
    return mask_path, border_path


def _render_hook_card(
    text: str,
    font_path: Path,
    font_size: int,
    fill: str,
    stroke: str,
    stroke_w: int,
    out_png: Path,
    canvas_w: int = 1080,
    canvas_h: int = 340,
) -> Path:
    im = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(im)
    font = ImageFont.truetype(str(font_path), font_size) if font_path.exists() else ImageFont.load_default()
    emoji_font = None
    for ef in ["C:/Windows/Fonts/seguiemj.ttf", "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf"]:
        if Path(ef).exists():
            emoji_font = ImageFont.truetype(ef, int(font_size * 0.85))
            break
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
    im.save(out_png)
    return out_png


def _render_watermark(out_png: Path, font_path: Path) -> Path:
    im = Image.new("RGBA", (360, 60), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    f = ImageFont.truetype(str(font_path), 16) if font_path.exists() else ImageFont.load_default()
    d.text((10, 10), "VICE6CLIPS.GAMING", font=f, fill=(255, 255, 255, int(255 * 0.18)))
    im.save(out_png)
    return out_png


def _find_or_synthesize_trending_audio(out_dir: Path, duration: float) -> Path:
    # Prefer dedicated instrumental phonk drift (no lyrics)
    preferred_phonk = AUDIO_DIR / "phonk_drift_instrumental.wav"
    if preferred_phonk.exists():
        return preferred_phonk

    patterns = ["*AURIX232*", "*phonk*", "*drift*", "*.mp3", "*.wav"]
    for p in [AUDIO_DIR, Path(__file__).resolve().parent, Path.home() / "Downloads"]:
        if not p.exists():
            continue
        for pat in patterns:
            matches = list(p.glob(pat))
            if matches:
                return matches[0]
    out_wav = out_dir / "cloud_phonk.wav"
    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-f", "lavfi", "-i", f"sine=frequency=55:duration={duration:.2f}",
        "-f", "lavfi", "-i", f"anoisesrc=d={duration:.2f}:c=pink:r=48000:a=0.15",
        "-filter_complex",
        "[0:a]volume=1.5,lowpass=f=120[sub];"
        "[1:a]lowpass=f=2000,volume=0.35[snare];"
        "[sub][snare]amix=inputs=2:duration=first[aout]",
        "-map", "[aout]",
        "-c:a", "pcm_s16le", str(out_wav)
    ]
    subprocess.run(cmd, check=True)
    return out_wav


def detect_font() -> tuple[str, str]:
    """Return (escaped_ffmpeg_fontfile_path, ass_font_name) for Windows or Linux."""
    candidates = [
        (Path("C:/Windows/Fonts/arialbd.ttf"), "Arial"),
        (Path("C:/Windows/Fonts/segoeuib.ttf"), "Segoe UI"),
        (Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"), "DejaVu Sans"),
        (Path("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"), "Liberation Sans"),
    ]
    for p, name in candidates:
        if p.exists():
            escaped = p.as_posix().replace(":", "\\:")
            return escaped, name
    return "", "Sans"


FONT_PATH, ASS_FONT_NAME = detect_font()

# Matches common emoji / pictograph blocks (burned-in ffmpeg text renders them as boxes).
EMOJI_RE = re.compile(
    "["
    "\U0001F300-\U0001FAFF"
    "\U00002700-\U000027BF"
    "\U0001F1E6-\U0001F1FF"
    "\U00002600-\U000026FF"
    "]+",
    flags=re.UNICODE,
)


@dataclass
class TimelinePiece:
    """Maps one contiguous source interval (or freeze) onto the output timeline."""

    out_start: float
    out_end: float
    src_start: float
    src_end: float
    speed: float = 1.0
    is_freeze: bool = False
    is_teaser: bool = False
    freeze_text: str | None = None


def escape_ff_path(path: Path) -> str:
    """Escape a filesystem path for ffmpeg filter parameters on Windows/POSIX."""
    s = path.resolve().as_posix()
    return s.replace(":", "\\:").replace("'", "\\'")


def validate_no_emoji(label: str, text: str, strip_emoji: bool) -> str:
    """Reject or strip emoji in burned-in text per renderer rules."""
    if not text:
        return text
    if EMOJI_RE.search(text):
        if strip_emoji:
            return EMOJI_RE.sub("", text).strip()
        raise ValueError(
            f"Emoji found in burned-in text ({label}): {text!r}. "
            "Remove emoji from on-screen text (or pass --strip-emoji)."
        )
    return text


def wrap_caption(text: str, width: int = 24) -> str:
    """Wrap burned-in overlay text cleanly without breaking short phrases awkwardly."""
    lines: list[str] = []
    for raw_line in text.splitlines():
        wrapped = textwrap.wrap(raw_line.strip(), width=width)
        lines.extend(wrapped if wrapped else [""])
    return "\n".join(lines)


def build_atempo_chain(speed: float) -> str:
    """Build chained atempo filters for speeds outside [0.5, 2.0]."""
    factors: list[float] = []
    rem = speed
    while rem < 0.5:
        factors.append(0.5)
        rem /= 0.5
    while rem > 2.0:
        factors.append(2.0)
        rem /= 2.0
    factors.append(rem)
    return ",".join(f"atempo={f:.6f}" for f in factors)


def probe_video(src: Path) -> dict[str, Any]:
    """Probe format duration, video stream duration/frames, and audio presence."""
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration:stream=codec_type,width,height,duration,nb_frames",
        "-of",
        "json",
        str(src),
    ]
    out = subprocess.check_output(cmd, text=True)
    data = json.loads(out)
    streams = data.get("streams", [])
    has_audio = any(s.get("codec_type") == "audio" for s in streams)
    v_stream = next((s for s in streams if s.get("codec_type") == "video"), {})
    duration = float(data["format"]["duration"])
    video_duration = float(v_stream.get("duration") or duration)
    nb_frames = int(v_stream["nb_frames"]) if v_stream.get("nb_frames") else None
    return {
        "duration": duration,
        "video_duration": video_duration,
        "nb_frames": nb_frames,
        "has_audio": has_audio,
    }


def split_keep_ranges(
    keep: list[list[float]],
    slowmos: list[dict[str, Any]],
    freezes: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Split keep ranges into ordered normal, slowmo, and freeze operations."""
    events: list[dict[str, Any]] = []
    for kr in keep:
        s0, s1 = float(kr[0]), float(kr[1])
        if s1 <= s0:
            raise ValueError(f"Invalid keep range: {kr}")

        cuts = {s0, s1}
        for sm in slowmos:
            a, b = float(sm["start"]), float(sm["end"])
            if a < s1 and b > s0:
                cuts.add(max(s0, a))
                cuts.add(min(s1, b))
        for fr in freezes:
            at = float(fr["at"])
            if s0 <= at <= s1:
                cuts.add(at)

        pts = sorted(cuts)
        for i in range(len(pts) - 1):
            a, b = pts[i], pts[i + 1]
            if b - a > 1e-4:
                mid = (a + b) / 2.0
                speed = 1.0
                for sm in slowmos:
                    if float(sm["start"]) <= mid <= float(sm["end"]):
                        speed = float(sm.get("speed", 0.45))
                        break
                events.append(
                    {"kind": "clip", "start": a, "end": b, "speed": speed}
                )
            for fr in freezes:
                if abs(float(fr["at"]) - b) <= 1e-4:
                    events.append(
                        {
                            "kind": "freeze",
                            "at": b,
                            "duration": float(fr.get("duration", 0.7)),
                            "text": fr.get("text"),
                        }
                    )
        # Handle freeze right at s0 if not emitted at b
        for fr in freezes:
            if abs(float(fr["at"]) - s0) <= 1e-4:
                events.insert(
                    0,
                    {
                        "kind": "freeze",
                        "at": s0,
                        "duration": float(fr.get("duration", 0.7)),
                        "text": fr.get("text"),
                    },
                )
    return events


def parse_srt_timestamp(ts: str) -> float:
    """Convert SRT timestamp HH:MM:SS,mmm to seconds."""
    ts = ts.strip().replace(".", ",")
    hms, ms = ts.split(",")
    h, m, s = [int(x) for x in hms.split(":")]
    return h * 3600 + m * 60 + s + int(ms) / 1000.0


def parse_srt(path: Path, strip_emoji: bool) -> list[tuple[float, float, str]]:
    """Parse an SRT file into (start_sec, end_sec, text) tuples."""
    raw = path.read_text(encoding="utf-8-sig")
    blocks = re.split(r"\r?\n\s*\r?\n", raw.strip())
    cues: list[tuple[float, float, str]] = []
    for blk in blocks:
        lines = [ln.strip() for ln in blk.splitlines() if ln.strip()]
        if len(lines) < 2:
            continue
        time_idx = 1 if "-->" in lines[1] else 0
        if "-->" not in lines[time_idx]:
            continue
        left, right = [p.strip() for p in lines[time_idx].split("-->")]
        t0 = parse_srt_timestamp(left)
        t1 = parse_srt_timestamp(right)
        txt = " ".join(lines[time_idx + 1 :])
        txt = validate_no_emoji("subtitle", txt, strip_emoji)
        if t1 > t0 and txt:
            cues.append((t0, t1, txt))
    return cues


def map_source_interval(
    s0: float,
    s1: float,
    pieces: list[TimelinePiece],
    include_teaser: bool,
) -> list[tuple[float, float]]:
    """Project a source-second interval [s0, s1] onto output timeline intervals."""
    out: list[tuple[float, float]] = []
    for p in pieces:
        if p.is_freeze:
            continue
        if p.is_teaser and not include_teaser:
            continue
        ov0 = max(s0, p.src_start)
        ov1 = min(s1, p.src_end)
        if ov1 - ov0 > 0.03:
            o0 = p.out_start + (ov0 - p.src_start) / p.speed
            o1 = p.out_start + (ov1 - p.src_start) / p.speed
            out.append((o0, o1))
    return out


def format_ass_time(sec: float) -> str:
    """Format seconds as ASS timestamp H:MM:SS.cc."""
    sec = max(0.0, sec)
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = int(sec % 60)
    cs = int(round((sec - math.floor(sec)) * 100))
    if cs >= 100:
        s += 1
        cs -= 100
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def write_ass_subtitles(
    cues: list[tuple[float, float, str]],
    pieces: list[TimelinePiece],
    out_ass: Path,
    include_teaser: bool = True,
) -> bool:
    """Remap SRT cues to output timeline and write an ASS file in the safe gameplay zone."""
    mapped: list[tuple[float, float, str]] = []
    for s0, s1, txt in cues:
        for o0, o1 in map_source_interval(s0, s1, pieces, include_teaser=include_teaser):
            mapped.append((o0, o1, txt))
    if not mapped:
        return False

    header = (
        "[Script Info]\n"
        "ScriptType: v4.00+\n"
        f"PlayResX: {OUT_W}\n"
        f"PlayResY: {OUT_H}\n"
        "WrapStyle: 2\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
        "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Default,{ASS_FONT_NAME},54,&H00FFFFFF,&H0000FFFF,&H00000000,&H64000000,"
        "-1,0,0,0,100,100,0,0,1,4,2,2,80,80,350,1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    lines = [header]
    for o0, o1, txt in mapped:
        safe_txt = txt.replace("{", "(").replace("}", ")")
        lines.append(
            f"Dialogue: 0,{format_ass_time(o0)},{format_ass_time(o1)},Default,,0,0,0,,{safe_txt}\n"
        )
    out_ass.write_text("".join(lines), encoding="utf-8")
    return True


def make_contact_sheet(video: Path, out_img: Path, interval: float = 2.0, cols: int = 4) -> None:
    """Create a timestamped contact sheet grid from any video."""
    probe = probe_video(video)
    dur = max(probe["duration"], 0.1)
    n_frames = max(1, int(math.floor(dur / interval)) + 1)
    rows = max(1, math.ceil(n_frames / cols))
    font_arg = f"fontfile='{FONT_PATH}':" if FONT_PATH else ""
    vf = (
        f"fps=1/{interval},"
        "scale=480:-2,"
        f"drawtext={font_arg}text='%{{pts\\:hms}}':"
        "x=10:y=10:fontsize=26:fontcolor=white:borderw=3:bordercolor=black,"
        f"tile={cols}x{rows}"
    )
    cmd = [
        "ffmpeg",
        "-y",
        "-v",
        "error",
        "-i",
        str(video),
        "-vf",
        vf,
        "-frames:v",
        "1",
        str(out_img),
    ]
    subprocess.run(cmd, check=True)


def extract_qa_frames(
    out_video: Path,
    qa_dir: Path,
    t_flash: float | None,
    t_payoff: float,
    video_dur: float,
    nb_frames: int | None,
) -> list[Path]:
    """Extract full-res QA frames (hook, flash, payoff, end) and contact sheet."""
    qa_dir.mkdir(parents=True, exist_ok=True)
    targets: list[tuple[str, float | None, bool]] = [
        ("qa_hook.png", min(0.25, max(0.0, video_dur - 0.1)), False),
        ("qa_payoff.png", min(t_payoff, max(0.0, video_dur - 0.1)), False),
        ("qa_end.png", max(0.0, video_dur - 0.08), True),
    ]
    if t_flash is not None:
        targets.append(("qa_flash.png", min(t_flash, max(0.0, video_dur - 0.1)), False))

    saved: list[Path] = []
    for name, ts, is_end in targets:
        dst = qa_dir / name
        if is_end and nb_frames and nb_frames > 0:
            cmd = [
                "ffmpeg",
                "-y",
                "-v",
                "error",
                "-i",
                str(out_video),
                "-vf",
                f"select=eq(n\\,{nb_frames - 1})",
                "-vsync",
                "vfr",
                "-frames:v",
                "1",
                str(dst),
            ]
        else:
            cmd = [
                "ffmpeg",
                "-y",
                "-v",
                "error",
                "-ss",
                f"{ts:.3f}",
                "-i",
                str(out_video),
                "-frames:v",
                "1",
                str(dst),
            ]
        subprocess.run(cmd, check=True)
        if dst.exists():
            saved.append(dst)

    sheet_path = qa_dir / "qa_contact.png"
    make_contact_sheet(out_video, sheet_path, interval=2.0, cols=4)
    saved.append(sheet_path)
    return saved


def measure_loudness(video: Path) -> dict[str, float | None]:
    """Run ffmpeg volumedetect to report mean and max dB."""
    cmd = [
        "ffmpeg",
        "-v",
        "info",
        "-i",
        str(video),
        "-af",
        "volumedetect",
        "-f",
        "null",
        "-",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    mean_db = max_db = None
    for line in proc.stderr.splitlines():
        if "mean_volume:" in line:
            mean_db = float(line.split("mean_volume:")[1].split("dB")[0].strip())
        elif "max_volume:" in line:
            max_db = float(line.split("max_volume:")[1].split("dB")[0].strip())
    return {"mean_db": mean_db, "max_db": max_db}


def render_clip(spec_path: Path | str, strip_emoji: bool = False, qa_frames: bool = True) -> None:
    """Render a vertical stacked clip from a JSON spec."""
    spec_path = Path(spec_path)
    spec_dir = spec_path.parent
    spec = json.loads(spec_path.read_text(encoding="utf-8"))

    src = Path(spec["src"])
    if not src.is_absolute():
        src = spec_dir / src
    if not src.exists():
        raise FileNotFoundError(f"Source video not found: {src}")

    out_path = Path(spec["out"])
    if not out_path.is_absolute():
        out_path = spec_dir / out_path
    out_path.parent.mkdir(parents=True, exist_ok=True)

    layout = spec.get("layout", "stack")
    if layout not in ("stack", "full"):
        raise ValueError(f"Unsupported layout {layout!r}; expected 'stack' or 'full'.")

    credit = validate_no_emoji("credit", spec.get("credit", ""), strip_emoji)
    if not credit:
        raise ValueError("Spec must include a non-empty 'credit' line.")

    teaser = spec.get("teaser")
    teaser_text = validate_no_emoji("teaser_text", spec.get("teaser_text", ""), strip_emoji)
    keep = spec.get("keep") or []
    if not keep:
        raise ValueError("Spec must include at least one [start, end] range in 'keep'.")

    slowmos = spec.get("slowmo") or []
    freezes = spec.get("freeze") or []
    for fr in freezes:
        if fr.get("text"):
            fr["text"] = validate_no_emoji("freeze.text", fr["text"], strip_emoji)

    punchlines = spec.get("punchlines") or []
    for pl in punchlines:
        pl["text"] = validate_no_emoji("punchlines.text", pl["text"], strip_emoji)

    facecam = spec.get("facecam")  # [x, y, w, h] for stack layout
    game = spec["game"]            # [x, y, w, h]
    if layout == "stack" and (not facecam or len(facecam) != 4):
        raise ValueError("'facecam' must be [x, y, w, h] for 'stack' layout.")
    if len(game) != 4:
        raise ValueError("'game' must be [x, y, w, h].")

    probe = probe_video(src)
    has_audio = probe["has_audio"]
    volume = float(spec.get("volume", 1.0))

    with tempfile.TemporaryDirectory(prefix="clip_build_") as tmp:
        tmp_dir = Path(tmp)
        fc: list[str] = []

        # 1. Build base 1080x1920 video [v_stack]
        gx, gy, gw, gh = [int(v) for v in game]
        # Always 100% fullscreen gameplay canvas (ambient blurred 9:16 background + centered crisp action)
        fc.append(
            f"[0:v]fps={FPS},crop={gw}:{gh}:{gx}:{gy},split=2[fg_raw][bg_raw]"
        )
        fc.append(
            f"[bg_raw]scale={OUT_W}:{OUT_H}:force_original_aspect_ratio=increase,"
            f"crop={OUT_W}:{OUT_H},boxblur=24:4,eq=brightness=-0.12,setsar=1[v_bg]"
        )
        fc.append(
            f"[fg_raw]scale={OUT_W}:1080:force_original_aspect_ratio=decrease,setsar=1[v_fg]"
        )
        fc.append(
            "[v_bg][v_fg]overlay=(W-w)/2:(H-h)/2:shortest=1,setsar=1[v_game_canvas]"
        )

        extra_inputs: list[Path] = []
        anton_font = _ensure_font("Anton-Regular.ttf", [Path("C:/Windows/Fonts/impact.ttf")])
        mont_font = _ensure_font("Montserrat-SemiBold.ttf", [Path("C:/Windows/Fonts/arialbd.ttf")])

        if (layout in ("stack", "pip")) and facecam and len(facecam) == 4:
            fx, fy, fw, fh = [int(v) for v in facecam]
            pip_w = 238
            pip_h = max(100, int(round(pip_w * (fh / fw)))) & ~1
            mask_png, border_png = _build_pip_mask_and_border(pip_w, pip_h, 24, 10, tmp_dir)
            mask_idx = len(extra_inputs) + 1
            extra_inputs.append(mask_png)
            border_idx = len(extra_inputs) + 1
            extra_inputs.append(border_png)

            fc.append(
                f"[0:v]fps={FPS},crop={fw}:{fh}:{fx}:{fy},scale={pip_w}:{pip_h}[pip_s]"
            )
            fc.append(
                f"[pip_s][{mask_idx}:v]alphamerge[pip_r]"
            )
            fc.append(
                f"[v_game_canvas][pip_r]overlay=W-w-45:H-h-180[v_with_cam]"
            )
            fc.append(
                f"[v_with_cam][{border_idx}:v]overlay=W-w-45:H-h-180[v_stack]"
            )
        else:
            fc.append(
                "[v_game_canvas]null[v_stack]"
            )

        # Base streamer audio [a_base] (game engine sound at 40%)
        stream_vol = 0.40
        if has_audio:
            fc.append(
                f"[0:a]aformat=sample_rates=48000:channel_layouts=stereo,volume={stream_vol:.3f}[a_base]"
            )
        else:
            fc.append(
                f"anullsrc=r=48000:cl=stereo:d={probe['duration']:.3f}[a_base]"
            )

        # 2. Slice into ordered timeline pieces
        pieces: list[TimelinePiece] = []
        v_segs: list[str] = []
        a_segs: list[str] = []
        cur_t = 0.0
        seg_idx = 0

        t_flash: float | None = None
        if teaser:
            ts0, ts1 = float(teaser["start"]), float(teaser["end"])
            if ts1 <= ts0:
                raise ValueError(f"Invalid teaser range: {teaser}")
            tdur = ts1 - ts0
            pieces.append(
                TimelinePiece(
                    out_start=cur_t,
                    out_end=cur_t + tdur,
                    src_start=ts0,
                    src_end=ts1,
                    speed=1.0,
                    is_teaser=True,
                )
            )
            cur_t += tdur
            t_flash = cur_t

        main_ops = split_keep_ranges(keep, slowmos, freezes)
        for op in main_ops:
            if op["kind"] == "clip":
                a, b, spd = op["start"], op["end"], op["speed"]
                odur = (b - a) / spd
                pieces.append(
                    TimelinePiece(
                        out_start=cur_t,
                        out_end=cur_t + odur,
                        src_start=a,
                        src_end=b,
                        speed=spd,
                    )
                )
                cur_t += odur
            else:
                fdur = op["duration"]
                pieces.append(
                    TimelinePiece(
                        out_start=cur_t,
                        out_end=cur_t + fdur,
                        src_start=op["at"],
                        src_end=op["at"],
                        speed=1.0,
                        is_freeze=True,
                        freeze_text=op.get("text"),
                    )
                )
                cur_t += fdur

        total_dur = cur_t

        # Split base video & audio for each piece
        n_pieces = len(pieces)
        v_splits = "".join(f"[vs{i}]" for i in range(n_pieces))
        a_splits = "".join(f"[as{i}]" for i in range(n_pieces))
        fc.append(f"[v_stack]split={n_pieces}{v_splits}")
        fc.append(f"[a_base]asplit={n_pieces}{a_splits}")

        for i, p in enumerate(pieces):
            if p.is_freeze:
                fdur = p.out_end - p.out_start
                fc.append(
                    f"[vs{i}]trim=start={p.src_start:.4f}:end={p.src_start + 0.06:.4f},"
                    f"setpts=PTS-STARTPTS,"
                    f"tpad=stop_mode=clone:stop_duration={fdur:.4f},"
                    f"trim=duration={fdur:.4f},setpts=PTS-STARTPTS[vo{i}]"
                )
                fc.append(
                    f"[as{i}]atrim=start=0:end={fdur:.4f},asetpts=PTS-STARTPTS,volume=0[ao{i}]"
                )
            else:
                pts_expr = "(PTS-STARTPTS)" if abs(p.speed - 1.0) < 1e-4 else f"(PTS-STARTPTS)/{p.speed:.6f}"
                fc.append(
                    f"[vs{i}]trim=start={p.src_start:.4f}:end={p.src_end:.4f},"
                    f"setpts={pts_expr}[vo{i}]"
                )
                if abs(p.speed - 1.0) < 1e-4:
                    fc.append(
                        f"[as{i}]atrim=start={p.src_start:.4f}:end={p.src_end:.4f},"
                        f"asetpts=PTS-STARTPTS[ao{i}]"
                    )
                else:
                    atempo = build_atempo_chain(p.speed)
                    fc.append(
                        f"[as{i}]atrim=start={p.src_start:.4f}:end={p.src_end:.4f},"
                        f"asetpts=PTS-STARTPTS,{atempo}[ao{i}]"
                    )
            v_segs.append(f"[vo{i}]")
            a_segs.append(f"[ao{i}]")

        fc.append(f"{''.join(v_segs)}concat=n={n_pieces}:v=1:a=0[v_cat]")
        fc.append(f"{''.join(a_segs)}concat=n={n_pieces}:v=0:a=1[a_cat]")

        # 3. White flash + synthesized whoosh at teaser->main cut
        v_cur = "v_cat"
        a_cur = "a_cat"
        if t_flash is not None:
            f0 = max(0.0, t_flash - 0.06)
            f1 = t_flash + 0.12
            fc.append(
                f"[{v_cur}]drawbox=x=0:y=0:w={OUT_W}:h={OUT_H}:color=white@0.88:t=fill:"
                f"enable='between(t,{f0:.3f},{f1:.3f})'[v_flash]"
            )
            v_cur = "v_flash"

            whoosh_delay_ms = max(0, int(round((t_flash - 0.08) * 1000)))
            fc.append(
                "anoisesrc=d=0.28:c=pink:r=48000,"
                "aformat=channel_layouts=stereo,"
                "bandpass=f=850:width_type=h:w=1400,"
                "afade=t=in:st=0:d=0.08,"
                "afade=t=out:st=0.08:d=0.20,"
                "volume=0.80,"
                f"adelay={whoosh_delay_ms}|{whoosh_delay_ms}[a_whoosh]"
            )
            fc.append(
                f"[{a_cur}][a_whoosh]amix=inputs=2:duration=first:normalize=0[a_mixed]"
            )
            a_cur = "a_mixed"

        # 4. Viral Text Overlays (Hook 1 in Anton Bold, Hook 2 "WAIT FOR IT...", Watermark)
        hook1_png = tmp_dir / "hook1.png"
        _render_hook_card(
            text=teaser_text or "GTA 6 INSANE MOMENT",
            font_path=anton_font,
            font_size=68,
            fill="white",
            stroke="black",
            stroke_w=8,
            out_png=hook1_png,
        )
        h1_idx = len(extra_inputs) + 1
        extra_inputs.append(hook1_png)

        hook2_png = tmp_dir / "hook2.png"
        _render_hook_card(
            text="WAIT FOR IT...",
            font_path=anton_font,
            font_size=62,
            fill="#FFE600",
            stroke="black",
            stroke_w=6,
            out_png=hook2_png,
        )
        h2_idx = len(extra_inputs) + 1
        extra_inputs.append(hook2_png)

        wm_png = tmp_dir / "watermark.png"
        _render_watermark(wm_png, mont_font)
        wm_idx = len(extra_inputs) + 1
        extra_inputs.append(wm_png)

        # Overlay Hook 1 during teaser
        h1_end = max(2.0, (t_flash or 2.5) - 0.07)
        fc.append(
            f"[{v_cur}][{h1_idx}:v]overlay=0:220:enable='between(t,0,{h1_end:.3f})'[v_h1]"
        )
        v_cur = "v_h1"

        # Overlay Hook 2 during setup
        h2_start = (t_flash or 2.5) + 0.15
        h2_end = min(total_dur, h2_start + 3.0)
        fc.append(
            f"[{v_cur}][{h2_idx}:v]overlay=0:240:enable='between(t,{h2_start:.3f},{h2_end:.3f})'[v_h2]"
        )
        v_cur = "v_h2"

        # Watermark top-right
        fc.append(
            f"[{v_cur}][{wm_idx}:v]overlay=W-w-35:80[v_wm]"
        )
        v_cur = "v_wm"

        # Punchlines and freeze texts (never middle credit line)
        for pl in punchlines:
            p_text = pl["text"]
            for o0, o1 in map_source_interval(
                float(pl["start"]), float(pl["end"]), pieces, include_teaser=False
            ):
                if t_flash is not None:
                    o0 = max(o0, t_flash + 0.13)
                if o1 > o0:
                    tf = tmp_dir / f"pl_{len(extra_inputs)}.txt"
                    tf.write_text(wrap_caption(p_text, width=24), encoding="utf-8")
                    next_v = f"v_pl_{len(extra_inputs)}"
                    fc.append(
                        f"[{v_cur}]drawtext=textfile='{escape_ff_path(tf)}':fontsize=52:fontcolor=white:borderw=5:bordercolor=black:"
                        f"text_align=C:line_spacing=10:x=(w-text_w)/2:y=340:"
                        f"enable='between(t,{o0:.3f},{o1:.3f})'[{next_v}]"
                    )
                    v_cur = next_v

        # 5. Burned-in subtitles (remapped ASS in gameplay safe area)
        srt_rel = spec.get("subtitles")
        if srt_rel:
            srt_path = Path(srt_rel)
            if not srt_path.is_absolute():
                srt_path = spec_dir / srt_path
            if srt_path.exists():
                cues = parse_srt(srt_path, strip_emoji=strip_emoji)
                ass_path = tmp_dir / "subs.ass"
                if write_ass_subtitles(cues, pieces, ass_path, include_teaser=True):
                    fc.append(f"[{v_cur}]ass='{escape_ff_path(ass_path)}'[v_sub]")
                    v_cur = "v_sub"

        # 6. Trending audio backing track (20% under) & SFX at flip moment
        trending_audio = _find_or_synthesize_trending_audio(tmp_dir, total_dur + 1.0)
        trend_idx = len(extra_inputs) + 1
        extra_inputs.append(trending_audio)

        screech_sfx = SFX_DIR / "tire_screech.wav"
        screech_idx = len(extra_inputs) + 1
        extra_inputs.append(screech_sfx)

        crash_sfx = SFX_DIR / "car_crash.wav"
        crash_idx = len(extra_inputs) + 1
        extra_inputs.append(crash_sfx)

        # Calculate exact flip moment in output timeline
        flip_time = None
        if teaser:
            ts0 = float(teaser["start"])
            mapped = map_source_interval(ts0, ts0 + 0.1, pieces, include_teaser=False)
            if mapped:
                flip_time = mapped[0][0]
        if flip_time is None:
            flip_time = (t_flash or 0.0) + (total_dur - (t_flash or 0.0)) * 0.65

        screech_delay_ms = max(0, int(round((flip_time - 0.5) * 1000)))
        crash_delay_ms = max(0, int(round((flip_time + 0.2) * 1000)))

        # Trending phonk at 20% volume (auto-ducks to 10% during the flip moment)
        fc.append(
            f"[{trend_idx}:a]atrim=0:{total_dur:.3f},asetpts=PTS-STARTPTS,aformat=channel_layouts=stereo,"
            f"volume='if(between(t,{flip_time - 0.5:.2f},{flip_time + 2.5:.2f}),0.10,0.20)':eval=frame[a_trend]"
        )

        # SFX: Tire screech leading into the flip
        fc.append(
            f"[{screech_idx}:a]atrim=0:1.5,asetpts=PTS-STARTPTS,aformat=channel_layouts=stereo,"
            f"adelay={screech_delay_ms}:all=1,volume=0.85[a_screech]"
        )

        # SFX: Car crash impact at flip collision
        fc.append(
            f"[{crash_idx}:a]atrim=0:2.0,asetpts=PTS-STARTPTS,aformat=channel_layouts=stereo,"
            f"adelay={crash_delay_ms}:all=1,volume=0.90[a_crash]"
        )

        # 4-track mix: Game sound (40%) + Phonk (20%) + Screech SFX + Crash SFX
        fc.append(
            f"[{a_cur}][a_trend][a_screech][a_crash]amix=inputs=4:duration=first:dropout_transition=2:normalize=0[a_out]"
        )

        # 7. Final formatting + render
        fc.append(f"[{v_cur}]fps={FPS},format=yuv420p[v_out]")

        filter_script = tmp_dir / "filtergraph.txt"
        filter_script.write_text(";\n".join(fc), encoding="utf-8")

        cmd = [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            str(src),
        ]
        for inp in extra_inputs:
            cmd.extend(["-i", str(inp)])
        cmd.extend([
            "-filter_complex_script",
            str(filter_script),
            "-map",
            "[v_out]",
            "-map",
            "[a_out]",
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
            "-r",
            str(FPS),
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-movflags",
            "+faststart",
            "-t",
            f"{total_dur:.2f}",
            str(out_path),
        ])
        subprocess.run(cmd, check=True)

    loudness = measure_loudness(out_path)
    out_probe = probe_video(out_path)
    dur = out_probe["video_duration"]
    print(f"Rendered: {out_path} ({dur:.2f}s, {OUT_W}x{OUT_H}@{FPS}fps)")
    if loudness["mean_db"] is not None:
        print(f"Audio loudness: mean={loudness['mean_db']:.1f} dB, max={loudness['max_db']:.1f} dB (target ~ -20 dB)")
    if dur < 12.0 or dur > 20.0:
        print(f"WARNING: Clip length {dur:.2f}s is outside recommended 12-20s window.", file=sys.stderr)

    if qa_frames:
        t_payoff = (t_flash or 0.0) + (dur - (t_flash or 0.0)) * 0.72
        qa_dir = out_path.parent / f"{out_path.stem}_qa"
        saved = extract_qa_frames(
            out_path, qa_dir, t_flash, t_payoff, dur, out_probe["nb_frames"]
        )
        print("QA frames:", ", ".join(str(p) for p in saved))


def main() -> None:
    parser = argparse.ArgumentParser(description="Render 1080x1920 vertical clip from JSON spec.")
    parser.add_argument("spec", nargs="?", help="Path to clip JSON spec.")
    parser.add_argument("--contact-sheet", help="Generate a timestamped contact sheet from a video and exit.")
    parser.add_argument("--sheet-out", help="Output PNG path for --contact-sheet.")
    parser.add_argument("--interval", type=float, default=2.0, help="Seconds per frame for contact sheet (default 2.0).")
    parser.add_argument("--strip-emoji", action="store_true", help="Strip emoji instead of failing if found in burned text.")
    parser.add_argument("--no-qa", action="store_true", help="Skip extracting QA frames after render.")
    args = parser.parse_args()

    if args.contact_sheet:
        vid = Path(args.contact_sheet)
        out_img = Path(args.sheet_out) if args.sheet_out else vid.with_suffix(".sheet.png")
        make_contact_sheet(vid, out_img, interval=args.interval)
        print(f"Contact sheet saved: {out_img}")
        return

    if not args.spec:
        parser.error("Provide a JSON spec path or use --contact-sheet.")

    render_clip(Path(args.spec), strip_emoji=args.strip_emoji, qa_frames=not args.no_qa)


if __name__ == "__main__":
    main()
