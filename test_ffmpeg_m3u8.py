import subprocess
import sys
from pathlib import Path

url = "https://www.youtube.com/watch?v=sWwioe6ZPig"
cmd_url = ["yt-dlp", "-g", "--extractor-args", "youtube:player_client=android", "-f", "300", url]
m3u8 = subprocess.check_output(cmd_url, text=True).strip()

out_mp4 = Path("test_live_chunk.mp4")
out_mp4.unlink(missing_ok=True)

# Record 30 seconds directly from live m3u8
ff_cmd = [
    "ffmpeg", "-y",
    "-i", m3u8,
    "-t", "30",
    "-c", "copy",
    str(out_mp4)
]
print("Running ffmpeg on m3u8...")
subprocess.run(ff_cmd, check=True)

print("Finished! File size:", out_mp4.stat().st_size if out_mp4.exists() else 0)
if out_mp4.exists():
    probe = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(out_mp4)], text=True).strip()
    print("Duration:", probe, "seconds")
