# Operating Playbook — GTA 6 Faceless Clipping Page

- **Niche:** GTA 6 funny moments from real streamers (facecam reaction + gameplay)
- **Platforms:** Instagram Professional (Reels) & YouTube (Shorts)
- **Operator Time Zone:** Indian Standard Time (`IST`, `UTC+05:30`)
- **Publisher ($0 / 100% Free):** `free_post.py` — either **Browser Native Scheduling** (YouTube Studio + Meta Business Suite, zero API keys) or **Official Free Platform APIs** (YouTube Data API v3 + Instagram Graph API resumable upload)
- **Primary Goal:** Grow non-follower reach, shares/sends, retention/APV, followers, and eventual monetization readiness.

---

## 1. Hard Guardrails (Never Violate)
1. **Never pay, sign up, or upgrade** anything without explicit human approval.
2. **Never DM, comment-reply, or message** anyone without explicit human approval.
3. **Never change profiles** (name, handle, bio, photo, account type, AI labels) without explicit human approval. When profile edits are approved, make them in one sitting and enforce a **2-hour quarantine** (`unpause.py --record-profile-edit`) before posting.
4. **Never imply official affiliation** with Rockstar Games / Take-Two. Bio must clearly state fan page / not affiliated. No official logos, key art, or the word `"official"`.
5. **Same-day takedowns:** If any creator or rights holder requests removal, delete the post on both platforms the same day, log it in `takedowns.md`, and alert the human immediately.
6. **Content safety:** Skip anything sexual, animal harm, slurs, leaks, datamines, pirated copies, play-early tricks, cheats/exploits, or story ending spoilers. No AI-generated gameplay. No unapproved rumors (if ever approved, prefix `"RUMOR:"`).
7. **Secrets rule:** API keys (`BLOTATO_API_KEY`, `TWITCH_CLIENT_ID`, `TWITCH_CLIENT_SECRET`, `SCRAPE_CREATORS_API_KEY`) live only in environment variables. Never print, log, or commit them.

## 2. Approval Ladder
- **Phase 0 (Current):** Human approves the **first 3 posts individually** (exact rendered video, QA frames, title, caption, and schedule time).
- **Phase 1 (Autopilot after 3 approvals):** Routine scouts, cuts, QAs, schedules, and tracks automatically. Anything outside the lane, rumors, profile edits, paid tools, messages, or monetization deals still requires explicit human approval.
- **Kill switch:** `python unpause.py --pause-global "<reason>"` stops all publishing; `python unpause.py` reverses it in one command.

---

## 3. Clip Selection & Verification Pipeline
1. **Scout Wide:** Search fresh English GTA 6 clips (< 24h old; < 12h preferred). Never trust titles or category tags.
2. **Contact Sheet & Pick (`sheet.py`):** Render 1 frame every 2 seconds. Reject fast unless all 4 hold:
   - Real facecam with clear visible reaction (no VTubers, PNGtubers, or tiny obscured cams).
   - Genuinely funny chaos with a clear payoff.
   - Strong shareable pillar: *Instant Karma*, *NPC/Cop Absurdity*, *Lucia/Jason Moment*, *"Called It"*, *Life-Sim Irony*, *Playful Glitch*, or *Wildlife Winning*.
   - Prefer mid-size streamers' unique moments over big-streamer clips already flooding feeds.
3. **The Send Test (Mandatory):** Before queuing, write down **who a viewer would send this clip to** and **what they would type** (`"bro this is you..."`). No obvious friend = no post.
4. **Verify Really GTA 6:** Every source must have all three:
   - Created within 24 hours (`upload_date` / `created_at` timestamp).
   - Saved **proof frame** showing a GTA 6 visual cue (Vice City/Leonida HUD, Lucia or Jason, new police livery, new signage/landmarks — never GTA V).
   - Supporting context (stream/title/overlay).
5. **Market Dedupe:** Search YouTube Shorts / X / TikTok for the same moment. If **3+ pages** already posted it, skip it or find a clearly distinct angle.

---

## 4. Editing & Formatting Rules (`clip.py`)
- **Format:** `1080x1920`, `30 fps`, stacked layout (**facecam top `1080x640`**, **gameplay bottom `1080x1280`**).
- **Duration:** `12 to 20 seconds` (`12 to 16 seconds` preferred).
- **Payoff-First Structure:**
  `[TEASER 2-4s] -> [WHITE FLASH + WHOOSH] -> [SETUP 3-6s] -> [ESCALATION] -> [PAYOFF 70-85% mark] -> [REACTION HOLD 0.5-1.5s + PUNCHLINE] -> hard cut (loops to teaser)`
  - Teaser must finish the word/action and come from the payoff/end so it doesn't look like a glitch 1.5s later (aim for 8+ seconds of fresh footage before the payoff returns).
- **Text & Subtitles:**
  - Contextual hooks only — **never** `"STREAMER DOES X"`. Include a search keyword (`GTA 6`, `LUCIA`, `JASON`, streamer/place) in frame 1.
  - White text with black outline in the gameplay area (**never** cover the facecam). **No emoji** in burned-in text.
  - Keep punchlines out of the teaser window so two text blocks never stack.
  - At most **one** comedic edit (slow-mo `0.35-0.5x` or freeze frame `0.5-1.0s`; no whole-frame zoom on stack layouts).
  - Burned-in subtitles proofread word-for-word (read in-game captions first so NPC dialogue is never attributed to the streamer; never guess unclear words).
  - Persistent `Credit: @handle (Platform)` inside the safe gameplay lower area.
- **QA Gate (`*_qa/`):** Inspect `qa_hook.png`, `qa_flash.png`, `qa_payoff.png`, `qa_end.png`, and audio mean loudness (`~ -20 dB`) before scheduling. Crop out all foreign watermarks, chat overlays, and black bars.

---

## 5. Captions, Titles & Posting Cadence (IST / UTC+05:30)
- **Instagram Caption Template:**
  ```text
  <1 to 6 word joke in a friend's voice with game/character keyword> <at most 1 emoji>
  Credit: @creator (Twitch)
  #gta6 #<streamer> #<specific> #gaming #funnymoments
  ```
  - Max **5 hashtags**, no em dashes (`—`), no `"official"`, no `"leak"/"giveaway"/"early access"`, never end caption body with `?`, never repeat within 7 days.
  - Put one genuine debate/relatable prompt in `--ig-first-comment`.
- **YouTube Shorts Title (`--yt-title`):** Concise `< 70` chars (`<= 100` max), search-friendly with `"GTA 6"` or `"Lucia"`/`"Jason"` + hook, max 1 emoji. `containsSyntheticMedia` is always `false`.
- **Cadence & Spacing:** **2 clips per day** per platform, scheduled at **`05:00 IST`** (Clip 1 — lands in EU/UK late night & US prime evening) and **`18:00 IST`** (Clip 2 — lands in India evening, EU midday & US morning). Always keep `>= 2.5` hours apart and never post in bursts.
- **Quiet Hours for Human Updates:** Between **23:00 and 07:00 IST**, stay quiet unless both platforms are stuck or an urgent takedown/error occurs; send a single 07:00 IST morning recap.

---

## 6. Stuck-Post & Pause Protocol
- **Per-platform tripwire:** Any live post with **`< 20` plays after 1 hour** is flagged **STUCK**.
- Always verify scheduled posts actually went live before flagging.
- Before any repost, inspect Instagram Account Status and YouTube Studio Restrictions/Checks.
- Delete stuck original first; repost **once** as a genuinely fresh cut (new teaser, trim, hook, caption) — never re-upload the same file.
- **2 stuck in a row on one platform:** Pause that platform for 24h (`unpause.py --pause-24h <platform>`) and keep the other running; alert human.
- **Both platforms stuck at once:** Global pause (`unpause.py --pause-global "..."`) and alert human immediately, even overnight.

---

## 7. Analytics, Experiments & Monetization
- **Judge ratios, not raw views:** Primary metric is **Share/Send Rate** (target `>= 1.0%` at 24h), followed by Like Rate, Comment Rate, Follows/1K views, YT `Viewed %` & `APV %`, and raw views at 2h/24h.
- **Wait windows:** No format verdict before 24 hours; no posting-slot verdict before 2 weeks.
- **Disk hygiene:** Delete raw downloaded source clips once cut and scheduled, and delete rejected downloads immediately. Keep zero raw media older than 24 hours.
- **Monetization Phase 1 (Days 1–14):** **Audience only.** No paid promos, affiliate links, or sponsor tags for the first 2 weeks.
