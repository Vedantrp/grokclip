# Algorithm Research: Instagram Reels & YouTube Shorts (2026)

> **Scope:** Focused on what a **brand-new GTA 6 faceless clipping page** can directly control on **Instagram Reels** and **YouTube Shorts** in 2026.  
> **Source Standard:** Primary sources first (official platform blogs, help centers, executive statements, peer-reviewed papers). Any specific threshold, multiplier, or heuristic not directly verified in a primary source is explicitly marked **`[UNVERIFIED]`**.

---

## 1. How Instagram Reels Ranks Short Video (2026)

### Primary Sources
- **Instagram Creators & About Instagram (`creators.instagram.com`, `about.instagram.com`) & Head of Instagram Adam Mosseri:**
  - Instagram runs separate ranking models per surface (Feed, Stories, Explore, Reels). Reels ranking is optimized for **unconnected reach** (discovery by non-followers).
  - **Top 3 Signals (Mosseri statements & Creators guidance):**
    1. **Watch time / retention** (watching past the opening hook, completion, replays).
    2. **Sends per reach** (DM shares to a friend — Mosseri has repeatedly singled this out as the highest-leverage signal for unconnected/non-follower reach, weighted more heavily than comments).
    3. **Likes per reach** (stronger for connected/follower reach, baseline resonance for unconnected reach).
  - **Tiered Audition Distribution:** New Reels enter a small initial audience batch (including non-followers matched to topic/interest signals) and expand through progressively larger tiers only if early watch time, sends/reach, and likes/reach clear predictive thresholds.
  - **Trial Reels:** Available to Professional accounts (Creator/Business), allowing Reels to be tested exclusively on non-followers first before optionally promoting to followers within 72 hours. *(Note: The guide cites a 200+ follower prerequisite for Trial Reels — **`[UNVERIFIED]`** against public Meta docs, which primarily state Professional account eligibility and regional rollout.)*

### Originality, Aggregator Penalty, and Material Edits (Instagram)
- **Original Content Guidelines (Instagram Creators / Meta Updates):**
  - When identical or near-identical content exists, Instagram's recommendation engine surfaces **only the original** and withholds recommendations from duplicates.
  - **Rolling Aggregator Penalty:** Accounts identified on a rolling 30-day evaluation as primarily reposting/aggregating unoriginal clips without transformation are stripped of recommendation eligibility (Explore & Reels tab).
  - **Reach Killers:** Visible third-party watermarks (TikTok, CapCut, competitor handles), untouched VOD/clip reuploads, and misleading/impersonating branding.
  - **What Counts as a "Material Edit" (Instagram Guidance):** Adding unique on-screen text that supplies new context/commentary, structural recutting/remixing, original visual framing, or commentary. Simply adding a border, basic filter, subtitles alone, or a caption credit does **not** qualify as original transformation. *(Guide cites an April 30, 2026 policy milestone on contextual on-screen text — **`[UNVERIFIED]`** exact date in public changelog, though consistent with Instagram's published Original Content guidelines.)*

---

## 2. How YouTube Shorts Ranks Short Video (2026)

### Primary Sources
- **YouTube Help Center (`support.google.com/youtube`), YouTube Official Blog (`blog.youtube`), Todd Sherman (Shorts Product Lead), & Rene Ritchie (Creator Liaison):**
  - **System Separation:** YouTube decouples the Shorts recommendation system from long-form video recommendations; Shorts performance is evaluated independently in the Shorts feed.
  - **Core Discovery Metric — Viewed vs. Swiped Away:** Tracked in *YouTube Studio > Analytics > Content > Shorts*. "Shown in feed" measures impressions; the **Viewed % (vs. Swiped Away %)** measures how many viewers stayed past the opening seconds instead of scrolling. High early swipe-away stops feed expansion.
  - **Views vs. Engaged Views (YouTube Official Blog / Help Center):** Standard **Views** count plays/replays with no minimum watch duration; **Engaged Views** track viewers who meaningfully continue watching (used for YouTube Partner Program monetization eligibility and deeper quality evaluation).
  - **Retention, Completion, & Looping:** Shorts heavily reward high Average View Duration (AVD), high Average Percentage Viewed (APV > 100% via seamless loops), and completions/rewatches.
  - **Seed Audience & Anti-Repost Guidance (Todd Sherman / Creator Liaison):** Every Short is tested on a small exploratory **seed audience**. Deleting and re-uploading a low-performing Short is discouraged and can trigger spam signals if done repeatedly.

### Originality & Reused Content Rules (YouTube Shorts)
- **YouTube Channel Monetization & Reused Content Policy (`support.google.com/youtube`):**
  - Applies identically to Shorts. Taking streamer/game clips without significant original commentary, narrative transformation, or substantive editing risks **Reused Content** flags (blocking YPP monetization and suppressing feed distribution under inauthentic/repetitive content guidelines).
  - **Watermarks & Cross-App Reuploads:** Uploading clips carrying TikTok/Instagram/competitor watermarks or compiling raw clips with minimal edits faces automated suppression.
  - **Permission Is Not Enough:** Official policy explicitly notes that having a creator's permission does not exempt reused clips unless your edit adds clear, distinct creative value.

---

## 3. What a Brand-New Clip Page Can Actually Control

| Platform | Primary Bottleneck on a New Page | What We Control Directly |
|---|---|---|
| **Instagram Reels** | Breaking out of the ~200-play cold-start audition and avoiding the aggregator flag | 1) Payoff-first hook in frame 1 (stops scroll, lifts watch time)<br>2) Contextual hook + punchline text (material edit, not just subtitles)<br>3) Relatable/send-worthy framing (drives **sends/reach**)<br>4) Zero third-party watermarks & unique recut structure |
| **YouTube Shorts** | Surviving the seed audience test (`Viewed %` vs. `Swiped Away %`) and Reused Content checks | 1) Frame-1 motion + readable hook text above UI overlap (lifts **Viewed %**)<br>2) Stacked facecam-on-top + tight 12–16s pacing (lifts **APV**)<br>3) Hard cut on reaction peak looping cleanly into the teaser (drives **rewatches / >100% APV**)<br>4) Search-friendly title & description with game/character keywords |

**Unverified Posting-Cadence Claims from External Studies:**
- The guide cites third-party datasets (Buffer 11.4M posts, Layers 12.7M videos, TKMetrics 476 creators, KASPR worst-hour -21%, and a 0.17x caption-question multiplier). Because those raw datasets were not independently audited here, treat them as **`[UNVERIFIED]`** hypotheses to validate against our own `scoreboard.csv`.

---

## 4. Why People Share, Comment, and Follow

### Primary Research
1. **Jonah Berger & Katherine Milkman (2012), *"What Makes Online Content Viral?"* (*Journal of Marketing Research*):**
   - Sharing is driven by **physiological arousal** (activation), not simple positive/negative sentiment.
   - **High-arousal emotions** — *amusement, awe, anxiety, anger* — trigger action (sending/sharing). Low-arousal emotions (*sadness, mild contentment*) suppress sharing.
   - *Application to GTA 6 clips:* Pick high-arousal chaos (panic during cop chases, disbelief at absurd NPC dialogue, explosive instant karma) over slow scenery or mild reactions.
2. **The New York Times Customer Insight Group, *"The Psychology of Sharing"*:**
   - People share to define identity, build/maintain social relationships ("this is so you / us"), and feel connected.
   - *Application:* Every clip must pass the **Send Test** — identify the exact message a viewer would type to a friend before cutting.
3. **Comments & Follows Mechanics:**
   - **Comments** come from opinion splits, relatable disagreements, or surprise ("Wait, NPCs can do that?!" or "Worst getaway driver alive") — **not** passive caption questions like "Thoughts?". On IG, put a genuine conversation prompt in the **first comment**, not the end of the caption.
   - **Follows** come from **format expectation**: when a viewer likes one clip and sees a matching, consistent grid (same stacked format, same game lane, clean non-official branding).

---

## 5. Humor Theory Applied to Streamer Clips

### Primary Research: Benign Violation Theory — **A. Peter McGraw & Caleb Warren (2010, *Psychological Science*)**
Humor occurs when three conditions hold simultaneously:
1. **A violation occurs:** Something breaks a norm, expectation, plan, or physical/social rule (e.g., an NPC attacks unprovoked, a streamer crashes immediately after bragging, Vice City cops escalate absurdly).
2. **The situation feels benign:** The audience perceives it as safe/playful rather than genuinely harmful or upsetting.
3. **Both happen at the same time.**

### Practical Editing Rules Derived from Benign Violation Theory
- **Why the Facecam Is Mandatory (Benign Signal):** Seeing a real streamer laugh, gasp, or break character signals *"nobody was actually hurt, this is hilarious"*, turning a chaotic moment into a benign violation. No facecam or tiny obscured cams weaken the signal.
- **Psychological Distance (Close Framing):** Tight crop on the facecam + crisp hand-timed subtitles keep the emotion immediate and readable on mobile screens.
- **Incongruity Setup -> Break:** The payoff-first teaser hooks attention; the brief setup establishes the streamer's confident plan/expectation; the payoff shatters it.
- **Deserved Misfortune (Instant Karma):** A fail is funnier when the streamer caused it (e.g., bragging *"I'm the best pilot in Vice City"* 3 seconds before crashing).
- **Contagious Laughter & Peak Cut:** Hold 0.5–1.5s on the real reaction/laugh with **no background music** drowning it out, add one slow-mo or freeze + punchline label, then hard-cut at the peak so it loops back into the teaser.

---

## 6. Numbered Testable Rules & Experiments (with Metrics)

### Standing Production Rules (Always On)
1. **Rule 1 (Material Edit Compliance):** Every clip must combine (a) payoff-first structural recut + white flash/whoosh, (b) contextual hook text (no `"STREAMER DOES X"`), (c) punchline text, (d) proofread hand-timed subtitles, and (e) stacked facecam-top / gameplay-bottom layout with zero foreign watermarks. *Metric:* 0 originality/reused-content flags in IG Account Status & YT Studio.
2. **Rule 2 (Frame-1 Hook Clarity):** Place the game/character keyword and contextual hook in frame 1 inside the safe zone (never covering the facecam or hitting bottom Shorts/Reels UI). *Metric:* YT Shorts `Viewed %` (target `>= 65%` once baseline stabilizes) and IG 3-second hold.
3. **Rule 3 (Send-Test Gate):** Never queue a clip without writing the exact friend-send line (`"bro this is you..."`). *Metric:* IG `Sends / Reach` (target `>= 1.0%` at 24h) and YT `Shares / Views` (tracked inside YT Studio).
4. **Rule 4 (Loop-Peak Cut):** End on the reaction peak (hard cut at 12–16s) so the ending loops seamlessly back into the 2–4s teaser. *Metric:* YT Shorts `Average Percentage Viewed (APV)` (`>= 95%`) and IG average watch time vs. video length.
5. **Rule 5 (Anti-Spam Cadence & Quarantine):** Space posts `>= 2.5h` apart per platform; never post within 2 hours of a profile edit; never delete-and-reupload the exact same file. *Metric:* Zero stuck posts (`< 20` plays at 1h).

### Initial Controlled Experiments (One Variable Per Test)
| Exp ID | Hypothesis / Variable | Metric | Sample Size | Kill / Win Condition |
|---|---|---|---|---|
| **EXP-R1** | **Character/Keyword in Frame 1:** Putting `"GTA 6"` or `"LUCIA"` / `"JASON"` in frame-1 hook text + caption lifts search/seed matching vs. generic funny phrasing. | YT `Viewed %` & 24h Views; IG Non-follower Reach | 6 posts per arm (12 total) | Kill if keyword-first arm trails median 24h views/Viewed % by `>= 20%` after 6 pairs. |
| **EXP-R2** | **12–16s Tight Cut vs. 17–22s Cut:** Tighter 12–16s clips achieve higher completion/loop APV and beat 17–22s clips on Shorts/Reels distribution. | YT `APV %` & IG `Avg Watch Time / Length` | 6 posts per arm | Keep winning band; kill loser if `APV %` is `>= 10` percentage points lower. |
| **EXP-R3** | **Provocative Claim vs. Relatable Meme Hook:** Comparing `"GTA 6 COPS DON'T DO ROLEPLAY"` vs. `"WHEN YOU BRAG TOO EARLY"` for DM sends. | IG `Sends / Reach` & YT `Like Rate` | 6 posts per arm | Keep hook style with higher `Sends / Reach` (target `>= 1.0%`). |
| **EXP-R4** | **Instant Karma vs. NPC Absurdity Theme:** Testing which GTA 6 content pillar drives higher shares and comments on our specific account. | `Sends / Reach` + `Comment Rate` at 24h | 5 posts per pillar | Double down on winning pillar (queue follow-ups within 24h when a post hits `>= 3x` median). |
| **EXP-R5** | **YT Shorts Title Length & Hashtags vs. IG First-Comment Prompt:** Testing concise `< 55` char search-keyword Shorts titles + IG first-comment debate question vs. caption-only. | YT `24h Views` & IG `Comment Rate` | 6 posts per arm | Keep whichever lifts `Comment Rate` without hurting `Sends / Reach` or `Viewed %`. |
| **EXP-R6** | **Global IST Overnight Slots:** Measuring posts scheduled in IST late-night/early-morning windows (landing in EU/US daytime, e.g. `01:30–06:30 IST` & `16:30–21:30 IST`) vs. dead-zone slots. | `24h Median Views` per time bucket | 4 posts per slot over 2 weeks | Kill any slot sitting `>= 30%` below overall median after `>= 4` posts (judge after 2 weeks). |
