#!/usr/bin/env bash
# Setup script for a $0 Always-Free Cloud Ubuntu VM (e.g. Oracle Cloud Always Free).
# Runs the pipeline 24/7 even when your Windows PC is shut down.
set -euo pipefail

sudo apt-get update
sudo apt-get install -y python3 python3-pip ffmpeg fonts-dejavu-core git
python3 -m pip install --upgrade yt-dlp

echo "Checking tools..."
python3 --version
ffmpeg -version | head -n 2
yt-dlp --version

echo "Add your API keys to ~/.clipper_env (chmod 600) and schedule cron jobs in Asia/Kolkata:"
echo "  CRON_TZ=Asia/Kolkata"
echo "  0 */2 * * * cd \$HOME/Clipper && . \$HOME/.clipper_env && python3 stuck_check.py --apply && python3 dashboard_data.py"
echo "  45 4,17 * * * cd \$HOME/Clipper && . \$HOME/.clipper_env && python3 free_post.py --next-slots"
