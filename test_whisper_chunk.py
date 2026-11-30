from pathlib import Path
import cloud_ceo
import subprocess

mp4 = Path("test_live_chunk.mp4")
mp3 = Path("test_live_chunk.mp3")
subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(mp4), "-vn", "-acodec", "libmp3lame", str(mp3)], check=True)

segs = cloud_ceo.transcribe_audio_segments(mp3)
print("Transcript segments count:", len(segs))
for s in segs:
    print(f"[{s['start']:.2f} - {s['end']:.2f}] {s['text']}")
