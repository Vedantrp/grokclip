import subprocess
import time
from pathlib import Path

url = "https://www.youtube.com/watch?v=sWwioe6ZPig"
out_test = Path("test_stream_snippet.mp4")
out_test.unlink(missing_ok=True)

# Run yt-dlp for 15 seconds to grab fragments
cmd = [
    "yt-dlp",
    "--extractor-args", "youtube:player_client=android",
    "-f", "300/94/best",
    "-o", str(out_test),
    url
]
print("Starting live grab test...")
p = subprocess.Popen(cmd)
time.sleep(12)
p.terminate()
try:
    p.wait(timeout=5)
except Exception:
    p.kill()

print("Process terminated. File exists?", out_test.exists())
if out_test.exists():
    print("File size:", out_test.stat().st_size, "bytes")
