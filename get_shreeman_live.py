import subprocess
import json

try:
    cmd = ["yt-dlp", "--dump-json", "https://www.youtube.com/@shreemanlegendliveofficial/live"]
    out = subprocess.check_output(cmd, text=True)
    d = json.loads(out)
    print("LIVE STREAM FOUND!")
    print("ID:", d.get("id"))
    print("Title:", d.get("title"))
    print("URL:", d.get("webpage_url"))
    print("Is Live:", d.get("is_live"))
    print("Duration:", d.get("duration"))
except Exception as e:
    print("Error:", e)
