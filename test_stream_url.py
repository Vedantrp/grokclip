import subprocess

url = "https://www.youtube.com/watch?v=sWwioe6ZPig"
cmd = ["yt-dlp", "-g", "-f", "best[height<=720]/best", url]
try:
    m3u8_url = subprocess.check_output(cmd, text=True).strip()
    print("Direct Stream URL fetched successfully:")
    print(m3u8_url[:200] + "...")
except Exception as e:
    print("Error getting stream URL:", e)
