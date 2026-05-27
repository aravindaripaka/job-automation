"""
LinkedIn Easy Apply automation using Playwright.
Handles multi-step Easy Apply forms including file upload.
"""
import asyncio
from pathlib import Path
from playwright.async_api import async_playwright, Page
from playwright_stealth import Stealth
stealth = Stealth()


async def easy_apply(job: dict, resume_pdf: Path, config: dict) -> bool:
    """
    Attempt LinkedIn Easy Apply for a job.
    Returns True if successfully submitted, False otherwise.
    """
    li_cfg = config["linkedin"]
    profile = config.get("profile", {})

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False)
        context = await browser.new_context()
        page = await context.new_page()
        await stealth.apply_stealth_async(page)

        # Login
        await _login(page, li_cfg["email"], li_cfg["password"])

        # Go to job posting
        await page.goto(job["url"], wait_until="domcontentloaded")
        await asyncio.sleep(2)

        # Click Easy Apply button
        apply_btn = await page.query_selector('[data-control-name="jobdetails_topcard_inapply"], .jobs-apply-button')
        if not apply_btn:
            print(f"[Apply] No Easy Apply button found for {job['title']} at {job['company']}")
            await browser.close()
            return False

        await apply_btn.click()
        await asyncio.sleep(2)

        # Handle multi-step form
        submitted = await _fill_application_form(page, resume_pdf, profile)

        await browser.close()
        return submitted


async def _login(page: Page, email: str, password: str):
    await page.goto("https://www.linkedin.com/login", wait_until="domcontentloaded")
    await page.fill("#username", email)
    await page.fill("#password", password)
    await page.click('[data-litms-control-urn="login-submit"]')
    await page.wait_for_url("**/feed/**", timeout=15000)


async def _fill_application_form(page: Page, resume_pdf: Path, profile: dict) -> bool:
    """Walk through Easy Apply multi-step form."""
    max_steps = 10
    step = 0

    while step < max_steps:
        step += 1
        await asyncio.sleep(1.5)

        # Upload resume if file input is present
        file_input = await page.query_selector('input[type="file"]')
        if file_input:
            await file_input.set_input_files(str(resume_pdf))
            await asyncio.sleep(1)

        # Fill phone if field is empty
        phone_field = await page.query_selector('input[id*="phoneNumber"], input[name*="phone"]')
        if phone_field:
            val = await phone_field.input_value()
            if not val and profile.get("phone"):
                await phone_field.fill(profile["phone"])

        # Fill text fields that are required and empty
        await _fill_generic_fields(page, profile)

        # Check if we're on the review/submit step
        submit_btn = await page.query_selector('button[aria-label="Submit application"]')
        if submit_btn:
            await submit_btn.click()
            await asyncio.sleep(2)
            print("  [Apply] Application submitted!")
            return True

        # Next step
        next_btn = await page.query_selector('button[aria-label="Continue to next step"], button[aria-label="Review your application"]')
        if next_btn:
            await next_btn.click()
        else:
            # Try generic "Next" button
            buttons = await page.query_selector_all("button")
            next_clicked = False
            for btn in buttons:
                label = (await btn.inner_text()).strip().lower()
                if label in ("next", "continue", "review"):
                    await btn.click()
                    next_clicked = True
                    break
            if not next_clicked:
                print("  [Apply] Could not find next button, stopping")
                return False

    print("  [Apply] Max steps reached without submission")
    return False


async def _fill_generic_fields(page: Page, profile: dict):
    """Fill common required fields left empty."""
    # Radio buttons — select first option if none selected
    radio_groups = await page.query_selector_all('fieldset')
    for group in radio_groups:
        checked = await group.query_selector('input[type="radio"]:checked')
        if not checked:
            first_radio = await group.query_selector('input[type="radio"]')
            if first_radio:
                await first_radio.click()

    # Select dropdowns — pick first non-empty option
    selects = await page.query_selector_all('select')
    for sel in selects:
        val = await sel.input_value()
        if not val:
            await sel.select_option(index=1)
