#!/usr/bin/env python3
"""One-time local OAuth helper to obtain a free YouTube Data API v3 refresh token.

Usage:
  Option A (recommended - avoids copy/paste typos):
    Download the OAuth JSON from Google Cloud Console (Desktop app), then run:
      python yt_oauth_setup.py path/to/client_secret.json
  Option B (environment variables):
    Set YT_CLIENT_ID and YT_CLIENT_SECRET, then run:
      python yt_oauth_setup.py
"""

from __future__ import annotations

import http.server
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path

REDIRECT_PORT = 8765
REDIRECT_URI = f"http://localhost:{REDIRECT_PORT}/callback"
SCOPE = "https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.readonly"


def load_client_creds() -> tuple[str, str]:
    """Load (client_id, client_secret) from JSON arg or environment variables."""
    if len(sys.argv) > 1:
        p = Path(sys.argv[1])
        if not p.exists():
            print(f"OAuth JSON file not found: {p}", file=sys.stderr)
            sys.exit(1)
        data = json.loads(p.read_text(encoding="utf-8"))
        block = data.get("installed") or data.get("web")
        if not block:
            print("Invalid Google OAuth JSON (missing 'installed' or 'web' key).", file=sys.stderr)
            sys.exit(1)
        if "web" in data and "installed" not in data:
            print(
                f"WARNING: OAuth JSON is type 'web'. Make sure '{REDIRECT_URI}' is added under Authorized redirect URIs in Google Cloud Console.",
                file=sys.stderr,
            )
        return block["client_id"].strip(), block["client_secret"].strip()

    cid = os.environ.get("YT_CLIENT_ID", "").strip().strip('"').strip("'")
    csec = os.environ.get("YT_CLIENT_SECRET", "").strip().strip('"').strip("'")
    if not cid or not csec:
        print(
            "Provide a downloaded client_secret.json path or set YT_CLIENT_ID and YT_CLIENT_SECRET env vars.",
            file=sys.stderr,
        )
        sys.exit(1)
    return cid, csec


def main() -> None:
    cid, csec = load_client_creds()

    auth_code_box: dict[str, str] = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if "code" in qs:
                auth_code_box["code"] = qs["code"][0]
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"YouTube OAuth complete. You can close this tab.")
            else:
                self.send_response(400)
                self.end_headers()
                self.wfile.write(b"Missing OAuth code.")

        def log_message(self, format: str, *args: object) -> None:
            return

    auth_url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode(
        {
            "client_id": cid,
            "redirect_uri": REDIRECT_URI,
            "response_type": "code",
            "scope": SCOPE,
            "access_type": "offline",
            "prompt": "consent",
        }
    )

    server = http.server.HTTPServer(("127.0.0.1", REDIRECT_PORT), Handler)
    print("Opening Google OAuth consent screen in browser...")
    webbrowser.open(auth_url)
    while "code" not in auth_code_box:
        server.handle_request()
    server.server_close()

    token_data = urllib.parse.urlencode(
        {
            "code": auth_code_box["code"],
            "client_id": cid,
            "client_secret": csec,
            "redirect_uri": REDIRECT_URI,
            "grant_type": "authorization_code",
        }
    ).encode("utf-8")
    req = urllib.request.Request("https://oauth2.googleapis.com/token", data=token_data, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")
        print(f"Google OAuth token exchange failed (HTTP {exc.code}): {err_body}", file=sys.stderr)
        print(
            "Common fix: verify YT_CLIENT_ID & YT_CLIENT_SECRET match the SAME 'Desktop app' OAuth client "
            "(or download the JSON from Google Cloud Console and run: python yt_oauth_setup.py client_secret.json).",
            file=sys.stderr,
        )
        sys.exit(1)

    refresh = payload.get("refresh_token")
    if not refresh:
        print("No refresh_token returned. Revoke app access and re-run with prompt=consent.", file=sys.stderr)
        sys.exit(1)

    print("\nSuccess! Save this as your GitHub Secret YT_REFRESH_TOKEN (do NOT commit it):")
    print(refresh)


if __name__ == "__main__":
    main()
