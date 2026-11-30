import subprocess
from pathlib import Path
import cloud_ceo

for i in range(1, 6):
    vid = Path(f"clips/GTA-{i:03d}.mp4")
    if not vid.exists():
        continue
    # Extract frame
    out_png = Path(f"gta_{i}_frame.png")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", "00:00:10", "-i", str(vid), "-frames:v", "1", str(out_png)], check=False)
    # Extract audio and transcribe
    mp3 = Path(f"gta_{i}.mp3")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(vid), "-vn", "-acodec", "libmp3lame", str(mp3)], check=False)
    segs = cloud_ceo.transcribe_audio_segments(mp3)
    txt = " ".join(s["text"] for s in segs)
    dur = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(vid)], text=True).strip()
    print(f"=== GTA-{i:03d} ({dur}s) ===")
    print("Transcript:", txt)
    mp3.unlink(missing_ok=True)
