"""
CSV-based tracker for job applications, emails sent, and status.
"""
import csv
from datetime import datetime
from pathlib import Path

TRACKER_DIR = Path(__file__).parent.parent / "output"
TRACKER_DIR.mkdir(parents=True, exist_ok=True)

JOBS_CSV = TRACKER_DIR / "jobs.csv"
APPLICATIONS_CSV = TRACKER_DIR / "applications.csv"
EMAILS_CSV = TRACKER_DIR / "emails.csv"

JOBS_FIELDS = ["id", "title", "company", "location", "url", "source", "posted_date",
               "scraped_at", "description_fetched", "status"]

APPLICATION_FIELDS = ["job_id", "title", "company", "applied_at", "method",
                      "resume_path", "status", "notes"]

EMAIL_FIELDS = ["job_id", "company", "recruiter_email", "recruiter_name",
                "subject", "sent_at", "status"]


def _ensure_csv(path: Path, fields: list[str]):
    if not path.exists():
        with open(path, "w", newline="") as f:
            csv.DictWriter(f, fieldnames=fields).writeheader()


def save_jobs(jobs: list[dict]):
    _ensure_csv(JOBS_CSV, JOBS_FIELDS)
    existing_urls = _get_existing_urls()

    new_jobs = [j for j in jobs if j.get("url") not in existing_urls]
    if not new_jobs:
        print("[Tracker] No new jobs to add")
        return 0

    with open(JOBS_CSV, "a", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=JOBS_FIELDS, extrasaction="ignore")
        for i, job in enumerate(new_jobs):
            job["id"] = job.get("id") or f"{job['company'][:8]}_{i}_{datetime.now().strftime('%m%d%H%M')}"
            job["status"] = "new"
            job["description_fetched"] = "no"
            writer.writerow(job)

    print(f"[Tracker] Saved {len(new_jobs)} new jobs")
    return len(new_jobs)


def _get_existing_urls() -> set:
    if not JOBS_CSV.exists():
        return set()
    with open(JOBS_CSV) as f:
        return {row["url"] for row in csv.DictReader(f)}


def load_jobs(status: str = "new") -> list[dict]:
    _ensure_csv(JOBS_CSV, JOBS_FIELDS)
    with open(JOBS_CSV) as f:
        rows = list(csv.DictReader(f))
    if status:
        rows = [r for r in rows if r.get("status") == status]
    return rows


def update_job_status(url: str, status: str, **kwargs):
    _ensure_csv(JOBS_CSV, JOBS_FIELDS)
    rows = []
    with open(JOBS_CSV) as f:
        reader = csv.DictReader(f)
        for row in reader:
            if row["url"] == url:
                row["status"] = status
                row.update(kwargs)
            rows.append(row)
    with open(JOBS_CSV, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=JOBS_FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def log_application(job: dict, method: str, resume_path: str, status: str = "submitted"):
    _ensure_csv(APPLICATIONS_CSV, APPLICATION_FIELDS)
    with open(APPLICATIONS_CSV, "a", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=APPLICATION_FIELDS, extrasaction="ignore")
        writer.writerow({
            "job_id": job.get("id", ""),
            "title": job["title"],
            "company": job["company"],
            "applied_at": datetime.now().isoformat(),
            "method": method,
            "resume_path": resume_path,
            "status": status,
            "notes": "",
        })


def log_email(job: dict, recruiter: dict, subject: str, status: str = "sent"):
    _ensure_csv(EMAILS_CSV, EMAIL_FIELDS)
    with open(EMAILS_CSV, "a", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=EMAIL_FIELDS, extrasaction="ignore")
        writer.writerow({
            "job_id": job.get("id", ""),
            "company": job["company"],
            "recruiter_email": recruiter.get("email", ""),
            "recruiter_name": f"{recruiter.get('first_name', '')} {recruiter.get('last_name', '')}".strip(),
            "subject": subject,
            "sent_at": datetime.now().isoformat(),
            "status": status,
        })


def emails_sent_today() -> int:
    if not EMAILS_CSV.exists():
        return 0
    today = datetime.now().date().isoformat()
    with open(EMAILS_CSV) as f:
        return sum(1 for row in csv.DictReader(f) if row.get("sent_at", "").startswith(today))


def print_summary():
    print("\n─── Application Summary ───────────────────────────────")
    for label, path, fields in [
        ("Jobs scraped", JOBS_CSV, JOBS_FIELDS),
        ("Applications", APPLICATIONS_CSV, APPLICATION_FIELDS),
        ("Emails sent", EMAILS_CSV, EMAIL_FIELDS),
    ]:
        if path.exists():
            with open(path) as f:
                count = sum(1 for _ in csv.DictReader(f))
            print(f"  {label}: {count}")
    print(f"  Output folder: {TRACKER_DIR}")
    print("───────────────────────────────────────────────────────\n")
