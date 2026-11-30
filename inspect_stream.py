import subprocess
import json

url = "https://www.youtube.com/watch?v=sWwioe6ZPig"
cmd = ["yt-dlp", "-J", url]
out = subprocess.check_output(cmd, text=True)
d = json.loads(out)
print("Channel:", d.get("channel"))
print("Uploader:", d.get("uploader"))
print("Concurrent Viewers:", d.get("concurrent_view_count"))
print("Live status:", d.get("live_status"))
print("Timestamp:", d.get("timestamp"))
print("Release timestamp:", d.get("release_timestamp"))
