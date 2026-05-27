#!/usr/bin/env python3
"""
Job Application Automation — Main Orchestrator
Scrape → Generate Resume → Auto-Apply → Cold Email

Usage:
  python main.py scrape       # Scrape new jobs only
  python main.py apply        # Generate resumes + apply to scraped jobs
  python main.py email        # Send cold emails to recruiters
  python main.py run          # Full pipeline (scrape + apply + email)
  python main.py status       # Print tracking summary
"""
import asyncio
import sys
from pathlib import Path

from config.loader import load_config
from tracker.csv_tracker import (
    save_jobs, load_jobs, update_job_status,
    log_application, log_email, emails_sent_today, print_summary,
)


def validate_config(config: dict):
    import os
    errors = []
    token = config.get("github_models", {}).get("token") or os.environ.get("GIT_TOKEN", "")
    if not token:
        errors.append(
            "GitHub Models token missing. Set github_models.token in settings.yaml "
            "or export GIT_TOKEN=<your_pat>"
        )
    if not config["profile"]["resume_path"]:
        errors.append("profile.resume_path is required")
    elif not Path(config["profile"]["resume_path"]).exists():
        errors.append(f"resume_path not found: {config['profile']['resume_path']}")
    if not config["linkedin"]["email"]:
        errors.append("linkedin.email is required for scraping")
    if errors:
        print("[Config] Missing required settings:")
        for e in errors:
            print(f"  ✗ {e}")
        print("\nEdit config/settings.yaml and re-run.")
        sys.exit(1)


# ── Scrape ───────────────────────────────────────────────────────────────────

async def run_scrape(config: dict) -> list[dict]:
    from scraper.linkedin_scraper import scrape_jobs
    from scraper.company_scraper import scrape_company_jobs

    print("\n[1/4] Scraping jobs...")
    jobs = []

    li_jobs = await scrape_jobs(config)
    jobs.extend(li_jobs)

    if config.get("target_companies"):
        company_jobs = await scrape_company_jobs(config)
        jobs.extend(company_jobs)

    new_count = save_jobs(jobs)
    print(f"[Scrape] Done — {new_count} new jobs saved\n")
    return load_jobs(status="new")


# ── Fetch descriptions ────────────────────────────────────────────────────────

async def fetch_descriptions(jobs: list[dict], config: dict) -> list[dict]:
    from scraper.linkedin_scraper import fetch_job_description

    print(f"[2/4] Fetching job descriptions for {len(jobs)} jobs...")
    enriched = []
    for job in jobs:
        if job.get("description_fetched") == "yes" or not job.get("url"):
            enriched.append(job)
            continue
        try:
            desc, easy_apply = await fetch_job_description(job["url"])
            job["description"] = desc
            job["easy_apply"] = easy_apply
            job["description_fetched"] = "yes"
            update_job_status(job["url"], "ready", description_fetched="yes")
            enriched.append(job)
        except Exception as e:
            print(f"  [warn] Description fetch failed for {job['title']}: {e}")
            enriched.append(job)
    return enriched


# ── Apply ────────────────────────────────────────────────────────────────────

async def run_apply(jobs: list[dict], config: dict):
    import time
    from resume.parser import parse_resume
    from resume.generator import generate_resume
    from apply.auto_apply import apply_all_jobs

    print(f"\n[3/4] Generating resumes for {len(jobs)} jobs...")
    resume_text = parse_resume(config["profile"]["resume_path"])
    resume_map = {}  # url -> pdf path

    for i, job in enumerate(jobs):
        print(f"  [{i+1}/{len(jobs)}] Tailoring for {job['title'][:45]} @ {job['company'][:25]}")
        try:
            resume_pdf = generate_resume(resume_text, job, config)
            resume_map[job["url"]] = resume_pdf
        except Exception as e:
            print(f"  [Resume] Error: {e}")
            update_job_status(job["url"], "resume_failed")

    print(f"\n  Generated {len(resume_map)} resumes — now applying with single browser session...")
    results = await apply_all_jobs(jobs, resume_map, config)

    for job in jobs:
        url = job["url"]
        success, method = results.get(url, (False, "unknown"))
        status = "submitted" if success else "failed"
        if url in resume_map:
            log_application(job, method, str(resume_map[url]), status)
        update_job_status(url, f"applied_{status}")


# ── Cold Email ────────────────────────────────────────────────────────────────

def run_email(jobs: list[dict], config: dict):
    from resume.parser import parse_resume
    from mailer.hunter import find_recruiter_emails, verify_email
    from mailer.composer import compose_cold_email
    from mailer.sender import send_email

    email_cfg = config["email"]
    hunter_key = email_cfg.get("hunter_api_key", "")
    daily_limit = email_cfg.get("daily_email_limit", 20)

    print(f"\n[4/4] Cold emailing recruiters (limit: {daily_limit}/day)...")
    resume_text = parse_resume(config["profile"]["resume_path"])

    sent_today = emails_sent_today()

    for job in jobs:
        if sent_today >= daily_limit:
            print(f"  [Email] Daily limit ({daily_limit}) reached")
            break

        print(f"\n  → Finding recruiters at {job['company']}...")
        recruiters = find_recruiter_emails(job["company"], hunter_key, job.get("url", ""))

        if not recruiters:
            print(f"    [Email] No recruiters found for {job['company']}")
            continue

        # Email top 2 recruiters per company
        for recruiter in recruiters[:2]:
            if sent_today >= daily_limit:
                break

            if not verify_email(recruiter["email"], hunter_key):
                print(f"    [Email] Skipping invalid email: {recruiter['email']}")
                continue

            try:
                # Find matching resume PDF
                resume_pdf = _find_resume_pdf(job)
                email_content = compose_cold_email(recruiter, job, resume_text, config)

                success = send_email(
                    to_email=recruiter["email"],
                    subject=email_content["subject"],
                    body=email_content["body"],
                    from_email=email_cfg["email_address"],
                    app_password=email_cfg["email_password"],
                    attachment_path=resume_pdf,
                )

                status = "sent" if success else "failed"
                log_email(job, recruiter, email_content["subject"], status)
                if success:
                    sent_today += 1

            except Exception as e:
                print(f"    [Email] Error: {e}")


def _find_resume_pdf(job: dict) -> Path | None:
    """Find the PDF generated for this job, if any."""
    import re
    from pathlib import Path
    output_dir = Path(__file__).parent / "output" / "resumes"
    safe_company = re.sub(r'[^\w\-]', '_', job['company'])[:30]
    matches = list(output_dir.glob(f"{safe_company}_*.pdf"))
    return matches[0] if matches else None


# ── Entry point ───────────────────────────────────────────────────────────────

async def main():
    command = sys.argv[1] if len(sys.argv) > 1 else "run"
    config = load_config()

    if command == "status":
        print_summary()
        return

    validate_config(config)

    if command == "scrape":
        await run_scrape(config)

    elif command == "apply":
        jobs = load_jobs(status="ready")
        if not jobs:
            print("[Apply] No jobs with status='ready'. Run 'scrape' first.")
        else:
            await run_apply(jobs, config)

    elif command == "email":
        jobs = load_jobs(status="ready") + load_jobs(status="applied_submitted") + load_jobs(status="applied_resume_ready")
        if not jobs:
            print("[Email] No jobs found. Run 'scrape' first.")
        else:
            run_email(jobs, config)

    elif command == "run":
        print("=" * 55)
        print("  Job Application Automation — Scrape + Apply")
        print("=" * 55)
        jobs = await run_scrape(config)
        jobs = await fetch_descriptions(jobs, config)
        await run_apply(jobs, config)

    else:
        print(__doc__)

    print_summary()


if __name__ == "__main__":
    asyncio.run(main())
