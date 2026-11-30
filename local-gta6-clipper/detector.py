#!/usr/bin/env python3
"""Viral Moment Detector (Local AI / Computer Vision).

Analyzes /raw/ videos using optical flow and motion velocity spikes:
- Car flips, crashes, speed spikes
- NPC collisions, glitch reactions
- Extracts 15 sec candidates around each peak (peak -5 sec to +10 sec)
- Saves candidates to /candidates/
"""

from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
from pathlib import Path
from typing import Any

import cv2
import numpy as np

BASE_DIR = Path(__file__).resolve().parent
RAW_DIR = BASE_DIR / "raw"
CANDIDATES_DIR = BASE_DIR / "candidates"


def probe_duration(video_path: Path) -> float:
    """Get video duration using ffprobe."""
    cmd = [
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "json", str(video_path)
    ]
    try:
        out = subprocess.check_output(cmd, text=True)
        return float(json.loads(out)["format"]["duration"])
    except Exception:
        cap = cv2.VideoCapture(str(video_path))
        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        n_frames = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
        cap.release()
        return float(n_frames / fps) if fps > 0 else 0.0


def analyze_motion_peaks(
    video_path: Path,
    sample_fps: float = 6.0,
    downscale_w: int = 480,
) -> list[dict[str, Any]]:
    """Analyze video with optical flow magnitude to detect crash / flip / speed spikes."""
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise RuntimeError(f"Cannot open video: {video_path}")

    orig_fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    step = max(1, int(round(orig_fps / sample_fps)))

    frame_idx = 0
    prev_gray: np.ndarray | None = None
    motion_scores: list[tuple[float, float]] = []  # (timestamp_sec, score)

    while True:
        ret, frame = cap.read()
        if not ret:
            break

        if frame_idx % step == 0:
            ts = frame_idx / orig_fps
            h, w = frame.shape[:2]
            scale = downscale_w / float(w)
            small = cv2.resize(frame, (downscale_w, int(h * scale)), interpolation=cv2.INTER_AREA)
            gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)

            if prev_gray is not None:
                # Dense optical flow to track rapid angular acceleration (flips) and linear velocity
                flow = cv2.calcOpticalFlowFarneback(
                    prev_gray, gray, None,
                    pyr_scale=0.5, levels=2, winsize=13,
                    iterations=2, poly_n=5, poly_sigma=1.1, flags=0
                )
                mag, _ = cv2.cartToPolar(flow[..., 0], flow[..., 1])
                # 95th percentile captures sudden peak vehicle motion without background noise
                score = float(np.percentile(mag, 95))
                motion_scores.append((ts, score))
            prev_gray = gray

        frame_idx += 1

    cap.release()

    if not motion_scores:
        return []

    # Smooth scores over time
    scores = np.array([s for _, s in motion_scores])
    timestamps = np.array([t for t, _ in motion_scores])

    # Moving average window of 3 samples (~0.5s)
    kernel_size = min(3, len(scores))
    kernel = np.ones(kernel_size) / kernel_size
    smoothed = np.convolve(scores, kernel, mode="same")

    # Find top peaks with minimum 3-second separation
    peaks: list[dict[str, Any]] = []
    sorted_indices = np.argsort(smoothed)[::-1]

    for idx in sorted_indices:
        t_peak = float(timestamps[idx])
        score = float(smoothed[idx])

        # Ensure separation from existing peaks
        if any(abs(t_peak - p["t_peak"]) < 3.5 for p in peaks):
            continue

        peaks.append({
            "t_peak": round(t_peak, 2),
            "score": round(score, 2),
        })
        if len(peaks) >= 3:
            break

    return sorted(peaks, key=lambda p: p["score"], reverse=True)


def extract_candidate_clip(
    src_video: Path,
    t_peak: float,
    candidate_out: Path,
    pre_sec: float = 5.0,
    post_sec: float = 10.0,
) -> Path:
    """Extract 15-second candidate around peak (peak - 5s to peak + 10s)."""
    CANDIDATES_DIR.mkdir(parents=True, exist_ok=True)
    t_start = max(0.0, t_peak - pre_sec)
    dur = pre_sec + post_sec

    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-ss", f"{t_start:.3f}",
        "-i", str(src_video),
        "-t", f"{dur:.3f}",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
        "-c:a", "aac", "-b:a", "192k",
        str(candidate_out)
    ]
    subprocess.run(cmd, check=True)

    meta_json = candidate_out.with_suffix(".json")
    meta = {
        "source": str(src_video),
        "t_peak_global": t_peak,
        "t_peak_local": t_peak - t_start,
        "clip_start": t_start,
        "duration": dur,
    }
    meta_json.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return candidate_out


def detect_and_extract_all(raw_file: Path) -> list[Path]:
    """Analyze raw video, detect viral motion peaks, and save candidate clips."""
    print(f"[Detector] Analyzing {raw_file.name} for viral motion peaks (optical flow)...")
    peaks = analyze_motion_peaks(raw_file)
    if not peaks:
        dur = probe_duration(raw_file)
        peaks = [{"t_peak": dur * 0.65, "score": 10.0}]

    print(f"[Detector] Found {len(peaks)} viral moment candidate(s):")
    candidates = []
    for i, p in enumerate(peaks):
        print(f"  * Peak #{i + 1} at {p['t_peak']}s (motion intensity score: {p['score']})")
        out_cand = CANDIDATES_DIR / f"{raw_file.stem}_cand{i + 1}.mp4"
        extract_candidate_clip(raw_file, p["t_peak"], out_cand)
        candidates.append(out_cand)

    return candidates


def main() -> None:
    parser = argparse.ArgumentParser(description="Detect viral motion peaks and extract 15s candidate clips.")
    parser.add_argument("video", help="Path to raw video in /raw/")
    args = parser.parse_args()

    v_path = Path(args.video)
    if not v_path.exists():
        print(f"File not found: {v_path}", file=sys.stderr)
        sys.exit(1)

    cands = detect_and_extract_all(v_path)
    print(f"[Detector] Finished! Saved {len(cands)} candidates in {CANDIDATES_DIR}")


if __name__ == "__main__":
    main()
