#!/bin/bash
set -e

echo "==> Installing Python dependencies..."
pip install -r requirements.txt

echo "==> Installing Playwright browsers..."
playwright install chromium
playwright install-deps chromium

echo "==> Installing Xvfb for headless display (Codespaces has no screen)..."
sudo apt-get update -q && sudo apt-get install -y -q xvfb

echo "==> Starting virtual display..."
Xvfb :99 -screen 0 1280x800x24 &
echo "export DISPLAY=:99" >> ~/.bashrc

echo ""
echo "✓ Setup complete."
echo ""
echo "To run the bot:"
echo "  export GIT_TOKEN=<your_pat>"
echo "  python main.py run      # full pipeline"
echo "  python main.py apply    # apply only (uses scraped_jobs.json)"
echo "  python main.py status   # print stats"
