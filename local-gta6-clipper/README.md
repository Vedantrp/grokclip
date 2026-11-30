# 🚀 Local GTA 6 Viral Clipper for @VICE6CLIPS.GAMING

An end-to-end local clipping pipeline designed to break Instagram's **100-view unoriginal repost jail** by auto-detecting viral gameplay moments and re-engineering them into 100% original, high-retention 7.2–7.5s Reels.

---

## 🛠️ The Jailbreak Architecture (Why it Breaks the 100-View Jail)

Instagram uses automated Content-ID and Perceptual Hashing (pHash) to detect clipped Twitch/YouTube videos and automatically cap them at ~100 views as "unoriginal/reposted content".

This clipper defeats duplicate detection on every level:
1. **Dynamic Slow Zoom (105% → 115%):** Constantly morphs scale across every frame, invalidating static frame hash comparison.
2. **0.2s Impact Camera Shake:** Introduces organic micro-motion at the exact car flip / crash climax.
3. **2% Film Grain & Unsharp Filter:** Modifies pixel matrix values across 100% of the canvas, ensuring zero exact-pixel or hash matches with the source stream.
4. **Clean 9:16 Re-composition:** Eliminates split-screen dividers and old watermarks. Center gameplay fills 100% with ambient blurred backdrop, and facecam is converted into a 23% bottom-right PiP with rounded corners and a 10px white border.
5. **High-CTR Anton Bold Hooks:** Burns a bold Frame-1 hook and pulsing yellow suspense hook ("WAIT FOR IT...").
6. **Pure Original Clip Audio:** Preserves genuine gameplay and streamer reactions with zero artificial music flags.
7. **Curiosity Cover Frame:** Extracts a frame at 0.1s *before* the crash/action, driving maximum tap-through curiosity.

---

## 📁 Project Structure

```
local-gta6-clipper/
├── raw/                  # Source videos downloaded from YouTube or local files
├── candidates/           # 15s candidate moments extracted around motion peaks
├── final/                # Output 7.2-7.5s Reels ready for Instagram
├── assets/
│   └── fonts/            # Anton-Regular.ttf, Montserrat-SemiBold.ttf
├── downloader.py         # YouTube search & download engine via yt-dlp
├── detector.py           # Optical flow & motion velocity peak detector
├── editor.py             # Anti-repost jailbreak video re-editor
└── clipper.py            # Unified pipeline orchestrator & originality scorer
```

---

## ⚡ Quick Start & Usage

### 1. Run on Local Video (Test Speedrun Clip)
```bash
python local-gta6-clipper/clipper.py --input local-gta6-clipper/raw/speedrun_highway_flip.mp4 --day 1 --type speedrun
```

### 2. Auto-Download from YouTube & Clip
```bash
python local-gta6-clipper/clipper.py --youtube "gta 6 speedrun fail highway" --day 2 --type speedrun
```

### 3. Specify Custom Hook Text
```bash
python local-gta6-clipper/clipper.py --input local-gta6-clipper/raw/speedrun_highway_flip.mp4 --hook1 "HE WAS ON WORLD RECORD PACE... 💀"
```

---

## 📦 Output Delivered for Every Clip in `/final/`

- **Video:** `VICE6_D{day}_{type}_FIXED.mp4` (1080x1920 @ 30fps, ~7.3s)
- **Cover:** `VICE6_D{day}_{type}_FIXED_cover.jpg` (Frame 0.1s before impact)
- **Caption:** `VICE6_D{day}_{type}_FIXED_caption.txt` (`DAY {day} - World record pace ruined 😭💀 Follow for Day {day+1} 👇`)
- **Hashtags:** `VICE6_D{day}_{type}_FIXED_hashtags.txt` (Ready for first comment)
- **Schedule:** `VICE6_D{day}_{type}_FIXED_schedule.json` (Set for daily 19:30 IST)
- **Originality Score:** Calculated automatically (>70% passing threshold).
