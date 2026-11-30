from pathlib import Path
import jailbreak_editor
import cloud_ceo
import subprocess

raw_video = Path("test_live_chunk.mp4")
mp3_path = Path("test_live_chunk.mp3")
out_video = Path("clips/GTA-001.mp4")
out_cover = Path("proof/GTA-001_proof.png")
caption_file = Path("clips/GTA-001_caption.txt")

out_video.parent.mkdir(parents=True, exist_ok=True)
out_cover.parent.mkdir(parents=True, exist_ok=True)

# Transcribe with faster-whisper task='translate'
whisper_segs = cloud_ceo.transcribe_audio_segments(mp3_path)
print("Whisper segments:", whisper_segs)

# Build srt cues
srt_cues = []
for s in whisper_segs:
    srt_cues.append({
        "start": s["start"],
        "end": s["end"],
        "text": s["text"]
    })

res = jailbreak_editor.build_jailbreak_reel(
    input_video=raw_video,
    action_time=15.0,
    start_time=0.0,
    duration=25.0,
    day_num=1,
    clip_type="viral",
    hook1_text="SHREEMAN LEGEND GTA 6 MOMENT 💀",
    hook2_text="WAIT FOR IT...",
    facecam_box=None,
    game_box=[0, 0, 1280, 720],
    audio_mode="pure",
    srt_cues=srt_cues,
    out_video_path=out_video,
    out_cover_path=out_cover,
    caption_path=caption_file
)
print("Render output:", res)
print("Output video exists?", out_video.exists(), "Size:", out_video.stat().st_size if out_video.exists() else 0)
