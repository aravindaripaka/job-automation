#!/bin/bash
set -e

echo "=== Step 1: Installing BasicTeX ==="
brew install --cask basictex

echo "=== Step 2: Refreshing PATH ==="
eval "$(/usr/libexec/path_helper)"
export PATH="/Library/TeX/texbin:$PATH"

echo "=== Step 3: Installing LaTeX packages ==="
sudo tlmgr update --self
sudo tlmgr install fontawesome5 titlesec enumitem

echo "=== Step 4: Installing Playwright Chromium ==="
python3 -m playwright install chromium

echo ""
echo "✓ All done! Now run:"
echo "  cd ~/job-automation && python3 main.py run"
