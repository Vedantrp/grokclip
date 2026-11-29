#!/usr/bin/env python3
"""One-time local OAuth helper to obtain IG_ACCESS_TOKEN and IG Account ID via Meta Unified Login.

Usage:
  1. In Meta App Dashboard -> Facebook Login for Business -> Settings -> Valid OAuth Redirect URIs:
     add http://localhost:8766/callback (or pass --manual if using an https:// redirect URI).
  2. Set env vars META_APP_ID, META_APP_SECRET, and IG_CONFIG_ID.
  3. Run: python ig_oauth_setup.py
  4. Log in with Instagram/Facebook in the browser and approve permissions.
  5. Save printed IG_ACCESS_TOKEN as a GitHub Secret and put the printed IG ID in free_post.py.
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

REDIRECT_PORT = 8766
DEFAULT_REDIRECT_URI = f"http://localhost:{REDIRECT_PORT}/callback"


def fetch_json(url: str) -> dict:
    try:
        with urllib.request.urlopen(url, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        print(f"Meta API error (HTTP {exc.code}): {body}", file=sys.stderr)
        sys.exit(1)


def main() -> None:
    app_id = os.environ.get("META_APP_ID", "").strip().strip('"').strip("'")
    app_secret = os.environ.get("META_APP_SECRET", "").strip().strip('"').strip("'")
    config_id = os.environ.get("IG_CONFIG_ID", "").strip().strip('"').strip("'")
    if not app_id or not app_secret or not config_id:
        print(
            "Set META_APP_ID, META_APP_SECRET, and IG_CONFIG_ID environment variables first.",
            file=sys.stderr,
        )
        sys.exit(1)

    manual = "--manual" in sys.argv
    redirect_uri = os.environ.get("IG_REDIRECT_URI", DEFAULT_REDIRECT_URI).strip()

    auth_url = "https://www.facebook.com/v22.0/dialog/oauth?" + urllib.parse.urlencode(
        {
            "client_id": app_id,
            "redirect_uri": redirect_uri,
            "config_id": config_id,
            "response_type": "code",
            "override_default_response_type": "true",
        }
    )

    code = ""
    if manual:
        print("Open this URL in your browser and complete login:\n")
        print(auth_url)
        pasted = input("\nPaste the full redirected URL (or just the code= value): ").strip()
        if "code=" in pasted:
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(pasted).query)
            code = qs.get("code", [""])[0]
        else:
            code = pasted
    else:
        code_box: dict[str, str] = {}

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                if "code" in qs:
                    code_box["code"] = qs["code"][0]
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(b"Instagram Unified Login complete. You can close this tab.")
                else:
                    self.send_response(400)
                    self.end_headers()
                    self.wfile.write(b"Missing OAuth code.")

            def log_message(self, format: str, *args: object) -> None:
                return

        server = http.server.HTTPServer(("127.0.0.1", REDIRECT_PORT), Handler)
        print("Opening Meta Unified Login in browser...")
        webbrowser.open(auth_url)
        while "code" not in code_box:
            server.handle_request()
        server.server_close()
        code = code_box["code"]

    if not code:
        print("No authorization code captured.", file=sys.stderr)
        sys.exit(1)

    token_url = "https://graph.facebook.com/v22.0/oauth/access_token?" + urllib.parse.urlencode(
        {
            "client_id": app_id,
            "client_secret": app_secret,
            "redirect_uri": redirect_uri,
            "code": code,
        }
    )
    tok_resp = fetch_json(token_url)
    access_token = tok_resp.get("access_token")
    if not access_token:
        print(f"Unexpected token response: {tok_resp}", file=sys.stderr)
        sys.exit(1)

    print("\nSuccess! Save this as your GitHub Secret IG_ACCESS_TOKEN (do NOT commit it):")
    print(access_token)

    qtok = urllib.parse.quote(access_token)
    for ep in [
        f"https://graph.facebook.com/v22.0/me/assigned_instagram_accounts?fields=id,username&access_token={qtok}",
        f"https://graph.facebook.com/v22.0/me/accounts?fields=name,instagram_business_account{{id,username}}&access_token={qtok}",
    ]:
        try:
            with urllib.request.urlopen(ep, timeout=20) as resp:
                data = json.loads(resp.read().decode("utf-8")).get("data", [])
            if data:
                print("\nConnected Instagram account(s):")
                print(json.dumps(data, indent=2))
                break
        except Exception:
            continue


if __name__ == "__main__":
    main()
