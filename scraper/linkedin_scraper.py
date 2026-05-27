"""
LinkedIn job scraper using Playwright with stealth.
Searches for jobs matching configured roles and experience level.
"""
import asyncio
import re
from datetime import datetime
from playwright.async_api import async_playwright
from playwright_stealth import Stealth
stealth = Stealth()


async def login(page, email: str, password: str):
    await page.goto("https://www.linkedin.com/login", wait_until="domcontentloaded")
    await page.fill("#username", email)
    await page.fill("#password", password)
    await page.click('[data-litms-control-urn="login-submit"]')
    await page.wait_for_url("**/feed/**", timeout=15000)
    print("[LinkedIn] Logged in successfully")


async def scrape_jobs(config: dict) -> list[dict]:
    li_cfg = config["linkedin"]
    search_cfg = config["job_search"]

    jobs = []

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False)  # headless=False to avoid bot detection
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                       "AppleWebKit/537.36 (KHTML, like Gecko) "
                       "Chrome/122.0.0.0 Safari/537.36"
        )
        page = await context.new_page()
        await stealth.apply_stealth_async(page)

        await login(page, li_cfg["email"], li_cfg["password"])

        for role in search_cfg["roles"]:
            print(f"[LinkedIn] Searching: {role}")
            url = _build_search_url(role, search_cfg)
            await page.goto(url, wait_until="domcontentloaded")
            await asyncio.sleep(2)

            # Wait for job cards to load
            try:
                await page.wait_for_selector(
                    '[data-occludable-job-id], .job-card-container, .jobs-search__results-list li',
                    timeout=8000
                )
            except Exception:
                pass

            # Try multiple selector strategies for LinkedIn's changing DOM
            job_cards = await page.query_selector_all('[data-occludable-job-id]')
            if not job_cards:
                job_cards = await page.query_selector_all('.job-card-container')
            if not job_cards:
                job_cards = await page.query_selector_all('.jobs-search__results-list li')

            print(f"  Found {len(job_cards)} cards")
            for card in job_cards[:search_cfg.get("results_per_role", 25)]:
                try:
                    job = await _extract_job_card(card, page)
                    if job and not _is_duplicate(job, jobs):
                        jobs.append(job)
                except Exception as e:
                    print(f"  [warn] Card parse error: {e}")

            await asyncio.sleep(1.5)

        await browser.close()

    print(f"[LinkedIn] Found {len(jobs)} jobs total")
    return jobs


def _build_search_url(role: str, cfg: dict) -> str:
    from urllib.parse import quote
    base = "https://www.linkedin.com/jobs/search/?"
    params = [
        f"keywords={quote(role)}",
        f"location={quote(cfg.get('location', 'United States'))}",
        "f_TPR=r604800",   # past week
        "f_E=1,2",         # Entry level + Associate
        "sortBy=DD",       # Most recent
    ]
    if cfg.get("easy_apply_only") or cfg.get("remote"):
        if cfg.get("remote"):
            params.append("f_WT=2")  # Remote
    return base + "&".join(params)


async def _extract_job_card(card, page) -> dict | None:
    try:
        title_el = await card.query_selector(
            ".job-card-list__title, .job-card-container__link, "
            ".base-search-card__title, a[data-control-name='job_card_title'] span"
        )
        company_el = await card.query_selector(
            ".job-card-container__company-name, .artdeco-entity-lockup__subtitle span, "
            ".base-search-card__subtitle"
        )
        location_el = await card.query_selector(
            ".job-card-container__metadata-item, .artdeco-entity-lockup__caption span, "
            ".job-search-card__location"
        )
        link_el = await card.query_selector(
            "a.job-card-list__title, a.job-card-container__link, "
            "a.base-card__full-link, a[data-control-name='job_card_title']"
        )
        date_el = await card.query_selector("time")

        title = (await title_el.inner_text()).strip() if title_el else ""
        company = (await company_el.inner_text()).strip() if company_el else ""
        location = (await location_el.inner_text()).strip() if location_el else ""
        url = await link_el.get_attribute("href") if link_el else ""
        posted = await date_el.get_attribute("datetime") if date_el else ""

        if not title or not url:
            return None

        # Make absolute URL
        if url.startswith("/"):
            url = "https://www.linkedin.com" + url
        # Clean tracking params
        url = re.sub(r'\?.*', '', url)

        return {
            "title": title,
            "company": company,
            "location": location,
            "url": url.split("?")[0],
            "posted_date": posted,
            "source": "linkedin",
            "description": "",
            "easy_apply": False,
            "scraped_at": datetime.now().isoformat(),
        }
    except Exception:
        return None


def _is_duplicate(job: dict, existing: list[dict]) -> bool:
    for e in existing:
        if e["title"] == job["title"] and e["company"] == job["company"]:
            return True
    return False


async def fetch_job_description(url: str) -> tuple[str, bool]:
    """Returns (description_text, is_easy_apply)"""
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page()
        await stealth.apply_stealth_async(page)
        await page.goto(url, wait_until="domcontentloaded", timeout=15000)
        await asyncio.sleep(1)

        desc = ""
        desc_el = await page.query_selector(".jobs-description__content, .description__text")
        if desc_el:
            desc = (await desc_el.inner_text()).strip()

        easy_apply = bool(await page.query_selector('[data-control-name="jobdetails_topcard_inapply"]'))

        await browser.close()
        return desc, easy_apply
