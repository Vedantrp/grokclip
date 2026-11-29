# Option 1 Setup Guide: 100% Free Cloud Automation (Runs With PC Shut Down)

Everything in this repository is wired to run on **GitHub Actions (\$0, no credit card required)** at **`05:00 IST`** and **`18:00 IST`** daily (plus analytics/stuck-post checks at `09:00 IST` and `21:00 IST`).

---

## Step 1: Push This Folder to a GitHub Repository
*(Public repo = unlimited free minutes; Private repo = 2,000 free minutes/month — 2 clips/day uses ~180 min/month.)*

```powershell
cd c:\Users\vedan\OneDrive\Desktop\Clipper
git init
git add .
git commit -m "Initial GTA 6 clipping pipeline"
# Create a new repo on github.com, then:
git remote add origin https://github.com/<YOUR_USERNAME>/<YOUR_REPO>.git
git branch -M main
git push -u origin main
```

---

## Step 2: Set Your Two Hard-Coded Account IDs in `free_post.py`
Open [free_post.py](file:///c:/Users/vedan/OneDrive/Desktop/Clipper/free_post.py) and replace the two placeholder strings in `ALLOWED_ACCOUNTS`:
- `"instagram"`: your **Instagram Professional Business/Creator IG User ID** (numeric string from Meta Graph Explorer)
- `"youtube"`: your **YouTube Channel ID** (`UC...` from YouTube Studio -> Settings -> Channel -> Advanced settings)

Commit and push that change.

---

## Step 3: Get Your 4 Free API Credentials (Zero Cost)

### A. YouTube Data API v3 (Free — Google Cloud Console)
1. Go to Google Cloud Console -> Create a free project -> Enable **YouTube Data API v3**.
2. Create **OAuth 2.0 Client ID** (Application type: **Desktop app**). Note your `YT_CLIENT_ID` and `YT_CLIENT_SECRET`.
3. Add your Google account email under **OAuth consent screen -> Test users** (no paid audit needed; Google lifted the private-upload lock on Nov 2, 2026).
4. Run our one-time helper locally to generate your refresh token:
   ```powershell
   $env:YT_CLIENT_ID="your-client-id"
   $env:YT_CLIENT_SECRET="your-client-secret"
   python yt_oauth_setup.py
   ```
5. Copy the printed `YT_REFRESH_TOKEN`.

### B. Instagram API with Instagram Login (Free — NO Facebook Page Required)
1. Ensure your Instagram account is a **Professional (Creator or Business)** account (no Facebook Page needed!).
2. Go to Meta for Developers → Create a free App → Add **Instagram API with Instagram Login** (`graph.instagram.com`).
3. Generate an **Instagram User Access Token** (`IG_ACCESS_TOKEN`) with scopes:
   `instagram_business_basic`, `instagram_business_content_publish`, `instagram_business_manage_comments`, `instagram_business_manage_insights`.
4. Note: **Instagram Login** API takes a public HTTPS `video_url` instead of binary upload — which works automatically for free when your GitHub repo is **Public** (GitHub Actions passes `https://raw.githubusercontent.com/<USER>/<REPO>/main/clips/GTA-001.mp4` automatically, AND public repos get unlimited free GitHub Actions minutes!).
   *(If you keep your repo Private instead, either link a Facebook Page and pass `--ig-login facebook`, or upload clips to a public URL.)*

---

## Step 4: Add the GitHub Secrets (`Settings -> Secrets and variables -> Actions`)
Add these free secrets at `https://github.com/Vedantrp/grokclip/settings/secrets/actions`:
- **`YT_CLIENT_ID`**
- **`YT_CLIENT_SECRET`**
- **`YT_REFRESH_TOKEN`**
- **`IG_ACCESS_TOKEN`**
- **`GEMINI_API_KEY`** *(Free at `https://aistudio.google.com/apikey` — unlocks full 2-hour cloud auto-scouting, visual GTA 6 verification, facecam cropping, QA, and `learning.md` updates!)*
- *(Optional)* **`TWITCH_CLIENT_ID`** & **`TWITCH_CLIENT_SECRET`** (free at `dev.twitch.tv`), **`NOTIFY_WEBHOOK_URL`** (Discord/Slack webhook for daytime & critical alerts).

*(Never paste these into code, logs, or chat.)*

---

## Step 5: Test Run & Go Hands-Free
1. In GitHub -> **Actions -> GTA 6 Clipping Cloud Pipeline (\$0 / PC-Off) -> Run workflow** to trigger an immediate manual test!
2. Your 3 approved test clips ([approved_queue.json](file:///c:/Users/vedan/OneDrive/Desktop/Clipper/approved_queue.json)) are already queued for:
   - `GTA-001` → `2026-11-29 05:00 IST`
   - `GTA-002` → `2026-11-29 18:00 IST`
   - `GTA-003` → `2026-11-30 05:00 IST`
3. *(Optional)* Turn on **GitHub Pages** (`Settings -> Pages -> Deploy from main branch / root`) to view `dashboard.html` live from your phone anytime!
