"""
Full job application automation — single browser session for all jobs.
Uses an LLM agent (GitHub Models / GPT-4o) to fill any ATS form intelligently.
Falls back to hardcoded fillers for speed on known ATS platforms.
"""
import asyncio
import os
from pathlib import Path
from playwright.async_api import async_playwright, Browser, BrowserContext, Page
from playwright_stealth import Stealth

from apply.ats_detector import detect_ats
from apply.agent_apply import agent_fill_form

stealth = Stealth()


def build_profile(config: dict) -> dict:
    raw = config.get("profile", {})
    email_cfg = config.get("email", {})
    full_name = email_cfg.get("your_name", "Aravind Aripaka")
    parts = full_name.strip().split()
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


async def apply_all_jobs(jobs: list[dict], resume_map: dict, config: dict) -> dict:
    """
    Apply to all jobs using a single browser session.
    resume_map: {job_url: Path to resume PDF}
    Returns {job_url: (success, method)}
    """
    li_cfg = config.get("linkedin", {})
    profile = build_profile(config)
    results = {}

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False, slow_mo=50)
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                       "AppleWebKit/537.36 (KHTML, like Gecko) "
                       "Chrome/122.0.0.0 Safari/537.36"
        )
        page = await context.new_page()
        await stealth.apply_stealth_async(page)

        # Login to LinkedIn once for all LinkedIn jobs
        li_jobs = [j for j in jobs if detect_ats(j.get("url", "")) == "linkedin"]
        if li_jobs:
            print("  [Browser] Logging into LinkedIn once for all jobs...")
            await _linkedin_login(page, li_cfg["email"], li_cfg["password"])

        github_token = config.get("github_models", {}).get("token") or os.environ.get("GIT_TOKEN", "")

        for job in jobs:
            url = job.get("url", "")
            ats = detect_ats(url)
            resume_pdf = resume_map.get(url)
            if not resume_pdf:
                results[url] = (False, "no_resume")
                continue

            print(f"    [ATS] {ats} — {job['title'][:50]}")
            try:
                success, method = await _apply_single(page, context, job, resume_pdf, profile, li_cfg, ats, github_token)
            except Exception as e:
                print(f"    [Apply] Error: {e}")
                success, method = False, ats

            results[url] = (success, method)
            print(f"    {'✓ Submitted' if success else '✗ Failed'} via {method}")

        await browser.close()

    return results


async def apply_to_job(job: dict, resume_pdf: Path, config: dict) -> tuple[bool, str]:
    """Single-job apply (used when called per-job from main loop)."""
    url = job.get("url", "")
    ats = detect_ats(url)
    profile = build_profile(config)
    li_cfg = config.get("linkedin", {})
    github_token = config.get("github_models", {}).get("token") or os.environ.get("GIT_TOKEN", "")

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False, slow_mo=50)
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                       "AppleWebKit/537.36 (KHTML, like Gecko) "
                       "Chrome/122.0.0.0 Safari/537.36"
        )
        page = await context.new_page()
        await stealth.apply_stealth_async(page)

        if ats == "linkedin":
            await _linkedin_login(page, li_cfg["email"], li_cfg["password"])

        try:
            success, method = await _apply_single(page, context, job, resume_pdf, profile, li_cfg, ats, github_token)
        except Exception as e:
            print(f"    [Apply] Error: {e}")
            success, method = False, ats

        await browser.close()

    return success, method


async def _apply_single(
    page: Page, context: BrowserContext,
    job: dict, resume_pdf: Path,
    profile: dict, li_cfg: dict, ats: str, github_token: str,
) -> tuple[bool, str]:
    url = job.get("url", "")

    if ats == "linkedin":
        await page.goto(url, wait_until="domcontentloaded", timeout=20000)
        await asyncio.sleep(1.5)

        # Try Easy Apply first
        easy_btn = await page.query_selector(
            'button[aria-label*="Easy Apply"], .jobs-apply-button--top-card'
        )
        if easy_btn:
            await easy_btn.click()
            await asyncio.sleep(2)
            success = await agent_fill_form(page, profile, job, resume_pdf, github_token)
            return success, "linkedin_easy_apply"

        # Fall back to external apply link
        ext_url = await _get_external_apply_url(page)
        if ext_url:
            ext_ats = detect_ats(ext_url)
            print(f"    [ATS] External: {ext_ats} — {ext_url[:55]}")
            new_page = await context.new_page()
            await stealth.apply_stealth_async(new_page)
            await new_page.goto(ext_url, wait_until="domcontentloaded", timeout=20000)
            await asyncio.sleep(2)
            await _click_apply_button(new_page)
            await asyncio.sleep(2)
            success = await agent_fill_form(new_page, profile, job, resume_pdf, github_token)
            await new_page.close()
            return success, ext_ats

        return False, "linkedin_no_apply"

    else:
        await page.goto(url, wait_until="domcontentloaded", timeout=20000)
        await asyncio.sleep(2)
        await _click_apply_button(page)
        await asyncio.sleep(2)
        success = await agent_fill_form(page, profile, job, resume_pdf, github_token)
        return success, ats


async def _linkedin_login(page: Page, email: str, password: str):
    await page.goto("https://www.linkedin.com/login", wait_until="domcontentloaded")
    await page.fill("#username", email)
    await page.fill("#password", password)
    await page.click('[data-litms-control-urn="login-submit"]')
    try:
        await page.wait_for_url("**/feed/**", timeout=15000)
        print("  [LinkedIn] Logged in")
    except Exception:
        print("  [LinkedIn] Login may need manual verification — check browser window")
        await asyncio.sleep(10)


async def _get_external_apply_url(page: Page) -> str:
    try:
        for sel in [
            'a[data-control-name="jobdetails_topcard_applylink"]',
            '.jobs-apply-button a[href]',
            'a.jobs-apply-button',
        ]:
            btn = await page.query_selector(sel)
            if btn:
                href = await btn.get_attribute("href") or ""
                if href and "linkedin.com" not in href:
                    return href
    except Exception:
        pass
    return ""


async def _click_apply_button(page: Page):
    for sel in [
        'button:has-text("Apply Now")', 'a:has-text("Apply Now")',
        'button:has-text("Apply")',     'a:has-text("Apply for this job")',
        '[data-automation-id="applyButton"]',
    ]:
        try:
            btn = await page.query_selector(sel)
            if btn:
                await btn.click()
                await asyncio.sleep(2)
                return
        except Exception:
            continue
