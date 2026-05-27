"""
Generic career page scraper for target companies.
Uses Playwright to load pages and extract job listings.
"""
import asyncio
from datetime import datetime
from urllib.parse import quote
from playwright.async_api import async_playwright
from playwright_stealth import Stealth
stealth = Stealth()


async def scrape_company_jobs(config: dict) -> list[dict]:
    companies = config.get("target_companies", [])
    roles = config["job_search"]["roles"]
    jobs = []

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                       "AppleWebKit/537.36 (KHTML, like Gecko) "
                       "Chrome/122.0.0.0 Safari/537.36"
        )

        for company in companies:
            for role in roles[:3]:  # Limit roles per company to avoid hammering
                try:
                    url = company["careers_url"].replace("{role}", quote(role))
                    print(f"[Company] Scraping {company['name']} for '{role}'")
                    page = await context.new_page()
                    await stealth.apply_stealth_async(page)
                    await page.goto(url, wait_until="domcontentloaded", timeout=20000)
                    await asyncio.sleep(2)

                    extracted = await _extract_jobs_generic(page, company["name"])
                    for job in extracted:
                        job["source"] = f"careers_{company['name'].lower()}"
                        if not _is_duplicate(job, jobs):
                            jobs.append(job)

                    await page.close()
                    await asyncio.sleep(1)
                except Exception as e:
                    print(f"  [warn] {company['name']} scrape error: {e}")

        await browser.close()

    print(f"[Company careers] Found {len(jobs)} jobs")
    return jobs


async def _extract_jobs_generic(page, company_name: str) -> list[dict]:
    """
    Generic extractor: finds job title + link patterns common across career pages.
    """
    jobs = []

    # Common selectors used across career pages
    selectors = [
        "a[href*='/jobs/'], a[href*='/careers/'], a[href*='/openings/']",
        "[data-job-id] a, [data-requisition] a",
        ".job-listing a, .job-card a, .position a, .opening a",
    ]

    links = []
    for sel in selectors:
        elements = await page.query_selector_all(sel)
        if elements:
            links = elements
            break

    # Navigation/footer words that are not job titles
    nav_noise = {
        "jobs", "careers", "search", "saved", "alerts", "recommended",
        "sign in", "login", "home", "back", "next", "previous", "menu",
        "know your rights", "learn more", "e-verify", "privacy", "terms",
        "accessibility", "sitemap", "contact", "about", "blog", "press",
        "investors", "help", "support", "copyright",
    }

    seen = set()
    for el in links[:50]:
        try:
            text = (await el.inner_text()).strip()
            href = await el.get_attribute("href") or ""

            if not text or len(text) < 6 or href in seen:
                continue

            # Skip navigation/footer links
            text_lower = text.lower()
            if any(noise in text_lower for noise in nav_noise):
                continue

            # Skip PDF links
            if href.endswith(".pdf"):
                continue

            # Skip relative-only fragment links
            if href.startswith("#") or not href:
                continue

            seen.add(href)

            # Make absolute URL
            if href.startswith("/"):
                base = await page.evaluate("window.location.origin")
                href = base + href

            # Skip if URL doesn't look like a job posting (must have path depth)
            from urllib.parse import urlparse
            parsed = urlparse(href)
            if len(parsed.path.strip("/").split("/")) < 2:
                continue

            jobs.append({
                "title": text[:200],
                "company": company_name,
                "location": "See posting",
                "url": href,
                "posted_date": "",
                "source": f"careers_{company_name.lower()}",
                "description": "",
                "easy_apply": False,
                "scraped_at": datetime.now().isoformat(),
            })
        except Exception:
            continue

    return jobs


def _is_duplicate(job: dict, existing: list[dict]) -> bool:
    for e in existing:
        if e["title"] == job["title"] and e["company"] == job["company"]:
            return True
    return False
