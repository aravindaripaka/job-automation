#!/usr/bin/env python3
"""
Standalone job application auto-filler.
No Ollama, no scraper — just paste URLs into jobs.txt and run.

Usage:
  1. Add job URLs to jobs.txt  (one per line, Greenhouse / Lever / Workday / etc.)
  2. python3 autofill.py

The script opens a real browser window for each URL, auto-fills every field it
can detect, then pauses so you can review and click Submit yourself.
"""

import asyncio
import sys
from pathlib import Path

from playwright.async_api import async_playwright

# ── Import the existing form-filler & ATS detector ────────────────────────────
sys.path.insert(0, str(Path(__file__).parent))
from apply.ats_detector import detect_ats
from apply.form_filler import fill_and_submit

# ── Profile (pulled from config so you only edit one place) ───────────────────
from config.loader import load_config

JOBS_FILE = Path(__file__).parent / "jobs.txt"


def build_profile(config: dict) -> dict:
    raw      = config.get("profile", {})
    email_cfg = config.get("email", {})
    full_name = email_cfg.get("your_name", "Aravind Aripaka")
    parts     = full_name.strip().split()
    return {
        "full_name":        full_name,
        "first_name":       parts[0] if parts else "",
        "last_name":        " ".join(parts[1:]) if len(parts) > 1 else "",
        "email":            email_cfg.get("email_address", ""),
        "phone":            raw.get("phone", ""),
        "linkedin_profile": raw.get("linkedin_profile", ""),
        "github":           raw.get("github", ""),
        "portfolio":        raw.get("portfolio", ""),
        "city":             raw.get("city", ""),
        "zip":              raw.get("zip", ""),
        "work_auth":        raw.get("work_auth", "Yes"),
        "require_sponsor":  raw.get("require_sponsor", "No"),
    }


# ── Per-job logic ─────────────────────────────────────────────────────────────

async def process_job(browser, url: str, resume_pdf: Path,
                      profile: dict, idx: int, total: int) -> bool:
    print(f"\n{'━'*62}")
    print(f"  [{idx}/{total}]  {url}")

    ctx  = await browser.new_context(
        user_agent=(
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/122.0.0.0 Safari/537.36"
        )
    )
    page = await ctx.new_page()

    try:
        await page.goto(url, wait_until="domcontentloaded", timeout=30_000)
        await page.wait_for_timeout(2_000)

        ats = detect_ats(page.url)
        if ats == "unknown":
            # Try once more after full load
            await page.wait_for_load_state("networkidle", timeout=10_000)
            ats = detect_ats(page.url)

        print(f"  ATS: {ats.upper()}")

        filled = await fill_and_submit(page, resume_pdf, profile, ats)
        status = "filled" if filled else "partial"
        print(f"  Status: {status}")

    except Exception as exc:
        print(f"  ✗ Error: {exc}")

    print()
    print("  ┌──────────────────────────────────────────────────────┐")
    print("  │  Browser open — review the form, then SUBMIT there.  │")
    print("  │                                                        │")
    print("  │  Press  ENTER   → next job                            │")
    print("  │  Type   s+ENTER → mark submitted & next               │")
    print("  │  Type   q+ENTER → quit                                │")
    print("  └──────────────────────────────────────────────────────┘")
    choice = input("  > ").strip().lower()

    await ctx.close()

    if choice == "q":
        return False          # stop
    return True               # continue


# ── Main ─────────────────────────────────────────────────────────────────────

async def main():
    # ── Load URLs ──────────────────────────────────────────────────────────────
    if not JOBS_FILE.exists():
        JOBS_FILE.write_text(
            "# Paste one job URL per line (Greenhouse, Lever, Workday, etc.)\n"
            "# Lines starting with # are ignored.\n"
        )
        print(f"Created {JOBS_FILE.name}")
        print("Add your job URLs there and run this script again.")
        return

    urls = [
        line.strip()
        for line in JOBS_FILE.read_text().splitlines()
        if line.strip() and not line.startswith("#")
    ]

    if not urls:
        print(f"No URLs in {JOBS_FILE.name}. Add job links and try again.")
        return

    # ── Load config & profile ──────────────────────────────────────────────────
    config     = load_config()
    profile    = build_profile(config)
    resume_pdf = Path(config["profile"]["resume_path"])

    if not resume_pdf.exists():
        print(f"✗ Resume not found: {resume_pdf}")
        print("  Update profile.resume_path in config/settings.yaml")
        sys.exit(1)

    # ── Summary banner ─────────────────────────────────────────────────────────
    print(f"\n{'━'*62}")
    print(f"  Job Auto-Fill  |  {len(urls)} job(s) queued")
    print(f"  Applicant      :  {profile['first_name']} {profile['last_name']}")
    print(f"  Email          :  {profile['email']}")
    print(f"  Resume         :  {resume_pdf.name}")
    print(f"{'━'*62}")
    print("  A browser window opens for each URL.")
    print("  Fields are auto-filled — you review and click Submit.\n")

    # ── Run browser ────────────────────────────────────────────────────────────
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=False, slow_mo=80)

        for i, url in enumerate(urls, 1):
            keep_going = await process_job(
                browser, url, resume_pdf, profile, i, len(urls)
            )
            if not keep_going:
                print("\n  Stopped.")
                break

        await browser.close()

    print(f"\n✓ Done. Edit {JOBS_FILE.name} to add more jobs.")


if __name__ == "__main__":
    asyncio.run(main())
