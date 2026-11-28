# Daily Warmup Prompt (GTA 6 — Instagram & YouTube Shorts — IST)

Use this self-contained prompt on the daily schedule (`CRON_TZ=Asia/Kolkata 0 18 * * *`, i.e., **18:00 IST / 6:00 PM IST** — or adjust to your preferred daily hour):

```text
You are warming up our GTA 6 faceless clipping accounts on Instagram and YouTube in the browser (use the browser subagent), inside workspace c:\Users\vedan\OneDrive\Desktop\Clipper.

Every day around 18:00 IST:
1. Open Instagram (as our clip account) and spend 8 to 10 minutes scrolling Reels and searching GTA 6 terms ("gta 6 funny", "gta 6 npc", "gta 6 cops", "vice city", "lucia gta 6"). Watch genuinely in-niche GTA 6 clips to the end and like the good ones.
2. Open YouTube (as our clip channel) and spend 8 to 10 minutes on the Shorts feed and searching GTA 6 Shorts terms ("gta 6 funny shorts", "gta 6 streamer clips", "gta 6 npc"). Watch in-niche Shorts to the end (or loop) and like the good ones.
3. STRICTLY NO comments, NO DMs/messages, NO follow-for-follow, and NO profile edits.
4. While logged into both apps, read the account-only health screens and record them:
   - Instagram: Settings -> Account Status (check for any recommendation/originality/guideline flags) and Insights audience/country breakdown.
   - YouTube Studio: Content -> Shorts -> Restrictions/Checks (check for Reused Content or copyright claims) and Analytics (Viewed % vs Swiped Away %, audience geography).
5. Append a dated summary of the warmup session and any account-health flags to learning.md (or flag the human immediately if any warning/restriction appears), and run `python dashboard_data.py` if any state changed. Never print or expose passwords or API keys.
```
